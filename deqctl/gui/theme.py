"""Orange-on-black theme, modelled on the DEQ2496's amber LCD."""

ORANGE = "#FF8A1E"
ORANGE_HI = "#FFB25E"
ORANGE_DIM = "#8C4A0E"
ORANGE_DEEP = "#3A1E06"
BG = "#0A0806"
PANEL = "#14100C"
PANEL_2 = "#1D1711"
TEXT = "#FFC48A"
TEXT_DIM = "#A9784A"
DANGER = "#FF4A2E"
OK = "#FFD27A"

LCD_BG = "#FF9A26"
LCD_BG_EDGE = "#E07A10"
LCD_PIXEL = "#2A1200"

QSS = f"""
* {{
    font-family: "Segoe UI", "Inter", "DejaVu Sans", sans-serif;
    font-size: 10pt;
    color: {TEXT};
}}
QMainWindow, QWidget#root, QDialog {{ background: {BG}; }}
QWidget {{ background: transparent; }}
QFrame#panel, QGroupBox {{
    background: {PANEL};
    border: 1px solid {ORANGE_DEEP};
    border-radius: 8px;
}}
QGroupBox {{ margin-top: 14px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{
    subcontrol-origin: margin; left: 12px; padding: 0 4px;
    color: {ORANGE}; font-weight: 600; letter-spacing: 1px;
}}
QLabel#h1 {{ font-size: 18pt; font-weight: 700; color: {ORANGE}; letter-spacing: 2px; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; color: {ORANGE}; letter-spacing: 1px; }}
QLabel#dim {{ color: {TEXT_DIM}; }}
QLabel#value {{ color: {ORANGE_HI}; font-family: "Consolas", "DejaVu Sans Mono", monospace; }}
QLabel#warn {{ color: {DANGER}; font-weight: 600; }}
QLabel#status_ok {{ color: {OK}; font-weight: 600; }}
QLabel#status_bad {{ color: {DANGER}; font-weight: 600; }}

QListWidget#nav {{
    background: {PANEL}; border: none; border-right: 1px solid {ORANGE_DEEP};
    padding-top: 8px; outline: 0;
}}
QListWidget#nav::item {{
    padding: 9px 16px; margin: 1px 6px; border-radius: 6px; color: {TEXT_DIM};
    font-weight: 600; letter-spacing: 1px;
}}
QListWidget#nav::item:hover {{ background: {PANEL_2}; color: {TEXT}; }}
QListWidget#nav::item:selected {{ background: {ORANGE}; color: {BG}; }}

QListWidget {{
    background: {BG}; border: 1px solid {ORANGE_DEEP}; border-radius: 6px; padding: 4px; outline: 0;
}}
QListWidget::item {{ padding: 6px; border-radius: 4px; }}
QListWidget::item:selected {{ background: {ORANGE}; color: {BG}; }}
QListWidget::item:hover {{ background: {PANEL_2}; }}
QWidget#header {{ background: {PANEL}; border-bottom: 1px solid {ORANGE_DEEP}; }}
QPushButton {{
    background: {PANEL_2}; border: 1px solid {ORANGE_DIM}; border-radius: 6px;
    padding: 6px 14px; color: {ORANGE_HI}; font-weight: 600;
}}
QPushButton:hover {{ border-color: {ORANGE}; background: {ORANGE_DEEP}; }}
QPushButton:pressed {{ background: {ORANGE}; color: {BG}; }}
QPushButton:checked {{ background: {ORANGE}; color: {BG}; border-color: {ORANGE}; }}
QPushButton:disabled {{ color: #5a4330; border-color: #3a2a1c; }}
QPushButton#primary {{ background: {ORANGE}; color: {BG}; border-color: {ORANGE}; }}
QPushButton#primary:hover {{ background: {ORANGE_HI}; }}
QPushButton#danger {{ border-color: {DANGER}; color: {DANGER}; }}
QPushButton#danger:hover {{ background: #3a0d06; }}
QPushButton#nav_small {{ padding: 4px 8px; font-size: 9pt; }}

QComboBox, QSpinBox, QLineEdit, QPlainTextEdit, QTextEdit {{
    background: {BG}; border: 1px solid {ORANGE_DIM}; border-radius: 5px; padding: 4px 6px;
    selection-background-color: {ORANGE}; selection-color: {BG};
}}
QComboBox:hover, QSpinBox:hover, QLineEdit:focus {{ border-color: {ORANGE}; }}
QComboBox QAbstractItemView {{
    background: {PANEL}; border: 1px solid {ORANGE}; selection-background-color: {ORANGE};
    selection-color: {BG};
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox::down-arrow {{
    width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent;
    border-top: 6px solid {ORANGE};
}}
QPlainTextEdit#mono {{ font-family: "Consolas", "DejaVu Sans Mono", monospace; font-size: 9pt; }}

QSlider::groove:horizontal {{ height: 4px; background: {ORANGE_DEEP}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ORANGE_DIM}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {ORANGE}; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px;
}}
QSlider::groove:vertical {{ width: 4px; background: {ORANGE_DEEP}; border-radius: 2px; }}
QSlider::add-page:vertical {{ background: {ORANGE_DIM}; border-radius: 2px; }}
QSlider::handle:vertical {{
    background: {ORANGE}; height: 10px; width: 18px; margin: 0 -7px; border-radius: 3px;
}}
QSlider::handle:hover {{ background: {ORANGE_HI}; }}

QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px; height: 14px; border: 1px solid {ORANGE}; background: {BG};
}}
QCheckBox::indicator {{ border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 7px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {ORANGE}; }}

QTabWidget::pane {{ border: 1px solid {ORANGE_DEEP}; border-radius: 6px; top: -1px; background: {PANEL}; }}
QTabBar::tab {{
    background: {PANEL_2}; color: {TEXT_DIM}; padding: 6px 18px; border: 1px solid {ORANGE_DEEP};
    border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px;
    font-weight: 600;
}}
QTabBar::tab:selected {{ background: {ORANGE}; color: {BG}; }}

QTableWidget {{
    background: {BG}; gridline-color: {ORANGE_DEEP}; border: 1px solid {ORANGE_DEEP};
    selection-background-color: {ORANGE}; selection-color: {BG};
}}
QHeaderView::section {{
    background: {PANEL_2}; color: {ORANGE}; border: none; border-right: 1px solid {ORANGE_DEEP};
    padding: 4px; font-weight: 600;
}}
QProgressBar {{
    background: {BG}; border: 1px solid {ORANGE_DIM}; border-radius: 5px; text-align: center; height: 18px;
}}
QProgressBar::chunk {{ background: {ORANGE}; border-radius: 4px; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {ORANGE_DIM}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: {BG}; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {ORANGE_DIM}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QStatusBar {{ background: {PANEL}; color: {TEXT_DIM}; border-top: 1px solid {ORANGE_DEEP}; }}
QToolTip {{ background: {PANEL_2}; color: {TEXT}; border: 1px solid {ORANGE}; }}
QMessageBox {{ background: {BG}; }}
"""
