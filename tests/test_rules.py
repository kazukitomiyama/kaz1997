"""freee_playwright/rules.py の分類テスト。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from freee_playwright.rules import classify


def test_meta_ad():
    r = classify(description="META PLATFORMS INC", amount=50000)
    assert r and r.account_item == "広告宣伝費"


def test_crowdworks():
    r = classify(description="CROWDWORKS", amount=20000)
    assert r and r.account_item == "外注費"


def test_aws():
    r = classify(description="AMAZON WEB SERVICES", amount=15000)
    assert r and r.account_item == "通信費"


def test_amazon_purchase():
    # 通信費(AWS) より先に「AMAZON」の消耗品費パターンが評価されるが、
    # AMAZON WEB と AMAZON は別パターンなので AWS は通信費に行く想定
    r = classify(description="AMAZON.CO.JP", amount=3000)
    assert r and r.account_item == "消耗品費"


def test_taxi():
    r = classify(description="GO TAXI", amount=2500)
    assert r and r.account_item == "旅費交通費"


def test_meeting_under_10k():
    r = classify(description="STARBUCKS", amount=900)
    assert r and r.account_item == "会議費"


def test_entertainment_over_10k():
    r = classify(description="高級寿司店", amount=30000)
    assert r and r.account_item == "交際費"


def test_unknown():
    assert classify(description="UNKNOWN MERCHANT XYZ", amount=1000) is None
