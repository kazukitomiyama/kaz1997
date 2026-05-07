"""freee（請求 / 会計）の取引先一覧を Notion 顧客マスタ DB に同期する。

初回のフルインポート、および以降の増分マージ用。
freee_partner_id をキーに既存行を更新する。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.freee_client import FreeeClient, TokenStore
from src.notion_client import NotionWrapper

load_dotenv()
DB_IDS_PATH = Path(__file__).resolve().parents[1] / "config" / "db_ids.json"


def main() -> None:
    db_ids = json.loads(DB_IDS_PATH.read_text(encoding="utf-8"))
    notion = NotionWrapper()
    token_store = TokenStore(notion=notion, system_settings_db_id=db_ids["system_settings"])
    freee = FreeeClient(token_store=token_store)

    # freee 取引先を全件取得
    partners: list[dict] = []
    offset = 0
    while True:
        page = freee.list_partners(limit=100, offset=offset)
        if not page:
            break
        partners.extend(page)
        if len(page) < 100:
            break
        offset += 100
    print(f"freee 取引先 {len(partners)} 件 取得")

    # 既存 Notion 顧客を freee_partner_id でインデックス化
    existing = notion.query_all(db_ids["customers"])
    by_freee_id: dict[int, str] = {}
    for r in existing:
        fid = notion.get_number(r, "freee_partner_id")
        if fid:
            by_freee_id[int(fid)] = r["id"]

    created = 0
    updated = 0
    for p in partners:
        fid = int(p.get("id", 0))
        if not fid:
            continue
        name = p.get("name", "") or p.get("long_name", "") or ""
        kana = p.get("name_kana", "") or ""
        email = p.get("email") or ""
        phone = p.get("phone") or ""
        address = p.get("address_attributes", {}).get("street_name1", "") if p.get("address_attributes") else ""
        invoice_no = p.get("invoice_registration_number") or ""
        partner_type = "法人" if p.get("org_code") else "個人"

        properties = {
            "顧客名": notion.title(name),
            "顧客名カナ": notion.rich_text(kana),
            "顧客タイプ": notion.select(partner_type),
            "メールアドレス": notion.email(email or None),
            "電話番号": notion.phone(phone or None),
            "住所": notion.rich_text(address),
            "インボイス番号": notion.rich_text(invoice_no),
            "freee_partner_id": notion.number(fid),
        }
        if fid in by_freee_id:
            notion.update_page(by_freee_id[fid], properties)
            updated += 1
        else:
            notion.create_page(db_ids["customers"], properties)
            created += 1

    print(f"完了: 新規 {created} / 更新 {updated}")


if __name__ == "__main__":
    main()
