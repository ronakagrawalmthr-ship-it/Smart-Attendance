import re
import secrets
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
try:
    from ..limiter import limiter
except (ImportError, ValueError):
    from limiter import limiter

import os
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, Tuple
from sqlalchemy import func

try:
    from .. import models, schemas, security, database
    from ..time_utils import now_ist_naive, now_ist
    from ..services.email_service import send_system_email
except (ImportError, ValueError):
    import models, security, database
    try:
        from services.email_service import send_system_email
    except (ImportError, ValueError):
        try:
            from backend.services.email_service import send_system_email
        except (ImportError, ValueError):
            def send_system_email(*args, **kwargs):
                return (False, 'Email service unavailable')
    try:
        from time_utils import now_ist_naive, now_ist
    except (ImportError, ValueError):
        from datetime import datetime, timezone, timedelta
        _IST = timezone(timedelta(hours=5, minutes=30))
        def now_ist_naive(): return datetime.now(_IST).replace(tzinfo=None)
        def now_ist(): return datetime.now(_IST)

try:
    import resend
except ImportError:
    resend = None

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")

def _is_token_revoked(payload: dict, db: Session) -> bool:
    jti = payload.get("jti")
    if jti:
        if db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == jti).first() is not None:
            return True
    fam = payload.get("fam")
    if fam:
        # Family marker row ("fam:<id>") revokes every token in the session family.
        return db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == f"fam:{fam}").first() is not None
    return False


def _revoke_decoded_token(payload: Optional[dict], db: Session) -> None:
    if not payload or not payload.get("jti"):
        return
    jti = str(payload["jti"])
    if db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == jti).first():
        return
    exp_val = payload.get("exp")
    exp_dt = None
    if isinstance(exp_val, (int, float)):
        exp_dt = datetime.fromtimestamp(exp_val)
    db.add(models.RevokedToken(jti=jti, user_id=payload.get("id"), expires_at=exp_dt))


def _revoke_token_family(payload: Optional[dict], db: Session) -> None:
    """Revoke every token sharing the payload's family (refresh-reuse containment)."""
    if not payload or not payload.get("fam"):
        return
    marker = f"fam:{payload['fam']}"
    if db.query(models.RevokedToken.id).filter(models.RevokedToken.jti == marker).first():
        return
    exp_val = payload.get("exp")
    exp_dt = datetime.fromtimestamp(exp_val) if isinstance(exp_val, (int, float)) else now_ist_naive() + timedelta(days=security.REFRESH_TOKEN_EXPIRE_DAYS)
    db.add(models.RevokedToken(jti=marker, user_id=payload.get("id"), expires_at=exp_dt))


def _refresh_cookie_options() -> dict:
    """httpOnly refresh cookie options.

    Web portals are cross-origin in production (Vercel <-> Render), so the
    cookie needs SameSite=None + Secure there; on localhost dev origins are
    same-site, where Lax without Secure is the correct, debuggable choice.
    The mobile app ignores cookies and uses the JSON body token as before.
    """
    env = os.getenv("ENVIRONMENT", "production").lower()
    is_local = env in ("development", "dev", "local", "test")
    return {
        "httponly": True,
        "secure": not is_local,
        "samesite": "lax" if is_local else "none",
        "path": "/",
        "max_age": security.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600,
    }


def _set_refresh_cookie(response: JSONResponse, refresh_token: str) -> None:
    response.set_cookie(key="refresh_token", value=refresh_token, **_refresh_cookie_options())


def _clear_refresh_cookie(response: JSONResponse) -> None:
    opts = _refresh_cookie_options()
    opts.pop("max_age", None)
    response.delete_cookie(key="refresh_token", **opts)


