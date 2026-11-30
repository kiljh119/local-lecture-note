"""손글씨 필기 스타일 고르기: 글씨체 · 크기 · 종이 · 줄 · 펜 + 미리보기. (설정 화면과 강의 '필기·자료' 탭에서 같이 써요)"""
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import backend as be
from .theme import T
from .widgets import IconButton, label


class HandStylePanel(QWidget):
    """바꾸면 바로 저장되고 미리보기가 다시 그려져요. changed 신호로 알려줘요."""

    changed = Signal()

    def __init__(self, compact=False):
        super().__init__()
        from app import handstyle

        self.opts = handstyle.options()
        cur = be.settings()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(18)
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        self.boxes = {}
        names = [("hand_font", "글씨체"), ("hand_size", "글씨 크기"), ("paper", "종이 색"), ("paper_lines", "줄 모양"), ("ink", "펜 색")]
        for r, (key, name) in enumerate(names):
            cb = QComboBox()
            for k, v in self.opts[key].items():
                cb.addItem(v, k)
            i = cb.findData(cur.get(key))
            cb.setCurrentIndex(max(0, i))
            cb.currentIndexChanged.connect(lambda _=0, kk=key: self._pick(kk))
            self.boxes[key] = cb
            form.addWidget(label(name, "Muted"), r, 0)
            form.addWidget(cb, r, 1)
        self.font_path = cur.get("hand_font_path") or ""
        self.pick_btn = IconButton("글씨체 파일 고르기", "file")
        self.pick_btn.clicked.connect(self._choose_font)
        self.font_lbl = label("", "Faint", wrap=True)
        form.addWidget(self.pick_btn, len(names), 1)
        form.addWidget(self.font_lbl, len(names) + 1, 0, 1, 2)
        form.setRowStretch(len(names) + 2, 1)
        form.setColumnStretch(1, 1)
        form.setColumnMinimumWidth(0, 70)
        left = QVBoxLayout()
        left.addLayout(form)
        left.addWidget(label("내 손글씨 폰트(.ttf/.otf)도 쓸 수 있어요. 폰트에 없는 글자는 나눔손글씨 펜으로 채워요.", "Faint", wrap=True))
        left.addStretch(1)
        h.addLayout(left, 1)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.preview.setMinimumSize(260 if compact else 320, 200)
        self.preview.setStyleSheet(f"border:1px solid {T['line2']}; border-radius:8px;")
        h.addWidget(self.preview, 0, Qt.AlignTop)
        self._sync_font_row()
        self._timer = QTimer(self, singleShot=True, interval=120, timeout=self._render)
        self._timer.start()

    def _sync_font_row(self):
        custom = self.boxes["hand_font"].currentData() == "custom"
        self.pick_btn.setVisible(custom)
        self.font_lbl.setVisible(custom)
        self.font_lbl.setText(Path(self.font_path).name if self.font_path else "아직 고른 파일이 없어요 (기본 펜 글씨로 보여요)")

    def _choose_font(self):
        start = self.font_path or str(Path.home() / "AppData/Local/Microsoft/Windows/Fonts")
        p, _ = QFileDialog.getOpenFileName(self, "손글씨 폰트 고르기", start, "폰트 (*.ttf *.otf)")
        if p:
            self.font_path = p
            be.save_handstyle(hand_font_path=p)
            self._sync_font_row()
            self._timer.start()
            self.changed.emit()

    def _pick(self, key):
        be.save_handstyle(**{key: self.boxes[key].currentData()})
        if key == "hand_font":
            self._sync_font_row()
            if self.boxes[key].currentData() == "custom" and not self.font_path:
                self._choose_font()
        self._timer.start()
        self.changed.emit()

    def _render(self):
        def done(png):
            try:  # 그새 화면을 옮겨 미리보기가 사라졌으면 그만
                pm = QPixmap()
                pm.loadFromData(png)
                w = self.preview.minimumWidth()
                self.preview.setPixmap(pm.scaledToWidth(w, Qt.SmoothTransformation))
            except RuntimeError:
                pass
        be.run(be.handstyle_preview, on_done=done)
