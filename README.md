<p align="center">
  <img src="assets/email-desk-logo.png" alt="Email Desk logo" width="140">
</p>
<h1 align="center">Email Desk</h1>
<h3 align="center">Agentic AI Email Assistant</h3>
<p align="center">Draft. Review. Deliver.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat&amp;logo=python&amp;logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/LangGraph-167B86?style=flat&amp;logo=langgraph&amp;logoColor=white" alt="LangGraph">
  <img src="https://img.shields.io/badge/LangChain-188669?style=flat&amp;logo=langchain&amp;logoColor=white" alt="LangChain">
  <img src="https://img.shields.io/badge/Groq%20LLM-F55036?style=flat" alt="Groq LLM">
  <img src="https://img.shields.io/badge/Gmail%20API-EA4335?style=flat&amp;logo=gmail&amp;logoColor=white" alt="Gmail API">
  <img src="https://img.shields.io/badge/OAuth%202.0-445B78?style=flat" alt="OAuth 2.0">
  <img src="https://img.shields.io/badge/SQLite-1867A0?style=flat&amp;logo=sqlite&amp;logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/Streamlit-FF4B4B?style=flat&amp;logo=streamlit&amp;logoColor=white" alt="Streamlit">
</p>

<p align="center">&nbsp;</p>
<p align="center">
  <a href="https://email-desk-2zezdrugnbu5vttzxkgnxy.streamlit.app/">
    <img src="https://img.shields.io/badge/LAUNCH%20EMAIL%20DESK-713DE0?style=for-the-badge&amp;logo=streamlit&amp;logoColor=white" alt="Launch Email Desk">
  </a>
</p>

<p align="center"><sub>The live workspace requires authorized access.</sub></p>

---

## Overview

Email Desk is an agentic AI email assistant that turns natural-language requests into email drafts, supports manual edits and AI revisions, and sends the final email only after explicit human approval.

## Features

- Groq-powered recipient extraction, drafting and feedback-based revision.
- LangGraph workflow with human-in-the-loop interruption and conditional routing.
- Gmail API delivery via HTTPS and OAuth 2.0 (recommended for Streamlit Cloud); optional Gmail STARTTLS for local use.
- Dynamic recipients in private live mode, configurable recipient allowlist, validated drafts, sender-account verification and SQLite delivery claims.
- Private access-code gate, session-local conversation history, and a credential-free demo.

**Tech stack:** Python, LangGraph, LangChain, Groq (GPT-OSS 20B), Streamlit, Pydantic, Gmail API, OAuth 2.0, SMTP, SQLite, Pytest.

## Workflow

```mermaid
flowchart TD
    A[Describe email] --> B[Extract recipient and purpose]
    B --> C[Generate draft]
    C --> D{Human review}
    D -->|Edit| D
    D -->|Feedback| E[Revise draft]
    E --> D
    D -->|Cancel| F[Stop]
    D -->|Approve| G[Validate content and claim delivery]
    G --> H[Send using Gmail API or SMTP]
    H --> I[Display delivery result]
```

The LLM does not have a send tool. The separate delivery node runs only after a structured approval (LangGraph `interrupt()` and `Command(resume=...)`) and checks the exact approved content. The approval workflow does not automatically retry an uncertain send.

## Project structure

```text
email-desk/
├── app.py                    # Streamlit UI
├── agent.py                  # LangGraph workflow
├── llm_service.py            # AI composition and safe demo
├── schemas.py                # Typed state and validation
├── config.py                 # Configuration and allowlist
├── send_email.py             # Gmail API and SMTP delivery
├── setup_gmail.py            # One-time local OAuth authorization
├── ledger.py                 # SQLite delivery claims
├── tests/                    # Workflow, transport and UI tests
├── .github/workflows/ci.yml   # Automated tests
├── .streamlit/               # Theme and example secrets (not actual secrets)
├── .env.example
├── .gitignore
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

## Run locally

Python 3.12 is the tested runtime.

```powershell
# Windows PowerShell, from the project directory
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m streamlit run app.py
```

On macOS/Linux, activate with `source .venv/bin/activate` and copy the template with `cp .env.example .env`. Do not overwrite an existing .env without backing it up privately.

By default the app runs in offline demo mode at http://localhost:8501.

## Enable real AI and Gmail delivery

### 1. Prepare Groq and access code

Create a key at [Groq Console](https://console.groq.com/keys). Set a unique access code of at least 16 characters, for example generated with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(24))"
```

### 2. Authorize Gmail API (recommended for Streamlit Cloud)

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create or select a project.
2. Enable the [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com).
3. In Google Auth Platform, configure Branding and Audience. For a personal Gmail account, use External; if in Testing, add your own Gmail as a test user.
4. Configure the requested scopes in Data Access: `https://www.googleapis.com/auth/gmail.send`, `openid` and `https://www.googleapis.com/auth/userinfo.email`. They permit sending and identifying the authorized account, not reading inbox messages.
5. Under Clients, create an OAuth client of type **Desktop app**. Download its JSON to a private location outside the repository.
6. On your computer, with dependencies installed, run:

```powershell
python setup_gmail.py --credentials "C:\Users\YOUR_NAME\Downloads\client_secret.json" --email "you@gmail.com"
```

7. Sign in with the intended Gmail account in the browser and grant the requested permissions. This setup does not send an email.
8. The helper creates `data/gmail_oauth.toml` containing four private configuration values. Copy those lines directly into your local `.streamlit/secrets.toml` or Streamlit dashboard's Secrets editor. To renew a token, run the helper with `--overwrite`.

Google external apps in Testing generally receive refresh tokens that expire after seven days. Reauthorize when necessary. For longer-term operation, review Google's publishing and applicable verification requirements. Do not ignore or try to bypass OAuth warnings or organizational policies.

Official references: [Gmail API setup](https://developers.google.com/workspace/gmail/api/quickstart/python), [OAuth token lifetime](https://developers.google.com/identity/protocols/oauth2).

### 3. Configure live mode

For local use, create a private `.streamlit/secrets.toml`. For cloud use, enter the following in the Streamlit dashboard Secrets editor (TOML). Replace the four Gmail values with the values generated by the helper.

```toml
APP_MODE = "live"
GROQ_API_KEY = "YOUR_NEW_GROQ_KEY"
GROQ_MODEL = "openai/gpt-oss-20b"
APP_ACCESS_CODE = "YOUR_PRIVATE_ACCESS_CODE"

EMAIL_TRANSPORT = "gmail_api"
SENDER_EMAIL = "you@gmail.com"
ALLOWED_RECIPIENTS = "you@gmail.com"
ALLOW_ANY_RECIPIENT = "false"
GMAIL_CLIENT_ID = "FROM_OAUTH_HELPER"
GMAIL_CLIENT_SECRET = "FROM_OAUTH_HELPER"
GMAIL_REFRESH_TOKEN = "FROM_OAUTH_HELPER"
LEDGER_PATH = "data/delivery.sqlite3"
```

Start by allowing only your own address. For trusted recipients, use comma-separated addresses. An empty allowlist permits only the sender's own address; wildcards are not supported. For a private, single-owner live workspace, set `ALLOW_ANY_RECIPIENT = "true"` to send to any valid recipient entered in the prompt or review form, still requiring explicit approval. Keep the application private when enabling this option. Never put actual credentials in Git, screenshots or chat.

For local SMTP instead, set `EMAIL_TRANSPORT = "smtp"`, `SENDER_EMAIL` and `SMTP_APP_PASSWORD` (a Gmail app password, not the normal password), and omit Gmail API credentials. SMTP requires outbound port 587 and verified STARTTLS. The legacy names `SMTP_EMAIL` and `SMTP_ALLOWED_RECIPIENTS` are accepted when the new names are absent.

| Mode | Drafting | Delivery |
|---|---|---|
| Demo without Groq key | Offline template | Simulated |
| Demo with Groq key and access code | Groq AI | Simulated |
| Live | Groq AI | Real Gmail API or SMTP |

## Deploy on Streamlit Community Cloud

1. Push the project source to GitHub. Do not include your private credentials, OAuth files, .env, data folder or virtual environment.
2. Open [Streamlit Community Cloud](https://share.streamlit.io/), deploy the repository's `main` branch with entry point `app.py` and Python 3.12. If updating an existing app, a GitHub push will update it.
3. For public portfolio access, keep demo mode without secrets. For live sending, first restrict the app to authorized viewers in Settings → Sharing, and verify private access.
4. Paste the live TOML shown above into Settings → Secrets; save and reboot.
5. Unlock the workspace, generate a new email with a permitted recipient address, review the recipient/subject/body, check the approval box, and select **Approve & send**.
6. Confirm the result in Gmail Sent. A successful provider response indicates acceptance, not guaranteed inbox arrival.

Gmail HTTPS delivery avoids reliance on outbound SMTP port 587. Live success still requires your valid OAuth grant, enabled Gmail API, network access and available provider quota.

## Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests mock external AI and delivery providers; they do not send real email. They cover review, revision, explicit approval, cancellation, allowlisting, SMTP failures, Gmail API acceptance/errors, mode switching, and duplicate-attempt prevention.

## Deployment and safety notes

This is a personal, single-owner project. The compiled graph and draft history are session-local; reboot clears them. Configuration changes reset the graph and access grant rather than reusing a stale delivery transport. SQLite prevents a second delivery attempt for the same workflow ID while its database persists, but Streamlit Cloud storage may be ephemeral; this is not a distributed exactly-once delivery system. If delivery is uncertain or the workflow was interrupted after approval, check Gmail Sent before creating another email.
