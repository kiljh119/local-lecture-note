// 유튜브: 공개 영상은 이 컴퓨터가 링크로 바로 받아쓰고, 비공개 영상은 재생하면서 탭 소리를 녹음해요
(() => {
  const send = (msg) => new Promise((res) => chrome.runtime.sendMessage(msg, res));
  const api = (path, method = "GET", body) => send({ type: "api", path, method, body });
  let btn = null, info = {}, timer = null, curUrl = null, rec = null;

  const videoUrl = () => (/\/(watch|shorts)/.test(location.pathname) ? location.href : null);
  const video = () => document.querySelector("video.html5-main-video, #shorts-player video, video");
  const title = () => (document.querySelector("h1.ytd-watch-metadata, h1 yt-formatted-string")?.textContent || document.title.replace(/ - YouTube$/, "")).trim();

  async function refresh() {
    const url = videoUrl();
    if (!url) return;
    if (rec) { LN.render(btn, { ...info, recording: rec }, actions); return; }
    const r = await api(`/api/lookup?url=${encodeURIComponent(url)}`);
    const v = video();
    info = !r?.ok ? { title: title(), serverDown: true } : { title: title(), duration: v?.duration, lecture: r.data.lecture };
    LN.render(btn, info, actions);
    send({ type: "track", lecture: info.lecture });
    clearTimeout(timer);
    const busy = info.lecture && !["완료", "실패"].includes(info.lecture.status);
    timer = setTimeout(refresh, busy ? 3000 : 20000);
  }
  async function start(force) {
    btn.set({ title: title(), sub: "보내는 중…" });
    const v = video();
    if (v && v.duration > 12 * 3600) return btn.set({ title: title(), sub: "12시간이 넘는 영상은 받아쓸 수 없어요", warn: true });
    const r = await api("/api/lectures/url", "POST", { url: location.href, title: title(), language: btn.lang(), force: !!force });
    if (!r?.ok) btn.set({ title: title(), sub: r?.error || "실패", warn: true, buttons: [{ label: "다시 시도", onClick: () => start(force) }] });
    refresh();
  }
  const actions = {
    refresh, start: () => start(false), restart: () => start(true),
    open: () => send({ type: "openApp", lectureId: info.lecture?.id }),
    // 탭 소리 녹음은 크롬 정책상 툴바 아이콘이나 단축키로 시작해야 해요
    record: () => btn.set({ title: title(), sub: "툴바의 로컬 강의노트 아이콘을 눌러 사이드 패널에서 '재생하며 받아쓰기'를 누르세요.",
      buttons: [{ label: "확인", onClick: refresh }] }),
    cancelRecord: () => send({ type: "recordStop", cancel: true }),
  };

  // ---- 재생 녹음 제어 (백그라운드가 녹음, 여기서는 재생만 조절) ----
  let adWasShowing = false;
  function driveRecording(speed) {
    const v = video();
    if (!v) return { ok: false, error: "영상을 찾지 못했어요" };
    if (v.muted) return { ok: false, error: "YouTube 플레이어가 음소거예요. 소리를 켜고 다시 시작하세요." };
    v.currentTime = 0; v.playbackRate = speed; v.play();
    rec = { pct: 0, speed };
    const tick = setInterval(() => {
      const player = document.querySelector(".html5-video-player");
      const ad = player?.classList.contains("ad-showing");
      if (ad !== adWasShowing) { adWasShowing = ad; send({ type: ad ? "recordPause" : "recordResume" }); }
      if (!ad && v.playbackRate !== speed) v.playbackRate = speed;
      rec.pct = Math.min(99, Math.round((v.currentTime / (v.duration || 1)) * 100));
      send({ type: "recordProgress", pct: rec.pct });
      LN.render(btn, { ...info, title: title(), recording: rec }, actions);
      if (v.ended || (v.duration && v.currentTime >= v.duration - 0.3)) { clearInterval(tick); rec = null; send({ type: "recordStop" }); setTimeout(refresh, 1500); }
    }, 1000);
    rec.tick = tick;
    return { ok: true };
  }

  chrome.runtime.onMessage.addListener((m, _s, reply) => {
    if (m.type === "startHere") { if (videoUrl()) { start(false); reply({ ok: true }); } else reply({ ok: false, error: "유튜브 영상 페이지가 아니에요" }); }
    if (m.type === "recordDrive") reply(driveRecording(m.speed));
    if (m.type === "recordEnded") { if (rec) clearInterval(rec.tick); rec = null; const v = video(); if (v) v.playbackRate = 1; setTimeout(refresh, 1500); }
    if (m.type === "pageInfo") reply({ kind: "youtube", url: videoUrl(), title: title(), lecture: info.lecture, duration: video()?.duration });
  });

  // 유튜브는 페이지 이동 없이 영상이 바뀌어요
  setInterval(() => {
    const url = videoUrl();
    if (url !== curUrl) {
      curUrl = url;
      btn = btn || LN.mountButton({ site: "youtube" });
      btn.show(!!url);
      if (url) { info = {}; setTimeout(refresh, 800); }
    }
  }, 1000);
})();
