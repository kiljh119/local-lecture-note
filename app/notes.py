"""강의자료(PDF)에 손글씨 필기 입히기.

1) 슬라이드 ↔ 강의 시간 맞추기: 슬라이드 글자와 받아쓰기 구간의 유사도로, 슬라이드 순서가 시간 순서를 지키게(DP) 배정
2) 슬라이드마다 그 구간에서 교수님이 한 말로 LLM이 짧은 메모·형광펜 구절·강조 한 줄을 만듦
3) PyMuPDF로 원본 슬라이드 오른쪽에 노트 여백을 붙이고 손글씨 폰트(나눔손글씨 펜)로 메모, 형광펜, 밑줄, 화살표를 그림
"""
import math
import random
import re
from pathlib import Path

import fitz  # PyMuPDF

from . import llm, store
from .study import SYS, fmt_time, parse_time

FONT_DIR = Path(__file__).parent / "fonts"
HAND = FONT_DIR / "NanumPenScript-Regular.ttf"
INK_BLUE = (0.13, 0.27, 0.66)
INK_RED = (0.78, 0.18, 0.18)
INK_GRAY = (0.42, 0.40, 0.38)
HILITE = (1.0, 0.86, 0.35)


# ---------- 1. 슬라이드 ↔ 시간 맞추기 ----------
def _grams(text):
    t = re.sub(r"\s+", "", text.lower())
    return {t[i : i + 2] for i in range(len(t) - 1)}


def _windows(segs, sec=45):
    out, cur, start = [], [], None
    for s in segs:
        if start is None:
            start = s["start"]
        cur.append(s["text"])
        if s["end"] - start >= sec:
            out.append({"start": start, "end": s["end"], "text": " ".join(cur)})
            cur, start = [], None
    if cur:
        out.append({"start": start, "end": segs[-1]["end"], "text": " ".join(cur)})
    return out


def align(pages, segs):
    """pages: [텍스트], 반환: 페이지별 (시작초, 끝초). 슬라이드 순서 = 시간 순서로 가정."""
    wins = _windows(segs)
    if not wins:
        return [(0, 0)] * len(pages)
    P, N = len(pages), len(wins)
    pg = [_grams(p) for p in pages]
    wg = [_grams(w["text"]) for w in wins]
    score = [[(len(pg[i] & wg[j]) / (len(pg[i]) ** 0.5 + 1)) if pg[i] else 0 for j in range(N)] for i in range(P)]
    # DP: best[i][j] = 페이지 i가 구간 j에서 시작할 때까지의 최고 점수 (시작 구간은 증가)
    NEG = -1e9
    best = [[NEG] * N for _ in range(P)]
    back = [[0] * N for _ in range(P)]
    for j in range(N):
        best[0][j] = score[0][j] - 0.05 * j  # 첫 슬라이드는 앞쪽을 선호
    for i in range(1, P):
        run_max, run_arg = NEG, 0
        for j in range(N):
            if j - 1 >= 0 and best[i - 1][j - 1] > run_max:
                run_max, run_arg = best[i - 1][j - 1], j - 1
            if run_max > NEG:
                best[i][j] = run_max + score[i][j]
                back[i][j] = run_arg
    j = max(range(N), key=lambda k: best[P - 1][k])
    starts = [0] * P
    for i in range(P - 1, -1, -1):
        starts[i] = j
        j = back[i][j]
    starts[0] = 0
    spans = []
    for i in range(P):
        a = wins[starts[i]]["start"]
        b = wins[starts[i + 1]]["start"] if i + 1 < P else wins[-1]["end"]
        spans.append((a, max(a, b)))
    return spans


