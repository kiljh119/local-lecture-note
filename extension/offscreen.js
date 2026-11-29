// 탭 소리를 녹음하고(사용자에게도 계속 들리게), 끝나면 로컬 서버로 올려요
const SERVER = "http://127.0.0.1:8765";
let recorder = null, chunks = [], stream = null, ctx = null;

chrome.runtime.onMessage.addListener((m, _s, reply) => {
  if (m.target !== "offscreen") return;
  if (m.type === "start") { start(m.streamId).then(reply); return true; }
  if (m.type === "pause" && recorder?.state === "recording") recorder.pause();
  if (m.type === "resume" && recorder?.state === "paused") recorder.resume();
  if (m.type === "stop") stop(m.meta, m.discard);
});

async function start(streamId) {
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: streamId } },
      video: false,
    });
  } catch (e) {
    return { ok: false, error: "탭 소리 녹음 권한을 얻지 못했어요: " + e.message };
  }
  // 캡처하면 탭이 음소거되므로 다시 스피커로 흘려보내요
  ctx = new AudioContext();
  ctx.createMediaStreamSource(stream).connect(ctx.destination);
  chunks = [];
  recorder = new MediaRecorder(stream, { mimeType: "audio/webm;codecs=opus", audioBitsPerSecond: 64000 });
  recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  recorder.start(5000);
  return { ok: true };
}

function stop(meta, discard) {
  if (!recorder) return;
  recorder.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop());
    ctx?.close();
    const blob = new Blob(chunks, { type: "audio/webm" });
    recorder = null; chunks = [];
    if (discard || blob.size < 10000) return chrome.runtime.sendMessage({ type: "recordUploaded", ok: false, error: "녹음이 너무 짧아요" });
    const fd = new FormData();
    fd.append("file", blob, "recording.webm");
    fd.append("title", meta.title || "녹음한 강의");
    fd.append("time_scale", String(meta.time_scale || 1));
    fd.append("source_url", meta.source_url || "");
    fd.append("language", meta.language || "");
    try {
      const r = await fetch(SERVER + "/api/lectures/upload", { method: "POST", body: fd });
      chrome.runtime.sendMessage({ type: "recordUploaded", ok: r.ok, lecture: await r.json() });
    } catch (e) {
      chrome.runtime.sendMessage({ type: "recordUploaded", ok: false, error: e.message });
    }
  };
  recorder.stop();
}
