// 사이드 패널 (툴바 아이콘을 누르면 열려요): 홈 · 내 과목 · 일정 · 설정
// LMS 데이터는 열려 있는 고려대 LMS 탭의 로그인 세션으로 Canvas 표준 API만 읽어요 (읽기 전용 — 제출·수정 없음).
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const send = (m) => new Promise((r) => chrome.runtime.sendMessage(m, r));
const api = (path, method, body) => send({ type: "api", path, method, body });
const LMS = "https://mylms.korea.ac.kr";
const SERVER = "http://127.0.0.1:8765";
const cleanName = (n) => (n || "").replace(/^(\[[^\]]*\]\s*)+/, "").trim() || n;
const fmtMin = (s) => (s ? `${Math.max(1, Math.round(s / 60))}분` : "");
let tab = "home";
// 강의노트 열기: 설치형 프로그램 창이 있으면 그 창에서, 없으면 새 탭 (백그라운드가 판단)
const openInApp = (path) => send({ type: "openApp", path });
send({ type: "hello" });

// ---------- 캐시: 받아둔 데이터는 바로 보여주고, 오래됐으면 뒤에서 새로 받아 바뀐 경우만 다시 그려요 ----------
const mem = {};
async function swr(key, ttlMs, fetcher, onFresh) {
  let c = mem[key];
  if (!c) {
    try { c = (await chrome.storage.session.get(key))[key]; } catch {}
    if (c) mem[key] = c;
  }
  const refresh = () => {
    if (mem[key]?.inflight) return mem[key].inflight;
    const p = fetcher().then((data) => {
      const changed = JSON.stringify(data) !== JSON.stringify(mem[key]?.data);
      mem[key] = { t: Date.now(), data };
      chrome.storage.session.set({ [key]: mem[key] }).catch(() => {});
      return { data, changed };
    }).finally(() => { if (mem[key]) delete mem[key].inflight; });
    mem[key] = { ...(mem[key] || {}), inflight: p };
    return p;
  };
  if (c?.data !== undefined) {
    if (Date.now() - c.t > ttlMs) refresh().then((r) => r.changed && onFresh?.(r.data)).catch(() => {});
    return c.data;
  }
  return (await refresh()).data;
}
async function clearCache() {
  for (const k of Object.keys(mem)) delete mem[k];
  try { await chrome.storage.session.clear(); } catch {}
}
const TTL = { courses: 30 * 60e3, todos: 3 * 60e3, modules: 10 * 60e3 };
const getCourses = (onFresh) => swr("courses", TTL.courses, () => canvas("/api/v1/users/self/courses?enrollment_state=active&per_page=100", 3), onFresh);
const getTodos = (onFresh) => swr("todos", TTL.todos, fetchTodos, onFresh);

document.querySelectorAll("[data-ic]").forEach((el) => (el.outerHTML = ic(el.dataset.ic)));
$("#reload").innerHTML = ic("refresh");
$("#reload").onclick = async () => { await clearCache(); render(); }; // 새로고침은 LMS에서 새로 받아요
document.querySelectorAll(".tabbar button").forEach((b) => (b.onclick = () => {
  tab = b.dataset.tab;
  document.querySelectorAll(".tabbar button").forEach((x) => x.classList.toggle("on", x === b));
  render();
}));

// ---------- LMS 읽기: 콘텐츠 스크립트가 없어도(설치 전에 연 탭) 직접 실행해요 ----------
async function lmsTabs() {
  const tabs = await chrome.tabs.query({ url: LMS + "/*" });
  const [active] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  return tabs.sort((a, b) => (b.id === active?.id) - (a.id === active?.id) || (b.status === "complete") - (a.status === "complete"));
}
async function canvas(path, pages = 1) {
  const tabs = await lmsTabs();
  if (!tabs.length) throw new Error("NO_LMS");
  let lastErr = "NO_LMS";
  for (const t of tabs) {
    try {
      const [res] = await chrome.scripting.executeScript({
        target: { tabId: t.id },
        args: [path, pages],
        func: async (path, pages) => {
          let url = path, all = [];
          for (let p = 0; url && p < pages; p++) {
            const r = await fetch(url, { credentials: "include", headers: { Accept: "application/json" } });
            if (!r.ok) return { ok: false, status: r.status };
            const j = JSON.parse((await r.text()).replace(/^while\(1\);/, ""));
            if (!Array.isArray(j)) return { ok: true, data: j };
            all = all.concat(j);
            url = (r.headers.get("link") || "").match(/<([^>]+)>;\s*rel="next"/)?.[1];
          }
          return { ok: true, data: all };
        },
      });
      const r = res?.result;
      if (r?.ok) return r.data;
      lastErr = r?.status === 401 ? "LOGIN" : "LMS 응답 오류 " + (r?.status ?? "");
    } catch (e) {
      lastErr = "LMS 탭에 접근하지 못했어요: " + e.message;
    }
  }
  throw new Error(lastErr);
}
function lmsError(e) {
  if (e.message === "NO_LMS") return emptyCard("book", "고려대 LMS 탭이 열려 있어야 과제와 과목을 읽을 수 있어요.", `<button class="primary" data-open-lms>${ic("link")}LMS 열기</button>`);
  if (e.message === "LOGIN") return emptyCard("alert", "LMS에 로그인한 뒤 새로고침해 주세요.", `<button class="primary" data-open-lms>${ic("link")}LMS 열기</button>`);
  return emptyCard("alert", esc(e.message), "");
}
const emptyCard = (icon, text, action) => `<div class="card empty"><div class="art">${ic(icon)}</div><div>${text}</div>${action ? `<div class="actions" style="justify-content:center">${action}</div>` : ""}</div>`;
document.addEventListener("click", (e) => { if (e.target.closest("[data-open-lms]")) chrome.tabs.create({ url: LMS }); });

