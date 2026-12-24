"""Email Desk: a session-isolated Streamlit interface for the LangGraph workflow."""
from __future__ import annotations

import hmac
import logging
from uuid import uuid4

import streamlit as st
from langgraph.types import Command

from agent import build_graph, initial_state
from config import CONFIG_KEYS, Settings
from ledger import DeliveryLedger
from llm_service import DemoComposer, GroqComposer
from send_email import EmailDelivery
from schemas import ApprovedEmail
from pydantic import ValidationError

logger = logging.getLogger(__name__)

st.set_page_config(page_title="Email Desk | Email assistant", page_icon="✉️", layout="wide",
                   initial_sidebar_state="expanded")

# Static presentation only; user text is never interpolated into HTML.
st.markdown("""
<style>
:root {--mf-accent:#6558D9;}
[data-testid="stAppViewContainer"] {background:linear-gradient(145deg,#F7F9FD 0%,#F2F1FA 65%,#EDF4FD 100%);}
[data-testid="stSidebar"] {background:#121B30; color:#E7ECFA;}
[data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label {color:#E7ECFA;}
[data-testid="stSidebar"] [data-testid="stButton"] button {background:#22314F;color:#EDF1FD;border:1px solid #374763;}
[data-testid="stSidebar"] [data-testid="stButton"] button:hover {background:#374B78;color:#fff;}
.block-container {max-width:1180px;padding-top:2.1rem;padding-bottom:3rem;}
.mf-brand {display:flex;align-items:center;gap:12px;padding:12px 0 20px;}
.mf-logo {width:39px;height:39px;background:#6558D9;color:white;border-radius:12px;display:grid;place-items:center;font-size:23px;}
.mf-brand-name {font-size:23px;font-weight:800;letter-spacing:-.7px;color:#192342;}
.mf-kicker {font-size:11px;text-transform:uppercase;letter-spacing:1.9px;color:#6558D9;font-weight:750;}
.mf-hero {background:linear-gradient(117deg,#182645,#37467D);border-radius:20px;padding:25px 27px;color:white;margin-bottom:19px;}
.mf-hero h1 {font-size:31px;line-height:1.18;margin:5px 0 9px;color:#fff;letter-spacing:-1px;}
.mf-hero p {color:#D8E0F7;font-size:14px;margin:0;}
.mf-hero .mf-kicker{color:#C1BAFF;}
.mf-panel {background:#fff;border:1px solid #E1E5F0;border-radius:14px;padding:13px 15px;margin-bottom:8px;}
.mf-panel-title {font-size:11px;text-transform:uppercase;font-weight:800;letter-spacing:1px;color:#65728F;}
.mf-panel-value {font-size:17px;font-weight:750;color:#202942;margin-top:3px;}
.mf-step {border-left:3px solid #C9D0E6;padding:10px 12px;color:#4D5871;font-size:13px;margin:3px 0 6px;}
.mf-step b {color:#24304E;}
.mf-step.active {border-left-color:#6558D9;background:#F1EFFF;border-radius:0 10px 10px 0;color:#4D40B4;}
[data-testid="stForm"] {background:#fff;border:1px solid #DDE3F0;border-radius:16px;padding:1.1rem 1.2rem;}
[data-testid="stTextArea"] textarea,[data-testid="stTextInput"] input {background:#F8FAFE;}
[data-testid="stButton"] button,[data-testid="stFormSubmitButton"] button {border-radius:10px;font-weight:650;}
[data-testid="stButton"] button[kind="primary"],[data-testid="stFormSubmitButton"] button[kind="primary"] {background:#6558D9;border-color:#6558D9;color:#fff;}
@media (max-width:640px){.mf-hero {padding:19px}.mf-hero h1{font-size:25px}.block-container{padding-top:1.2rem;}}
</style>
""", unsafe_allow_html=True)

# Read secrets explicitly on each rerun, not a stale environment copy.
try:
    overrides = {key: st.secrets[key] for key in CONFIG_KEYS if key in st.secrets}
except FileNotFoundError:
    overrides = {}
try:
    settings = Settings.from_env(overrides)
    settings.validate()
