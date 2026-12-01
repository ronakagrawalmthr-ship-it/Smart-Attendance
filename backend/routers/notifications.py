from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, timedelta, date

try:
    from .. import models, database
    from .auth import get_current_user, get_current_user_optional
    from ..services.push_notification_service import notify_user_id, send_expo_push_batch
    from ..services.special_days import observances_in_range
    from ..services.live_calendar import fetch_live_today
    from ..time_utils import now_ist_naive, now_ist, today_ist_date, to_ist, format_time_ist
except (ImportError, ValueError):
    import models, database
    from routers.auth import get_current_user, get_current_user_optional
    from services.push_notification_service import notify_user_id, send_expo_push_batch
    from services.special_days import observances_in_range
    from services.live_calendar import fetch_live_today
    try:
        from time_utils import now_ist_naive, now_ist, today_ist_date, to_ist, format_time_ist
    except (ImportError, ValueError):
        from datetime import timezone, timedelta
        _IST = timezone(timedelta(hours=5, minutes=30))
        def now_ist_naive(): return datetime.now(_IST).replace(tzinfo=None)
        def now_ist(): return datetime.now(_IST)
        def today_ist_date(): return now_ist().date()
        def to_ist(dt): return dt
        def format_time_ist(dt): return dt.strftime("%H:%M") if dt else "Today"

router = APIRouter(
    prefix="/notifications",
    tags=["Push Notifications & Device Management"]
)

class RegisterTokenRequest(BaseModel):
    token: str
    platform: Optional[str] = "expo"
    device_name: Optional[str] = None

class TestPushRequest(BaseModel):
    title: Optional[str] = "Smart Attendance System"
    body: Optional[str] = "Test push notification from FastAPI backend."

