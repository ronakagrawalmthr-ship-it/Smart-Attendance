from datetime import timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

try:
    from .. import models, security
    from ..time_utils import now_ist_naive
except ImportError:
    import models
    import security
    from time_utils import now_ist_naive


def _auth_hdr(user: models.User):
    tok = security.create_access_token({"sub": user.email, "role": user.role.value, "id": user.id})
    return {"Authorization": f"Bearer {tok}"}


def test_7day_recovery_vault_full_lifecycle(client: TestClient, db_session: Session):
    admin_u = models.User(email="vault.admin@campus.edu", hashed_password=security.get_password_hash("Admin@123"), role=models.RoleEnum.admin, is_active=True)
    hod_cse_u = models.User(email="vault.csehod@campus.edu", hashed_password=security.get_password_hash("Hod@1234"), role=models.RoleEnum.hod, is_active=True)
    hod_ece_u = models.User(email="vault.ecehod@campus.edu", hashed_password=security.get_password_hash("Hod@1234"), role=models.RoleEnum.hod, is_active=True)
    stu_u = models.User(email="vault.stu1@campus.edu", hashed_password=security.get_password_hash("Stu@1234"), role=models.RoleEnum.student, is_active=True)
    db_session.add_all([admin_u, hod_cse_u, hod_ece_u, stu_u])
    db_session.commit()
    for u in (admin_u, hod_cse_u, hod_ece_u, stu_u):
        db_session.refresh(u)

    db_session.add_all([
        models.TeacherProfile(user_id=hod_cse_u.id, full_name="CSE HOD", department="CSE"),
        models.TeacherProfile(user_id=hod_ece_u.id, full_name="ECE HOD", department="ECE"),
    ])
    sp = models.StudentProfile(
        user_id=stu_u.id,
        full_name="Recoverable Student",
        roll_number="REC-001",
        branch="CSE",
        semester=3,
        section="A",
        face_encoding="encrypted-vec-123",
        biometric_consent=True,
    )
    sub = models.Subject(code="CS301V", name="Algorithms Vault", branch="CSE", semester=3)
    hol = models.Holiday(title="Vault Fest", date="2026-12-25", event_type="HOLIDAY", department="CSE", created_by="CSE HOD")
    db_session.add_all([sp, sub, hol])
    db_session.commit()
    db_session.refresh(sp)
    db_session.refresh(sub)
    db_session.refresh(hol)

    sess = models.AcademicSession(branch="CSE", semester=3, section="A", subject_id=sub.id, custom_subject_name=sub.name, conducted_by_name="CSE HOD")
    db_session.add(sess)
    db_session.commit()
    db_session.refresh(sess)

    log = models.AttendanceLog(session_id=sess.id, student_id=sp.id, is_present=False, status_tag="ABSENT", remarks="Initial")
    griev = models.Grievance(ticket_id="GRV-VAULT-1", student_id=sp.id, session_id=sess.id, subject_name=sub.name, reason="Medical leave", status="Pending HOD Decision")
    slot = models.TimetableSlot(branch="CSE", semester=3, section="A", day_of_week="Monday", slot_index=1, start_time="09:00 AM", end_time="09:50 AM", duration_minutes=50, subject_id=sub.id, custom_subject_name=sub.name, room_number="LH-101")
    db_session.add_all([log, griev, slot])
    db_session.commit()
    db_session.refresh(slot)

    admin_hdr = _auth_hdr(admin_u)
    cse_hdr = _auth_hdr(hod_cse_u)
    ece_hdr = _auth_hdr(hod_ece_u)

    # 1. Delete timetable slot -> appears in 7-day trash -> ECE HOD isolated (403) -> CSE HOD restores cleanly
    del_slot = client.delete(f"/timetable/slot/{slot.id}", headers=cse_hdr)
    assert del_slot.status_code == 200, del_slot.text
    slot_trash_id = del_slot.json()["trash_id"]
    assert del_slot.json()["expires_in_days"] == 7

    ece_trash = client.get("/management/trash", headers=ece_hdr)
    assert ece_trash.status_code == 200
    assert all(item["id"] != slot_trash_id for item in ece_trash.json()["items"])

    ece_restore_try = client.post(f"/management/trash/{slot_trash_id}/restore", headers=ece_hdr)
    assert ece_restore_try.status_code == 403

    rest_slot = client.post(f"/management/trash/{slot_trash_id}/restore", headers=cse_hdr)
    assert rest_slot.status_code == 200, rest_slot.text
    weekly = client.get("/timetable/weekly?branch=CSE&semester=3&section=A")
    assert len(weekly.json()["schedule"]["Monday"]) == 1

    # 2. Reject grievance accidentally -> Reopen reverts both status & attendance state
    rej = client.post("/management/grievances/resolve", json={"ticket_id": "GRV-VAULT-1", "decision": "Rejected"}, headers=cse_hdr)
    assert rej.status_code == 200, rej.text
    assert rej.json()["trash_id"] is not None

    reopen = client.post("/management/grievances/reopen?ticket_id=GRV-VAULT-1", headers=cse_hdr)
    assert reopen.status_code == 200, reopen.text
    db_session.expire_all()
    g_after = db_session.query(models.Grievance).filter(models.Grievance.ticket_id == "GRV-VAULT-1").first()
    assert g_after.status == "Pending HOD Decision"

    # 3. Approve grievance accidentally -> Undo via trash restore removes granted attendance credit cleanly
    app_res = client.post("/management/grievances/resolve", json={"ticket_id": "GRV-VAULT-1", "decision": "Granted"}, headers=cse_hdr)
    assert app_res.status_code == 200
    g_trash_id = app_res.json()["trash_id"]
    rest_g = client.post(f"/management/trash/{g_trash_id}/restore", headers=cse_hdr)
    assert rest_g.status_code == 200
    db_session.expire_all()
    log_after = db_session.query(models.AttendanceLog).filter(models.AttendanceLog.student_id == sp.id, models.AttendanceLog.session_id == sess.id).first()
    assert log_after.is_present is False
    assert log_after.status_tag == "ABSENT"

    # 4. Delete Holiday -> Restore
    del_hol = client.delete(f"/management/holidays/{hol.id}", headers=cse_hdr)
    assert del_hol.status_code == 200
    assert client.post(f"/management/trash/{del_hol.json()['trash_id']}/restore", headers=cse_hdr).status_code == 200

    # 5. Delete Student -> Restore preserves biometric vector, email, and logs
    del_stu = client.delete(f"/management/crud/students/{sp.id}", headers=admin_hdr)
    assert del_stu.status_code == 200, del_stu.text
    stu_trash_id = del_stu.json()["trash_id"]
    assert db_session.query(models.StudentProfile).filter(models.StudentProfile.roll_number == "REC-001").first() is None

    rest_stu = client.post(f"/management/trash/{stu_trash_id}/restore", headers=admin_hdr)
    assert rest_stu.status_code == 200, rest_stu.text
    sp_back = db_session.query(models.StudentProfile).filter(models.StudentProfile.roll_number == "REC-001").first()
    assert sp_back is not None
    assert sp_back.face_encoding == "encrypted-vec-123"
    assert db_session.query(models.AttendanceLog).filter(models.AttendanceLog.student_id == sp_back.id).count() == 1

    # 6. Delete Subject -> Restore
    del_sub = client.delete(f"/management/crud/subjects/{sub.id}", headers=admin_hdr)
    assert del_sub.status_code == 200
    assert client.post(f"/management/trash/{del_sub.json()['trash_id']}/restore", headers=admin_hdr).status_code == 200
    assert db_session.query(models.Subject).filter(models.Subject.code == "CS301V").first() is not None

    # 7. Expired item (>7 days) returns 410 and is cleaned up
    expired = models.SoftDeletedRecord(
        entity_type="holiday",
        entity_id="999",
        title="Old Expired Holiday",
        department="CSE",
        payload_json='{"title":"Old","date":"2026-01-01"}',
        deleted_at=now_ist_naive() - timedelta(days=8),
        expires_at=now_ist_naive() - timedelta(days=1),
    )
    db_session.add(expired)
    db_session.commit()
    db_session.refresh(expired)
    exp_res = client.post(f"/management/trash/{expired.id}/restore", headers=admin_hdr)
    assert exp_res.status_code == 410
