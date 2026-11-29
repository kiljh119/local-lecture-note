// 오른쪽 아래 플로팅 버튼: 접으면 동그라미, 마우스를 올리면 정보·버튼이 펼쳐져요. 끌어서 옮길 수 있어요.
window.LN = window.LN || {};
LN.SERVER = "http://localhost:8765";
LN.fmtMin = (sec) => (sec ? `${Math.max(1, Math.round(sec / 60))}분` : "");

LN.mountButton = function ({ site }) {
  if (document.getElementById("ln-root")) return LN.button;
  const host = document.createElement("div");
  host.id = "ln-root";
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `<style>
    :host { all: initial; }
    .wrap { position: fixed; z-index: 2147483647; display: flex; align-items: center; gap: 8px; flex-direction: row-reverse;
      font: 13px/1.4 "Malgun Gothic", "Apple SD Gothic Neo", system-ui, sans-serif; color: #1d1d1b; user-select: none; }
    .dot { width: 46px; height: 46px; border-radius: 50%; background: #4f4dc4; color: #fff; display: grid; place-items: center;
      box-shadow: 0 2px 8px rgba(55,53,47,.18); cursor: grab; position: relative; flex: none; }
    .dot .prog { position: absolute; inset: -3px; border-radius: 50%; }
    .big { width: 22px; height: 22px; } .row { display: none; background: #fffdf9; border: 1px solid #ece8e0; border-radius: 14px; padding: 8px 10px; box-shadow: 0 3px 14px rgba(0,0,0,.22);
      align-items: center; gap: 8px; max-width: 460px; }
    .wrap:hover .row, .wrap.pinned .row { display: flex; }
    .info { display: flex; flex-direction: column; min-width: 0; }
    .t { font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 240px; }
    .s { color: #6b6a64; font-size: 12px; }
    button, select { font: inherit; border: 1px solid #d8d5cc; background: #fff; border-radius: 8px; padding: 4px 9px; cursor: pointer; color: #1d1d1b; }
    button.p { background: #4f4dc4; border-color: #4f4dc4; color: #fff; font-weight: 700; }
    button:disabled { opacity: .5; cursor: default; }
    .warn { color: #b4532a; }
    @media (prefers-color-scheme: dark) {
      .row { background: #26272a; color: #eee; } .s { color: #aaa; }
      button, select { background: #333; color: #eee; border-color: #555; }
    }
  </style>
  <div class="wrap" id="w"><div class="dot" id="dot" title="로컬 강의노트"><svg class="prog" viewBox="0 0 52 52"><circle id="pc" cx="26" cy="26" r="24" fill="none" stroke="#e8a87c" stroke-width="3" stroke-dasharray="0 151" transform="rotate(-90 26 26)"/></svg><span id="ic"></span></div>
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
  return btn.set({ title: L.title, icon: "refresh", progress: L.progress || 0,
    sub: waiting ? "순서를 기다리는 중" : `${L.status} · ${L.progress || 0}% · 탭을 닫아도 계속돼요`,
    buttons: [{ label: "사이트에서 보기", onClick: actions.open }] });
};
