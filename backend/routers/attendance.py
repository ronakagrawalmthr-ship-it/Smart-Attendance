import secrets
import time
import asyncio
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
    import models, database, security
    from services.biometrics import compare_group_faces_with_scores, verify_liveness, read_and_validate_image_upload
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
        from services.websocket_manager import ws_manager
    except (ImportError, ValueError):
        from backend.services.websocket_manager import ws_manager
    try:
        from services.push_notification_service import notify_user_id
    except (ImportError, ValueError):
        from backend.services.push_notification_service import notify_user_id

from typing import Optional, Dict, Any
import jwt
from jwt import InvalidTokenError as JWTError
try:
    from .. import security
except (ImportError, ValueError):
    import security
from .auth import get_current_user, get_current_user_optional
try:
    from ..limiter import limiter, get_client_ip
except (ImportError, ValueError):
    from limiter import limiter, get_client_ip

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
            (models.StudentProfile.section == session.section) | (models.StudentProfile.section == None)  # noqa: E711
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
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        try:
            coro.close()
        except Exception:
            pass
        return None
    task = loop.create_task(coro)
    def _done_handler(t):
        try:
            t.result()
        except asyncio.CancelledError:
            pass
        except Exception:
            pass
    task.add_done_callback(_done_handler)
    return task

router = APIRouter(
    prefix="/attendance",
    tags=["Teacher Mobile Kiosk"]
)


def _verify_session_staff_scope(
    session: models.AcademicSession,
    current_user: models.User,
    db: Session,
) -> None:
    """Verify staff caller is admin, matching-department HOD, or authorized/proxy faculty for the session."""
    if current_user.role == models.RoleEnum.admin:
        return
    if current_user.role == models.RoleEnum.hod:
        hod_dept = current_user.teacher_profile.department if getattr(current_user, "teacher_profile", None) else None
        if not hod_dept or not check_branch_compatibility(hod_dept, session.branch or "", db=db):
            raise HTTPException(status_code=403, detail="Department scope mismatch for this session.")
        return
    if current_user.role == models.RoleEnum.teacher:
        is_owner = bool(session.teacher and session.teacher.user_id == current_user.id)
        if is_owner:
            return
        t_prof = getattr(current_user, "teacher_profile", None)
        if t_prof and session.subject_id:
            proxy_exists = db.query(models.ProxyAssignment.id).filter(
                models.ProxyAssignment.proxy_teacher_id == t_prof.id,
                models.ProxyAssignment.subject_id == session.subject_id,
                models.ProxyAssignment.date == today_ist_str(),
                models.ProxyAssignment.status == "Active",
            ).first()
            if proxy_exists:
                return
        if session.teacher_id is None and t_prof and check_branch_compatibility(t_prof.department or "", session.branch or "", db=db):
            return
        raise HTTPException(status_code=403, detail="Not authorized to conduct or modify attendance for this session.")
    raise HTTPException(status_code=403, detail="Faculty authorization required.")


def get_or_create_session_from_slot(
    session_id: int,
    db: Session,
    current_user: Optional[models.User] = None,
    prefer_slot: bool = False,
) -> Optional[models.AcademicSession]:
    """
    Canonical helper for resolving live academic session or initializing it from a timetable slot.
    When prefer_slot=True, inspects TimetableSlot first so slot IDs never collide with unrelated AcademicSession IDs.
    """
    if not prefer_slot:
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
            existing_q = existing_q.filter(models.AcademicSession.subject_id == None)  # noqa: E711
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
            try:
                db.commit()
                db.refresh(session)
            except IntegrityError:
                db.rollback()
                session = existing_q.order_by(models.AcademicSession.id.desc()).first()
        return session
    if prefer_slot:
        return db.query(models.AcademicSession).filter(models.AcademicSession.id == session_id).first()
    return None


