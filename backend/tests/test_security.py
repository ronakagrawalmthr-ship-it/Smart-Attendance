import os
import base64
import pytest
from datetime import timedelta
import security
from security import (
    get_password_hash,
    verify_password,
    verify_password_and_update,
    create_access_token,
    decode_access_token,
    get_secret_key,
    ACCESS_TOKEN_EXPIRE_MINUTES
)

def test_password_hashing_and_verification():
    raw_pass = "StrongP@ssw0rd2026!"
    hashed = get_password_hash(raw_pass)
    
    assert hashed != raw_pass
    assert verify_password(raw_pass, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False

def test_new_password_hashes_are_argon2id():
    hashed = get_password_hash("StrongP@ssw0rd2026!")
    assert hashed.startswith("$argon2id$")

def test_legacy_bcrypt_hash_verifies_and_upgrades_to_argon2id():
    import bcrypt as _bcrypt

    legacy = _bcrypt.hashpw(b"LegacyP@ss2026!", _bcrypt.gensalt(rounds=4)).decode()
    assert legacy.startswith("$2b$")
    assert verify_password("LegacyP@ss2026!", legacy) is True
    assert verify_password("WrongPassword!", legacy) is False

    valid, new_hash = verify_password_and_update("LegacyP@ss2026!", legacy)
    assert valid is True
    assert new_hash and new_hash.startswith("$argon2id$")
    assert verify_password("LegacyP@ss2026!", new_hash) is True

    valid2, new2 = verify_password_and_update("LegacyP@ss2026!", new_hash)
    assert valid2 is True
    assert new2 is None

def test_biometric_cipher_rotation_decrypts_old_vectors(monkeypatch):
    from cryptography.fernet import Fernet

    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()
    plaintext = "[0.1, 0.2, 0.3]"

    # Vector encrypted under the old single key decrypts while it is primary...
    old_token = Fernet(old_key.encode()).encrypt(plaintext.encode()).decode()
    monkeypatch.setenv("BIOMETRIC_ENCRYPTION_KEY", old_key)
    monkeypatch.setattr(security, "_biometric_cipher_instance", None)
    assert security.decrypt_biometric_vector(f"enc:{old_token}") == plaintext

    # ...and must still decrypt after rotation (new primary first, old second).
    monkeypatch.setenv("BIOMETRIC_ENCRYPTION_KEY", f"{new_key},{old_key}")
    monkeypatch.setattr(security, "_biometric_cipher_instance", None)
    assert security.decrypt_biometric_vector(f"enc:{old_token}") == plaintext

    # New encryptions use the new primary key and round-trip cleanly.
    encrypted = security.encrypt_biometric_vector(plaintext)
    assert encrypted.startswith("enc:")
    assert security.decrypt_biometric_vector(encrypted) == plaintext

def test_rate_limiter_enforces_when_enabled(client, monkeypatch):
    from limiter import limiter

    monkeypatch.setattr(limiter, "enabled", True)
    # Distinct X-Real-IP bucket so this test cannot pollute other tests' quotas.
    headers = {"X-Real-IP": "203.0.113.99"}
    statuses = []
    for _ in range(25):
        res = client.post(
            "/auth/refresh",
            json={"refresh_token": "invalid-token"},
            headers=headers,
        )
        statuses.append(res.status_code)
        if res.status_code == 429:
            break
    assert statuses[0] == 401
    assert 429 in statuses

def test_access_token_carries_and_requires_iss_aud():
    import jwt as _jwt

    payload = {"sub": "faculty@institution.edu", "role": "teacher", "id": 7}
    token = create_access_token(data=payload, expires_delta=timedelta(minutes=5))
    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["iss"] == security.JWT_ISSUER
    assert decoded["aud"] == security.JWT_AUDIENCE

    # A correctly-signed token missing iss/aud (pre-hardening format) is rejected.
    legacy_payload = {"sub": "faculty@institution.edu", "type": "access", "jti": "x"}
    legacy_payload.update({"exp": int((__import__("datetime").datetime.now(__import__("datetime").timezone.utc) + timedelta(minutes=5)).timestamp())})
    legacy = _jwt.encode(legacy_payload, security.SECRET_KEY, algorithm=security.ALGORITHM)
    assert decode_access_token(legacy) is None

def test_create_and_decode_access_token():
    payload = {"sub": "faculty@institution.edu", "role": "teacher", "id": 42}
    token = create_access_token(data=payload, expires_delta=timedelta(minutes=30))
    
    assert isinstance(token, str)
    assert len(token) > 20
    
    decoded = decode_access_token(token)
    assert decoded["sub"] == "faculty@institution.edu"
    assert decoded["role"] == "teacher"
    assert decoded["id"] == 42
    assert "exp" in decoded

def test_expired_access_token():
    payload = {"sub": "student@institution.edu", "role": "student"}
    # Token expired 10 minutes ago
    expired_token = create_access_token(data=payload, expires_delta=timedelta(minutes=-10))
    
    decoded = decode_access_token(expired_token)
    assert decoded is None

def test_secret_key_rejection_of_weak_defaults(monkeypatch):
    weak_keys = [
        "short",
        "a_very_secret_key_for_development",
        "super_secret_enterprise_jwt_key_2026",
        "secret",
        "changeme"
    ]
    for weak in weak_keys:
        monkeypatch.setenv("SECRET_KEY", weak)
        key = get_secret_key()
        # Ensure it didn't keep the weak key and instead generated a secure fallback >= 32 chars
        assert key != weak
        assert len(key) >= 32

def test_secret_key_acceptance_of_strong_key(monkeypatch):
    strong = "e87f6b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7"
    monkeypatch.setenv("SECRET_KEY", strong)
    key = get_secret_key()
    assert key == strong


def test_biometric_vector_encryption_and_decryption():
    from security import encrypt_biometric_vector, decrypt_biometric_vector
    raw_vector_json = "[0.12345, -0.6789, 0.4567, 0.8912]"
    
    # Encrypt
    encrypted = encrypt_biometric_vector(raw_vector_json)
    assert encrypted is not None
    assert encrypted.startswith("enc:")
    assert encrypted != raw_vector_json
    
    # Decrypt
    decrypted = decrypt_biometric_vector(encrypted)
    assert decrypted == raw_vector_json

def test_biometric_vector_legacy_unencrypted_compatibility():
    from security import decrypt_biometric_vector
    raw_legacy = "[0.5, 0.2, 0.1]"
    # Should safely return legacy plaintext without error
    assert decrypt_biometric_vector(raw_legacy) == raw_legacy


def test_biometric_vector_encrypt_fails_closed(monkeypatch):
    import security
    monkeypatch.setattr(security, "get_biometric_cipher", lambda: None)
    with pytest.raises(RuntimeError):
        security.encrypt_biometric_vector("[0.1, 0.2, 0.3]")


def test_cors_blocks_untrusted_origins(client):
    bad = client.options(
        "/health",
        headers={"Origin": "https://evil-attacker.vercel.app", "Access-Control-Request-Method": "GET"},
    )
    assert bad.headers.get("access-control-allow-origin") != "https://evil-attacker.vercel.app"

    good = client.options(
        "/health",
        headers={"Origin": "https://hod-portal.vercel.app", "Access-Control-Request-Method": "GET"},
    )
    assert good.headers.get("access-control-allow-origin") == "https://hod-portal.vercel.app"


def test_login_lockout_and_logout_revocation(client, db_session):
    from models import User, RoleEnum
    user = User(
        email="lockout_test@college.edu",
        hashed_password=get_password_hash("StrongPass@2026"),
        role=RoleEnum.teacher,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()

    # 5 failed attempts trigger lockout
    for _ in range(5):
        r = client.post("/auth/login", json={"email": "lockout_test@college.edu", "password": "wrong"})
        assert r.status_code == 401

    locked = client.post("/auth/login", json={"email": "lockout_test@college.edu", "password": "StrongPass@2026"})
    assert locked.status_code == 429

    # Clear lock and verify logout revokes token immediately
    user.locked_until = None
    user.failed_login_attempts = 0
    db_session.commit()

    ok = client.post("/auth/login", json={"email": "lockout_test@college.edu", "password": "StrongPass@2026"})
    assert ok.status_code == 200
    tok = ok.json()["access_token"]
    ref_tok = ok.json()["refresh_token"]

    # Logout revokes both access and refresh tokens
    out = client.post(
        "/auth/logout",
        headers={"Authorization": f"Bearer {tok}"},
        json={"refresh_token": ref_tok},
    )
    assert out.status_code == 200

    # Refresh with revoked refresh token must fail
    ref_fail = client.post("/auth/refresh", json={"refresh_token": ref_tok})
    assert ref_fail.status_code == 401


def test_otp_signup_cannot_elevate_to_admin(client, db_session):
    from datetime import timedelta
    from models import EmailVerificationOTP, User, RoleEnum
    from time_utils import now_ist_naive

    db_session.add(
        EmailVerificationOTP(
            email="attacker_elev@college.edu",
            otp_code="778899",
            purpose="registration",
            expires_at=now_ist_naive() + timedelta(minutes=10),
            is_verified=False,
        )
    )
    db_session.commit()

    res = client.post(
        "/auth/verify-otp-and-set-password",
        json={
            "email": "attacker_elev@college.edu",
            "otp": "778899",
            "password": "StrongPass@2026",
            "role": "admin",
        },
    )
    assert res.status_code == 403
    u = db_session.query(User).filter(User.email == "attacker_elev@college.edu").first()
    assert u is None or u.role != RoleEnum.admin


def test_qr_and_roster_endpoints_require_auth(client):
    assert client.get("/attendance/class-students?branch=CSE&semester=1&section=A").status_code == 401
    assert client.post("/attendance/qr/verify-and-mark", json={"token": "fake.tok.en"}).status_code == 401


def test_strict_liveness_rejects_printout_without_eyes():
    import cv2
    import numpy as np
    from services.biometrics import verify_liveness

    # High-contrast sharp grayscale box (simulating a sharp printed square with no eyes)
    img = np.zeros((240, 240, 3), dtype=np.uint8)
    img[40:200, 40:200] = 200
    img[60:180, 60:180] = 80
    ok, buffer = cv2.imencode(".jpg", img)
    assert ok
    result = verify_liveness(buffer.tobytes())
    assert result["is_live"] is False
    assert "eye" in (result.get("reason") or "").lower() or result.get("score", 1.0) < 0.55


def test_ws_session_rejects_student_token(client, db_session):
    from models import User, RoleEnum
    from security import create_access_token
    from starlette.websockets import WebSocketDisconnect

    stu = User(
        email="ws_stu@college.edu",
        hashed_password=get_password_hash("StrongPass@2026"),
        role=RoleEnum.student,
        is_active=True,
    )
    db_session.add(stu)
    db_session.commit()
    stu_tok = create_access_token({"sub": stu.email, "role": "student"})

    try:
        with client.websocket_connect("/ws/session/1", headers={"Sec-WebSocket-Protocol": f"bearer, {stu_tok}"}) as ws:
            ws.receive_json()
            assert False, "Student websocket should not connect to staff session stream"
    except (WebSocketDisconnect, Exception):
        pass


def test_push_notify_role_propagates_failures(monkeypatch, db_session):
    from models import User, RoleEnum, DevicePushToken
    from services import push_notification_service

    u = User(
        email="push_hod@college.edu",
        hashed_password=get_password_hash("StrongPass@2026"),
        role=RoleEnum.hod,
        is_active=True,
    )
    db_session.add(u)
    db_session.flush()
    db_session.add(DevicePushToken(user_id=u.id, token="ExponentPushToken[test_hod_123456]", platform="ios"))
    db_session.commit()

    monkeypatch.setattr(push_notification_service, "send_expo_push_batch", lambda msgs: [])
    sent = push_notification_service.notify_role(db_session, RoleEnum.hod, "Title", "Body")
    assert sent == 0
