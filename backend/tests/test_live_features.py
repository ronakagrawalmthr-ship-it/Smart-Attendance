import pytest
import json
from starlette.websockets import WebSocketDisconnect
from models import (
    User,
    RoleEnum,
    AcademicSession,
    StudentProfile,
    TeacherProfile,
    AttendanceLog,
    Grievance,
    ProxyAssignment,
    Subject,
    TimetableSlot,
    AuditLog,
    DevicePushToken,
    Holiday,
)
from security import get_password_hash, create_access_token

def test_push_token_registration_and_unregister(client, db_session):
    # 1. Create authenticated teacher user
    user = User(
        email="push_user@campus.edu",
        hashed_password=get_password_hash("ValidPass123!"),
        role=RoleEnum.teacher,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()

    token = create_access_token({"sub": user.email, "role": user.role.value, "id": user.id})

    # 2. Register push token
    res = client.post(
        "/notifications/push-token",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "token": "ExponentPushToken[test_token_abc_123]",
            "platform": "expo",
            "device_name": "Faculty iPhone"
        }
    )
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["token"] == "ExponentPushToken[test_token_abc_123]"

    # 3. Verify record was stored in database
    db_token = db_session.query(DevicePushToken).filter(
        DevicePushToken.token == "ExponentPushToken[test_token_abc_123]"
    ).first()
    assert db_token is not None
    assert db_token.user_id == user.id

    # 4. Test self push dispatch endpoint
    test_res = client.post(
        "/notifications/test-push",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": "Test Title", "body": "Test Body"}
    )
    assert test_res.status_code == 200
    assert test_res.json()["success"] is True

    # 5. Unregister push token
    del_res = client.request(
        "DELETE",
        "/notifications/push-token",
        params={"token": "ExponentPushToken[test_token_abc_123]"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert del_res.status_code == 200
    assert del_res.json()["success"] is True

def test_websocket_session_roster_stream(client, db_session):
    # Create test session
    session_rec = AcademicSession(
        branch="Computer Science & Engineering",
        semester=6,
        section="A",
        conducted_by_name="Prof. Live Stream",
        custom_subject_name="Distributed Systems"
    )
    db_session.add(session_rec)
    db_session.commit()

    # 1. Reject unauthenticated WebSocket connection without token
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/ws/session/{session_rec.id}"):
            pass
    assert exc_info.value.code == 1008

    # 2. Connect with valid authentication token
    auth_token = create_access_token({"sub": "ws_prof@campus.edu", "role": "teacher"})
    with client.websocket_connect(f"/ws/session/{session_rec.id}", headers={"Authorization": f"Bearer {auth_token}"}) as websocket:
        # Receive initial roster state
        raw_msg = websocket.receive_text()
        msg = json.loads(raw_msg)
        assert msg["type"] == "INIT_ROSTER_STATE"
        assert msg["session_id"] == session_rec.id
        assert msg["data"]["conductor"] == "Prof. Live Stream"
        assert msg["data"]["subject"] == "Distributed Systems"
        assert "present_count" in msg["data"]

        websocket.send_text(json.dumps({"type": "PING"}))
        pong_raw = websocket.receive_text()
        pong = json.loads(pong_raw)
        assert pong["type"] == "PONG"

        # Graceful disconnect
        websocket.send_text(json.dumps({"type": "DISCONNECT"}))


def test_websocket_global_live_sync_and_version(client, db_session):
    v_res = client.get("/live/version")
    assert v_res.status_code == 200
    initial_version = v_res.json()["version"]
    assert isinstance(initial_version, int)

    # 1. Reject unauthenticated /ws/live connection
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/live"):
            pass
    assert exc_info.value.code == 1008

    # 2. Connect authenticated listener via Sec-WebSocket-Protocol (no JWT in URL) and verify automatic DB commit broadcast
    auth_token = create_access_token({"sub": "live_observer@campus.edu", "role": "hod"})
    with client.websocket_connect("/ws/live", subprotocols=["bearer", auth_token]) as websocket:
        hello = json.loads(websocket.receive_text())
        assert hello["type"] == "LIVE_CONNECTED"
        assert hello["version"] >= initial_version

        websocket.send_text(json.dumps({"type": "PING"}))
        pong = json.loads(websocket.receive_text())
        assert pong["type"] == "PONG"

        # Commit a calendar holiday change and assert automatic live broadcast
        hol = Holiday(date="2026-12-25", title="Live Sync Verification Holiday", event_type="HOLIDAY")
        db_session.add(hol)
        db_session.commit()

        changed = json.loads(websocket.receive_text())
        assert changed["type"] == "DATA_CHANGED"
        assert "calendar" in changed["data"]["domains"]
        assert changed["version"] > initial_version

        websocket.send_text(json.dumps({"type": "DISCONNECT"}))

    v_after = client.get("/live/version").json()["version"]
    assert v_after > initial_version


def test_delete_teacher_with_all_dependencies_and_cache_invalidation(client, db_session):
    admin_user = User(
        email="root_admin_del@campus.edu",
        hashed_password=get_password_hash("AdminPass123!"),
        role=RoleEnum.admin,
        is_active=True,
    )
    t_user = User(
        email="faculty_del@campus.edu",
        hashed_password=get_password_hash("FacPass123!"),
        role=RoleEnum.teacher,
        is_active=True,
    )
    sub_user = User(
        email="faculty_keep@campus.edu",
        hashed_password=get_password_hash("FacPass123!"),
        role=RoleEnum.teacher,
        is_active=True,
    )
    st_user = User(
        email="stu_del@campus.edu",
        hashed_password=get_password_hash("StuPass123!"),
        role=RoleEnum.student,
        is_active=True,
    )
    db_session.add_all([admin_user, t_user, sub_user, st_user])
    db_session.flush()

    tp_del = TeacherProfile(user_id=t_user.id, full_name="Prof. Delete Me", department="CSE")
    tp_keep = TeacherProfile(user_id=sub_user.id, full_name="Prof. Keep Me", department="CSE")
    sp = StudentProfile(user_id=st_user.id, full_name="Stu One", roll_number="DEL-01", branch="CSE", semester=1, section="A")
    db_session.add_all([tp_del, tp_keep, sp])
    db_session.flush()

    subj = Subject(code="CS-DEL-101", name="Data Structures", branch="CSE", semester=1)
    db_session.add(subj)
    db_session.flush()

    sess = AcademicSession(branch="CSE", semester=1, section="A", teacher_id=tp_del.id, subject_id=subj.id, conducted_by_name="Prof. Delete Me")
    db_session.add(sess)
    db_session.flush()

    db_session.add(AttendanceLog(session_id=sess.id, student_id=sp.id, is_present=True))
    db_session.add(Grievance(student_id=sp.id, session_id=sess.id, reason="Test reason", status="Pending HOD Decision"))
    db_session.add(ProxyAssignment(original_teacher_id=tp_del.id, proxy_teacher_id=tp_keep.id, subject_id=subj.id, date="2026-12-01", assigned_by="Admin"))
    db_session.add(TimetableSlot(branch="CSE", semester=1, section="A", day_of_week="Monday", start_time="09:00 AM", end_time="10:00 AM", teacher_id=tp_del.id))
    db_session.add(AuditLog(user_id=t_user.id, action="SESSION_STARTED"))
    db_session.add(DevicePushToken(user_id=t_user.id, token="ExponentPushToken[del_teacher_tok]", platform="expo"))
    db_session.commit()

    admin_token = create_access_token({"sub": admin_user.email, "role": "admin", "id": admin_user.id})

    # Prime KPI cache first
    kpi_before = client.get("/management/college/kpi-stats", headers={"Authorization": f"Bearer {admin_token}"})
    assert kpi_before.status_code == 200
    assert kpi_before.json()["totalFaculty"] == 2

    # Deleting teacher must cleanly cascade/unlink all FK references without 500 error
    del_res = client.delete(
        f"/management/crud/teachers/{tp_del.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert del_res.status_code == 200

    # Updated KPI & settings must immediately reflect without stale cache
    set_res = client.put(
        "/management/admin/settings",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"admin_name": "Updated Admin Name", "global_attendance_threshold": 80.0},
    )
    assert set_res.status_code == 200

    kpi_after = client.get("/management/college/kpi-stats", headers={"Authorization": f"Bearer {admin_token}"})
    assert kpi_after.status_code == 200
    assert kpi_after.json()["totalFaculty"] == 1
    assert kpi_after.json()["global_threshold"] == 80.0


def test_department_sections_and_semesters_propagate_to_meta(client, db_session):
    admin_user = User(
        email="root_admin_meta@campus.edu",
        hashed_password=get_password_hash("AdminPass123!"),
        role=RoleEnum.admin,
        is_active=True,
    )
    db_session.add(admin_user)
    db_session.commit()
    admin_token = create_access_token({"sub": admin_user.email, "role": "admin", "id": admin_user.id})

    create_res = client.post(
        "/management/departments",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "name": "Cyber Security",
            "code": "CYS",
            "degree_type": "UG",
            "duration_years": 3,
            "total_semesters": 6,
            "sections": "A, B",
        },
    )
    assert create_res.status_code == 200
    dept_id = create_res.json()["department"]["id"]

    upd_res = client.put(
        f"/management/departments/{dept_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"sections": "A, B, C, D, E", "total_semesters": 6},
    )
    assert upd_res.status_code == 200

    meta_res = client.get("/attendance/departments-meta")
    assert meta_res.status_code == 200
    meta = meta_res.json()
    assert meta["sections"] == ["A", "B", "C", "D", "E"]
    assert meta["semesters"] == [1, 2, 3, 4, 5, 6]
    assert meta["branch_programs"]["Cyber Security"]["sections"] == ["A", "B", "C", "D", "E"]
    assert meta["branch_programs"]["Cyber Security"]["semesters"] == [1, 2, 3, 4, 5, 6]


def test_student_and_staff_copilot_real_db_queries(client, db_session, monkeypatch):
    from time_utils import now_ist_naive, today_ist_str
    # Make test 100% hermetic — do not hit live external Groq/Gemini APIs during pytest
    monkeypatch.setattr("services.copilot_llm.invoke_chat_llm", lambda *args, **kwargs: None)

    admin_user = User(
        email="copilot_admin@campus.edu",
        hashed_password=get_password_hash("AdminPass123!"),
        role=RoleEnum.admin,
        is_active=True,
    )
    stu_user = User(
        email="cop101@campus.edu",
        hashed_password=get_password_hash("StuPass123!"),
        role=RoleEnum.student,
        is_active=True,
    )
    db_session.add_all([admin_user, stu_user])
    db_session.flush()

    sp = StudentProfile(
        user_id=stu_user.id,
        full_name="Aarav Sharma",
        roll_number="COP101",
        branch="CSE",
        semester=3,
        section="A",
    )
    sub_dbms = Subject(code="COP-DBMS", name="Database Systems", branch="CSE", semester=3)
    sub_algo = Subject(code="COP-ALGO", name="Algorithms", branch="CSE", semester=3)
    db_session.add_all([sp, sub_dbms, sub_algo])
    db_session.flush()

    now_dt = now_ist_naive()
    s1 = AcademicSession(branch="CSE", semester=3, section="A", subject_id=sub_dbms.id, start_time=now_dt, conducted_by_name="Prof. Rao")
    s2 = AcademicSession(branch="CSE", semester=3, section="A", subject_id=sub_algo.id, start_time=now_dt, conducted_by_name="Prof. Mehta")
    db_session.add_all([s1, s2])
    db_session.flush()

    db_session.add(AttendanceLog(session_id=s1.id, student_id=sp.id, is_present=True))
    db_session.add(AttendanceLog(session_id=s2.id, student_id=sp.id, is_present=False))
    db_session.add(Grievance(student_id=sp.id, session_id=s2.id, reason="Biometric camera missed me", status="Pending HOD Decision"))
    db_session.add(Holiday(title="Annual Tech Holiday", date=today_ist_str(), department="all"))
    db_session.commit()

    stu_token = create_access_token({"sub": stu_user.email, "role": "student", "id": stu_user.id})
    admin_token = create_access_token({"sub": admin_user.email, "role": "admin", "id": admin_user.id})

    # 1. Student Holiday query must NOT confuse "today" with timetable schedule
    hol_res = client.post(
        "/timetable/ai-chat",
        headers={"Authorization": f"Bearer {stu_token}"},
        json={"message": "Is college closed today or any holiday this week?"},
    )
    assert hol_res.status_code == 200
    assert "Annual Tech Holiday" in hol_res.json()["reply"]

    # 2. Student subject-wise lowest attendance query
    subj_res = client.post(
        "/timetable/ai-chat",
        headers={"Authorization": f"Bearer {stu_token}"},
        json={"message": "Which subjects have lowest attendance?"},
    )
    assert subj_res.status_code == 200
    assert "Algorithms" in subj_res.json()["reply"]
    assert "Database Systems" in subj_res.json()["reply"]

    # 3. Student target % dynamic math (50% -> 85% needs 3 classes from 1/2 -> 4/5=80%, 5/6=83.3%, 6/7=85.7% -> 5 classes)
    goal_res = client.post(
        "/timetable/ai-chat",
        headers={"Authorization": f"Bearer {stu_token}"},
        json={"message": "How many classes do I need to reach 85% attendance?"},
    )
    assert goal_res.status_code == 200
    reply = goal_res.json()["reply"].replace("\u202f", "")
    assert "85" in reply
    assert "5 consecutive" in reply

    # 4. Staff pending grievances query must catch "Pending HOD Decision"
    g_res = client.post(
        "/timetable/staff-ai-chat",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"message": "Are there any pending grievances to resolve?"},
    )
    assert g_res.status_code == 200
    assert "Aarav Sharma" in g_res.json()["reply"]
    assert "Biometric camera missed me" in g_res.json()["reply"]

    # 5. Staff department comparison query
    dept_res = client.post(
        "/timetable/staff-ai-chat",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"message": "Show department-wise attendance summary and comparison"},
    )
    assert dept_res.status_code == 200
    assert "CSE" in dept_res.json()["reply"]

    # 6. Staff student lookup by roll number + Helpify branding & universal offline helpers
    stu_lookup = client.post(
        "/timetable/staff-ai-chat",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"message": "What is attendance for COP101?"},
    )
    assert stu_lookup.status_code == 200
    assert stu_lookup.json()["assistant_name"] == "Helpify"
    assert "Aarav Sharma" in stu_lookup.json()["reply"]
    assert "50.0%" in stu_lookup.json()["reply"]

    # 7. Universal mode: Math calculation & notice drafting work cleanly
    math_res = client.post(
        "/timetable/staff-ai-chat",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"message": "What is 15% of 800?"},
    )
    assert math_res.status_code == 200
    assert "120" in math_res.json()["reply"]

    greet_res = client.post(
        "/timetable/ai-chat",
        headers={"Authorization": f"Bearer {stu_token}"},
        json={"message": "Who are you?"},
    )
    assert greet_res.status_code == 200
    assert "Helpify" in greet_res.json()["reply"]


