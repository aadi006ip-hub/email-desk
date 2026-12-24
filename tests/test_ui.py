from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


def find_button(app, label):
    return next(b for b in app.button if b.label == label)


def test_demo_ui_end_to_end(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_MODE", "demo")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("LEDGER_PATH", str(tmp_path / "ui.sqlite"))
    app = AppTest.from_file(str(Path(__file__).parents[1] / "app.py"), default_timeout=20)
    with patch("send_email.smtplib.SMTP") as smtp:
        app.run()
        assert not app.exception
        app.text_area[0].set_value("Please draft a leave request to alex@example.com")
        app.text_input[0].set_value("Amit Singh")
        find_button(app, "Generate draft").click().run()
        assert not app.exception
        assert any(t.label == "Message" for t in app.text_area)
        assert any(t.value == "alex@example.com" for t in app.text_input)
        find_button(app, "Approve & simulate").click().run()
        assert any("Confirm" in w.value for w in app.warning)
        app.checkbox[0].check()
        find_button(app, "Approve & simulate").click().run()
        assert not app.exception
        assert any("No real email was sent" in x.value for x in app.success)
        smtp.assert_not_called()


def test_live_ui_approval_and_allowlist(monkeypatch, tmp_path):
    from llm_service import DemoComposer
    from schemas import DeliveryResult
    for key, value in {
        "APP_MODE": "live", "GROQ_API_KEY": "mock-key", "APP_ACCESS_CODE": "a" * 24,
        "EMAIL_TRANSPORT": "gmail_api", "SENDER_EMAIL": "owner@example.com",
        "ALLOWED_RECIPIENTS": "owner@example.com", "GMAIL_CLIENT_ID": "id",
        "ALLOW_ANY_RECIPIENT": "false",
        "GMAIL_CLIENT_SECRET": "secret", "GMAIL_REFRESH_TOKEN": "refresh",
        "LEDGER_PATH": str(tmp_path / "live.sqlite"),
    }.items():
        monkeypatch.setenv(key, value)
    app = AppTest.from_file(str(Path(__file__).parents[1] / "app.py"), default_timeout=20)
    with patch("llm_service.GroqComposer", return_value=DemoComposer()), patch("send_email.send_gmail_api") as deliver:
        deliver.return_value = DeliveryResult(status="sent", message="Gmail API accepted test message.")
        app.run()
        assert not app.exception
        app.text_input[0].set_value("a" * 24)
        find_button(app, "Unlock workspace").click().run()
        app.text_area[0].set_value("Draft meeting request to other@example.com")
        find_button(app, "Generate draft").click().run()
        deliver.assert_not_called()
        app.checkbox[0].check()
        find_button(app, "Approve & send").click().run()
        assert any("allowlist" in w.value for w in app.warning)
        deliver.assert_not_called()
        next(t for t in app.text_input if t.label == "To").set_value("owner@example.com")
        app.checkbox[0].check()
        find_button(app, "Approve & send").click().run()
        assert not app.exception
        assert any("Gmail API accepted" in msg.value for msg in app.success)
        deliver.assert_called_once()


def test_config_change_invalidates_old_demo_graph(monkeypatch, tmp_path):
    from llm_service import DemoComposer
    monkeypatch.setenv("APP_MODE", "demo")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("LEDGER_PATH", str(tmp_path / "switch.sqlite"))
    app = AppTest.from_file(str(Path(__file__).parents[1] / "app.py"), default_timeout=20)
    app.run()
    app.text_area[0].set_value("Draft a meeting request to owner@example.com")
    find_button(app, "Generate draft").click().run()
    assert any(t.label == "Message" for t in app.text_area)
    for key, value in {
        "APP_MODE": "live", "GROQ_API_KEY": "mock-key", "APP_ACCESS_CODE": "b" * 24,
        "EMAIL_TRANSPORT": "gmail_api", "SENDER_EMAIL": "owner@example.com",
        "GMAIL_CLIENT_ID": "id", "GMAIL_CLIENT_SECRET": "secret", "GMAIL_REFRESH_TOKEN": "refresh",
    }.items():
        monkeypatch.setenv(key, value)
    with patch("llm_service.GroqComposer", return_value=DemoComposer()), patch("send_email.send_gmail_api") as deliver:
        app.run()
        assert not app.exception
        assert any(b.label == "Unlock workspace" for b in app.button)
        app.text_input[0].set_value("b" * 24)
        find_button(app, "Unlock workspace").click().run()
        assert any(b.label == "Generate draft" for b in app.button)
        assert not any(b.label == "Approve & send" for b in app.button)
        deliver.assert_not_called()
