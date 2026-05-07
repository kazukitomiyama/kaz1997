"""kana_normalizer 単体テスト。"""

from src.kana_normalizer import kana_match, kana_score, normalize_kana


def test_halfwidth_to_fullwidth():
    # 半角カナの法人略称 ｶ) と全角カナ カ) は同一視される
    assert normalize_kana("ｶ)ﾑﾌｧｻ") == normalize_kana("カ)ムファサ")
    # 株式会社 + カナ も同様に冒頭が剥がれる
    assert normalize_kana("株式会社ムファサ") == normalize_kana("カ）ムファサ")


def test_corporate_prefix_stripped():
    assert normalize_kana("カ）ムファサテクノロジー") == normalize_kana("ムファサテクノロジー")
    assert normalize_kana("(カ)ムファサ") == normalize_kana("ムファサ")


def test_small_kana_normalized():
    assert normalize_kana("ムファサ") == "ムフアサ"
    assert normalize_kana("キャンペーン") == "キヤンペン"  # ー も除去


def test_romaji_alias_default():
    n1 = normalize_kana("MUFASA TECHNOLOGY")
    n2 = normalize_kana("ムファサテクノロジー")
    assert n1 == n2


def test_match_partial():
    assert kana_match("カ）ムファサテクノロジー", "ムファサテクノロジータナカ")


def test_score_exact():
    assert kana_score("ムファサ", "ムファサ") == 1.0


def test_score_partial():
    s = kana_score("カ）ムファサテクノロジー", "ムファサテクノロジー")
    assert s >= 0.7


def test_empty():
    assert normalize_kana("") == ""
    assert kana_score("", "ムファサ") == 0.0