@router.post("/push-token")
def register_device_push_token(
    payload: RegisterTokenRequest,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Registers or updates an Expo push token for the currently authenticated user.
    """
    token_str = payload.token.strip()
    if not token_str:
        raise HTTPException(status_code=400, detail="Push token cannot be empty.")

    existing = db.query(models.DevicePushToken).filter(models.DevicePushToken.token == token_str).first()
    if existing:
        existing.user_id = current_user.id
        existing.platform = payload.platform or "expo"
        existing.device_name = payload.device_name
        existing.updated_at = now_ist_naive()
    else:
        new_token = models.DevicePushToken(
            user_id=current_user.id,
            token=token_str,
            platform=payload.platform or "expo",
            device_name=payload.device_name,
            updated_at=now_ist_naive()
        )
        db.add(new_token)

    db.commit()
    return {
        "success": True,
        "message": "Device push token registered successfully.",
        "token": token_str
    }

@router.delete("/push-token")
def unregister_device_push_token(
    token: str,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Unregisters a push token (called during logout).
    """
    existing = db.query(models.DevicePushToken).filter(
        models.DevicePushToken.token == token.strip(),
        models.DevicePushToken.user_id == current_user.id
    ).first()
    if existing:
        db.delete(existing)
        db.commit()
        return {"success": True, "message": "Token removed."}
    return {"success": False, "message": "Token not found."}

@router.post("/test-push")
def send_test_push_to_self(
    payload: TestPushRequest,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Dispatches an immediate test push notification to all registered devices of the logged-in user.
    """
    res = notify_user_id(
        db=db,
        user_id=current_user.id,
        title=payload.title or "Smart Attendance Alert",
        body=payload.body or "Test notification delivered successfully!",
        data={"type": "TEST_ALERT", "timestamp": now_ist().isoformat()}
    )
    if isinstance(res, dict):
        count = res.get("sent_count", 0)
        targeted = res.get("devices_targeted", 0)
        is_success = res.get("success", False)
        error = res.get("error")
    else:
        count = targeted = int(res)
        is_success = True
        error = None

    return {
        "success": is_success,
        "devices_targeted": targeted,
        "sent_count": count,
        "error": error,
        "message": f"Push notification dispatched to {count} device(s)." if is_success else f"Push notification delivery failed: {error}"
    }


@router.get("/recent")
def get_recent_notifications(
    days: int = 7,
    request: Request = None,
    db: Session = Depends(database.get_db),
    current_user: Optional[models.User] = Depends(get_current_user_optional),
):
    """Real notifications from the last `days` days for the Dynamic Island history panel.

    Public-safe for unauthenticated callers (holidays + observances only, no PII).
    Authenticated callers additionally get attendance finalizations, grievances,
    and parent-alert dispatches.
    """
    days = max(1, min(int(days or 7), 30))
    today = today_ist_date()
    cutoff_date = today - timedelta(days=days - 1)
    cutoff_dt = datetime(cutoff_date.year, cutoff_date.month, cutoff_date.day)

    items: List[dict] = []

    # 1. Real observances / festivals in range (always safe, no PII)
    for o in observances_in_range(cutoff_date, today):
        items.append({
            "id": f"obs-{o['date']}-{o['name']}",
            "type": "observance",
            "title": o["name"],
            "detail": o["blurb"],
            "date": o["date"],
            "sort": o["date"],
            "badge": o["category"].upper(),
        })

    # 1b. Live internet "On this day" events for today (real, no mocks)
    try:
        live = fetch_live_today(today)
        if live.get("source") == "live:wikimedia":
            for ev in live.get("events", []):
                items.append({
                    "id": f"wikev-{today.strftime('%Y-%m-%d')}-{ev[:24]}",
                    "type": "onthisday",
                    "title": "On this day",
                    "detail": ev,
                    "date": today.strftime("%Y-%m-%d"),
                    "sort": today.strftime("%Y-%m-%d") + " 23:59",
                    "badge": "ON THIS DAY",
                })
    except Exception:
        pass

    # 2. College-declared holidays / breaks in range (safe)
    try:
        holidays = db.query(models.Holiday).filter(
            models.Holiday.date >= cutoff_date.strftime("%Y-%m-%d"),
            models.Holiday.date <= today.strftime("%Y-%m-%d"),
        ).order_by(models.Holiday.date.desc()).all()
        for h in holidays:
            items.append({
                "id": f"hol-{h.id}",
                "type": "holiday",
                "title": h.title or "Holiday",
                "detail": f"College holiday ({getattr(h, 'event_type', 'HOLIDAY') or 'HOLIDAY'})",
                "date": h.date,
                "sort": h.date,
                "badge": "CAMPUS",
            })
    except Exception:
        pass

    # Authenticated-only real institutional activity (strictly role- and PII-scoped)
    if current_user:
        role = getattr(current_user, "role", None)
        student_profile = None
        teacher_profile = None
        hod_dept = None

        if role == models.RoleEnum.student:
            student_profile = db.query(models.StudentProfile).filter(
                models.StudentProfile.user_id == current_user.id
            ).first()
        elif role in (models.RoleEnum.teacher, models.RoleEnum.hod):
            teacher_profile = db.query(models.TeacherProfile).filter(
                models.TeacherProfile.user_id == current_user.id
            ).first()
            if role == models.RoleEnum.hod and teacher_profile and teacher_profile.department:
                dept_clean = teacher_profile.department.strip()
                if dept_clean and dept_clean.lower() != "all":
                    hod_dept = dept_clean

        # 3. Attendance finalizations (sessions in range)
        teacher_session_ids: List[int] = []
        try:
            sess_q = db.query(models.AcademicSession).filter(
                models.AcademicSession.start_time >= cutoff_dt
            )
            if role == models.RoleEnum.student:
                if student_profile:
                    sess_q = sess_q.filter(
                        models.AcademicSession.branch == student_profile.branch,
                        models.AcademicSession.semester == student_profile.semester,
                    )
                else:
                    sess_q = None
            elif role == models.RoleEnum.teacher:
                if teacher_profile:
                    sess_q = sess_q.filter(models.AcademicSession.teacher_id == teacher_profile.id)
                else:
                    sess_q = None
            elif role == models.RoleEnum.hod and hod_dept:
                sess_q = sess_q.filter(models.AcademicSession.branch == hod_dept)

            sessions = sess_q.order_by(models.AcademicSession.start_time.desc()).limit(20).all() if sess_q is not None else []
            sess_ids = [s.id for s in sessions]
            if role == models.RoleEnum.teacher:
                teacher_session_ids = sess_ids
            present_map = {}
            if sess_ids:
                rows = db.query(
                    models.AttendanceLog.session_id,
                    func.count(models.AttendanceLog.id),
                ).filter(
                    models.AttendanceLog.session_id.in_(sess_ids),
                    models.AttendanceLog.is_present == True,
                ).group_by(models.AttendanceLog.session_id).all()
                present_map = {sid: c for sid, c in rows}
            for s in sessions:
                conductor = s.conducted_by_name or (s.teacher.full_name if s.teacher else "Faculty")
                subj = s.subject.name if s.subject else (s.custom_subject_name or "Class")
                present = present_map.get(s.id, 0)
                dt = to_ist(s.start_time) if s.start_time else now_ist()
                items.append({
                    "id": f"sess-{s.id}",
                    "type": "attendance",
                    "title": "Attendance Submitted",
                    "detail": f"{conductor} • {subj} • {present} present",
                    "date": dt.strftime("%Y-%m-%d"),
                    "sort": dt.strftime("%Y-%m-%d %H:%M"),
                    "badge": f"{present} PRESENT",
                })
        except Exception:
            pass

        # 4. Grievances in range (scoped to self for students, taught sessions for teachers, dept for HOD)
        try:
            grv_q = db.query(models.Grievance).filter(
                models.Grievance.created_at >= cutoff_dt
            )
            if role == models.RoleEnum.student:
                if student_profile:
                    grv_q = grv_q.filter(models.Grievance.student_id == student_profile.id)
                else:
                    grv_q = None
            elif role == models.RoleEnum.teacher:
                if teacher_session_ids:
                    grv_q = grv_q.filter(models.Grievance.session_id.in_(teacher_session_ids))
                else:
                    grv_q = None
            elif role == models.RoleEnum.hod and hod_dept:
                grv_q = grv_q.join(models.StudentProfile, models.Grievance.student_id == models.StudentProfile.id).filter(
                    models.StudentProfile.branch == hod_dept
                )

            grvs = grv_q.order_by(models.Grievance.created_at.desc()).limit(20).all() if grv_q is not None else []
            for g in grvs:
                resolved = "Granted" in (g.status or "") or "Approved" in (g.status or "")
                dt = to_ist(g.created_at) if g.created_at else now_ist()
                items.append({
                    "id": f"grv-{g.id}",
                    "type": "grievance",
                    "title": "Grievance Decision" if resolved else "Grievance Filed",
                    "detail": f"{g.ticket_id or 'GRV'} • {g.subject_name or 'Attendance'}",
                    "date": dt.strftime("%Y-%m-%d"),
                    "sort": dt.strftime("%Y-%m-%d %H:%M"),
                    "badge": "GRIEVANCE",
                })
        except Exception:
            pass

        # 5. Parent alerts dispatched in range (Admin/HOD oversight + self-only for students; never cross-student PII)
        try:
            alert_q = db.query(models.ParentNotificationLog).filter(
                models.ParentNotificationLog.timestamp >= cutoff_dt
            )
            if role == models.RoleEnum.student:
                if student_profile:
                    alert_q = alert_q.filter(models.ParentNotificationLog.student_id == student_profile.id)
                else:
                    alert_q = None
            elif role == models.RoleEnum.teacher:
                alert_q = None
            elif role == models.RoleEnum.hod and hod_dept:
                alert_q = alert_q.join(models.StudentProfile, models.ParentNotificationLog.student_id == models.StudentProfile.id).filter(
                    models.StudentProfile.branch == hod_dept
                )

            alerts = alert_q.order_by(models.ParentNotificationLog.timestamp.desc()).limit(20).all() if alert_q is not None else []
            for a in alerts:
                dt = to_ist(a.timestamp) if a.timestamp else now_ist()
                items.append({
                    "id": f"parent-{a.id}",
                    "type": "parent_alert",
                    "title": "Parent Alert Sent" if (a.status or "").lower().startswith("deliver") else "Parent Alert",
                    "detail": f"{a.student_name or a.student_roll or 'Student'} • {a.trigger_reason or ''}",
                    "date": dt.strftime("%Y-%m-%d"),
                    "sort": dt.strftime("%Y-%m-%d %H:%M"),
                    "badge": "PARENT",
                })
        except Exception:
            pass

    # De-dupe by id and sort newest first
    seen = set()
    unique = []
    for it in items:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        unique.append(it)
    unique.sort(key=lambda x: x["sort"], reverse=True)
    return unique
