"""
Outgoing email over plain SMTP (standard library only).

Development: Mailpit (``docker compose`` starts it; inbox at http://localhost:8025, SMTP on 1025).
Production: any SMTP relay. Brevo's free plan (300 emails/day, no card) works with
SMTP_HOST=smtp-relay.brevo.com, SMTP_PORT=587, SMTP_STARTTLS=true and its SMTP key.

Sending never raises into a request: failures are logged and counted, and callers send from a
background task so the response time does not reveal whether an account exists.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings
from app.core.observability import AUTH_EVENTS

logger = logging.getLogger(__name__)

# Tests replace this list's contents to capture outgoing mail instead of using SMTP.
OUTBOX: list[EmailMessage] | None = None


def email_configured() -> bool:
    return bool(settings.SMTP_HOST.strip())


def send_email(to: str, subject: str, text: str) -> bool:
    """Send a plain-text email. Returns True when it was handed to the SMTP server (or the test outbox)."""
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)

    if OUTBOX is not None:
        OUTBOX.append(msg)
        return True
    if not email_configured():
        return False
    try:
        with smtplib.SMTP(settings.SMTP_HOST.strip(), settings.SMTP_PORT, timeout=10) as smtp:
            if settings.SMTP_STARTTLS:
                smtp.starttls()
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        AUTH_EVENTS.labels(event="email_failed").inc()
        logger.error("Email to the user could not be sent: %s", type(exc).__name__)
        return False


def send_password_reset(to: str, raw_token: str) -> None:
    link = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={raw_token}"
    minutes = settings.PASSWORD_RESET_TTL_MINUTES
    text = (
        "Someone (hopefully you) asked to reset the password of your MultimediaToolKit account.\n\n"
        f"Choose a new password here (the link works once and expires in {minutes} minutes):\n{link}\n\n"
        "If you did not ask for this, ignore this email; your password stays the same.\n"
    )
    if send_email(to, "Reset your MultimediaToolKit password", text):
        return
    if not email_configured() and settings.is_development:
        # Local development without Mailpit: show the link in the console so the flow can be tried.
        logger.warning("SMTP is not configured; development password reset link: %s", link)
    elif not email_configured():
        logger.error("Password reset requested but SMTP is not configured (set SMTP_HOST).")
