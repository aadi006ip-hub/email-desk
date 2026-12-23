# Mailflow AI

**An approval-gated, agentic email assistant built with LangGraph.**

Turn a natural-language request into an email, review and edit the actual recipient, subject and message, request revisions, and explicitly approve Gmail delivery. The default demo is completely offline and never sends email.

## Highlights

- Natural-language information extraction and structured drafting using Groq and Pydantic.
- Stateful LangGraph workflow with separate extraction, drafting, revision, review, cancellation and send nodes.
- Human-in-the-loop: `interrupt()` pauses execution; `Command(resume=...)` resumes it with an explicit, structured action.
- Recipient validation, common-placeholder detection and mandatory confirmation of the reviewed draft.
- Real email submission through Gmail SMTP on port 587 with verified STARTTLS.
- SQLite delivery claim prevents replay of the same workflow ID on a single shared database.
- Streamlit workspace with an editable draft, revisions, conversation navigation, status and safe demo mode.
- Mocked end-to-end tests, SMTP tests, Streamlit AppTest and GitHub Actions CI.

## Architecture

```mermaid
flowchart TD
    Start([START]) --> E[Extract recipient and purpose]
    E --> D[Draft email with structured output]
    D --> R[Review interrupt]
    R -->|Save edits / invalid approval| R
    R -->|Request revision| V[Revise existing subject and body]
    V --> R
    R -->|Cancel| C[Cancel without sending]
    R -->|Explicit confirmation| A[Validate recipient, content and approval hash]
    A --> L[Claim workflow ID in SQLite]
    L -->|First attempt| S[SMTP STARTTLS / demo delivery]
    L -->|Already claimed| X[Block replay]
    S --> END([END])
    C --> END
    X --> END
```

The LLM only extracts information and drafts content. It cannot call the email sending function. The review node accepts structured actions from the UI; the send node independently checks the approved content fingerprint and durable delivery claim.

## Repository layout

```text
mailflow-ai/
├── app.py                     # Streamlit interface
├── agent.py                   # LangGraph graph and state transitions
├── demo_workflow.py           # Offline terminal example (no real sending)
├── schemas.py                 # Typed state, Pydantic contracts and validation
├── llm_service.py              # Groq composer and offline demo composer
├── send_email.py               # Gmail SMTP STARTTLS adapter
├── ledger.py                   # SQLite atomic delivery claim
├── config.py                   # Environment configuration
├── tests/
│   ├── test_workflow.py        # Review, revision and replay tests
│   ├── test_smtp.py            # Mocked email transport tests
│   └── test_ui.py              # Streamlit end-to-end demo test
├── .github/workflows/ci.yml     # CI on pushes and pull requests
├── .streamlit/
│   ├── config.toml             # Streamlit theme
│   └── secrets.toml.example    # Cloud secrets template
├── .env.example
├── .gitignore
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

## Quick start (Windows PowerShell)

Python **3.12** is the tested runtime. From the extracted project directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m streamlit run app.py
```

On macOS/Linux:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m streamlit run app.py
```

Open the URL printed by Streamlit (typically http://localhost:8501). The app works immediately in offline demo mode without credentials.

If your PowerShell execution policy prevents activation, you can invoke `.\.venv\Scripts\python.exe` directly instead of changing device policy.

## Choose a mode

| Setup | Drafting | Delivery |
|---|---|---|
| `APP_MODE=demo`, no Groq key | Offline templates, editable by hand | Simulated only |
| `APP_MODE=demo`, Groq key + access code | Groq AI (real LLM) | Simulated only |
| `APP_MODE=live`, configured credentials + access code | Groq AI (real LLM) | Real Gmail SMTP after approval |

The offline templates are intentionally limited; they do not extract all natural-language details or provide general AI revisions. Use the Groq-enabled modes for the full experience.

### Enable Groq and test without sending

1. Obtain a Groq API key from https://console.groq.com/keys.
2. Generate a strong access code locally:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(24))"
   ```

