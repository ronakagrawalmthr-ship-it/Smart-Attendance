from datetime import timedelta

from models import (
    User,
    RoleEnum,
    StudentProfile,
    Grievance,
    ParentNotificationLog,
    Holiday,
)
from security import get_password_hash, create_access_token
from time_utils import today_ist_date, now_ist_naive


def test_calendar_special_day_and_festivals_offline_deterministic(client, db_session):
    today_str = today_ist_date().strftime("%Y-%m-%d")
    hol = Holiday(
        title="Annual Convocation Day",
        date=today_str,
        event_type="HOLIDAY",
        department="all",
    )
    db_session.add(hol)
    db_session.commit()

    res = client.get("/calendar/special-day")
    assert res.status_code == 200
    data = res.json()
    assert data["date"] == today_str
    assert "headline" in data
    assert "Annual Convocation Day" in data["headline"]
    assert data["tag"] == "CAMPUS"
    assert len(data["institutional"]) >= 1

    res_fest = client.get("/calendar/festivals?days=7")
    assert res_fest.status_code == 200
    fdata = res_fest.json()
    assert fdata["from"] == today_str
    assert isinstance(fdata["festivals"], list)


def test_notifications_recent_role_and_pii_isolation(client, db_session):
    today_dt = now_ist_naive()
    today_str = today_ist_date().strftime("%Y-%m-%d")

    # Public holiday
    db_session.add(Holiday(title="Foundation Day", date=today_str, event_type="HOLIDAY", department="all"))

    # Two distinct students
    u1 = User(email="stu1@campus.edu", hashed_password=get_password_hash("Pass123!"), role=RoleEnum.student, is_active=True)
    u2 = User(email="stu2@campus.edu", hashed_password=get_password_hash("Pass123!"), role=RoleEnum.student, is_active=True)
    admin_u = User(email="adm@campus.edu", hashed_password=get_password_hash("Pass123!"), role=RoleEnum.admin, is_active=True)
    db_session.add_all([u1, u2, admin_u])
    db_session.flush()

    sp1 = StudentProfile(user_id=u1.id, roll_number="CS101", full_name="Alice One", branch="CSE", semester=3, section="A")
    sp2 = StudentProfile(user_id=u2.id, roll_number="CS102", full_name="Bob Secret", branch="CSE", semester=3, section="A")
    db_session.add_all([sp1, sp2])
    db_session.flush()

    db_session.add_all([
        Grievance(ticket_id="GRV-ALICE", student_id=sp1.id, subject_name="DSA", reason="Medical", created_at=today_dt),
        Grievance(ticket_id="GRV-BOB-PRIVATE", student_id=sp2.id, subject_name="OS", reason="Personal", created_at=today_dt),
        ParentNotificationLog(
            student_id=sp1.id,
            student_roll="CS101",
            student_name="Alice One",
            trigger_reason="Below 75%",
            message_content="Alert Alice",
            status="Delivered",
            timestamp=today_dt,
        ),
        ParentNotificationLog(
            student_id=sp2.id,
            student_roll="CS102",
            student_name="Bob Secret",
            trigger_reason="3 Consecutive Absences",
            message_content="Alert Bob",
            status="Delivered",
            timestamp=today_dt,
        ),
    ])
    db_session.commit()

    # 1. Unauthenticated caller: only public holidays, zero PII
    pub_res = client.get("/notifications/recent?days=7")
    assert pub_res.status_code == 200
    pub_items = pub_res.json()
    assert any(it["type"] == "holiday" and it["title"] == "Foundation Day" for it in pub_items)
    assert not any(it["type"] in ("grievance", "parent_alert", "attendance") for it in pub_items)

    # 2. Student 1: sees own grievance/parent alert, NEVER sees Bob's PII
    s1_token = create_access_token({"sub": u1.email, "role": "student", "id": u1.id})
    s1_res = client.get("/notifications/recent?days=7", headers={"Authorization": f"Bearer {s1_token}"})
    assert s1_res.status_code == 200
    s1_items = s1_res.json()
    s1_details = " ".join(it.get("detail", "") for it in s1_items)
    assert "GRV-ALICE" in s1_details
    assert "Alice One" in s1_details
    assert "GRV-BOB-PRIVATE" not in s1_details
    assert "Bob Secret" not in s1_details

    # 3. Admin: sees institutional alerts for all students
    adm_token = create_access_token({"sub": admin_u.email, "role": "admin", "id": admin_u.id})
    adm_res = client.get("/notifications/recent?days=7", headers={"Authorization": f"Bearer {adm_token}"})
    assert adm_res.status_code == 200
    adm_details = " ".join(it.get("detail", "") for it in adm_res.json())
    assert "GRV-ALICE" in adm_details
    assert "GRV-BOB-PRIVATE" in adm_details
    assert "Bob Secret" in adm_details