// 과제·마감 (planner) — 홈·일정 공용, 로컬 앱 일정에도 반영
async function fetchTodos() {
  const courses = await getCourses();
  const cname = Object.fromEntries(courses.map((c) => [c.id, cleanName(c.name)]));
  const start = new Date(Date.now() - 60 * 864e5).toISOString(), end = new Date(Date.now() + 180 * 864e5).toISOString();
  const raw = await canvas(`/api/v1/planner/items?start_date=${start}&end_date=${end}&per_page=100`, 5);
  const items = raw.filter((x) => x.plannable_type !== "announcement").map((x) => {
    const due = x.plannable?.due_at || x.plannable?.todo_date || x.plannable_date;
    return {
      id: `${x.plannable_type}:${x.plannable_id}`, type: x.plannable_type, title: x.plannable?.title || "(제목 없음)",
      course: cname[x.course_id] || cleanName(x.context_name) || "", due_ts: due ? Date.parse(due) / 1000 : null,
      url: x.html_url ? new URL(x.html_url, LMS).href : null, submitted: !!x.submissions?.submitted,
      missing: !!x.submissions?.missing, late: !!x.submissions?.late,
    };
  });
  api("/api/schedule", "POST", { school: "고려대학교", courses: courses.map((c) => ({ id: c.id, name: cname[c.id] })), items });
  chrome.storage.local.set({ lastSync: Date.now() });
  syncNotices(courses, cname).catch(() => {});  // 받은 메시지·공지는 뒤에서 (일정 표시를 늦추지 않게)
  return { courses, items };
}

// 받은 메시지·과목 공지 → 로컬 앱 (앱이 한 줄 요약 + 글 속 날짜를 일정에).
// 설정: ntcAuto(자동 가져오기, 기본 꺼짐), ntcEvery(분), ntcDays(며칠 전 것까지)
const htmlText = (h) => new DOMParser().parseFromString(h || "", "text/html").body.textContent.replace(/\s+\n/g, "\n").trim();
async function syncNotices(courses, cname, force = false, full = false) {
  // 보통: 프로그램이 이미 가진 글(메시지는 답장 수까지 같은 것)은 건너뛰고 새로 생기거나 바뀐 것만 보내요
  // full(설정의 '전체 갱신'): 기간 안의 글을 전부 다시 가져와서 AI가 처음부터 다시 정리해요
  const { lastNotices = 0 } = await chrome.storage.local.get("lastNotices");
  const cfg = await chrome.storage.sync.get({ ntcAuto: false, ntcEvery: 60, ntcDays: 30 });
  if (!force && (!cfg.ntcAuto || Date.now() - lastNotices < cfg.ntcEvery * 60e3)) return { sent: 0, skipped: 0 };
  const cutoff = Date.now() - cfg.ntcDays * 864e5;  // 이 날짜보다 오래된 메시지·게시물은 안 가져와요
  const since = new Date(cutoff).toISOString();
  let have = { ids: [], board: {} };
  if (!full) { const k = await api("/api/lms/notices/known"); if (k?.ok) have = k.data; }
  const ids = new Set(have.ids || []), boardHave = have.board || {};
  const out = [];
  let skipped = 0;
  try {
    const codes = courses.map((c) => `context_codes[]=course_${c.id}`).join("&");
    const ann = await canvas(`/api/v1/announcements?${codes}&start_date=${since}&per_page=50`, 10);
    for (const a of ann) {
      if (ids.has(`ann:${a.id}`)) { skipped++; continue; }
      const cid = +(a.context_code || "").replace("course_", "");
      out.push({ id: `ann:${a.id}`, kind: "announcement", course: cname[cid] || "", title: a.title || "",
        body: htmlText(a.message).slice(0, 4000), date: Date.parse(a.posted_at || a.created_at) / 1000, url: a.html_url || null });
    }
  } catch {}
  try {
    const convs = await canvas(`/api/v1/conversations?scope=inbox&per_page=50`, 10);
    for (const c of convs.filter((c) => Date.parse(c.last_message_at) >= cutoff)) {
      const id = `msg:${c.id}:${c.message_count || 0}`;
      if (ids.has(id)) { skipped++; continue; }  // 답장이 안 늘었으면 그대로
      let body = c.last_message || "";
      try {  // 미리보기 말고 전체 내용 (읽음 표시는 바꾸지 않아요)
        const fullc = await canvas(`/api/v1/conversations/${c.id}?auto_mark_as_read=false`);
        body = (fullc.messages || []).map((m) => m.body).reverse().join("\n---\n") || body;
      } catch {}
      out.push({ id, kind: "message", course: c.context_name || "", title: c.subject || "(제목 없음)",
        body: body.slice(0, 4000), date: Date.parse(c.last_message_at) / 1000, url: `${LMS}/conversations#filter=type=inbox` });
    }
  } catch {}
  try {  // 전체게시물 (모든 과목 공지): 쪽마다 읽어요 (이미 가진 글만 있는 쪽이 나오면 멈춰요)
    const known = full ? [] : Object.keys(boardHave).filter((k) => boardHave[k]);
    const rows = await send({ type: "scrapeBoard", cutoff, known });
    for (const r of rows || []) {
      const ts = Date.parse((r.date || "").replace(" ", "T") + ":00+09:00") / 1000;
      if (ts && ts * 1000 < cutoff) continue;
      if (!full && boardHave[`${r.title}|${ts}`]) { skipped++; continue; }
      // 글 본문: 실제 글 주소를 알면 LMS에서 읽어요 (지난 학기·아직 안 열린 과목은 LMS가 막아서 제목만)
      let body = "", locked = false;
      const m = (r.url || "").match(/\/courses\/(\d+)\/discussion_topics\/(\d+)/);
      if (m) {
        try { body = htmlText((await canvas(`/api/v1/courses/${m[1]}/discussion_topics/${m[2]}`)).message).slice(0, 4000); }
        catch { locked = true; }
      }
      out.push({ id: `board:${r.no || r.date}:${r.title}`.slice(0, 120), kind: "announcement", course: cleanName(r.course || ""),
        title: r.title || "", body: body || `${r.title || ""} (작성: ${r.author || ""}, ${r.date || ""})`, locked,
        date: ts || null, url: r.url || `${LMS}/accounts/1/external_tools/10?launch_type=global_navigation` });
    }
  } catch {}
  const res = out.length ? await api("/api/lms/notices", "POST", { items: out, redo: full }) : { ok: true };
  if (res?.ok) await chrome.storage.local.set({ lastNotices: Date.now() });  // 보낸 뒤에만 '가져옴'으로 (실패하면 다음에 다시)
  return { sent: out.length, skipped };
}
const typeName = { assignment: "과제", quiz: "퀴즈", discussion_topic: "토론", calendar_event: "일정", wiki_page: "페이지", planner_note: "메모" };
function dueTag(it) {
  if (it.submitted) return `<span class="tag ok">제출함</span>`;
  if (!it.due_ts) return `<span class="tag">마감 없음</span>`;
  const ms = it.due_ts * 1000 - Date.now(), d = new Date(it.due_ts * 1000);
  if (ms < 0) return `<span class="tag">마감 지남</span>`;
  if (new Date().toDateString() === d.toDateString()) return `<span class="tag warn">오늘 ${d.toTimeString().slice(0, 5)}</span>`;
  return `<span class="tag ${ms < 3 * 864e5 ? "warn" : ""}">D-${Math.ceil(ms / 864e5)}</span>`;
}
const dueText = (ts) => new Date(ts * 1000).toLocaleString("ko-KR", { month: "short", day: "numeric", weekday: "short", hour: "2-digit", minute: "2-digit" });
const todoItem = (it) => `<div class="item"><div class="grow"><div class="title wrap">${esc(it.title)}</div>
  <div class="muted">${typeName[it.type] || "항목"} · ${esc(it.course)}${it.due_ts ? " · " + dueText(it.due_ts) : ""}${it.missing ? " · 미제출" : ""}${it.late ? " · 지각" : ""}</div></div>
  <div style="text-align:right">${dueTag(it)}${it.url ? `<div><a href="${esc(it.url)}" target="_blank" class="muted">LMS에서 열기</a></div>` : ""}</div></div>`;