3. Edit your local **.env** (never commit it):

   ```dotenv
   APP_MODE=demo
   GROQ_API_KEY=your_new_groq_key
   GROQ_MODEL=openai/gpt-oss-20b
   APP_ACCESS_CODE=your_generated_access_code
   ```

4. Restart Streamlit. Unlock the workspace. Test drafting and feedback using example content.
5. The final button now simulates delivery and does not send anything.

The model is configurable: if Groq changes model availability or tool-calling support, set GROQ_MODEL to a compatible model. Real Groq output depends on the model and network; always inspect the draft.

### Enable real Gmail delivery

**Important:** If any Gmail app password was ever hardcoded or shared, revoke it immediately in Google Account → App passwords, generate a fresh one, and do not reuse it. This project contains no real credentials.

1. Enable Google 2-Step Verification and create a Gmail app password: https://myaccount.google.com/apppasswords
2. If the setting is unavailable, see https://support.google.com/accounts/answer/185833. Do not weaken account protection to obtain an app password.
3. Edit `.env`:

   ```dotenv
   APP_MODE=live
   GROQ_API_KEY=your_groq_api_key
   GROQ_MODEL=openai/gpt-oss-20b
   SMTP_EMAIL=your_email@gmail.com
   SMTP_APP_PASSWORD=your_16_character_app_password
   APP_ACCESS_CODE=your_strong_access_code
   SMTP_ALLOWED_RECIPIENTS=your_email@gmail.com
   LEDGER_PATH=data/delivery.sqlite3
   ```

4. Restart Streamlit and sign in with the workspace access code.
5. Send the first test **to yourself**. Review the recipient, subject and body, check the approval checkbox, then click Approve & send.
6. Verify Gmail Sent. The app reports SMTP acceptance, not guaranteed final inbox delivery.
7. For other trusted recipients, add their addresses to the comma-separated allowlist. Only for a trusted private instance, setting it to `*` allows any valid recipient (not recommended for hosted public apps).

The connection uses port 587 with STARTTLS, which avoids the port 465 SSL handshake issue encountered while developing the original version.

## Publishing on GitHub

Create an empty repository named `mailflow-ai`, then run in the extracted project root:

```powershell
git init
git add .
git status --short
git diff --cached --stat
git commit -m "Build approval-gated LangGraph email assistant"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/mailflow-ai.git
git push -u origin main
```

Confirm `.env`, real `.streamlit/secrets.toml`, local SQLite data, and virtual environments are **not staged**. If an old repository contains an exposed credential in history, revoke it first; deleting the current line is not enough. Keep your public GitHub repository code-only. No push has been performed by the assistant.

## Deploy on Streamlit Community Cloud

1. Push the project to GitHub.
2. Go to https://share.streamlit.io/ and create an app from your repo.
3. Select branch `main`, main file path `app.py`, and Python 3.12 in advanced settings if offered.
4. For a public portfolio demo use the default offline mode, with no secrets and no real email sending.
5. For a private, trusted deployment, set the app's visibility to private if available and paste the required top-level TOML secrets from `.streamlit/secrets.toml.example` into **Advanced settings → Secrets**. Set `APP_MODE = "demo"` for real Groq drafting with simulated delivery, or `APP_MODE = "live"` for real Gmail submission; use a strong unique access code and a narrow allowlist.
6. Deploy, open the app, and test the full approval flow.

Example **private AI preview** secrets (replace placeholders securely):

```toml
APP_MODE = "demo"
GROQ_API_KEY = "your_key"
GROQ_MODEL = "openai/gpt-oss-20b"
APP_ACCESS_CODE = "your_strong_random_access_code"
```

