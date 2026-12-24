"""LangGraph state machine: extraction -> draft -> HITL -> revision or delivery."""
from __future__ import annotations

from uuid import uuid4
import re

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from ledger import DeliveryLedger
from llm_service import Composer
from schemas import ApprovedEmail, DeliveryResult, EmailState, ReviewDecision
from send_email import EmailDelivery


def initial_state(question: str, sender_name: str = "") -> EmailState:
    return {
        "workflow_id": str(uuid4()), "question": question.strip(), "sender_name": sender_name.strip(),
        "recipient_name": "", "recipient_email": "", "mail_reason": "", "subject": "", "body": "",
        "feedback": "", "revision": 0, "feedback_count": 0, "status": "drafting",
        "route": "", "notice": "", "approved_hash": "", "res": "",
    }


def build_graph(composer: Composer, delivery: EmailDelivery, ledger: DeliveryLedger, *, checkpointer=None):
    """Dependency injection enables offline tests without Gmail or an LLM account."""
    def retriever_node(state: EmailState) -> dict:
        try:
            details = composer.extract(state["question"])
            # Only exact addresses explicitly present in the request are eligible.
            explicit = re.findall(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", state["question"])
            unique = {item.casefold(): item for item in explicit}
            address = unique.get(details.recipient_email.strip().casefold(), "")
            if not address and len(unique) == 1:
                address = next(iter(unique.values()))
            return {"recipient_name": details.recipient_name, "recipient_email": address,
                    "mail_reason": details.mail_reason or state["question"]}
        except Exception:
            return {"mail_reason": state["question"], "notice": "Extraction failed. Enter the recipient manually."}

    def draft_node(state: EmailState) -> dict:
        try:
            draft = composer.draft(state)
            return {"subject": draft.subject, "body": draft.body, "status": "review",
                    "revision": state["revision"] + 1, "approved_hash": ""}
        except Exception:
            return {"status": "review", "approved_hash": "", "notice": "Drafting failed. Edit the fields manually or request a revision."}

    def revise_node(state: EmailState) -> dict:
        try:
            draft = composer.revise(state)
            return {"subject": draft.subject, "body": draft.body, "revision": state["revision"] + 1,
                    "status": "review", "approved_hash": "", "notice": "Draft revised. Review the changes before sending."}
        except Exception:
            return {"status": "review", "approved_hash": "",
                    "notice": "Revision unavailable. Your previous draft is preserved; edit it manually or try fresh feedback."}

    def review_node(state: EmailState) -> dict:
        # No side effects before interrupt: LangGraph replays this node on resume.
        raw = interrupt({
            "kind": "email_review", "revision": state["revision"],
            "recipient_email": state["recipient_email"], "subject": state["subject"], "body": state["body"],
        })
        try:
            choice = ReviewDecision.model_validate(raw)
        except ValidationError:
            return {"route": "review", "status": "review", "approved_hash": "",
                    "notice": "Choose an explicit review action. Nothing was sent."}

        if choice.revision != state["revision"]:
            return {"route": "review", "status": "review", "approved_hash": "", "notice": "Stale draft. Review the latest version."}
        if choice.action == "cancel":
            return {"route": "cancel", "approved_hash": ""}

        changes = {"recipient_email": choice.recipient_email.strip(), "subject": choice.subject,
                   "body": choice.body, "approved_hash": "", "status": "review"}
        if choice.action == "edit":
            return {**changes, "route": "review", "revision": state["revision"] + 1, "notice": "Changes saved."}
        if choice.action == "revise":
            if not choice.feedback.strip():
                return {**changes, "route": "review", "revision": state["revision"] + 1, "notice": "Enter feedback before requesting a revision."}
            return {**changes, "route": "revise", "feedback": choice.feedback.strip(),
                    "feedback_count": state["feedback_count"] + 1, "revision": state["revision"] + 1}
        if not choice.confirmed:
            return {**changes, "route": "review", "revision": state["revision"] + 1, "notice": "Explicit send confirmation is required."}
        try:
            approved = ApprovedEmail(recipient_email=choice.recipient_email, subject=choice.subject, body=choice.body)
        except ValidationError:
            return {**changes, "route": "review", "revision": state["revision"] + 1,
                    "notice": "Enter one valid recipient, a nonempty single-line subject and a nonempty body without unresolved placeholders."}
        return {**approved.model_dump(), "route": "send", "status": "approved",
                "approved_hash": approved.fingerprint(), "notice": ""}

    def cancel_node(state: EmailState) -> dict:
        return {"status": "cancelled", "res": "Cancelled. No email was sent.", "approved_hash": ""}

    def send_node(state: EmailState) -> dict:
        try:
            draft = ApprovedEmail(recipient_email=state["recipient_email"], subject=state["subject"], body=state["body"])
        except ValidationError:
            return {"status": "failed", "res": "Invalid email. Nothing was sent."}
        if state.get("status") != "approved" or state.get("approved_hash") != draft.fingerprint():
            return {"status": "failed", "res": "Approval missing or draft changed. Nothing was sent."}
        try:
            if not ledger.claim(state["workflow_id"]):
                return {"status": "duplicate", "res": "A delivery attempt already exists. Check Gmail Sent before sending again."}
        except Exception:
            return {"status": "failed", "res": "Could not record delivery safely. Nothing was sent."}
        try:
            # A missing or malformed transport result must never crash the graph after a claim.
            result = DeliveryResult.model_validate(delivery.send(draft))
        except Exception:
            result = DeliveryResult(status="uncertain",
                message="Delivery outcome unknown. Check Gmail Sent before trying again.")
        try:
            ledger.finish(state["workflow_id"], result.status, result.message)
        except Exception:
            # Claim remains; prevent repeated delivery even if outcome recording fails.
            pass
        return {"status": result.status, "res": result.message}

    graph = StateGraph(EmailState)
    for name, node in (("retriever", retriever_node), ("draft", draft_node), ("review", review_node),
                       ("revise", revise_node), ("send", send_node), ("cancel", cancel_node)):
        graph.add_node(name, node)
    graph.add_edge(START, "retriever")
    graph.add_edge("retriever", "draft")
    graph.add_edge("draft", "review")
    graph.add_conditional_edges("review", lambda state: state["route"],
                                {"review": "review", "revise": "revise", "send": "send", "cancel": "cancel"})
    graph.add_edge("revise", "review")
    graph.add_edge("send", END)
    graph.add_edge("cancel", END)
    return graph.compile(checkpointer=checkpointer if checkpointer is not None else InMemorySaver())
