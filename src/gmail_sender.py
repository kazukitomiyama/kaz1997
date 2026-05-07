"""Gmail API 経由でのメール送信（添付対応）。

初回のみ scripts/gmail_oauth_initial.py で OAuth フローを完了し、
config/gmail_token.json にトークンを保存する。
"""

from __future__ import annotations

import base64
import os
from email.message import EmailMessage
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def _load_credentials(credentials_path: str, token_path: str) -> Credentials:
    creds: Optional[Credentials] = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, GMAIL_SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        with open(token_path, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
        return creds
    flow = InstalledAppFlow.from_client_secrets_file(credentials_path, GMAIL_SCOPES)
    creds = flow.run_local_server(port=0)
    with open(token_path, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    return creds


class GmailSender:
    def __init__(self, credentials_path: Optional[str] = None,
                 token_path: Optional[str] = None,
                 sender: Optional[str] = None):
        cred = credentials_path or os.getenv("GMAIL_CREDENTIALS_PATH", "config/gmail_credentials.json")
        tok = token_path or os.getenv("GMAIL_TOKEN_PATH", "config/gmail_token.json")
        self._sender = sender or os.getenv("GMAIL_SENDER", "")
        creds = _load_credentials(cred, tok)
        self.service = build("gmail", "v1", credentials=creds, cache_discovery=False)

    def send(self, *, to: str, subject: str, body: str,
             attachments: Optional[list[tuple[str, bytes]]] = None,
             cc: Optional[list[str]] = None, bcc: Optional[list[str]] = None) -> str:
        msg = EmailMessage()
        msg["From"] = self._sender
        msg["To"] = to
        if cc:
            msg["Cc"] = ", ".join(cc)
        if bcc:
            msg["Bcc"] = ", ".join(bcc)
        msg["Subject"] = subject
        msg.set_content(body)

        for filename, data in attachments or []:
            msg.add_attachment(data, maintype="application", subtype="pdf", filename=filename)

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        result = self.service.users().messages().send(userId="me", body={"raw": raw}).execute()
        return result.get("id", "")
