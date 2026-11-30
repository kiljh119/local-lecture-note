// 서버 통신, 툴바 배지, 단축키, 비공개 유튜브 재생 녹음(offscreen)
const SERVER = "http://127.0.0.1:8765";

async function callApi(path, method = "GET", body) {
  try {
    const r = await fetch(SERVER + path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await r.json().catch(() => ({}));
    return r.ok ? { ok: true, data } : { ok: false, error: data.detail || r.statusText };
  } catch {
    return { ok: false, error: "로컬 강의노트 프로그램이 꺼져 있어요" };
  }
}

// ---- 강의노트 열기: 설치형 프로그램 창이 있으면 거기서, 없으면 새 탭 ----
async function openApp(path) {
  const r = await callApi("/api/app/show", "POST", { path });
  if (!r.ok || !r.data.handled) chrome.tabs.create({ url: SERVER + path });
}

// ---- 앱에 "확장 연결됨" 알리기 (앱의 크롬 확장 화면에 표시) ----
function hello() {
  callApi("/api/ext/hello", "POST", { version: chrome.runtime.getManifest().version, browser: navigator.userAgent.match(/(Edg|Chrome)\/[\d.]+/)?.[0] || "" });
}
chrome.runtime.onStartup.addListener(hello);
chrome.runtime.onInstalled.addListener(hello);
chrome.alarms.create("hello", { periodInMinutes: 5 });
chrome.alarms.onAlarm.addListener((a) => a.name === "hello" && hello());
hello();

// ---- 툴바 배지: 진행률 %, REC, ✓, ! ----
function badge(tabId, text, color) {
  chrome.action.setBadgeText({ tabId, text });
  if (color) chrome.action.setBadgeBackgroundColor({ tabId, color });
}
function badgeFor(tabId, L) {
  if (recording?.tabId === tabId) return;
  if (!L) return badge(tabId, "");
  if (L.status === "완료") { badge(tabId, "✓", "#2f6f5e"); setTimeout(() => badge(tabId, ""), 60000); }
  else if (L.status === "실패") badge(tabId, "!", "#b4532a");
  else badge(tabId, L.progress != null ? `${L.progress}%` : "…", "#2f6f5e");
}

const detected = {}; // tabId → 감지된 강의
let recording = null; // { tabId, speed, title, url }

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  const tabId = sender.tab?.id;
  switch (m.type) {
    case "api": callApi(m.path, m.method, m.body).then(reply); return true;
    case "openApp": openApp(m.path || (m.lectureId ? `/?open=${m.lectureId}` : m.hash ? `/#${m.hash}` : "/")); break;
    case "track": badgeFor(tabId, m.lecture); break;
    case "detected": detected[tabId] = m.item; waiters[tabId]?.(m.item); break;
    case "bulkOne": bulkOne(m).then(reply); return true;
    case "scrapeBoard": scrapeBoard(m.cutoff || 0, m.known || []).then(reply).catch(() => reply([])); return true;
    case "download":
      chrome.downloads.download({ url: m.url, filename: m.filename.replace(/[\\:*?"<>|]/g, "_"), conflictAction: "uniquify" },
        (id) => reply({ ok: !!id && !chrome.runtime.lastError }));
      return true;
    case "hello": hello(); break;
    case "testNotify": notify("test", "마감 알림 테스트", "이렇게 알려드려요. (D-1 · 과제 이름)"); break;
    case "recordStart": startRecording(m.tabId, m.speed, m.language).then(reply); return true;
    case "recordProgress": if (recording?.tabId === tabId) badge(tabId, "REC", "#c0392b"); break;
    case "recordPause": chrome.runtime.sendMessage({ target: "offscreen", type: "pause" }); break;
    case "recordResume": chrome.runtime.sendMessage({ target: "offscreen", type: "resume" }); break;
    case "recordStop": stopRecording(!!m.cancel); break;
    case "recordUploaded": onUploaded(m); break;
    case "recordState": reply({ recording }); break;
  }
});
chrome.tabs.onRemoved.addListener((id) => { delete detected[id]; if (recording?.tabId === id) stopRecording(true); });

// ---- 사이드 패널: 툴바 팝업에서 열 수 있게 ----
// 툴바 아이콘을 누르면 사이드 패널이 바로 열려요 (탭 소리 녹음 권한도 이때 함께 생겨요)
chrome.sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: true });

