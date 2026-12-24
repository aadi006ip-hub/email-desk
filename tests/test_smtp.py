from unittest.mock import MagicMock, patch
import smtplib

from config import Settings
from schemas import ApprovedEmail
from send_email import EmailDelivery, send_mail


def live_settings():
    return Settings(mode="live", transport="smtp", sender_email="owner@example.com", smtp_app_password="x" * 16,
                    allowed_recipients=("target@example.com",))


def test_demo_never_contacts_smtp():
    with patch("send_email.smtplib.SMTP") as smtp:
        result = EmailDelivery(Settings()).send(ApprovedEmail(recipient_email="target@example.com", subject="Hi", body="Message"))
        assert result.status == "simulated"
        smtp.assert_not_called()


def test_real_transport_uses_approved_content_and_tls():
    server = MagicMock()
    server.send_message.return_value = {}
    with patch("send_email.smtplib.SMTP", return_value=server) as smtp:
        result = send_mail("target@example.com", "Actual subject", "Actual body", settings=live_settings())
        assert result.status == "sent"
        smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=30)
        methods = [call[0] for call in server.method_calls]
        assert methods.index("starttls") < methods.index("login") < methods.index("send_message")
        msg = server.send_message.call_args.args[0]
        assert msg["To"] == "target@example.com"
        assert msg["Subject"] == "Actual subject"
        assert msg.get_content().strip() == "Actual body"
        assert server.send_message.call_args.kwargs["to_addrs"] == ["target@example.com"]


def test_allowlist_blocks_unknown_recipient():
    with patch("send_email.smtplib.SMTP") as smtp:
        result = send_mail("unknown@example.com", "Subject", "Body", settings=live_settings())
        assert result.status == "failed"
        smtp.assert_not_called()


def test_authentication_failed_before_send():
    server = MagicMock()
    server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"wrong")
    with patch("send_email.smtplib.SMTP", return_value=server):
        result = send_mail("target@example.com", "Subject", "Body", settings=live_settings())
        assert result.status == "failed"
        server.send_message.assert_not_called()


def test_disconnection_during_send_is_uncertain():
    server = MagicMock()
    server.send_message.side_effect = smtplib.SMTPServerDisconnected("Connection closed")
    with patch("send_email.smtplib.SMTP", return_value=server):
        assert send_mail("target@example.com", "Subject", "Body", settings=live_settings()).status == "uncertain"


def test_quit_failure_after_accepted_send_does_not_change_success():
    server = MagicMock()
    server.send_message.return_value = {}
    server.quit.side_effect = smtplib.SMTPServerDisconnected("Connection closed")
    with patch("send_email.smtplib.SMTP", return_value=server):
        assert send_mail("target@example.com", "Subject", "Body", settings=live_settings()).status == "sent"


def test_smtp_timeout_before_send_returns_failed_not_none():
    with patch("send_email.smtplib.SMTP", side_effect=TimeoutError("timeout")):
        result = send_mail("target@example.com", "Subject", "Body", settings=live_settings())
        assert result.status == "failed"
        assert "connect" in result.message


def test_smtp_tls_failure_never_sends():
    server = MagicMock()
    server.starttls.side_effect = smtplib.SMTPServerDisconnected("TLS handshake failed")
    with patch("send_email.smtplib.SMTP", return_value=server):
        result = send_mail("target@example.com", "Subject", "Body", settings=live_settings())
        assert result.status == "failed"
        assert "starttls" in result.message
        server.send_message.assert_not_called()
