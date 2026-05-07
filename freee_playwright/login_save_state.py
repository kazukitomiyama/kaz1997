"""一度だけ実行: ヘッド付きブラウザで freee にログインし、

セッション状態を config/playwright_state.json に保存する。

GitHub Actions などで実行する場合、保存した JSON を Secret として登録し、
bulk_journalize.py が読み出してログイン省略する。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

load_dotenv()
STATE_PATH = os.getenv("FREEE_PLAYWRIGHT_STATE", "config/playwright_state.json")


def main() -> None:
    Path(STATE_PATH).parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto("https://accounts.secure.freee.co.jp/login/accounting")
        print(">>> ブラウザでログインを完了してください。")
        print(">>> ログイン完了後、ターミナルの Enter を押すと state を保存して終了します。")
        input()
        context.storage_state(path=STATE_PATH)
        print(f"保存完了: {STATE_PATH}")
        browser.close()


if __name__ == "__main__":
    main()