// ---- 녹화 강의 일괄 받아쓰기: 강의 페이지를 뒤에서 열어 플레이어 ID를 찾고 닫아요 ----
const waiters = {};
async function bulkOne({ url, title, course }) {
  const tab = await chrome.tabs.create({ url, active: false });
  try {
    const item = await new Promise((res, rej) => {
      waiters[tab.id] = res;
      setTimeout(() => rej(new Error("강의 영상을 찾지 못했어요 (30초)")), 30000);
    });
    const { language } = await chrome.storage.sync.get({ language: "" });
    const r = await callApi("/api/lectures/lms", "POST", {
      host: "kucom.korea.ac.kr", content_id: item.contentId, title, course_name: course, language, page_url: url,
    });
    return r.ok ? { ok: true, duplicate: !!r.data.duplicate } : r;
  } catch (e) {
    return { ok: false, error: e.message };
  } finally {
    delete waiters[tab.id];
    chrome.tabs.remove(tab.id).catch(() => {});
  }
}

// ---- 앱에서 LMS 강의 페이지 주소로 추가한 강의: 로그인된 이 브라우저가 대신 열어 영상 ID를 찾아 알려줘요 ----
let resolving = false;
async function resolvePending() {
  if (resolving) return;
  resolving = true;
  try {
    const r = await callApi("/api/ext/pending");
    if (r.ok && r.data.reload) { chrome.runtime.reload(); return; }  // 앱 업데이트 후 확장 새로 불러오기
    for (const it of (r.ok && r.data.items) || []) {
      const tab = await chrome.tabs.create({ url: it.url, active: false });
      try {
        const item = await new Promise((res, rej) => {
          waiters[tab.id] = res;
          setTimeout(() => rej(new Error("LMS 페이지에서 강의 영상을 찾지 못했어요 (30초). LMS에 로그인돼 있는지, 영상이 있는 강의 페이지인지 확인해 주세요.")), 30000);
        });
        await callApi(`/api/lectures/${it.lid}/resolve`, "POST", { content_id: item.contentId, title: (item.title || "").split(":")[0].trim() });
      } catch (e) {
        await callApi(`/api/lectures/${it.lid}/resolve`, "POST", { error: e.message });
      } finally {
        delete waiters[tab.id];
        chrome.tabs.remove(tab.id).catch(() => {});
      }
    }
  } finally {
    resolving = false;
  }
}
chrome.alarms.create("pending", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((a) => a.name === "pending" && resolvePending());
resolvePending();

// ---- 자동 재생: 고른 강의를 순서대로 한 탭에서 재생 (player.js가 끝났다고 알려주면 다음으로) ----
// 상태는 chrome.storage.local.autoplay = { tabId, items:[{url,title}], i, t, dur, startedAt, done }
async function apGet() { return (await chrome.storage.local.get("autoplay")).autoplay || null; }
async function apSet(v) { await chrome.storage.local.set({ autoplay: v }); }
async function apGo(ap) {
  const it = ap.items[ap.i];
  ap.t = 0; ap.dur = 0; ap.itemStarted = Date.now();
  await apSet(ap);
  await chrome.tabs.update(ap.tabId, { url: it.url });
}
async function apStart(items) {
  const tab = await chrome.tabs.create({ url: items[0].url, active: true });
  await apSet({ tabId: tab.id, items, i: 0, t: 0, dur: 0, startedAt: Date.now(), itemStarted: Date.now() });
}
async function apNext(reason) {
  const ap = await apGet();
  if (!ap || ap.done) return;
  ap.i += 1;
  if (ap.i >= ap.items.length) {
    ap.done = true;
    await apSet(ap);
    notify("autoplay", "자동 재생 끝", `${ap.items.length}개 강의를 모두 재생했어요.`);
    return;
  }
  await apGo(ap);
}
async function apStop() { await chrome.storage.local.remove("autoplay"); }
chrome.tabs.onRemoved.addListener(async (id) => { const ap = await apGet(); if (ap?.tabId === id) apStop(); });
// 영상이 20분 넘게 진행이 없으면(플레이어를 못 찾는 등) 다음 강의로
chrome.alarms.create("autoplayWatch", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener(async (a) => {
  if (a.name !== "autoplayWatch") return;
  const ap = await apGet();
  if (!ap || ap.done) return;
  const last = Math.max(ap.itemStarted || 0, ap.lastTick || 0);
  if (Date.now() - last > 20 * 60 * 1000) apNext("stalled");
});
chrome.runtime.onMessage.addListener((m, sender, reply) => {
  const tabId = sender.tab?.id;
  switch (m.type) {
    case "autoplayStart": apStart(m.items).then(() => reply({ ok: true })); return true;
    case "autoplayStop": apStop().then(() => reply({ ok: true })); return true;
    case "autoplaySkip": apNext("skip").then(() => reply({ ok: true })); return true;
    case "autoplayQuery": apGet().then((ap) => reply({ active: !!ap && !ap.done && ap.tabId === tabId })); return true;
    case "autoplayEnded": apGet().then((ap) => { if (ap?.tabId === tabId) apNext("ended"); }); break;
    case "autoplayProgress":
      apGet().then((ap) => { if (ap?.tabId === tabId) apSet({ ...ap, t: m.t, dur: m.dur, lastTick: Date.now() }); });
      break;
  }
});

// ---- LMS '전체게시물'(모든 과목 공지) 목록 읽기 ----
// 이 게시판은 별도 로그인 토큰으로만 API가 열려서, 토큰은 건드리지 않고 화면에 보이는 목록(과목·제목·날짜)을 읽어요
async function scrapeBoard(cutoff = 0, known = []) {
  const tab = await chrome.tabs.create({ url: "https://mylms.korea.ac.kr/accounts/1/external_tools/10?launch_type=global_navigation", active: false });
  try {
    for (let i = 0; i < 20; i++) {  // 최대 20초 기다리며 표가 그려졌는지 확인
      await new Promise((r) => setTimeout(r, 1000));
      // 쪽마다: 목록(과목·제목·작성자·날짜) + 글 실제 주소(제목을 누를 때 가려는 주소만 기록, 이동은 막아요) → 다음 쪽
      // 정한 기간(cutoff)보다 오래된 글이 나오면 멈춰요
      const [res] = await chrome.scripting.executeScript({
        target: { tabId: tab.id }, world: "MAIN", args: [cutoff, known],
        func: async (cutoff, known) => {
          const have = new Set(known);
          const doc = [...document.querySelectorAll("iframe")].map((f) => { try { return f.contentDocument; } catch (e) { return null; } })
            .find((d) => d && d.querySelector("table tbody tr"));
          if (!doc) return null;
          const wait = (ms) => new Promise((r) => setTimeout(r, ms));
          const ts = (s) => Date.parse(String(s || "").replace(" ", "T") + ":00+09:00") || 0;
          let last = null;
          const on = (e) => { last = e.destination.url; if (e.cancelable) e.preventDefault(); };
          if (window.navigation) navigation.addEventListener("navigate", on);
          const all = [], seen = new Set();
          try {
            for (let page = 1; page <= 30; page++) {
              const rows = [...doc.querySelectorAll("table tbody tr")];
              let old = false, fresh = 0;
              for (const tr of rows) {
                // 넓은 화면: 번호|제목|작성자|날짜|조회 칸 / 좁은 화면: 한 칸에 제목 + (작성자·날짜·조회) → 둘 다 읽어요
                const td = [...tr.children].map((c) => c.innerText.trim());
                const span = [...tr.querySelectorAll("span")].find((e) => {
                  const k = Object.keys(e).find((k) => k.startsWith("__reactProps"));
                  return k && e[k].onClick;
                }) || tr.querySelector("span");
                const parts = span ? [...span.children].map((c) => c.innerText.trim()).filter(Boolean) : [];
                const date = (tr.innerText.match(/\d{4}-\d{2}-\d{2} \d{2}:\d{2}/) || [""])[0];
                let author = td.length >= 4 ? td[2] : "";
                if (!author) {  // 좁은 화면: 날짜 바로 앞 글자가 작성자
                  const leaf = [...tr.querySelectorAll("span")].filter((e) => !e.children.length).map((e) => e.innerText.trim());
                  const di = leaf.indexOf(date);
                  author = di > 0 && !parts.includes(leaf[di - 1]) ? leaf[di - 1] : "";
                }
                const title = parts.length > 1 ? parts.slice(1).join(" ") : (span?.innerText.trim() || td[1] || "");
                const key = title + "|" + date;
                if (seen.has(key)) continue;
                seen.add(key);
                const row = { no: /^\d+$/.test(td[0]) ? td[0] : "", course: parts.length > 1 ? parts[0] : "", title, author, date };
                if (cutoff && ts(row.date) && ts(row.date) < cutoff) { old = true; continue; }
                const isKnown = have.has(title + "|" + Math.round(ts(date) / 1000));
                if (!isKnown) {
                  fresh++;
                  if (window.navigation && span) { last = null; span.click(); await wait(120); if (last) row.url = last; }
                }
                all.push(row);
              }
              if (old) break;
              if (have.size && !fresh) break;  // 이 쪽은 전부 이미 가진 글 → 더 오래된 쪽도 그대로일 테니 멈춰요
              // 다음 쪽: 번호(page+1)가 보이면 그걸, 없으면 번호 옆 화살표(다음 묶음)
              const btns = [...doc.querySelectorAll("div")].filter((e) => {
                const k = Object.keys(e).find((k) => k.startsWith("__reactProps"));
                return k && e[k].onClick && !e.closest("table");
              });
              const nums = btns.filter((e) => /^\d+$/.test(e.innerText.trim()));
              const next = nums.find((e) => +e.innerText.trim() === page + 1) || (nums.length ? nums[nums.length - 1].nextElementSibling : null);
              if (!next) break;
              const before = doc.querySelector("table tbody tr td")?.innerText;
              next.click();
              let moved = false;
              for (let k = 0; k < 20 && !moved; k++) { await wait(250); moved = doc.querySelector("table tbody tr td")?.innerText !== before; }
              if (!moved) break;  // 마지막 쪽
            }
          } finally {
            if (window.navigation) navigation.removeEventListener("navigate", on);
          }
          return all;
        },
      }).catch(() => [null]);
      if (Array.isArray(res?.result)) return res.result;
    }
    return [];
  } finally {
    chrome.tabs.remove(tab.id).catch(() => {});
  }
}

// ---- 마감 알림 (D-3, D-1, 3시간 전) ----
function notify(id, title, message) {
  chrome.notifications.create(id + ":" + Date.now(), { type: "basic", iconUrl: "icon.png", title, message, priority: 2 });
}
chrome.notifications.onClicked.addListener(() => openApp("/#schedule"));
chrome.alarms.create("deadlines", { periodInMinutes: 15, delayInMinutes: 1 });
chrome.alarms.onAlarm.addListener(async (a) => {
  if (a.name !== "deadlines") return;
  const s = await chrome.storage.sync.get({ notify: true, notifyD3: true, notifyD1: true, notify3h: true });
  if (!s.notify) return;
  const r = await callApi("/api/schedule");
  if (!r.ok) return;
  const { notified = {} } = await chrome.storage.local.get("notified");
  const now = Date.now() / 1000;
  const windows = [["d3", 72 * 3600, "D-3", s.notifyD3], ["d1", 24 * 3600, "D-1", s.notifyD1], ["h3", 3 * 3600, "3시간 남음", s.notify3h]];
  for (const it of r.data.items || []) {
    if (it.done || it.submitted || !it.due_ts || it.due_ts < now) continue;
    const left = it.due_ts - now;
    // 남은 시간에 맞는 가장 가까운 창 하나만 알림
    const w = windows.filter(([, sec, , on]) => on && left <= sec).pop();
    if (!w) continue;
    const key = `${it.id}:${w[0]}`;
    if (notified[key]) continue;
    notified[key] = Date.now();
    const when = new Date(it.due_ts * 1000).toLocaleString("ko-KR", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    notify(it.id, `${w[2]} · ${it.title}`, `${it.course || ""} · 마감 ${when}`);
  }
  await chrome.storage.local.set({ notified });
});

// ---- 단축키: 이 탭의 강의 받아쓰기 시작 ----
chrome.commands.onCommand.addListener(async (cmd) => {
  if (cmd !== "start-transcribe") return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) return;
  chrome.tabs.sendMessage(tab.id, { type: "startHere" }, (r) => {
    if (chrome.runtime.lastError || !r?.ok) badge(tab.id, "!", "#b4532a");
  });
});

// ---- 비공개 유튜브: 재생하면서 탭 소리 녹음 ----
async function ensureOffscreen() {
  const has = await chrome.offscreen.hasDocument();
  if (!has) {
    await chrome.offscreen.createDocument({
      url: "offscreen.html",
      reasons: ["USER_MEDIA"],
      justification: "재생 중인 강의의 탭 소리를 녹음해 로컬에서 받아써요",
    });
  }
}
async function startRecording(tabId, speed = 2, language = "") {
  if (recording) return { ok: false, error: "다른 탭에서 녹음 중이에요" };
  const tab = await chrome.tabs.get(tabId);
  await ensureOffscreen();
  let streamId;
  try {
    streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tabId });
  } catch (e) {
    return { ok: false, error: "탭 소리를 가져올 수 없어요. 툴바 아이콘을 눌러 시작해 주세요. (" + e.message + ")" };
  }
  const title = tab.title.replace(/ - YouTube$/, "");
  const r = await chrome.runtime.sendMessage({ target: "offscreen", type: "start", streamId });
  if (!r?.ok) return { ok: false, error: r?.error || "녹음을 시작하지 못했어요" };
  recording = { tabId, speed, title, url: tab.url, language };
  const d = await chrome.tabs.sendMessage(tabId, { type: "recordDrive", speed });
  if (!d?.ok) { await stopRecording(true, true); return { ok: false, error: d?.error || "영상을 재생하지 못했어요" }; }
  badge(tabId, "REC", "#c0392b");
  return { ok: true };
}
async function stopRecording(cancel, discard = false) {
  if (!recording) return;
  const rec = recording;
  chrome.runtime.sendMessage({
    target: "offscreen", type: "stop", discard,
    meta: { title: cancel ? `${rec.title} (부분 녹음)` : rec.title, time_scale: rec.speed, source_url: rec.url, language: rec.language },
  });
  chrome.tabs.sendMessage(rec.tabId, { type: "recordEnded" }).catch(() => {});
  recording = null;
  badge(rec.tabId, "…", "#2f6f5e");
}
function onUploaded(m) {
  chrome.tabs.query({}, (tabs) => tabs.forEach((t) => chrome.tabs.sendMessage(t.id, { type: "recordEnded" }).catch(() => {})));
  if (!m.ok) console.warn("업로드 실패", m.error);
}