// ---------- 지금 보는 강의 (LMS 플레이어 또는 유튜브) ----------
async function currentLecture() {
  const [t] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!t?.url) return { tab: t };
  if (/youtube\.com\/(watch|shorts)/.test(t.url)) return { tab: t, kind: "youtube", url: t.url, title: t.title.replace(/ - YouTube$/, "") };
  if (t.url.startsWith(LMS)) {
    let contentId = null;
    try {
      const res = await chrome.scripting.executeScript({
        target: { tabId: t.id, allFrames: true },
        func: () => (location.host === "kucom.korea.ac.kr" ? location.pathname.match(/\/em\/([0-9a-f]{10,})/)?.[1] : null),
      });
      contentId = res.map((r) => r.result).find(Boolean) || null;
    } catch {}
    return { tab: t, kind: "lms", contentId, title: t.title.split(":")[0].trim() };
  }
  return { tab: t };
}

async function renderNow(box) {
  const cur = await currentLecture();
  if (!cur.kind || (cur.kind === "lms" && !cur.contentId)) {
    box.innerHTML = `<div class="card wash now"><div class="badge-ic">${ic("play")}</div><div class="grow">
      <div class="title">지금 보는 강의가 없어요</div><div class="muted">${cur.kind === "lms" ? "LMS 강의 페이지를 열면 영상을 감지해요. 재생 버튼을 눌러야 나타나는 강의도 있어요." : "고려대 LMS 강의나 유튜브 영상을 열면 여기서 바로 받아쓸 수 있어요."}</div></div></div>`;
    return;
  }
  const lookupUrl = cur.kind === "lms" ? `https://kucom.korea.ac.kr/em/${cur.contentId}` : cur.url;
  const r = await api(`/api/lookup?url=${encodeURIComponent(lookupUrl)}`);
  const L = r?.ok ? r.data.lecture : null;
  const len = fmtMin(r?.data?.duration || L?.duration);
  let sub, actions, progress = null;
  if (!r?.ok) { sub = `<span class="warn-text">로컬 강의노트 프로그램이 꺼져 있어요. 바탕화면에서 켜 주세요.</span>`; actions = ""; }
  else if (!L) { sub = [len, "이 컴퓨터에서 받아써요"].filter(Boolean).join(" · "); actions = `<button class="primary" data-act="start">${ic("pen")}전사</button>${cur.kind === "youtube" ? `<button data-act="record">${ic("play")}재생하며 받아쓰기</button>` : ""}`; }
  else if (L.status === "완료") { sub = `전사 완료 · ${new Date(L.created * 1000).toLocaleDateString("ko-KR")}`; actions = `<button class="primary" data-act="open">결과 보기</button><button data-act="restart">${ic("refresh")}다시</button>`; }
  else if (L.status === "실패") { sub = `<span class="warn-text">전사하지 못했어요: ${esc((L.error || "").slice(0, 80))}</span>`; actions = `<button class="primary" data-act="restart">다시 시도</button>${cur.kind === "youtube" ? `<button data-act="record">재생하며 받아쓰기</button>` : ""}`; }
  else { sub = L.status === "대기 중" ? "순서를 기다리는 중" : `${esc(L.status)}${L.progress != null ? ` · ${L.progress}%` : ""} · 탭을 닫아도 계속돼요`; progress = L.progress ?? null; actions = `<button data-act="open">사이트에서 보기</button>`; }
  box.innerHTML = `<div class="eyebrow">지금 보는 강의</div><div class="card now"><div class="badge-ic">${ic(cur.kind === "youtube" ? "play" : "book")}</div><div class="grow">
    <div class="title">${esc(L?.title || cur.title)}</div><div class="muted">${sub}</div>
    ${progress != null ? `<div class="progress"><i style="width:${progress}%"></i></div>` : ""}
    <div class="actions">${actions}</div></div></div>`;
  box.querySelectorAll("[data-act]").forEach((b) => (b.onclick = async () => {
    const act = b.dataset.act;
    const { language, speed } = await chrome.storage.sync.get({ language: "", speed: "2" });
    if (act === "open") return openInApp(`/?open=${L.id}`);
    b.disabled = true;
    if (act === "record") {
      const res = await send({ type: "recordStart", tabId: cur.tab.id, speed: +speed, language });
      if (!res?.ok) { b.disabled = false; return alert(res?.error || "녹음을 시작하지 못했어요"); }
    } else if (cur.kind === "lms") {
      await api("/api/lectures/lms", "POST", { host: "kucom.korea.ac.kr", content_id: cur.contentId, title: cur.title, language, force: act === "restart", page_url: cur.tab.url });
    } else {
      await api("/api/lectures/url", "POST", { url: cur.url, title: cur.title, language, force: act === "restart" });
    }
    renderNow(box);
  }));
  clearTimeout(renderNow.t);
  if (L && !["완료", "실패"].includes(L.status)) renderNow.t = setTimeout(() => tab === "home" && renderNow(box), 3000);
}

