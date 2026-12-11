from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import or_, func, case
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from pydantic import BaseModel, Field
import csv
import io
import json
import math
import os
import re

try:
    from .. import models, schemas, database, security
    from ..limiter import limiter
    from .auth import get_current_user, get_current_user_optional
    from ..time_utils import today_ist_day_name, today_ist_str, today_ist_formatted, now_ist_naive, format_time_ist, to_ist
    from ..services.copilot_llm import invoke_chat_llm, get_helpify_provider_status
    from ..services.recovery_vault import archive_to_vault
    from ..academic_config import branch_filter_clause, holiday_department_filter_clause, departments_match
except (ImportError, ValueError):
    import models, database
    from limiter import limiter
    from routers.auth import get_current_user_optional
    from services.copilot_llm import invoke_chat_llm, get_helpify_provider_status
    from services.recovery_vault import archive_to_vault
    from academic_config import branch_filter_clause, holiday_department_filter_clause, departments_match
    try:
        from time_utils import today_ist_day_name, today_ist_str, today_ist_formatted, now_ist_naive, format_time_ist, to_ist
    except (ImportError, ValueError):
        from datetime import timezone, timedelta
        _IST = timezone(timedelta(hours=5, minutes=30))
        def today_ist_day_name(): return datetime.now(_IST).strftime("%A")
        def today_ist_str(): return datetime.now(_IST).strftime("%Y-%m-%d")
        def today_ist_formatted(): return datetime.now(_IST).strftime("%A, %d %B %Y")
        def now_ist_naive(): return datetime.now(_IST).replace(tzinfo=None)
        def format_time_ist(dt=None, fmt="%I:%M %p"): return (dt or now_ist_naive()).strftime(fmt)
        def to_ist(dt): return dt or now_ist_naive()

router = APIRouter(
    prefix="/timetable",
    tags=["Academic Timetable & AI Advisor"]
)

DAYS_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

class SlotCreateRequest(BaseModel):
    branch: str
    semester: int
    section: str = "A"
    day_of_week: str
    slot_index: int = 1
    start_time: str
    end_time: Optional[str] = None
    duration_minutes: Optional[int] = None
    credit_weight: Optional[int] = None
    subject_id: Optional[int] = None
    custom_subject_name: Optional[str] = None
    teacher_id: Optional[int] = None
    custom_teacher_name: Optional[str] = None
    room_number: str = "LH-101"
    session_type: str = "lecture"
    sub_batch: Optional[str] = "All"

class TimetableConfigPayload(BaseModel):
    branch: str = "default"
    default_lecture_minutes: int = 60
    default_lab_minutes: int = 120
    default_tutorial_minutes: int = 60
    day_start_time: str = "09:00 AM"
    break_minutes: int = 0
    apply_to_existing_slots: bool = False
    resequence_times: bool = False
    semester: Optional[int] = None
    section: Optional[str] = None

class ChatMessage(BaseModel):
    role: str  # 'user' or 'model'
    content: str = Field(..., max_length=2000)

class AIChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    student_roll: Optional[str] = None
    history: Optional[List[ChatMessage]] = Field(default=[], max_length=20)

def parse_time_str_to_minutes(t_str: str) -> Optional[int]:
    """Helper to convert '09:00 AM' or '14:30' into minutes from midnight."""
    if not t_str:
        return None
    s = t_str.strip().upper()
    try:
        if "AM" in s or "PM" in s:
            dt = datetime.strptime(s, "%I:%M %p")
        elif ":" in s:
            dt = datetime.strptime(s, "%H:%M")
        else:
            return None
        return dt.hour * 60 + dt.minute
    except Exception:
        return None


def format_minutes_to_time_str(total_mins: int) -> str:
    """Converts minutes from midnight into '09:50 AM' format."""
    norm = int(total_mins) % (24 * 60)
    hour24, minute = divmod(norm, 60)
    return datetime(2000, 1, 1, hour24, minute).strftime("%I:%M %p")


def _resolve_slot_timing(
    start_time: str,
    end_time: Optional[str],
    duration_minutes: Optional[int],
    credit_weight: Optional[int],
    session_type: str,
    default_lecture_minutes: int = 60,
    default_lab_minutes: int = 120,
    default_tutorial_minutes: int = 60,
) -> tuple[int, int, str]:
    """Resolves validated (duration_minutes, credit_weight, end_time) consistently."""
    sess_norm = (session_type or "lecture").strip().lower()
    is_lab = sess_norm in ("lab", "practical", "laboratory")
    fallback_dur = (
        default_lab_minutes if is_lab
        else (default_tutorial_minutes if sess_norm == "tutorial" else default_lecture_minutes)
    )

    s_min = parse_time_str_to_minutes(start_time)
    e_min = parse_time_str_to_minutes(end_time or "")
    calc_dur = (e_min - s_min) if (e_min is not None and s_min is not None and e_min > s_min) else None

    if duration_minutes is not None:
        if duration_minutes < 10 or duration_minutes > 480:
            raise HTTPException(status_code=400, detail="Lecture duration must be between 10 and 480 minutes.")
        final_dur = int(duration_minutes)
    elif calc_dur is not None:
        final_dur = int(calc_dur)
    else:
        final_dur = int(fallback_dur)

    if s_min is not None and (not end_time or not end_time.strip() or (duration_minutes is not None and (e_min is None or e_min <= s_min))):
        resolved_end = format_minutes_to_time_str(s_min + final_dur)
    elif end_time and end_time.strip():
        resolved_end = end_time.strip()
    elif s_min is not None:
        resolved_end = format_minutes_to_time_str(s_min + final_dur)
    else:
        resolved_end = "10:00 AM"

    final_credit = credit_weight or (
        3 if is_lab and final_dur >= 180 else
        2 if is_lab and final_dur >= 100 else 1
    )
    return final_dur, int(final_credit), resolved_end


DEFAULT_TIMETABLE_CONFIG: Dict[str, Any] = {
    "default_lecture_minutes": 60,
    "default_lab_minutes": 120,
    "default_tutorial_minutes": 60,
    "day_start_time": "09:00 AM",
    "break_minutes": 0,
}


def _timetable_config_key(branch: Optional[str]) -> str:
    b = (branch or "").strip()
    if not b or b.lower() in ("default", "all"):
        return "timetable_config_default"
    slug = re.sub(r"[^a-z0-9]+", "_", b.lower()).strip("_")
    return f"timetable_config_{slug or 'default'}"


def _load_timetable_config(db: Session, branch: Optional[str] = None) -> Dict[str, Any]:
    keys_to_try = [_timetable_config_key(branch)]
    if keys_to_try[0] != "timetable_config_default":
        keys_to_try.append("timetable_config_default")

    for k in keys_to_try:
        row = db.query(models.SystemSetting).filter(models.SystemSetting.key == k).first()
        if row and row.value:
            try:
                parsed = json.loads(row.value)
                merged = dict(DEFAULT_TIMETABLE_CONFIG)
                merged.update({kk: parsed[kk] for kk in DEFAULT_TIMETABLE_CONFIG if kk in parsed})
                merged["branch"] = (branch or "default").strip() or "default"
                return merged
            except Exception:
                pass
    cfg = dict(DEFAULT_TIMETABLE_CONFIG)
    cfg["branch"] = (branch or "default").strip() or "default"
    return cfg


def _save_timetable_config(db: Session, key: str, data: Dict[str, Any]) -> None:
    payload_str = json.dumps(data)
    row = db.query(models.SystemSetting).filter(models.SystemSetting.key == key).first()
    if row:
        row.value = payload_str
    else:
        db.add(models.SystemSetting(key=key, value=payload_str))

# ==============================================================================
# 1. WEEKLY TIMETABLE RETRIEVAL & CRUD
# ==============================================================================

def _staff_department_scope(current_user: models.User, db: Session) -> Optional[str]:
    """Resolve authoritative department scope for HOD/Teacher (None for Admin)."""
    if not current_user or current_user.role == models.RoleEnum.admin:
        return None
    tp = getattr(current_user, "teacher_profile", None) or db.query(models.TeacherProfile).filter(
        models.TeacherProfile.user_id == current_user.id
    ).first()
    if tp and tp.department and tp.department.strip():
        return tp.department.strip()
    if current_user.role == models.RoleEnum.hod and current_user.email:
        d_row = db.query(models.Department).filter(
            func.lower(models.Department.hod_email) == current_user.email.strip().lower()
        ).first()
        if d_row and d_row.name:
            return d_row.name.strip()
    return None


def _resolve_copilot_student(
    current_user: models.User,
    student_roll: Optional[str],
    db: Session,
) -> models.StudentProfile:
    """
    Resolve StudentProfile strictly enforcing ownership & department isolation:
    - Students can ONLY access their own linked profile (zero roll-prefix account hijacking).
    - HOD/Teacher can ONLY inspect students inside their own canonical department (403 otherwise).
    """
    student: Optional[models.StudentProfile] = None
    if current_user.role == models.RoleEnum.student:
        student = getattr(current_user, "student_profile", None) or db.query(models.StudentProfile).filter(
            models.StudentProfile.user_id == current_user.id
        ).first()
        if not student and current_user.email:
            roll_candidate = current_user.email.split("@")[0].strip().upper()
            cand = db.query(models.StudentProfile).filter(
                func.upper(func.trim(models.StudentProfile.roll_number)) == roll_candidate
            ).first()
            # Only bind unlinked legacy profile whose official university email matches
            if cand and (
                cand.user_id == current_user.id
                or (cand.user_id is None and current_user.email.strip().lower() == f"{cand.roll_number.strip().lower()}@student.university.edu")
            ):
                student = cand
    elif student_roll:
        student = db.query(models.StudentProfile).filter(
            func.upper(func.trim(models.StudentProfile.roll_number)) == student_roll.strip().upper()
        ).first()
        if student and current_user.role in (models.RoleEnum.hod, models.RoleEnum.teacher):
            staff_dept = _staff_department_scope(current_user, db)
            if not staff_dept or not departments_match(staff_dept, student.branch, db=db):
                raise HTTPException(
                    status_code=403,
                    detail="Unauthorized: Student belongs to a different department outside your scope.",
                )
    else:
        student = db.query(models.StudentProfile).filter(
            models.StudentProfile.user_id == current_user.id
        ).first()

    if not student:
        raise HTTPException(status_code=404, detail="Student profile not found. Please ensure your student account is registered.")
    return student


def _enforce_hod_timetable_scope(current_user: models.User, target_branch: Optional[str], db: Session) -> None:
    """Prevent an HOD from modifying timetable configuration or slots of another department."""
    if not current_user or current_user.role != models.RoleEnum.hod:
        return
    hod_dept = _staff_department_scope(current_user, db)
    if not hod_dept:
        raise HTTPException(status_code=403, detail="HOD department assignment required before editing timetable.")
    if target_branch and not departments_match(hod_dept, target_branch, db=db):
        raise HTTPException(
            status_code=403,
            detail=f"Department mismatch: HOD ({hod_dept}) cannot modify timetable for '{target_branch}'."
        )


