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


def _decrypt_email_secret(val: str) -> str:
    clean = (val or "").strip()
    if not clean.startswith("enc:"):
        return clean
    try:
        try:
            from ..security import _get_cipher
        except (ImportError, ValueError):
            from security import _get_cipher
        cipher = _get_cipher()
        if cipher:
            return cipher.decrypt(clean[4:].encode("utf-8")).decode("utf-8")
    except Exception:
        pass
    return ""


def _is_safe_webhook_url(url: str) -> bool:
    try:
        import ipaddress
        from urllib.parse import urlparse
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host in ("localhost", "127.0.0.1", "::1"):
            return False
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        except ValueError:
            pass
        return True
    except Exception:
        return False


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
                return {str(k): _decrypt_email_secret(str(v or "")) for k, v in parsed.items()}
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
    smtp_user = (os.environ.get("SMTP_USER") or db_cfg.get("smtp_user") or "").strip()
    return {
        "smtp_user": smtp_user,
        "smtp_password": (os.environ.get("SMTP_PASSWORD") or db_cfg.get("smtp_password") or "").strip(),
        "smtp_host": (os.environ.get("SMTP_HOST") or db_cfg.get("smtp_host") or "smtp.gmail.com").strip(),
        "smtp_port": (os.environ.get("SMTP_PORT") or db_cfg.get("smtp_port") or "465").strip(),
        "brevo_api_key": (os.environ.get("BREVO_API_KEY") or db_cfg.get("brevo_api_key") or "").strip(),
        "brevo_sender_email": (os.environ.get("BREVO_SENDER_EMAIL") or db_cfg.get("brevo_sender_email") or smtp_user).strip(),
        "email_webhook_url": (os.environ.get("EMAIL_WEBHOOK_URL") or db_cfg.get("email_webhook_url") or "").strip(),
        "email_webhook_secret": (os.environ.get("EMAIL_WEBHOOK_SECRET") or db_cfg.get("email_webhook_secret") or "").strip(),
        "resend_api_key": (os.environ.get("RESEND_API_KEY") or db_cfg.get("resend_api_key") or "").strip(),
        "resend_from_email": (os.environ.get("RESEND_FROM_EMAIL") or db_cfg.get("resend_from_email") or "onboarding@resend.dev").strip(),
    }