def _check_account_lockout(user: models.User, db: Session) -> None:
    locked_until = getattr(user, "locked_until", None)
    if locked_until and locked_until > now_ist_naive():
        remaining_mins = max(1, int((locked_until - now_ist_naive()).total_seconds() // 60) + 1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked due to repeated failed sign-ins. Try again in {remaining_mins} minute(s) or reset your password.",
        )


def _record_failed_login(user: models.User, db: Session) -> None:
    attempts = int(getattr(user, "failed_login_attempts", 0) or 0) + 1
    user.failed_login_attempts = attempts
    if attempts >= 5:
        user.locked_until = now_ist_naive() + timedelta(minutes=15)
    db.commit()


def _clear_failed_logins(user: models.User, db: Session) -> None:
    if getattr(user, "failed_login_attempts", 0) or getattr(user, "locked_until", None):
        user.failed_login_attempts = 0
        user.locked_until = None
        db.commit()


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(database.get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials or token expired",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = security.decode_access_token(token)
    if not payload:
        raise credentials_exception

    if payload.get("type") not in (None, "access") or _is_token_revoked(payload, db):
        raise credentials_exception

    email: str = payload.get("sub")
    if email is None:
        raise credentials_exception

    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None or not user.is_active:
        raise credentials_exception
    return user

def get_current_user_optional(request: Request, db: Session = Depends(database.get_db)) -> Optional[models.User]:
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    token = auth_header.split(" ")[1].strip()
    if not token or token in ("null", "undefined"):
        return None
    try:
        payload = security.decode_access_token(token)
        if not payload or payload.get("type") not in (None, "access") or _is_token_revoked(payload, db):
            return None
        email = payload.get("sub")
        if email:
            return db.query(models.User).filter(models.User.email == email, models.User.is_active == True).first()  # noqa: E712
    except Exception:
        pass
    return None

class SendOTPRequest(BaseModel):
    email: str
    purpose: Optional[str] = "registration"

class VerifyOTPRequest(BaseModel):
    email: str
    otp: str
    password: str
    full_name: Optional[str] = None
    role: Optional[str] = "student"
    branch: Optional[str] = None
    semester: Optional[int] = 1
    section: Optional[str] = "A"
    roll_number: Optional[str] = None

class LoginJSONRequest(BaseModel):
    email: Optional[str] = None
    username: Optional[str] = None
    roll_number: Optional[str] = None
    rollNumber: Optional[str] = None
    identifier: Optional[str] = None
    user: Optional[str] = None
    password: Optional[str] = ""


def resolve_user(identifier: str, db: Session):
    clean_id = identifier.strip().lower()
    
    # 1. Look up by email (case-insensitive)
    user = db.query(models.User).filter(func.lower(models.User.email) == clean_id).first()
    if user:
        return user
        
    # 2. Look up by student roll number
    student = db.query(models.StudentProfile).filter(func.lower(models.StudentProfile.roll_number) == clean_id).first()
    if student:
        if student.user_id:
            user = db.query(models.User).filter(models.User.id == student.user_id).first()
            if user:
                return user
        # Zero backdoor policy: Unprovisioned or unlinked student profiles cannot authenticate
        return None

    # Zero backdoor policy: Institutional login strictly requires registered email or student roll number
    return None

def verify_user_password(plain_password: str, user: models.User, db: Session = None) -> bool:
    if not plain_password:
        return False

    # Verify against stored hash (Argon2id for new hashes, legacy bcrypt still
    # accepted) and transparently upgrade legacy hashes on successful login.
    if user.hashed_password:
        valid, upgraded_hash = security.verify_password_and_update(plain_password, user.hashed_password)
        if valid:
            if upgraded_hash and db is not None:
                try:
                    user.hashed_password = upgraded_hash
                    db.commit()
                except Exception:
                    db.rollback()
            return True

    return False

@router.post("/token")
@limiter.limit("120/minute")
def login_for_access_token(request: Request, form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(database.get_db)):
    user = resolve_user(form_data.username, db)
    if user:
        _check_account_lockout(user, db)
    if not user or not verify_user_password(form_data.password, user, db):
        if user:
            _record_failed_login(user, db)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact your institution administrator.",
        )
    _clear_failed_logins(user, db)
    
    access_token, refresh_token = security.create_token_pair(
        {"sub": user.email, "role": user.role.value, "id": user.id}
    )
    
    response = JSONResponse({
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": {"email": user.email, "role": user.role.value}
    })
    _set_refresh_cookie(response, refresh_token)
    return response

@router.post("/login")
@limiter.limit("120/minute")
async def login_json(request: Request, db: Session = Depends(database.get_db)):
    data = {}
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            data = await request.json()
        except Exception:
            data = {}
    else:
        try:
            form = await request.form()
            data = dict(form)
        except Exception:
            try:
                data = await request.json()
            except Exception:
                data = {}

    identifier = (
        data.get("email") 
        or data.get("username") 
        or data.get("roll_number") 
        or data.get("rollNumber") 
        or data.get("identifier") 
        or data.get("email_or_roll")
        or data.get("user")
    )
    if not identifier:
        raise HTTPException(status_code=400, detail="Email, username, or roll number is required.")
        
    pwd = data.get("password") or ""
    user = resolve_user(str(identifier), db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No account found matching this roll number or email. If you are a new student, please complete registration first.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    _check_account_lockout(user, db)
    if not verify_user_password(pwd, user, db):
        _record_failed_login(user, db)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password. Please verify your credentials or use Forgot Password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact your institution administrator.",
        )
    _clear_failed_logins(user, db)
        
    access_token, refresh_token = security.create_token_pair(
        {"sub": user.email, "role": user.role.value, "id": user.id}
    )
    
    user_name = None
    user_dept = None
    roll_number = None
    semester = None
    if user.teacher_profile:
        user_name = user.teacher_profile.full_name
        user_dept = user.teacher_profile.department
    elif user.student_profile:
        user_name = user.student_profile.full_name
        user_dept = user.student_profile.branch
        roll_number = user.student_profile.roll_number
        semester = user.student_profile.semester
    else:
        if user.role == models.RoleEnum.admin:
            admin_name_row = db.query(models.SystemSetting).filter(models.SystemSetting.key == "admin_name").first()
            user_name = admin_name_row.value if (admin_name_row and admin_name_row.value) else user.email.split("@")[0].replace(".", " ").title()
        else:
            user_name = user.email.split("@")[0].replace(".", " ").title()
        user_dept = "Institutional Administration"

    response = JSONResponse({
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role.value,
            "full_name": user_name,
            "department": user_dept,
            "roll_number": roll_number,
            "semester": semester
        }
    })
    _set_refresh_cookie(response, refresh_token)
    return response

