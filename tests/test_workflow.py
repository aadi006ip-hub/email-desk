from unittest.mock import Mock
from concurrent.futures import ThreadPoolExecutor

import pytest
from langgraph.types import Command

from agent import build_graph, initial_state
from ledger import DeliveryLedger
from schemas import DeliveryResult, DraftEmail, UserDetails


class FakeComposer:
    def extract(self, question):
        return UserDetails(recipient_name="Alex", recipient_email="alex@example.com", mail_reason=question)

    def draft(self, state):
        return DraftEmail(subject="Leave request", body="Hello Alex,\n\nPlease approve my leave.\n\nBest regards,\n[Your Name]")

    def revise(self, state):
        assert state["feedback"]
        return DraftEmail(subject=state["subject"], body=state["body"].replace("[Your Name]", "Amit Singh"))


@pytest.fixture
def setup(tmp_path):
    delivery = Mock()
    delivery.send.return_value = DeliveryResult(status="sent", message="SMTP accepted")
    ledger = DeliveryLedger(str(tmp_path / "ledger.sqlite"))
    graph = build_graph(FakeComposer(), delivery, ledger)
    return graph, delivery, ledger


def cfg(thread="test"):
    return {"configurable": {"thread_id": thread}}


def start(graph, thread="test", state=None):
    return graph.invoke(state or initial_state("Send leave request to alex@example.com"), cfg(thread))


def review(graph, action, thread="test", **overrides):
    current = graph.get_state(cfg(thread)).values
    data = {"action": action, "revision": current["revision"], "recipient_email": current["recipient_email"],
            "subject": current["subject"], "body": current["body"], "confirmed": False, "feedback": ""}
    data.update(overrides)
    return graph.invoke(Command(resume=data), cfg(thread))


def test_draft_pauses_and_never_sends(setup):
    graph, delivery, _ = setup
    result = start(graph)
    assert result["status"] == "review"
    assert result["__interrupt__"]
    delivery.send.assert_not_called()


def test_feedback_uses_existing_draft(setup):
    graph, delivery, _ = setup
    start(graph)
    result = review(graph, "revise", feedback="Replace [Your Name] with Amit Singh.")
    assert "Amit Singh" in result["body"]
    assert "[Your Name]" not in result["body"]
    assert result["status"] == "review"
    delivery.send.assert_not_called()


def test_edit_stays_in_review(setup):
    graph, delivery, _ = setup
    start(graph)
    result = review(graph, "edit", subject="Updated subject")
    assert result["subject"] == "Updated subject" and result["status"] == "review"
    delivery.send.assert_not_called()


@pytest.mark.parametrize("value", ["", "Yes", "Send now", {"action":"unknown"}])
def test_unstructured_resume_never_sends(setup, value):
    graph, delivery, _ = setup
    start(graph)
    graph.invoke(Command(resume=value), cfg())
    delivery.send.assert_not_called()


def test_approval_without_confirmation_cannot_send(setup):
    graph, delivery, _ = setup
    start(graph)
    result = review(graph, "approve")
    assert result["status"] == "review"
    delivery.send.assert_not_called()


@pytest.mark.parametrize("address", ["", "invalid", "alex@example.com,bob@example.com", "alex@example.com\nBcc: other@example.com"])
def test_bad_address_cannot_send(setup, address):
    graph, delivery, _ = setup
    start(graph)
    result = review(graph, "approve", confirmed=True, recipient_email=address)
    assert result["status"] == "review"
    delivery.send.assert_not_called()


def test_approval_sends_exact_user_edited_message(setup):
    graph, delivery, _ = setup
    start(graph)
    result = review(graph, "approve", confirmed=True, recipient_email="bob@example.com",
                    body="Edited by user", subject="Final subject")
    assert result["status"] == "sent"
    delivery.send.assert_called_once()
    actual = delivery.send.call_args.args[0]
    assert actual.model_dump() == {"recipient_email": "bob@example.com", "body": "Edited by user", "subject": "Final subject"}


def test_stale_review_rejected(setup):
    graph, delivery, _ = setup
    start(graph)
    review(graph, "edit", subject="Changed")
    result = review(graph, "approve", confirmed=True, revision=1)
    assert result["status"] == "review"
    delivery.send.assert_not_called()


def test_cancel_never_sends(setup):
    graph, delivery, _ = setup
    start(graph)
    assert review(graph, "cancel")["status"] == "cancelled"
    delivery.send.assert_not_called()


def test_replay_same_workflow_is_blocked(setup):
    graph, delivery, _ = setup
    initial = initial_state("Send leave request to alex@example.com")
    start(graph, "a", initial)
    assert review(graph, "approve", "a", confirmed=True, body="Final body")["status"] == "sent"
    start(graph, "b", initial)
    assert review(graph, "approve", "b", confirmed=True, body="Final body")["status"] == "duplicate"
    delivery.send.assert_called_once()


def test_hallucinated_recipient_removed(setup):
    graph, delivery, _ = setup
    result = start(graph, state=initial_state("Write leave request without an email address."))
    assert not result["recipient_email"]
    delivery.send.assert_not_called()


def test_ledger_concurrent_claim_only_once(setup):
    _, _, ledger = setup
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(ledger.claim, ["same-id"] * 8))
    assert sum(results) == 1

def test_unresolved_placeholder_is_blocked(setup):
    graph, delivery, _ = setup
    start(graph)
    result = review(graph, "approve", confirmed=True)
    assert result["status"] == "review"
    assert "placeholder" in result["notice"]
    delivery.send.assert_not_called()


def test_none_resume_library_rejects_without_sending(setup):
    graph, delivery, _ = setup
    start(graph)
    # Command(resume=None) is not a valid structured action. Some LangGraph
    # versions reject it before our review node runs; either way, no send.
    try:
        graph.invoke(Command(resume=None), cfg())
    except (ValueError, RuntimeError, UnboundLocalError):
        pass
    delivery.send.assert_not_called()


def test_missing_transport_result_does_not_leave_approved_state(setup):
    graph, delivery, ledger = setup
    delivery.send.return_value = None
    data = start(graph)
    result = review(graph, "approve", confirmed=True, body="Final body")
    assert result["status"] == "uncertain"
    assert ledger.result(data["workflow_id"]).status == "uncertain"
    delivery.send.assert_called_once()


def test_delivery_exception_is_recorded(setup):
    graph, delivery, ledger = setup
    delivery.send.side_effect = RuntimeError("unexpected failure")
    data = start(graph)
    result = review(graph, "approve", confirmed=True, body="Final body")
    assert result["status"] == "uncertain"
    assert ledger.result(data["workflow_id"]).status == "uncertain"


def test_preexisting_ledger_migrates_without_removing_claim(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.sqlite")
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE delivery_attempts(workflow_id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        conn.execute("INSERT INTO delivery_attempts(workflow_id,status) VALUES('old','claimed')")
    ledger = DeliveryLedger(path)
    assert not ledger.claim("old")
    assert ledger.result("old").status == "uncertain"
    ledger.finish("old", "sent", "Accepted")
    assert ledger.result("old").message == "Accepted"
