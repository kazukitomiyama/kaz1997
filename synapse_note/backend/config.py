"""Synapse Note の設定。環境変数を一元管理する。"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# プロジェクトルート（synapse_note/）
BASE_DIR = Path(__file__).resolve().parent.parent

# 成果物の格納先フォルダ（todo 実行結果がここに溜まる）
DELIVERABLES_DIR = BASE_DIR / "deliverables"
DELIVERABLES_DIR.mkdir(exist_ok=True)

# SQLite DB のパス
DB_PATH = BASE_DIR / "synapse.db"

# フロントエンドの静的ファイル
FRONTEND_DIR = BASE_DIR / "frontend"

# Claude モデル。スキル既定どおり opus-4-8。環境変数で上書き可能。
CLAUDE_MODEL = os.getenv("SYNAPSE_MODEL", "claude-opus-4-8")

# API キーがあるか（無ければヒューリスティックなフォールバックで動く）
HAS_ANTHROPIC_KEY = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
