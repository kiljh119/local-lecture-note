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
    return { ok: false, error: "로컬 강의노트 서버가 꺼져 있어요 (start.bat 실행)" };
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
