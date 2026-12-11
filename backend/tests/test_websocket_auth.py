"""Regression tests for WebSocket roster-stream authorization.

AcademicSession.teacher_id references teacher_profiles.id (not users.id).
The ownership gate must compare profile IDs — comparing against User.id
wrongly rejects the legitimate owner whenever the two ID sequences diverge
and can false-accept a different teacher whose user ID collides.
"""

from datetime import datetime, timedelta, timezone

import pytest
from starlette.websockets import WebSocketDisconnect

import models
import security


def _make_teacher(db, email, name):
    user = models.User(
        email=email,
        hashed_password=security.get_password_hash("TeacherPass123!"),
        role=models.RoleEnum.teacher,
        is_active=True,
    )
    db.add(user)
    db.flush()
    profile = models.TeacherProfile(user_id=user.id, full_name=name, department="Computer Science")
    db.add(profile)
    db.flush()
    return user, profile


def _token(user):
    return security.create_access_token(
        {"sub": user.email, "role": user.role.value, "id": user.id}
    )


@pytest.fixture
def ws_world(db_session):
    # Create a student user first so teacher user/profile IDs diverge.
    student = models.User(
        email="ws_student@college.edu",
        hashed_password=security.get_password_hash("StudentPass123!"),
        role=models.RoleEnum.student,
        is_active=True,
    )
    db_session.add(student)
    db_session.flush()

    owner, owner_profile = _make_teacher(db_session, "ws_owner@college.edu", "Owner Teacher")
    other, _other_profile = _make_teacher(db_session, "ws_other@college.edu", "Other Teacher")

    assert owner.id != owner_profile.id  # divergent domains — the regression condition

    session = models.AcademicSession(
        teacher_id=owner_profile.id,
        session_type=models.SessionType.lecture,
        start_time=datetime.now(timezone.utc).replace(tzinfo=None),
        end_time=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=60),
        branch="Computer Science",
        semester=3,
        section="C",
    )
    db_session.add(session)
    db_session.flush()
    return {"owner": owner, "other": other, "student": student, "session_id": session.id}


def test_ws_owner_teacher_connects_and_gets_roster(client, ws_world):
    with client.websocket_connect(
        f"/ws/session/{ws_world['session_id']}", headers={"authorization": f"Bearer {_token(ws_world['owner'])}"}
    ) as ws:
        msg = ws.receive_json()
        assert msg["type"] == "INIT_ROSTER_STATE"
        assert msg["session_id"] == ws_world["session_id"]


def test_ws_non_owner_teacher_rejected(client, ws_world):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/ws/session/{ws_world['session_id']}", headers={"authorization": f"Bearer {_token(ws_world['other'])}"}
        ) as ws:
            ws.receive_json()


def test_ws_student_rejected(client, ws_world):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/ws/session/{ws_world['session_id']}", headers={"authorization": f"Bearer {_token(ws_world['student'])}"}
        ) as ws:
            ws.receive_json()


def test_ws_evil_origin_rejected_even_with_valid_token(client, ws_world):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/ws/session/{ws_world['session_id']}",
            headers={"authorization": f"Bearer {_token(ws_world['owner'])}", "origin": "https://evil.example.com"},
        ) as ws:
            ws.receive_json()


def test_ws_allowed_localhost_origin_connects(client, ws_world):
    with client.websocket_connect(
        f"/ws/session/{ws_world['session_id']}",
        headers={"authorization": f"Bearer {_token(ws_world['owner'])}", "origin": "http://localhost:3000"},
    ) as ws:
        msg = ws.receive_json()
        assert msg["type"] == "INIT_ROSTER_STATE"


def test_ws_query_string_token_rejected(client, ws_world):
    # Secrets must never travel in URLs (logs/history leak); header auth only.
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/ws/session/{ws_world['session_id']}", params={"token": _token(ws_world["owner"])}
        ) as ws:
            ws.receive_json()
