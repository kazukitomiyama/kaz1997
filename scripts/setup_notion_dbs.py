"""Phase 4: 親ページ配下に 5 つの Notion DB を一括作成する。

実行方法:
    python -m scripts.setup_notion_dbs

完了後、config/db_ids.json に各 DB の ID が保存される。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# プロジェクトルートを sys.path へ
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.notion_client import NotionWrapper

load_dotenv()

DB_IDS_PATH = Path(__file__).resolve().parents[1] / "config" / "db_ids.json"


def _select(opts: list[str]) -> dict:
    return {"select": {"options": [{"name": o} for o in opts]}}


def _multi_select(opts: list[str]) -> dict:
    return {"multi_select": {"options": [{"name": o} for o in opts]}}


def _status_options(opts: list[str]) -> dict:
    return {"select": {"options": [{"name": o} for o in opts]}}


CUSTOMERS_SCHEMA = {
    "顧客名": {"title": {}},
    "顧客名カナ": {"rich_text": {}},
    "ローマ字エイリアス": {"rich_text": {}},
    "顧客タイプ": _select(["法人", "個人事業主", "個人"]),
    "メールアドレス": {"email": {}},
    "請求書送付先メール": {"email": {}},
    "電話番号": {"phone_number": {}},
    "住所": {"rich_text": {}},
    "インボイス番号": {"rich_text": {}},
    "freee_partner_id": {"number": {"format": "number"}},
    "備考": {"rich_text": {}},
    "登録日": {"created_time": {}},
}

CONTRACTS_SCHEMA = {
    "契約名": {"title": {}},
    "顧客": {"relation": {"database_id": "PLACEHOLDER", "single_property": {}}},
    "契約形態": _select(["月額継続", "単発", "従量"]),
    "月額金額": {"number": {"format": "yen"}},
    "税率": _select(["10%", "8%", "0%"]),
    "開始日": {"date": {}},
    "終了日": {"date": {}},
    "支払サイト": _select(["月末締め翌月末払い", "月末締め翌々月末払い", "請求から30日以内"]),
    "ステータス": _select(["有効", "停止", "終了"]),
    "備考": {"rich_text": {}},
}

INVOICES_SCHEMA = {
    "請求書番号": {"title": {}},
    "顧客": {"relation": {"database_id": "PLACEHOLDER", "single_property": {}}},
    "契約": {"relation": {"database_id": "PLACEHOLDER", "single_property": {}}},
    "請求金額": {"number": {"format": "yen"}},
    "税抜金額": {"number": {"format": "yen"}},
    "発行日": {"date": {}},
    "支払期限": {"date": {}},
    "ステータス": _select(["下書き", "発行済", "送付済", "入金済", "未マッチ", "貸倒"]),
    "freee_invoice_id": {"number": {"format": "number"}},
    "freee_deal_id": {"number": {"format": "number"}},
    "入金日": {"date": {}},
    "入金額": {"number": {"format": "yen"}},
    "差額": {"formula": {"expression": "prop(\"入金額\") - prop(\"請求金額\")"}},
    "PDFリンク": {"url": {}},
    "メモ": {"rich_text": {}},
}

DASHBOARD_SCHEMA = {
    "対象月": {"title": {}},
    "売上": {"number": {"format": "yen"}},
    "費用合計": {"number": {"format": "yen"}},
    "粗利": {"number": {"format": "yen"}},
    "粗利率": {"number": {"format": "percent"}},
    "広告宣伝費": {"number": {"format": "yen"}},
    "外注費": {"number": {"format": "yen"}},
    "通信費": {"number": {"format": "yen"}},
    "消耗品費": {"number": {"format": "yen"}},
    "旅費交通費": {"number": {"format": "yen"}},
    "会議費": {"number": {"format": "yen"}},
    "交際費": {"number": {"format": "yen"}},
    "支払手数料": {"number": {"format": "yen"}},
    "その他": {"number": {"format": "yen"}},
    "現金預金残高": {"number": {"format": "yen"}},
    "未入金請求件数": {"number": {"format": "number"}},
    "未入金合計": {"number": {"format": "yen"}},
    "更新日時": {"last_edited_time": {}},
    "備考": {"rich_text": {}},
}

SYSTEM_SETTINGS_SCHEMA = {
    "Key": {"title": {}},
    "Value": {"rich_text": {}},
    "更新日時": {"last_edited_time": {}},
    "備考": {"rich_text": {}},
}


def _create(notion: NotionWrapper, parent: str, title: str, schema: dict,
            relation_targets: dict[str, str] | None = None) -> str:
    """Notion DB を作成し、ID を返す。relation の database_id は後から PATCH する設計。"""
    schema_to_send = {}
    for k, v in schema.items():
        if "relation" in v and v["relation"].get("database_id") == "PLACEHOLDER":
            target = (relation_targets or {}).get(k)
            if target:
                schema_to_send[k] = {"relation": {"database_id": target,
                                                   "single_property": {}}}
            else:
                # まだターゲットが無い場合は rich_text で代替して後で PATCH
                schema_to_send[k] = {"rich_text": {}}
        else:
            schema_to_send[k] = v
    db = notion.create_database(parent, title, schema_to_send)
    return db["id"]


def main() -> None:
    parent = os.getenv("NOTION_PARENT_PAGE_ID", "").replace("-", "")
    if not parent:
        print("[ERROR] NOTION_PARENT_PAGE_ID が未設定です。", file=sys.stderr)
        sys.exit(1)

    notion = NotionWrapper()
    print("→ 顧客マスタ DB を作成…")
    customers_id = _create(notion, parent, "顧客マスタ", CUSTOMERS_SCHEMA)

    print("→ 契約 DB を作成…")
    contracts_id = _create(notion, parent, "契約", CONTRACTS_SCHEMA,
                           relation_targets={"顧客": customers_id})

    print("→ 請求書 DB を作成…")
    invoices_id = _create(notion, parent, "請求書", INVOICES_SCHEMA,
                          relation_targets={"顧客": customers_id, "契約": contracts_id})

    print("→ 月次ダッシュボード DB を作成…")
    dashboard_id = _create(notion, parent, "月次ダッシュボード", DASHBOARD_SCHEMA)

    print("→ システム設定 DB を作成…")
    settings_id = _create(notion, parent, "システム設定", SYSTEM_SETTINGS_SCHEMA)

    db_ids = {
        "customers": customers_id,
        "contracts": contracts_id,
        "invoices": invoices_id,
        "monthly_dashboard": dashboard_id,
        "system_settings": settings_id,
    }
    DB_IDS_PATH.write_text(json.dumps(db_ids, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n完了: {DB_IDS_PATH} に DB ID を保存しました")
    for k, v in db_ids.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
