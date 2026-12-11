from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
import logging
import os
import secrets
import uuid
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger("smart_attendance.security")

env_path = Path(__file__).resolve().parent / ".env"
user_env = Path.home() / ".smart_attendance" / ".env"
if user_env.exists():
    load_dotenv(user_env, override=False)
if env_path.exists():
    load_dotenv(dotenv_path=env_path, override=False)
load_dotenv(override=False)

# High-entropy 256-bit cryptographic secret key
INSECURE_SECRETS = {
    "a_very_secret_key_for_development",
    "super_secret_enterprise_jwt_key_2026",
    "secret",
    "changeme",
    "default_jwt_secret",
}

def resolve_secret_key(raw_key: Optional[str] = None) -> str:
    candidate = raw_key if raw_key is not None else os.getenv("SECRET_KEY")
    if not candidate or len(candidate.strip()) < 32 or candidate.strip().lower() in INSECURE_SECRETS:
        return secrets.token_hex(32)
    return candidate.strip()

get_secret_key = resolve_secret_key

raw_secret = os.getenv("SECRET_KEY")
SECRET_KEY = resolve_secret_key(raw_secret)
# Zero import-time side-effects: Do not modify .env on disk at runtime

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))  # 2 Hours strict token expiration
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))      # 7 Days refresh token lifespan

# Password hashing via pwdlib: Argon2id for new hashes, legacy bcrypt hashes
# still verify (and upgrade transparently on login via verify_and_update).
# passlib is unmaintained upstream; it remains only as a last-resort fallback
# for environments where pwdlib is not installed yet.
try:
    from pwdlib import PasswordHash as _PwdlibPasswordHash
    from pwdlib.hashers.argon2 import Argon2Hasher as _Argon2Hasher
    from pwdlib.hashers.bcrypt import BcryptHasher as _BcryptHasher

    _password_hash_ctx = _PwdlibPasswordHash((_Argon2Hasher(), _BcryptHasher()))
    _legacy_pwd_context = None
except Exception:  # pragma: no cover - environment without pwdlib
    _password_hash_ctx = None
    try:
        from passlib.context import CryptContext

        _legacy_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    except Exception:
        _legacy_pwd_context = None

pwd_context = _password_hash_ctx or _legacy_pwd_context

def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not plain_password or not hashed_password:
        return False
    try:
        if _password_hash_ctx is not None:
            return _password_hash_ctx.verify(plain_password, hashed_password)
        if _legacy_pwd_context is not None:
            return _legacy_pwd_context.verify(plain_password, hashed_password)
    except Exception:
        return False
    return False

def verify_password_and_update(plain_password: str, hashed_password: str):
    """Verify credentials; return (valid, new_hash_or_None).

    When the stored hash uses a legacy scheme (bcrypt), a fresh Argon2id hash
    is returned so callers can upgrade the stored credential on login.
    """
    if not plain_password or not hashed_password:
        return False, None
    try:
        if _password_hash_ctx is not None:
            valid, new_hash = _password_hash_ctx.verify_and_update(plain_password, hashed_password)
            return bool(valid), new_hash
        if _legacy_pwd_context is not None:
            return bool(_legacy_pwd_context.verify(plain_password, hashed_password)), None
    except Exception:
        return False, None
    return False, None

def get_password_hash(password: str) -> str:
    if _password_hash_ctx is not None:
        return _password_hash_ctx.hash(password)
    if _legacy_pwd_context is not None:
        return _legacy_pwd_context.hash(password)
    raise RuntimeError("No password hasher available; install pwdlib[argon2,bcrypt].")

