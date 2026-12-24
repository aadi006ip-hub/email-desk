from dataclasses import replace
import pytest
from config import CONFIG_KEYS, Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_secrets_override_stale_env(monkeypatch):
    monkeypatch.setenv("APP_MODE", "demo")
    monkeypatch.setenv("SMTP_EMAIL", "old@example.com")
    settings = Settings.from_env({"APP_MODE": "live", "SENDER_EMAIL": "owner@example.com", "EMAIL_TRANSPORT": "gmail_api"})
    assert settings.live
    assert settings.sender_email == "owner@example.com"
    assert settings.transport == "gmail_api"


def test_legacy_config_supported(monkeypatch):
    monkeypatch.setenv("SMTP_EMAIL", "owner@example.com")
    monkeypatch.setenv("SMTP_ALLOWED_RECIPIENTS", "target@example.com")
    settings = Settings.from_env()
    assert settings.sender_email == "owner@example.com"
    assert settings.recipient_allowed("target@example.com")


def live():
    return Settings(mode="live", groq_api_key="test-key", sender_email="owner@example.com",
                    access_code="a" * 24, gmail_client_id="id", gmail_client_secret="secret",
                    gmail_refresh_token="refresh")


def test_gmail_api_needs_no_smtp_password():
    live().validate()


def test_oauth_config_is_required_for_live():
    with pytest.raises(ValueError, match="GMAIL_REFRESH_TOKEN"):
        replace(live(), gmail_refresh_token="").validate()


def test_reject_wildcard():
    with pytest.raises(ValueError, match="Invalid email"):
        replace(live(), allowed_recipients=("*",)).validate()


def test_default_allowlist_is_owner_only():
    settings = live()
    assert settings.recipient_allowed("owner@example.com")
    assert not settings.recipient_allowed("target@example.com")


def test_fingerprint_changes_with_secrets():
    settings = live()
    assert settings.fingerprint() != replace(settings, access_code="b" * 24).fingerprint()
    assert settings.fingerprint() != replace(settings, transport="smtp").fingerprint()