def test_copilot_llm_provider_invocation_with_monkeypatch(monkeypatch, client, db_session):
    from services import copilot_llm

    for k in [
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY",
        "OMNIROUTE_URL", "OMNIROUTE_API_KEY", "FREELLM_URL", "FREELLM_API_KEY",
        "OPENROUTER_API_KEY", "OPENAI_API_KEY", "LLM_API_URL",
    ]:
        monkeypatch.delenv(k, raising=False)

    monkeypatch.setattr(copilot_llm, "_is_local_port_reachable", lambda url: False)
    assert copilot_llm.invoke_chat_llm("sys", [], "hello") is None

    # Test failover: Gemini fails -> Groq succeeds
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaFakeGemini12345")
    monkeypatch.setenv("GROQ_API_KEY", "gskFakeGroq12345")
    monkeypatch.setenv("OMNIROUTE_URL", "https://omni.example/v1/chat/completions")
    monkeypatch.setenv("FREELLM_URL", "https://freellm.example/v1/chat/completions")
    monkeypatch.setattr(copilot_llm, "_is_local_port_reachable", lambda url: True)
    monkeypatch.setattr(copilot_llm, "_call_gemini", lambda *a, **kw: None)

    def fake_oai(url, api_key, model, label, *args, **kwargs):
        if "groq.com" in url:
            return None  # simulate Groq rate-limit so failover reaches OmniRoute
        if "omni.example" in url:
            return None  # simulate OmniRoute down so failover reaches FreeLLMAPI
        if "freellm.example" in url:
            return "Hello from Helpify FreeLLMAPI", "FreeLLMAPI (default)"
        return None

    monkeypatch.setattr(copilot_llm, "_call_openai_compatible", fake_oai)
    res = copilot_llm.invoke_chat_llm("sys", [{"role": "user", "content": "hi"}], "Explain recursion")
    assert res == ("Hello from Helpify FreeLLMAPI", "FreeLLMAPI (default)")

    # Verify Admin Settings stores Helpify AI keys in DB & masks secrets in GET response
    admin_user = User(
        email="helpify_admin_cfg@campus.edu",
        hashed_password=get_password_hash("AdminPass123!"),
        role=RoleEnum.admin,
        is_active=True,
    )
    db_session.add(admin_user)
    db_session.commit()
    admin_token = create_access_token({"sub": admin_user.email, "role": "admin", "id": admin_user.id})

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    put_res = client.put(
        "/management/admin/settings",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "helpify_ai": {
                "gemini_api_key": "AIzaStoredSecret9876",
                "groq_api_key": "gskStoredGroq4321",
                "omniroute_url": "http://127.0.0.1:20128/v1/chat/completions",
            }
        },
    )
    assert put_res.status_code == 200

    get_res = client.get("/management/admin/settings", headers={"Authorization": f"Bearer {admin_token}"})
    assert get_res.status_code == 200
    h_cfg = get_res.json()["helpify_ai"]
    assert h_cfg["gemini_configured"] is True
    assert h_cfg["groq_configured"] is True
    assert h_cfg["gemini_preview"].endswith("9876")
    assert "AIzaStoredSecret9876" not in get_res.text

    # Confirm invoke_chat_llm picks up the DB-stored Gemini key when env vars are unset
    captured = {}
    monkeypatch.setattr(
        copilot_llm,
        "_call_gemini",
        lambda api_key, *args, **kwargs: (captured.update({"key": api_key}) or ("DB Key Works", "Google Gemini (gemini-2.5-flash)")),
    )
    db_res = copilot_llm.invoke_chat_llm("sys", [], "hello", db=db_session)
    assert db_res == ("DB Key Works", "Google Gemini (gemini-2.5-flash)")
    assert captured["key"] == "AIzaStoredSecret9876"


