"""Refined Midnight Obsidian & Crisp Porcelain Light themes for DriveTidy 2.0."""
from __future__ import annotations

import os

_CHECK_SVG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check.svg").replace("\\", "/")

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#080B11",
        "surface": "#0E131E",
        "surface_alt": "#131927",
        "card": "#111725",
        "card_hover": "#182136",
        "acc_bg": "#101624",
        "acc_header": "#141C2E",
        "acc_header_hover": "#1A243B",
        "acc_header_open": "#162138",
        "sub_bg": "#0C111C",
        "sub_header": "#12192A",
        "sub_header_hover": "#182137",
        "border": "#222D45",
        "border_subtle": "#1A2336",
        "text": "#F8FAFC",
        "text_sec": "#CBD5E1",
        "muted": "#8899B4",
        "accent": "#3B82F6",
        "accent_hover": "#60A5FA",
        "accent_glow": "#2563EB",
        "accent_soft": "#142342",
        "input_bg": "#0B101A",
        "table_bg": "#0D121D",
        "table_alt": "#111725",
        "table_header": "#121929",
        "track": "#1C2538",
        "scroll": "#28354F",
        "scroll_hover": "#3D4F73",
        "danger_bg": "#3A161D",
        "danger_border": "#882534",
        "danger_fg": "#FCA5A5",
        "success_bg": "#0D2B1E",
        "success_fg": "#4ADE80",
        "warn_fg": "#FBBF24",
        "badge_neutral_bg": "#1B253A",
        "badge_neutral_fg": "#CBD5E1",
        "badge_info_bg": "#13294B",
        "badge_info_fg": "#7DD3FC",
        "badge_success_bg": "#0E2E20",
        "badge_success_fg": "#4ADE80",
        "badge_warning_bg": "#35230B",
        "badge_warning_fg": "#FBBF24",
        "badge_danger_bg": "#3B151E",
        "badge_danger_fg": "#FCA5A5",
        "toast_bg": "#18233A",
    },
    "light": {
        "bg": "#F1F5FA",
        "surface": "#FFFFFF",
        "surface_alt": "#F8FAFC",
        "card": "#FFFFFF",
        "card_hover": "#F0F5FD",
        "acc_bg": "#FFFFFF",
        "acc_header": "#FAFBFD",
        "acc_header_hover": "#EFF4FC",
        "acc_header_open": "#EEF5FF",
        "sub_bg": "#F8FAFC",
        "sub_header": "#F1F5F9",
        "sub_header_hover": "#E6EEF8",
        "border": "#D7E1EE",
        "border_subtle": "#E6EDF6",
        "text": "#0F172A",
        "text_sec": "#334155",
        "muted": "#64748B",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "accent_glow": "#3B82F6",
        "accent_soft": "#DBEAFE",
        "input_bg": "#FFFFFF",
        "table_bg": "#FFFFFF",
        "table_alt": "#F8FAFC",
        "table_header": "#F1F5F9",
        "track": "#E2E8F0",
        "scroll": "#CBD5E1",
        "scroll_hover": "#94A3B8",
        "danger_bg": "#FEF2F2",
        "danger_border": "#FECACA",
        "danger_fg": "#DC2626",
        "success_bg": "#DCFCE7",
        "success_fg": "#16A34A",
        "warn_fg": "#D97706",
        "badge_neutral_bg": "#E2E8F0",
        "badge_neutral_fg": "#334155",
        "badge_info_bg": "#DBEAFE",
        "badge_info_fg": "#1D4ED8",
        "badge_success_bg": "#DCFCE7",
        "badge_success_fg": "#15803D",
        "badge_warning_bg": "#FEF3C7",
        "badge_warning_fg": "#B45309",
        "badge_danger_bg": "#FEE2E2",
        "badge_danger_fg": "#B91C1C",
        "toast_bg": "#0F172A",
    },
}


def get_palette(name: str = "dark") -> dict[str, str]:
    return PALETTES.get(name, PALETTES["dark"])