except (ValueError, TypeError) as exc:
    st.error(str(exc))
    st.stop()

# A compiled graph closes over its original transport and credentials. Do not reuse
# it or its approval state when the configuration changes.
signature = settings.fingerprint()
if st.session_state.get("configuration_signature") != signature:
    st.session_state.clear()
    st.session_state.configuration_signature = signature

# Protect all configured AI usage and any live send behind an owner access gate.
if settings.protected and not st.session_state.get("authenticated", False):
    st.markdown("## ✉️ Email Desk")
    st.caption("Private workspace · Sign in to continue")
    with st.form("login"):
        code = st.text_input("Workspace access code", type="password")
        login = st.form_submit_button("Unlock workspace", type="primary")
    if login:
        if hmac.compare_digest(code.encode("utf-8"), settings.access_code.encode("utf-8")):
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("Incorrect access code.")
    st.stop()

if "graph" not in st.session_state:
    try:
        composer = GroqComposer(settings.groq_api_key, settings.groq_model) if settings.groq_api_key else DemoComposer()
        ledger = DeliveryLedger(settings.ledger_path)
        st.session_state.graph = build_graph(composer, EmailDelivery(settings), ledger)
        st.session_state.ledger = ledger
        st.session_state.workflows = {}
        st.session_state.active = None
    except Exception as exc:
        logger.warning("Workspace initialization failed: %s", type(exc).__name__)
        st.error("Could not initialize the workspace. Check the AI configuration and writable ledger path.")
        st.stop()

graph = st.session_state.graph
ledger = st.session_state.ledger
workflows = st.session_state.workflows


def config_for(thread: str) -> dict:
    return {"configurable": {"thread_id": thread}, "recursion_limit": 50}


def review_pending(checkpoint) -> bool:
    return any(getattr(task, "interrupts", ()) for task in checkpoint.tasks)


def snapshot(thread: str) -> dict:
    try:
        checkpoint = graph.get_state(config_for(thread))
        state = dict(checkpoint.values or {})
        if state.get("status") in {"review", "approved", "drafting"} and not review_pending(checkpoint):
            # If a delivery claim was already made, recover the stored outcome;
            # never automatically resume a send after an interrupted request.
            outcome = ledger.result(state["workflow_id"]) if state.get("workflow_id") else None
            if outcome:
                state.update(status=outcome.status, res=outcome.message)
            else:
                state.update(status="failed", res="Workflow was interrupted before a recorded delivery. Start a new email; if you approved a live send, check Gmail Sent first.")
        elif not state:
            state = {"status": "failed", "res": "This checkpoint is no longer available. Start a fresh email. Check Gmail Sent if you previously approved delivery."}
        return state
    except Exception as exc:
        logger.warning("Checkpoint read failed: %s", type(exc).__name__)
        return {"status": "uncertain", "res": "Could not read the workflow state. Check Gmail Sent before creating another email."}



def start_workflow(request: str, sender: str) -> None:
    thread = str(uuid4())
    graph.invoke(initial_state(request, sender), config_for(thread))
    workflows[thread] = request.strip()[:96]
    st.session_state.active = thread


def resume_workflow(thread: str, action: str, state: dict, recipient: str,
                    subject: str, body: str, feedback: str, confirmed: bool) -> None:
    checkpoint = graph.get_state(config_for(thread))
    if not review_pending(checkpoint) or checkpoint.values.get("revision") != state.get("revision"):
        raise ValueError("This review is no longer pending.")
    graph.invoke(Command(resume={"action": action, "revision": state["revision"],
                                 "recipient_email": recipient, "subject": subject,
                                 "body": body, "feedback": feedback, "confirmed": confirmed}),
                 config_for(thread))


