/* Synapse Note フロントエンド
 * - Web Speech API でハンズフリー音声入力（日本語）
 * - 確定したセグメントを /api/ingest に送信
 * - /api/state を定期ポーリングして UI を更新
 */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const micBtn = $("micBtn");
  const liveText = $("liveText");
  const hint = $("hint");
  const engineStatus = $("engineStatus");

  // ---- 星空アニメーション ------------------------------------------------
  const canvas = $("stars");
  const ctx = canvas.getContext("2d");
  let stars = [];
  function resizeStars() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    const n = Math.floor((canvas.width * canvas.height) / 9000);
    stars = Array.from({ length: n }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      r: Math.random() * 1.4 + 0.2,
      a: Math.random(),
      s: Math.random() * 0.02 + 0.004,
    }));
  }
  function drawStars() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (const st of stars) {
      st.a += st.s;
      const tw = 0.5 + 0.5 * Math.sin(st.a);
      ctx.beginPath();
      ctx.arc(st.x, st.y, st.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(150,180,255,${0.15 + tw * 0.55})`;
      ctx.fill();
    }
    requestAnimationFrame(drawStars);
  }
  window.addEventListener("resize", resizeStars);
  resizeStars();
  drawStars();

  // ---- 音声認識 ----------------------------------------------------------
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let listening = false;

  function setupRecognition() {
    if (!SR) return null;
    const r = new SR();
    r.lang = "ja-JP";
    r.continuous = true;
    r.interimResults = true;

    r.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) {
          const text = res[0].transcript.trim();
          if (text) sendTranscript(text);
        } else {
          interim += res[0].transcript;
        }
      }
      liveText.textContent = interim;
    };

    r.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return;
      engineStatus.textContent = `音声エラー: ${e.error}`;
    };

    // continuous でも一定時間で切れることがあるので自動再開
    r.onend = () => {
      if (listening) {
        try { r.start(); } catch (_) { /* 連続start例外は無視 */ }
      }
    };
    return r;
  }

  function startListening() {
    if (!SR) {
      hint.innerHTML =
        "このブラウザは音声認識に未対応です。<br/>Chrome / Edge をお試しください。";
      return;
    }
    recognition = recognition || setupRecognition();
    listening = true;
    document.body.classList.add("listening");
    hint.innerHTML = "聞いています… 思いついたこと・やることを話してください。";
    try { recognition.start(); } catch (_) { /* already started */ }
  }

  function stopListening() {
    listening = false;
    document.body.classList.remove("listening");
    hint.innerHTML = "マイクをタップして話しかけてください。<br/>タイピング不要 — 会話するだけ。";
    liveText.textContent = "";
    if (recognition) recognition.stop();
  }

  micBtn.addEventListener("click", () => (listening ? stopListening() : startListening()));

  // ---- API ---------------------------------------------------------------
  async function sendTranscript(text) {
    try {
      await fetch("/api/ingest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, source: "voice" }),
      });
      engineStatus.textContent = "解析中…";
      refresh();
    } catch (err) {
      engineStatus.textContent = "送信失敗";
    }
  }

  async function execTask(id) {
    await fetch(`/api/tasks/${id}/execute`, { method: "POST" });
    refresh();
  }

  async function viewDeliverable(path, title) {
    const res = await fetch("/api/deliverable?path=" + encodeURIComponent(path));
    const body = await res.text();
    $("modalTitle").textContent = title || "成果物";
    $("modalBody").textContent = body;
    $("modal").hidden = false;
  }
  $("modalClose").addEventListener("click", () => ($("modal").hidden = true));
  $("modal").addEventListener("click", (e) => {
    if (e.target.id === "modal") $("modal").hidden = true;
  });

  // ---- 描画 --------------------------------------------------------------
  const esc = (s) =>
    String(s).replace(/[&<>"]/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function renderIdeas(ideas) {
    $("ideaCount").textContent = ideas.length;
    const ul = $("ideaList");
    if (!ideas.length) {
      ul.innerHTML = `<li style="color:var(--muted)">まだありません。会話すると貯まります。</li>`;
      return;
    }
    ul.innerHTML = ideas
      .map((i) => {
        const tags = (i.tags || [])
          .map((t) => `<span class="tag">${esc(t)}</span>`)
          .join("");
        const detail = i.detail
          ? `<div class="task-detail">${esc(i.detail)}</div>`
          : "";
        return `<li><div>${esc(i.title)}</div>${detail}${
          tags ? `<div class="tags">${tags}</div>` : ""
        }</li>`;
      })
      .join("");
  }

  function renderTasks(tasks) {
    $("taskCount").textContent = tasks.length;
    const ul = $("taskList");
    if (!tasks.length) {
      ul.innerHTML = `<li style="color:var(--muted)">まだありません。「〜する」と話すと登録されます。</li>`;
      return;
    }
    ul.innerHTML = tasks
      .map((t) => {
        const detail = t.detail
          ? `<div class="task-detail">${esc(t.detail)}</div>`
          : "";
        let action = "";
        if (t.status === "done" && t.deliverable) {
          action = `<button data-deliv="${esc(t.deliverable)}" data-title="${esc(
            t.title
          )}">📄 成果物</button>`;
        } else if (t.status === "todo" || t.status === "failed") {
          action = `<button data-exec="${t.id}">▶ 実行</button>`;
        }
        return `<li><div class="task-row">
            <div class="task-main">
              <div class="task-title">${esc(t.title)}</div>${detail}
            </div>
            <span class="badge ${t.status}">${statusLabel(t.status)}</span>
            <div class="task-actions">${action}</div>
          </div></li>`;
      })
      .join("");

    ul.querySelectorAll("[data-exec]").forEach((b) =>
      b.addEventListener("click", () => execTask(b.dataset.exec)));
    ul.querySelectorAll("[data-deliv]").forEach((b) =>
      b.addEventListener("click", () => viewDeliverable(b.dataset.deliv, b.dataset.title)));
  }

  function statusLabel(s) {
    return { todo: "未着手", running: "実行中", done: "完了", failed: "失敗" }[s] || s;
  }

  function renderLog(items) {
    const el = $("log");
    if (!items.length) {
      el.innerHTML = `<div class="empty">会話するとここに記録されます。</div>`;
      return;
    }
    el.innerHTML = items.map((t) => `<div class="line">${esc(t.text)}</div>`).join("");
    el.scrollTop = el.scrollHeight;
  }

  // ---- ポーリング --------------------------------------------------------
  let busy = false;
  async function refresh() {
    if (busy) return;
    busy = true;
    try {
      const res = await fetch("/api/state");
      const s = await res.json();
      renderIdeas(s.ideas);
      renderTasks(s.tasks);
      renderLog(s.transcripts);
      const running = s.tasks.some((t) => t.status === "running");
      engineStatus.textContent = running
        ? "タスク実行中…"
        : s.has_key
        ? `稼働中 · ${s.model}`
        : "稼働中 · 簡易モード（APIキー未設定）";
    } catch (_) {
      engineStatus.textContent = "オフライン";
    } finally {
      busy = false;
    }
  }

  refresh();
  setInterval(refresh, 2500);
})();
