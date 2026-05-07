"""freee 会計 / 請求 API クライアント。

特徴:
- アクセストークンは有効期限 6 時間。期限が近い場合 refresh_token で自動更新する。
- 更新後の新トークンは Notion の「システム設定」DB に書き戻す
  （GitHub Actions のように env が読み取り専用な環境で次回実行時に使えるようにするため）。
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Any, Optional

import requests

FREEE_OAUTH_BASE = "https://accounts.secure.freee.co.jp"
FREEE_API_BASE = "https://api.freee.co.jp"
FREEE_INVOICE_BASE = "https://api.freee.co.jp"  # invoice API も同ホスト
TOKEN_REFRESH_THRESHOLD_SEC = 30 * 60  # 残り 30 分を切ったら更新


class FreeeAuthError(RuntimeError):
    pass


class FreeeAPIError(RuntimeError):
    pass


class TokenStore:
    """access_token / refresh_token / expires_at の永続化抽象。

    優先順:
        1. Notion システム設定 DB（環境変数 NOTION_INTEGRATION_SECRET 必須）
        2. ローカル .env / 環境変数
    """

    KEY_ACCESS = "FREEE_ACCESS_TOKEN"
    KEY_REFRESH = "FREEE_REFRESH_TOKEN"
    KEY_EXPIRES = "FREEE_TOKEN_EXPIRES_AT"

    def __init__(self, notion=None, system_settings_db_id: Optional[str] = None):
        self._notion = notion
        self._db_id = system_settings_db_id

    def load(self) -> dict:
        if self._notion and self._db_id:
            try:
                return self._load_from_notion()
            except Exception:
                pass
        return {
            "access_token": os.getenv(self.KEY_ACCESS, ""),
            "refresh_token": os.getenv(self.KEY_REFRESH, ""),
            "expires_at": int(os.getenv(self.KEY_EXPIRES, "0") or 0),
        }

    def save(self, access_token: str, refresh_token: str, expires_at: int) -> None:
        if self._notion and self._db_id:
            self._save_to_notion(access_token, refresh_token, expires_at)
        os.environ[self.KEY_ACCESS] = access_token
        os.environ[self.KEY_REFRESH] = refresh_token
        os.environ[self.KEY_EXPIRES] = str(expires_at)

    def _load_from_notion(self) -> dict:
        rows = self._notion.query_all(self._db_id)
        kv: dict[str, str] = {}
        for r in rows:
            key = self._notion.get_title(r, "Key")
            val = self._notion.get_rich_text(r, "Value")
            if key:
                kv[key] = val or ""
        return {
            "access_token": kv.get(self.KEY_ACCESS, ""),
            "refresh_token": kv.get(self.KEY_REFRESH, ""),
            "expires_at": int(kv.get(self.KEY_EXPIRES, "0") or 0),
        }

    def _save_to_notion(self, access_token: str, refresh_token: str, expires_at: int) -> None:
        self._notion.upsert_kv(self._db_id, self.KEY_ACCESS, access_token)
        self._notion.upsert_kv(self._db_id, self.KEY_REFRESH, refresh_token)
        self._notion.upsert_kv(self._db_id, self.KEY_EXPIRES, str(expires_at))


class FreeeClient:
    def __init__(
        self,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        company_id: Optional[str] = None,
        token_store: Optional[TokenStore] = None,
    ):
        self.client_id = client_id or os.getenv("FREEE_CLIENT_ID", "")
        self.client_secret = client_secret or os.getenv("FREEE_CLIENT_SECRET", "")
        self.company_id = company_id or os.getenv("FREEE_COMPANY_ID", "")
        if not (self.client_id and self.client_secret):
            raise FreeeAuthError("FREEE_CLIENT_ID / FREEE_CLIENT_SECRET が未設定です")
        self.token_store = token_store or TokenStore()
        self._tokens = self.token_store.load()

    # --- token management ---
    def _now(self) -> int:
        return int(time.time())

    def _ensure_token(self) -> str:
        access = self._tokens.get("access_token", "")
        expires_at = int(self._tokens.get("expires_at", 0) or 0)
        if not access:
            self._refresh()
        elif expires_at - self._now() < TOKEN_REFRESH_THRESHOLD_SEC:
            self._refresh()
        return self._tokens["access_token"]

    def _refresh(self) -> None:
        refresh_token = self._tokens.get("refresh_token", "")
        if not refresh_token:
            raise FreeeAuthError(
                "refresh_token がありません。初回 OAuth 認可フローを実行してください "
                "(scripts/freee_oauth_initial.py)。"
            )
        resp = requests.post(
            f"{FREEE_OAUTH_BASE}/public_api/token",
            data={
                "grant_type": "refresh_token",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": refresh_token,
            },
            timeout=30,
        )
        if resp.status_code != 200:
            raise FreeeAuthError(f"token refresh 失敗: {resp.status_code} {resp.text}")
        data = resp.json()
        access = data["access_token"]
        new_refresh = data.get("refresh_token", refresh_token)
        expires_in = int(data.get("expires_in", 21600))
        expires_at = self._now() + expires_in - 60  # 60 秒のマージン
        self._tokens = {
            "access_token": access,
            "refresh_token": new_refresh,
            "expires_at": expires_at,
        }
        self.token_store.save(access, new_refresh, expires_at)

    # --- HTTP ---
    def _request(self, method: str, path: str, *, params: Optional[dict] = None,
                 json_body: Optional[dict] = None, retry_on_401: bool = True) -> Any:
        url = f"{FREEE_API_BASE}{path}"
        token = self._ensure_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Api-Version": "2020-06-15",
            "Accept": "application/json",
        }
        resp = requests.request(method, url, headers=headers, params=params,
                                json=json_body, timeout=60)
        if resp.status_code == 401 and retry_on_401:
            self._refresh()
            return self._request(method, path, params=params, json_body=json_body,
                                 retry_on_401=False)
        if resp.status_code >= 400:
            raise FreeeAPIError(f"{method} {path} -> {resp.status_code}: {resp.text}")
        if resp.status_code == 204:
            return None
        return resp.json()

    # --- 会計 API ---
    def list_companies(self) -> list[dict]:
        return self._request("GET", "/api/1/companies").get("companies", [])

    def list_walletables(self) -> list[dict]:
        return self._request(
            "GET",
            "/api/1/walletables",
            params={"company_id": self.company_id, "with_balance": "true"},
        ).get("walletables", [])

    def list_wallet_txns(self, *, walletable_id: int, start_date: str, end_date: str,
                         entry_side: Optional[str] = None, limit: int = 100,
                         offset: int = 0) -> list[dict]:
        params: dict[str, Any] = {
            "company_id": self.company_id,
            "walletable_id": walletable_id,
            "start_date": start_date,
            "end_date": end_date,
            "limit": limit,
            "offset": offset,
        }
        if entry_side:
            params["entry_side"] = entry_side
        return self._request("GET", "/api/1/wallet_txns", params=params).get("wallet_txns", [])

    def list_partners(self, *, limit: int = 100, offset: int = 0) -> list[dict]:
        return self._request(
            "GET",
            "/api/1/partners",
            params={"company_id": self.company_id, "limit": limit, "offset": offset},
        ).get("partners", [])

    def list_deals(self, *, start_date: str, end_date: str, limit: int = 100,
                   offset: int = 0, type_: Optional[str] = None) -> list[dict]:
        params: dict[str, Any] = {
            "company_id": self.company_id,
            "start_issue_date": start_date,
            "end_issue_date": end_date,
            "limit": limit,
            "offset": offset,
        }
        if type_:
            params["type"] = type_
        return self._request("GET", "/api/1/deals", params=params).get("deals", [])

    def get_trial_pl(self, *, fiscal_year: int, start_month: int, end_month: int) -> dict:
        params = {
            "company_id": self.company_id,
            "fiscal_year": fiscal_year,
            "start_month": start_month,
            "end_month": end_month,
            "breakdown_display_type": "account_item",
        }
        return self._request("GET", "/api/1/reports/trial_pl", params=params)

    # --- 請求 API ---
    def list_invoices(self, *, start_issue_date: str, end_issue_date: str,
                      limit: int = 100, offset: int = 0) -> list[dict]:
        params = {
            "company_id": self.company_id,
            "start_issue_date": start_issue_date,
            "end_issue_date": end_issue_date,
            "limit": limit,
            "offset": offset,
        }
        return self._request("GET", "/api/1/invoices", params=params).get("invoices", [])

    def get_invoice(self, invoice_id: int) -> dict:
        return self._request(
            "GET", f"/api/1/invoices/{invoice_id}",
            params={"company_id": self.company_id},
        ).get("invoice", {})

    def download_invoice_pdf(self, invoice_id: int) -> bytes:
        token = self._ensure_token()
        url = f"{FREEE_API_BASE}/api/1/invoices/{invoice_id}/download"
        resp = requests.get(
            url,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/pdf"},
            params={"company_id": self.company_id},
            timeout=60,
        )
        if resp.status_code == 401:
            self._refresh()
            token = self._tokens["access_token"]
            resp = requests.get(
                url,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/pdf"},
                params={"company_id": self.company_id},
                timeout=60,
            )
        if resp.status_code >= 400:
            raise FreeeAPIError(f"invoice PDF {invoice_id}: {resp.status_code} {resp.text}")
        return resp.content


def initial_oauth_url(client_id: str) -> str:
    return (
        f"{FREEE_OAUTH_BASE}/public_api/authorize"
        f"?client_id={client_id}"
        f"&redirect_uri=urn:ietf:wg:oauth:2.0:oob"
        f"&response_type=code"
    )


def exchange_code_for_tokens(client_id: str, client_secret: str, code: str) -> dict:
    resp = requests.post(
        f"{FREEE_OAUTH_BASE}/public_api/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": "urn:ietf:wg:oauth:2.0:oob",
        },
        timeout=30,
    )
    if resp.status_code != 200:
        raise FreeeAuthError(f"code 交換失敗: {resp.status_code} {resp.text}")
    data = resp.json()
    expires_at = int(time.time()) + int(data.get("expires_in", 21600)) - 60
    return {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "expires_at": expires_at,
    }


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
