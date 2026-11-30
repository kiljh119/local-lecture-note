"""표시(헷갈려요/외웠어요), 오늘 복습(간격 반복), LMS 일정·과제."""
import hashlib
import json
import threading
import time

from . import config, store

SRS_FILE = config.DATA_DIR / "srs.json"
SCHED_FILE = config.DATA_DIR / "schedule.json"
SETTINGS_FILE = config.DATA_DIR / "settings.json"
_lock = threading.Lock()
DAY = 86400
NEW_PER_DAY = 20


def _load(f, default):
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return default  # 전원 차단 등으로 손상된 파일 → 처음 상태로


def _save(f, obj):
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def card_id(lid, kind, key):
    return f"{lid}:{kind}:{hashlib.md5(key.encode()).hexdigest()[:10]}"


# ---------- 표시 ----------
def marks(lid):
    return store.read(lid, "marks", {"concepts": {}, "quiz": {}})


def set_mark(lid, kind, key, value):
    """kind: concepts|quiz, value: confused|known|None(해제)."""
    m = marks(lid)
    m.setdefault(kind, {})
    if value:
        m[kind][key] = value
    else:
        m[kind].pop(key, None)
    store.write(lid, "marks", m)
    # 헷갈리는 개념은 복습에 바로 올라오게
    if kind == "concepts" and value == "confused":
        with _lock:
            s = _load(SRS_FILE, {})
            cid = card_id(lid, "concept", key)
            st = s.get(cid, {})
            st.update(due=time.time(), interval=0)
            s[cid] = st
            _save(SRS_FILE, s)
    return m


# ---------- 오늘 복습 ----------
def all_cards(lecture_ids=None):
    cards = []
    for meta in store.list_all():
        lid = meta["id"]
        if lecture_ids and lid not in lecture_ids:
            continue
        mk = marks(lid)
        for c in store.read(lid, "concepts", []) or []:
            cards.append(
                {
                    "id": card_id(lid, "concept", c["term"]),
                    "lid": lid,
                    "lecture": meta["title"],
                    "front": c["term"],
                    "back": c["definition"],
                    "time": c.get("time", 0),
                    "mark": mk["concepts"].get(c["term"]),
                }
            )
        for f in store.read(lid, "flashcards", []) or []:
            cards.append(
                {
                    "id": card_id(lid, "card", f["front"]),
                    "lid": lid,
                    "lecture": meta["title"],
                    "front": f["front"],
                    "back": f["back"],
                    "time": f.get("time", 0),
                    "mark": None,
                }
            )
        # 틀리거나 찍은 퀴즈 문제
        for q_text, v in mk.get("quiz", {}).items():
            if v in ("wrong", "guessed"):
                q = _find_quiz(lid, q_text)
                if q:
                    ans = q["choices"][q["answer"]] if q["type"] in ("mc", "ox") else q["answer"]
                    cards.append(
                        {
                            "id": card_id(lid, "quiz", q_text),
                            "lid": lid,
                            "lecture": meta["title"],
                            "front": q_text,
                            "back": f"{ans}\n\n{q.get('explanation', '')}",
                            "time": q.get("time", 0),
                            "mark": "confused",
                        }
                    )
    return cards


def _find_quiz(lid, text):
    for s in store.read(lid, "quiz", []) or []:
        for q in s["questions"]:
            if q["question"] == text:
                return q
    return None


def today(lecture_ids=None):
    now = time.time()
    s = _load(SRS_FILE, {})
    cards = all_cards(lecture_ids)
    due, new = [], []
    for c in cards:
        st = s.get(c["id"])
        if st and st.get("suspended"):
            continue
        if st and st.get("due", 0) <= now:
            due.append(c | {"state": st})
        elif not st:
            new.append(c)
    # 헷갈리는 것 먼저
    new.sort(key=lambda c: c["mark"] != "confused")
    seen_today = sum(1 for v in s.values() if v.get("first_seen", 0) > now - DAY)
    new = new[: max(0, NEW_PER_DAY - seen_today)]
    due.sort(key=lambda c: c["state"]["due"])
    return {"due": due, "new": new, "total": len(cards)}


RATINGS = {"다시": 0, "어려웠어요": 1, "알아요": 2, "쉬웠어요": 3}


def rate(cid, rating):
    """SM-2 간소화. 이전 상태를 돌려줘서 되돌리기에 써요."""
    now = time.time()
    with _lock:
        s = _load(SRS_FILE, {})
        prev = s.get(cid)
        # 헷갈려요 표시·그만 보기로 일부 값만 있는 상태도 기본값과 합쳐요
        st = {"interval": 0, "ease": 2.5, "reps": 0, "first_seen": now, **(prev or {})}
        r = RATINGS[rating]
        if r == 0:
            st["interval"], st["reps"] = 0, 0
            st["ease"] = max(1.3, st["ease"] - 0.2)
            st["due"] = now + 60
        else:
            st["reps"] += 1
            if st["reps"] == 1:
                iv = {1: 1, 2: 1, 3: 3}[r]
            else:
                iv = max(1, st["interval"]) * {1: 1.2, 2: st["ease"], 3: st["ease"] * 1.3}[r]
            st["ease"] = max(1.3, st["ease"] + {1: -0.15, 2: 0, 3: 0.15}[r])
            st["interval"] = round(iv, 2)
            st["due"] = now + iv * DAY
        s[cid] = st
        _save(SRS_FILE, s)
        return {"prev": prev, "state": st}


def suspend(cid, on=True):
    with _lock:
        s = _load(SRS_FILE, {})
        st = s.get(cid, {"first_seen": time.time()})
        st["suspended"] = on
        s[cid] = st
        _save(SRS_FILE, s)


def restore(cid, prev):
    with _lock:
        s = _load(SRS_FILE, {})
        if prev is None:
            s.pop(cid, None)
        else:
            s[cid] = prev
        _save(SRS_FILE, s)


# ---------- LMS 일정·과제 ----------
def save_schedule(school, courses, items):
    with _lock:
        old = _load(SCHED_FILE, {"items": [], "done": []})
        done = set(old.get("done", []))
        _save(
            SCHED_FILE,
            {"school": school, "courses": courses, "items": items, "done": sorted(done), "synced_at": time.time()},
        )
    return {"courses": len(courses), "items": len(items)}


def schedule():
    d = _load(SCHED_FILE, {"items": [], "done": [], "courses": []})
    done = set(d.get("done", []))
    now = time.time()
    keep = []
    try:  # LMS 공지·메시지에서 뽑은 날짜도 같이
        from . import notices

        extra = notices.schedule_items()
    except Exception:  # noqa: BLE001
        extra = []
    old = []
    for it in d.get("items", []) + extra:
        due = it.get("due_ts")
        row = it | {"done": it["id"] in done}
        # 마감 30일 지난 건 목록에서는 숨기고, 달력에서는 지난 달로 넘겨 보면 보이게 따로 줘요
        (old if due and due < now - 30 * DAY else keep).append(row)
    d["items"] = keep
    d["old_items"] = old
    return d


def mark_done(item_id, on=True):
    with _lock:
        d = _load(SCHED_FILE, {"items": [], "done": []})
        done = set(d.get("done", []))
        done.add(item_id) if on else done.discard(item_id)
        d["done"] = sorted(done)
        _save(SCHED_FILE, d)


# ---------- 설정 ----------
def settings():
    return _load(SETTINGS_FILE, {"exam_dates": {}})


def update_settings(**kw):
    with _lock:
        s = settings()
        s.update(kw)
        _save(SETTINGS_FILE, s)
        return s
