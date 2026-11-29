"""강의자료 없이: 받아쓰기만으로 줄 공책(A4)에 손글씨 필기.

구간(섹션)마다 LLM이 공책 필기(제목·메모·하위 메모·형광펜 단어·강조)를 만들고,
PyMuPDF로 줄 공책을 그려 그 줄에 맞춰 손글씨 폰트로 적어요.
"""
import math
import random
import re
import zlib

import fitz  # PyMuPDF

from . import handstyle, llm, mathrender, store
from .notes import _wobble_line
from .study import SYS, fmt_time

OUT_NAME = "강의노트.필기.pdf"


def section_notes(title, excerpt, start):
    """한 구간의 교수님 설명 → 공책에 적을 필기."""
    res = llm.ask_json(
        SYS + " 당신은 강의를 들으며 공책에 손으로 필기하는 우등생입니다.",
        "아래 [설명]을 들으며 공책에 적을 필기를 만드세요. 문장 대신 짧게 (명사형, '→', '=', 'vs' 같은 기호 OK).\n"
        "- heading: 이 부분의 제목 (15자 이내)\n"
        "- notes: 5~8개. text는 30자 이내, sub는 그 아래 들여쓸 보충 0~3개(각 30자 이내, 예시·이유·공식). 강의 내용을 빠짐없이 촘촘하게.\n"
        "- keywords: notes 속에 그대로 있는 핵심 단어 1~3개 (형광펜 칠 곳)\n"
        "- emphasis: 교수님이 특히 강조하거나 시험에 나온다고 한 말 한 줄(30자 이내, 없으면 빈 문자열)\n"
        "- 수학·공학 강의면 말로 풀지 말고 수식으로 적으세요: 글 속 짧은 식은 $...$ (LaTeX, 예: $A^{-1}$, $E_{21}A$), "
        "중요한 식·행렬·예제 계산은 그 note의 formula에 LaTeX로 (예: \"E_{21}=\\\\begin{bmatrix}1&0\\\\\\\\-3&1\\\\end{bmatrix}\"). "
        "강의에 나온 구체적인 숫자 예시가 있으면 그 숫자로 쓰세요. 수식이 없는 강의면 formula는 빈 문자열.\n"
        '형식: {"heading":"...","notes":[{"text":"...","sub":["..."],"formula":""}],"keywords":["..."],"emphasis":"..."}\n\n'
        f"[구간 제목 참고] {title}\n[설명 — {fmt_time(start)}부터]\n{excerpt[:4000]}",
        temperature=0.4,
        max_tokens=1600,
    )
    if not isinstance(res, dict):
        res = {}
    notes = []
    for n in (res.get("notes") or [])[:8]:
        if isinstance(n, str):
            n = {"text": n}
        if isinstance(n, dict) and str(n.get("text", "")).strip():
            cut = lambda t: t if "$" in t else t[:60]  # noqa: E731  수식은 자르지 않아요
            notes.append({"text": cut(str(n["text"]).strip()),
                          "sub": [cut(str(x).strip()) for x in (n.get("sub") or []) if str(x).strip()][:3],
                          "formula": str(n.get("formula") or "").strip().strip("$")})
    return {
        "heading": str(res.get("heading") or title or f"{fmt_time(start)}~").strip()[:30],
        "notes": notes,
        "keywords": [str(k).strip() for k in (res.get("keywords") or []) if str(k).strip()][:3],
        "emphasis": str(res.get("emphasis") or "").strip()[:50],
        "time": start,
    }


_FALLBACK = {"−": "-", "–": "-", "—": "-", "↳": "ㄴ", "→": "->", "←": "<-", "⇒": "=>", "↔": "<->", "★": "*", "☆": "*", "·": ",", "•": "-", "…": "...",
             "≠": "=/=", "≤": "<=", "≥": ">=", "×": "x", "“": '"', "”": '"', "‘": "'", "’": "'"}