JWT_ISSUER = "smart-attendance-api"
JWT_AUDIENCE = "smart-attendance-clients"

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "type": "access", "jti": str(uuid.uuid4()), "iss": JWT_ISSUER, "aud": JWT_AUDIENCE})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def create_refresh_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh", "jti": str(uuid.uuid4()), "iss": JWT_ISSUER, "aud": JWT_AUDIENCE})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def create_token_pair(data: dict, family: Optional[str] = None):
    """Issue an access+refresh pair sharing one token-family id (`fam`).

    Fresh logins pass no family (a new uuid is generated); refresh rotation
    passes the consumed token's family so reuse of an already-rotated
    refresh token can revoke the entire family (OWASP ASVS 10.4.5).
    """
    fam = family or uuid.uuid4().hex
    claims = {**data, "fam": fam}
    return create_access_token(dict(claims)), create_refresh_token(dict(claims))

def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["exp", "sub", "iss", "aud"]},
        )
    except Exception:
        return None



# ==============================================================================
# BIOMETRIC FIELD-LEVEL ENCRYPTION (DPDP ACT 2023 COMPLIANCE)
# ==============================================================================
import base64
import hashlib

try:
    from cryptography.fernet import Fernet, MultiFernet
except ImportError:
    Fernet = None
    MultiFernet = None

def _get_biometric_cipher():
    if Fernet is None:
        return None
    keys = []
    # BIOMETRIC_ENCRYPTION_KEY may hold a comma-separated rotation list:
    # the first key encrypts new vectors, all keys can decrypt (MultiFernet).
    custom_keys = os.getenv("BIOMETRIC_ENCRYPTION_KEY")
    if custom_keys and custom_keys.strip():
        for part in custom_keys.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                keys.append(Fernet(part.encode()))
            except Exception:
                logger.warning("BIOMETRIC_ENCRYPTION_KEY contains an invalid entry; skipping it for biometric cipher.")
    # Deterministic SECRET_KEY-derived key stays last so vectors encrypted
    # before a custom key was configured remain decryptable after rotation.
    derived = hashlib.sha256(SECRET_KEY.encode()).digest()
    keys.append(Fernet(base64.urlsafe_b64encode(derived)))
    return MultiFernet(keys)


_get_cipher = _get_biometric_cipher

_biometric_cipher_instance = None

def get_biometric_cipher():
    global _biometric_cipher_instance
    if _biometric_cipher_instance is None:
        _biometric_cipher_instance = _get_biometric_cipher()
    return _biometric_cipher_instance

def encrypt_biometric_vector(raw_json: Optional[str]) -> Optional[str]:
    """
    Encrypts raw 128-d face embedding JSON using AES-128-CBC + HMAC (Fernet).
    Fails closed so sensitive biometric templates are never stored in plaintext.
    """
    if not raw_json or not isinstance(raw_json, str):
        return raw_json
    cipher = get_biometric_cipher()
    if cipher is None:
        raise RuntimeError(
            "Biometric encryption cipher is unavailable (cryptography.fernet missing). "
            "Refusing to persist plaintext biometric vector."
        )
    try:
        encrypted_bytes = cipher.encrypt(raw_json.strip().encode('utf-8'))
        return f"enc:{encrypted_bytes.decode('utf-8')}"
    except Exception as e:
        logger.error("Biometric encryption error (fail-closed): %s", e)
        raise RuntimeError("Biometric encryption failed; refusing plaintext fallback.") from e

def decrypt_biometric_vector(stored_data: Optional[str]) -> Optional[str]:
    """
    Decrypts encrypted biometric vector string back to raw JSON array string.
    Gracefully handles legacy unencrypted vectors (backward compatibility).
    """
    if not stored_data or not isinstance(stored_data, str):
        return stored_data
    stored_str = stored_data.strip()
    if stored_str.startswith("enc:"):
        token = stored_str[4:].encode('utf-8')
        try:
            cipher = get_biometric_cipher()
            if cipher is None:
                return stored_data
            decrypted_bytes = cipher.decrypt(token)
            return decrypted_bytes.decode('utf-8')
        except Exception as e:
            import logging
            logging.error(f"[SECURITY CRITICAL] Biometric decryption failure: {e}", exc_info=True)
            return None
    # Legacy unencrypted vector string (e.g. starts with '[')
    return stored_str
