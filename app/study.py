"""받아쓰기로 학습 자료 만들기: 섹션 요약, 전체 요약, 핵심 개념, 퀴즈, 플래시카드, 마인드맵, 번역."""
import random
import re

from . import config, llm, store

SYS = "당신은 대학 강의를 정리해주는 한국어 학습 조교입니다. 강의 내용에 근거해서만 답하고, 없는 내용을 지어내지 마세요. 이모지는 쓰지 마세요."


def fmt_time(sec: float) -> str:
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_time(t) -> float:
    if isinstance(t, (int, float)):
        return float(t)
    try:
        parts = [float(x) for x in str(t).strip("[] ").split(":")]
    except ValueError:
        return 0.0
    v = 0.0
    for p in parts:
        v = v * 60 + p
    return v


def chunk_transcript(segs, size=None):
    size = size or config.CHUNK_CHARS
    chunks, cur, n = [], [], 0
    for s in segs:
        cur.append(s)
        n += len(s["text"]) + 8
        if n >= size:
            chunks.append(cur)
            cur, n = [], 0
    if cur:
        chunks.append(cur)
    return chunks


def as_lines(segs):
    return "\n".join(f"[{fmt_time(s['start'])}] {s['text']}" for s in segs)


def _materials_excerpt(lid, limit=3000):
    mats = store.read(lid, "materials", [])
    txt = "\n".join(f"(p.{p['page']}) {p['text']}" for m in mats for p in m["pages"])
    return txt[:limit]


def _transcript_for_llm(lid):
    """번역본이 있으면 한국어 번역을 우선 사용."""
    return store.read(lid, "transcript_ko") or store.read(lid, "transcript", [])


# ---------- 1. 섹션 + 섹션 요약 ----------
def make_sections(lid, progress=None):
    segs = _transcript_for_llm(lid)
    chunks = chunk_transcript(segs)
    sections = []
    for i, ch in enumerate(chunks):
        if progress:
            progress(f"섹션 나누는 중 ({i + 1}/{len(chunks)})")
        try:
            res = llm.ask_json(
                SYS,
                "다음은 강의 받아쓰기의 일부입니다. 각 줄 앞의 [mm:ss]는 시간입니다.\n"
                "내용 흐름에 따라 1~4개의 섹션으로 나누고, 각 섹션마다 시작 시간, 제목, 2~4문장 요약, 핵심 포인트 2~4개를 만드세요.\n"
                "요약과 포인트는 간결하게 쓰세요.\n"
                '형식: [{"start":"mm:ss","title":"...","summary":"...","points":["...","..."]}]\n\n' + as_lines(ch),
                max_tokens=3500,
            )
        except llm.LLMError as e:
            # 이 구간만 실패해도 강의 전체가 실패하지 않게: 받아쓰기 앞부분으로 기본 섹션을 만들어요
            print(f"[study] 섹션 {i + 1} 실패, 기본 섹션으로 대체: {e}")
            body = " ".join(s["text"] for s in ch)
            res = [{"start": fmt_time(ch[0]["start"]), "title": f"{fmt_time(ch[0]['start'])}부터의 내용",
                    "summary": body[:300] + ("…" if len(body) > 300 else ""), "points": []}]
        if isinstance(res, dict):
            res = res.get("sections", [res])
        for s in res:
            st = parse_time(s.get("start", ch[0]["start"]))
            if not (ch[0]["start"] - 1 <= st <= ch[-1]["end"] + 1):
                st = ch[0]["start"]
            sections.append(
                {
                    "start": st,
                    "title": str(s.get("title", "섹션")).strip(),
                    "summary": str(s.get("summary", "")).strip(),
                    "points": [str(p) for p in s.get("points", [])][:6],
                }
            )
    sections.sort(key=lambda s: s["start"])
    store.write(lid, "sections", sections)
    return sections


def _sections_text(sections):
    return "\n\n".join(
        f"[{fmt_time(s['start'])}] {s['title']}\n{s['summary']}\n- " + "\n- ".join(s["points"]) for s in sections
    )


# ---------- 2. 전체 요약 ----------
def make_summary(lid):
    sections = store.read(lid, "sections") or make_sections(lid)
    mats = _materials_excerpt(lid)
    prompt = (
        "아래는 한 강의의 섹션별 요약입니다. 이것을 바탕으로 강의 전체 요약 노트를 마크다운으로 작성하세요.\n"
        "구성: ## 한 줄 요약 / ## 강의 개요 (3~5문장) / ## 주요 내용 (소제목과 글머리표) / ## 시험에 나올 만한 포인트\n"
        "주요 내용의 각 항목 끝에 관련 시간을 (mm:ss) 형태로 붙이세요.\n\n" + _sections_text(sections)
    )
    if mats:
        prompt += "\n\n[참고: 강의자료 일부]\n" + mats
    md = llm.ask(SYS, prompt, max_tokens=2500)
    store.write(lid, "summary", {"markdown": md})
    return md


