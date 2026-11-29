// 로컬 강의노트 프론트엔드 (빌드 없이 바로 동작)
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (sec) => {
  sec = Math.floor(sec || 0);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : String(m).padStart(2, "0")) + ":" + String(s).padStart(2, "0");
};
const api = async (path, opt = {}) => {
  const r = await fetch(path, {
    ...opt,
    headers: opt.body && !(opt.body instanceof FormData) ? { "Content-Type": "application/json" } : {},
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};
// 디자인 팩 규칙: 이모지 대신 라인 아이콘 — LLM이 쓴 이모지는 화면에서 지워요
const noEmoji = (s) => String(s || "").replace(/\p{Extended_Pictographic}️?\s?/gu, "");
const md = (s) => (window.marked ? marked.parse(noEmoji(s)) : esc(noEmoji(s)));

const state = { lectures: [], current: null, data: null, tab: "summary", checked: new Set(), chat: [], rangeChat: [] };

// ---------- 목록 ----------
async function loadList() {
  state.lectures = await api("/api/lectures");
  const groups = {};
  for (const l of state.lectures) (groups[l.course || "미분류"] ||= []).push(l);
  $("#list").innerHTML = Object.entries(groups)
    .map(([c, ls]) => `<div class="course"><label title="이 과목 전체 선택"><input type="checkbox" data-course="${esc(c)}" ${ls.every((l) => state.checked.has(l.id)) ? "checked" : ""}> ${esc(c)}</label></div>` + ls.map(itemHtml).join(""))
    .join("") || `<div class="muted small" style="padding:12px">아직 강의가 없어요.</div>`;
  $("#empty").hidden = !!state.current || !$("#view").hidden;
  const busy = state.lectures.some((l) => !["완료", "실패"].includes(l.status));
  clearTimeout(loadList.t);
  loadList.t = setTimeout(async () => {
    await loadList();
    if (state.current) {
      const m = state.lectures.find((l) => l.id === state.current);
      if (m && (m.status !== state.data?.meta.status || m.progress !== state.data?.meta.progress)) openLecture(state.current, true);
    }
  }, busy ? 2500 : 15000);
}
function itemHtml(l) {
  const done = l.status === "완료";
  return `<div class="item ${l.id === state.current ? "active" : ""}" data-id="${l.id}">
    <input type="checkbox" ${state.checked.has(l.id) ? "checked" : ""} data-check="${l.id}" title="범위 선택">
    <div style="flex:1;min-width:0">
      <div class="t">${l.lecture_no ? l.lecture_no + "강 · " : ""}${esc(l.title)}</div>
      <div class="s">${done ? (l.duration ? fmt(l.duration) : "") : (l.status === "실패" ? `${ic("alert")} 실패` : `<span class="spin"></span> ${esc(l.status)}`)}</div>
      ${!done && l.status !== "실패" ? `<div class="bar"><i style="width:${l.progress || 0}%"></i></div>` : ""}
    </div></div>`;
}
$("#list").addEventListener("click", (e) => {
  const cc = e.target.closest("[data-course]");
  if (cc) {
    state.lectures.filter((l) => (l.course || "미분류") === cc.dataset.course)
      .forEach((l) => (cc.checked ? state.checked.add(l.id) : state.checked.delete(l.id)));
    document.querySelectorAll("[data-check]").forEach((b) => (b.checked = state.checked.has(b.dataset.check)));
    return;
  }
  const cb = e.target.closest("[data-check]");
  if (cb) { cb.checked ? state.checked.add(cb.dataset.check) : state.checked.delete(cb.dataset.check); return; }
  const it = e.target.closest(".item");
  if (it) openLecture(it.dataset.id);
});

// ---------- 강의 화면 ----------
async function openLecture(id, keepTab) {
  const switching = state.current !== id;
  state.current = id;
  if (switching) state.chat = [];
  if (!keepTab && switching) state.tab = "summary";
  const keepTime = !switching ? $("#media")?.currentTime : 0;
  state.data = await api(`/api/lectures/${id}`);
  document.querySelectorAll(".item").forEach((el) => el.classList.toggle("active", el.dataset.id === id));
  $("#empty").hidden = true;
  $("#view").hidden = false;
  renderLecture(keepTime);
}

function renderLecture(keepTime) {
  const { meta } = state.data;
  const busy = !["완료", "실패"].includes(meta.status);
  const isVideo = /\.(mp4|mov|mkv|webm)$/i.test(meta.source || "") || meta.media_url;
  const src = `/api/lectures/${meta.id}/media`;
  const tabs = [
    ["summary", "요약"], ["transcript", "받아쓰기"], ["concepts", "개념"], ["quiz", "퀴즈"],
    ["flashcards", "플래시카드"], ["mindmap", "마인드맵"], ["ask", "질문하기"], ["materials", "강의자료"],
  ];
  $("#view").innerHTML = `
    <div class="head">
      <div><h1>${esc(meta.title)}</h1>
        <div class="muted small">${esc(meta.course || "미분류")}${meta.lecture_no ? ` · ${meta.lecture_no}강` : ""}
        ${meta.duration ? " · " + fmt(meta.duration) : ""}${meta.language ? " · 언어: " + meta.language : ""}</div></div>
      <div style="display:flex;gap:6px"><button id="b-edit">편집</button><button id="b-del">삭제</button></div>
    </div>
    ${busy ? `<div class="status"><span class="spin"></span> ${esc(meta.status)} ${meta.progress ? `(${meta.progress}%)` : ""}</div>` : ""}
    ${meta.status === "실패" ? `<div class="status err">실패: ${esc(meta.error)} <button id="b-retry">다시 만들기</button></div>` : ""}
    <div class="player">${isVideo ? `<video id="media" src="${src}" controls preload="metadata"></video>` : `<audio id="media" src="${src}" controls preload="metadata"></audio>`}</div>
    <div class="tabs">${tabs.map(([k, v]) => `<button data-tab="${k}" class="${state.tab === k ? "on" : ""}">${v}</button>`).join("")}</div>
    <div id="pane"></div>`;
  const media = $("#media");
  if (keepTime) media.currentTime = keepTime;
  media.addEventListener("timeupdate", highlightNow);
  $(".tabs").onclick = (e) => { const b = e.target.closest("[data-tab]"); if (b) { state.tab = b.dataset.tab; renderLecture($("#media").currentTime); } };
  $("#b-del").onclick = async () => {
    if (!confirm("이 강의를 삭제할까요? 받아쓰기와 학습자료가 모두 지워져요.")) return;
    await api(`/api/lectures/${meta.id}`, { method: "DELETE" });
    state.current = null; $("#view").hidden = true; loadList();
  };
  $("#b-edit").onclick = editMeta;
  $("#b-retry") && ($("#b-retry").onclick = () => regen("all"));
  renderPane();
}

function seek(t) { const m = $("#media"); if (m) { m.currentTime = t; m.play(); } }
document.addEventListener("click", (e) => { const t = e.target.closest("[data-t]"); if (t && !t.closest("[data-lid]")) seek(+t.dataset.t); });

function highlightNow() {
  if (state.tab !== "transcript") return;
  const t = $("#media").currentTime;
  let last;
  document.querySelectorAll(".seg").forEach((el) => { el.classList.remove("now"); if (+el.dataset.start <= t) last = el; });
  if (last) last.classList.add("now");
}

async function regen(what) {
  await api(`/api/lectures/${state.current}/generate/${what}`, { method: "POST" });
  loadList(); setTimeout(() => openLecture(state.current, true), 500);
}
const regenBtn = (what, label) => `<button data-regen="${what}">${label}</button>`;
document.addEventListener("click", (e) => { const b = e.target.closest("[data-regen]"); if (b) { b.disabled = true; regen(b.dataset.regen); } });

function renderPane() {
  const d = state.data, p = $("#pane");
  const wait = (what) => `<div class="card muted">${["완료", "실패"].includes(d.meta.status) ? `아직 없어요. ${regenBtn(what, "만들기")}` : "만드는 중이에요…"}</div>`;
  switch (state.tab) {
    case "summary": {
      p.innerHTML = (d.summary ? `<div class="toolbar">${regenBtn("summary", `${ic("refresh")}요약 다시`)}<button id="sum-copy">${ic("copy")}복사</button>
          <a href="/api/lectures/${d.meta.id}/summary.md" download="${esc(d.meta.title)}-요약.md"><button>${ic("download")}다운로드</button></a></div><div class="card md">${md(d.summary.markdown)}</div>` : wait("summary"))
        + (d.sections?.length ? `<h3>섹션별 요약</h3>` + d.sections.map((s) => `<div class="card sec">
            <h3><span class="ts" data-t="${s.start}">${fmt(s.start)}</span> ${esc(s.title)}</h3>
            <div>${esc(s.summary)}</div><ul>${s.points.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`).join("") : "");
      $("#sum-copy") && ($("#sum-copy").onclick = async (e) => { await navigator.clipboard.writeText(d.summary.markdown); e.target.innerHTML = `${ic("check")}복사됨`; });
      break;
    }
    case "transcript": {
      if (!d.transcript) { p.innerHTML = wait("all"); break; }
      const foreign = d.meta.language && d.meta.language !== "ko";
      const view = d.transcript_ko ? (state.trView || "both") : "orig";
      const exportBar = `<div class="toolbar"><a href="/api/lectures/${d.meta.id}/transcript.txt" download="${esc(d.meta.title)}.txt"><button>${ic("download")}TXT</button></a>
        <a href="/api/lectures/${d.meta.id}/transcript.json" download="${esc(d.meta.title)}.json"><button>${ic("download")}JSON</button></a>
        <span class="muted small">타임스탬프가 붙은 자막 파일로 저장해요</span></div>`;
      const tools = exportBar + (foreign
        ? `<div class="toolbar">${d.transcript_ko
            ? ["orig:원문", "both:같이", "ko:번역"].map((x) => { const [k, v] = x.split(":"); return `<button data-trv="${k}" class="${view === k ? "on-ok" : ""}">${v}</button>`; }).join("") + regenBtn("translate", `${ic("refresh")}다시 번역`)
            : regenBtn("translate", `${ic("globe")}한국어로 번역`)}</div>` : "");
      const rows = d.transcript.map((s, i) => {
        const ko = d.transcript_ko?.[i]?.text;
        const main = view === "ko" && ko ? ko : s.text;
        const sub = view === "both" && ko ? ko : "";
        return `<div class="seg" data-start="${s.start}"><span class="ts" data-t="${s.start}">${fmt(s.start)}</span>
          <div ${view === "ko" ? `title="${esc(s.text)}"` : ""}>${esc(main)}${sub ? `<div class="o">${esc(sub)}</div>` : ""}</div></div>`;
      });
      p.innerHTML = tools + `<div class="card">${rows.join("")}</div>`;
      p.querySelectorAll("[data-trv]").forEach((b) => b.onclick = () => { state.trView = b.dataset.trv; renderPane(); });
      highlightNow();
      break;
    }
    case "concepts": renderConcepts(p, d); break;
    case "quiz": renderQuiz(p, d.quiz); break;
    case "flashcards": renderCards(p, d.flashcards); break;
    case "mindmap": renderMindmap(p, d.mindmap?.markdown, () => wait("mindmap")); break;
    case "ask": renderChat(p, [state.current], state.chat); break;
    case "materials": renderMaterials(p, d.materials); break;
  }
}

// ---------- 개념 (헷갈려요/외웠어요, 더 깊게, 물어보기) ----------
async function setMark(lid, kind, key, value) {
  const m = await api(`/api/lectures/${lid}/marks`, { method: "POST", body: JSON.stringify({ kind, key, value }) });
  if (state.data && state.current === lid) state.data.marks = m;
  return m;
}
function askAbout(text) {
  state.tab = "ask"; renderLecture($("#media")?.currentTime);
  $("#ask-in").value = text; $("#ask-in").focus();
}
function renderConcepts(p, d) {
  if (!d.concepts) { p.innerHTML = `<div class="card muted">${regenBtn("concepts", "개념 정리하기")}</div>`; return; }
  const mk = d.marks?.concepts || {}, deep = d.deeper || {};
  const filter = state.conceptFilter || "all";
  const list = [...d.concepts].sort((a, b) => b.importance - a.importance)
    .filter((c) => filter === "all" || mk[c.term] === filter || (filter === "none" && !mk[c.term]));
  const cnt = (v) => d.concepts.filter((c) => mk[c.term] === v).length;
  p.innerHTML = `<div class="toolbar">${regenBtn("concepts", `${ic("refresh")}다시 정리`)}
    <select id="cf" style="width:auto"><option value="all">전체 ${d.concepts.length}</option><option value="confused">헷갈려요 ${cnt("confused")}</option>
    <option value="known">외웠어요 ${cnt("known")}</option><option value="none">아직 표시 안 함</option></select></div>
    <div class="card">${list.map((c) => {
      const m = mk[c.term], dp = deep[c.term];
      return `<div class="concept" data-term="${esc(c.term)}"><b>${esc(c.term)}</b><div>${esc(c.definition)}
        ${dp ? `<div class="deep">${Object.entries(dp).filter(([k, v]) => k !== "time" && v).map(([k, v]) => `<div><span class="tag">${esc(k)}</span> ${esc(v)}</div>`).join("")}</div>` : ""}
        <div class="cbtn"><button data-cm="confused" class="${m === "confused" ? "on-warn" : ""}">헷갈려요</button><button data-cm="known" class="${m === "known" ? "on-ok" : ""}">외웠어요</button>
        <button data-deep>${dp ? ic("refresh") : ic("layers")}더 깊게 파고들기</button><button data-askc>AI에게 물어보기</button></div></div>
        <div style="text-align:right"><div class="imp" title="중요도 ${c.importance}/3">${[1, 2, 3].map((k) => `<i class="${k <= c.importance ? "on" : ""}"></i>`).join("")}</div>
        ${c.time ? `<span class="ts" data-t="${c.time}">${fmt(c.time)}</span>` : ""}</div></div>`;
    }).join("")}</div>`;
  $("#cf").value = filter;
  $("#cf").onchange = (e) => { state.conceptFilter = e.target.value; renderConcepts(p, d); };
  p.querySelectorAll(".concept").forEach((el) => {
    const term = el.dataset.term;
    el.querySelectorAll("[data-cm]").forEach((b) => b.onclick = async () => {
      await setMark(state.current, "concepts", term, mk[term] === b.dataset.cm ? null : b.dataset.cm); renderConcepts(p, state.data);
    });
    el.querySelector("[data-deep]").onclick = async (e) => {
      e.target.disabled = true; e.target.innerHTML = `<span class="spin"></span> 강의에서 찾는 중…`;
      try { (state.data.deeper ||= {})[term] = await api(`/api/lectures/${state.current}/deeper`, { method: "POST", body: JSON.stringify({ term }) }); }
      catch (err) { alert(err.message); }
      renderConcepts(p, state.data);
    };
    el.querySelector("[data-askc]").onclick = () => askAbout(`"${term}"를 쉽게 설명해줘. 강의에서 어떤 맥락으로 나왔어?`);
  });
}

// ---------- 퀴즈 ----------
const NUM = "①②③④⑤⑥";
const TYPE_LABEL = { mc: "객관식", ox: "O/X", blank: "빈칸", short: "단답형" };
const ansText = (q) => (q.type === "mc" ? NUM[q.answer] + " " + q.choices[q.answer] : q.type === "ox" ? q.choices[q.answer] : q.answer);
function quizHtml(qs, prefix) {
  return qs.map((q, i) => `<div class="card q" data-q="${prefix}${i}" data-key="${esc(q.question)}" data-qlid="${q.lecture_id || state.current || ""}">
    <div class="qt"><span class="tag">${TYPE_LABEL[q.type] || "문제"}</span> ${i + 1}. ${esc(q.question)}</div>
    ${q.type === "mc" || q.type === "ox"
      ? `<div class="${q.type === "ox" ? "ox" : ""}">` + q.choices.map((c, j) => `<button class="choice" data-pick="${j}" data-ans="${q.answer}">${q.type === "ox" ? "" : NUM[j] || j + 1} ${esc(c)}</button>`).join("") + "</div>"
      : `<form class="ask-row" data-free><input placeholder="${q.type === "blank" ? "빈칸에 들어갈 말" : "답을 적어보세요"}"><button>채점</button></form>`}
    <div class="exp" hidden>
      <div class="your"></div>
      <b>정답: ${esc(ansText(q))}</b><br>${esc(q.explanation)}
      ${q.time ? ` <span class="ts" data-t="${q.time}" ${q.lecture_id && q.lecture_id !== state.current ? `data-lid="${q.lecture_id}"` : ""}>${ic("play")}강의 근거 ${fmt(q.time)}</span>` : ""}
      <div class="conf">얼마나 확실했나요? <button data-conf="sure">확실해요</button><button data-conf="unsure">애매해요</button><button data-conf="guess">찍었어요</button>
      <button data-askq>AI에게 물어보기</button></div>
    </div>
  </div>`).join("");
}
function quizResult(card, correct) {
  card.dataset.done = 1; card.dataset.correct = correct ? 1 : 0;
  card.querySelector(".exp").hidden = false;
  saveQuizMark(card);
  updateScore();
}
function saveQuizMark(card) {
  const v = card.dataset.correct === "1" ? (card.dataset.conf === "guess" ? "guessed" : "right") : "wrong";
  card.dataset.mark = v;
  if (card.dataset.qlid) setMark(card.dataset.qlid, "quiz", card.dataset.key, v);
}
const norm = (s) => String(s).replace(/[\s.,·'"()]/g, "").toLowerCase();
document.addEventListener("click", (e) => {
  const pick = e.target.closest("[data-pick]");
  if (pick) {
    const card = pick.closest(".q"); if (card.dataset.done) return;
    const ans = +pick.dataset.ans;
    card.querySelectorAll("[data-pick]").forEach((b) => { if (+b.dataset.pick === ans) b.classList.add("right"); });
    if (+pick.dataset.pick !== ans) pick.classList.add("wrong");
    quizResult(card, +pick.dataset.pick === ans);
  }
  const conf = e.target.closest("[data-conf]");
  if (conf) {
    const card = conf.closest(".q"); card.dataset.conf = conf.dataset.conf;
    card.querySelectorAll("[data-conf]").forEach((b) => b.classList.toggle("on-ok", b === conf));
    saveQuizMark(card); updateScore();
  }
  const mine = e.target.closest("[data-mine]");
  if (mine) { const card = mine.closest(".q"); card.dataset.correct = 1; mine.remove(); card.querySelector(".your").innerHTML += " → 맞음으로 처리했어요"; saveQuizMark(card); updateScore(); }
  const aq = e.target.closest("[data-askq]");
  if (aq) { const q = aq.closest(".q").dataset.key; askAbout(`이 문제를 설명해줘: "${q}"`); }
});
document.addEventListener("submit", (e) => {
  const f = e.target.closest("[data-free]"); if (!f) return;
  e.preventDefault();
  const card = f.closest(".q"); if (card.dataset.done) return;
  const val = f.querySelector("input").value.trim();
  const ans = card.querySelector(".exp b").textContent.replace("정답: ", "");
  const ok = val && (norm(ans).includes(norm(val)) || norm(val).includes(norm(ans)));
  card.querySelector(".your").innerHTML = `내 답: ${esc(val || "(비움)")} ${ok ? `<span class="good">${ic("check")}맞았어요</span>` : `<span class="bad">${ic("x")}틀렸어요</span> <button data-mine>내 답도 맞아요</button>`}`;
  quizResult(card, ok);
});
function updateScore() {
  const done = [...document.querySelectorAll(".q[data-done]")];
  const right = done.filter((c) => c.dataset.mark === "right").length;
  const guessed = done.filter((c) => c.dataset.mark === "guessed").length;
  const el = $("#score"); if (el) el.textContent = `${done.length}문제 중 ${right}개 확실히 맞음${guessed ? ` · 찍어서 맞음 ${guessed}` : ""}`;
  const rt = $("#retake");
  if (rt) { const n = done.filter((c) => c.dataset.mark !== "right").length; rt.hidden = !n; rt.textContent = `틀리거나 찍은 ${n}문제 다시 풀기`; }
}
function renderQuiz(p, sets, only) {
  if (!sets?.length) { p.innerHTML = `<div class="card muted">${["완료", "실패"].includes(state.data.meta.status) ? quizMaker() : "만드는 중이에요…"}</div>`; bindQuizMaker(); return; }
  state.quizSet = Math.min(state.quizSet ?? sets.length - 1, sets.length - 1);
  const s = sets[state.quizSet];
  const qs = only ? s.questions.filter((q) => only.includes(q.question)) : s.questions;
  p.innerHTML = `<div class="toolbar">
      <select id="qset" style="width:auto">${sets.map((x, i) => `<option value="${i}" ${i === state.quizSet ? "selected" : ""}>${i === sets.length - 1 ? "" : "지난 퀴즈 · "}${esc(x.name)} (${x.questions.length}문제)</option>`).join("")}</select>
      ${quizMaker()}</div>
      <div class="toolbar"><span id="score" class="muted small"></span><button id="retake" hidden></button><button id="restart">처음부터 다시</button></div>` + quizHtml(qs, "");
  $("#qset").onchange = (e) => { state.quizSet = +e.target.value; renderQuiz(p, sets); };
  $("#restart").onclick = () => renderQuiz(p, sets);
  $("#retake").onclick = () => renderQuiz(p, sets, [...document.querySelectorAll(".q[data-done]")].filter((c) => c.dataset.mark !== "right").map((c) => c.dataset.key));
  bindQuizMaker();
}
const quizMaker = () => `<select id="qdiff" style="width:auto"><option>쉬움</option><option selected>보통</option><option>어려움</option></select><button id="qnew">${ic("plus")}새로 만들기</button>`;
function bindQuizMaker() {
  const b = $("#qnew"); if (!b) return;
  b.onclick = async () => {
    b.disabled = true;
    await api(`/api/lectures/${state.current}/quiz`, { method: "POST", body: JSON.stringify({ difficulty: $("#qdiff").value }) });
    state.quizSet = 1e9; loadList(); setTimeout(() => openLecture(state.current, true), 500);
  };
}

// ---------- 플래시카드 ----------
function renderCards(p, flash) {
  // 개념 = 카드(앞: 용어, 뒤: 뜻) + 별도 플래시카드
  const d = state.data, mk = d.marks?.concepts || {};
  const src = state.cardSrc || "concept";
  let cards = src === "concept"
    ? (d.concepts || []).map((c) => ({ front: c.term, back: c.definition, time: c.time, term: c.term }))
    : (flash || []);
  if (state.cardFilter === "confused") cards = cards.filter((c) => c.term && mk[c.term] === "confused");
  const head = `<div class="toolbar"><select id="fc-src" style="width:auto"><option value="concept">개념 카드</option><option value="flash">플래시카드</option></select>
    <select id="fc-f" style="width:auto"><option value="all">전체</option><option value="confused">헷갈려요만</option></select>
    <a href="/api/lectures/${state.current}/anki.txt" download="${esc(d.meta.title)}-anki.txt"><button>${ic("download")}Anki</button></a>
    <a href="/api/lectures/${state.current}/anki.txt" download="${esc(d.meta.title)}-quizlet.txt"><button>${ic("download")}Quizlet</button></a>
    <button id="fc-shuf">${ic("shuffle")}섞기</button>${regenBtn("flashcards", `${ic("refresh")}플래시카드 다시`)}</div>`;
  const bindHead = () => {
    $("#fc-src").value = src; $("#fc-f").value = state.cardFilter || "all";
    $("#fc-src").onchange = (e) => { state.cardSrc = e.target.value; renderCards(p, flash); };
    $("#fc-f").onchange = (e) => { state.cardFilter = e.target.value; renderCards(p, flash); };
  };
  if (!cards.length) { p.innerHTML = head + `<div class="card muted">카드가 없어요.</div>`; bindHead(); return; }
  let i = 0, back = false, order = cards.map((_, k) => k);
  const known = new Set();
  const draw = () => {
    const c = cards[order[i]];
    p.innerHTML = head + `
      <div class="fc-wrap"><div class="fc ${back ? "back" : ""}" id="fc">${esc(back ? c.back : c.front)}</div>
      <div class="fc-ctrl"><button id="fc-prev" aria-label="이전">${ic("left")}</button><span class="muted">${i + 1} / ${cards.length} · 외움 ${known.size}</span>
      <button id="fc-next" aria-label="다음">${ic("right")}</button><button id="fc-know">${known.has(order[i]) ? `${ic("check")}외움` : "외웠어요"}</button>
      ${c.time ? `<span class="ts" data-t="${c.time}">${ic("play")}${fmt(c.time)}</span>` : ""}</div>
      <div class="muted small">카드를 누르면 뒤집혀요 · 키보드 ← → 스페이스</div></div>`;
    bindHead();
    $("#fc").onclick = () => { back = !back; draw(); };
    $("#fc-prev").onclick = () => { i = (i - 1 + cards.length) % cards.length; back = false; draw(); };
    $("#fc-next").onclick = () => { i = (i + 1) % cards.length; back = false; draw(); };
    $("#fc-know").onclick = () => {
      known.has(order[i]) ? known.delete(order[i]) : known.add(order[i]);
      if (c.term) setMark(state.current, "concepts", c.term, known.has(order[i]) ? "known" : null);
      i = (i + 1) % cards.length; back = false; draw();
    };
    $("#fc-shuf").onclick = () => { order.sort(() => Math.random() - 0.5); i = 0; back = false; draw(); };
  };
  document.onkeydown = (e) => {
    if (state.tab !== "flashcards" || e.target.matches("input,textarea")) return;
    if (e.key === "ArrowRight") $("#fc-next")?.click();
    if (e.key === "ArrowLeft") $("#fc-prev")?.click();
    if (e.key === " ") { e.preventDefault(); $("#fc")?.click(); }
  };
  draw();
}

// ---------- 마인드맵 ----------
function renderMindmap(p, mdText, waitFn, regen = true) {
  if (!mdText) { p.innerHTML = waitFn(); return; }
  p.innerHTML = `<div class="toolbar">${regen ? regenBtn("mindmap", `${ic("refresh")}다시 만들기`) : ""}<button id="mm-in">${ic("zoomin")}확대</button><button id="mm-out">${ic("zoomout")}축소</button>
    <button id="mm-fit">전체 보기</button><button id="mm-exp">모두 펼치기</button><button id="mm-col">모두 접기</button></div><svg id="mm"></svg>`;
  try {
    const { Transformer } = window.markmap;
    const { root } = new Transformer().transform(mdText);
    const mm = window.markmap.Markmap.create("#mm", { initialExpandLevel: 3, maxWidth: 260 }, root);
    const relayout = (lvl) => { const { root: r } = new Transformer().transform(mdText); mm.setOptions({ initialExpandLevel: lvl }); mm.setData(r).then(() => mm.fit()); };
    $("#mm-fit").onclick = () => mm.fit();
    $("#mm-in").onclick = () => mm.rescale(1.25);
    $("#mm-out").onclick = () => mm.rescale(0.8);
    $("#mm-exp").onclick = () => relayout(-1);
    $("#mm-col").onclick = () => relayout(1);
  } catch (e) {
    p.innerHTML += `<div class="card md">${md(mdText)}</div>`;
  }
}

// ---------- 질문하기 ----------
function renderChat(p, ids, hist, title) {
  p.innerHTML = `${title ? `<div class="muted small" style="margin-bottom:8px">${esc(title)}</div>` : ""}
    <div class="chat" id="chat">${hist.length ? hist.map(msgHtml).join("") : `<div class="muted">강의 내용에 대해 무엇이든 물어보세요. 답에는 근거가 된 강의 시간이 붙어요.<br>예: "이번 강의에서 제일 중요한 개념 3개가 뭐야?"</div>`}</div>
    <form class="ask-row" id="ask-form"><input id="ask-in" placeholder="질문 입력…" autocomplete="off"><button class="primary">보내기</button></form>`;
  $("#ask-form").onsubmit = async (e) => {
    e.preventDefault();
    const q = $("#ask-in").value.trim(); if (!q) return;
    hist.push({ role: "user", content: q });
    hist.push({ role: "assistant", content: "<span class='spin'></span> 강의에서 찾는 중…", pending: true });
    renderChat(p, ids, hist, title);
    try {
      const r = await api("/api/ask", { method: "POST", body: JSON.stringify({ lecture_ids: ids, question: q, history: hist.filter((h) => !h.pending).slice(0, -1).map(({ role, content }) => ({ role, content })) }) });
      hist[hist.length - 1] = { role: "assistant", content: r.answer, sources: r.sources };
    } catch (err) { hist[hist.length - 1] = { role: "assistant", content: "오류: " + err.message }; }
    renderChat(p, ids, hist, title);
    $("#ask-in").focus();
  };
  $("#chat").lastElementChild?.scrollIntoView({ block: "end" });
}
function msgHtml(m) {
  const body = m.pending ? m.content : m.role === "assistant" ? md(m.content) : esc(m.content);
  const src = m.sources?.length ? `<div class="src">${m.sources.map((s) =>
    `<span ${s.kind === "transcript" ? `data-t="${s.time}" data-lid="${s.lecture_id}"` : ""} title="${esc(s.text)}">[${s.n}] ${esc(s.label)}</span>`).join("")}</div>` : "";
  return `<div class="msg ${m.role}">${body}${src}</div>`;
}
// 다른 강의 시간으로 점프
document.addEventListener("click", async (e) => {
  const s = e.target.closest("[data-lid][data-t]"); if (!s) return;
  const lid = s.dataset.lid, t = +s.dataset.t;
  if (lid !== state.current) { $("#dlg").open && $("#dlg").close(); await openLecture(lid); state.tab = "transcript"; renderLecture(); }
  seek(t);
});

// ---------- 강의자료 ----------
function renderMaterials(p, mats) {
  p.innerHTML = `<div class="card"><div class="muted small">PDF, PPTX, DOCX를 올리면 질문하기 검색과 요약에 같이 쓰여요.</div>
    <div class="ask-row"><input type="file" id="mat-in" accept=".pdf,.pptx,.docx,.txt,.md"><button id="mat-up" class="primary">올리기</button></div></div>`
    + (mats || []).map((m) => {
      const canNote = /\.(pdf|pptx?)$/i.test(m.file);
      const hn = state.data.handnotes && state.data.handnotes.file === m.file ? state.data.handnotes : null;
      const url = hn ? `/api/lectures/${state.current}/materials/${encodeURIComponent(hn.out)}` : "";
      return `<div class="card"><div class="head"><div><b>${ic("file")} ${esc(m.file)}</b> <span class="muted small">${m.pages.length}쪽</span></div>
        <div class="head-actions">${canNote ? `<button class="${hn ? "" : "primary"}" data-hand="${esc(m.file)}">${ic("pen")}${hn ? "필기 다시 만들기" : "손글씨 필기 만들기"}</button>` : ""}</div></div>
        ${canNote && !hn ? `<div class="muted small">슬라이드마다 교수님이 한 말을 찾아 여백에 손글씨 메모·형광펜·밑줄·중요 표시를 그려요.</div>` : ""}
        ${hn ? `<div class="toolbar" style="margin:10px 0"><a href="${url}" target="_blank"><button>${ic("book")}필기 노트 열기</button></a>
          <a href="${url}?download=true"><button>${ic("download")}PDF 다운로드</button></a></div>
          <iframe src="${url}#view=FitH" title="필기 노트" style="width:100%;height:520px;border:1px solid var(--line);border-radius:12px;background:var(--surface-2)"></iframe>` : ""}
        <details><summary class="muted small">내용 보기</summary>${m.pages.map((x) => `<p><b>p.${x.page}</b> ${esc(x.text.slice(0, 600))}</p>`).join("")}</details></div>`;
    }).join("");
  p.querySelectorAll("[data-hand]").forEach((b) => (b.onclick = async () => {
    b.disabled = true; b.innerHTML = `<span class="spin"></span> 필기 준비 중`;
    await api(`/api/lectures/${state.current}/handnotes`, { method: "POST", body: JSON.stringify({ file: b.dataset.hand }) });
    loadList(); setTimeout(() => openLecture(state.current, true), 600);
  }));
  $("#mat-up").onclick = async () => {
    const f = $("#mat-in").files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    $("#mat-up").disabled = true;
    try { await api(`/api/lectures/${state.current}/materials`, { method: "POST", body: fd }); await openLecture(state.current, true); if (confirm("자료를 반영해 요약을 다시 만들까요?")) regen("summary"); }
    catch (e) { alert(e.message); $("#mat-up").disabled = false; }
  };
}

// ---------- 추가 ----------
function dialog(html, onSubmit) {
  const d = $("#dlg");
  d.innerHTML = `<form method="dialog">${html}<div class="act"><button value="cancel" formnovalidate>취소</button><button class="primary" value="ok">확인</button></div></form>`;
  d.showModal();
  d.querySelector("form").onsubmit = async (e) => {
    if (e.submitter?.value !== "ok") return;
    e.preventDefault();
    e.submitter.disabled = true;
    try { await onSubmit(new FormData(e.target)); d.close(); } catch (err) { alert(err.message); e.submitter.disabled = false; }
  };
}
const courses = () => [...new Set(state.lectures.map((l) => l.course).filter(Boolean))];
const metaFields = (title = "") => `
  <label>제목 (비우면 자동)</label><input name="title" value="${esc(title)}">
  <div class="row"><div style="flex:2"><label>과목</label><input name="course_name" list="courses" placeholder="예: 미시경제학">
  <datalist id="courses">${courses().map((c) => `<option value="${esc(c)}">`).join("")}</datalist></div>
  <div style="flex:1"><label>몇 강</label><input name="lecture_no" type="number" min="1"></div></div>
  <label>언어</label><select name="language"><option value="">자동 감지</option><option value="ko">한국어</option><option value="en">영어</option><option value="ja">일본어</option><option value="zh">중국어</option></select>`;

$("#btn-upload").onclick = () => $("#file-in").click();
$("#file-in").onchange = () => {
  const f = $("#file-in").files[0]; if (!f) return;
  dialog(`<h3 style="margin-top:0">${ic("folder")}${esc(f.name)}</h3>${metaFields(f.name.replace(/\.[^.]+$/, ""))}`, async (fd) => {
    fd.append("file", f);
    if (!fd.get("lecture_no")) fd.delete("lecture_no");
    const m = await api("/api/lectures/upload", { method: "POST", body: fd });
    $("#file-in").value = ""; await loadList(); openLecture(m.id);
  });
};
$("#btn-link").onclick = () => dialog(`<h3 style="margin-top:0">${ic("link")}링크로 추가</h3>
  <label>유튜브 링크 또는 고려대 LMS 강의 링크 (kucom.korea.ac.kr/em/…)</label><input name="url" required placeholder="https://www.youtube.com/watch?v=…">${metaFields()}`,
  async (fd) => {
    const body = Object.fromEntries(fd); body.lecture_no = body.lecture_no ? +body.lecture_no : null;
    const m = await api("/api/lectures/url", { method: "POST", body: JSON.stringify(body) });
    await loadList(); openLecture(m.id);
  });

function editMeta() {
  const m = state.data.meta;
  dialog(`<h3 style="margin-top:0">강의 정보 편집</h3><label>제목</label><input name="title" value="${esc(m.title)}">
    <div class="row"><div style="flex:2"><label>과목</label><input name="course" list="courses" value="${esc(m.course)}"><datalist id="courses">${courses().map((c) => `<option value="${esc(c)}">`).join("")}</datalist></div>
    <div style="flex:1"><label>몇 강</label><input name="lecture_no" type="number" value="${m.lecture_no ?? ""}"></div></div>`, async (fd) => {
    const b = Object.fromEntries(fd); b.lecture_no = b.lecture_no ? +b.lecture_no : null;
    await api(`/api/lectures/${m.id}`, { method: "PATCH", body: JSON.stringify(b) });
    await loadList(); openLecture(m.id, true);
  });
}

// ---------- 범위 기능 ----------
function needRange() {
  const ids = state.lectures.filter((l) => state.checked.has(l.id) && l.status === "완료").map((l) => l.id);
  if (!ids.length) { alert("왼쪽 목록에서 처리가 끝난 강의를 체크하세요."); return null; }
  return ids;
}
const rangeTitle = (ids) => ids.map((i) => state.lectures.find((l) => l.id === i)?.title).join(", ");
function showRange(html) {
  state.current = null; document.querySelectorAll(".item").forEach((el) => el.classList.remove("active"));
  $("#empty").hidden = true; $("#view").hidden = false; $("#view").innerHTML = html;
}
$("#btn-range-ask").onclick = () => {
  const ids = needRange(); if (!ids) return;
  state.rangeChat = [];
  showRange(`<div class="head"><div class="eyebrow">여러 강의</div><h1>범위 질문하기</h1></div><div id="pane"></div>`);
  renderChat($("#pane"), ids, state.rangeChat, `범위: ${rangeTitle(ids)}`);
};
async function pollJob(jid, onStatus) {
  for (;;) {
    const j = await api(`/api/jobs/${jid}`);
    if (j.status === "완료") return j.result;
    if (j.status === "실패") throw new Error(j.error);
    onStatus(j.status);
    await new Promise((r) => setTimeout(r, 2000));
  }
}
$("#btn-range-over").onclick = async () => {
  const ids = needRange(); if (!ids) return;
  showRange(`<div class="head"><div class="eyebrow">여러 강의</div><h1>범위 정리</h1></div><div class="muted small">${esc(rangeTitle(ids))}</div><div class="status" id="rs"><span class="spin"></span> 대기 중</div><div id="pane"></div>`);
  try {
    const { job } = await api("/api/course/overview", { method: "POST", body: JSON.stringify({ lecture_ids: ids }) });
    const r = await pollJob(job, (s) => ($("#rs").innerHTML = `<span class="spin"></span> ${esc(s)}`));
    $("#rs").remove();
    const p = $("#pane");
    p.innerHTML = `<div class="tabs"><button class="on" data-r="c">핵심 개념</button><button data-r="q">범위 퀴즈</button><button data-r="m">마인드맵</button></div><div id="rp"></div>`;
    const show = (k) => {
      p.querySelectorAll("[data-r]").forEach((b) => b.classList.toggle("on", b.dataset.r === k));
      const rp = $("#rp");
      if (k === "c") rp.innerHTML = `<div class="card">${r.concepts.map((c) => `<div class="concept"><b>${esc(c.term)}</b><div>${esc(c.definition)}</div><div class="muted small">${esc(c.lecture || "")}</div></div>`).join("")}</div>`;
      if (k === "q") rp.innerHTML = `<span id="score" class="muted small"></span>` + quizHtml(r.quiz, "r");
      if (k === "m") renderMindmap(rp, r.mindmap, () => "", false);
    };
    p.querySelector(".tabs").onclick = (e) => { const b = e.target.closest("[data-r]"); if (b) show(b.dataset.r); };
    show("c");
  } catch (e) { $("#rs").className = "status err"; $("#rs").textContent = "실패: " + e.message; }
};
$("#btn-exam").onclick = () => {
  const ids = needRange(); if (!ids) return;
  dialog(`<h3 style="margin-top:0">${ic("pen")}A4 시험지 만들기</h3><div class="muted small">범위: ${esc(rangeTitle(ids))}</div>
    <label>시험지 제목</label><input name="title" value="모의고사">
    <label>문제 수</label><input name="n" type="number" value="20" min="5" max="40">
    <label>기출문제 (선택, PDF/DOCX/TXT — 스타일과 난이도를 따라해요)</label><input type="file" name="past" accept=".pdf,.docx,.txt,.pptx">`,
    async (fd) => {
      let past = "";
      const f = fd.get("past");
      if (f && f.size) { const x = new FormData(); x.append("file", f); past = (await api("/api/exams/past-exam-text", { method: "POST", body: x })).text; }
      const { job } = await api("/api/exams", { method: "POST", body: JSON.stringify({ lecture_ids: ids, n: +fd.get("n"), title: fd.get("title"), past_exam_text: past }) });
      showRange(`<div class="head"><div class="eyebrow">시험지</div><h1>출제하는 중이에요</h1></div><div class="status" id="rs"><span class="spin"></span> 대기 중</div>
        <div class="muted small">문제 수에 따라 몇 분 걸려요. 다 되면 새 탭에서 열려요.</div>`);
      pollJob(job, (s) => ($("#rs").innerHTML = `<span class="spin"></span> ${esc(s)}`))
        .then((r) => { $("#rs").innerHTML = `완료! <a href="/exam/${r.id}" target="_blank">시험지 열기</a>`; window.open(`/exam/${r.id}`, "_blank"); })
        .catch((e) => { $("#rs").className = "status err"; $("#rs").textContent = "실패: " + e.message; });
    });
};

// ---------- 오늘 복습 (간격 반복) ----------
async function refreshBadges() {
  try {
    const t = await api("/api/review/today");
    $("#due-n").textContent = t.due.length + t.new.length || "";
    const s = await api("/api/schedule");
    const soon = s.items.filter((x) => !x.done && !x.submitted && x.due_ts && x.due_ts * 1000 - Date.now() < 3 * 864e5 && x.due_ts * 1000 > Date.now()).length;
    $("#sched-n").textContent = soon || "";
  } catch {}
}
$("#btn-review").onclick = async () => {
  showRange(`<div class="head"><div class="eyebrow">간격 반복</div><h1>오늘 복습</h1></div><div id="rv"><span class="spin"></span></div>`);
  const t = await api("/api/review/today");
  const queue = [...t.due, ...t.new];
  let i = 0, back = false, undo = null;
  const draw = () => {
    const rv = $("#rv"); if (!rv) return;
    if (i >= queue.length) {
      rv.innerHTML = `<div class="card"><div class="done-art">${ic("check")}</div><h3>오늘 복습을 마쳤어요</h3><div class="muted">전체 카드 ${t.total}장 · 다음 복습은 날짜가 되면 다시 올라와요.</div>
        ${undo ? `<button id="rv-undo">되돌리기</button>` : ""}</div>`;
      $("#rv-undo") && ($("#rv-undo").onclick = doUndo);
      refreshBadges(); return;
    }
    const c = queue[i];
    rv.innerHTML = `<div class="muted small">${i + 1} / ${queue.length} · 복습 ${t.due.length} · 새 카드 ${t.new.length}</div>
      <div class="fc-wrap"><div class="muted small">${esc(c.lecture)}${c.mark === "confused" ? " · <span class='tag warn'>헷갈려요</span>" : ""}</div>
      <div class="fc ${back ? "back" : ""}" id="rv-card">${esc(back ? c.back : c.front).replace(/\n/g, "<br>")}</div>
      ${back ? `<div class="fc-ctrl">${["다시", "어려웠어요", "알아요", "쉬웠어요"].map((r) => `<button data-rate="${r}">${r}</button>`).join("")}</div>`
             : `<button class="primary" id="rv-show">뒤집기 (스페이스)</button>`}
      <div class="fc-ctrl"><span class="ts" data-lid="${c.lid}" data-t="${c.time || 0}">${ic("play")}강의에서 보기</span>
        <button id="rv-stop">그만 보기</button>${undo ? `<button id="rv-undo">되돌리기</button>` : ""}</div></div>`;
    ($("#rv-card").onclick = () => { back = !back; draw(); });
    $("#rv-show") && ($("#rv-show").onclick = () => { back = true; draw(); });
    rv.querySelectorAll("[data-rate]").forEach((b) => b.onclick = async () => {
      const r = await api("/api/review/rate", { method: "POST", body: JSON.stringify({ card_id: c.id, rating: b.dataset.rate }) });
      undo = { id: c.id, prev: r.prev, i };
      if (b.dataset.rate === "다시") queue.push(c); // 오늘 안에 한 번 더
      i++; back = false; draw();
    });
    $("#rv-stop").onclick = async () => { await api("/api/review/rate", { method: "POST", body: JSON.stringify({ card_id: c.id, suspend: true }) }); undo = null; i++; back = false; draw(); };
    $("#rv-undo") && ($("#rv-undo").onclick = doUndo);
  };
  const doUndo = async () => {
    await api("/api/review/rate", { method: "POST", body: JSON.stringify({ card_id: undo.id, undo: true, restore: undo.prev }) });
    i = undo.i; undo = null; back = false; draw();
  };
  document.onkeydown = (e) => {
    if (!$("#rv") || e.target.matches("input,textarea")) return;
    if (e.key === " ") { e.preventDefault(); back = !back; draw(); }
    const n = { 1: "다시", 2: "어려웠어요", 3: "알아요", 4: "쉬웠어요" }[e.key];
    if (n && back) document.querySelector(`[data-rate="${n}"]`)?.click();
  };
  draw();
};

// ---------- 일정·과제 (LMS에서 크롬 확장이 가져와요) ----------
$("#btn-sched").onclick = async () => {
  const s = await api("/api/schedule");
  const now = Date.now(), day = 864e5;
  const startOfWeek = (() => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d.getTime(); })();
  const groups = { "이번 주": [], "다음 주": [], "나중": [], "마감 없음": [], "지난 마감": [] };
  for (const it of s.items) {
    const t = it.due_ts ? it.due_ts * 1000 : null;
    const g = !t ? "마감 없음" : t < now ? "지난 마감" : t < startOfWeek + 7 * day ? "이번 주" : t < startOfWeek + 14 * day ? "다음 주" : "나중";
    groups[g].push(it);
  }
  Object.values(groups).forEach((a) => a.sort((x, y) => (x.due_ts || 9e12) - (y.due_ts || 9e12)));
  const badge = (it) => {
    if (it.submitted) return `<span class="tag ok">제출함</span>`;
    if (!it.due_ts) return "";
    const ms = it.due_ts * 1000 - now, d = new Date(it.due_ts * 1000);
    if (ms < 0) return `<span class="tag">마감됨</span>`;
    const sameDay = new Date().toDateString() === d.toDateString();
    return sameDay ? `<span class="tag warn">오늘 ${d.toTimeString().slice(0, 5)}</span>` : `<span class="tag ${ms < 3 * day ? "warn" : ""}">D-${Math.ceil(ms / day)}</span>`;
  };
  const typeName = { assignment: "과제", quiz: "퀴즈", discussion_topic: "토론", calendar_event: "일정", wiki_page: "페이지", announcement: "공지" };
  showRange(`<div class="head"><div class="eyebrow">LMS에서 가져옴</div><h1>일정·과제</h1></div>
    ${s.synced_at ? `<div class="muted small">마지막 LMS 동기화 ${new Date(s.synced_at * 1000).toLocaleString("ko-KR")} · ${esc(s.school || "")} · 과목 ${s.courses.length}개</div>`
      : `<div class="card">아직 가져온 과제가 없어요. 크롬 확장을 설치하고 학교 LMS를 열면 자동으로 가져와요.<br><span class="muted small">확장 아이콘 → "과제·시간표 가져오기"로 바로 가져올 수도 있어요.</span></div>`}
    ${Object.entries(groups).filter(([, a]) => a.length).map(([g, a]) => `<h3>${g} <span class="muted small">${a.length}</span></h3>` + a.map((it) => `
      <div class="card sched ${it.done ? "done" : ""}"><div><span class="tag">${typeName[it.type] || "항목"}</span> <b>${esc(it.title)}</b>
        <div class="muted small">${esc(it.course || "")}${it.due_ts ? " · " + new Date(it.due_ts * 1000).toLocaleString("ko-KR", { month: "short", day: "numeric", weekday: "short", hour: "2-digit", minute: "2-digit" }) : ""}</div></div>
        <div class="sched-r">${badge(it)}${it.url ? `<a href="${esc(it.url)}" target="_blank"><button>LMS에서 열기</button></a>` : ""}
        <button data-done="${esc(it.id)}" data-on="${it.done ? 0 : 1}">${it.done ? "완료 취소" : "완료로 표시"}</button></div></div>`).join("")).join("")}`);
  document.querySelectorAll("[data-done]").forEach((b) => b.onclick = async () => {
    await api("/api/schedule/done", { method: "POST", body: JSON.stringify({ id: b.dataset.done, done: b.dataset.on === "1" }) });
    $("#btn-sched").click(); refreshBadges();
  });
};

// ---------- 전 과목 강의 내용 검색 ----------
$("#search-form").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("#search-in").value.trim(); if (!q) return;
  showRange(`<div class="head"><div class="eyebrow">강의 내용 검색</div><h1>“${esc(q)}”</h1></div><div id="sr"><span class="spin"></span></div>`);
  const res = await api(`/api/search?q=${encodeURIComponent(q)}`);
  const re = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").split("").join("\\s*"), "gi");
  const groups = {};
  for (const r of res) (groups[r.lecture_id] ||= []).push(r);
  $("#sr").innerHTML = res.length ? `<div class="muted small">강의 ${Object.keys(groups).length}개에서 ${res.length}곳 찾았어요. 시간을 누르면 그 장면으로 가요.</div>` +
    Object.values(groups).map((g) => `<h3>${esc(g[0].lecture)} <span class="muted small">${esc(g[0].course || "")} · ${g.length}곳</span></h3>` +
      g.map((r) => `<div class="card seg"><span class="ts" data-lid="${r.lecture_id}" data-t="${r.time}">${fmt(r.time)}</span>
        <div>${esc(r.text).replace(re, (m) => `<mark>${m}</mark>`)}</div></div>`).join("")).join("")
    : `<div class="card muted">강의 내용에서 "${esc(q)}"를 찾지 못했어요.</div>`;
};

// ---------- 설정 (LLM 서버·모델, 받아쓰기) ----------
const LLM_PRESETS = [
  ["builtin", "내장 엔진 (설치 프로그램에 포함 — 추천)", ""],
  ["lmstudio", "LM Studio", "http://127.0.0.1:1234/v1"],
  ["ollama", "Ollama", "http://127.0.0.1:11434/v1"],
  ["custom", "직접 입력 (OpenAI 호환 서버)", ""],
];
async function renderSettings() {
  const [s, h, rt] = await Promise.all([api("/api/settings"), api("/api/health"), api("/api/runtime")]);
  const preset = s.llm_provider === "builtin" ? "builtin"
    : LLM_PRESETS.find((p) => p[2] && s.llm_url.replace("localhost", "127.0.0.1").startsWith(p[2]))?.[0] || "custom";
  showRange(`<div class="eyebrow">처음 한 번만</div><div class="head"><h1>설정</h1></div>
    <p class="muted">강의 정리는 이 컴퓨터에서 도는 LLM이 해요. 내장 엔진을 쓰거나, LM Studio·Ollama에 연결할 수 있어요.</p>

    <h3>내장 엔진</h3>
    <div class="card"><div class="field"><div class="lbl">상태</div><div>${rt.ready
      ? `${rt.llm_running ? `<span class="result-ok">실행 중</span>` : `<span class="muted">꺼짐</span>`} · ${esc(rt.model?.name || "")} · llama.cpp ${esc(rt.engine?.version || "")}`
      : `<span class="muted">아직 준비하지 않았어요</span>`}</div></div>
      <div class="toolbar" style="margin:10px 0 0"><button id="st-setup">${ic("download")}처음 설정 열기</button>${rt.ready ? `<button id="st-restart">${ic("refresh")}엔진 다시 시작</button>` : ""}<span id="st-rt-msg" class="small"></span></div></div>

    <h3>LLM 연결</h3>
    <div class="card">
      <div class="field"><div><div class="lbl">LLM 프로그램</div></div><div><select id="st-preset">${LLM_PRESETS.map((p) => `<option value="${p[0]}">${p[1]}</option>`).join("")}</select></div></div>
      <div class="field"><div><div class="lbl">서버 주소</div><div class="hint">OpenAI 호환 주소 (끝이 /v1)</div></div><div><input id="st-url" value="${esc(s.llm_url)}"></div></div>
      <div class="field"><div><div class="lbl">API 키</div><div class="hint">로컬 서버는 비워두세요</div></div><div><input id="st-key" type="password" value="${esc(s.llm_api_key)}" placeholder="(선택)"></div></div>
      <div class="field"><div><div class="lbl">모델</div><div class="hint">서버에 로드된 모델 중에서 골라요</div></div>
        <div><div class="row" style="display:flex;gap:8px"><select id="st-model"><option>${esc(s.llm_model)}</option></select><button id="st-load">${ic("refresh")}목록 불러오기</button></div>
        <div class="hint" id="st-models-msg"></div></div></div>
      <div class="field"><div><div class="lbl">생각 모드 끄기</div><div class="hint">Gemma 4·Qwen3처럼 생각하는 모델을 빠르게</div></div>
        <div><label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="st-think" style="width:auto" ${s.llm_thinking_off ? "checked" : ""}> 켜기 (권장)</label></div></div>
      <div class="toolbar" style="margin:14px 0 0"><button class="primary" id="st-save">${ic("check")}저장</button><button id="st-test">${ic("sparkle")}연결 테스트</button><span id="st-test-msg" class="small"></span></div>
    </div>

    <h3>받아쓰기 (Whisper)</h3>
    <div class="card">
      <div class="field"><div><div class="lbl">모델</div><div class="hint">처음 쓸 때 한 번 내려받아요</div></div><div><select id="st-wmodel">
        <option value="large-v3-turbo">large-v3-turbo · 가장 정확 (NVIDIA GPU 권장, 1.6GB)</option>
        <option value="medium">medium · 정확 (GPU 권장, 1.5GB)</option>
        <option value="small">small · 빠름 (CPU에서도 쓸 만함, 0.5GB)</option>
        <option value="base">base · 아주 빠름 (정확도 낮음, 0.15GB)</option></select></div></div>
      <div class="field"><div><div class="lbl">장치</div></div><div><select id="st-wdev"><option value="auto">자동 (NVIDIA GPU가 있으면 GPU)</option><option value="cuda">GPU (CUDA)</option><option value="cpu">CPU</option></select></div></div>
      <div class="field"><div><div class="lbl">계산 방식</div><div class="hint">8GB GPU에서 LLM과 같이 쓰려면 자동</div></div><div><select id="st-wcomp"><option value="auto">자동</option><option value="int8_float16">int8_float16 (GPU 메모리 절약)</option><option value="float16">float16 (GPU, 더 많은 메모리)</option><option value="int8">int8 (CPU)</option></select></div></div>
      <div class="hint">${h.whisper?.loaded ? `지금 불러온 모델: ${esc(h.whisper.model)} · ${esc(h.whisper.device)} · ${esc(h.whisper.compute)}` : "아직 불러오지 않았어요 (첫 받아쓰기 때 불러와요)"}</div>
      <div class="toolbar" style="margin:14px 0 0"><button class="primary" id="st-wsave">${ic("check")}저장</button></div>
    </div>

    <h3>처음 설정하는 법</h3>
    <div class="card md">
      <p><b>LM Studio</b> (추천 — 화면으로 쉽게 관리)</p>
      <ol class="steps">
        <li><a href="https://lmstudio.ai" target="_blank">lmstudio.ai</a>에서 설치하고 실행해요.</li>
        <li>검색에서 모델을 내려받아요. VRAM 8GB면 <code>google/gemma-4-e4b</code>나 <code>qwen3.5-9b</code>, 12GB 이상이면 <code>qwen3.6-35b-a3b</code> 같은 MoE 모델도 좋아요. GPU가 없으면 4B 이하 작은 모델을 고르세요.</li>
        <li>왼쪽 <b>Developer</b> 탭에서 서버를 켜고(<code>Start Server</code>) 모델을 로드해요. 컨텍스트 길이는 16384 이상을 권장해요.</li>
        <li>여기서 LM Studio를 고르고 <b>목록 불러오기</b> → 모델 선택 → <b>저장</b> → <b>연결 테스트</b>.</li>
      </ol>
      <p><b>Ollama</b> (가볍게 명령어로)</p>
      <ol class="steps">
        <li><a href="https://ollama.com" target="_blank">ollama.com</a>에서 설치해요. 설치하면 서버가 자동으로 켜져요.</li>
        <li>터미널에서 모델을 받아요: <code>ollama pull gemma4:e4b</code> (또는 <code>qwen3.5:9b</code>)</li>
        <li>여기서 Ollama를 고르고 목록 불러오기 → 모델 선택 → 저장 → 연결 테스트.</li>
      </ol>
      <p class="muted small">정리 품질은 모델 크기에 비례해요. 클라우드 AI보다는 아쉽지만 강의가 밖으로 나가지 않고 무료·무제한이에요.</p>
    </div>`);
  document.querySelectorAll(".nav button").forEach((b) => b.classList.toggle("on", b.id === "btn-settings"));
  $("#st-preset").value = preset;
  $("#st-wmodel").value = s.whisper_model; $("#st-wdev").value = s.whisper_device; $("#st-wcomp").value = s.whisper_compute;
  const toggleExternal = () => document.querySelectorAll("#st-url, #st-key, #st-model, #st-load").forEach((el) => (el.disabled = $("#st-preset").value === "builtin"));
  $("#st-preset").onchange = () => { const p = LLM_PRESETS.find((x) => x[0] === $("#st-preset").value); if (p[2]) $("#st-url").value = p[2]; toggleExternal(); if (p[0] !== "builtin") loadModels(); };
  toggleExternal();
  $("#st-setup").onclick = renderSetup;
  $("#st-restart") && ($("#st-restart").onclick = async () => { $("#st-rt-msg").innerHTML = `<span class="spin"></span> 다시 시작하는 중`; const r = await api("/api/runtime/llm/restart", { method: "POST" }); $("#st-rt-msg").innerHTML = r.ok ? `<span class="result-ok">실행 중</span>` : `<span class="result-bad">시작하지 못했어요</span>`; refreshHealth(); });
  const loadModels = async () => {
    $("#st-models-msg").innerHTML = `<span class="spin"></span>`;
    const r = await api("/api/settings/models", { method: "POST", body: JSON.stringify({ llm_url: $("#st-url").value, llm_api_key: $("#st-key").value }) });
    if (!r.ok) { $("#st-models-msg").innerHTML = `<span class="result-bad">${esc(r.error)}</span> — 프로그램과 서버가 켜져 있는지 확인하세요.`; return; }
    const cur = $("#st-model").value;
    $("#st-model").innerHTML = r.models.map((m) => `<option ${m === cur ? "selected" : ""}>${esc(m)}</option>`).join("") || `<option>${esc(cur)}</option>`;
    $("#st-models-msg").innerHTML = r.models.length ? `<span class="result-ok">${r.models.length}개 모델을 찾았어요</span>` : `서버는 켜져 있지만 로드된 모델이 없어요. 모델을 먼저 로드하세요.`;
  };
  $("#st-load").onclick = loadModels;
  $("#st-save").onclick = async () => {
    await api("/api/settings", { method: "POST", body: JSON.stringify({ llm_provider: $("#st-preset").value === "builtin" ? "builtin" : "external", llm_url: $("#st-url").value.trim(), llm_api_key: $("#st-key").value, llm_model: $("#st-model").value, llm_thinking_off: $("#st-think").checked }) });
    $("#st-test-msg").innerHTML = `<span class="result-ok">저장했어요</span>`; refreshHealth();
  };
  $("#st-test").onclick = async () => {
    $("#st-test-msg").innerHTML = `<span class="spin"></span> 테스트 중…`;
    const r = await api("/api/settings/test", { method: "POST" });
    $("#st-test-msg").innerHTML = r.ok ? `<span class="result-ok">${r.seconds}초 · “${esc(r.reply.slice(0, 80))}”</span>` : `<span class="result-bad">${esc(r.error)}</span>`;
  };
  $("#st-wsave").onclick = async (e) => {
    await api("/api/settings", { method: "POST", body: JSON.stringify({ whisper_model: $("#st-wmodel").value, whisper_device: $("#st-wdev").value, whisper_compute: $("#st-wcomp").value }) });
    e.target.innerHTML = `${ic("check")}저장했어요`;
  };
}
$("#btn-settings").onclick = renderSettings;

// ---------- 크롬 확장 연결 ----------
async function renderExtension() {
  const st = await api("/api/ext/status");
  const ago = st.last ? Math.max(0, Math.round((Date.now() / 1000 - st.last) / 60)) : null;
  showRange(`<div class="eyebrow">프로그램 ↔ 크롬</div><div class="head"><h1>크롬 확장 연결</h1></div>
    <p class="muted">크롬 확장을 깔면 고려대 LMS·유튜브에서 강의를 바로 이 프로그램으로 보내고, 과제 마감을 크롬 옆 사이드 패널에서 볼 수 있어요.</p>

    <div class="card"><div class="field"><div class="lbl">연결 상태</div><div>${st.connected
      ? `<span class="result-ok">${ic("check")} 연결됨</span> <span class="muted small">· 확장 ${esc(st.version || "")} · ${ago === 0 ? "방금" : ago + "분 전"} 확인</span>`
      : `<span class="muted">아직 연결된 확장이 없어요</span> <span class="muted small">· 확장을 설치하고 크롬을 켜 두면 몇 초 안에 연결돼요</span>`}</div></div>
      <div class="field"><div class="lbl">확장 폴더</div><div><code>${esc(st.dir || "찾지 못함")}</code></div></div>
      <div class="toolbar" style="margin:12px 0 0"><button class="primary" id="ex-open">${ic("link")}크롬 확장 페이지 열기 + 경로 복사</button>
        <button id="ex-folder">${ic("folder")}폴더 열기</button><button id="ex-refresh">${ic("refresh")}상태 새로고침</button><span id="ex-msg" class="small muted"></span></div></div>

    <h3>설치하기 (처음 한 번, 1분)</h3>
    <div class="card"><ol class="steps">
      <li>위의 <b>크롬 확장 페이지 열기</b>를 눌러요. 크롬에 확장 프로그램 페이지가 열리고 폴더 경로가 복사돼요.</li>
      <li>크롬 오른쪽 위 <b>개발자 모드</b>를 켜요.</li>
      <li>왼쪽 위 <b>압축해제된 확장 프로그램 로드</b>를 누르고, 폴더 선택 창 주소창에 <b>Ctrl+V</b> → Enter → <b>폴더 선택</b>.</li>
      <li>크롬 툴바의 퍼즐 아이콘에서 <b>로컬 강의노트</b>를 고정해요. 아이콘을 누르면 사이드 패널이 열려요.</li>
      <li>이미 열어 둔 LMS 탭이 있으면 한 번 새로고침해요.</li>
    </ol>
    <p class="muted small">크롬은 보안 정책상 웹스토어 밖 확장을 프로그램이 대신 설치할 수 없어서, 2·3번은 직접 눌러야 해요. 예전에 다른 폴더에서 로드한 확장이 있으면 먼저 삭제하세요.</p></div>

    <h3>이렇게 같이 써요</h3>
    <div class="card">
      <div class="field"><div class="lbl">강의 보내기</div><div>LMS 강의 페이지나 유튜브 영상 오른쪽 아래 버튼 → <b>전사</b>. 이 프로그램이 받아서 받아쓰기·정리를 해요. 크롬 탭은 닫아도 돼요.</div></div>
      <div class="field"><div class="lbl">결과 보기</div><div>확장의 <b>결과 보기</b>를 누르면 이 프로그램 창에서 그 강의가 열려요.</div></div>
      <div class="field"><div class="lbl">일괄 받아쓰기</div><div>사이드 패널 <b>내 과목</b> → 과목 → 녹화 강의 체크 → <b>선택 강의 받아쓰기</b>.</div></div>
      <div class="field"><div class="lbl">과제·마감</div><div>LMS를 열면 마감이 이 프로그램의 <b>일정·과제</b>로 들어오고, 3일 전·1일 전·3시간 전에 크롬 알림이 와요.</div></div>
      <div class="field"><div class="lbl">단축키</div><div><code>Alt+Shift+L</code> — 지금 보는 강의 바로 전사</div></div>
      <div class="field"><div class="lbl">주의</div><div>확장은 이 프로그램이 켜져 있어야 동작해요. 창을 닫아도 트레이(작업 표시줄 오른쪽)에 남아 있으니 괜찮아요. 완전히 끄려면 트레이 아이콘 → 종료.</div></div>
    </div>`);
  document.querySelectorAll(".nav button").forEach((b) => b.classList.toggle("on", b.id === "btn-ext"));
  $("#ex-open").onclick = async () => { const r = await api("/api/runtime/extension", { method: "POST" }); $("#ex-msg").textContent = r.ok ? (r.chrome ? "크롬을 열고 경로를 복사했어요" : "경로를 복사했어요 (크롬을 찾지 못했어요)") : r.error; };
  $("#ex-folder").onclick = () => api("/api/runtime/extension/folder", { method: "POST" });
  $("#ex-refresh").onclick = renderExtension;
}
$("#btn-ext").onclick = renderExtension;
function refreshExtDot() {
  api("/api/ext/status").then((s) => { const d = $("#ext-dot"); d.textContent = s.connected ? "연결됨" : ""; }).catch(() => {});
}

// ---------- 처음 설정 마법사 (설치형) ----------
const gb = (b) => (b / 1e9).toFixed(b > 1e9 ? 1 : 2) + "GB";
async function renderSetup() {
  const [hw, rt] = await Promise.all([api("/api/runtime/hardware"), api("/api/runtime")]);
  const h = hw.hardware, rec = hw.recommend;
  const ex = hw.existing.filter((m) => /gemma|qwen|llama|mistral|exaone/i.test(m.name));
  showRange(`<div class="eyebrow">처음 한 번만 · 약 5~15분</div><div class="head"><h1>처음 설정</h1></div>
    <p class="muted">강의를 정리하는 AI(LLM)와 받아쓰기 모델을 이 컴퓨터에 준비해요. 한 번만 하면 인터넷 없이도 써요.</p>
    <h3>1 · 이 컴퓨터</h3>
    <div class="card"><div class="field"><div class="lbl">그래픽카드</div><div>${esc(h.gpu || "찾지 못함")}${h.vram_gb ? ` · VRAM ${h.vram_gb}GB` : ""}</div></div>
      <div class="field"><div class="lbl">메모리</div><div>${h.ram_gb}GB</div></div>
      <div class="field"><div class="lbl">AI 엔진</div><div>llama.cpp ${rec.engine === "vulkan" ? "Vulkan (GPU 가속)" : "CPU"} <span class="muted small">· 약 ${rec.engine === "vulkan" ? "40" : "25"}MB</span></div></div></div>
    <h3>2 · 정리용 AI 모델</h3>
    <div class="card" id="su-models">
      ${ex.map((m, i) => `<label class="field" style="cursor:pointer"><div><input type="radio" name="mdl" value="ex:${esc(m.path)}" ${i === 0 ? "checked" : ""} style="width:auto"> <b>이미 있는 모델 쓰기</b></div>
        <div>${esc(m.name)} <span class="muted small">· ${m.size_gb}GB · 내려받기 없음</span></div></label>`).join("")}
      ${Object.entries(hw.choices).map(([k, c]) => `<label class="field" style="cursor:pointer"><div><input type="radio" name="mdl" value="${k}" ${!ex.length && k === rec.model ? "checked" : ""} style="width:auto"> <b>${esc(c.name)}</b> ${k === rec.model ? `<span class="tag ok">추천</span>` : ""}</div>
        <div>${esc(c.hint)} <span class="muted small">· ${c.size_gb}GB 내려받기</span></div></label>`).join("")}
    </div>
    <h3>3 · 받아쓰기</h3>
    <div class="card">
      <div class="field"><div class="lbl">Whisper 모델</div><div><select id="su-wm">
        <option value="large-v3-turbo">large-v3-turbo · 가장 정확 (1.6GB, NVIDIA GPU 권장)</option>
        <option value="medium">medium · 정확 (1.5GB)</option><option value="small">small · 빠름 (0.5GB, CPU용)</option></select></div></div>
      ${h.nvidia ? `<label class="field" style="cursor:pointer"><div class="lbl"><input type="checkbox" id="su-cuda" checked style="width:auto"> GPU 가속</div>
        <div>NVIDIA GPU로 받아쓰기를 5~10배 빠르게 <span class="muted small">· 약 1GB 추가</span></div></label>` : ""}
    </div>
    <div class="toolbar" style="margin-top:18px"><button class="primary" id="su-go">${ic("download")}설치 시작</button><span class="muted small" id="su-msg"></span></div>
    <div id="su-progress"></div>
    <div id="su-ext" hidden>
      <h3>4 · 크롬 확장 (선택)</h3>
      <div class="card"><p class="muted">LMS·유튜브에서 바로 보내고, 과제 마감을 사이드 패널에서 봐요. 크롬 정책상 마지막 버튼은 직접 눌러야 해요.</p>
        <ol class="steps"><li>아래 버튼을 누르면 크롬 확장 페이지가 열리고, 확장 폴더 경로가 복사돼요.</li>
        <li>오른쪽 위 <b>개발자 모드</b>를 켜요.</li><li><b>압축해제된 확장 프로그램 로드</b> → 주소창에 <b>Ctrl+V</b> → 폴더 선택.</li></ol>
        <div class="toolbar"><button class="primary" id="su-extbtn">${ic("link")}크롬 확장 설치 열기</button><span class="muted small" id="su-extmsg"></span></div></div>
      <div class="toolbar" style="margin-top:14px"><button class="primary" id="su-done">${ic("check")}시작하기</button></div>
    </div>`);
  document.querySelectorAll(".nav button").forEach((b) => b.classList.remove("on"));
  $("#su-wm").value = rec.whisper_model;
  $("#su-extbtn").onclick = async () => { const r = await api("/api/runtime/extension", { method: "POST" }); $("#su-extmsg").textContent = r.ok ? `경로 복사됨: ${r.path}` : r.error; };
  $("#su-done").onclick = () => { location.hash = ""; location.reload(); };
  if (rt.ready && rt.llm_running) { $("#su-msg").textContent = "이미 준비돼 있어요. 다시 설치하려면 설치 시작을 누르세요."; $("#su-ext").hidden = false; }
  $("#su-go").onclick = async () => {
    const pick = document.querySelector("[name=mdl]:checked")?.value || rec.model;
    const body = { engine: true, engine_kind: rec.engine, model: true, model_choice: pick.startsWith("ex:") ? "e4b" : pick,
      existing_model: pick.startsWith("ex:") ? pick.slice(3) : null, cuda: !!$("#su-cuda")?.checked, whisper: true, whisper_model: $("#su-wm").value };
    $("#su-go").disabled = true;
    await api("/api/runtime/setup", { method: "POST", body: JSON.stringify(body) });
    pollSetup();
  };
}
const JOB_NAME = { engine: "AI 엔진", model: "정리용 AI 모델", cuda: "GPU 가속 라이브러리", whisper: "받아쓰기 모델" };
async function pollSetup() {
  const rt = await api("/api/runtime");
  const jobs = Object.entries(rt.jobs);
  if ($("#su-progress")) $("#su-progress").innerHTML = `<div class="card">${jobs.map(([k, j]) => {
    const pct = j.total ? Math.round((j.done / j.total) * 100) : j.status === "완료" ? 100 : 0;
    return `<div class="field"><div class="lbl">${JOB_NAME[k] || k}</div><div>
      <div class="small ${j.status === "실패" ? "result-bad" : j.status === "완료" ? "result-ok" : "muted"}">${esc(j.status)}${j.total > 1 ? ` · ${gb(j.done)} / ${gb(j.total)}` : ""}${j.error ? ` — ${esc(j.error)}` : ""}</div>
      <div class="bar"><i style="width:${pct}%"></i></div></div></div>`;
  }).join("")}${rt.ready && !jobs.some(([, j]) => !["완료", "실패"].includes(j.status)) ? `<div class="field"><div class="lbl">AI 엔진 실행</div><div class="${rt.llm_running ? "result-ok" : "muted"} small">${rt.llm_running ? "실행 중 — 준비 끝!" : "모델 불러오는 중…"}</div></div>` : ""}</div>`;
  const busy = jobs.some(([, j]) => !["완료", "실패"].includes(j.status));
  const failed = jobs.some(([, j]) => j.status === "실패");
  if (busy || (rt.ready && !rt.llm_running && !failed)) return setTimeout(pollSetup, 1000);
  if ($("#su-go")) { $("#su-go").disabled = false; $("#su-msg").textContent = failed ? "일부가 실패했어요. 인터넷을 확인하고 다시 눌러 주세요." : "준비 끝!"; }
  if (!failed && $("#su-ext")) $("#su-ext").hidden = false;
  refreshHealth();
}
function refreshHealth() {
  api("/api/health").then((h) => {
    const d = $("#llm-dot");
    d.className = h.llm.ok && h.llm.loaded !== false ? "ok" : "bad";
    d.title = !h.llm.ok ? "LLM 서버에 연결할 수 없어요 — 설정에서 확인하세요" : h.llm.loaded === false ? `모델 ${h.llm.configured}이(가) 로드되지 않았어요` : "LLM 연결됨: " + h.llm.configured;
    if (!h.llm.ok && !location.hash && !state.current) {
      // 처음 실행이면: 설치형은 설정 마법사, 아니면 설정 화면
      api("/api/runtime").then((rt) => (rt.frozen || rt.provider === "builtin") && !rt.ready ? renderSetup() : !state.lectures.length && renderSettings());
    }
  });
}
$("#empty-upload").onclick = () => $("#btn-upload").click();
$("#empty-link").onclick = () => $("#btn-link").click();

// ---------- 시작 ----------
refreshHealth();
refreshBadges();
if (location.hash === "#settings") setTimeout(renderSettings, 300);
if (location.hash === "#setup") setTimeout(renderSetup, 300);
if (location.hash === "#extension") setTimeout(renderExtension, 300);
refreshExtDot();
setInterval(refreshExtDot, 60000);
// 프로그램 창에서 주소(#…)만 바뀌어도 해당 화면으로
addEventListener("hashchange", () => ({ "#setup": renderSetup, "#extension": renderExtension, "#settings": renderSettings, "#review": () => $("#btn-review").click(), "#schedule": () => $("#btn-sched").click() })[location.hash]?.());
const qParam = new URLSearchParams(location.search).get("q");
if (qParam) setTimeout(() => { $("#search-in").value = qParam; $("#search-form").requestSubmit(); }, 300);
if (location.hash === "#review") setTimeout(() => $("#btn-review").click(), 300);
if (location.hash === "#schedule") setTimeout(() => $("#btn-sched").click(), 300);
const openId = new URLSearchParams(location.search).get("open");
if (openId) setTimeout(() => openLecture(openId), 300);
loadList();