References: [Streamlit secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management), [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [Python SMTP](https://docs.python.org/3/library/smtplib.html), [Gmail SMTP](https://developers.google.com/workspace/gmail/imap/imap-smtp).

**Deployment caveats:** Community Cloud and other hosts may restrict outbound SMTP, and their local files may be ephemeral or unavailable across replicas. If port 587 is blocked, use local/private hosting or an OAuth-enabled Gmail API transport; do not disable TLS. Groq API quotas and Gmail sending quotas apply. The private access code is a basic gate, not multi-user production authentication. For public access, keep demo mode without a Groq key or SMTP secrets. A production service should use individual accounts, authorization, server-side quotas and a durable shared database.

## Testing

To see the interrupt/resume cycle in the terminal without Streamlit, run `python demo_workflow.py`. It always uses simulation mode.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The tests use fake LLM responses and mocked SMTP. No real emails are sent and no API keys are needed. The test suite checks draft interrupts, refusal of invalid/ambiguous approval, edits, feedback, missing recipient, placeholder blocking, cancellation, stale revisions, concurrent delivery claims, replay blocking, STARTTLS-before-login, exact-recipient transport, SMTP failures, and the Streamlit demo approval flow.

## What changed from your original code

| Original issue | New design |
|---|---|
| Draft node regenerated from the original reason, ignoring feedback | Separate revision node passes existing subject/body and feedback to the LLM |
| Empty feedback meant send | Explicit structured actions; approval checkbox required |
| Missing recipient was ignored | User may edit missing address, and delivery is blocked until valid |
| SMTP ignored input arguments | Sends the exact approved recipient, subject and message |
| Credentials were hardcoded | Environment variables and cloud secrets; live disabled by default |
| 3-feedback limit unexpectedly cancelled email | User can revise again while remaining in review |
| No duplicate-send handling | Atomic SQLite delivery claim before SMTP |
| Notebook-only execution | Streamlit UI and tested mock/demo workflow |

## Interview prep (easy Hinglish)

- **LangGraph kyun?** Normal LLM ek baar response deta hai. Yahan multiple steps hain: extract, draft, review, revise aur send. LangGraph unko graph nodes mein organize karta hai.
- **State kya hai?** Shared structured data (question, recipient, subject, body, feedback, approval hash, status). Har node required fields update karta hai.
- **Structured output kyun?** Model ka output Pydantic schema ke format mein aata hai; hum fields ko safely extract kar sakte hain.
- **Human-in-the-loop kya hai?** Review node par `interrupt()` workflow pause karta hai. User ka decision `Command(resume=...)` se wapas aata hai.
- **Conditional routing kaise?** Review action determines whether graph returns for edits, calls revise, cancels, or validates and sends.
- **Feedback kaise work karta hai?** Previous subject/body aur latest feedback dono LLM ko milte hain. Revised draft phir approval ke liye aata hai.
- **Real-world action kaise?** SMTP adapter Gmail server se STARTTLS encrypted connection banata hai, app password se authenticate karta hai, aur approved message submit karta hai.
- **Duplicate email kaise rokte ho?** SQLite mein unique workflow ID claim karte hain before the external action. Replay par second claim fail hota hai. This is conservative at-most-one attempt for that workflow, not exactly-once email delivery.
- **Is it a multi-agent system?** No. It is an agentic workflow with multiple task-specific nodes; one LLM composer handles extraction/drafting/revision, while the review and delivery nodes are deterministic.

## Honest limitations and next steps

- `InMemorySaver` keeps workflow checkpoints only for the current process/session; refresh or restart can lose drafts. Persisted delivery claims survive only while the same SQLite database persists.
- SMTP has no exactly-once guarantee. A network failure during sending can be ambiguous. The app does not automatically retry; inspect Gmail Sent before starting a new workflow.
- Default live allowlist is the sender only. The app supports one plain-text recipient; attachments/CC/BCC and inbox reading are out of scope.
- LLM output can make mistakes; review is essential. The placeholder guard catches a defined list of common placeholders, not all forms.
- Groq and Gmail integration must be tested with the owner's valid credentials on the target network; tests were performed with fake model responses and mocked SMTP.
- Future upgrades: OAuth/Gmail API, persistent Postgres checkpoints and delivery outbox, per-user account integration, draft histories, multi-recipient validation with consent, and rate limits/monitoring.

