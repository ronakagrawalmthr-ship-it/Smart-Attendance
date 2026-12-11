from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

try:
    from .. import models
    from ..time_utils import now_ist_naive
except (ImportError, ValueError):
    import models
    from time_utils import now_ist_naive


RETENTION_DAYS = 7


def _dt_iso(val: Optional[datetime]) -> Optional[str]:
    return val.isoformat() if val is not None else None


def _iso_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val)
    except Exception:
        return now_ist_naive()


def purge_expired_vault(db: Session) -> int:
    """Delete soft-deleted records whose 7-day retention window has elapsed."""
    now = now_ist_naive()
    removed = db.query(models.SoftDeletedRecord).filter(
        models.SoftDeletedRecord.expires_at < now
    ).delete(synchronize_session=False)
    return int(removed or 0)


def _actor_label(current_user: Optional[models.User]) -> str:
    if not current_user:
        return "System"
    tp = getattr(current_user, "teacher_profile", None)
    if tp and tp.full_name:
        return tp.full_name
    sp = getattr(current_user, "student_profile", None)
    if sp and sp.full_name:
        return sp.full_name
    return current_user.email


def _encrypt_vault_json(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, default=str)
    try:
        try:
            from ..security import _get_cipher
        except (ImportError, ValueError):
            from security import _get_cipher
        cipher = _get_cipher()
        if cipher is not None:
            return "enc:" + cipher.encrypt(raw.encode("utf-8")).decode("utf-8")
    except Exception:
        pass
    raise HTTPException(status_code=500, detail="Recovery vault encryption cipher unavailable; refusing to store a plaintext snapshot.")


def _decrypt_vault_json(raw_val: Optional[str]) -> Dict[str, Any]:
    text = (raw_val or "").strip()
    if not text:
        return {}
    if text.startswith("enc:"):
        try:
            try:
                from ..security import _get_cipher
            except (ImportError, ValueError):
                from security import _get_cipher
            cipher = _get_cipher()
            if cipher is None:
                raise HTTPException(status_code=500, detail="Recovery decryption cipher unavailable.")
            decrypted = cipher.decrypt(text[4:].encode("utf-8")).decode("utf-8")
            return json.loads(decrypted)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Failed to decrypt recovery payload.") from exc
    return json.loads(text)


def archive_to_vault(
    db: Session,
    *,
    entity_type: str,
    entity_id: Any,
    title: str,
    subtitle: Optional[str],
    department: Optional[str],
    payload: Dict[str, Any],
    current_user: Optional[models.User] = None,
) -> models.SoftDeletedRecord:
    """Save a complete 7-day recoverable snapshot into soft_deleted_records."""
    purge_expired_vault(db)
    now = now_ist_naive()
    rec = models.SoftDeletedRecord(
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        title=(title or entity_type)[:200],
        subtitle=(subtitle or "")[:240] or None,
        department=department,
        payload_json=_encrypt_vault_json(payload),
        deleted_by_user_id=current_user.id if current_user else None,
        deleted_by_name=_actor_label(current_user),
        deleted_at=now,
        expires_at=now + timedelta(days=RETENTION_DAYS),
    )
    db.add(rec)
    db.flush()
    return rec


def snapshot_user(user: Optional[models.User]) -> Optional[Dict[str, Any]]:
    if not user:
        return None
    return {
        "email": user.email,
        "hashed_password": user.hashed_password,
        "role": user.role.value if hasattr(user.role, "value") else str(user.role),
        "is_active": bool(user.is_active),
        "is_verified": bool(user.is_verified),
    }


