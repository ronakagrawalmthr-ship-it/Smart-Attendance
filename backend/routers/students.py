import os
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status, Request
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional
from datetime import datetime
import secrets

try:
    from .. import models, schemas, database
    from ..services.biometrics import process_student_selfie, compress_selfie_thumbnail
    from ..limiter import limiter
except (ImportError, ValueError):
    import models, schemas, database
    from services.biometrics import process_student_selfie, compress_selfie_thumbnail
    try:
        from limiter import limiter
    except (ImportError, ValueError):
        from slowapi import Limiter
        from slowapi.util import get_remote_address
        limiter = Limiter(key_func=get_remote_address)
from .auth import get_current_user

router = APIRouter(
    prefix="/students",
    tags=["Student Onboarding"]
)

try:
    from .. import security
    from ..time_utils import now_ist_naive
except (ImportError, ValueError):
    import security
    try:
        from time_utils import now_ist_naive
    except (ImportError, ValueError):
        from datetime import timezone, timedelta
        _IST = timezone(timedelta(hours=5, minutes=30))
        def now_ist_naive(): return datetime.now(_IST).replace(tzinfo=None)

@router.post("/register", response_model=schemas.StudentProfile)
@limiter.limit("10/minute")
async def register_student(
    request: Request,
    full_name: str = Form(...),
    roll_number: str = Form(...),
    branch: str = Form(...),
    semester: int = Form(...),
    section: str = Form(...),
    email: Optional[str] = Form(None),
    password: Optional[str] = Form(None),
    parent_email: Optional[str] = Form(None),
    phone: Optional[str] = Form(None),
    otp: Optional[str] = Form(None),
    biometric_consent: Optional[bool] = Form(False),
    selfie: Optional[UploadFile] = File(None),
    db: Session = Depends(database.get_db)
):
    """
    Onboards a new student directly into institutional SQLite/PostgreSQL DB.
    Captures student profile, records explicit DPDP biometric consent,
    and stores 128-d face vectors encrypted with AES-256 authenticated encryption.
    """
    clean_roll = roll_number.strip().upper()
    clean_name = full_name.strip()
    clean_branch = branch.strip()
    clean_section = section.strip().upper()
    clean_email = email.strip().lower() if (email and email.strip()) else f"{clean_roll.lower()}@student.university.edu"
    generated_password = None
    if password and password.strip():
        clean_pwd = password.strip()
    else:
        env_pwd = os.getenv("DEFAULT_STUDENT_PASSWORD", "").strip()
        if env_pwd:
            clean_pwd = env_pwd
        else:
            # No predictable default: generate a strong random password and surface it
            # once so the operator/student can set it on first login.
            import secrets as _secrets
            clean_pwd = "Stu@" + _secrets.token_urlsafe(12)
            generated_password = clean_pwd
    if len(clean_pwd) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long."
        )
    if semester < 1 or semester > 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Semester must be between 1 and 12."
        )
    clean_parent_email = parent_email.strip().lower() if (parent_email and parent_email.strip()) else None
    clean_phone = phone.strip() if (phone and phone.strip()) else None

    # 0. Strict Email OTP Verification: Ensure no fake accounts or emails
    if email and email.strip():
        # Check if email OTP was sent and verify it
        if otp and otp.strip():
            matched_otp = db.query(models.EmailVerificationOTP).filter(
                models.EmailVerificationOTP.email == clean_email,
                models.EmailVerificationOTP.otp_code == otp.strip()
            ).order_by(models.EmailVerificationOTP.id.desc()).first()
            if not matched_otp:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid verification code (OTP). Please check your email inbox and enter the 6-digit code."
                )
            if matched_otp.expires_at < now_ist_naive():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Verification code (OTP) has expired. Please request a new OTP."
                )
            matched_otp.is_verified = True
            db.commit()
        else:
            already_verified = db.query(models.EmailVerificationOTP).filter(
                models.EmailVerificationOTP.email == clean_email,
                models.EmailVerificationOTP.is_verified == True
            ).first()
            if not already_verified:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Email verification required. Please request an OTP for '{clean_email}' to verify your identity."
                )

    # 1. Strict Duplicate Check: Roll number must be unique in institutional database
    existing_student = db.query(models.StudentProfile).filter(
        func.upper(func.trim(models.StudentProfile.roll_number)) == clean_roll
    ).first()
    if existing_student:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"This roll number '{clean_roll}' is already registered in the institutional database. If you already have an account, please sign in or contact your department administrator."
        )

    # 2. Extract Biometric Vector, Validate Quality & Apply AES-256 Field Encryption BEFORE creating User row
    photo_thumbnail_b64 = None
    encrypted_face_encoding = None
    consent_given = bool(biometric_consent or (selfie is not None and selfie.filename))

    if selfie is not None and hasattr(selfie, 'filename') and selfie.filename:
        try:
            face_encoding_json = await process_student_selfie(selfie)
            if face_encoding_json:
                # Encrypt vector before persisting to DB (DPDP Act 2023 compliance)
                encrypted_face_encoding = security.encrypt_biometric_vector(face_encoding_json)
        except HTTPException:
            raise
        except Exception:
            pass

        try:
            await selfie.seek(0)
            selfie_bytes = await selfie.read()
            photo_thumbnail_b64 = compress_selfie_thumbnail(selfie_bytes) or None
        except Exception:
            pass

    # 3. Strict User Uniqueness Check: Prevent account takeover / overwriting Admin, HOD, Teacher, or existing student passwords
    user_id = None
    existing_user = db.query(models.User).filter(
        (func.lower(func.trim(models.User.email)) == clean_email) |
        (func.lower(func.trim(models.User.email)) == f"{clean_roll.lower()}@student.university.edu")
    ).first()
    if existing_user:
        if existing_user.role != models.RoleEnum.student:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email belongs to an existing faculty or administrative account and cannot be registered as a student."
            )
        existing_profile = db.query(models.StudentProfile).filter(models.StudentProfile.user_id == existing_user.id).first()
        if existing_profile:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"This roll number '{clean_roll}' or email '{clean_email}' is already registered in the institutional database."
            )
        if not (email and email.strip()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"An account for '{clean_roll}' already exists. Please sign in or verify your email via OTP."
            )
        existing_user.hashed_password = security.get_password_hash(clean_pwd)
        existing_user.email = clean_email
        user_id = existing_user.id
        db.flush()
    else:
        new_user = models.User(
            email=clean_email,
            hashed_password=security.get_password_hash(clean_pwd),
            role=models.RoleEnum.student,
            is_active=True
        )
        db.add(new_user)
        db.flush()
        user_id = new_user.id

    # 4. Direct Database creation - auto-categorized by department, semester, section
    new_student = models.StudentProfile(
        user_id=user_id,
        full_name=clean_name,
        roll_number=clean_roll,
        branch=clean_branch,
        semester=int(semester),
        section=clean_section,
        face_encoding=encrypted_face_encoding,
        biometric_consent=consent_given,
        consent_timestamp=now_ist_naive() if consent_given else None,
        photo_thumbnail=photo_thumbnail_b64,
        parent_email=clean_parent_email,
        phone=clean_phone,
    )

    db.add(new_student)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not complete registration for '{clean_roll}'. Account or roll number may already exist."
        )
    db.refresh(new_student)

    # If a strong random password was auto-generated (no password supplied and no
    # DEFAULT_STUDENT_PASSWORD configured), surface it once so the operator/student
    # can log in, then change it. Never use a predictable default password.
    if generated_password:
        return JSONResponse(
            content=jsonable_encoder(schemas.StudentProfile.model_validate(new_student)),
            headers={"X-Generated-Password": generated_password}
        )

    return new_student
