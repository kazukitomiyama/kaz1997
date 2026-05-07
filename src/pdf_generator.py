"""請求書 PDF 生成（reportlab、日本語対応）。

freee API でも `/api/1/invoices/{id}/download` で PDF を取得できるが、
カスタムレイアウト / オフライン生成 / freee 未契約環境向けにローカル生成も提供する。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

# 日本語フォント（reportlab 同梱の CID フォント = 別ファイル不要）
pdfmetrics.registerFont(UnicodeCIDFont("HeiseiKakuGo-W5"))
pdfmetrics.registerFont(UnicodeCIDFont("HeiseiMin-W3"))
JP_FONT = "HeiseiKakuGo-W5"
JP_FONT_LIGHT = "HeiseiMin-W3"


@dataclass
class InvoiceLine:
    description: str
    quantity: float
    unit_price: int
    tax_rate: int = 10  # 10 / 8 / 0


@dataclass
class InvoiceData:
    invoice_number: str
    issue_date: date
    due_date: date
    customer_name: str
    customer_address: Optional[str]
    lines: list[InvoiceLine]
    notes: Optional[str] = None


@dataclass
class IssuerInfo:
    name: str
    invoice_number: str  # T+13桁
    address: Optional[str]
    bank_name: str
    bank_branch: str
    bank_account_type: str
    bank_account_number: str
    bank_account_holder: str


def _money(n: int | float) -> str:
    return f"¥{int(n):,}"


def _draw_table(c: canvas.Canvas, x: float, y: float, lines: list[InvoiceLine]) -> tuple[float, dict[int, int]]:
    headers = ["品目", "数量", "単価", "税率", "金額（税抜）"]
    col_widths = [80 * mm, 20 * mm, 25 * mm, 15 * mm, 30 * mm]

    c.setFont(JP_FONT, 9)
    c.setFillColor(colors.HexColor("#f3f4f6"))
    c.rect(x, y - 7 * mm, sum(col_widths), 7 * mm, fill=1, stroke=0)
    c.setFillColor(colors.black)
    cx = x
    for h, w in zip(headers, col_widths):
        c.drawString(cx + 2 * mm, y - 5 * mm, h)
        cx += w

    y -= 7 * mm
    by_rate: dict[int, int] = {}
    c.setFont(JP_FONT_LIGHT, 9)
    for line in lines:
        amount = int(line.quantity * line.unit_price)
        by_rate[line.tax_rate] = by_rate.get(line.tax_rate, 0) + amount
        cx = x
        c.drawString(cx + 2 * mm, y - 5 * mm, line.description[:30])
        cx += col_widths[0]
        c.drawRightString(cx + col_widths[1] - 2 * mm, y - 5 * mm, f"{line.quantity:g}")
        cx += col_widths[1]
        c.drawRightString(cx + col_widths[2] - 2 * mm, y - 5 * mm, _money(line.unit_price))
        cx += col_widths[2]
        c.drawRightString(cx + col_widths[3] - 2 * mm, y - 5 * mm, f"{line.tax_rate}%")
        cx += col_widths[3]
        c.drawRightString(cx + col_widths[4] - 2 * mm, y - 5 * mm, _money(amount))
        y -= 7 * mm
        c.setStrokeColor(colors.HexColor("#e5e7eb"))
        c.line(x, y, x + sum(col_widths), y)

    return y, by_rate


def render_invoice_pdf(data: InvoiceData, issuer: IssuerInfo, output_path: str) -> str:
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    c = canvas.Canvas(output_path, pagesize=A4)
    width, height = A4

    # タイトル
    c.setFont(JP_FONT, 22)
    c.drawCentredString(width / 2, height - 25 * mm, "請求書")

    # 請求書番号 / 発行日
    c.setFont(JP_FONT_LIGHT, 10)
    c.drawRightString(width - 20 * mm, height - 35 * mm, f"請求書番号: {data.invoice_number}")
    c.drawRightString(width - 20 * mm, height - 41 * mm, f"発行日: {data.issue_date.isoformat()}")
    c.drawRightString(width - 20 * mm, height - 47 * mm, f"お支払期限: {data.due_date.isoformat()}")

    # 宛名
    c.setFont(JP_FONT, 14)
    c.drawString(20 * mm, height - 55 * mm, f"{data.customer_name} 御中")
    if data.customer_address:
        c.setFont(JP_FONT_LIGHT, 9)
        c.drawString(20 * mm, height - 61 * mm, data.customer_address)

    # 発行者情報
    c.setFont(JP_FONT, 11)
    c.drawRightString(width - 20 * mm, height - 60 * mm, issuer.name)
    c.setFont(JP_FONT_LIGHT, 9)
    line_y = height - 66 * mm
    if issuer.address:
        c.drawRightString(width - 20 * mm, line_y, issuer.address)
        line_y -= 5 * mm
    c.drawRightString(width - 20 * mm, line_y, f"登録番号: {issuer.invoice_number}")

    # 明細
    table_top = height - 90 * mm
    end_y, by_rate = _draw_table(c, 20 * mm, table_top, data.lines)

    # 合計
    subtotal = sum(amount for amount in by_rate.values())
    tax = sum(int(amount * rate / 100) for rate, amount in by_rate.items())
    total = subtotal + tax

    summary_y = end_y - 10 * mm
    c.setFont(JP_FONT, 10)
    c.drawRightString(width - 60 * mm, summary_y, "小計")
    c.drawRightString(width - 20 * mm, summary_y, _money(subtotal))
    summary_y -= 6 * mm
    for rate, amount in sorted(by_rate.items(), reverse=True):
        c.setFont(JP_FONT_LIGHT, 9)
        c.drawRightString(width - 60 * mm, summary_y, f"{rate}%対象")
        c.drawRightString(width - 20 * mm, summary_y, _money(amount))
        summary_y -= 5 * mm
        c.drawRightString(width - 60 * mm, summary_y, f"消費税({rate}%)")
        c.drawRightString(width - 20 * mm, summary_y, _money(int(amount * rate / 100)))
        summary_y -= 5 * mm
    summary_y -= 3 * mm
    c.setFont(JP_FONT, 13)
    c.setStrokeColor(colors.black)
    c.line(width - 80 * mm, summary_y + 7 * mm, width - 20 * mm, summary_y + 7 * mm)
    c.drawRightString(width - 60 * mm, summary_y, "合計")
    c.drawRightString(width - 20 * mm, summary_y, _money(total))

    # 振込先
    bank_y = 50 * mm
    c.setFont(JP_FONT, 10)
    c.drawString(20 * mm, bank_y, "お振込先")
    c.setFont(JP_FONT_LIGHT, 9)
    c.drawString(20 * mm, bank_y - 6 * mm,
                 f"{issuer.bank_name} {issuer.bank_branch} "
                 f"{issuer.bank_account_type} {issuer.bank_account_number}")
    c.drawString(20 * mm, bank_y - 11 * mm, f"名義: {issuer.bank_account_holder}")
    c.drawString(20 * mm, bank_y - 16 * mm, "※振込手数料は貴社負担にてお願いいたします。")

    if data.notes:
        c.setFont(JP_FONT_LIGHT, 9)
        c.drawString(20 * mm, 25 * mm, f"備考: {data.notes}")

    c.showPage()
    c.save()
    return output_path