def snapshot_sessions_bundle(db: Session, session_ids: List[int]) -> Dict[str, Any]:
    """Capture AcademicSessions, their AttendanceLogs, and linked Grievance ticket IDs."""
    if not session_ids:
        return {"sessions": [], "attendance_logs": [], "grievance_session_links": []}
    sessions = db.query(models.AcademicSession).filter(
        models.AcademicSession.id.in_(session_ids)
    ).all()
    logs = db.query(models.AttendanceLog).filter(
        models.AttendanceLog.session_id.in_(session_ids)
    ).all()
    grievances = db.query(models.Grievance).filter(
        models.Grievance.session_id.in_(session_ids)
    ).all()
    return {
        "sessions": [
            {
                "old_id": s.id,
                "teacher_id": s.teacher_id,
                "subject_id": s.subject_id,
                "session_type": s.session_type.value if hasattr(s.session_type, "value") else str(s.session_type or "lecture"),
                "start_time": _dt_iso(s.start_time),
                "end_time": _dt_iso(s.end_time),
                "duration_minutes": s.duration_minutes,
                "credit_weight": s.credit_weight,
                "branch": s.branch,
                "semester": s.semester,
                "section": s.section,
                "conducted_by_name": s.conducted_by_name,
                "custom_subject_name": s.custom_subject_name,
                "notes": s.notes,
                "sub_batch": s.sub_batch,
            }
            for s in sessions
        ],
        "attendance_logs": [
            {
                "old_session_id": l.session_id,
                "student_id": l.student_id,
                "timestamp": _dt_iso(l.timestamp),
                "is_present": bool(l.is_present),
                "status_tag": l.status_tag,
                "remarks": l.remarks,
                "confidence_score": l.confidence_score,
            }
            for l in logs
        ],
        "grievance_session_links": [
            {"grievance_id": g.id, "old_session_id": g.session_id}
            for g in grievances
        ],
    }


def _restore_user(db: Session, user_data: Optional[Dict[str, Any]]) -> Optional[models.User]:
    if not user_data or not user_data.get("email"):
        return None
    clean_email = user_data["email"].strip().lower()
    dup = db.query(models.User).filter(func.lower(func.trim(models.User.email)) == clean_email).first()
    if dup:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot restore: email '{clean_email}' is already registered to another active account.",
        )
    role_str = user_data.get("role", "student")
    try:
        role_enum = models.RoleEnum(role_str)
    except Exception:
        role_enum = models.RoleEnum.student
    user = models.User(
        email=clean_email,
        hashed_password=user_data["hashed_password"],
        role=role_enum,
        is_active=bool(user_data.get("is_active", True)),
        is_verified=bool(user_data.get("is_verified", True)),
    )
    db.add(user)
    db.flush()
    return user


def _restore_sessions_bundle(
    db: Session,
    bundle: Dict[str, Any],
    *,
    override_teacher_id: Optional[int] = None,
    override_subject_id: Optional[int] = None,
) -> None:
    session_id_map: Dict[int, int] = {}
    for s in bundle.get("sessions", []):
        tid = override_teacher_id if override_teacher_id is not None else s.get("teacher_id")
        if tid is not None and not db.query(models.TeacherProfile.id).filter(models.TeacherProfile.id == tid).first():
            tid = None
        sid = override_subject_id if override_subject_id is not None else s.get("subject_id")
        if sid is not None and not db.query(models.Subject.id).filter(models.Subject.id == sid).first():
            sid = None
        try:
            stype = models.SessionType(s.get("session_type", "lecture"))
        except Exception:
            stype = models.SessionType.lecture
        new_sess = models.AcademicSession(
            teacher_id=tid,
            subject_id=sid,
            session_type=stype,
            start_time=_iso_dt(s.get("start_time")) or now_ist_naive(),
            end_time=_iso_dt(s.get("end_time")),
            duration_minutes=s.get("duration_minutes", 60),
            credit_weight=s.get("credit_weight", 1),
            branch=s.get("branch"),
            semester=s.get("semester"),
            section=s.get("section"),
            conducted_by_name=s.get("conducted_by_name"),
            custom_subject_name=s.get("custom_subject_name"),
            notes=s.get("notes"),
            sub_batch=s.get("sub_batch") or "All",
        )
        db.add(new_sess)
        db.flush()
        session_id_map[int(s["old_id"])] = new_sess.id

    for l in bundle.get("attendance_logs", []):
        new_sess_id = session_id_map.get(int(l["old_session_id"]))
        st_id = l.get("student_id")
        if not new_sess_id or not st_id:
            continue
        if not db.query(models.StudentProfile.id).filter(models.StudentProfile.id == st_id).first():
            continue
        db.add(models.AttendanceLog(
            session_id=new_sess_id,
            student_id=st_id,
            timestamp=_iso_dt(l.get("timestamp")) or now_ist_naive(),
            is_present=bool(l.get("is_present", True)),
            status_tag=l.get("status_tag") or "PRESENT",
            remarks=l.get("remarks"),
            confidence_score=l.get("confidence_score"),
        ))

    for link in bundle.get("grievance_session_links", []):
        new_sess_id = session_id_map.get(int(link["old_session_id"]))
        if new_sess_id:
            db.query(models.Grievance).filter(
                models.Grievance.id == link["grievance_id"]
            ).update({models.Grievance.session_id: new_sess_id}, synchronize_session=False)