class RefreshTokenRequest(BaseModel):
    refresh_token: Optional[str] = None

@router.post("/refresh")
@limiter.limit("20/minute")
def refresh_access_token(request: Request, payload: RefreshTokenRequest, db: Session = Depends(database.get_db)):
    """
    Exchanges a valid 7-day refresh token for a fresh access token and rotated refresh token.
    Revokes the consumed refresh token JTI to prevent replay attacks.
    """
    raw_refresh_token = payload.refresh_token if payload else None
    if not raw_refresh_token:
        # Cookie path (web portals): the refresh token lives in an httpOnly
        # cookie. Require the custom X-Requested-With header as the CSRF
        # defense — cross-origin forms cannot set custom headers, and CORS
        # preflight would block the attempt before any state changes.
        raw_refresh_token = request.cookies.get("refresh_token")
        if raw_refresh_token and request.headers.get("x-requested-with") != "XMLHttpRequest":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cookie-based refresh requires the X-Requested-With header",
            )
    if not raw_refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, expired, or revoked refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    decoded = security.decode_access_token(raw_refresh_token)
    if not decoded or decoded.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, expired, or revoked refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if _is_token_revoked(decoded, db):
        # Reuse of a rotated/revoked refresh token signals possible theft:
        # revoke the whole token family so the attacker's copy dies too (ASVS 10.4.5).
        _revoke_token_family(decoded, db)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, expired, or revoked refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    email = decoded.get("sub")
    user = resolve_user(email, db) if email else None
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive or not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    _revoke_decoded_token(decoded, db)
    new_access_token, new_refresh_token = security.create_token_pair(
        {"sub": user.email, "role": user.role.value, "id": user.id},
        family=decoded.get("fam"),
    )
    db.commit()
    response = JSONResponse({
        "access_token": new_access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer"
    })
    _set_refresh_cookie(response, new_refresh_token)
    return response


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None


