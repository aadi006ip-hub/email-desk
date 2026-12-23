"""Real SMTP delivery over verified STARTTLS; demo mode never connects."""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from config import Settings
from schemas import ApprovedEmail, DeliveryResult


class EmailDelivery:
    def __init__(self, settings: Settings):
        self.settings = settings

    def send(self, draft: ApprovedEmail) -> DeliveryResult:
        if not self.settings.live:
            return DeliveryResult(status="simulated", message="Demo delivery completed. No real email was sent.")
        if not self.settings.recipient_allowed(draft.recipient_email):
            return DeliveryResult(status="failed", message="Recipient is not on the configured delivery allowlist.")
        return send_mail(draft.recipient_email, draft.subject, draft.body, settings=self.settings)


def send_mail(recipient_mail: str, subject: str, body: str, *, settings: Settings) -> DeliveryResult:
    """Use the exact validated arguments, never a hardcoded test message."""
    if not settings.live:
        return DeliveryResult(status="simulated", message="Demo delivery completed. No real email was sent.")
    draft = ApprovedEmail(recipient_email=recipient_mail, subject=subject, body=body)
    if not settings.recipient_allowed(draft.recipient_email):
        return DeliveryResult(status="failed", message="Recipient is not on the configured delivery allowlist.")
    msg = EmailMessage()
    msg["From"] = settings.smtp_email
    msg["To"] = draft.recipient_email
    msg["Subject"] = draft.subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid()
    msg.set_content(draft.body)
    server = None
    sending = False
    try:
        server = smtplib.SMTP("smtp.gmail.com", 587, timeout=30)
        server.ehlo()
        server.starttls(context=ssl.create_default_context())
        server.ehlo()
        server.login(settings.smtp_email, settings.smtp_app_password)
        sending = True
        refused = server.send_message(msg, from_addr=settings.smtp_email, to_addrs=[draft.recipient_email])
        if refused:
            return DeliveryResult(status="failed", message="SMTP rejected the recipient.")
        return DeliveryResult(status="sent", message="Gmail SMTP accepted your email for delivery. Inbox arrival is not guaranteed.")
    except smtplib.SMTPAuthenticationError:
        return DeliveryResult(status="failed", message="Gmail authentication failed. Verify the new app password and sender account.")
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError):
        return DeliveryResult(status="failed", message="Gmail rejected the message or recipient.")
    except (OSError, smtplib.SMTPException) as e:
        print(
            f"SMTP error: {type(e).__name__}, "
            f"errno={getattr(e, 'errno', None)}, "
            f"code={getattr(e, 'smtp_code', None)}",
            flush=True
        )
        if sending:
            return DeliveryResult(status="uncertain", message="The connection failed during sending. Check Gmail Sent before attempting another email.")
            return DeliveryResult(status="failed", message="SMTP connection failed before sending. Verify network access and STARTTLS.")
    finally:
        if server is not None:
            try:
                server.quit()
            except (OSError, smtplib.SMTPException):
                server.close()
