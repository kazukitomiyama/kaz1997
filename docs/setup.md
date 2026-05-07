# セットアップガイド

このドキュメントは Phase 2（認証情報取得）と Phase 6（GitHub Actions クラウド化）に必要な操作の手順を集約したもの。所要時間は合計 1〜2 時間。

## 1. Notion Integration Token

1. https://www.notion.so/my-integrations を開く
2. **+ 新しいインテグレーション**
   - 名前: `accounting-automation`
   - ワークスペース: 自社のワークスペース
   - タイプ: Internal
3. **Internal Integration Token** をコピー → `.env` の `NOTION_INTEGRATION_SECRET` に貼付け
4. 経理用の親ページ（例: `経理ダッシュボード`）を作成
5. その親ページ右上の「⋯」→ **接続** → 上で作ったインテグレーションを追加（重要、これを忘れると DB 作成が 404 で落ちる）
6. 親ページの URL から末尾 32 桁のハッシュを取り出して `.env` の `NOTION_PARENT_PAGE_ID` に貼付け（ハイフンは不要）

## 2. freee Developer App

1. https://app.secure.freee.co.jp/developers/applications を開く
2. **アプリの新規追加**
   - アプリ名: `accounting-automation`
   - 用途: 自社利用
   - コールバックURL: `urn:ietf:wg:oauth:2.0:oob`
3. 作成後の **Client ID** と **Client secret** を `.env` の `FREEE_CLIENT_ID` / `FREEE_CLIENT_SECRET` に貼付け
4. 「権限設定」で以下のスコープを有効化
   - `accounting:docs:read`, `accounting:docs:write`
   - `invoice:docs:read`, `invoice:docs:write`
5. freee 会計の URL `https://secure.freee.co.jp/companies/<COMPANY_ID>/...` から事業所 ID を取得し `.env` の `FREEE_COMPANY_ID` に設定
6. 認可コードを取得: `python -m scripts.freee_oauth_initial`
7. → access_token / refresh_token は Notion「システム設定」DB に自動保存される

## 3. Slack Bot Token

1. https://api.slack.com/apps → **Create New App** → **From scratch**
2. アプリ名: `accounting-bot`、ワークスペース: 自社
3. 左メニュー **OAuth & Permissions**
4. **Scopes** → **Bot Token Scopes** に以下を追加
   - `chat:write`
   - `chat:write.public`（招待されていないチャンネルにも投稿する場合）
5. **Install to Workspace** → 同意
6. 表示された **Bot User OAuth Token (xoxb-...)** を `.env` の `SLACK_BOT_TOKEN` に貼付け
7. 通知用チャンネルを作成（推奨: `#accounting-payments`, `#accounting-dashboard`, `#accounting-alerts`）
8. 各チャンネルで `/invite @accounting-bot` を実行

## 4. Gmail OAuth クライアント

1. https://console.cloud.google.com/ で新規プロジェクト（例: `accounting-automation`）
2. **APIとサービス → ライブラリ** → **Gmail API** を有効化
3. **APIとサービス → OAuth 同意画面**
   - User Type: 外部
   - スコープ: `https://www.googleapis.com/auth/gmail.send`
   - テストユーザーに送信元 Gmail アドレスを追加
4. **APIとサービス → 認証情報 → 認証情報を作成 → OAuth クライアント ID**
   - アプリの種類: デスクトップアプリ
5. JSON をダウンロードして `config/gmail_credentials.json` に保存（gitignore 済）
6. 初回送信時にブラウザでアクセス許可が求められる → `config/gmail_token.json` が自動生成される
7. `.env` の `GMAIL_SENDER` を送信元アドレスに設定

## 5. Notion DB 群を自動生成（Phase 4）

```bash
python -m scripts.setup_notion_dbs
```

成功すると `config/db_ids.json` が生成される（5 つの DB ID）。

作成される DB:
- 顧客マスタ
- 契約
- 請求書
- 月次ダッシュボード
- システム設定

## 6. 既存データの移行（Phase 7）

```bash
# freee 取引先 → Notion 顧客マスタ
python -m scripts.sync_freee_customers
```

- Notion ローマ字エイリアスは手動で記入（例: `MUFASA=ムファサ,TECH=テクノロジー`）

## 7. GitHub Actions クラウド化（Phase 6）

リポジトリ Settings → Secrets and variables → Actions に以下を登録。

### Secrets（暗号化される機密値）

| Secret 名 | 値 |
|---|---|
| `NOTION_INTEGRATION_SECRET` | Notion Integration Token |
| `NOTION_PARENT_PAGE_ID` | Notion 親ページ ID |
| `FREEE_CLIENT_ID` | freee Client ID |
| `FREEE_CLIENT_SECRET` | freee Client Secret |
| `FREEE_COMPANY_ID` | freee 事業所 ID |
| `SLACK_BOT_TOKEN` | Slack Bot Token |
| `DB_IDS_JSON` | `config/db_ids.json` の中身をそのまま貼付け |

> 注: `FREEE_ACCESS_TOKEN` / `FREEE_REFRESH_TOKEN` は GitHub Secrets ではなく Notion システム設定 DB で管理する（Actions 実行のたびに自動更新するため）。

### Variables（公開してよい値）

| Variable 名 | 既定値 |
|---|---|
| `SLACK_CHANNEL_PAYMENTS` | `#accounting-payments` |
| `SLACK_CHANNEL_DASHBOARD` | `#accounting-dashboard` |
| `SLACK_CHANNEL_ALERTS` | `#accounting-alerts` |
| `FREEE_FISCAL_YEAR_END_MONTH` | `12` |

### 動作確認

```bash
gh workflow run check_payments.yml
gh workflow run monthly_dashboard.yml
```

## 8. ローカル Playwright のセットアップ（仕訳自動化）

```bash
# 一度だけ: ブラウザでログイン状態を保存
python -m freee_playwright.login_save_state

# 自動仕訳（最初は必ずドライランで）
python -m freee_playwright.bulk_journalize           # ドライラン
python -m freee_playwright.bulk_journalize --apply   # 本番反映
```

毎朝 PC 起動時に実行するなら、cron または OS のスケジューラに登録する。

## 9. トラブルシューティング

| 症状 | 原因と対処 |
|---|---|
| `setup_notion_dbs` が 404 で落ちる | 親ページにインテグレーションを「接続」していない |
| `check_payments` が 401 で落ちる | freee refresh_token が失効。`freee_oauth_initial` を再実行 |
| Slack に通知が来ない | チャンネルに Bot を `/invite` していない |
| Playwright が起動しない | `playwright install chromium` を実行 |
| Playwright が「ログインしてください」画面に飛ぶ | セッション失効。`login_save_state` を再実行 |
