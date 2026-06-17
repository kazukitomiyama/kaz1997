"""Synapse Note のエージェント本体。

役割は2つ:
  1. extract_from_transcript … 会話ログからアイデアとタスクを抽出する
  2. execute_task             … タスクを実行し、成果物をフォルダに格納する

頭脳は Claude（claude-opus-4-8）。ANTHROPIC_API_KEY が無い環境でも最低限
動くよう、ヒューリスティックなフォールバックを用意している。
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from . import config

try:  # SDK が無い / キーが無い環境でも import 自体は通す
    import anthropic
except ImportError:  # pragma: no cover
    anthropic = None  # type: ignore


_client = None


def _get_client():
    global _client
    if _client is None:
        if anthropic is None:
            raise RuntimeError("anthropic SDK 未インストール")
        _client = anthropic.Anthropic()
    return _client


# --- 構造化抽出のスキーマ -------------------------------------------------

class ExtractedIdea(BaseModel):
    title: str = Field(description="アイデアの一行要約")
    detail: str = Field(default="", description="補足。無ければ空文字")
    tags: list[str] = Field(default_factory=list, description="分類タグ")


class ExtractedTask(BaseModel):
    title: str = Field(description="実行すべきタスクを動詞で始まる一行で")
    detail: str = Field(default="", description="タスクの背景・要件。無ければ空文字")
    auto_executable: bool = Field(
        default=False,
        description="AIが文章/計画/下書き等の成果物を今すぐ自律生成できるなら true。"
        "外部操作や人間の確認が必須なら false。",
    )


class ExtractionResult(BaseModel):
    ideas: list[ExtractedIdea] = Field(default_factory=list)
    tasks: list[ExtractedTask] = Field(default_factory=list)


_EXTRACT_SYSTEM = """\
あなたは「Synapse Note」というJARVIS型の秘書エージェントの抽出エンジンです。
ユーザーが会話・口述した文字起こしを受け取り、そこから次の2種類を取り出します。

- ideas: 後で見返したい着想・メモ・気づき・決定事項
- tasks: 実際にこなすべきToDo。動詞で始める。

ルール:
- 文字起こしに明示されていない内容を創作しない。雑談・相槌は無視する。
- tasks は「〜する」「〜を作る」など行動として書く。
- AIが今すぐ成果物（文章・計画・下書き・要約・コード等）を生成できるタスクは
  auto_executable=true。メール送信・予約・購入など外部操作や人の判断が要るものは false。
- 何も抽出できなければ空配列を返す。日本語で出力する。
"""


def extract_from_transcript(transcript: str) -> ExtractionResult:
    """会話ログからアイデアとタスクを抽出する。"""
    transcript = transcript.strip()
    if not transcript:
        return ExtractionResult()

    if not config.HAS_ANTHROPIC_KEY or anthropic is None:
        return _heuristic_extract(transcript)

    try:
        client = _get_client()
        resp = client.messages.parse(
            model=config.CLAUDE_MODEL,
            max_tokens=4000,
            system=_EXTRACT_SYSTEM,
            messages=[{
                "role": "user",
                "content": f"次の文字起こしから ideas と tasks を抽出してください。\n\n---\n{transcript}\n---",
            }],
            output_format=ExtractionResult,
        )
        return resp.parsed_output or ExtractionResult()
    except Exception as exc:  # noqa: BLE001 - フォールバックして落とさない
        print(f"[agent] 抽出でClaude呼び出し失敗、フォールバックします: {exc}")
        return _heuristic_extract(transcript)


# --- タスク実行 -----------------------------------------------------------

_EXECUTE_SYSTEM = """\
あなたは「Synapse Note」の実行エンジンです。与えられたタスクをこなし、
そのまま使える完成物（成果物）を Markdown で生成します。

