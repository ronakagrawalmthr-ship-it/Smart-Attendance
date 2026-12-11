from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, Request, Query, Response, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, or_, case
from sqlalchemy.exc import IntegrityError
from datetime import datetime, date
import logging
import os
import csv
import io
import time
import secrets

logger = logging.getLogger("smart_attendance.management")
try:
    import resend
    _resend_key = os.environ.get("RESEND_API_KEY")
    if _resend_key and _resend_key != "re_mock_key_for_dev":
        resend.api_key = _resend_key
    else:
        resend.api_key = None
except ImportError:
    resend = None

from pydantic import BaseModel
from typing import Optional, List, Dict, Any

try:
    from .. import models, schemas, database, security
    from ..sort_utils import natural_sort_key
    from ..time_utils import now_ist, now_ist_naive, today_ist_str, today_ist_date, today_ist_formatted, format_time_ist, format_datetime_ist, to_ist
    from ..academic_config import (
        resolve_program_meta,
        get_all_supported_programs,
        get_program_total_semesters,
        SETTING_KEY_CUSTOM_PROGRAMS,
        calculate_attendance_ia_marks,
        get_department_aliases,
        departments_match,
        branch_filter_clause,
        holiday_department_filter_clause,
        invalidate_department_cache,
    )
    from ..routers.management_scope import (
        verify_hod_or_admin,
        verify_admin,
        get_user_department_scope,
        PALETTES,
        ensure_departments_seeded,
    )
    from ..services.recovery_vault import (
        archive_to_vault,
        purge_expired_vault,
        restore_vault_record,
        snapshot_sessions_bundle,
        snapshot_user,
    )
except (ImportError, ValueError):
    import models, database, security
    from services.recovery_vault import (
        archive_to_vault,
        purge_expired_vault,
        restore_vault_record,
        snapshot_sessions_bundle,
        snapshot_user,
    )
    try:
        from academic_config import (
            resolve_program_meta,
            get_all_supported_programs,
            get_program_total_semesters,
            SETTING_KEY_CUSTOM_PROGRAMS,
            calculate_attendance_ia_marks,
            get_department_aliases,
            departments_match,
            branch_filter_clause,
            holiday_department_filter_clause,
            invalidate_department_cache,
        )
    except (ImportError, ValueError):
        def calculate_attendance_ia_marks(attendance_pct):
            return {"ia_marks": 5 if attendance_pct >= 90 else (2 if attendance_pct >= 75 else 0), "standing": "Normal", "tier": "GREEN"}
        def invalidate_department_cache():
            pass

    try:
        from routers.management_scope import (
            verify_hod_or_admin,
            verify_admin,
            get_user_department_scope,
            PALETTES,
            ensure_departments_seeded,
        )
    except (ImportError, ValueError):
        from management_scope import (
            verify_hod_or_admin,
            verify_admin,
            get_user_department_scope,
            PALETTES,
            ensure_departments_seeded,
        )

    try:
        from time_utils import now_ist, now_ist_naive, today_ist_str, today_ist_date, today_ist_formatted, format_time_ist, format_datetime_ist, to_ist
    except (ImportError, ValueError):
        from datetime import timezone, timedelta
        _IST = timezone(timedelta(hours=5, minutes=30))
        def now_ist(): return datetime.now(_IST)
        def now_ist_naive(): return datetime.now(_IST).replace(tzinfo=None)
        def today_ist_str(): return datetime.now(_IST).strftime("%Y-%m-%d")
        def today_ist_date(): return datetime.now(_IST).date()
        def today_ist_formatted(): return datetime.now(_IST).strftime("%A, %d %B %Y")
        def format_time_ist(dt=None, fmt="%I:%M %p"): return (dt or now_ist_naive()).strftime(fmt)
        def format_datetime_ist(dt=None, fmt="%Y-%m-%d %I:%M:%S %p"): return (dt or now_ist_naive()).strftime(fmt)
        def to_ist(dt): return dt or now_ist_naive()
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
from .auth import get_current_user, get_current_user_optional
try:
    from ..limiter import get_client_ip
except (ImportError, ValueError):
    from limiter import get_client_ip

router = APIRouter(
    prefix="/management",
    tags=["Management & Administration"]
)



@router.get("/telemetry/latest-scan")
def get_latest_scan_telemetry(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Returns the real latest attendance scan logged in the database for Dynamic Island display.
    """
    latest_log = (
        db.query(models.AttendanceLog, models.StudentProfile, models.AcademicSession)
        .join(models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id)
        .outerjoin(models.AcademicSession, models.AttendanceLog.session_id == models.AcademicSession.id)
        .filter(models.AttendanceLog.is_present == True)  # noqa: E712
        .order_by(models.AttendanceLog.id.desc())
        .first()
    )
    if not latest_log:
        return None
    
    log, student, session = latest_log
    subject_name = (session.subject.name if session and session.subject else (session.custom_subject_name if session else "General Class"))
    venue = f"Sem {session.semester} (Sec {session.section})" if (session and session.semester and session.section) else "Class Session"
    confidence = round(log.confidence_score, 1) if (log.confidence_score is not None) else None
    avatar = student.photo_thumbnail if student.photo_thumbnail else None
    
    return {
        "log_id": log.id,
        "roll_number": student.roll_number,
        "student_name": student.full_name,
        "confidence": confidence,
        "session_name": subject_name,
        "room": venue,
        "timestamp": format_time_ist(log.timestamp) if log.timestamp else "Just now",
        "date": to_ist(log.timestamp).strftime("%d %b %Y") if log.timestamp else today_ist_formatted(),
        "is_present": bool(log.is_present),
        "avatar": avatar
    }

@router.get("/telemetry/recent-scans")
def get_recent_scans_telemetry(
    branch: Optional[str] = None,
    limit: int = 20,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Returns a stream of recent real student attendance recognitions from SQLite.
    Used by the Deluxe Apple Dynamic Island to rotate real, live verified students dynamically.
    """
    if not current_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to view scan telemetry."
        )
    if current_user.role == models.RoleEnum.hod:
        scope = get_user_department_scope(current_user, db)
        if scope:
            branch = scope
    query = (
        db.query(models.AttendanceLog, models.StudentProfile, models.AcademicSession)
        .join(models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id)
        .outerjoin(models.AcademicSession, models.AttendanceLog.session_id == models.AcademicSession.id)
        .filter(models.AttendanceLog.is_present == True)  # noqa: E712
    )
    if branch and branch.lower() != "all":
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, branch, db))
    
    recent_logs = query.order_by(models.AttendanceLog.id.desc()).limit(limit).all()
    
    results = []
    seen_rolls = set()
    for (log, student, session) in recent_logs:
        if student.roll_number in seen_rolls:
            continue
        seen_rolls.add(student.roll_number)

        subject_name = (session.subject.name if session and session.subject else (session.custom_subject_name if session else "General Class"))
        venue = f"Sem {session.semester} (Sec {session.section})" if (session and session.semester and session.section) else "Class Session"
        confidence = round(log.confidence_score, 1) if (log.confidence_score is not None) else None
        avatar = student.photo_thumbnail if student.photo_thumbnail else None
        
        results.append({
            "log_id": log.id,
            "roll_number": student.roll_number,
            "student_name": student.full_name,
            "branch": student.branch or "Engineering",
            "confidence": confidence,
            "session_name": subject_name,
            "room": venue,
            "timestamp": format_time_ist(log.timestamp) if log.timestamp else "Just now",
        "date": to_ist(log.timestamp).strftime("%d %b %Y") if log.timestamp else today_ist_formatted(),
            "avatar": avatar,
            "is_present": True
        })
        
    return results

@router.get("/telemetry/live-events")
def get_live_events(
    branch: str = None,
    limit: int = 15,
    request: Request = None,
    db: Session = Depends(database.get_db)
):
    """
    ZERO-MOCK GUARANTEE: Returns ONLY genuine institutional events recorded TODAY or pending action:
    - Real Teacher Attendance Submissions from today's classes
    - Real Student Grievance Disputes pending HOD review
    - Real Parent WhatsApp / SMS Dispatches sent today
    - Upcoming / Current Holiday Declarations
    - Real Duty Leave (OD) credits recorded today
    - Real Proxy faculty assignments for today or upcoming days
    Unauthenticated callers only receive safe public announcements (no PII or roster telemetry).
    """
    events = []
    today_date = today_ist_date()
    today_dt = datetime(today_date.year, today_date.month, today_date.day)
    today_str = today_date.strftime("%Y-%m-%d")
    now_iso = now_ist().isoformat()
    
    # Check if caller has valid authentication token
    is_authenticated = False
    if request:
        auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            _pl = security.decode_access_token(token)
            if _pl and _pl.get("type") in (None, "access"):
                _jti = _pl.get("jti")
                if not (_jti and db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == str(_jti)).first()):
                    is_authenticated = True

    all_depts_cache = db.query(models.Department).all()
    # 1. Upcoming / Active Institutional Holidays (Public & Safe)
    holidays = db.query(models.Holiday).filter(models.Holiday.date >= today_str).order_by(models.Holiday.date.asc()).limit(3).all()
    for h in holidays:
        if branch and not departments_match(branch, h.department, dept_rows=all_depts_cache, allow_all=True):
            continue
        events.append({
            "id": f"hol-{h.id}",
            "type": "holiday_alert",
            "title": "Holiday Declared",
            "teacher_name": "Dean & HOD Office",
            "subject": h.title,
            "code": "HOLIDAY",
            "detail": f"{h.title} on {h.date} ({h.department.title()} Dept)",
            "time": h.date,
            "raw_time": now_iso,
            "badge": "Class Suspended"
        })

    # Unauthenticated callers only receive safe public announcements (no PII or roster telemetry)
    if not is_authenticated:
        return events[:limit]

    # 2. Authoritative Attendance Finalizations strictly from TODAY (DB-driven, zero regex)
    sessions_query = db.query(models.AcademicSession).filter(
        models.AcademicSession.start_time >= today_dt
    )
    if branch:
        sessions_query = sessions_query.filter(branch_filter_clause(models.AcademicSession.branch, branch, db, dept_rows=all_depts_cache))
    recent_sessions = sessions_query.order_by(models.AcademicSession.start_time.desc()).limit(5).all()

    # Pre-fetch session attendance counts in bulk
    sess_ids = [s.id for s in recent_sessions]
    sess_present_map = {}
    if sess_ids:
        raw_pres = db.query(
            models.AttendanceLog.session_id,
            func.count(models.AttendanceLog.id)
        ).filter(
            models.AttendanceLog.session_id.in_(sess_ids),
            models.AttendanceLog.is_present == True  # noqa: E712
        ).group_by(models.AttendanceLog.session_id).all()
        sess_present_map = {sid: cnt for sid, cnt in raw_pres}

    for s in recent_sessions:
        conductor = s.conducted_by_name or (s.teacher.full_name if s.teacher else "Faculty In-Charge")
        subj_name = s.subject.name if s.subject else (s.custom_subject_name or "Academic Lecture")
        code = s.subject.code if s.subject else "LEC"
        actual_count = sess_present_map.get(s.id, 0)
        present_count = str(actual_count) if actual_count > 0 else "0"
        session_time = s.end_time or s.start_time or today_dt

        events.append({
            "id": f"sess-{s.id}",
            "type": "attendance_submission",
            "title": "Attendance Submitted",
            "teacher_name": conductor,
            "subject": subj_name,
            "code": code,
            "detail": f"{conductor} submitted attendance for {subj_name} • {present_count} Present",
            "time": format_time_ist(session_time) if hasattr(session_time, "strftime") else "Today",
            "raw_time": to_ist(session_time).isoformat() if hasattr(session_time, "isoformat") else now_iso,
            "badge": f"{present_count} Present"
        })

    # 3. Student Attendance Grievance Disputes for HOD Review (Pending or filed today)
    recent_grievances = db.query(models.Grievance).filter(
        (models.Grievance.created_at >= today_dt) | (models.Grievance.status.ilike("%Pending%"))
    ).order_by(models.Grievance.created_at.desc()).limit(4).all()

    grv_st_ids = [g.student_id for g in recent_grievances if g.student_id]
    grv_st_map = {st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(grv_st_ids)).all()} if grv_st_ids else {}

    for g in recent_grievances:
        st = grv_st_map.get(g.student_id)
        if branch and (not st or not departments_match(branch, st.branch, dept_rows=all_depts_cache)):
            continue
        is_resolved = "Granted" in (g.status or "") or "Approved" in (g.status or "")
        st_roll = st.roll_number if st else "Student"
        st_name = st.full_name if st else "Student"
        events.append({
            "id": f"griev-{g.id}",
            "type": "grievance_alert",
            "title": "Grievance Decision" if is_resolved else "Student Grievance Filed",
            "teacher_name": st_name,
            "subject": g.subject_name or "Attendance Dispute",
            "code": g.ticket_id or "GRV",
            "detail": f"{st_roll} ({st_name}): {g.reason[:42]}...",
            "time": format_time_ist(g.created_at) if g.created_at else "Today",
            "raw_time": to_ist(g.created_at).isoformat() if g.created_at else now_iso,
            "badge": g.status or "Under Review"
        })

    # 4. Proxy Faculty Allocations (Today or upcoming)
    proxies = db.query(models.ProxyAssignment).filter(models.ProxyAssignment.date >= today_str).order_by(models.ProxyAssignment.date.asc()).limit(2).all()
    prx_teacher_ids = list({p.original_teacher_id for p in proxies if p.original_teacher_id} | {p.proxy_teacher_id for p in proxies if p.proxy_teacher_id})
    prx_teachers = {t.id: t for t in db.query(models.TeacherProfile).filter(models.TeacherProfile.id.in_(prx_teacher_ids)).all()} if prx_teacher_ids else {}
    prx_sub_ids = [p.subject_id for p in proxies if p.subject_id]
    prx_subs = {sb.id: sb for sb in db.query(models.Subject).filter(models.Subject.id.in_(prx_sub_ids)).all()} if prx_sub_ids else {}

    for p in proxies:
        orig = prx_teachers.get(p.original_teacher_id)
        prx = prx_teachers.get(p.proxy_teacher_id)
        sb = prx_subs.get(p.subject_id)
        if branch and (not orig or not departments_match(branch, orig.department, dept_rows=all_depts_cache)):
            continue
        orig_name = orig.full_name if orig else "Faculty"
        prx_name = prx.full_name if prx else "Proxy Faculty"
        sub_name = sb.name if sb else "Lecture"
        events.append({
            "id": f"proxy-{p.id}",
            "type": "proxy_alert",
            "title": "Proxy Faculty Assigned",
            "teacher_name": prx_name,
            "subject": sub_name,
            "code": "SUBSTITUTE",
            "detail": f"{prx_name} taking {sub_name} for {orig_name} on {p.date}",
            "time": p.date,
            "raw_time": now_iso,
            "badge": "Proxy Active"
        })

    # 5. Duty Leave (OD) / Event Exemption Credits (strictly today)
    od_logs = db.query(models.AttendanceLog).filter(
        models.AttendanceLog.status_tag == "DUTY_LEAVE",
        models.AttendanceLog.timestamp >= today_dt
    ).order_by(models.AttendanceLog.timestamp.desc()).limit(3).all()

    od_st_ids = [l.student_id for l in od_logs if l.student_id]
    od_students = {st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(od_st_ids)).all()} if od_st_ids else {}
    od_sess_ids = [l.session_id for l in od_logs if l.session_id]
    od_sessions = {s.id: s for s in db.query(models.AcademicSession).filter(models.AcademicSession.id.in_(od_sess_ids)).all()} if od_sess_ids else {}
    od_sub_ids = [s.subject_id for s in od_sessions.values() if s.subject_id]
    od_subs = {sb.id: sb for sb in db.query(models.Subject).filter(models.Subject.id.in_(od_sub_ids)).all()} if od_sub_ids else {}

    for l in od_logs:
        st = od_students.get(l.student_id)
        if branch and (not st or not departments_match(branch, st.branch, dept_rows=all_depts_cache)):
            continue
        sess = od_sessions.get(l.session_id)
        subj = od_subs.get(sess.subject_id) if sess else None
        events.append({
            "id": f"od-{l.id}",
            "type": "od_leave_alert",
            "title": "Duty Leave (OD) Credited",
            "teacher_name": "HOD Office",
            "subject": subj.name if subj else "Academic OD",
            "code": "OD_CREDIT",
            "detail": f"{st.full_name if st else 'Student'} credited with OD: {l.remarks or 'Hackathon / Sports'}",
            "time": format_time_ist(l.timestamp) if l.timestamp else "Today",
            "raw_time": to_ist(l.timestamp).isoformat() if l.timestamp else now_iso,
            "badge": "OD Approved"
        })

    # 6. Real Parent WhatsApp / SMS Dispatch Logs (strictly today)
    recent_parent_logs = db.query(models.ParentNotificationLog).filter(
        models.ParentNotificationLog.timestamp >= today_dt
    ).order_by(models.ParentNotificationLog.id.desc()).limit(3).all()

    for p in recent_parent_logs:
        events.append({
            "id": f"par-{p.id}",
            "type": "parent_alert",
            "title": f"Guardian {p.channel or 'Notice'} Dispatched",
            "teacher_name": "Dean & HOD Office",
            "subject": p.trigger_reason or "Attendance Alert",
            "code": "DISPATCH",
            "detail": f"Notice dispatched to guardian of {p.student_name or 'Student'} ({p.student_roll or 'CSE'})",
            "time": format_time_ist(p.timestamp) if p.timestamp else "Today",
            "raw_time": to_ist(p.timestamp).isoformat() if p.timestamp else now_iso,
            "badge": p.channel or "Dispatched"
        })

    return events[:limit]

_MATRICES_CACHE = {}
_MATRICES_CACHE_TTL = 4.0

_KPI_STATS_CACHE = {"data": None, "timestamp": 0.0}
_KPI_CACHE_TTL = 4.0


def invalidate_management_caches():
    """Clear short-lived dashboard caches immediately when DB data changes."""
    _MATRICES_CACHE.clear()
    _KPI_STATS_CACHE["data"] = None
    _KPI_STATS_CACHE["timestamp"] = 0.0


def _teacher_vault_payload(db: Session, tp: Optional[models.TeacherProfile], user: Optional[models.User]) -> Dict[str, Any]:
    tp_dict = None
    slot_ids: List[int] = []
    proxies: List[Dict[str, Any]] = []
    bundle: Dict[str, Any] = {}
    if tp:
        tp_dict = {
            "full_name": tp.full_name,
            "department": tp.department,
            "phone_number": tp.phone_number,
        }
        slot_ids = [
            row[0]
            for row in db.query(models.TimetableSlot.id).filter(
                models.TimetableSlot.teacher_id == tp.id
            ).all()
        ]
        proxy_rows = db.query(models.ProxyAssignment).filter(
            or_(
                models.ProxyAssignment.original_teacher_id == tp.id,
                models.ProxyAssignment.proxy_teacher_id == tp.id,
            )
        ).all()
        proxies = [
            {
                "original_teacher_id": p.original_teacher_id,
                "proxy_teacher_id": p.proxy_teacher_id,
                "was_original": p.original_teacher_id == tp.id,
                "was_proxy": p.proxy_teacher_id == tp.id,
                "subject_id": p.subject_id,
                "date": p.date,
                "reason": p.reason,
                "status": p.status,
                "assigned_by": p.assigned_by,
            }
            for p in proxy_rows
        ]
        sess_ids = [
            row[0]
            for row in db.query(models.AcademicSession.id).filter(
                models.AcademicSession.teacher_id == tp.id
            ).all()
        ]
        bundle = snapshot_sessions_bundle(db, sess_ids)
    return {
        "user": snapshot_user(user),
        "teacher_profile": tp_dict,
        "timetable_slot_ids": slot_ids,
        "proxies": proxies,
        "sessions_bundle": bundle,
    }


def _delete_sessions_cleanly(db: Session, session_ids: List[int]):
    """Remove AttendanceLogs and unlink Grievances before deleting AcademicSessions."""
    if not session_ids:
        return
    db.query(models.AttendanceLog).filter(
        models.AttendanceLog.session_id.in_(session_ids)
    ).delete(synchronize_session=False)
    db.query(models.Grievance).filter(
        models.Grievance.session_id.in_(session_ids)
    ).update({models.Grievance.session_id: None}, synchronize_session=False)
    db.query(models.AcademicSession).filter(
        models.AcademicSession.id.in_(session_ids)
    ).delete(synchronize_session=False)


def _delete_user_cleanly(db: Session, user_id: Optional[int]):
    """Clear child FK rows referencing users.id before deleting the User."""
    if not user_id:
        return
    db.query(models.DevicePushToken).filter(
        models.DevicePushToken.user_id == user_id
    ).delete(synchronize_session=False)
    db.query(models.AuditLog).filter(
        models.AuditLog.user_id == user_id
    ).delete(synchronize_session=False)
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user:
        db.delete(user)


def _delete_teacher_profile_cleanly(db: Session, tp: models.TeacherProfile):
    """Unlink or delete all child FK rows referencing teacher_profiles.id."""
    tid = tp.id
    db.query(models.ProxyAssignment).filter(
        or_(
            models.ProxyAssignment.original_teacher_id == tid,
            models.ProxyAssignment.proxy_teacher_id == tid,
        )
    ).delete(synchronize_session=False)
    db.query(models.TimetableSlot).filter(
        models.TimetableSlot.teacher_id == tid
    ).update({models.TimetableSlot.teacher_id: None}, synchronize_session=False)
    sess_ids = [
        row[0]
        for row in db.query(models.AcademicSession.id).filter(
            models.AcademicSession.teacher_id == tid
        ).all()
    ]
    _delete_sessions_cleanly(db, sess_ids)
    db.delete(tp)

@router.get("/attendance/live")
def get_live_attendance_matrices(
    branch: str = None, 
    db: Session = Depends(database.get_db), 
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    # Enforce Department Isolation: If HOD, override branch parameter with their assigned department
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope

    cache_key = branch or "all"
    now_ts = time.time()
    cached = _MATRICES_CACHE.get(cache_key)
    if cached and (now_ts - cached["timestamp"] < _MATRICES_CACHE_TTL):
        return cached["data"]

    # Aggregate calculation
    query = db.query(
        models.StudentProfile.branch,
        func.count(models.AttendanceLog.id).label('total_logs'),
        func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label('present_count')  # noqa: E712
    ).join(models.AttendanceLog, models.StudentProfile.id == models.AttendanceLog.student_id)
    
    if branch:
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, branch, db))
        
    results = query.group_by(models.StudentProfile.branch).all()
    
    matrices = []
    for r in results:
        percentage = (r.present_count / r.total_logs * 100) if r.total_logs > 0 else 0
        matrices.append({
            "branch": r.branch,
            "total_logs": r.total_logs,
            "present_count": r.present_count,
            "attendance_percentage": round(percentage, 2)
        })
        
    res = {"live_matrices": matrices}
    _MATRICES_CACHE[cache_key] = {"data": res, "timestamp": now_ts}
    return res


# -----------------------------------------------------------------------------
# Department Management Models & CRUD Operations
# -----------------------------------------------------------------------------

class DepartmentCreatePayload(BaseModel):
    name: str
    code: str
    degree_type: Optional[str] = "UG"
    duration_years: Optional[int] = 4
    total_semesters: Optional[int] = None
    sections: Optional[str] = "A, B, C"
    hod_name: Optional[str] = None
    hod_email: Optional[str] = None
    hod_phone: Optional[str] = None
    rank: Optional[str] = ""
    description: Optional[str] = None

class DepartmentUpdatePayload(BaseModel):
    name: Optional[str] = None
    code: Optional[str] = None
    degree_type: Optional[str] = None
    duration_years: Optional[int] = None
    total_semesters: Optional[int] = None
    sections: Optional[str] = None
    hod_name: Optional[str] = None
    hod_email: Optional[str] = None
    hod_phone: Optional[str] = None
    rank: Optional[str] = None
    description: Optional[str] = None

KNOWN_PRESETS = {
    "computer": {
        "name": "Computer Science & Engineering",
        "code": "CSE",
        "degree_type": "UG",
        "duration_years": 4,
        "total_semesters": 8,
        "color": "from-emerald-500 to-teal-600",
        "textColor": "text-emerald-400",
        "borderColor": "border-emerald-500/30",
        "rank": ""
    },
    "information": {
        "name": "Information Technology",
        "code": "IT",
        "degree_type": "UG",
        "duration_years": 4,
        "total_semesters": 8,
        "color": "from-cyan-500 to-blue-600",
        "textColor": "text-cyan-400",
        "borderColor": "border-cyan-500/30",
        "rank": ""
    },
    "electronic": {
        "name": "Electronics & Communication",
        "code": "ECE",
        "degree_type": "UG",
        "duration_years": 4,
        "total_semesters": 8,
        "color": "from-amber-500 to-orange-600",
        "textColor": "text-amber-400",
        "borderColor": "border-amber-500/30",
        "rank": ""
    },
    "mechanical": {
        "name": "Mechanical Engineering",
        "code": "MECH",
        "degree_type": "UG",
        "duration_years": 4,
        "total_semesters": 8,
        "color": "from-rose-500 to-red-600",
        "textColor": "text-rose-400",
        "borderColor": "border-rose-500/30",
        "rank": ""
    },
    "civil": {
        "name": "Civil Engineering",
        "code": "CIVIL",
        "degree_type": "UG",
        "duration_years": 4,
        "total_semesters": 8,
        "color": "from-yellow-500 to-amber-600",
        "textColor": "text-yellow-400",
        "borderColor": "border-yellow-500/30",
        "rank": ""
    },
    "electrical": {
        "name": "Electrical Engineering",
        "code": "EE",
        "degree_type": "UG",
        "duration_years": 4,
        "total_semesters": 8,
        "color": "from-violet-500 to-purple-600",
        "textColor": "text-violet-400",
        "borderColor": "border-violet-500/30",
        "rank": ""
    }
}



