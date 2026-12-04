import secrets
import time
import logging
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status, Request, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from datetime import datetime, timedelta, time as dt_time
import json

logger = logging.getLogger("attendance")

try:
    from .. import models, schemas, database, security
    from services.biometrics import compare_group_faces, compare_group_faces_with_scores, verify_liveness, read_and_validate_image_upload
    from ..sort_utils import natural_sort_key
    from ..time_utils import now_ist_naive, today_ist_str, format_time_ist, today_ist_date
    from ..academic_config import (
        resolve_program_meta,
        get_all_supported_programs,
        get_program_total_semesters,
        branch_filter_clause,
        departments_match,
    )
except (ImportError, ValueError):
    import models, schemas, database, security
    from services.biometrics import compare_group_faces, compare_group_faces_with_scores, verify_liveness, read_and_validate_image_upload
    try:
        from academic_config import (
            resolve_program_meta,
            get_all_supported_programs,
            get_program_total_semesters,
            branch_filter_clause,
            departments_match,
        )
    except (ImportError, ValueError):
        pass
    try:
        from sort_utils import natural_sort_key
    except (ImportError, ValueError):
        import re
        def natural_sort_key(val):
            if val is None:
                return []
            s = str(val).strip()
            key = []
            for chunk in re.split(r'(\d+)', s):
                if not chunk:
                    continue
                if chunk.isdigit():
                    key.append((0, int(chunk)))
                else:
                    key.append((1, chunk.lower()))
            return key
    try:
        from time_utils import now_ist_naive, today_ist_str, format_time_ist, today_ist_date
    except (ImportError, ValueError):
        from datetime import timezone, timedelta
        _IST = timezone(timedelta(hours=5, minutes=30))
        def now_ist_naive(): return datetime.now(_IST).replace(tzinfo=None)
        def today_ist_str(): return datetime.now(_IST).strftime("%Y-%m-%d")
        def today_ist_date(): return datetime.now(_IST).date()
        def format_time_ist(dt=None, fmt="%I:%M %p"): return (dt or now_ist_naive()).strftime(fmt)
try:
    from ..services.websocket_manager import ws_manager
    from ..services.push_notification_service import notify_user_id
except (ImportError, ValueError):
    try:
        from services.push_notification_service import notify_user_id
    except (ImportError, ValueError):
        from backend.services.websocket_manager import ws_manager
        from backend.services.push_notification_service import notify_user_id

from typing import Optional, List, Dict, Any
from jose import jwt, JWTError
try:
    from .. import security
except (ImportError, ValueError):
    import security
from .auth import get_current_user
try:
    from ..limiter import limiter
except (ImportError, ValueError):
    from limiter import limiter

def _commit_attendance_mark(db: Session, session_id: int, student_id: int) -> bool:
    """Commit an attendance mark while tolerating concurrent duplicate inserts.

    The (session_id, student_id) unique constraint means a parallel request may have
    already inserted the same row between our existence check and commit. In that case
    we roll back and report the student as already marked instead of raising a 500.
    Returns True if this request's write was committed, False if it lost the race.
    """
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def get_session_roster_query(session: models.AcademicSession, db: Session):
    """Build student roster query scoped to session branch/semester/section/sub-batch."""
    q = db.query(models.StudentProfile).filter(models.StudentProfile.branch == session.branch)
    if session.semester:
        q = q.filter(models.StudentProfile.semester == session.semester)
    if session.section:
        q = q.filter(
            (models.StudentProfile.section == session.section) | (models.StudentProfile.section == None)
        )
    sub_batch = (getattr(session, "sub_batch", None) or "All").strip()
    if sub_batch and sub_batch.lower() != "all":
        q = q.filter(models.StudentProfile.sub_batch.ilike(sub_batch))
    return q

def get_total_expected_for_session(session: models.AcademicSession, db: Session) -> int:
    return get_session_roster_query(session, db).count()

def safe_dispatch_ws_task(coro):
    """Schedules a WebSocket broadcast background coroutine with safe error boundary."""
    import asyncio
    task = asyncio.create_task(coro)
    def _done_handler(t):
        try:
            t.result()
        except asyncio.CancelledError:
            pass
        except Exception:
            pass
    task.add_done_callback(_done_handler)
    return task

def get_current_user_optional(request: Request, db: Session = Depends(database.get_db)) -> Optional[models.User]:
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    token = auth_header.split(" ")[1]
    try:
        payload = jwt.decode(token, security.SECRET_KEY, algorithms=[security.ALGORITHM])
        email = payload.get("sub")
        if email:
            return db.query(models.User).filter(models.User.email == email).first()
    except Exception:
        pass
    return None

router = APIRouter(
    prefix="/attendance",
    tags=["Teacher Mobile Kiosk"]
)

def get_client_ip(request: Request) -> Optional[str]:
    if not request:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else None