def build_stylesheet(name: str = "dark") -> str:
    p = get_palette(name)
    toast_fg = "#F8FAFC"
    return f"""
* {{
    font-family: "Segoe UI", "Inter", "SF Pro Text", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}}
QMainWindow, QWidget#central {{
    background: {p["bg"]};
}}
QWidget {{
    color: {p["text"]};
}}
QScrollArea, QWidget#scrollContent {{
    background: transparent;
    border: none;
}}

/* Top Command Header & Stepper Rail */
QFrame#topBar {{
    background: {p["surface"]};
    border-bottom: 1px solid {p["border"]};
}}
QFrame#stepperBar {{
    background: {p["surface_alt"]};
    border-bottom: 1px solid {p["border_subtle"]};
}}
QLabel#brandTitle {{
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.3px;
    color: {p["text"]};
}}
QLabel#heroTitle {{
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.4px;
    color: {p["text"]};
}}
QLabel#brandVersion {{
    background: {p["accent_soft"]};
    color: {p["accent_hover"]};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
}}
QLabel#h2 {{
    font-size: 14.5px;
    font-weight: 600;
    color: {p["text"]};
}}
QLabel#h3 {{
    font-size: 13px;
    font-weight: 600;
    color: {p["text"]};
}}
QLabel#muted, QLabel.muted {{
    color: {p["muted"]};
}}

/* Accordion Sections */
QFrame#accordionSection {{
    background: {p["acc_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 14px;
}}
QFrame#accordionSection[expanded="true"] {{
    border: 1px solid {p["accent"]};
}}
QFrame#accordionHeader {{
    background: {p["acc_header"]};
    border: none;
    border-radius: 13px;
}}
QFrame#accordionHeader:hover {{
    background: {p["acc_header_hover"]};
}}
QFrame#accordionHeader[expanded="true"] {{
    background: {p["acc_header_open"]};
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
    border-bottom: 1px solid {p["border_subtle"]};
}}

/* Nested Sub-Accordions */
QFrame#subAccordionSection {{
    background: {p["sub_bg"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 11px;
}}
QFrame#subAccordionHeader {{
    background: {p["sub_header"]};
    border: none;
    border-radius: 10px;
}}
QFrame#subAccordionHeader:hover {{
    background: {p["sub_header_hover"]};
}}
QFrame#subAccordionHeader[expanded="true"] {{
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
    border-bottom: 1px solid {p["border_subtle"]};
}}

QLabel#accTitle {{
    font-size: 14.5px;
    font-weight: 600;
    color: {p["text"]};
}}
QLabel#subAccTitle {{
    font-size: 13px;
    font-weight: 600;
    color: {p["text"]};
}}
QLabel#accSubtitle {{
    font-size: 12px;
    color: {p["muted"]};
}}

/* Status Badges */
QLabel#badge[tone="neutral"] {{
    background: {p["badge_neutral_bg"]}; color: {p["badge_neutral_fg"]};
    border-radius: 11px; padding: 4px 11px; font-size: 11.5px; font-weight: 600;
}}
QLabel#badge[tone="info"] {{
    background: {p["badge_info_bg"]}; color: {p["badge_info_fg"]};
    border-radius: 11px; padding: 4px 11px; font-size: 11.5px; font-weight: 600;
}}
QLabel#badge[tone="success"] {{
    background: {p["badge_success_bg"]}; color: {p["badge_success_fg"]};
    border-radius: 11px; padding: 4px 11px; font-size: 11.5px; font-weight: 600;
}}
QLabel#badge[tone="warning"] {{
    background: {p["badge_warning_bg"]}; color: {p["badge_warning_fg"]};
    border-radius: 11px; padding: 4px 11px; font-size: 11.5px; font-weight: 600;
}}
QLabel#badge[tone="danger"] {{
    background: {p["badge_danger_bg"]}; color: {p["badge_danger_fg"]};
    border-radius: 11px; padding: 4px 11px; font-size: 11.5px; font-weight: 600;
}}

/* Cards, Drive Tiles, Preset Cards & Smart Banners */
QFrame#card {{
    background: {p["card"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 12px;
}}
QFrame#heroCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p["acc_header"]}, stop:1 {p["card"]});
    border: 1px solid {p["border"]};
    border-radius: 16px;
}}
QFrame#smartBanner {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p["accent_soft"]}, stop:1 {p["surface_alt"]});
    border: 1px solid {p["accent"]};
    border-radius: 12px;
}}
QFrame#jobBanner {{
    border-radius: 0px;
    border-bottom: 1.5px solid {p["border"]};
}}
QFrame#jobBanner[state="paused"] {{
    background: {p["accent_soft"]};
    border-bottom-color: {p["accent"]};
}}
QFrame#jobBanner[state="disconnected"] {{
    background: {p["badge_warning_bg"]};
    border-bottom-color: {p["warn_fg"]};
}}
QFrame#jobBanner[state="disk_full"] {{
    background: {p["danger_bg"]};
    border-bottom-color: {p["danger_fg"]};
}}
QFrame#jobBanner[state="reconnecting"] {{
    background: {p["badge_success_bg"]};
    border-bottom-color: {p["success_fg"]};
}}
QPushButton#issueBtn {{
    background: {p["badge_warning_bg"]};
    border: 1px solid {p["warn_fg"]};
    color: {p["badge_warning_fg"]};
    border-radius: 10px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#issueBtn:hover {{
    background: {p["warn_fg"]};
    color: #0B0E14;
}}
QPushButton#pauseBtn {{
    background: {p["badge_warning_bg"]};
    border: 1px solid {p["warn_fg"]};
    color: {p["badge_warning_fg"]};
    font-weight: 600;
    padding: 6px 13px;
}}
QPushButton#pauseBtn:hover {{
    border-color: {p["text"]};
}}
QDialog#diagDialog {{
    background: {p["bg"]};
}}
QFrame#statCard {{
    background: {p["card"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 11px;
}}
QFrame#statCard:hover {{
    background: {p["card_hover"]};
    border-color: {p["accent"]};
}}
QFrame#driveTile {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    border-radius: 12px;
}}
QFrame#driveTile:hover {{
    background: {p["card_hover"]};
    border: 1.5px solid {p["accent"]};
}}
QFrame#driveTile[selected="true"] {{
    background: {p["accent_soft"]};
    border: 1.5px solid {p["accent"]};
}}
QFrame#dropTile {{
    background: transparent;
    border: 1.5px dashed {p["border"]};
    border-radius: 12px;
}}
QFrame#dropTile:hover {{
    background: {p["card_hover"]};
    border: 1.5px dashed {p["accent"]};
}}
QFrame#presetCard {{
    background: {p["card"]};
    border: 1px solid {p["border"]};
    border-radius: 11px;
}}
QFrame#presetCard:hover {{
    background: {p["card_hover"]};
    border-color: {p["accent"]};
}}
QFrame#presetCard[selected="true"] {{
    background: {p["accent_soft"]};
    border: 1.5px solid {p["accent"]};
}}
QFrame#recCard {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 10px;
}}
QFrame#recCard:hover {{
    border-color: {p["border"]};
    background: {p["card_hover"]};
}}
QLabel#cardValue {{
    font-size: 21px;
    font-weight: 700;
}}
QLabel#cardLabel {{
    color: {p["muted"]};
    font-size: 11.5px;
}}

/* Buttons */
QPushButton {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    border-radius: 8px;
    padding: 6px 13px;
    color: {p["text"]};
}}
QPushButton:hover {{
    background: {p["card_hover"]};
    border-color: {p["accent"]};
}}
QPushButton:disabled {{
    color: {p["muted"]};
    background: {p["sub_bg"]};
    border-color: {p["border_subtle"]};
}}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p["accent"]}, stop:1 {p["accent_glow"]});
    border: 1px solid {p["accent"]};
    color: #FFFFFF;
    font-weight: 600;
    padding: 7px 16px;
}}
QPushButton#primary:hover {{
    background: {p["accent_hover"]};
    border-color: {p["accent_hover"]};
}}
QPushButton#primary:disabled {{
    background: {p["accent_soft"]};
    border-color: {p["accent_soft"]};
    color: {p["muted"]};
}}
QPushButton#danger {{
    background: {p["danger_bg"]};
    border: 1px solid {p["danger_border"]};
    color: {p["danger_fg"]};
    font-weight: 600;
}}
QPushButton#danger:hover {{
    border-color: {p["danger_fg"]};
}}
QPushButton#ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {p["muted"]};
    padding: 5px 10px;
}}
QPushButton#ghost:hover {{
    background: {p["card_hover"]};
    color: {p["text"]};
}}
QPushButton#cmdTrigger {{
    background: {p["input_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 9px;
    padding: 5px 12px;
    color: {p["muted"]};
    font-size: 12px;
}}
QPushButton#cmdTrigger:hover {{
    border-color: {p["accent"]};
    color: {p["text"]};
}}
QPushButton#headerQuickBtn {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
    color: {p["text_sec"]};
}}
QPushButton#headerQuickBtn:hover {{
    border-color: {p["accent"]};
    color: {p["text"]};
    background: {p["accent_soft"]};
}}

/* Stepper Pills, Filter Chips & Segmented Controls */
QPushButton[stepper="true"] {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 15px;
    padding: 5px 13px;
    font-size: 12.5px;
    font-weight: 500;
    color: {p["muted"]};
}}
QPushButton[stepper="true"]:hover {{
    background: {p["card_hover"]};
    color: {p["text"]};
}}
QPushButton[stepper="true"][active="true"] {{
    background: {p["accent_soft"]};
    border: 1px solid {p["accent"]};
    color: {p["accent_hover"]};
    font-weight: 600;
}}

QPushButton[chip="true"] {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    border-radius: 14px;
    padding: 4px 11px;
    font-size: 12px;
    color: {p["text_sec"]};
}}
QPushButton[chip="true"]:hover {{
    border-color: {p["accent"]};
}}
QPushButton[chip="true"]:checked {{
    background: {p["accent"]};
    border-color: {p["accent"]};
    color: #FFFFFF;
    font-weight: 600;
}}

/* Inputs */
QComboBox, QLineEdit, QSpinBox, QTextEdit, QPlainTextEdit {{
    background: {p["input_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 8px;
    padding: 6px 10px;
    color: {p["text"]};
}}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{
    border-color: {p["accent"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background: {p["card"]};
    border: 1px solid {p["border"]};
    selection-background-color: {p["accent_soft"]};
    selection-color: {p["text"]};
    padding: 4px;
}}

/* Custom Polished Checkboxes & Radio Buttons */
QCheckBox, QRadioButton {{
    spacing: 8px;
    color: {p["text_sec"]};
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1.5px solid {p["border"]};
    background: {p["input_bg"]};
}}
QCheckBox::indicator:hover {{
    border-color: {p["accent"]};
}}
QCheckBox::indicator:checked {{
    background: {p["accent"]};
    border-color: {p["accent"]};
    image: url("{_CHECK_SVG}");
}}
QRadioButton::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 8px;
    border: 1.5px solid {p["border"]};
    background: {p["input_bg"]};
}}
QRadioButton::indicator:hover {{
    border-color: {p["accent"]};
}}
QRadioButton::indicator:checked {{
    width: 9px;
    height: 9px;
    border-radius: 8px;
    background: #FFFFFF;
    border: 4.5px solid {p["accent"]};
}}

/* Tables & Trees */
QTreeWidget, QTableView, QTableWidget, QListWidget {{
    background: {p["table_bg"]};
    alternate-background-color: {p["table_alt"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 10px;
    gridline-color: {p["border_subtle"]};
    outline: 0;
}}
QHeaderView::section {{
    background: {p["table_header"]};
    color: {p["muted"]};
    font-weight: 600;
    font-size: 12px;
    border: none;
    border-bottom: 1px solid {p["border"]};
    padding: 7px 8px;
}}
QTreeWidget::item, QTableView::item, QTableWidget::item {{
    padding: 4px 6px;
}}
QTreeView::item:selected, QTableView::item:selected, QTableWidget::item:selected {{
    background: {p["accent_soft"]};
    color: {p["text"]};
}}

/* Progress Bar & Slider */
QProgressBar {{
    background: {p["track"]};
    border: none;
    border-radius: 4px;
    height: 7px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p["accent"]}, stop:1 #38BDF8);
    border-radius: 4px;
}}
QSlider::groove:horizontal {{
    height: 6px;
    background: {p["track"]};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: {p["accent"]};
    border: 2px solid {p["surface"]};
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
}}
QSlider::sub-page:horizontal {{
    background: {p["accent"]};
    border-radius: 3px;
}}

QSplitter::handle {{
    background: {p["border_subtle"]};
    width: 4px;
    height: 4px;
}}

/* Floating Toast & Command Palette */
QFrame#toastBanner {{
    background: {p["toast_bg"]};
    border: 1px solid {p["accent"]};
    border-radius: 12px;
}}
QLabel#toastText {{
    color: {toast_fg};
    font-weight: 600;
    font-size: 12.5px;
}}
QDialog#commandPalette {{
    background: {p["card"]};
    border: 1.5px solid {p["accent"]};
    border-radius: 14px;
}}
QLineEdit#paletteInput {{
    background: {p["input_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 14px;
}}
QListWidget#paletteList {{
    background: transparent;
    border: none;
}}
QListWidget#paletteList::item {{
    padding: 9px 12px;
    border-radius: 8px;
    margin: 2px 0;
}}
QListWidget#paletteList::item:selected {{
    background: {p["accent_soft"]};
    color: {p["text"]};
}}

/* Scrollbars */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p["scroll"]};
    border-radius: 4px;
    min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p["scroll_hover"]};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p["scroll"]};
    border-radius: 4px;
    min-width: 36px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p["scroll_hover"]};
}}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    height: 0;
    width: 0;
    background: transparent;
}}
"""
