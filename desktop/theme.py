"""리니어풍 미니멀 테마 (다크·라이트). 색은 무채색 + 보라 포인트 하나, 1px 선, 작은 둥근 모서리."""
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

FONTS = Path(__file__).resolve().parent.parent / "app" / "fonts"

DARK = {
    "bg": "#0B0C0E", "side": "#0F1012", "surface": "#141518", "surface2": "#1A1B1F", "hover": "#1E2024",
    "line": "#24262B", "line2": "#2E3036", "text": "#ECEDEE", "text2": "#9A9EA6", "text3": "#6B6F78",
    "accent": "#7C7FF2", "accent_hover": "#8F92F7", "accent_ink": "#FFFFFF", "accent_soft": "#23244A",
    "ok": "#4CB782", "warn": "#E5A84B", "danger": "#EB6A6A", "hl": "#2A2B52", "shadow": "#000000",
}
LIGHT = {
    "bg": "#FFFFFF", "side": "#F7F7F8", "surface": "#FFFFFF", "surface2": "#F4F4F6", "hover": "#EEEEF1",
    "line": "#E8E8EC", "line2": "#DCDCE1", "text": "#16171A", "text2": "#62666E", "text3": "#8E929A",
    "accent": "#5E61D8", "accent_hover": "#4D50C8", "accent_ink": "#FFFFFF", "accent_soft": "#ECECFC",
    "ok": "#2F8F5E", "warn": "#B7791F", "danger": "#D14343", "hl": "#ECECFC", "shadow": "#000000",
}
T = dict(DARK)  # 현재 테마 (apply()가 바꿔요)
_listeners = []


def settings():
    return QSettings("LocalLectureNote", "desktop")


def mode():
    return settings().value("theme", "dark")


def load_fonts():
    fam = None
    for f in sorted(FONTS.glob("Pretendard-*.otf")):
        i = QFontDatabase.addApplicationFont(str(f))
        if i >= 0:
            fam = QFontDatabase.applicationFontFamilies(i)[0]
    hand = QFontDatabase.addApplicationFont(str(FONTS / "NanumPenScript-Regular.ttf"))
    return fam or "Malgun Gothic"


FAMILY = "Pretendard"


def on_change(fn):
    _listeners.append(fn)


def apply(app: QApplication, m=None):
    m = m or mode()
    settings().setValue("theme", m)
    T.clear()
    T.update(DARK if m == "dark" else LIGHT)
    f = QFont(FAMILY, 10)
    f.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(f)
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "surface2"),
                      (QPalette.Text, "text"), (QPalette.WindowText, "text"), (QPalette.Button, "surface"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"), (QPalette.HighlightedText, "accent_ink"),
                      (QPalette.PlaceholderText, "text3"), (QPalette.ToolTipBase, "surface2"), (QPalette.ToolTipText, "text")):
        pal.setColor(role, QColor(T[key]))
    app.setPalette(pal)
    app.setStyleSheet(qss())
    for fn in list(_listeners):
        try:
            fn()
        except RuntimeError:  # 지워진 위젯
            _listeners.remove(fn)