def test_copilot_llm_http_headers_and_freellm_chat_payload(monkeypatch):
    from services import copilot_llm

    seen_requests = []

    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    def fake_post(url, json=None, headers=None, timeout=None):
        seen_requests.append({"url": url, "json": json, "headers": headers})
        if "/api/chat" in url and "/v1/" not in url:
            return FakeResp(200, {"response": "Direct FreeLLM Reply"})
        return FakeResp(200, {"choices": [{"message": {"content": "OpenAI Format Reply"}}]})

    monkeypatch.setattr(copilot_llm.httpx, "post", fake_post)

    res_oai = copilot_llm._call_openai_compatible(
        "https://api.groq.com/openai/v1/chat/completions",
        "gsk_test",
        "llama-3.3-70b-versatile",
        "Groq API",
        "system instructions",
        [("user", "hi")],
        "hello",
        0.4,
        200,
        5.0,
    )
    assert res_oai == ("OpenAI Format Reply", "Groq API (llama-3.3-70b-versatile)")
    assert seen_requests[0]["headers"]["User-Agent"] == "Helpify-AI/1.0"
    assert "messages" in seen_requests[0]["json"]

    res_freellm = copilot_llm._call_openai_compatible(
        "https://apifreellm.com/api/chat",
        "free_key",
        "default",
        "FreeLLMAPI",
        "system instructions",
        [],
        "explain binary search",
        0.4,
        200,
        5.0,
    )
    assert res_freellm == ("Direct FreeLLM Reply", "FreeLLMAPI")
    assert seen_requests[1]["headers"]["User-Agent"] == "Helpify-AI/1.0"
    assert "message" in seen_requests[1]["json"]

    # Verify invoke_chat_llm injects live IST clock into system_prompt
    captured_sys = {}
    monkeypatch.setenv("GROQ_API_KEY", "gsk_clock_test")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(
        copilot_llm,
        "_call_openai_compatible",
        lambda url, api_key, model, label, sys_prompt, *a, **kw: (captured_sys.update({"sys": sys_prompt}) or ("ok", label)),
    )
    copilot_llm.invoke_chat_llm("Base prompt", [], "time kitna ho rha hai")
    assert "[REAL-TIME CLOCK:" in captured_sys["sys"]
    assert "IST" in captured_sys["sys"]
    assert "Devanagari" in captured_sys["sys"]
    assert "LaTeX" in captured_sys["sys"]


