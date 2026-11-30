"""내 강의 내용을 ChatGPT·Claude·Gemini 같은 바깥 AI에 붙여넣을 글로 만들어요."""
from urllib.parse import quote

from . import store
from .study import fmt_time

SITES = {
    "chatgpt": ("ChatGPT", "https://chatgpt.com/", "https://chatgpt.com/?q="),
    "claude": ("Claude", "https://claude.ai/new", "https://claude.ai/new?q="),
    "gemini": ("Gemini", "https://gemini.google.com/app", None),
    "perplexity": ("Perplexity", "https://www.perplexity.ai/", "https://www.perplexity.ai/search?q="),
}
LEVELS = {"summary": "요약 + 핵심 개념 (짧게)", "sections": "요약 + 섹션별 정리 + 개념", "transcript": "받아쓰기 전체 (길어요)"}
URL_MAX = 16000  # 주소창에 넣을 대략의 길이 (인코딩 기준, 넘으면 붙여넣기로)


def lecture_text(lid, level="summary"):
    m = store.meta(lid)
    out = [f"## {m.get('title', '')}" + (f"  ({m.get('course')})" if m.get("course") else "")]
    summ = (store.read(lid, "summary") or {}).get("markdown")
    if summ:
        out.append(summ.strip())
    if level == "sections":
        for s in store.read(lid, "sections") or []:
            out.append(f"### [{fmt_time(s['start'])}] {s['title']}\n{s['summary']}" + "".join(f"\n- {p}" for p in s.get("points", [])))
    cs = store.read(lid, "concepts") or []
    if cs and level != "transcript":
        out.append("### 핵심 개념\n" + "\n".join(f"- **{c['term']}**: {c['definition']}" for c in cs))
    if level == "transcript":
        out.append("### 받아쓰기\n" + "\n".join(f"[{fmt_time(x['start'])}] {x['text']}" for x in store.transcript(lid)))
    return "\n\n".join(out)


def build(ids, level="summary", question=""):
    body = "\n\n---\n\n".join(lecture_text(i, level) for i in ids)
    q = question.strip() or "위 강의 내용을 바탕으로 시험 대비용으로 핵심을 정리하고, 헷갈리기 쉬운 부분을 설명해 주세요."
    return (f"다음은 제가 들은 대학 강의 {len(ids)}개의 정리 노트예요. 이 내용을 바탕으로 답해 주세요.\n\n"
            f"{body}\n\n---\n\n[질문] {q}")


def open_url(site, text):
    """사이트 주소. 글이 짧으면 질문 칸에 미리 채워서 (ChatGPT·Claude·Perplexity), 길면 그냥 열고 붙여넣기."""
    name, home, qurl = SITES[site]
    if qurl and len(quote(text)) <= URL_MAX:
        return qurl + quote(text), True
    return home, False