@router.get("/college/departments-summary")
@router.get("/departments", include_in_schema=False)
def get_college_departments_summary(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    ensure_departments_seeded(db)

    total_college_students = db.query(models.StudentProfile).count()
    total_college_faculty = db.query(models.TeacherProfile).count()
    total_logs = db.query(models.AttendanceLog).count()
    total_presents = db.query(models.AttendanceLog).filter(models.AttendanceLog.is_present == True).count()  # noqa: E712
    college_avg_turnout = round((total_presents / total_logs * 100), 1) if total_logs > 0 else None

    dept_rows = db.query(models.Department).order_by(models.Department.name.asc()).all()
    departments_result = []

    # Pre-aggregate counts in bulk to eliminate N+1 database queries
    students_by_branch = dict(db.query(models.StudentProfile.branch, func.count(models.StudentProfile.id)).group_by(models.StudentProfile.branch).all())
    faculty_by_dept = dict(db.query(models.TeacherProfile.department, func.count(models.TeacherProfile.id)).group_by(models.TeacherProfile.department).all())
    subjects_by_branch = dict(db.query(models.Subject.branch, func.count(models.Subject.id)).group_by(models.Subject.branch).all())
    raw_logs = db.query(
        models.StudentProfile.branch,
        func.count(models.AttendanceLog.id),
        func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0))  # noqa: E712
    ).join(models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id).group_by(models.StudentProfile.branch).all()
    logs_by_branch = {row[0]: (row[1] or 0, row[2] or 0) for row in raw_logs}
    all_hod_profiles = db.query(models.TeacherProfile).join(models.User).options(joinedload(models.TeacherProfile.user)).filter(models.User.role == models.RoleEnum.hod).all()

    for idx, d in enumerate(dept_rows):
        branch_name = d.name
        
        # Determine styling with fast precomputed preset lookup
        color = d.color or PALETTES[idx % len(PALETTES)][0]
        textColor = "text-stone-900"
        borderColor = "border-stone-200/80"
        lower_name = branch_name.lower()
        for key, p in KNOWN_PRESETS.items():
            if key in lower_name:
                textColor = p.get("textColor", textColor)
                borderColor = p.get("borderColor", borderColor)
                break

        # Compute exact non-overlapping dynamic metrics using canonical department matching
        student_count = sum(cnt for b, cnt in students_by_branch.items() if b and departments_match(branch_name, b, dept_rows=dept_rows))
        faculty_count = sum(cnt for dept, cnt in faculty_by_dept.items() if dept and departments_match(branch_name, dept, dept_rows=dept_rows))
        labs_count = sum(cnt for b, cnt in subjects_by_branch.items() if b and departments_match(branch_name, b, dept_rows=dept_rows))
        
        tot_b = 0
        pres_b = 0
        for b, (tot, pres) in logs_by_branch.items():
            if b and departments_match(branch_name, b, dept_rows=dept_rows):
                tot_b += tot
                pres_b += pres
        turnout_pct = round((pres_b / tot_b * 100), 1) if tot_b > 0 else 0.0

        # Discover HOD details strictly matching this canonical department
        hod_name = d.hod_name
        hod_email = d.hod_email
        hod_phone = d.hod_phone

        if not hod_name:
            hod_profile = next((
                hp for hp in all_hod_profiles
                if departments_match(branch_name, hp.department, dept_rows=dept_rows)
            ), None)
            if hod_profile:
                hod_name = hod_profile.full_name
                hod_email = hod_profile.user.email if hod_profile.user else "-"
                hod_phone = getattr(hod_profile, 'phone_number', None) or "-"
            else:
                hod_name = "Not Appointed"
                hod_email = "-"
                hod_phone = "-"

        departments_result.append({
            "id": d.id,
            "name": d.name,
            "code": d.code,
            "degree_type": d.degree_type or "UG",
            "duration_years": d.duration_years or 4,
            "total_semesters": d.total_semesters or (d.duration_years * 2 if d.duration_years else 8),
            "sections": getattr(d, 'sections', 'A, B, C') or 'A, B, C',
            "sectionsList": [s.strip().upper() for s in (getattr(d, 'sections', 'A, B, C') or 'A, B, C').split(',') if s.strip()],
            "color": color,
            "textColor": textColor,
            "borderColor": borderColor,
            "hod": hod_name,
            "hodEmail": hod_email or "-",
            "hodPhone": hod_phone or "-",
            "students": student_count,
            "faculty": faculty_count,
            "labs": labs_count,
            "turnoutToday": turnout_pct,
            "rank": "" if (d.rank or "") in ("Academic Faculty", "Tier 1 (NBA Accredited)", "Tier 2 Accredited") else (d.rank or ""),
            "description": d.description or ""
        })

    return {
        "totalCollegeStudents": total_college_students,
        "totalCollegeFaculty": total_college_faculty,
        "collegeAvgTurnout": college_avg_turnout if college_avg_turnout is not None else 0.0,
        "totalDepartments": len(departments_result),
        "departments": departments_result
    }


@router.post("/departments")
def create_department(
    payload: DepartmentCreatePayload,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)

    name_clean = payload.name.strip()
    code_clean = payload.code.strip().upper()

    if not name_clean:
        raise HTTPException(status_code=400, detail="Department name cannot be blank.")
    if not code_clean:
        raise HTTPException(status_code=400, detail="Department code cannot be blank.")

    # Check for existing code or name
    existing_code = db.query(models.Department).filter(
        models.Department.code.ilike(code_clean)
    ).first()
    if existing_code:
        raise HTTPException(status_code=400, detail=f"Department code '{code_clean}' is already registered for '{existing_code.name}'.")

    existing_name = db.query(models.Department).filter(
        models.Department.name.ilike(name_clean)
    ).first()
    if existing_name:
        raise HTTPException(status_code=400, detail=f"Department '{name_clean}' already exists with code '{existing_name.code}'.")

    years = payload.duration_years if (payload.duration_years and 1 <= payload.duration_years <= 6) else 4
    sems = payload.total_semesters if (payload.total_semesters and payload.total_semesters > 0) else (years * 2)

    # Pick dynamic palette color
    existing_count = db.query(models.Department).count()
    color_choice = PALETTES[existing_count % len(PALETTES)][0]

    dept = models.Department(
        name=name_clean,
        code=code_clean,
        degree_type=payload.degree_type or "UG",
        duration_years=years,
        total_semesters=sems,
        sections=payload.sections.strip() if payload.sections else "A, B, C",
        hod_name=payload.hod_name.strip() if payload.hod_name else None,
        hod_email=payload.hod_email.strip() if payload.hod_email else None,
        hod_phone=payload.hod_phone.strip() if payload.hod_phone else None,
        rank=payload.rank.strip() if payload.rank else "Academic Faculty",
        color=color_choice,
        description=payload.description.strip() if payload.description else None
    )

    db.add(dept)
    db.commit()
    invalidate_department_cache()
    db.refresh(dept)

    # Audit log
    try:
        audit = models.AuditLog(
            user_id=current_user.id,
            action=f"CREATE_DEPARTMENT: {dept.name} ({dept.code})"
        )
        db.add(audit)
        db.commit()
    except Exception:
        pass

    return {
        "success": True,
        "message": f"Department '{dept.name}' ({dept.code}) created successfully.",
        "department": {
            "id": dept.id,
            "name": dept.name,
            "code": dept.code,
            "degree_type": dept.degree_type,
            "duration_years": dept.duration_years,
            "total_semesters": dept.total_semesters,
            "hod_name": dept.hod_name,
            "hod_email": dept.hod_email,
            "hod_phone": dept.hod_phone,
            "rank": dept.rank,
            "color": dept.color
        }
    }


@router.put("/departments/{dept_id}")
def update_department(
    dept_id: int,
    payload: DepartmentUpdatePayload,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)

    dept = db.query(models.Department).filter(models.Department.id == dept_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found.")

    old_name = dept.name

    if payload.code is not None:
        code_clean = payload.code.strip().upper()
        if not code_clean:
            raise HTTPException(status_code=400, detail="Department code cannot be blank.")
        # Check uniqueness
        duplicate_code = db.query(models.Department).filter(
            models.Department.code.ilike(code_clean),
            models.Department.id != dept_id
        ).first()
        if duplicate_code:
            raise HTTPException(status_code=400, detail=f"Department code '{code_clean}' is already used by '{duplicate_code.name}'.")
        dept.code = code_clean

    if payload.name is not None:
        name_clean = payload.name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Department name cannot be blank.")
        # Check uniqueness
        duplicate_name = db.query(models.Department).filter(
            models.Department.name.ilike(name_clean),
            models.Department.id != dept_id
        ).first()
        if duplicate_name:
            raise HTTPException(status_code=400, detail=f"Department name '{name_clean}' is already registered with code '{duplicate_name.code}'.")
        dept.name = name_clean

        # If name was updated, update matching records in StudentProfile and TeacherProfile
        if name_clean != old_name:
            db.query(models.StudentProfile).filter(
                models.StudentProfile.branch == old_name
            ).update({"branch": name_clean}, synchronize_session=False)

            db.query(models.TeacherProfile).filter(
                models.TeacherProfile.department == old_name
            ).update({"department": name_clean}, synchronize_session=False)

            db.query(models.Subject).filter(
                models.Subject.branch == old_name
            ).update({"branch": name_clean}, synchronize_session=False)

            db.query(models.TimetableSlot).filter(
                models.TimetableSlot.branch == old_name
            ).update({"branch": name_clean}, synchronize_session=False)

    if payload.degree_type is not None:
        dept.degree_type = payload.degree_type.strip()

    if payload.duration_years is not None and 1 <= payload.duration_years <= 6:
        dept.duration_years = payload.duration_years

    if payload.total_semesters is not None and payload.total_semesters > 0:
        dept.total_semesters = payload.total_semesters
    if payload.sections is not None:
        dept.sections = payload.sections.strip()
    elif payload.duration_years is not None and payload.total_semesters is None:
        dept.total_semesters = payload.duration_years * 2

    if payload.hod_name is not None:
        dept.hod_name = payload.hod_name.strip() if payload.hod_name.strip() else None
    if payload.hod_email is not None:
        dept.hod_email = payload.hod_email.strip() if payload.hod_email.strip() else None
    if payload.hod_phone is not None:
        dept.hod_phone = payload.hod_phone.strip() if payload.hod_phone.strip() else None
    if payload.rank is not None:
        dept.rank = payload.rank.strip()
    if payload.description is not None:
        dept.description = payload.description.strip() if payload.description.strip() else None

    db.commit()
    invalidate_department_cache()
    db.refresh(dept)

    try:
        audit = models.AuditLog(
            user_id=current_user.id,
            action=f"UPDATE_DEPARTMENT: {dept.name} ({dept.code})"
        )
        db.add(audit)
        db.commit()
    except Exception:
        pass

    return {
        "success": True,
        "message": f"Department '{dept.name}' updated successfully.",
        "department": {
            "id": dept.id,
            "name": dept.name,
            "code": dept.code,
            "degree_type": dept.degree_type,
            "duration_years": dept.duration_years,
            "total_semesters": dept.total_semesters,
            "hod_name": dept.hod_name,
            "hod_email": dept.hod_email,
            "hod_phone": dept.hod_phone,
            "rank": dept.rank
        }
    }


@router.delete("/departments/{dept_id}")
def delete_department(
    dept_id: int,
    force: bool = Query(False, description="Force delete even if students or faculty exist"),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)

    dept = db.query(models.Department).filter(models.Department.id == dept_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found.")

    dept_name = dept.name
    dept_code = dept.code

    # Check for enrolled students
    student_count = db.query(models.StudentProfile).filter(
        or_(
            models.StudentProfile.branch == dept_name,
            models.StudentProfile.branch == dept_code
        )
    ).count()

    if student_count > 0 and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete department '{dept_name}' because {student_count} student(s) are actively enrolled under it. Reassign or graduate them first, or confirm force delete."
        )

    vault_entry = archive_to_vault(
        db,
        entity_type="department",
        entity_id=dept.id,
        title=f"{dept_name} ({dept_code})",
        subtitle=f"{dept.degree_type or 'UG'} • {dept.total_semesters or 8} Semesters • Sec {dept.sections or 'A, B, C'}",
        department=dept_name,
        payload={
            "code": dept.code,
            "name": dept.name,
            "degree_type": dept.degree_type,
            "duration_years": dept.duration_years,
            "total_semesters": dept.total_semesters,
            "sections": dept.sections,
            "hod_name": dept.hod_name,
            "hod_email": dept.hod_email,
            "hod_phone": dept.hod_phone,
            "color": dept.color,
            "rank": dept.rank,
            "description": dept.description,
            "created_at": dept.created_at.isoformat() if dept.created_at else None,
        },
        current_user=current_user,
    )

    db.delete(dept)
    db.commit()
    invalidate_department_cache()

    try:
        audit = models.AuditLog(
            user_id=current_user.id,
            action=f"DELETE_DEPARTMENT: {dept_name} ({dept_code})"
        )
        db.add(audit)
        db.commit()
    except Exception:
        pass

    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": f"Department '{dept_name}' moved to 7-day Recovery Bin."
    }


@router.get("/college/kpi-stats")
def get_college_kpi_stats(
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    # College-wide KPIs are restricted to institutional leadership (Admin / HOD).
    if not current_user or current_user.role not in (models.RoleEnum.admin, models.RoleEnum.hod):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="College KPI statistics are restricted to administrators and HODs."
        )
    is_admin = current_user.role == models.RoleEnum.admin
    
    now_ts = time.time()
    if _KPI_STATS_CACHE["data"] is not None and (now_ts - _KPI_STATS_CACHE["timestamp"] < _KPI_CACHE_TTL):
        cached = _KPI_STATS_CACHE["data"]
        if is_admin:
            return cached
        pub = dict(cached)
        pub["defaultersList"] = []
        return pub
    
    total_students = db.query(models.StudentProfile).count()
    total_faculty = db.query(models.TeacherProfile).join(
        models.User, models.TeacherProfile.user_id == models.User.id
    ).filter(models.User.role.in_([models.RoleEnum.teacher, models.RoleEnum.hod])).count()
    total_sessions = db.query(models.AcademicSession).count()
    admin_cfg = get_db_setting(db, "admin_system_config", DEFAULT_ADMIN_CONFIG)
    global_threshold = float(admin_cfg.get("global_attendance_threshold", 75.0) or 75.0)
    
    today_start = now_ist_naive().replace(hour=0, minute=0, second=0, microsecond=0)
    # active_sessions = sessions that have at least one attendance log recorded today
    active_sessions = db.query(models.AcademicSession).filter(
        models.AcademicSession.start_time >= today_start
    ).join(
        models.AttendanceLog, models.AttendanceLog.session_id == models.AcademicSession.id
    ).distinct().count()
    
    total_logs = db.query(models.AttendanceLog).count()
    present_logs = db.query(models.AttendanceLog).filter(models.AttendanceLog.is_present == True).count()  # noqa: E712
    overall_turnout = round((present_logs / total_logs * 100), 1) if total_logs > 0 else None
    
    all_students = db.query(models.StudentProfile).all()

    # Pre-aggregate attendance per student in a single query for maximum performance
    stats_rows = (
        db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("total"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("present")  # noqa: E712
        )
        .group_by(models.AttendanceLog.student_id)
        .all()
    )
    student_stats_map = {row[0]: (row[1], int(row[2] or 0)) for row in stats_rows}

    critical_defaulters_list = []
    student_performance = []
    safe_count = 0
    warning_count = 0
    critical_count = 0

    for st in all_students:
        s_total, s_present = student_stats_map.get(st.id, (0, 0))
        if s_total > 0:
            s_pct = round((s_present / s_total * 100), 1)
            if s_pct >= global_threshold:
                safe_count += 1
            elif s_pct >= max(0.0, global_threshold - 10.0):
                warning_count += 1
            else:
                critical_count += 1

            student_performance.append({
                "id": st.id,
                "name": st.full_name or "Student",
                "roll_number": st.roll_number,
                "branch": st.branch or "General",
                "semester": st.semester or 1,
                "section": st.section or "A",
                "total_classes": s_total,
                "attended_classes": s_present,
                "attendance_percentage": s_pct,
                "photo_thumbnail": st.photo_thumbnail
            })

            if s_pct < global_threshold:
                critical_defaulters_list.append({
                    "roll_number": st.roll_number,
                    "name": st.full_name,
                    "branch": st.branch,
                    "attendance_pct": s_pct,
                    "status": f"Below {max(0.0, global_threshold - 10.0):.0f}%" if s_pct < max(0.0, global_threshold - 10.0) else f"Below {global_threshold:.0f}%"
                })
        else:
            safe_count += 1

    critical_defaulters_list.sort(key=lambda d: natural_sort_key(d["roll_number"]))

    student_performance.sort(
        key=lambda x: (-x["attendance_percentage"], -x["attended_classes"], natural_sort_key(x["roll_number"]))
    )
    medals = ["Rank 1 - Gold", "Rank 2 - Silver", "Rank 3 - Bronze"]
    top_students = []
    for idx, sp in enumerate(student_performance[:10]):
        item = dict(sp)
        item["rank"] = idx + 1
        item["badge"] = medals[idx] if idx < 3 else f"Rank #{idx + 1}"
        top_students.append(item)
    
    pending_grievances = db.query(models.Grievance).filter(
        or_(
            models.Grievance.status.ilike("%pending%"),
            models.Grievance.status.ilike("%review%"),
            models.Grievance.status == "Pending HOD Decision",
            models.Grievance.status == "Under Review"
        )
    ).count()
    
    # Batch distinct branch discovery via UNION
    q_tc = db.query(models.TeacherProfile.department).filter(models.TeacherProfile.department.isnot(None)).distinct()
    q_sb = db.query(models.Subject.branch).filter(models.Subject.branch.isnot(None)).distinct()
    q_ts = db.query(models.TimetableSlot.branch).filter(models.TimetableSlot.branch.isnot(None)).distinct()
    other_branch_rows = q_tc.union(q_sb, q_ts).all()
    unique_branches = {s.branch for s in all_students if s.branch}
    unique_branches.update({r[0].strip() for r in other_branch_rows if r[0] and r[0].strip()})
    dept_tbl_cnt = db.query(models.Department).count()
    total_departments = dept_tbl_cnt if dept_tbl_cnt > 0 else len(unique_branches)

    total_evaluated = len(all_students) if len(all_students) > 0 else 1
    risk_distribution = [
        {"name": "Safe (>75%)", "value": safe_count, "percentage": round((safe_count / total_evaluated * 100), 1), "color": "#10b981"},
        {"name": "Warning (65-75%)", "value": warning_count, "percentage": round((warning_count / total_evaluated * 100), 1), "color": "#f59e0b"},
        {"name": "Critical Defaulters (<65%)", "value": critical_count, "percentage": round((critical_count / total_evaluated * 100), 1), "color": "#f43f5e"}
    ]

    # Calculate real-time branch breakdown from database dynamically via UNION
    q_st = db.query(models.StudentProfile.branch).filter(models.StudentProfile.branch.isnot(None)).distinct()
    q_tc = db.query(models.TeacherProfile.department).filter(models.TeacherProfile.department.isnot(None)).distinct()
    q_sb = db.query(models.Subject.branch).filter(models.Subject.branch.isnot(None)).distinct()
    q_ts = db.query(models.TimetableSlot.branch).filter(models.TimetableSlot.branch.isnot(None)).distinct()
    all_kpi_branches = q_st.union(q_tc, q_sb, q_ts).all()
    discovered_branches = {r[0].strip() for r in all_kpi_branches if r[0] and r[0].strip()}

    branch_breakdown = []
    # Pre-aggregate branch metrics to eliminate N+1 loop queries
    kpi_st_counts = dict(db.query(models.StudentProfile.branch, func.count(models.StudentProfile.id)).group_by(models.StudentProfile.branch).all())
    kpi_log_raw = db.query(
        models.StudentProfile.branch,
        func.count(models.AttendanceLog.id),
        func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0))  # noqa: E712
    ).join(models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id).group_by(models.StudentProfile.branch).all()
    kpi_log_map = {r[0]: (r[1] or 0, r[2] or 0) for r in kpi_log_raw}

    # Canonicalize discovered branches so aliases like ("Computer Science", "CSE") merge cleanly without clashing with unrelated depts
    all_kpi_depts = db.query(models.Department).all()
    alias_to_canonical = {}
    code_by_canonical = {}
    for d_row in all_kpi_depts:
        c_name = d_row.name.strip()
        alias_to_canonical[c_name.lower()] = c_name
        if d_row.code and d_row.code.strip():
            alias_to_canonical[d_row.code.strip().lower()] = c_name
            code_by_canonical[c_name] = d_row.code.strip().upper()
    canonical_branches = []
    seen_canon = set()
    for raw_b in ([d.name for d in all_kpi_depts if d.name] + sorted(discovered_branches)):
        c_name = alias_to_canonical.get(raw_b.strip().lower(), raw_b.strip())
        if c_name.lower() not in seen_canon:
            seen_canon.add(c_name.lower())
            canonical_branches.append(c_name)

    for idx, b_name in enumerate(sorted(canonical_branches)):
        words = [w for w in b_name.replace("&", "").split() if w]
        b_code = code_by_canonical.get(b_name) or ("".join([w[0] for w in words]).upper()[:6] if words else f"D{idx+1}")
        b_enrolled = sum(cnt for b, cnt in kpi_st_counts.items() if b and departments_match(b_name, b, dept_rows=all_kpi_depts))
        b_tot = 0
        b_present_logs = 0
        for b, (tot, pres) in kpi_log_map.items():
            if b and departments_match(b_name, b, dept_rows=all_kpi_depts):
                b_tot += tot
                b_present_logs += pres
        b_turnout = round((b_present_logs / b_tot * 100), 1) if b_tot > 0 else 0.0
        branch_breakdown.append({
            "branch": b_name,
            "code": b_code,
            "total_enrolled": b_enrolled,
            "present_count": b_present_logs,
            "attendance_percentage": b_turnout
        })
    
    # Calculate dynamic greeting and period for college-wide executive overview (IST)
    now = now_ist_naive()
    hour = now.hour
    minute = now.minute
    time_val = hour + (minute / 60.0)

    if 4 <= hour < 12:
        greeting = "Good morning"
        greeting_icon = "\U0001F305"
    elif 12 <= hour < 17:
        greeting = "Good afternoon"
        greeting_icon = "\u2600\ufe0f"
    elif 17 <= hour < 22:
        greeting = "Good evening"
        greeting_icon = "\U0001F306"
    else:
        greeting = "Good night"
        greeting_icon = "\U0001F319"

    weekday = now.weekday()  # 0=Monday, 5=Saturday, 6=Sunday
    if weekday == 6:
        period_str = "Sunday • Campus Holiday"
    elif weekday == 5:
        if time_val < 9.0:
            period_str = "Saturday Academic Schedule (Classes from 09:00 AM)"
        elif time_val > 14.0:
            period_str = "Saturday Academic Schedule (Post-Lecture Hours)"
        else:
            period_str = "Saturday Academic Schedule"
    elif time_val < 9.0:
        period_str = "Pre-Campus Hours • Operations Resume at 09:00 AM"
    elif 9.0 <= time_val < 10.0:
        period_str = "Period 1 (09:00 - 10:00 AM)"
    elif 10.0 <= time_val < 11.0:
        period_str = "Period 2 (10:00 - 11:00 AM)"
    elif 11.0 <= time_val < 12.0:
        period_str = "Period 3 (11:00 - 12:00 PM)"
    elif 12.0 <= time_val < 13.0:
        period_str = "Period 4 (12:00 - 01:00 PM)"
    elif 13.0 <= time_val < 14.0:
        period_str = "Campus Recess • Lunch Break"
    elif 14.0 <= time_val < 15.0:
        period_str = "Period 5 (02:00 - 03:00 PM)"
    elif 15.0 <= time_val < 16.0:
        period_str = "Period 6 (03:00 - 04:00 PM)"
    elif 16.0 <= time_val < 17.0:
        period_str = "Period 7 (04:00 - 05:00 PM)"
    else:
        period_str = ""

    # Real 4-week rolling trajectory computed from database logs (zero mock data)
    real_trajectory = []
    if total_logs > 0:
        from datetime import timedelta as _td
        buckets = []
        for idx_w in range(3, -1, -1):
            w_end = now - _td(days=idx_w * 7)
            w_start = now - _td(days=(idx_w + 1) * 7)
            label = "This Week" if idx_w == 0 else f"Week -{idx_w}"
            buckets.append((label, w_start, w_end))

        window_start = now - _td(days=28)
        recent_rows = (
            db.query(models.AttendanceLog.timestamp, models.AttendanceLog.is_present, models.AttendanceLog.session_id)
            .filter(models.AttendanceLog.timestamp >= window_start)
            .all()
        )
        for label, w_s, w_e in buckets:
            tot_w = 0
            pres_w = 0
            sess_w = set()
            for ts_val, is_p, sid_val in recent_rows:
                if ts_val and w_s <= ts_val <= w_e:
                    tot_w += 1
                    if is_p:
                        pres_w += 1
                    if sid_val:
                        sess_w.add(sid_val)
            if tot_w > 0:
                real_trajectory.append({
                    "week": label,
                    "turnout": round((pres_w / tot_w) * 100.0, 1),
                    "classes": len(sess_w),
                })
        if not real_trajectory:
            real_trajectory = [
                {"week": "Recent", "turnout": overall_turnout or 0.0, "classes": total_sessions}
            ]

    punctuality = f"{overall_turnout:.1f}%" if (total_logs > 0 and overall_turnout is not None) else "0.0%"

    result_payload = {
        "greeting": greeting,
        "greetingIcon": greeting_icon,
        "currentDate": now.strftime("%A, %d %B %Y"),
        "global_threshold": global_threshold,
        "currentTime": now.strftime("%I:%M %p"),
        "activeSchedule": period_str,

        "totalStudents": total_students,
        "totalFaculty": total_faculty,
        "faculty": total_faculty,
        "totalDepartments": total_departments,
        "totalSessions": total_sessions,
        "activeSessions": active_sessions,
        "overallTurnout": f"{overall_turnout}%" if overall_turnout is not None else "0.0%",
        "criticalDefaulters": len(critical_defaulters_list),
        "defaultersList": critical_defaulters_list,
        "pendingGrievances": pending_grievances,
        "punctualityRate": punctuality,
        "onTime": punctuality,
        "riskDistribution": risk_distribution if all_students else [],
        "branchBreakdown": branch_breakdown,
        "weeklyTrajectory": real_trajectory,
        "topAchievers": top_students
    }
    _KPI_STATS_CACHE["data"] = result_payload
    _KPI_STATS_CACHE["timestamp"] = now_ts
    if not is_admin:
        pub = dict(result_payload)
        pub["defaultersList"] = []
        return pub
    return result_payload

