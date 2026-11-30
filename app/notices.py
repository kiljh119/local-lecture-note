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


def _norm(t):
    return "".join(ch for ch in str(t or "").lower() if ch.isalnum())


def _dupe_board(d, it):
    """전체게시물 목록(제목만 있음)이 이미 본문까지 받은 과목 공지와 같은 글이면 True."""
    if not str(it.get("id", "")).startswith("board:"):
        return False
    t = _norm(it.get("title"))
    return bool(t) and any(str(x.get("id", "")).startswith("ann:") and _norm(x.get("title")) == t for x in d["items"].values())


def known():
    """확장이 '바뀐 것만' 가져오도록 이미 가진 글 목록을 알려줘요.
    ids: 메시지(답장 수 포함)·과목 공지 id / board: 전체게시물 '제목|날짜' → 글 주소를 이미 아는지."""
    d = _load()
    ids, board = [], {}
    for k, x in d["items"].items():
        if k.startswith("board:"):
            board[f"{x.get('title', '')}|{int(x.get('date') or 0)}"] = bool(x.get("locked") or "/discussion_topics/" in str(x.get("url") or ""))
        else:
            ids.append(k)
    return {"ids": ids, "board": board}


def save_incoming(items, redo=False):
    """새 공지·메시지를 저장. 새로 들어온 개수를 돌려줘요. redo=True(전체 갱신)면 받은 글을 모두 다시 정리해요."""
    with _lock:
        d = _load()
        new = 0
        # 본문 있는 공지를 먼저 넣어야 같은 글의 전체게시물 줄(제목만)을 걸러낼 수 있어요
        items = sorted(items, key=lambda x: str(x.get("id", "")).startswith("board:"))
        for it in items:
            nid = str(it.get("id") or "")
            if not nid or _dupe_board(d, it):
                continue
            if nid.startswith("board:") and nid not in d["items"]:
                # 화면 폭에 따라 글 번호가 없을 때도 있어서, 제목+날짜가 같은 전체게시물 글은 같은 글로 봐요
                t, dt_ = _norm(it.get("title")), it.get("date")
                same = next((k for k, x in d["items"].items() if k.startswith("board:") and _norm(x.get("title")) == t and x.get("date") == dt_), None)
                if same:
                    nid = same
                    it = {**it, "id": same}
            old = d["items"].get(nid)
            if old and redo:
                old.pop("points", None)
                old.pop("tries", None)
            if old and old.get("body") == it.get("body") and not redo:
                for k in ("url", "locked"):  # 본문은 같아도 실제 글 주소 같은 건 새로 알게 될 수 있어요
                    if k in it:
                        old[k] = it[k]
                continue
            d["items"][nid] = {**(old or {}), **it, "done": False}
            new += 1
        review._save(NOTICE_FILE, d)
    return new


def recent(limit=500):
    d = _load()
    items = [x for x in d["items"].values() if not _dupe_board(d, x)]
    items.sort(key=lambda x: -(x.get("date") or 0))
    return items[:limit]


def _needs(x):
    """정리가 필요한가: 아직 안 했거나, 예전 버전이 정리해서 '중요한 내용'(points)이 없는 본문 있는 글."""
    if not x.get("done"):
        return True
    return "points" not in x and len(x.get("body") or "") > len(x.get("title") or "") + 60 and x.get("tries", 0) < 3


def pending():
    d = _load()
    return sum(1 for x in d["items"].values() if _needs(x) and not _dupe_board(d, x))


def busy():
    return _running.locked()


def kick():
    """정리 안 된 공지가 있으면 바로 정리 시작 (강의 작업 줄 뒤에서 기다리지 않게 따로 돌려요)."""
    if pending() and not busy():
        threading.Thread(target=process, daemon=True).start()
        return True
    return False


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
        d0 = _load()
        todo = [x for x in d0["items"].values() if _needs(x) and not _dupe_board(d0, x)]
        todo.sort(key=lambda x: -(x.get("date") or 0))
        events = []
        for k in range(0, len(todo), 8):
            part = todo[k:k + 8]
            if progress:
                progress(f"LMS 공지 정리 중 ({k // 8 + 1}/{(len(todo) + 7) // 8})")
            lines = []
            for n, x in enumerate(part, 1):  # 긴 원래 id 대신 짧은 번호 (AI가 그대로 옮겨 적기 쉽게)
                when = dt.datetime.fromtimestamp(x.get("date") or 0).strftime("%Y-%m-%d (%a)")
                lines.append(f"[id=n{n}] ({'메시지' if x.get('kind') == 'message' else '공지'} · {x.get('course', '')} · {when})\n"
                             f"제목: {x.get('title', '')}\n{(x.get('body') or '')[:1500]}")
            try:
                res = llm.as_list(llm.ask_json(
                    SYS,
                    "다음은 대학 LMS에 온 공지·메시지들이에요. 각각에 대해:\n"
                    "- summary: 학생이 알아야 할 핵심을 한 줄(40자 이내)로\n"
                    "- points: 본문에 있는 중요한 내용(날짜·장소·방법·제출물·주의할 점)을 2~5개, 각각 짧은 문장으로. 본문이 제목뿐이면 빈 배열\n"
                    "- events: 글에 나온 날짜가 있는 할 일·일정 (시험, 과제·제출 마감, 휴강, 보강, 수업 장소 변경, 발표 등). "
                    "date는 YYYY-MM-DD (글을 쓴 날짜 기준으로 '다음 주 화요일' 같은 말도 실제 날짜로), time은 24시간 HH:MM (예: 오후 2시 → 14:00, 없으면 빈 문자열), "
                    "kind는 시험/과제/휴강/보강/발표/기타 중 하나. 날짜가 없으면 빈 배열.\n"
                    '형식: [{"id":"n1","summary":"...","points":["..."],"events":[{"title":"...","date":"YYYY-MM-DD","time":"","kind":"시험"}]}]\n\n'
                    + "\n\n".join(lines),
                    max_tokens=2500,
                ), "notices", "items")
            except llm.LLMError:
                res = []
            got = {str(r.get("id")).strip().strip("[]").replace("id=", ""): r for r in res if isinstance(r, dict)}
            with _lock:
                d = _load()
                for n, x in enumerate(part, 1):
                    r = got.get(f"n{n}")
                    cur = d["items"].get(x["id"], x)
                    if not r:  # AI가 빠뜨렸으면 다음에 다시, 세 번 실패하면 요약 없이 끝냄 ('정리 중'에 머물지 않게)
                        cur["tries"] = cur.get("tries", 0) + 1
                        cur["done"] = cur["tries"] >= 3
                        d["items"][x["id"]] = cur
                        continue
                    cur["summary"] = str(r.get("summary") or "").strip()[:80]
                    has_body = len(x.get("body") or "") > len(x.get("title") or "") + 60  # 제목만 있는 글은 '중요한 내용'을 지어내지 않게
                    cur["points"] = [str(p).strip() for p in (r.get("points") or []) if str(p).strip()][:5] if has_body else []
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