// ---------- 홈 ----------
// ---------- 자동 재생 상태 ----------
const fmtClock = (s) => { s = Math.floor(s || 0); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
async function drawAutoplay() {
  const box = $("#ap");
  if (!box) return;
  const { autoplay: ap } = await chrome.storage.local.get("autoplay");
  if (!ap) { box.innerHTML = ""; return; }
  const it = ap.items[Math.min(ap.i, ap.items.length - 1)];
  const pct = ap.dur ? Math.min(100, Math.round((ap.t / ap.dur) * 100)) : null;
  box.innerHTML = `<div class="card"><div class="now"><div class="badge-ic">${ic("play")}</div><div class="grow">
    <div class="eyebrow">${ap.done ? "자동 재생 끝" : `자동 재생 중 · ${ap.i + 1}/${ap.items.length}`}</div>
    <div class="title wrap">${esc(ap.done ? `${ap.items.length}개 강의를 모두 재생했어요` : it.title)}</div>
    ${!ap.done ? `<div class="muted">${ap.dur ? `${fmtClock(ap.t)} / ${fmtClock(ap.dur)}` : "플레이어 여는 중…"}</div>
      <div class="progress"><i style="width:${pct ?? 0}%"></i></div>` : ""}
    <div class="actions">${ap.done ? `<button id="apx">닫기</button>` : `<button id="aptab">${ic("play")}재생 탭 보기</button><button id="apn">다음 강의</button><button id="apx">멈춤</button>`}</div>
  </div></div></div>`;
  $("#apx").onclick = () => send({ type: "autoplayStop" });
  if ($("#apn")) $("#apn").onclick = () => send({ type: "autoplaySkip" });
  if ($("#aptab")) $("#aptab").onclick = () => chrome.tabs.update(ap.tabId, { active: true }).catch(() => {});
}
chrome.storage.onChanged.addListener((ch, area) => { if (area === "local" && "autoplay" in ch) drawAutoplay(); });

async function renderHome() {
  $("#main").innerHTML = `<div id="ap"></div><div id="now"><div class="card wash"><span class="spin"></span></div></div>
    <h2>다가오는 마감</h2><div id="due"><div class="card wash"><span class="spin"></span> LMS에서 불러오는 중</div></div>
    <h2>강의 도구</h2><div class="card">
      <div class="tool" data-go="courses">${ic("layers")}<div class="grow"><div class="t">녹화 강의 일괄 받아쓰기 · 자동 재생</div><div class="muted">과목을 골라 여러 강의를 한 번에 보내거나 순서대로 재생해요</div></div></div>
      <div class="tool" data-app="/#review">${ic("repeat")}<div class="grow"><div class="t">오늘 복습 <span class="tag" id="due-n" hidden></span></div><div class="muted">헷갈린 개념과 틀린 문제부터 간격 반복</div></div></div>
      <div class="tool" data-app="/">${ic("book")}<div class="grow"><div class="t">강의노트 열기</div><div class="muted">요약 · 개념 · 퀴즈 · 마인드맵 · 시험지</div></div></div>
    </div>
    <form class="search" id="sf"><input id="sq" placeholder="전 과목 강의 내용 검색 (예: 시험 범위)"><button>${ic("search")}</button></form>
    <h2>최근 강의</h2><div id="recent" class="card"><span class="spin"></span></div>`;
  renderNow($("#now"));
  drawAutoplay();
  document.querySelectorAll("[data-go]").forEach((el) => (el.onclick = () => document.querySelector(`.tabbar [data-tab="${el.dataset.go}"]`).click()));
  document.querySelectorAll("[data-app]").forEach((el) => (el.onclick = () => openInApp(el.dataset.app)));
  $("#sf").onsubmit = (e) => { e.preventDefault(); const q = $("#sq").value.trim(); if (q) openInApp(`/?q=${encodeURIComponent(q)}`); };
  api("/api/review/today").then((r) => { if (r?.ok) { const n = r.data.due.length + r.data.new.length; if (n) { $("#due-n").hidden = false; $("#due-n").textContent = n; } } });
  api("/api/lectures").then((r) => {
    if (!$("#recent")) return;
    if (!r?.ok) { $("#recent").innerHTML = `<div class="muted warn-text">로컬 서버가 꺼져 있어요</div>`; return; }
    const ls = r.data.sort((a, b) => b.created - a.created).slice(0, 5);
    $("#recent").innerHTML = ls.length ? `<div class="list">${ls.map((l) => `<div class="item" data-lid="${l.id}" style="cursor:pointer"><div class="grow"><div class="title">${esc(l.title)}</div>
      <div class="muted">${esc(l.course || "")}${l.duration ? " · " + fmtMin(l.duration) : ""}</div></div>
      ${l.status === "완료" ? `<span class="tag ok">완료</span>` : l.status === "실패" ? `<span class="tag warn">실패</span>` : `<span class="tag">${l.progress != null ? l.progress + "%" : "만드는 중"}</span>`}</div>`).join("")}</div>` : `<div class="muted">아직 받아쓴 강의가 없어요</div>`;
    document.querySelectorAll("[data-lid]").forEach((el) => (el.onclick = () => openInApp(`/?open=${el.dataset.lid}`)));
  });
  const drawDue = ({ items }) => {
    if (!$("#due")) return; // 그새 다른 탭으로 옮겼으면 그만
    const left = items.filter((x) => !x.submitted && x.due_ts && x.due_ts * 1000 > Date.now()).sort((a, b) => a.due_ts - b.due_ts).slice(0, 5);
    $("#due").innerHTML = left.length ? `<div class="card list">${left.map(todoItem).join("")}</div>` : emptyCard("check", "남은 과제가 없어요", "");
  };
  try { drawDue(await getTodos(drawDue)); } catch (e) { if ($("#due")) $("#due").innerHTML = lmsError(e); }
}

// ---------- 일정 (과제 필터·정렬) ----------
async function renderTodo() {
  const o = await chrome.storage.local.get({ tPeriod: "all", tSort: "due", tShow: "left" });
  $("#main").innerHTML = `<h2>할 일 · 일정</h2>
    <div class="card wash"><div class="row"><div class="grow muted">LMS 메시지함·전체게시물을 AI가 읽고 한 줄 요약 + 날짜는 일정에 넣어요 (기간·자동 여부는 설정에서)</div>
      <button id="ntc">${ic("refresh")}지금 가져오기</button></div><div class="muted" id="ntcs"></div></div>
    <div class="filters"><div class="seg"><button data-show="left">남은 과제</button><button data-show="all">전체</button></div>
      <select id="period"><option value="all">전체 기간</option><option value="today">오늘</option><option value="week">이번 주</option><option value="24h">24시간 이내</option><option value="7d">7일 이내</option></select>
      <select id="sort"><option value="due">마감 빠른 순</option><option value="due-desc">마감 늦은 순</option><option value="lms">LMS 순서</option></select></div>
    <div id="list"><div class="card wash"><span class="spin"></span> 불러오는 중</div></div>`;
  $("#ntc").onclick = async () => {
    $("#ntc").disabled = true;
    $("#ntcs").innerHTML = `<span class="spin"></span> LMS에서 메시지·게시물 가져오는 중 (전체게시물은 뒤에서 잠깐 열어요)`;
    try {
      const courses = await getCourses();
      const { sent, skipped } = await syncNotices(courses, Object.fromEntries(courses.map((c) => [c.id, cleanName(c.name)])), true);
      $("#ntcs").textContent = sent
        ? `새로 생기거나 바뀐 글 ${sent}개를 보냈어요${skipped ? ` (이미 정리한 ${skipped}개는 건너뜀)` : ""}. 프로그램이 바로 AI로 정리해요 (끝나면 자동으로 바뀌어요). 일정·과제 화면의 '공지·메시지 요약'에서 글을 누르면 자세히 볼 수 있어요.`
        : skipped ? `새 글이 없어요 (이미 정리한 ${skipped}개). 모두 다시 정리하려면 설정 → '전체 갱신'.` : "가져온 게 없어요 (LMS에 로그인돼 있는지 확인해 주세요)";
    } catch (e) { $("#ntcs").textContent = "가져오지 못했어요: " + e.message; }
    $("#ntc").disabled = false;
  };
  document.querySelectorAll("[data-show]").forEach((b) => { b.classList.toggle("on", b.dataset.show === o.tShow); b.onclick = () => { chrome.storage.local.set({ tShow: b.dataset.show }); renderTodo(); }; });
  $("#period").value = o.tPeriod; $("#sort").value = o.tSort;
  $("#period").onchange = () => { chrome.storage.local.set({ tPeriod: $("#period").value }); renderTodo(); };
  $("#sort").onchange = () => { chrome.storage.local.set({ tSort: $("#sort").value }); renderTodo(); };
  const draw = ({ items }) => { if ($("#list") && tab === "todo") drawTodoList(items, o); };
  try { draw(await getTodos(draw)); } catch (e) { if ($("#list")) $("#list").innerHTML = lmsError(e); }
}
function drawTodoList(items, o) {
  const now = Date.now(), endToday = new Date().setHours(23, 59, 59, 999);
  const weekEnd = (() => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + 7 - ((d.getDay() + 6) % 7)); return d.getTime(); })();
  const due = (x) => (x.due_ts ? x.due_ts * 1000 : null);
  const inP = (x) => o.tPeriod === "all" || (due(x) && due(x) >= now && ({ today: due(x) <= endToday, week: due(x) < weekEnd, "24h": due(x) - now <= 864e5, "7d": due(x) - now <= 7 * 864e5 }[o.tPeriod]));
  let list = items.filter((x) => (o.tShow === "all" || !x.submitted) && inP(x) && ["assignment", "quiz", "discussion_topic", "calendar_event"].includes(x.type));
  if (o.tSort !== "lms") list.sort((a, b) => ((due(a) ?? 9e15) - (due(b) ?? 9e15)) * (o.tSort === "due-desc" ? -1 : 1));
  $("#list").innerHTML = list.length ? `<div class="muted" style="margin:0 2px 6px">${list.length}개</div><div class="card list">${list.map(todoItem).join("")}</div>` : emptyCard("check", "해당하는 과제가 없어요", "");
}