# ---------- 2. 슬라이드별 필기 내용 ----------
def page_notes(slide_text, excerpt, start):
    res = llm.ask_json(
        SYS + " 당신은 강의를 들으며 슬라이드에 필기하는 우등생입니다.",
        "아래 [슬라이드]를 띄워 놓고 교수님이 [설명]처럼 말했어요. 슬라이드 여백에 손으로 적을 필기를 만드세요.\n"
        "- notes: 2~4개. 각 25자 이내의 짧은 메모(명사형·화살표 표기 OK). 슬라이드에 이미 적힌 말을 반복하지 말고, 교수님이 덧붙인 설명·예시·이유를 적으세요.\n"
        "  anchor에는 그 메모가 가리키는 슬라이드 속 구절을 슬라이드 글자 그대로 적으세요(없으면 빈 문자열).\n"
        "- highlight: 슬라이드에 그대로 있는 핵심 구절 1~3개 (슬라이드 글자 그대로, 15자 이내).\n"
        "- emphasis: 교수님이 특히 강조하거나 시험에 나온다고 한 말 한 줄(30자 이내, 없으면 빈 문자열).\n"
        "- time: 이 슬라이드 설명이 시작되는 시간 mm:ss.\n"
        '형식: {"notes":[{"text":"...","anchor":"..."}],"highlight":["..."],"emphasis":"...","time":"mm:ss"}\n\n'
        f"[슬라이드]\n{slide_text[:1500]}\n\n[설명 — {fmt_time(start)}부터]\n{excerpt[:3500]}",
        temperature=0.4,
        max_tokens=900,
    )
    if not isinstance(res, dict):
        res = {}
    notes = [n for n in res.get("notes", []) if isinstance(n, dict) and str(n.get("text", "")).strip()][:4]
    return {
        "notes": [{"text": str(n["text"]).strip()[:40], "anchor": str(n.get("anchor", "")).strip()} for n in notes],
        "highlight": [str(h).strip() for h in res.get("highlight", []) if str(h).strip()][:3],
        "emphasis": str(res.get("emphasis", "")).strip()[:50],
        "time": parse_time(res.get("time", start)) or start,
    }


# ---------- 3. 그리기 ----------
def _lines(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(s["text"] for s in ln["spans"]).strip()
            if len(t) >= 2:
                out.append((t, fitz.Rect(ln["bbox"])))
    return out


def _find(page, phrase):
    """슬라이드에서 구절 위치 찾기. 그대로 없으면 글자가 가장 많이 겹치는 줄을 골라요 (LLM이 살짝 바꿔 쓴 경우)."""
    # LLM이 슬라이드의 글머리표(•)까지 같이 베껴 오면 •만 따로 잡혀서, 앞의 기호는 떼고 찾아요
    phrase = re.sub(r"^[\s•·▪●○◦\-–*]+", "", phrase or "").strip()
    if not phrase:
        return []
    for cand in (phrase, phrase[:12], phrase[:8]):
        if len(cand) >= 3:
            hits = page.search_for(cand)
            if hits:
                # 한 구절이 여러 조각으로 잡히면 가장 넓은 조각(본문)을 앞으로
                return sorted(hits, key=lambda r: -r.width)
    g = _grams(phrase)
    if len(g) < 2:
        return []
    best, rect = 0, None
    for t, r in _lines(page):
        ov = len(g & _grams(t)) / len(g)
        if ov > best:
            best, rect = ov, r
    if best >= 0.45 and rect is not None:
        # 줄 앞의 글머리표(•)는 빼고 글자 부분만
        return [fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y1)]
    return []


def _wobble_line(shape, p1, p2, rnd, amp=1.2):
    pts, n = [], 8
    for k in range(n + 1):
        t = k / n
        x = p1.x + (p2.x - p1.x) * t
        y = p1.y + (p2.y - p1.y) * t + (rnd.random() - 0.5) * amp
        pts.append(fitz.Point(x, y))
    shape.draw_polyline(pts)


def _arrow(shape, a, b, rnd):
    """손으로 그린 듯한 휘어진 화살표 a → b."""
    mid = fitz.Point((a.x + b.x) / 2, (a.y + b.y) / 2 - 18 - rnd.random() * 10)
    shape.draw_bezier(a, mid, mid, b)
    ang = math.atan2(b.y - mid.y, b.x - mid.x)
    for d in (2.6, -2.6):
        shape.draw_line(b, fitz.Point(b.x - 9 * math.cos(ang + d / 6), b.y - 9 * math.sin(ang + d / 6)))


