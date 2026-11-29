// 오른쪽 아래 플로팅 버튼: 접으면 동그라미, 마우스를 올리면 정보·버튼이 펼쳐져요. 끌어서 옮길 수 있어요.
window.LN = window.LN || {};
LN.SERVER = "http://127.0.0.1:8765";
LN.fmtMin = (sec) => (sec ? `${Math.max(1, Math.round(sec / 60))}분` : "");

LN.mountButton = function ({ site }) {
  if (document.getElementById("ln-root")) return LN.button;
  const host = document.createElement("div");
  host.id = "ln-root";
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `<style>
    :host { all: initial; }
    .wrap { position: fixed; z-index: 2147483647; display: flex; align-items: center; gap: 8px; flex-direction: row-reverse;
      font: 13px/1.4 "Pretendard", "Segoe UI", "Malgun Gothic", system-ui, sans-serif; color: #16171a; user-select: none;
      -webkit-font-smoothing: antialiased; }
    .dot { width: 44px; height: 44px; border-radius: 12px; background: #5e61d8; color: #fff; display: grid; place-items: center;
      box-shadow: 0 1px 0 rgba(255,255,255,.18) inset, 0 4px 14px rgba(20,20,40,.28); cursor: grab; position: relative; flex: none;
      transition: transform 120ms, background 120ms; }
    .dot:hover { background: #4d50c8; transform: translateY(-1px); }
    .dot .prog { position: absolute; inset: -4px; width: calc(100% + 8px); height: calc(100% + 8px); }
    .big { width: 20px; height: 20px; }
    .row { display: none; background: #ffffff; border: 1px solid #e8e8ec; border-radius: 10px; padding: 7px 8px 7px 12px;
      box-shadow: 0 8px 28px rgba(0,0,0,.14); align-items: center; gap: 8px; max-width: 460px; }
    .wrap:hover .row, .wrap.pinned .row { display: flex; }
    .info { display: flex; flex-direction: column; min-width: 0; }
    .t { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 240px; letter-spacing: -.01em; }
    .s { color: #62666e; font-size: 12px; }
    button, select { font: inherit; font-size: 12.5px; border: 1px solid #dcdce1; background: #fff; border-radius: 7px; padding: 4px 9px; cursor: pointer; color: #16171a; }
    button:hover { background: #eeeef1; }
    button.p { background: #5e61d8; border-color: #5e61d8; color: #fff; font-weight: 600; }
    button.p:hover { background: #4d50c8; }
    button:disabled { opacity: .45; cursor: default; }
    .warn { color: #d14343; }
    @media (prefers-color-scheme: dark) {
      .wrap { color: #ecedee; }
      .dot { background: #7c7ff2; } .dot:hover { background: #8f92f7; }
      .row { background: #141518; border-color: #2e3036; box-shadow: 0 8px 28px rgba(0,0,0,.5); } .s { color: #9a9ea6; }
      button, select { background: #1a1b1f; color: #ecedee; border-color: #2e3036; } button:hover { background: #1e2024; }
      button.p { background: #7c7ff2; border-color: #7c7ff2; } button.p:hover { background: #8f92f7; }
      .warn { color: #eb6a6a; }
    }
  </style>
  <div class="wrap" id="w"><div class="dot" id="dot" title="로컬 강의노트"><svg class="prog" viewBox="0 0 52 52"><rect id="pc" x="1.5" y="1.5" width="49" height="49" rx="14" fill="none" stroke="#4cb782" stroke-width="2.5" pathLength="151" stroke-dasharray="0 151"/></svg><span id="ic"></span></div>
    <div class="row"><div class="info"><span class="t" id="t">강의 확인 중…</span><span class="s" id="s"></span></div>
      <select id="lang" title="받아쓰기 언어"><option value="">언어 자동</option><option value="ko">한국어</option><option value="en">영어</option><option value="ja">일본어</option><option value="zh">중국어</option></select>
      <span id="btns"></span></div></div>`;
  document.documentElement.appendChild(host);
  const w = root.getElementById("w"), dot = root.getElementById("dot");

  // 위치 (사이트별로 기억)
  const key = "pos_" + site;
  const place = (p) => {
    const x = Math.min(Math.max(8, p.right), innerWidth - 60), y = Math.min(Math.max(8, p.bottom), innerHeight - 60);
    w.style.right = x + "px"; w.style.bottom = y + "px";
  };
  let pos = { right: 20, bottom: 90 };
  chrome.storage.local.get(key, (r) => { if (r[key]) pos = r[key]; place(pos); });
  place(pos);
  addEventListener("resize", () => place(pos));
  let drag = null;
  const startDrag = (e) => {
    if (e.target.closest("button,select")) return;
    drag = { x: e.clientX, y: e.clientY, r: pos.right, b: pos.bottom, moved: false };
    e.preventDefault();
  };
  dot.addEventListener("mousedown", startDrag);
  root.querySelector(".row").addEventListener("mousedown", startDrag);
  addEventListener("mousemove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
    if (drag.moved) { pos = { right: drag.r - dx, bottom: drag.b - dy }; place(pos); }
  });
  addEventListener("mouseup", () => {
    if (drag?.moved) chrome.storage.local.set({ [key]: pos });
    else if (drag) w.classList.toggle("pinned");
    drag = null;
  });

  const lang = root.getElementById("lang");
  chrome.storage.sync.get({ language: "" }, (r) => (lang.value = r.language));
  lang.onchange = () => chrome.storage.sync.set({ language: lang.value });

  const api = {
    root,
    lang: () => lang.value,
    show(on) { host.style.display = on ? "" : "none"; },
    set({ title, sub, buttons = [], progress = null, icon = "book", warn = false }) {
      root.getElementById("t").textContent = title || "";
      const s = root.getElementById("s");
      s.textContent = sub || ""; s.className = "s" + (warn ? " warn" : "");
      root.getElementById("ic").innerHTML = ic(icon, "big");
      const circ = 151, pc = root.getElementById("pc");
      pc.setAttribute("stroke-dasharray", progress == null ? `0 ${circ}` : `${(progress / 100) * circ} ${circ}`);
      const box = root.getElementById("btns");
      box.innerHTML = "";
      for (const b of buttons) {
        const el = document.createElement("button");
        el.textContent = b.label;
        if (b.primary) el.className = "p";
        el.onclick = (e) => { e.stopPropagation(); b.onClick(el); };
        box.appendChild(el);
        box.append(" ");
      }
    },
  };
  LN.button = api;
  return api;
};

