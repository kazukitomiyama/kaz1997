"""freee 会計の「自動で経理」画面をブラウザ操作して未仕訳カード決済を一括登録する。

freee に「仕訳」を直接作る公式 API が公開されていないため、
ブラウザの自動仕訳画面（/cf/registers）に対して Playwright で操作する。

重要:
- 画面構造変更で動かなくなる可能性があるため、定期的にメンテナンス前提
- セレクタは Shadow DOM 越し（freee は複数の Web Components を使っている）
- 必ず --dry-run で動作確認してから --apply で本番反映
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
from playwright.sync_api import Page, sync_playwright

from freee_playwright.rules import classify

load_dotenv()
STATE_PATH = os.getenv("FREEE_PLAYWRIGHT_STATE", "config/playwright_state.json")
HEADED = os.getenv("PLAYWRIGHT_HEADED", "false").lower() == "true"
COMPANY_ID = os.getenv("FREEE_COMPANY_ID", "")
REGISTER_URL_TPL = "https://secure.freee.co.jp/cf/registers?company_id={company_id}"


def _open_register(page: Page) -> None:
    if not COMPANY_ID:
        raise SystemExit("FREEE_COMPANY_ID が未設定です")
    page.goto(REGISTER_URL_TPL.format(company_id=COMPANY_ID), wait_until="networkidle")


def _list_unjournalized_rows(page: Page) -> list[dict]:
    """未仕訳行を読み取る。freee の自動で経理画面は表が React で描画される。

    各行のメタ情報（日付・摘要・金額・口座）を取り出して返す。
    """
    page.wait_for_selector("table", timeout=30000)
    rows = page.locator("table tbody tr").all()
    out: list[dict] = []
    for i, row in enumerate(rows):
        try:
            cells = row.locator("td").all_inner_texts()
            if len(cells) < 4:
                continue
            date_text = cells[0].strip()
            description = cells[2].strip() if len(cells) > 2 else ""
            amount_text = cells[3].strip() if len(cells) > 3 else "0"
            amount = int(amount_text.replace(",", "").replace("¥", "").replace("円", "") or 0)
            out.append({
                "row_index": i,
                "date": date_text,
                "description": description,
                "amount": abs(amount),
                "raw_amount": amount,
            })
        except Exception as e:
            print(f"  [warn] 行 {i} の読み取りに失敗: {e}")
    return out


def _set_account_item_for_row(page: Page, row_index: int, account_item: str,
                              note: str) -> bool:
    """行 row_index の勘定科目セルを開いて account_item を選択し、備考を入力する。"""
    row = page.locator("table tbody tr").nth(row_index)
    # 勘定科目セルは通常 4〜5 列目（freee UI による）
    cell = row.locator("td").nth(4)
    cell.click()
    page.keyboard.press("Control+a")
    page.keyboard.type(account_item)
    page.wait_for_timeout(500)
    # サジェスト最上位を選択
    suggestion = page.locator(f'[role="option"]:has-text("{account_item}")').first
    if suggestion.count() == 0:
        return False
    suggestion.click()
    if note:
        # 備考列（あれば）
        memo_cell = row.locator("td").nth(7)
        if memo_cell.count():
            memo_cell.click()
            page.keyboard.type(note)
    return True


def _save_row(page: Page, row_index: int) -> None:
    row = page.locator("table tbody tr").nth(row_index)
    save_btn = row.locator('button:has-text("登録")').first
    if save_btn.count():
        save_btn.click()
        page.wait_for_timeout(800)


def run(dry_run: bool = True, max_rows: Optional[int] = None) -> None:
    if not Path(STATE_PATH).exists():
        raise SystemExit(
            f"{STATE_PATH} が見つかりません。先に freee-playwright/login_save_state.py を実行してください。"
        )
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not HEADED)
        context = browser.new_context(storage_state=STATE_PATH)
        page = context.new_page()
        _open_register(page)
        rows = _list_unjournalized_rows(page)
        if max_rows:
            rows = rows[:max_rows]
        print(f"未仕訳 {len(rows)} 行を検出")

        applied = 0
        skipped = 0
        for r in rows:
            rule = classify(description=r["description"], amount=r["amount"])
            if not rule:
                print(f"  [skip] {r['date']} {r['description'][:30]} ¥{r['amount']:,} → ルール無し")
                skipped += 1
                continue
            print(f"  [{'apply' if not dry_run else 'plan'}] "
                  f"{r['date']} {r['description'][:30]} ¥{r['amount']:,} "
                  f"→ {rule.account_item} ({rule.note_template})")
            if dry_run:
                continue
            ok = _set_account_item_for_row(page, r["row_index"],
                                           rule.account_item, rule.note_template)
            if ok:
                _save_row(page, r["row_index"])
                applied += 1
            else:
                skipped += 1
                print("    [warn] 勘定科目選択に失敗")

        print(f"\n完了: 適用 {applied} / スキップ {skipped} / 全 {len(rows)}")
        # 状態を最新化（セッション維持）
        context.storage_state(path=STATE_PATH)
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true",
                        help="ドライランをやめて実際に freee を更新する")
    parser.add_argument("--max-rows", type=int, default=None,
                        help="処理する最大行数（テスト用）")
    args = parser.parse_args()
    run(dry_run=not args.apply, max_rows=args.max_rows)


if __name__ == "__main__":
    main()
