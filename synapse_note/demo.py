"""Synapse Note デモ: 会話を流し込んで抽出→自動実行までを再現する。

実行: python -m synapse_note.demo   （またはプロジェクト内で python demo.py）

マイク/ブラウザ無しで、バックエンドのパイプライン全体を確認できる。
ANTHROPIC_API_KEY があれば Claude が、無ければ簡易モードが動く。
"""
from __future__ import annotations

import time

from backend import app, config, store

# 会議で口述された想定の発話（これをマイク代わりに流し込む）
CONVERSATION = [
    "来週の新規プロダクトのキックオフに向けて、企画概要の資料を作る。",
    "ターゲットは20代の社会人で、価格は月額1500円くらいがいいかもしれない。",
    "ロゴは星と神経細胞をモチーフにするアイデアを思いついた。",
    "競合の料金プランを調べる必要がある。",
    "あとチームに共有するキックオフの案内メールの下書きをまとめておく。",
]


def banner(text: str) -> None:
    print("\n" + "═" * 64)
    print(f"  {text}")
    print("═" * 64)


def main() -> None:
    store.init_db()
    banner("SYNAPSE NOTE — デモ起動")
    mode = f"Claude ({config.CLAUDE_MODEL})" if config.HAS_ANTHROPIC_KEY else "簡易モード（APIキー未設定）"
    print(f"  エンジン: {mode}")

    banner("🎙  会話を流し込み中（マイク入力の代わり）")
    for line in CONVERSATION:
        print(f"  » {line}")
        store.add_transcript(line)
        time.sleep(0.05)

    banner("🧠  解析中 …")
    app._process_pending()

    # 自動実行タスクの完了を待つ
    for _ in range(40):
        tasks = store.list_tasks()
        if tasks and all(t["status"] in ("done", "failed", "todo") for t in tasks):
            if not any(t["status"] == "running" for t in tasks):
                break
        time.sleep(0.3)

    ideas = store.list_ideas()
    tasks = store.list_tasks()

    banner(f"💡  抽出されたアイデア（{len(ideas)}件）")
    for i in ideas:
        tags = f"  [{', '.join(i['tags'])}]" if i["tags"] else ""
        print(f"  • {i['title']}{tags}")

    banner(f"✅  抽出されたタスク（{len(tasks)}件）")
    label = {"todo": "未着手", "running": "実行中", "done": "完了", "failed": "失敗"}
    for t in tasks:
        mark = {"done": "✓", "running": "…", "todo": "○", "failed": "✗"}[t["status"]]
        print(f"  {mark} [{label[t['status']]}] {t['title']}")
        if t["deliverable"]:
            print(f"      📄 {t['deliverable']}")

    # 最初に完成した成果物を表示
    done = [t for t in tasks if t["status"] == "done" and t["deliverable"]]
    if done:
        banner("📄  生成された成果物（抜粋）")
        path = config.BASE_DIR / done[0]["deliverable"]
        body = path.read_text(encoding="utf-8")
        print("\n".join("  " + ln for ln in body.splitlines()[:18]))
        print(f"\n  …（全文は {done[0]['deliverable']}）")

    banner("デモ完了 — ブラウザ版は ./run.sh で起動できます")


if __name__ == "__main__":
    main()
