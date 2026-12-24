import base64
from email import policy
from email.parser import BytesParser
from unittest.mock import Mock, patch

import pytest
import requests
from google.auth.exceptions import RefreshError

from config import Settings
from send_email import GMAIL_SEND_URL, USERINFO_URL, send_mail


def live_settings():
    return Settings(mode="live", transport="gmail_api", sender_email="owner@example.com",
                    gmail_client_id="test-id", gmail_client_secret="test-secret",
                    gmail_refresh_token="test-token", allowed_recipients=("target@example.com",))


@pytest.fixture
def transport():
    with patch("send_email.Credentials") as creds, patch("send_email.requests.get") as get, patch("send_email.requests.post") as post:
        creds.return_value.token = "fake-access"
        get.return_value.status_code = 200
        get.return_value.json.return_value = {"email": "owner@example.com", "email_verified": True}
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"id": "test-message-id"}
        yield creds, get, post


def send(settings=None, address="target@example.com"):
    return send_mail(address, "Approved subject", "Approved body", settings=settings or live_settings())


def test_api_sends_exact_approved_mime_once(transport):
    creds, get, post = transport
    result = send()
    assert result.status == "sent"
    creds.return_value.refresh.assert_called_once()
    get.assert_called_once()
    assert get.call_args.args[0] == USERINFO_URL
    post.assert_called_once()
    assert post.call_args.args[0] == GMAIL_SEND_URL
    assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer fake-access"}
    assert post.call_args.kwargs["allow_redirects"] is False
    msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(post.call_args.kwargs["json"]["raw"]))
    assert msg["From"] == "owner@example.com"
    assert msg["To"] == "target@example.com"
    assert msg["Subject"] == "Approved subject"
    assert msg.get_content().strip() == "Approved body"


def test_api_demo_never_contacts_google(transport):
    creds, get, post = transport
    assert send(Settings()).status == "simulated"
    creds.assert_not_called()
    get.assert_not_called()
    post.assert_not_called()


def test_api_allowlist_blocks_before_auth(transport):
    creds, get, post = transport
    assert send(address="other@example.com").status == "failed"
    creds.assert_not_called()
    get.assert_not_called()
    post.assert_not_called()


def test_refresh_error_never_sends(transport):
    creds, get, post = transport
    creds.return_value.refresh.side_effect = RefreshError("invalid_grant")
    result = send()
    assert result.status == "failed"
    assert "OAuth" in result.message
    post.assert_not_called()


@pytest.mark.parametrize("account", [
    {"email": "other@example.com", "email_verified": True},
    {"email": "owner@example.com", "email_verified": False},
    {},
])
def test_wrong_or_unverified_sender_never_sends(transport, account):
    _, get, post = transport
    get.return_value.json.return_value = account
    assert send().status == "failed"
    post.assert_not_called()


@pytest.mark.parametrize("status,expected", [(401, "failed"), (403, "failed"), (429, "failed"),
                                             (400, "failed"), (408, "uncertain"), (503, "uncertain"),
                                             (307, "uncertain")])
def test_api_error_status_without_replay(transport, status, expected):
    _, _, post = transport
    post.return_value.status_code = status
    assert send().status == expected
    post.assert_called_once()


def test_timeout_during_api_send_is_uncertain(transport):
    _, _, post = transport
    post.side_effect = requests.Timeout("timeout")
    assert send().status == "uncertain"
    post.assert_called_once()


def test_success_without_id_is_uncertain(transport):
    _, _, post = transport
    post.return_value.json.return_value = {}
    assert send().status == "uncertain"
    post.assert_called_once()


def test_real_google_credentials_refresh_interface_without_network():
    # Exercise the actual google-auth library while substituting the HTTP request.
    token_response = Mock(status=200, data=b'{"access_token":"fake-access","expires_in":3600,"token_type":"Bearer"}')
    with patch("send_email.Request", return_value=Mock(return_value=token_response)) as factory, \
         patch("send_email.requests.get") as get, patch("send_email.requests.post") as post:
        get.return_value.status_code = 200
        get.return_value.json.return_value = {"email": "owner@example.com", "email_verified": True}
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"id": "test"}
        assert send().status == "sent"
        request = factory.return_value
        assert request.call_args.kwargs["url"] == "https://oauth2.googleapis.com/token"
        assert request.call_args.kwargs["timeout"] == 30
        assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer fake-access"