def restore_vault_record(db: Session, record: models.SoftDeletedRecord) -> Dict[str, Any]:
    """Restore an archived item back into its original live table."""
    rec_q = db.query(models.SoftDeletedRecord).filter(models.SoftDeletedRecord.id == record.id)
    try:
        if db.bind and getattr(db.bind.dialect, "name", "") != "sqlite":
            rec_q = rec_q.with_for_update()
    except Exception:
        pass
    locked = rec_q.first()
    if not locked:
        raise HTTPException(status_code=404, detail="Recovery item not found or already restored.")
    record = locked

    if record.expires_at < now_ist_naive():
        db.delete(record)
        db.commit()
        raise HTTPException(status_code=410, detail="7-day recovery window expired; item has been purged.")

    payload: Dict[str, Any] = _decrypt_vault_json(record.payload_json)

    # Claim the record before rebuilding entities: the delete rides this
    # transaction, so any later failure rolls the claim back with everything
    # else, while a concurrent restore can no longer find the row to touch.
    db.delete(record)
    db.flush()
    etype = record.entity_type
    restored_id: Any = None

    if etype == "timetable_slot":
        dup_slot = db.query(models.TimetableSlot).filter(
            models.TimetableSlot.branch == payload["branch"],
            models.TimetableSlot.semester == int(payload["semester"]),
            func.upper(models.TimetableSlot.section) == (payload["section"] or "A").strip().upper(),
            models.TimetableSlot.day_of_week == payload["day_of_week"],
            models.TimetableSlot.start_time == payload["start_time"],
            func.coalesce(models.TimetableSlot.sub_batch, "All") == (payload.get("sub_batch") or "All"),
        ).first()
        if dup_slot:
            raise HTTPException(status_code=409, detail="An identical timetable slot already exists at that time.")
        subj_id = payload.get("subject_id")
        if subj_id and not db.query(models.Subject.id).filter(models.Subject.id == subj_id).first():
            subj_id = None
        teach_id = payload.get("teacher_id")
        if teach_id and not db.query(models.TeacherProfile.id).filter(models.TeacherProfile.id == teach_id).first():
            teach_id = None
        slot = models.TimetableSlot(
            branch=payload["branch"],
            semester=int(payload["semester"]),
            section=payload["section"],
            day_of_week=payload["day_of_week"],
            slot_index=int(payload.get("slot_index") or 1),
            start_time=payload["start_time"],
            end_time=payload["end_time"],
            duration_minutes=int(payload.get("duration_minutes") or 60),
            credit_weight=int(payload.get("credit_weight") or 1),
            subject_id=subj_id,
            custom_subject_name=payload.get("custom_subject_name"),
            teacher_id=teach_id,
            custom_teacher_name=payload.get("custom_teacher_name"),
            room_number=payload.get("room_number") or "LH-101",
            session_type=payload.get("session_type") or "lecture",
            sub_batch=payload.get("sub_batch") or "All",
            created_at=_iso_dt(payload.get("created_at")) or now_ist_naive(),
        )
        db.add(slot)
        db.flush()
        restored_id = slot.id

    elif etype == "holiday":
        h_dept = payload.get("department") or "all"
        dup_hol = db.query(models.Holiday).filter(
            models.Holiday.date == payload["date"],
            func.lower(func.coalesce(models.Holiday.department, "all")) == h_dept.strip().lower(),
            func.lower(models.Holiday.title) == (payload.get("title") or "").strip().lower(),
        ).first()
        if dup_hol:
            raise HTTPException(status_code=409, detail=f"Holiday '{payload.get('title')}' on {payload['date']} already exists.")
        hol = models.Holiday(
            title=payload["title"],
            date=payload["date"],
            end_date=payload.get("end_date"),
            event_type=payload.get("event_type") or "HOLIDAY",
            department=h_dept,
            description=payload.get("description"),
            created_by=payload.get("created_by"),
            created_at=_iso_dt(payload.get("created_at")) or now_ist_naive(),
        )
        db.add(hol)
        db.flush()
        restored_id = hol.id

    elif etype == "department":
        dup = db.query(models.Department).filter(
            (func.upper(models.Department.code) == (payload.get("code") or "").upper())
            | (func.lower(models.Department.name) == (payload.get("name") or "").lower())
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail=f"Department '{payload.get('name')}' already exists.")
        dept = models.Department(
            code=payload["code"],
            name=payload["name"],
            degree_type=payload.get("degree_type") or "UG",
            duration_years=int(payload.get("duration_years") or 4),
            total_semesters=int(payload.get("total_semesters") or 8),
            sections=payload.get("sections") or "A, B, C",
            hod_name=payload.get("hod_name"),
            hod_email=payload.get("hod_email"),
            hod_phone=payload.get("hod_phone"),
            color=payload.get("color") or "from-emerald-500 to-teal-600",
            rank=payload.get("rank") or "Academic Faculty",
            description=payload.get("description"),
            created_at=_iso_dt(payload.get("created_at")) or now_ist_naive(),
        )
        db.add(dept)
        db.flush()
        restored_id = dept.id

    elif etype == "subject":
        dup = db.query(models.Subject).filter(func.upper(models.Subject.code) == (payload.get("code") or "").upper()).first()
        if dup:
            raise HTTPException(status_code=409, detail=f"Subject code '{payload.get('code')}' already exists.")
        sub = models.Subject(
            code=payload["code"],
            name=payload["name"],
            branch=payload["branch"],
            semester=int(payload.get("semester") or 1),
        )
        db.add(sub)
        db.flush()
        restored_id = sub.id
        slot_ids = payload.get("timetable_slot_ids") or []
        if slot_ids:
            db.query(models.TimetableSlot).filter(
                models.TimetableSlot.id.in_(slot_ids)
            ).update({models.TimetableSlot.subject_id: sub.id}, synchronize_session=False)
        for p in payload.get("proxies", []):
            orig_id, prox_id = p.get("original_teacher_id"), p.get("proxy_teacher_id")
            if (
                db.query(models.TeacherProfile.id).filter(models.TeacherProfile.id == orig_id).first()
                and db.query(models.TeacherProfile.id).filter(models.TeacherProfile.id == prox_id).first()
            ):
                db.add(models.ProxyAssignment(
                    original_teacher_id=orig_id,
                    proxy_teacher_id=prox_id,
                    subject_id=sub.id,
                    date=p.get("date"),
                    reason=p.get("reason"),
                    status=p.get("status") or "Active",
                    assigned_by=p.get("assigned_by") or "HOD",
                ))
        if payload.get("sessions_bundle"):
            _restore_sessions_bundle(db, payload["sessions_bundle"], override_subject_id=sub.id)

    elif etype == "student":
        p_stu = payload.get("student") or {}
        dup_roll = db.query(models.StudentProfile).filter(
            func.upper(func.trim(models.StudentProfile.roll_number)) == (p_stu.get("roll_number") or "").strip().upper()
        ).first()
        if dup_roll:
            raise HTTPException(status_code=409, detail=f"Roll number '{p_stu.get('roll_number')}' already exists.")
        restored_user = _restore_user(db, payload.get("user"))
        sp = models.StudentProfile(
            user_id=restored_user.id if restored_user else None,
            full_name=p_stu["full_name"],
            roll_number=p_stu["roll_number"],
            branch=p_stu["branch"],
            semester=int(p_stu.get("semester") or 1),
            section=p_stu.get("section") or "A",
            face_encoding=p_stu.get("face_encoding"),
            biometric_consent=bool(p_stu.get("biometric_consent", False)),
            consent_timestamp=_iso_dt(p_stu.get("consent_timestamp")),
            phone=p_stu.get("phone"),
            emergency_contact=p_stu.get("emergency_contact"),
            parent_email=p_stu.get("parent_email"),
            photo_thumbnail=p_stu.get("photo_thumbnail"),
            sub_batch=p_stu.get("sub_batch") or "A1",
            mentor_name=p_stu.get("mentor_name"),
        )
        db.add(sp)
        db.flush()
        restored_id = sp.id

        for log in payload.get("attendance_logs", []):
            sess_id = log.get("session_id")
            if sess_id and db.query(models.AcademicSession.id).filter(models.AcademicSession.id == sess_id).first():
                db.add(models.AttendanceLog(
                    session_id=sess_id,
                    student_id=sp.id,
                    timestamp=_iso_dt(log.get("timestamp")) or now_ist_naive(),
                    is_present=bool(log.get("is_present", True)),
                    status_tag=log.get("status_tag") or "PRESENT",
                    remarks=log.get("remarks"),
                    confidence_score=log.get("confidence_score"),
                ))
        for g in payload.get("grievances", []):
            if db.query(models.Grievance.id).filter(models.Grievance.ticket_id == g["ticket_id"]).first():
                continue
            sess_id = g.get("session_id")
            if sess_id and not db.query(models.AcademicSession.id).filter(models.AcademicSession.id == sess_id).first():
                sess_id = None
            db.add(models.Grievance(
                ticket_id=g["ticket_id"],
                student_id=sp.id,
                session_id=sess_id,
                subject_name=g.get("subject_name") or "General Attendance",
                reason=g.get("reason") or "",
                status=g.get("status") or "Pending HOD Decision",
                document_url=g.get("document_url"),
                document_name=g.get("document_name"),
                created_at=_iso_dt(g.get("created_at")) or now_ist_naive(),
            ))

    elif etype in ("teacher", "hod"):
        restored_user = _restore_user(db, payload.get("user"))
        restored_id = restored_user.id if restored_user else None
        tp_data = payload.get("teacher_profile")
        new_tp_id = None
        if tp_data:
            tp = models.TeacherProfile(
                user_id=restored_user.id if restored_user else None,
                full_name=tp_data["full_name"],
                department=tp_data.get("department") or "",
                phone_number=tp_data.get("phone_number"),
            )
            db.add(tp)
            db.flush()
            new_tp_id = tp.id
            if etype == "teacher":
                restored_id = tp.id
            slot_ids = payload.get("timetable_slot_ids") or []
            if slot_ids:
                db.query(models.TimetableSlot).filter(
                    models.TimetableSlot.id.in_(slot_ids)
                ).update({models.TimetableSlot.teacher_id: tp.id}, synchronize_session=False)
            if payload.get("sessions_bundle"):
                _restore_sessions_bundle(db, payload["sessions_bundle"], override_teacher_id=tp.id)
            for p in payload.get("proxies", []):
                orig_id = new_tp_id if p.get("was_original") else p.get("original_teacher_id")
                prox_id = new_tp_id if p.get("was_proxy") else p.get("proxy_teacher_id")
                subj_id = p.get("subject_id")
                if (
                    orig_id and prox_id and subj_id
                    and db.query(models.TeacherProfile.id).filter(models.TeacherProfile.id == orig_id).first()
                    and db.query(models.TeacherProfile.id).filter(models.TeacherProfile.id == prox_id).first()
                    and db.query(models.Subject.id).filter(models.Subject.id == subj_id).first()
                ):
                    db.add(models.ProxyAssignment(
                        original_teacher_id=orig_id,
                        proxy_teacher_id=prox_id,
                        subject_id=subj_id,
                        date=p.get("date"),
                        reason=p.get("reason"),
                        status=p.get("status") or "Active",
                        assigned_by=p.get("assigned_by") or "HOD",
                    ))

    elif etype == "grievance_decision":
        ticket_id = payload.get("ticket_id") or record.entity_id
        g = db.query(models.Grievance).filter(models.Grievance.ticket_id == ticket_id).first()
        if not g:
            raise HTTPException(status_code=404, detail=f"Grievance ticket '{ticket_id}' no longer exists.")
        g.status = payload.get("previous_status") or "Pending HOD Decision"
        prev_log = payload.get("previous_attendance_log")
        if prev_log and g.student_id and g.session_id:
            att_log = db.query(models.AttendanceLog).filter(
                models.AttendanceLog.student_id == g.student_id,
                models.AttendanceLog.session_id == g.session_id,
            ).first()
            if prev_log.get("existed"):
                if att_log:
                    att_log.is_present = bool(prev_log.get("is_present", False))
                    att_log.status_tag = prev_log.get("status_tag") or "ABSENT"
                    att_log.remarks = prev_log.get("remarks")
            elif att_log and att_log.status_tag == "GRIEVANCE_GRANTED":
                db.delete(att_log)
        restored_id = g.ticket_id

    else:
        raise HTTPException(status_code=400, detail=f"Unsupported recovery type '{etype}'.")

    db.delete(record)
    db.commit()
    return {
        "success": True,
        "entity_type": etype,
        "restored_id": restored_id,
        "message": f"Restored '{record.title}' back to its original place!",
    }
