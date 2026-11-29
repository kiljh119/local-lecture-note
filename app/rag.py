"""강의 내용 질문하기 (여러 강의 범위 가능). BM25 검색으로 근거를 찾고 강의·시간을 인용해 답해요."""
import re

from rank_bm25 import BM25Okapi

from . import llm, store
from .study import fmt_time


def _tokens(text: str):
    text = text.lower()
    words = re.findall(r"[a-z0-9]+|[가-힣]+", text)
    toks = []
    for w in words:
        toks.append(w)
        if re.match(r"[가-힣]", w) and len(w) > 1:  # 한국어는 조사 때문에 2글자 조각도 추가
            toks += [w[i : i + 2] for i in range(len(w) - 1)]
    return toks


def _build_docs(lecture_ids, window=6, step=3):
    docs = []
    for lid in lecture_ids:
        m = store.meta(lid)
        segs = store.read(lid, "transcript_ko") or store.read(lid, "transcript", [])
        for i in range(0, max(1, len(segs) - window + step), step):
            w = segs[i : i + window]
            if not w:
                continue
            docs.append(
                {
                    "lecture_id": lid,
                    "lecture": m.get("title", lid),
                    "time": w[0]["start"],
                    "kind": "transcript",
                    "text": " ".join(s["text"] for s in w),
                }
            )
        for mat in store.read(lid, "materials", []):
            for p in mat["pages"]:
                docs.append(
                    {
                        "lecture_id": lid,
                        "lecture": m.get("title", lid),
                        "kind": "material",
                        "file": mat["file"],
                        "page": p["page"],
                        "text": p["text"][:1500],
                    }
                )
    return docs


def search(lecture_ids, query, k=8):
    docs = _build_docs(lecture_ids)
    if not docs:
        return []
    bm = BM25Okapi([_tokens(d["text"]) for d in docs])
    scores = bm.get_scores(_tokens(query))
    ranked = sorted(range(len(docs)), key=lambda i: -scores[i])[:k]
    return [docs[i] | {"score": float(scores[i])} for i in ranked if scores[i] > 0]


def _label(d):
    if d["kind"] == "material":
        return f"{d['lecture']} · {d['file']} p.{d['page']}"
    return f"{d['lecture']} {fmt_time(d['time'])}"


def answer(lecture_ids, question, history=None):
    hits = search(lecture_ids, question)
    if not hits:
        return {"answer": "선택한 강의에서 관련 내용을 찾지 못했어요. 다른 표현으로 물어보세요.", "sources": []}
    ctx = "\n\n".join(f"[{i + 1}] ({_label(d)}) {d['text']}" for i, d in enumerate(hits))
    msgs = [
        {
            "role": "system",
            "content": "당신은 강의 내용 질문에 답하는 한국어 조교입니다. 반드시 제공된 근거만 사용하고, "
            "문장 끝에 근거 번호를 [1], [2]처럼 붙이세요. 근거에 없으면 '강의에서 다루지 않은 내용'이라고 말하세요. "
            "설명은 쉽고 구체적으로, 필요하면 예시를 드세요.",
        }
    ]
    for h in (history or [])[-6:]:
        msgs.append({"role": h["role"], "content": h["content"]})
    msgs.append({"role": "user", "content": f"[근거]\n{ctx}\n\n[질문] {question}"})
    text = llm.chat(msgs, max_tokens=1500)
    used = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text) if 0 < int(n) <= len(hits)})
    sources = [
        {"n": n, "label": _label(hits[n - 1]), **{k: hits[n - 1].get(k) for k in ("lecture_id", "time", "kind", "page", "file")},
         "text": hits[n - 1]["text"][:300]}
        for n in (used or range(1, min(4, len(hits)) + 1))
    ]
    return {"answer": text, "sources": sources}
