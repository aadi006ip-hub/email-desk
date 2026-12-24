"""Send only the approved email: Gmail API over HTTPS or local SMTP with STARTTLS."""
from __future__ import annotations

import base64
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import requests
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from config import GMAIL_SCOPES, Settings, normalize_address
from schemas import ApprovedEmail, DeliveryResult

logger = logging.getLogger(__name__)
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
TIMEOUT = (10, 30)


def failed(message: str) -> DeliveryResult:
    return DeliveryResult(status="failed", message=message)


def uncertain(message: str) -> DeliveryResult:
    return DeliveryResult(status="uncertain", message=message + " Check Gmail Sent before creating another email.")


def _log_failure(phase: str, error: Exception) -> None:
    # Do not log response payloads, actual email content, auth headers, or secrets.
    logger.warning("Email transport failure: phase=%s type=%s errno=%s smtp_code=%s",
                   phase, type(error).__name__, getattr(error, "errno", None),
                   getattr(error, "smtp_code", None))


def make_message(draft: ApprovedEmail, sender_email: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = normalize_address(sender_email)
    msg["To"] = draft.recipient_email
    msg["Subject"] = draft.subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid()
    msg.set_content(draft.body)
    return msg


class EmailDelivery:
    def __init__(self, settings: Settings):
        self.settings = settings

    def send(self, draft: ApprovedEmail) -> DeliveryResult:
        return send_mail(draft.recipient_email, draft.subject, draft.body, settings=self.settings)


def send_mail(recipient_mail: str, subject: str, body: str, *, settings: Settings) -> DeliveryResult:
    """Transport boundary. Demo never connects; live requires an allowlisted address."""
    if not settings.live:
        return DeliveryResult(status="simulated", message="Demo delivery completed. No real email was sent.")
    draft = ApprovedEmail(recipient_email=recipient_mail, subject=subject, body=body)
    if not settings.recipient_allowed(draft.recipient_email):
        return failed("Recipient is not on the configured delivery allowlist. Add the exact address to ALLOWED_RECIPIENTS.")
    msg = make_message(draft, settings.sender_email)
    if settings.transport == "gmail_api":
        return send_gmail_api(msg, settings)
    if settings.transport == "smtp":
        return send_smtp(msg, draft, settings)
    return failed("Invalid delivery transport. Nothing was sent.")


def send_gmail_api(msg: EmailMessage, settings: Settings) -> DeliveryResult:
    """Use a send-only Gmail grant plus account identity; no automatic retry of send."""
    phase = "oauth_refresh"
    try:
        credentials = Credentials(
            token=None, refresh_token=settings.gmail_refresh_token, token_uri=TOKEN_URL,
            client_id=settings.gmail_client_id, client_secret=settings.gmail_client_secret,
            scopes=GMAIL_SCOPES,
        )
        # Bounded time for the Google Auth library's refresh request.
        auth_request = Request()
        credentials.refresh(lambda **kwargs: auth_request(**{**kwargs, "timeout": 30}))
        if not credentials.token:
            return failed("Google authorization returned no access token.")
        headers = {"Authorization": f"Bearer {credentials.token}"}

        phase = "verify_sender"
        identity = requests.get(USERINFO_URL, headers=headers, timeout=TIMEOUT, allow_redirects=False)
        if identity.status_code != 200:
            logger.warning("Gmail API sender verification rejected: HTTP %s", identity.status_code)
            return failed("Could not verify the authorized Google account. Reauthorize with setup_gmail.py.")
        account = identity.json()
        if not account.get("email_verified") or normalize_address(account.get("email", "")).casefold() != normalize_address(settings.sender_email).casefold():
            return failed("Authorized Google account does not match SENDER_EMAIL. Nothing was sent.")

        phase = "send"
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        response = requests.post(GMAIL_SEND_URL, headers=headers, json={"raw": raw},
                                 timeout=TIMEOUT, allow_redirects=False)
        code = response.status_code
        if 200 <= code < 300:
            try:
                accepted = response.json().get("id")
            except (ValueError, AttributeError):
                accepted = None
            if accepted:
                return DeliveryResult(status="sent", message="Gmail API accepted your email for delivery. Check Gmail Sent; inbox arrival is not guaranteed.")
            return uncertain("Gmail returned a success response without a message ID.")
        logger.warning("Gmail API send returned HTTP %s", code)
        if code in {408, 425} or code >= 500 or 300 <= code < 400:
            return uncertain(f"Gmail returned HTTP {code}; delivery could not be confirmed.")
        if code in {401, 403}:
            return failed("Gmail API authorization failed. Check that Gmail API is enabled and reauthorize the account (gmail.send scope).")
        if code == 429:
            return failed("Gmail API quota or rate limit reached. Wait before creating a new email.")
        return failed(f"Gmail API rejected the message (HTTP {code}). Nothing was confirmed sent.")
    except (GoogleAuthError, requests.RequestException, ValueError, AttributeError, OSError) as exc:
        _log_failure(phase, exc)
        if phase == "send":
            return uncertain("The Gmail API connection failed during sending.")
        if phase == "oauth_refresh":
            return failed("Google OAuth refresh failed. Check credentials, network and token expiry; run setup_gmail.py again if needed.")
        return failed("Could not verify the Google sender account. Nothing was sent.")


def send_smtp(msg: EmailMessage, draft: ApprovedEmail, settings: Settings) -> DeliveryResult:
    server = None
    phase = "connect"
    sending = False
    try:
        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=30)
        phase = "starttls"
        server.ehlo()
        server.starttls(context=ssl.create_default_context())
        server.ehlo()
        phase = "login"
        server.login(settings.sender_email, settings.smtp_app_password)
        phase = "send"
        sending = True
        refused = server.send_message(msg, from_addr=settings.sender_email, to_addrs=[draft.recipient_email])
        if refused:
            return failed("SMTP rejected the recipient.")
        return DeliveryResult(status="sent", message="Gmail SMTP accepted your email for delivery. Check Gmail Sent; inbox arrival is not guaranteed.")
    except smtplib.SMTPAuthenticationError as exc:
        _log_failure(phase, exc)
        return failed("Gmail authentication failed. Verify the app password and sender account.")
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
        _log_failure(phase, exc)
        return failed("Gmail rejected the message or recipient.")
    except (OSError, smtplib.SMTPException) as exc:
        _log_failure(phase, exc)
        if sending:
            return uncertain("The SMTP connection failed during sending.")
        return failed(f"SMTP failed during {phase} ({type(exc).__name__}). For cloud hosting use EMAIL_TRANSPORT=gmail_api.")
    finally:
        if server is not None:
            try:
                server.quit()
            except (OSError, smtplib.SMTPException):
                try:
                    server.close()
                except OSError:
                    pass