# ---------- 3. 핵심 개념 ----------
def make_concepts(lid):
    sections = store.read(lid, "sections") or make_sections(lid)
    res = llm.ask_json(
        SYS,
        "아래 강의 섹션 요약에서 핵심 개념/용어를 8~15개 뽑아 정의하세요. 정의는 강의 내용 기준으로 1~3문장.\n"
        "중요도(1~3, 3이 가장 중요)와 처음 등장한 시간도 적으세요.\n"
        '형식: [{"term":"...","definition":"...","importance":3,"time":"mm:ss"}]\n\n' + _sections_text(sections),
        max_tokens=2500,
    )
    if isinstance(res, dict):
        res = res.get("concepts", [])
    concepts = [
        {
            "term": str(c.get("term", "")).strip(),
            "definition": str(c.get("definition", "")).strip(),
            "importance": int(c.get("importance", 2) or 2),
            "time": parse_time(c.get("time", 0)),
        }
        for c in res
        if c.get("term")
    ]
    store.write(lid, "concepts", concepts)
    return concepts


# ---------- 4. 퀴즈 ----------
QUIZ_FMT = (
    '형식: [{"type":"mc","question":"...","choices":["A","B","C","D"],"answer":0,"explanation":"...","time":"mm:ss"},'
    ' {"type":"ox","question":"참/거짓 문장","answer":"O","explanation":"...","time":"mm:ss"},'
    ' {"type":"blank","question":"핵심어가 ____ 로 비워진 문장","answer":"빈칸 정답","explanation":"...","time":"mm:ss"},'
    ' {"type":"short","question":"...","answer":"정답 텍스트","explanation":"...","time":"mm:ss"}]\n'
    "mc의 answer는 정답 보기의 인덱스(0부터), ox의 answer는 \"O\" 또는 \"X\"입니다."
)
DIFFICULTY = {
    "쉬움": "기본 용어와 사실 확인 위주로 쉽게.",
    "보통": "암기와 이해 문제를 섞어서.",
    "어려움": "개념 비교, 적용, 사례 판단 문제 위주로 어렵게. 오답 보기를 매우 그럴듯하게.",
}


def _quiz_prompt(context, n, avoid=None, style=None, difficulty="보통"):
    p = (
        f"아래 강의 내용으로 시험 문제 {n}개를 만드세요. 객관식(mc) 약 55%, O/X(ox) 약 15%, 빈칸(blank) 약 15%, 단답형(short) 약 15%.\n"
        f"난이도: {DIFFICULTY.get(difficulty, DIFFICULTY['보통'])}\n"
        "오답 보기는 그럴듯하게 만드세요. 해설에는 왜 정답인지 설명하세요.\n"
        "time에는 근거가 되는 강의 시간을 적으세요.\n" + QUIZ_FMT
    )
    if style:
        p += "\n\n[아래 기출문제의 스타일과 난이도를 참고하세요]\n" + style[:3000]
    if avoid:
        p += "\n\n[이미 출제된 문제와 겹치지 않게 하세요]\n- " + "\n- ".join(avoid[:40])
    return p + "\n\n" + context


def _clean_quiz(items, lecture_id=None):
    out = []
    for q in items if isinstance(items, list) else items.get("questions", []):
        t = q.get("type", "mc")
        if t == "ox":  # O/X는 보기 2개짜리 객관식으로 처리
            a = str(q.get("answer", "O")).strip().upper()
            q = {**q, "choices": ["O", "X"], "answer": 0 if a in ("O", "참", "TRUE") else 1}
        item = {
            "type": t if t in ("mc", "ox", "blank") else "short",
            "question": str(q.get("question", "")).strip(),
            "explanation": str(q.get("explanation", "")).strip(),
            "time": parse_time(q.get("time", 0)),
            "lecture_id": lecture_id,
        }
        if not item["question"]:
            continue
        if item["type"] in ("mc", "ox"):
            ch = [str(c) for c in q.get("choices", [])]
            try:
                ans = int(q.get("answer", 0))
            except (TypeError, ValueError):
                ans = ch.index(q.get("answer")) if q.get("answer") in ch else 0
            if len(ch) < 2 or not 0 <= ans < len(ch):
                continue
            correct = ch[ans]
            if item["type"] == "mc":  # 정답 위치 섞기 (작은 모델은 0번에 몰리는 경향)
                random.shuffle(ch)
            item["choices"], item["answer"] = ch, ch.index(correct)
        else:
            item["answer"] = str(q.get("answer", "")).strip()
        out.append(item)
    return out


