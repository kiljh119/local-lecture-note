"""자주 쓰는 위젯 조각."""
import re

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QScrollArea, QSizePolicy, QTextBrowser,
                               QToolButton, QVBoxLayout, QWidget)

from . import theme
from .theme import T


def label(text="", obj=None, wrap=False, select=False):
    w = QLabel(text)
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
        self.document().setDefaultStyleSheet(
            f"h1{{font-size:20px;font-weight:600;margin:4px 0 10px}} h2{{font-size:16px;font-weight:600;margin:18px 0 6px}}"
            f"h3{{font-size:14px;font-weight:600;margin:14px 0 4px}} p,li{{line-height:160%;color:{T['text']}}}"
            f"strong{{font-weight:600}} code{{background:{T['surface2']}}} a{{color:{T['accent']}}}")
        self.setMarkdown(no_emoji(self._text))
        if self.autosize:
            QTimer.singleShot(0, self._fit)

    def _fit(self):
        self.document().setTextWidth(self.viewport().width())
        self.setFixedHeight(int(self.document().size().height()) + 8)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.autosize:
            self._fit()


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