with st.sidebar:
    st.title("✉️ Email Desk")
    st.caption("AI EMAIL WORKSPACE")
    st.write("Draft · Review · Deliver")
    if st.button("＋ New email", use_container_width=True):
        st.session_state.active = None
        st.rerun()
    st.divider()
    st.markdown("#### Conversations")
    if workflows:
        for thread, title in reversed(list(workflows.items())):
            current = snapshot(thread)
            icon = {"sent": "✓", "simulated": "✓", "cancelled": "×", "failed": "!", "uncertain": "!"}.get(current.get("status"), "○")
            if st.button(f"{icon}  {title}", key=f"history-{thread}", use_container_width=True):
                st.session_state.active = thread
                st.rerun()
    else:
        st.caption("Your drafted emails will appear here.")
    st.divider()
    st.markdown("#### Environment")
    st.write("🔐 Live Gmail" if settings.live else "🧪 Safe demo")
    if settings.live:
        st.caption(settings.transport_label)
    st.caption("Groq AI enabled" if settings.groq_api_key else "Offline template demo")
    st.caption("History is kept in this browser session only.")
    if settings.protected:
        if st.button("Lock workspace", use_container_width=True):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()

st.markdown('<div class="mf-brand"><div class="mf-logo">✉</div><div class="mf-brand-name">Email Desk</div></div>', unsafe_allow_html=True)
st.markdown('<div class="mf-hero"><div class="mf-kicker">Agentic email assistant</div><h1>Your words. Your approval. Your email.</h1><p>Turn a natural-language request into a ready-to-send email, refine the draft, and stay in control of delivery.</p></div>', unsafe_allow_html=True)
if settings.live:
    st.info("Live delivery is enabled. Gmail will only be contacted after you explicitly approve an email.")
elif settings.groq_api_key:
    st.info("AI preview mode: Groq drafts real content, but sending is simulated.")
else:
    st.info("Offline demo: sample templates demonstrate the workflow. No AI API or real email delivery is used.")

active = st.session_state.active
state = snapshot(active) if active else {}
status = state.get("status", "drafting")
phase = "Compose" if not active else ("Review" if status in {"drafting", "review", "approved"} else "Complete")
m1, m2, m3 = st.columns(3)
for col, label, value in [(m1, "Workflow", phase), (m2, "AI revisions", str(state.get("feedback_count", 0))),
                           (m3, "Delivery", settings.transport_label if settings.live else "Simulation")]:
    with col:
        st.markdown(f'<div class="mf-panel"><div class="mf-panel-title">{label}</div><div class="mf-panel-value">{value}</div></div>', unsafe_allow_html=True)

left, right = st.columns([2.35, 1], gap="large")

with right:
    st.markdown("### Workflow")
    steps = [("1. Describe", "Tell us what you want to send."), ("2. Draft", "Extract key details and write the email."),
             ("3. Review", "Edit, request AI revisions, or cancel."), ("4. Deliver", "Send only after explicit approval.")]
    selected = 0 if not active else (2 if phase == "Review" else 3)
    for idx, (title, detail) in enumerate(steps):
        cls = "mf-step active" if idx == selected else "mf-step"
        st.markdown(f'<div class="{cls}"><b>{title}</b><br>{detail}</div>', unsafe_allow_html=True)
    st.markdown("### Safety")
    st.caption("Human approval binds the actual recipient, subject and message. A delivery claim prevents replay of the same workflow.")
    if settings.live:
        if settings.allow_any_recipient:
            st.caption("Send to any valid recipient after explicit approval.")
        else:
            st.caption("Live sends are limited to the configured recipient allowlist.")
    else:
        st.caption("Demo mode never contacts Gmail.")