def test_helpify_latex_sanitizer_branding_and_user_identity(monkeypatch, client, db_session):
    from services import copilot_llm

    raw_latex = r"Quadratic: \(x = \dfrac{-b \pm \sqrt{b^{2}-4ac}}{2a}\)<br>Derivative: \(\lim_{\Delta x \to 0} \dfrac{f(x+\Delta x)-f(x)}{\Delta x}\)"
    cleaned = copilot_llm._sanitize_chat_markdown(raw_latex)
    assert r"\(" not in cleaned
    assert r"\dfrac" not in cleaned
    assert "<br>" not in cleaned
    assert "±" in cleaned
    assert "√(b²-4ac)" in cleaned
    assert r"\lim" not in cleaned
    assert r"\to" not in cleaned
    assert "lim" in cleaned and "→" in cleaned

    hod_user = User(
        email="durga.pooja@campus.edu",
        hashed_password=get_password_hash("HodPass123!"),
        role=RoleEnum.hod,
        is_active=True,
    )
    db_session.add(hod_user)
    db_session.commit()
    db_session.refresh(hod_user)
    db_session.add(
        TeacherProfile(
            user_id=hod_user.id,
            full_name="Dr. Durga Pooja",
            department="CSE",
            phone_number="9876543210",
        )
    )
    db_session.commit()
    hod_token = create_access_token({"sub": hod_user.email, "role": "hod", "id": hod_user.id})

    # Verify offline user identity ("main kon hu") exposes full logged-in account details & Helpify branding
    from routers import timetable as timetable_router
    monkeypatch.setattr(timetable_router, "invoke_chat_llm", lambda *a, **kw: None)
    offline_res = client.post(
        "/timetable/staff-ai-chat",
        headers={"Authorization": f"Bearer {hod_token}"},
        json={"message": "main kon hu"},
    )
    assert offline_res.status_code == 200
    body = offline_res.json()
    assert "Dr. Durga Pooja" in body["reply"]
    assert "durga.pooja@campus.edu" in body["reply"]
    assert "CSE" in body["reply"]
    assert body["source"] == "Helpify • Live Campus DB"

    # Verify live LLM mode returns public source="Helpify AI" (never raw Groq model string) and grounded account prompt
    seen_prompt = {}
    monkeypatch.setattr(
        timetable_router,
        "invoke_chat_llm",
        lambda system_prompt, *a, **kw: (
            seen_prompt.update({"sp": system_prompt})
            or ("Aap Dr. Durga Pooja hain, CSE department ki HOD.", "Groq AI (openai/gpt-oss-20b)")
        ),
    )
    llm_res = client.post(
        "/timetable/staff-ai-chat",
        headers={"Authorization": f"Bearer {hod_token}"},
        json={"message": "main kon hu"},
    )
    assert llm_res.status_code == 200
    llm_body = llm_res.json()
    assert llm_body["source"] == "Helpify AI"
    assert "Groq AI" not in llm_body["source"]
    assert "Dr. Durga Pooja" in seen_prompt["sp"]
    assert "durga.pooja@campus.edu" in seen_prompt["sp"]


