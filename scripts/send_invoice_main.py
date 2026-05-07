"""オンデマンド請求書発行 & 送信。

使い方:
    # Notion 請求書 DB の特定行（請求書番号で指定）を発行
    python -m scripts.send_invoice_main --invoice INV-2026-0001

    # freee で既に発行済みの請求書を取得して送信
    python -m scripts.send_invoice_main --freee-invoice-id 12345

    # ローカル PDF 生成のみ（送信せず）
    python -m scripts.send_invoice_main --invoice INV-2026-0001 --no-send
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.freee_client import FreeeClient, TokenStore
from src.gmail_sender import GmailSender
from src.notion_client import NotionWrapper
from src.pdf_generator import InvoiceData, InvoiceLine, IssuerInfo, render_invoice_pdf

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
DB_IDS_PATH = ROOT / "config" / "db_ids.json"
COMPANY_PATH = ROOT / "config" / "company.json"
OUTPUT_DIR = ROOT / "output" / "invoices"


def _issuer() -> IssuerInfo:
    company = json.loads(COMPANY_PATH.read_text(encoding="utf-8"))
    bank = company["bank"]
    return IssuerInfo(
        name=company["name"],
        invoice_number=company.get("invoice_number") or os.getenv("COMPANY_INVOICE_NUMBER", ""),
        address=company.get("address"),
        bank_name=bank["name"],
        bank_branch=f"{bank['branch']}（{bank['branch_code']}）",
        bank_account_type=bank["account_type"],
        bank_account_number=bank["account_number"],
        bank_account_holder=bank["account_holder_kana"],
    )


def _send_via_freee(freee_invoice_id: int, *, send: bool) -> None:
    notion = NotionWrapper()
    db_ids = json.loads(DB_IDS_PATH.read_text(encoding="utf-8"))
    token_store = TokenStore(notion=notion, system_settings_db_id=db_ids["system_settings"])
    freee = FreeeClient(token_store=token_store)
    inv = freee.get_invoice(freee_invoice_id)
    if not inv:
        raise SystemExit(f"freee invoice {freee_invoice_id} が見つかりません")
    pdf_bytes = freee.download_invoice_pdf(freee_invoice_id)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = OUTPUT_DIR / f"freee-{freee_invoice_id}.pdf"
    pdf_path.write_bytes(pdf_bytes)
    print(f"PDF 保存: {pdf_path}")

    if not send:
        return

    partner_email = inv.get("partner_email") or inv.get("partner_contact_info") or ""
    if not partner_email:
        raise SystemExit("送信先メールアドレスが取得できません。--to で明示してください。")
    gmail = GmailSender()
    gmail.send(
        to=partner_email,
        subject=f"【請求書】{inv.get('invoice_number', '')} {inv.get('partner_name', '')} 御中",
        body=(f"{inv.get('partner_name', '')} 御中\n\n"
              f"いつもお世話になっております。\n"
              f"請求書をお送りいたします。\n\n"
              f"請求書番号: {inv.get('invoice_number', '')}\n"
              f"請求金額: ¥{int(inv.get('total_amount', 0)):,}\n"
              f"お支払期限: {inv.get('due_date', '')}\n\n"
              f"ご確認のほどよろしくお願いいたします。"),
        attachments=[(f"invoice-{inv.get('invoice_number', '')}.pdf", pdf_bytes)],
    )
    print(f"送信完了: {partner_email}")


def _send_via_notion(invoice_number: str, *, send: bool, to_override: str | None) -> None:
    notion = NotionWrapper()
    db_ids = json.loads(DB_IDS_PATH.read_text(encoding="utf-8"))

    rows = notion.query_all(
        db_ids["invoices"],
        filter_={"property": "請求書番号", "title": {"equals": invoice_number}},
    )
    if not rows:
        raise SystemExit(f"請求書番号 {invoice_number} が見つかりません")
    inv_row = rows[0]

    customer_ids = notion.get_relation_ids(inv_row, "顧客")
    if not customer_ids:
        raise SystemExit("顧客が紐付いていません")
    cust = notion.get_page(customer_ids[0])
    customer_name = notion.get_title(cust, "顧客名")
    customer_email = to_override or cust["properties"].get("請求書送付先メール", {}).get("email") \
        or cust["properties"].get("メールアドレス", {}).get("email")
    customer_address = notion.get_rich_text(cust, "住所")

    amount = int(notion.get_number(inv_row, "請求金額") or 0)
    issue_date_str = notion.get_date(inv_row, "発行日") or date.today().isoformat()
    due_date_str = notion.get_date(inv_row, "支払期限") or (
        date.today() + timedelta(days=30)
    ).isoformat()
    notes = notion.get_rich_text(inv_row, "メモ")

    # 単一明細として PDF を生成（複数明細にしたい場合は明細 DB を別途用意）
    tax_rate = 10
    unit_price = int(amount / 1.10)
    line = InvoiceLine(
        description=f"{customer_name} 業務支援",
        quantity=1,
        unit_price=unit_price,
        tax_rate=tax_rate,
    )
    data = InvoiceData(
        invoice_number=invoice_number,
        issue_date=datetime.fromisoformat(issue_date_str).date(),
        due_date=datetime.fromisoformat(due_date_str).date(),
        customer_name=customer_name,
        customer_address=customer_address,
        lines=[line],
        notes=notes,
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = OUTPUT_DIR / f"{invoice_number}.pdf"
    render_invoice_pdf(data, _issuer(), str(pdf_path))
    pdf_bytes = pdf_path.read_bytes()
    print(f"PDF 生成: {pdf_path}")

    if not send:
        return
    if not customer_email:
        raise SystemExit("送信先メールアドレスが顧客マスタにありません。--to で明示してください。")
    gmail = GmailSender()
    gmail.send(
        to=customer_email,
        subject=f"【請求書】{invoice_number} {customer_name} 御中",
        body=(f"{customer_name} 御中\n\n"
              f"いつもお世話になっております。\n"
              f"請求書をお送りいたします。\n\n"
              f"請求書番号: {invoice_number}\n"
              f"請求金額: ¥{amount:,}\n"
              f"お支払期限: {due_date_str}\n\n"
              f"ご確認のほどよろしくお願いいたします。"),
        attachments=[(f"invoice-{invoice_number}.pdf", pdf_bytes)],
    )
    notion.update_page(inv_row["id"], {
        "ステータス": notion.select("送付済"),
    })
    print(f"送信完了: {customer_email}")


def main() -> None:
    parser = argparse.ArgumentParser()
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--invoice", help="Notion 請求書番号で指定（PDF はローカル生成）")
    g.add_argument("--freee-invoice-id", type=int, help="freee 請求書 ID で指定（PDF は freee 生成）")
    parser.add_argument("--no-send", action="store_true", help="送信せず PDF 生成のみ")
    parser.add_argument("--to", help="送信先メールアドレス上書き")
    args = parser.parse_args()

    send = not args.no_send
    if args.freee_invoice_id:
        _send_via_freee(args.freee_invoice_id, send=send)
    else:
        _send_via_notion(args.invoice, send=send, to_override=args.to)


if __name__ == "__main__":
    main()