@router.post("/logout")
def logout_revoke_tokens(
    request: Request,
    payload: Optional[LogoutRequest] = None,
    db: Session = Depends(database.get_db),
):
    """Revokes current access token and optional refresh token via JTI blacklist."""
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        acc_decoded = security.decode_access_token(auth_header.split(" ")[1].strip())
        _revoke_decoded_token(acc_decoded, db)
    if payload and payload.refresh_token:
        ref_decoded = security.decode_access_token(payload.refresh_token)
        _revoke_decoded_token(ref_decoded, db)
        _revoke_token_family(ref_decoded, db)
    else:
        cookie_token = request.cookies.get("refresh_token")
        if cookie_token:
            ref_decoded = security.decode_access_token(cookie_token)
            _revoke_decoded_token(ref_decoded, db)
            _revoke_token_family(ref_decoded, db)
    db.commit()
    response = JSONResponse({"success": True, "message": "Session tokens revoked cleanly."})
    _clear_refresh_cookie(response)
    return response

class ForgotPasswordRequest(BaseModel):
    identifier: Optional[str] = None  # Email or Roll number
    email: Optional[str] = None

class ResetPasswordRequest(BaseModel):
    identifier: Optional[str] = None
    email: Optional[str] = None
    otp: str
    new_password: str

# Persistent Database-Backed OTP Engine (Models.EmailVerificationOTP)
# Replaces volatile in-memory dicts with persistent PostgreSQL / SQLite storage
def cleanup_expired_otps(db: Session = None):
    if db:
        try:
            now_dt = now_ist_naive()
            db.query(models.EmailVerificationOTP).filter(
                models.EmailVerificationOTP.expires_at < now_dt
            ).delete()
            db.commit()
        except Exception:
            db.rollback()

def send_reset_email(to_email: str, otp: str) -> Tuple[bool, Optional[str]]:
    try:
        try:
            from ..services.email_service import send_system_email
        except (ImportError, ValueError):
            from services.email_service import send_system_email

        target_recipient = to_email.strip().lower() if to_email and "@" in to_email else "delivered@resend.dev"
        html_content = f"""
        <div style="font-family: Arial, sans-serif; padding: 24px; color: #1e293b; max-width: 520px; border: 1px solid #e2e8f0; border-radius: 12px; margin: 20px auto; background-color: #ffffff;">
            <div style="text-align: center; margin-bottom: 20px;">
                <h2 style="color: #2563eb; margin: 0; font-size: 22px;">Smart Attendance Platform</h2>
                <span style="font-size: 12px; color: #64748b; font-weight: bold; text-transform: uppercase; letter-spacing: 1px;">Email Verification</span>
            </div>
            <p style="font-size: 15px; line-height: 1.5; color: #334155;">Hello,</p>
            <p style="font-size: 14px; line-height: 1.6; color: #475569;">
                We received a request to reset the password for your account associated with <strong>{target_recipient}</strong>. Use the 6-digit verification code below to set a new password:
            </p>
            <div style="background-color: #eff6ff; border: 2px dashed #3b82f6; padding: 18px; border-radius: 12px; font-size: 32px; font-weight: 800; letter-spacing: 8px; color: #1d4ed8; text-align: center; margin: 24px 0;">
                {otp}
            </div>
            <p style="font-size: 13px; color: #64748b; line-height: 1.5;">
                ⏱ <strong>This code is valid for 15 minutes.</strong> If you did not initiate this request, you can safely ignore this email.
            </p>
            <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 24px 0;" />
            <p style="font-size: 11px; color: #94a3b8; text-align: center; margin: 0;">
                Smart Attendance • Automated Notification
            </p>
        </div>
        """
        return send_system_email(
            to_email=target_recipient,
            subject="Password Reset Verification Code - Smart Attendance",
            html_content=html_content,
            sender_name="Smart Attendance Security"
        )
    except Exception as exc:
        return False, str(exc)

