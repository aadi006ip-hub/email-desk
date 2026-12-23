"""Run a complete offline LangGraph workflow in the terminal."""
from tempfile import TemporaryDirectory
from uuid import uuid4

from langgraph.types import Command

from agent import build_graph, initial_state
from config import Settings
from ledger import DeliveryLedger
from llm_service import DemoComposer
from send_email import EmailDelivery


def main():
    with TemporaryDirectory() as directory:
        graph = build_graph(DemoComposer(), EmailDelivery(Settings()), DeliveryLedger(f"{directory}/demo.sqlite"))
        config = {"configurable": {"thread_id": str(uuid4())}}
        result = graph.invoke(initial_state("Write a leave request to alex@example.com.", "Amit Singh"), config)
        print("Review paused:", bool(result.get("__interrupt__")))
        print(f"To: {result['recipient_email']}\nSubject: {result['subject']}\n\n{result['body']}\n")
        # This command uses only the simulator, never SMTP.
        decision = {
            "action": "approve", "revision": result["revision"], "confirmed": True,
            "recipient_email": result["recipient_email"], "subject": result["subject"], "body": result["body"],
        }
        final = graph.invoke(Command(resume=decision), config)
        print(final["res"])


if __name__ == "__main__":
    main()
