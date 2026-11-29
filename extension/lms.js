// 고려대 LMS (mylms.korea.ac.kr): 강의 영상 감지 → 플로팅 버튼, 과제·마감 가져오기
(() => {
  if (window.top !== window) return; // 상위 페이지에서만
  const send = (msg) => new Promise((res) => chrome.runtime.sendMessage(msg, res));
  const api = (path, method = "GET", body) => send({ type: "api", path, method, body });

  // ---- 강의 영상 찾기: LearningX iframe 안의 kucom 플레이어 ----
  function findPlayer(win = window, depth = 0) {
    if (depth > 4) return null;
    let frames;
    try { frames = win.document.querySelectorAll("iframe"); } catch { return null; }
    for (const f of frames) {
      const m = (f.src || "").match(/kucom\.korea\.ac\.kr\/em\/([0-9a-f]{10,})/);
      if (m) return m[1];
      try { const r = findPlayer(f.contentWindow, depth + 1); if (r) return r; } catch {}
    }
    return null;
  }

  const courseId = location.pathname.match(/\/courses\/(\d+)/)?.[1];
  let courseName = "";
  const canvas = (p) => fetch(p, { credentials: "include" }).then((r) => r.text()).then((t) => JSON.parse(t.replace(/^while\(1\);/, "")));
  if (courseId) canvas(`/api/v1/courses/${courseId}`).then((c) => (courseName = (c.name || "").replace(/^\[[^\]]*\]\s*/, ""))).catch(() => {});

  let contentId = null, btn = null, info = {}, timer = null;
  async function refresh() {
    if (!contentId) return;
    const r = await api(`/api/lookup?url=${encodeURIComponent("https://kucom.korea.ac.kr/em/" + contentId)}`);
    if (!r?.ok) info = { title: document.title, serverDown: true };
    else info = { title: r.data.lecture?.title || document.title.split(":")[0].trim() || r.data.title, duration: r.data.duration, lecture: r.data.lecture };
    LN.render(btn, info, actions);
    send({ type: "track", lecture: info.lecture });
    clearTimeout(timer);
    const busy = info.lecture && !["완료", "실패"].includes(info.lecture.status);
    timer = setTimeout(refresh, busy ? 3000 : 20000);
  }
  async function start(force) {
    btn.set({ title: info.title, sub: "보내는 중…" });
    const r = await api("/api/lectures/lms", "POST", {
      host: "kucom.korea.ac.kr", content_id: contentId, title: document.title.split(":")[0].trim(),
      course_name: courseName, language: btn.lang(), force: !!force, page_url: location.href,
    });
    if (!r?.ok) btn.set({ title: info.title, sub: r?.error || "실패", warn: true, buttons: [{ label: "다시 시도", onClick: () => start(force) }] });
    refresh();
  }
  const actions = {
    refresh, start: () => start(false), restart: () => start(true),
    open: () => send({ type: "openApp", lectureId: info.lecture?.id }),
  };

  // 영상은 재생 버튼을 눌러야 나타나기도 해서 계속 살펴봐요
  setInterval(() => {
    const id = findPlayer();
    if (id && id !== contentId) {
      contentId = id;
      btn = btn || LN.mountButton({ site: "lms" });
      btn.show(true);
      refresh();
      send({ type: "detected", item: { kind: "lms", contentId: id, title: document.title, url: location.href } });
    }
  }, 2000);

  // 툴바 아이콘/단축키에서 시작
  chrome.runtime.onMessage.addListener((m, _s, reply) => {
    // 사이드 패널용: 로그인된 LMS 세션으로 Canvas 표준 API 읽기 (GET만, 다음 페이지까지)
    if (m.type === "canvas" && /^\/api\/v1\//.test(m.path)) {
      (async () => {
        let url = m.path, all = [];
        for (let page = 0; url && page < (m.pages || 1); page++) {
          const r = await fetch(url, { credentials: "include" });
          if (!r.ok) return reply({ ok: false, status: r.status });
          const j = JSON.parse((await r.text()).replace(/^while\(1\);/, ""));
          if (!Array.isArray(j)) return reply({ ok: true, data: j });
          all = all.concat(j);
          url = (r.headers.get("link") || "").match(/<([^>]+)>;\s*rel="next"/)?.[1];
        }
        reply({ ok: true, data: all });
      })().catch((e) => reply({ ok: false, error: e.message }));
      return true;
    }
    if (m.type === "startHere") { if (contentId) { start(false); reply({ ok: true }); } else reply({ ok: false, error: "이 페이지에서 강의 영상을 찾지 못했어요. 영상을 재생해 보세요." }); }
    if (m.type === "syncNow") { syncSchedule(true).then(reply); return true; }
    if (m.type === "pageInfo") reply({ kind: "lms", contentId, title: info.title, lecture: info.lecture });
  });

  // ---- 과제·마감 가져오기 (Canvas API, 성적·제출물은 안 읽어요) ----
  async function syncSchedule(force) {
    const { lastSync = 0 } = await chrome.storage.local.get("lastSync");
    if (!force && Date.now() - lastSync < 3 * 3600e3) return { skipped: true };
    try {
      const courses = await canvas("/api/v1/users/self/courses?enrollment_state=active&per_page=100");
      const start = new Date(Date.now() - 30 * 864e5).toISOString(), end = new Date(Date.now() + 150 * 864e5).toISOString();
      let items = [], url = `/api/v1/planner/items?start_date=${start}&end_date=${end}&per_page=100`;
      for (let page = 0; url && page < 5; page++) {
        const r = await fetch(url, { credentials: "include" });
        items = items.concat(JSON.parse((await r.text()).replace(/^while\(1\);/, "")));
        url = (r.headers.get("link") || "").match(/<([^>]+)>;\s*rel="next"/)?.[1];
      }
      const cname = Object.fromEntries(courses.map((c) => [c.id, (c.name || "").replace(/^\[[^\]]*\]\s*/, "")]));
      const out = items.filter((x) => x.plannable_type !== "announcement").map((x) => {
        const due = x.plannable?.due_at || x.plannable?.todo_date || x.plannable_date;
        return {
          id: `${x.plannable_type}:${x.plannable_id}`, type: x.plannable_type, title: x.plannable?.title || x.plannable?.name || "(제목 없음)",
          course: cname[x.course_id] || x.context_name || "", due_ts: due ? Date.parse(due) / 1000 : null,
          url: x.html_url ? new URL(x.html_url, location.origin).href : null, submitted: !!x.submissions?.submitted,
        };
      });
      const r = await api("/api/schedule", "POST", {
        school: "고려대학교", courses: courses.map((c) => ({ id: c.id, name: cname[c.id] })), items: out,
      });
      if (!r?.ok) return { ok: false, error: "로컬 강의노트 서버가 꺼져 있어요" };
      await chrome.storage.local.set({ lastSync: Date.now() });
      return { ok: true, courses: courses.length, items: out.length };
    } catch (e) {
      return { ok: false, error: "LMS에서 과목을 찾지 못했어요. 로그인한 채로 새로고침해 주세요." };
    }
  }
  syncSchedule(false);
})();
