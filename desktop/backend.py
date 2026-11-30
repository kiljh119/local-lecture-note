"""화면(Qt)과 처리 코드(app/*) 사이. 같은 프로세스에서 직접 부르고, 오래 걸리는 일은 백그라운드 스레드로.

크롬 확장과 영상 재생용으로 HTTP 서버(127.0.0.1:8765)도 같은 프로세스 안에서 켜 둬요.
"""
import threading
import time
import traceback

import requests
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

PORT = 8765
URL = f"http://127.0.0.1:{PORT}"


# ---------- 백그라운드 실행 ----------
class _Signals(QObject):
    done = Signal(object)
    error = Signal(str)


class _Job(QRunnable):
    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.s = _Signals()

    def run(self):
        try:
            r = self.fn(*self.args, **self.kwargs)
            self.s.done.emit(r)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.s.error.emit(str(e) or type(e).__name__)


_pool = QThreadPool.globalInstance()
_keep = set()


def run(fn, *args, on_done=None, on_error=None, **kwargs):
    """fn을 백그라운드에서 실행하고, 끝나면 화면 스레드에서 on_done(결과)/on_error(메시지)를 불러요."""
    j = _Job(fn, args, kwargs)
    _keep.add(j.s)
    if on_done:
        j.s.done.connect(on_done)
    if on_error:
        j.s.error.connect(on_error)
    j.s.done.connect(lambda *_: _keep.discard(j.s))
    j.s.error.connect(lambda *_: _keep.discard(j.s))
    _pool.start(j)


# ---------- 서버·엔진 ----------
server = None


def ping():
    try:
        return requests.get(URL + "/api/ping", timeout=1).ok
    except Exception:  # noqa: BLE001
        return False


def start_server():
    global server
    import uvicorn

    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning", access_log=False))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if ping():
            break
        time.sleep(0.1)
    return app


def start_llm():
    from app import config, runtime

    if config.get("llm_provider") == "builtin" and runtime.ready():
        return runtime.start_llm()
    return False


def stop_all():
    from app import runtime

    runtime.stop_llm()
    if server:
        server.should_exit = True


# ---------- 데이터 ----------
def lectures():
    from app import store

    return store.list_all()


def lecture(lid):
    from app import main

    return main.lecture(lid)


def add_file(path, title="", course="", lecture_no=None, language=""):
    """파일 업로드와 같은 처리. 큰 영상 복사는 백그라운드에서 해서 화면이 멈추지 않아요.
    같은 파일(이름·크기)을 이미 넣었으면 새로 만들지 않고 그 강의를 돌려줘요 (duplicate=True)."""
    import shutil
    from pathlib import Path

    from app import main, store

    p = Path(path)
    key = f"file:{p.name}:{p.stat().st_size}"
    dup = next((m for m in store.list_all() if m.get("key") == key), None)
    if dup:
        return dup | {"duplicate": True}
    lid = store.create(title or p.stem, course, f"파일: {p.name}", lecture_no)
    store.update_meta(lid, key=key, status="파일 복사 중")
    dest = store.lecture_dir(lid) / ("media" + p.suffix.lower())

    def copy_then_process(lid):
        shutil.copyfile(p, dest)
        main._process(lid, dest, None, language or None)

    main.jobs.put((copy_then_process, (lid,)))
    return store.meta(lid)


def add_url(url, title="", course="", lecture_no=None, language="", force=False):
    from app import main

    return main.add_url(main.UrlIn(url=url, title=title, course_name=course, lecture_no=lecture_no, language=language, force=force))


def update_meta(lid, **kw):
    from app import store

    return store.update_meta(lid, **kw)


def delete(lid):
    from app import store

    store.delete(lid)


def regen(lid, what):
    from app import main

    return main.regenerate(lid, what)


def video_state(lid):
    from app import main

    return main.video_state(lid)


def fetch_video(lid):
    from app import main

    return main.fetch_video(lid)


def new_quiz(lid, difficulty):
    from app import main

    return main.new_quiz(lid, main.QuizIn(difficulty=difficulty))


def mark(lid, kind, key, value):
    from app import review

    return review.set_mark(lid, kind, key, value)


def deeper(lid, term):
    from app import study

    return study.dig_deeper(lid, term)


def ask(ids, question, history):
    from app import rag

    return rag.answer(ids, question, history)


def search(q):
    from app import main

    return main.search_all(q)


def add_material(lid, path):
    import shutil
    from pathlib import Path

    from app import ingest, store

    d = store.lecture_dir(lid) / "materials"
    d.mkdir(exist_ok=True)
    p = d / Path(path).name
    shutil.copyfile(path, p)
    return ingest.add_material(lid, p)


def papernotes(lid):
    from app import main

    return main.papernotes(lid)


def handnotes(lid, file):
    from app import main

    return main.handnotes(lid, main.HandIn(file=file))


def material_path(lid, name):
    from app import store

    return store.lecture_dir(lid) / "materials" / name


# 복습·일정
def review_today():
    from app import review

    return review.today()


def review_rate(card_id, rating=None, suspend=False, undo=False, restore=None):
    from app import review

    if undo:
        review.restore(card_id, restore)
        return {}
    if suspend:
        review.suspend(card_id)
        return {}
    return review.rate(card_id, rating)


def schedule():
    from app import review

    return review.schedule()


def notices():
    from app import notices as n

    return n.recent()


def notices_state():
    """(정리 안 된 개수, 지금 정리 중인지). 남은 게 있으면 바로 정리를 시작해요."""
    from app import notices as n

    n.kick()
    return n.pending(), n.busy()


def schedule_done(item_id, on=True):
    from app import review

    review.mark_done(item_id, on)


# 범위·시험지
def course_overview(ids):
    from app import course

    return course.course_overview(ids)


def make_exam(ids, n, title, past_text=""):
    from app import course

    return course.make_exam(ids, n, title, past_text)


def extract_text(path):
    from pathlib import Path

    from app import ingest

    return "\n".join(x["text"] for x in ingest.extract_document(Path(path)))[:6000]


# 설정·런타임
def settings():
    from app import config

    return config.all_settings()


def save_handstyle(**kw):
    from app import config

    return config.save(**kw)


def handstyle_preview():
    from app import paper

    return paper.preview_png(zoom=1.0)


def redraw_notes(lid):
    """저장된 필기(공책·슬라이드)를 지금 스타일로 다시 그려요. AI 없이 몇 초면 끝나요."""
    from app import notes, paper

    done = [x for x in (paper.redraw(lid), notes.redraw(lid)) if x]
    return len(done)


def save_settings(**kw):
    from app import main

    return main.settings_save(main.SettingsIn(**kw))


def llm_models(url, key=""):
    from app import llm

    return llm.list_models(url, key)


def llm_test():
    from app import main

    return main.settings_test()


def health():
    from app import main

    return main.health()


def runtime_status():
    from app import main

    return main.runtime_status()


def hardware():
    from app import main

    return main.runtime_hardware()


def run_setup(**opts):
    from app import main

    return main.runtime_setup(main.SetupIn(**opts))


def restart_llm():
    from app import runtime

    return runtime.restart_llm()


def ext_status():
    from app import main

    return main.ext_status()


def open_chrome_extensions_step():
    from app import runtime

    return runtime.open_chrome_extensions_step()


def copy_extension_path():
    from app import runtime

    return runtime.copy_extension_path()


def ext_reload():
    from app import main

    return main.ext_reload()


def open_extension_install():
    from app import runtime

    return runtime.open_extension_install()


def extension_dir():
    from app import runtime

    return runtime.extension_dir()


def fmt(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
