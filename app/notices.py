"""LMS 받은 메시지·공지를 읽어 한 줄로 요약하고, 글 속 날짜(시험·과제·휴강·보강…)를 일정에 넣어요.
크롬 확장이 LMS에서 가져와 보내주면(/api/lms/notices) 새로 온 것만 AI로 정리해요."""
import datetime as dt
import threading

from . import config, llm, review
from .study import SYS

NOTICE_FILE = config.DATA_DIR / "notices.json"
_lock = threading.Lock()
_running = threading.Lock()


def _load():
    return review._load(NOTICE_FILE, {"items": {}})


def save_incoming(items):
    """새 공지·메시지를 저장. 새로 들어온 개수를 돌려줘요."""
    with _lock:
        d = _load()
        new = 0
        for it in items:
            nid = str(it.get("id") or "")
            if not nid:
                continue
            old = d["items"].get(nid)
            if old and old.get("body") == it.get("body"):
                continue
            d["items"][nid] = {**(old or {}), **it, "done": False}
            new += 1
        review._save(NOTICE_FILE, d)
    return new


def recent(limit=30):
    d = _load()
    items = sorted(d["items"].values(), key=lambda x: -(x.get("date") or 0))
    return items[:limit]


def _ts(date, time_):
    try:
        day = dt.date.fromisoformat(str(date)[:10])
    except ValueError:
        return None
    h, m = 23, 59
    if time_:
        try:
            h, m = (int(x) for x in str(time_)[:5].split(":"))
        except ValueError:
            pass
    return dt.datetime(day.year, day.month, day.day, h, m).timestamp()


def process(progress=None):
    """아직 정리 안 한 공지를 8개씩 AI로 요약하고 일정을 뽑아요."""
    if not _running.acquire(blocking=False):
        return 0
    try:
        todo = [x for x in _load()["items"].values() if not x.get("done")]
        todo.sort(key=lambda x: -(x.get("date") or 0))
        todo = todo[:40]  # 처음에 너무 많으면 최근 것부터
        events = []
        for k in range(0, len(todo), 8):
            part = todo[k:k + 8]
            if progress:
                progress(f"LMS 공지 정리 중 ({k // 8 + 1}/{(len(todo) + 7) // 8})")
            lines = []
            for x in part:
                when = dt.datetime.fromtimestamp(x.get("date") or 0).strftime("%Y-%m-%d (%a)")
                lines.append(f"[id={x['id']}] ({'메시지' if x.get('kind') == 'message' else '공지'} · {x.get('course', '')} · {when})\n"
                             f"제목: {x.get('title', '')}\n{(x.get('body') or '')[:1500]}")
            try:
                res = llm.as_list(llm.ask_json(
                    SYS,
                    "다음은 대학 LMS에 온 공지·메시지들이에요. 각각에 대해:\n"
                    "- summary: 학생이 알아야 할 핵심을 한 줄(40자 이내)로\n"
                    "- events: 글에 나온 날짜가 있는 할 일·일정 (시험, 과제·제출 마감, 휴강, 보강, 수업 장소 변경, 발표 등). "
                    "date는 YYYY-MM-DD (글을 쓴 날짜 기준으로 '다음 주 화요일' 같은 말도 실제 날짜로), time은 24시간 HH:MM (예: 오후 2시 → 14:00, 없으면 빈 문자열), "
                    "kind는 시험/과제/휴강/보강/발표/기타 중 하나. 날짜가 없으면 빈 배열.\n"
                    '형식: [{"id":"...","summary":"...","events":[{"title":"...","date":"YYYY-MM-DD","time":"","kind":"시험"}]}]\n\n'
                    + "\n\n".join(lines),
                    max_tokens=2500,
                ), "notices", "items")
            except llm.LLMError:
                continue
            got = {str(r.get("id")): r for r in res}
            with _lock:
                d = _load()
                for x in part:
                    r = got.get(str(x["id"]))
                    if not r:
                        continue
                    cur = d["items"].get(x["id"], x)
                    cur["summary"] = str(r.get("summary") or "").strip()[:80]
                    cur["done"] = True
                    cur["events"] = []
                    for i, e in enumerate(r.get("events") or []):
                        ts = _ts(e.get("date"), e.get("time"))
                        if not ts:
                            continue
                        ev = {"id": f"notice:{x['id']}:{i}", "type": "notice", "kind": str(e.get("kind") or "기타"),
                              "title": f"[{e.get('kind') or '공지'}] {str(e.get('title') or cur['summary']).strip()}",
                              "course": x.get("course", ""), "due_ts": ts, "url": x.get("url"), "note": cur["summary"]}
                        cur["events"].append(ev)
                        events.append(ev)
                    d["items"][x["id"]] = cur
                review._save(NOTICE_FILE, d)
        return len(events)
    finally:
        _running.release()


def schedule_items():
    """일정에 넣을 공지 속 날짜들."""
    out = []
    for x in _load()["items"].values():
        out += x.get("events") or []
    return out