- 前置きや「承知しました」等の挨拶は書かない。成果物そのものだけを出力する。
- タスクの性質に応じて最適な形式にする（計画書・下書き・要約・手順・コード等）。
- 実在しない事実を断定しない。前提が要る場合は文中で明示する。
- 日本語で、すぐ実用できる品質に仕上げる。
"""


def execute_task(task: dict[str, Any], context: str = "") -> dict[str, Any]:
    """タスクを実行し、成果物をファイルに保存して結果メタ情報を返す。"""
    title = task["title"]
    detail = task.get("detail", "")

    if not config.HAS_ANTHROPIC_KEY or anthropic is None:
        body = _placeholder_deliverable(title, detail)
    else:
        try:
            body = _generate_deliverable(title, detail, context)
        except Exception as exc:  # noqa: BLE001
            print(f"[agent] タスク実行でClaude呼び出し失敗: {exc}")
            body = _placeholder_deliverable(title, detail, error=str(exc))

    path = _save_deliverable(task["id"], title, body)
    rel = str(path.relative_to(config.BASE_DIR))
    return {"deliverable": rel, "result_note": f"成果物を {rel} に格納しました。"}


def _generate_deliverable(title: str, detail: str, context: str) -> str:
    client = _get_client()
    ctx = f"\n\n参考（直近の会話）:\n{context}" if context.strip() else ""
    prompt = f"タスク: {title}\n要件・背景: {detail or '（特になし）'}{ctx}"
    # 長文成果物になり得るのでストリーミング（タイムアウト保護）
    with client.messages.stream(
        model=config.CLAUDE_MODEL,
        max_tokens=8000,
        system=_EXECUTE_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        message = stream.get_final_message()
    return "".join(b.text for b in message.content if b.type == "text").strip()


def _save_deliverable(task_id: str, title: str, body: str) -> Path:
    safe = _slug(title)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = config.DELIVERABLES_DIR / f"{stamp}_{task_id}_{safe}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "result.md"
    header = f"# {title}\n\n> Synapse Note 生成 / {datetime.now():%Y-%m-%d %H:%M}\n\n"
    path.write_text(header + body + "\n", encoding="utf-8")
    return path


# --- ヒューリスティック・フォールバック ----------------------------------

_TASK_HINTS = ("する", "やる", "作", "送", "書", "予約", "連絡", "確認", "まとめ",
               "調べ", "準備", "todo", "タスク", "対応")
_IDEA_HINTS = ("思いつ", "アイデア", "案", "いいかも", "気づい", "メモ", "気付")


def _heuristic_extract(transcript: str) -> ExtractionResult:
    """APIキーが無いときの簡易抽出。文を区切ってキーワードで振り分ける。"""
    result = ExtractionResult()
    sentences = re.split(r"[。\n!！?？]", transcript)
    for raw in sentences:
        s = raw.strip()
        if len(s) < 4:
            continue
        low = s.lower()
        if any(h in low for h in _TASK_HINTS):
            result.tasks.append(ExtractedTask(title=s, auto_executable=True))
        elif any(h in low for h in _IDEA_HINTS):
            result.ideas.append(ExtractedIdea(title=s))
    return result


def _placeholder_deliverable(title: str, detail: str, error: str | None = None) -> str:
    note = ""
    if error:
        note = f"\n> 注: Claude 呼び出しに失敗したため簡易出力です（{error}）。\n"
    return (
        f"## 概要\n\nタスク「{title}」の成果物です。{note}\n\n"
        f"## 要件\n\n{detail or '（口述から特定の要件は検出されませんでした）'}\n\n"
        "## メモ\n\nANTHROPIC_API_KEY を設定すると、Claude が完成度の高い成果物を"
        "自動生成します。"
    )


def _slug(text: str, limit: int = 24) -> str:
    text = re.sub(r"\s+", "-", text.strip())
    text = re.sub(r"[^0-9A-Za-z぀-ヿ一-鿿\-]", "", text)
    return (text[:limit] or "task").strip("-")
