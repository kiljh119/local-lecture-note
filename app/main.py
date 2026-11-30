"""로컬 강의노트 서버. 실행: .venv\\Scripts\\python -m uvicorn app.main:app --port 8765"""
import queue
import re
import shutil
import threading
import traceback
from pathlib import Path

import requests
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, course, ingest, llm, lms, notes, rag, review, store, study

app = FastAPI(title="로컬 강의노트")
# 크롬 확장이 LMS 페이지에서 이 서버로 요청할 수 있게
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"chrome-extension://.*|https://mylms\.korea\.ac\.kr|http://localhost:\d+",
    allow_methods=["*"],
    allow_headers=["*"],
)
STATIC = Path(__file__).parent / "static"

# ---------- 작업 큐 (GPU 하나라 순서대로 처리) ----------
jobs: "queue.Queue[tuple]" = queue.Queue()
course_jobs: dict = {}


def _worker():
    while True:
        kind, args = jobs.get()
        try:
            kind(*args)
        except store.LectureDeleted:
            print("[job] 처리 중에 강의가 삭제돼서 멈췄어요:", args[:1])
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            lid = args[0] if args and isinstance(args[0], str) else None
            if lid and lid in {m["id"] for m in store.list_all()}:
                try:
                    store.update_meta(lid, status="실패", error=str(e)[:500])
                except store.LectureDeleted:
                    pass
            elif lid in course_jobs:
                course_jobs[lid].update(status="실패", error=str(e)[:500])


threading.Thread(target=_worker, daemon=True).start()


def _recover_interrupted():
    """컴퓨터가 꺼지거나 프로그램이 강제로 끝나 '처리 중'에 멈춘 강의를 '중단됨'으로 바꿔서 다시 만들 수 있게."""
    store.purge_deleted()  # 지우다 남은 폴더 정리
    for m in store.list_all():
        if m.get("status") not in ("완료", "실패"):
            store.update_meta(m["id"], status="실패",
                              error="프로그램이 꺼져서 중단됐어요. '다시 만들기'를 누르면 이어서 만들어요.")


_recover_interrupted()


def _process(lid, media_path=None, url=None, language=None, media_url=None, time_scale=1.0):
    d = store.lecture_dir(lid)
    store.update_meta(lid, job="full", progress=0)  # 전체 작업: 0→100 한 번
    if url:
        store.update_meta(lid, status="유튜브에서 받는 중")
        media_path, title = ingest.download_youtube(url, d)
        if store.meta(lid).get("title") in ("", None, "YouTube 강의"):
            store.update_meta(lid, title=title)
    if media_url:  # LMS 영상은 저장하지 않고 스트리밍으로 받아써요
        store.update_meta(lid, media_url=media_url)
    src = media_url or media_path
    ingest.transcribe(lid, src, language, time_scale)
    store.set_stage(lid, "학습자료 만드는 중")
    study.generate_all(lid, lambda s: store.set_stage(lid, s))
    store.update_meta(lid, status="완료", progress=100)


def _progress(lid):
    return lambda s: store.set_stage(lid, s)


# ---------- 강의 ----------
@app.get("/api/ping")
def ping():
    """확장용 가벼운 생존 확인 (LLM은 묻지 않아요)."""
    return {"ok": True, "desktop": getattr(app.state, "desktop", None) is not None}


# ---------- 프로그램 창 · 크롬 확장 연결 ----------
class OpenIn(BaseModel):
    path: str = "/"


@app.post("/api/app/show")
def app_show(body: OpenIn | None = None):
    """프로그램 창을 앞으로 (확장의 '결과 보기'도 여기로 와요). 창이 없으면 handled=False."""
    desk = getattr(app.state, "desktop", None)
    path = body.path if body else None
    if not desk or not desk.window:
        return {"handled": False}
    if path and not path.startswith("/"):
        raise HTTPException(400)
    desk.show(path if path and path != "/" else None)
    return {"handled": True}


_ext_seen = {}


class ExtHello(BaseModel):
    version: str = ""
    browser: str = ""


@app.post("/api/ext/hello")
def ext_hello(body: ExtHello):
    """크롬 확장이 켜질 때·주기적으로 알려와요 → 앱에서 '연결됨' 표시."""
    import time as _t

    _ext_seen.update(version=body.version, browser=body.browser, last=_t.time())
    return {"ok": True}