// ---------- 내 과목 ----------
async function renderCourses() {
  $("#main").innerHTML = `<h2>내 과목</h2><div id="cl"><div class="card wash"><span class="spin"></span> 불러오는 중</div></div>`;
  let courses;
  try { courses = await getCourses(); } catch (e) { $("#cl").innerHTML = lmsError(e); return; }
  if (!$("#cl")) return;
  $("#cl").innerHTML = `<div class="search" style="margin-bottom:10px"><input id="cq" placeholder="과목 이름 검색"></div>` +
    courses.map((c) => `<div class="card hover course" data-id="${c.id}" data-name="${esc(cleanName(c.name))}"><div class="title">${esc(cleanName(c.name))}</div><div class="muted">${esc(c.course_code || "")}</div></div>`).join("");
  $("#cq").oninput = () => document.querySelectorAll(".course").forEach((el) => (el.hidden = !el.dataset.name.toLowerCase().includes($("#cq").value.toLowerCase())));
  document.querySelectorAll(".course").forEach((el) => (el.onclick = () => renderCourse(el.dataset.id, el.dataset.name)));
}

async function renderCourse(id, name) {
  $("#main").innerHTML = `<button id="back">${ic("left")}내 과목</button><h2>${esc(name)}</h2><div id="cd"><div class="card wash"><span class="spin"></span> 모듈 불러오는 중</div></div>`;
  $("#back").onclick = renderCourses;
  let modules;
  try { modules = await swr("mod:" + id, TTL.modules, () => canvas(`/api/v1/courses/${id}/modules?include[]=items&per_page=50`, 4)); } catch (e) { $("#cd").innerHTML = lmsError(e); return; }
  if (!$("#cd")) return;
  const lectures = [], files = [];
  for (const m of modules) for (const it of m.items || []) {
    if (it.type === "ExternalTool" && /lecture_attendance|commons|kucom/.test((it.external_url || "") + (it.url || ""))) lectures.push({ ...it, module: m.name });
    if (it.type === "File") files.push({ ...it, module: m.name });
  }
  const mods = [...new Set(files.map((f) => f.module))];
  $("#cd").innerHTML = `<div class="eyebrow">녹화 강의 ${lectures.length}</div>
    ${lectures.length ? `<div class="card"><div class="row" style="margin-bottom:6px"><button id="lall">전체 선택</button><button class="primary" id="lgo">${ic("pen")}선택 강의 받아쓰기</button><button id="lplay">${ic("play")}자동 재생</button></div>
      <div class="muted">받아쓰기: 강의 페이지를 뒤에서 열어 영상을 찾아 이 컴퓨터로 보내요 (재생 안 함).<br>
      자동 재생: 체크한 순서대로 새 탭에서 하나씩 재생하고, 끝나면 다음 강의로 넘어가요. 다른 탭으로 가도 멈추지 않아요.</div>
      <div class="list">${lectures.map((l, i) => `<div class="item"><input type="checkbox" data-l="${i}"><div class="grow"><div class="title wrap">${esc(l.title)}</div>
        <div class="muted">${esc(l.module)}</div><div class="muted" id="ls${i}"></div></div><a href="${esc(l.html_url)}" target="_blank" class="muted">열기</a></div>`).join("")}</div></div>`
      : emptyCard("play", "모듈에서 녹화 강의를 찾지 못했어요", "")}
    <div class="eyebrow" style="margin-top:16px">강의 자료 ${files.length}</div>
    ${files.length ? `<div class="card"><div class="row" style="margin-bottom:6px"><select id="mod"><option value="">전체 모듈</option>${mods.map((m) => `<option>${esc(m)}</option>`).join("")}</select>
      <button id="fall">전체 선택</button><button class="primary" id="fgo">${ic("download")}선택 다운로드</button></div>
      <div class="muted">다운로드/로컬강의노트/${esc(name)}/ 에 모듈별로 저장해요.</div>
      <div class="list">${files.map((f, i) => `<div class="item file" data-mod="${esc(f.module)}"><input type="checkbox" data-f="${i}"><div class="grow"><div class="title wrap">${ic("file")} ${esc(f.title)}</div>
        <div class="muted">${esc(f.module)}</div></div><span class="muted" id="fs${i}"></span></div>`).join("")}</div></div>`
      : emptyCard("file", "모듈에 올라온 파일이 없어요", "")}`;
  if (lectures.length) {
    $("#lall").onclick = () => document.querySelectorAll("[data-l]").forEach((c) => (c.checked = true));
    // 체크한 순서 기억 (자동 재생은 체크한 순서대로)
    const order = [];
    document.querySelectorAll("[data-l]").forEach((c) => (c.onchange = () => {
      const i = +c.dataset.l, k = order.indexOf(i);
      if (c.checked && k < 0) order.push(i);
      if (!c.checked && k >= 0) order.splice(k, 1);
    }));
    $("#lplay").onclick = async () => {
      const checked = [...document.querySelectorAll("[data-l]:checked")].map((c) => +c.dataset.l);
      const pick = [...order.filter((i) => checked.includes(i)), ...checked.filter((i) => !order.includes(i))];
      if (!pick.length) return alert("재생할 강의를 체크해 주세요");
      await send({ type: "autoplayStart", items: pick.map((i) => ({ url: lectures[i].html_url, title: lectures[i].title })) });
      document.querySelector('.tabbar [data-tab="home"]').click();
    };
    $("#lgo").onclick = async () => {
      const pick = [...document.querySelectorAll("[data-l]:checked")].map((c) => +c.dataset.l);
      if (!pick.length) return;
      $("#lgo").disabled = true;
      for (const i of pick) {
        $("#ls" + i).innerHTML = `<span class="spin"></span> 영상 찾는 중`;
        const r = await send({ type: "bulkOne", url: lectures[i].html_url, title: lectures[i].title, course: name });
        $("#ls" + i).innerHTML = r?.ok ? (r.duplicate ? "이미 보낸 강의예요" : "보냈어요 · 이 컴퓨터에서 처리 중") : `<span class="warn-text">${esc(r?.error || "실패")}</span>`;
      }
      $("#lgo").disabled = false;
    };
  }
  if (files.length) {
    $("#mod").onchange = () => document.querySelectorAll(".file").forEach((el) => (el.hidden = !!$("#mod").value && el.dataset.mod !== $("#mod").value));
    $("#fall").onclick = () => document.querySelectorAll(".file:not([hidden]) [data-f]").forEach((c) => (c.checked = true));
    $("#fgo").onclick = async () => {
      for (const c of document.querySelectorAll("[data-f]:checked")) {
        const i = +c.dataset.f, f = files[i];
        try {
          const meta = await canvas(`/api/v1/courses/${id}/files/${f.content_id}`);
          const r = await send({ type: "download", url: meta.url, filename: `로컬강의노트/${name}/${f.module}/${meta.display_name || f.title}` });
          $("#fs" + i).textContent = r?.ok ? "요청됨" : "확인 필요";
        } catch { $("#fs" + i).textContent = "확인 필요"; }
      }
    };
  }
}

