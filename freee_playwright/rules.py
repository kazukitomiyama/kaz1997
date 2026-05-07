"""カード決済の取引内容から勘定科目を判定するルールエンジン。

ルールは上から順に評価し、最初にマッチしたものが採用される。
カスタマイズはこのファイルを直接編集する。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class JournalRule:
    pattern: str  # 取引内容の正規表現（大文字小文字を無視）
    account_item: str  # 借方勘定科目
    tax_rate: int = 10
    note_template: str = ""
    amount_min: Optional[int] = None
    amount_max: Optional[int] = None
    custom: Optional[Callable[[dict], bool]] = None


RULES: list[JournalRule] = [
    # === 広告宣伝費 ===
    JournalRule(r"FACEBK|META PLATFORMS|FACEBOOK", "広告宣伝費", 10, "Meta広告"),
    JournalRule(r"GOOGLE\s*ADS|GOOGLE\s*ADWORDS", "広告宣伝費", 10, "Google広告"),
    JournalRule(r"X\s*CORP|TWITTER", "広告宣伝費", 10, "X(Twitter)広告"),
    JournalRule(r"LINE\s*ADS", "広告宣伝費", 10, "LINE広告"),
    JournalRule(r"TIKTOK", "広告宣伝費", 10, "TikTok広告"),

    # === 外注費 ===
    JournalRule(r"CROWDWORKS|ｸﾗｳﾄﾞﾜｰｸｽ|クラウドワークス", "外注費", 10, "CrowdWorks"),
    JournalRule(r"LANCERS|ﾗﾝｻｰｽﾞ", "外注費", 10, "Lancers"),

    # === 通信費（クラウドサービス系） ===
    JournalRule(r"CLAUDE|ANTHROPIC", "通信費", 10, "Claude"),
    JournalRule(r"OPENAI", "通信費", 10, "OpenAI"),
    JournalRule(r"VERCEL", "通信費", 10, "Vercel"),
    JournalRule(r"GITHUB", "通信費", 10, "GitHub"),
    JournalRule(r"NOTION", "通信費", 10, "Notion"),
    JournalRule(r"SLACK", "通信費", 10, "Slack"),
    JournalRule(r"AWS|AMAZON\s*WEB", "通信費", 10, "AWS"),
    JournalRule(r"GOOGLE\s*WORKSPACE|GSUITE", "通信費", 10, "Google Workspace"),
    JournalRule(r"FREEE\b", "通信費", 10, "freee"),
    JournalRule(r"FIGMA", "通信費", 10, "Figma"),

    # === 消耗品費 ===
    JournalRule(r"AMAZON|ｱﾏｿﾞﾝ|アマゾン", "消耗品費", 10, "Amazon購入"),
    JournalRule(r"ﾖﾄﾞﾊﾞｼ|ヨドバシ|YODOBASHI", "消耗品費", 10, "ヨドバシ"),

    # === 旅費交通費 ===
    JournalRule(r"TAXI|ﾀｸｼｰ|タクシー|GO\s*TAXI|S\.RIDE|DiDi|UBER", "旅費交通費", 10, "タクシー"),
    JournalRule(r"NFC|MOBILE\s*SUICA|PASMO|ICOCA", "旅費交通費", 10, "公共交通"),
    JournalRule(r"JR\b|新幹線|ANA|JAL", "旅費交通費", 10, "出張交通費"),

    # === 会議費 / 交際費（金額で分岐） ===
    JournalRule(r"ｶﾌｪ|カフェ|STARBUCKS|DOUTOR|TULLY", "会議費", 10, "カフェ会議",
                amount_max=10000),
    JournalRule(r"レストラン|居酒屋|寿司|焼肉|鉄板|ビストロ|食堂|RESTAURANT|BAR\b",
                "会議費", 10, "飲食(会議)", amount_max=10000),
    JournalRule(r"レストラン|居酒屋|寿司|焼肉|鉄板|ビストロ|食堂|RESTAURANT|BAR\b",
                "交際費", 10, "飲食(接待)", amount_min=10001),

    # === 支払手数料 ===
    JournalRule(r"振込手数料|ﾌﾘｺﾐﾃｽｳﾘｮｳ", "支払手数料", 10, "振込手数料"),

    # === カード会社引落（カード決済→未払金、口座引落→未払金消込） ===
    JournalRule(r"UPSIDER", "未払金", 10, "UPSIDER引落"),
    JournalRule(r"AMERICAN\s*EXPRESS|AMEX|アメックス", "未払金", 10, "アメックス引落"),
    JournalRule(r"FREEEｶｰﾄﾞ|freeeカード", "未払金", 10, "freeeカード引落"),
]


# 売上科目の特例（顧客名カナを含む振込）→ 売上高
SALES_PATTERN = re.compile(r"^[ｦ-ﾟア-ンァ-ヶーヮ\s]+$")


def classify(*, description: str, amount: int) -> Optional[JournalRule]:
    """取引内容と金額から該当ルールを返す。マッチ無しなら None。"""
    if not description:
        return None
    for rule in RULES:
        if not re.search(rule.pattern, description, re.IGNORECASE):
            continue
        if rule.amount_min is not None and amount < rule.amount_min:
            continue
        if rule.amount_max is not None and amount > rule.amount_max:
            continue
        if rule.custom and not rule.custom({"description": description, "amount": amount}):
            continue
        return rule
    return None
