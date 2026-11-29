"""강의 데이터를 data/lectures/<id>/ 폴더에 JSON으로 저장해요."""
import json
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import config

LECTURES = config.DATA_DIR / "lectures"
LECTURES.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()


def new_id():
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def lecture_dir(lid: str) -> Path:
    p = (LECTURES / lid).resolve()
    if LECTURES.resolve() not in p.parents:
        raise ValueError("bad id")
    return p


def read(lid, name, default=None):
    f = lecture_dir(lid) / f"{name}.json"
    for i in range(20):
        if not f.exists():
            return default
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (PermissionError, json.JSONDecodeError):
            # 윈도우: 다른 스레드가 막 바꿔 쓰는 중이면 잠깐 기다렸다 다시
            time.sleep(0.05 * (i + 1))
    return default


def write(lid, name, obj):
    d = lecture_dir(lid)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{name}.{uuid.uuid4().hex[:8]}.tmp"
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    for i in range(30):
        try:
            tmp.replace(d / f"{name}.json")
            return
        except PermissionError:
            # 윈도우: 누가 그 파일을 읽고 있으면 바꿔치기가 거부돼요 → 잠깐 뒤 다시
            time.sleep(0.05 * (i + 1))
    tmp.unlink(missing_ok=True)
    raise PermissionError(f"{name}.json을 저장하지 못했어요 (다른 프로그램이 사용 중)")


def meta(lid):
    return read(lid, "meta", {})


def update_meta(lid, **kw):
    with _lock:
        m = meta(lid)
        m.update(kw)
        write(lid, "meta", m)
        return m


def create(title, course="", source="", lecture_no=None):
    lid = new_id()
    write(
        lid,
        "meta",
        {
            "id": lid,
            "title": title,
            "course": course,
            "lecture_no": lecture_no,
            "source": source,
            "created": time.time(),
            "status": "대기 중",
            "progress": 0,
            "error": None,
            "language": None,
            "duration": None,
        },
    )
    return lid


def list_all():
    out = []
    for d in LECTURES.iterdir():
        if d.is_dir() and (d / "meta.json").exists():
            out.append(json.loads((d / "meta.json").read_text(encoding="utf-8")))
    out.sort(key=lambda m: (m.get("course") or "", m.get("lecture_no") or 0, m.get("created", 0)))
    return out


def delete(lid):
    shutil.rmtree(lecture_dir(lid), ignore_errors=True)