@router.post("/forgot-password")
@limiter.limit("20/minute")
def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest, 
    db: Session = Depends(database.get_db)
):
    cleanup_expired_otps(db)
    target_id = (payload.identifier or payload.email or "").strip()
    if not target_id:
        raise HTTPException(status_code=400, detail="Email or roll number is required.")

    user = resolve_user(target_id, db)
    if not user:
        raise HTTPException(status_code=404, detail="No account found matching this email or roll number.")

    clean_email = user.email.strip().lower()
    now_dt = now_ist_naive()
    
    # Invalidate previous unverified reset codes for this account
    db.query(models.EmailVerificationOTP).filter(
        models.EmailVerificationOTP.email == clean_email,
        models.EmailVerificationOTP.purpose == "password_reset",
        models.EmailVerificationOTP.is_verified == False  # noqa: E712
    ).delete()

    otp = f"{secrets.randbelow(900000) + 100000}"
    expires_at_dt = now_dt + timedelta(minutes=15)
    
    otp_record = models.EmailVerificationOTP(
        email=clean_email,
        otp_code=otp,
        purpose="password_reset",
        expires_at=expires_at_dt,
        is_verified=False,
        created_at=now_dt
    )
    db.add(otp_record)
    db.commit()
    
    success, err = send_reset_email(user.email, otp)
    
    return {
        "success": True,
        "message": (
            f"Verification code sent to {user.email}. Valid for 15 minutes."
            if success
            else f"Could not deliver reset email to {user.email}. Please retry or contact your administrator."
        ),
        "delivery_status": "sent" if success else "failed",
        "detail": err if not success else None,
        "email": user.email
    }

@router.post("/reset-password")
@limiter.limit("10/minute")
def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    db: Session = Depends(database.get_db)
):
    cleanup_expired_otps(db)
    target_id = (payload.identifier or payload.email or "").strip()
    if not target_id:
        raise HTTPException(status_code=400, detail="Email or roll number is required.")

    user = resolve_user(target_id, db)
    if not user:
        raise HTTPException(status_code=404, detail="User account not found.")

    clean_email = user.email.strip().lower()
    now_dt = now_ist_naive()
    
    # Query database-backed OTP record
    otp_record = db.query(models.EmailVerificationOTP).filter(
        models.EmailVerificationOTP.email == clean_email,
        models.EmailVerificationOTP.purpose == "password_reset",
        models.EmailVerificationOTP.is_verified == False,  # noqa: E712
        models.EmailVerificationOTP.expires_at >= now_dt
    ).order_by(models.EmailVerificationOTP.id.desc()).first()

    if not otp_record or otp_record.otp_code.strip() != payload.otp.strip():
        raise HTTPException(status_code=400, detail="Invalid or expired verification code. Please check and try again.")

    if len(payload.new_password.strip()) < 8:
        raise HTTPException(status_code=400, detail="New password must be at least 8 characters long.")

    user.hashed_password = security.get_password_hash(payload.new_password.strip())
    user.failed_login_attempts = 0
    user.locked_until = None
    otp_record.is_verified = True
    db.commit()
        
    return {
        "success": True,
        "message": "Password successfully reset! You can now log in with your new password."
    }

class ProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None

@router.get("/me")
def read_users_me(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(database.get_db)
):
    user_name = None
    user_dept = None
    if current_user.teacher_profile:
        user_name = current_user.teacher_profile.full_name
        user_dept = current_user.teacher_profile.department
    elif current_user.student_profile:
        user_name = current_user.student_profile.full_name
        user_dept = current_user.student_profile.branch
    else:
        if current_user.role == models.RoleEnum.admin:
            admin_name_row = db.query(models.SystemSetting).filter(models.SystemSetting.key == "admin_name").first()
            user_name = admin_name_row.value if (admin_name_row and admin_name_row.value) else "Administrator"
        else:
            user_name = "Administrator"
        user_dept = "Institutional Administration"
        
    return {
        "id": current_user.id,
        "email": current_user.email,
        "role": current_user.role.value,
        "full_name": user_name,
        "department": user_dept
    }

@router.put("/me")
def update_users_me(
    payload: ProfileUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(database.get_db)
):
    if payload.email:
        new_email = payload.email.strip().lower()
        if new_email != current_user.email.strip().lower():
            existing = db.query(models.User).filter(
                func.lower(models.User.email) == new_email
            ).first()
            if existing and existing.id != current_user.id:
                raise HTTPException(status_code=400, detail="This email is already registered to another account.")
        current_user.email = new_email
        
    if payload.full_name:
        clean_name = payload.full_name.strip()
        if current_user.role == models.RoleEnum.admin:
            adm_setting = db.query(models.SystemSetting).filter(models.SystemSetting.key == "admin_name").first()
            if adm_setting:
                adm_setting.value = clean_name
            else:
                db.add(models.SystemSetting(key="admin_name", value=clean_name))
        if current_user.teacher_profile:
            current_user.teacher_profile.full_name = clean_name
        elif current_user.student_profile:
            current_user.student_profile.full_name = clean_name
        elif current_user.role == models.RoleEnum.admin:
            # Create or update teacher profile for admin
            tp = models.TeacherProfile(
                user_id=current_user.id,
                full_name=clean_name,
                department="Institutional Administration"
            )
            db.add(tp)
            
    db.commit()
    return {"success": True, "message": "Profile updated successfully.", "full_name": payload.full_name}