with left:
    if active is None:
        st.markdown("### Compose an email")
        st.caption("Specify the recipient, reason, important dates, and desired tone.")
        with st.form("compose"):
            sender = st.text_input("Your display name (optional)", max_chars=120, placeholder="e.g. Aditya Raj")
            request = st.text_area("What would you like to send?", height=180, max_chars=4000,
                                   placeholder="Write a professional leave request to manager@example.com for 15–17 January. Keep it polite and concise.")
            create = st.form_submit_button("Generate draft", type="primary", use_container_width=True)
        if create:
            if not request.strip():
                st.warning("Describe the email you want to create.")
            else:
                with st.spinner("Extracting details and preparing the draft…"):
                    try:
                        start_workflow(request, sender)
                    except Exception:
                        st.session_state.active = None
                        st.error("Unable to start the workflow. Try again.")
                    else:
                        st.rerun()
        st.markdown("#### Ideas to get started")
        st.caption("Try a leave application · internship follow-up · meeting request · professional introduction.")
    else:
        st.markdown("### Email workspace")
        with st.expander("Original request", expanded=False):
            st.write(state.get("question", ""))
        if state.get("notice") and status == "review":
            st.info(state["notice"])
        if status == "review":
            st.caption("Review and edit the exact content below. Nothing will be sent until you approve it.")
            if settings.live:
                if settings.allow_any_recipient:
                    st.caption("Enter any valid recipient email address.")
                else:
                    st.caption("Use an address in your allowed recipient list.")
                st.caption(f"Sending from: {settings.sender_email}")
            revision = state.get("revision", 0)
            with st.form(f"review-{active}-{revision}"):
                recipient = st.text_input("To", value=state.get("recipient_email", ""), max_chars=320,
                                          placeholder="recipient@example.com")
                subject = st.text_input("Subject", value=state.get("subject", ""), max_chars=200)
                body = st.text_area("Message", value=state.get("body", ""), height=300, max_chars=20000)
                feedback = st.text_area("Revision instructions (optional)", height=85, max_chars=3000,
                                        placeholder="Make it more concise and sign it with my name.")
                confirmed = st.checkbox("I have reviewed the recipient, subject and message and approve delivery.")
                a, b = st.columns(2)
                with a:
                    save = st.form_submit_button("Save edits", use_container_width=True)
                    cancel = st.form_submit_button("Cancel draft", use_container_width=True)
                with b:
                    revise = st.form_submit_button("Revise with AI" if settings.groq_api_key else "Demo revision", use_container_width=True)
                    approve = st.form_submit_button("Approve & send" if settings.live else "Approve & simulate", type="primary", use_container_width=True)
            selected_action = ("cancel" if cancel else "edit" if save else "revise" if revise else "approve" if approve else None)
            if selected_action:
                if selected_action == "approve" and not confirmed:
                    st.warning("Confirm that you have reviewed the email before approving.")
                elif selected_action == "approve":
                    # Validate before resuming so mistakes leave the entered draft editable.
                    try:
                        approved = ApprovedEmail(recipient_email=recipient, subject=subject, body=body)
                    except ValidationError:
                        st.warning("Enter one valid recipient, a nonempty single-line subject and a message without unresolved placeholders.")
                    else:
                        if settings.live and not settings.recipient_allowed(approved.recipient_email):
                            st.warning("This recipient is not on the delivery allowlist. Correct the address or update ALLOWED_RECIPIENTS in Secrets.")
                        else:
                            try:
                                with st.spinner("Sending approved email…"):
                                    resume_workflow(active, selected_action, state, recipient, subject, body, feedback, confirmed)
                                st.rerun()
                            except Exception as exc:
                                logger.warning("Review resume failed: %s", type(exc).__name__)
                                st.rerun()
                else:
                    try:
                        with st.spinner("Processing your review…"):
                            resume_workflow(active, selected_action, state, recipient, subject, body, feedback, confirmed)
                        st.rerun()
                    except Exception as exc:
                        logger.warning("Review action failed: %s", type(exc).__name__)
                        st.error("The workflow could not complete. Check the current status before trying again.")
        elif status in {"sent", "simulated", "cancelled", "failed", "uncertain", "duplicate"}:
            st.markdown("### Delivery result")
            (st.success if status in {"sent", "simulated"} else st.info if status == "cancelled" else st.warning)(state.get("res", "Workflow complete."))
            st.text_input("To", value=state.get("recipient_email", ""), disabled=True)
            st.text_input("Subject", value=state.get("subject", ""), disabled=True)
            st.text_area("Final message", value=state.get("body", ""), height=250, disabled=True)
            if st.button("Compose another email", type="primary", use_container_width=True):
                st.session_state.active = None
                st.rerun()
        else:
            st.warning("Workflow is not awaiting review. Start a new email if this session was interrupted. If you approved a live send, check Gmail Sent before retrying.")

st.divider()
st.caption("Email Desk · LangGraph · Human-in-the-loop · Gmail")