@app.get("/api/ext/pending")
def ext_pending():
    """확장이 대신 열어 영상을 찾아줄 LMS 페이지들 (90초 안에 다시 주지 않아요)."""
    import time as _t

    now, out = _t.time(), []
    for lid, it in list(_pending_lms.items()):
        if not store.meta(lid).get("id"):
            _pending_lms.pop(lid, None)
            continue
        if now - it["given"] > 90:
            it["given"] = now
            out.append({"lid": lid, "url": it["url"], "title": it["title"]})
    cmd = dict(_ext_cmd)
    _ext_cmd.clear()
    return {"items": out, **cmd}


@app.post("/api/ext/reload")
def ext_reload():
    """확장에게 스스로 다시 불러오라고 (새 버전 설치 후 chrome://extensions 새로고침 대신, 30초 안에)."""
    _ext_cmd["reload"] = True
    return {"ok": True}


class ResolveIn(BaseModel):
    content_id: str = ""
    title: str = ""
    error: str = ""


@app.post("/api/lectures/{lid}/resolve")
def lms_resolve(lid: str, body: ResolveIn):
    """확장이 찾은 LMS 영상 ID → 받아쓰기 시작."""
    it = _pending_lms.pop(lid, None)
    m = store.meta(lid)
    if not m.get("id"):
        raise HTTPException(404)
    if body.error or not body.content_id:
        store.update_meta(lid, status="실패", error=body.error or "LMS 페이지에서 강의 영상을 찾지 못했어요. 영상이 있는 강의 페이지 주소인지 확인해 주세요.")
        return {"ok": False}
    info = lms.commons_media("kucom.korea.ac.kr", body.content_id)
    title = m.get("title")
    if title in ("", None, "LMS 강의"):
        title = body.title or info["title"]
    store.update_meta(lid, title=title, key=f"kucom:{body.content_id}", status="대기 중")
    jobs.put((_process, (lid, None, None, m.get("language") or None, info["media_urls"][0])))
    return {"ok": True, "pending_left": len(_pending_lms), "was_pending": bool(it)}


@app.get("/api/ext/status")
def ext_status():
    import time as _t

    from . import runtime

    last = _ext_seen.get("last")
    connected = bool(last and _t.time() - last < 15 * 60)
    return {"connected": connected, "version": _ext_seen.get("version"), "last": last,
            "dir": str(runtime.extension_dir() or ""), "desktop": getattr(app.state, "desktop", None) is not None}


# ---------- 설치형: 처음 설정 마법사 ----------
@app.get("/api/runtime")
def runtime_status():
    from . import runtime

    return runtime.status() | {"provider": config.get("llm_provider")}


@app.get("/api/runtime/hardware")
def runtime_hardware():
    from . import runtime

    hw = runtime.hardware()
    return {"hardware": hw, "recommend": runtime.recommend(hw), "existing": runtime.existing_models(),
            "choices": runtime.MODEL_CHOICES}


class SetupIn(BaseModel):
    engine: bool = True
    engine_kind: str = "vulkan"
    model: bool = True
    model_choice: str = "e4b"
    existing_model: str | None = None
    cuda: bool = False
    whisper: bool = True
    whisper_model: str = "small"


@app.post("/api/runtime/setup")
def runtime_setup(body: SetupIn):
    from . import runtime

    config.save(llm_provider="builtin", whisper_model=body.whisper_model)
    llm._health_cache["t"] = 0
    ingest.reset_whisper()
    return runtime.run_setup(body.model_dump())


@app.post("/api/runtime/llm/restart")
def runtime_llm_restart():
    from . import runtime

    ok = runtime.restart_llm()
    llm._health_cache["t"] = 0
    return {"ok": ok}


@app.post("/api/runtime/extension")
def runtime_extension():
    from . import runtime

    return runtime.open_extension_install()


@app.post("/api/runtime/extension/folder")
def runtime_extension_folder():
    """확장 폴더를 탐색기로 열어요."""
    import subprocess

    from . import runtime

    d = runtime.extension_dir()
    if not d:
        return {"ok": False}
    subprocess.Popen(["explorer", str(d)])
    return {"ok": True, "path": str(d)}


