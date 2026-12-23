"""Typed contracts and validation for the email workflow."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Literal, TypedDict

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, Field, StrictBool, field_validator

Status = Literal["drafting", "review", "approved", "cancelled", "sent", "simulated", "failed", "uncertain", "duplicate"]
Action = Literal["edit", "revise", "approve", "cancel"]


class UserDetails(BaseModel):
    recipient_name: str = Field(default="", description="Recipient name explicitly stated, otherwise empty")
    recipient_email: str = Field(default="", description="One email address explicitly stated, otherwise empty")
    mail_reason: str = Field(default="", description="Purpose and factual details from the request; never invent")


class DraftEmail(BaseModel):
    subject: str = Field(description="Concise subject line, no line breaks", max_length=200)
    body: str = Field(description="Plain-text email body, preserving supplied facts", max_length=20000)


class ReviewDecision(BaseModel):
    action: Action
    recipient_email: str = Field(default="", max_length=320)
    subject: str = Field(default="", max_length=200)
    body: str = Field(default="", max_length=20000)
    feedback: str = Field(default="", max_length=3000)
    confirmed: StrictBool = False
    revision: int = Field(ge=0)


class ApprovedEmail(BaseModel):
    recipient_email: str
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)

    @field_validator("recipient_email")
    @classmethod
    def validate_address(cls, value: str) -> str:
        value = value.strip()
        if "\r" in value or "\n" in value:
            raise ValueError("Enter one valid recipient email address.")
        try:
            return validate_email(value, check_deliverability=False, allow_smtputf8=False).normalized
        except EmailNotValidError as exc:
            raise ValueError("Enter one valid recipient email address.") from exc

    @field_validator("subject")
    @classmethod
    def validate_subject(cls, value: str) -> str:
        if "\r" in value or "\n" in value or not value.strip():
            raise ValueError("Subject must be nonempty and on one line.")
        return value.strip()

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Email body cannot be blank.")
        if re.search(r"\[(?:your name|sender name|recipient name|company name|email address|insert date|date|your email)\]", value, flags=re.I):
            raise ValueError("Replace unresolved email placeholders before sending.")
        return value.strip()

    def fingerprint(self) -> str:
        payload = json.dumps(self.model_dump(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class DeliveryResult(BaseModel):
    status: Literal["sent", "simulated", "failed", "uncertain", "duplicate"]
    message: str


class EmailState(TypedDict, total=False):
    workflow_id: str
    question: str
    sender_name: str
    recipient_name: str
    recipient_email: str
    mail_reason: str
    subject: str
    body: str
    feedback: str
    revision: int
    feedback_count: int
    status: Status
    route: str
    notice: str
    approved_hash: str
    res: str