def _box(page, style, x, y, w, text, size, color, rnd, rot=0.0):
    """여백에 줄바꿈해 쓰기 (내 글씨체에 없는 글자는 기본 펜으로). 쓴 높이를 돌려줘요."""
    from .paper import _wrap

    lines = _wrap(style, text, size, w)
    lh = size * 1.08
    for i, ln in enumerate(lines):
        yy = y + size + i * lh
        style.write(page, x, yy, ln, size, color, morph=(fitz.Point(x, y), fitz.Matrix(rot)))
    return len(lines) * lh


def render(src_pdf, plan, out_pdf, title="", style=None):
    from . import handstyle

    st = style or handstyle.Style()
    k = st.scale
    src = fitz.open(src_pdf)
    out = fitz.open()
    rnd = random.Random(7)
    for i, page in enumerate(src):
        info = plan[i]
        sw, sh = page.rect.width, page.rect.height
        margin = sw * 0.42
        np_ = out.new_page(width=sw + margin, height=sh)
        st.setup_page(np_)
        # 노트 여백: 고른 종이 + 줄
        st.draw_paper(np_, fitz.Rect(sw, 0, sw + margin, sh), 70, round(30 * k), margin_x=sw + 30)
        np_.show_pdf_page(fitz.Rect(0, 0, sw, sh), src, i)

        sh_ = np_.new_shape()
        # 형광펜 (LLM 구절이 슬라이드에 없으면 교수님 설명과 가장 관련 깊은 줄)
        rects = [r for phrase in info["highlight"] for r in _find(page, phrase)[:2]]
        if not rects and info.get("focus"):
            rects = _find(page, info["focus"])[:1]
        for r in rects:
            rr = fitz.Rect(r.x0 - 2, r.y0 + r.height * 0.15, r.x1 + 2, r.y1 + 1)
            np_.draw_rect(rr, color=None, fill=HILITE, fill_opacity=0.42, overlay=True)
        # 여백 머리: 시간
        st.write(np_, sw + 40, 46, f"{fmt_time(info['time'])}~", 20 * k, st.ink_gray)
        # 메모들
        y = 70
        for n in info["notes"]:
            used = _box(np_, st, sw + 40, y, margin - 58, "- " + n["text"], 23 * k, st.ink, rnd, rnd.uniform(-1.8, 1.8))
            anchors = _find(page, n["anchor"])
            if anchors:  # 메모 → 슬라이드 구절 밑줄 + 화살표 (슬라이드 위라 원래 파란 펜)
                r = anchors[0]
                sh_.finish()
                _wobble_line(sh_, fitz.Point(r.x0, r.y1 + 2), fitz.Point(r.x1, r.y1 + 2), rnd)
                sh_.finish(color=INK_BLUE, width=1.4, closePath=False)
                _arrow(sh_, fitz.Point(sw + 36, y + 14), fitz.Point(r.x1 + 4, r.y0 + r.height / 2), rnd)
                sh_.finish(color=(*INK_BLUE,), width=1.1, closePath=False, stroke_opacity=0.75)
            y += max(36, used + 10)
        # 교수님 강조: 빨간 펜 + 동그라미
        if info["emphasis"]:
            y = max(y + 10, sh - 130)
            st.write(np_, sw + 44, y + 4, "중요!", 21 * k, st.ink_red)
            h = _box(np_, st, sw + 48, y + 8, margin - 82, info["emphasis"], 22 * k, st.ink_red, rnd, rnd.uniform(-1.5, 0.8))
            el = fitz.Rect(sw + 36, y - 16, sw + margin - 16, y + max(80, h + 22))
            pts = []
            for t in range(0, 380, 15):
                a = math.radians(t)
                rx, ry = el.width / 2 + rnd.uniform(-3, 3), el.height / 2 + rnd.uniform(-2, 2)
                pts.append(fitz.Point(el.x0 + el.width / 2 + rx * math.cos(a), el.y0 + el.height / 2 + ry * math.sin(a)))
            sh_.draw_polyline(pts)
            sh_.finish(color=st.ink_red, width=1.2, closePath=False, stroke_opacity=0.8)
        sh_.commit()
    meta = out.metadata
    meta["title"] = f"{title} — 필기 노트"
    out.set_metadata(meta)
    try:
        out.subset_fonts()  # 손글씨 폰트에서 쓴 글자만 남겨 용량 줄이기
    except Exception:  # noqa: BLE001
        pass
    out.save(out_pdf, garbage=4, deflate=True)
    return out_pdf


