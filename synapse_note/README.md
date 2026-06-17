# 🌌 SYNAPSE NOTE

アイアンマンの JARVIS のような、**話しかけるだけ**で動く秘書エージェント。

会話を聞き取り → アイデアと ToDo を自動で抽出 → ToDo を自律実行して成果物を
フォルダに格納する。**タイピング不要。会話してるだけでアイデアが貯まり、
タスクをこなしてくれる。**

```
  🎙 話す（Zoom中でもOK）
      │  ブラウザの音声認識（日本語・ハンズフリー）
      ▼
  📝 会話ログに蓄積
      │  Claude（claude-opus-4-8）が解析
      ├─▶ 💡 アイデア   … 着想・メモ・決定事項を抽出
      └─▶ ✅ タスク     … 「〜する」を ToDo 化
              │  AIが作れるものは自動実行
              ▼
          📄 成果物を deliverables/ に格納
```

## できること

| 画面の機能 | 中身 |
|---|---|
| 🎙 中央のマイク | Web Speech API でハンズフリー音声入力（タイピング不要） |
| 💡 アイデア | 会話から着想・メモを自動抽出して蓄積 |
| ✅ タスク | 行動を ToDo 化。AIが作れるものは自動で実行 |
| 📄 成果物 | 実行結果（文章・計画・下書き等）を `deliverables/` に保存・閲覧 |
| 🌀 会話ログ | 聞き取った発話をそのまま記録 |

## セットアップ

```bash
cd synapse_note
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # ANTHROPIC_API_KEY を設定（任意）
./run.sh                    # → http://localhost:8000
```

ブラウザ（Chrome / Edge 推奨）で開き、中央のマイクをタップして話しかけてください。

> **APIキーが無くても動きます**：キー未設定時は「簡易モード」でキーワード抽出と
> プレースホルダ成果物を生成します。Claude を設定すると抽出精度と成果物の品質が
> 一段上がります。

## 構成

```
synapse_note/
├── backend/
│   ├── app.py        # FastAPI: 取り込み・状態API・バックグラウンド実行
│   ├── agent.py      # Claude: アイデア/タスク抽出・タスク実行（成果物生成）
│   ├── store.py      # SQLite 永続化（会話ログ・アイデア・タスク）
│   └── config.py     # 設定（モデル・パス）
├── frontend/
│   ├── index.html    # JARVIS風 UI
│   ├── style.css     # 宇宙テーマ
│   └── app.js        # 音声認識・ポーリング・描画
├── deliverables/     # 生成された成果物の格納先
├── requirements.txt
└── run.sh
```

## 仕組みのポイント

- **音声はブラウザ側**で文字起こし（`webkitSpeechRecognition`）。サーバへは確定
  テキストのみ送るので、Zoom や通話中でもマイクから拾える。
- **抽出は逐次・実行は並列**：取り込み（`/api/ingest`）ごとにバックグラウンドで
  Claude が解析し、自動実行可能なタスクはスレッドプールで並列実行。
- **構造化出力**：`messages.parse()` + Pydantic でアイデア/タスクを型安全に抽出。
- **成果物はストリーミング生成**で長文にも対応し、`deliverables/<日時_ID_題名>/result.md`
  に保存。

## 注意

- 音声認識は Web Speech API に対応したブラウザ（Chrome / Edge）が必要。
- HTTPS かローカルホストでないとマイクが使えない（ブラウザのセキュリティ仕様）。
- 簡易モードのキーワード抽出は素朴なので、実用は Claude 接続を推奨。
