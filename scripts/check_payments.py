"""毎時実行: 銀行入金を検知 → Notion 請求書 DB を更新 → Slack 通知。

GitHub Actions（毎時 17 分）から呼び出されることを想定。
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.freee_client import FreeeClient, TokenStore
from src.kana_normalizer import kana_score, normalize_kana
from src.notion_client import NotionWrapper
from src.slack_notifier import SlackNotifier

load_dotenv()

DB_IDS_PATH = Path(__file__).resolve().parents[1] / "config" / "db_ids.json"

LOOKBACK_DAYS = int(os.getenv("CHECK_PAYMENTS_LOOKBACK_DAYS", "7"))
MATCH_SCORE_THRESHOLD = float(os.getenv("PAYMENT_MATCH_THRESHOLD", "0.7"))


def _load_db_ids() -> dict:
    if not DB_IDS_PATH.exists():
        raise SystemExit("config/db_ids.json が見つかりません。先に scripts/setup_notion_dbs.py を実行してください。")
    return json.loads(DB_IDS_PATH.read_text(encoding="utf-8"))


def _build_pending_invoices(notion: NotionWrapper, invoices_db: str,
                            customers_db: str) -> list[dict]:
    """発行済 / 送付済 / 未マッチ の請求書 + 顧客カナを引いて返す。"""
    rows = notion.query_all(
        invoices_db,
        filter_={"or": [
            {"property": "ステータス", "select": {"equals": "発行済"}},
            {"property": "ステータス", "select": {"equals": "送付済"}},
            {"property": "ステータス", "select": {"equals": "未マッチ"}},
        ]},
    )
    customer_cache: dict[str, dict] = {}
    pending = []
    for r in rows:
        amount = notion.get_number(r, "請求金額")
        if not amount:
            continue
        customer_ids = notion.get_relation_ids(r, "顧客")
        cust_name = ""
        cust_kana = ""
        cust_aliases: dict[str, str] = {}
        if customer_ids:
            cid = customer_ids[0]
            if cid not in customer_cache:
                customer_cache[cid] = notion.get_page(cid)
            cust = customer_cache[cid]
            cust_name = notion.get_title(cust, "顧客名")
            cust_kana = notion.get_rich_text(cust, "顧客名カナ")
            raw_aliases = notion.get_rich_text(cust, "ローマ字エイリアス")
            for pair in (raw_aliases or "").split(","):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    cust_aliases[k.strip()] = v.strip()
        pending.append({
            "page_id": r["id"],
            "invoice_number": notion.get_title(r, "請求書番号"),
            "amount": int(amount),
            "customer_name": cust_name,
            "customer_kana": cust_kana,
            "customer_aliases": cust_aliases,
            "url": r.get("url", ""),
        })
    return pending


def _match_invoice(*, txn_amount: int, txn_sender: str,
                   pending: list[dict]) -> dict | None:
    """金額が一致 + カナ類似度がしきい値以上の請求書を返す。"""
    candidates = [p for p in pending if p["amount"] == txn_amount]
    if not candidates:
        return None
    best = None
    best_score = 0.0
    for c in candidates:
        score = kana_score(txn_sender, c["customer_kana"], aliases_b=c["customer_aliases"])
        if score > best_score:
            best, best_score = c, score
    if best and best_score >= MATCH_SCORE_THRESHOLD:
        return best
    if len(candidates) == 1:
        # 金額がユニークなら名義不問でマッチ
        return candidates[0]
    return None


def main() -> None:
    db_ids = _load_db_ids()
    notion = NotionWrapper()
    token_store = TokenStore(notion=notion, system_settings_db_id=db_ids["system_settings"])
    freee = FreeeClient(token_store=token_store)
    slack = SlackNotifier()
    channel_payments = os.getenv("SLACK_CHANNEL_PAYMENTS", "#accounting-payments")
    channel_alerts = os.getenv("SLACK_CHANNEL_ALERTS", "#accounting-alerts")

    walletables = freee.list_walletables()
    bank_accounts = [w for w in walletables if w.get("type") == "bank_account"]
    if not bank_accounts:
        print("[WARN] 銀行口座が freee に登録されていません")
        return

    end = date.today()
    start = end - timedelta(days=LOOKBACK_DAYS)

    pending = _build_pending_invoices(notion, db_ids["invoices"], db_ids["customers"])
    print(f"未入金候補 {len(pending)} 件 / 銀行口座 {len(bank_accounts)} 件 を確認")

    processed_key = "PAYMENT_PROCESSED_TXN_IDS"
    processed_raw = notion.lookup_kv(db_ids["system_settings"], processed_key) or ""
    processed_ids = set(int(x) for x in processed_raw.split(",") if x.strip().isdigit())
    new_processed = set(processed_ids)

    matched_count = 0
    unmatched_count = 0

    for w in bank_accounts:
        txns = freee.list_wallet_txns(
            walletable_id=w["id"],
            start_date=start.isoformat(),
            end_date=end.isoformat(),
            entry_side="income",
        )
        for txn in txns:
            txn_id = int(txn["id"])
            if txn_id in processed_ids:
                continue
            amount = int(txn.get("amount", 0))
            sender = txn.get("description", "") or txn.get("ref_number", "")
            txn_date = txn.get("date", "")

            match = _match_invoice(txn_amount=amount, txn_sender=sender, pending=pending)
            if match:
                notion.update_page(match["page_id"], {
                    "ステータス": notion.select("入金済"),
                    "入金日": notion.date(txn_date),
                    "入金額": notion.number(amount),
                    "メモ": notion.rich_text(
                        f"入金検知 txn_id={txn_id} sender={sender} score>=" + str(MATCH_SCORE_THRESHOLD)
                    ),
                })
                slack.post_payment_matched(
                    channel_payments,
                    customer_name=match["customer_name"] or sender,
                    amount=amount,
                    invoice_number=match["invoice_number"],
                    notion_url=match["url"],
                )
                matched_count += 1
                pending = [p for p in pending if p["page_id"] != match["page_id"]]
            else:
                slack.post_payment_unmatched(
                    channel_alerts,
                    sender=sender,
                    amount=amount,
                    date=txn_date,
                    txn_id=txn_id,
                )
                unmatched_count += 1
            new_processed.add(txn_id)

    if new_processed != processed_ids:
        notion.upsert_kv(db_ids["system_settings"], processed_key,
                         ",".join(str(i) for i in sorted(new_processed)[-1000:]))

    print(f"完了: マッチ {matched_count} 件 / 未マッチ {unmatched_count} 件")


if __name__ == "__main__":
    main()
