from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen, QPixmap

POSITIVE_ROW_COLOR = "#edf8f1"

STYLE = """
QWidget { font-family: 'Microsoft YaHei UI', 'Segoe UI'; font-size: 13px; color: #223247; }
QMainWindow, QDialog { background: #f3f6fa; }
QLabel { background: transparent; }
QLabel#eyebrow { color: #16877b; font-size: 11px; font-weight: 700; letter-spacing: 2px; }
QLabel#title { font-size: 21px; font-weight: 700; color: #182b40; }
QLabel#muted { color: #6d7d90; }
QLabel#sectionTitle { font-size: 17px; font-weight: 700; }
QFrame#card { background: white; border: 1px solid #e1e8f0; border-radius: 12px; }
QFrame#summaryStrip { background: #e9f3f0; border-radius: 7px; }
QFrame#summaryStrip QLabel { font-size: 12px; }
QFrame#summaryStrip QLabel#statValue { font-size: 17px; font-weight: 700; color: #137f75; }
QLabel#selectionText { font-weight: 700; color: #264658; }
QPushButton, QToolButton { background: white; border: 1px solid #d7e1ea; border-radius: 7px;
    padding: 8px 13px; color: #354960; }
QPushButton:hover, QToolButton:hover { background: #eaf2f6; border-color: #adbfcd; }
QPushButton:pressed, QToolButton:pressed { background: #dce9ef; }
QPushButton:disabled, QToolButton:disabled { color: #a9b4bf; background: #f2f5f8; }
QPushButton#primary { background: #137f75; color: white; border: 1px solid #137f75; font-weight: 700; }
QPushButton#primary:hover { background: #0e6d65; }
QPushButton#receive { background: #e3f4ef; color: #0e7465; border-color: #b9e2d7; font-weight: 700; }
QPushButton#send { background: #fff2e1; color: #9b5b11; border-color: #f1d9b4; font-weight: 700; }
QLineEdit, QSpinBox, QComboBox, QDateTimeEdit { background: white; border: 1px solid #d7e1ea;
    border-radius: 7px; padding: 7px 9px; min-height: 20px; selection-background-color: #c5e7e1; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus { border-color: #16877b; }
QSpinBox, QDoubleSpinBox, QDateTimeEdit { padding-right: 32px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateTimeEdit::up-button {
    subcontrol-origin: border; subcontrol-position: top right; width: 25px; height: 17px;
    background: #eaf0f5; border-left: 1px solid #c5d2df; border-top-right-radius: 6px; }
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateTimeEdit::down-button {
    subcontrol-origin: border; subcontrol-position: bottom right; width: 25px; height: 17px;
    background: #eaf0f5; border-left: 1px solid #c5d2df; border-bottom-right-radius: 6px; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover,
QDateTimeEdit::up-button:hover, QDateTimeEdit::down-button:hover { background: #cfe7e0; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateTimeEdit::up-arrow {
    image: url("@ASSET_ROOT@/chevron-up.svg"); width: 10px; height: 7px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateTimeEdit::down-arrow {
    image: url("@ASSET_ROOT@/chevron-down.svg"); width: 10px; height: 7px; }
QComboBox::drop-down, QDateTimeEdit::drop-down { width: 25px; border: none; }
QComboBox::down-arrow, QDateTimeEdit::down-arrow {
    image: url("@ASSET_ROOT@/chevron-down.svg"); width: 10px; height: 7px; }
QPlainTextEdit { background: white; border: 1px solid #d7e1ea; border-radius: 8px;
    padding: 10px; selection-background-color: #c5e7e1; }
QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab { background: transparent; color: #7a8999; padding: 8px 16px; border-bottom: 3px solid transparent; }
QTabBar::tab:selected { color: #137f75; border-bottom: 3px solid #137f75; font-weight: 700; }
QTabBar::tab:hover { color: #137f75; }
QTableWidget { background: white; alternate-background-color: #f9fbfd; border: 1px solid #e1e8f0;
    border-radius: 8px; gridline-color: #f0f3f7; selection-background-color: #dcefeb;
    selection-color: #173e3a; outline: none; }
QTableWidget::item { padding: 3px 9px; }
QDialog QTableWidget::item, QTableWidget#recentEntriesTable::item { border-bottom: 1px solid #eef2f6; }
QTableWidget::item:selected { background: #dcefeb; color: #173e3a; }
QTableWidget#friendTable::item:selected { background: #cfe8e1; }
QHeaderView::section { background: #eef3f7; color: #5a6f84; padding: 8px 9px;
    border: none; border-bottom: 1px solid #dde5ee; font-weight: 700; }
QStatusBar { background: #eaf0f5; color: #64778c; }
QStatusBar::item { border: none; }
QMenu { background: white; border: 1px solid #d7e1ea; padding: 6px; }
QMenu::item { padding: 8px 24px; border-radius: 4px; }
QMenu::item:selected { background: #e0f0eb; color: #136d63; }
QCheckBox { spacing: 7px; }
QScrollBar:vertical { background: #f0f4f8; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #bdcad5; border-radius: 5px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #22384b; color: white; border: none; padding: 6px; }
"""


def apply_theme(app):
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in {
        QPalette.ColorRole.Window: "#f3f6fa",
        QPalette.ColorRole.WindowText: "#223247",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#f9fbfd",
        QPalette.ColorRole.Text: "#223247",
        QPalette.ColorRole.Button: "#ffffff",
        QPalette.ColorRole.ButtonText: "#354960",
        QPalette.ColorRole.Highlight: "#137f75",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.PlaceholderText: "#8393a3",
        QPalette.ColorRole.ToolTipBase: "#22384b",
        QPalette.ColorRole.ToolTipText: "#ffffff",
    }.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#a9b4bf"))
    app.setPalette(palette)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    assets = (Path(__file__).resolve().parent / "assets").as_posix()
    app.setStyleSheet(STYLE.replace("@ASSET_ROOT@", assets))


def app_icon() -> QIcon:
    pixmap = QPixmap(128, 128)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#137f75"))
    painter.drawRoundedRect(4, 4, 120, 120, 28, 28)
    painter.setPen(QPen(QColor("#ffffff"), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for y, end in [(39, 88), (64, 76), (89, 64)]:
        painter.drawLine(40, y, end, y)
    painter.setPen(QPen(QColor("#f4c37a"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(87, 86, 103, 86)
    painter.drawLine(95, 78, 95, 94)
    painter.end()
    return QIcon(pixmap)
