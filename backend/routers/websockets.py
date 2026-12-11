from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, status
from sqlalchemy.orm import Session, joinedload
from typing import Optional
import json
import os
import re

try:
    from .. import models, database, security
    from ..services.websocket_manager import ws_manager
except (ImportError, ValueError):
    import models, database, security
    from services.websocket_manager import ws_manager

router = APIRouter(
    tags=["Real-Time WebSockets"]
)


async def _open_ws_db(websocket: WebSocket):
    """Acquire a short-lived DB session (honors FastAPI test overrides) and guarantee close before WS loop."""
    overrides = getattr(getattr(websocket, "app", None), "dependency_overrides", None) or {}
    dep = overrides.get(database.get_db)
    if dep is not None:
        gen = dep()
        db = next(gen)
        return db, gen
    db = database.SessionLocal()
    return db, None


def _close_ws_db(db: Session, gen) -> None:
    try:
        if gen is not None:
            gen.close()
        else:
            db.close()
    except Exception:
        pass


def _ws_origin_allowed(websocket: WebSocket) -> bool:
    """Reject browser WebSocket handshakes from origins outside CORS policy.

    CORS middleware does not cover WebSocket upgrades, so without this check
    any website could open a socket with a stolen/leaked token. Native apps
    and non-browser clients send no Origin header and are allowed through
    (they still must pass JWT auth); browsers always send Origin.
    Policy is read from the app's actual CORSMiddleware configuration.
    """
    origin = websocket.headers.get("origin")
    if not origin:
        return True

    allow_origins = None
    allow_origin_regex = None
    try:
        from starlette.middleware.cors import CORSMiddleware

        for mw in getattr(websocket.app, "user_middleware", []) or []:
            if mw.cls is CORSMiddleware:
                allow_origins = (mw.kwargs or {}).get("allow_origins")
                allow_origin_regex = (mw.kwargs or {}).get("allow_origin_regex")
                break
    except Exception:
        pass

    if allow_origins is None:
        env_origins = os.getenv("ALLOWED_ORIGINS", "")
        allow_origins = [o.strip() for o in env_origins.split(",") if o.strip()]

    if "*" in (allow_origins or []):
        return True
    if origin in (allow_origins or []):
        return True
    if allow_origin_regex:
        try:
            if re.match(allow_origin_regex, origin):
                return True
        except Exception:
            pass
    # Same-host dev convenience mirroring main.py's dev origin regex spirit:
    # loopback/private origins are only trusted when explicitly configured
    # via ALLOWED_ORIGINS in non-dev deployments handled above.
    return False


async def _authenticate_websocket(
    websocket: WebSocket,
    query_token: Optional[str],
    db: Session,
):
    """
    Authenticates WebSocket BEFORE accept() via:
    1. Authorization: Bearer <jwt> header
    2. Sec-WebSocket-Protocol: bearer, <jwt> subprotocol (keeps JWT out of URLs in browsers/RN)
    Query-string tokens are deliberately NOT accepted: URLs leak into logs,
    proxies, and browser history (OWASP: never place secrets in URLs).
    Returns (payload, selected_subprotocol) or (None, None).
    """
    auth_token = None
    selected_subprotocol: Optional[str] = None

    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        auth_token = auth_header.split(" ")[1].strip()

    if not auth_token:
        proto_header = websocket.headers.get("sec-websocket-protocol") or ""
        parts = [p.strip() for p in proto_header.split(",") if p.strip()]
        if len(parts) >= 2 and parts[0].lower() == "bearer":
            auth_token = parts[1]
            selected_subprotocol = parts[0]

    if not auth_token:
        return None, None

    payload = security.decode_access_token(auth_token)
    if not payload or not payload.get("sub") or payload.get("type") not in (None, "access"):
        return None, None

    jti = payload.get("jti")
    if jti and db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == jti).first():
        return None, None

    user = db.query(models.User).filter(models.User.email == payload["sub"]).first()
    if user is not None and not user.is_active:
        return None, None

    return payload, selected_subprotocol


