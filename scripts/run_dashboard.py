"""毎月 1 日実行: 前月の経営サマリを集計 → Notion 月次ダッシュボード DB に追記 → Slack 通知。"""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.freee_client import FreeeClient, TokenStore
from src.notion_client import NotionWrapper
from src.slack_notifier import SlackNotifier

load_dotenv()

DB_IDS_PATH = Path(__file__).resolve().parents[1] / "config" / "db_ids.json"

# freee 勘定科目名 → ダッシュボードカテゴリのマッピング
EXPENSE_CATEGORY_MAP = {
    "広告宣伝費": "広告宣伝費",
    "外注費": "外注費",
    "外注工賃": "外注費",
    "通信費": "通信費",
    "消耗品費": "消耗品費",
    "事務用品費": "消耗品費",
    "旅費交通費": "旅費交通費",
    "会議費": "会議費",
    "交際費": "交際費",
    "接待交際費": "交際費",
    "支払手数料": "支払手数料",
}


def _previous_month(today: date) -> tuple[int, int]:
    if today.month == 1:
        return today.year - 1, 12
    return today.year, today.month - 1


def main() -> None:
    db_ids = json.loads(DB_IDS_PATH.read_text(encoding="utf-8"))
    notion = NotionWrapper()
    token_store = TokenStore(notion=notion, system_settings_db_id=db_ids["system_settings"])
    freee = FreeeClient(token_store=token_store)
    slack = SlackNotifier()

    today = date.today()
    year, month = _previous_month(today)
    period = f"{year}-{month:02d}"
    print(f"集計対象: {period}")

    fiscal_year_end = int(os.getenv("FREEE_FISCAL_YEAR_END_MONTH", "12"))
    fiscal_year = year if month <= fiscal_year_end else year + 1

    pl = freee.get_trial_pl(fiscal_year=fiscal_year, start_month=month, end_month=month)
    balances = pl.get("trial_pl", {}).get("balances", [])

    revenue = 0
    total_expense = 0
    by_category: dict[str, int] = {}
    for b in balances:
        name = b.get("account_item_name", "")
        amount = int(b.get("closing_balance", 0) or 0)
        category = b.get("account_category", "") or b.get("account_category_name", "")
        if "売上" in name or category in ("売上高",):
            revenue += amount
            continue
        # 費用判定: closing_balance が借方残（freee は支出を正で返す）
        if amount > 0 and any(k in name for k in [
            "費", "賃", "料", "手数料", "広告", "通信", "外注", "旅費", "交際", "会議", "消耗"
        ]):
            total_expense += amount
            cat = EXPENSE_CATEGORY_MAP.get(name, "その他")
            by_category[cat] = by_category.get(cat, 0) + amount

    gross_profit = revenue - total_expense

    # 未入金請求の件数 / 合計
    unpaid = notion.query_all(
        db_ids["invoices"],
        filter_={"or": [
            {"property": "ステータス", "select": {"equals": "発行済"}},
            {"property": "ステータス", "select": {"equals": "送付済"}},
        ]},
    )
    unpaid_count = len(unpaid)
    unpaid_total = sum(int(notion.get_number(r, "請求金額") or 0) for r in unpaid)

    # Notion ダッシュボード DB へ書込
    properties = {
        "対象月": notion.title(period),
        "売上": notion.number(revenue),
        "費用合計": notion.number(total_expense),
        "粗利": notion.number(gross_profit),
        "粗利率": notion.number(gross_profit / revenue if revenue else 0),
        "未入金請求件数": notion.number(unpaid_count),
        "未入金合計": notion.number(unpaid_total),
    }
    for cat in ["広告宣伝費", "外注費", "通信費", "消耗品費", "旅費交通費",
                "会議費", "交際費", "支払手数料", "その他"]:
        properties[cat] = notion.number(by_category.get(cat, 0))

    # 既存月があれば更新、無ければ追加
    existing = notion.query_all(
        db_ids["monthly_dashboard"],
        filter_={"property": "対象月", "title": {"equals": period}},
    )
    if existing:
        notion.update_page(existing[0]["id"], properties)
        page_url = existing[0].get("url", "")
    else:
        page = notion.create_page(db_ids["monthly_dashboard"], properties)
        page_url = page.get("url", "")

    # Slack 通知
    top5 = sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)[:5]
    slack.post_dashboard(
        os.getenv("SLACK_CHANNEL_DASHBOARD", "#accounting-dashboard"),
        period=period,
        revenue=revenue,
        expense=total_expense,
        gross_profit=gross_profit,
        top_expenses=top5,
        notion_url=page_url,
    )
    print(f"完了: {period} ダッシュボード更新済み")


if __name__ == "__main__":
    main()
