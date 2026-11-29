"""손글씨 필기 스타일: 글씨체 · 글씨 크기 · 종이 색 · 줄 모양 · 펜 색. (설정에 저장, 공책·슬라이드 필기에 같이 써요)"""
from pathlib import Path

import fitz  # PyMuPDF

from . import config

FONT_DIR = Path(__file__).parent / "fonts"
FONTS = {
    "pen": ("나눔손글씨 펜", FONT_DIR / "NanumPenScript-Regular.ttf"),
    "brush": ("나눔손글씨 붓", FONT_DIR / "NanumBrushScript-Regular.ttf"),
    "custom": ("내 글씨체 파일", None),
}
SIZES = {"small": ("작게", 0.88), "normal": ("보통", 1.0), "large": ("크게", 1.14)}
# 종이: (바탕, 줄, 여백선, 어두운 종이인지)
PAPERS = {
    "cream": ("미색 노트", (0.992, 0.978, 0.945), (0.84, 0.87, 0.93), (0.92, 0.66, 0.66), False),
    "white": ("흰 종이", (1, 1, 1), (0.85, 0.87, 0.91), (0.93, 0.70, 0.70), False),
    "yellow": ("노란 리갈패드", (1.0, 0.975, 0.80), (0.72, 0.80, 0.90), (0.90, 0.55, 0.55), False),
    "mint": ("민트", (0.925, 0.965, 0.94), (0.76, 0.86, 0.82), (0.88, 0.64, 0.64), False),
    "gray": ("연회색", (0.95, 0.95, 0.955), (0.83, 0.84, 0.87), (0.90, 0.66, 0.66), False),
    "dark": ("칠판(어두운)", (0.13, 0.15, 0.15), (0.26, 0.30, 0.30), (0.55, 0.32, 0.32), True),
}
LINES = {"ruled": "줄 노트", "grid": "모눈", "dots": "점선 모눈", "blank": "무지"}
# 펜: (밝은 종이용, 어두운 종이용)
INKS = {
    "blue": ("파란 펜", (0.13, 0.27, 0.66), (0.60, 0.75, 1.0)),
    "black": ("검정 펜", (0.15, 0.15, 0.18), (0.93, 0.93, 0.92)),
    "purple": ("보라 펜", (0.38, 0.24, 0.70), (0.78, 0.68, 1.0)),
    "green": ("초록 펜", (0.10, 0.45, 0.30), (0.55, 0.88, 0.68)),
}
DEFAULT = {"hand_font": "pen", "hand_font_path": "", "hand_size": "normal", "paper": "cream", "paper_lines": "ruled", "ink": "blue"}


class Style:
    def __init__(self, **over):
        s = {k: (config.get(k) or v) for k, v in DEFAULT.items()}
        s.update({k: v for k, v in over.items() if v not in (None, "")})
        self.raw = s
        path = FONTS.get(s["hand_font"], FONTS["pen"])[1]
        if s["hand_font"] == "custom":
            p = Path(s["hand_font_path"] or "")
            path = p if p.suffix.lower() in (".ttf", ".otf") and p.exists() else None
        self.fallback = FONTS["pen"][1]
        self.font_file = Path(path or self.fallback)
        self.font = fitz.Font(fontfile=str(self.font_file))
        self.fb_font = fitz.Font(fontfile=str(self.fallback))
        self.scale = SIZES.get(s["hand_size"], SIZES["normal"])[1]
        _, self.paper, self.rule, self.margin, self.dark = PAPERS.get(s["paper"], PAPERS["cream"])
        self.lines = s["paper_lines"] if s["paper_lines"] in LINES else "ruled"
        ink = INKS.get(s["ink"], INKS["blue"])
        self.ink = ink[2] if self.dark else ink[1]
        self.ink_dark = (0.93, 0.93, 0.92) if self.dark else (0.16, 0.17, 0.22)   # 제목
        self.ink_gray = (0.66, 0.68, 0.70) if self.dark else (0.42, 0.40, 0.38)   # 보충·시간
        self.ink_red = (1.0, 0.52, 0.50) if self.dark else (0.78, 0.18, 0.18)
        self.hilite = (1.0, 0.86, 0.35)
        self.hilite_opacity = 0.32 if self.dark else 0.45

    def setup_page(self, page):
        page.insert_font(fontname="hand", fontfile=str(self.font_file))
        if self.font_file != self.fallback:
            page.insert_font(fontname="hand2", fontfile=str(self.fallback))

    def has(self, ch):
        return ch.isspace() or self.font.has_glyph(ord(ch))

    def length(self, text, size):
        """글자 폭 (내 글씨체에 없는 글자는 기본 펜 글씨 폭으로)."""
        if self.font_file == self.fallback:
            return self.font.text_length(text, fontsize=size)
        return sum(self.font.text_length(c, fontsize=size) if self.has(c) else self.fb_font.text_length(c, fontsize=size) for c in text)

    def write(self, page, x, y, text, size, color, morph=None):
        """한 줄 쓰기. 글씨체에 없는 글자는 기본 펜 글씨로 이어 써요."""
        if not text or not text.strip():
            return
        if self.font_file == self.fallback or all(self.has(c) for c in text):
            page.insert_text((x, y), text, fontname="hand", fontsize=size, color=color, morph=morph)
            return
        run, cur_main = "", None
        for c in text + "\0":
            main = c == "\0" or self.has(c)
            if cur_main is None:
                cur_main = main
            if c == "\0" or main != cur_main:
                if run:
                    page.insert_text((x, y), run, fontname="hand" if cur_main else "hand2", fontsize=size, color=color, morph=morph)
                    x += self.length(run, size)
                run, cur_main = "", main
            if c != "\0":
                run += c

    def draw_paper(self, page, rect, top, lh, margin_x=None):
        """종이 바탕 + 줄/모눈/점 + 빨간 여백선."""
        page.draw_rect(rect, color=None, fill=self.paper)
        x0, x1 = rect.x0 + 14, rect.x1 - 14
        if self.lines == "ruled":
            y = top
            while y <= rect.y1 - 20:
                page.draw_line((x0, y), (x1, y), color=self.rule, width=0.6)
                y += lh
        elif self.lines in ("grid", "dots"):
            step = lh / 2
            y = top
            while y <= rect.y1 - 10:
                if self.lines == "grid":
                    page.draw_line((x0, y), (x1, y), color=self.rule, width=0.4)
                else:
                    x = x0
                    while x <= x1:
                        page.draw_circle((x, y), 0.95, color=None, fill=self.rule)
                        x += step
                y += step
            if self.lines == "grid":
                x = x0
                while x <= x1:
                    page.draw_line((x, rect.y0 + 10), (x, rect.y1 - 10), color=self.rule, width=0.4)
                    x += step
        if margin_x is not None and self.lines in ("ruled", "blank"):
            page.draw_line((margin_x, rect.y0), (margin_x, rect.y1), color=self.margin, width=0.9)


def options():
    """설정 화면에 보여줄 선택지."""
    return {
        "hand_font": {k: v[0] for k, v in FONTS.items()},
        "hand_size": {k: v[0] for k, v in SIZES.items()},
        "paper": {k: v[0] for k, v in PAPERS.items()},
        "paper_lines": dict(LINES),
        "ink": {k: v[0] for k, v in INKS.items()},
    }