@app.get("/api/health")
def health():
    return {"llm": llm.health(), "whisper": ingest.whisper_status(), "data_dir": str(config.DATA_DIR)}


# ---------- 설정 (LLM 서버·모델, 받아쓰기) ----------
@app.get("/api/settings")
def settings_get():
    return config.all_settings()


class SettingsIn(BaseModel):
    llm_provider: str | None = None
    llm_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_thinking_off: bool | None = None
    whisper_model: str | None = None
    whisper_device: str | None = None
    whisper_compute: str | None = None


@app.post("/api/settings")
def settings_save(body: SettingsIn):
    before = config.all_settings()
    s = config.save(**{k: v for k, v in body.model_dump().items() if v is not None})
    llm._health_cache["t"] = 0  # 바뀐 LLM 설정으로 다시 확인
    if any(s[k] != before[k] for k in ("whisper_model", "whisper_device", "whisper_compute")):
        ingest.reset_whisper()
    return s


class ModelsIn(BaseModel):
    llm_url: str
    llm_api_key: str = ""


@app.post("/api/settings/models")
def settings_models(body: ModelsIn):
    """입력한 주소의 LLM 서버에 있는 모델 목록 (연결 확인용)."""
    try:
        return {"ok": True, "models": llm.list_models(body.llm_url, body.llm_api_key)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"연결할 수 없어요: {e}"}


@app.post("/api/settings/test")
def settings_test():
    """저장된 설정으로 짧은 한국어 문장을 만들어 봐요."""
    import time as _t

    t = _t.time()
    try:
        out = llm.ask("한 문장으로만 답하세요.", "광합성을 한 문장으로 설명해 주세요.", max_tokens=120)
        return {"ok": True, "reply": out, "seconds": round(_t.time() - t, 1)}
    except llm.LLMError as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/lectures")
def lectures():
    return store.list_all()


@app.post("/api/lectures/upload")
async def upload(
    file: UploadFile = File(...),
    title: str = Form(""),
    course_name: str = Form(""),
    lecture_no: int | None = Form(None),
    language: str = Form(""),
    time_scale: float = Form(1.0),
    source_url: str = Form(""),
):
    """파일 업로드. 확장이 녹음한 비공개 유튜브는 source_url·time_scale(배속)을 같이 보내요."""
    src = f"{source_url} (재생 녹음 {time_scale:g}배속)" if source_url else f"파일: {file.filename}"
    lid = store.create(title or Path(file.filename).stem, course_name, src, lecture_no)
    if source_url:
        store.update_meta(lid, key=lms.source_key(source_url), page_url=source_url)
    dest = store.lecture_dir(lid) / ("media" + Path(file.filename).suffix.lower())
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    jobs.put((_process, (lid, dest, None, language or None, None, time_scale)))
    return store.meta(lid)


def _find_by_key(key):
    if not key:
        return None
    return next((m for m in store.list_all() if m.get("key") == key and m.get("status") != "실패"), None)


@app.get("/api/lookup")
def lookup(url: str):
    """확장용: 이 페이지 강의를 이미 처리했는지/진행 중인지."""
    key = lms.source_key(url)
    m = _find_by_key(key)
    info = {"key": key, "lecture": m}
    if not m and key and key.startswith("kucom:"):
        try:
            c = lms.commons_media("kucom.korea.ac.kr", key.split(":", 1)[1])
            info |= {"title": c["title"], "duration": c["duration"]}
        except Exception:  # noqa: BLE001
            pass
    return info


class UrlIn(BaseModel):
    url: str
    title: str = ""
    course_name: str = ""
    lecture_no: int | None = None
    language: str = ""
    force: bool = False  # 이미 처리한 강의도 다시
    page_url: str = ""  # LMS 강의 페이지 (LMS에서 열기용)


# LMS 강의 페이지 주소로 추가한 강의: 앱은 LMS에 로그인할 수 없어서, 로그인된 크롬 확장이 영상을 찾아 알려줘요
_pending_lms = {}  # lid → {"url", "title", "given": 마지막으로 확장에 준 시각}
_ext_cmd = {}  # 확장에 시킬 일: {"reload": True} (업데이트 후 확장 다시 불러오기)


