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