def qss():
    t = T
    return f"""
    * {{ font-family: "{FAMILY}", "Malgun Gothic"; font-size: 13px; color: {t['text']}; outline: none; }}
    QMainWindow, QWidget#Page, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget#ScrollBody {{ background: {t['bg']}; }}
    QWidget#Sidebar {{ background: {t['side']}; border-right: 1px solid {t['line']}; }}
    QLabel {{ background: transparent; }}
    QLabel#H1 {{ font-size: 24px; font-weight: 600; letter-spacing: -0.4px; }}
    QLabel#H2 {{ font-size: 16px; font-weight: 600; letter-spacing: -0.2px; }}
    QLabel#H3 {{ font-size: 13px; font-weight: 600; }}
    QLabel#Muted, QLabel#Meta {{ color: {t['text2']}; }}
    QLabel#Faint {{ color: {t['text3']}; font-size: 12px; }}
    QLabel#Eyebrow {{ color: {t['text3']}; font-size: 11px; font-weight: 600; letter-spacing: 0.6px; }}
    QLabel#Brand {{ font-size: 14px; font-weight: 600; }}
    QLabel#Error {{ color: {t['danger']}; }}
    QLabel#Ok {{ color: {t['ok']}; }}
    QLabel#Tag {{ color: {t['text2']}; border: 1px solid {t['line2']}; border-radius: 4px; padding: 0 6px; font-size: 11px; font-weight: 600; }}
    QLabel#TagAccent {{ color: {t['accent']}; background: {t['accent_soft']}; border-radius: 4px; padding: 1px 6px; font-size: 11px; font-weight: 600; }}
    QLabel#TagWarn {{ color: {t['warn']}; border: 1px solid {t['warn']}; border-radius: 4px; padding: 0 6px; font-size: 11px; font-weight: 600; }}
    QLabel#TagOk {{ color: {t['ok']}; border: 1px solid {t['ok']}; border-radius: 4px; padding: 0 6px; font-size: 11px; font-weight: 600; }}
    QFrame#Card {{ background: {t['surface']}; border: 1px solid {t['line']}; border-radius: 8px; }}
    QFrame#CardFlat {{ background: {t['surface2']}; border: 1px solid {t['line']}; border-radius: 8px; }}
    QFrame#Banner {{ background: {t['surface2']}; border: 1px solid {t['line2']}; border-radius: 8px; }}
    QFrame#BannerErr {{ background: transparent; border: 1px solid {t['danger']}; border-radius: 8px; }}
    QFrame#Line {{ background: {t['line']}; max-height: 1px; min-height: 1px; border: none; }}

    QPushButton {{ background: {t['surface']}; border: 1px solid {t['line2']}; border-radius: 6px; padding: 5px 11px; font-weight: 500; }}
    QPushButton:hover {{ background: {t['hover']}; }}
    QPushButton:pressed {{ background: {t['surface2']}; }}
    QPushButton:disabled {{ color: {t['text3']}; }}
    QPushButton#Primary {{ background: {t['accent']}; border-color: {t['accent']}; color: {t['accent_ink']}; font-weight: 600; }}
    QPushButton#Primary:hover {{ background: {t['accent_hover']}; border-color: {t['accent_hover']}; }}
    QPushButton#Ghost {{ background: transparent; border: none; color: {t['text2']}; padding: 5px 8px; text-align: left; }}
    QPushButton#Ghost:hover {{ background: {t['hover']}; color: {t['text']}; }}
    QPushButton#Nav {{ background: transparent; border: none; text-align: left; padding: 6px 8px; color: {t['text2']}; font-weight: 500; }}
    QPushButton#Nav:hover {{ background: {t['hover']}; color: {t['text']}; }}
    QPushButton#Nav:checked {{ background: {t['hover']}; color: {t['text']}; }}
    QPushButton#Tab {{ background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 0; padding: 8px 2px; margin-right: 18px; color: {t['text2']}; }}
    QPushButton#Tab:hover {{ color: {t['text']}; }}
    QPushButton#Tab:checked {{ color: {t['text']}; border-bottom-color: {t['accent']}; font-weight: 600; }}
    QPushButton#Choice {{ text-align: left; padding: 9px 12px; border-radius: 6px; }}
    QPushButton#Choice[state="right"] {{ border-color: {t['ok']}; color: {t['ok']}; }}
    QPushButton#Choice[state="wrong"] {{ border-color: {t['danger']}; color: {t['danger']}; }}
    QPushButton#Seg {{ border-radius: 0; padding: 4px 10px; }}
    QPushButton#Seg:checked {{ background: {t['accent_soft']}; color: {t['accent']}; border-color: {t['accent']}; }}
    QPushButton#Toggle:checked {{ background: {t['accent_soft']}; color: {t['accent']}; border-color: {t['accent']}; }}
    QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px; }}
    QToolButton:hover {{ background: {t['hover']}; }}

    QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{ background: {t['surface']}; border: 1px solid {t['line2']}; border-radius: 6px; padding: 5px 8px; selection-background-color: {t['accent']}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {t['accent']}; }}
    QLineEdit#Search {{ background: {t['surface2']}; border-color: {t['line']}; }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    QComboBox QAbstractItemView {{ background: {t['surface']}; border: 1px solid {t['line2']}; selection-background-color: {t['hover']}; selection-color: {t['text']}; }}
    QCheckBox, QRadioButton {{ spacing: 7px; background: transparent; }}
    QCheckBox::indicator, QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {t['line2']}; background: {t['surface']}; }}
    QCheckBox::indicator {{ border-radius: 4px; }}
    QRadioButton::indicator {{ border-radius: 7px; }}
    QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}

    QTreeWidget, QListWidget {{ background: transparent; border: none; }}
    QTreeWidget::item, QListWidget::item {{ padding: 5px 4px; border-radius: 6px; }}
    QTreeWidget::item:hover, QListWidget::item:hover {{ background: {t['hover']}; }}
    QTreeWidget::item:selected, QListWidget::item:selected {{ background: {t['hover']}; color: {t['text']}; }}
    QTreeWidget::branch {{ background: transparent; }}
    QTreeWidget::indicator {{ width: 14px; height: 14px; border: 1px solid {t['text3']}; border-radius: 4px; background: {t['surface']}; }}
    QTreeWidget::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
    QTextBrowser {{ background: transparent; border: none; }}

    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t['line2']}; border-radius: 3px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: {t['text3']}; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {t['line2']}; border-radius: 3px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; width: 0; }}
    QProgressBar {{ background: {t['line']}; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; text-align: center; }}
    QProgressBar::chunk {{ background: {t['accent']}; border-radius: 2px; }}
    QSlider::groove:horizontal {{ height: 4px; background: {t['line2']}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: {t['text']}; }}
    QToolTip {{ background: {t['surface2']}; color: {t['text']}; border: 1px solid {t['line2']}; padding: 4px 6px; }}
    QMenu {{ background: {t['surface']}; border: 1px solid {t['line2']}; padding: 4px; }}
    QMenu::item {{ padding: 5px 18px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {t['hover']}; }}
    QDialog {{ background: {t['bg']}; }}
    QSplitter::handle {{ background: {t['line']}; }}
    """