@app.post("/api/lectures/url")
def add_url(body: UrlIn):
    """유튜브 링크, 고려대 LMS 강의 페이지(mylms.korea.ac.kr/courses/…), Commons 영상 링크(kucom.korea.ac.kr/em/…)."""
    if lms.is_lms_page(body.url) and not lms.parse_commons_url(body.url):
        key = "lmspage:" + body.url.split("?")[0].rstrip("/")
        if not body.force and (dup := _find_by_key(key)):
            return dup | {"duplicate": True}
        lid = store.create(body.title or "LMS 강의", body.course_name, f"LMS: {body.url}", body.lecture_no)
        store.update_meta(lid, key=key, page_url=body.url, language=body.language or None,
                          status="크롬 확장이 영상 찾는 중" if ext_status()["connected"] else "크롬 확장 연결 기다리는 중")
        _pending_lms[lid] = {"url": body.url, "title": body.title, "given": 0}
        return store.meta(lid)
    key = lms.source_key(body.url)
    if not key:
        raise HTTPException(400, "유튜브 링크, LMS 강의 페이지 주소(mylms.korea.ac.kr/courses/…), "
                                 "kucom.korea.ac.kr/em/… 링크를 넣어 주세요")
    if not body.force and (dup := _find_by_key(key)):
        return dup | {"duplicate": True}
    c = lms.parse_commons_url(body.url)
    if c:
        info = lms.commons_media(*c)
        lid = store.create(body.title or info["title"], body.course_name, f"LMS: {body.url}", body.lecture_no)
        store.update_meta(lid, key=key, page_url=body.page_url or None)
        jobs.put((_process, (lid, None, None, body.language or None, info["media_urls"][0])))
        return store.meta(lid)
    lid = store.create(body.title or "YouTube 강의", body.course_name, body.url, body.lecture_no)
    store.update_meta(lid, key=key, page_url=body.url)
    jobs.put((_process, (lid, None, body.url, body.language or None)))
    return store.meta(lid)


class LmsIn(BaseModel):
    host: str
    content_id: str
    title: str = ""
    course_name: str = ""
    lecture_no: int | None = None
    language: str = ""
    force: bool = False
    page_url: str = ""


@app.post("/api/lectures/lms")
def add_lms(body: LmsIn):
    """크롬 확장이 보내는 LMS 강의."""
    if body.host not in lms.COMMONS_HOSTS:
        raise HTTPException(400, "지원하지 않는 LMS예요")
    key = f"kucom:{body.content_id}"
    if not body.force and (dup := _find_by_key(key)):
        return dup | {"duplicate": True}
    info = lms.commons_media(body.host, body.content_id)
    lid = store.create(
        body.title or info["title"], body.course_name, f"LMS: {body.host}/em/{body.content_id}", body.lecture_no
    )
    store.update_meta(lid, key=key, page_url=body.page_url or None)
    jobs.put((_process, (lid, None, None, body.language or None, info["media_urls"][0])))
    return store.meta(lid)


@app.get("/api/lectures/{lid}")
def lecture(lid: str):
    m = store.meta(lid)
    if not m:
        raise HTTPException(404)
    names = ["transcript", "transcript_ko", "sections", "summary", "concepts", "quiz", "flashcards", "mindmap",
             "materials", "marks", "deeper", "handnotes", "papernotes"]
    return {"meta": m, **{n: store.read(lid, n) for n in names}}


class MetaIn(BaseModel):
    title: str | None = None
    course: str | None = None
    lecture_no: int | None = None


@app.patch("/api/lectures/{lid}")
def edit(lid: str, body: MetaIn):
    return store.update_meta(lid, **{k: v for k, v in body.model_dump().items() if v is not None})


@app.delete("/api/lectures/{lid}")
def remove(lid: str):
    store.delete(lid)
    return {"ok": True}


@app.get("/api/lectures/{lid}/media")
def media(lid: str, request: Request):
    d = store.lecture_dir(lid)
    for f in d.glob("media.*"):
        return FileResponse(f)
    url = store.meta(lid).get("media_url")
    if not url:
        raise HTTPException(404)
    # LMS 영상: 학교 Referer를 붙여 중계 (탐색을 위해 Range 전달)
    headers = {"User-Agent": "Mozilla/5.0"}
    if ref := lms.referer_for(url):
        headers["Referer"] = ref
    if rng := request.headers.get("range"):
        headers["Range"] = rng
    up = requests.get(url, headers=headers, stream=True, timeout=30)
    passthru = {k: v for k, v in up.headers.items() if k.lower() in ("content-length", "content-range", "accept-ranges", "content-type")}
    return StreamingResponse(up.iter_content(256 * 1024), status_code=up.status_code, headers=passthru)