def _safe(style, text):
    """손글씨 폰트(내 글씨체 + 기본 펜)에 없는 글자(화살표·별 등)는 비슷한 글자로 바꿔요."""
    def ok(ch):
        return style.has(ch) or style.fb_font.has_glyph(ord(ch))
    return "".join(ch if ok(ch) else _FALLBACK.get(ch, "" if ord(ch) > 0x2000 else ch) for ch in text)


def _wrap(style, text, size, width):
    text = _safe(style, " ".join((text or "").split()))  # 줄바꿈·탭은 띄어쓰기로
    out, cur = [], ""
    for word in text.split(" "):
        cand = (cur + " " + word).strip()
        if style.length(cand, size) <= width:
            cur = cand
            continue
        if cur:
            out.append(cur)
        cur = ""
        for ch in word:  # 한 단어가 너무 길면 글자 단위로
            if cur and style.length(cur + ch, size) > width:
                out.append(cur)
                cur = ch
            else:
                cur += ch
    if cur:
        out.append(cur)
    return out or [""]


def render_paper(plan, out_pdf, title="", subtitle="", style=None, max_pages=None):
    """A4 공책에 손글씨로. 글씨 크기에 맞춰 줄 간격도 바뀌어요."""
    st_ = style or handstyle.Style()
    k = st_.scale
    W, H = 595, 842
    LH = round(23 * k)        # 줄 간격 (사람 공책처럼 촘촘하게)
    TOP, BOT = 80, H - 40     # 첫 줄 / 마지막 줄
    X0, X1 = 78, W - 40       # 여백선 오른쪽 ~ 오른쪽 끝
    rnd = random.Random(zlib.crc32((title or "").encode()))  # 강의마다 다른 모양, 다시 그려도 같은 모양
    doc = fitz.open()
    st = {"page": None, "y": 0, "shape": None}

    class Full(Exception):
        pass

    def new_page():
        if st["shape"] is not None:
            st["shape"].commit()
        if max_pages and len(doc) >= max_pages:
            raise Full
        pg = doc.new_page(width=W, height=H)
        st_.setup_page(pg)
        st_.draw_paper(pg, pg.rect, TOP, LH, margin_x=X0 - 12)
        st_.write(pg, W - 56, H - 18, str(len(doc)), 16, st_.ink_gray)
        st.update(page=pg, y=TOP, shape=pg.new_shape())

    def need(lines):
        if st["y"] + LH * (lines - 1) > BOT:
            new_page()

    def text_line(ln, x, size, color, keywords):
        pg, y = st["page"], st["y"]
        for kw in keywords:
            i = ln.find(kw)
            if kw and i >= 0:
                a = x + st_.length(ln[:i], size)
                b = a + st_.length(kw, size)
                pg.draw_rect(fitz.Rect(a - 2, y - size * 0.72, b + 2, y - 1), color=None, fill=st_.hilite,
                             fill_opacity=st_.hilite_opacity, overlay=True)
        st_.write(pg, x, y - 5, ln, size, color, morph=(fitz.Point(x, y), fitz.Matrix(rnd.uniform(-0.8, 0.8))))

    def formula(tex, x, size, color):
        """수식 한 덩어리(행렬·분수 등)를 줄 칸에 맞춰 그려요. 너무 크면 줄여요."""
        doc = mathrender.pdf_doc(tex, size, color)
        if not doc:
            return False
        r = doc[0].rect
        w, h = r.width, r.height
        if w > X1 - x:  # 넓으면 폭에 맞춰 줄이기
            h, w = h * (X1 - x) / w, X1 - x
        rows = max(1, math.ceil((h + 8) / LH))
        need(rows)
        top = st["y"] - LH + (rows * LH - h) / 2
        st["page"].show_pdf_page(fitz.Rect(x, top, x + w, top + h), doc, 0)
        st["y"] += rows * LH
        return True

    def write(text, x, size=22, color=None, keywords=()):
        """줄에 맞춰 쓰고(넘치면 다음 줄·다음 쪽), 형광펜 단어는 칠해요. $수식$은 수식으로 그려요."""
        size = size * k
        color = color or st_.ink
        if not mathrender.has_math(text):
            lines = _wrap(st_, text, size, X1 - x)
            for ln in lines:
                need(1)
                text_line(ln, x, size, color, keywords)
                st["y"] += LH
            return lines
        # 글과 수식이 섞인 줄: 단어·수식을 차례로 놓고, 넘치면 다음 줄로. 큰 수식($$)은 따로 한 줄 이상
        items = []
        for p in mathrender.split(text):
            if p[0] == "text":
                items += [("t", w) for w in _safe(st_, " ".join(p[1].split())).split(" ") if w]
            else:
                items.append(("B" if p[2] else "m", p[1]))
        cx, lines, cur = x, [], ""
        need(1)

        def flush_text():
            nonlocal cur
            if cur:
                text_line(cur, cx - st_.length(cur, size), size, color, keywords)
                cur = ""

        for kind, val in items:
            if kind == "B":
                flush_text()
                if cx > x:
                    st["y"] += LH
                if not formula(val, x + 20, size * 0.85, color):
                    text_line(val, x + 20, size, color, ())
                    st["y"] += LH
                cx = x
                need(1)
                continue
            if kind == "t":
                w = st_.length(val + " ", size)
                if cx + w > X1 and cx > x:
                    flush_text()
                    st["y"] += LH
                    need(1)
                    cx = x
                cur += val + " "
                cx += w
                continue
            doc = mathrender.pdf_doc(val, size * 0.72, color)
            if not doc:
                cur += val + " "
                cx += st_.length(val + " ", size)
                continue
            r = doc[0].rect
            w, h = r.width, r.height
            if h > LH * 0.8:  # 분수·행렬처럼 키 큰 식은 줄 사이에 끼우지 않고 따로 한 줄 이상
                flush_text()
                if cx > x:
                    st["y"] += LH
                if not formula(val, x + 20, size * 0.85, color):
                    text_line(val, x + 20, size, color, ())
                    st["y"] += LH
                cx = x
                need(1)
                continue
            if cx + w > X1 and cx > x:
                flush_text()
                st["y"] += LH
                need(1)
                cx = x
            flush_text()
            y = st["y"]
            mid = y - 5 - size * 0.3  # 글자 높이 가운데에 맞춰요
            st["page"].show_pdf_page(fitz.Rect(cx, mid - h * 0.5, cx + w, mid + h * 0.5), doc, 0)
            cx += w + size * 0.25
        flush_text()
        if cx > x:
            st["y"] += LH
        return lines or [""]

    # ---- 손으로 그린 듯한 장식 ----
    def sketch_box(r, color, width=1.0, opacity=0.85):
        sh = st["shape"]
        for a, b in ((r.tl, r.tr), (r.tr, r.br), (r.br, r.bl), (r.bl, r.tl)):
            _wobble_line(sh, fitz.Point(a.x + rnd.uniform(-1.5, 1.5), a.y + rnd.uniform(-1, 1)),
                         fitz.Point(b.x + rnd.uniform(-1.5, 1.5), b.y + rnd.uniform(-1, 1)), rnd, amp=0.9)
        sh.finish(color=color, width=width, closePath=False, stroke_opacity=opacity)

    def sketch_ellipse(el, color, width=1.1):
        pts = []
        for t in range(0, 380, 12):
            a = math.radians(t)
            rx, ry = el.width / 2 + rnd.uniform(-2.5, 2.5), el.height / 2 + rnd.uniform(-1.5, 1.5)
            pts.append(fitz.Point(el.x0 + el.width / 2 + rx * math.cos(a), el.y0 + el.height / 2 + ry * math.sin(a)))
        st["shape"].draw_polyline(pts)
        st["shape"].finish(color=color, width=width, closePath=False, stroke_opacity=0.8)

    def star(cx, cy, r, color):
        pts = []
        for i in range(11):
            rr = r if i % 2 == 0 else r * 0.45
            a = math.radians(-90 + i * 36)
            pts.append(fitz.Point(cx + rr * math.cos(a) + rnd.uniform(-0.6, 0.6), cy + rr * math.sin(a)))
        st["shape"].draw_polyline(pts)
        st["shape"].finish(color=color, width=1.0, closePath=False)

    HILITES = [(1.0, 0.86, 0.35), (0.62, 0.92, 0.55), (1.0, 0.70, 0.80), (0.65, 0.85, 1.0)]
    S_NOTE, S_SUB, S_HEAD = 16.5, 14.5, 21  # 사람 글씨 크기 (전보다 작고 촘촘하게)

    def block(fn):
        """fn()으로 쓴 부분의 (쪽, 위 y, 아래 y). 쪽이 넘어가면 쪽은 None."""
        pg0, y0 = st["page"], st["y"]
        fn()
        return (pg0 if st["page"] is pg0 else None), y0, st["y"]

    try:
        new_page()
        write(title or "강의 노트", X0, size=26, color=st_.ink_dark)
        if subtitle:
            write(subtitle, X0, size=14, color=st_.ink_gray)
        for si, sec in enumerate(plan):
            # 구간마다 다르게: 제목 모양 · 목록 기호 · 강조 방식 · 형광펜 색
            head_style = rnd.choice(["under", "box", "num", "marker"])
            bullet = rnd.choice(["-", "dot", "num", "arrow"])
            emph_style = rnd.choice(["circle", "sticky", "star", "box"])
            st_.hilite = rnd.choice(HILITES)
            st["y"] += LH if si == 0 or rnd.random() < 0.6 else LH // 2  # 구간 사이 간격도 들쭉날쭉
            need(4)  # 제목만 쪽 끝에 홀로 남지 않게
            pg, y = st["page"], st["y"]
            st_.write(pg, 22, y - 5, fmt_time(sec["time"]), 11.5, st_.ink_gray)
            hx = X0
            if head_style == "num":
                sketch_ellipse(fitz.Rect(X0 - 2, y - LH + 3, X0 + 18, y + 1), st_.ink_dark)
                st_.write(pg, X0 + 4, y - 5, str(si + 1), 14 * k, st_.ink_dark)
                hx = X0 + 26
            if head_style == "marker":
                hw = min(st_.length(sec["heading"], S_HEAD * k), X1 - X0)
                pg.draw_rect(fitz.Rect(X0 - 3, y - 11, X0 + hw + 6, y - 1), color=None, fill=st_.hilite,
                             fill_opacity=st_.hilite_opacity, overlay=True)
            hpg, hy0, hy1 = block(lambda: write(sec["heading"], hx, size=S_HEAD, color=st_.ink_dark))
            hw = min(st_.length(sec["heading"], S_HEAD * k), X1 - hx)
            if head_style == "under":
                ly = hy1 - LH + 3
                _wobble_line(st["shape"], fitz.Point(hx - 2, ly), fitz.Point(hx + hw + 6, ly), rnd)
                st["shape"].finish(color=st_.ink_dark, width=1.2, closePath=False)
            elif head_style == "box" and hpg:
                sketch_box(fitz.Rect(hx - 6, hy0 - LH + 4, hx + hw + 8, hy1 - LH + 6), st_.ink_dark)
            # 짧은 메모가 많으면 두 칸으로 나눠 적어요
            short = [n for n in sec["notes"] if not n.get("sub") and not n.get("formula") and "$" not in n["text"]
                     and st_.length(n["text"], S_NOTE * k) < (X1 - X0) / 2 - 30]
            two_col = len(short) >= 4 and len(short) == len(sec["notes"]) and rnd.random() < 0.7
            if two_col:
                half = (len(short) + 1) // 2
                need(half)
                y0 = st["y"]
                for col, items in enumerate((short[:half], short[half:])):
                    st["y"] = y0
                    cx = X0 + 6 + col * ((X1 - X0) / 2 + 4)
                    for n in items:
                        st_.write(st["page"], cx, st["y"] - 4, "- " + _safe(st_, n["text"]), S_NOTE * k, st_.ink)
                        st["y"] += LH
                st["y"] = y0 + half * LH
                _wobble_line(st["shape"], fitz.Point(X0 + (X1 - X0) / 2, y0 - LH + 6), fitz.Point(X0 + (X1 - X0) / 2, st["y"] - LH + 2), rnd)
                st["shape"].finish(color=st_.ink_gray, width=0.6, closePath=False, stroke_opacity=0.6)
            else:
                for ni, n in enumerate(sec["notes"]):
                    mark = {"-": "- ", "dot": "• ", "num": f"{ni + 1}. ", "arrow": "→ "}[bullet]
                    is_def = ni == 0 and re.search(r"[:=]", n["text"]) and rnd.random() < 0.6
                    npg, ny0, ny1 = block(lambda n=n, mark=mark: write(mark + n["text"], X0 + 6, size=S_NOTE, keywords=sec["keywords"]))
                    if is_def and npg:  # 정의는 네모 칸에
                        nw = min(st_.length(mark + n["text"], S_NOTE * k), X1 - X0 - 10)
                        sketch_box(fitz.Rect(X0, ny0 - LH + 5, X0 + nw + 14, ny1 - LH + 6), st_.ink, width=0.9)
                    if n.get("formula"):  # 중요한 식은 따로
                        if not formula(n["formula"], X0 + 30, S_NOTE * 1.05 * k, st_.ink):
                            write(n["formula"], X0 + 30, size=S_NOTE)
                    for sub in n["sub"]:
                        write(("↳ " if rnd.random() < 0.5 else "→ ") + sub, X0 + 28, size=S_SUB,
                              color=st_.ink_gray if rnd.random() < 0.7 else st_.ink, keywords=sec["keywords"])
            if sec["emphasis"]:
                need(2)
                if emph_style == "sticky":  # 노란 포스트잇 (오른쪽에 살짝 기울여)
                    lines = _wrap(st_, sec["emphasis"], S_SUB * k, 150)
                    hgt = 34 + len(lines) * (S_SUB * k + 3)
                    need(math.ceil(hgt / LH) + 1)
                    pg, y = st["page"], st["y"]
                    r = fitz.Rect(X1 - 178, y - LH + 4, X1 - 4, y - LH + 4 + hgt)
                    pg.draw_rect(r + (2, 2, 2, 2), color=None, fill=(0, 0, 0), fill_opacity=0.08)
                    pg.draw_rect(r, color=None, fill=(1.0, 0.93, 0.55), fill_opacity=0.95)
                    yy = r.y0 + 32
                    for ln in lines:
                        st_.write(pg, r.x0 + 10, yy + 4, ln, S_SUB * k, (0.55, 0.15, 0.10), morph=(fitz.Point(r.x0, r.y0), fitz.Matrix(-1.5)))
                        yy += S_SUB * k + 3
                    st_.write(pg, r.x0 + 10, r.y0 + 15, "중요!", 12 * k, st_.ink_red)
                    star(r.x1 - 16, r.y0 + 11, 6, st_.ink_red)
                    st["y"] += math.ceil(hgt / LH) * LH
                else:
                    pg0, y0 = st["page"], st["y"]
                    lead = {"circle": "중요! ", "star": "", "box": "시험! "}[emph_style]
                    xx = X0 + (22 if emph_style == "star" else 8)
                    write(lead + sec["emphasis"], xx, size=S_NOTE, color=st_.ink_red)
                    if st["page"] is pg0:
                        if emph_style == "circle":
                            sketch_ellipse(fitz.Rect(X0 - 2, y0 - LH + 2, X1 + 4, st["y"] - LH + 8), st_.ink_red)
                        elif emph_style == "star":
                            star(X0 + 10, y0 - LH / 2 + 2, 7, st_.ink_red)
                        else:
                            sketch_box(fitz.Rect(X0 + 2, y0 - LH + 4, X1, st["y"] - LH + 7), st_.ink_red, width=1.1)
            if si < len(plan) - 1 and rnd.random() < 0.3:  # 가끔 구분선
                need(1)
                x = X0 + (X1 - X0) * 0.3
                _wobble_line(st["shape"], fitz.Point(x, st["y"] - LH / 2), fitz.Point(x + (X1 - X0) * 0.4, st["y"] - LH / 2), rnd, amp=2.5)
                st["shape"].finish(color=st_.ink_gray, width=0.7, closePath=False, stroke_opacity=0.5)
                st["y"] += LH // 2
        st["shape"].commit()
    except Full:  # 미리보기: 정해진 쪽수까지만
        pass
    meta = doc.metadata
    meta["title"] = f"{title} — 손글씨 노트"
    doc.set_metadata(meta)
    if out_pdf is None:
        return doc
    try:
        doc.subset_fonts()
    except Exception:  # noqa: BLE001
        pass
    doc.save(out_pdf, garbage=4, deflate=True)
    return out_pdf


