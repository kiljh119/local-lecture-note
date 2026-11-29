"""입력 처리: 유튜브 다운로드, Whisper 받아쓰기, 강의자료(PDF/PPT/Word) 텍스트 추출."""
import os
import site
import sys
import threading
from pathlib import Path

from . import config, store

_model = None
_model_lock = threading.Lock()


def _add_cuda_dlls():
    """pip으로 설치한 nvidia-cublas / cudnn DLL을 Windows에서 찾게 해요."""
    if sys.platform != "win32":
        return
    # 설치형: 설정 마법사가 받은 DLL 폴더
    cuda = config.APP_HOME / "cuda"
    if cuda.exists() and any(cuda.glob("*.dll")):
        os.add_dll_directory(str(cuda))
        os.environ["PATH"] = str(cuda) + os.pathsep + os.environ["PATH"]
    roots = [Path(p) for p in site.getsitepackages()] + [Path(sys.prefix) / "Lib" / "site-packages"]
    for root in roots:
        nv = root / "nvidia"
        if not nv.exists():
            continue
        for b in nv.glob("*/bin"):
            os.add_dll_directory(str(b))
            os.environ["PATH"] = str(b) + os.pathsep + os.environ["PATH"]


_model_key = None


def reset_whisper():
    """설정에서 모델을 바꾸면 다음 받아쓰기 때 새로 불러와요."""
    global _model, _model_key
    with _model_lock:
        _model, _model_key = None, None


def whisper_status():
    if _model is None:
        return {"loaded": False}
    return {"loaded": True, "model": _model_key[0], "device": _model_key[1], "compute": _model_key[2]}


def get_whisper():
    global _model, _model_key
    with _model_lock:
        if _model is None:
            _add_cuda_dlls()
            from faster_whisper import WhisperModel
            import ctranslate2

            name = config.get("whisper_model")
            dev = config.get("whisper_device")
            comp = config.get("whisper_compute")
            if dev == "auto":
                dev = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            if comp == "auto":
                # NVIDIA GPU: 8GB에서도 LLM과 같이 올라가게 int8_float16 / CPU: int8
                comp = "int8_float16" if dev == "cuda" else "int8"
            if dev == "cuda" and config.FROZEN and not any((config.APP_HOME / "cuda").glob("cudnn*.dll")):
                dev, comp = "cpu", "int8"  # GPU 가속을 안 받았으면 CPU로
            try:
                _model = WhisperModel(name, device=dev, compute_type=comp, download_root=str(config.APP_HOME / "hf") if config.FROZEN else None)
            except Exception as e:  # noqa: BLE001  GPU 실패 시 CPU로
                print("[whisper] GPU 로드 실패, CPU로 전환:", e)
                dev, comp = "cpu", "int8"
                _model = WhisperModel(name, device=dev, compute_type=comp)
            _model_key = (name, dev, comp)
        return _model


def download_youtube(url: str, out_dir: Path) -> tuple[Path, str]:
    import yt_dlp

    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        # ffmpeg 없이 받을 수 있는 오디오 형식 우선
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": str(out_dir / "media.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info))
    return path, info.get("title") or "YouTube 강의"


def decode_audio(src, lid=None, sr=16000):
    """파일 경로나 URL에서 오디오만 16kHz 모노 float32로 디코딩 (영상은 저장하지 않아요)."""
    import av
    import numpy as np

    chunks = []
    options = {}
    if str(src).startswith("http"):
        from .lms import referer_for

        options["user_agent"] = "Mozilla/5.0"
        ref = referer_for(str(src))
        if ref:
            options["headers"] = f"Referer: {ref}\r\n"
    with av.open(str(src), mode="r", timeout=(30, 120), options=options) as c:
        stream = c.streams.audio[0]
        dur = float(c.duration / 1_000_000) if c.duration else None
        rs = av.AudioResampler(format="s16", layout="mono", rate=sr)
        last = 0
        for frame in c.decode(stream):
            for f in rs.resample(frame):
                chunks.append(f.to_ndarray().reshape(-1))
            if lid and dur and frame.time is not None and frame.time - last > 5:
                last = frame.time
                store.update_meta(lid, status="오디오 받는 중", progress=min(99, int(frame.time / dur * 100)))
        for f in rs.resample(None):
            chunks.append(f.to_ndarray().reshape(-1))
    if not chunks:
        raise ValueError("오디오 트랙을 찾지 못했어요")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def transcribe(lid: str, media, language: str | None = None, time_scale: float = 1.0):
    """time_scale: 2배속으로 녹음한 경우 2.0 → 타임스탬프를 원래 영상 시간으로 되돌려요."""
    audio = decode_audio(media, lid)
    model = get_whisper()
    store.update_meta(lid, status="받아쓰는 중", progress=0)
    segments, info = model.transcribe(
        audio,
        language=language or None,
        vad_filter=True,
        beam_size=5,
        condition_on_previous_text=False,
    )
    dur = info.duration or 1
    out = []
    for s in segments:
        t = s.text.strip()
        if t:
            out.append({"start": round(s.start * time_scale, 2), "end": round(s.end * time_scale, 2), "text": t})
        store.update_meta(lid, progress=min(99, int(s.end / dur * 100)))
    store.write(lid, "transcript", out)
    store.update_meta(lid, language=info.language, duration=round(dur * time_scale, 1), progress=100)
    return out


def extract_document(path: Path) -> list[dict]:
    """강의자료를 페이지/슬라이드 단위 텍스트로."""
    ext = path.suffix.lower()
    pages = []
    if ext == ".pdf":
        import fitz

        with fitz.open(path) as doc:
            for i, p in enumerate(doc, 1):
                pages.append({"page": i, "text": p.get_text().strip()})
    elif ext == ".pptx":
        from pptx import Presentation

        for i, slide in enumerate(Presentation(path).slides, 1):
            texts = []
            for sh in slide.shapes:
                if sh.has_text_frame:
                    texts.append(sh.text_frame.text)
            if slide.has_notes_slide:
                texts.append("[노트] " + slide.notes_slide.notes_text_frame.text)
            pages.append({"page": i, "text": "\n".join(t for t in texts if t.strip())})
    elif ext == ".docx":
        from docx import Document

        text = "\n".join(p.text for p in Document(path).paragraphs if p.text.strip())
        for i in range(0, len(text), 3000):
            pages.append({"page": i // 3000 + 1, "text": text[i : i + 3000]})
    elif ext in (".txt", ".md"):
        pages.append({"page": 1, "text": path.read_text(encoding="utf-8", errors="ignore")})
    else:
        raise ValueError(f"지원하지 않는 자료 형식: {ext}")
    return [p for p in pages if p["text"]]


def add_material(lid: str, path: Path):
    mats = store.read(lid, "materials", [])
    mats.append({"file": path.name, "pages": extract_document(path)})
    store.write(lid, "materials", mats)
    return mats
