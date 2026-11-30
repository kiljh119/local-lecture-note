"""자주 쓰는 위젯 조각."""
import re

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QScrollArea, QSizePolicy, QTextBrowser,
                               QToolButton, QVBoxLayout, QWidget)

from . import theme
from .theme import T


def math_html(text, px=15, color=None):
    """$수식$이 들어 있으면 수식 그림을 넣은 HTML, 아니면 None."""
    from app import mathrender

    return mathrender.to_html(text, px, color or T["text"])


def math_markdown(text, px=15):
    """마크다운 속 $수식$ → 수식 그림 (![](파일)). 큰 수식($$)은 따로 한 줄."""
    from app import mathrender

    if not mathrender.has_math(text):
        return text
    out = []
    for part in mathrender.split(text):
        if part[0] == "text":
            out.append(part[1])
            continue
        r = mathrender.png_path(part[1], px, T["text"], scale=1.0)
        if not r:
            out.append("`" + part[1] + "`")
            continue
        img = f"![수식]({r[0].as_uri()})"  # 대체 글이 비어 있으면 Qt가 그림을 버려요
        out.append(f"\n\n{img}\n\n" if part[2] else img)
    return "".join(out)


def label(text="", obj=None, wrap=False, select=False):
    w = QLabel(text)
    html = math_html(text) if text and "$" in text else None
    if html:  # 수식은 그림으로
        w.setTextFormat(Qt.RichText)
        w.setText(html)
    if obj:
        w.setObjectName(obj)
        if obj.startswith("Tag"):  # 꼬리표는 글자만큼만
            w.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    w.setWordWrap(wrap)
    if select:
        w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


class IconButton(QPushButton):
    """아이콘 + 글자 버튼. 테마가 바뀌면 아이콘 색도 따라 바뀌어요."""

    def __init__(self, text="", icon=None, kind=None, parent=None):
        super().__init__(text, parent)
        self._icon = icon
        self.kind = kind
        if kind:
            self.setObjectName(kind)
        self.setCursor(Qt.PointingHandCursor)
        self.setIconSize(QSize(16, 16))
        self.refresh()
        theme.on_change(self.refresh)

    def refresh(self):
        if self._icon:
            color = T["accent_ink"] if self.kind == "Primary" else (T["text2"] if self.kind in ("Ghost", "Nav", "Tab") else T["text"])
            self.setIcon(theme.icon(self._icon, color))

    def set_icon(self, name):
        self._icon = name
        self.refresh()


def tool(icon, tip, cb=None):
    b = QToolButton()
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setIconSize(QSize(17, 17))

    def ref():
        b.setIcon(theme.icon(icon, T["text2"]))
    ref()
    theme.on_change(ref)
    if cb:
        b.clicked.connect(cb)
    return b


