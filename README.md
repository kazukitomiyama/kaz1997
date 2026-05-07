# 経理自動化システム — 株式会社MUFASA Technology

freee 会計 + Notion + Gmail + Slack + GitHub Actions を組み合わせた、経理業務の自動化基盤。

## 全体像

```
[GitHub Actions] ────毎時──→ check_payments       銀行入金検知 → Notion更新 → Slack通知
                ──毎月1日──→ run_dashboard        前月の経営サマリ集計 → Slack通知
                ──毎月28日─→ journalize_reminder  ローカル仕訳のリマインダー

[ローカルPC]                  bulk_journalize     Playwrightで自動仕訳（Shadow DOM対応）

[オンデマンド]                send_invoice_main   請求書PDF生成 → Gmail送信 → Notion更新
                              sync_freee_customers  freee取引先 → Notion 顧客マスタ
```

## 構成ファイル

```
src/
├── freee_client.py          # freee API（OAuth自動更新）
├── notion_client.py         # Notion CRUD ラッパー
├── kana_normalizer.py       # 振込人カナ→顧客カナ マッチ用正規化
├── pdf_generator.py         # 請求書PDF（reportlab）
├── gmail_sender.py          # Gmail API 送信
└── slack_notifier.py        # Slack 通知

scripts/
├── setup_notion_dbs.py      # Phase 4: 5つのNotion DBを一括生成
├── freee_oauth_initial.py   # 初回 freee OAuth
├── sync_freee_customers.py  # freee取引先 → Notion 同期
├── check_payments.py        # 入金チェック（Actions毎時）
├── run_dashboard.py         # 月次集計（Actions毎月1日）
└── send_invoice_main.py     # 請求書発行＆送信（オンデマンド）

freee_playwright/
├── login_save_state.py      # 一度だけ実行: ブラウザログイン状態保存
├── bulk_journalize.py       # 自動仕訳本体（ローカル実行）
└── rules.py                 # 勘定科目分類ルール

.github/workflows/
├── check_payments.yml
├── monthly_dashboard.yml
└── monthly_journalize_reminder.yml

config/
├── company.json             # 会社情報（公開コミット可）
├── db_ids.json              # Notion DB ID（自動生成・gitignore）
└── company.json
```

## セットアップ手順

詳細は `docs/setup.md` を参照。要約:

1. **環境構築**
   ```
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium
   cp .env.example .env  # 値を埋める
   ```

2. **認証情報の取得**（Phase 2 — `docs/setup.md` 参照）
   - Notion Integration Token
   - freee Developer App (Client ID/Secret)
   - Slack Bot Token
   - Gmail OAuth クライアント

3. **Notion DB 作成**（Phase 4）
   ```
   python -m scripts.setup_notion_dbs
   ```
   → `config/db_ids.json` が生成される

4. **freee 初回認可**
   ```
   python -m scripts.freee_oauth_initial
   ```
   → トークンが Notion システム設定 DB に保存される

5. **既存データ移行**（Phase 7）
   ```
   python -m scripts.sync_freee_customers
   ```

6. **動作確認**
   ```
   python -m scripts.check_payments
   python -m scripts.run_dashboard
   ```

7. **Playwright ローカル仕訳の準備**
   ```
   python -m freee_playwright.login_save_state    # 一度だけ
   python -m freee_playwright.bulk_journalize     # 既定でドライラン
   python -m freee_playwright.bulk_journalize --apply  # 本番反映
   ```

8. **GitHub Secrets 登録 & Actions 有効化**（Phase 6）
   `docs/setup.md` の「GitHub Secrets」を参照。

## 日常運用

| タイミング | 何が動く | 場所 |
|---|---|---|
| 毎時 17 分 | 入金確認・Notion更新・Slack通知 | GitHub Actions |
| 毎月 1 日 | 前月経営サマリ生成 | GitHub Actions |
| 毎月 28 日 | 仕訳リマインダー | GitHub Actions |
| 毎朝（任意） | カード決済の自動仕訳 | ローカル PC |
| 必要時 | 請求書発行・送信 | Claude / 手動 |

## 限界

- freee の「仕訳作成 API」は非公開のため、Playwright UI 操作で代替している。画面構造変更で動かなくなる可能性あり。
- Playwright 用の保存セッションは数日〜数週間で切れるため、定期的な再ログインが必要。
- GitHub Actions の `schedule` は最大数時間遅延することがある。
- 決算・税務申告は人間 or 税理士が担当する前提（自動化対象外）。

## テスト

```
pytest tests/
```