def default_quiz_count(lid):
    """강의 3분당 1문제, 5~12문제."""
    dur = store.meta(lid).get("duration") or 900
    return max(5, min(12, round(dur / 180)))


def make_quiz(lid, n=None, new_set=False, difficulty="보통"):
    n = n or default_quiz_count(lid)
    sections = store.read(lid, "sections") or make_sections(lid)
    sets = store.read(lid, "quiz", [])
    avoid = [q["question"] for s in sets for q in s["questions"]] if new_set else None
    items = llm.ask_json(
        SYS, _quiz_prompt(_sections_text(sections), n, avoid, difficulty=difficulty), temperature=0.7, max_tokens=4000
    )
    qs = _clean_quiz(items, lid)
    name = f"세트 {len(sets) + 1 if new_set or not sets else 1} · {difficulty}"
    if new_set or not sets:
        sets.append({"name": name, "difficulty": difficulty, "questions": qs})
    else:
        sets[0] = {"name": name, "difficulty": difficulty, "questions": qs}
    store.write(lid, "quiz", sets)
    return sets


# ---------- 5. 플래시카드 ----------
def make_flashcards(lid):
    concepts = store.read(lid, "concepts") or make_concepts(lid)
    sections = store.read(lid, "sections", [])
    res = llm.ask_json(
        SYS,
        "아래 개념과 섹션 요약으로 암기용 플래시카드 15~25장을 만드세요. 앞면은 짧은 질문, 뒷면은 간결한 답.\n"
        '형식: [{"front":"...","back":"...","time":"mm:ss"}]\n\n[개념]\n'
        + "\n".join(f"- {c['term']}: {c['definition']}" for c in concepts)
        + "\n\n[섹션]\n"
        + _sections_text(sections),
        max_tokens=3000,
    )
    if isinstance(res, dict):
        res = res.get("cards", [])
    cards = [
        {"front": str(c["front"]).strip(), "back": str(c["back"]).strip(), "time": parse_time(c.get("time", 0))}
        for c in res
        if c.get("front") and c.get("back")
    ]
    store.write(lid, "flashcards", cards)
    return cards


# ---------- 6. 마인드맵 ----------
def make_mindmap_from(sections_text, title):
    md = llm.ask(
        SYS,
        f"아래 강의 내용을 마인드맵용 마크다운 개요로 만드세요. 첫 줄은 '# {title}'.\n"
        "그 아래 ## 대주제 3~7개, 각 대주제 아래 - 글머리표로 하위 개념 2~5개(필요하면 한 단계 더 들여쓰기).\n"
        "각 항목은 10단어 이내로 짧게. 마크다운 개요만 출력하세요.\n\n" + sections_text,
        max_tokens=1500,
    )
    return md.strip().strip("`").removeprefix("markdown").strip()


def make_mindmap(lid):
    sections = store.read(lid, "sections") or make_sections(lid)
    md = make_mindmap_from(_sections_text(sections), store.meta(lid).get("title", "강의"))
    store.write(lid, "mindmap", {"markdown": md})
    return md


# ---------- 6-1. 개념 더 깊게 파고들기 ----------
DEEP_KEYS = ["핵심", "공식", "예시", "차이", "헷갈리는 점", "교수님 강조"]


def dig_deeper(lid, term):
    from .rag import search  # 순환 import 방지

    concepts = store.read(lid, "concepts", [])
    c = next((x for x in concepts if x["term"] == term), {"term": term, "definition": ""})
    hits = search([lid], f"{term} {c.get('definition', '')}", k=6)
    ctx = "\n".join(f"[{fmt_time(h.get('time', 0))}] {h['text']}" for h in hits if h["kind"] == "transcript")
    res = llm.ask_json(
        SYS,
        f"강의에서 '{term}' 개념을 더 깊게 정리하세요. 강의 근거만 사용하고, 해당 내용이 없으면 그 항목은 빈 문자열로 두세요.\n"
        "항목: 핵심(한두 문장), 공식(수식·규칙·법조항 등), 예시, 차이(비슷한 개념과의 차이), 헷갈리는 점, 교수님 강조(강의에서 강조한 말).\n"
        '형식: {"핵심":"...","공식":"...","예시":"...","차이":"...","헷갈리는 점":"...","교수님 강조":"...","time":"mm:ss"}\n\n'
        f"[개념] {term}: {c.get('definition', '')}\n\n[강의 근거]\n{ctx}",
        max_tokens=1500,
    )
    out = {k: str(res.get(k, "")).strip() for k in DEEP_KEYS} | {"time": parse_time(res.get("time", c.get("time", 0)))}
    deeper = store.read(lid, "deeper", {})
    deeper[term] = out
    store.write(lid, "deeper", deeper)
    return out