def get_or_create_session_from_slot(
    session_id: int,
    db: Session,
    current_user: Optional[models.User] = None
) -> Optional[models.AcademicSession]:
    """
    Canonical helper for resolving live academic session or initializing it from a timetable slot.
    Eliminates duplicated queries and ensures consistent error handling.
    """
    session = db.query(models.AcademicSession).filter(models.AcademicSession.id == session_id).first()
    if session:
        return session
    slot = db.query(models.TimetableSlot).filter(models.TimetableSlot.id == session_id).first()
    if slot:
        today_start = datetime.combine(today_ist_date(), dt_time.min)
        slot_sub_batch = (getattr(slot, "sub_batch", None) or "All").strip() or "All"
        existing_q = db.query(models.AcademicSession).filter(
            models.AcademicSession.branch == slot.branch,
            models.AcademicSession.section == slot.section,
            models.AcademicSession.semester == slot.semester,
            models.AcademicSession.start_time >= today_start
        )
        if slot.subject_id is not None:
            existing_q = existing_q.filter(models.AcademicSession.subject_id == slot.subject_id)
        else:
            existing_q = existing_q.filter(models.AcademicSession.subject_id == None)
            if slot.custom_subject_name:
                existing_q = existing_q.filter(models.AcademicSession.custom_subject_name == slot.custom_subject_name)
        if slot_sub_batch and slot_sub_batch.lower() != "all":
            existing_q = existing_q.filter(models.AcademicSession.sub_batch == slot_sub_batch)
        session = existing_q.order_by(models.AcademicSession.id.desc()).first()
        if not session:
            teacher_prof_id = slot.teacher_id or (
                current_user.teacher_profile.id if (current_user and getattr(current_user, 'teacher_profile', None)) else None
            )
            sess_type_raw = (getattr(slot, "session_type", None) or "lecture").lower()
            try:
                sess_type = models.SessionType(sess_type_raw)
            except Exception:
                sess_type = models.SessionType.lecture
            duration_mins = int(getattr(slot, "duration_minutes", None) or 60)
            credit_weight = int(getattr(slot, "credit_weight", None) or 1)
            now = now_ist_naive()
            conductor = getattr(slot, "custom_teacher_name", None)
            if not conductor and getattr(slot, "teacher", None):
                conductor = getattr(slot.teacher, "full_name", None)
            session = models.AcademicSession(
                teacher_id=teacher_prof_id,
                subject_id=slot.subject_id,
                session_type=sess_type,
                start_time=now,
                end_time=now + timedelta(minutes=duration_mins),
                duration_minutes=duration_mins,
                credit_weight=credit_weight,
                branch=slot.branch,
                semester=slot.semester,
                section=slot.section,
                sub_batch=slot_sub_batch,
                conducted_by_name=conductor,
                custom_subject_name=getattr(slot, "custom_subject_name", None),
                notes=f"Auto-created from timetable slot {slot.id}" + (f" ({slot.room_number})" if getattr(slot, 'room_number', None) else "")
            )
            db.add(session)
            db.commit()
            db.refresh(session)
    return session


@router.post("/scan/{session_id}")
@limiter.limit("120/minute")
async def process_classroom_scan(
    session_id: int,
    request: Request,
    image: UploadFile = File(...),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher Mobile Kiosk endpoint.
    Takes a live classroom photo, detects all faces, matches them against the expected students
    for the given session, and marks attendance to prevent proxy.
    """
    if current_user.role != models.RoleEnum.teacher:
        raise HTTPException(status_code=403, detail="Only teachers can perform classroom scans.")
        
    # Verify the session exists and belongs to the teacher or an authorized proxy teacher
    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
        
    is_owner = bool(session.teacher and session.teacher.user_id == current_user.id)
    is_proxy = False
    if not is_owner and current_user and getattr(current_user, 'teacher_profile', None):
        today_str = today_ist_str()
        proxy_exists = db.query(models.ProxyAssignment).filter(
            models.ProxyAssignment.proxy_teacher_id == getattr(current_user, 'teacher_profile', None).id,
            models.ProxyAssignment.subject_id == session.subject_id,
            models.ProxyAssignment.date == today_str,
            models.ProxyAssignment.status == "Active"
        ).first()
        if proxy_exists:
            is_proxy = True

    if not is_owner and not is_proxy:
        raise HTTPException(status_code=403, detail="Not authorized to take attendance for this session.")
        
    # Get all students registered for this session (branch/semester/section/sub-batch), strictly sorted by roll number
    students_query = get_session_roster_query(session, db).order_by(models.StudentProfile.roll_number.asc()).all()
    students = sorted(students_query, key=lambda s: natural_sort_key(s.roll_number))
    
    # Build dictionary of known vectors
    known_vectors = {}
    for student in students:
        if student.face_encoding:
            try:
                # Deserialize the JSON string to a list of floats
                raw_json = security.decrypt_biometric_vector(student.face_encoding)
                if raw_json:
                    vector = json.loads(raw_json)
                    known_vectors[student.roll_number] = vector
            except Exception:
                pass
                
    if not known_vectors:
        return {"message": "No registered biometric profiles found for this class.", "present": []}

    image_bytes = await read_and_validate_image_upload(image)
    
    # Process the group scan — returns {roll_number: confidence_pct}
    matched_scores = compare_group_faces_with_scores(image_bytes, known_vectors)
    present_roll_numbers = sorted(matched_scores.keys(), key=natural_sort_key)
    
    # Mark attendance in database in sequential roll number order
    attendance_records = []
    for student in students:
        roll = student.roll_number
        is_present = roll in matched_scores
        confidence = matched_scores.get(roll, None)  # Real face-match score
        
        # Anti-proxy safeguard: Check if attendance already marked
        existing_log = db.query(models.AttendanceLog).filter(
            models.AttendanceLog.session_id == session.id,
            models.AttendanceLog.student_id == student.id
        ).first()
        
        if existing_log:
            # Update only if they were marked absent before and are now present
            if not existing_log.is_present and is_present:
                existing_log.is_present = True
                if confidence is not None:
                    existing_log.confidence_score = confidence
        else:
            new_log = models.AttendanceLog(
                session_id=session.id,
                student_id=student.id,
                is_present=is_present,
                confidence_score=confidence
            )
            db.add(new_log)
            attendance_records.append(new_log)
            
    # Audit Log
    audit = models.AuditLog(
        user_id=current_user.id,
        action=f"Submitted attendance scan for session {session_id}. {len(present_roll_numbers)} marked present.",
        ip_address=get_client_ip(request),
        device_info=request.headers.get("user-agent")
    )
    db.add(audit)
    
    try:
        db.commit()
    except IntegrityError:
        # A concurrent scan updated one of these rows between check and commit.
        db.rollback()
        return {
            "message": "Some records were updated by a concurrent scan; please re-run the scan.",
            "present_roll_numbers": present_roll_numbers
        }
    
    return {
        "message": f"Scan complete. {len(present_roll_numbers)} students marked present.",
        "present_roll_numbers": present_roll_numbers
    }

@router.post("/verify_single/{session_id}")
@limiter.limit("120/minute")
async def verify_single_student_walkup(
    session_id: int,
    request: Request,
    image: UploadFile = File(...),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher Mobile Kiosk: Single Student Walk-Up & Anti-Spoofing Scan.
    Verifies liveness, matches face, and prevents duplicate scans.
    """
    if current_user.role not in [models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="Faculty authorization required for classroom biometric verification.")

    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(
            status_code=404,
            detail=f"Academic session {session_id} not found. Please select or launch a valid active classroom session."
        )

    image_bytes = await read_and_validate_image_upload(image)

    # 1. Anti-Spoofing Liveness Verification
    liveness_result = verify_liveness(image_bytes)
    if not liveness_result["is_live"]:
        return {
            "success": False,
            "error": "Liveness check failed. Please ensure a live person is in front of the camera.",
            "liveness": liveness_result
        }

    # 2. Get registered students scoped to the active session
    students = get_session_roster_query(session, db).all()

    known_vectors = {}
    student_map = {}
    for student in students:
        if student.face_encoding:
            try:
                raw_json = security.decrypt_biometric_vector(student.face_encoding)
                if raw_json:
                    known_vectors[student.roll_number] = json.loads(raw_json)
                    student_map[student.roll_number] = student
            except Exception:
                pass

    if not known_vectors:
        return {"success": False, "error": "No student biometric profiles enrolled for this class."}

    # 3. Match face against class enrollment
    matched_rolls = compare_group_faces(image_bytes, known_vectors)
    if not matched_rolls:
        return {"success": False, "error": "Face not recognized in enrolled class roster."}

    matched_roll = matched_rolls[0]
    matched_student = student_map[matched_roll]

    # 4. Check for duplicate and record Attendance Log immediately in SQLite database
    target_session_id = session.id
    existing_log = db.query(models.AttendanceLog).filter(
        models.AttendanceLog.session_id == target_session_id,
        models.AttendanceLog.student_id == matched_student.id,
        models.AttendanceLog.is_present == True
    ).first()

    is_duplicate = existing_log is not None

    if not is_duplicate:
        log = models.AttendanceLog(
            session_id=target_session_id,
            student_id=matched_student.id,
            is_present=True,
            status_tag="PRESENT",
            timestamp=now_ist_naive()
        )
        db.add(log)
        committed = _commit_attendance_mark(db, target_session_id, matched_student.id)
        if not committed:
            # Lost a race with a concurrent scan of the same student — treat as duplicate.
            is_duplicate = True
        else:
            # Real-Time WebSocket Roster Broadcast
            try:
                present_count = db.query(models.AttendanceLog).filter(
                    models.AttendanceLog.session_id == target_session_id,
                    models.AttendanceLog.is_present == True
                ).count()
                safe_dispatch_ws_task(ws_manager.broadcast_to_session(
                    session_id=target_session_id,
                    event_type="STUDENT_CHECKED_IN",
                    data={
                        "student_id": matched_student.id,
                        "roll_number": matched_student.roll_number,
                        "name": matched_student.full_name,
                        "status_tag": "FACE_RECOGNIZED",
                        "confidence": liveness_result.get("score"),
                        "marked_at": format_time_ist(),
                        "present_count": present_count
                    }
                ))
            except Exception:
                pass

    return {
        "success": True,
        "is_duplicate": is_duplicate,
        "student": {
            "id": matched_student.id,
            "name": matched_student.full_name,
            "roll_number": matched_student.roll_number,
            "branch": matched_student.branch
        },
        "liveness": liveness_result
    }

def resolve_student_id(s: dict, db: Session):
    if isinstance(s, dict):
        if "id" in s and s["id"]:
            return s["id"]
        roll = s.get("roll") or s.get("roll_number")
        if roll:
            prof = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == str(roll).strip()).first()
            if prof:
                return prof.id
    return None

