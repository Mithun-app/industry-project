"""SMTP email dispatch and SQLite outbox logging for data, photo, work-order, and call alerts."""
from __future__ import annotations

import asyncio
import mimetypes
import smtplib
from email.message import EmailMessage
from typing import Any

from .config import get_email_config
from .operations import record_email_outbox, update_email_outbox_status


def _build_message(
    *,
    sender: str,
    recipient: str,
    subject: str,
    body: str,
    attachment_name: str | None = None,
    attachment_bytes: bytes | None = None,
    attachment_mime: str | None = None,
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    if attachment_bytes and attachment_name:
        guessed_type, _ = mimetypes.guess_type(attachment_name)
        mime = attachment_mime or guessed_type or "application/octet-stream"
        maintype, _, subtype = mime.partition("/")
        message.add_attachment(
            attachment_bytes,
            maintype=maintype or "application",
            subtype=subtype or "octet-stream",
            filename=attachment_name,
        )
    return message


def _deliver_smtp(message: EmailMessage) -> None:
    cfg = get_email_config()
    if cfg.smtp_port == 465 and not cfg.use_tls:
        with smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=15) as server:
            server.login(cfg.smtp_user, cfg.smtp_password)
            server.send_message(message)
        return
    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as server:
        if cfg.use_tls:
            server.starttls()
        server.login(cfg.smtp_user, cfg.smtp_password)
        server.send_message(message)


def send_email_notification(
    *,
    category: str,
    subject: str,
    body: str,
    recipient: str | None = None,
    attachment_name: str | None = None,
    attachment_bytes: bytes | None = None,
    attachment_mime: str | None = None,
) -> dict[str, Any]:
    """Record an email request in SQLite and deliver it via SMTP when configured."""
    cfg = get_email_config()
    target = (recipient or cfg.recipient).strip()
    preview = body.strip()[:400]
    if not cfg.is_configured:
        outbox_id = record_email_outbox(
            recipient=target,
            category=category,
            subject=subject,
            body_preview=preview,
            attachment_name=attachment_name,
            status="queued_smtp_not_configured",
            error_detail="Configure SMTP_HOST, SMTP_USER, and SMTP_PASSWORD in .env to deliver emails automatically.",
        )
        return {
            "outbox_id": outbox_id,
            "recipient": target,
            "status": "queued_smtp_not_configured",
            "sent": False,
            "message": f"Logged for {target}, but SMTP is not configured in .env yet.",
        }

    outbox_id = record_email_outbox(
        recipient=target,
        category=category,
        subject=subject,
        body_preview=preview,
        attachment_name=attachment_name,
        status="sending",
    )
    msg = _build_message(
        sender=cfg.smtp_from,
        recipient=target,
        subject=subject,
        body=body,
        attachment_name=attachment_name,
        attachment_bytes=attachment_bytes,
        attachment_mime=attachment_mime,
    )
    try:
        _deliver_smtp(msg)
        update_email_outbox_status(outbox_id, "sent", None)
        return {
            "outbox_id": outbox_id,
            "recipient": target,
            "status": "sent",
            "sent": True,
            "message": f"Email sent to {target}.",
        }
    except Exception as exc:
        detail = str(exc)[:300]
        update_email_outbox_status(outbox_id, "failed", detail)
        return {
            "outbox_id": outbox_id,
            "recipient": target,
            "status": "failed",
            "sent": False,
            "message": f"SMTP delivery failed for {target}: {detail}",
        }


async def send_email_async(**kwargs: Any) -> dict[str, Any]:
    return await asyncio.to_thread(send_email_notification, **kwargs)