def test_strict_department_isolation_zero_clash(monkeypatch, client, db_session):
    from models import (
        User,
        RoleEnum,
        Department,
        StudentProfile,
        TeacherProfile,
        Subject,
        AcademicSession,
        AttendanceLog,
        Grievance,
        TimetableSlot,
    )
    from security import get_password_hash, create_access_token
    from routers import timetable as timetable_router

    # Create three departments whose names are substrings of each other ("CS" inside "CSE" and "Electronics")
    d_cs = Department(name="CS", code="CS", hod_name="Prof. CS Head", hod_email="cs.hod@campus.edu")
    d_cse = Department(name="CSE", code="CSE", hod_name="Prof. CSE Head", hod_email="cse.hod@campus.edu")
    d_ece = Department(name="Electronics", code="ECE", hod_name="Prof. ECE Head", hod_email="ece.hod@campus.edu")
    db_session.add_all([d_cs, d_cse, d_ece])
    db_session.commit()

    admin_u = User(email="iso_admin@campus.edu", hashed_password=get_password_hash("Admin@123"), role=RoleEnum.admin, is_active=True)
    cs_hod_u = User(email="cs.hod@campus.edu", hashed_password=get_password_hash("Hod@123"), role=RoleEnum.hod, is_active=True)
    ece_hod_u = User(email="ece.hod@campus.edu", hashed_password=get_password_hash("Hod@123"), role=RoleEnum.hod, is_active=True)
    db_session.add_all([admin_u, cs_hod_u, ece_hod_u])
    db_session.commit()
    db_session.refresh(admin_u)
    db_session.refresh(cs_hod_u)
    db_session.refresh(ece_hod_u)

    cs_hod_tp = TeacherProfile(user_id=cs_hod_u.id, full_name="Prof. CS Head", department="CS")
    ece_hod_tp = TeacherProfile(user_id=ece_hod_u.id, full_name="Prof. ECE Head", department="Electronics")
    db_session.add_all([cs_hod_tp, ece_hod_tp])

    st_cs = StudentProfile(full_name="CS Student Only", roll_number="ISO-CS-1", branch="CS", semester=1, section="A")
    st_cse = StudentProfile(full_name="CSE Student Isolated", roll_number="ISO-CSE-1", branch="CSE", semester=1, section="A")
    st_ece = StudentProfile(full_name="ECE Student Isolated", roll_number="ISO-ECE-1", branch="Electronics", semester=1, section="A")
    db_session.add_all([st_cs, st_cse, st_ece])

    sub_cse = Subject(code="ISO-CSE101", name="Compiler Design", branch="CSE", semester=1)
    sub_ece = Subject(code="ISO-ECE101", name="VLSI Systems", branch="Electronics", semester=1)
    db_session.add_all([sub_cse, sub_ece])
    db_session.commit()
    db_session.refresh(st_ece)
    db_session.refresh(sub_ece)

    g_ece = Grievance(ticket_id="GRV-ECE-99", student_id=st_ece.id, subject_name="VLSI Systems", reason="Lab OD", status="Pending HOD Decision")
    slot_ece = TimetableSlot(branch="Electronics", semester=1, section="A", day_of_week="Monday", start_time="10:00 AM", end_time="11:00 AM", custom_subject_name="VLSI Lab")
    sess_ece = AcademicSession(branch="Electronics", semester=1, section="A", subject_id=sub_ece.id, teacher_id=ece_hod_tp.id)
    db_session.add_all([g_ece, slot_ece, sess_ece])
    db_session.commit()
    db_session.refresh(sess_ece)
    db_session.add(AttendanceLog(session_id=sess_ece.id, student_id=st_ece.id, is_present=False))
    db_session.commit()

    admin_hdr = {"Authorization": f"Bearer {create_access_token({'sub': admin_u.email, 'role': 'admin', 'id': admin_u.id})}"}
    cs_hod_hdr = {"Authorization": f"Bearer {create_access_token({'sub': cs_hod_u.email, 'role': 'hod', 'id': cs_hod_u.id})}"}

    # 1. Admin /departments counts must keep CS, CSE, and Electronics strictly separated (1 student each, 0 bleed)
    depts_res = client.get("/management/departments", headers=admin_hdr)
    assert depts_res.status_code == 200
    dept_map = {d["name"]: d for d in depts_res.json()["departments"]}
    assert dept_map["CS"]["students"] == 1
    assert dept_map["CSE"]["students"] == 1
    assert dept_map["Electronics"]["students"] == 1
    assert dept_map["CS"]["labs"] == 0
    assert dept_map["CSE"]["labs"] == 1
    assert dept_map["Electronics"]["labs"] == 1

    # 2. Querying branch=CS in students CRUD returns ONLY CS student (never CSE or Electronics)
    cs_list = client.get("/management/crud/students?branch=CS", headers=admin_hdr)
    assert cs_list.status_code == 200
    cs_rolls = [s["roll_number"] for s in cs_list.json()["students"]]
    assert cs_rolls == ["ISO-CS-1"]

    # 3. CS HOD cannot resolve ECE grievance, edit ECE timetable, edit ECE student, or update ECE subject
    res_g = client.post("/management/grievances/resolve", headers=cs_hod_hdr, json={"ticket_id": "GRV-ECE-99", "decision": "Granted"})
    assert res_g.status_code == 403

    res_slot = client.post(
        "/timetable/slot",
        headers=cs_hod_hdr,
        json={"branch": "Electronics", "semester": 1, "section": "A", "day_of_week": "Monday", "slot_index": 1, "start_time": "09:00 AM", "custom_subject_name": "Hack"},
    )
    assert res_slot.status_code == 403

    res_stu = client.put(f"/management/crud/students/{st_ece.id}", headers=cs_hod_hdr, json={"full_name": "Tampered"})
    assert res_stu.status_code == 403

    res_sub = client.put(f"/management/crud/subjects/{sub_ece.id}", headers=cs_hod_hdr, json={"name": "Tampered"})
    assert res_sub.status_code == 403

    # 4. CS HOD's Helpify AI snapshot/prompt must contain ONLY CS data, never CSE or Electronics students
    monkeypatch.setattr(timetable_router, "invoke_chat_llm", lambda *a, **kw: None)
    cs_ai = client.post("/timetable/staff-ai-chat", headers=cs_hod_hdr, json={"message": "List pending grievances"})
    assert cs_ai.status_code == 200
    assert "VLSI Systems" not in cs_ai.json()["reply"]
    assert "ECE Student Isolated" not in cs_ai.json()["reply"]

    # 5. CS HOD cannot snoop on an ECE student via /timetable/ai-chat student_roll or /timetable/ai-advisor
    snoop_chat = client.post(
        "/timetable/ai-chat",
        headers=cs_hod_hdr,
        json={"message": "Show attendance", "student_roll": "ISO-ECE-1"},
    )
    assert snoop_chat.status_code == 403
    snoop_adv = client.get("/timetable/ai-advisor?student_roll=ISO-ECE-1", headers=cs_hod_hdr)
    assert snoop_adv.status_code == 403