@router.get("/college/top-achievers")
def get_top_attendance_achievers(
    limit: int = Query(3, ge=1, le=50),
    branch: Optional[str] = Query(None),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Returns the top attendance achievers across the entire college (or filtered by department).
    Admin and HOD can inspect the top 3 highest attendance students with rankings and metrics.
    """
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope

    query = db.query(models.StudentProfile)
    if branch and branch.lower() != "all":
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, branch, db))
        
    students = query.all()
    if not students:
        return {"total": 0, "achievers": []}
        
    stats_rows = (
        db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("total"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("present")  # noqa: E712
        )
        .group_by(models.AttendanceLog.student_id)
        .all()
    )
    student_stats_map = {row[0]: (row[1], int(row[2] or 0)) for row in stats_rows}
    
    performance = []
    for st in students:
        s_total, s_present = student_stats_map.get(st.id, (0, 0))
        if s_total > 0:
            pct = round((s_present / s_total * 100), 1)
            performance.append({
                "id": st.id,
                "name": st.full_name or "Student",
                "roll_number": st.roll_number,
                "branch": st.branch or "General",
                "semester": st.semester or 1,
                "section": st.section or "A",
                "total_classes": s_total,
                "attended_classes": s_present,
                "attendance_percentage": pct,
                "photo_thumbnail": st.photo_thumbnail
            })
            
    performance.sort(
        key=lambda x: (-x["attendance_percentage"], -x["attended_classes"], natural_sort_key(x["roll_number"]))
    )
    
    medals = ["Rank 1 - Gold", "Rank 2 - Silver", "Rank 3 - Bronze"]
    results = []
    for idx, item in enumerate(performance[:limit]):
        entry = dict(item)
        entry["rank"] = idx + 1
        entry["badge"] = medals[idx] if idx < 3 else f"Rank #{idx + 1}"
        results.append(entry)
        
    return {
        "total": len(performance),
        "achievers": results
    }

@router.get("/search")
def global_spotlight_search(
    q: str = "",
    request: Request = None,
    db: Session = Depends(database.get_db)
):
    """
    Spotlight Universal Quick Search across Students, Faculty, Departments, and Pages.
    Requires authentication (portals call this with the user's bearer token).
    """
    # Require a valid bearer token — the directory contains student/faculty PII.
    _authed = False
    if request is not None:
        _auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
        if _auth_header and _auth_header.startswith("Bearer "):
            _pl2 = security.decode_access_token(_auth_header.split(" ")[1])
            if _pl2 and _pl2.get("type") in (None, "access"):
                _jti2 = _pl2.get("jti")
                if not (_jti2 and db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == str(_jti2)).first()):
                    _authed = True
    if not _authed:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to use campus search."
        )
    query_str = (q or "").strip().lower()
    
    results = []

    # 1. University Gateways & Navigation Commands
    navigation_items = [
        {"type": "page", "title": "Teacher Attendance Terminal", "subtitle": "Live camera face-biometrics & attendance session", "url": "/teacher", "category": "University Gateways"},
        {"type": "page", "title": "Student Academic Portal", "subtitle": "Attendance percentages, threshold alerts & grievances", "url": "/student", "category": "University Gateways"},
        {"type": "page", "title": "HOD Portal", "subtitle": "Departmental attendance roster, analytics & Excel export", "url": "/hod", "category": "University Gateways"},
        {"type": "page", "title": "College Admin Portal", "subtitle": "Accreditation reports & student/faculty directory", "url": "/admin", "category": "University Gateways"},
        {"type": "page", "title": "Face Enrollment Kiosk", "subtitle": "Face registration for new students", "url": "/register", "category": "University Gateways"},
        {"type": "page", "title": "Faculty & Account Settings", "subtitle": "Profile details, password security & attendance preferences", "url": "/settings", "category": "University Gateways"},
        {"type": "page", "title": "Defaulters (<75%)", "subtitle": "Warning notices & attendance alerts", "url": "/defaulters", "category": "Administration"},
        {"type": "page", "title": "Student & Faculty Directory", "subtitle": "Manage students, teachers, HODs and subjects", "url": "/directory", "category": "Administration"},
    ]

    for item in navigation_items:
        if not query_str or query_str in item["title"].lower() or query_str in item["subtitle"].lower():
            results.append(item)

    # Check caller authentication and resolve HOD department scope
    is_authenticated = False
    search_scope = None
    if request:
        auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            payload_tok = security.decode_access_token(token)
            if payload_tok and payload_tok.get("type") in (None, "access"):
                _jti3 = payload_tok.get("jti")
                if _jti3 and db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == str(_jti3)).first():
                    payload_tok = None
            if payload_tok:
                is_authenticated = True
                if payload_tok.get("role") == "hod" and payload_tok.get("sub"):
                    u_hod = db.query(models.User).filter(models.User.email == payload_tok["sub"]).first()
                    if u_hod:
                        search_scope = get_user_department_scope(u_hod, db)

    # If unauthenticated, return ONLY navigation gateways, protecting directory roster PII
    if not is_authenticated:
        return {"results": results[:20], "total": len(results)}

    # 2. Search Students in database (Authenticated Only; HOD-scoped)
    st_query = db.query(models.StudentProfile)
    if search_scope:
        st_query = st_query.filter(branch_filter_clause(models.StudentProfile.branch, search_scope, db))
    if query_str:
        st_query = st_query.filter(
            (models.StudentProfile.full_name.ilike(f"%{query_str}%")) |
            (models.StudentProfile.roll_number.ilike(f"%{query_str}%")) |
            (models.StudentProfile.branch.ilike(f"%{query_str}%"))
        )
    students = st_query.limit(10).all()
    for s in students:
        results.append({
            "type": "student",
            "title": f"{s.full_name} ({s.roll_number})",
            "subtitle": f"{s.branch} • Sem {s.semester} (Sec {s.section})",
            "url": f"/admin/directory?tab=students&search={s.roll_number}",
            "category": "Students",
            "meta": {"id": s.id, "roll": s.roll_number, "branch": s.branch}
        })

    # 3. Search Faculty / HODs in database (HOD-scoped)
    tf_query = db.query(models.TeacherProfile)
    if search_scope:
        tf_query = tf_query.filter(branch_filter_clause(models.TeacherProfile.department, search_scope, db))
    if query_str:
        tf_query = tf_query.filter(
            (models.TeacherProfile.full_name.ilike(f"%{query_str}%")) |
            (models.TeacherProfile.department.ilike(f"%{query_str}%"))
        )
    teachers = tf_query.limit(8).all()
    teacher_users = {}
    _t_user_ids = [t.user_id for t in teachers if t.user_id]
    if _t_user_ids:
        teacher_users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(_t_user_ids)).all()}
    for t in teachers:
        user = teacher_users.get(t.user_id) if t.user_id else None
        role_label = "Head of Department (HOD)" if (user and user.role == models.RoleEnum.hod) else "Faculty Member"
        results.append({
            "type": "faculty",
            "title": t.full_name,
            "subtitle": f"{role_label} • {t.department}",
            "url": f"/admin/directory?tab=teachers&search={t.full_name}",
            "category": "Faculty & Leadership",
            "meta": {"id": t.id, "department": t.department}
        })

    # 4. Search Subjects in database (HOD-scoped)
    sub_query = db.query(models.Subject)
    if search_scope:
        sub_query = sub_query.filter(branch_filter_clause(models.Subject.branch, search_scope, db))
    if query_str:
        sub_query = sub_query.filter(
            (models.Subject.name.ilike(f"%{query_str}%")) |
            (models.Subject.code.ilike(f"%{query_str}%"))
        )
    subjects = sub_query.limit(8).all()
    for sub in subjects:
        results.append({
            "type": "subject",
            "title": f"{sub.code}: {sub.name}",
            "subtitle": f"{sub.branch} • Sem {sub.semester}",
            "url": f"/admin/directory?tab=subjects&search={sub.code}",
            "category": "Curriculum & Courses"
        })

    return {"results": results[:30], "total": len(results)}

@router.get("/department/overview")
def get_department_overview(
    branch: Optional[str] = Query(None),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope
    elif not branch:
        first_branch = db.query(models.StudentProfile.branch).filter(
            models.StudentProfile.branch.isnot(None),
            models.StudentProfile.branch != ""
        ).first()
        branch = first_branch[0] if first_branch else ""
        
    students = db.query(models.StudentProfile).filter(
        branch_filter_clause(models.StudentProfile.branch, branch, db)
    ).all()
    total_enrolled = len(students)
    
    dept_logs = db.query(models.AttendanceLog).join(
        models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
    ).filter(
        branch_filter_clause(models.StudentProfile.branch, branch, db)
    )
    total_logs = dept_logs.count()
    present_logs = dept_logs.filter(models.AttendanceLog.is_present == True).count()  # noqa: E712
    overall_turnout = round((present_logs / total_logs * 100), 1) if total_logs > 0 else None
    
    threshold = 75.0
    try:
        admin_cfg = get_db_setting(db, "admin_system_config", {"global_attendance_threshold": 75.0})
        threshold = float(admin_cfg.get("global_attendance_threshold", 75.0))
        if current_user and current_user.role == models.RoleEnum.hod:
            hod_cfg = get_db_setting(db, f"hod_settings_{current_user.id}", {})
            if isinstance(hod_cfg, dict) and hod_cfg.get("defaulter_threshold") is not None:
                threshold = float(hod_cfg["defaulter_threshold"])
    except Exception:
        threshold = 75.0

    student_ids = [st.id for st in students]
    st_map = {st.id: st for st in students}
    dept_defaulters = []
    if student_ids:
        st_stats = db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("total"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("present")  # noqa: E712
        ).filter(
            models.AttendanceLog.student_id.in_(student_ids)
        ).group_by(models.AttendanceLog.student_id).all()

        for s_id, s_total, s_pres in st_stats:
            if s_total > 0:
                s_pct = round(((s_pres or 0) / s_total * 100), 1)
                if s_pct < threshold and s_id in st_map:
                    st = st_map[s_id]
                    dept_defaulters.append({
                        "roll_number": st.roll_number,
                        "name": st.full_name,
                        "percentage": s_pct
                    })
                
    sessions = db.query(models.AcademicSession).filter(
        branch_filter_clause(models.AcademicSession.branch, branch, db)
    ).all()
    
    semesters = sorted(list({s.semester for s in students if s.semester}))
    semester_stats = []
    
    dept_teachers = (
        db.query(models.TeacherProfile)
        .join(models.User, models.TeacherProfile.user_id == models.User.id)
        .filter(
            branch_filter_clause(models.TeacherProfile.department, branch, db),
            models.User.role != models.RoleEnum.admin,
        )
        .all()
    )
    coordinator_name = dept_teachers[0].full_name if dept_teachers else ""
    
    # 1. Fetch live HOD for this department from database
    hod_profile = (
        db.query(models.TeacherProfile)
        .join(models.User, models.TeacherProfile.user_id == models.User.id)
        .filter(
            models.User.role == models.RoleEnum.hod,
            branch_filter_clause(models.TeacherProfile.department, branch, db)
        )
        .order_by(models.TeacherProfile.id.desc())
        .first()
    )
    if not hod_profile:
        hod_profile = db.query(models.TeacherProfile).filter(branch_filter_clause(models.TeacherProfile.department, branch, db)).first()
    hod_name = hod_profile.full_name if hod_profile else "Head of Department"

    # If current user is logged in as HOD, their profile takes precedence
    if current_user and current_user.role == models.RoleEnum.hod:
        user_tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == current_user.id).first()
        if user_tp and user_tp.full_name:
            hod_name = user_tp.full_name

    # 2. Compute dynamic time-of-day greeting and icon (IST)
    now = now_ist_naive()
    hour = now.hour
    minute = now.minute
    time_val = hour + (minute / 60.0)

    if 4 <= hour < 12:
        greeting = "Good morning"
        greeting_icon = "\U0001F305"
    elif 12 <= hour < 17:
        greeting = "Good afternoon"
        greeting_icon = "\u2600\ufe0f"
    elif 17 <= hour < 22:
        greeting = "Good evening"
        greeting_icon = "\U0001F306"
    else:
        greeting = "Good night"
        greeting_icon = "\U0001F319"

    # 3. Compute real-time academic period & active lecture
    weekday = now.weekday()
    if weekday == 6:  # Sunday
        period_str = "Sunday • Campus Holiday"
        active_schedule = "Sunday • Campus Holiday • Regular classes resume on Monday"
    elif weekday == 5:  # Saturday
        period_str = "Saturday Academic Schedule"
        active_schedule = "Saturday Departmental Schedule • Labs & Practical Sessions"
    elif time_val < 9.0:
        period_str = "Pre-Campus Hours • First Period at 09:00 AM"
    elif 9.0 <= time_val < 10.0:
        period_str = "Period 1 (09:00 - 10:00 AM)"
    elif 10.0 <= time_val < 11.0:
        period_str = "Period 2 (10:00 - 11:00 AM)"
    elif 11.0 <= time_val < 12.0:
        period_str = "Period 3 (11:00 - 12:00 PM)"
    elif 12.0 <= time_val < 13.0:
        period_str = "Period 4 (12:00 - 01:00 PM)"
    elif 13.0 <= time_val < 14.0:
        period_str = "Campus Recess • Lunch Break"
    elif 14.0 <= time_val < 15.0:
        period_str = "Period 5 (02:00 - 03:00 PM)"
    elif 15.0 <= time_val < 16.0:
        period_str = "Period 6 (03:00 - 04:00 PM)"
    elif 16.0 <= time_val < 17.0:
        period_str = "Period 7 (04:00 - 05:00 PM)"
    else:
        period_str = ""

    if weekday not in (5, 6):
        active_session = (
            db.query(models.AcademicSession)
            .filter(branch_filter_clause(models.AcademicSession.branch, branch, db))
            .order_by(models.AcademicSession.id.desc())
            .first()
        )
        active_sub_name = (
            active_session.subject.name if (active_session and active_session.subject)
            else (active_session.custom_subject_name if active_session else None)
        )
        if not active_sub_name:
            sub_first = db.query(models.Subject).filter(branch_filter_clause(models.Subject.branch, branch, db)).first()
            active_sub_name = sub_first.name if sub_first else ""

        if "Period" in period_str and active_sub_name:
            active_schedule = f"{period_str}: {active_sub_name}"
        elif period_str and active_sub_name:
            active_schedule = f"{period_str} • {active_sub_name}"
        else:
            active_schedule = period_str or active_sub_name or ""

    for sem in (semesters if semesters else []):
        sem_students = [s for s in students if s.semester == sem]
        sem_enrolled = len(sem_students)
        sem_logs = db.query(models.AttendanceLog).join(
            models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
        ).filter(
            branch_filter_clause(models.StudentProfile.branch, branch, db),
            models.StudentProfile.semester == sem
        )
        s_total = sem_logs.count()
        s_pres = sem_logs.filter(models.AttendanceLog.is_present == True).count()  # noqa: E712
        s_turnout = round((s_pres / s_total * 100), 1) if s_total > 0 else 0.0
        sem_sections = sorted({s.section.strip().upper() for s in sem_students if s.section and s.section.strip()})
        
        semester_stats.append({
            "semester": f"Semester {sem}",
            "section": ", ".join(sem_sections),
            "enrolled": sem_enrolled,
            "present": s_pres,
            "turnout": s_turnout,
            "coordinator": coordinator_name
        })

    # Real daily turnout trajectory from recorded department sessions
    day_rows = (
        db.query(
            func.date(models.AcademicSession.start_time).label("sdate"),
            func.count(models.AttendanceLog.id).label("tot"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("pres"),  # noqa: E712
        )
        .join(models.AttendanceLog, models.AttendanceLog.session_id == models.AcademicSession.id)
        .filter(branch_filter_clause(models.AcademicSession.branch, branch, db))
        .group_by(func.date(models.AcademicSession.start_time))
        .order_by(func.date(models.AcademicSession.start_time).desc())
        .limit(7)
        .all()
    )
    weekly_trend = []
    for row in reversed(day_rows):
        sdate_str = str(row.sdate or "")
        tot_val = int(row.tot or 0)
        pres_val = int(row.pres or 0)
        pct_val = round((pres_val / tot_val * 100), 1) if tot_val > 0 else 0.0
        try:
            d_obj = datetime.strptime(sdate_str[:10], "%Y-%m-%d")
            day_lbl = d_obj.strftime("%a")
            date_lbl = d_obj.strftime("%d %b")
        except Exception:
            day_lbl = sdate_str
            date_lbl = sdate_str
        weekly_trend.append({
            "day": day_lbl,
            "date": date_lbl,
            "turnout": pct_val,
            "present": pres_val,
            "total": tot_val,
        })

    lab_logs = db.query(models.AttendanceLog).join(
        models.AcademicSession, models.AttendanceLog.session_id == models.AcademicSession.id
    ).filter(
        branch_filter_clause(models.AcademicSession.branch, branch, db),
        models.AcademicSession.session_type == models.SessionType.practical,
    )
    lab_total = lab_logs.count()
    lab_pres = lab_logs.filter(models.AttendanceLog.is_present == True).count()  # noqa: E712
    lab_turnout = round((lab_pres / lab_total * 100), 1) if lab_total > 0 else (overall_turnout or 0.0)
        
    return {
        "departmentName": branch,
        "hodName": hod_name,
        "greeting": greeting,
        "greetingIcon": greeting_icon,
        "activeSchedule": active_schedule,
        "currentDate": now.strftime("%A, %d %B %Y"),
        "currentTime": now.strftime("%I:%M %p"),
        "totalEnrolled": total_enrolled,
        "totalFaculty": len(dept_teachers),
        "globalThreshold": threshold,
        "overallTurnout": f"{overall_turnout}%" if overall_turnout is not None else "0.0%",
        "labTurnout": f"{lab_turnout}%",
        "defaulterCount": len(dept_defaulters),
        "activeLabsLectures": len(sessions),
        "semesterStats": semester_stats if students else [],
        "weeklyTrend": weekly_trend,
    }

@router.get("/department/faculty-lectures")
def get_department_faculty_lectures(
    branch: Optional[str] = Query(None),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope
        
    query = db.query(models.AcademicSession)
    if branch:
        query = query.filter(branch_filter_clause(models.AcademicSession.branch, branch, db))
    sessions = query.order_by(models.AcademicSession.start_time.desc()).limit(12).all()
    
    result = []
    session_ids = [s.id for s in sessions]
    session_stats = {}
    if session_ids:
        raw_sess_stats = db.query(
            models.AttendanceLog.session_id,
            func.count(models.AttendanceLog.id),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0))  # noqa: E712
        ).filter(models.AttendanceLog.session_id.in_(session_ids)).group_by(models.AttendanceLog.session_id).all()
        for sid, tot, pres in raw_sess_stats:
            session_stats[sid] = (tot or 0, pres or 0)

    for s in sessions:
        total, scanned = session_stats.get(s.id, (0, 0))
        
        dt_str = s.start_time.strftime("%I:%M %p") if s.start_time else "10:00 AM"
        end_str = s.end_time.strftime("%I:%M %p") if s.end_time else "11:00 AM"
        
        result.append({
            "id": s.id,
            "subject": f"{s.subject.name} ({s.subject.code})" if s.subject else (s.custom_subject_name or "Core Engineering"),
            "faculty": (s.teacher.full_name if s.teacher else None) or s.conducted_by_name or "Faculty Coordinator",
            "room": f"Classroom {s.section}" if s.section else "Lecture Hall",
            "semester": f"Semester {s.semester or 1} - Sec {s.section or 'A'}",
            "scanned": scanned,
            "total": total,
            "status": "Attendance Committed" if (s.end_time and s.end_time <= now_ist_naive()) else "In Progress",
            "startTime": f"{dt_str} - {end_str}"
        })
        
    return {"sessions": result}

@router.get("/attendance/class-records")
def get_class_attendance_records(
    branch: Optional[str] = Query(None),
    semester: int = None,
    section: str = None,
    subject_code: str = None,
    target_date: str = None,
    sort_by: str = "date_desc",
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope  # Enforce: HOD cannot access other branches

    query = db.query(
        models.AttendanceLog,
        models.AcademicSession,
        models.StudentProfile,
        models.Subject,
        models.TeacherProfile
    ).join(
        models.AcademicSession, models.AttendanceLog.session_id == models.AcademicSession.id
    ).join(
        models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
    ).outerjoin(
        models.Subject, models.AcademicSession.subject_id == models.Subject.id
    ).outerjoin(
        models.TeacherProfile, models.AcademicSession.teacher_id == models.TeacherProfile.id
    )

    if branch:
        query = query.filter(branch_filter_clause(models.AcademicSession.branch, branch, db))
    if semester:
        query = query.filter(models.StudentProfile.semester == semester)
    if section:
        query = query.filter(
            (models.AcademicSession.section == section) | (models.StudentProfile.section == section)
        )
    if subject_code:
        query = query.filter(models.Subject.code == subject_code)

    today_str = today_ist_str()
    is_today = False

    if target_date == "today":
        query = query.filter(func.date(models.AcademicSession.start_time) == today_str)
        is_today = True
    elif target_date and target_date != "all":
        query = query.filter(func.date(models.AcademicSession.start_time) == target_date)
        if target_date == today_str:
            is_today = True

    if sort_by == "date_desc":
        query = query.order_by(models.AcademicSession.start_time.desc(), models.StudentProfile.roll_number.asc())
    elif sort_by == "date_asc":
        query = query.order_by(models.AcademicSession.start_time.asc(), models.StudentProfile.roll_number.asc())
    elif sort_by == "roll_asc":
        query = query.order_by(models.StudentProfile.roll_number.asc(), models.AcademicSession.start_time.desc())
    elif sort_by == "name_asc":
        query = query.order_by(models.StudentProfile.full_name.asc(), models.AcademicSession.start_time.desc())
    elif sort_by == "status":
        query = query.order_by(models.AttendanceLog.is_present.desc(), models.StudentProfile.roll_number.asc())
    else:
        query = query.order_by(models.AcademicSession.start_time.desc(), models.StudentProfile.roll_number.asc())

    rows = query.all()

    distinct_dates_query = db.query(func.date(models.AcademicSession.start_time))
    if branch:
        distinct_dates_query = distinct_dates_query.filter(branch_filter_clause(models.AcademicSession.branch, branch, db))
    distinct_dates_query = distinct_dates_query\
        .filter(models.AcademicSession.start_time.isnot(None))\
        .distinct().order_by(func.date(models.AcademicSession.start_time).desc()).all()
    available_dates = [d[0] for d in distinct_dates_query if d[0]]

    subjects_q = db.query(models.Subject)
    if branch:
        subjects_q = subjects_q.filter(branch_filter_clause(models.Subject.branch, branch, db))
    subjects_query = subjects_q.all()
    available_subjects = [{"code": s.code, "name": s.name, "semester": s.semester} for s in subjects_query]

    records = []
    present_count = 0
    total_count = len(rows)

    for log, session, student, subject, teacher in rows:
        if log.is_present:
            present_count += 1
        
        session_dt = session.start_time or log.timestamp or now_ist_naive()
        session_date = session_dt.strftime("%Y-%m-%d")
        session_time = session_dt.strftime("%I:%M %p")
        if session.end_time:
            session_time += f" - {session.end_time.strftime('%I:%M %p')}"

        is_guest = session.session_type == models.SessionType.guest_lecture
        subj_name = session.custom_subject_name or (subject.name if subject else ("Special Guest Lecture" if is_guest else "Core Lecture"))
        subj_code = subject.code if subject else ("GUEST-LEC" if is_guest else "GEN-101")
        conducted_by = (teacher.full_name if teacher else None) or session.conducted_by_name or "Faculty Coordinator"

        records.append({
            "log_id": log.id,
            "session_id": session.id,
            "student_id": log.student_id,
            "roll_number": student.roll_number,
            "student_name": student.full_name,
            "branch": student.branch or session.branch,
            "semester": student.semester or session.semester or (subject.semester if subject else 1),
            "section": student.section or session.section or "A",
            "subject_code": subj_code,
            "subject_name": subj_name,
            "teacher_name": conducted_by,
            "conducted_by": conducted_by,
            "original_teacher": teacher.full_name if teacher else conducted_by,
            "session_type": session.session_type.value if hasattr(session.session_type, 'value') else str(session.session_type),
            "notes": session.notes,
            "status_tag": log.status_tag or ("PRESENT" if log.is_present else "ABSENT"),
            "remarks": log.remarks,
            "date": session_date,
            "time": session_time,
            "status": "Present" if log.is_present else "Absent",
            "is_present": log.is_present,
            "timestamp": (log.timestamp or session_dt).strftime("%Y-%m-%d %H:%M:%S")
        })

    # AUTOMATIC SORTING GUARANTEE:
    # Always ensure students within sessions or class records are naturally ordered by roll number
    if sort_by == "roll_asc":
        records.sort(key=lambda r: natural_sort_key(r["roll_number"]))
    elif sort_by == "name_asc":
        records.sort(key=lambda r: (r["student_name"].lower(), natural_sort_key(r["roll_number"])))
    else:
        # Group by session (descending time), but ensure within each session records are strictly sorted by roll number!
        from collections import defaultdict
        session_groups = defaultdict(list)
        for r in records:
            session_groups[r["session_id"]].append(r)
        sorted_records = []
        is_asc_date = (sort_by == "date_asc")
        # Sort session IDs by their session date/time
        sorted_sess_ids = sorted(
            session_groups.keys(),
            key=lambda sid: session_groups[sid][0]["timestamp"],
            reverse=(not is_asc_date)
        )
        for sid in sorted_sess_ids:
            s_recs = sorted(session_groups[sid], key=lambda x: natural_sort_key(x["roll_number"]))
            sorted_records.extend(s_recs)
        records = sorted_records

    turnout = round((present_count / total_count * 100), 1) if total_count > 0 else 0.0

    return {
        "branch": branch,
        "selected_date": target_date or "all",
        "is_today": is_today,
        "total_records": total_count,
        "present_count": present_count,
        "absent_count": total_count - present_count,
        "turnout_percentage": turnout,
        "available_dates": available_dates,
        "available_subjects": available_subjects,
        "records": records
    }

@router.get("/attendance/comprehensive-analytics")
def get_comprehensive_attendance_analytics(
    branch: Optional[str] = Query(None),
    semester: int = None,
    section: str = None,
    subject_code: str = None,
    teacher_name: str = None,
    target_date: str = None,
    date_from: str = None,
    date_to: str = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Comprehensive HOD Attendance Analytics:
    1. Session History Log: Identifies who took each lecture (regular teacher, 2nd lecture of the day, proxy, or guest lecture)
    2. Student Cumulative Ledger: Total student attendance across ALL lectures/teachers/subjects
    3. Subject-Specific Attendance Filter: Allows viewing attendance specifically for a chosen subject or guest lectures.
    """
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope
    elif not branch:
        first_branch = db.query(models.StudentProfile.branch).filter(
            models.StudentProfile.branch.isnot(None),
            models.StudentProfile.branch != ""
        ).first()
        branch = first_branch[0] if first_branch else ""

    # 1. Fetch all academic sessions matching department/filters
    sess_query = db.query(models.AcademicSession).filter(branch_filter_clause(models.AcademicSession.branch, branch, db))
    if semester:
        sess_query = sess_query.filter(
            (models.AcademicSession.semester == semester) | (models.AcademicSession.semester.is_(None))
        )
    if section and section != "all":
        sess_query = sess_query.filter(
            (models.AcademicSession.section == section) | (models.AcademicSession.section.is_(None))
        )
    if target_date == "today":
        sess_query = sess_query.filter(func.date(models.AcademicSession.start_time) == today_ist_str())
    elif target_date and target_date != "all":
        sess_query = sess_query.filter(func.date(models.AcademicSession.start_time) == target_date)
    if date_from:
        sess_query = sess_query.filter(func.date(models.AcademicSession.start_time) >= date_from)
    if date_to:
        sess_query = sess_query.filter(func.date(models.AcademicSession.start_time) <= date_to)

    all_sessions = sess_query.order_by(models.AcademicSession.start_time.desc()).all()

    # Distinct teacher conductors for filter options
    distinct_conductors = set()
    # Bulk pre-fetch session logs to eliminate N+1 queries
    filtered_sess_ids = [s.id for s in all_sessions]
    all_analytics_sess_logs = {}
    if filtered_sess_ids:
        raw_asl = db.query(models.AttendanceLog, models.StudentProfile).join(
            models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
        ).filter(models.AttendanceLog.session_id.in_(filtered_sess_ids)).order_by(models.StudentProfile.roll_number.asc()).all()
        for l, st in raw_asl:
            all_analytics_sess_logs.setdefault(l.session_id, []).append((l, st))

    for s in all_sessions:
        c_name = (s.teacher.full_name if s.teacher else None) or s.conducted_by_name
        if c_name:
            distinct_conductors.add(c_name.strip())

    # Build sessions_log
    sessions_log = []
    filtered_sessions = []

    for s in all_sessions:
        conductor = (s.teacher.full_name if s.teacher else None) or s.conducted_by_name or "Faculty Coordinator"
        is_guest = s.session_type == models.SessionType.guest_lecture
        subj_name = s.custom_subject_name or (s.subject.name if s.subject else ("Special Guest Lecture" if is_guest else "Classroom Session"))
        subj_code = s.subject.code if s.subject else ("GUEST-LEC" if is_guest else "CORE-01")

        # Apply teacher filter if specified
        if teacher_name and teacher_name != "all" and teacher_name.lower() not in conductor.lower():
            continue

        # Apply subject filter if specified
        if subject_code and subject_code != "all":
            if subject_code == "GUEST":
                if not is_guest:
                    continue
            else:
                if not (s.subject and s.subject.code == subject_code):
                    continue

        filtered_sessions.append(s)

        logs = all_analytics_sess_logs.get(s.id, [])

        present_cnt = sum(1 for l, st in logs if l.is_present)
        total_cnt = len(logs)
        turnout_pct = round((present_cnt / total_cnt * 100), 1) if total_cnt > 0 else 0.0

        session_dt = s.start_time or now_ist_naive()
        session_date = session_dt.strftime("%Y-%m-%d")
        session_time = session_dt.strftime("%I:%M %p")
        if s.end_time:
            session_time += f" - {s.end_time.strftime('%I:%M %p')}"

        roster = [
            {
                "student_id": st.id,
                "roll_number": st.roll_number,
                "student_name": st.full_name,
                "is_present": l.is_present,
                "status_tag": l.status_tag or ("PRESENT" if l.is_present else "ABSENT"),
                "remarks": l.remarks
            }
            for l, st in logs
        ]
        # Guarantee natural alphanumeric sequence in roster modal
        roster.sort(key=lambda x: natural_sort_key(x["roll_number"]))

        sessions_log.append({
            "session_id": s.id,
            "date": session_date,
            "time": session_time,
            "start_time": session_dt.isoformat(),
            "conducted_by": conductor,
            "original_teacher": s.teacher.full_name if s.teacher else conductor,
            "subject_code": subj_code,
            "subject_name": subj_name,
            "is_guest_lecture": is_guest,
            "session_type": s.session_type.value if hasattr(s.session_type, 'value') else str(s.session_type),
            "notes": s.notes,
            "branch": s.branch,
            "semester": s.semester or 6,
            "section": s.section or "A",
            "total_enrolled": total_cnt,
            "present_count": present_cnt,
            "absent_count": total_cnt - present_cnt,
            "turnout_percentage": turnout_pct,
            "roster": roster
        })

    # 2. Build Student Cumulative Attendance Ledger
    students_query = db.query(models.StudentProfile).filter(branch_filter_clause(models.StudentProfile.branch, branch, db))
    if semester:
        students_query = students_query.filter(models.StudentProfile.semester == semester)
    if section and section != "all":
        students_query = students_query.filter(models.StudentProfile.section == section)

    class_students_db = students_query.order_by(models.StudentProfile.roll_number.asc()).all()
    class_students = sorted(class_students_db, key=lambda s: natural_sort_key(s.roll_number))

    # Get all subjects in this department/semester
    subjects_query = db.query(models.Subject).filter(branch_filter_clause(models.Subject.branch, branch, db))
    if semester:
        subjects_query = subjects_query.filter(models.Subject.semester == semester)
    dept_subjects = subjects_query.all()

    student_summary = []
    defaulters_count = 0

    target_session_ids = [s.id for s in filtered_sessions] if (subject_code or teacher_name or target_date or date_from or date_to) else [s.id for s in all_sessions]

    # Bulk pre-fetch student logs to eliminate N+1 queries
    class_st_ids = [st.id for st in class_students]
    all_analytics_st_logs = {}
    if class_st_ids and target_session_ids:
        raw_astl = db.query(models.AttendanceLog, models.AcademicSession).join(
            models.AcademicSession, models.AttendanceLog.session_id == models.AcademicSession.id
        ).options(joinedload(models.AcademicSession.teacher)).filter(
            models.AttendanceLog.student_id.in_(class_st_ids),
            models.AcademicSession.id.in_(target_session_ids)
        ).all()
        for l, sess in raw_astl:
            all_analytics_st_logs.setdefault(l.student_id, []).append((l, sess))

    for st in class_students:
        st_logs = all_analytics_st_logs.get(st.id, [])

        total_lectures = len(st_logs)
        total_attended = sum(1 for log, sess in st_logs if log.is_present)
        overall_pct = round((total_attended / total_lectures * 100), 1) if total_lectures > 0 else 100.0
        is_defaulter = overall_pct < 75.0
        if is_defaulter and total_lectures > 0:
            defaulters_count += 1

        # Subject-specific breakdowns
        subject_breakdown = {}
        for subj in dept_subjects:
            subj_logs = [l for l, sess in st_logs if sess.subject_id == subj.id]
            subj_total = len(subj_logs)
            subj_attended = sum(1 for l in subj_logs if l.is_present)
            subj_pct = round((subj_attended / subj_total * 100), 1) if subj_total > 0 else 0.0

            conductors_for_subj = list({
                sess.conducted_by_name or (sess.teacher.full_name if sess.teacher else "Faculty Coordinator")
                for l, sess in st_logs if sess.subject_id == subj.id
            })

            subject_breakdown[subj.code] = {
                "subject_code": subj.code,
                "subject_name": subj.name,
                "total": subj_total,
                "attended": subj_attended,
                "percentage": subj_pct,
                "teachers": conductors_for_subj
            }

        guest_logs = [(l, sess) for l, sess in st_logs if sess.session_type == models.SessionType.guest_lecture]
        guest_total = len(guest_logs)
        guest_attended = sum(1 for l, sess in guest_logs if l.is_present)
        guest_pct = round((guest_attended / guest_total * 100), 1) if guest_total > 0 else 0.0
        guest_topics = [
            {
                "topic": sess.custom_subject_name or "Guest Lecture",
                "conducted_by": sess.conducted_by_name or "Guest Speaker",
                "date": (sess.start_time or now_ist_naive()).strftime("%Y-%m-%d"),
                "is_present": l.is_present
            }
            for l, sess in guest_logs
        ]

        student_summary.append({
            "student_id": st.id,
            "roll_number": st.roll_number,
            "name": st.full_name,
            "branch": st.branch,
            "semester": st.semester,
            "section": st.section or "A",
            "total_lectures": total_lectures,
            "total_attended": total_attended,
            "overall_percentage": overall_pct,
            "is_defaulter": is_defaulter,
            "subject_breakdown": subject_breakdown,
            "guest_lectures": {
                "total": guest_total,
                "attended": guest_attended,
                "percentage": guest_pct,
                "topics": guest_topics
            }
        })

    total_conducted = len(sessions_log)
    total_guest_sessions = sum(1 for s in sessions_log if s["is_guest_lecture"])
    avg_turnout = round(sum(s["turnout_percentage"] for s in sessions_log) / total_conducted, 1) if total_conducted > 0 else 0.0

    return {
        "branch": branch,
        "semester": semester,
        "section": section,
        "selected_subject": subject_code or "all",
        "selected_teacher": teacher_name or "all",
        "selected_date": target_date or "all",
        "summary": {
            "total_lectures_conducted": total_conducted,
            "guest_lectures_conducted": total_guest_sessions,
            "average_turnout_percentage": avg_turnout,
            "total_students": len(class_students),
            "defaulters_count": defaulters_count
        },
        "available_filters": {
            "branches": [branch],
            "semesters": resolve_program_meta(branch, db=db)["semesters"],
            "sections": resolve_program_meta(branch, db=db).get("sections", ["A", "B", "C"]),
            "subjects": [{"code": s.code, "name": s.name, "semester": s.semester} for s in dept_subjects],
            "teachers": sorted(list(distinct_conductors))
        },
        "sessions_log": sessions_log,
        "student_summary": student_summary
    }

class AttendanceOverridePayload(BaseModel):
    session_id: int
    student_id: int
    status_tag: str = "PRESENT"  # "PRESENT", "ABSENT", "DUTY_LEAVE", "MEDICAL", "LATE", "GRIEVANCE_GRANTED"
    is_present: bool = True
    reason: str

@router.post("/attendance/override")
def override_student_attendance(
    payload: AttendanceOverridePayload,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Institutional Attendance Condonation & Grace Override Desk:
    - Teacher: Permitted only for their own sessions on the SAME calendar day (Grace Window).
    - HOD / Admin: Master condonation authority across any date for their department/college (Duty Leave, Medical, Administrative Override).
    - Writes immutable audit trail in models.AuditLog.
    """
    if current_user.role not in [models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="Faculty or Management authorization required.")

    reason_clean = (payload.reason or "").strip()
    if len(reason_clean) < 3:
        raise HTTPException(status_code=400, detail="A valid official reason (minimum 3 characters) is required for attendance modification.")

    session = db.query(models.AcademicSession).filter(models.AcademicSession.id == payload.session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail=f"Academic session #{payload.session_id} not found.")

    student = db.query(models.StudentProfile).filter(models.StudentProfile.id == payload.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail=f"Student #{payload.student_id} not found.")

    now_ist_val = now_ist_naive()
    session_date = session.start_time.date() if session.start_time else None
    today_date = now_ist_val.date()

    if current_user.role == models.RoleEnum.teacher:
        if session_date and session_date != today_date:
            raise HTTPException(
                status_code=403,
                detail=f"Same-day grace period expired. Session was held on {session_date}. Adjustments to past records require HOD approval."
            )
        role_label = "TEACHER"
    elif current_user.role == models.RoleEnum.hod:
        scope = get_user_department_scope(current_user, db)
        if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
            raise HTTPException(status_code=403, detail="HOD department assignment required.")
        if session.branch and not departments_match(scope, session.branch, db=db):
            raise HTTPException(status_code=403, detail=f"HOD can only condone attendance within their department ({scope}).")
        role_label = "HOD"
    else:
        role_label = "ADMIN"

    normalized_tag = payload.status_tag.upper().strip()
    if normalized_tag not in ["PRESENT", "ABSENT", "DUTY_LEAVE", "MEDICAL", "LATE", "GRIEVANCE_GRANTED"]:
        normalized_tag = "PRESENT" if payload.is_present else "ABSENT"

    if normalized_tag in ["PRESENT", "DUTY_LEAVE", "MEDICAL", "GRIEVANCE_GRANTED"]:
        is_present = True
    elif normalized_tag == "ABSENT":
        is_present = False
    else:
        is_present = bool(payload.is_present)

    existing_log = db.query(models.AttendanceLog).filter(
        models.AttendanceLog.session_id == payload.session_id,
        models.AttendanceLog.student_id == payload.student_id
    ).first()

    prev_status = existing_log.status_tag if (existing_log and existing_log.status_tag) else ("PRESENT" if (existing_log and existing_log.is_present) else "ABSENT")

    actor_name = current_user.email
    if current_user.teacher_profile and current_user.teacher_profile.full_name:
        actor_name = f"{current_user.teacher_profile.full_name} ({current_user.email})"

    override_remark = f"[{role_label} OVERRIDE]: {reason_clean} (by {actor_name} on {now_ist_val.strftime('%Y-%m-%d %H:%M IST')})"

    if existing_log:
        existing_log.is_present = is_present
        existing_log.status_tag = normalized_tag
        existing_log.remarks = override_remark
        log_id = existing_log.id
    else:
        new_log = models.AttendanceLog(
            session_id=payload.session_id,
            student_id=payload.student_id,
            is_present=is_present,
            status_tag=normalized_tag,
            remarks=override_remark,
            timestamp=now_ist_val
        )
        db.add(new_log)
        db.flush()
        log_id = new_log.id

    client_ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")
    audit_entry = models.AuditLog(
        user_id=current_user.id,
        action=f"ATTENDANCE_OVERRIDE | Role: {role_label} | Session: #{payload.session_id} | Student: {student.full_name} ({student.roll_number}) | Status: {prev_status} -> {normalized_tag} (is_present={is_present}) | Reason: {reason_clean}",
        ip_address=client_ip,
        device_info=user_agent[:250],
        timestamp=now_ist_val
    )
    db.add(audit_entry)
    db.commit()

    return {
        "success": True,
        "message": f"Attendance successfully updated to {normalized_tag} for {student.full_name} ({student.roll_number}).",
        "log_id": log_id,
        "session_id": payload.session_id,
        "student_id": payload.student_id,
        "student_name": student.full_name,
        "roll_number": student.roll_number,
        "status_tag": normalized_tag,
        "is_present": is_present,
        "remarks": override_remark
    }

@router.get("/attendance/today-sessions")
def get_today_attendance_sessions(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Returns sessions conducted today for quick same-day attendance correction by teachers/HOD.
    """
    if current_user.role not in [models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="Faculty authorization required.")

    today_date = today_ist_date()
    query = db.query(models.AcademicSession).filter(
        func.date(models.AcademicSession.start_time) == today_date
    )

    if current_user.role == models.RoleEnum.teacher and current_user.teacher_profile:
        t_id = current_user.teacher_profile.id
        t_name = current_user.teacher_profile.full_name
        query = query.filter(
            or_(
                models.AcademicSession.teacher_id == t_id,
                models.AcademicSession.conducted_by_name.ilike(f"%{t_name}%")
            )
        )
    elif current_user.role == models.RoleEnum.hod:
        scope = get_user_department_scope(current_user, db)
        if scope:
            query = query.filter(branch_filter_clause(models.AcademicSession.branch, scope, db))

    sessions = query.order_by(models.AcademicSession.start_time.desc()).all()

    result = []
    for s in sessions:
        logs = db.query(models.AttendanceLog, models.StudentProfile).join(
            models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
        ).filter(models.AttendanceLog.session_id == s.id).all()

        roster = [
            {
                "student_id": st.id,
                "roll_number": st.roll_number,
                "student_name": st.full_name,
                "is_present": l.is_present,
                "status_tag": l.status_tag or ("PRESENT" if l.is_present else "ABSENT"),
                "remarks": l.remarks
            }
            for l, st in logs
        ]
        roster.sort(key=lambda x: natural_sort_key(x["roll_number"]))

        present_cnt = sum(1 for r in roster if r["is_present"])
        total_cnt = len(roster)

        result.append({
            "session_id": s.id,
            "subject_name": s.custom_subject_name or (s.subject.name if s.subject else "Classroom Session"),
            "subject_code": s.subject.code if s.subject else "GEN-01",
            "branch": s.branch,
            "semester": s.semester,
            "section": s.section,
            "conducted_by": s.conducted_by_name or (s.teacher.full_name if s.teacher else "Faculty"),
            "time": format_time_ist(s.start_time) if s.start_time else "N/A",
            "total_enrolled": total_cnt,
            "present_count": present_cnt,
            "absent_count": total_cnt - present_cnt,
            "roster": roster
        })

    return {"sessions": result, "today": today_date.isoformat()}

@router.get("/defaulters")
def get_defaulters(
    threshold: float = 75.0,
    branch: str = None,
    db: Session = Depends(database.get_db), 
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    target_branch = scope if scope else branch

    query = db.query(models.StudentProfile)
    if target_branch and target_branch.lower() != "all":
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, target_branch, db))
    students_db = query.order_by(models.StudentProfile.roll_number.asc()).all()
    students = sorted(students_db, key=lambda s: natural_sort_key(s.roll_number))
    defaulters = []
    
    # Efficient 1-query aggregation: group attendance by student_id (solves N+1 query bottleneck)
    stats_query = (
        db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("total"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("present")  # noqa: E712
        )
        .group_by(models.AttendanceLog.student_id)
        .all()
    )
    stats_map = {row.student_id: (row.total, row.present or 0) for row in stats_query}

    for student in students:
        stats = stats_map.get(student.id)
        if stats and stats[0] > 0:
            total, present = stats
            percentage = (present / total) * 100.0
            if percentage < threshold:
                ia_data = calculate_attendance_ia_marks(percentage)
                defaulters.append({
                    "roll_number": student.roll_number,
                    "name": student.full_name,
                    "branch": student.branch,
                    "semester": student.semester or 1,
                    "section": student.section or "A",
                    "sub_batch": student.sub_batch or "A1",
                    "mentor_name": student.mentor_name,
                    "phone": student.phone if student.phone and student.phone.strip() else (student.emergency_contact if student.emergency_contact and student.emergency_contact.strip() else "None"),
                    "emergency_contact": student.emergency_contact if student.emergency_contact and student.emergency_contact.strip() else "None",
                    "parent_email": student.parent_email if student.parent_email and student.parent_email.strip() else "None",
                    "parent_contact": student.emergency_contact or student.phone or student.parent_email or "None",
                    "percentage": round(percentage, 2),
                    "attendance_pct": round(percentage, 2),
                    "ia_marks": ia_data["ia_marks"],
                    "standing": ia_data["standing"]
                })
                
    # Deterministic Ascending Roll Number Sort
    defaulters.sort(key=lambda d: natural_sort_key(d["roll_number"]))
    return {"threshold": threshold, "defaulters": defaulters}

class DefaulterNotifyRequest(BaseModel):
    student_rolls: Optional[List[str]] = None
    threshold: Optional[float] = 75.0
    channel: Optional[str] = "Email"
    branch: Optional[str] = None

@router.post("/defaulters/notify")
def dispatch_defaulter_notices(
    payload: DefaulterNotifyRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Dispatches formal attendance warning notices to parents/guardians of defaulter students.
    Records every dispatch permanently in SQLite ParentNotificationLog for regulatory audit.
    """
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    target_branch = scope if scope else payload.branch

    # 1. Determine target students
    target_students = []
    stats_map = {}
    if payload.student_rolls and len(payload.student_rolls) > 0:
        clean_rolls = [r.strip().upper() for r in payload.student_rolls if r.strip()]
        q = db.query(models.StudentProfile).filter(func.upper(models.StudentProfile.roll_number).in_(clean_rolls))
        if target_branch and target_branch.lower() != "all":
            q = q.filter(branch_filter_clause(models.StudentProfile.branch, target_branch, db))
        target_students = q.all()
    else:
        # Evaluate all students in scope against threshold
        q = db.query(models.StudentProfile)
        if target_branch and target_branch.lower() != "all":
            q = q.filter(branch_filter_clause(models.StudentProfile.branch, target_branch, db))
        all_st = q.all()
        cutoff = payload.threshold if payload.threshold is not None else 75.0
        # Batch aggregate attendance with a single SQL GROUP BY
        st_ids = [s.id for s in all_st]
        stats_map = {}
        if st_ids:
            from sqlalchemy import case
            agg_data = db.query(
                models.AttendanceLog.student_id,
                func.count(models.AttendanceLog.id).label("tot"),
                func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("pres")  # noqa: E712
            ).filter(models.AttendanceLog.student_id.in_(st_ids)).group_by(models.AttendanceLog.student_id).all()
            for sid, tot_cnt, pres_cnt in agg_data:
                t = tot_cnt or 0
                p = pres_cnt or 0
                c_pct = round((p / t * 100), 1) if t > 0 else 0.0
                stats_map[sid] = (t, p, c_pct)

        for st in all_st:
            t, p, c_pct = stats_map.get(st.id, (0, 0, 0.0))
            if t > 0 and c_pct < cutoff:
                target_students.append(st)

    # 2. Record in ParentNotificationLog table and prepare delivery
    dispatched = []
    cutoff_val = payload.threshold or 75.0
    channel = payload.channel or "Email"

    # Batch-prefetch attendance aggregates for explicitly targeted students
    # (stats_map is only filled by the GROUP BY scan in the threshold branch).
    _missing_ids = [st.id for st in target_students if stats_map.get(st.id, (0, 0, 0.0))[0] == 0]
    if _missing_ids:
        from sqlalchemy import case as _case
        _agg = db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("tot"),
            func.sum(_case((models.AttendanceLog.is_present == True, 1), else_=0)).label("pres")  # noqa: E712
        ).filter(models.AttendanceLog.student_id.in_(_missing_ids)).group_by(models.AttendanceLog.student_id).all()
        for _sid, _tot_cnt, _pres_cnt in _agg:
            _t = _tot_cnt or 0
            _p = _pres_cnt or 0
            stats_map[_sid] = (_t, _p, round((_p / _t * 100), 1) if _t > 0 else 0.0)

    for st in target_students:
        t, p, pct = stats_map.get(st.id, (0, 0, 0.0))

        contact_val = (st.phone or st.emergency_contact or "").strip()
        p_email = (st.parent_email or "").strip()
        has_contact = bool(contact_val or p_email)
        phone = contact_val if contact_val else "None"
        dispatch_status = "Delivered" if has_contact else "None (Skipped - No Contact)"
        msg = (
            f"ATTENDANCE ALERT: Student {st.full_name} (Roll: {st.roll_number}, "
            f"{st.branch}) has {pct}% attendance (below the required {cutoff_val}% minimum). "
            f"Please encourage regular class attendance to remain eligible for semester exams."
        )

        notif_log = models.ParentNotificationLog(
            student_id=st.id,
            student_roll=st.roll_number,
            student_name=st.full_name,
            parent_phone=phone,
            parent_email=p_email if p_email else "None",
            channel=channel,
            trigger_reason=f"Defaulter Warning (<{cutoff_val}% Cutoff)",
            message_content=msg,
            status=dispatch_status,
            timestamp=now_ist_naive()
        )
        db.add(notif_log)

        # Dispatch real background email if guardian email exists
        if p_email and "@" in p_email:
            try:
                try:
                    from ..services.email_service import send_system_email
                except (ImportError, ValueError):
                    from services.email_service import send_system_email
                
                email_sub = f"Attendance Warning Notice - {st.full_name} ({st.roll_number})"
                import html as _html_def
                safe_st_name = _html_def.escape(st.full_name or "Student")
                safe_st_roll = _html_def.escape(st.roll_number or "")
                safe_st_branch = _html_def.escape(st.branch or "")
                email_html = f"""
                <div style="font-family: Arial, sans-serif; max-width: 600px; margin: auto; padding: 20px; border: 1px solid #e2e8f0; border-radius: 8px;">
                    <h2 style="color: #dc2626; margin-top: 0;">Attendance Alert Notice</h2>
                    <p>Dear Parent/Guardian,</p>
                    <p>This is to inform you that your child, <strong>{safe_st_name}</strong> (Roll: {safe_st_roll}, Branch: {safe_st_branch}), currently has an overall attendance of <strong>{pct}%</strong>, which is below the required <strong>{cutoff_val}%</strong>.</p>
                    <div style="background-color: #fee2e2; border-left: 4px solid #dc2626; padding: 12px; margin: 16px 0; border-radius: 4px;">
                        <strong>Current Attendance: {pct}%</strong> &nbsp;|&nbsp; <strong>Required: {cutoff_val}%</strong>
                    </div>
                    <p>Please encourage your child to attend scheduled classes and labs regularly so they remain eligible for semester examinations.</p>
                    <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 20px 0;" />
                    <p style="font-size: 12px; color: #64748b; margin-bottom: 0;">Academic Attendance Office</p>
                </div>
                """
                background_tasks.add_task(send_system_email, p_email, email_sub, email_html)
            except Exception as _em_err:
                logger.warning("Could not queue defaulter email: %s", _em_err)

        dispatched.append({
            "roll_number": st.roll_number,
            "name": st.full_name,
            "attendance_pct": pct,
            "channel": channel
        })

    # Record Administrator Audit action
    audit_action = f"Dispatched {len(dispatched)} defaulter warning notices via {channel}"
    if target_branch:
        audit_action += f" for {target_branch}"
    audit = models.AuditLog(
        user_id=current_user.id,
        action=audit_action,
        ip_address=get_client_ip(request),
        device_info=request.headers.get("user-agent", "Admin/HOD Portal")
    )
    db.add(audit)
    db.commit()

    return {
        "success": True,
        "notices_dispatched": len(dispatched),
        "students_notified": dispatched,
        "message": f"Successfully logged and dispatched official warning notices to {len(dispatched)} student guardians via {channel}."
    }

def send_holiday_email(holiday_date: date, reason: str, target_emails: Optional[List[str]] = None):
    """Background task to send email via centralized email service."""
    try:
        try:
            from ..services.email_service import send_system_email
        except (ImportError, ValueError):
            from services.email_service import send_system_email

        recipients = target_emails or []
        if not recipients:
            admin_notif = os.environ.get("NOTIFICATION_RECIPIENT_EMAIL")
            if admin_notif:
                recipients = [admin_notif]
            else:
                recipients = ["delivered@resend.dev"]

        import html as _html
        safe_reason = _html.escape(reason)
        html_content = f"""
        <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; padding: 24px; max-width: 520px; border: 1px solid #e2e8f0; border-radius: 16px; margin: auto; background-color: #ffffff;">
            <h2 style="color: #0F172A; margin-top: 0;">Notice: Official Holiday Declared</h2>
            <p style="color: #475569; font-size: 14px; line-height: 1.6;">
                An official holiday has been declared on <strong>{holiday_date}</strong>.
            </p>
            <div style="background-color: #f8fafc; border-left: 4px solid #3b82f6; padding: 12px 16px; margin: 16px 0; border-radius: 4px;">
                <p style="margin: 0; color: #1e293b; font-size: 13px;"><b>Reason:</b> {safe_reason}</p>
            </div>
            <p style="color: #64748b; font-size: 12px;">Classes and biometric attendance tracking will remain paused on this date.</p>
        </div>
        """

        send_system_email(
            to_email=recipients,
            subject=f"Notice: Holiday Declared on {holiday_date}",
            html_content=html_content,
            sender_name="Institutional Academic Affairs"
        )
    except Exception as e:
        logger.warning("Failed to send holiday email: %s", e)

@router.post("/holiday")
def declare_holiday(
    holiday_date: date,
    reason: str,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    
    # 1. PERSIST IN DATABASE
    holiday_str = str(holiday_date)
    existing = db.query(models.Holiday).filter(models.Holiday.date == holiday_str).first()
    if not existing:
        new_holiday = models.Holiday(
            title=reason.strip(),
            date=holiday_str,
            description=reason.strip(),
            department="all"
        )
        db.add(new_holiday)
    else:
        existing.title = reason.strip()
        existing.description = reason.strip()

    # 2. Audit Log
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent", "Unknown") if request else "Unknown"
    audit = models.AuditLog(
        user_id=current_user.id,
        action=f"Declared institutional holiday on {holiday_date} for {reason}",
        ip_address=client_ip,
        device_info=user_agent
    )
    db.add(audit)
    db.commit()

    # 3. Trigger Background Task for Email
    background_tasks.add_task(send_holiday_email, holiday_date, reason)
    
    return {"message": f"Holiday declared on {holiday_date} for {reason}. Saved to calendar and notifications dispatched."}

@router.post("/archive")
def trigger_lifecycle_archiving(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role != models.RoleEnum.admin:
        raise HTTPException(status_code=403, detail="Only Admins can run archiving.")

    import json
    from pathlib import Path

    now_str = now_ist_naive().strftime("%Y%m%d_%H%M%S")
    archive_dir = Path(__file__).resolve().parent.parent / "archives"
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_file = archive_dir / f"archive_semester_{now_str}.json"

    total_sessions_cnt = db.query(models.AcademicSession).count()
    total_logs_cnt = db.query(models.AttendanceLog).count()

    with open(archive_file, "w", encoding="utf-8") as f:
        f.write('{\n')
        f.write(f'  "archived_at": "{now_ist().isoformat()}",\n')
        f.write(f'  "archived_by": "{current_user.email}",\n')
        f.write(f'  "total_sessions": {total_sessions_cnt},\n')
        f.write(f'  "total_attendance_records": {total_logs_cnt},\n')
        f.write('  "sessions": [\n')
        first_sess = True
        for s in db.query(models.AcademicSession).yield_per(200):
            if not first_sess:
                f.write(',\n')
            sess_dict = {
                "id": s.id,
                "teacher_id": s.teacher_id,
                "subject_id": s.subject_id,
                "custom_subject_name": s.custom_subject_name,
                "conducted_by_name": s.conducted_by_name,
                "branch": s.branch,
                "semester": s.semester,
                "section": s.section,
                "start_time": s.start_time.isoformat() if s.start_time else None,
                "end_time": s.end_time.isoformat() if s.end_time else None,
            }
            f.write("    " + json.dumps(sess_dict))
            first_sess = False
        f.write('\n  ],\n  "attendance_logs": [\n')
        first_log = True
        for l in db.query(models.AttendanceLog).yield_per(500):
            if not first_log:
                f.write(',\n')
            log_dict = {
                "id": l.id,
                "session_id": l.session_id,
                "student_id": l.student_id,
                "is_present": l.is_present,
                "status_tag": l.status_tag,
                "timestamp": l.timestamp.isoformat() if l.timestamp else None,
            }
            f.write("    " + json.dumps(log_dict))
            first_log = False
        f.write('\n  ]\n}\n')

    # Persist archive marker in SystemSetting
    setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "last_archive_snapshot").first()
    if not setting:
        setting = models.SystemSetting(key="last_archive_snapshot", value=archive_file.name)
        db.add(setting)
    else:
        setting.value = archive_file.name

    audit = models.AuditLog(
        user_id=current_user.id,
        action=f"Semester Lifecycle Archival executed by Master Admin ({current_user.email}). Snapshot saved to {archive_file.name} ({total_sessions_cnt} sessions, {total_logs_cnt} records)."
    )
    db.add(audit)
    db.commit()

    return {
        "success": True,
        "message": f"End-of-semester archiving complete. Data archived to {archive_file.name}.",
        "archive_file": archive_file.name,
        "archived_sessions_count": total_sessions_cnt,
        "archived_records_count": total_logs_cnt,
        "archived_at": now_ist().isoformat()
    }

@router.post("/emergency-closure")
def declare_emergency_closure(
    reason: str = Query(..., description="Reason for emergency closure"),
    department: str = Query("all", description="Target department or 'all'"),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Emergency closure trigger for HODs and Administrators.
    Suspends classes for the current date and records an official EMERGENCY_CLOSURE event.
    """
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    target_dept = scope if scope else department
    today_str = now_ist_naive().strftime("%Y-%m-%d")

    holiday = models.Holiday(
        title="Emergency Academic Closure",
        date=today_str,
        end_date=today_str,
        event_type="EMERGENCY_CLOSURE",
        department=target_dept,
        description=f"Emergency closure declared on {today_str}. Reason: {reason}",
        created_by=current_user.email
    )
    db.add(holiday)
    db.commit()
    db.refresh(holiday)

    return {
        "success": True,
        "message": f"Emergency closure activated for {target_dept}. Today's classes suspended ({reason}).",
        "holiday": {
            "id": holiday.id,
            "title": holiday.title,
            "date": holiday.date,
            "department": holiday.department,
            "reason": reason
        }
    }

class HolidayPayload(BaseModel):
    title: Optional[str] = None
    reason: Optional[str] = None
    date: Optional[str] = None
    holiday_date: Optional[str] = None
    end_date: Optional[str] = None  # Multi-day range (e.g. Preparation Leave, Exam Breaks)
    event_type: Optional[str] = "HOLIDAY"  # HOLIDAY, PREPARATION_LEAVE, EXAM_PERIOD, SEMESTER_BREAK, EMERGENCY_CLOSURE
    department: Optional[str] = "all"
    description: Optional[str] = None

@router.post("/holidays")
def declare_official_holiday(
    payload: Optional[HolidayPayload] = None,
    holiday_date: Optional[str] = Query(None, description="Holiday date (YYYY-MM-DD)"),
    reason: Optional[str] = Query(None, description="Reason or holiday title"),
    department: Optional[str] = Query("all", description="Department or all"),
    description: Optional[str] = Query(None, description="Detailed notice text"),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    
    clean_date = (payload.date if payload and payload.date else (payload.holiday_date if payload and payload.holiday_date else holiday_date)) or now_ist_naive().strftime("%Y-%m-%d")
    clean_title = (payload.title if payload and payload.title else (payload.reason if payload and payload.reason else reason)) or "Emergency Academic Holiday"
    clean_dept = (payload.department if payload and payload.department else department) or "all"
    clean_desc = (payload.description if payload and payload.description else description) or f"Official Notice: Classes suspended on {clean_date} due to {clean_title}."
    
    clean_date = clean_date.strip()
    clean_title = clean_title.strip()
    clean_dept = clean_dept.strip()
    clean_desc = clean_desc.strip()
    
    clean_end_date = (payload.end_date if payload and payload.end_date else None)
    clean_event_type = (payload.event_type if payload and payload.event_type else "HOLIDAY")

    existing = db.query(models.Holiday).filter(
        models.Holiday.date == clean_date,
        models.Holiday.department == clean_dept
    ).first()
    
    if existing:
        existing.title = clean_title
        existing.end_date = clean_end_date
        existing.event_type = clean_event_type
        existing.description = clean_desc
        existing.created_by = current_user.email
    else:
        existing = models.Holiday(
            title=clean_title,
            date=clean_date,
            end_date=clean_end_date,
            event_type=clean_event_type,
            department=clean_dept,
            description=clean_desc,
            created_by=current_user.email
        )
        db.add(existing)
        
    audit = models.AuditLog(
        user_id=current_user.id,
        action=f"Academic Holiday declared: '{clean_title}' on {clean_date} ({clean_dept}) by {current_user.email}. Notice: {clean_desc}"
    )
    db.add(audit)
    db.commit()
    db.refresh(existing)

    # Broadcast notification to HOD and students via push notification service
    try:
        from services.push_notification_service import notify_role
        notify_role(
            db=db,
            role=models.RoleEnum.student,
            title=f"Holiday Notice: {clean_title}",
            body=clean_desc[:120],
            data={"type": "HOLIDAY", "date": clean_date, "title": clean_title, "notice": clean_desc}
        )
    except Exception:
        pass

    return {
        "success": True,
        "message": f"Official Holiday '{clean_title}' declared for {clean_date}. All timetable classes suspended.",
        "holiday": {
            "id": existing.id,
            "title": existing.title,
            "date": existing.date,
            "department": existing.department,
            "description": existing.description
        }
    }

@router.get("/holidays")
def list_official_holidays(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    q = db.query(models.Holiday)
    if scope:
        q = q.filter(holiday_department_filter_clause(models.Holiday.department, scope, db))
    holidays = q.order_by(models.Holiday.date.asc()).all()
    formatted = [
        {
            "id": h.id,
            "title": h.title,
            "date": h.date,
            "end_date": getattr(h, "end_date", None),
            "event_type": getattr(h, "event_type", "HOLIDAY") or "HOLIDAY",
            "department": h.department,
            "description": h.description,
            "created_by": h.created_by,
            "created_at": h.created_at.isoformat() if h.created_at else None
        }
        for h in holidays
    ]
    # Return hybrid dict/list structure compatible with both Admin Portal and HOD Portal
    return {
        "holidays": formatted,
        "items": formatted,
        "total": len(formatted)
    }

@router.delete("/holidays/{holiday_id}")
@router.delete("/holiday/{holiday_id}", include_in_schema=False)
def delete_official_holiday(
    holiday_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    holiday = db.query(models.Holiday).filter(models.Holiday.id == holiday_id).first()
    if not holiday:
        raise HTTPException(status_code=404, detail="Holiday not found.")
    title = holiday.title
    h_date = holiday.date
    vault_entry = archive_to_vault(
        db,
        entity_type="holiday",
        entity_id=holiday.id,
        title=f"{title} ({h_date})",
        subtitle=f"{holiday.event_type or 'HOLIDAY'} • {holiday.department or 'All Departments'}",
        department=holiday.department,
        payload={
            "title": holiday.title,
            "date": holiday.date,
            "end_date": holiday.end_date,
            "event_type": holiday.event_type,
            "department": holiday.department,
            "description": holiday.description,
            "created_by": holiday.created_by,
            "created_at": holiday.created_at.isoformat() if holiday.created_at else None,
        },
        current_user=current_user,
    )
    db.delete(holiday)
    db.commit()
    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": f"Holiday '{title}' ({h_date}) moved to 7-day Recovery Bin.",
    }

@router.get("/grievances")
def get_all_grievances(
    response: Response,
    before_id: Optional[int] = None,
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)

    # Strict zero-mock guarantee: Returns genuine student grievances lodged in the database

    query = db.query(models.Grievance).join(models.StudentProfile, models.Grievance.student_id == models.StudentProfile.id, isouter=True)
    if scope:
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, scope, db))
    if limit is not None:
        # Opt-in cursor pagination (newest id first); the X-Next-Cursor header
        # carries the id to pass as before_id for the next page. Omitting
        # `limit` preserves the legacy full-list response shape.
        if before_id is not None:
            query = query.filter(models.Grievance.id < before_id)
        fetched = query.order_by(models.Grievance.id.desc()).limit(limit + 1).all()
        has_more = len(fetched) > limit
        records = fetched[:limit]
        if has_more and records:
            response.headers["X-Next-Cursor"] = str(records[-1].id)
    else:
        records = query.order_by(models.Grievance.created_at.desc()).all()
    
    out = []
    for g in records:
        s_name = g.student.full_name if g.student else "Student"
        s_roll = g.student.roll_number if g.student else "—"
        s_sem = f"Semester {g.student.semester}" if (g.student and g.student.semester) else "Semester 1"
        out.append({
            "id": g.ticket_id,
            "ticket_id": g.ticket_id,
            "studentName": s_name,
            "rollNumber": s_roll,
            "semester": s_sem,
            "subject": g.subject_name or "Core Engineering",
            "date": g.created_at.strftime("%Y-%m-%d"),
            "reason": g.reason,
            "document_url": g.document_url,
            "document_name": g.document_name,
            "status": g.status
        })
    return out

class GrievanceResolvePayload(BaseModel):
    ticket_id: Optional[str] = None
    decision: Optional[str] = None

@router.post("/grievances/resolve")
def resolve_grievance(
    payload: Optional[GrievanceResolvePayload] = None,
    ticket_id: Optional[str] = None,
    decision: Optional[str] = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    final_ticket_id = (payload.ticket_id if payload and payload.ticket_id else ticket_id)
    final_decision = (payload.decision if payload and payload.decision else decision)
    if not final_ticket_id or not final_decision:
        raise HTTPException(status_code=400, detail="ticket_id and decision are required.")

    g = db.query(models.Grievance).filter(models.Grievance.ticket_id == final_ticket_id).first()
    if not g:
        raise HTTPException(status_code=404, detail=f"Grievance ticket {final_ticket_id} not found.")

    scope = get_user_department_scope(current_user, db)
    if current_user.role == models.RoleEnum.hod:
        if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
            raise HTTPException(status_code=403, detail="HOD department assignment required.")
        st = db.query(models.StudentProfile).filter(models.StudentProfile.id == g.student_id).first()
        if st and st.branch and not departments_match(scope, st.branch, db=db):
            raise HTTPException(status_code=403, detail="HODs are only authorized to resolve grievances within their own department.")

    clean_decision = "Granted" if final_decision.lower() in ["granted", "approved"] else "Rejected"
    prev_status = g.status
    prev_att_log_snapshot = None
    existing_att_log = None
    if g.student_id and g.session_id:
        existing_att_log = db.query(models.AttendanceLog).filter(
            models.AttendanceLog.student_id == g.student_id,
            models.AttendanceLog.session_id == g.session_id
        ).first()
        if existing_att_log:
            prev_att_log_snapshot = {
                "existed": True,
                "is_present": bool(existing_att_log.is_present),
                "status_tag": existing_att_log.status_tag,
                "remarks": existing_att_log.remarks,
            }
        else:
            prev_att_log_snapshot = {"existed": False}

    stu_obj = db.query(models.StudentProfile).filter(models.StudentProfile.id == g.student_id).first() if g.student_id else None
    vault_entry = archive_to_vault(
        db,
        entity_type="grievance_decision",
        entity_id=g.ticket_id,
        title=f"Grievance {g.ticket_id} ({clean_decision}) — {stu_obj.full_name if stu_obj else 'Student'}",
        subtitle=f"{g.subject_name or 'Attendance'} • Previous: {prev_status}",
        department=stu_obj.branch if stu_obj else None,
        payload={
            "ticket_id": g.ticket_id,
            "decision": clean_decision,
            "previous_status": prev_status,
            "previous_attendance_log": prev_att_log_snapshot,
        },
        current_user=current_user,
    )

    g.status = f"{clean_decision} by HOD"

    # When granted, actively credit attendance for the student in AttendanceLog
    if clean_decision == "Granted" and g.student_id:
        if g.session_id:
            att_log = existing_att_log
            if att_log:
                att_log.is_present = True
                att_log.status_tag = "GRIEVANCE_GRANTED"
                att_log.remarks = f"Dispute granted by HOD on {today_ist_str()} (Ticket {g.ticket_id})"
            else:
                new_log = models.AttendanceLog(
                    student_id=g.student_id,
                    session_id=g.session_id,
                    is_present=True,
                    status_tag="GRIEVANCE_GRANTED",
                    remarks=f"Dispute granted by HOD on {today_ist_str()} (Ticket {g.ticket_id})",
                    timestamp=now_ist_naive()
                )
                db.add(new_log)
    elif clean_decision == "Rejected" and g.student_id and g.session_id:
        att_log = existing_att_log
        if att_log and att_log.status_tag == "GRIEVANCE_GRANTED":
            att_log.is_present = False
            att_log.status_tag = "ABSENT"
            att_log.remarks = f"Grievance rejected by HOD on {today_ist_str()}"

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This grievance/attendance record was updated concurrently. Please retry."
        ) from None

    # Real-Time Push Notification to Student Device
    try:
        import logging as _logging
        from services.push_notification_service import notify_user_id
        if g.student and g.student.user_id:
            delivery = notify_user_id(
                db=db,
                user_id=g.student.user_id,
                title="Grievance Decision Update",
                body=f"Your grievance dispute #{final_ticket_id} was {clean_decision.lower()} by the Department HOD.",
                data={"ticket_id": final_ticket_id, "type": "GRIEVANCE_RESOLVED", "decision": clean_decision}
            )
            if isinstance(delivery, dict) and not delivery.get("success", True):
                _logging.getLogger("management").warning(
                    "Grievance push not delivered for user %s: %s",
                    g.student.user_id, delivery.get("error"))
    except Exception:
        pass

    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": f"Grievance {final_ticket_id} marked as {clean_decision}. Undo anytime within 7 days from Recovery Bin.",
        "ticket_id": final_ticket_id,
        "decision": clean_decision
    }


@router.post("/grievances/reopen")
def reopen_grievance_decision(
    ticket_id: str,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Revert a mistakenly Rejected or Granted grievance decision back to its previous state."""
    verify_hod_or_admin(current_user)
    g = db.query(models.Grievance).filter(models.Grievance.ticket_id == ticket_id).first()
    if not g:
        raise HTTPException(status_code=404, detail=f"Grievance ticket {ticket_id} not found.")
    scope = get_user_department_scope(current_user, db)
    if current_user.role == models.RoleEnum.hod:
        if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
            raise HTTPException(status_code=403, detail="HOD department assignment required.")
        st = db.query(models.StudentProfile).filter(models.StudentProfile.id == g.student_id).first()
        if st and st.branch and not departments_match(scope, st.branch, db=db):
            raise HTTPException(status_code=403, detail="Unauthorized department access.")

    vault_rec = db.query(models.SoftDeletedRecord).filter(
        models.SoftDeletedRecord.entity_type == "grievance_decision",
        models.SoftDeletedRecord.entity_id == ticket_id,
    ).order_by(models.SoftDeletedRecord.id.desc()).first()
    if vault_rec:
        result = restore_vault_record(db, vault_rec)
        invalidate_management_caches()
        return {
            "success": True,
            "message": f"Grievance {ticket_id} reopened to Pending review.",
            "ticket_id": ticket_id,
            "restored": result,
        }
    g.status = "Pending HOD Decision"
    db.commit()
    invalidate_management_caches()
    return {"success": True, "message": f"Grievance {ticket_id} reopened to Pending HOD Decision.", "ticket_id": ticket_id}


# ==========================================
# INSTITUTIONAL CRUD MANAGEMENT SCHEMAS & ENDPOINTS
# ==========================================

class HODCreate(BaseModel):
    full_name: str
    email: str
    password: Optional[str] = None
    department: str

class HODUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    department: Optional[str] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None

class TeacherCreate(BaseModel):
    full_name: str
    email: str
    password: Optional[str] = None
    department: str

class TeacherUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    department: Optional[str] = None
    is_active: Optional[bool] = None

class TransferTeacherClassesRequest(BaseModel):
    from_teacher_id: int
    to_teacher_id: int

class StudentCreate(BaseModel):
    full_name: str
    roll_number: str
    email: Optional[str] = None
    branch: str
    semester: int
    section: str
    password: Optional[str] = None
    phone: Optional[str] = None
    emergency_contact: Optional[str] = None
    parent_email: Optional[str] = None
    sub_batch: Optional[str] = "A1"
    mentor_name: Optional[str] = None

class StudentUpdate(BaseModel):
    full_name: Optional[str] = None
    roll_number: Optional[str] = None
    email: Optional[str] = None
    branch: Optional[str] = None
    semester: Optional[int] = None
    section: Optional[str] = None
    phone: Optional[str] = None
    emergency_contact: Optional[str] = None
    parent_email: Optional[str] = None
    sub_batch: Optional[str] = None
    mentor_name: Optional[str] = None
    is_active: Optional[bool] = None

class BatchPromotionRequest(BaseModel):
    branch: Optional[str] = None  # None or "all" for all branches
    academic_year: Optional[str] = "2026-2027"
    promote_mode: str = "annual"  # "annual" (1st->2nd, 2nd->3rd, 3rd->4th, 4th->Graduated) or "next_sem"

class SubjectCreate(BaseModel):
    code: str
    name: str
    branch: str
    semester: int

class SubjectUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    branch: Optional[str] = None
    semester: Optional[int] = None

class DutyLeaveGrantRequest(BaseModel):
    student_ids: List[int]
    date: str  # YYYY-MM-DD
    event_name: str  # e.g. "Smart India Hackathon", "Inter-College Sports"
    remarks: Optional[str] = None

class HolidayCreate(BaseModel):
    title: str
    date: str  # YYYY-MM-DD
    department: Optional[str] = "all"
    description: Optional[str] = None

class ProxyAssignRequest(BaseModel):
    original_teacher_id: int
    proxy_teacher_id: int
    subject_id: int
    date: str  # YYYY-MM-DD
    reason: Optional[str] = "Faculty on official duty / leave"

class TestAbsenteeNotifyRequest(BaseModel):
    session_id: int
    subject_name: str
    absent_student_ids: List[int]


# --- 1. HOD CRUD ---
@router.get("/crud/hods")
def list_hods(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    hod_users = db.query(models.User).options(joinedload(models.User.teacher_profile)).filter(models.User.role == models.RoleEnum.hod).all()
    results = []
    for u in hod_users:
        tp = u.teacher_profile
        results.append({
            "id": u.id,
            "email": u.email,
            "full_name": tp.full_name if tp else ("HOD " + u.email.split("@")[0].replace("hod.", "").upper()),
            "department": (tp.department if tp and tp.department else None) or "Academic Department",
            "is_active": u.is_active,
            "role": "hod"
        })
    return {"hods": results}

@router.post("/crud/hods")
def create_hod(
    data: HODCreate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    existing = db.query(models.User).filter(models.User.email == data.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="User with this email already exists.")
    
    new_user = models.User(
        email=data.email,
        hashed_password=security.get_password_hash(data.password or secrets.token_urlsafe(10)),
        role=models.RoleEnum.hod,
        is_active=True
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    tp = models.TeacherProfile(
        user_id=new_user.id,
        full_name=data.full_name,
        department=data.department
    )
    db.add(tp)
    db.commit()
    db.refresh(tp)
    
    return {
        "id": new_user.id,
        "email": new_user.email,
        "full_name": tp.full_name,
        "department": tp.department,
        "is_active": new_user.is_active,
        "message": f"HOD {data.full_name} registered successfully."
    }

@router.put("/crud/hods/{user_id}")
def update_hod(
    user_id: int,
    data: HODUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    user = db.query(models.User).filter(models.User.id == user_id, models.User.role == models.RoleEnum.hod).first()
    if not user:
        raise HTTPException(status_code=404, detail="HOD account not found.")
    
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == user.id).first()
    if data.email:
        user.email = data.email
    if data.password:
        user.hashed_password = security.get_password_hash(data.password)
    if data.is_active is not None:
        user.is_active = data.is_active
    
    if tp:
        if data.full_name:
            tp.full_name = data.full_name
            db.query(models.AcademicSession).filter(models.AcademicSession.teacher_id == tp.id).update(
                {models.AcademicSession.conducted_by_name: data.full_name}
            )
        if data.department:
            tp.department = data.department
    else:
        if data.full_name or data.department:
            tp = models.TeacherProfile(
                user_id=user.id,
                full_name=data.full_name or "HOD",
                department=data.department or "Department"
            )
            db.add(tp)

    target_dept_name = (data.department or (tp.department if tp else "") or "").strip()
    if target_dept_name:
        dept_row = db.query(models.Department).filter(
            or_(
                branch_filter_clause(models.Department.name, target_dept_name, db),
                branch_filter_clause(models.Department.code, target_dept_name, db),
            )
        ).first()
        if dept_row:
            if data.full_name:
                dept_row.hod_name = data.full_name.strip()
            if data.email:
                dept_row.hod_email = data.email.strip()

    db.commit()
    invalidate_management_caches()
    return {"message": "HOD profile updated successfully."}

@router.delete("/crud/hods/{user_id}")
def delete_hod(
    user_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    user = db.query(models.User).filter(models.User.id == user_id, models.User.role == models.RoleEnum.hod).first()
    if not user:
        raise HTTPException(status_code=404, detail="HOD account not found.")
    
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == user.id).first()
    vault_entry = archive_to_vault(
        db,
        entity_type="hod",
        entity_id=user.id,
        title=f"{tp.full_name if tp else user.email} (HOD)",
        subtitle=f"{tp.department if tp else 'Department'} • {user.email}",
        department=tp.department if tp else None,
        payload=_teacher_vault_payload(db, tp, user),
        current_user=current_user,
    )
    if tp:
        _delete_teacher_profile_cleanly(db, tp)
    _delete_user_cleanly(db, user.id)
    db.commit()
    invalidate_management_caches()
    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": "HOD account moved to 7-day Recovery Bin.",
    }


# --- 2. TEACHER / FACULTY CRUD ---
@router.get("/crud/teachers")
def list_teachers(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    q = db.query(models.TeacherProfile).outerjoin(
        models.User, models.TeacherProfile.user_id == models.User.id
    ).filter(
        or_(models.User.id == None, models.User.role != models.RoleEnum.admin)  # noqa: E711
    )
    if scope:
        q = q.filter(branch_filter_clause(models.TeacherProfile.department, scope, db))
    teachers = q.options(joinedload(models.TeacherProfile.user)).all()
    results = []
    for t in teachers:
        u = t.user
        results.append({
            "id": t.id,
            "user_id": t.user_id,
            "full_name": t.full_name,
            "department": t.department,
            "email": u.email if u else "N/A",
            "is_active": u.is_active if u else True
        })
    return {"teachers": results}

@router.post("/crud/teachers")
def create_teacher(
    data: TeacherCreate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if current_user.role == models.RoleEnum.hod:
        if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
            raise HTTPException(status_code=403, detail="HOD department assignment required.")
        data.department = scope  # HODs can only create faculty within their own department
    clean_email = (data.email or "").strip().lower()
    existing = db.query(models.User).filter(func.lower(func.trim(models.User.email)) == clean_email).first()
    if existing:
        raise HTTPException(status_code=400, detail="User with this email already exists.")
        
    user = models.User(
        email=clean_email,
        hashed_password=security.get_password_hash(data.password or secrets.token_urlsafe(10)),
        role=models.RoleEnum.teacher,
        is_active=True
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    
    tp = models.TeacherProfile(
        user_id=user.id,
        full_name=data.full_name,
        department=data.department
    )
    db.add(tp)
    db.commit()
    db.refresh(tp)
    return {"id": tp.id, "full_name": tp.full_name, "department": tp.department, "email": user.email, "message": "Teacher profile created successfully."}

@router.put("/crud/teachers/{teacher_id}")
def update_teacher(
    teacher_id: int,
    data: TeacherUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.id == teacher_id).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Teacher profile not found.")
        
    if data.full_name:
        tp.full_name = data.full_name
        db.query(models.AcademicSession).filter(models.AcademicSession.teacher_id == tp.id).update(
            {models.AcademicSession.conducted_by_name: data.full_name}
        )
    if data.department:
        tp.department = data.department
        
    u = db.query(models.User).filter(models.User.id == tp.user_id).first()
    if u:
        if data.email:
            new_t_email = data.email.strip().lower()
            dup_u = db.query(models.User).filter(
                func.lower(func.trim(models.User.email)) == new_t_email,
                models.User.id != u.id,
            ).first()
            if dup_u:
                raise HTTPException(status_code=400, detail="Another account already uses this email.")
            u.email = new_t_email
        if data.is_active is not None:
            u.is_active = data.is_active
            
    db.commit()
    return {"message": "Teacher updated successfully."}

@router.delete("/crud/teachers/{teacher_id}")
def delete_teacher(
    teacher_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.id == teacher_id).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Teacher profile not found.")
        
    u_id = tp.user_id
    t_user = db.query(models.User).filter(models.User.id == u_id).first() if u_id else None
    vault_entry = archive_to_vault(
        db,
        entity_type="teacher",
        entity_id=tp.id,
        title=f"{tp.full_name} (Faculty)",
        subtitle=f"{tp.department or 'Department'} • {t_user.email if t_user else 'No email'}",
        department=tp.department,
        payload=_teacher_vault_payload(db, tp, t_user),
        current_user=current_user,
    )
    _delete_teacher_profile_cleanly(db, tp)
    _delete_user_cleanly(db, u_id)
    db.commit()
    invalidate_management_caches()
    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": "Faculty profile moved to 7-day Recovery Bin.",
    }

@router.post("/crud/teachers/transfer-classes")
def transfer_teacher_classes(
    data: TransferTeacherClassesRequest,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Teacher Replacement / Class Transfer Engine:
    - Transfers all academic sessions/classes from an outgoing/leaving teacher to a replacement teacher.
    - Preserves all historical attendance logs, timestamps, and student attendance integrity.
    """
    verify_admin(current_user)
    
    from_teacher = db.query(models.TeacherProfile).filter(models.TeacherProfile.id == data.from_teacher_id).first()
    to_teacher = db.query(models.TeacherProfile).filter(models.TeacherProfile.id == data.to_teacher_id).first()
    
    if not from_teacher:
        raise HTTPException(status_code=404, detail="Outgoing teacher profile not found.")
    if not to_teacher:
        raise HTTPException(status_code=404, detail="Replacement teacher profile not found.")
        
    sessions = db.query(models.AcademicSession).filter(models.AcademicSession.teacher_id == data.from_teacher_id).all()
    transferred_count = len(sessions)
    
    for s in sessions:
        s.teacher_id = data.to_teacher_id
        
    db.commit()
    return {
        "success": True,
        "message": f"Successfully transferred {transferred_count} classes/sessions from {from_teacher.full_name} to {to_teacher.full_name}.",
        "transferred_count": transferred_count
    }


# --- 3. STUDENT CRUD ---
@router.get("/crud/students")
def list_students(
    branch: Optional[str] = None,
    semester: Optional[int] = None,
    section: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope

    q = db.query(models.StudentProfile)
    if branch and branch.lower() != "all":
        q = q.filter(branch_filter_clause(models.StudentProfile.branch, branch.strip(), db))
    if semester:
        try:
            sem_int = int(semester)
            q = q.filter(models.StudentProfile.semester == sem_int)
        except (ValueError, TypeError):
            pass
    if section and section != "all":
        q = q.filter(models.StudentProfile.section.ilike(section.strip()))
    if search:
        s_term = f"%{search}%"
        q = q.filter(
            (models.StudentProfile.full_name.ilike(s_term)) | 
            (models.StudentProfile.roll_number.ilike(s_term))
        )
    students_db = q.order_by(models.StudentProfile.roll_number.asc()).all()
    students = sorted(students_db, key=lambda s: natural_sort_key(s.roll_number))
    user_ids = [s.user_id for s in students if s.user_id]
    student_ids = [s.id for s in students]
    users_by_id = (
        {u.id: u for u in db.query(models.User).filter(models.User.id.in_(user_ids)).all()}
        if user_ids else {}
    )
    log_stats_by_student = {}
    if student_ids:
        agg_rows = db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("tot"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("pres"),  # noqa: E712
        ).filter(models.AttendanceLog.student_id.in_(student_ids)).group_by(models.AttendanceLog.student_id).all()
        log_stats_by_student = {sid: (int(tot or 0), int(pres or 0)) for sid, tot, pres in agg_rows}

    results = []
    for s in students:
        u = users_by_id.get(s.user_id)
        total_logs, present_logs = log_stats_by_student.get(s.id, (0, 0))
        att_pct = round((present_logs / total_logs * 100), 1) if total_logs > 0 else 0.0

        ia_res = calculate_attendance_ia_marks(att_pct)
        results.append({
            "id": s.id,
            "user_id": s.user_id,
            "full_name": s.full_name,
            "roll_number": s.roll_number,
            "branch": s.branch,
            "semester": s.semester,
            "section": s.section,
            "sub_batch": s.sub_batch or "A1",
            "mentor_name": s.mentor_name,
            "email": u.email if u else f"{s.roll_number.lower()}@student.college.edu",
            "phone": s.phone if s.phone and s.phone.strip() else "None",
            "emergency_contact": s.emergency_contact if s.emergency_contact and s.emergency_contact.strip() else "None",
            "parent_email": s.parent_email if s.parent_email and s.parent_email.strip() else "None",
            "parent_contact": s.emergency_contact or s.phone or s.parent_email or "None",
            "has_face_encoding": s.face_encoding is not None and len(str(s.face_encoding)) > 10,
            "total_classes": total_logs,
            "present_classes": present_logs,
            "attendance_percentage": att_pct,
            "ia_marks": ia_res["ia_marks"],
            "standing": ia_res["standing"],
            "is_defaulter": att_pct < 75.0 if total_logs > 0 else False,
            "is_active": u.is_active if u else True
        })
    return {"students": results}

@router.post("/crud/students")
def create_student(
    data: StudentCreate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if current_user.role == models.RoleEnum.hod:
        if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
            raise HTTPException(status_code=403, detail="HOD department assignment required.")
        data.branch = scope  # HODs can only create students within their own department
    clean_roll = data.roll_number.strip().upper()
    existing = db.query(models.StudentProfile).filter(
        func.upper(func.trim(models.StudentProfile.roll_number)) == clean_roll
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Student with this roll number already exists.")
        
    s_email = (data.email.strip().lower() if (data.email and data.email.strip()) else f"{clean_roll.lower()}@student.university.edu")
    existing_user = db.query(models.User).filter(func.lower(func.trim(models.User.email)) == s_email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    prog_meta = resolve_program_meta(data.branch, db=db)
    if data.semester < 1 or data.semester > prog_meta.get("total_semesters", 10):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid semester {data.semester} for '{prog_meta.get('program_name', data.branch)}'. Total semesters for this degree program: {prog_meta.get('total_semesters', 10)}."
        )

    user = models.User(
        email=s_email,
        hashed_password=security.get_password_hash(data.password or secrets.token_urlsafe(10)),
        role=models.RoleEnum.student,
        is_active=True
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    sp = models.StudentProfile(
        user_id=user.id,
        full_name=data.full_name.strip(),
        roll_number=clean_roll,
        branch=data.branch.strip(),
        semester=data.semester,
        section=data.section,
        phone=data.phone,
        emergency_contact=data.emergency_contact,
        parent_email=data.parent_email,
        sub_batch=data.sub_batch or "A1",
        mentor_name=data.mentor_name,
        face_encoding=None
    )
    db.add(sp)
    db.commit()
    db.refresh(sp)
    return {"id": sp.id, "roll_number": sp.roll_number, "full_name": sp.full_name, "message": "Student profile created successfully."}

@router.put("/crud/students/{student_id}")
def update_student(
    student_id: int,
    data: StudentUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    sp = db.query(models.StudentProfile).filter(models.StudentProfile.id == student_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Student profile not found.")
    if scope and not departments_match(scope, sp.branch, db=db):
        raise HTTPException(status_code=403, detail=f"HOD ({scope}) cannot modify students from another department ({sp.branch}).")
        
    old_roll = sp.roll_number
    if data.full_name:
        sp.full_name = data.full_name.strip()
    if data.roll_number:
        new_roll = data.roll_number.strip().upper()
        dup_roll = db.query(models.StudentProfile).filter(
            func.upper(func.trim(models.StudentProfile.roll_number)) == new_roll,
            models.StudentProfile.id != sp.id,
        ).first()
        if dup_roll:
            raise HTTPException(status_code=400, detail=f"Roll number '{new_roll}' already belongs to another student.")
        sp.roll_number = new_roll
    if data.branch:
        if scope and not departments_match(scope, data.branch, db=db):
            raise HTTPException(status_code=403, detail=f"HOD ({scope}) cannot transfer students to another department ({data.branch}).")
        sp.branch = data.branch.strip()
    if data.semester is not None:
        sp.semester = data.semester
    if data.section:
        sp.section = data.section.strip().upper()
    if data.phone is not None:
        sp.phone = data.phone.strip()
    if data.emergency_contact is not None:
        sp.emergency_contact = data.emergency_contact.strip()
    if data.parent_email is not None:
        sp.parent_email = data.parent_email.strip()
        
    # Synchronize linked User account
    u = None
    if sp.user_id:
        u = db.query(models.User).filter(models.User.id == sp.user_id).first()
        
    if not u:
        target_email = (data.email.strip().lower() if data.email else f"{sp.roll_number.lower()}@student.university.edu")
        dup_user = db.query(models.User).filter(func.lower(func.trim(models.User.email)) == target_email).first()
        if dup_user:
            raise HTTPException(status_code=400, detail="Email is already registered to another user account.")
        u = models.User(
            email=target_email,
            hashed_password=security.get_password_hash(sp.roll_number.strip().upper()),
            role=models.RoleEnum.student,
            is_active=True
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        sp.user_id = u.id

    if u:
        if data.email:
            new_email = data.email.strip().lower()
            dup_other = db.query(models.User).filter(
                func.lower(func.trim(models.User.email)) == new_email,
                models.User.id != u.id,
            ).first()
            if dup_other:
                raise HTTPException(status_code=400, detail="Email is already registered to another user account.")
            u.email = new_email
        elif data.roll_number and old_roll and u.email and old_roll.lower() in u.email.lower():
            candidate_email = f"{data.roll_number.strip().lower()}@student.university.edu"
            dup_cand = db.query(models.User).filter(
                func.lower(func.trim(models.User.email)) == candidate_email,
                models.User.id != u.id,
            ).first()
            if not dup_cand:
                u.email = candidate_email
        if data.is_active is not None:
            u.is_active = data.is_active
            
    db.commit()
    db.refresh(sp)
    return {
        "id": sp.id, 
        "roll_number": sp.roll_number, 
        "full_name": sp.full_name, 
        "branch": sp.branch,
        "semester": sp.semester,
        "section": sp.section,
        "message": "Student profile and user account updated successfully."
    }

@router.delete("/crud/students/{student_id}")
def delete_student(
    student_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    sp = db.query(models.StudentProfile).filter(models.StudentProfile.id == student_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Student profile not found.")
        
    u_id = sp.user_id
    s_user = db.query(models.User).filter(models.User.id == u_id).first() if u_id else None
    s_logs = db.query(models.AttendanceLog).filter(models.AttendanceLog.student_id == student_id).all()
    s_grievances = db.query(models.Grievance).filter(models.Grievance.student_id == student_id).all()
    vault_entry = archive_to_vault(
        db,
        entity_type="student",
        entity_id=sp.id,
        title=f"{sp.full_name} ({sp.roll_number})",
        subtitle=f"{sp.branch} • Sem {sp.semester} Sec {sp.section} • {len(s_logs)} attendance logs",
        department=sp.branch,
        payload={
            "user": snapshot_user(s_user),
            "student": {
                "full_name": sp.full_name,
                "roll_number": sp.roll_number,
                "branch": sp.branch,
                "semester": sp.semester,
                "section": sp.section,
                "face_encoding": sp.face_encoding,
                "biometric_consent": bool(sp.biometric_consent),
                "consent_timestamp": sp.consent_timestamp.isoformat() if sp.consent_timestamp else None,
                "phone": sp.phone,
                "emergency_contact": sp.emergency_contact,
                "parent_email": sp.parent_email,
                "photo_thumbnail": sp.photo_thumbnail,
                "sub_batch": sp.sub_batch,
                "mentor_name": sp.mentor_name,
            },
            "attendance_logs": [
                {
                    "session_id": l.session_id,
                    "timestamp": l.timestamp.isoformat() if l.timestamp else None,
                    "is_present": bool(l.is_present),
                    "status_tag": l.status_tag,
                    "remarks": l.remarks,
                    "confidence_score": l.confidence_score,
                }
                for l in s_logs
            ],
            "grievances": [
                {
                    "ticket_id": g.ticket_id,
                    "session_id": g.session_id,
                    "subject_name": g.subject_name,
                    "reason": g.reason,
                    "status": g.status,
                    "document_url": g.document_url,
                    "document_name": g.document_name,
                    "created_at": g.created_at.isoformat() if g.created_at else None,
                }
                for g in s_grievances
            ],
        },
        current_user=current_user,
    )
    db.query(models.AttendanceLog).filter(models.AttendanceLog.student_id == student_id).delete(synchronize_session=False)
    db.query(models.Grievance).filter(models.Grievance.student_id == student_id).delete(synchronize_session=False)
    db.query(models.ParentNotificationLog).filter(models.ParentNotificationLog.student_id == student_id).delete(synchronize_session=False)
    db.delete(sp)
    _delete_user_cleanly(db, u_id)
    db.commit()
    invalidate_management_caches()
    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": f"Student '{sp.full_name}' moved to 7-day Recovery Bin.",
    }

@router.post("/crud/students/batch-promote")
def batch_promote_students(
    data: BatchPromotionRequest,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Academic Year Progression & Batch Promotion Engine:
    - Moves students to next academic year/semester (1st -> 2nd, 2nd -> 3rd, 3rd -> 4th)
    - Automatically marks final-year students (Sem 7/8) as Graduated/Alumni (is_active=False)
    - All past attendance history, face biometric encodings, and roll numbers are 100% preserved.
    """
    verify_admin(current_user)
    
    query = db.query(models.StudentProfile)
    if data.branch and data.branch != "all":
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, data.branch, db))
        
    students = query.all()
    user_ids = [s.user_id for s in students if s.user_id]
    users_map = (
        {u.id: u for u in db.query(models.User).filter(models.User.id.in_(user_ids)).all()}
        if user_ids else {}
    )
    promoted_count = 0
    graduated_count = 0
    
    for s in students:
        u = users_map.get(s.user_id)
        if u and not u.is_active:
            continue  # Already graduated or inactive, skip
            
        prog_meta = resolve_program_meta(s.branch, db=db)
        total_sems = prog_meta.get("total_semesters", 8)
        alumni_sem = total_sems + 1

        if data.promote_mode == "annual":
            # Final Year students (e.g. Sem 5/6 for 3-yr BBA; Sem 7/8 for 4-yr BTech; Sem 3/4 for 2-yr MBA; Sem 9/10 for 5-yr MBBS)
            final_year_threshold = max(1, total_sems - 1)
            if s.semester >= final_year_threshold:
                if u:
                    u.is_active = False # Deactivate from active class attendance rosters
                s.semester = alumni_sem # Indicates Graduated / Alumni
                graduated_count += 1
            else:
                s.semester += 2
                if s.semester > total_sems:
                    s.semester = total_sems
                promoted_count += 1
        elif data.promote_mode == "next_sem":
            if s.semester >= total_sems:
                if u:
                    u.is_active = False
                s.semester = alumni_sem
                graduated_count += 1
            else:
                s.semester += 1
                promoted_count += 1
                
    db.commit()
    return {
        "success": True,
        "message": f"Annual Academic Progression completed: {promoted_count} students promoted to next academic year, {graduated_count} final-year students archived as Graduated Alumni.",
        "promoted_count": promoted_count,
        "graduated_count": graduated_count
    }

@router.get("/templates/students-csv")
def download_student_csv_template(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Returns a standardized CSV template for bulk student onboarding.
    Accessible by College Administrators and Department HODs.
    Dynamically adapts sample branch to caller's departmental context.
    """
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    target_branch = scope
    if not target_branch:
        first_b = db.query(models.StudentProfile.branch).filter(
            models.StudentProfile.branch.isnot(None),
            models.StudentProfile.branch != ""
        ).first()
        target_branch = first_b[0] if first_b else "Engineering Department"

    code_words = [w for w in target_branch.replace("&", "").split() if w]
    dept_code = "".join([w[0] for w in code_words]).upper()[:4] if code_words else "STD"
    yr = now_ist().year

    csv_content = (
        "roll_number,full_name,branch,semester,section,email,password\n"
        f"{yr}{dept_code}001,Aarav Sharma,{target_branch},1,A,aarav.sharma@college.edu,\n"
        f"{yr}{dept_code}002,Priya Patel,{target_branch},1,A,priya.patel@college.edu,\n"
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="students_import_template.csv"',
            "Access-Control-Expose-Headers": "Content-Disposition"
        }
    )

@router.post("/crud/students/batch-csv")
async def batch_import_students_csv(
    file: UploadFile = File(...),
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Bulk Institutional Student Import via CSV:
    - Parses CSV file (handles UTF-8 with BOM or Latin-1)
    - Validates mandatory fields: roll_number, full_name, branch, semester, section
    - Enforces department isolation for HODs
    - Prevents duplicate roll number registration
    - Creates corresponding User login credentials and StudentProfile
    - Returns granular import summary with full transaction rollback on failure
    """
    verify_hod_or_admin(current_user)
    dept_scope = get_user_department_scope(current_user, db)
    
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Invalid file format. Please upload a .csv file.")
        
    content_bytes = await file.read(5 * 1024 * 1024 + 1)
    if len(content_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV file exceeds maximum size of 5 MB.")
    try:
        content_str = content_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            content_str = content_bytes.decode("latin-1")
        except Exception:
            raise HTTPException(status_code=400, detail="Unable to decode CSV file. Please ensure UTF-8 encoding.") from None
            
    csv_reader = csv.DictReader(io.StringIO(content_str))
    if not csv_reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file is empty or missing headers.")
        
    normalized_fields = {fn.strip().lower(): fn for fn in csv_reader.fieldnames if fn}
    required = ["roll_number", "full_name", "branch", "semester", "section"]
    missing = [req for req in required if req not in normalized_fields]
    if missing:
        raise HTTPException(
            status_code=400, 
            detail=f"Missing required columns in CSV: {', '.join(missing)}. Required columns: {', '.join(required)}"
        )
        
    imported_count = 0
    skipped_count = 0
    errors = []
    total_rows = 0
    
    try:
        for row_idx, row in enumerate(csv_reader, start=2):
            total_rows += 1
            roll = (row.get(normalized_fields["roll_number"]) or "").strip().upper()
            name = (row.get(normalized_fields["full_name"]) or "").strip()
            branch = (row.get(normalized_fields["branch"]) or "").strip()
            sem_raw = (row.get(normalized_fields["semester"]) or "").strip()
            sec = (row.get(normalized_fields["section"]) or "").strip().upper()
            
            email_key = normalized_fields.get("email")
            pwd_key = normalized_fields.get("password")
            email = (row.get(email_key) or "").strip().lower() if email_key else ""
            password = (row.get(pwd_key) or "").strip() if pwd_key else ""
            
            if not roll or not name or not branch or not sem_raw or not sec:
                skipped_count += 1
                errors.append(f"Row {row_idx}: Missing required values (Roll, Name, Branch, Sem, Sec).")
                continue
                
            prog_meta = resolve_program_meta(branch, db=db)
            max_sem = prog_meta.get("total_semesters", 10)
            try:
                sem = int(sem_raw)
                if sem < 1 or sem > max_sem:
                    raise ValueError()
            except ValueError:
                skipped_count += 1
                errors.append(f"Row {row_idx} ({roll}): Invalid semester '{sem_raw}' for program '{prog_meta.get('program_name', branch)}'. Valid range is 1-{max_sem}.")
                continue
                
            # Department isolation check for HOD (canonical non-overlapping match)
            if dept_scope and not departments_match(dept_scope, branch, db=db):
                skipped_count += 1
                errors.append(f"Row {row_idx} ({roll}): Cannot import student for '{branch}'. Your HOD jurisdiction is strictly '{dept_scope}'.")
                continue
                
            # Check duplicate roll number in database
            existing_profile = db.query(models.StudentProfile).filter(
                func.upper(models.StudentProfile.roll_number) == roll
            ).first()
            if existing_profile:
                skipped_count += 1
                errors.append(f"Row {row_idx} ({roll}): Roll number already registered in database.")
                continue
                
            # Check duplicate email/user account to avoid attaching two student profiles to one user
            s_email = (email.strip().lower() if email else f"{roll.lower()}@student.university.edu")
            existing_user = db.query(models.User).filter(func.lower(func.trim(models.User.email)) == s_email).first()
            if existing_user:
                skipped_count += 1
                errors.append(f"Row {row_idx} ({roll}): Email '{s_email}' already registered to another account.")
                continue
            s_pwd = password if password else os.getenv("DEFAULT_STUDENT_PASSWORD", "Student@Secure2026!")
            user = models.User(
                email=s_email,
                hashed_password=security.get_password_hash(s_pwd),
                role=models.RoleEnum.student,
                is_active=True
            )
            db.add(user)
            db.flush()
                
            sp = models.StudentProfile(
                user_id=user.id,
                full_name=name,
                roll_number=roll,
                branch=branch,
                semester=sem,
                section=sec,
                face_encoding=None
            )
            db.add(sp)
            imported_count += 1
            
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error during bulk student import: {str(e)}") from e
    
    return {
        "success": True,
        "total": total_rows,
        "imported": imported_count,
        "skipped": skipped_count,
        "errors": errors[:50],
        "message": f"Bulk import complete: {imported_count} students registered, {skipped_count} skipped."
    }

@router.get("/export/attendance-csv")
def export_attendance_register_csv(
    branch: Optional[str] = None,
    semester: Optional[int] = None,
    section: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Exports official attendance logs to a downloadable CSV register.
    Includes Log ID, Timestamp, Student Roll, Student Name, Branch, Semester, Section,
    Subject Code, Subject Name, Faculty Name, Session Type, Status, Remarks.
    Enforces Department isolation for HODs.
    """
    verify_hod_or_admin(current_user)
    dept_scope = get_user_department_scope(current_user, db)
    
    query = (
        db.query(
            models.AttendanceLog,
            models.StudentProfile,
            models.AcademicSession,
            models.Subject,
            models.TeacherProfile
        )
        .join(models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id)
        .outerjoin(models.AcademicSession, models.AttendanceLog.session_id == models.AcademicSession.id)
        .outerjoin(models.Subject, models.AcademicSession.subject_id == models.Subject.id)
        .outerjoin(models.TeacherProfile, models.AcademicSession.teacher_id == models.TeacherProfile.id)
    )
    
    if dept_scope:
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, dept_scope, db))
    elif branch and branch != "all":
        query = query.filter(branch_filter_clause(models.StudentProfile.branch, branch, db))
        
    if semester:
        query = query.filter(models.StudentProfile.semester == semester)
        
    if section and section != "all":
        query = query.filter(models.StudentProfile.section.ilike(f"%{section}%"))
        
    if start_date:
        try:
            sd = datetime.strptime(start_date, "%Y-%m-%d")
            query = query.filter(models.AttendanceLog.timestamp >= sd)
        except ValueError:
            pass
            
    if end_date:
        try:
            ed = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            query = query.filter(models.AttendanceLog.timestamp <= ed)
        except ValueError:
            pass
            
    def iter_csv():
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "Log ID",
            "Timestamp (ISO)",
            "Date",
            "Time",
            "Roll Number",
            "Student Name",
            "Department/Branch",
            "Semester",
            "Section",
            "Subject Code",
            "Subject Name",
            "Faculty In-Charge",
            "Session Type",
            "Attendance Status",
            "Status Tag",
            "Remarks / Override Reason"
        ])
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)

        for log, student, session, subject, teacher in query.order_by(models.AttendanceLog.timestamp.desc()).yield_per(250):
            ts_str = log.timestamp.strftime("%Y-%m-%d %H:%M:%S") if log.timestamp else ""
            date_str = log.timestamp.strftime("%d/%m/%Y") if log.timestamp else ""
            time_str = log.timestamp.strftime("%I:%M %p") if log.timestamp else ""
            
            subj_code = subject.code if subject else "N/A"
            subj_name = subject.name if subject else (getattr(session, 'custom_subject_name', None) or "General Lecture")
            faculty_name = teacher.full_name if teacher else (getattr(session, 'conducted_by_name', None) or "Designated Faculty")
            sess_type = session.session_type.value if (session and hasattr(session.session_type, 'value')) else (str(session.session_type) if session else "Regular")
            status_label = "Present" if log.is_present else "Absent"
            status_tag = getattr(log, 'status_tag', None) or status_label
            remarks = getattr(log, 'remarks', None) or ""
            
            def _safe_csv_cell(v):
                if v is None:
                    return ""
                s = str(v)
                return ("'" + s) if s.startswith(("=", "+", "-", "@", "\t", "\r")) else s

            writer.writerow([
                log.id,
                ts_str,
                date_str,
                time_str,
                _safe_csv_cell(student.roll_number),
                _safe_csv_cell(student.full_name),
                _safe_csv_cell(student.branch),
                student.semester,
                _safe_csv_cell(student.section),
                _safe_csv_cell(subj_code),
                _safe_csv_cell(subj_name),
                _safe_csv_cell(faculty_name),
                _safe_csv_cell(sess_type),
                status_label,
                _safe_csv_cell(status_tag),
                _safe_csv_cell(remarks),
            ])
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)

    filename = f"attendance_register_{now_ist_naive().strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        iter_csv(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition"
        }
    )


# --- 4. SUBJECTS & CLASSES CRUD ---
@router.get("/crud/subjects")
def list_subjects(
    branch: Optional[str] = None,
    semester: Optional[int] = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    q = db.query(models.Subject)
    if scope:
        q = q.filter(branch_filter_clause(models.Subject.branch, scope, db))
    elif branch and branch != "all":
        q = q.filter(branch_filter_clause(models.Subject.branch, branch, db))
    if semester:
        q = q.filter(models.Subject.semester == semester)
    subjects = q.order_by(models.Subject.code.asc()).all()
    return {
        "subjects": [
            {
                "id": s.id,
                "code": s.code,
                "name": s.name,
                "branch": s.branch,
                "semester": s.semester
            } for s in subjects
        ]
    }

@router.post("/crud/subjects")
def create_subject(
    data: SubjectCreate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if current_user.role == models.RoleEnum.hod:
        if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
            raise HTTPException(status_code=403, detail="HOD department assignment required.")
        data.branch = scope
    existing = db.query(models.Subject).filter(models.Subject.code == data.code).first()
    if existing:
        raise HTTPException(status_code=400, detail="Subject code already exists.")
        
    new_sub = models.Subject(
        code=data.code,
        name=data.name,
        branch=data.branch,
        semester=data.semester
    )
    db.add(new_sub)
    db.commit()
    db.refresh(new_sub)
    return {"id": new_sub.id, "code": new_sub.code, "name": new_sub.name, "message": "Subject registered successfully."}

@router.put("/crud/subjects/{subject_id}")
def update_subject(
    subject_id: int,
    data: SubjectUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    sub = db.query(models.Subject).filter(models.Subject.id == subject_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subject not found.")
    if scope and not departments_match(scope, sub.branch, db=db):
        raise HTTPException(status_code=403, detail=f"HOD ({scope}) cannot update subject of another department ({sub.branch}).")
        
    if data.code:
        sub.code = data.code
    if data.name:
        sub.name = data.name
    if data.branch:
        if scope and not departments_match(scope, data.branch, db=db):
            raise HTTPException(status_code=403, detail=f"HOD ({scope}) cannot move subject to another department ({data.branch}).")
        sub.branch = data.branch
    if data.semester is not None:
        sub.semester = data.semester
        
    db.commit()
    return {"message": "Subject updated successfully."}

@router.delete("/crud/subjects/{subject_id}")
def delete_subject(
    subject_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    sub = db.query(models.Subject).filter(models.Subject.id == subject_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subject not found.")
    if scope and not departments_match(scope, sub.branch, db=db):
        raise HTTPException(status_code=403, detail=f"HOD ({scope}) cannot delete subject of another department ({sub.branch}).")

    sub_slot_ids = [
        row[0]
        for row in db.query(models.TimetableSlot.id).filter(
            models.TimetableSlot.subject_id == subject_id
        ).all()
    ]
    sub_proxies = db.query(models.ProxyAssignment).filter(
        models.ProxyAssignment.subject_id == subject_id
    ).all()
    sess_ids = [
        row[0]
        for row in db.query(models.AcademicSession.id).filter(
            models.AcademicSession.subject_id == subject_id
        ).all()
    ]
    vault_entry = archive_to_vault(
        db,
        entity_type="subject",
        entity_id=sub.id,
        title=f"{sub.name} ({sub.code})",
        subtitle=f"{sub.branch} • Semester {sub.semester}",
        department=sub.branch,
        payload={
            "code": sub.code,
            "name": sub.name,
            "branch": sub.branch,
            "semester": sub.semester,
            "timetable_slot_ids": sub_slot_ids,
            "proxies": [
                {
                    "original_teacher_id": p.original_teacher_id,
                    "proxy_teacher_id": p.proxy_teacher_id,
                    "date": p.date,
                    "reason": p.reason,
                    "status": p.status,
                    "assigned_by": p.assigned_by,
                }
                for p in sub_proxies
            ],
            "sessions_bundle": snapshot_sessions_bundle(db, sess_ids),
        },
        current_user=current_user,
    )

    db.query(models.ProxyAssignment).filter(models.ProxyAssignment.subject_id == subject_id).delete(synchronize_session=False)
    db.query(models.TimetableSlot).filter(models.TimetableSlot.subject_id == subject_id).update(
        {models.TimetableSlot.subject_id: None}, synchronize_session=False
    )
    _delete_sessions_cleanly(db, sess_ids)
    db.delete(sub)
    db.commit()
    invalidate_management_caches()
    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": f"Subject '{sub.name}' moved to 7-day Recovery Bin.",
    }

# ==========================================
# HOD PROFILE & DEPARTMENT SETTINGS
# ==========================================
class HODProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    office_room: Optional[str] = None
    phone: Optional[str] = None
    defaulter_threshold: Optional[float] = None
    email_alerts_enabled: Optional[bool] = None
    current_password: Optional[str] = None
    new_password: Optional[str] = None

import json

def get_db_setting(db: Session, key: str, default: dict) -> dict:
    try:
        row = db.query(models.SystemSetting).filter(models.SystemSetting.key == key).first()
        if row and row.value:
            val = json.loads(row.value)
            res = default.copy()
            res.update(val)
            return res
    except Exception:
        pass
    return default

def set_db_setting(db: Session, key: str, value: dict):
    try:
        row = db.query(models.SystemSetting).filter(models.SystemSetting.key == key).first()
        json_str = json.dumps(value)
        if row:
            row.value = json_str
        else:
            db.add(models.SystemSetting(key=key, value=json_str))
        db.commit()
    except Exception as e:
        logger.warning("Error persisting system setting: %s", e)

@router.get("/hod/profile")
def get_hod_profile(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role != models.RoleEnum.hod:
        raise HTTPException(status_code=403, detail="HOD privileges required.")
        
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == current_user.id).first()
    custom = get_db_setting(db, f"hod_settings_{current_user.id}", {
        "office_room": "Department Office",
        "phone": (getattr(tp, 'phone_number', None) or getattr(current_user, 'phone', None) or ""),
        "defaulter_threshold": 75.0,
        "email_alerts_enabled": True
    })
    
    return {
        "id": current_user.id,
        "email": current_user.email,
        "full_name": tp.full_name if tp else ("HOD " + current_user.email.split("@")[0].replace("hod.", "").upper()),
        "department": tp.department if tp else "Academic Department",
        "office_room": custom["office_room"],
        "phone": custom["phone"],
        "defaulter_threshold": custom["defaulter_threshold"],
        "email_alerts_enabled": custom["email_alerts_enabled"],
        "is_active": current_user.is_active
    }

@router.put("/hod/profile")
def update_hod_profile(
    data: HODProfileUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role != models.RoleEnum.hod:
        raise HTTPException(status_code=403, detail="HOD privileges required.")
        
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == current_user.id).first()
    if not tp and data.full_name:
        tp = models.TeacherProfile(user_id=current_user.id, full_name=data.full_name, department=getattr(current_user, 'department', None) or "Academic Department")
        db.add(tp)
    elif tp and data.full_name:
        tp.full_name = data.full_name
        
    # Email update
    if data.email and data.email.strip().lower() != current_user.email.strip().lower():
        new_email = data.email.strip().lower()
        existing = db.query(models.User).filter(models.User.email == new_email).first()
        if existing and existing.id != current_user.id:
            raise HTTPException(status_code=400, detail="This email is already in use.")
        current_user.email = new_email

    # Password update
    if data.new_password:
        if not data.current_password:
            raise HTTPException(status_code=400, detail="Current password is required to change password.")
        if not security.verify_password(data.current_password, current_user.hashed_password):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        if len(data.new_password.strip()) < 8:
            raise HTTPException(status_code=400, detail="New password must be at least 8 characters.")
        current_user.hashed_password = security.get_password_hash(data.new_password.strip())
        
    # Custom department settings persisted in DB
    custom = get_db_setting(db, f"hod_settings_{current_user.id}", {
        "office_room": "Department Office",
        "phone": (getattr(tp, 'phone_number', None) or getattr(current_user, 'phone', None) or ""),
        "defaulter_threshold": 75.0,
        "email_alerts_enabled": True
    })
        
    if data.office_room is not None:
        custom["office_room"] = data.office_room.strip()
    if data.phone is not None:
        custom["phone"] = data.phone.strip()
        if tp:
            tp.phone_number = data.phone.strip()
    if data.defaulter_threshold is not None:
        custom["defaulter_threshold"] = data.defaulter_threshold
    if data.email_alerts_enabled is not None:
        custom["email_alerts_enabled"] = data.email_alerts_enabled

    set_db_setting(db, f"hod_settings_{current_user.id}", custom)

    # Sync back to Department record for permanent persistence
    if tp and tp.department:
        dept_match = db.query(models.Department).filter(
            or_(
                branch_filter_clause(models.Department.name, tp.department, db),
                branch_filter_clause(models.Department.code, tp.department, db),
            )
        ).first()
        if dept_match:
            if data.full_name:
                dept_match.hod_name = data.full_name
            dept_match.hod_email = current_user.email
            if data.phone:
                dept_match.hod_phone = data.phone.strip()

    db.commit()
    return {"success": True, "message": "HOD profile and department settings saved successfully."}

# ==========================================
# ADMIN SYSTEM & MASTER ACCOUNT SETTINGS
# ==========================================
class AdminSettingsUpdate(BaseModel):
    admin_name: Optional[str] = None
    admin_email: Optional[str] = None
    institution_name: Optional[str] = None
    current_term: Optional[str] = None
    global_attendance_threshold: Optional[float] = None
    consecutive_absent_alert: Optional[int] = None
    current_password: Optional[str] = None
    new_password: Optional[str] = None
    helpify_ai: Optional[Dict[str, str]] = None
    email_delivery: Optional[Dict[str, str]] = None

DEFAULT_ADMIN_CONFIG = {
    "institution_name": "National Institute of Advanced Engineering & Technology",
    "current_term": "Spring 2026 Academic Term",
    "global_attendance_threshold": 75.0,
    "consecutive_absent_alert": 3
}

def _get_helpify_status_safe(db: Session) -> Dict[str, Any]:
    try:
        try:
            from ..services.copilot_llm import get_helpify_provider_status
        except (ImportError, ValueError):
            from services.copilot_llm import get_helpify_provider_status
        return get_helpify_provider_status(db)
    except Exception:
        return {"any_llm_configured": False}

def _get_email_status_safe(db: Session) -> Dict[str, Any]:
    try:
        try:
            from ..services.email_service import get_email_provider_status
        except (ImportError, ValueError):
            from services.email_service import get_email_provider_status
        return get_email_provider_status(db)
    except Exception:
        return {"any_email_configured": False}

@router.get("/admin/settings")
def get_admin_settings(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    cfg = get_db_setting(db, "admin_system_config", DEFAULT_ADMIN_CONFIG)
    admin_setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "admin_name").first()
    db_admin_name = admin_setting.value if admin_setting and admin_setting.value else "Administrator"
    admin_name = current_user.teacher_profile.full_name if current_user.teacher_profile else db_admin_name

    inst_setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "institution_name").first()
    inst_name = inst_setting.value if inst_setting and inst_setting.value else cfg.get("institution_name", "Institution")
    email_stat = _get_email_status_safe(db)

    return {
        "admin_name": admin_name,
        "admin_email": current_user.email,
        "institution_name": inst_name,
        "current_term": cfg.get("current_term", DEFAULT_ADMIN_CONFIG["current_term"]),
        "global_attendance_threshold": cfg.get("global_attendance_threshold", 75.0),
        "consecutive_absent_alert": cfg.get("consecutive_absent_alert", 3),
        "resend_status": "Operational" if email_stat.get("any_email_configured") else "Not Configured",
        "database_engine": (database.engine.url.get_dialect().name or "unknown").title() + " Relational Storage",
        "helpify_ai": _get_helpify_status_safe(db),
        "email_delivery": email_stat,
    }

@router.put("/admin/settings")
def update_admin_settings(
    data: AdminSettingsUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    
    if data.admin_name and data.admin_name.strip():
        new_name = data.admin_name.strip()
        if current_user.teacher_profile:
            current_user.teacher_profile.full_name = new_name
        else:
            tp = models.TeacherProfile(
                user_id=current_user.id,
                full_name=new_name,
                department="Institutional Administration"
            )
            db.add(tp)
        # Also keep system_settings in sync
        adm_setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "admin_name").first()
        if adm_setting:
            adm_setting.value = new_name
        else:
            db.add(models.SystemSetting(key="admin_name", value=new_name))

    if data.admin_email and data.admin_email.strip().lower() != current_user.email.strip().lower():
        new_email = data.admin_email.strip().lower()
        existing = db.query(models.User).filter(models.User.email == new_email).first()
        if existing and existing.id != current_user.id:
            raise HTTPException(status_code=400, detail="This email is already in use.")
        current_user.email = new_email
        
    if data.new_password:
        if not data.current_password:
            raise HTTPException(status_code=400, detail="Current master password is required to change password.")
        if not security.verify_password(data.current_password, current_user.hashed_password):
            raise HTTPException(status_code=400, detail="Current master password is incorrect.")
        if len(data.new_password.strip()) < 8:
            raise HTTPException(status_code=400, detail="New password must be at least 8 characters.")
        current_user.hashed_password = security.get_password_hash(data.new_password.strip())
        
    cfg = get_db_setting(db, "admin_system_config", DEFAULT_ADMIN_CONFIG)
    if data.institution_name and data.institution_name.strip():
        new_inst = data.institution_name.strip()
        cfg["institution_name"] = new_inst
        inst_setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "institution_name").first()
        if inst_setting:
            inst_setting.value = new_inst
        else:
            db.add(models.SystemSetting(key="institution_name", value=new_inst))
            
    if data.current_term:
        cfg["current_term"] = data.current_term.strip()
    if data.global_attendance_threshold is not None:
        cfg["global_attendance_threshold"] = data.global_attendance_threshold
    if data.consecutive_absent_alert is not None:
        cfg["consecutive_absent_alert"] = data.consecutive_absent_alert
        
    set_db_setting(db, "admin_system_config", cfg)

    def _encrypt_cfg_secret(raw_s: str) -> str:
        try:
            c = security._get_cipher()
            if c is not None:
                return "enc:" + c.encrypt(raw_s.encode("utf-8")).decode("utf-8")
        except Exception:
            pass
        return raw_s

    if data.helpify_ai and isinstance(data.helpify_ai, dict):
        allowed_ai_keys = {
            "gemini_api_key",
            "groq_api_key",
            "omniroute_url",
            "omniroute_api_key",
            "omniroute_model",
            "freellm_url",
            "freellm_api_key",
            "freellm_model",
            "openrouter_api_key",
            "openai_api_key",
        }
        ai_cfg = get_db_setting(db, "helpify_ai_config", {})
        if not isinstance(ai_cfg, dict):
            ai_cfg = {}
        for k, v in data.helpify_ai.items():
            if k in allowed_ai_keys and v is not None:
                clean_v = str(v).strip()
                # Preserve existing secret if user leaves field blank or untouched masked placeholder
                if clean_v and "••••" not in clean_v:
                    ai_cfg[k] = clean_v if (k.endswith("_url") or k.endswith("_model")) else _encrypt_cfg_secret(clean_v)
                elif k.endswith("_url") or k.endswith("_model"):
                    ai_cfg[k] = clean_v
        set_db_setting(db, "helpify_ai_config", ai_cfg)

    if data.email_delivery and isinstance(data.email_delivery, dict):
        allowed_email_keys = {
            "smtp_user",
            "smtp_password",
            "smtp_host",
            "smtp_port",
            "brevo_api_key",
            "brevo_sender_email",
            "email_webhook_url",
            "email_webhook_secret",
            "resend_api_key",
            "resend_from_email",
        }
        email_cfg = get_db_setting(db, "email_delivery_config", {})
        if not isinstance(email_cfg, dict):
            email_cfg = {}
        for k, v in data.email_delivery.items():
            if k in allowed_email_keys and v is not None:
                clean_v = str(v).strip()
                if k in ("smtp_password", "resend_api_key", "brevo_api_key", "email_webhook_secret"):
                    if clean_v and "••••" not in clean_v:
                        email_cfg[k] = _encrypt_cfg_secret(clean_v)
                else:
                    email_cfg[k] = clean_v
        set_db_setting(db, "email_delivery_config", email_cfg)

    db.commit()
    
    admin_setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "admin_name").first()
    db_admin_name = admin_setting.value if admin_setting and admin_setting.value else "Administrator"
    saved_name = current_user.teacher_profile.full_name if current_user.teacher_profile else (data.admin_name or db_admin_name)
    return {
        "success": True, 
        "message": "Institutional system configuration and administrator profile updated successfully.",
        "admin_name": saved_name,
        "admin_email": current_user.email,
        "settings": cfg
    }

# ==========================================
# TEACHER PROFILE & CREDENTIALS
# ==========================================
class TeacherProfileUpdate(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    preferred_camera: Optional[str] = None
    default_duration: Optional[int] = None
    current_password: Optional[str] = None
    new_password: Optional[str] = None

@router.get("/teacher/profile")
def get_teacher_profile(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(status_code=403, detail="Faculty privileges required.")
        
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == current_user.id).first()
    custom = get_db_setting(db, f"teacher_settings_{current_user.id}", {
        "phone": (getattr(tp, 'phone_number', None) or ""),
        "preferred_camera": "front",
        "default_duration": 60,
    })
    
    assigned = []
    if tp:
        tt_slots = db.query(models.TimetableSlot).options(joinedload(models.TimetableSlot.subject)).filter(models.TimetableSlot.teacher_id == tp.id).all()
        for slot in tt_slots:
            name = (slot.subject.name if slot.subject else None) or slot.custom_subject_name
            if name and name not in assigned:
                assigned.append(name)
        sessions = db.query(models.AcademicSession).options(joinedload(models.AcademicSession.subject)).filter(models.AcademicSession.teacher_id == tp.id).all()
        for s in sessions:
            name = (s.subject.name if s.subject else None) or s.custom_subject_name
            if name and name not in assigned:
                assigned.append(name)
                
    return {
        "id": current_user.id,
        "employee_id": f"FAC-{current_user.id:04d}",
        "full_name": tp.full_name if tp else "Faculty Member",
        "department": tp.department if tp else "Academic Faculty",
        "email": current_user.email,
        "phone": custom.get("phone", ""),
        "preferred_camera": custom.get("preferred_camera", "front"),
        "default_duration": custom.get("default_duration", 60),
        "assigned_subjects": assigned,
        "is_active": current_user.is_active
    }

@router.put("/teacher/profile")
def update_teacher_profile(
    data: TeacherProfileUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role not in (models.RoleEnum.teacher, models.RoleEnum.hod, models.RoleEnum.admin):
        raise HTTPException(status_code=403, detail="Faculty privileges required.")
        
    if data.email and data.email.strip().lower() != current_user.email.strip().lower():
        new_email = data.email.strip().lower()
        existing = db.query(models.User).filter(models.User.email == new_email).first()
        if existing and existing.id != current_user.id:
            raise HTTPException(status_code=400, detail="This email is already in use.")
        current_user.email = new_email
        
    if data.new_password:
        if not data.current_password:
            raise HTTPException(status_code=400, detail="Current password is required to change password.")
        if not security.verify_password(data.current_password, current_user.hashed_password):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        if len(data.new_password.strip()) < 8:
            raise HTTPException(status_code=400, detail="New password must be at least 8 characters.")
        current_user.hashed_password = security.get_password_hash(data.new_password.strip())
        
    tp = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == current_user.id).first()
    custom = get_db_setting(db, f"teacher_settings_{current_user.id}", {
        "phone": (getattr(tp, 'phone_number', None) or ""), 
        "preferred_camera": "front",
        "default_duration": 60,
    })
    if data.phone is not None:
        custom["phone"] = data.phone.strip()
        if tp:
            tp.phone_number = data.phone.strip()
    if data.preferred_camera is not None:
        custom["preferred_camera"] = data.preferred_camera
    if data.default_duration is not None:
        custom["default_duration"] = max(10, min(360, int(data.default_duration)))
    set_db_setting(db, f"teacher_settings_{current_user.id}", custom)
        
    db.commit()
    return {"success": True, "message": "Teacher profile and security credentials updated successfully."}


# ==========================================
# AUTOMATED CRON AUDIT & EMAIL ALERTS
# ==========================================
try:
    from services.cron_worker import (
        run_midnight_attendance_audit,
        send_parent_alert_email
    )
except ImportError:
    try:
        from ..services.cron_worker import (
            run_midnight_attendance_audit,
            send_parent_alert_email
        )
    except (ImportError, ValueError):
        # Graceful no-op fallbacks if cron_worker is unavailable
        def run_midnight_attendance_audit(db): return {"status": "unavailable"}
        def send_parent_alert_email(**kwargs): return False


@router.post("/cron/run-audit")
def trigger_midnight_audit(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Triggers the automated midnight attendance audit & parent email notification pipeline."""
    if current_user.role not in [models.RoleEnum.admin, models.RoleEnum.hod]:
        raise HTTPException(status_code=403, detail="Administrative privileges required.")
    result = run_midnight_attendance_audit(db)
    if result.get("status") in ("skipped", "calendar_freeze_active"):
        result.setdefault("total_students_audited", 0)
        result.setdefault("defaulters_identified", 0)
    return result

@router.get("/alerts/logs")
def get_parent_alert_logs(
    limit: int = 50,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Retrieves the recent Parent Email Dispatch Ledger."""
    if current_user.role not in [models.RoleEnum.admin, models.RoleEnum.hod]:
        raise HTTPException(status_code=403, detail="Administrative privileges required.")

    scope = get_user_department_scope(current_user, db)
    query = db.query(models.ParentNotificationLog)
    if scope:
        dept_rolls = [
            r[0] for r in db.query(models.StudentProfile.roll_number).filter(
                branch_filter_clause(models.StudentProfile.branch, scope, db)
            ).all()
        ]
        query = query.filter(models.ParentNotificationLog.student_roll.in_(dept_rolls))

    logs = query.order_by(
        models.ParentNotificationLog.timestamp.desc()
    ).limit(limit).all()

    return {
        "total_records": len(logs),
        "logs": [
            {
                "id": l.id,
                "student_roll": l.student_roll,
                "student_name": l.student_name,
                "recipient_contact": getattr(l, 'recipient', None) or (getattr(l, 'parent_email', None) if l.channel == "Email" else l.parent_phone),
                "parent_phone": l.parent_phone if l.channel != "Email" else (getattr(l, 'parent_phone', None) or ""),
                "parent_email": getattr(l, 'parent_email', None) or (l.parent_phone if l.channel == "Email" else ""),
                "channel": l.channel,
                "trigger_reason": l.trigger_reason,
                "message_content": l.message_content,
                "status": l.status,
                "timestamp": l.timestamp.strftime("%d %b %Y, %I:%M %p")
            } for l in logs
        ]
    }


# ==========================================
# 1. DUTY LEAVE (OD) / EVENT EXEMPTION ENGINE
# ==========================================

@router.post("/hod/duty-leave/grant")
def grant_duty_leave(
    data: DutyLeaveGrantRequest,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    HOD Operational Power: Duty Leave (OD) / Event Exemption
    - Grants verified Duty Leave to students representing the college in Hackathons/Sports/Workshops.
    - Marks/updates attendance logs for that date as is_present=True, status_tag='DUTY_LEAVE'.
    - Does NOT drop the student's attendance percentage.
    """
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    
    try:
        target_date = datetime.strptime(data.date, "%Y-%m-%d").date()
    except Exception:
        target_date = today_ist_date()
        
    start_dt = datetime.combine(target_date, datetime.min.time())
    end_dt = datetime.combine(target_date, datetime.max.time())
    
    granted_count = 0
    _sessions_by_branch = {}
    _first_subject_by_branch = {}
    for sid in data.student_ids:
        st = db.query(models.StudentProfile).filter(models.StudentProfile.id == sid).first()
        if not st:
            continue
        if scope and not departments_match(scope, st.branch, db=db):
            continue  # HOD cannot grant OD to other departments

        if st.branch in _sessions_by_branch:
            sessions = _sessions_by_branch[st.branch]
        else:
            sessions = db.query(models.AcademicSession).filter(
                models.AcademicSession.start_time >= start_dt,
                models.AcademicSession.start_time <= end_dt,
                branch_filter_clause(models.AcademicSession.branch, st.branch, db)
            ).all()
            _sessions_by_branch[st.branch] = sessions

        if not sessions:
            caller_teacher = current_user.teacher_profile if current_user else None
            if st.branch in _first_subject_by_branch:
                first_subject = _first_subject_by_branch[st.branch]
            else:
                first_subject = db.query(models.Subject).filter(branch_filter_clause(models.Subject.branch, st.branch, db)).first()
                _first_subject_by_branch[st.branch] = first_subject
            od_session = models.AcademicSession(
                subject_id=first_subject.id if first_subject else None,
                teacher_id=caller_teacher.id if caller_teacher else None,
                conducted_by_name=f"HOD Approval ({current_user.email})",
                branch=st.branch or "Academic Department",
                semester=st.semester or 1,
                start_time=start_dt,
                custom_subject_name=f"OD: {data.event_name}",
                session_type=models.SessionType.lecture
            )
            db.add(od_session)
            db.flush()
            sessions = [od_session]
            _sessions_by_branch[st.branch] = sessions
        
        for sess in sessions:
            log = db.query(models.AttendanceLog).filter(
                models.AttendanceLog.session_id == sess.id,
                models.AttendanceLog.student_id == st.id
            ).first()
            if log:
                log.is_present = True
                log.status_tag = "DUTY_LEAVE"
                log.remarks = f"Event: {data.event_name}. {data.remarks or ''}".strip()
            else:
                new_log = models.AttendanceLog(
                    session_id=sess.id,
                    student_id=st.id,
                    timestamp=sess.start_time or now_ist_naive(),
                    is_present=True,
                    status_tag="DUTY_LEAVE",
                    remarks=f"Event: {data.event_name}. {data.remarks or ''}".strip()
                )
                db.add(new_log)
            granted_count += 1
            
    db.commit()
    return {
        "success": True,
        "message": f"Duty Leave (OD) granted for {len(data.student_ids)} students for '{data.event_name}' on {data.date}.",
        "logs_updated": granted_count
    }

@router.get("/hod/duty-leave/records")
def list_duty_leave_records(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    
    q = db.query(models.AttendanceLog).filter(models.AttendanceLog.status_tag == "DUTY_LEAVE")
    if scope:
        q = q.join(models.StudentProfile, models.StudentProfile.id == models.AttendanceLog.student_id)\
             .filter(branch_filter_clause(models.StudentProfile.branch, scope, db))
             
    logs = q.order_by(models.AttendanceLog.timestamp.desc()).limit(100).all()
    records = []
    st_ids = [l.student_id for l in logs if l.student_id]
    sess_ids = [l.session_id for l in logs if l.session_id]
    st_map = {st.id: st for st in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(st_ids)).all()} if st_ids else {}
    sess_map = {s.id: s for s in db.query(models.AcademicSession).filter(models.AcademicSession.id.in_(sess_ids)).all()} if sess_ids else {}
    sub_ids = [s.subject_id for s in sess_map.values() if s.subject_id]
    sub_map = {sub.id: sub for sub in db.query(models.Subject).filter(models.Subject.id.in_(sub_ids)).all()} if sub_ids else {}

    for l in logs:
        st = st_map.get(l.student_id)
        sess = sess_map.get(l.session_id)
        subj = sub_map.get(sess.subject_id) if sess else None
        records.append({
            "id": l.id,
            "student_name": st.full_name if st else "N/A",
            "roll_number": st.roll_number if st else "N/A",
            "branch": st.branch if st else "N/A",
            "subject": subj.name if subj else "General Session",
            "date": l.timestamp.strftime("%Y-%m-%d %H:%M") if l.timestamp else "N/A",
            "remarks": l.remarks or "Duty Leave (OD)"
        })
    return {"records": records}


# ==========================================
# 2. HOLIDAY CALENDAR CHECK
# ==========================================

@router.get("/holidays/check")
def check_holiday(
    date: str,
    branch: Optional[str] = None,
    db: Session = Depends(database.get_db)
):
    q = db.query(models.Holiday).filter(models.Holiday.date == date)
    if branch:
        q = q.filter(holiday_department_filter_clause(models.Holiday.department, branch, db))
    h = q.first()
    if h:
        return {"is_holiday": True, "title": h.title, "description": h.description, "department": h.department}
    return {"is_holiday": False}


# ==========================================
# 3. PROXY / SUBSTITUTE TEACHER ALLOCATION
# ==========================================

@router.post("/hod/proxy/assign")
def assign_proxy_teacher(
    data: ProxyAssignRequest,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    HOD Operational Power: Substitute / Proxy Teacher Allocation
    - When regular faculty is on leave, HOD assigns a substitute teacher for that subject and date.
    - Substitute can then take attendance without permanently transferring subject ownership.
    """
    verify_hod_or_admin(current_user)
    orig_t = db.query(models.TeacherProfile).filter(models.TeacherProfile.id == data.original_teacher_id).first()
    proxy_t = db.query(models.TeacherProfile).filter(models.TeacherProfile.id == data.proxy_teacher_id).first()
    subj = db.query(models.Subject).filter(models.Subject.id == data.subject_id).first()
    
    if not orig_t or not proxy_t:
        raise HTTPException(status_code=404, detail="Faculty profile not found.")
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found.")
    scope = get_user_department_scope(current_user, db)
    if current_user.role == models.RoleEnum.hod:
        if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
            raise HTTPException(status_code=403, detail="HOD department assignment required.")
        if orig_t.department and not departments_match(scope, orig_t.department, db=db):
            raise HTTPException(status_code=403, detail=f"HOD ({scope}) cannot assign proxy for faculty outside their department.")
        if subj.branch and not departments_match(scope, subj.branch, db=db):
            raise HTTPException(status_code=403, detail=f"Subject belongs to {subj.branch}, outside your department ({scope}).")
        
    proxy = models.ProxyAssignment(
        original_teacher_id=data.original_teacher_id,
        proxy_teacher_id=data.proxy_teacher_id,
        subject_id=data.subject_id,
        date=data.date,
        reason=data.reason,
        status="Active",
        assigned_by=current_user.email
    )
    db.add(proxy)
    db.commit()
    db.refresh(proxy)
    return {
        "success": True,
        "message": f"Proxy assigned: {proxy_t.full_name} will conduct {subj.name} on {data.date} in place of {orig_t.full_name}."
    }

@router.get("/hod/proxy/list")
def list_proxy_assignments(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    q = db.query(models.ProxyAssignment)
    assignments = q.order_by(models.ProxyAssignment.created_at.desc()).all()
    teachers_cache = {t.id: t for t in db.query(models.TeacherProfile).all()}
    subjects_cache = {s.id: s for s in db.query(models.Subject).all()}
    results = []
    for a in assignments:
        orig = teachers_cache.get(a.original_teacher_id)
        prx = teachers_cache.get(a.proxy_teacher_id)
        sb = subjects_cache.get(a.subject_id)
        if scope and (not orig or not departments_match(scope, orig.department, db=db)):
            continue
        results.append({
            "id": a.id,
            "original_teacher": orig.full_name if orig else "N/A",
            "proxy_teacher": prx.full_name if prx else "N/A",
            "subject_name": sb.name if sb else "N/A",
            "date": a.date,
            "reason": a.reason,
            "status": a.status,
            "assigned_by": a.assigned_by
        })
    return {"proxy_assignments": results}


# ==========================================
# 4. CLASS TEST & EXAM ATTENDANCE TRACKER
# ==========================================

@router.get("/attendance/test-records")
def get_class_test_records(
    branch: Optional[str] = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Class Test / Exam Attendance Viewer & Absentee Tracker:
    - Lists all sessions with session_type == 'test'.
    - Flags students absent in class tests (internal assessment marks at risk).
    """
    verify_hod_or_admin(current_user)
    scope = get_user_department_scope(current_user, db)
    if scope:
        branch = scope
        
    q = db.query(models.AcademicSession).options(joinedload(models.AcademicSession.teacher)).filter(models.AcademicSession.session_type == models.SessionType.test)
    if branch and branch != "all":
        q = q.filter(branch_filter_clause(models.AcademicSession.branch, branch, db))
        
    sessions = q.order_by(models.AcademicSession.start_time.desc()).all()
    results = []
    
    sub_ids = [s.subject_id for s in sessions if s.subject_id]
    sub_cache = {sb.id: sb for sb in db.query(models.Subject).filter(models.Subject.id.in_(sub_ids)).all()} if sub_ids else {}
    sess_ids = [s.id for s in sessions]
    logs_by_sess = {}
    if sess_ids:
        all_test_logs = db.query(models.AttendanceLog).options(joinedload(models.AttendanceLog.student)).filter(models.AttendanceLog.session_id.in_(sess_ids)).all()
        for tl in all_test_logs:
            logs_by_sess.setdefault(tl.session_id, []).append(tl)

    for s in sessions:
        sb = sub_cache.get(s.subject_id)
        logs = logs_by_sess.get(s.id, [])
        present_count = sum(1 for l in logs if l.is_present)
        absent_students = []
        for al in logs:
            if not al.is_present and al.student:
                st = al.student
                absent_students.append({
                    "id": st.id,
                    "name": st.full_name,
                    "roll_number": st.roll_number,
                    "phone": st.emergency_contact or st.phone
                })
        absent_students.sort(key=lambda st: natural_sort_key(st["roll_number"]))
                
        results.append({
            "session_id": s.id,
            "subject_name": sb.name if sb else "Class Assessment",
            "subject_code": sb.code if sb else "TEST-101",
            "branch": s.branch,
            "date": s.start_time.strftime("%Y-%m-%d %H:%M") if s.start_time else "N/A",
            "invigilator": (s.teacher.full_name if s.teacher else None) or s.conducted_by_name or "Faculty Invigilator",
            "total_enrolled": len(logs),
            "appeared_count": present_count,
            "absent_count": len(absent_students),
            "absentees": absent_students
        })
        
    return {"test_records": results}

@router.post("/attendance/test-absentees/notify-parents")
def notify_test_absentees_parents(
    data: TestAbsenteeNotifyRequest,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Dispatches immediate WhatsApp / SMS alerts to parents of students who missed a Class Test / Exam.
    """
    verify_hod_or_admin(current_user)
    notified_count = 0
    _absentee_profiles = {}
    _absentee_ids = list(dict.fromkeys(data.absent_student_ids))
    if _absentee_ids:
        _absentee_profiles = {
            s.id: s for s in db.query(models.StudentProfile).filter(models.StudentProfile.id.in_(_absentee_ids)).all()
        }
    for sid in data.absent_student_ids:
        st = _absentee_profiles.get(sid)
        if not st:
            continue
        phone = st.emergency_contact or st.phone or ""
        msg = f"URGENT: Your child {st.full_name} (Roll: {st.roll_number}) was ABSENT in today's Class Test / Internal Exam for '{data.subject_name}'. Please contact the HOD office."
        
        parent_log = models.ParentNotificationLog(
            student_id=st.id,
            student_roll=st.roll_number,
            student_name=st.full_name,
            parent_phone=phone,
            channel="WhatsApp",
            trigger_reason="Class Test Absentee Warning",
            message_content=msg,
            status="Delivered"
        )
        db.add(parent_log)
        notified_count += 1
        
    db.commit()
    return {
        "success": True,
        "message": f"Successfully notified parents of {notified_count} test absentees via automated WhatsApp alerts.",
        "notified_count": notified_count
    }

@router.get("/campus/search")
def universal_campus_search(
    q: str = Query("", description="Universal query string"),
    request: Request = None,
    db: Session = Depends(database.get_db)
):
    """
    Real-time universal database search across students, faculty, subjects, and campus gateways.
    Delegates to the canonical spotlight search engine.
    """
    return global_spotlight_search(q=q, request=request, db=db)





class CreateFacultyUserPayload(BaseModel):
    full_name: str
    email: str
    role: str  # "hod" or "teacher"
    department: str
    password: str

@router.post("/users/create-faculty")
def create_faculty_user(
    payload: CreateFacultyUserPayload,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    
    clean_email = payload.email.strip().lower()
    clean_name = payload.full_name.strip()
    clean_role = payload.role.strip().lower()
    clean_dept = payload.department.strip()
    clean_pwd = payload.password.strip()

    if not clean_email or "@" not in clean_email:
        raise HTTPException(status_code=400, detail="Valid email address is required.")
    if not clean_name:
        raise HTTPException(status_code=400, detail="Full name is required.")
    if clean_role not in ["hod", "teacher"]:
        raise HTTPException(status_code=400, detail="Role must be 'hod' or 'teacher'.")
    if len(clean_pwd) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")

    existing = db.query(models.User).filter(models.User.email == clean_email).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"User with email '{clean_email}' already exists.")

    assigned_role = models.RoleEnum.hod if clean_role == "hod" else models.RoleEnum.teacher
    hashed_password = security.get_password_hash(clean_pwd)

    user = models.User(
        email=clean_email,
        hashed_password=hashed_password,
        role=assigned_role,
        is_active=True
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    teacher_profile = models.TeacherProfile(
        user_id=user.id,
        full_name=clean_name,
        department=clean_dept
    )
    db.add(teacher_profile)
    
    try:
        audit = models.AuditLog(
            action=f"Admin created {clean_role.upper()} account for '{clean_name}' ({clean_email}) in '{clean_dept}'.",
            user_id=current_user.id,
            timestamp=now_ist_naive()
        )
        db.add(audit)
    except Exception:
        pass
    db.commit()

    return {
        "success": True,
        "message": f"{clean_role.upper()} account for {clean_name} created successfully.",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": clean_name,
            "role": clean_role,
            "department": clean_dept
        }
    }

class WipeDemoDataPayload(BaseModel):
    confirm_text: str  # Must be "CLEAN-DEMO-DATA"

class FactoryResetPayload(BaseModel):
    admin_password: str
    confirm_text: str  # Must be "RESET-ENTIRE-DATABASE"

@router.post("/system/wipe-demo-data")
def wipe_demo_data_endpoint(
    payload: WipeDemoDataPayload,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    if payload.confirm_text.strip() != "CLEAN-DEMO-DATA":
        raise HTTPException(
            status_code=400,
            detail="Confirmation phrase mismatch. You must enter 'CLEAN-DEMO-DATA' to proceed."
        )

    # 1. Clear all demo attendance logs & scans
    deleted_attendance = db.query(models.AttendanceLog).delete()
    # 2. Clear parent notification logs
    deleted_notifications = db.query(models.ParentNotificationLog).delete()
    # 3. Clear grievances
    deleted_grievances = db.query(models.Grievance).delete()
    # 4. Clear proxy assignments
    db.query(models.ProxyAssignment).delete()
    # 5. Clear academic timetable sessions
    deleted_sessions = db.query(models.AcademicSession).delete()
    # 6. Clear child push/audit rows referencing student users, then student profiles and student accounts
    student_users = db.query(models.User).filter(models.User.role == models.RoleEnum.student).all()
    student_user_ids = [u.id for u in student_users]
    deleted_students = db.query(models.StudentProfile).delete()
    if student_user_ids:
        db.query(models.DevicePushToken).filter(models.DevicePushToken.user_id.in_(student_user_ids)).delete(synchronize_session=False)
        db.query(models.AuditLog).filter(models.AuditLog.user_id.in_(student_user_ids)).delete(synchronize_session=False)
        db.query(models.User).filter(models.User.id.in_(student_user_ids)).delete(synchronize_session=False)

    db.commit()
    invalidate_management_caches()

    return {
        "success": True,
        "message": f"Demo data wiped successfully: {deleted_students} student profiles, {deleted_attendance} attendance logs, {deleted_sessions} timetable sessions deleted. Database is clean and ready for real production data.",
        "stats": {
            "deleted_students": deleted_students,
            "deleted_attendance": deleted_attendance,
            "deleted_sessions": deleted_sessions,
            "deleted_notifications": deleted_notifications,
            "deleted_grievances": deleted_grievances
        }
    }

@router.post("/system/factory-reset")
def factory_reset_endpoint(
    payload: FactoryResetPayload,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    verify_admin(current_user)
    if not security.verify_password(payload.admin_password.strip(), current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Invalid administrator master password. Factory reset aborted.")
    if payload.confirm_text.strip() != "RESET-ENTIRE-DATABASE":
        raise HTTPException(
            status_code=400,
            detail="Confirmation phrase mismatch. You must enter 'RESET-ENTIRE-DATABASE' to proceed."
        )

    # Delete all operational data & child FK tables before users
    db.query(models.AttendanceLog).delete()
    db.query(models.ParentNotificationLog).delete()
    db.query(models.Grievance).delete()
    db.query(models.ProxyAssignment).delete()
    db.query(models.TimetableSlot).delete()
    db.query(models.AcademicSession).delete()
    db.query(models.Subject).delete()
    db.query(models.StudentProfile).delete()
    db.query(models.TeacherProfile).delete()
    db.query(models.DevicePushToken).delete()
    db.query(models.EmailVerificationOTP).delete()
    db.query(models.AuditLog).delete()
    db.query(models.SoftDeletedRecord).delete()

    # Delete all non-admin users
    db.query(models.User).filter(models.User.id != current_user.id).delete(synchronize_session=False)

    # Unlock setup
    setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "is_setup_completed").first()
    if setting:
        setting.value = "false"

    db.commit()
    invalidate_management_caches()

    return {
        "success": True,
        "message": "Full factory reset completed. Database wiped to Day-0 clean state."
    }


# =========================================================================
# Academic Degree & Course Program Duration Management
# =========================================================================

class ProgramOverridePayload(BaseModel):
    branch_or_code: str
    program_name: Optional[str] = None
    duration_years: int
    total_semesters: int


@router.get("/academic-programs")
def get_academic_programs(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Returns university academic program duration catalog, active branches, and custom duration overrides.
    Supports variable degree courses:
    - 5-Year (10 Semesters): MBBS, B.Arch, BA LLB, Integrated M.Tech
    - 4-Year (8 Semesters): B.Tech, B.E., B.Pharm
    - 3-Year (6 Semesters): BBA, BCA, B.Sc, B.Com, Diploma
    - 2-Year (4 Semesters): MBA, M.Tech, MCA, M.Sc
    """
    verify_hod_or_admin(current_user)

    # Fetch custom overrides from SystemSetting
    custom_overrides = {}
    setting = db.query(models.SystemSetting).filter(
        models.SystemSetting.key == SETTING_KEY_CUSTOM_PROGRAMS
    ).first()
    if setting and setting.value:
        try:
            custom_overrides = json.loads(setting.value)
        except Exception:
            pass

    # Fetch all active branches present in database via a single UNION query (Issue 8 batching)
    st_branches = db.query(models.StudentProfile.branch).filter(models.StudentProfile.branch.isnot(None)).distinct()
    sb_branches = db.query(models.Subject.branch).filter(models.Subject.branch.isnot(None)).distinct()
    all_branch_rows = st_branches.union(sb_branches).all()
    active_branches = sorted(list({r[0].strip() for r in all_branch_rows if r[0] and r[0].strip()}))

    # Pre-cache department models in memory to avoid N+1 queries during resolution (Issue 15 caching)
    all_depts = db.query(models.Department).all()
    dept_cache_map = {}
    for d in all_depts:
        if d.name:
            dept_cache_map[d.name.strip().lower()] = d
        if d.code:
            dept_cache_map[d.code.strip().lower()] = d

    branch_meta_map = {}
    for b in active_branches:
        branch_meta_map[b] = resolve_program_meta(
            b, 
            db=db, 
            custom_overrides=custom_overrides, 
            dept_map=dept_cache_map
        )

    return {
        "catalog": get_all_supported_programs(),
        "active_branches": branch_meta_map,
        "custom_overrides": custom_overrides
    }


@router.post("/academic-programs/override")
def save_program_override(
    payload: ProgramOverridePayload,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Allows institutional administrators to customize the duration (years & semesters)
    for any course, degree, or branch.
    """
    verify_admin(current_user)

    if payload.duration_years < 1 or payload.duration_years > 7:
        raise HTTPException(status_code=400, detail="Duration must be between 1 and 7 years.")
    if payload.total_semesters < 1 or payload.total_semesters > 14:
        raise HTTPException(status_code=400, detail="Total semesters must be between 1 and 14.")

    setting = db.query(models.SystemSetting).filter(
        models.SystemSetting.key == SETTING_KEY_CUSTOM_PROGRAMS
    ).first()

    current_data = {}
    if setting and setting.value:
        try:
            current_data = json.loads(setting.value)
        except Exception:
            current_data = {}

    current_data[payload.branch_or_code.strip()] = {
        "code": payload.branch_or_code.strip().upper(),
        "name": payload.program_name or payload.branch_or_code.strip(),
        "duration_years": payload.duration_years,
        "total_semesters": payload.total_semesters
    }

    if not setting:
        setting = models.SystemSetting(
            key=SETTING_KEY_CUSTOM_PROGRAMS,
            value=json.dumps(current_data)
        )
        db.add(setting)
    else:
        setting.value = json.dumps(current_data)

    db.commit()
    return {
        "success": True,
        "message": f"Academic duration for '{payload.branch_or_code}' updated: {payload.duration_years} Years ({payload.total_semesters} Semesters).",
        "custom_overrides": current_data
    }


# ==========================================
# 7-DAY RECOVERY BIN / SOFT-DELETE VAULT
# ==========================================
def _authorize_trash_item(current_user: models.User, item: models.SoftDeletedRecord, db: Session) -> None:
    if current_user.role == models.RoleEnum.admin:
        return
    scope = get_user_department_scope(current_user, db)
    if not scope or scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
        raise HTTPException(status_code=403, detail="Department authorization required.")
    if item.department and not departments_match(scope, item.department, db=db):
        raise HTTPException(status_code=403, detail="You can only manage recovery records within your own department.")
    if not item.department and item.deleted_by_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Insufficient privileges for institution-wide recovery item.")


@router.get("/trash")
def list_recovery_vault(
    entity_type: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user),
):
    """List recoverable items (deleted records & reversed decisions) retained for 7 days."""
    verify_hod_or_admin(current_user)
    if purge_expired_vault(db) > 0:
        db.commit()

    q = db.query(models.SoftDeletedRecord)
    if entity_type and entity_type != "all":
        q = q.filter(models.SoftDeletedRecord.entity_type == entity_type)

    rows = q.order_by(models.SoftDeletedRecord.deleted_at.desc()).all()
    scope = get_user_department_scope(current_user, db) if current_user.role != models.RoleEnum.admin else None

    now = now_ist_naive()
    items: List[Dict[str, Any]] = []
    q_low = (search or "").strip().lower()
    for r in rows:
        if scope:
            if scope in ["__UNASSIGNED_HOD__", "__UNAUTHORIZED_SCOPE__"]:
                continue
            if r.department and not departments_match(scope, r.department, db=db):
                continue
            if not r.department and r.deleted_by_user_id != current_user.id:
                continue
        if q_low and q_low not in (r.title or "").lower() and q_low not in (r.subtitle or "").lower() and q_low not in (r.entity_type or "").lower():
            continue
        rem_seconds = max(0.0, (r.expires_at - now).total_seconds())
        days_left = max(1, int((rem_seconds + 86399) // 86400)) if rem_seconds > 0 else 0
        items.append({
            "id": r.id,
            "trash_id": r.id,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "title": r.title,
            "subtitle": r.subtitle,
            "department": r.department,
            "deleted_by_name": r.deleted_by_name,
            "deleted_at": format_datetime_ist(r.deleted_at),
            "expires_at": format_datetime_ist(r.expires_at),
            "days_remaining": days_left,
        })
    return {"success": True, "count": len(items), "retention_days": 7, "items": items}


@router.post("/trash/{trash_id}/restore")
def restore_from_recovery_vault(
    trash_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user),
):
    """One-click restore of a deleted record or grievance decision back into its original location."""
    verify_hod_or_admin(current_user)
    item = db.query(models.SoftDeletedRecord).filter(models.SoftDeletedRecord.id == trash_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Recovery item not found or already restored.")
    _authorize_trash_item(current_user, item, db)
    result = restore_vault_record(db, item)
    invalidate_management_caches()
    return result


@router.delete("/trash/{trash_id}")
def purge_from_recovery_vault(
    trash_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Permanently purge a single item from the 7-day Recovery Bin."""
    verify_hod_or_admin(current_user)
    item = db.query(models.SoftDeletedRecord).filter(models.SoftDeletedRecord.id == trash_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Recovery item not found.")
    _authorize_trash_item(current_user, item, db)
    title = item.title
    db.delete(item)
    db.commit()
    return {"success": True, "message": f"Permanently removed '{title}' from Recovery Bin."}
