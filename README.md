# Email Desk

Email Desk is an AI-powered email assistant that turns natural-language requests into professional email drafts. Built with LangGraph, Groq and Streamlit, it supports iterative revisions and real Gmail delivery with explicit human approval.

## Features

- Extracts recipient details and email purpose using structured LLM output.
- Generates email subjects and bodies from natural-language instructions.
- Supports manual editing and feedback-based AI revisions.
- Pauses the workflow for human review before sending.
- Sends the approved email through Gmail SMTP over STARTTLS.
- Validates recipients and content, checks common unresolved placeholders, and prevents repeated delivery attempts for the same workflow using SQLite.
- Provides a Streamlit interface with session-based conversation history and delivery status.

## Tech Stack

| Component | Technology |
| --- | --- |
| Language | Python |
| Agent orchestration | LangGraph, LangChain |
| LLM | Groq (GPT-OSS 20B) |
| Structured output | Pydantic |
| Frontend | Streamlit |
| Email delivery | Gmail SMTP, STARTTLS |
| State and delivery tracking | InMemorySaver, SQLite |
| Testing and CI | Pytest, GitHub Actions |

## Workflow

```mermaid
flowchart TD
    Start([Start]) --> Extract[Extract recipient and purpose]
    Extract --> Draft[Generate email draft]
    Draft --> Review{Human review}
    Review -->|Edit| Review
    Review -->|Request revision| Revise[Revise existing draft]
    Revise --> Review
    Review -->|Cancel| Cancel([Cancelled])
    Review -->|Approve| Validate[Validate approved email]
    Validate -->|Invalid| Review
    Validate -->|Valid| Claim[Check delivery claim]
    Claim -->|New attempt| Send[Send email via Gmail SMTP]
    Claim -->|Already attempted| Block([Block duplicate])
    Send --> Status([Return delivery status])
```

LangGraph coordinates the workflow and maintains its state. The review node uses `interrupt()` to pause execution and `Command(resume=...)` to continue with the user's decision. Email delivery is handled by a separate deterministic node, not directly by the LLM.

## Project Structure

```text
email-desk/
├── app.py              # Streamlit UI
├── agent.py            # LangGraph workflow
├── llm_service.py      # Extraction, drafting and revision
├── schemas.py          # State and Pydantic models
├── send_email.py       # Gmail SMTP integration
├── ledger.py           # SQLite delivery tracking
├── config.py           # Environment configuration
├── demo_workflow.py    # Offline workflow example
├── tests/              # Automated tests
├── requirements.txt
├── .env.example
└── README.md
```

## Getting Started

Python 3.12 is the tested runtime.

```bash
git clone https://github.com/aadi006ip-hub/email-desk.git
cd email-desk
python -m venv .venv
```

Activate the virtual environment:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

```bash
# macOS/Linux
source .venv/bin/activate
cp .env.example .env
```

Install dependencies and run the app:

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501).

### Environment Configuration

The default configuration runs an offline demo without credentials or email delivery. For real AI drafting and Gmail delivery, configure your local `.env` file:

```dotenv
APP_MODE=live
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-20b
SMTP_EMAIL=your_email@gmail.com
SMTP_APP_PASSWORD=your_gmail_app_password
APP_ACCESS_CODE=your_strong_access_code
SMTP_ALLOWED_RECIPIENTS=your_email@gmail.com
LEDGER_PATH=data/delivery.sqlite3
```

- Obtain a Groq API key from the [Groq Console](https://console.groq.com/keys).
- Create a [Google App Password](https://myaccount.google.com/apppasswords) after enabling 2-Step Verification. Use the app password, not your Gmail login password.
- Set an access code of at least 16 characters. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(24))"`.
- Add trusted recipient addresses to the comma-separated allowlist. By default, live sending is limited to the configured sender's address.
- Keep `.env` and your credentials private.

### Operating Modes

| Configuration | AI generation | Delivery |
| --- | --- | --- |
| Demo without Groq key | Offline templates | Simulated |
| Demo with Groq key and access code | Groq LLM | Simulated |
| Live with configured credentials | Groq LLM | Real Gmail SMTP |

## Usage

1. Enter a natural-language request containing the intended recipient and email purpose.
2. Generate a draft.
3. Edit the email manually or provide feedback for AI revision.
4. Review the final recipient, subject and body.
5. Explicitly approve delivery or cancel the workflow.
6. View the delivery result. SMTP acceptance does not guarantee inbox delivery.

## Streamlit Deployment

1. Push the repository to GitHub.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/).
3. Select this repository, the `main` branch, and `app.py` as the entry point; choose Python 3.12 if available.
4. Deploy the public portfolio version in offline demo mode without secrets.
5. For a private live deployment, restrict app visibility and configure the required variables in Streamlit's Secrets settings using TOML syntax. Keep the recipient allowlist narrow.

Live SMTP requires network access to Gmail on port 587. Use local or private hosting if the deployment environment restricts SMTP.

## Testing

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The test suite covers human approval, feedback, validation, cancellation, duplicate-attempt prevention, mocked SMTP transport, and the Streamlit demo workflow. Tests don't require live credentials or send real emails.

## Design Notes

- Workflow checkpoints are session/process-local; SQLite records delivery claims but hosted local storage may be ephemeral.
- The delivery claim prevents automatic replay of a workflow ID; it does not guarantee exactly-once email delivery. Check Gmail Sent before retrying an uncertain outcome.
- The access code is a basic private-workspace gate, not a production multi-user authentication system.