# ---------- 라인 아이콘 (1.5px) ----------
ICONS = {
    "book": '<path d="M4 5.5c0-1 .8-1.7 1.8-1.6C8 4 10 4.6 12 6c2-1.4 4-2 6.2-2.1 1 0 1.8.6 1.8 1.6v11.8c0 .7-.6 1.2-1.3 1.2-2.4 0-4.5.7-6.7 2-2.2-1.3-4.3-2-6.7-2-.7 0-1.3-.5-1.3-1.2z"/><path d="M12 6v14"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>', "minus": '<path d="M5 12h14"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>',
    "repeat": '<path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.5"/><path d="M20 4v4.5h-4.5"/><path d="M20 12a8 8 0 0 1-13.7 5.6L4 15.5"/><path d="M4 20v-4.5h4.5"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    "chat": '<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5a1.5 1.5 0 0 1-1.5 1.5H10l-4.5 3.5V17H5a1.5 1.5 0 0 1-1.5-1.5V7A1.5 1.5 0 0 1 5 5.5z"/>',
    "compass": '<circle cx="12" cy="12" r="8.5"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
    "pen": '<path d="M14.5 5.5l4 4L9 19l-4.5 1 1-4.5z"/><path d="M13 7l4 4"/>',
    "refresh": '<path d="M19.5 11a7.5 7.5 0 1 0-2 5.6"/><path d="M19.5 5v6h-6"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    "download": '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19.5h14"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>', "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.5s-1 6-3.5 8.5c-2.5-2.5-3.5-5.5-3.5-8.5s1-6 3.5-8.5z"/>',
    "shuffle": '<path d="M4 7h3.5c4 0 5 10 9 10H20"/><path d="M4 17h3.5c1.5 0 2.5-1.4 3.4-3.2M13 10.2C14 8.4 15 7 16.5 7H20"/><path d="M17.5 4.5L20 7l-2.5 2.5M17.5 14.5L20 17l-2.5 2.5"/>',
    "left": '<path d="M14.5 6l-6 6 6 6"/>', "right": '<path d="M9.5 6l6 6-6 6"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5z"/>', "pause": '<path d="M8 5v14M16 5v14"/>',
    "alert": '<path d="M12 4l9 15.5H3z"/><path d="M12 10v4M12 17h.01"/>',
    "file": '<path d="M7 3.5h7l4.5 4.5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1v-15.5a1 1 0 0 1 1-1z"/><path d="M14 3.5V8h4.5"/>',
    "folder": '<path d="M3.5 7a1.5 1.5 0 0 1 1.5-1.5h4l2 2h8a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
    "layers": '<path d="M12 4l8.5 4.5L12 13 3.5 8.5z"/><path d="M3.5 12.5L12 17l8.5-4.5"/>',
    "zoomin": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4M8.5 11h5M11 8.5v5"/>',
    "zoomout": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4M8.5 11h5"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 3.5v2.5M12 18v2.5M3.5 12H6M18 12h2.5M6 6l1.8 1.8M16.2 16.2L18 18M6 18l1.8-1.8M16.2 7.8L18 6"/>',
    "home": '<path d="M4 11l8-6.5 8 6.5"/><path d="M6 9.5V19.5h12V9.5"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "moon": '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
    "trash": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
    "edit": '<path d="M4 20h4l10.5-10.5-4-4L4 16z"/><path d="M13 7l4 4"/>',
    "sparkle": '<path d="M12 4v4M12 16v4M4 12h4M16 12h4M6.5 6.5l2.5 2.5M15 15l2.5 2.5M6.5 17.5L9 15M15 9l2.5-2.5"/>',
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.5v.5"/><path d="M12 17h.01"/>',
    "expand": '<path d="M6 9l6 6 6-6"/>', "collapse": '<path d="M6 15l6-6 6 6"/>',
    "dot": '<circle cx="12" cy="12" r="3"/>',
    "print": '<path d="M7 9V4h10v5"/><rect x="4" y="9" width="16" height="7" rx="1.5"/><path d="M7 14h10v6H7z"/>',
}


def icon(name, color=None, size=18):
    c = color or T["text2"]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="1.6" '
           f'stroke-linecap="round" stroke-linejoin="round">{ICONS.get(name, "")}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    dpr = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1
    pm = QPixmap(int(size * dpr * 2), int(size * dpr * 2))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    r.render(p)
    p.end()
    pm.setDevicePixelRatio(dpr * 2)
    return QIcon(pm)


def app_icon():
    from PySide6.QtGui import QPainterPath, QPen

    pm = QPixmap(256, 256)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#5E61D8"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(8, 8, 240, 240, 56, 56)
    pen = QPen(QColor("white"), 14, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(64, 84); path.quadTo(96, 76, 128, 96); path.quadTo(160, 76, 192, 84)
    path.lineTo(192, 176); path.quadTo(160, 168, 128, 188); path.quadTo(96, 168, 64, 176); path.closeSubpath()
    p.drawPath(path)
    p.drawLine(128, 96, 128, 188)
    p.end()
    return QIcon(pm)
