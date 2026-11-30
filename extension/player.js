// 자동 재생: kucom 강의 플레이어(LMS 안 iframe)에서만 돌아요.
// 이 탭이 자동 재생 탭이면 재생을 누르고, '이어보기' 안내는 계속을 누르고, 끝나면 백그라운드에 알려 다음 강의로 넘어가요.
(() => {
  let active = false, video = null, endedSent = false, lastTick = 0;
  const send = (m) => chrome.runtime.sendMessage(m).catch?.(() => {});

  function findVideo(doc = document) {
    const v = doc.querySelector("video");
    if (v) return v;
    for (const f of doc.querySelectorAll("iframe")) {
      try { const r = findVideo(f.contentDocument); if (r) return r; } catch {}
    }
    return null;
  }

  // '이어서 보시겠습니까?' 같은 안내 → 계속 보기
  function clickContinue() {
    for (const b of document.querySelectorAll("button, a, div[role=button], .btn")) {
      const t = (b.textContent || "").trim();
      if (t.length <= 12 && /이어|계속|확인|^예$|재생/.test(t) && b.offsetParent !== null) { b.click(); return true; }
    }
    return false;
  }

  async function play() {
    if (!video) return;
    try { await video.play(); }
    catch {  // 소리 켠 자동 재생이 막히면 소리 끄고 재생 (출석은 그대로 돼요)
      video.muted = true;
      try { await video.play(); } catch {}
    }
  }

  function hook(v) {
    video = v;
    v.addEventListener("ended", () => {
      if (!active || endedSent) return;
      endedSent = true;
      send({ type: "autoplayEnded" });
    });
    v.addEventListener("pause", () => {  // 다른 탭으로 가서 멈춘 경우 다시 재생 (끝난 게 아니면)
      if (active && !v.ended) setTimeout(() => { if (active && v.paused && !v.ended) play(); }, 1500);
    });
    v.addEventListener("timeupdate", () => {
      const now = Date.now();
      if (!active || now - lastTick < 10000) return;
      lastTick = now;
      send({ type: "autoplayProgress", t: v.currentTime, dur: v.duration || 0 });
    });
    play();
  }

  async function init() {
    const r = await chrome.runtime.sendMessage({ type: "autoplayQuery" }).catch(() => null);
    if (!r?.active) return;
    active = true;
    document.documentElement.dataset.lnAutoplay = "1";  // visibility.js가 '보이는 중'으로 알려줘요
    let tries = 0;
    const timer = setInterval(() => {
      tries++;
      clickContinue();
      const v = findVideo();
      if (v && v !== video) hook(v);
      else if (video && video.paused && !video.ended) play();
      if (tries > 90) clearInterval(timer);
    }, 1000);
  }
  init();
})();