def get_email_provider_status(db=None) -> Dict[str, Any]:
    creds = _resolve_email_credentials(db)
    smtp_ok = bool(creds["smtp_user"] and creds["smtp_password"])
    brevo_ok = bool(creds["brevo_api_key"])
    webhook_ok = bool(creds["email_webhook_url"])
    resend_key = creds["resend_api_key"]
    resend_ok = bool(resend_key and resend_key != "re_mock_key_for_dev")
    return {
        "smtp_configured": smtp_ok,
        "smtp_user": creds["smtp_user"],
        "smtp_password_preview": _mask_secret(creds["smtp_password"]) if creds["smtp_password"] else "",
        "smtp_host": creds["smtp_host"],
        "smtp_port": creds["smtp_port"],
        "brevo_configured": brevo_ok,
        "brevo_preview": _mask_secret(creds["brevo_api_key"]) if brevo_ok else "",
        "brevo_sender_email": creds["brevo_sender_email"],
        "webhook_configured": webhook_ok,
        "resend_configured": resend_ok,
        "resend_preview": _mask_secret(resend_key) if resend_ok else "",
        "resend_from_email": creds["resend_from_email"],
        "any_email_configured": smtp_ok or brevo_ok or webhook_ok or resend_ok,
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

try:
    import httpx
except ImportError:
    httpx = None

def send_system_email(
    to_email: Union[str, List[str]],
    subject: str,
    html_content: str,
    sender_name: str = "Smart Attendance System",
    db=None,
) -> Tuple[bool, Optional[str]]:
    """
    Centralized email delivery engine supporting HTTPS (port 443) and SMTP:
    1. Brevo HTTP API (BREVO_API_KEY - works on Render Free Tier)
    2. HTTPS Email Webhook / Google Apps Script (EMAIL_WEBHOOK_URL - port 443)
    3. Resend HTTP API (RESEND_API_KEY - port 443)
    4. Standard SMTP (SMTP_USER & SMTP_PASSWORD - blocked on Render Free Tier, works locally/VPS)

    Returns (success: bool, error_message: Optional[str]).
    """
    recipients = [to_email] if isinstance(to_email, str) else to_email
    recipients = [e.strip().lower() for e in recipients if e and "@" in e]

    if not recipients:
        return False, "No valid recipient email address provided."

    creds = _resolve_email_credentials(db=db)
    errors: List[str] = []

    # 1. Brevo HTTP API (port 443 - works on Render Free Tier without custom domain)
    if creds["brevo_api_key"] and creds["brevo_sender_email"] and httpx:
        try:
            r = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": creds["brevo_api_key"],
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "sender": {"name": sender_name, "email": creds["brevo_sender_email"]},
                    "to": [{"email": e} for e in recipients],
                    "subject": subject,
                    "htmlContent": html_content,
                },
                timeout=12.0,
            )
            if 200 <= r.status_code < 300:
                logger.info("Email dispatched to %d recipient(s) via Brevo HTTPS API", len(recipients))
                return True, None
            errors.append(f"Brevo API ({r.status_code}): {r.text[:180]}")
        except Exception as e:
            errors.append(f"Brevo API error: {e}")

    # 2. HTTPS Email Webhook / Google Apps Script relay (port 443)
    if creds["email_webhook_url"] and httpx:
        if not _is_safe_webhook_url(creds["email_webhook_url"]):
            errors.append("Webhook error: Only public HTTPS webhook URLs are allowed.")
        else:
            try:
                import hashlib
                import hmac
                import re as _re
                plain_text = _re.sub(r"\s+", " ", _re.sub(r"<[^>]+>", " ", html_content)).strip()
                payload = {
                    "to": ", ".join(recipients),
                    "recipients": recipients,
                    "subject": subject,
                    "html": html_content,
                    "text": plain_text,
                    "sender_name": sender_name,
                }
                req_headers = {"Content-Type": "application/json"}
                if creds["email_webhook_secret"]:
                    payload["secret"] = creds["email_webhook_secret"]
                    body_bytes = json.dumps(payload, sort_keys=True).encode("utf-8")
                    sig = hmac.new(creds["email_webhook_secret"].encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
                    req_headers["X-Webhook-Signature"] = sig
                r = httpx.post(
                    creds["email_webhook_url"],
                    json=payload,
                    headers=req_headers,
                    follow_redirects=False,
                    timeout=15.0,
                )
                if 200 <= r.status_code < 300:
                    try:
                        j = r.json()
                        if isinstance(j, dict) and j.get("ok") is True:
                            logger.info("Email dispatched to %d recipient(s) via HTTPS Webhook", len(recipients))
                            return True, None
                        errors.append(f"Webhook error: {j.get('error') if isinstance(j, dict) else r.text[:150]}")
                    except Exception:
                        errors.append(f"Webhook returned non-JSON response: {r.text[:150]}")
                else:
                    errors.append(f"Webhook ({r.status_code}): {r.text[:150]}")
            except Exception as e:
                errors.append(f"Webhook error: {e}")

    # 3. Resend HTTP API (port 443) — track unsent subset so partial failure never double-sends
    pending_recipients = list(recipients)
    resend_key = creds["resend_api_key"]
    if resend and resend_key and resend_key != "re_mock_key_for_dev":
        resend.api_key = resend_key
        from_addr = (creds["resend_from_email"] or "onboarding@resend.dev").strip()
        from_sender = f"{sender_name} <{from_addr}>"
        failed_resend: List[str] = []
        for recipient in pending_recipients:
            try:
                resend.Emails.send({
                    "from": from_sender,
                    "to": recipient,
                    "subject": subject,
                    "html": html_content
                })
            except Exception as e:
                failed_resend.append(recipient)
                resend_err = str(e)
                if "only send testing emails to your own email address" in resend_err.lower():
                    resend_err = f"{resend_err} (Verify a custom domain in Resend, or use Brevo / Google Apps Script webhook over HTTPS.)"
                logger.warning("Resend delivery failure for 1 recipient: %s", resend_err)
                if f"Resend: {resend_err}" not in errors:
                    errors.append(f"Resend: {resend_err}")
        if not failed_resend:
            logger.info("Email dispatched to %d recipient(s) via Resend", len(pending_recipients))
            return True, None
        pending_recipients = failed_resend

    # 4. Standard SMTP (works locally/VPS; blocked on Render Free Tier ports 25/465/587)
    smtp_user = creds["smtp_user"]
    smtp_pass = creds["smtp_password"]
    if smtp_user and smtp_pass and pending_recipients:
        try:
            import re as _re
            plain_text = _re.sub(r"\s+", " ", _re.sub(r"<[^>]+>", " ", html_content)).strip()
            clean_pass = smtp_pass.replace(" ", "").strip()
            smtp_host = creds["smtp_host"] or "smtp.gmail.com"
            smtp_port = int(creds["smtp_port"] or 465)

            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{sender_name} <{smtp_user}>"
            msg["To"] = ", ".join(pending_recipients)
            msg.attach(MIMEText(plain_text, "plain"))
            msg.attach(MIMEText(html_content, "html"))

            with (smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12) if smtp_port == 465 else smtplib.SMTP(smtp_host, smtp_port, timeout=12)) as server:
                if smtp_port != 465:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                server.login(smtp_user, clean_pass)
                server.sendmail(smtp_user, pending_recipients, msg.as_string())

            logger.info("Email dispatched to %d recipient(s) via %s", len(pending_recipients), smtp_host)
            return True, None
        except Exception as e:
            smtp_err = str(e)
            if "101" in smtp_err or "network is unreachable" in smtp_err.lower():
                smtp_err = f"{smtp_err} (Cloud host blocks outbound SMTP ports 465/587; set BREVO_API_KEY or EMAIL_WEBHOOK_URL over HTTPS 443.)"
            logger.warning("Email dispatch to %s failed via SMTP: %s", recipients, smtp_err)
            errors.append(f"SMTP: {smtp_err}")

    if errors:
        return False, "Email delivery failed via " + " | ".join(errors)
    if resend_key and resend_key != "re_mock_key_for_dev":
        return False, "Resend SDK is not installed or unavailable."

    return False, "No email provider configured (set BREVO_API_KEY, EMAIL_WEBHOOK_URL, RESEND_API_KEY, or SMTP credentials)."
