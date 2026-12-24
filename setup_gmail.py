"""One-time owner authorization, run on your own computer (not Streamlit Cloud).

The browser grant does NOT send email. The generated private TOML snippet contains
the refresh token; copy only into Streamlit's Secrets or your private local secrets.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import requests
from google_auth_oauthlib.flow import InstalledAppFlow

from config import GMAIL_SCOPES, normalize_address

USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def main() -> None:
    parser = argparse.ArgumentParser(description="Authorize Gmail API for Email Desk")
    parser.add_argument("--credentials", required=True, help="Downloaded Google Desktop OAuth client JSON")
    parser.add_argument("--email", required=True, help="The Gmail account you intend to send from")
    parser.add_argument("--overwrite", action="store_true", help="Replace the existing private OAuth snippet")
    args = parser.parse_args()
    output = Path(__file__).resolve().parent / "data" / "gmail_oauth.toml"
    if output.exists() and not args.overwrite:
        parser.error("data/gmail_oauth.toml exists. Use --overwrite only if renewing your authorization.")
    try:
        sender = normalize_address(args.email)
        flow = InstalledAppFlow.from_client_secrets_file(args.credentials, scopes=GMAIL_SCOPES, autogenerate_code_verifier=True)
        creds = flow.run_local_server(
            host="localhost", port=0, open_browser=True, prompt="consent",
            login_hint=sender, access_type="offline", timeout_seconds=180,
            authorization_prompt_message="Opening Google consent in your browser. Keep this terminal private.",
            success_message="Authorization completed. Return to your terminal.",
        )
        if not creds.refresh_token:
            raise ValueError("No refresh token was returned.")
        response = requests.get(USERINFO_URL, headers={"Authorization": f"Bearer {creds.token}"}, timeout=20)
        response.raise_for_status()
        account = response.json()
        if not account.get("email_verified") or normalize_address(account.get("email", "")).casefold() != sender.casefold():
            raise ValueError("The authorized account does not match --email.")
        values = {
            "SENDER_EMAIL": sender,
            "GMAIL_CLIENT_ID": creds.client_id,
            "GMAIL_CLIENT_SECRET": creds.client_secret,
            "GMAIL_REFRESH_TOKEN": creds.refresh_token,
        }
        if not all(values.values()):
            raise ValueError("The OAuth credentials are incomplete.")
        output.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if args.overwrite else os.O_EXCL)
        fd = os.open(output, flags, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            for name, value in values.items():
                file.write(f"{name} = {json.dumps(value, ensure_ascii=False)}\n")
        print("Authorization saved privately to data/gmail_oauth.toml.")
        print("Copy its four lines into Streamlit Settings > Secrets. Never commit or share the file.")
    except Exception as exc:
        # Some OAuth exceptions include secrets or authorization URLs; do not dump them.
        raise SystemExit(f"Authorization failed ({type(exc).__name__}). Check the client JSON, consent screen, test user and selected Gmail account.") from None


if __name__ == "__main__":
    main()