@router.get("/weekly")
def get_weekly_timetable(
    branch: str,
    semester: int,
    section: str = "A",
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Returns the complete weekly schedule for a class, grouped by day of week.
    """
    slots = db.query(models.TimetableSlot).filter(
        branch_filter_clause(models.TimetableSlot.branch, branch, db),
        models.TimetableSlot.semester == semester,
        func.upper(func.trim(models.TimetableSlot.section)) == section.strip().upper()
    ).all()

    # Clean Production: If no slots exist yet, return empty list (No fake data auto-injected)
    if not slots:
        slots = []

    grouped = {day: [] for day in DAYS_ORDER}

    for s in slots:
        subj_name = s.custom_subject_name or (s.subject.name if s.subject else "Classroom Lecture")
        subj_code = s.subject.code if s.subject else "CORE"
        teacher_name = s.custom_teacher_name or (s.teacher.full_name if s.teacher else "Faculty Coordinator")
        
        slot_data = {
            "id": s.id,
            "day_of_week": s.day_of_week,
            "slot_index": s.slot_index,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "subject_id": s.subject_id,
            "subject_name": subj_name,
            "subject_code": subj_code,
            "teacher_id": s.teacher_id,
            "teacher_name": teacher_name,
            "room_number": s.room_number,
            "session_type": s.session_type,
            "sub_batch": getattr(s, "sub_batch", None) or "All",
            "duration_minutes": getattr(s, "duration_minutes", None) or 60,
            "credit_weight": getattr(s, "credit_weight", None) or 1
        }
        if s.day_of_week in grouped:
            grouped[s.day_of_week].append(slot_data)

    # Sort each day by slot_index and start_time
    for day in grouped:
        grouped[day].sort(key=lambda x: (x.get("slot_index") or 0, parse_time_str_to_minutes(x.get("start_time")) or 0))

    return {
        "success": True,
        "branch": branch,
        "semester": semester,
        "section": section.upper(),
        "days": DAYS_ORDER,
        "schedule": grouped
    }

@router.get("/today")
def get_today_timetable(
    branch: Optional[str] = None,
    semester: Optional[int] = None,
    section: Optional[str] = None,
    day: Optional[str] = None,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Returns today's active schedule for student or teacher, with live ongoing indicators.
    Supports previewing a specific day via `?day=Monday`.
    """
    # Auto-resolve from student profile if not provided
    if (not branch or not semester) and current_user and current_user.student_profile:
        sp = current_user.student_profile
        branch = sp.branch
        semester = sp.semester
        section = sp.section or "A"

    if not branch or not semester:
        first_slot = db.query(models.TimetableSlot).first()
        if first_slot:
            branch = first_slot.branch
            semester = first_slot.semester
            section = first_slot.section or "A"
        else:
            branch = "Academic Department"
            semester = 1
            section = "A"

    today_name = today_ist_day_name()
    # Resolve requested day or fallback to today (or Monday if Sunday)
    if day and day.capitalize() in DAYS_ORDER:
        effective_day = day.capitalize()
    elif today_name in DAYS_ORDER:
        effective_day = today_name
    else:
        effective_day = "Monday"

    is_preview = (effective_day != today_name)

    slots = db.query(models.TimetableSlot).filter(
        branch_filter_clause(models.TimetableSlot.branch, branch, db),
        models.TimetableSlot.semester == semester,
        func.upper(func.trim(models.TimetableSlot.section)) == (section or "A").strip().upper(),
        models.TimetableSlot.day_of_week == effective_day
    ).all()

    if not slots:
        slots = []

    # Calculate ongoing/upcoming status with exact Indian Standard Time (IST)
    now = now_ist_naive()
    now_mins = now.hour * 60 + now.minute

    items = []
    for s in slots:
        subj_name = s.custom_subject_name or (s.subject.name if s.subject else "Classroom Lecture")
        subj_code = s.subject.code if s.subject else "CORE"
        teacher_name = s.custom_teacher_name or (s.teacher.full_name if s.teacher else "Faculty Coordinator")
        
        s_min = parse_time_str_to_minutes(s.start_time) or 0
        e_min = parse_time_str_to_minutes(s.end_time) or (s_min + 60)

        if is_preview:
            # Future/preview days have not happened yet - never mark them concluded
            is_ongoing = False
            is_past = False
            is_upcoming = True
        else:
            is_ongoing = s_min <= now_mins <= e_min
            is_past = now_mins > e_min
            is_upcoming = now_mins < s_min

        items.append({
            "id": s.id,
            "slot_index": s.slot_index,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "subject_id": s.subject_id,
            "subject_name": subj_name,
            "subject_code": subj_code,
            "teacher_name": teacher_name,
            "room_number": s.room_number,
            "session_type": s.session_type,
            "sub_batch": getattr(s, "sub_batch", None) or "All",
            "is_ongoing": is_ongoing,
            "is_past": is_past,
            "is_upcoming": is_upcoming
        })

    items.sort(key=lambda x: (x.get("slot_index") or 0, parse_time_str_to_minutes(x.get("start_time")) or 0))

    # Check if today is an official institutional holiday (supports multi-day end_date ranges)
    today_str = today_ist_str()
    holiday_today = db.query(models.Holiday).filter(
        models.Holiday.date <= today_str,
        func.coalesce(models.Holiday.end_date, models.Holiday.date) >= today_str,
        holiday_department_filter_clause(models.Holiday.department, branch, db)
    ).first()

    return {
        "success": True,
        "current_date": today_ist_formatted(),
        "current_time": format_time_ist(now),
        "today_day": today_name,
        "day_of_week": effective_day,
        "is_preview_day": is_preview,
        "is_sunday": today_name == "Sunday",
        "is_saturday": today_name == "Saturday",
        "is_holiday": bool(holiday_today),
        "holiday": {
            "title": holiday_today.title,
            "description": holiday_today.description,
            "date": holiday_today.date
        } if holiday_today else None,
        "branch": branch,
        "semester": semester,
        "section": (section or "A").upper(),
        "slots": items
    }

def _validate_slot_conflicts(
    db: Session,
    branch: str,
    semester: int,
    section: str,
    day_of_week: str,
    start_time: str,
    end_time: str,
    teacher_id: Optional[int] = None,
    room_number: Optional[str] = None,
    sub_batch: Optional[str] = "All",
    exclude_slot_id: Optional[int] = None,
) -> None:
    """Graph-coloring interval overlap check preventing section, faculty, or room double-booking."""
    new_s = parse_time_str_to_minutes(start_time)
    new_e = parse_time_str_to_minutes(end_time)
    if new_s is None or new_e is None or new_e <= new_s:
        return

    day_slots = db.query(models.TimetableSlot).filter(
        func.lower(models.TimetableSlot.day_of_week) == (day_of_week or "").strip().lower()
    ).all()

    new_sec = (section or "A").strip().upper()
    new_sub = (sub_batch or "All").strip().lower()
    clean_room = (room_number or "").strip().lower()
    skip_room = clean_room in ("", "-", "na", "n/a", "tbd", "online", "virtual")

    for existing in day_slots:
        if exclude_slot_id and existing.id == exclude_slot_id:
            continue
        old_s = parse_time_str_to_minutes(existing.start_time)
        old_e = parse_time_str_to_minutes(existing.end_time)
        if old_s is None or old_e is None:
            continue
        if not (new_s < old_e and new_e > old_s):
            continue

        subj_lbl = existing.custom_subject_name or (existing.subject.name if existing.subject else "Lecture")

        # 1. Faculty overlap check
        if teacher_id and existing.teacher_id and int(teacher_id) == int(existing.teacher_id):
            raise HTTPException(
                status_code=409,
                detail=f"Faculty clash: Selected teacher is already assigned to '{subj_lbl}' ({existing.branch} Sem {existing.semester}-{existing.section}) during {existing.start_time}-{existing.end_time}."
            )

        # 2. Room overlap check
        old_room = (existing.room_number or "").strip().lower()
        if not skip_room and old_room and old_room == clean_room:
            raise HTTPException(
                status_code=409,
                detail=f"Room clash: Room '{existing.room_number}' is already booked for '{subj_lbl}' ({existing.branch} Sem {existing.semester}-{existing.section}) during {existing.start_time}-{existing.end_time}."
            )

        # 3. Same class cohort overlap check
        old_sec = (existing.section or "A").strip().upper()
        old_sub = (getattr(existing, "sub_batch", None) or "All").strip().lower()
        if (
            departments_match(branch, existing.branch, db=db)
            and int(existing.semester or 0) == int(semester or 0)
            and old_sec == new_sec
            and (new_sub == "all" or old_sub == "all" or new_sub == old_sub)
        ):
            raise HTTPException(
                status_code=409,
                detail=f"Class schedule clash: {branch} Sem {semester}-{new_sec} already has '{subj_lbl}' during {existing.start_time}-{existing.end_time}."
            )


@router.post("/slot")
def create_or_update_slot(
    payload: SlotCreateRequest,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    HOD / Admin endpoint to create or update an individual timetable slot.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if current_user.role not in [models.RoleEnum.hod, models.RoleEnum.admin, models.RoleEnum.teacher]:
        raise HTTPException(status_code=403, detail="Faculty or HOD authorization required.")
    _enforce_hod_timetable_scope(current_user, payload.branch, db)

    cfg = _load_timetable_config(db, payload.branch)
    final_dur, final_credit, resolved_end = _resolve_slot_timing(
        start_time=payload.start_time,
        end_time=payload.end_time,
        duration_minutes=payload.duration_minutes,
        credit_weight=payload.credit_weight,
        session_type=payload.session_type,
        default_lecture_minutes=int(cfg.get("default_lecture_minutes", 60)),
        default_lab_minutes=int(cfg.get("default_lab_minutes", 120)),
        default_tutorial_minutes=int(cfg.get("default_tutorial_minutes", 60)),
    )

    _validate_slot_conflicts(
        db=db,
        branch=payload.branch,
        semester=payload.semester,
        section=payload.section,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=resolved_end,
        teacher_id=payload.teacher_id,
        room_number=payload.room_number,
        sub_batch=payload.sub_batch,
    )

    slot = models.TimetableSlot(
        branch=payload.branch,
        semester=payload.semester,
        section=payload.section.upper(),
        day_of_week=payload.day_of_week,
        slot_index=payload.slot_index,
        start_time=payload.start_time,
        end_time=resolved_end,
        duration_minutes=final_dur,
        credit_weight=final_credit,
        subject_id=payload.subject_id,
        custom_subject_name=payload.custom_subject_name,
        teacher_id=payload.teacher_id,
        custom_teacher_name=payload.custom_teacher_name,
        room_number=payload.room_number,
        session_type=payload.session_type,
        sub_batch=(payload.sub_batch or "All").strip() or "All"
    )
    db.add(slot)
    db.commit()
    db.refresh(slot)

    return {"success": True, "slot_id": slot.id, "duration_minutes": final_dur, "end_time": resolved_end, "message": "Timetable slot saved successfully."}

@router.put("/slot/{slot_id}")
def update_existing_slot(
    slot_id: int,
    payload: SlotCreateRequest,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """HOD / Admin endpoint to edit slot timing, duration, and details flexibly."""
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if current_user.role not in [models.RoleEnum.hod, models.RoleEnum.admin, models.RoleEnum.teacher]:
        raise HTTPException(status_code=403, detail="Faculty or HOD authorization required.")
    _enforce_hod_timetable_scope(current_user, payload.branch, db)

    slot = db.query(models.TimetableSlot).filter(models.TimetableSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found.")
    _enforce_hod_timetable_scope(current_user, slot.branch, db)

    cfg = _load_timetable_config(db, payload.branch)
    final_dur, final_credit, resolved_end = _resolve_slot_timing(
        start_time=payload.start_time,
        end_time=payload.end_time,
        duration_minutes=payload.duration_minutes,
        credit_weight=payload.credit_weight,
        session_type=payload.session_type,
        default_lecture_minutes=int(cfg.get("default_lecture_minutes", 60)),
        default_lab_minutes=int(cfg.get("default_lab_minutes", 120)),
        default_tutorial_minutes=int(cfg.get("default_tutorial_minutes", 60)),
    )

    _validate_slot_conflicts(
        db=db,
        branch=payload.branch,
        semester=payload.semester,
        section=payload.section,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=resolved_end,
        teacher_id=payload.teacher_id,
        room_number=payload.room_number,
        sub_batch=payload.sub_batch,
        exclude_slot_id=slot.id,
    )

    slot.branch = payload.branch
    slot.semester = payload.semester
    slot.section = payload.section.upper()
    slot.day_of_week = payload.day_of_week
    slot.slot_index = payload.slot_index
    slot.start_time = payload.start_time
    slot.end_time = resolved_end
    slot.duration_minutes = final_dur
    slot.credit_weight = final_credit
    slot.subject_id = payload.subject_id
    slot.custom_subject_name = payload.custom_subject_name
    slot.teacher_id = payload.teacher_id
    slot.custom_teacher_name = payload.custom_teacher_name
    slot.room_number = payload.room_number
    slot.session_type = payload.session_type
    slot.sub_batch = (payload.sub_batch or "All").strip() or "All"

    db.commit()
    db.refresh(slot)
    return {"success": True, "slot_id": slot.id, "duration_minutes": final_dur, "end_time": resolved_end, "message": "Slot updated with flexible timing."}

@router.delete("/slot/{slot_id}")
def delete_slot(
    slot_id: int,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    HOD / Admin endpoint to remove a timetable slot.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if current_user.role not in [models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="HOD authorization required to remove slots.")

    slot = db.query(models.TimetableSlot).filter(models.TimetableSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found.")
    _enforce_hod_timetable_scope(current_user, slot.branch, db)

    subj_label = slot.custom_subject_name or (slot.subject.name if slot.subject else "Class Slot")
    vault_entry = archive_to_vault(
        db,
        entity_type="timetable_slot",
        entity_id=slot.id,
        title=f"{slot.day_of_week} • {slot.start_time} • {subj_label}",
        subtitle=f"{slot.branch} • Sem {slot.semester} Sec {slot.section} • Room {slot.room_number or 'LH-101'}",
        department=slot.branch,
        payload={
            "branch": slot.branch,
            "semester": slot.semester,
            "section": slot.section,
            "day_of_week": slot.day_of_week,
            "slot_index": slot.slot_index,
            "start_time": slot.start_time,
            "end_time": slot.end_time,
            "duration_minutes": slot.duration_minutes,
            "credit_weight": slot.credit_weight,
            "subject_id": slot.subject_id,
            "custom_subject_name": slot.custom_subject_name,
            "teacher_id": slot.teacher_id,
            "custom_teacher_name": slot.custom_teacher_name,
            "room_number": slot.room_number,
            "session_type": slot.session_type,
            "sub_batch": slot.sub_batch,
            "created_at": slot.created_at.isoformat() if slot.created_at else None,
        },
        current_user=current_user,
    )

    db.delete(slot)
    db.commit()
    return {
        "success": True,
        "trash_id": vault_entry.id,
        "expires_in_days": 7,
        "message": "Slot moved to 7-day Recovery Bin.",
    }

# ==============================================================================
# 1B. LECTURE DURATION & BELL SCHEDULE POLICY
# ==============================================================================

@router.get("/config")
def get_timetable_config(
    branch: Optional[str] = None,
    db: Session = Depends(database.get_db)
):
    """Returns configured lecture/lab/tutorial durations and bell start defaults."""
    cfg = _load_timetable_config(db, branch)
    return {"success": True, **cfg}


@router.put("/config")
def update_timetable_config(
    payload: TimetableConfigPayload,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Persists department or institution-wide default lecture durations (e.g. 40, 45, 50, 60 min)
    and optionally updates existing timetable slots to match the new duration.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if current_user.role not in [models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="HOD or Admin permission required.")
    if current_user.role != models.RoleEnum.admin:
        if not payload.branch or payload.branch.strip().lower() in ("default", "all"):
            raise HTTPException(status_code=403, detail="Only College Admin can modify global timetable defaults.")
        _enforce_hod_timetable_scope(current_user, payload.branch, db)

    if not (10 <= payload.default_lecture_minutes <= 360):
        raise HTTPException(status_code=400, detail="Default lecture duration must be between 10 and 360 minutes.")
    if not (15 <= payload.default_lab_minutes <= 480):
        raise HTTPException(status_code=400, detail="Default lab duration must be between 15 and 480 minutes.")
    if not (10 <= payload.default_tutorial_minutes <= 360):
        raise HTTPException(status_code=400, detail="Default tutorial duration must be between 10 and 360 minutes.")
    if not (0 <= payload.break_minutes <= 120):
        raise HTTPException(status_code=400, detail="Break duration must be between 0 and 120 minutes.")

    stored = {
        "default_lecture_minutes": int(payload.default_lecture_minutes),
        "default_lab_minutes": int(payload.default_lab_minutes),
        "default_tutorial_minutes": int(payload.default_tutorial_minutes),
        "day_start_time": (payload.day_start_time or "09:00 AM").strip(),
        "break_minutes": int(payload.break_minutes),
    }
    _save_timetable_config(db, _timetable_config_key(payload.branch), stored)

    updated_slots = 0
    if payload.apply_to_existing_slots:
        q = db.query(models.TimetableSlot)
        b_clean = (payload.branch or "").strip()
        if b_clean and b_clean.lower() not in ("default", "all"):
            q = q.filter(branch_filter_clause(models.TimetableSlot.branch, b_clean, db))
        if payload.semester is not None:
            q = q.filter(models.TimetableSlot.semester == int(payload.semester))
        if payload.section and payload.section.strip().lower() != "all":
            q = q.filter(models.TimetableSlot.section == payload.section.strip().upper())

        slots = q.all()
        grouped_days: Dict[tuple, List[models.TimetableSlot]] = {}
        for slot in slots:
            key = (slot.branch, slot.semester, slot.section, slot.day_of_week)
            grouped_days.setdefault(key, []).append(slot)

        base_start_min = parse_time_str_to_minutes(stored["day_start_time"]) or (9 * 60)
        for day_slots in grouped_days.values():
            day_slots.sort(key=lambda x: (x.slot_index or 0, parse_time_str_to_minutes(x.start_time or "") or 0, x.id))
            cursor = base_start_min
            for slot in day_slots:
                stype = (slot.session_type or "lecture").strip().lower()
                is_lab = stype in ("lab", "practical", "laboratory")
                target_dur = (
                    stored["default_lab_minutes"] if is_lab
                    else (stored["default_tutorial_minutes"] if stype == "tutorial" else stored["default_lecture_minutes"])
                )
                slot.duration_minutes = target_dur
                slot.credit_weight = (
                    3 if is_lab and target_dur >= 180 else
                    2 if is_lab and target_dur >= 100 else 1
                )
                if payload.resequence_times:
                    slot.start_time = format_minutes_to_time_str(cursor)
                    slot.end_time = format_minutes_to_time_str(cursor + target_dur)
                    cursor += target_dur + stored["break_minutes"]
                else:
                    s_min = parse_time_str_to_minutes(slot.start_time or "")
                    if s_min is not None:
                        slot.end_time = format_minutes_to_time_str(s_min + target_dur)
                updated_slots += 1

    db.commit()
    return {
        "success": True,
        "branch": (payload.branch or "default").strip() or "default",
        **stored,
        "updated_slots": updated_slots,
        "message": (
            f"Lecture duration set to {stored['default_lecture_minutes']} min and updated {updated_slots} timetable slots."
            if payload.apply_to_existing_slots
            else f"Default lecture duration saved as {stored['default_lecture_minutes']} minutes."
        ),
    }

# ==============================================================================
# 2. BULK CSV TIMETABLE IMPORT & TEMPLATE DOWNLOAD
# ==============================================================================

@router.get("/template-csv")
def download_timetable_template(
    db: Session = Depends(database.get_db)
):
    """
    Downloads standardized CSV template for HODs to easily bulk upload departmental timetables.
    Dynamically pulls registered subjects and teachers where available.
    """
    headers = ["day_of_week", "slot_index", "start_time", "end_time", "subject_name", "teacher_name", "room_number", "session_type", "duration_minutes"]
    
    db_subjects = [s.name for s in db.query(models.Subject).limit(4).all()]
    db_teachers = [t.full_name for t in db.query(models.TeacherProfile).limit(3).all()]
    
    sub1 = db_subjects[0] if len(db_subjects) > 0 else "Academic Course 1"
    sub2 = db_subjects[1] if len(db_subjects) > 1 else "Academic Course 2"
    sub3 = db_subjects[2] if len(db_subjects) > 2 else "Academic Course 3"
    t1 = db_teachers[0] if len(db_teachers) > 0 else "Faculty Member 1"
    t2 = db_teachers[1] if len(db_teachers) > 1 else "Faculty Member 2"

    sample_rows = [
        ["Monday", "1", "09:00 AM", "09:50 AM", sub1, t1, "LH-101", "lecture", "50"],
        ["Monday", "2", "09:50 AM", "10:40 AM", sub2, t2, "LH-101", "lecture", "50"],
        ["Monday", "3", "10:50 AM", "11:40 AM", sub3, t1, "LH-101", "lecture", "50"],
        ["Monday", "4", "01:30 PM", "03:30 PM", f"{sub1} Practical", t2, "Lab-1", "practical", "120"],
        ["Tuesday", "1", "09:00 AM", "09:50 AM", sub2, t1, "LH-101", "lecture", "50"],
    ]

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(headers)
    writer.writerows(sample_rows)

    return Response(
        content=out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=department_timetable_template.csv"}
    )

@router.post("/bulk-csv")
async def upload_bulk_timetable_csv(
    branch: str = Form(...),
    semester: int = Form(...),
    section: str = Form("A"),
    file: UploadFile = File(...),
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Uploads and parses a CSV timetable file for the selected department, semester, and section.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if current_user.role not in [models.RoleEnum.hod, models.RoleEnum.admin]:
        raise HTTPException(status_code=403, detail="HOD permission required.")
    _enforce_hod_timetable_scope(current_user, branch, db)

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV file exceeds maximum size of 5 MB.")
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = content.decode("latin-1")
        except Exception:
            raise HTTPException(status_code=400, detail="Could not decode CSV file. Please upload a valid UTF-8 CSV.") from None
    reader = csv.DictReader(io.StringIO(decoded))

    cfg = _load_timetable_config(db, branch)
    imported_count = 0
    for row in reader:
        day = (row.get("day_of_week") or "").strip().capitalize()
        if day not in DAYS_ORDER:
            continue

        start_t = (row.get("start_time") or cfg.get("day_start_time") or "09:00 AM").strip()
        raw_end = (row.get("end_time") or "").strip() or None
        raw_dur_str = (row.get("duration_minutes") or "").strip()
        raw_dur = int(raw_dur_str) if raw_dur_str.isdigit() else None
        subj_name = (row.get("subject_name") or "Core Class").strip()
        teacher_name = (row.get("teacher_name") or "").strip()
        room = (row.get("room_number") or "LH-101").strip()
        sess_type = (row.get("session_type") or "lecture").strip().lower()
        raw_slot_idx = (row.get("slot_index") or "").strip()
        try:
            slot_idx = int(raw_slot_idx) if raw_slot_idx else (imported_count + 1)
        except ValueError:
            slot_idx = imported_count + 1
        sub_batch = (row.get("sub_batch") or "All").strip() or "All"

        final_dur, final_credit, resolved_end = _resolve_slot_timing(
            start_time=start_t,
            end_time=raw_end,
            duration_minutes=raw_dur,
            credit_weight=None,
            session_type=sess_type,
            default_lecture_minutes=int(cfg.get("default_lecture_minutes", 60)),
            default_lab_minutes=int(cfg.get("default_lab_minutes", 120)),
            default_tutorial_minutes=int(cfg.get("default_tutorial_minutes", 60)),
        )

        # Check for subject match strictly within target department
        matched_sub = (
            db.query(models.Subject)
            .filter(
                branch_filter_clause(models.Subject.branch, branch, db),
                models.Subject.name.ilike(f"%{subj_name}%"),
            )
            .first()
        )

        _validate_slot_conflicts(
            db=db,
            branch=branch,
            semester=semester,
            section=section,
            day_of_week=day,
            start_time=start_t,
            end_time=resolved_end,
            teacher_id=None,
            room_number=room,
            sub_batch=sub_batch,
        )

        slot = models.TimetableSlot(
            branch=branch,
            semester=semester,
            section=section.upper(),
            day_of_week=day,
            slot_index=slot_idx,
            start_time=start_t,
            end_time=resolved_end,
            duration_minutes=final_dur,
            credit_weight=final_credit,
            subject_id=matched_sub.id if matched_sub else None,
            custom_subject_name=subj_name,
            custom_teacher_name=teacher_name,
            room_number=room,
            session_type=sess_type,
            sub_batch=sub_batch
        )
        db.add(slot)
        db.flush()
        imported_count += 1

    db.commit()
    return {
        "success": True,
        "imported_count": imported_count,
        "message": f"Successfully imported {imported_count} timetable slots for {branch} Sem {semester} Sec {section.upper()}."
    }

# ==============================================================================
# 3. GEMINI AI ACADEMIC ADVISOR (OPTION 4 SUPERPOWER)
# ==============================================================================

def _get_attendance_threshold(db: Session, current_user: Optional[models.User] = None) -> float:
    """Fetches dynamic college-wide (or HOD-scoped) minimum attendance cutoff from SystemSetting."""
    threshold = 75.0
    try:
        cfg_row = db.query(models.SystemSetting).filter(models.SystemSetting.key == "admin_system_config").first()
        if cfg_row and cfg_row.value:
            cfg = json.loads(cfg_row.value)
            if isinstance(cfg, dict) and cfg.get("global_attendance_threshold") is not None:
                threshold = float(cfg["global_attendance_threshold"])
        if current_user and current_user.role == models.RoleEnum.hod:
            hod_row = db.query(models.SystemSetting).filter(models.SystemSetting.key == f"hod_settings_{current_user.id}").first()
            if hod_row and hod_row.value:
                h_cfg = json.loads(hod_row.value)
                if isinstance(h_cfg, dict) and h_cfg.get("defaulter_threshold") is not None:
                    threshold = float(h_cfg["defaulter_threshold"])
    except Exception:
        pass
    return threshold


def call_gemini_api(
    student_name: str,
    roll: str,
    branch: str,
    semester: int,
    section: str,
    pct: float,
    attended: int,
    total: int,
    safe_bunks: int,
    needed_classes: int,
    today_summary: List[str],
    api_key: str,
    holiday_title: Optional[str] = None,
    threshold: float = 75.0,
    db: Any = None,
) -> Dict[str, Any]:
    """Calls configured LLM provider or falls back to intelligent deterministic advisor."""
    schedule_text = ", ".join(today_summary) if today_summary else "General Departmental Schedule"
    holiday_clause = f"\n- Today's Special Status: Official Institutional Holiday ({holiday_title}). College is closed today and regular classroom lectures are suspended!" if holiday_title else ""

    prompt = f"""You are Helpify, the university's official AI Academic & Attendance Advisor for student {student_name} (Roll: {roll}) in {branch}, Semester {semester}, Section {section}.
Stats:
- Current Attendance: {pct}% ({attended}/{total} classes attended). Minimum required: {threshold}%.
- Safe Rest Margin: {safe_bunks} upcoming classes safe to skip without debarment.
- Classes needed to recover if debarred: {needed_classes}.
- Today's Classes: {schedule_text}.{holiday_clause}

Respond ONLY in valid raw JSON with no markdown backticks, with these exact keys:
{{
  "headline": "A punchy, empathetic 1-sentence title",
  "status_badge": "Safe Standing" or "Debarment Risk" or "Rest Eligible" or "Holiday Recess",
  "executive_summary": "2-3 encouraging sentences summarizing the student's standing and study health in clear Hinglish/English",
  "today_gameplan": "Specific tactical advice on which class to prioritize today and why",
  "recovery_step": "Precise mathematical rule to follow (e.g. You can skip 2 classes or must attend 3)",
  "quick_tips": ["Actionable tip 1", "Actionable tip 2", "Actionable tip 3"]
}}"""

    llm_res = invoke_chat_llm(
        system_prompt="Return ONLY valid raw JSON matching the schema requested by the user.",
        history=[],
        message=prompt,
        temperature=0.4,
        max_tokens=500,
        timeout=4.5,
        db=db,
    )
    if llm_res:
        text, src = llm_res
        try:
            clean = text.strip()
            if clean.startswith("```json"):
                clean = clean[7:]
            if clean.startswith("```"):
                clean = clean[3:]
            if clean.endswith("```"):
                clean = clean[:-3]
            parsed = json.loads(clean.strip())
            parsed["source"] = f"Powered by {_public_ai_source(src)}"
            return parsed
        except Exception:
            pass

    # Resilient Deterministic Fallback
    if holiday_title:
        return {
            "headline": f"Official Holiday Notice: {holiday_title} - Campus Closed Today.",
            "status_badge": "Holiday Recess",
            "executive_summary": f"The institution is observing {holiday_title} today. Your current attendance record is securely maintained at {pct}%.",
            "today_gameplan": "No regular lectures are scheduled today. Utilize this time for self-directed study and coursework preparation.",
            "recovery_step": f"Current attendance standing: {pct}% ({safe_bunks} safe absence margin). Standard academic schedule resumes on the next working day.",
            "quick_tips": [
                f"Official Institutional Holiday: {holiday_title}.",
                "Check the upcoming timetable schedule for next working day.",
                "Review academic assignments and lab preparation."
            ],
            "source": "Institutional Academic Advisor Engine"
        }

    if pct >= threshold:
        return {
            "headline": f"Commendable Attendance {student_name}: Academic Standing in Safe Zone.",
            "status_badge": "Eligible" if safe_bunks > 0 else "Safe Standing",
            "executive_summary": f"Your attendance is maintained at {pct}%, clear of the mandatory {threshold}% examination threshold with zero debarment risk.",
            "today_gameplan": "Attend all scheduled core lectures and practical labs to maintain your safe margin.",
            "recovery_step": f"You are in the safe zone with an absence cushion of {safe_bunks} lecture(s) without dropping below {threshold}%.",
            "quick_tips": [
                "Scan the dynamic attendance QR promptly at the start of each lecture.",
                "Prioritize departmental lab sessions and practical demonstrations.",
                "Maintain consistent attendance to maximize internal assessment scores."
            ],
            "source": "Institutional Academic Advisor Engine"
        }
    else:
        return {
            "headline": f"Attendance Advisory for {student_name}: Recovery Required ({pct}%).",
            "status_badge": "Debarment Risk",
            "executive_summary": f"Your current attendance of {pct}% is below the mandatory {threshold}% institutional requirement. Immediate recovery is advised.",
            "today_gameplan": "Attend all scheduled lectures and practical sessions today to immediately begin boosting your percentage.",
            "recovery_step": f"You need to attend the next {needed_classes} consecutive lectures without absence to restore {threshold}% eligibility.",
            "quick_tips": [
                "Scan the faculty dynamic QR promptly in every class.",
                "Submit official medical or duty documentation via the Grievance portal if applicable.",
                "Track your recovery progress daily on the student academic portal."
            ],
            "source": "Institutional Academic Advisor Engine"
        }


@router.get("/ai-advisor")
def get_gemini_ai_academic_advisory(
    student_roll: Optional[str] = None,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Generates personalized, high-IQ academic insights using Google Gemini AI,
    blending attendance statistics, rest allowances, and the student's live timetable.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required for AI advisory.")
    student = _resolve_copilot_student(current_user, student_roll, db)

    student_name = student.full_name if student else "Student"
    roll_num = student.roll_number if student else ""
    branch = student.branch if student else "Academic Department"
    semester = student.semester if student else 1
    section = student.section if student else "A"

    # 1. Compute Attendance Stats (Strictly dynamic from DB, 0.0% if no classes)
    logs = db.query(models.AttendanceLog).filter(models.AttendanceLog.student_id == student.id).all() if student else []
    total = len(logs)
    attended = sum(1 for l in logs if l.is_present)
    pct = round((attended / total * 100), 1) if total > 0 else 0.0

    # Safe bunk margin & recovery goals
    safe_bunks = max(0, int(attended / 0.75 - total)) if total > 0 and pct >= 75 else 0
    needed_classes = max(0, int((0.75 * total - attended) / 0.25) + 1) if total > 0 and pct < 75 else 0

    # 2. Today's Timetable Context
    today_name = today_ist_day_name()
    effective_day = today_name if today_name in DAYS_ORDER else "Monday"
    today_slots = db.query(models.TimetableSlot).filter(
        branch_filter_clause(models.TimetableSlot.branch, branch, db),
        models.TimetableSlot.semester == semester,
        func.upper(func.trim(models.TimetableSlot.section)) == (section or "A").strip().upper(),
        models.TimetableSlot.day_of_week == effective_day
    ).all()

    today_summary = [
        f"{s.start_time}-{s.end_time}: {s.custom_subject_name or (s.subject.name if s.subject else 'Class')} (Room {s.room_number})"
        for s in today_slots
    ]

    # 3. Check if today is an official college holiday
    today_str = today_ist_str()
    holiday_today = db.query(models.Holiday).filter(
        models.Holiday.date == today_str,
        holiday_department_filter_clause(models.Holiday.department, branch, db)
    ).first()
    holiday_title = holiday_today.title if holiday_today else None

    # 4. Query AI Advisor
    threshold = _get_attendance_threshold(db, current_user)
    safe_bunks = max(0, int(attended / (threshold / 100.0) - total)) if total > 0 and pct >= threshold else 0
    needed_classes = max(0, math.ceil((threshold / 100.0 * total - attended) / max(0.01, 1.0 - threshold / 100.0))) if total > 0 and pct < threshold else 0
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    ai_result = call_gemini_api(
        student_name=student_name,
        roll=roll_num,
        branch=branch,
        semester=semester,
        section=section,
        pct=pct,
        attended=attended,
        total=total,
        safe_bunks=safe_bunks,
        needed_classes=needed_classes,
        today_summary=today_summary,
        api_key=gemini_key,
        holiday_title=holiday_title,
        threshold=threshold,
        db=db
    )

    return {
        "success": True,
        "student_name": student_name,
        "overall_attendance": pct,
        "safe_bunk_margin": safe_bunks,
        "recovery_goal": needed_classes,
        "is_safe": pct >= threshold,
        "is_holiday": bool(holiday_today),
        "holiday": {
            "title": holiday_today.title,
            "description": holiday_today.description,
            "date": holiday_today.date
        } if holiday_today else None,
        "ai_advisory": ai_result
    }

def _calc_target_classes_text(attended: int, total: int, target_pct: float) -> str:
    if total == 0:
        return f"No classes have been conducted yet. Attending upcoming lectures will keep you at **100%** (well above **{target_pct:.0f}%**)."
    current_pct = round((attended / total) * 100, 1)
    ratio = min(max(target_pct / 100.0, 0.01), 0.999)
    if current_pct >= target_pct:
        cush = max(0, int(attended / ratio - total))
        return (
            f"Your current attendance is **{current_pct}%** ({attended}/{total}), which already meets **{target_pct:.0f}%**!\n\n"
            f"- You can safely miss up to **{cush} lecture(s)** and still stay at or above **{target_pct:.0f}%**."
        )
    needed = max(1, math.ceil((ratio * total - attended) / (1.0 - ratio)))
    return (
        f"You are currently at **{current_pct}%** ({attended}/{total} classes).\n\n"
        f"- To reach **{target_pct:.0f}%**, you need to attend the next **{needed} consecutive lecture(s)** without any absence "
        f"(which brings your record to **{attended + needed}/{total + needed} = {((attended + needed) / (total + needed) * 100):.1f}%**)."
    )


def _safe_eval_math(expr_text: str) -> Optional[float]:
    import ast
    import operator
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
    }
    uops = {ast.UAdd: operator.pos, ast.USub: operator.neg}

    def _eval(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in uops:
            return uops[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            right = _eval(node.right)
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                return None
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                return None
            return ops[type(node.op)](_eval(node.left), right)
        raise ValueError("Unsupported")

    try:
        tree = ast.parse(expr_text.strip(), mode="eval")
        val = _eval(tree.body)
        return round(val, 4) if val is not None else None
    except Exception:
        return None


def _public_ai_source(internal_source: str) -> str:
    """Expose user-facing Helpify branding in chat badges instead of raw model/vendor strings."""
    if "Live Database Engine" in (internal_source or ""):
        return "Helpify • Live Campus DB"
    return "Helpify AI"


def _try_universal_offline_reply(
    message: str,
    user_name: str,
    scope_label: str,
    is_student: bool = False,
    account_summary: str = "",
) -> Optional[Tuple[str, str]]:
    """Handles greetings, user identity, Helpify identity, math calculations, and notice/application drafting when no external LLM key responds."""
    raw = (message or "").strip()
    q = raw.lower()
    src = "Helpify • Live Database Engine"

    # Logged-in user's own account identity & details
    if account_summary and any(
        p in q for p in ["who am i", "main kon hu", "mai kon hu", "main kaun hu", "mera naam", "my profile", "my details", "my account", "mere bare"]
    ):
        return (
            f"### Your Logged-In Account Details\n\n{account_summary}",
            src,
        )

    # Greetings & Helpify identity
    greet_words = {"hi", "hello", "hey", "hii", "hlo", "namaste", "good morning", "good afternoon", "good evening"}
    if q.strip("!?., ") in greet_words or any(p in q for p in ["who are you", "your name", "what is helpify", "kaun ho", "kya kar sakte"]):
        caps = (
            "- **Campus & Attendance Queries:** Check live attendance %, subject breakdown, safe bunk cushion, timetable, holidays & grievances.\n"
            "- **Universal Assistant:** Study help, coding questions, email/leave application drafting, math calculations, and general Q&A."
            if is_student
            else "- **Institutional Database Queries:** Live turnout, absent students today, department comparisons, defaulters, faculty/student lookup, grievances & timetable.\n"
                 "- **Universal Assistant:** Draft official circulars/notices, parent alerts, email templates, calculations & general Q&A."
        )
        return (
            f"Hello **{user_name}**! I am **Helpify**, your dual-mode AI & Campus Assistant for **{scope_label}**.\n\n"
            f"{caps}\n\nHow can I help you right now?",
            src,
        )

    # Notice / Email / Leave Application Drafting
    if any(k in q for k in ["draft ", "write a notice", "write notice", "write an email", "write email", "leave application", "circular", "notice for", "email for"]):
        today_disp = today_ist_formatted()
        if is_student:
            return (
                f"### Leave / Condonation Application Draft\n\n"
                f"**Subject:** Request for Attendance Consideration / Leave Approval\n\n"
                f"Respected HOD / Faculty Coordinator,\n\n"
                f"I am **{user_name}** from **{scope_label}**. I kindly request your approval for leave / attendance consideration dated **{today_disp}** due to unavoidable circumstances / official duty.\n\n"
                f"Thanking you,\n**{user_name}**\n*{scope_label}*",
                src,
            )
        return (
            f"### Official Circular / Notice Draft\n\n"
            f"**Office of {scope_label}** • *Date: {today_disp}*\n\n"
            f"**Subject:** Important Academic Notice\n\n"
            f"All students and faculty members of **{scope_label}** are hereby informed to note the upcoming schedule updates regarding *{raw}*. Please ensure full compliance and attendance on time.\n\n"
            f"**Issued By:** {user_name}",
            src,
        )

    # Safe Percentage / Arithmetic Calculation (e.g. "25 * 14", "15% of 800", "calculate 180 / 240")
    pct_of = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", q)
    if pct_of:
        p_val = float(pct_of.group(1))
        base_val = float(pct_of.group(2))
        ans = round((p_val / 100.0) * base_val, 4)
        return (f"**Result:** `{p_val:g}%` of `{base_val:g}` = **{ans:g}**", src)

    math_match = re.search(r"([\d\.\(\)\s]+[\+\-\*\/\%][\d\.\(\)\s\+\-\*\/\%]+)", q)
    if math_match and not any(k in q for k in ["absent", "defaulter", "attendance", "grievance", "roll", "semester"]):
        val = _safe_eval_math(math_match.group(1))
        if val is not None:
            formatted = int(val) if val.is_integer() else round(val, 4)
            return (f"**Result:** `{math_match.group(1).strip()}` = **{formatted}**", src)

    # Built-in Study / CS / Formula Quick Knowledge (when external LLM is offline)
    study_topics = [
        (("quadratic", "sridharacharya", "roots of equation"),
         "### Quadratic Equation Formula\n\nFor `ax² + bx + c = 0` (`a ≠ 0`):\n- **Roots:** `x = (-b ± √(b² - 4ac)) / (2a)`\n- **Discriminant:** `D = b² - 4ac` (`D > 0` real & distinct, `D = 0` equal, `D < 0` complex)"),
        (("binary search", "time complexity of binary search"),
         "### Binary Search\n\nWorks on **sorted** arrays by halving the search interval each step:\n- **Time Complexity:** Best `O(1)`, Average/Worst `O(log n)`\n- **Space Complexity:** Iterative `O(1)`, Recursive `O(log n)`\n- Mid index: `mid = low + (high - low) // 2` (prevents overflow)"),
        (("oops", "oop", "object oriented", "polymorphism", "encapsulation", "inheritance", "abstraction"),
         "### 4 Pillars of Object-Oriented Programming (OOP)\n\n1. **Encapsulation:** Wrapping data & methods inside a class with access control.\n2. **Abstraction:** Hiding internal implementation and exposing only essential interfaces.\n3. **Inheritance:** Reusing/extending properties and behavior from a parent class.\n4. **Polymorphism:** Same interface, multiple forms (compile-time overloading & runtime overriding)."),
        (("acid", "dbms transaction", "normalization", "sql join"),
         "### DBMS Core Concepts\n\n- **ACID Properties:** **A**tomicity (all-or-nothing), **C**onsistency (valid state), **I**solation (concurrent safety), **D**urability (persisted after commit).\n- **SQL Joins:** `INNER` (matching rows), `LEFT` (all left + matches), `RIGHT` (all right + matches), `FULL` (all rows).\n- **Normal Forms:** `1NF` (atomic values), `2NF` (no partial dependency), `3NF` (no transitive dependency)."),
        (("osi model", "tcp", "udp", "deadlock"),
         "### CS Core Reference\n\n- **OS Deadlock (4 Coffman Conditions):** Mutual Exclusion, Hold & Wait, No Preemption, Circular Wait.\n- **TCP vs UDP:** TCP is connection-oriented & reliable (`3-way handshake`); UDP is connectionless, faster & low-overhead.\n- **OSI 7 Layers:** Physical → Data Link → Network → Transport → Session → Presentation → Application."),
    ]
    for keywords, answer in study_topics:
        if any(kw in q for kw in keywords):
            return (answer, src)

    return None


def call_gemini_chat(
    message: str,
    history: List[ChatMessage],
    student_name: str,
    roll: str,
    branch: str,
    semester: int,
    section: str,
    pct: float,
    attended: int,
    total: int,
    safe_bunks: int,
    needed_classes: int,
    today_name: str,
    today_schedule_text: str,
    weekly_schedule_text: str,
    holidays_text: str,
    api_key: str,
    threshold: float = 75.0,
    subject_breakdown: Optional[List[Dict[str, Any]]] = None,
    today_holiday_text: str = "",
    weekly_slots_by_day: Optional[Dict[str, List[str]]] = None,
    grievances_summary: str = "",
    student_account_context: str = "",
    db: Any = None,
    local_user_email: str = "",
) -> tuple:
    subject_lines = []
    for sub in (subject_breakdown or []):
        subject_lines.append(
            f"- {sub['subject']}: **{sub['pct']}%** ({sub['present']}/{sub['total']})"
        )
    subjects_context = "\n".join(subject_lines) or "No subject-level attendance logs recorded yet."

    acct_block = student_account_context or (
        f"- Full Name: {student_name}\n"
        f"- Roll Number: {roll}\n"
        f"- Branch & Cohort: {branch}, Semester {semester}, Section {section}"
    )

    system_prompt = f"""You are Helpify, a friendly, ultra-smart Dual-Mode AI Assistant for students:
1. UNIVERSAL CHAT ASSISTANT: Answer ANY general question (coding, DSA, DBMS, study explanations, math, exam prep, career advice, writing emails/applications, translations, or casual conversation) cleanly.
2. LIVE CAMPUS DATABASE ASSISTANT: When asked about the student's profile, attendance, subjects, safe bunk limit, timetable, rooms, faculty, holidays, or grievances, use ONLY the verified live database telemetry below.

AUTHENTICATED USER TALKING TO YOU RIGHT NOW (You know this student directly—when asked "main kon hu", "who am I", "my profile", "my details", give their exact verified details below):
{acct_block}

VERIFIED LIVE STUDENT TELEMETRY ({student_name}, Roll: {roll}, {branch}, Sem {semester}, Sec {section}):
- Overall Attendance: {pct}% ({attended}/{total} classes attended). Minimum required: {threshold}%.
- Safe Bunk Allowance remaining: {safe_bunks} classes (while staying >= {threshold}%).
- Recovery Classes needed if < {threshold}%: {needed_classes} classes.
- Subject-wise Attendance Breakdown:
{subjects_context}
- Correction Grievances: {grievances_summary or 'None'}
- Today is: {today_name} | Holiday Status: {today_holiday_text or 'Regular Academic Day'}
- Today's Class Schedule:
{today_schedule_text}
- Official Upcoming Holidays:
{holidays_text}
- Weekly Timetable:
{weekly_schedule_text}

GUIDELINES:
1. Match the user's language/script: reply in English for English prompts, and clean Hinglish (Roman script) or simple English for Hinglish prompts—never switch to Devanagari Hindi script unless the user typed in Devanagari.
2. NEVER output raw LaTeX delimiters/commands (\\(...\\), \\frac, \\sqrt) or HTML tags (<br>); write formulas using clean Unicode symbols (√, π, ², ±, ×, ∫).
3. Never invent institutional attendance numbers or timetable slots — use the exact telemetry above for campus questions.
4. PRIVACY GUARDRAIL: You ONLY have access to this single logged-in student's own academic records. If asked about any other student's private data, roll number, email, phone, or attendance, refuse politely citing student privacy protection. Never expose passwords or system internals."""

    llm_res = invoke_chat_llm(
        system_prompt=system_prompt,
        history=history,
        message=message,
        temperature=0.5,
        max_tokens=1500,
        db=db,
    )
    if llm_res:
        return llm_res

    # ── Built-in Dual Engine Fallback (when no external AI provider responded) ──
    msg_lower = (message or "").lower()
    source_lbl = "Helpify • Live Database Engine"

    # 0. Universal offline checks (account identity, greetings, drafting, math)
    offline_acct_block = (
        f"{acct_block}\n- Login Email: `{local_user_email}`"
        if local_user_email and "Login Email" not in acct_block
        else acct_block
    )
    univ = _try_universal_offline_reply(
        message,
        student_name,
        f"{branch} (Sem {semester}, Sec {section})",
        is_student=True,
        account_summary=offline_acct_block,
    )
    if univ:
        return univ

    # 1. Explicit target percentage calculation (e.g. "reach 85%", "how to get 80%")
    pct_match = re.search(r"(\d{2,3}(?:\.\d+)?)\s*%", msg_lower)
    if pct_match and any(w in msg_lower for w in ["reach", "target", "need", "get", "attain", "chahiye", "kaise", "how many", "classes"]):
        target_val = min(99.0, max(50.0, float(pct_match.group(1))))
        if not any(w in msg_lower for w in ["bunk", "skip", "miss", "chhutti", "leave"]):
            return (
                f"### Target Attendance Plan ({target_val:.0f}%)\n\n" + _calc_target_classes_text(attended, total, target_val),
                source_lbl,
            )

    # 2. Holidays / College Closed / Festival Breaks (checked before 'today' schedule!)
    if any(w in msg_lower for w in ["holiday", "holidays", "closed", "chhutti", "vacation", "break", "festival", "off today"]):
        header = f"### Campus Holiday & Calendar Status ({today_name})\n\n"
        if today_holiday_text:
            header += f"**Today's Status:** Campus is **CLOSED** today ({today_holiday_text}).\n\n"
        else:
            header += f"**Today's Status:** Regular classes are active today ({today_name}) — no holiday declared for today.\n\n"
        return (
            f"{header}**Upcoming Official Holidays:**\n{holidays_text}",
            source_lbl,
        )

    # 3. Lowest / Subject-wise Attendance Breakdown
    if any(w in msg_lower for w in ["lowest", "worst", "subject", "subjects", "course", "courses", "weak", "kam kis"]):
        if not subject_breakdown:
            return (
                f"### Subject-Wise Attendance for {student_name}\n\n"
                f"Overall attendance is **{pct}%** ({attended}/{total} sessions), and no per-subject logs have been recorded yet.",
                source_lbl,
            )
        tbl = [
            f"### Subject-Wise Attendance Breakdown ({student_name})\n",
            "| Subject | Attended / Total | Percentage | Status |",
            "| :--- | :--- | :--- | :--- |",
        ]
        for sub in subject_breakdown:
            status_tag = "Safe" if sub["pct"] >= threshold else "Below Cutoff"
            tbl.append(f"| **{sub['subject']}** | {sub['present']} / {sub['total']} | **{sub['pct']}%** | {status_tag} |")
        lowest = subject_breakdown[0]
        tbl.append(f"\nLowest subject right now: **{lowest['subject']}** at **{lowest['pct']}%**.")
        return ("\n".join(tbl), source_lbl)

    # 4. Safe Bunk / Skip Calculation
    if any(w in msg_lower for w in ["bunk", "skip", "leave", "miss"]):
        if pct >= threshold:
            new_pct = round((attended / (total + 1)) * 100, 1) if total > 0 else 0.0
            status_after = f"stays above {threshold}%" if new_pct >= threshold else f"would drop below {threshold}%"
            return (
                f"### Safe Absence Check for {student_name}\n\n"
                f"Your current attendance is **{pct}%** ({attended}/{total} classes attended) vs the **{threshold}%** cutoff.\n\n"
                f"- **Safe Absence Margin:** **{safe_bunks} lecture(s)**\n"
                f"- **If you miss 1 class:** projected attendance becomes **{new_pct}%** ({status_after}).",
                source_lbl,
            )
        return (
            f"### Attendance Warning for {student_name}\n\n"
            f"Your verified attendance is **{pct}%** ({attended}/{total}), which is below **{threshold}%**.\n\n"
            f"- Skipping is not recommended right now — you need **{needed_classes} consecutive lecture(s)** without absence to reach **{threshold}%**.",
            source_lbl,
        )

    # 5. Timetable / Classes (Today or specific weekday)
    matched_day = next((d for d in DAYS_ORDER if d.lower() in msg_lower), None)
    if matched_day and weekly_slots_by_day is not None:
        day_lines = weekly_slots_by_day.get(matched_day, [])
        sched = "\n".join(day_lines) if day_lines else f"No classes scheduled on {matched_day}."
        return (
            f"### {matched_day} Schedule — {branch} (Sem {semester}, Sec {section})\n\n{sched}",
            source_lbl,
        )

    if any(w in msg_lower for w in ["schedule", "timetable", "routine", "lecture", "class", "room", "faculty", "teacher", "today", "aaj"]):
        if today_holiday_text:
            return (
                f"### Today's Schedule ({today_name})\n\n"
                f"Official holiday declared today: **{today_holiday_text}**. Regular lectures are suspended.",
                source_lbl,
            )
        return (
            f"### Today's Schedule ({today_name}) — {branch} (Sem {semester}, Sec {section})\n\n"
            f"{today_schedule_text}",
            source_lbl,
        )

    # 6. Grievances
    if any(w in msg_lower for w in ["grievance", "complaint", "dispute", "correction", "ticket"]):
        return (
            f"### Attendance Correction Requests ({student_name})\n\n"
            f"{grievances_summary or 'You have no correction grievances on record.'}",
            source_lbl,
        )

    # 7. Explicit Attendance Summary
    if any(w in msg_lower for w in ["reach", "target", "need", "recover", "percentage", "attendance", "percent", "status"]):
        extra = f"\n- **Safe Absence Margin:** {safe_bunks} lecture(s)" if pct >= threshold else f"\n- **Classes Needed for {threshold}%:** {needed_classes} consecutive lecture(s)"
        return (
            f"### Attendance Summary for {student_name} ({roll})\n\n"
            f"- **Overall Standing:** **{pct}%** ({attended}/{total} classes attended)\n"
            f"- **Cutoff Requirement:** {threshold}% ({'Eligible' if pct >= threshold else 'Below Cutoff'}){extra}"
            + (f"\n- **Lowest Subject:** {subject_breakdown[0]['subject']} ({subject_breakdown[0]['pct']}%)" if subject_breakdown else ""),
            source_lbl,
        )

    # 8. Open-ended universal question when no external LLM key is active
    return (
        f"Here is your **Live Campus Snapshot ({today_name})**:\n\n"
        f"- **Attendance:** **{pct}%** ({attended}/{total} classes • Cutoff {threshold}%)\n"
        f"- **Safe Absence Margin:** **{safe_bunks}** lecture(s)"
        + (f"\n- **Today's Holiday:** {today_holiday_text}" if today_holiday_text else "")
        + "\n\n**Ask Helpify directly about:**\n"
        "- *\"Subject-wise attendance breakdown\"* or *\"How many classes to reach 85%?\"*\n"
        "- *\"Today's schedule\"*, *\"Upcoming holidays\"*, or *\"My grievance status\"*\n"
        "- *\"Draft a leave application\"* or quick math / CS & study formulas (OOP, DBMS ACID, Binary Search, OSI).",
        source_lbl,
    )


@router.post("/ai-chat")
@limiter.limit("30/minute")
def campus_copilot_chat(
    request: Request,
    payload: AIChatRequest,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Interactive Campus AI Copilot Chatbot.
    Uses configured LLM provider (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`)
    with full student & subject telemetry context, or falls back to the live SQL query engine.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required for campus copilot.")

    # Staff Copilot delegation for HOD, Admin, and Teacher
    if current_user.role != models.RoleEnum.student and not payload.student_roll:
        return handle_staff_copilot_chat(payload, current_user, db)

    student = _resolve_copilot_student(current_user, payload.student_roll, db)

    student_name = student.full_name or "Student"
    roll_num = student.roll_number or ""
    branch = student.branch or "Academic Department"
    semester = student.semester or 1
    section = student.section or "A"

    threshold = _get_attendance_threshold(db, current_user)
    ratio = min(max(threshold / 100.0, 0.01), 0.999)

    # Compute overall & subject-wise attendance strictly from DB
    logs_rows = (
        db.query(models.AttendanceLog, models.AcademicSession, models.Subject)
        .outerjoin(models.AcademicSession, models.AttendanceLog.session_id == models.AcademicSession.id)
        .outerjoin(models.Subject, models.AcademicSession.subject_id == models.Subject.id)
        .filter(models.AttendanceLog.student_id == student.id)
        .all()
    )
    total = len(logs_rows)
    attended = sum(1 for l, _, _ in logs_rows if l.is_present)
    pct = round((attended / total * 100), 1) if total > 0 else 0.0

    safe_bunks = max(0, int(attended / ratio - total)) if total > 0 and pct >= threshold else 0
    needed_classes = max(0, math.ceil((ratio * total - attended) / (1.0 - ratio))) if total > 0 and pct < threshold else 0

    subj_agg: Dict[str, Dict[str, int]] = {}
    for log_row, sess_row, sub_row in logs_rows:
        s_title = (
            f"{sub_row.name} ({sub_row.code})" if sub_row
            else (sess_row.custom_subject_name if (sess_row and sess_row.custom_subject_name) else "General Lecture")
        )
        bucket = subj_agg.setdefault(s_title, {"present": 0, "total": 0})
        bucket["total"] += 1
        if log_row.is_present:
            bucket["present"] += 1

    subject_breakdown = sorted(
        [
            {
                "subject": name,
                "present": vals["present"],
                "total": vals["total"],
                "pct": round((vals["present"] / vals["total"] * 100), 1) if vals["total"] > 0 else 0.0,
            }
            for name, vals in subj_agg.items()
        ],
        key=lambda x: x["pct"],
    )

    # Today's & Weekly timetable slots
    today_name = today_ist_day_name()
    all_slots = db.query(models.TimetableSlot).filter(
        branch_filter_clause(models.TimetableSlot.branch, branch, db),
        models.TimetableSlot.semester == semester,
        func.upper(func.trim(models.TimetableSlot.section)) == section.strip().upper()
    ).all()

    weekly_slots_by_day: Dict[str, List[str]] = {d: [] for d in DAYS_ORDER}
    for s in all_slots:
        line = (
            f"- {s.start_time} to {s.end_time}: "
            f"{s.custom_subject_name or (s.subject.name if s.subject else 'Class')} | "
            f"Faculty: {s.custom_teacher_name or (s.teacher.full_name if s.teacher else 'Faculty')} | "
            f"Room: {s.room_number or '-'} ({s.session_type})"
        )
        if s.day_of_week in weekly_slots_by_day:
            weekly_slots_by_day[s.day_of_week].append(line)

    today_slots_lines = weekly_slots_by_day.get(today_name, [])
    today_schedule_text = "\n".join(today_slots_lines) if today_slots_lines else (
        f"Weekend ({today_name}) — no regular classes scheduled." if today_name not in DAYS_ORDER
        else "No classes scheduled today."
    )
    weekly_schedule_text = "\n".join(
        f"[{d}] {item[2:]}"
        for d in DAYS_ORDER
        for item in weekly_slots_by_day.get(d, [])
    ) or "No weekly timetable slots configured yet."

    # Fetch official college holidays + check today
    today_str = today_ist_str()
    today_hol = db.query(models.Holiday).filter(
        models.Holiday.date == today_str,
        holiday_department_filter_clause(models.Holiday.department, branch, db)
    ).first()
    today_holiday_text = f"{today_hol.title} ({today_hol.description or 'Official Holiday'})" if today_hol else ""

    upcoming_holidays = db.query(models.Holiday).filter(
        models.Holiday.date >= today_str
    ).order_by(models.Holiday.date.asc()).limit(8).all()
    holidays_text = "\n".join([
        f"- {h.date}: {h.title} ({h.description or 'Official Holiday'})"
        for h in upcoming_holidays
    ]) or "No upcoming holidays declared in the official academic calendar."

    g_rows = db.query(models.Grievance).filter(models.Grievance.student_id == student.id).order_by(models.Grievance.id.desc()).limit(5).all()
    grievances_summary = (
        "\n".join(f"- #{g.id}: {g.status} — {g.reason}" for g in g_rows)
        if g_rows else "No attendance correction requests filed."
    )

    student_account_context = (
        f"- Full Name: **{student_name}**\n"
        f"- Role: **Student**\n"
        f"- Roll Number: `{roll_num or '-'}`\n"
        f"- Branch / Semester / Section: **{branch}** • Semester **{semester}** • Section **{section}** (Sub-batch {student.sub_batch or 'A1'})\n"
        f"- Faculty Mentor: {student.mentor_name or 'Assigned Department Mentor'}\n"
        f"- Biometric Face Enrolled: {'Yes' if student.face_encoding else 'No'}\n"
        f"- Current Overall Attendance: **{pct}%** ({attended}/{total} classes)"
    )

    reply, source = call_gemini_chat(
        message=payload.message,
        history=payload.history or [],
        student_name=student_name,
        roll=roll_num,
        branch=branch,
        semester=semester,
        section=section,
        pct=pct,
        attended=attended,
        total=total,
        safe_bunks=safe_bunks,
        needed_classes=needed_classes,
        today_name=today_name,
        today_schedule_text=today_schedule_text,
        weekly_schedule_text=weekly_schedule_text,
        holidays_text=holidays_text,
        api_key=os.getenv("GEMINI_API_KEY", ""),
        threshold=threshold,
        subject_breakdown=subject_breakdown,
        today_holiday_text=today_holiday_text,
        weekly_slots_by_day=weekly_slots_by_day,
        grievances_summary=grievances_summary,
        student_account_context=student_account_context,
        db=db,
        local_user_email=(current_user.email if current_user else ""),
    )

    p_stat = get_helpify_provider_status(db)
    suggested = [
        "Is college closed today or any holiday this week?",
        "Can I safely bunk today's last lecture?",
        "Which subjects have lowest attendance?",
        "How many classes do I need for 85% attendance?",
        "Draft a leave application to HOD for today"
    ]

    return {
        "success": True,
        "assistant_name": "Helpify",
        "reply": reply,
        "source": _public_ai_source(source),
        "provider": source,
        "ai_mode": "database" if "Live Database Engine" in source else "llm",
        "providers": {
            "any_llm_configured": p_stat.get("any_llm_configured", False),
            "gemini": p_stat.get("gemini_configured", False),
            "groq": p_stat.get("groq_configured", False),
            "omniroute": p_stat.get("omniroute_configured", False),
            "freellm": p_stat.get("freellm_configured", False),
        },
        "suggested_questions": suggested
    }


# ==============================================================================
# ROLE-AWARE EXECUTIVE AI COPILOT FOR HOD, ADMIN & TEACHER PORTALS
# ==============================================================================

def call_gemini_staff_chat(
    message: str,
    history: List[ChatMessage],
    user_name: str,
    role_title: str,
    department: str,
    today_str: str,
    today_sessions_summary: str,
    absent_students: List[Dict[str, Any]],
    defaulters: List[Dict[str, Any]],
    turnout_summary: str,
    pending_grievances: List[Dict[str, Any]],
    api_key: str,
    threshold: float = 75.0,
    departments_summary: Optional[List[Dict[str, Any]]] = None,
    faculty_list: Optional[List[Dict[str, Any]]] = None,
    student_records: Optional[List[Dict[str, Any]]] = None,
    today_timetable_summary: str = "",
    holidays_summary: str = "",
    user_account_context: str = "",
    db: Any = None,
    local_user_email: str = "",
) -> tuple:
    absent_table_lines = []
    if absent_students:
        absent_table_lines.append("| Roll Number | Student Name | Branch & Sem | Subject | Time |")
        absent_table_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for s in absent_students[:35]:
            absent_table_lines.append(
                f"| {s.get('roll', '-')} | {s.get('name', '-')} | {s.get('branch', '-')} Sem {s.get('semester', '-')} | {s.get('subject', '-')} | {s.get('time', '-')} |"
            )
    absent_text = "\n".join(absent_table_lines)

    defaulters_table_lines = []
    if defaulters:
        defaulters_table_lines.append("| Roll Number | Student Name | Branch & Sem | Attendance % | Attended / Total |")
        defaulters_table_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for d in defaulters[:25]:
            defaulters_table_lines.append(
                f"| {d.get('roll', '-')} | {d.get('name', '-')} | {d.get('branch', '-')} Sem {d.get('semester', '-')} | {d.get('percentage', 0.0)}% | {d.get('attended', 0)} / {d.get('total', 0)} |"
            )
    defaulters_text = "\n".join(defaulters_table_lines)

    dept_table_lines = []
    if departments_summary:
        dept_table_lines.append("| Department | Students | Faculty | Turnout % | Defaulters |")
        dept_table_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for ds in departments_summary:
            dept_table_lines.append(
                f"| {ds['name']} | {ds['students']} | {ds['faculty']} | {ds['turnout']}% | {ds['defaulters']} |"
            )
    dept_text = "\n".join(dept_table_lines)

    grievance_lines = "\n".join(
        f"- #{g['id']} {g['student']} ({g['roll']}, {g['subject']} on {g['date']}): {g['reason']}"
        for g in pending_grievances[:15]
    ) or "None."

    faculty_text = "\n".join(
        f"- {f['name']} ({f['role']} • {f['department']} • {f['email']})"
        for f in (faculty_list or [])[:30]
    ) or "No faculty records found."

    staff_acct_block = user_account_context or (
        f"- Full Name: **{user_name}**\n"
        f"- Role / Title: **{role_title}**\n"
        f"- Department Scope: **{department}**"
    )

    system_prompt = f"""You are Helpify, a smart Dual-Mode Executive AI Assistant.
1. UNIVERSAL CHAT ASSISTANT: Answer ANY general question (academic writing, circulars/notices, parent communication, Excel/SQL/code help, math calculations/formulas, HR/policy drafting, explanations, or general chat) cleanly.
2. LIVE CAMPUS DATABASE ASSISTANT: When asked about the logged-in user's account/profile or institutional attendance, absentees, defaulters, students, faculty, departments, timetables, holidays, or grievances, use ONLY the verified live database details below (never invent names or numbers).

AUTHENTICATED USER SPEAKING TO YOU RIGHT NOW (You know this logged-in user directly—when asked "main kon hu", "who am I", "meri profile", "my details", or "my account", directly give their exact verified details below):
{staff_acct_block}

CURRENT LIVE INSTITUTIONAL TELEMETRY ({today_str}):
- Department Scope: {department}
- Minimum Attendance Threshold: {threshold}%
- Enrolled Students in Scope: {len(student_records or [])} | Faculty Count: {len(faculty_list or [])}
- Turnout Status Today: {turnout_summary}
- Scheduled Timetable Today:
{today_timetable_summary or 'No scheduled slots today.'}
- Conducted Sessions Today:
{today_sessions_summary or 'No sessions conducted yet today.'}
- Department Summary:
{dept_text or 'Single department scope.'}
- Faculty Directory:
{faculty_text}
- Upcoming Holidays:
{holidays_summary or 'No upcoming holidays declared.'}
- ABSENT STUDENTS TODAY ({len(absent_students)}):
{absent_text or 'None recorded absent today.'}
- DEFAULTERS (< {threshold}%) ({len(defaulters)}):
{defaulters_text or f'None below {threshold}%.'}
- PENDING GRIEVANCES ({len(pending_grievances)}):
{grievance_lines}

GUIDELINES:
1. Match the user's language/script: reply in English for English questions, and clean Hinglish (Roman script) or simple English for Hinglish questions—never switch to Devanagari Hindi script unless the user typed in Devanagari.
2. NEVER output raw LaTeX delimiters/commands (\\(...\\), \\frac, \\sqrt) or HTML tags (<br>); format math formulas in plain readable Unicode symbols (√, π, ², ±, ×, ∫, d/dx).
3. Strictly respect the user account block and live telemetry above for all user & college facts.
4. PRIVACY & SCOPE GUARDRAIL: Only answer using data within {department}. Never reveal other departments' records, user passwords, credentials, API keys, or secret system internals."""

    llm_res = invoke_chat_llm(
        system_prompt=system_prompt,
        history=history,
        message=message,
        temperature=0.35,
        max_tokens=1600,
        db=db,
    )
    if llm_res:
        return llm_res

    # ── Built-in Dual Engine Fallback (when no external AI provider responded) ──
    q = (message or "").strip().lower()
    src = "Helpify • Live Database Engine"

    offline_staff_acct_block = (
        f"{staff_acct_block}\n- Login Email: `{local_user_email}`"
        if local_user_email and "Login Email" not in staff_acct_block
        else staff_acct_block
    )
    univ = _try_universal_offline_reply(
        message, user_name, department, is_student=False, account_summary=offline_staff_acct_block
    )
    if univ:
        return univ

    # 1. Specific Student lookup by roll number or name match
    if student_records:
        matched_students = []
        tokens = set(re.findall(r"[a-z0-9\-_]{3,}", q))
        for st in student_records:
            roll_l = str(st.get("roll") or "").lower()
            name_l = str(st.get("name") or "").lower()
            first_l = name_l.split()[0] if name_l else ""
            if (roll_l and roll_l in tokens) or (len(name_l) >= 3 and name_l in q) or (len(first_l) >= 4 and first_l in tokens and any(w in q for w in ["student", "roll", "attendance", "about", "status", "check", "kaisa", "kitni"])):
                matched_students.append(st)
        if matched_students and not any(w in q for w in ["all ", "list all", "sabhi", "every"]):
            lines = [f"### Student Attendance Record ({len(matched_students)} Match)\n"]
            for st in matched_students[:8]:
                lines.append(
                    f"- **{st['name']}** (`{st['roll']}`) — **{st['branch']}** (Sem {st['semester']}, Sec {st['section']})\n"
                    f"  - Attendance: **{st['percentage']}%** ({st['attended']}/{st['total']} classes) • Status: **{'Eligible' if st['total'] == 0 or st['percentage'] >= threshold else f'Below {threshold}%'}**"
                )
            return ("\n".join(lines), src)

    # 2. Department comparison / branch summary
    if any(k in q for k in ["department", "departments", "dept", "branch", "branches", "compare", "comparison", "ranking"]):
        if not departments_summary:
            return (
                f"### Department Summary ({department})\n\n"
                f"- **Enrolled Students:** {len(student_records or [])}\n"
                f"- **Faculty:** {len(faculty_list or [])}\n"
                f"- {turnout_summary}\n"
                f"- **Defaulters (< {threshold}%):** {len(defaulters)}",
                src,
            )
        lines = [f"### Department-Wise Attendance & Roster Summary ({today_str})\n"]
        lines.append("| Department | Students | Faculty | Overall Turnout | Defaulters |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for ds in departments_summary:
            lines.append(f"| **{ds['name']}** | {ds['students']} | {ds['faculty']} | **{ds['turnout']}%** | {ds['defaulters']} |")
        return ("\n".join(lines), src)

    # 3. Absent Students Today
    if any(k in q for k in ["absent", "absentees", "anupasthit", "missing", "kon absent", "kaun absent"]):
        if not absent_students:
            return (
                f"### Today's Absentee Report ({today_str})\n\n"
                f"No students are currently marked absent in today's recorded sessions for **{department}**.",
                src,
            )
        lines = [f"### Today's Absent Students ({len(absent_students)} Absentees — {department})\n"]
        lines.append("| Roll Number | Student Name | Branch & Sem | Subject / Lecture | Time |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for s in absent_students[:35]:
            lines.append(f"| **{s.get('roll', '-')}** | {s.get('name', '-')} | {s.get('branch', '-')} (Sem {s.get('semester', '-')}) | {s.get('subject', '-')} | {s.get('time', '-')} |")
        return ("\n".join(lines), src)

    # 4. Defaulters Roster
    if any(k in q for k in ["defaulter", "defaulters", "short attendance", "kam attendance", "below", "critical", "debar"]):
        if not defaulters:
            return (
                f"### Defaulters Roster (< {threshold}%)\n\n"
                f"Currently **no students** in **{department}** are below the **{threshold}%** attendance cutoff.",
                src,
            )
        lines = [f"### Defaulters Roster (< {threshold}% Cutoff — {department})\n"]
        lines.append(f"Found **{len(defaulters)}** student(s) below **{threshold}%**:\n")
        lines.append("| Roll Number | Student Name | Branch & Sem | Attendance | Attended / Total |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for d in defaulters[:25]:
            lines.append(f"| **{d.get('roll', '-')}** | {d.get('name', '-')} | {d.get('branch', '-')} Sem {d.get('semester', '-')} | **{d.get('percentage', 0.0)}%** | {d.get('attended', 0)} / {d.get('total', 0)} |")
        if len(defaulters) > 25:
            lines.append(f"\n*Showing top 25 of {len(defaulters)} defaulters.*")
        return ("\n".join(lines), src)

    # 5. Grievances & Correction Tickets
    if any(k in q for k in ["grievance", "grievances", "complaint", "dispute", "ticket", "correction"]):
        if not pending_grievances:
            return (
                f"### Pending Grievances ({department})\n\n"
                f"There are currently **0** pending student attendance correction grievances in **{department}**.",
                src,
            )
        lines = [f"### Pending Student Grievances ({len(pending_grievances)} Tickets — {department})\n"]
        lines.append("| ID | Student | Subject | Date | Reason |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for g in pending_grievances[:15]:
            lines.append(f"| **#{g['id']}** | {g['student']} ({g['roll']}) | {g['subject']} | {g['date']} | {g['reason']} |")
        return ("\n".join(lines), src)

    # 6. Faculty / Teacher / HOD Directory
    if any(k in q for k in ["faculty", "teacher", "teachers", "professor", "hod", "staff", "sir", "mam"]):
        if not faculty_list:
            return (f"### Faculty Directory ({department})\n\nNo faculty records found in **{department}**.", src)
        matched_fac = [f for f in faculty_list if len(f["name"].strip()) >= 3 and f["name"].lower() in q]
        list_to_show = matched_fac or faculty_list[:25]
        lines = [f"### Faculty Roster ({len(list_to_show)} of {len(faculty_list)} in {department})\n"]
        lines.append("| Name | Role | Department | Email |")
        lines.append("| :--- | :--- | :--- | :--- |")
        for f in list_to_show:
            lines.append(f"| **{f['name']}** | {f['role']} | {f['department']} | {f['email']} |")
        return ("\n".join(lines), src)

    # 7. Holidays / Calendar
    if any(k in q for k in ["holiday", "holidays", "chhutti", "closed", "vacation", "break"]):
        return (
            f"### Institutional Holiday Calendar ({department})\n\n{holidays_summary or 'No upcoming holidays declared.'}",
            src,
        )

    # 8. Schedule / Timetable / Conducted Sessions
    if any(k in q for k in ["timetable", "schedule", "classes", "session", "sessions", "lecture", "lectures", "aaj ke"]):
        return (
            f"### Today's Timetable & Sessions ({today_str} — {department})\n\n"
            f"**Scheduled Classes:**\n{today_timetable_summary or 'No timetable slots configured for today.'}\n\n"
            f"**Conducted Attendance Sessions:**\n{today_sessions_summary or 'No attendance sessions recorded yet today.'}",
            src,
        )

    # 9. Institutional Stats vs General Open-Ended Prompt
    if any(k in q for k in ["turnout", "attendance", "overall", "summary", "stats", "overview", "snapshot", "present", "count", "how many", "kitne", "report", "status"]):
        return (
            f"### Live Academic Summary ({today_str} — {department})\n\n"
            f"- **Enrolled Students:** {len(student_records or [])} • **Faculty:** {len(faculty_list or [])}\n"
            f"- {turnout_summary}\n"
            f"- **Absentees Today:** {len(absent_students)} • **Defaulters (< {threshold}%):** {len(defaulters)} • **Pending Grievances:** {len(pending_grievances)}\n\n"
            f"**Today's Conducted Sessions:**\n{today_sessions_summary or 'No sessions conducted yet today.'}",
            src,
        )

    admin_hint = (
        "\n\n*Admin Tip: You can connect Gemini, Groq, OpenRouter, or OpenAI anytime in **Settings → Helpify AI Providers** to enable open-ended general chat.*"
        if "administrator" in (role_title or "").lower()
        else ""
    )
    return (
        f"Here is your **Live Academic Snapshot ({today_str} — {department})**:\n\n"
        f"- **Enrolled Students:** {len(student_records or [])} • **Faculty:** {len(faculty_list or [])} • {turnout_summary}\n"
        f"- **Absentees Today:** {len(absent_students)} • **Defaulters (< {threshold}%):** {len(defaulters)} • **Pending Grievances:** {len(pending_grievances)}\n\n"
        f"**Try asking me for:**\n"
        f"- *\"List absent students today\"* or *\"Show defaulters below {threshold:.0f}%\"*\n"
        f"- *\"Department-wise comparison\"*, *\"Today's timetable\"*, or *\"Pending grievances\"*\n"
        f"- *\"Draft an official notice\"* or quick percentage calculations."
        f"{admin_hint}",
        src,
    )


def handle_staff_copilot_chat(
    payload: AIChatRequest,
    current_user: models.User,
    db: Session
) -> Dict[str, Any]:
    role = current_user.role.value if hasattr(current_user.role, 'value') else str(current_user.role)
    role_title = "Head of Department (HOD)" if role == "hod" else ("Campus Administrator" if role == "admin" else "Faculty Member")
    user_name = (
        (current_user.teacher_profile.full_name if getattr(current_user, "teacher_profile", None) else None)
        or getattr(current_user, "full_name", None)
        or (current_user.email.split("@")[0].title() if current_user.email else "Academic Officer")
    )

    if role == "admin":
        dept = "All Departments"
    else:
        dept = _staff_department_scope(current_user, db) or "__UNASSIGNED_SCOPE__"

    threshold = _get_attendance_threshold(db, current_user)
    today = now_ist_naive()
    today_str = today.strftime("%Y-%m-%d")
    today_name = today_ist_day_name()
    today_midnight = today.replace(hour=0, minute=0, second=0, microsecond=0)

    # Query today's conducted sessions (strictly department-isolated for HOD/Teacher)
    is_scoped_staff = role in ("hod", "teacher") and bool(dept) and dept != "All Departments"
    sess_query = db.query(models.AcademicSession).filter(
        models.AcademicSession.start_time >= today_midnight
    )
    if role == "hod" and is_scoped_staff:
        sess_query = sess_query.filter(branch_filter_clause(models.AcademicSession.branch, dept, db))
    elif role == "teacher":
        tp = current_user.teacher_profile
        if tp and is_scoped_staff:
            sess_query = sess_query.filter(
                or_(
                    models.AcademicSession.teacher_id == tp.id,
                    branch_filter_clause(models.AcademicSession.branch, dept, db),
                )
            )
        elif tp:
            sess_query = sess_query.filter(models.AcademicSession.teacher_id == tp.id)
    today_sessions = sess_query.order_by(models.AcademicSession.start_time.asc()).all()

    absent_students = []
    present_count = 0
    absent_count = 0
    today_sess_lines = []

    for s in today_sessions:
        s_name = s.custom_subject_name or (s.subject.name if s.subject else "Class Session")
        s_time = s.start_time.strftime("%I:%M %p") if s.start_time else "Scheduled"

        logs = db.query(models.AttendanceLog, models.StudentProfile).join(
            models.StudentProfile, models.AttendanceLog.student_id == models.StudentProfile.id
        ).filter(models.AttendanceLog.session_id == s.id).all()

        s_pres = sum(1 for l, _ in logs if l.is_present)
        s_abs = sum(1 for l, _ in logs if not l.is_present)
        present_count += s_pres
        absent_count += s_abs

        today_sess_lines.append(
            f"- **{s_name}** ({s.branch} Sem {s.semester}): {s_pres} present, {s_abs} absent (Conducted by {s.conducted_by_name or 'Faculty'}) at {s_time}"
        )

        for l, st in logs:
            if not l.is_present:
                absent_students.append({
                    "roll": st.roll_number,
                    "name": st.full_name,
                    "branch": st.branch or s.branch,
                    "semester": st.semester or s.semester,
                    "subject": s_name,
                    "time": s_time
                })

    tot_marked = present_count + absent_count
    turnout_pct = round((present_count / tot_marked * 100), 1) if tot_marked > 0 else 0.0
    turnout_summary = f"Total Attendance Records Marked Today: **{tot_marked}** (Present: **{present_count}**, Absent: **{absent_count}**, Overall Turnout: **{turnout_pct}%**)"

    # Scoped students & full attendance aggregation
    st_query = db.query(models.StudentProfile)
    if is_scoped_staff:
        st_query = st_query.filter(branch_filter_clause(models.StudentProfile.branch, dept, db))
    all_scoped_students = st_query.limit(500).all()

    stats_dict: Dict[int, tuple] = {}
    st_ids = [st.id for st in all_scoped_students]
    if st_ids:
        agg_logs = db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("tot"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("pres")  # noqa: E712
        ).filter(models.AttendanceLog.student_id.in_(st_ids)).group_by(models.AttendanceLog.student_id).all()
        stats_dict = {sid: (int(tot or 0), int(pres or 0)) for sid, tot, pres in agg_logs}

    defaulters = []
    student_records = []
    for st in all_scoped_students:
        tot, pres = stats_dict.get(st.id, (0, 0))
        p = round((pres / tot * 100), 1) if tot > 0 else 0.0
        student_records.append({
            "id": st.id,
            "roll": st.roll_number,
            "name": st.full_name,
            "branch": st.branch or "Unassigned",
            "semester": st.semester or 1,
            "section": st.section or "A",
            "attended": pres,
            "total": tot,
            "percentage": p,
        })
        if tot > 0 and p < threshold:
            defaulters.append({
                "roll": st.roll_number,
                "name": st.full_name,
                "branch": st.branch,
                "semester": st.semester,
                "percentage": p,
                "attended": pres,
                "total": tot
            })
    defaulters.sort(key=lambda x: x["percentage"])

    # Scoped Faculty (excluding Admin account)
    t_query = db.query(models.TeacherProfile, models.User).join(
        models.User, models.TeacherProfile.user_id == models.User.id
    ).filter(models.User.role != models.RoleEnum.admin)
    if is_scoped_staff:
        t_query = t_query.filter(branch_filter_clause(models.TeacherProfile.department, dept, db))
    faculty_list = [
        {
            "name": tp.full_name,
            "department": tp.department or "General",
            "role": u.role.value.upper() if hasattr(u.role, "value") else str(u.role).upper(),
            "email": u.email,
        }
        for tp, u in t_query.all()
    ]

    # Department comparison summary (canonical matching prevents substring clashes & alias duplication)
    all_depts = db.query(models.Department).all()
    dept_alias_to_name: Dict[str, str] = {}
    dept_buckets: Dict[str, Dict[str, Any]] = {}
    for d_row in all_depts:
        if d_row.name:
            dept_alias_to_name[d_row.name.strip().lower()] = d_row.name
        if d_row.code:
            dept_alias_to_name[d_row.code.strip().lower()] = d_row.name
        if is_scoped_staff and not departments_match(dept, d_row.name, dept_rows=all_depts):
            continue
        dept_buckets[d_row.name] = {"name": d_row.name, "students": 0, "faculty": 0, "pres": 0, "tot": 0, "defaulters": 0}
    for sr in student_records:
        raw_b = sr["branch"]
        b = dept_alias_to_name.get(raw_b.strip().lower(), raw_b)
        bucket = dept_buckets.setdefault(b, {"name": b, "students": 0, "faculty": 0, "pres": 0, "tot": 0, "defaulters": 0})
        bucket["students"] += 1
        bucket["pres"] += sr["attended"]
        bucket["tot"] += sr["total"]
        if sr["total"] > 0 and sr["percentage"] < threshold:
            bucket["defaulters"] += 1
    for fl in faculty_list:
        raw_b = fl["department"]
        b = dept_alias_to_name.get(raw_b.strip().lower(), raw_b)
        if b in dept_buckets:
            dept_buckets[b]["faculty"] += 1
    departments_summary = [
        {
            "name": v["name"],
            "students": v["students"],
            "faculty": v["faculty"],
            "turnout": round((v["pres"] / v["tot"] * 100), 1) if v["tot"] > 0 else 0.0,
            "defaulters": v["defaulters"],
        }
        for v in sorted(dept_buckets.values(), key=lambda x: x["students"], reverse=True)
    ]

    # Pending grievances (strictly filtered by department even when student list is empty)
    g_query = (
        db.query(models.Grievance, models.StudentProfile, models.AcademicSession, models.Subject)
        .join(models.StudentProfile, models.Grievance.student_id == models.StudentProfile.id)
        .outerjoin(models.AcademicSession, models.Grievance.session_id == models.AcademicSession.id)
        .outerjoin(models.Subject, models.AcademicSession.subject_id == models.Subject.id)
        .filter(models.Grievance.status.ilike("%pending%"))
    )
    if is_scoped_staff:
        g_query = g_query.filter(branch_filter_clause(models.StudentProfile.branch, dept, db))
    pending_grievances = [
        {
            "id": g.id,
            "student": st.full_name,
            "roll": st.roll_number,
            "subject": sub.name if sub else (sess.custom_subject_name if sess else "Attendance Correction"),
            "date": sess.start_time.strftime("%Y-%m-%d") if (sess and sess.start_time) else today_str,
            "reason": g.reason or "-",
        }
        for g, st, sess, sub in g_query.order_by(models.Grievance.id.desc()).limit(25).all()
    ]

    # Today's timetable slots
    tt_query = db.query(models.TimetableSlot).filter(models.TimetableSlot.day_of_week == today_name)
    if is_scoped_staff:
        tt_query = tt_query.filter(branch_filter_clause(models.TimetableSlot.branch, dept, db))
    today_timetable_summary = "\n".join(
        f"- {sl.start_time}-{sl.end_time}: {sl.custom_subject_name or (sl.subject.name if sl.subject else 'Lecture')} "
        f"({sl.branch} Sem {sl.semester}-{sl.section} • Room {sl.room_number or '-'})"
        for sl in tt_query.limit(20).all()
    )

    hol_query = db.query(models.Holiday).filter(models.Holiday.date >= today_str)
    if is_scoped_staff:
        hol_query = hol_query.filter(holiday_department_filter_clause(models.Holiday.department, dept, db))
    holidays_summary = "\n".join(
        f"- {h.date}: {h.title} ({h.description or 'Official Holiday'})"
        for h in hol_query.order_by(models.Holiday.date.asc()).limit(6).all()
    )

    today_sessions_summary = "\n".join(today_sess_lines)

    # Full logged-in account & workload summary for personal context ("main kon hu", "my account")
    tp_self = getattr(current_user, "teacher_profile", None) or db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == current_user.id).first()
    self_slots_q = db.query(models.TimetableSlot)
    if tp_self:
        self_slots_q = self_slots_q.filter(
            or_(models.TimetableSlot.teacher_id == tp_self.id, models.TimetableSlot.custom_teacher_name.ilike(f"%{user_name}%"))
        )
    else:
        self_slots_q = self_slots_q.filter(models.TimetableSlot.custom_teacher_name.ilike(f"%{user_name}%"))
    self_slots = self_slots_q.limit(12).all()
    self_classes_text = "; ".join(
        f"{sl.day_of_week} {sl.start_time}: {sl.custom_subject_name or (sl.subject.name if sl.subject else 'Class')} ({sl.branch} Sem {sl.semester}-{sl.section})"
        for sl in self_slots
    ) or ("Overseeing all institutional operations" if role == "admin" else f"Department leadership & oversight ({dept})")
    self_sessions_conducted = (
        db.query(models.AcademicSession).filter(models.AcademicSession.teacher_id == tp_self.id).count()
        if tp_self else 0
    )
    user_account_context = (
        f"- Full Name: **{user_name}**\n"
        f"- Role / Title: **{role_title}** ({role.upper()})\n"
        f"- Department / Scope: **{dept}**\n"
        f"- Active Campus Scope: **{len(student_records)}** students • **{len(faculty_list)}** faculty • **{len(pending_grievances)}** pending grievances\n"
        f"- Classes Conducted by You: **{self_sessions_conducted}** sessions\n"
        f"- Assigned Schedule / Responsibilities: {self_classes_text}"
    )

    reply, source = call_gemini_staff_chat(
        message=payload.message,
        history=payload.history or [],
        user_name=user_name,
        role_title=role_title,
        department=dept,
        today_str=today_str,
        today_sessions_summary=today_sessions_summary,
        absent_students=absent_students,
        defaulters=defaulters,
        turnout_summary=turnout_summary,
        pending_grievances=pending_grievances,
        api_key=os.getenv("GEMINI_API_KEY", ""),
        threshold=threshold,
        departments_summary=departments_summary,
        faculty_list=faculty_list,
        student_records=student_records,
        today_timetable_summary=today_timetable_summary,
        holidays_summary=holidays_summary,
        user_account_context=user_account_context,
        db=db,
        local_user_email=(current_user.email if current_user else ""),
    )

    p_stat = get_helpify_provider_status(db)
    suggested = [
        "List all absent students today with roll numbers and subjects",
        f"Show me all defaulters below {threshold:.0f}% attendance",
        "Show department-wise attendance summary and comparison",
        "Draft an official notice for upcoming parent review meeting"
    ]

    return {
        "success": True,
        "assistant_name": "Helpify",
        "reply": reply,
        "source": _public_ai_source(source),
        "provider": source,
        "ai_mode": "database" if "Live Database Engine" in source else "llm",
        "providers": {
            "any_llm_configured": p_stat.get("any_llm_configured", False),
            "gemini": p_stat.get("gemini_configured", False),
            "groq": p_stat.get("groq_configured", False),
            "omniroute": p_stat.get("omniroute_configured", False),
            "freellm": p_stat.get("freellm_configured", False),
        },
        "suggested_questions": suggested
    }


@router.get("/ai-status")
def copilot_ai_status(
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional),
):
    """Lightweight capability probe for Helpify portals (never leaks secrets or keys)."""
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    p_stat = get_helpify_provider_status(db)
    role_val = current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role)
    return {
        "assistant_name": "Helpify",
        "ready": True,
        "universal_ai_active": bool(p_stat.get("any_llm_configured", False)),
        "mode": "universal" if p_stat.get("any_llm_configured", False) else "campus_db",
        "is_admin": role_val == "admin",
    }


@router.post("/staff-ai-chat")
@limiter.limit("30/minute")
def staff_campus_copilot_chat(
    request: Request,
    payload: AIChatRequest,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Role-aware Executive AI Copilot for HOD, Admin, and Teacher portals.
    Answers queries about today's absentees, turnout, defaulters, timetable, and grievances.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required for staff copilot.")
    if current_user.role == models.RoleEnum.student:
        raise HTTPException(status_code=403, detail="Students should use the student copilot endpoint.")
    return handle_staff_copilot_chat(payload, current_user, db)