@router.websocket("/ws/session/{session_id}")
async def websocket_session_roster_endpoint(
    session_id: int,
    websocket: WebSocket,
    token: Optional[str] = Query(None),
):
    """
    Real-Time WebSocket stream for classroom attendance sessions (staff-only).
    Uses a short-lived DB session for auth + initial snapshot so the connection pool is never held open.
    """
    if not _ws_origin_allowed(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    db, db_gen = await _open_ws_db(websocket)
    init_payload = None
    subprotocol = None
    try:
        payload, subprotocol = await _authenticate_websocket(websocket, token, db)
        if not payload:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        role_val = str(payload.get("role") or "").lower()
        if role_val not in ("teacher", "hod", "admin"):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        session = db.query(models.AcademicSession).filter(models.AcademicSession.id == session_id).first()
        if not session:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        if role_val == "teacher" and getattr(session, "teacher_id", None) is not None:
            _owner = db.query(models.User).filter(models.User.email == str(payload.get("sub") or "")).first()
            _owner_profile_id = None
            if _owner is not None:
                _owner_prof = db.query(models.TeacherProfile).filter(models.TeacherProfile.user_id == _owner.id).first()
                _owner_profile_id = _owner_prof.id if _owner_prof else None
            if _owner_profile_id is None or session.teacher_id != _owner_profile_id:
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return

        logs = db.query(models.AttendanceLog).options(
            joinedload(models.AttendanceLog.student)
        ).filter(
            models.AttendanceLog.session_id == session_id,
            models.AttendanceLog.is_present == True  # noqa: E712
        ).all()

        checked_in = []
        for log in logs:
            student = log.student
            if student:
                checked_in.append({
                    "student_id": student.id,
                    "roll_number": student.roll_number,
                    "name": student.full_name,
                    "status_tag": log.status_tag or "PRESENT",
                    "confidence": log.confidence_score,
                    "timestamp": log.timestamp.isoformat() if log.timestamp else None
                })

        total_students_q = db.query(models.StudentProfile).filter(
            models.StudentProfile.branch == session.branch
        )
        if session.semester:
            total_students_q = total_students_q.filter(models.StudentProfile.semester == session.semester)
        if session.section:
            total_students_q = total_students_q.filter(
                (models.StudentProfile.section == session.section) | (models.StudentProfile.section == None)  # noqa: E711
            )
        if session.sub_batch and session.sub_batch.strip() and session.sub_batch.lower() != "all":
            total_students_q = total_students_q.filter(models.StudentProfile.sub_batch.ilike(session.sub_batch.strip()))
        total_students = total_students_q.count()

        init_payload = {
            "type": "INIT_ROSTER_STATE",
            "session_id": session_id,
            "data": {
                "session_id": session.id,
                "branch": session.branch,
                "semester": session.semester,
                "section": session.section,
                "conductor": session.conducted_by_name or "Faculty In-Charge",
                "subject": session.custom_subject_name or (session.subject.name if session.subject else "Lecture Session"),
                "present_count": len(checked_in),
                "total_expected": total_students,
                "students": checked_in
            }
        }
    finally:
        _close_ws_db(db, db_gen)

    await ws_manager.connect_session(session_id, websocket, subprotocol=subprotocol)

    if init_payload is not None:
        try:
            await websocket.send_text(json.dumps(init_payload))
        except Exception:
            pass

    # Keep connection open and respond to heartbeats
    try:
        while True:
            raw_msg = await websocket.receive_text()
            if not raw_msg:
                break
            try:
                msg_data = json.loads(raw_msg)
                if msg_data.get("type") == "PING":
                    await websocket.send_text(json.dumps({"type": "PONG"}))
                elif msg_data.get("type") == "DISCONNECT":
                    break
            except Exception:
                pass
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        ws_manager.disconnect_session(session_id, websocket)


@router.get("/live/version")
def get_live_sync_version():
    """Lightweight monotonic version counter for instant live-sync reconciliation."""
    return {
        "version": ws_manager.global_version,
        "domains": ws_manager.last_changed_domains,
        "ts": ws_manager.last_changed_ts,
    }


@router.websocket("/ws/live")
async def websocket_global_live_sync(
    websocket: WebSocket,
    token: Optional[str] = Query(None),
):
    """
    Global authenticated WebSocket stream for instant cross-portal and mobile live updates.
    Closes DB session immediately after handshake auth so connection pool never exhausts.
    """
    if not _ws_origin_allowed(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    import time

    db, db_gen = await _open_ws_db(websocket)
    try:
        payload, subprotocol = await _authenticate_websocket(websocket, token, db)
        if not payload:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    finally:
        _close_ws_db(db, db_gen)

    await ws_manager.connect_global(websocket, subprotocol=subprotocol)
    try:
        await websocket.send_text(json.dumps({
            "type": "LIVE_CONNECTED",
            "version": ws_manager.global_version,
            "data": {
                "domains": ws_manager.last_changed_domains,
                "ts": time.time(),
            },
        }))
        while True:
            raw_msg = await websocket.receive_text()
            if not raw_msg:
                break
            try:
                msg_data = json.loads(raw_msg)
                if msg_data.get("type") == "PING":
                    await websocket.send_text(json.dumps({
                        "type": "PONG",
                        "version": ws_manager.global_version,
                    }))
                elif msg_data.get("type") == "DISCONNECT":
                    break
            except Exception:
                pass
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        ws_manager.disconnect_global(websocket)
