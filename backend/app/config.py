"""Runtime configuration loaded from environment variables without committing secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPIENT_EMAIL = "mithunkkk@gmail.com"
DEFAULT_PLANTS = ("Chennai Utilities", "Bengaluru Plant 2", "Pune Process Hub")


@dataclass(frozen=True)
class EmailConfig:
    recipient: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    use_tls: bool

    @property
    def is_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)


@dataclass(frozen=True)
class AuthConfig:
    admin_pin: str
    lead_pin: str

    @property
    def pins_enabled(self) -> bool:
        return bool(self.admin_pin or self.lead_pin)


@dataclass(frozen=True)
class TwilioConfig:
    account_sid: str
    auth_token: str
    caller_number: str

    @property
    def is_configured(self) -> bool:
        return bool(self.account_sid and self.auth_token and self.caller_number)


def get_data_dir() -> Path:
    return Path(os.getenv("FORGE_DATA_DIR", PROJECT_ROOT / "data")).resolve()


def get_email_config() -> EmailConfig:
    recipient = os.getenv("ALERT_RECIPIENT_EMAIL", DEFAULT_RECIPIENT_EMAIL).strip() or DEFAULT_RECIPIENT_EMAIL
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    try:
        smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    except ValueError:
        smtp_port = 587
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", "").strip() or smtp_user or "forge-assistant@localhost"
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() not in {"0", "false", "no"}
    return EmailConfig(
        recipient=recipient,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_user=smtp_user,
        smtp_password=smtp_password,
        smtp_from=smtp_from,
        use_tls=use_tls,
    )


def get_auth_config() -> AuthConfig:
    return AuthConfig(
        admin_pin=os.getenv("FORGE_ADMIN_PIN", "").strip(),
        lead_pin=os.getenv("FORGE_LEAD_PIN", "").strip(),
    )


def get_twilio_config() -> TwilioConfig:
    return TwilioConfig(
        account_sid=os.getenv("TWILIO_ACCOUNT_SID", "").strip(),
        auth_token=os.getenv("TWILIO_AUTH_TOKEN", "").strip(),
        caller_number=os.getenv("TWILIO_CALLER_NUMBER", "").strip(),
    )


def get_integration_status() -> dict[str, object]:
    email_cfg = get_email_config()
    auth_cfg = get_auth_config()
    twilio_cfg = get_twilio_config()
    ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
    vision_model = os.getenv("OLLAMA_VISION_MODEL", "").strip()
    return {
        "recipient_email": email_cfg.recipient,
        "smtp_configured": email_cfg.is_configured,
        "smtp_host": email_cfg.smtp_host or None,
        "ollama_configured": bool(ollama_model),
        "ollama_model": ollama_model or None,
        "vision_configured": bool(vision_model),
        "vision_model": vision_model or None,
        "twilio_configured": twilio_cfg.is_configured,
        "role_pins_enabled": auth_cfg.pins_enabled,
        "admin_pin_required": bool(auth_cfg.admin_pin),
        "lead_pin_required": bool(auth_cfg.lead_pin),
    }