@router.post("/scan/{session_id}")
@limiter.limit("120/minute")
async def process_classroom_scan(
    session_id: int,
    request: Request,
    is_slot: bool = Query(False),
    image: UploadFile = File(...),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher / HOD / Admin Classroom Photo Scan endpoint.
    Verifies biometric consent, detects faces, and matches against enrolled class roster.
    """
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(status_code=403, detail="Only faculty, HOD, or admin can perform classroom scans.")

    session = get_or_create_session_from_slot(session_id, db, current_user, prefer_slot=is_slot)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")

    _verify_session_staff_scope(session, current_user, db)

    students_query = get_session_roster_query(session, db).order_by(models.StudentProfile.roll_number.asc()).all()
    students = sorted(students_query, key=lambda s: natural_sort_key(s.roll_number))

    known_vectors = {}
    for student in students:
        if student.face_encoding and getattr(student, "biometric_consent", False):
            try:
                raw_json = security.decrypt_biometric_vector(student.face_encoding)
                if raw_json:
                    known_vectors[student.roll_number] = json.loads(raw_json)
            except Exception:
                pass

    if not known_vectors:
        return {"message": "No registered consenting biometric profiles found for this class.", "present_roll_numbers": []}

    image_bytes = await read_and_validate_image_upload(image)

    # Reject obvious static/single-face spoof attempts if only 1 giant face is presented or glare/monochrome fails,
    # and run CV matching on worker thread so event loop never blocks.
    matched_scores = await asyncio.to_thread(compare_group_faces_with_scores, image_bytes, known_vectors)
    present_roll_numbers = sorted(matched_scores.keys(), key=natural_sort_key)

    existing_logs_map = {
        log.student_id: log
        for log in db.query(models.AttendanceLog).filter(models.AttendanceLog.session_id == session.id).all()
    }

    for student in students:
        roll = student.roll_number
        is_present = roll in matched_scores
        confidence = matched_scores.get(roll, None)
        existing_log = existing_logs_map.get(student.id)

        if existing_log:
            if not existing_log.is_present and is_present:
                existing_log.is_present = True
                existing_log.status_tag = "FACE_SCAN"
                if confidence is not None:
                    existing_log.confidence_score = confidence
        else:
            db.add(models.AttendanceLog(
                session_id=session.id,
                student_id=student.id,
                is_present=is_present,
                status_tag="FACE_SCAN" if is_present else "ABSENT",
                confidence_score=confidence
            ))

    audit = models.AuditLog(
        user_id=current_user.id,
        action=f"Submitted attendance scan for session {session.id}. {len(present_roll_numbers)} marked present.",
        ip_address=get_client_ip(request),
        device_info=request.headers.get("user-agent")
    )
    db.add(audit)

    try:
        db.commit()
    except IntegrityError:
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
    is_slot: bool = Query(False),
    image: UploadFile = File(...),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher Mobile Kiosk: Single Student Walk-Up & Anti-Spoofing Scan.
    Verifies liveness, matches face with real match confidence, and prevents duplicate scans.
    """
    if current_user.role not in [models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="Faculty authorization required for classroom biometric verification.")

    session = get_or_create_session_from_slot(session_id, db, current_user, prefer_slot=is_slot)
    if not session:
        raise HTTPException(
            status_code=404,
            detail=f"Academic session {session_id} not found. Please select or launch a valid active classroom session."
        )

    _verify_session_staff_scope(session, current_user, db)

    image_bytes = await read_and_validate_image_upload(image)

    # 1. Anti-Spoofing Liveness Verification (offloaded off event loop)
    liveness_result = await asyncio.to_thread(verify_liveness, image_bytes)
    if not liveness_result["is_live"]:
        return {
            "success": False,
            "error": liveness_result.get("reason") or "Liveness check failed. Please ensure a live person is in front of the camera.",
            "liveness": liveness_result
        }
    if int(liveness_result.get("faces_found") or 0) > 1:
        return {
            "success": False,
            "error": "Multiple faces detected in walk-up frame. Please scan one student at a time.",
            "liveness": liveness_result
        }

    # 2. Get consenting registered students scoped to the active session
    students = get_session_roster_query(session, db).all()

    known_vectors = {}
    student_map = {}
    for student in students:
        if student.face_encoding and getattr(student, "biometric_consent", False):
            try:
                raw_json = security.decrypt_biometric_vector(student.face_encoding)
                if raw_json:
                    known_vectors[student.roll_number] = json.loads(raw_json)
                    student_map[student.roll_number] = student
            except Exception:
                pass

    if not known_vectors:
        return {"success": False, "error": "No consenting student biometric profiles enrolled for this class."}

    # 3. Match face against class enrollment (offloaded off event loop)
    matched_scores = await asyncio.to_thread(compare_group_faces_with_scores, image_bytes, known_vectors)
    if not matched_scores:
        return {"success": False, "error": "Face not recognized in enrolled class roster."}

    matched_roll, match_confidence = max(matched_scores.items(), key=lambda kv: kv[1])
    matched_student = student_map[matched_roll]

    # 4. Check for duplicate and record Attendance Log immediately
    target_session_id = session.id
    existing_log = db.query(models.AttendanceLog).filter(
        models.AttendanceLog.session_id == target_session_id,
        models.AttendanceLog.student_id == matched_student.id,
        models.AttendanceLog.is_present == True  # noqa: E712
    ).first()

    is_duplicate = existing_log is not None

    if not is_duplicate:
        log = models.AttendanceLog(
            session_id=target_session_id,
            student_id=matched_student.id,
            is_present=True,
            status_tag="PRESENT",
            confidence_score=match_confidence,
            timestamp=now_ist_naive()
        )
        db.add(log)
        committed = _commit_attendance_mark(db, target_session_id, matched_student.id)
        if not committed:
            is_duplicate = True
        else:
            try:
                present_count = db.query(models.AttendanceLog).filter(
                    models.AttendanceLog.session_id == target_session_id,
                    models.AttendanceLog.is_present == True  # noqa: E712
                ).count()
                safe_dispatch_ws_task(ws_manager.broadcast_to_session(
                    session_id=target_session_id,
                    event_type="STUDENT_CHECKED_IN",
                    data={
                        "student_id": matched_student.id,
                        "roll_number": matched_student.roll_number,
                        "name": matched_student.full_name,
                        "status_tag": "FACE_RECOGNIZED",
                        "confidence": match_confidence,
                        "marked_at": format_time_ist(),
                        "present_count": present_count
                    }
                ))
            except Exception:
                pass

    return {
        "success": True,
        "is_duplicate": is_duplicate,
        "confidence": match_confidence,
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
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Returns student roster for the selected class/section/sub-batch for attendance marking.
    Strictly scoped to authenticated faculty, HODs (their department), or Admin.
    """
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff authorization required to view the class roster."
        )

    # Normalize parameters safely against Query object types
    clean_branch = branch if isinstance(branch, str) else None
    clean_section = section if isinstance(section, str) else None
    clean_sub_batch = sub_batch if isinstance(sub_batch, str) else None

    if current_user.role in (models.RoleEnum.hod, models.RoleEnum.teacher):
        staff_dept = current_user.teacher_profile.department if getattr(current_user, "teacher_profile", None) else None
        if current_user.role == models.RoleEnum.hod:
            if not staff_dept:
                raise HTTPException(status_code=403, detail="HOD department assignment required.")
            if not clean_branch or clean_branch.lower() == "all":
                clean_branch = staff_dept
            elif not check_branch_compatibility(staff_dept, clean_branch.strip(), db=db):
                raise HTTPException(status_code=403, detail="Cannot view students outside your assigned department.")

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
                "phone": s.phone or "None",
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
    current_user: models.User = Depends(get_current_user)
):
    """
    Unified Teacher Classroom Submission:
    Requires authenticated teacher/HOD/admin credentials; finalizes an existing live session
    when session_id is supplied or creates a new AcademicSession atomically.
    """
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(status_code=403, detail="Faculty authorization required to submit classroom attendance records.")

    teacher_dept = current_user.teacher_profile.department if getattr(current_user, 'teacher_profile', None) else None
    branch = payload.get("branch") or teacher_dept or "Academic Department"
    try:
        semester = int(payload.get("semester") or 1)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid semester value.") from None
    section = str(payload.get("section") or "A")
    session_type_str = payload.get("session_type", "lecture")
    subject_id = payload.get("subject_id")
    custom_subject_name = payload.get("custom_subject_name")
    conducted_by_name = (payload.get("conducted_by_name") or "").strip()
    notes = payload.get("notes")

    try:
        resolved_session_type = models.SessionType(session_type_str)
    except Exception:
        resolved_session_type = models.SessionType.guest_lecture if session_type_str == "guest_lecture" else models.SessionType.lecture

    teacher_prof = current_user.teacher_profile if current_user.teacher_profile else None
    if not teacher_prof and conducted_by_name:
        teacher_prof = db.query(models.TeacherProfile).filter(
            models.TeacherProfile.full_name.ilike(f"%{conducted_by_name}%")
        ).first()

    conductor_final = conducted_by_name or (teacher_prof.full_name if teacher_prof else current_user.email.split('@')[0].title())

    if resolved_session_type == models.SessionType.guest_lecture and not custom_subject_name:
        custom_subject_name = "Special Guest Lecture"

    now = now_ist_naive()
    try:
        raw_duration = payload.get("duration_minutes") or (120 if resolved_session_type == models.SessionType.practical else 60)
        duration_mins = max(15, min(480, int(raw_duration)))
        raw_credit = payload.get("credit_weight") or (
            3 if resolved_session_type == models.SessionType.practical and duration_mins >= 180 else
            2 if resolved_session_type == models.SessionType.practical and duration_mins >= 100 else 1
        )
        credit_weight = max(1, min(6, int(raw_credit)))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid duration_minutes or credit_weight value.") from None

    existing_sess_id = payload.get("session_id")
    new_session = None
    if existing_sess_id:
        try:
            new_session = db.query(models.AcademicSession).filter(models.AcademicSession.id == int(existing_sess_id)).first()
            if new_session:
                _verify_session_staff_scope(new_session, current_user, db)
                new_session.conducted_by_name = conductor_final
                if custom_subject_name:
                    new_session.custom_subject_name = custom_subject_name
                if notes:
                    new_session.notes = notes
        except (TypeError, ValueError):
            new_session = None

    if new_session is None:
        new_session = models.AcademicSession(
            teacher_id=teacher_prof.id if teacher_prof else None,
            subject_id=subject_id if (resolved_session_type != models.SessionType.guest_lecture or subject_id) else None,
            session_type=resolved_session_type,
            start_time=now,
            end_time=now + timedelta(minutes=duration_mins),
            duration_minutes=duration_mins,
            credit_weight=credit_weight,
            branch=branch,
            semester=semester,
            section=section,
            sub_batch=payload.get("sub_batch") or "All",
            conducted_by_name=conductor_final,
            custom_subject_name=custom_subject_name,
            notes=notes
        )
        db.add(new_session)
        db.flush()

    raw_attendance = payload.get("attendance", [])
    present_list = payload.get("present", [])
    absent_list = payload.get("absent", [])

    present_count = 0
    absent_count = 0
    processed_by_sid: Dict[int, Dict[str, Any]] = {}

    if raw_attendance:
        candidate_ids = [item.get("student_id") for item in raw_attendance if item.get("student_id")]
        prefetched_students = {
            st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(candidate_ids)).all()
        } if candidate_ids else {}
        for item in raw_attendance:
            st_id = item.get("student_id") or resolve_student_id(item, db)
            if not st_id:
                continue
            roll = item.get("roll_number") or item.get("roll")
            if not roll:
                prof = prefetched_students.get(st_id) or db.query(models.StudentProfile).filter(models.StudentProfile.id == st_id).first()
                roll = prof.roll_number if prof else ""
            is_present = bool(item.get("is_present", False))
            status_tag = item.get("status_tag") or ("PRESENT" if is_present else "ABSENT")
            remarks = item.get("remarks")
            processed_by_sid[st_id] = {
                "student_id": st_id,
                "roll_number": str(roll).strip(),
                "is_present": is_present,
                "status_tag": status_tag,
                "remarks": remarks
            }
    else:
        present_ids = {resolve_student_id(s, db) for s in present_list} - {None}
        absent_ids = ({resolve_student_id(s, db) for s in absent_list} - {None}) - present_ids
        all_ids = list(present_ids | absent_ids)
        students_map = {st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(all_ids)).all()} if all_ids else {}
        for st_id in present_ids:
            prof = students_map.get(st_id)
            processed_by_sid[st_id] = {
                "student_id": st_id,
                "roll_number": str(prof.roll_number).strip() if prof else "",
                "is_present": True,
                "status_tag": "PRESENT",
                "remarks": None
            }
        for st_id in absent_ids:
            prof = students_map.get(st_id)
            processed_by_sid[st_id] = {
                "student_id": st_id,
                "roll_number": str(prof.roll_number).strip() if prof else "",
                "is_present": False,
                "status_tag": "ABSENT",
                "remarks": None
            }

    processed_items = sorted(processed_by_sid.values(), key=lambda x: natural_sort_key(x["roll_number"]))

    existing_logs_map = {
        lg.student_id: lg for lg in db.query(models.AttendanceLog).filter(
            models.AttendanceLog.session_id == new_session.id
        ).all()
    }

    for item in processed_items:
        if item["is_present"]:
            present_count += 1
        else:
            absent_count += 1

        ex_log = existing_logs_map.get(item["student_id"])
        if ex_log:
            ex_log.is_present = item["is_present"]
            ex_log.status_tag = item["status_tag"]
            if item["remarks"] is not None:
                ex_log.remarks = item["remarks"]
        else:
            db.add(models.AttendanceLog(
                session_id=new_session.id,
                student_id=item["student_id"],
                is_present=item["is_present"],
                status_tag=item["status_tag"],
                remarks=item["remarks"]
            ))

    client_host = get_client_ip(request)
    audit_action = f"Lecture conducted by '{conductor_final}' for {branch} Sem-{semester} Sec-{section}. Subject: '{custom_subject_name or 'Regular'}'. Present: {present_count}, Absent: {absent_count}."
    db.add(models.AuditLog(
        user_id=current_user.id,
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
        ) from None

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
    is_slot: bool = Query(False),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Review Screen: Teacher submits the final reviewed and adjusted attendance roster.
    """
    if current_user.role not in [models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="Faculty authorization required to finalize attendance.")

    teacher_user = current_user
    session = get_or_create_session_from_slot(session_id, db, current_user, prefer_slot=is_slot)
    if session:
        _verify_session_staff_scope(session, current_user, db)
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
        teacher_dept = current_user.teacher_profile.department if getattr(current_user, 'teacher_profile', None) else None
        branch = payload.get("branch") or (sub.branch if sub else None) or teacher_dept or "Academic Department"
        semester = int(payload.get("semester") or (sub.semester if sub else 1))
        section = payload.get("section") or "A"
        conductor = (payload.get("conducted_by_name") or (current_user.teacher_profile.full_name if getattr(current_user, "teacher_profile", None) else current_user.email.split("@")[0].title())).strip()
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
    absent_ids = ({resolve_student_id(s, db) for s in payload.get("absent", [])} - {None}) - present_ids
    all_target_ids = list(present_ids | absent_ids)
    students_map = {st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(all_target_ids)).all()} if all_target_ids else {}

    all_action_items = []
    for sid in present_ids:
        prof = students_map.get(sid)
        all_action_items.append({"student_id": sid, "roll_number": prof.roll_number if prof else "", "is_present": True, "status_tag": "PRESENT"})
    for sid in absent_ids:
        prof = students_map.get(sid)
        all_action_items.append({"student_id": sid, "roll_number": prof.roll_number if prof else "", "is_present": False, "status_tag": "ABSENT"})

    all_action_items.sort(key=lambda x: natural_sort_key(x["roll_number"]))

    existing_logs_map = {
        lg.student_id: lg for lg in db.query(models.AttendanceLog).filter(
            models.AttendanceLog.session_id == session.id
        ).all()
    }

    for action in all_action_items:
        student_id = action["student_id"]
        log = existing_logs_map.get(student_id)
        if log:
            log.is_present = action["is_present"]
            log.status_tag = action["status_tag"]
        else:
            db.add(models.AttendanceLog(
                session_id=session.id,
                student_id=student_id,
                is_present=action["is_present"],
                status_tag=action["status_tag"]
            ))

    user_id = teacher_user.id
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
        "session_id": session.id,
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
    lat: Optional[float] = None
    lng: Optional[float] = None
    geofence_radius_m: Optional[int] = 150

class QRVerifyStudentRequest(BaseModel):
    token: Optional[str] = None
    qr_token: Optional[str] = None
    student_roll: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    device_id: Optional[str] = None


def _haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    import math
    r_earth = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return r_earth * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


_QR_GEOFENCE_CACHE: Dict[int, Dict[str, Any]] = {}


def _set_qr_geofence(session_id: int, lat: Optional[float], lng: Optional[float], radius_m: Optional[int], db: Session, user_id: Optional[int] = None) -> None:
    if lat is None or lng is None:
        return
    geo = {
        "lat": round(float(lat), 6),
        "lng": round(float(lng), 6),
        "rad": max(30, min(1000, int(radius_m or 150))),
    }
    _QR_GEOFENCE_CACHE[session_id] = geo
    try:
        import json
        db.add(models.AuditLog(
            user_id=user_id,
            action=f"QR_GEO:{session_id}",
            device_info=json.dumps(geo),
            timestamp=now_ist_naive(),
        ))
        db.commit()
    except Exception:
        db.rollback()


def _get_qr_geofence(session_id: int, db: Session) -> Dict[str, Any]:
    if session_id in _QR_GEOFENCE_CACHE:
        return _QR_GEOFENCE_CACHE[session_id]
    try:
        import json
        log = db.query(models.AuditLog).filter(
            models.AuditLog.action == f"QR_GEO:{session_id}"
        ).order_by(models.AuditLog.id.desc()).first()
        if log and log.device_info:
            geo = json.loads(log.device_info)
            _QR_GEOFENCE_CACHE[session_id] = geo
            return geo
    except Exception:
        pass
    return {}


def generate_dynamic_qr_jwt(
    session: models.AcademicSession,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    geofence_radius_m: Optional[int] = None,
) -> str:
    now_ts = int(time.time())
    # 45 seconds TTL (10s display rotation + 35s mobile 4G network/skew margin; blocks remote forwarding)
    payload: Dict[str, Any] = {
        "type": "dynamic_attendance_qr",
        "session_id": session.id,
        "subject_id": session.subject_id,
        "branch": session.branch,
        "semester": session.semester,
        "section": session.section,
        "iat": now_ts,
        "exp": now_ts + 45,
        "nonce": secrets.token_hex(4)
    }
    if lat is not None and lng is not None:
        payload["g_lat"] = round(float(lat), 6)
        payload["g_lng"] = round(float(lng), 6)
        payload["g_rad"] = max(30, min(1000, int(geofence_radius_m or 150)))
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
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher Portal: Initializes a live lecture session and generates the first 10-second Dynamic QR token.
    """
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(status_code=403, detail="Only authorized faculty can initialize a QR session.")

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

    _set_qr_geofence(
        session.id,
        data.lat,
        data.lng,
        data.geofence_radius_m,
        db,
        user_id=current_user.id if current_user else None,
    )
    token = generate_dynamic_qr_jwt(session, lat=data.lat, lng=data.lng, geofence_radius_m=data.geofence_radius_m)

    total_expected = get_total_expected_for_session(session, db)

    return {
        "success": True,
        "session_id": session.id,
        "token": token,
        "expires_in": 10,
        "display_expires_in": 10,
        "ttl_seconds": 45,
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
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    geofence_radius_m: Optional[int] = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher Portal (Polls every 10 seconds):
    Rotates the cryptographic QR token and returns live verified check-in stats.
    """
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(status_code=403, detail="Faculty authorization required to rotate teacher QR broadcast.")

    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(status_code=404, detail="Live academic session not found.")

    if lat is not None and lng is not None:
        _set_qr_geofence(session.id, lat, lng, geofence_radius_m, db, user_id=current_user.id if current_user else None)
    geo = _get_qr_geofence(session.id, db)

    token = generate_dynamic_qr_jwt(
        session,
        lat=geo.get("lat"),
        lng=geo.get("lng"),
        geofence_radius_m=geo.get("rad"),
    )

    # Fetch all students checked in so far
    present_logs = db.query(models.AttendanceLog, models.StudentProfile).join(
        models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
    ).filter(
        models.AttendanceLog.session_id == session.id,
        models.AttendanceLog.is_present == True  # noqa: E712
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
        "ttl_seconds": 45,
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
    current_user: models.User = Depends(get_current_user)
):
    """
    Student Portal:
    Scans the teacher's dynamic 10-second QR code.
    Requires authenticated student credentials and enforces cryptographic signature,
    academic cohort eligibility, geofence, and anti-buddy-punch device lock.
    """
    if current_user.role != models.RoleEnum.student:
        raise HTTPException(status_code=403, detail="Only verified students can mark attendance via QR scan.")

    # 1. Decode & Verify Token Expiry (Strict TTL window prevents screenshots)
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
        ) from None

    if decoded.get("type") != "dynamic_attendance_qr":
        raise HTTPException(status_code=400, detail="Unrecognized attendance QR token.")

    session_id = decoded.get("session_id")
    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(status_code=404, detail="Active lecture session not found or closed by faculty.")

    # 2. Resolve Student Profile strictly from authenticated user (no client roll fallback)
    student = db.query(models.StudentProfile).filter(models.StudentProfile.user_id == current_user.id).first()
    if not student:
        raise HTTPException(
            status_code=404,
            detail="Student profile not found for this account."
        )

    # 3. Strict Academic Eligibility Checks (hard-fail mismatches)
    if session.semester and student.semester and int(student.semester) != int(session.semester):
        raise HTTPException(
            status_code=400,
            detail=f"Semester mismatch: This lecture is for Semester {session.semester}, but you are enrolled in Semester {student.semester}."
        )

    sess_sec = (session.section or "").strip().upper()
    stu_sec = (student.section or "").strip().upper()
    if sess_sec and sess_sec != "ALL" and stu_sec and stu_sec != "ALL" and sess_sec != stu_sec:
        raise HTTPException(
            status_code=400,
            detail=f"Section mismatch: This lecture is for Section {sess_sec}, but you are in Section {stu_sec}."
        )

    sess_br = (session.branch or "").strip()
    stu_br = (student.branch or "").strip()
    if sess_br and sess_br.upper() not in ["ALL", "COMMON"] and stu_br and not check_branch_compatibility(stu_br, sess_br, db=db):
        raise HTTPException(
            status_code=400,
            detail=f"Department mismatch: This lecture belongs to {session.branch}, but you are registered in {student.branch}."
        )

    sess_sub = (getattr(session, "sub_batch", None) or "All").strip()
    if sess_sub and sess_sub.lower() != "all":
        stu_sub = (getattr(student, "sub_batch", None) or "").strip()
        if stu_sub and stu_sub.lower() != sess_sub.lower():
            raise HTTPException(
                status_code=400,
                detail=f"Lab batch mismatch: This session is for batch {sess_sub}, but you are assigned to batch {stu_sub}."
            )

    # E. Classroom Geofence Check (when faculty anchored session GPS)
    g_lat, g_lng = decoded.get("g_lat"), decoded.get("g_lng")
    if g_lat is not None and g_lng is not None:
        if payload.lat is None or payload.lng is None:
            raise HTTPException(
                status_code=400,
                detail="Classroom location permission is required for this session. Enable GPS and scan again."
            )
        dist_m = _haversine_meters(float(g_lat), float(g_lng), float(payload.lat), float(payload.lng))
        allowed_m = float(decoded.get("g_rad") or 150)
        if dist_m > allowed_m:
            raise HTTPException(
                status_code=403,
                detail=f"Outside classroom geofence ({int(dist_m)}m away; must be within {int(allowed_m)}m)."
            )

    # F. Single-Device Anti-Buddy-Punch Guard (SQL-filtered, prevents 1 phone marking multiple students)
    clean_device_id = (payload.device_id or "").strip()[:80]
    if clean_device_id:
        _dev_like = clean_device_id.replace(chr(92), chr(92) * 2).replace("%", chr(92) + "%").replace("_", chr(92) + "_")
        prior_device_log = db.query(models.AuditLog).filter(
            models.AuditLog.action == f"QR_DEVICE:{session.id}",
            models.AuditLog.device_info.like(f"{_dev_like}|%", escape=chr(92)),
        ).first()
        if prior_device_log and prior_device_log.device_info:
            logged_roll = prior_device_log.device_info.split("|", 1)[1].strip().upper()
            if logged_roll and logged_roll != (student.roll_number or "").strip().upper():
                raise HTTPException(
                    status_code=403,
                    detail="Anti-Proxy Guard: This device was already used to mark another student's attendance for this class."
                )

    subj_name = session.custom_subject_name or (session.subject.name if session.subject else "Classroom Lecture")
    conductor = session.conducted_by_name or (session.teacher.full_name if session.teacher else "Faculty")
    remark_str = f"Dynamic QR Verified (Faculty: {conductor})".strip()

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

    if clean_device_id:
        db.add(models.AuditLog(
            user_id=student.user_id,
            action=f"QR_DEVICE:{session.id}",
            ip_address=get_client_ip(request),
            device_info=f"{clean_device_id}|{(student.roll_number or '').strip().upper()}"
        ))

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
            models.AttendanceLog.is_present == True  # noqa: E712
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
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher Portal Live Status Poller
    """
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(status_code=403, detail="Faculty authorization required.")

    session = get_or_create_session_from_slot(session_id, db, current_user)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")

    present_logs = db.query(models.AttendanceLog, models.StudentProfile).join(
        models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
    ).filter(
        models.AttendanceLog.session_id == session.id,
        models.AttendanceLog.is_present == True  # noqa: E712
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
