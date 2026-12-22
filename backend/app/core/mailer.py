"""Outgoing account e-mail (P7-10): provider-independent, with a safe local sink.

Backends (``MAIL_BACKEND``):

* ``none``   - nothing is sent; callers still answer generically, and ``mail.unavailable`` is logged.
* ``memory`` - messages are kept in :data:`OUTBOX` (tests).
* ``file``   - one ``.eml`` file per message in ``MAIL_FILE_DIR`` (local development; never in staging/production,
  which the configuration validator enforces).
* ``smtp``   - a real provider over STARTTLS or implicit TLS with certificate verification (no plaintext option).

Messages never contain health information. The logs never contain the recipient, the subject or the body - only the
outcome and the exception type, because the body carries a single-use token.
"""

from __future__ import annotations

import smtplib
import ssl
import threading
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


class MailUnavailableError(RuntimeError):
    """No usable mail backend, or the provider refused or failed."""


@dataclass(frozen=True, slots=True)
class OutgoingMail:
    to: str
    subject: str
    text: str


OUTBOX: list[OutgoingMail] = []
_outbox_lock = threading.Lock()


def clear_outbox() -> None:
    with _outbox_lock:
        OUTBOX.clear()


def _message(mail: OutgoingMail) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = get_settings().mail_from
    msg["To"] = mail.to
    msg["Subject"] = mail.subject
    msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(mail.text)
    return msg


def _send_smtp(msg: EmailMessage) -> None:
    s = get_settings()
    if not s.smtp_host:
        raise MailUnavailableError("SMTP_HOST is not set")
    context = ssl.create_default_context()  # verifies the certificate and the host name
    smtp: smtplib.SMTP
    if s.smtp_security == "tls":
        smtp = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=context)
    else:
        smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
    with smtp:
        if s.smtp_security == "starttls":
            smtp.starttls(context=context)  # raises if the server does not offer STARTTLS: never falls back
        if s.smtp_username and s.smtp_password:
            smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
        smtp.send_message(msg)


def send(mail: OutgoingMail) -> None:
    """Send one message. Raises :class:`MailUnavailableError` (never logs the content)."""
    backend = get_settings().mail_backend
    if backend == "none":
        raise MailUnavailableError("MAIL_BACKEND=none")
    if backend == "memory":
        with _outbox_lock:
            OUTBOX.append(mail)
        return
    msg = _message(mail)
    try:
        if backend == "file":
            directory = Path(get_settings().mail_file_dir)
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = directory / f"{uuid.uuid4().hex}.eml"
            path.write_bytes(bytes(msg))
            path.chmod(0o600)
        else:
            _send_smtp(msg)
    except MailUnavailableError:
        raise
    except (OSError, smtplib.SMTPException, ssl.SSLError) as exc:
        raise MailUnavailableError(type(exc).__name__) from exc


def send_quietly(mail: OutgoingMail, purpose: str) -> bool:
    """Send from a background task: failures are logged by type only and never reach the requester (who always
    receives the same generic answer, so delivery problems cannot reveal whether an account exists)."""
    try:
        send(mail)
    except MailUnavailableError as exc:
        # The message is always a fixed string or an exception type name (see send), never content.
        log.warning("mail.unavailable", purpose=purpose, reason=str(exc))
        return False
    log.info("mail.sent", purpose=purpose)
    return True
