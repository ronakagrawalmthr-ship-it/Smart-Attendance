import logging
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional, List, Union, Tuple
from pathlib import Path

logger = logging.getLogger("smart_attendance.email")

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

    # 1. Primary: Standard SMTP (e.g., Gmail SMTP with App Password)
    smtp_user = os.environ.get("SMTP_USER")
    smtp_pass = os.environ.get("SMTP_PASSWORD")
    if smtp_user and smtp_pass:
        try:
            clean_pass = smtp_pass.replace(" ", "").strip()
            smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
            smtp_port = int(os.environ.get("SMTP_PORT", 465))
            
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
    resend_key = os.environ.get("RESEND_API_KEY")
    resend_err = None
    if resend and resend_key:
        try:
            resend.api_key = resend_key
            from_addr = (os.environ.get("RESEND_FROM_EMAIL") or "onboarding@resend.dev").strip()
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
            logger.warning("Email dispatch to %s failed via Resend: %s", recipients, resend_err)

    # Return actual downstream failure details rather than a hardcoded sandbox string
    if resend_err:
        return False, f"Email delivery failed via Resend: {resend_err}"
    if smtp_err:
        return False, f"Email delivery failed via SMTP: {smtp_err}"
    if resend_key:
        return False, "Resend SDK is not installed or unavailable."
    
    return False, "No email provider configured (set RESEND_API_KEY or SMTP_USER/SMTP_PASSWORD in .env)."
