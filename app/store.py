"""강의 데이터를 data/lectures/<id>/ 폴더에 JSON으로 저장해요."""
import json
import os
import re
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


def _load(f: Path):
    """JSON 읽기. 전원이 갑자기 꺼져 0(NUL)으로 채워진 파일은 손상으로 보고 None."""
    for i in range(20):
        if not f.exists():
            return None
        try:
            b = f.read_bytes()
        except PermissionError:
            # 윈도우: 다른 스레드가 막 바꿔 쓰는 중이면 잠깐 기다렸다 다시
            time.sleep(0.05 * (i + 1))
            continue
        if not b.strip(b"\x00 \r\n\t"):
            return None  # 손상(빈 파일·NUL)
        try:
            return json.loads(b.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            time.sleep(0.05 * (i + 1))
    return None


def read(lid, name, default=None):
    v = _load(lecture_dir(lid) / f"{name}.json")
    return default if v is None else v


def write(lid, name, obj):
    d = lecture_dir(lid)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{name}.{uuid.uuid4().hex[:8]}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=1))
        fh.flush()
        os.fsync(fh.fileno())  # 디스크에 확실히 쓴 뒤 바꿔치기 (전원이 끊겨도 0으로 채워지지 않게)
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


class LectureDeleted(Exception):
    """처리 중에 강의가 삭제됨 → 그 작업은 조용히 멈춰요."""


def update_meta(lid, **kw):
    with _lock:
        m = meta(lid)
        if not m.get("id"):  # 삭제된 강의: 정보 파일을 다시 만들지 않아요 (id 없는 파일이 목록을 망가뜨려서)
            raise LectureDeleted(lid)
        m.update(kw)
        write(lid, "meta", m)
        return m


def transcript(lid, prefer_ko=True):
    """읽을 받아쓰기: 번역이 있으면 번역(문장 뒷부분 빈 줄은 빼고), 없으면 원문."""
    ko = read(lid, "transcript_ko") if prefer_ko else None
    if ko:
        ko = [x for x in ko if (x.get("text") or "").strip()]
    return ko or read(lid, "transcript", []) or []


# 강의 한 개 처리 전체를 0→100 한 번으로: 단계마다 전체 진행률의 구간을 나눠 가져요
PHASES = [  # (상태 글에 들어 있는 말, 시작 %, 끝 %)
    (("파일 복사", "유튜브에서 받는", "오디오 받는"), 0, 8),
    (("받아쓰는",), 8, 55),
    (("용어 바로잡는",), 55, 59),
    (("섹션 나누는",), 59, 70),
    (("학습자료 만드는",), 70, 93),
    (("번역", "빠진 줄"), 93, 99),
]


def overall(status, frac, job="full"):
    """단계 이름 + 그 단계 안의 진행(0~1) → 전체 진행률(0~99).
    job='solo'(필기·번역만 다시 등 따로 하는 작업)면 그 작업만으로 0→100."""
    frac = max(0.0, min(1.0, frac))
    if job == "solo":
        return min(99, int(frac * 100))
    st = status or ""
    for keys, a, b in PHASES:
        if any(k in st for k in keys):
            return min(99, int(a + (b - a) * frac))
    return None


def set_progress(lid, status, frac):
    """진행률은 뒤로 가지 않아요 (새 작업을 시작할 때만 0으로)."""
    m = meta(lid)
    pct = overall(status, frac, m.get("job", "full"))
    cur = m.get("progress")
    if pct is not None and isinstance(cur, (int, float)) and cur < 100 and pct < cur:
        pct = int(cur)
    return update_meta(lid, status=status, progress=pct)


def set_stage(lid, status):
    """'번역 중 (7/24)'처럼 개수가 있으면 그 단계 안의 진행으로 계산해 전체 진행률에 반영해요."""
    m = re.search(r"\((\d+)\s*/\s*(\d+)\)", status or "")
    frac = int(m.group(1)) / max(1, int(m.group(2))) if m else 0.0
    return set_progress(lid, status, frac)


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
        if not (d.is_dir() and (d / "meta.json").exists()):
            continue
        m = _load(d / "meta.json")
        if m is None:  # 손상된 강의 정보 → 남은 파일로 최소한 복구해서 목록에서 사라지지 않게
            has_tr = bool(_load(d / "transcript.json"))
            m = {"id": d.name, "title": f"복구된 강의 ({d.name[:8]})", "course": "", "lecture_no": None, "source": "",
                 "created": (d / "meta.json").stat().st_mtime, "status": "실패", "progress": 0, "language": None, "duration": None,
                 "error": "컴퓨터가 갑자기 꺼져 강의 정보가 손상돼서 복구했어요. " +
                          ("'다시 만들기'로 학습자료를 다시 만들 수 있어요 (받아쓰기는 남아 있어요)." if has_tr else "받아쓰기가 없어서 강의를 다시 추가해야 해요.")}
            try:
                write(d.name, "meta", m)
            except OSError:
                pass
        if not m.get("id"):  # 예전 버그로 id 없이 생긴 정보 파일
            m["id"] = d.name
            m.setdefault("title", f"이름 없는 강의 ({d.name[:8]})")
            m.setdefault("status", "실패")
        out.append(m)
    out.sort(key=lambda m: (m.get("course") or "", m.get("lecture_no") or 0, m.get("created", 0)))
    return out


def delete(lid):
    """강의 삭제. 재생 중이라 소리 파일이 잠겨 있어도 목록에서는 바로 사라지고, 남은 파일은 다음 실행 때 지워요."""
    d = lecture_dir(lid)
    if not d.exists():
        return
    try:
        (d / ".deleted").touch()
        (d / "meta.json").unlink(missing_ok=True)
    except OSError:
        pass
    for _ in range(5):
        shutil.rmtree(d, ignore_errors=True)
        if not d.exists():
            return
        time.sleep(0.4)
    try:  # 잠긴 파일만 남았으면 삭제 표시를 다시 남겨 다음 실행 때 지워요 (표시도 같이 지워졌으니까)
        (d / ".deleted").touch()
    except OSError:
        pass


_LEFTOVER = {"media", "video", "audio", "media.tmp", ".deleted"}


def purge_deleted():
    """지우다 남은 강의 폴더 정리: 삭제 표시가 있거나, 강의 정보 없이 영상·소리 파일만 남은 폴더.
    (받아쓰기·학습자료가 하나라도 있는 폴더는 건드리지 않아요)"""
    for d in LECTURES.iterdir():
        if not d.is_dir():
            continue
        files = list(d.iterdir())
        only_media = not (d / "meta.json").exists() and files and all(f.is_file() and f.stem in _LEFTOVER for f in files)
        if (d / ".deleted").exists() or only_media:
            shutil.rmtree(d, ignore_errors=True)