def test_student_id_uniqueness_and_helpify_account_privacy(monkeypatch, client, db_session):
    from models import User, RoleEnum, StudentProfile
    from security import get_password_hash, create_access_token
    from routers import timetable as timetable_router

    monkeypatch.setattr(timetable_router, "invoke_chat_llm", lambda *a, **kw: None)

    admin_u = User(email="priv_admin@campus.edu", hashed_password=get_password_hash("Admin@123"), role=RoleEnum.admin, is_active=True)
    victim_u = User(email="victim.cs101@campus.edu", hashed_password=get_password_hash("Pass@123"), role=RoleEnum.student, is_active=True)
    # Attacker registers an unlinked student account whose email prefix matches victim roll "VICTIM101"
    attacker_u = User(email="victim101@gmail.com", hashed_password=get_password_hash("Pass@123"), role=RoleEnum.student, is_active=True)
    db_session.add_all([admin_u, victim_u, attacker_u])
    db_session.commit()
    db_session.refresh(admin_u)
    db_session.refresh(victim_u)
    db_session.refresh(attacker_u)

    victim_sp = StudentProfile(user_id=victim_u.id, full_name="Victim Secret", roll_number="VICTIM101", branch="CSE", semester=2, section="A", phone="9998887776")
    db_session.add(victim_sp)
    db_session.commit()

    attacker_hdr = {"Authorization": f"Bearer {create_access_token({'sub': attacker_u.email, 'role': 'student', 'id': attacker_u.id})}"}
    admin_hdr = {"Authorization": f"Bearer {create_access_token({'sub': admin_u.email, 'role': 'admin', 'id': admin_u.id})}"}

    # 1. Attacker CANNOT read Victim's profile via email-prefix match in Helpify or advisor
    hijack_chat = client.post("/timetable/ai-chat", headers=attacker_hdr, json={"message": "main kon hu", "student_roll": "VICTIM101"})
    assert hijack_chat.status_code == 404
    hijack_adv = client.get("/timetable/ai-advisor?student_roll=VICTIM101", headers=attacker_hdr)
    assert hijack_adv.status_code == 404

    # 2. Public /students/register CANNOT overwrite Admin account password or duplicate roll numbers
    over_res = client.post(
        "/students/register",
        data={
            "full_name": "Evil Actor",
            "roll_number": "EVIL999",
            "branch": "CSE",
            "semester": 1,
            "section": "A",
            "email": "priv_admin@campus.edu",
            "password": "HackedPassword123!",
            "otp": "000000",
        },
    )
    assert over_res.status_code == 400

    # 3. Admin CRUD blocks duplicate roll number regardless of whitespace/casing and blocks email reuse
    dup_roll_res = client.post(
        "/management/crud/students",
        headers=admin_hdr,
        json={"full_name": "Duplicate", "roll_number": " victim101 ", "branch": "CSE", "semester": 2, "section": "A"},
    )
    assert dup_roll_res.status_code == 400

    dup_email_res = client.post(
        "/management/crud/students",
        headers=admin_hdr,
        json={"full_name": "Shared Email", "roll_number": "NEW888", "branch": "CSE", "semester": 2, "section": "A", "email": "PRIV_ADMIN@campus.edu"},
    )
    assert dup_email_res.status_code == 400