// 서버 상태로 버튼 그리기 (LMS·유튜브 공통)
LN.render = function (btn, info, actions) {
  const L = info.lecture;
  const len = LN.fmtMin(info.duration || L?.duration);
  if (info.serverDown) {
    return btn.set({ title: info.title || "강의", sub: "로컬 강의노트 서버가 꺼져 있어요 (start.bat 실행)", warn: true, icon: "alert",
      buttons: [{ label: "다시 확인", onClick: actions.refresh }] });
  }
  if (info.recording) {
    return btn.set({ title: info.title, sub: `녹음 중 · ${info.recording.pct}% · 다른 탭 OK · 이 탭은 닫지 마세요`, icon: "play", progress: info.recording.pct,
      buttons: [{ label: "취소", onClick: actions.cancelRecord }] });
  }
  if (!L) {
    return btn.set({ title: info.title || "강의", sub: [len, "이 컴퓨터에서 받아써요 (무료)"].filter(Boolean).join(" · "),
      buttons: [{ label: "전사", primary: true, onClick: actions.start }, ...(actions.record ? [{ label: "재생하며 받아쓰기", onClick: actions.record }] : [])] });
  }
  if (L.status === "완료") {
    return btn.set({ title: L.title, sub: `전사 완료 · ${new Date(L.created * 1000).toLocaleDateString("ko-KR")}에 전사함`, icon: "check",
      buttons: [{ label: "결과 보기", primary: true, onClick: actions.open }, { label: "다시", onClick: actions.restart }] });
  }
  if (L.status === "실패") {
    return btn.set({ title: L.title, sub: "전사하지 못했어요: " + (L.error || "").slice(0, 80), warn: true, icon: "alert",
      buttons: [{ label: "다시 시도", primary: true, onClick: actions.restart }, ...(actions.record ? [{ label: "재생하며 받아쓰기", onClick: actions.record }] : [])] });
  }
  const waiting = L.status === "대기 중";
  return btn.set({ title: L.title, icon: "refresh", progress: L.progress ?? null,
    sub: waiting ? "순서를 기다리는 중" : `${L.status}${L.progress != null ? ` · ${L.progress}%` : ""} · 탭을 닫아도 계속돼요`,
    buttons: [{ label: "사이트에서 보기", onClick: actions.open }] });
};
