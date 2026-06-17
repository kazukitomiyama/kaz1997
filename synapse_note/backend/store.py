"""SQLite による永続化レイヤ。

会話ログ（transcript）・アイデア（idea）・タスク（task）を蓄積する。
「会話してるだけでアイデアが貯まる」を支えるストレージ。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from typing import Any

from . import config

_lock = threading.Lock()


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    with _lock, _conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS transcripts (
                id         TEXT PRIMARY KEY,
                text       TEXT NOT NULL,
                source     TEXT NOT NULL DEFAULT 'voice',
                processed  INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ideas (
                id         TEXT PRIMARY KEY,
                title      TEXT NOT NULL,
                detail     TEXT NOT NULL DEFAULT '',
                tags       TEXT NOT NULL DEFAULT '[]',
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id           TEXT PRIMARY KEY,
                title        TEXT NOT NULL,
                detail       TEXT NOT NULL DEFAULT '',
                status       TEXT NOT NULL DEFAULT 'todo',  -- todo | running | done | failed
                deliverable  TEXT,                          -- 成果物ファイルへの相対パス
                result_note  TEXT NOT NULL DEFAULT '',
                created_at   REAL NOT NULL,
                updated_at   REAL NOT NULL
            );
            """
        )


def _now() -> float:
    return time.time()


def _id() -> str:
    return uuid.uuid4().hex[:12]


# --- transcripts ---------------------------------------------------------

def add_transcript(text: str, source: str = "voice") -> dict[str, Any]:
    row = {"id": _id(), "text": text.strip(), "source": source,
           "processed": 0, "created_at": _now()}
    with _lock, _conn() as conn:
        conn.execute(
            "INSERT INTO transcripts (id, text, source, processed, created_at) "
            "VALUES (:id, :text, :source, :processed, :created_at)", row)
    return row


def unprocessed_transcripts() -> list[dict[str, Any]]:
    with _lock, _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM transcripts WHERE processed = 0 ORDER BY created_at").fetchall()
    return [dict(r) for r in rows]


def mark_transcripts_processed(ids: list[str]) -> None:
    if not ids:
        return
    with _lock, _conn() as conn:
        conn.executemany(
            "UPDATE transcripts SET processed = 1 WHERE id = ?", [(i,) for i in ids])


def recent_transcripts(limit: int = 50) -> list[dict[str, Any]]:
    with _lock, _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM transcripts ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in reversed(rows)]


# --- ideas ---------------------------------------------------------------

def add_idea(title: str, detail: str = "", tags: list[str] | None = None) -> dict[str, Any]:
    row = {"id": _id(), "title": title.strip(), "detail": detail.strip(),
           "tags": json.dumps(tags or [], ensure_ascii=False), "created_at": _now()}
    with _lock, _conn() as conn:
        conn.execute(
            "INSERT INTO ideas (id, title, detail, tags, created_at) "
            "VALUES (:id, :title, :detail, :tags, :created_at)", row)
    return _hydrate_idea(row)


def list_ideas() -> list[dict[str, Any]]:
    with _lock, _conn() as conn:
        rows = conn.execute("SELECT * FROM ideas ORDER BY created_at DESC").fetchall()
    return [_hydrate_idea(dict(r)) for r in rows]


def _hydrate_idea(row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    if isinstance(row.get("tags"), str):
        try:
            row["tags"] = json.loads(row["tags"])
        except json.JSONDecodeError:
            row["tags"] = []
    return row


# --- tasks ---------------------------------------------------------------

def add_task(title: str, detail: str = "") -> dict[str, Any]:
    now = _now()
    row = {"id": _id(), "title": title.strip(), "detail": detail.strip(),
           "status": "todo", "deliverable": None, "result_note": "",
           "created_at": now, "updated_at": now}
    with _lock, _conn() as conn:
        conn.execute(
            "INSERT INTO tasks (id, title, detail, status, deliverable, result_note, "
            "created_at, updated_at) VALUES (:id, :title, :detail, :status, :deliverable, "
            ":result_note, :created_at, :updated_at)", row)
    return row


def update_task(task_id: str, **fields: Any) -> dict[str, Any] | None:
    fields["updated_at"] = _now()
    cols = ", ".join(f"{k} = :{k}" for k in fields)
    params = {**fields, "id": task_id}
    with _lock, _conn() as conn:
        conn.execute(f"UPDATE tasks SET {cols} WHERE id = :id", params)
    return get_task(task_id)


def get_task(task_id: str) -> dict[str, Any] | None:
    with _lock, _conn() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row) if row else None


def list_tasks() -> list[dict[str, Any]]:
    with _lock, _conn() as conn:
        rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def task_title_exists(title: str) -> bool:
    """重複登録を避けるための簡易チェック。"""
    with _lock, _conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM tasks WHERE lower(title) = lower(?) LIMIT 1", (title.strip(),)
        ).fetchone()
    return row is not None


def idea_title_exists(title: str) -> bool:
    with _lock, _conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM ideas WHERE lower(title) = lower(?) LIMIT 1", (title.strip(),)
        ).fetchone()
    return row is not None