def test_dynamic_qr_rotation_geofence_and_device_lock(client, db_session):
    teacher_u = User(email="qr_prof@campus.edu", hashed_password=get_password_hash("Pass@123"), role=RoleEnum.teacher, is_active=True)
    s1_u = User(email="qr_stu1@campus.edu", hashed_password=get_password_hash("Pass@123"), role=RoleEnum.student, is_active=True)
    s2_u = User(email="qr_stu2@campus.edu", hashed_password=get_password_hash("Pass@123"), role=RoleEnum.student, is_active=True)
    db_session.add_all([teacher_u, s1_u, s2_u])
    db_session.commit()
    db_session.refresh(teacher_u)
    db_session.refresh(s1_u)
    db_session.refresh(s2_u)

    sp1 = StudentProfile(user_id=s1_u.id, full_name="QR Student One", roll_number="QR-001", branch="Computer Science", semester=5, section="A")
    sp2 = StudentProfile(user_id=s2_u.id, full_name="QR Student Two", roll_number="QR-002", branch="Computer Science", semester=5, section="A")
    db_session.add_all([sp1, sp2])
    db_session.commit()

    t_hdr = {"Authorization": f"Bearer {create_access_token({'sub': teacher_u.email, 'role': 'teacher', 'id': teacher_u.id})}"}
    s1_hdr = {"Authorization": f"Bearer {create_access_token({'sub': s1_u.email, 'role': 'student', 'id': s1_u.id})}"}
    s2_hdr = {"Authorization": f"Bearer {create_access_token({'sub': s2_u.email, 'role': 'student', 'id': s2_u.id})}"}

    # 1. Init geofenced session
    init_res = client.post(
        "/attendance/qr/init-session",
        headers=t_hdr,
        json={
            "branch": "Computer Science",
            "semester": 5,
            "section": "A",
            "custom_subject_name": "Cyber Security",
            "lat": 28.6139,
            "lng": 77.2090,
            "geofence_radius_m": 150,
        },
    )
    assert init_res.status_code == 200, init_res.text
    session_id = init_res.json()["session_id"]

    # 2. Rotate QR token (regression check: must return 200 & preserve geofence)
    rot_res = client.get(f"/attendance/qr/token/{session_id}", headers=t_hdr)
    assert rot_res.status_code == 200, rot_res.text
    rot_token = rot_res.json()["token"]
    assert rot_token

    # 3. Student far away (~10km) must be rejected when geofence is active
    far_res = client.post(
        "/attendance/qr/verify-and-mark",
        headers=s1_hdr,
        json={"qr_token": rot_token, "lat": 28.7041, "lng": 77.1025, "device_id": "dev-phone-1"},
    )
    assert far_res.status_code == 403

    # 4. Student inside classroom radius succeeds with device_id
    ok_res = client.post(
        "/attendance/qr/verify-and-mark",
        headers=s1_hdr,
        json={"qr_token": rot_token, "lat": 28.6140, "lng": 77.2091, "device_id": "dev-phone-1"},
    )
    assert ok_res.status_code == 200, ok_res.text
    assert ok_res.json()["success"] is True

    # 5. Second student sharing exact same device_id in same session must be blocked (buddy punch lock)
    buddy_res = client.post(
        "/attendance/qr/verify-and-mark",
        headers=s2_hdr,
        json={"qr_token": rot_token, "lat": 28.6140, "lng": 77.2091, "device_id": "dev-phone-1"},
    )
    assert buddy_res.status_code == 403