# ---------- 7. 번역 (외국어 강의 → 한국어) ----------
def _translations(res, n):
    """모델이 돌려준 여러 모양을 {번호: 번역}으로: [{"i":0,"ko":".."}] · {"0":".."} · {"translations":[..]} · [".."]"""
    if isinstance(res, dict):
        inner = next((v for v in res.values() if isinstance(v, list)), None)
        if inner is not None and not all(str(k).isdigit() for k in res):
            res = inner
        else:
            return {int(k): str(v) for k, v in res.items() if str(k).isdigit() and isinstance(v, (str, int, float))}
    out = {}
    if isinstance(res, list):
        for j, r in enumerate(res):
            if isinstance(r, dict):
                k = r.get("i", r.get("id", r.get("index", j)))
                v = r.get("ko") or r.get("text") or r.get("translation")
                if v is not None and str(k).isdigit():
                    out[int(k)] = str(v)
            elif isinstance(r, str) and len(res) == n:
                out[j] = r
    return out


def translate_transcript(lid, progress=None, batch=30):
    segs = store.read(lid, "transcript", [])
    title = store.meta(lid).get("title", "")
    out, translated = [], 0
    for i in range(0, len(segs), batch):
        if progress:
            progress(f"번역 중 ({i // batch + 1}/{(len(segs) + batch - 1) // batch})")
        part = segs[i : i + batch]
        numbered = "\n".join(f"{j}\t{s['text']}" for j, s in enumerate(part))
        ko = {}
        for _ in range(2):  # 형식이 틀리거나 빠진 줄이 많으면 한 번 더
            try:
                res = llm.ask_json(
                    f"당신은 대학 강의 전문 번역가입니다. 강의 제목: '{title}'. 그 분야의 표준 한국어 전공 용어를 쓰고 "
                    "(예: 선형대수의 elimination → 소거법), 처음 나오는 전공 용어는 괄호에 원어를 남기세요.",
                    "다음 각 줄(번호\\t문장)을 자연스러운 한국어로 번역하세요. 모든 번호를 빠짐없이.\n"
                    '형식: [{"i":0,"ko":"번역"}, {"i":1,"ko":"번역"}]\n\n' + numbered,
                    max_tokens=4000,
                )
                got = _translations(res, len(part))
            except llm.LLMError:
                got = {}
            ko.update(got)
            if len(ko) >= len(part) * 0.8:
                break
        for j, s in enumerate(part):
            t = ko.get(j)
            if t and re.search("[가-힣]", t):
                translated += 1
            out.append({**s, "text": t or s["text"], "orig": s["text"]})
    if segs and translated < len(segs) * 0.5:
        # 대부분 번역되지 않았는데 '완료'로 보이지 않게
        raise llm.LLMError(f"번역이 거의 되지 않았어요 ({translated}/{len(segs)}줄). AI 모델 연결을 확인하고 '한국어로 번역'을 다시 눌러 주세요.")
    store.write(lid, "transcript_ko", out)
    return out


# ---------- 전체 파이프라인 ----------
def generate_all(lid, progress):
    m = store.meta(lid)
    ko = store.read(lid, "transcript_ko")
    bad_ko = ko and sum(1 for s in ko if re.search("[가-힣]", s.get("text", ""))) < len(ko) * 0.5  # 예전 버그로 영어 그대로 저장된 번역
    if m.get("language") and m["language"] != "ko" and (not ko or bad_ko):
        try:
            translate_transcript(lid, progress)
        except llm.LLMError as e:  # 번역이 안 돼도 학습자료(한국어)는 원문으로 계속 만들어요
            print(f"[study] 번역 실패, 원문으로 계속: {e}")
            if bad_ko:
                (store.lecture_dir(lid) / "transcript_ko.json").unlink(missing_ok=True)
    make_sections(lid, progress)
    steps = [
        ("요약 노트 작성 중", make_summary),
        ("핵심 개념 정리 중", make_concepts),
        ("퀴즈 만드는 중", make_quiz),
        ("플래시카드 만드는 중", make_flashcards),
        ("마인드맵 만드는 중", make_mindmap),
    ]
    for label, fn in steps:
        progress(label)
        try:
            fn(lid)
        except llm.LLMError as e:
            print(f"[study] {label} 실패: {e}")