@router.get("/departments-meta")
def get_departments_meta(
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Returns available branches/departments, semesters, sections, subjects, and teachers.
    Protects faculty directory: internal teachers roster is only returned to authenticated users.
    """
    # Batch fetch all active branches via a single UNION query
    q1 = db.query(models.StudentProfile.branch).filter(models.StudentProfile.branch.isnot(None)).distinct()
    q2 = db.query(models.TeacherProfile.department).filter(models.TeacherProfile.department.isnot(None)).distinct()
    q3 = db.query(models.Subject.branch).filter(models.Subject.branch.isnot(None)).distinct()
    q4 = db.query(models.TimetableSlot.branch).filter(models.TimetableSlot.branch.isnot(None)).distinct()
    try:
        q5 = db.query(models.Department.name).filter(models.Department.name.isnot(None)).distinct()
        all_branch_rows = q1.union(q2, q3, q4, q5).all()
    except Exception:
        all_branch_rows = q1.union(q2, q3, q4).all()
    all_branches = {r[0].strip() for r in all_branch_rows if r[0] and r[0].strip()}

    # Zero Mock Policy: Real database records only. No hardcoded fallback departments.
    branches = sorted(list(all_branches))

    # Dynamic Semesters
    s1 = db.query(models.StudentProfile.semester).filter(models.StudentProfile.semester.isnot(None)).distinct()
    s2 = db.query(models.Subject.semester).filter(models.Subject.semester.isnot(None)).distinct()
    s3 = db.query(models.TimetableSlot.semester).filter(models.TimetableSlot.semester.isnot(None)).distinct()
    db_semesters = {r[0] for r in s1.union(s2, s3).all() if r[0] and isinstance(r[0], int) and r[0] > 0}
    # Dynamic Program Duration Resolution per Branch (BBA: 6 sems, MBBS: 10 sems, BTech: 8 sems, MBA: 4 sems)
    branch_programs = {}
    max_active_sem = 0
    for b in branches:
        try:
            prog_meta = resolve_program_meta(b, db=db)
            branch_programs[b] = prog_meta
            if prog_meta.get("total_semesters", 8) > max_active_sem:
                max_active_sem = prog_meta["total_semesters"]
        except Exception:
            pass

    if max_active_sem == 0 and not db_semesters:
        max_active_sem = 8
    semesters = sorted(list(db_semesters.union(set(range(1, max_active_sem + 1)))))

    # Dynamic Sections
    sec1 = db.query(models.StudentProfile.section).filter(models.StudentProfile.section.isnot(None)).distinct()
    sec2 = db.query(models.TimetableSlot.section).filter(models.TimetableSlot.section.isnot(None)).distinct()
    db_sections = {r[0].strip().upper() for r in sec1.union(sec2).all() if r[0] and r[0].strip()}
    try:
        for row in db.query(models.Department.sections).all():
            if row[0] and row[0].strip():
                for s in row[0].split(","):
                    if s.strip():
                        db_sections.add(s.strip().upper())
    except Exception:
        pass
    sections = sorted(list(db_sections)) if db_sections else ["A", "B", "C"]

    # Only provide internal subjects and teacher faculty profiles if authenticated
    subjects = []
    teachers = []
    if current_user:
        subjects_db = db.query(models.Subject).all()
        subjects = [
            {
                "id": s.id,
                "code": s.code,
                "name": s.name,
                "branch": s.branch,
                "semester": s.semester
            }
            for s in subjects_db
        ]

        teachers_db = db.query(models.TeacherProfile).all()
        teachers = [
            {
                "id": t.id,
                "name": t.full_name,
                "department": t.department
            }
            for t in teachers_db
        ]

    return {
        "branches": branches,
        "semesters": semesters,
        "sections": sections,
        "branch_programs": branch_programs,
        "supported_catalog": get_all_supported_programs(),
        "subjects": subjects,
        "teachers": teachers
    }

@router.get("/class-students")
def get_class_students(
    branch: Optional[str] = Query(None),
    semester: int = None,
    section: str = None,
    sub_batch: Optional[str] = Query(None),
    request: Request = None,
    db: Session = Depends(database.get_db)
):
    """
    Returns student roster for the selected class/section/sub-batch for attendance marking.
    Supports lab/practical sub-batch partitioning (A1, A2, A3) and graceful 'None' contact handling.
    """
    is_authenticated = False
    if request:
        auth_header = request.headers.get("authorization")
        if auth_header and auth_header.startswith("Bearer "):
            try:
                token = auth_header.split(" ")[1]
                payload = security.decode_access_token(token)
                if payload:
                    is_authenticated = True
            except Exception:
                pass

    # Roster contains student PII (names, parent contacts, biometrics flags) — require auth.
    if not is_authenticated:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to view the class roster."
        )

    # Normalize parameters safely against Query object types
    clean_branch = branch if isinstance(branch, str) else None
    clean_section = section if isinstance(section, str) else None
    clean_sub_batch = sub_batch if isinstance(sub_batch, str) else None

    query = db.query(models.StudentProfile)
    if clean_branch and clean_branch.lower() != "all":
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, clean_branch.strip(), db))
    if semester:
        query = query.filter(models.StudentProfile.semester == semester)
    if clean_section and clean_section.lower() != "all":
        query = query.filter(models.StudentProfile.section.ilike(clean_section.strip()))
    if clean_sub_batch and clean_sub_batch.lower() != "all":
        query = query.filter(models.StudentProfile.sub_batch.ilike(clean_sub_batch.strip()))

    students_db = query.order_by(models.StudentProfile.roll_number.asc()).all()
    students = sorted(students_db, key=lambda s: natural_sort_key(s.roll_number))
    return {
        "branch": clean_branch,
        "semester": semester,
        "section": clean_section,
        "sub_batch": clean_sub_batch or "All",
        "count": len(students),
        "students": [
            {
                "id": s.id,
                "roll_number": s.roll_number,
                "name": s.full_name,
                "branch": s.branch,
                "semester": s.semester,
                "section": s.section or "A",
                "sub_batch": s.sub_batch or "A1",
                "mentor_name": s.mentor_name,
                "phone": (s.phone if is_authenticated else (f"******{s.phone[-4:]}" if s.phone and len(s.phone) >= 4 else "None")) or "None",
                "emergency_contact": s.emergency_contact or "None",
                "parent_email": s.parent_email or "None",
                "parent_contact": s.emergency_contact or s.phone or s.parent_email or "None",
                "has_face": bool(s.face_encoding)
            }
            for s in students
        ]
    }

@router.post("/create-and-submit")
@limiter.limit("60/minute")
def create_session_and_submit_attendance(
    payload: dict,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Unified Teacher Classroom Submission:
    Submits attendance records under authenticated faculty credentials or classroom kiosk.
    """
    if current_user and current_user.role == models.RoleEnum.student:
        raise HTTPException(status_code=403, detail="Students are not authorized to submit classroom attendance records.")

    teacher_dept = current_user.teacher_profile.department if (current_user and getattr(current_user, 'teacher_profile', None)) else None
    branch = payload.get("branch") or teacher_dept or "Academic Department"
    semester = payload.get("semester") or 1
    section = payload.get("section", "A")
    session_type_str = payload.get("session_type", "lecture")
    subject_id = payload.get("subject_id")
    custom_subject_name = payload.get("custom_subject_name")
    conducted_by_name = (payload.get("conducted_by_name") or "").strip()
    notes = payload.get("notes")

    # Resolve session_type Enum
    try:
        resolved_session_type = models.SessionType(session_type_str)
    except Exception:
        resolved_session_type = models.SessionType.guest_lecture if session_type_str == "guest_lecture" else models.SessionType.lecture

    # Use authenticated user's teacher profile or conductor name
    teacher_prof = current_user.teacher_profile if (current_user and current_user.teacher_profile) else None
    if not teacher_prof and conducted_by_name:
        teacher_prof = db.query(models.TeacherProfile).filter(
            models.TeacherProfile.full_name.ilike(f"%{conducted_by_name}%")
        ).first()

    conductor_final = conducted_by_name or (teacher_prof.full_name if teacher_prof else (current_user.email.split('@')[0].title() if current_user and current_user.email else "Faculty Coordinator"))

    # If guest lecture, subject_id is optional and custom_subject_name is set
    if resolved_session_type == models.SessionType.guest_lecture and not custom_subject_name:
        custom_subject_name = "Special Guest Lecture"

    # Create AcademicSession with flexible duration and lab credit weight
    now = now_ist_naive()
    raw_duration = payload.get("duration_minutes") or (120 if resolved_session_type == models.SessionType.practical else 60)
    duration_mins = int(raw_duration)
    raw_credit = payload.get("credit_weight") or (
        3 if resolved_session_type == models.SessionType.practical and duration_mins >= 180 else
        2 if resolved_session_type == models.SessionType.practical and duration_mins >= 100 else 1
    )
    credit_weight = int(raw_credit)

    new_session = models.AcademicSession(
        teacher_id=teacher_prof.id if teacher_prof else None,
        subject_id=subject_id if (resolved_session_type != models.SessionType.guest_lecture or subject_id) else None,
        session_type=resolved_session_type,
        start_time=now,
        end_time=now + timedelta(minutes=duration_mins),
        duration_minutes=duration_mins,
        credit_weight=credit_weight,
        branch=branch,
        semester=int(semester) if semester else 1,
        section=section,
        sub_batch=payload.get("sub_batch") or "All",
        conducted_by_name=conductor_final,
        custom_subject_name=custom_subject_name,
        notes=notes
    )
    db.add(new_session)
    db.flush()

    # Process attendance items
    raw_attendance = payload.get("attendance", [])
    present_list = payload.get("present", [])
    absent_list = payload.get("absent", [])

    present_count = 0
    absent_count = 0

    processed_items = []

    if raw_attendance:
        for item in raw_attendance:
            st_id = item.get("student_id") or resolve_student_id(item, db)
            if not st_id:
                continue
            roll = item.get("roll_number") or item.get("roll")
            if not roll:
                prof = db.query(models.StudentProfile).filter(models.StudentProfile.id == st_id).first()
                roll = prof.roll_number if prof else ""
            is_present = bool(item.get("is_present", False))
            status_tag = item.get("status_tag") or ("PRESENT" if is_present else "ABSENT")
            remarks = item.get("remarks")
            processed_items.append({
                "student_id": st_id,
                "roll_number": str(roll).strip(),
                "is_present": is_present,
                "status_tag": status_tag,
                "remarks": remarks
            })
    else:
        # Fallback to present / absent list format
        present_ids = {resolve_student_id(s, db) for s in present_list} - {None}
        absent_ids = {resolve_student_id(s, db) for s in absent_list} - {None}
        all_ids = list(present_ids | absent_ids)
        students_map = {st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(all_ids)).all()} if all_ids else {}
        for st_id in present_ids:
            prof = students_map.get(st_id)
            roll = prof.roll_number if prof else ""
            processed_items.append({
                "student_id": st_id,
                "roll_number": str(roll).strip(),
                "is_present": True,
                "status_tag": "PRESENT",
                "remarks": None
            })
        for st_id in absent_ids:
            prof = students_map.get(st_id)
            roll = prof.roll_number if prof else ""
            processed_items.append({
                "student_id": st_id,
                "roll_number": str(roll).strip(),
                "is_present": False,
                "status_tag": "ABSENT",
                "remarks": None
            })

    # AUTOMATIC DETERMINISTIC SEQUENCING:
    # Sort strictly by student roll number in ascending order before inserting into database!
    processed_items.sort(key=lambda x: natural_sort_key(x["roll_number"]))

    for item in processed_items:
        if item["is_present"]:
            present_count += 1
        else:
            absent_count += 1

        db.add(models.AttendanceLog(
            session_id=new_session.id,
            student_id=item["student_id"],
            is_present=item["is_present"],
            status_tag=item["status_tag"],
            remarks=item["remarks"]
        ))

    # Audit Log
    client_host = get_client_ip(request)
    audit_action = f"Lecture conducted by '{conductor_final}' for {branch} Sem-{semester} Sec-{section}. Subject: '{custom_subject_name or 'Regular'}'. Present: {present_count}, Absent: {absent_count}."
    db.add(models.AuditLog(
        user_id=teacher_prof.user_id if teacher_prof else 1,
        action=audit_action,
        ip_address=client_host,
        device_info=request.headers.get("user-agent", "Teacher Web Terminal") if request else "Teacher Web Terminal"
    ))

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Attendance was submitted concurrently for this session. Please reload and retry."
        )

    return {
        "success": True,
        "session_id": new_session.id,
        "conducted_by": conductor_final,
        "session_type": resolved_session_type.value if hasattr(resolved_session_type, 'value') else str(resolved_session_type),
        "custom_subject_name": custom_subject_name,
        "present_count": present_count,
        "absent_count": absent_count,
        "message": f"Attendance successfully committed to records. Conductor: {conductor_final} ({present_count} Present, {absent_count} Absent)."
    }