def video_state(lid: str):
    """유튜브 강의의 영상 상태: none(해당 없음) / have(영상 있음) / can(소리만 있어 받을 수 있음)."""
    m = store.meta(lid)
    if not (m.get("key") or "").startswith("yt:") or "재생 녹음" in (m.get("source") or ""):
        return "none"
    f = next(iter(store.lecture_dir(lid).glob("media.*")), None)
    if not f:
        return "none"
    try:
        import av

        with av.open(str(f)) as c:
            return "have" if c.streams.video else "can"
    except Exception:  # noqa: BLE001
        return "none"


@app.post("/api/lectures/{lid}/video")
def fetch_video(lid: str):
    """소리만 받아둔 예전 유튜브 강의에 영상을 붙여요."""
    if video_state(lid) != "can":
        raise HTTPException(400, "영상을 받을 수 있는 유튜브 강의가 아니에요")
    m = store.meta(lid)
    d = store.lecture_dir(lid)
    audio = next(iter(d.glob("media.*")))
    keep = d / ("audio" + audio.suffix)
    audio.replace(keep)  # attach_video가 media.*를 정리하므로 잠깐 옮겨요
    try:
        ingest.attach_video(m.get("page_url") or m.get("source"), d, keep)
    except Exception as e:
        if keep.exists():
            keep.replace(audio)
        raise HTTPException(502, f"영상을 받지 못했어요: {e}") from e
    return {"ok": True}


@app.post("/api/lectures/{lid}/materials")
async def materials(lid: str, file: UploadFile = File(...)):
    dest = store.lecture_dir(lid) / "materials"
    dest.mkdir(exist_ok=True)
    p = dest / Path(file.filename).name
    with p.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        return ingest.add_material(lid, p)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


class HandIn(BaseModel):
    file: str


@app.post("/api/lectures/{lid}/handnotes")
def handnotes(lid: str, body: HandIn):
    """강의자료(PDF·PPT)에 손글씨 필기를 입혀요."""
    def run(lid):
        store.update_meta(lid, status="필기 준비 중", error=None, job="solo", progress=0)
        notes.make_handnotes(lid, Path(body.file).name, lambda s: store.set_stage(lid, s))
        store.update_meta(lid, status="완료")

    jobs.put((run, (lid,)))
    return {"queued": True}


@app.post("/api/lectures/{lid}/papernotes")
def papernotes(lid: str):
    """강의자료 없이 받아쓰기만으로 줄 공책에 손글씨 필기."""
    from . import paper

    def run(lid):
        store.update_meta(lid, status="필기 준비 중", error=None, job="solo", progress=0)
        paper.make_papernotes(lid, lambda s: store.set_stage(lid, s))
        store.update_meta(lid, status="완료")

    jobs.put((run, (lid,)))
    return {"queued": True}


@app.get("/api/lectures/{lid}/materials/{name}")
def material_file(lid: str, name: str, download: bool = False):
    f = (store.lecture_dir(lid) / "materials" / Path(name).name).resolve()
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, filename=f.name if download else None,
                        content_disposition_type="attachment" if download else "inline")


REGEN = {
    "sections": study.make_sections,
    "summary": study.make_summary,
    "concepts": study.make_concepts,
    "quiz": lambda lid: study.make_quiz(lid, new_set=True),
    "flashcards": study.make_flashcards,
    "mindmap": study.make_mindmap,
    "translate": study.translate_transcript,
    "all": None,
}


@app.post("/api/lectures/{lid}/generate/{what}")
def regenerate(lid: str, what: str):
    if what not in REGEN:
        raise HTTPException(400)

    def run(lid):
        store.update_meta(lid, status=f"{what} 다시 만드는 중", error=None, job="full" if what == "all" else "solo", progress=0)
        if what == "all":
            study.generate_all(lid, _progress(lid))
        elif what == "translate":
            study.translate_transcript(lid, _progress(lid))
        else:
            REGEN[what](lid)
        store.update_meta(lid, status="완료", progress=100)

    jobs.put((run, (lid,)))
    return {"queued": True}