class Card(QFrame):
    def __init__(self, flat=False, parent=None):
        super().__init__(parent)
        self.setObjectName("CardFlat" if flat else "Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(8)

    def add(self, w):
        (self.lay.addLayout if isinstance(w, QLayout) else self.lay.addWidget)(w)
        return w


def hline():
    f = QFrame()
    f.setObjectName("Line")
    return f


def row(*widgets, spacing=8, stretch_last=False, margins=(0, 0, 0, 0)):
    h = QHBoxLayout()
    h.setContentsMargins(*margins)
    h.setSpacing(spacing)
    for w in widgets:
        if w == "stretch":
            h.addStretch(1)
        elif isinstance(w, QLayout):
            h.addLayout(w)
        else:
            h.addWidget(w)
    if stretch_last:
        h.addStretch(1)
    return h


def clear(layout):
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w:
            w.hide()  # 지워지기 전 한 순간에 새 내용과 겹쳐 그려지지 않게
            w.deleteLater()
        elif it.layout():
            clear(it.layout())


class Scroll(QScrollArea):
    """세로 스크롤 페이지. body(QVBoxLayout)에 위젯을 넣어요."""

    def __init__(self, max_width=880, margins=(40, 28, 40, 40), align="center"):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        outer = QWidget()
        outer.setObjectName("ScrollBody")
        ol = QHBoxLayout(outer)
        ol.setContentsMargins(*margins)
        self.inner = QWidget()
        self.inner.setMaximumWidth(max_width)
        self.body = QVBoxLayout(self.inner)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(12)
        if align == "center":
            ol.addStretch(1)
        ol.addWidget(self.inner, 100)
        ol.addStretch(1)
        self.setWidget(outer)

    def add(self, w):
        (self.body.addLayout if isinstance(w, QLayout) else self.body.addWidget)(w)
        return w

    def end(self):
        self.body.addStretch(1)


_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")


def no_emoji(s):
    return _EMOJI.sub("", s or "")


class Markdown(QTextBrowser):
    """마크다운을 그대로 보여줘요 (높이가 내용에 맞춰 늘어나요)."""

    def __init__(self, text="", autosize=True):
        super().__init__()
        self.setOpenExternalLinks(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff if autosize else Qt.ScrollBarAsNeeded)
        self.autosize = autosize
        self._text = text
        self.document().setDocumentMargin(0)
        self.render()
        theme.on_change(self.render)

    def set(self, text):
        self._text = text
        self.render()

    def render(self):
        self.setMarkdown(math_markdown(no_emoji(self._text)))
        self._polish()

    # 마크다운으로 불러온 문서엔 스타일시트가 안 먹어서, 줄 간격·제목 여백·목록을 문서에 직접 입혀요
    HEAD = {1: (21, 0, 6), 2: (17, 22, 6), 3: (15, 16, 4), 4: (14, 12, 2)}  # 크기px, 위 여백, 아래 여백

    def _polish(self):
        from PySide6.QtGui import QBrush, QColor, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextListFormat

        doc = self.document()
        first = True
        seen_lists = set()
        b = doc.begin()
        while b.isValid():
            bf = b.blockFormat()
            lvl = bf.headingLevel()
            cf = QTextCharFormat()
            if lvl:
                size, top, bottom = self.HEAD.get(lvl, self.HEAD[4])
                bf.setTopMargin(0 if first else top)
                bf.setBottomMargin(bottom)
                bf.setLineHeight(130, QTextBlockFormat.ProportionalHeight.value)
                cf.setFontPointSize(size * 0.75)
                cf.setFontWeight(QFont.DemiBold)
                cf.setForeground(QBrush(QColor(T["text"])))
            else:
                lst = b.textList()
                bf.setLineHeight(150 if lst else 165, QTextBlockFormat.ProportionalHeight.value)
                bf.setTopMargin(0)
                bf.setBottomMargin(3 if lst else 10)
                cf.setForeground(QBrush(QColor(T["text"])))
                if lst and id(lst) not in seen_lists:
                    seen_lists.add(id(lst))
                    lf = lst.format()
                    depth = max(1, lf.indent())
                    lf.setIndent(depth)
                    lf.setStyle(QTextListFormat.ListDisc if depth == 1 else QTextListFormat.ListCircle)
                    lst.setFormat(lf)
            cur = QTextCursor(b)
            cur.setBlockFormat(bf)
            cur.movePosition(QTextCursor.StartOfBlock)
            cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            cur.mergeCharFormat(cf)
            first = False
            b = b.next()
        doc.setIndentWidth(18)
        self.setStyleSheet(f"QTextBrowser {{ background: transparent; color: {T['text']}; font-size: 14px; }}")
        if self.autosize:
            sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            sp.setHeightForWidth(True)
            self.setSizePolicy(sp)
            self.updateGeometry()

    # 높이 = 지금 너비에서 글이 차지하는 높이. (처음 좁은 너비로 계산한 높이가 남아 빈 공간이 생기던 문제)
    def hasHeightForWidth(self):
        return self.autosize

    def heightForWidth(self, w):
        doc = self.document().clone()
        doc.setTextWidth(max(50, w - 2 * self.frameWidth()))
        return int(doc.size().height()) + 6

    def sizeHint(self):
        s = super().sizeHint()
        if self.autosize:
            s.setHeight(self.heightForWidth(self.width() if self.width() > 50 else 640))
        return s

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        if self.autosize:
            s.setHeight(self.heightForWidth(self.width() if self.width() > 50 else 640))
        return s

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.autosize and e.size().width() != e.oldSize().width():
            self.updateGeometry()


class FlipCard(QFrame):
    """복습·플래시카드: 창 너비에 맞춰 줄바꿈되고, 길면 카드 안에서 스크롤돼요. 누르면 clicked."""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(220)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(28, 24, 28, 24)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setTextInteractionFlags(Qt.NoTextInteraction)
        self.text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        hv.addStretch(1)
        hv.addWidget(self.text)
        hv.addStretch(1)
        self.scroll.setWidget(holder)
        lay.addWidget(self.scroll)
        self.back = False
        theme.on_change(self._style)

    def set(self, text, back=False):
        self.back = back
        html = math_html(text, 18 if back else 22) if text and "$" in text else None
        self.text.setTextFormat(Qt.RichText if html else Qt.AutoText)
        self.text.setText(html or text)
        self._style()
        self.scroll.verticalScrollBar().setValue(0)

    def _style(self):
        self.setStyleSheet(f"FlipCard{{background:{T['surface2'] if self.back else T['surface']}; border:1px solid {T['line2']}; border-radius:12px;}}")
        self.text.setStyleSheet(f"background:transparent; color:{T['text']}; font-size:{16 if self.back else 21}px;"
                                f"font-weight:{400 if self.back else 600}; line-height:150%;")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()


class Spinner(QLabel):
    """점 세 개가 도는 작은 진행 표시."""

    def __init__(self, text=""):
        super().__init__()
        self.setObjectName("Muted")
        self._t, self._i = text, 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(350)
        self._tick()

    def set_text(self, t):
        self._t = t
        self._tick()

    def _tick(self):
        self._i = (self._i + 1) % 4
        self.setText(f"{self._t} {'·' * self._i}")


class FlowWidget(QWidget):
    """버튼이 줄바꿈되며 놓이는 줄."""

    def __init__(self, spacing=6):
        super().__init__()
        from PySide6.QtWidgets import QLayout as _L

        self.lay = _Flow(self, spacing)


class _Flow(QLayout):
    def __init__(self, parent, spacing):
        super().__init__(parent)
        self.items, self.sp = [], spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(w, True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._do(r.width(), False, r.x(), r.y())

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self.items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, width, test, x0=0, y0=0):
        x, y, lh = x0, y0, 0
        for it in self.items:
            sz = it.sizeHint()
            if x + sz.width() > x0 + width and lh > 0:
                x, y, lh = x0, y + lh + self.sp, 0
            if not test:
                from PySide6.QtCore import QRect

                it.setGeometry(QRect(x, y, sz.width(), sz.height()))
            x += sz.width() + self.sp
            lh = max(lh, sz.height())
        return y + lh - y0
