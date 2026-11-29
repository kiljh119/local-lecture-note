"""수식(LaTeX) 그리기: $...$ / $$...$$ / \\(...\\) / \\[...\\] 를 찾아 벡터(SVG)로 그려요.
공책 필기 PDF에는 벡터로, 프로그램 화면에는 PNG로 넣어요. (ziamath: 순수 파이썬, 수학 글꼴 포함, 행렬·분수 지원)"""
import hashlib
import re
import tempfile
from functools import lru_cache
from pathlib import Path

_PAT = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\$(?!\s)([^$\n]+?)(?<!\s)\$|\\\((.+?)\\\)", re.S)


def has_math(text):
    return bool(text) and bool(_PAT.search(text))


def split(text):
    """글 → [("text", 글) | ("math", tex, block여부)]"""
    out, i = [], 0
    for m in _PAT.finditer(text or ""):
        if m.start() > i:
            out.append(("text", text[i:m.start()]))
        tex = next(g for g in m.groups() if g is not None).strip()
        out.append(("math", tex, m.group(1) is not None or m.group(2) is not None))
        i = m.end()
    if i < len(text or ""):
        out.append(("text", text[i:]))
    return out


def _hex(color):
    if isinstance(color, str):
        return color
    return "#%02x%02x%02x" % tuple(int(max(0, min(1, c)) * 255) for c in color[:3])


@lru_cache(maxsize=512)
def svg(tex, size=20, color="#000000"):
    """LaTeX → SVG 글자열. 못 그리면 None (그땐 원래 글자로 보여줘요)."""
    try:
        import ziamath as zm

        zm.config.svg2 = False  # <symbol>/<use> 없이 바로 그린 경로로 (PDF 변환이 symbol을 못 그려요)
        if "\\begin" in tex:  # 행렬 줄바꿈 \\ 가 \ 하나로 온 경우 (예: 1&0\0&1) 되살리기
            tex = re.sub(r"(?<!\\)\\(?=\s*[-+\d.a-z(])(?![a-zA-Z]{2,})", r"\\\\", tex)
        return zm.Latex(tex, size=size, color=_hex(color)).svg()
    except Exception:  # noqa: BLE001
        return None


def pdf_doc(tex, size=20, color=(0, 0, 0)):
    """PyMuPDF에 붙일 수 있는 한 쪽짜리 PDF(벡터). 실패하면 None."""
    s = svg(tex, size, _hex(color))
    if not s:
        return None
    try:
        import fitz

        d = fitz.open("svg", s.encode("utf-8"))
        pdf = fitz.open("pdf", d.convert_to_pdf())
        return pdf if pdf.page_count else None
    except Exception:  # noqa: BLE001
        return None


_CACHE = Path(tempfile.gettempdir()) / "LocalLectureNote-math"


def png_path(tex, px=16, color="#000000", scale=2.0):
    """화면용 PNG 파일 경로 (선명하게 2배로 그려서 HTML width로 줄여요). (경로, 너비, 높이) / 실패하면 None."""
    key = hashlib.md5(f"{tex}|{px}|{color}|{scale}".encode()).hexdigest()[:16]
    _CACHE.mkdir(exist_ok=True)
    f = _CACHE / f"{key}.png"
    meta = _CACHE / f"{key}.txt"
    if f.exists() and meta.exists():
        w, h = meta.read_text().split()
        return f, int(w), int(h)
    doc = pdf_doc(tex, px, color)
    if not doc:
        return None
    import fitz

    page = doc[0]
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=True)
    pix.save(str(f))
    w, h = int(page.rect.width), int(page.rect.height)
    meta.write_text(f"{w} {h}")
    return f, w, h


def to_html(text, px=16, color="#000000"):
    """화면 글(일반 텍스트)의 수식을 <img>로 바꾼 HTML. 수식이 없으면 None."""
    if not has_math(text):
        return None
    import html

    parts = []
    for p in split(text):
        if p[0] == "text":
            parts.append(html.escape(p[1]).replace("\n", "<br>"))
            continue
        r = png_path(p[1], px, color)
        if not r:
            parts.append(html.escape(p[1]))
            continue
        f, w, h = r
        img = f'<img src="{f.as_posix()}" width="{w}" height="{h}" style="vertical-align: middle">'
        parts.append(f"<br>{img}<br>" if p[2] else img)
    return "".join(parts)