class QuizIn(BaseModel):
    difficulty: str = "보통"
    n: int | None = None


@app.post("/api/lectures/{lid}/quiz")
def new_quiz(lid: str, body: QuizIn):
    def run(lid):
        store.update_meta(lid, status=f"퀴즈 만드는 중 ({body.difficulty})", error=None)
        study.make_quiz(lid, n=body.n, new_set=True, difficulty=body.difficulty)
        store.update_meta(lid, status="완료")

    jobs.put((run, (lid,)))
    return {"queued": True}


class MarkIn(BaseModel):
    kind: str  # concepts | quiz
    key: str
    value: str | None = None  # confused | known | wrong | guessed | right | None


@app.post("/api/lectures/{lid}/marks")
def mark(lid: str, body: MarkIn):
    return review.set_mark(lid, body.kind, body.key, body.value)


class TermIn(BaseModel):
    term: str


@app.post("/api/lectures/{lid}/deeper")
def deeper(lid: str, body: TermIn):
    try:
        return study.dig_deeper(lid, body.term)
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e


@app.get("/api/lectures/{lid}/transcript.txt", response_class=PlainTextResponse)
def transcript_txt(lid: str, ko: bool = False):
    segs = store.transcript(lid, prefer_ko=bool(ko))
    return "\n".join(f"{study.fmt_time(s['start'])} {s['text']}" for s in segs)


@app.get("/api/lectures/{lid}/transcript.json")
def transcript_json(lid: str):
    m = store.meta(lid)
    segs = store.read(lid, "transcript", [])
    return {
        "title": m.get("title"), "source": m.get("source"), "language": m.get("language"),
        "itemCount": len(segs),
        "items": [{"index": i, "time": study.fmt_time(s["start"]), "start": s["start"], "end": s["end"], "text": s["text"]}
                  for i, s in enumerate(segs)],
    }


@app.get("/api/search")
def search_all(q: str, lecture_ids: str = ""):
    """전 과목 받아쓰기 검색 (띄어쓰기 무시) → 강의·시간으로 바로 이동."""
    needle = re.sub(r"\s+", "", q).lower()
    if not needle:
        return []
    only = {x for x in lecture_ids.split(",") if x}
    out = []
    for m in store.list_all():
        if only and m["id"] not in only:
            continue
        segs = store.transcript(m["id"])
        for i, s in enumerate(segs):
            # 문장 경계에 걸친 단어도 찾도록 앞뒤 문장과 이어서 검사
            window = s["text"] + (segs[i + 1]["text"] if i + 1 < len(segs) else "")
            if needle in re.sub(r"\s+", "", s["text"]).lower() or (
                needle in re.sub(r"\s+", "", window).lower() and needle not in re.sub(r"\s+", "", segs[i + 1]["text"]).lower()
            ):
                ctx = " ".join(x["text"] for x in segs[max(0, i - 1): i + 2])
                out.append({"lecture_id": m["id"], "lecture": m["title"], "course": m.get("course"), "time": s["start"], "text": ctx})
        if len(out) > 300:
            break
    return out[:300]


@app.get("/api/lectures/{lid}/summary.md", response_class=PlainTextResponse)
def summary_md(lid: str):
    s = store.read(lid, "summary") or {}
    return s.get("markdown", "")


# ---------- 오늘 복습 ----------
@app.get("/api/review/today")
def review_today(lecture_ids: str = ""):
    return review.today([x for x in lecture_ids.split(",") if x] or None)


class RateIn(BaseModel):
    card_id: str
    rating: str | None = None  # 다시 | 어려웠어요 | 알아요 | 쉬웠어요
    suspend: bool = False
    restore: dict | None = None
    undo: bool = False


@app.post("/api/review/rate")
def review_rate(body: RateIn):
    if body.undo:
        review.restore(body.card_id, body.restore)
        return {"ok": True}
    if body.suspend:
        review.suspend(body.card_id)
        return {"ok": True}
    if body.rating not in review.RATINGS:
        raise HTTPException(400)
    return review.rate(body.card_id, body.rating)


# ---------- LMS 일정·과제 (크롬 확장이 보내요) ----------
class SchedIn(BaseModel):
    school: str
    courses: list[dict]
    items: list[dict]