// ---------- 설정 ----------
async function renderSettings() {
  const s = await chrome.storage.sync.get({ notify: true, notifyD3: true, notifyD1: true, notify3h: true, speed: "2", language: "", popup_lms: true, popup_youtube: true,
    ntcAuto: false, ntcEvery: "60", ntcDays: "30" });
  const serverCard = (health) => health?.ok
      ? `<div class="row">${ic("check")}<div class="grow"><div class="title">연결됨</div><div class="muted">LLM: ${health.data.llm.ok ? esc(health.data.llm.configured) : "<span class='warn-text'>LLM 서버 꺼짐 — 강의노트 설정에서 확인하세요</span>"}</div></div></div>`
      : `<div class="row">${ic("alert")}<div class="grow"><div class="title warn-text">꺼져 있어요</div><div class="muted">바탕화면의 로컬 강의노트 프로그램을 켜 주세요.</div></div></div>`;
  $("#main").innerHTML = `<h2>설정</h2>
    <div class="eyebrow">로컬 서버</div><div class="card"><div id="srv"><span class="spin"></span> 확인 중</div>
      <div class="actions"><button data-app="/#settings">${ic("settings")}LLM·받아쓰기 설정 열기</button></div></div>
    <div class="eyebrow">영상 위 버튼</div><div class="card">
      <label class="chk"><input type="checkbox" id="popup_lms">LMS 강의에서 오른쪽 아래 버튼 보이기</label>
      <label class="chk"><input type="checkbox" id="popup_youtube">유튜브에서 오른쪽 아래 버튼 보이기</label>
      <div class="muted">꺼도 이 사이드 패널에서는 지금 보는 강의를 그대로 받아쓸 수 있어요.</div></div>
    <div class="eyebrow">LMS 메시지함·전체게시물 요약</div><div class="card">
      <div class="row" style="margin-bottom:8px"><span class="grow">가져올 기간</span><select id="ntcDays"><option value="7">최근 7일</option><option value="14">최근 14일</option><option value="30">최근 30일</option><option value="60">최근 60일</option><option value="90">최근 90일</option><option value="180">최근 180일</option><option value="365">최근 1년</option></select></div>
      <label class="chk"><input type="checkbox" id="ntcAuto">자동으로 가져오기</label>
      <div class="row" style="margin:4px 0 6px"><span class="grow muted">자동으로 가져오는 간격</span><select id="ntcEvery"><option value="30">30분마다</option><option value="60">1시간마다</option><option value="180">3시간마다</option><option value="720">12시간마다</option><option value="1440">하루에 한 번</option></select></div>
      <div class="muted">켜면 사이드 패널(홈·일정)을 열 때 간격이 지났으면 가져와요. 끄면 일정 화면의 '지금 가져오기'를 눌렀을 때만. 가져온 글은 이 컴퓨터의 AI가 한 줄로 요약하고 날짜는 일정에 넣어요. 평소에는 새로 생기거나 바뀐 글만 가져와요.</div>
      <div class="actions"><button id="ntcFull">${ic("refresh")}전체 갱신</button></div>
      <div class="muted" id="ntcFulls">기간 안의 글을 전부 다시 가져오고 AI가 처음부터 다시 정리해요 (오래 걸려요).</div></div>
    <div class="eyebrow">마감 알림</div><div class="card">
      <label class="chk"><input type="checkbox" id="notify">알림 켜기</label>
      <div class="row"><label class="chk"><input type="checkbox" id="notifyD3">3일 전</label><label class="chk"><input type="checkbox" id="notifyD1">1일 전</label><label class="chk"><input type="checkbox" id="notify3h">3시간 전</label></div>
      <div class="muted">로컬 앱에 동기화된 마감을 크롬 알림으로 알려줘요. 외부로 보내지 않아요.</div>
      <div class="actions"><button id="test">${ic("bell")}알림 테스트</button></div></div>
    <div class="eyebrow">받아쓰기</div><div class="card">
      <div class="row" style="margin-bottom:8px"><span class="grow">언어</span><select id="language"><option value="">자동</option><option value="ko">한국어</option><option value="en">영어</option><option value="ja">일본어</option><option value="zh">중국어</option></select></div>
      <div class="row"><span class="grow">비공개 유튜브 재생 속도</span><select id="speed"><option value="1">1배속 (원본 품질)</option><option value="2">2배속 (추천)</option><option value="4">4배속 (빠름)</option></select></div>
      <div class="muted" style="margin-top:6px">단축키 Alt+Shift+L — 지금 탭의 강의 받아쓰기</div></div>
    <div class="eyebrow">확장 데이터</div><div class="card"><div class="muted">버튼 위치·설정·알림 기록을 지워요. 강의노트는 지우지 않아요.</div>
      <div class="actions"><button id="clear">${ic("x")}확장 데이터 지우기</button></div></div>`;
  for (const k of ["notify", "notifyD3", "notifyD1", "notify3h", "popup_lms", "popup_youtube", "ntcAuto"]) { $("#" + k).checked = s[k]; $("#" + k).onchange = () => chrome.storage.sync.set({ [k]: $("#" + k).checked }); }
  $("#ntcFull").onclick = async () => {
    $("#ntcFull").disabled = true;
    $("#ntcFulls").innerHTML = `<span class="spin"></span> 기간 안의 메시지·게시물을 전부 가져오는 중`;
    try {
      const courses = await getCourses();
      const { sent } = await syncNotices(courses, Object.fromEntries(courses.map((c) => [c.id, cleanName(c.name)])), true, true);
      $("#ntcFulls").textContent = sent ? `${sent}개를 보냈어요. 프로그램이 모두 다시 정리해요.` : "가져온 게 없어요 (LMS에 로그인돼 있는지 확인해 주세요)";
    } catch (e) { $("#ntcFulls").textContent = "가져오지 못했어요: " + e.message; }
    $("#ntcFull").disabled = false;
  };
  for (const k of ["speed", "language", "ntcDays", "ntcEvery"]) { $("#" + k).value = s[k]; $("#" + k).onchange = () => chrome.storage.sync.set({ [k]: $("#" + k).value }); }
  api("/api/health").then((h) => $("#srv") && ($("#srv").innerHTML = serverCard(h)));
  $("#test").onclick = () => send({ type: "testNotify" });
  $("#clear").onclick = async () => { if (confirm("확장 데이터를 지울까요?")) { await chrome.storage.local.clear(); await chrome.storage.sync.clear(); renderSettings(); } };
  document.querySelectorAll("[data-app]").forEach((el) => (el.onclick = () => openInApp(el.dataset.app)));
}

// 탭 전환은 바로 그리고, 서버 상태 점은 따로(기다리지 않음) 갱신해요
function render() {
  ({ home: renderHome, courses: renderCourses, todo: renderTodo, settings: renderSettings })[tab]();
}
function checkServer() {
  api("/api/ping").then((h) => { $("#dot").className = "dot " + (h?.ok ? "ok" : "bad"); $("#conn").textContent = h?.ok ? "프로그램 연결됨" : "프로그램이 꺼져 있어요"; });
}
checkServer();
setInterval(checkServer, 30000);
// 탭을 바꾸거나 페이지가 바뀌면 "지금 보는 강의"를 다시 확인
chrome.tabs.onActivated.addListener(() => tab === "home" && $("#now") && renderNow($("#now")));
chrome.tabs.onUpdated.addListener((_id, info) => info.status === "complete" && tab === "home" && $("#now") && setTimeout(() => renderNow($("#now")), 1500));
render();