def pptx_to_pdf(path: Path):
    """설치된 PowerPoint로 PPT → PDF (Windows). 없으면 None."""
    import subprocess

    out = path.with_suffix(".pdf")
    ps = (
        "$ErrorActionPreference='Stop';"
        "$pp=New-Object -ComObject PowerPoint.Application;"
        f"$p=$pp.Presentations.Open('{path}', $true, $false, $false);"
        f"$p.SaveAs('{out}', 32); $p.Close(); $pp.Quit()"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=180, capture_output=True)
    except Exception:  # noqa: BLE001
        return None
    return out if out.exists() else None


def focus_line(page, excerpt):
    """교수님 설명과 글자가 가장 많이 겹치는 슬라이드 본문 줄 (제목 아래쪽 줄 중에서)."""
    eg = _grams(excerpt)
    lines = [(t, r) for t, r in _lines(page) if r.y0 > page.rect.height * 0.2 and len(t) >= 6]
    best, text = 0.0, ""
    for t, _ in lines:
        g = _grams(t)
        ov = len(g & eg) / max(1, len(g))
        if ov > best:
            best, text = ov, t
    return text if best >= 0.5 else ""


# ---------- 전체 ----------
def _source_pdf(d, material_file):
    src = d / "materials" / material_file
    if src.suffix.lower() in (".pptx", ".ppt"):
        pdf = src.with_suffix(".pdf")
        src = pdf if pdf.exists() else pptx_to_pdf(src)
        if not src:
            raise ValueError("PPT를 PDF로 바꾸지 못했어요. PowerPoint가 없으면 PDF로 저장해서 올려주세요.")
    if src.suffix.lower() != ".pdf":
        raise ValueError("PDF나 PPT 강의자료만 필기할 수 있어요")
    return src


def redraw(lid):
    """저장된 필기 내용으로 새 스타일만 다시 그려요 (AI를 다시 안 불러요)."""
    hn = store.read(lid, "handnotes")
    if not hn or not hn.get("plan"):
        return None
    d = store.lecture_dir(lid)
    out = d / "materials" / hn["out"]
    render(_source_pdf(d, hn["file"]), hn["plan"], out, store.meta(lid).get("title", ""))
    return out


def make_handnotes(lid, material_file, progress=None):
    d = store.lecture_dir(lid)
    src = _source_pdf(d, material_file)
    segs = store.read(lid, "transcript_ko") or store.read(lid, "transcript", [])
    doc = fitz.open(src)
    pages = [p.get_text() for p in doc]
    spans = align(pages, segs)
    plan = []
    for i, (a, b) in enumerate(spans):
        if progress:
            progress(f"필기하는 중 ({i + 1}/{len(pages)})")
        excerpt = " ".join(s["text"] for s in segs if a - 5 <= s["start"] < b + 5)
        if not pages[i].strip() and not excerpt:
            plan.append({"notes": [], "highlight": [], "emphasis": "", "time": a})
            continue
        try:
            p = page_notes(pages[i], excerpt or "(설명 없음)", a)
        except llm.LLMError:
            p = {"notes": [], "highlight": [], "emphasis": "", "time": a}
        p["focus"] = focus_line(doc[i], excerpt)
        plan.append(p)
    out = d / "materials" / f"{Path(material_file).stem}.필기.pdf"
    render(src, plan, out, store.meta(lid).get("title", ""))
    store.write(lid, "handnotes", {"file": material_file, "out": out.name, "plan": plan, "spans": spans})
    return out