SAMPLE = [{"heading": "가우스 소거법", "time": 75, "keywords": ["피벗"], "emphasis": "피벗이 0이면 행 교환 (시험!)",
           "notes": [{"text": "목표 = 행 사다리꼴로 만들기", "sub": ["위 → 아래로 하나씩 없애기"]},
                     {"text": "피벗: 각 행의 첫 0 아닌 수", "sub": []},
                     {"text": "연산 3가지: 교환, 상수배, 더하기", "sub": ["해 집합은 안 바뀜"]}]}]


def preview_png(style=None, zoom=0.9):
    """설정 화면 미리보기 (첫 쪽 PNG 바이트)."""
    doc = render_paper(SAMPLE, None, "선형대수학 3강", "미리보기", style=style, max_pages=1)
    return doc[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=fitz.Rect(0, 0, 595, 520)).tobytes("png")


def _subtitle(m):
    return "  /  ".join(x for x in (m.get("course"), f"{m['lecture_no']}강" if m.get("lecture_no") else "") if x)


def redraw(lid):
    """저장된 필기 내용으로 새 스타일만 다시 그려요 (AI를 다시 안 불러서 금방 끝나요)."""
    pn = store.read(lid, "papernotes")
    if not pn or not pn.get("plan"):
        return None
    m = store.meta(lid)
    out = store.lecture_dir(lid) / "materials" / pn["out"]
    render_paper(pn["plan"], out, m.get("title", ""), _subtitle(m))
    return out