# ---------------------------------------------------------------------------
# Strict Email Verification & OTP Onboarding Flow
# ---------------------------------------------------------------------------
@router.post("/send-otp")
@limiter.limit("20/minute")
def send_verification_otp(
    request: Request,
    payload: SendOTPRequest,
    db: Session = Depends(database.get_db)
):
    """
    Sends a 6-digit cryptographic OTP to a real institutional or personal email.
    Guarantees no fake accounts can register without actual mailbox verification.
    """
    clean_email = payload.email.strip().lower()
    email_regex = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    if not re.match(email_regex, clean_email):
        raise HTTPException(status_code=400, detail="Please provide a valid email address.")

    cleanup_expired_otps(db)
    # Only allow recognized non-privileged OTP purposes
    req_purpose = (payload.purpose or "registration").strip().lower()
    if req_purpose not in ("registration", "password_reset", "email_verification"):
        req_purpose = "registration"

    # Generate 6-digit secure numeric code
    otp_code = str(secrets.randbelow(900000) + 100000)
    expiry = now_ist_naive() + timedelta(minutes=10)

    # Invalidate previous unverified OTPs for this email & purpose
    db.query(models.EmailVerificationOTP).filter(
        models.EmailVerificationOTP.email == clean_email,
        models.EmailVerificationOTP.purpose == req_purpose,
        models.EmailVerificationOTP.is_verified == False  # noqa: E712
    ).delete()

    otp_record = models.EmailVerificationOTP(
        email=clean_email,
        otp_code=otp_code,
        purpose=req_purpose,
        expires_at=expiry,
        is_verified=False
    )
    db.add(otp_record)
    db.commit()

    # Dispatch via Email Service
    from services.email_service import send_system_email
    email_html = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 520px; margin: 0 auto; padding: 32px 24px; background: #ffffff; border-radius: 20px; border: 1px solid #e5e7eb;">
        <div style="text-align: center; margin-bottom: 24px;">
            <div style="display: inline-block; padding: 10px 18px; background: #ecfdf5; border: 1px solid #a7f3d0; border-radius: 9999px; color: #065f46; font-size: 13px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em;">
                Verify Your Email
            </div>
            <h2 style="color: #111827; font-size: 22px; font-weight: 800; margin: 16px 0 8px 0;">Verify Your Email Address</h2>
            <p style="color: #6b7280; font-size: 14px; margin: 0;">Use the single-use passcode below to complete your registration or password setup.</p>
        </div>
        <div style="background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 16px; padding: 24px; text-align: center; margin-bottom: 24px;">
            <span style="font-family: 'SF Mono', Consolas, Monaco, monospace; font-size: 36px; font-weight: 900; letter-spacing: 0.25em; color: #047857; display: inline-block; padding-left: 0.25em;">
                {otp_code}
            </span>
            <div style="color: #9ca3af; font-size: 12px; margin-top: 10px;">Valid for 10 minutes. Never share this code with anyone.</div>
        </div>
        <div style="border-top: 1px solid #f3f4f6; padding-top: 20px; text-align: center; color: #9ca3af; font-size: 12px;">
            Smart Attendance - Automated Notification
        </div>
    </div>
    """
    success, err = send_system_email(
        to_email=clean_email,
        subject="Your Smart Attendance verification code",
        html_content=email_html
    )

    resp_data = {
        "success": True,
        "message": f"Verification code sent to {clean_email}. Valid for 10 minutes.",
        "delivery_status": "sent" if success else "sandbox_notice",
        "detail": err if not success else None
    }
    # SECURITY: Only expose the OTP in the response when explicitly running in a
    # development/test environment. Never leak it in production, even if email
    # delivery fails (that would allow account takeover by whoever called send-otp).
    is_development = os.getenv("ENVIRONMENT", "production").lower() in ("development", "dev", "local", "test")
    if is_development:
        resp_data["otp"] = otp_code
        resp_data["hint"] = f"Development / Testing active. Passcode: {otp_code}"
    elif not success:
        # Production + delivery failure: do not reveal the code.
        resp_data["message"] = (
            f"Verification code could not be delivered to {clean_email}. "
            "Please retry or contact your administrator."
        )
    return resp_data

@router.post("/verify-otp-and-set-password")
@limiter.limit("10/minute")
def verify_otp_and_set_password(
    request: Request,
    payload: VerifyOTPRequest,
    db: Session = Depends(database.get_db)
):
    """
    Verifies the email OTP, creates/activates the verified account, and sets the secure password.
    Blocks any fake unverified registrations.
    """
    cleanup_expired_otps(db)
    clean_email = payload.email.strip().lower()
    clean_otp = payload.otp.strip()

    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long.")

    # 1. Look up valid unverified registration OTP (must match registration purpose)
    otp_record = db.query(models.EmailVerificationOTP).filter(
        models.EmailVerificationOTP.email == clean_email,
        models.EmailVerificationOTP.otp_code == clean_otp,
        models.EmailVerificationOTP.purpose.in_(("registration", "email_verification")),
        models.EmailVerificationOTP.is_verified == False,  # noqa: E712
        models.EmailVerificationOTP.expires_at >= now_ist_naive()
    ).order_by(models.EmailVerificationOTP.id.desc()).first()

    if not otp_record:
        raise HTTPException(status_code=400, detail="Invalid, expired, or already used verification code. Please request a new OTP.")

    # 2. Mark OTP as verified
    otp_record.is_verified = True

    # 3. SECURITY: Public OTP self-registration is strictly limited to student accounts.
    # Staff/HOD/Admin accounts must never be self-provisioned via public OTP.
    user = db.query(models.User).filter(func.lower(models.User.email) == clean_email).first()
    hashed = security.get_password_hash(payload.password)

    if user:
        user.hashed_password = hashed
        user.is_verified = True
        user.is_active = True
        user.failed_login_attempts = 0
        user.locked_until = None
    else:
        requested_role = (payload.role or "student").strip().lower()
        if requested_role in ("admin", "hod", "teacher"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Privileged roles (Admin/HOD/Teacher) cannot be self-registered via public OTP.",
            )
        user = models.User(
            email=clean_email,
            hashed_password=hashed,
            role=models.RoleEnum.student,
            is_active=True,
            is_verified=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # 4. Link Student Profile ONLY if user is a student
    if user.role == models.RoleEnum.student:
        roll = (payload.roll_number or clean_email.split("@")[0]).strip().upper()
        st_prof = db.query(models.StudentProfile).filter(models.StudentProfile.user_id == user.id).first()
        if not st_prof:
            st_prof = db.query(models.StudentProfile).filter(func.upper(func.trim(models.StudentProfile.roll_number)) == roll).first()
            if not st_prof:
                st_prof = models.StudentProfile(
                    user_id=user.id,
                    full_name=payload.full_name or clean_email.split("@")[0].title(),
                    roll_number=roll,
                    branch=payload.branch or "CSE",
                    semester=payload.semester or 1,
                    section=(payload.section or "A").upper()
                )
                db.add(st_prof)
        else:
            if payload.full_name:
                st_prof.full_name = payload.full_name
            if payload.branch:
                st_prof.branch = payload.branch

    # 5. Audit Log
    audit = models.AuditLog(
        user_id=user.id,
        action=f"User {clean_email} completed email OTP verification and configured password.",
        timestamp=now_ist_naive()
    )
    db.add(audit)
    db.commit()

    # 6. Issue immediate login access + refresh tokens with standard id claim
    access_token, refresh_token = security.create_token_pair(
        {"sub": user.email, "role": user.role.value, "id": user.id}
    )

    response = JSONResponse({
        "success": True,
        "message": "Email verified! Your account is ready.",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role.value,
            "is_verified": user.is_verified
        }
    })
    _set_refresh_cookie(response, refresh_token)
    return response
