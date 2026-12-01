from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import or_
from datetime import datetime, time as dtime, timedelta
from typing import Optional, List, Dict, Any
from pydantic import BaseModel
import csv
import io
import json
import os
import re
import urllib.request
import urllib.error
from jose import jwt, JWTError

try:
    from .. import models, schemas, database, security
    from .auth import get_current_user
    from ..time_utils import today_ist_day_name, today_ist_str, today_ist_formatted, now_ist_naive, format_time_ist, to_ist
except (ImportError, ValueError):
    import models, schemas, database, security
    from routers.auth import get_current_user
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
    content: str

class AIChatRequest(BaseModel):
    message: str
    student_roll: Optional[str] = None
    history: Optional[List[ChatMessage]] = []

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
        models.TimetableSlot.branch == branch,
        models.TimetableSlot.semester == semester,
        models.TimetableSlot.section == section.upper()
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
        models.TimetableSlot.branch == branch,
        models.TimetableSlot.semester == semester,
        models.TimetableSlot.section == (section or "A").upper(),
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

    # Check if today is an official institutional holiday
    today_str = today_ist_str()
    holiday_today = db.query(models.Holiday).filter(
        models.Holiday.date == today_str,
        or_(models.Holiday.department == "all", models.Holiday.department.ilike(f"%{branch}%"))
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

    slot = db.query(models.TimetableSlot).filter(models.TimetableSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found.")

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

    db.delete(slot)
    db.commit()
    return {"success": True, "message": "Slot deleted successfully."}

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
            q = q.filter(models.TimetableSlot.branch == b_clean)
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

    content = await file.read()
    decoded = content.decode("utf-8-sig")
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
        slot_idx = int(row.get("slot_index") or (imported_count + 1))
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

        # Check for subject match in DB
        matched_sub = db.query(models.Subject).filter(models.Subject.name.ilike(f"%{subj_name}%")).first()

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
    holiday_title: Optional[str] = None
) -> Dict[str, Any]:
    """Calls Gemini REST API or falls back to intelligent deterministic advisor."""
    schedule_text = ", ".join(today_summary) if today_summary else "General Departmental Schedule"
    holiday_clause = f"\n- Today's Special Status: Official Institutional Holiday ({holiday_title}). College is closed today and regular classroom lectures are suspended!" if holiday_title else ""
    
    prompt = f"""You are the university's official AI Academic & Attendance Advisor for student {student_name} (Roll: {roll}) in {branch}, Semester {semester}, Section {section}.
Stats:
- Current Attendance: {pct}% ({attended}/{total} classes attended). Minimum required: 75.0%.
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

    # Fast Gemini generation with strict 3.5s timeout for snappy UI response
    models_to_try = [
        "gemini-2.5-flash-lite",
        "gemini-flash-latest"
    ]

    for model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4}
        }
        b = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=b, headers={"Content-Type": "application/json"}, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=3.5) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                text = res_data["candidates"][0]["content"]["parts"][0]["text"].strip()
                # Clean potential backticks
                if text.startswith("```json"):
                    text = text[7:]
                if text.startswith("```"):
                    text = text[3:]
                if text.endswith("```"):
                    text = text[:-3]
                parsed = json.loads(text.strip())
                parsed["source"] = f"Powered by Google Gemini ({model})"
                return parsed
        except Exception:
            continue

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

    if pct >= 75.0:
        return {
            "headline": f"Commendable Attendance {student_name}: Academic Standing in Safe Zone.",
            "status_badge": "Eligible" if safe_bunks > 0 else "Safe Standing",
            "executive_summary": f"Your attendance is maintained at {pct}%, well clear of the mandatory 75% examination threshold with zero debarment risk.",
            "today_gameplan": "Attend all scheduled core lectures and practical labs to maintain your safe margin.",
            "recovery_step": f"You are in the safe zone with an absence cushion of {safe_bunks} lecture(s) without dropping below 75%.",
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
            "executive_summary": f"Your current attendance of {pct}% is below the mandatory 75% institutional requirement. Immediate recovery is advised.",
            "today_gameplan": "Attend all scheduled lectures and practical sessions today to immediately begin boosting your percentage.",
            "recovery_step": f"You need to attend the next {needed_classes} consecutive lectures without absence to restore 75% eligibility.",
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
    student = None
    # Privacy safeguard: Students cannot snoop on other students' advisory or telemetry
    if current_user and current_user.role == models.RoleEnum.student:
        student = current_user.student_profile or db.query(models.StudentProfile).filter(models.StudentProfile.user_id == current_user.id).first()
        if not student and current_user.email:
            roll_candidate = current_user.email.split("@")[0].upper()
            student = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == roll_candidate).first()
    elif student_roll:
        student = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == student_roll.strip().upper()).first()
    elif current_user:
        student = db.query(models.StudentProfile).filter(models.StudentProfile.user_id == current_user.id).first()
        if not student and current_user.email:
            roll_candidate = current_user.email.split("@")[0].upper()
            student = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == roll_candidate).first()

    if not student:
        raise HTTPException(status_code=404, detail="Student profile not found. Please ensure your student account is registered.")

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
        models.TimetableSlot.branch == branch,
        models.TimetableSlot.semester == semester,
        models.TimetableSlot.section == section,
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
        or_(models.Holiday.department == "all", models.Holiday.department.ilike(f"%{branch}%"))
    ).first()
    holiday_title = holiday_today.title if holiday_today else None

    # 4. Query Google Gemini AI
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
        holiday_title=holiday_title
    )

    return {
        "success": True,
        "student_name": student_name,
        "overall_attendance": pct,
        "safe_bunk_margin": safe_bunks,
        "recovery_goal": needed_classes,
        "is_safe": pct >= 75.0,
        "is_holiday": bool(holiday_today),
        "holiday": {
            "title": holiday_today.title,
            "description": holiday_today.description,
            "date": holiday_today.date
        } if holiday_today else None,
        "ai_advisory": ai_result
    }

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
    api_key: str
) -> tuple:
    system_prompt = f"""You are Campus Copilot, the university's ultra-smart, empathetic, and friendly AI Academic Advisor for college students powered by Google Gemini.
You are talking to {student_name} (Roll: {roll}, {branch}, Semester {semester}, Section {section}).

CURRENT LIVE STUDENT TELEMETRY:
- Overall Attendance: {pct}% ({attended}/{total} classes attended). Minimum required: 75.0%.
- Safe Bunk Allowance remaining: {safe_bunks} classes (can be missed while staying >= 75%).
- Recovery Classes needed if < 75%: {needed_classes} classes.
- Today is: {today_name}
- Today's Class Schedule:
{today_schedule_text}

OFFICIAL ACADEMIC HOLIDAYS CALENDAR:
{holidays_text}

WEEKLY TIMETABLE OVERVIEW:
{weekly_schedule_text}

GUIDELINES:
1. Speak in a friendly, conversational tone (natural mix of English and Hinglish if appropriate, e.g. "Aap easily...", "Bunk safely...").
2. Be mathematically accurate with attendance calculations and bunk limits.
3. If asked about holidays, festival leaves, college closures, or exam breaks, refer directly to the Official Academic Holidays Calendar above.
4. If they ask about skipping a class today, calculate and explain the exact impact on their percentage.
5. If they ask about faculty, timings, or rooms, refer directly to their timetable.
6. Keep your responses concise, clean (use markdown bold/bullets where helpful), encouraging, and actionable.
"""

    models_to_try = [
        "gemini-3.1-flash-lite",
        "gemini-3.1-flash-lite-preview",
        "gemini-3.8-flash",
        "gemini-3.5-flash",
        "gemini-flash-latest"
    ]

    contents = []
    for h in history[-8:]:
        role = "user" if h.role == "user" else "model"
        contents.append({"role": role, "parts": [{"text": h.content}]})

    contents.append({"role": "user", "parts": [{"text": message}]})

    for model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 600}
        }
        b = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=b, headers={"Content-Type": "application/json"}, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=6) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                text = res_data["candidates"][0]["content"]["parts"][0]["text"].strip()
                return text, f"Google Gemini ({model})"
        except Exception:
            continue

    # ── Tier 2: Secondary AI Fallback Router (OmniRoute / FreeLLMAPI) ──
    secondary_endpoints = [
        # OmniRoute (Port 20128)
        {
            "url": os.getenv("OMNIROUTE_URL", "http://127.0.0.1:20128/v1/chat/completions"),
            "key": os.getenv("OMNIROUTE_API_KEY", "65e6147ccf10914449d518b99b3ebeb171d25528d2acc5a8de2f8954df7a8285"),
            "model": os.getenv("OMNIROUTE_MODEL", "deepseek-ai/DeepSeek-V3"),
            "label": "OmniRoute AI Router"
        },
        # FreeLLMAPI (Port 3001)
        {
            "url": os.getenv("FREELLM_URL", "http://127.0.0.1:3001/v1/chat/completions"),
            "key": os.getenv("FREELLM_API_KEY", "none"),
            "model": os.getenv("FREELLM_MODEL", "default"),
            "label": "FreeLLMAPI Router"
        }
    ]

    for ep in secondary_endpoints:
        try:
            messages = [{"role": "system", "content": system_prompt}]
            for h in history[-6:]:
                r = "user" if getattr(h, "role", "user") == "user" else "assistant"
                c = getattr(h, "content", "")
                if c:
                    messages.append({"role": r, "content": c})
            messages.append({"role": "user", "content": message})

            payload = {
                "model": ep["model"],
                "messages": messages,
                "temperature": 0.7,
                "max_tokens": 600
            }
            b = json.dumps(payload).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            if ep["key"] and ep["key"] != "none":
                headers["Authorization"] = f"Bearer {ep['key']}"

            req = urllib.request.Request(ep["url"], data=b, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=4) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                choices = res_data.get("choices", [])
                if choices and "message" in choices[0]:
                    ans = choices[0]["message"].get("content", "").strip()
                    if ans:
                        return ans, f"{ep['label']} ({ep['model']})"
        except Exception:
            continue

    # ── Tier 3: Local Zero-Failure Mathematical Engine ──
    msg_lower = message.lower()
    if any(w in msg_lower for w in ["bunk", "skip", "chhutti", "leave", "miss"]):
        if pct >= 75:
            new_pct = round(((attended) / (total + 1)) * 100, 1) if total > 0 else 80.0
            return (
                f"**Attendance Standing Analysis for {student_name}:**\n\n"
                f"Your verified attendance is currently **{pct}%** ({attended}/{total} classes attended). "
                f"You have a **safe absence cushion of {safe_bunks} lecture(s)** above the mandatory 75% threshold.\n\n"
                f"- If you miss 1 class, your projected attendance will adjust to **{new_pct}%** (which remains safely above 75%).\n"
                f"- **Recommendation:** Maintain attendance across all practical labs and core subjects to protect your margin.",
                "Campus Copilot Engine (Local AI)"
            )
        else:
            return (
                f"**Attendance Debarment Advisory for {student_name}:**\n\n"
                f"Your verified attendance is currently **{pct}%**, which is below the mandatory 75% examination threshold.\n\n"
                f"You need to attend the next **{needed_classes} consecutive lectures without absence** to restore 75% eligibility.",
                "Campus Copilot Engine (Local AI)"
            )
    elif any(w in msg_lower for w in ["schedule", "timetable", "class", "today", "aaj", "routine", "lecture"]):
        return (
            f"**Today's Academic Schedule ({today_name}) for {branch} (Sem {semester}-{section}):**\n\n"
            f"{today_schedule_text}\n\n"
            f"**Tip:** Scan the faculty dynamic QR code within 10 seconds of lecture start.",
            "Campus Copilot Engine (Local AI)"
        )
    elif any(w in msg_lower for w in ["attendance", "percent", "score", "status"]):
        return (
            f"**Attendance Summary for {student_name}:**\n\n"
            f"- **Overall Percentage:** **{pct}%**\n"
            f"- **Attended:** {attended} of {total} conducted classes\n"
            f"- **Status:** {'Safe Standing (Eligible)' if pct >= 75 else 'Debarment Advisory (< 75%)'}\n"
            f"- **Safe Absence Cushion:** {safe_bunks} lecture(s)\n\n"
            f"Consistent attendance supports internal assessment marks and exam clearance.",
            "Campus Copilot Engine (Local AI)"
        )
    else:
        return (
            f"Hello {student_name}! I am your **Campus Academic Copilot**.\n\n"
            f"I can assist you with your **live attendance ({pct}%)**, **today's timetable schedule**, and **safe absence calculations**.\n\n"
            f"You can ask me questions like:\n"
            f"- *'Can I miss today's last lecture and stay above 75%?'*\n"
            f"- *'What is my class schedule today?'*\n"
            f"- *'How many classes do I need to reach 85% attendance?'*",
            "Campus Copilot Engine (Local AI)"
        )


@router.post("/ai-chat")
def campus_copilot_chat(
    payload: AIChatRequest,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional)
):
    """
    Interactive Campus AI Copilot Chatbot powered by Google Gemini.
    Provides conversational answers about attendance health, safe bunks,
    today's schedule, and timetable queries with full student telemetry context.
    """
    if not current_user:
        raise HTTPException(status_code=401, detail="Authentication required for campus copilot.")

    # Staff Copilot delegation for HOD, Admin, and Teacher
    if current_user.role != models.RoleEnum.student and not payload.student_roll:
        return handle_staff_copilot_chat(payload, current_user, db)

    student = None
    # Privacy safeguard: Students cannot snoop on other students' chat telemetry
    if current_user and current_user.role == models.RoleEnum.student:
        student = current_user.student_profile or db.query(models.StudentProfile).filter(models.StudentProfile.user_id == current_user.id).first()
        if not student and current_user.email:
            roll_candidate = current_user.email.split("@")[0].upper()
            student = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == roll_candidate).first()
    elif payload.student_roll:
        student = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == payload.student_roll.strip().upper()).first()
    elif current_user:
        student = db.query(models.StudentProfile).filter(models.StudentProfile.user_id == current_user.id).first()
        if not student and current_user.email:
            roll_candidate = current_user.email.split("@")[0].upper()
            student = db.query(models.StudentProfile).filter(models.StudentProfile.roll_number == roll_candidate).first()

    if not student:
        raise HTTPException(status_code=404, detail="Student profile not found. Please ensure your student account is registered.")

    student_name = student.full_name or "Student"
    roll_num = student.roll_number or ""
    branch = student.branch or "Academic Department"
    semester = student.semester or 1
    section = student.section or "A"

    # Compute Attendance Stats (Strictly dynamic from DB, 0.0% if no sessions yet)
    logs = db.query(models.AttendanceLog).filter(models.AttendanceLog.student_id == student.id).all() if student else []
    total = len(logs)
    attended = sum(1 for l in logs if l.is_present)
    pct = round((attended / total * 100), 1) if total > 0 else 0.0

    # Safe bunks / recovery
    safe_bunks = max(0, int(attended / 0.75 - total)) if total > 0 and pct >= 75 else 0
    needed_classes = max(0, int((0.75 * total - attended) / 0.25) + 1) if total > 0 and pct < 75 else 0

    # Today's slots
    today_name = today_ist_day_name()
    effective_day = today_name if today_name in DAYS_ORDER else "Monday"
    today_slots = db.query(models.TimetableSlot).filter(
        models.TimetableSlot.branch == branch,
        models.TimetableSlot.semester == semester,
        models.TimetableSlot.section == section,
        models.TimetableSlot.day_of_week == effective_day
    ).all()

    today_schedule_text = "\n".join([
        f"- {s.start_time} to {s.end_time}: {s.custom_subject_name or (s.subject.name if s.subject else 'Class')} | Faculty: {s.custom_teacher_name or (s.teacher.full_name if s.teacher else 'Faculty')} | Room: {s.room_number} ({s.session_type})"
        for s in today_slots
    ]) or "No classes scheduled today."

    # Weekly overview
    all_slots = db.query(models.TimetableSlot).filter(
        models.TimetableSlot.branch == branch,
        models.TimetableSlot.semester == semester,
        models.TimetableSlot.section == section
    ).all()
    weekly_schedule_text = "\n".join([
        f"[{s.day_of_week}] {s.start_time}-{s.end_time}: {s.custom_subject_name or 'Subject'} ({s.room_number})"
        for s in all_slots
    ]) or "Standard College Curriculum"

    # Fetch official college holidays
    upcoming_holidays = db.query(models.Holiday).filter(
        models.Holiday.date >= today_ist_str()
    ).order_by(models.Holiday.date.asc()).limit(8).all()
    holidays_text = "\n".join([
        f"- {h.date}: {h.title} ({h.description or 'Official Holiday'})"
        for h in upcoming_holidays
    ]) or "No upcoming holidays declared in the official academic calendar."

    gemini_key = os.getenv("GEMINI_API_KEY", "")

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
        api_key=gemini_key
    )

    suggested = [
        "Is college closed today or any holiday this week?",
        "Can I safely bunk today's last lecture?",
        "Show my schedule for today",
        f"How many classes do I need for 85% attendance?"
    ]

    return {
        "success": True,
        "reply": reply,
        "source": source,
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
    pending_grievances_cnt: int,
    api_key: str
) -> tuple:
    # Format tables for context
    absent_table_lines = []
    if absent_students:
        absent_table_lines.append("| Roll Number | Student Name | Branch & Sem | Subject | Time |")
        absent_table_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for s in absent_students[:35]:
            absent_table_lines.append(f"| {s.get('roll', '-')} | {s.get('name', '-')} | {s.get('branch', '-')} Sem {s.get('semester', '-')} | {s.get('subject', '-')} | {s.get('time', '-')} |")
    absent_text = "\n".join(absent_table_lines)

    defaulters_table_lines = []
    if defaulters:
        defaulters_table_lines.append("| Roll Number | Student Name | Branch & Sem | Attendance % | Attended / Total |")
        defaulters_table_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for d in defaulters[:25]:
            defaulters_table_lines.append(f"| {d.get('roll', '-')} | {d.get('name', '-')} | {d.get('branch', '-')} Sem {d.get('semester', '-')} | {d.get('percentage', 0.0)}% | {d.get('attended', 0)} / {d.get('total', 0)} |")
    defaulters_text = "\n".join(defaulters_table_lines)

    system_prompt = f"""You are Executive Campus AI Copilot, the intelligent institutional assistant for university administrators, HODs, and faculty members, powered by Google Gemini.
You are assisting {user_name} ({role_title}, {department}).

CURRENT LIVE CAMPUS & DEPARTMENT TELEMETRY ({today_str}):
- Department Scope: {department}
- Turnout Status Today: {turnout_summary}
- Today's Classes & Sessions:
{today_sessions_summary or 'No sessions conducted yet today.'}

- ABSENT STUDENTS TODAY ({len(absent_students)} students recorded absent):
{absent_text or 'None. All marked students are present today.'}

- CRITICAL DEFAULTER STUDENTS (< 75% ATTENDANCE) ({len(defaulters)} students):
{defaulters_text or 'None. No students currently below 75% in this scope.'}

- PENDING GRIEVANCES / DISPUTES: {pending_grievances_cnt} tickets pending review.

EXECUTIVE INSTRUCTIONS:
1. If the user asks who is absent today, kitne bacche absent hain, or for names of absentees, IMMEDIATELY list their full names, roll numbers, and subjects clearly in a markdown table or bullet points.
2. If asked about defaulters, low attendance, or who is below 75%, provide the list with student names, roll numbers, and exact attendance percentages.
3. If asked about today's turnout, class turnout, or attendance status, give the exact numbers and percentage.
4. If asked about pending grievances or complaints, summarize them.
5. If asked about today's schedule or lectures, summarize today's sessions.
6. Respond professionally, directly, and concisely using clean markdown. Natural English or Hindi/Hinglish matching user tone.
"""

    if api_key:
        models_to_try = [
            "gemini-3.1-flash-lite",
            "gemini-3.1-flash-lite-preview",
            "gemini-3.8-flash",
            "gemini-3.5-flash",
            "gemini-flash-latest"
        ]

        contents = []
        for h in history[-8:]:
            role = "user" if h.role == "user" else "model"
            contents.append({"role": role, "parts": [{"text": h.content}]})
        contents.append({"role": "user", "parts": [{"text": message}]})

        for model in models_to_try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": 800}
            }
            b = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=b, headers={"Content-Type": "application/json"}, method="POST")

            try:
                with urllib.request.urlopen(req, timeout=6) as response:
                    res_data = json.loads(response.read().decode("utf-8"))
                    text = res_data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    return text, f"Google Gemini ({model})"
            except Exception:
                continue

    # Fallback to Local Executive AI Data Engine
    q = (message or "").lower()

    if any(k in q for k in ["absent", "absentees", "anupasthit", "bache absent", "who is absent", "kitne absent", "kon absent", "kaun absent", "missing"]):
        if not absent_students:
            return (
                f"### Today's Absentee Report ({today_str})\n\n"
                f"**Status:** No students are currently marked absent in today's recorded sessions for **{department}**.\n\n"
                f"All students marked in today's sessions attended successfully.",
                "Executive AI Engine (Live Database)"
            )
        lines = [f"### Today's Absent Students ({len(absent_students)} Absentees)\n"]
        lines.append(f"Recorded absentees for today ({today_str}) in **{department}**:\n")
        lines.append("| Roll Number | Student Name | Branch & Sem | Subject / Lecture | Time |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for s in absent_students:
            lines.append(f"| **{s.get('roll', '-')}** | {s.get('name', '-')} | {s.get('branch', '-')} (Sem {s.get('semester', '-')}) | {s.get('subject', '-')} | {s.get('time', '-')} |")
        lines.append(f"\n*Summary:* Total **{len(absent_students)}** absentees recorded across today's sessions.")
        return ("\n".join(lines), "Executive AI Engine (Live Database)")

    if any(k in q for k in ["defaulter", "defaulters", "short attendance", "kam attendance", "below 75", "critical", "debar", "attendance kam"]):
        if not defaulters:
            return (
                f"### Defaulters Roster (< 75%)\n\n"
                f"Good news! Currently **no students** in **{department}** are below the mandatory 75% attendance threshold.",
                "Executive AI Engine (Live Database)"
            )
        lines = [f"### Critical Defaulters Roster (< 75% Threshold)\n"]
        lines.append(f"Found **{len(defaulters)}** students below the mandatory 75% attendance threshold in **{department}**:\n")
        lines.append("| Roll Number | Student Name | Branch & Sem | Attendance | Classes Attended |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for d in defaulters[:25]:
            lines.append(f"| **{d.get('roll', '-')}** | {d.get('name', '-')} | {d.get('branch', '-')} Sem {d.get('semester', '-')} | **{d.get('percentage', 0.0)}%** | {d.get('attended', 0)} / {d.get('total', 0)} |")
        if len(defaulters) > 25:
            lines.append(f"\n*...and {len(defaulters) - 25} more students in the full roster.*")
        return ("\n".join(lines), "Executive AI Engine (Live Database)")

    if any(k in q for k in ["turnout", "attendance", "overall", "aaj ki attendance", "percentage", "kitne present", "present count", "summary", "stats"]):
        return (
            f"### Today's Attendance Overview ({today_str})\n\n"
            f"**Department Scope:** {department}\n\n"
            f"{turnout_summary}\n\n"
            f"**Today's Conducted Classes:**\n"
            f"{today_sessions_summary or 'No sessions recorded yet today.'}\n\n"
            f"- **Active Defaulters (<75%):** {len(defaulters)} students\n"
            f"- **Pending Grievances:** {pending_grievances_cnt}",
            "Executive AI Engine (Live Database)"
        )

    if any(k in q for k in ["grievance", "complaint", "dispute", "ticket"]):
        return (
            f"### Grievance & Dispute Status\n\n"
            f"There are currently **{pending_grievances_cnt}** pending student grievances requiring review in **{department}**.\n\n"
            f"You can review and resolve disputes directly from the **Grievances** tab.",
            "Executive AI Engine (Live Database)"
        )

    if any(k in q for k in ["timetable", "schedule", "classes", "session", "lecture", "aaj ke lecture"]):
        return (
            f"### Today's Schedule & Sessions ({today_str})\n\n"
            f"**Department:** {department}\n\n"
            f"{today_sessions_summary or 'No lectures or sessions recorded yet today.'}",
            "Executive AI Engine (Live Database)"
        )

    return (
        f"### Executive AI Copilot\n\n"
        f"Hello **{user_name}** ({role_title})! I am your real-time academic operations assistant for **{department}**.\n\n"
        f"**Live Snapshot for Today ({today_str}):**\n"
        f"- {turnout_summary}\n"
        f"- **Absentees Today:** {len(absent_students)} students\n"
        f"- **Defaulters (<75%):** {len(defaulters)} students\n"
        f"- **Pending Grievances:** {pending_grievances_cnt}\n\n"
        f"**You can ask me questions like:**\n"
        f"- *\"Aaj kitne students absent hain aur unke naam kya hain?\"*\n"
        f"- *\"Show me all defaulters below 75% attendance\"*\n"
        f"- *\"What is today's turnout and session summary?\"*\n"
        f"- *\"Are there any pending grievances to resolve?\"*",
        "Executive AI Engine (Local AI)"
    )


def handle_staff_copilot_chat(
    payload: AIChatRequest,
    current_user: models.User,
    db: Session
) -> Dict[str, Any]:
    role = current_user.role.value if hasattr(current_user.role, 'value') else str(current_user.role)
    role_title = "Head of Department (HOD)" if role == "hod" else ("Campus Administrator" if role == "admin" else "Faculty Member")
    user_name = current_user.full_name or (current_user.email.split("@")[0].title() if current_user.email else "Academic Officer")

    # Scope
    dept = current_user.department
    if not dept and current_user.teacher_profile:
        dept = current_user.teacher_profile.department
    if role == "admin":
        dept = "All Departments"
    elif not dept:
        dept = "Academic Department"

    today = now_ist_naive()
    today_str = today.strftime("%Y-%m-%d")
    today_midnight = today.replace(hour=0, minute=0, second=0, microsecond=0)

    # Query today's sessions
    sess_query = db.query(models.AcademicSession).filter(
        models.AcademicSession.start_time >= today_midnight
    )
    if role == "hod" and dept and dept != "All Departments":
        sess_query = sess_query.filter(models.AcademicSession.branch.ilike(f"%{dept}%"))
    elif role == "teacher":
        tp = current_user.teacher_profile
        if tp:
            sess_query = sess_query.filter(
                or_(
                    models.AcademicSession.teacher_id == tp.id,
                    models.AcademicSession.conducted_by_name.ilike(f"%{tp.full_name}%"),
                    models.AcademicSession.branch.ilike(f"%{dept}%")
                )
            )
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

        s_pres = sum(1 for l, st in logs if l.is_present)
        s_abs = sum(1 for l, st in logs if not l.is_present)
        present_count += s_pres
        absent_count += s_abs

        today_sess_lines.append(f"- **{s_name}** ({s.branch} Sem {s.semester}): {s_pres} present, {s_abs} absent (Conducted by {s.conducted_by_name or 'Faculty'}) at {s_time}")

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

    # Defaulters (< 75%)
    st_query = db.query(models.StudentProfile)
    if role == "hod" and dept and dept != "All Departments":
        st_query = st_query.filter(models.StudentProfile.branch.ilike(f"%{dept}%"))
    all_scoped_students = st_query.limit(200).all()

    defaulters = []
    st_ids = [st.id for st in all_scoped_students]
    if st_ids:
        from sqlalchemy import case, func
        agg_logs = db.query(
            models.AttendanceLog.student_id,
            func.count(models.AttendanceLog.id).label("tot"),
            func.sum(case((models.AttendanceLog.is_present == True, 1), else_=0)).label("pres")
        ).filter(models.AttendanceLog.student_id.in_(st_ids)).group_by(models.AttendanceLog.student_id).all()
        stats_dict = {sid: (tot, pres or 0) for sid, tot, pres in agg_logs}
        for st in all_scoped_students:
            tot, pres = stats_dict.get(st.id, (0, 0))
            p = round((pres / tot * 100), 1) if tot > 0 else 0.0
            if tot > 0 and p < 75.0:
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

    # Pending grievances
    g_query = db.query(models.Grievance).filter(models.Grievance.status == "PENDING")
    if role == "hod" and dept and dept != "All Departments":
        dept_st_ids = [st.id for st in all_scoped_students]
        if dept_st_ids:
            g_query = g_query.filter(models.Grievance.student_id.in_(dept_st_ids))
    pending_grievances_cnt = g_query.count()

    today_sessions_summary = "\n".join(today_sess_lines)
    gemini_key = os.getenv("GEMINI_API_KEY", "")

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
        pending_grievances_cnt=pending_grievances_cnt,
        api_key=gemini_key
    )

    suggested = [
        "Aaj kitne students absent hain aur unke naam kya hain?",
        "Show me all defaulters below 75% attendance",
        "What is today's turnout and session summary?",
        "Are there any pending grievances to resolve?"
    ]

    return {
        "success": True,
        "reply": reply,
        "source": source,
        "suggested_questions": suggested
    }


@router.post("/staff-ai-chat")
def staff_campus_copilot_chat(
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
