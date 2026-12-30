"""Colours and the look of every control."""
from pathlib import Path

from PySide6.QtGui import QColor

LIGHT = dict(bg="#ffffff", strip="#e3e8eb", panel="#f4f7f8", canvas="#edf0f2", line="#d3dade", ink="#1b2430", soft="#4f5c67",
             icon="#33404b", field="#ecf0f2", accent="#0b5f66", on="#d5ebec", onink="#0b4f55", accentink="#ffffff", hover="#e9eef0",
             sel="#8fc3f3", card="#ffffff", bad="#b42318", seg="#ffffff", violet="#e9e1f8")
SEPIA = dict(LIGHT, bg="#fbf7ee", strip="#e9e1d0", panel="#f6f0e3", canvas="#ece4d4", line="#d9cfba", field="#f0e8d8", hover="#eee6d5",
             card="#fffaf0", seg="#fffaf0", on="#d9e6dc")
NIGHT = dict(bg="#1a2127", strip="#12181d", panel="#1e262c", canvas="#12181d", line="#37424a", ink="#e6ebee", soft="#b4bfc6",
             icon="#d3dbe0", field="#2a343b", accent="#8fd3d8", on="#27474b", onink="#bfe9ec", accentink="#0b2f33", hover="#2a343b",
             sel="#2f6ea5", card="#2a343b", bad="#ff9b8a", seg="#3d5a61", violet="#3b3256")
THEMES = {"light": LIGHT, "sepia": SEPIA, "night": NIGHT}
PAGE = {"light": QColor("#ffffff"), "sepia": QColor("#f8efda"), "night": QColor("#1e262c")}


