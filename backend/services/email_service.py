import json
import logging
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional, List, Union, Tuple, Dict, Any
from pathlib import Path

logger = logging.getLogger("smart_attendance.email")


def _mask_secret(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 6:
        return "••••"
    return f"{val[:3]}••••{val[-4:]}"


def _read_db_email_config(db=None) -> Dict[str, str]:
    """Reads optional DB-stored SMTP/Resend config saved via Admin Portal Settings."""
    close_db = False
    try:
        if db is None:
            try:
                from ..database import SessionLocal
            except (ImportError, ValueError):
                from database import SessionLocal
            db = SessionLocal()
            close_db = True
        try:
            from ..models import SystemSetting
        except (ImportError, ValueError):
            from models import SystemSetting
        row = db.query(SystemSetting).filter(SystemSetting.key == "email_delivery_config").first()
        if row and row.value:
            parsed = json.loads(row.value)
            if isinstance(parsed, dict):
                return {str(k): str(v or "").strip() for k, v in parsed.items()}
    except Exception:
        pass
    finally:
        if close_db and db is not None:
            try:
                db.close()
            except Exception:
                pass
    return {}


def _resolve_email_credentials(db=None) -> Dict[str, str]:
    db_cfg = _read_db_email_config(db)
    return {
        "smtp_user": (os.environ.get("SMTP_USER") or db_cfg.get("smtp_user") or "").strip(),
        "smtp_password": (os.environ.get("SMTP_PASSWORD") or db_cfg.get("smtp_password") or "").strip(),
        "smtp_host": (os.environ.get("SMTP_HOST") or db_cfg.get("smtp_host") or "smtp.gmail.com").strip(),
        "smtp_port": (os.environ.get("SMTP_PORT") or db_cfg.get("smtp_port") or "465").strip(),
        "resend_api_key": (os.environ.get("RESEND_API_KEY") or db_cfg.get("resend_api_key") or "").strip(),
        "resend_from_email": (os.environ.get("RESEND_FROM_EMAIL") or db_cfg.get("resend_from_email") or "onboarding@resend.dev").strip(),
    }


def get_email_provider_status(db=None) -> Dict[str, Any]:
    creds = _resolve_email_credentials(db)
    smtp_ok = bool(creds["smtp_user"] and creds["smtp_password"])
    resend_key = creds["resend_api_key"]
    resend_ok = bool(resend_key and resend_key != "re_mock_key_for_dev")
    return {
        "smtp_configured": smtp_ok,
        "smtp_user": creds["smtp_user"],
        "smtp_password_preview": _mask_secret(creds["smtp_password"]) if creds["smtp_password"] else "",
        "smtp_host": creds["smtp_host"],
        "smtp_port": creds["smtp_port"],
        "resend_configured": resend_ok,
        "resend_preview": _mask_secret(resend_key) if resend_ok else "",
        "resend_from_email": creds["resend_from_email"],
        "any_email_configured": smtp_ok or resend_ok,
    }

try:
    from dotenv import load_dotenv
    # Load backend/.env explicitly
    user_env = Path.home() / ".smart_attendance" / ".env"
    if user_env.exists():
        load_dotenv(user_env, override=False)
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path)
    else:
        load_dotenv()
except ImportError:
    pass

try:
    import resend
except ImportError:
    resend = None

def send_system_email(
    to_email: Union[str, List[str]],
    subject: str,
    html_content: str,
    sender_name: str = "Smart Attendance System"
) -> Tuple[bool, Optional[str]]:
    """
    Centralized email delivery engine supporting:
    1. Resend API (via RESEND_API_KEY)
    2. SMTP Fallback (e.g. Gmail App Password via SMTP_USER & SMTP_PASSWORD in .env)
    
    Returns (success: bool, error_message: Optional[str]).
    """
    recipients = [to_email] if isinstance(to_email, str) else to_email
    recipients = [e.strip().lower() for e in recipients if e and "@" in e]

    if not recipients:
        return False, "No valid recipient email address provided."

    creds = _resolve_email_credentials()

    # 1. Primary: Standard SMTP (e.g., Gmail SMTP with App Password)
    smtp_user = creds["smtp_user"]
    smtp_pass = creds["smtp_password"]
    if smtp_user and smtp_pass:
        try:
            clean_pass = smtp_pass.replace(" ", "").strip()
            smtp_host = creds["smtp_host"] or "smtp.gmail.com"
            smtp_port = int(creds["smtp_port"] or 465)
            
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{sender_name} <{smtp_user}>"
            msg["To"] = ", ".join(recipients)
            msg.attach(MIMEText(html_content, "html"))

            with (smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12) if smtp_port == 465 else smtplib.SMTP(smtp_host, smtp_port, timeout=12)) as server:
                if smtp_port != 465:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                server.login(smtp_user, clean_pass)
                server.sendmail(smtp_user, recipients, msg.as_string())

            logger.info("Email dispatched to %s via %s", recipients, smtp_host)
            return True, None
        except Exception as e:
            smtp_err = str(e)
            logger.warning("Email dispatch to %s failed via SMTP: %s", recipients, smtp_err)
            # Fall through to Resend fallback
    else:
        smtp_err = None

    # 2. Fallback: Resend API
    resend_key = creds["resend_api_key"]
    resend_err = None
    if resend and resend_key and resend_key != "re_mock_key_for_dev":
        try:
            resend.api_key = resend_key
            from_addr = (creds["resend_from_email"] or "onboarding@resend.dev").strip()
            from_sender = f"{sender_name} <{from_addr}>"
            
            for recipient in recipients:
                resend.Emails.send({
                    "from": from_sender,
                    "to": recipient,
                    "subject": subject,
                    "html": html_content
                })
            logger.info("Email dispatched to %s via Resend | Subject: %s", recipients, subject)
            return True, None
        except Exception as e:
            resend_err = str(e)
            if "only send testing emails to your own email address" in resend_err.lower():
                resend_err = f"{resend_err} (Verify a custom domain in Resend or configure Gmail SMTP App Password.)"
            logger.warning("Email dispatch to %s failed via Resend: %s", recipients, resend_err)

    # Return actual downstream failure details rather than a hardcoded sandbox string
    if resend_err:
        return False, f"Email delivery failed via Resend: {resend_err}"
    if smtp_err:
        return False, f"Email delivery failed via SMTP: {smtp_err}"
    if resend_key and resend_key != "re_mock_key_for_dev":
        return False, "Resend SDK is not installed or unavailable."
    
    return False, "No email provider configured (set SMTP_USER/SMTP_PASSWORD or RESEND_API_KEY in Render Environment or Admin Portal Settings)."
