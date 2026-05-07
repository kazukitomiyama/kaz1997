"""freee 初回 OAuth 認可: 認可コードを access_token / refresh_token に交換し、

Notion システム設定 DB へ保存するスクリプト。

事前準備:
1. freee Developer App を作成（https://app.secure.freee.co.jp/developers/applications）
   スコープ: read write / accounting:docs:read accounting:docs:write
              invoice:docs:read invoice:docs:write
   コールバックURL: urn:ietf:wg:oauth:2.0:oob
2. .env に FREEE_CLIENT_ID, FREEE_CLIENT_SECRET を設定
3. 本スクリプトを実行 → 表示された URL をブラウザで開いて認可 → 表示される code を貼り付け
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.freee_client import (
    FreeeAuthError,
    TokenStore,
    exchange_code_for_tokens,
    initial_oauth_url,
)
from src.notion_client import NotionWrapper

load_dotenv()


def main() -> None:
    client_id = os.getenv("FREEE_CLIENT_ID", "")
    client_secret = os.getenv("FREEE_CLIENT_SECRET", "")
    if not (client_id and client_secret):
        raise FreeeAuthError("FREEE_CLIENT_ID / FREEE_CLIENT_SECRET を .env に設定してください")

    print("以下の URL をブラウザで開いて認可してください:")
    print()
    print("  " + initial_oauth_url(client_id))
    print()
    code = input("表示された認可コード（authorization code）を貼り付けて Enter: ").strip()
    if not code:
        raise SystemExit("コードが空です")

    tokens = exchange_code_for_tokens(client_id, client_secret, code)
    print("\n取得成功:")
    print(f"  access_token  = {tokens['access_token'][:20]}…")
    print(f"  refresh_token = {tokens['refresh_token'][:20]}…")
    print(f"  expires_at    = {tokens['expires_at']}")

    db_ids_path = Path(__file__).resolve().parents[1] / "config" / "db_ids.json"
    if db_ids_path.exists() and os.getenv("NOTION_INTEGRATION_SECRET"):
        db_ids = json.loads(db_ids_path.read_text(encoding="utf-8"))
        notion = NotionWrapper()
        store = TokenStore(notion=notion,
                           system_settings_db_id=db_ids["system_settings"])
        store.save(tokens["access_token"], tokens["refresh_token"], tokens["expires_at"])
        print("\nNotion システム設定 DB へ保存しました")
    else:
        print("\nNotion 連携未設定のため env 経由のみ更新（db_ids.json または NOTION_INTEGRATION_SECRET 未設定）")
        print("以下を .env に保存してください:")
        print(f"FREEE_ACCESS_TOKEN={tokens['access_token']}")
        print(f"FREEE_REFRESH_TOKEN={tokens['refresh_token']}")


if __name__ == "__main__":
    main()