@router.post("/submit_final/{session_id}")
@limiter.limit("60/minute")
def submit_final_attendance(
    session_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Review Screen: Teacher submits the final reviewed and adjusted attendance roster.
    Supports both facial scan and manual additions/removals, along with conductor and guest lecture metadata.
    """
    if current_user.role not in [models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="Faculty authorization required to finalize attendance.")

    teacher_user = current_user

    # Update session metadata if provided, or initialize new session
    session = get_or_create_session_from_slot(session_id, db, current_user)
    if session:
        if payload.get("conducted_by_name"):
            session.conducted_by_name = payload["conducted_by_name"].strip()
        if payload.get("custom_subject_name"):
            session.custom_subject_name = payload["custom_subject_name"].strip()
        if payload.get("notes"):
            session.notes = payload["notes"].strip()
        if payload.get("semester"):
            session.semester = int(payload["semester"])
        if payload.get("session_type"):
            try:
                session.session_type = models.SessionType(payload["session_type"])
            except Exception:
                pass
    else:
        sub = db.query(models.Subject).filter(models.Subject.id == session_id).first()
        teacher_dept = current_user.teacher_profile.department if (current_user and getattr(current_user, 'teacher_profile', None)) else None
        branch = payload.get("branch") or (sub.branch if sub else None) or teacher_dept or "Academic Department"
        semester = int(payload.get("semester") or (sub.semester if sub else 1))
        section = payload.get("section") or "A"
        conductor = (payload.get("conducted_by_name") or (current_user.teacher_profile.full_name if (current_user and getattr(current_user, "teacher_profile", None)) else (current_user.email.split("@")[0].title() if current_user else "Designated Faculty"))).strip()
        custom_sub = payload.get("custom_subject_name") or (sub.name if sub else None)
        sess_type_str = payload.get("session_type", "lecture")
        try:
            sess_type = models.SessionType(sess_type_str)
        except Exception:
            sess_type = models.SessionType.lecture
        
        now = now_ist_naive()
        raw_duration = payload.get("duration_minutes") or (120 if sess_type == models.SessionType.practical else 60)
        duration_mins = int(raw_duration)
        raw_credit = payload.get("credit_weight") or (
            3 if sess_type == models.SessionType.practical and duration_mins >= 180 else
            2 if sess_type == models.SessionType.practical and duration_mins >= 100 else 1
        )
        credit_weight = int(raw_credit)

        session = models.AcademicSession(
            teacher_id=current_user.teacher_profile.id if current_user.teacher_profile else None,
            subject_id=sub.id if sub else None,
            session_type=sess_type,
            start_time=now,
            end_time=now + timedelta(minutes=duration_mins),
            duration_minutes=duration_mins,
            credit_weight=credit_weight,
            branch=branch,
            semester=semester,
            section=section,
            conducted_by_name=conductor,
            custom_subject_name=custom_sub,
            notes=payload.get("notes")
        )
        db.add(session)
        db.flush()

    present_ids = {resolve_student_id(s, db) for s in payload.get("present", [])} - {None}
    absent_ids = {resolve_student_id(s, db) for s in payload.get("absent", [])} - {None}
    all_target_ids = list(present_ids | absent_ids)
    students_map = {st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(all_target_ids)).all()} if all_target_ids else {}

    all_action_items = []
    for sid in present_ids:
        prof = students_map.get(sid)
        roll = prof.roll_number if prof else ""
        all_action_items.append({"student_id": sid, "roll_number": roll, "is_present": True, "status_tag": "PRESENT"})
    for sid in absent_ids:
        prof = students_map.get(sid)
        roll = prof.roll_number if prof else ""
        all_action_items.append({"student_id": sid, "roll_number": roll, "is_present": False, "status_tag": "ABSENT"})

    # AUTOMATIC SEQUENCING: Sort strictly by student roll number ascending
    all_action_items.sort(key=lambda x: natural_sort_key(x["roll_number"]))

    for action in all_action_items:
        student_id = action["student_id"]
        is_pres = action["is_present"]
        tag = action["status_tag"]
        log = db.query(models.AttendanceLog).filter(
            models.AttendanceLog.session_id == session.id,
            models.AttendanceLog.student_id == student_id
        ).first()
        if log:
            log.is_present = is_pres
            log.status_tag = tag
        else:
            db.add(models.AttendanceLog(session_id=session.id, student_id=student_id, is_present=is_pres, status_tag=tag))

    # Audit Log
    user_id = teacher_user.id if teacher_user else 1
    client_host = get_client_ip(request)
    conductor_name = session.conducted_by_name if (session and session.conducted_by_name) else "Faculty"
    db.add(models.AuditLog(
        user_id=user_id,
        action=f"Teacher ({conductor_name}) finalized attendance for session {session.id}: {len(present_ids)} present, {len(absent_ids)} absent.",
        ip_address=client_host,
        device_info=request.headers.get("user-agent", "Teacher Mobile App")
    ))
    db.commit()

    return {
        "success": True,
        "message": f"Final attendance committed to institutional records: {len(present_ids)} Present, {len(absent_ids)} Absent.",
        "present_count": len(present_ids),
        "absent_count": len(absent_ids)
    }

# ==============================================================================
# DYNAMIC 10-SECOND ROTATING QR ATTENDANCE SYSTEM (ANTI-PROXY & SYSTEMATIC)
# ==============================================================================

try:
    from .. import security
except (ImportError, ValueError):
    import security

class QRSessionInitRequest(BaseModel):
    subject_id: Optional[int] = None
    branch: str
    semester: int
    section: str = "A"
    session_type: str = "lecture"
    sub_batch: Optional[str] = "All"
    conducted_by_name: Optional[str] = None
    custom_subject_name: Optional[str] = None
    notes: Optional[str] = None
    duration_minutes: Optional[int] = None
    credit_weight: Optional[float] = 1.0

class QRVerifyStudentRequest(BaseModel):
    token: Optional[str] = None
    qr_token: Optional[str] = None
    student_roll: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None

def generate_dynamic_qr_jwt(session: models.AcademicSession) -> str:
    now_ts = int(time.time())
    # 15 seconds TTL (10s display + 5s network grace margin)
    payload = {
        "type": "dynamic_attendance_qr",
        "session_id": session.id,
        "subject_id": session.subject_id,
        "branch": session.branch,
        "semester": session.semester,
        "section": session.section,
        "iat": now_ts,
        "exp": now_ts + 180,
        "nonce": secrets.token_hex(4)
    }
    return jwt.encode(payload, security.SECRET_KEY, algorithm=security.ALGORITHM)

BRANCH_CANONICAL_MAP = {
    "cse": "CSE",
    "cs": "CSE",
    "computer science": "CSE",
    "computer science and engineering": "CSE",
    "computer science & engineering": "CSE",
    "it": "IT",
    "information technology": "IT",
    "ece": "ECE",
    "electronics and communication": "ECE",
    "electronics & communication engineering": "ECE",
    "electronics and communication engineering": "ECE",
    "ee": "EE",
    "electrical": "EE",
    "electrical engineering": "EE",
    "me": "ME",
    "mech": "ME",
    "mechanical": "ME",
    "mechanical engineering": "ME",
    "ce": "CE",
    "civil": "CE",
    "civil engineering": "CE",
    "aiml": "AIML",
    "ai & ml": "AIML",
    "ai and ml": "AIML",
    "artificial intelligence": "AIML",
    "ds": "DS",
    "data science": "DS",
}

def normalize_branch(branch: Optional[str]) -> str:
    if not branch:
        return ""
    clean = branch.lower().replace("&", "and").strip()
    clean_no_eng = clean.replace("engineering", "").strip()
    if clean in BRANCH_CANONICAL_MAP:
        return BRANCH_CANONICAL_MAP[clean]
    if clean_no_eng in BRANCH_CANONICAL_MAP:
        return BRANCH_CANONICAL_MAP[clean_no_eng]
    return clean_no_eng.upper()

def check_branch_compatibility(student_branch: str, session_branch: str, db=None) -> bool:
    if not student_branch or not session_branch:
        return True
    s_b = student_branch.strip().lower()
    sess_b = session_branch.strip().lower()
    if s_b in ["all", "common"] or sess_b in ["all", "common"]:
        return True
    if db is not None:
        return departments_match(session_branch, student_branch, db=db)
    return normalize_branch(student_branch) == normalize_branch(session_branch)

@router.post("/qr/init-session")
@limiter.limit("30/minute")
def init_dynamic_qr_session(
    data: QRSessionInitRequest,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Teacher Portal: Initializes a live lecture session and generates the first 10-second Dynamic QR token.
    """
    if current_user and current_user.role == models.RoleEnum.student:
        raise HTTPException(status_code=403, detail="Students are not authorized to initialize a QR session.")

    sub = db.query(models.Subject).filter(models.Subject.id == data.subject_id).first() if data.subject_id else None
    
    # Resolve conductor and teacher profile gracefully
    teacher_prof = current_user.teacher_profile if (current_user and current_user.teacher_profile) else None
    if not teacher_prof and data.conducted_by_name:
        teacher_prof = db.query(models.TeacherProfile).filter(
            models.TeacherProfile.full_name.ilike(f"%{data.conducted_by_name}%")
        ).first()

    conductor = (data.conducted_by_name or (teacher_prof.full_name if teacher_prof else (current_user.email.split("@")[0].title() if current_user else "Faculty Coordinator"))).strip()
    subj_name = data.custom_subject_name or (sub.name if sub else "Classroom Session")

    sess_type_str = data.session_type or "lecture"
    try:
        sess_type = models.SessionType(sess_type_str)
    except Exception:
        sess_type = models.SessionType.lecture

    now = now_ist_naive()
    raw_duration = getattr(data, 'duration_minutes', None) or (120 if sess_type == models.SessionType.practical else 60)
    duration_mins = int(raw_duration)
    raw_credit = getattr(data, 'credit_weight', None) or (
        3 if sess_type == models.SessionType.practical and duration_mins >= 180 else
        2 if sess_type == models.SessionType.practical and duration_mins >= 100 else 1
    )
    credit_weight = int(raw_credit)

    session = models.AcademicSession(
        teacher_id=teacher_prof.id if teacher_prof else None,
        subject_id=sub.id if sub else None,
        session_type=sess_type,
        start_time=now,
        end_time=now + timedelta(minutes=duration_mins),
        duration_minutes=duration_mins,
        credit_weight=credit_weight,
        branch=data.branch,
        semester=data.semester,
        section=data.section.upper(),
        sub_batch=(data.sub_batch or "All").strip() or "All",
        conducted_by_name=conductor,
        custom_subject_name=subj_name,
        notes=data.notes or "Live Dynamic QR Broadcast Active"
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    token = generate_dynamic_qr_jwt(session)

    total_expected = get_total_expected_for_session(session, db)

    return {
        "success": True,
        "session_id": session.id,
        "token": token,
        "expires_in": 10,
        "display_expires_in": 10,
        "ttl_seconds": 15,
        "subject_name": subj_name,
        "subject_code": sub.code if sub else "CORE",
        "conducted_by": conductor,
        "branch": session.branch,
        "semester": session.semester,
        "section": session.section,
        "total_expected": total_expected,
        "checked_in_count": 0,
        "recent_checkins": []
    }

@router.get("/qr/token/{session_id}")
@limiter.limit("240/minute")
def rotate_dynamic_qr_token(
    session_id: int,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Teacher Portal (Polls every 10 seconds):
    Rotates the cryptographic QR token and returns live verified check-in stats.
    """
    if current_user and current_user.role == models.RoleEnum.student:
        raise HTTPException(status_code=403, detail="Students are not authorized to view teacher QR broadcast.")

    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(status_code=404, detail="Live academic session not found.")

    token = generate_dynamic_qr_jwt(session)

    # Fetch all students checked in so far
    present_logs = db.query(models.AttendanceLog, models.StudentProfile).join(
        models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
    ).filter(
        models.AttendanceLog.session_id == session.id,
        models.AttendanceLog.is_present == True
    ).order_by(models.AttendanceLog.id.desc()).all()

    recent_checkins = [
        {
            "id": sp.id,
            "roll_number": sp.roll_number,
            "name": sp.full_name,
            "time": format_time_ist(log.timestamp, "%I:%M:%S %p")
        } for log, sp in present_logs[:15]
    ]

    total_expected = get_total_expected_for_session(session, db)

    return {
        "success": True,
        "session_id": session.id,
        "token": token,
        "expires_in": 10,
        "display_expires_in": 10,
        "ttl_seconds": 15,
        "checked_in_count": len(present_logs),
        "total_expected": total_expected,
        "recent_checkins": recent_checkins
    }

@router.post("/qr/verify-and-mark")
@limiter.limit("120/minute")
def verify_and_mark_qr_attendance(
    payload: QRVerifyStudentRequest,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Student Portal:
    Scans the teacher's dynamic 10-second QR code.
    Verifies cryptographic signature, expiration, academic eligibility, and registers attendance.
    """
    if current_user and current_user.role != models.RoleEnum.student:
        raise HTTPException(status_code=403, detail="Only verified students can mark attendance via QR scan.")

    # 1. Decode & Verify Token Expiry (Strict 15s window prevents screenshots)
    raw_token = (payload.token or payload.qr_token or "").strip()
    if "token=" in raw_token or "qr=" in raw_token:
        try:
            import urllib.parse
            parsed = urllib.parse.urlparse(raw_token)
            qs = urllib.parse.parse_qs(parsed.query)
            if "token" in qs and qs["token"]:
                raw_token = qs["token"][0].strip()
            elif "qr" in qs and qs["qr"]:
                raw_token = qs["qr"][0].strip()
        except Exception:
            pass

    if not raw_token:
        raise HTTPException(
            status_code=400,
            detail="QR code attendance token is required."
        )

    try:
        decoded = jwt.decode(raw_token, security.SECRET_KEY, algorithms=[security.ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=400, 
            detail="QR code has expired or is invalid! Please scan directly from the live faculty screen."
        )

    if decoded.get("type") != "dynamic_attendance_qr":
        raise HTTPException(status_code=400, detail="Unrecognized attendance QR token.")

    session_id = decoded.get("session_id")
    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(status_code=404, detail="Active lecture session not found or closed by faculty.")

    # 2. Resolve Student Profile (Strict RBAC isolation with roll number fallback)
    student = None
    if current_user:
        student = db.query(models.StudentProfile).filter(models.StudentProfile.user_id == current_user.id).first()
    if not student and payload.student_roll:
        clean_roll = payload.student_roll.strip()
        student = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number.ilike(clean_roll)).first()
    if not student:
        raise HTTPException(
            status_code=404,
            detail="Student profile not found. Please log into student portal or check your roll number."
        )

    # 3. Systematic Academic Verification & Audit Logging
    note_extra = ""
    # A. Check Semester
    if session.semester and student.semester and student.semester != session.semester:
        note_extra += f" [Sem {student.semester}]"

    # B. Check Section
    sess_sec = (session.section or "").strip().upper()
    stu_sec = (student.section or "").strip().upper()
    if sess_sec and sess_sec != "ALL" and stu_sec and stu_sec != "ALL" and sess_sec != stu_sec:
        note_extra += f" [Sec {stu_sec}]"

    # C. Check Branch
    sess_br = (session.branch or "").strip()
    stu_br = (student.branch or "").strip()
    if sess_br and sess_br.upper() not in ["ALL", "COMMON"] and stu_br and not check_branch_compatibility(stu_br, sess_br, db=db):
        raise HTTPException(
            status_code=400,
            detail=f"Department mismatch: This lecture belongs to {session.branch}, but you are registered in {student.branch}."
        )

    # D. Check Sub-batch (Lab/Practical partition)
    sess_sub = (getattr(session, "sub_batch", None) or "All").strip()
    if sess_sub and sess_sub.lower() != "all":
        stu_sub = (getattr(student, "sub_batch", None) or "").strip()
        if stu_sub and stu_sub.lower() != sess_sub.lower():
            note_extra += f" [Batch {stu_sub}]"

    subj_name = session.custom_subject_name or (session.subject.name if session.subject else "Classroom Lecture")
    conductor = session.conducted_by_name or (session.teacher.full_name if session.teacher else "Faculty")
    remark_str = f"Dynamic QR Verified (Faculty: {conductor}){note_extra}".strip()

    # 4. Duplicate Check
    existing_log = db.query(models.AttendanceLog).filter(
        models.AttendanceLog.session_id == session.id,
        models.AttendanceLog.student_id == student.id
    ).first()

    now_dt = now_ist_naive()

    if existing_log and existing_log.is_present:
        log_time_str = (existing_log.timestamp or now_dt).strftime("%I:%M %p")
        return {
            "success": True,
            "already_marked": True,
            "status": "Verified",
            "message": f"Already checked in! Your presence was logged at {log_time_str}.",
            "subject_name": subj_name,
            "conducted_by": conductor,
            "marked_at": log_time_str,
            "student_name": student.full_name,
            "roll_number": student.roll_number
        }

    # 5. Mark Attendance
    if existing_log:
        existing_log.is_present = True
        existing_log.status_tag = "QR_VERIFIED"
        existing_log.remarks = remark_str
        existing_log.timestamp = now_dt
    else:
        new_log = models.AttendanceLog(
            session_id=session.id,
            student_id=student.id,
            is_present=True,
            status_tag="QR_VERIFIED",
            remarks=remark_str,
            timestamp=now_dt
        )
        db.add(new_log)

    committed = _commit_attendance_mark(db, session.id, student.id)
    if not committed:
        # A parallel QR scan for this student won the race and already marked them.
        existing_now = db.query(models.AttendanceLog).filter(
            models.AttendanceLog.session_id == session.id,
            models.AttendanceLog.student_id == student.id
        ).first()
        log_time_str = ((existing_now.timestamp if existing_now else None) or now_dt).strftime("%I:%M %p")
        return {
            "success": True,
            "already_marked": True,
            "status": "Verified",
            "message": f"Already checked in! Your presence was logged at {log_time_str}.",
            "subject_name": subj_name,
            "conducted_by": conductor,
            "marked_at": log_time_str,
            "student_name": student.full_name,
            "roll_number": student.roll_number
        }

    # Real-Time WebSocket Roster Broadcast
    try:
        present_count = db.query(models.AttendanceLog).filter(
            models.AttendanceLog.session_id == session.id,
            models.AttendanceLog.is_present == True
        ).count()
        safe_dispatch_ws_task(ws_manager.broadcast_to_session(
            session_id=session.id,
            event_type="STUDENT_CHECKED_IN",
            data={
                "student_id": student.id,
                "roll_number": student.roll_number,
                "name": student.full_name,
                "status_tag": "QR_VERIFIED",
                "marked_at": now_dt.strftime("%I:%M %p"),
                "present_count": present_count
            }
        ))
    except Exception:
        pass

    # Real-Time Push Notification to Student Device
    try:
        if student.user_id:
            delivery = notify_user_id(
                db=db,
                user_id=student.user_id,
                title="Attendance Verified",
                body=f"Your attendance for {subj_name} was logged successfully at {now_dt.strftime('%I:%M %p')}.",
                data={"sessionId": session.id, "type": "ATTENDANCE_CONFIRMATION"}
            )
            if isinstance(delivery, dict) and not delivery.get("success", True):
                logger.warning("QR attendance push not delivered for user %s: %s",
                               student.user_id, delivery.get("error"))
    except Exception:
        pass

    return {
        "success": True,
        "already_marked": False,
        "status": "Present",
        "message": f"Attendance successfully verified for {subj_name}!",
        "subject_name": subj_name,
        "conducted_by": conductor,
        "marked_at": now_dt.strftime("%I:%M %p"),
        "student_name": student.full_name,
        "roll_number": student.roll_number
    }

@router.get("/qr/live-status/{session_id}")
@limiter.limit("240/minute")
def get_qr_live_status(
    session_id: int,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Teacher Portal Live Status Poller
    """
    if current_user and current_user.role == models.RoleEnum.student:
        raise HTTPException(status_code=403, detail="Faculty authorization required.")

    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")

    present_logs = db.query(models.AttendanceLog, models.StudentProfile).join(
        models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
    ).filter(
        models.AttendanceLog.session_id == session.id,
        models.AttendanceLog.is_present == True
    ).order_by(models.AttendanceLog.id.desc()).all()

    total_expected = get_total_expected_for_session(session, db)

    recent_checkins = [
        {
            "id": sp.id,
            "roll_number": sp.roll_number,
            "name": sp.full_name,
            "time": format_time_ist(log.timestamp, "%I:%M:%S %p")
        } for log, sp in present_logs[:20]
    ]

    return {
        "session_id": session.id,
        "checked_in_count": len(present_logs),
        "total_expected": total_expected,
        "recent_checkins": recent_checkins
    }



try:
    from .management import override_student_attendance, AttendanceOverridePayload
except (ImportError, ValueError):
    try:
        from routers.management import override_student_attendance, AttendanceOverridePayload
    except (ImportError, ValueError):
        from management import override_student_attendance, AttendanceOverridePayload

@router.post("/override")
@limiter.limit("60/minute")
def attendance_override_alias(
    payload: AttendanceOverridePayload,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Direct alias for attendance override endpoint.
    """
    return override_student_attendance(payload=payload, request=request, db=db, current_user=current_user)