"""振込人カナ名と顧客カナ名のマッチングのためのカナ正規化。

正規化ルール:
1. 半角カタカナ→全角カタカナ
2. ひらがな→カタカナ
3. 小書き仮名→大書き（ァ→ア, ッ→ツ など）
4. ローマ字エイリアス（MUFASA→ムファサ など）を顧客マスタの aliases から引く
5. スペース・記号・濁点を除去
6. 全角→半角英数（社名末尾の英字部対応）
"""

from __future__ import annotations

import re
import unicodedata

# 半角カナ→全角カナ
_HALFWIDTH_KANA = "ｦｧｨｩｪｫｬｭｮｯｰｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝﾞﾟ"
_FULLWIDTH_KANA = "ヲァィゥェォャュョッーアイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン゛゜"
_HALFWIDTH_TO_FULL = str.maketrans(_HALFWIDTH_KANA, _FULLWIDTH_KANA)

# 小書き仮名→大書き
_SMALL_TO_LARGE = str.maketrans({
    "ァ": "ア", "ィ": "イ", "ゥ": "ウ", "ェ": "エ", "ォ": "オ",
    "ャ": "ヤ", "ュ": "ユ", "ョ": "ヨ", "ッ": "ツ",
    "ヮ": "ワ", "ヵ": "カ", "ヶ": "ケ",
    "ぁ": "ア", "ぃ": "イ", "ぅ": "ウ", "ぇ": "エ", "ぉ": "オ",
    "ゃ": "ヤ", "ゅ": "ユ", "ょ": "ヨ", "っ": "ツ",
})

# 法人略称
_CORP_PREFIXES = [
    "カ）", "カ)", "（カ）", "(カ)",
    "ユ）", "ユ)", "（ユ）", "(ユ)",
    "ド）", "ド)",
    "ザ）", "ザ)",
    "シャ）", "シャ)",
    "株式会社", "有限会社", "合同会社", "合資会社", "合名会社",
    "（株）", "(株)", "（有）", "(有)", "（合）", "(合)",
    "ｶ)", "ｶ）",
]

# よくあるローマ字→カナ変換（顧客マスタの aliases に無いとき用のフォールバック辞書）
_DEFAULT_ROMAJI_ALIASES = {
    "MUFASA": "ムファサ",
    "TECHNOLOGY": "テクノロジー",
    "SOLUTIONS": "ソリユシヨンズ",
    "CONSULTING": "コンサルテイング",
    "STUDIO": "スタジオ",
    "LABS": "ラボ",
    "INC": "",
    "LLC": "",
    "LTD": "",
    "CO": "",
}


def _hira_to_kata(s: str) -> str:
    return "".join(
        chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c
        for c in s
    )


def normalize_kana(text: str, romaji_aliases: dict[str, str] | None = None) -> str:
    """マッチング用に文字列を正規化する。

    Returns: 大文字カタカナのみ（記号・スペース・法人略称を除去後）。
              空文字を返す可能性がある。
    """
    if not text:
        return ""

    s = unicodedata.normalize("NFKC", text)
    s = s.translate(_HALFWIDTH_TO_FULL)
    s = _hira_to_kata(s)

    # 法人略称除去（前後どちらに付いてもOK）
    for prefix in _CORP_PREFIXES:
        s = s.replace(prefix, " ")

    # ローマ字エイリアス置換（小書き仮名を含む可能性があるので small→large の前に行う）
    aliases = dict(_DEFAULT_ROMAJI_ALIASES)
    if romaji_aliases:
        aliases.update({k.upper(): v for k, v in romaji_aliases.items()})
    if re.search(r"[A-Za-z]", s):
        upper = s.upper()
        for en, ja in sorted(aliases.items(), key=lambda kv: -len(kv[0])):
            if not en:
                continue
            upper = upper.replace(en, ja)
        s = upper

    # 小書き仮名→大書き（alias 経由のものも含めて統一）
    s = s.translate(_SMALL_TO_LARGE)

    # 残存英数字はそのまま大文字で残す
    s = s.upper()

    # 濁点・半濁点を結合せずに扱うため除去
    s = s.replace("゛", "").replace("゜", "")
    s = re.sub(r"[\s　\.,．，・／/\-‐−ー~〜!！?？@＠#＃\(\)（）\[\]【】「」『』]", "", s)

    return s


def kana_match(a: str, b: str, *,
               aliases_a: dict[str, str] | None = None,
               aliases_b: dict[str, str] | None = None) -> bool:
    """正規化後の前方一致または部分一致でマッチを判定する。"""
    na = normalize_kana(a, aliases_a)
    nb = normalize_kana(b, aliases_b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    # 振込明細のカナは末尾が振込人氏名で、社名 + 担当者の場合がある
    return na in nb or nb in na


def kana_score(a: str, b: str, *,
               aliases_a: dict[str, str] | None = None,
               aliases_b: dict[str, str] | None = None) -> float:
    """0.0〜1.0 の類似度。完全一致=1.0, 部分一致=0.7, 文字一致率を 0.0〜0.6 に。"""
    na = normalize_kana(a, aliases_a)
    nb = normalize_kana(b, aliases_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        return 0.7
    common = sum(1 for c in set(na) if c in nb)
    denom = max(len(set(na)), len(set(nb)))
    return min(0.6, common / denom) if denom else 0.0
