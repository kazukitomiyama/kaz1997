"""Synapse Note の Web サーバ（FastAPI）。

フロー:
  ブラウザ音声 → /api/ingest → 会話ログ保存
              → バックグラウンドで Claude が ideas/tasks 抽出
              → auto_executable なタスクは自動実行 → 成果物をフォルダ格納
  ブラウザは /api/state をポーリングして UI を更新する。
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agent, config, store

app = FastAPI(title="Synapse Note", version="1.0.0")

# 抽出・実行用のワーカー。抽出は逐次（重複防止）、実行は並列。
_extract_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="synapse")


@app.on_event("startup")
def _startup() -> None:
    store.init_db()


# --- API モデル ----------------------------------------------------------

class IngestBody(BaseModel):
    text: str
    source: str = "voice"


class ManualTask(BaseModel):
    title: str
    detail: str = ""


# --- 取り込み・処理 ------------------------------------------------------

@app.post("/api/ingest")
def ingest(body: IngestBody) -> dict[str, Any]:
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "text が空です")
    row = store.add_transcript(text, body.source)
    _pool.submit(_process_pending)
    return {"ok": True, "transcript": row}


def _process_pending() -> None:
    """未処理の会話ログをまとめて抽出 → 保存 → 自動実行する。"""
    with _extract_lock:
        pending = store.unprocessed_transcripts()
        if not pending:
            return
        combined = "\n".join(p["text"] for p in pending)
        try:
            result = agent.extract_from_transcript(combined)
        except Exception as exc:  # noqa: BLE001
            print(f"[app] 抽出失敗: {exc}")
            return

        for idea in result.ideas:
            if not store.idea_title_exists(idea.title):
                store.add_idea(idea.title, idea.detail, idea.tags)

        new_auto_tasks: list[dict[str, Any]] = []
        for t in result.tasks:
            if store.task_title_exists(t.title):
                continue
            task = store.add_task(t.title, t.detail)
            if t.auto_executable:
                new_auto_tasks.append(task)

        store.mark_transcripts_processed([p["id"] for p in pending])

    # ロックの外で自動実行を投げる（抽出をブロックしない）
    context = combined[-2000:]
    for task in new_auto_tasks:
        _pool.submit(_run_task, task["id"], context)


def _run_task(task_id: str, context: str = "") -> None:
    task = store.get_task(task_id)
    if not task or task["status"] in ("running", "done"):
        return
    store.update_task(task_id, status="running")
    try:
        meta = agent.execute_task(task, context)
        store.update_task(task_id, status="done", **meta)
    except Exception as exc:  # noqa: BLE001
        store.update_task(task_id, status="failed", result_note=str(exc))


# --- 状態取得・操作 ------------------------------------------------------

@app.get("/api/state")
def state() -> dict[str, Any]:
    return {
        "ideas": store.list_ideas(),
        "tasks": store.list_tasks(),
        "transcripts": store.recent_transcripts(40),
        "has_key": config.HAS_ANTHROPIC_KEY,
        "model": config.CLAUDE_MODEL,
    }


@app.post("/api/tasks/{task_id}/execute")
def execute_task(task_id: str) -> dict[str, Any]:
    task = store.get_task(task_id)
    if not task:
        raise HTTPException(404, "タスクが見つかりません")
    _pool.submit(_run_task, task_id, "")
    return {"ok": True, "task_id": task_id}


@app.post("/api/tasks")
def create_task(body: ManualTask) -> dict[str, Any]:
    if not body.title.strip():
        raise HTTPException(400, "title が空です")
    return {"ok": True, "task": store.add_task(body.title, body.detail)}


@app.get("/api/deliverable")
def deliverable(path: str) -> PlainTextResponse:
    # パストラバーサル対策: BASE_DIR 配下のみ許可
    target = (config.BASE_DIR / path).resolve()
    if not str(target).startswith(str(config.DELIVERABLES_DIR.resolve())):
        raise HTTPException(403, "アクセス不可")
    if not target.is_file():
        raise HTTPException(404, "成果物が見つかりません")
    return PlainTextResponse(target.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz() -> JSONResponse:
    return JSONResponse({"ok": True})


# --- 静的ファイル（フロントエンド）--------------------------------------
# 最後にマウントして API ルートを優先させる
app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="frontend")
