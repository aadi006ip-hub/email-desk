"""Configuration loaded from environment variables, never from committed secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    mode: str = "demo"
    groq_api_key: str = field(default="", repr=False)
    groq_model: str = "openai/gpt-oss-20b"
    smtp_email: str = ""
    smtp_app_password: str = field(default="", repr=False)
    access_code: str = field(default="", repr=False)
    allowed_recipients: tuple[str, ...] = ()
    ledger_path: str = "data/delivery.sqlite3"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            mode=os.getenv("APP_MODE", "demo").lower().strip(),
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
            groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip(),
            smtp_email=os.getenv("SMTP_EMAIL", "").strip(),
            smtp_app_password=os.getenv("SMTP_APP_PASSWORD", "").replace(" ", ""),
            access_code=os.getenv("APP_ACCESS_CODE", ""),
            allowed_recipients=tuple(x.strip().lower() for x in os.getenv("SMTP_ALLOWED_RECIPIENTS", "").split(",") if x.strip()),
            ledger_path=os.getenv("LEDGER_PATH", "data/delivery.sqlite3"),
        )

    @property
    def live(self) -> bool:
        return self.mode == "live"

    def validate(self) -> None:
        if self.mode not in {"demo", "live"}:
            raise ValueError("APP_MODE must be demo or live.")
        if self.groq_api_key and len(self.access_code) < 16:
            raise ValueError("Set APP_ACCESS_CODE (at least 16 characters) before enabling Groq.")
        if self.live:
            required = {
                "GROQ_API_KEY": self.groq_api_key,
                "SMTP_EMAIL": self.smtp_email,
                "SMTP_APP_PASSWORD": self.smtp_app_password,
                "APP_ACCESS_CODE (at least 16 characters)": self.access_code if len(self.access_code) >= 16 else "",
            }
            missing = [key for key, val in required.items() if not val]
            if missing:
                raise ValueError("Live mode configuration missing: " + ", ".join(missing))
            if len(self.smtp_app_password) != 16:
                raise ValueError("SMTP_APP_PASSWORD must be a 16-character Gmail app password.")

    def recipient_allowed(self, recipient: str) -> bool:
        allowed = self.allowed_recipients or (self.smtp_email.lower(),)
        return "*" in allowed or recipient.lower() in allowed

    def ensure_ledger_dir(self) -> None:
        Path(self.ledger_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
