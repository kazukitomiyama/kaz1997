"""Slack 通知ユーティリティ（Bot Token 経由）。"""

from __future__ import annotations

import os
from typing import Optional

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError


class SlackNotifier:
    def __init__(self, token: Optional[str] = None):
        self._token = token or os.getenv("SLACK_BOT_TOKEN", "")
        if not self._token:
            raise RuntimeError("SLACK_BOT_TOKEN が未設定です")
        self.client = WebClient(token=self._token)

    def post(self, channel: str, text: str, blocks: Optional[list[dict]] = None) -> None:
        try:
            self.client.chat_postMessage(channel=channel, text=text, blocks=blocks)
        except SlackApiError as e:
            raise RuntimeError(f"Slack 投稿失敗: {e.response['error']}") from e

    def post_payment_matched(self, channel: str, *, customer_name: str, amount: int,
                             invoice_number: str, notion_url: Optional[str] = None) -> None:
        text = f"入金確認: {customer_name} ¥{amount:,} ({invoice_number})"
        blocks: list[dict] = [
            {"type": "header", "text": {"type": "plain_text", "text": "入金確認"}},
            {"type": "section", "fields": [
                {"type": "mrkdwn", "text": f"*顧客*\n{customer_name}"},
                {"type": "mrkdwn", "text": f"*金額*\n¥{amount:,}"},
                {"type": "mrkdwn", "text": f"*請求番号*\n{invoice_number}"},
                {"type": "mrkdwn", "text": "*ステータス*\n入金済"},
            ]},
        ]
        if notion_url:
            blocks.append({"type": "actions", "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": "Notionで開く"},
                 "url": notion_url},
            ]})
        self.post(channel, text, blocks)

    def post_payment_unmatched(self, channel: str, *, sender: str, amount: int,
                               date: str, txn_id: int) -> None:
        text = f"未マッチ入金: {sender} ¥{amount:,} ({date}) ※確認必要"
        blocks = [
            {"type": "header", "text": {"type": "plain_text", "text": "確認必要：未マッチ入金"}},
            {"type": "section", "fields": [
                {"type": "mrkdwn", "text": f"*振込人*\n{sender or '(不明)'}"},
                {"type": "mrkdwn", "text": f"*金額*\n¥{amount:,}"},
                {"type": "mrkdwn", "text": f"*入金日*\n{date}"},
                {"type": "mrkdwn", "text": f"*取引ID*\n{txn_id}"},
            ]},
        ]
        self.post(channel, text, blocks)

    def post_dashboard(self, channel: str, *, period: str, revenue: int, expense: int,
                       gross_profit: int, top_expenses: list[tuple[str, int]],
                       notion_url: Optional[str] = None) -> None:
        text = f"月次ダッシュボード {period}: 売上 ¥{revenue:,} / 費用 ¥{expense:,}"
        fields = [
            {"type": "mrkdwn", "text": f"*売上高*\n¥{revenue:,}"},
            {"type": "mrkdwn", "text": f"*費用合計*\n¥{expense:,}"},
            {"type": "mrkdwn", "text": f"*粗利*\n¥{gross_profit:,}"},
            {"type": "mrkdwn", "text": f"*粗利率*\n{(gross_profit / revenue * 100):.1f}%"
                                       if revenue else "*粗利率*\n-"},
        ]
        blocks: list[dict] = [
            {"type": "header", "text": {"type": "plain_text", "text": f"月次経営サマリ {period}"}},
            {"type": "section", "fields": fields},
        ]
        if top_expenses:
            lines = "\n".join(f"・{name}: ¥{amount:,}" for name, amount in top_expenses)
            blocks.append({"type": "section",
                           "text": {"type": "mrkdwn", "text": f"*主要費用 TOP5*\n{lines}"}})
        if notion_url:
            blocks.append({"type": "actions", "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": "Notionで詳細"},
                 "url": notion_url},
            ]})
        self.post(channel, text, blocks)
