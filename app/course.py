"""여러 강의 묶음: 전체 범위 개념·퀴즈·마인드맵, A4 시험지."""
import json
import math
import time
import uuid

from . import config, llm, store, study

EXAMS = config.DATA_DIR / "exams"
EXAMS.mkdir(parents=True, exist_ok=True)
COURSE = config.DATA_DIR / "course"
COURSE.mkdir(parents=True, exist_ok=True)


def _lecture_digest(lid, limit):
    m = store.meta(lid)
    secs = store.read(lid, "sections", [])
    body = study._sections_text(secs)[:limit]
    return f"### {m.get('title', lid)}\n{body}"


def _range_text(lecture_ids, total=10000):
    per = max(1500, total // max(1, len(lecture_ids)))
    return "\n\n".join(_lecture_digest(l, per) for l in lecture_ids)


def course_overview(lecture_ids, progress=None):
    key = "-".join(sorted(lecture_ids))
    titles = [store.meta(l).get("title", l) for l in lecture_ids]
    text = _range_text(lecture_ids)
    if progress:
        progress("범위 전체 개념 정리 중")
    concepts = llm.ask_json(
        study.SYS,
        "아래 여러 강의의 요약에서, 범위 전체를 관통하는 핵심 개념 12~20개를 뽑아 정의하고, 어느 강의에서 나왔는지 적으세요.\n"
        '형식: [{"term":"...","definition":"...","lecture":"강의 제목","importance":3}]\n\n' + text,
        max_tokens=3000,
    )
    if progress:
        progress("범위 마인드맵 만드는 중")
    mind = study.make_mindmap_from(text, " · ".join(titles)[:60])
    if progress:
        progress("범위 퀴즈 만드는 중")
    quiz = study._clean_quiz(
        llm.ask_json(study.SYS, study._quiz_prompt(text, 15), temperature=0.7, max_tokens=5000)
    )
    out = {
        "lecture_ids": lecture_ids,
        "titles": titles,
        "concepts": concepts if isinstance(concepts, list) else concepts.get("concepts", []),
        "mindmap": mind,
        "quiz": quiz,
        "created": time.time(),
    }
    (COURSE / f"{abs(hash(key)) % 10**10}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def make_exam(lecture_ids, n=20, title="중간고사 대비 모의고사", past_exam_text="", progress=None):
    """강의별로 문제 수를 나눠 만들고 합쳐서 시험지를 만들어요."""
    per = [max(1, math.ceil(n / len(lecture_ids)))] * len(lecture_ids)
    questions = []
    for i, lid in enumerate(lecture_ids):
        if progress:
            progress(f"문제 출제 중 ({i + 1}/{len(lecture_ids)})")
        secs = store.read(lid, "sections") or study.make_sections(lid)
        items = llm.ask_json(
            study.SYS,
            study._quiz_prompt(study._sections_text(secs), per[i], style=past_exam_text),
            temperature=0.6,
            max_tokens=5000,
        )
        questions += study._clean_quiz(items, lid)
    questions = questions[:n]
    # 객관식 먼저, 단답형 뒤로
    questions.sort(key=lambda q: q["type"] != "mc")
    eid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    exam = {
        "id": eid,
        "title": title,
        "lecture_ids": lecture_ids,
        "lectures": [store.meta(l).get("title", l) for l in lecture_ids],
        "questions": questions,
        "created": time.time(),
    }
    (EXAMS / f"{eid}.json").write_text(json.dumps(exam, ensure_ascii=False, indent=1), encoding="utf-8")
    return exam


def get_exam(eid):
    f = (EXAMS / f"{eid}.json").resolve()
    if EXAMS.resolve() not in f.parents or not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def list_exams():
    out = []
    for f in sorted(EXAMS.glob("*.json"), reverse=True):
        e = json.loads(f.read_text(encoding="utf-8"))
        out.append({k: e[k] for k in ("id", "title", "lectures", "created")} | {"count": len(e["questions"])})
    return out