def sheet(t):
    t = dict(t, check=(Path(__file__).resolve().parent / "assets" / "check.svg").as_posix())
    t["chev"] = (Path(__file__).resolve().parent / "assets" / ("chev-night.svg" if t["bg"] == NIGHT["bg"] else "chev-light.svg")).as_posix()
    return """
* {{ font-family: Inter, "Segoe UI", "SF Pro Text", "Helvetica Neue", sans-serif; font-size: 13px; color: {ink}; }}
QMainWindow, QDialog, #root, #toolbar, #options {{ background: {bg}; }}
#strip {{ background: {strip}; }}
#side {{ background: {strip}; border-radius: 14px; }}
#panel {{ background: {panel}; border-radius: 14px; }}
#seg {{ background: {field}; border-radius: 11px; }}
#pane {{ background: {canvas}; border: 1px solid {line}; border-radius: 12px; }}
#pane[active="true"] {{ border: 2px solid {accent}; }}
#panehead {{ background: transparent; }}
QLabel {{ background: transparent; }}
QLabel#title, #panel QLabel#title, #side QLabel#title {{ font-size: 15px; font-weight: 600; }}
QLabel#soft {{ color: {soft}; font-size: 12px; }}
QLabel#head {{ font-weight: 600; }}
QToolButton {{ border: 0; border-radius: 9px; background: transparent; padding: 0; }}
QToolButton:hover {{ background: {hover}; }}
QToolButton:checked {{ background: {on}; }}
QToolButton#tool:checked {{ background: {accent}; }}
QToolButton#readb:checked {{ background: {violet}; }}
QToolButton#segb:checked {{ background: {seg}; }}
QToolButton::menu-indicator {{ image: none; }}
QToolButton:focus, QPushButton:focus {{ outline: none; border: 2px solid {accent}; }}
QPushButton {{ background: {field}; border: 1px solid {line}; border-radius: 9px; padding: 8px 14px; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:checked {{ background: {on}; border: 2px solid {accent}; color: {onink}; font-weight: 600; padding: 7px 13px; }}
QPushButton:disabled {{ color: {soft}; }}
QPushButton#primary {{ background: {accent}; color: {accentink}; border: 0; font-weight: 600; }}
QPushButton#primary:disabled {{ background: {line}; color: {soft}; }}
QPushButton#float {{ background: {card}; border: 1px solid {line}; border-radius: 20px; padding: 0 15px 0 11px; font-weight: 600; min-height: 38px; }}
QPushButton#back {{ background: {accent}; color: {accentink}; border: 0; border-radius: 20px; padding: 0 16px 0 12px; font-weight: 600; min-height: 40px; }}
QStackedWidget {{ background: transparent; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {field}; border: 1px solid {line}; border-radius: 9px;
  padding: 7px 10px; selection-background-color: {accent}; selection-color: {accentink}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 1px solid {accent}; }}
#panel QLineEdit, #side QLineEdit {{ background: {card}; }}
QTreeWidget QLineEdit {{ padding: 0 4px; border-radius: 5px; border: 1px solid {accent}; background: {card}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: 0; }}
QComboBox {{ padding-right: 4px; }}
QComboBox::drop-down {{ border: 0; width: 26px; }}
QComboBox::down-arrow {{ image: url({chev}); width: 14px; height: 14px; }}
#popup QComboBox, #options QComboBox {{ padding: 4px 2px 4px 9px; }}
#popup QComboBox::drop-down, #options QComboBox::drop-down {{ width: 20px; }}
#popup QComboBox QLineEdit, #options QComboBox QLineEdit {{ padding: 0; border: 0; background: transparent; }}
#popup QToolButton::menu-indicator, #options QToolButton::menu-indicator {{ image: none; }}
QComboBox QAbstractItemView {{ background: {card}; border: 1px solid {line}; selection-background-color: {on}; selection-color: {ink}; }}
QMenu {{ background: {card}; border: 1px solid {line}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 7px; }}
QMenu::item:selected {{ background: {on}; }}
QMenu::item:disabled {{ color: {soft}; }}
QMenu::separator {{ height: 1px; background: {line}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 4px; }}
QToolTip {{ background: {ink}; color: {bg}; border: 0; padding: 5px 8px; }}
QListView, QListWidget, QTreeView, QTreeWidget, QScrollArea, QTableWidget, QTextBrowser {{ background: transparent; border: 0; outline: 0; }}
QListView::item, QListWidget::item, QTreeView::item, QTreeWidget::item {{ border-radius: 8px; padding: 6px 6px; }}
QListView::item:hover, QListWidget::item:hover, QTreeView::item:hover, QTreeWidget::item:hover {{ background: {hover}; }}
QListView::item:selected, QListWidget::item:selected, QTreeView::item:selected, QTreeWidget::item:selected {{ background: {on}; color: {ink}; }}
QTreeView::branch, QTreeView::branch:selected, QTreeView::branch:hover {{ background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QTableWidget {{ background: {card}; gridline-color: {line}; }}
QTableWidget::item:selected {{ background: {on}; color: {ink}; }}
QHeaderView::section {{ background: {field}; border: 0; border-right: 1px solid {line}; border-bottom: 1px solid {line}; padding: 5px 8px; }}
QTableCornerButton::section {{ background: {field}; border: 0; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle {{ background: {line}; border-radius: 4px; min-height: 36px; min-width: 36px; }}
QScrollBar::handle:hover {{ background: {soft}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; border: 0; width: 0; height: 0; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {line}; }}
QProgressBar {{ background: {field}; border: 0; border-radius: 4px; height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}
QMenuBar {{ background: {bg}; }}
QMenuBar::item {{ padding: 5px 10px; border-radius: 6px; background: transparent; }}
QMenuBar::item:selected {{ background: {hover}; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1.5px solid {soft}; border-radius: 5px; background: {card}; }}
QCheckBox::indicator:checked {{ background: #0b5f66; border-color: #0b5f66; image: url({check}); }}
QListView::indicator {{ width: 16px; height: 16px; border: 1.5px solid {soft}; border-radius: 5px; background: {card}; }}
QListView::indicator:checked {{ background: #0b5f66; border-color: #0b5f66; image: url({check}); }}
QCheckBox:focus {{ color: {accent}; }}
QMenu::indicator:checked {{ background: #0b5f66; border-radius: 4px; image: url({check}); }}
QSlider::groove:horizontal {{ height: 4px; background: {line}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {accent}; width: 16px; margin: -6px 0; border-radius: 8px; }}
#popup {{ background: {card}; border: 1px solid {line}; border-radius: 14px; }}
#selbar {{ background: #1b2430; border-radius: 11px; }}
#selbar QToolButton {{ color: #ffffff; padding: 8px 11px; border-radius: 8px; }}
#selbar QToolButton:hover {{ background: #37434f; }}
#toast {{ background: #1b2430; color: #ffffff; border-radius: 10px; padding: 11px 16px; }}
#banner {{ background: {on}; border-radius: 10px; }}
""".format(**t)
