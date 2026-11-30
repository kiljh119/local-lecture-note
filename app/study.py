"""받아쓰기로 학습 자료 만들기: 섹션 요약, 전체 요약, 핵심 개념, 퀴즈, 플래시카드, 마인드맵, 번역."""
import random
import re

from . import config, llm, store

SYS = ("당신은 대학 강의를 정리해주는 한국어 학습 조교입니다. 강의 내용에 근거해서만 답하고, 없는 내용을 지어내지 마세요. 이모지는 쓰지 마세요. "
       "수학·과학 강의의 식·기호·행렬은 말로 풀지 말고 LaTeX로 쓰세요: 글 속 짧은 식은 $...$ (예: $A^{-1}$, $E_{21}A=U$), "
       "따로 보여줄 큰 식·행렬은 $$...$$ (예: $$\\begin{bmatrix}1&0\\\\-3&1\\end{bmatrix}$$). JSON 문자열 안에서는 역슬래시를 두 번(\\\\) 쓰세요.")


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
    return store.transcript(lid)


# ---------- 1. 섹션 + 섹션 요약 ----------
def make_sections(lid, progress=None):
    segs = _transcript_for_llm(lid)
    chunks = chunk_transcript(segs)
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def one(i, ch):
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
        got = []
        for s in res if isinstance(res, list) else []:
            if not isinstance(s, dict):
                continue
            st = parse_time(s.get("start", ch[0]["start"]))
            if not (ch[0]["start"] - 1 <= st <= ch[-1]["end"] + 1):
                st = ch[0]["start"]
            got.append(
                {
                    "start": st,
                    "title": str(s.get("title", "섹션")).strip(),
                    "summary": str(s.get("summary", "")).strip(),
                    "points": [str(p) for p in s.get("points", [])][:6],
                }
            )
        return got

    # 구간 2개씩 동시에 (내장 엔진은 동시에 2개를 처리해요)
    sections, done = [], 0
    if progress:
        progress(f"섹션 나누는 중 (0/{len(chunks)})")
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(one, i, ch) for i, ch in enumerate(chunks)]
        for f in as_completed(futs):
            sections += f.result()
            done += 1
            if progress:
                progress(f"섹션 나누는 중 ({done}/{len(chunks)})")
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
    dur = store.meta(lid).get("duration") or 1800
    n_lo, n_hi = max(8, round(dur / 180)), min(25, max(12, round(dur / 130)))  # 강의 길이에 맞춰 (52분 → 약 17~24개)
    from concurrent.futures import ThreadPoolExecutor

    def ask_part(secs, lo, hi):
        prompt = (f"아래 강의 섹션 요약에서 핵심 개념/용어를 {lo}~{hi}개 뽑으세요. 반드시 [ ]로 감싼 배열로.\n"
                  "이 강의에서만 다룬 구체적인 개념을 고르세요: 기법·모델·수식·변수·실험 결과·비교 포인트처럼 시험에 나올 만한 것. "
                  "'가우시안 분포', '조건부 분포' 같은 배경 상식은 강의에서 따로 설명한 경우에만.\n"
                  "- term: '한국어 (English)' 꼴 (영어 용어가 있으면)\n"
                  "- definition: 강의에서 설명한 방식대로 1~3문장\n"
                  "- general: 교과서·사전식 일반 정의 1문장\n"
                  "- aliases: 다른 이름·약어 (없으면 빈 배열)\n"
                  "- includes: 이 개념에 포함되는(하위) 개념, prereq: 먼저 알아야 할 개념, compare: 비교·대조되는 개념 — 각각 0~3개. "
                  "이 목록의 다른 term이면 term 그대로, 아니면 '한국어 (English)' 꼴\n"
                  "- importance: 1~3 (3이 가장 중요), time: 처음 나온 시간 mm:ss\n"
                  "- emphasized: 강사가 실제로 '중요하다·꼭 알아야 한다·시험에 나온다'고 말한 개념만 true (많아도 3~4개)\n"
                  '형식: [{"term":"...","definition":"...","general":"...","aliases":["..."],"includes":["..."],"prereq":["..."],'
                  '"compare":["..."],"importance":3,"emphasized":false,"time":"mm:ss"}]\n\n'
                  + _sections_text(secs))
        for _ in range(2):  # 비어 있으면 한 번 더 (빈 결과는 저장하지 않아요)
            try:
                got = [c for c in llm.as_list(llm.ask_json(SYS, prompt, max_tokens=6000), "concepts", "terms") if c.get("term")]
            except llm.LLMError:
                got = []
            if got:
                return got
        return []

    # 긴 강의는 앞·뒤 절반씩 나눠 동시에 뽑고 합쳐요 (한 번에 많이 뽑으라면 적게·뭉뚱그려 뽑아서)
    if len(sections) >= 6:
        half = len(sections) // 2
        with ThreadPoolExecutor(max_workers=2) as ex:
            parts = list(ex.map(lambda x: ask_part(*x), [(sections[:half], (n_lo + 1) // 2, (n_hi + 1) // 2),
                                                        (sections[half:], n_lo // 2, n_hi // 2)]))
    else:
        parts = [ask_part(sections, n_lo, n_hi)]
    res, seen = [], set()
    for c in [c for part in parts for c in part]:
        key = re.sub(r"\s|\(.*?\)", "", str(c["term"])).lower()
        if key and key not in seen:
            seen.add(key)
            res.append(c)
    if not res:
        raise llm.LLMError("핵심 개념을 뽑지 못했어요")
    concepts = [
        {
            "term": str(c.get("term", "")).strip(),
            "definition": str(c.get("definition", "")).strip(),
            "general": str(c.get("general") or "").strip(),
            "aliases": [str(a).strip() for a in (c.get("aliases") or []) if str(a).strip()][:4],
            "related": [str(a).strip() for a in (c.get("related") or []) if str(a).strip()][:4],
            **{k: [str(a).strip() for a in (c.get(k) or []) if str(a).strip()][:3] for k in ("includes", "prereq", "compare")},
            "importance": int(c.get("importance", 2) or 2),
            "emphasized": c.get("emphasized") is True or str(c.get("emphasized")).lower() == "true",
            "time": parse_time(c.get("time", 0)),
        }
        for c in res
        if c.get("term")
    ]
    segs = store.read(lid, "transcript", [])
    try:  # 2단계: 강의에서 실제로 설명한 줄로 정의를 구체적으로
        concepts = refine_concepts(lid, concepts, segs)
    except Exception as e:  # noqa: BLE001
        print(f"[study] 개념 다듬기 실패: {e}")
    # '강사 강조'는 AI 말 대신 받아쓰기로 확인: 이 개념이 나온 곳 근처에서 실제로 '중요·핵심·꼭·시험·기억'이라고 했는지
    emph = re.compile(r"(중요|핵심|꼭 (알|기억|이해)|반드시|시험|기억하세요|강조|important|key point|exam)")
    nospace = [re.sub(r"\s", "", (x.get("text") or "")).lower() for x in segs]
    for c in concepts:
        keys = [re.sub(r"\s", "", w) for w in _keywords(c)]
        hit = False
        for k, s in enumerate(segs):
            if any(w in nospace[k] for w in keys):
                around = " ".join((x.get("text") or "") for x in segs[max(0, k - 1): k + 2])
                if emph.search(around.lower()):
                    hit = True
                    break
        c["emphasized"] = hit
    store.write(lid, "concepts", concepts)
    return concepts


def refine_concepts(lid, concepts, segs):
    """2단계: 개념마다 강의에서 실제로 설명한 줄들(앞뒤 문맥 포함)을 보여주고 정의를 구체적으로 다시 써요.
    무엇인지 + 어떻게/왜 + 강의에 나온 예시·수치까지 2~3문장. (섹션 요약만 보고 쓰면 뭉뚱그려져서)"""
    from concurrent.futures import ThreadPoolExecutor

    if not segs:
        return concepts

    def context(c):
        lines = []
        for t, _ in concept_quotes(segs, c, 4):
            k = next((i for i, s in enumerate(segs) if s["start"] == t), None)
            if k is not None:
                lines.append(f"[{fmt_time(t)}] " + " ".join(s["text"] for s in segs[max(0, k - 1): k + 3]))
        return "\n".join(lines)[:1600]

    def one(batch):
        body = "\n\n".join(f"### {i}. {c['term']}\n현재 정의: {c['definition']}\n강의에서 설명한 부분:\n{context(c) or '(없음)'}"
                           for i, c in enumerate(batch))
        try:
            res = llm.ask_json(
                SYS,
                "아래 개념마다 '강의에서 설명한 부분'을 근거로 정의를 다시 쓰세요.\n"
                "- definition: 2~3문장. 무엇인지 + 어떻게 동작하는지/왜 필요한지 + 강의에 나온 구체적인 예시·비유·수치·수식이 있으면 그것까지. "
                "'~입니다' 대신 '~이다'로 끝나는 사전식 문체. 뭉뚱그린 말('중요한 개념이다', '사용된다')은 쓰지 마세요.\n"
                "- general: 교과서식 일반 정의 1문장\n"
                "- aliases: 다른 이름·약어\n"
                '형식: [{"i":0,"definition":"...","general":"...","aliases":["..."]}]\n\n' + body,
                max_tokens=2600, temperature=0.3)
            return {int(r.get("i", -1)): r for r in llm.as_list(res, "concepts") if str(r.get("i", "")).lstrip("-").isdigit()}
        except llm.LLMError:
            return {}

    batches = [concepts[k:k + 5] for k in range(0, len(concepts), 5)]
    with ThreadPoolExecutor(max_workers=2) as ex:
        for batch, got in zip(batches, ex.map(one, batches)):
            for i, c in enumerate(batch):
                r = got.get(i) or {}
                d = str(r.get("definition") or "").strip()
                if len(d) >= len(c["definition"]) * 0.8 and len(d) >= 30:  # 더 짧아지면 원래 것 유지
                    c["definition"] = d
                if str(r.get("general") or "").strip():
                    c["general"] = str(r["general"]).strip()
                al = [str(a).strip() for a in (r.get("aliases") or []) if str(a).strip()]
                if al:
                    c["aliases"] = al[:4]
    return concepts


def _keywords(concept):
    """'운영체제 (Operating System)' → ['운영체제', 'operating system', 별칭…] (2글자 이상)."""
    t = concept.get("term", "")
    words = [re.sub(r"\(.*?\)", "", t).strip()] + re.findall(r"\(([^)]+)\)", t) + list(concept.get("aliases") or [])
    return [w.lower() for w in words if len(w.strip()) >= 2]


def concept_quotes(segs, concept, n=4):
    """'강의에서 한 말': 받아쓰기에서 이 개념이 나온 줄들 (시간, 글). AI 없이 바로 찾아요."""
    keys = _keywords(concept)
    hits = []
    for s in segs:
        txt = (s.get("orig") or s.get("text") or "").strip()
        low = txt.lower()
        if not any(k in low for k in keys):
            continue
        # 설명하는 줄일수록 위로: '~란/~라는/~은 …이다', 'is/means/called', 적당한 길이. 인사·제목만 있는 줄은 아래로
        score = min(len(txt), 80) / 80
        if re.search(r"(이?란|라는|라고|이라고|뜻|의미|정의|말해|이다|입니다|합니다|is |means|called|refers|defin)", low):
            score += 1
        if re.search(r"(안녕하세요|진행할|강의를 시작|오늘은)", txt):
            score -= 1
        hits.append((score, s["start"], txt))
    hits.sort(key=lambda h: -h[0])
    out = []
    for score, t, txt in hits:  # 점수 높은 순으로, 너무 가까운 시간은 하나만
        if all(abs(t - t2) > 20 for t2, _ in out):
            out.append((t, txt))
        if len(out) >= n:
            break
    return sorted(out)


# ---------- 4. 퀴즈 ----------
QUIZ_FMT = (
    '형식: [{"type":"mc","question":"...","choices":["A","B","C","D"],"answer":0,"explanation":"...","concept":"개념 이름","time":"mm:ss"},'
    ' {"type":"ox","question":"참/거짓 문장","answer":"O","explanation":"...","concept":"개념 이름","time":"mm:ss"},'
    ' {"type":"blank","question":"핵심어가 ____ 로 비워진 문장","answer":"빈칸 정답","explanation":"...","concept":"개념 이름","time":"mm:ss"},'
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
        "time에는 근거가 되는 강의 시간을 적으세요. concept에는 그 문제가 묻는 핵심 개념 이름을 적으세요.\n"
        "강의 주제·발표자 이름·강의 순서 같은 뻔한 문제는 내지 말고, 개념의 정의·원리·이유·비교·적용(수식·예시 계산 포함)을 묻는 문제를 내세요.\n"
        + QUIZ_FMT + '\n모든 문제에 "concept":"개념 이름" 을 넣으세요.'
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
            "concept": str(q.get("concept") or "").strip()[:60],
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
    """강의 2.5분당 1문제, 5~20문제 (52분 → 20문제)."""
    dur = store.meta(lid).get("duration") or 900
    return max(5, min(20, round(dur / 150)))


def make_quiz(lid, n=None, new_set=False, difficulty="보통"):
    n = n or default_quiz_count(lid)
    sections = store.read(lid, "sections") or make_sections(lid)
    sets = store.read(lid, "quiz", [])
    avoid = [q["question"] for s in sets for q in s["questions"]] if new_set else None
    from concurrent.futures import ThreadPoolExecutor

    # 문제가 많으면 강의 앞·뒤 절반씩 나눠 2개 동시에 (한 번에 길게 쓰다 끊기지 않게)
    parts = [sections] if n <= 10 or len(sections) < 2 else [sections[: len(sections) // 2], sections[len(sections) // 2:]]
    counts = [n] if len(parts) == 1 else [n // 2 + n % 2, n // 2]

    def one(args):
        secs, k = args
        try:
            items = llm.ask_json(SYS, _quiz_prompt(_sections_text(secs), k, avoid, difficulty=difficulty),
                                 temperature=0.7, max_tokens=500 + 380 * k)
            return _clean_quiz(llm.as_list(items, "questions", "quiz"), lid)
        except llm.LLMError:
            return []
    with ThreadPoolExecutor(max_workers=2) as ex:
        qs = [q for part in ex.map(one, zip(parts, counts)) for q in part][:n]
    if not qs:
        raise llm.LLMError("퀴즈를 만들지 못했어요")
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
    prompt = ("아래 개념과 섹션 요약으로 암기용 플래시카드 15~25장을 만드세요. 앞면은 짧은 질문, 뒷면은 간결한 답. 반드시 [ ]로 감싼 배열로.\n"
              '형식: [{"front":"...","back":"...","time":"mm:ss"}]\n\n[개념]\n'
              + "\n".join(f"- {c['term']}: {c['definition']}" for c in concepts)
              + "\n\n[섹션]\n"
              + _sections_text(sections))
    cards = []
    for _ in range(2):  # 비어 있으면 한 번 더 (빈 결과는 저장하지 않아요)
        cards = [
            {"front": str(c["front"]).strip(), "back": str(c["back"]).strip(), "time": parse_time(c.get("time", 0))}
            for c in llm.as_list(llm.ask_json(SYS, prompt, max_tokens=3500), "cards", "flashcards")
            if c.get("front") and c.get("back")
        ]
        if cards:
            break
    if not cards:
        raise llm.LLMError("플래시카드를 만들지 못했어요")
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


_LINE = re.compile(r"^\s*\[?(\d{1,3})\]?\s*[\t:.)\-–|]\s*(.+?)\s*$")


def _words(s, k=2):
    return [w for w in re.findall(r"[a-z0-9']+", (s or "").lower())][:k]


def _parse_lines(text, n, part=None):
    """'번호<탭>원문 첫 두 단어<탭>번역' 줄들 → {번호: 번역}.
    모델이 짧은 줄을 건너뛰어 번호가 밀려도, 따라 적은 첫 단어로 원래 줄을 찾아 제자리에 넣어요."""
    out = {}
    for line in (text or "").splitlines():
        m = _LINE.match(line)
        if not m or not m.group(2).strip():
            continue
        j = int(m.group(1))
        fields = [f.strip() for f in m.group(2).split("\t") if f.strip()]
        kos = [f for f in fields if re.search("[가-힣]", f)]
        ko = max(kos, key=len) if kos else fields[-1]  # 탭으로 쪼개져 오면 가장 긴 한국어 조각
        echo = next((f for f in fields if not re.search("[가-힣]", f)), "")  # 영어 원문을 따라 적었으면 줄 확인에 써요
        if part is not None and echo:
            ew = _words(echo)
            if ew and (j >= n or _words(part[j]["text"], len(ew)) != ew):
                # 번호가 어긋남 → 첫 단어가 같은 줄을 가까운 곳에서 찾아요
                cands = [k for k in range(n) if _words(part[k]["text"], len(ew)) == ew]
                if not cands:
                    continue  # 어느 줄인지 모르면 버리고 (빠진 줄 채우기에서 다시 번역)
                j = min(cands, key=lambda k: abs(k - min(j, n - 1)))
        if j < n and re.search("[가-힣]", ko):
            out.setdefault(j, ko.strip('"'))
    if len(out) < n * 0.5 and ("[" in text or "{" in text):
        try:
            out.update({k: v for k, v in _translations(llm._extract_json(text), n).items() if k not in out})
        except llm.LLMError:
            pass
    return out


def _translate_batch(title, part, before=()):
    """part: 번역할 줄들, before: 바로 앞 줄들(문맥 참고용, 번역 안 함). {줄 번호: 번역}."""
    numbered = "\n".join(f"{j}\t{s['text']}" for j, s in enumerate(part))
    system = (f"당신은 대학 강의 전문 번역가입니다. 강의 제목: '{title}'. 그 분야의 표준 한국어 전공 용어를 쓰고 "
              "(예: 선형대수의 elimination → 소거법), 처음 나오는 전공 용어는 괄호에 원어를 남기세요.")
    ctx = ("[앞 내용 — 참고만, 번역하지 마세요]\n" + " ".join(s["text"] for s in before) + "\n\n") if before else ""
    rules = ("번호 하나가 문장 하나예요. 번호마다 그 문장만 번역하고, 앞뒤 문장을 합치거나 당겨오지 마세요. "
             "짧은 문장(예: Okay., Why?)도 꼭 번역하세요.\n"
             "출력: 한 줄에 하나씩 '번호<탭>번역'. 번호는 그대로, 빠짐없이, 다른 말·따옴표·JSON 없이.\n\n")
    ko = {}
    for _ in range(2):  # 빠진 줄이 많으면 빠진 줄만 한 번 더
        todo = [j for j in range(len(part)) if j not in ko]
        lines = numbered if not ko else "\n".join(f"{j}\t{part[j]['text']}" for j in todo)
        try:
            text = llm.ask(system, ctx + "각 줄(번호<탭>문장)을 자연스러운 한국어로 번역하세요.\n" + rules + lines,
                           temperature=0.2, max_tokens=120 + 100 * len(todo))
            got = _parse_lines(text, len(part), part)
            ko.update({k: v for k, v in got.items() if re.search("[가-힣]", v)})
        except llm.LLMError:
            pass
        if len(ko) >= len(part) * 0.9:
            break
    return ko


def fix_terms(lid, progress=None):
    """받아쓰기에서 잘못 들은 전문 용어·고유명사 바로잡기 (예: 뉴립스 → NeurIPS, 속사과정 → 석사 과정).
    AI가 구간마다 '틀린 말 → 맞는 말'을 찾고, 확실한 것만 전체에 바꿔요. 원래 글은 raw에 남겨요."""
    from concurrent.futures import ThreadPoolExecutor

    segs = store.read(lid, "transcript", [])
    if not segs or any(s.get("raw") for s in segs):
        return {}
    title = store.meta(lid).get("title", "")
    chunks = chunk_transcript(segs)
    if progress:
        progress(f"용어 바로잡는 중 (0/{len(chunks)})")

    def one(ch):
        text = " ".join(s["text"] for s in ch)
        try:
            res = llm.ask_json(
                SYS,
                f"다음은 '{title}' 강의를 음성 인식으로 받아쓴 글이에요. 잘못 알아들은 전문 용어·고유명사·학회·사람 이름만 찾아 주세요. "
                "예: '뉴립스'→'NeurIPS', '속사과정'→'석사 과정', '클라이드'→'DALL-E'. "
                "문맥상 확실한 것만, 글에 그대로 있는 틀린 말을 적으세요. 말투·띄어쓰기·영어 음차(로스, 레이턴트 등 강사가 실제로 그렇게 말한 것)는 바꾸지 마세요.\n"
                '형식: [{"wrong":"글에 있는 그대로","right":"올바른 말"}]  (없으면 [])\n\n' + text[:6000],
                max_tokens=800, temperature=0.1)
            return [r for r in llm.as_list(res, "fixes") if r.get("wrong") and r.get("right")]
        except llm.LLMError:
            return []

    from difflib import SequenceMatcher

    full = " ".join(s["text"] for s in segs)
    hangul = lambda x: bool(re.fullmatch(r"[가-힣\s]+", x))  # noqa: E731
    latin = lambda x: bool(re.fullmatch(r"[A-Za-z0-9\s\-.&]+", x))  # noqa: E731

    def safe(w, ok):
        """확실한 오인식 고침만: 수식·번역·추측은 빼요."""
        if not (2 <= len(w) <= 30) or w == ok or w not in full:
            return False
        if re.search(r"[$\\{}^_]", ok) or w in ok or ok in w:  # 수식 넣기, 'VA'→'VAE' 같은 겹침
            return False
        sim = SequenceMatcher(None, w.replace(" ", ""), ok.replace(" ", "")).ratio()
        if hangul(w) and hangul(ok):  # 한글 → 한글: 철자가 비슷할 때만 (가오시한→가우시안 O, 펑션→함수 X)
            return sim >= 0.5
        if hangul(w) and latin(ok):  # 한글 → 영어: 드물게 나온 고유명사만 (뉴립스→NeurIPS). 자주 나오면 강사가 실제로 그렇게 말한 것
            return sum(c.isupper() for c in ok) >= 2 and len(ok.split()) <= 3 and full.count(w) <= 2
        if latin(w) and latin(ok):  # 영어 → 영어: 철자가 비슷할 때만 (MSA→MSE)
            return sim >= 0.6
        return False

    fixes = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        for k, res in enumerate(ex.map(one, chunks)):
            for r in res:
                w, ok = str(r["wrong"]).strip(), str(r["right"]).strip()
                if safe(w, ok):
                    fixes[w] = ok
            if progress:
                progress(f"용어 바로잡는 중 ({k + 1}/{len(chunks)})")
    if fixes:
        for s in segs:
            new = s["text"]
            for w, ok in sorted(fixes.items(), key=lambda x: -len(x[0])):
                if latin(w):  # 영어는 낱말 단위로만
                    new = re.sub(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", ok, new)
                else:
                    new = new.replace(w, ok)
            if new != s["text"]:
                s["raw"] = s["text"]
                s["text"] = new
        store.write(lid, "transcript", segs)
        store.update_meta(lid, term_fixes=fixes)
    return fixes


def sentence_groups(raw, max_lines=4):
    """받아쓰기 줄(문장 중간에서 끊김)을 문장 단위로 묶은 줄 번호 목록. 번역·화면 표시에 같이 써요."""
    out, cur = [], []
    for i, s in enumerate(raw):
        cur.append(i)
        t = s["text"].rstrip()
        gap = i + 1 < len(raw) and raw[i + 1]["start"] - s.get("end", s["start"]) > 2.5
        end = re.search(r"[.?!][\"')\]]?$", t) or re.search(r"(습니다|입니다|니다|어요|아요|에요|예요|죠|네요|군요|거든요)$", t)
        if end or gap or len(cur) >= max_lines or i == len(raw) - 1:
            out.append(cur)
            cur = []
    return out


def _is_ko(t):
    return bool(t) and bool(re.search("[가-힣]", t))


def translate_transcript(lid, progress=None, batch=20, workers=2):
    """받아쓰기를 한국어로. 묶음 2개씩 동시에 (내장 엔진은 동시에 2개를 처리해요), 짧은 줄 형식으로 받아 빨라요.
    끝나고 빠진 줄은 작은 묶음으로 한 번 더 채워요."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    raw = store.read(lid, "transcript", [])
    title = store.meta(lid).get("title", "")
    # 받아쓰기는 한 문장이 여러 줄로 끊겨 있어서, 줄마다 번역하면 AI가 문장 단위로 번역하다 한 줄씩 밀려요.
    # → 끊긴 줄을 문장으로 다시 묶어 문장마다 번역하고, 문장이 시작하는 줄에 번역을 달아요.
    sent = sentence_groups(raw)
    segs = [{"text": " ".join(raw[i]["text"].strip() for i in g), "start": raw[g[0]]["start"]} for g in sent]
    starts = list(range(0, len(segs), batch))
    ko_all = {}
    if progress and starts:
        progress(f"번역 중 (0/{len(starts)})")

    def run(jobs, label):
        done = 0
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = {ex.submit(_translate_batch, title, [segs[i] for i in idx], segs[max(0, idx[0] - 2): idx[0]]): idx
                    for idx in jobs}
            for f in as_completed(futs):
                idx = futs[f]
                for j, t in f.result().items():
                    ko_all[idx[j]] = t
                done += 1
                if progress:
                    progress(f"{label} ({done}/{len(jobs)})")

    run([list(range(s, min(s + batch, len(segs)))) for s in starts], "번역 중")
    # 빠진 줄 채우기: 연속된 빈 줄끼리 8줄씩
    missing = [i for i in range(len(segs)) if not _is_ko(ko_all.get(i)) and re.search("[A-Za-z]", segs[i]["text"])]
    if missing:
        groups, cur = [], []
        for i in missing:
            if cur and (i != cur[-1] + 1 or len(cur) >= 8):
                groups.append(cur)
                cur = []
            cur.append(i)
        groups.append(cur)
        run(groups, "빠진 줄 번역 중")
    out, translated = [None] * len(raw), 0
    for k, g in enumerate(sent):
        t = ko_all.get(k)
        first = raw[g[0]]
        if _is_ko(t):
            translated += 1
            out[g[0]] = {**first, "text": t, "orig": first["text"]}
        else:  # 번역 못 한 문장은 표시해서 화면에서 원문을 두 번 보여주지 않게
            out[g[0]] = {**first, "text": first["text"], "orig": first["text"], "untranslated": True}
        for i in g[1:]:  # 같은 문장의 뒷부분 줄: 번역은 문장 첫 줄에 있어요
            out[i] = {**raw[i], "text": "", "orig": raw[i]["text"], "cont": True}
    if sent and translated < len(sent) * 0.5:
        # 대부분 번역되지 않았는데 '완료'로 보이지 않게
        raise llm.LLMError(f"번역이 거의 되지 않았어요 ({translated}/{len(sent)}문장). AI 모델 연결을 확인하고 '한국어로 번역'을 다시 눌러 주세요.")
    store.write(lid, "transcript_ko", out)
    return out


# ---------- 전체 파이프라인 ----------
def generate_all(lid, progress):
    """섹션 → 요약·개념·퀴즈·카드·마인드맵(2개씩 동시에) → 받아쓰기 번역(마지막).
    학습자료는 영어 원문으로도 한국어로 잘 만들어져서, 오래 걸리는 번역을 맨 뒤로 보내 공부할 자료를 먼저 볼 수 있어요."""
    from concurrent.futures import ThreadPoolExecutor

    m = store.meta(lid)
    ko = store.read(lid, "transcript_ko")
    heads = [s for s in (ko or []) if not s.get("cont")]
    bad_ko = bool(heads) and sum(1 for s in heads if re.search("[가-힣]", s.get("text", ""))) < len(heads) * 0.5  # 예전 버그로 영어 그대로 저장된 번역
    if bad_ko:
        (store.lecture_dir(lid) / "transcript_ko.json").unlink(missing_ok=True)
    try:  # 잘못 들은 용어 먼저 바로잡기 (뉴립스 → NeurIPS)
        fix_terms(lid, progress)
    except Exception as e:  # noqa: BLE001
        print(f"[study] 용어 바로잡기 실패: {e}")
    make_sections(lid, progress)
    steps = [
        ("요약 노트", make_summary),
        ("핵심 개념", make_concepts),
        ("퀴즈", make_quiz),
        ("플래시카드", make_flashcards),
        ("마인드맵", make_mindmap),
    ]
    done = []

    def run(label, fn):
        try:
            fn(lid)
        except llm.LLMError as e:
            print(f"[study] {label} 실패: {e}")
        done.append(label)
        progress(f"학습자료 만드는 중 ({len(done)}/{len(steps)})")

    progress(f"학습자료 만드는 중 (0/{len(steps)})")
    # 1단계: 요약·개념 / 2단계: 퀴즈·카드·마인드맵 (카드는 개념으로 만들어서 개념 다음에)
    for phase in (steps[:2], steps[2:]):
        with ThreadPoolExecutor(max_workers=2) as ex:
            for label, fn in phase:
                ex.submit(run, label, fn)
    if m.get("language") and m["language"] != "ko" and (not ko or bad_ko):
        try:
            translate_transcript(lid, progress)
        except llm.LLMError as e:  # 번역이 안 돼도 학습자료는 이미 다 만들어져 있어요
            print(f"[study] 번역 실패: {e}")