def make_papernotes(lid, progress=None):
    segs = store.transcript(lid)
    if not segs:
        raise ValueError("받아쓰기가 있어야 필기할 수 있어요")
    end = segs[-1]["end"]
    secs = [s for s in (store.read(lid, "sections") or []) if isinstance(s, dict) and "start" in s]
    if secs:
        bounds = [(s["start"], secs[k + 1]["start"] if k + 1 < len(secs) else end + 1, s.get("title", ""))
                  for k, s in enumerate(secs)]
    else:  # 섹션이 없으면 5분씩
        bounds = [(t, t + 300, "") for t in range(0, int(end) + 1, 300)]
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def one(a, b, title):
        excerpt = " ".join(s["text"] for s in segs if a <= s["start"] < b)
        if not excerpt.strip():
            return None
        try:
            return section_notes(title, excerpt, a)
        except llm.LLMError:
            return {"heading": title or f"{fmt_time(a)}~", "notes": [{"text": excerpt[:40] + "…", "sub": []}],
                    "keywords": [], "emphasis": "", "time": a}

    results, done = [None] * len(bounds), 0
    if progress:
        progress(f"공책에 필기하는 중 (0/{len(bounds)})")
    with ThreadPoolExecutor(max_workers=2) as ex:  # 구간 2개씩 동시에
        futs = {ex.submit(one, *bd): i for i, bd in enumerate(bounds)}
        for f in as_completed(futs):
            results[futs[f]] = f.result()
            done += 1
            if progress:
                progress(f"공책에 필기하는 중 ({done}/{len(bounds)})")
    plan = [p for p in results if p]
    m = store.meta(lid)
    d = store.lecture_dir(lid) / "materials"
    d.mkdir(exist_ok=True)
    out = d / OUT_NAME
    render_paper(plan, out, m.get("title", ""), _subtitle(m))
    store.write(lid, "papernotes", {"out": out.name, "plan": plan})
    return out