@app.post("/api/schedule")
def schedule_sync(body: SchedIn):
    return review.save_schedule(body.school, body.courses, body.items)


class NoticesIn(BaseModel):
    items: list[dict]
    redo: bool = False  # 전체 갱신: 받은 글을 모두 다시 정리


@app.post("/api/lms/notices")
def lms_notices(body: NoticesIn):
    """확장이 가져온 LMS 받은 메시지·공지 → 새것만 AI로 요약하고 날짜는 일정에 (백그라운드)."""
    from . import notices

    new = notices.save_incoming(body.items, body.redo)
    notices.kick()  # 새것 + 지난번에 못 끝낸 것까지 바로 정리 (강의 작업과 따로)
    return {"new": new, "pending": notices.pending()}


@app.get("/api/lms/notices/known")
def lms_notices_known():
    """확장이 이미 정리한 글은 건너뛰고 바뀐 것만 가져오게."""
    from . import notices

    return notices.known()


@app.get("/api/lms/notices")
def lms_notices_get():
    from . import notices

    return {"items": notices.recent(), "pending": notices.pending(), "busy": notices.busy()}


@app.get("/api/schedule")
def schedule_get():
    return review.schedule()


class DoneIn(BaseModel):
    id: str
    done: bool = True


@app.post("/api/schedule/done")
def schedule_done(body: DoneIn):
    review.mark_done(body.id, body.done)
    return {"ok": True}


@app.get("/api/lectures/{lid}/anki.txt", response_class=PlainTextResponse)
def anki(lid: str):
    cards = store.read(lid, "flashcards", [])
    clean = lambda s: s.replace("\t", " ").replace("\n", "<br>")  # noqa: E731
    return "#separator:tab\n#html:true\n" + "\n".join(f"{clean(c['front'])}\t{clean(c['back'])}" for c in cards)


# ---------- 질문하기 ----------
class AskIn(BaseModel):
    lecture_ids: list[str]
    question: str
    history: list[dict] = []


@app.post("/api/ask")
def ask(body: AskIn):
    try:
        return rag.answer(body.lecture_ids, body.question, body.history)
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e


# ---------- 범위 전체 / 시험지 ----------
class RangeIn(BaseModel):
    lecture_ids: list[str]


@app.post("/api/course/overview")
def overview(body: RangeIn):
    jid = "course-" + store.new_id()
    course_jobs[jid] = {"status": "대기 중", "result": None}

    def run(jid):
        course_jobs[jid]["status"] = "만드는 중"
        res = course.course_overview(body.lecture_ids, lambda s: course_jobs[jid].update(status=s))
        course_jobs[jid].update(status="완료", result=res)

    jobs.put((run, (jid,)))
    return {"job": jid}


class ExamIn(BaseModel):
    lecture_ids: list[str]
    n: int = 20
    title: str = "모의고사"
    past_exam_text: str = ""


@app.post("/api/exams")
def new_exam(body: ExamIn):
    jid = "exam-" + store.new_id()
    course_jobs[jid] = {"status": "대기 중", "result": None}

    def run(jid):
        course_jobs[jid]["status"] = "출제 중"
        e = course.make_exam(
            body.lecture_ids, body.n, body.title, body.past_exam_text, lambda s: course_jobs[jid].update(status=s)
        )
        course_jobs[jid].update(status="완료", result={"id": e["id"]})

    jobs.put((run, (jid,)))
    return {"job": jid}


@app.post("/api/exams/past-exam-text")
async def past_exam_text(file: UploadFile = File(...)):
    tmp = Path(store.config.DATA_DIR) / "tmp"
    tmp.mkdir(exist_ok=True)
    p = tmp / Path(file.filename).name
    with p.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        return {"text": "\n".join(x["text"] for x in ingest.extract_document(p))[:6000]}
    finally:
        p.unlink(missing_ok=True)


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in course_jobs:
        raise HTTPException(404)
    return course_jobs[jid]


@app.get("/api/exams")
def exams():
    return course.list_exams()


@app.get("/api/exams/{eid}")
def exam(eid: str):
    e = course.get_exam(eid)
    if not e:
        raise HTTPException(404)
    return e


@app.get("/exam/{eid}")
def exam_page(eid: str):
    return FileResponse(STATIC / "exam.html")


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
