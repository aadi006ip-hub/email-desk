"""Private configuration for one owner workspace (environment or Streamlit secrets)."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Mapping

from dotenv import load_dotenv
from email_validator import EmailNotValidError, validate_email

CONFIG_KEYS = (
    "APP_MODE", "GROQ_API_KEY", "GROQ_MODEL", "EMAIL_TRANSPORT", "SENDER_EMAIL",
    "ALLOWED_RECIPIENTS", "GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET",
    "GMAIL_REFRESH_TOKEN", "SMTP_APP_PASSWORD", "APP_ACCESS_CODE", "LEDGER_PATH",
    "SMTP_EMAIL", "SMTP_ALLOWED_RECIPIENTS", "ALLOW_ANY_RECIPIENT",  # backwards-compatible names
)
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GMAIL_SCOPES = (GMAIL_SEND_SCOPE, "openid", "https://www.googleapis.com/auth/userinfo.email")


def normalize_address(value: str) -> str:
    try:
        return validate_email(value.strip(), check_deliverability=False, allow_smtputf8=False).normalized
    except EmailNotValidError:
        raise ValueError("Invalid email address in sender or recipient allowlist.") from None


@dataclass(frozen=True)
class Settings:
    mode: str = "demo"
    groq_api_key: str = field(default="", repr=False)
    groq_model: str = "openai/gpt-oss-20b"
    transport: str = "gmail_api"
    sender_email: str = ""
    gmail_client_id: str = field(default="", repr=False)
    gmail_client_secret: str = field(default="", repr=False)
    gmail_refresh_token: str = field(default="", repr=False)
    smtp_app_password: str = field(default="", repr=False)
    access_code: str = field(default="", repr=False)
    allowed_recipients: tuple[str, ...] = ()
    ledger_path: str = "data/delivery.sqlite3"
    allow_any_recipient: bool = False

    @classmethod
    def from_env(cls, overrides: Mapping[str, object] | None = None) -> "Settings":
        # Read .env locally. Streamlit secrets take explicit precedence on every rerun.
        load_dotenv(override=False)
        overrides = overrides or {}

        def get(key: str, default: str = "") -> str:
            return str(overrides[key]) if key in overrides else os.getenv(key, default)

        def alias(key: str, old: str) -> str:
            # Explicit new names supersede legacy ones, including an empty value.
            if key in overrides:
                return get(key)
            if old in overrides:
                return get(old)
            return get(key) if key in os.environ else get(old)

        sender = alias("SENDER_EMAIL", "SMTP_EMAIL").strip()
        allowlist = alias("ALLOWED_RECIPIENTS", "SMTP_ALLOWED_RECIPIENTS")
        return cls(
            mode=get("APP_MODE", "demo").strip().lower(),
            groq_api_key=get("GROQ_API_KEY").strip(),
            groq_model=get("GROQ_MODEL", "openai/gpt-oss-20b").strip(),
            transport=get("EMAIL_TRANSPORT", "gmail_api").strip().lower(),
            sender_email=sender,
            gmail_client_id=get("GMAIL_CLIENT_ID").strip(),
            gmail_client_secret=get("GMAIL_CLIENT_SECRET").strip(),
            gmail_refresh_token=get("GMAIL_REFRESH_TOKEN").strip(),
            smtp_app_password=get("SMTP_APP_PASSWORD").replace(" ", ""),
            access_code=get("APP_ACCESS_CODE"),
            allowed_recipients=tuple(x.strip() for x in allowlist.split(",") if x.strip()),
            ledger_path=get("LEDGER_PATH", "data/delivery.sqlite3"),
            allow_any_recipient=get("ALLOW_ANY_RECIPIENT", "false").strip().lower() == "true",
        )

    @property
    def live(self) -> bool:
        return self.mode == "live"

    @property
    def protected(self) -> bool:
        return self.live or bool(self.groq_api_key)

    @property
    def transport_label(self) -> str:
        return "Gmail API / HTTPS" if self.transport == "gmail_api" else "Gmail SMTP / STARTTLS"

    def validate(self) -> None:
        if self.mode not in {"demo", "live"}:
            raise ValueError("APP_MODE must be demo or live.")
        if self.transport not in {"gmail_api", "smtp"}:
            raise ValueError("EMAIL_TRANSPORT must be gmail_api or smtp.")
        if self.protected and len(self.access_code) < 16:
            raise ValueError("Set APP_ACCESS_CODE to at least 16 characters for AI or live delivery.")
        if not self.ledger_path.strip():
            raise ValueError("LEDGER_PATH cannot be empty.")
        if not self.live:
            return
        required = {"GROQ_API_KEY": self.groq_api_key, "SENDER_EMAIL": self.sender_email}
        if self.transport == "gmail_api":
            required.update(GMAIL_CLIENT_ID=self.gmail_client_id,
                            GMAIL_CLIENT_SECRET=self.gmail_client_secret,
                            GMAIL_REFRESH_TOKEN=self.gmail_refresh_token)
        else:
            required["SMTP_APP_PASSWORD"] = self.smtp_app_password
        missing = [key for key, value in required.items() if not value]
        if missing:
            raise ValueError("Live configuration missing: " + ", ".join(missing))
        normalize_address(self.sender_email)
        for recipient in self.allowed_recipients:
            normalize_address(recipient)  # intentionally reject '*' and invalid entries
        if self.transport == "smtp" and len(self.smtp_app_password) != 16:
            raise ValueError("SMTP_APP_PASSWORD must be a 16-character Gmail app password.")

    def recipient_allowed(self, recipient: str) -> bool:
        try:
            actual = normalize_address(recipient).casefold()

            if self.allow_any_recipient:
                return True

            allowed = self.allowed_recipients or (self.sender_email,)

            return actual in {
                normalize_address(x).casefold()
                for x in allowed
            }

        except ValueError:
            return False

    def fingerprint(self) -> str:
        # A settings change invalidates compiled graphs, review sessions and access grants.
        # Never log this internal identifier or any credentials.
        payload = json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode()).hexdigest()

    def ensure_ledger_dir(self) -> None:
        Path(self.ledger_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
