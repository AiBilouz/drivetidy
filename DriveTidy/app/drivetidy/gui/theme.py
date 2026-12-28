"""Precision Storage Instrument themes for DriveTidy 2.0:
- Dark:  Obsidian Graphite & Signal Amber
- Light: Alabaster Parchment & Burnished Copper
"""
from __future__ import annotations

import os

_DIR = os.path.dirname(os.path.abspath(__file__))
_CHECK_DARK_SVG = os.path.join(_DIR, "check_amber.svg").replace("\\", "/")
_CHECK_LIGHT_SVG = os.path.join(_DIR, "check_copper.svg").replace("\\", "/")

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0B0C0E",
        "surface": "#111316",
        "surface_alt": "#16191E",
        "card": "#131519",
        "card_hover": "#1B1F26",
        "acc_bg": "#121418",
        "acc_header": "#15181D",
        "acc_header_hover": "#1B1F26",
        "acc_header_open": "#171A20",
        "sub_bg": "#0F1115",
        "sub_header": "#14171C",
        "sub_header_hover": "#1A1E25",
        "border": "#262A32",
        "border_subtle": "#1D2128",
        "text": "#F0F1F3",
        "text_sec": "#B6BCC6",
        "muted": "#7A828F",
        "accent": "#E59A2B",
        "accent_hover": "#F0AD49",
        "accent_ink": "#0B0C0E",
        "accent_soft": "#241D12",
        "accent_border": "#6B4A19",
        "input_bg": "#0D0F12",
        "table_bg": "#101216",
        "table_alt": "#14171C",
        "table_header": "#13161B",
        "track": "#21252D",
        "scroll": "#2D323C",
        "scroll_hover": "#444B58",
        "danger_bg": "#281517",
        "danger_border": "#6E2E33",
        "danger_fg": "#E68383",
        "success_bg": "#11241C",
        "success_fg": "#4DB886",
        "warn_fg": "#E59A2B",
        "badge_neutral_bg": "#1B1F26",
        "badge_neutral_fg": "#A8B0BC",
        "badge_info_bg": "#1C212A",
        "badge_info_fg": "#C8D0DC",
        "badge_success_bg": "#12241C",
        "badge_success_fg": "#53BF8D",
        "badge_warning_bg": "#261E11",
        "badge_warning_fg": "#E8A43E",
        "badge_danger_bg": "#2A1517",
        "badge_danger_fg": "#E88585",
        "toast_bg": "#1A1D24",
        "toast_fg": "#F0F1F3",
        "bar_muted": "#3A404B",
    },
    "light": {
        "bg": "#F3F0E9",
        "surface": "#FAF8F4",
        "surface_alt": "#EFECE4",
        "card": "#FAF8F4",
        "card_hover": "#EDE9DF",
        "acc_bg": "#FAF8F4",
        "acc_header": "#F5F2EB",
        "acc_header_hover": "#EDE9DF",
        "acc_header_open": "#F4F0E7",
        "sub_bg": "#F6F3EC",
        "sub_header": "#EFECE4",
        "sub_header_hover": "#E6E1D6",
        "border": "#D8D3C6",
        "border_subtle": "#E6E2D7",
        "text": "#17181B",
        "text_sec": "#444850",
        "muted": "#767A82",
        "accent": "#B86C14",
        "accent_hover": "#9D5B0F",
        "accent_ink": "#FFFFFF",
        "accent_soft": "#F3E7D4",
        "accent_border": "#CFA167",
        "input_bg": "#FFFFFF",
        "table_bg": "#FCFBF8",
        "table_alt": "#F5F2EB",
        "table_header": "#EFECE4",
        "track": "#DFDAD0",
        "scroll": "#C8C2B5",
        "scroll_hover": "#9E9789",
        "danger_bg": "#FBECEB",
        "danger_border": "#E2B2AF",
        "danger_fg": "#B43734",
        "success_bg": "#E7F4ED",
        "success_fg": "#1E7F54",
        "warn_fg": "#B86C14",
        "badge_neutral_bg": "#EAE6DC",
        "badge_neutral_fg": "#474B54",
        "badge_info_bg": "#E7E5DE",
        "badge_info_fg": "#2E323A",
        "badge_success_bg": "#E4F3EB",
        "badge_success_fg": "#1D7950",
        "badge_warning_bg": "#F6E9D4",
        "badge_warning_fg": "#9A580D",
        "badge_danger_bg": "#FBEAE9",
        "badge_danger_fg": "#AE3532",
        "toast_bg": "#181A1E",
        "toast_fg": "#F7F5F0",
        "bar_muted": "#B9B3A5",
    },
}


def get_palette(name: str = "dark") -> dict[str, str]:
    return PALETTES.get(name, PALETTES["dark"])


def build_stylesheet(name: str = "dark") -> str:
    p = get_palette(name)
    check_svg = _CHECK_DARK_SVG if name == "dark" else _CHECK_LIGHT_SVG
    return f"""
* {{
    font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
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

/* Top Instrument Header & Flat Tab Rail */
QFrame#topBar {{
    background: {p["surface"]};
    border-bottom: 1px solid {p["border"]};
}}
QFrame#stepperBar {{
    background: {p["surface"]};
    border-bottom: 1px solid {p["border"]};
}}
QLabel#brandTitle {{
    font-family: "Bahnschrift", "Segoe UI", sans-serif;
    font-size: 17px;
    font-weight: 700;
    letter-spacing: 0.4px;
    color: {p["text"]};
}}
QLabel#heroTitle {{
    font-family: "Bahnschrift", "Segoe UI", sans-serif;
    font-size: 22px;
    font-weight: 600;
    letter-spacing: 0.1px;
    color: {p["text"]};
}}
QLabel#brandVersion {{
    font-family: "Consolas", monospace;
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    color: {p["muted"]};
    border-radius: 3px;
    padding: 1px 6px;
    font-size: 10.5px;
    font-weight: 600;
}}
QLabel#h2 {{
    font-family: "Bahnschrift", "Segoe UI", sans-serif;
    font-size: 13.5px;
    font-weight: 600;
    letter-spacing: 0.2px;
    color: {p["text"]};
}}
QLabel#h3 {{
    font-size: 13px;
    font-weight: 600;
    color: {p["text"]};
}}
QLabel#microLabel {{
    font-family: "Consolas", monospace;
    font-size: 10.5px;
    font-weight: 600;
    letter-spacing: 0.8px;
    color: {p["muted"]};
}}
QLabel#monoMeta {{
    font-family: "Consolas", monospace;
    font-size: 11.5px;
    color: {p["muted"]};
}}
QLabel#muted, QLabel.muted {{
    color: {p["muted"]};
}}

/* Architectural Accordion Sections */
QFrame#accordionSection {{
    background: {p["acc_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 6px;
}}
QFrame#accordionSection[expanded="true"] {{
    border: 1px solid {p["border"]};
}}
QFrame#accordionHeader {{
    background: {p["acc_header"]};
    border: none;
    border-radius: 5px;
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
    border-radius: 5px;
}}
QFrame#subAccordionHeader {{
    background: {p["sub_header"]};
    border: none;
    border-radius: 4px;
}}
QFrame#subAccordionHeader:hover {{
    background: {p["sub_header_hover"]};
}}
QFrame#subAccordionHeader[expanded="true"] {{
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
    border-bottom: 1px solid {p["border_subtle"]};
}}

QLabel#accIndex {{
    font-family: "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
    color: {p["muted"]};
}}
QLabel#accIndex[expanded="true"] {{
    color: {p["accent"]};
}}
QLabel#accTitle {{
    font-family: "Bahnschrift", "Segoe UI", sans-serif;
    font-size: 14.5px;
    font-weight: 600;
    letter-spacing: 0.15px;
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

/* Restrained Flat Telemetry Tags */
QLabel#badge[tone="neutral"] {{
    font-family: "Consolas", monospace;
    background: {p["badge_neutral_bg"]}; color: {p["badge_neutral_fg"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 4px; padding: 3px 9px; font-size: 11px; font-weight: 600;
}}
QLabel#badge[tone="info"] {{
    font-family: "Consolas", monospace;
    background: {p["badge_info_bg"]}; color: {p["badge_info_fg"]};
    border: 1px solid {p["border"]};
    border-radius: 4px; padding: 3px 9px; font-size: 11px; font-weight: 600;
}}
QLabel#badge[tone="success"] {{
    font-family: "Consolas", monospace;
    background: {p["badge_success_bg"]}; color: {p["badge_success_fg"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 4px; padding: 3px 9px; font-size: 11px; font-weight: 600;
}}
QLabel#badge[tone="warning"] {{
    font-family: "Consolas", monospace;
    background: {p["badge_warning_bg"]}; color: {p["badge_warning_fg"]};
    border: 1px solid {p["accent_border"]};
    border-radius: 4px; padding: 3px 9px; font-size: 11px; font-weight: 600;
}}
QLabel#badge[tone="danger"] {{
    font-family: "Consolas", monospace;
    background: {p["badge_danger_bg"]}; color: {p["badge_danger_fg"]};
    border: 1px solid {p["danger_border"]};
    border-radius: 4px; padding: 3px 9px; font-size: 11px; font-weight: 600;
}}

/* Panels, Unified Metric Ledger, Drive Tiles, Presets & Banners */
QFrame#card {{
    background: {p["card"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 6px;
}}
QFrame#metricLedger {{
    background: {p["card"]};
    border: 1px solid {p["border"]};
    border-radius: 6px;
}}
QFrame#statCard {{
    background: transparent;
    border: none;
    border-radius: 0px;
}}
QFrame#statCard:hover {{
    background: {p["card_hover"]};
}}
QFrame#ledgerSep {{
    background: {p["border_subtle"]};
}}
QFrame#rowSep {{
    background: {p["border_subtle"]};
}}
QFrame#heroCard {{
    background: {p["surface"]};
    border: 1px solid {p["border"]};
    border-radius: 6px;
}}
QFrame#smartBanner {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    border-left: 3px solid {p["accent"]};
    border-radius: 5px;
}}
QFrame#jobBanner {{
    border-radius: 0px;
    border-bottom: 1px solid {p["border"]};
}}
QFrame#jobBanner[state="paused"] {{
    background: {p["surface_alt"]};
    border-bottom: 1.5px solid {p["border"]};
}}
QFrame#jobBanner[state="disconnected"] {{
    background: {p["badge_warning_bg"]};
    border-bottom: 1.5px solid {p["accent"]};
}}
QFrame#jobBanner[state="disk_full"] {{
    background: {p["danger_bg"]};
    border-bottom: 1.5px solid {p["danger_fg"]};
}}
QFrame#jobBanner[state="reconnecting"] {{
    background: {p["badge_success_bg"]};
    border-bottom: 1.5px solid {p["success_fg"]};
}}
QPushButton#issueBtn {{
    font-family: "Consolas", monospace;
    background: {p["badge_warning_bg"]};
    border: 1px solid {p["accent_border"]};
    color: {p["badge_warning_fg"]};
    border-radius: 4px;
    padding: 3px 9px;
    font-size: 11.5px;
    font-weight: 600;
}}
QPushButton#issueBtn:hover {{
    background: {p["accent"]};
    color: {p["accent_ink"]};
}}
QPushButton#pauseBtn {{
    background: {p["badge_warning_bg"]};
    border: 1px solid {p["accent_border"]};
    color: {p["badge_warning_fg"]};
    font-weight: 600;
    padding: 6px 13px;
}}
QPushButton#pauseBtn:hover {{
    border-color: {p["accent"]};
}}
QDialog#diagDialog {{
    background: {p["bg"]};
}}
QFrame#driveTile {{
    background: {p["card"]};
    border: 1px solid {p["border"]};
    border-radius: 5px;
}}
QFrame#driveTile:hover {{
    background: {p["card_hover"]};
    border-color: {p["accent"]};
}}
QFrame#driveTile[selected="true"] {{
    background: {p["accent_soft"]};
    border-color: {p["accent"]};
}}
QFrame#dropTile {{
    background: transparent;
    border: 1px dashed {p["border"]};
    border-radius: 5px;
}}
QFrame#dropTile:hover {{
    background: {p["card_hover"]};
    border-color: {p["accent"]};
}}
QFrame#presetCard {{
    background: {p["card"]};
    border: 1px solid {p["border"]};
    border-radius: 5px;
}}
QFrame#presetCard:hover {{
    background: {p["card_hover"]};
    border-color: {p["muted"]};
}}
QFrame#presetCard[selected="true"] {{
    background: {p["accent_soft"]};
    border: 1px solid {p["accent"]};
}}
QFrame#recCard {{
    background: transparent;
    border: none;
    border-radius: 0px;
}}
QFrame#comparePane {{
    background: {p["sub_bg"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 5px;
}}
QLabel#cardValue {{
    font-family: "Bahnschrift", "Consolas", sans-serif;
    font-size: 22px;
    font-weight: 600;
    color: {p["text"]};
}}
QLabel#cardLabel {{
    color: {p["muted"]};
    font-size: 11.5px;
}}

/* Buttons */
QPushButton {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    border-radius: 5px;
    padding: 5px 12px;
    color: {p["text"]};
}}
QPushButton:hover {{
    background: {p["card_hover"]};
    border-color: {p["muted"]};
}}
QPushButton:disabled {{
    color: {p["muted"]};
    background: {p["sub_bg"]};
    border-color: {p["border_subtle"]};
}}
QPushButton#primary {{
    background: {p["accent"]};
    border: 1px solid {p["accent"]};
    color: {p["accent_ink"]};
    font-weight: 700;
    padding: 6px 15px;
}}
QPushButton#primary:hover {{
    background: {p["accent_hover"]};
    border-color: {p["accent_hover"]};
}}
QPushButton#primary:disabled {{
    background: {p["surface_alt"]};
    border-color: {p["border_subtle"]};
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
    padding: 4px 9px;
}}
QPushButton#ghost:hover {{
    background: {p["card_hover"]};
    color: {p["text"]};
}}
QPushButton#cmdTrigger {{
    font-family: "Consolas", monospace;
    background: {p["input_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 5px;
    padding: 5px 11px;
    color: {p["muted"]};
    font-size: 11.5px;
}}
QPushButton#cmdTrigger:hover {{
    border-color: {p["muted"]};
    color: {p["text"]};
}}
QPushButton#headerQuickBtn {{
    background: transparent;
    border: 1px solid {p["border"]};
    border-radius: 4px;
    padding: 3px 9px;
    font-size: 11.5px;
    font-weight: 500;
    color: {p["text_sec"]};
}}
QPushButton#headerQuickBtn:hover {{
    border-color: {p["accent"]};
    color: {p["text"]};
    background: {p["accent_soft"]};
}}

/* Flat Tab-Rail Navigation & Filter Chips */
QPushButton[stepper="true"] {{
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    padding: 8px 12px 7px 12px;
    font-size: 12.5px;
    font-weight: 500;
    color: {p["muted"]};
}}
QPushButton[stepper="true"]:hover {{
    color: {p["text"]};
}}
QPushButton[stepper="true"][active="true"] {{
    border-bottom: 2px solid {p["accent"]};
    color: {p["text"]};
    font-weight: 600;
}}

QPushButton[chip="true"] {{
    background: {p["surface_alt"]};
    border: 1px solid {p["border"]};
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 12px;
    color: {p["text_sec"]};
}}
QPushButton[chip="true"]:hover {{
    border-color: {p["muted"]};
    color: {p["text"]};
}}
QPushButton[chip="true"]:checked {{
    background: {p["accent_soft"]};
    border-color: {p["accent"]};
    color: {p["accent"]};
    font-weight: 600;
}}

/* Inputs */
QComboBox, QLineEdit, QSpinBox, QTextEdit, QPlainTextEdit {{
    background: {p["input_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 5px;
    padding: 5px 10px;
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

/* Refined Checkboxes & Radio Buttons */
QCheckBox, QRadioButton {{
    spacing: 7px;
    color: {p["text_sec"]};
}}
QCheckBox::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 3px;
    border: 1.5px solid {p["border"]};
    background: {p["input_bg"]};
}}
QCheckBox::indicator:hover {{
    border-color: {p["muted"]};
}}
QCheckBox::indicator:checked {{
    background: {p["accent_soft"]};
    border-color: {p["accent_border"]};
    image: url("{check_svg}");
}}
QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 7px;
    border: 1.5px solid {p["border"]};
    background: {p["input_bg"]};
}}
QRadioButton::indicator:hover {{
    border-color: {p["muted"]};
}}
QRadioButton::indicator:checked {{
    width: 8px;
    height: 8px;
    border-radius: 7px;
    background: {p["accent_ink"]};
    border: 4px solid {p["accent"]};
}}

/* Tables & Trees */
QTreeWidget, QTableView, QTableWidget, QListWidget {{
    background: {p["table_bg"]};
    alternate-background-color: {p["table_alt"]};
    border: 1px solid {p["border_subtle"]};
    border-radius: 5px;
    gridline-color: {p["border_subtle"]};
    outline: 0;
}}
QHeaderView::section {{
    background: {p["table_header"]};
    color: {p["muted"]};
    font-family: "Consolas", monospace;
    font-weight: 600;
    font-size: 11px;
    border: none;
    border-bottom: 1px solid {p["border"]};
    padding: 6px 8px;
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
    border-radius: 2px;
    height: 5px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: {p["accent"]};
    border-radius: 2px;
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {p["track"]};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {p["accent"]};
    border: 2px solid {p["surface"]};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider::sub-page:horizontal {{
    background: {p["accent"]};
    border-radius: 2px;
}}

QSplitter::handle {{
    background: {p["border_subtle"]};
    width: 3px;
    height: 3px;
}}

/* Floating Toast & Command Palette */
QFrame#toastBanner {{
    background: {p["toast_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 5px;
}}
QLabel#toastText {{
    color: {p["toast_fg"]};
    font-weight: 600;
    font-size: 12px;
}}
QDialog#commandPalette {{
    background: {p["surface"]};
    border: 1px solid {p["border"]};
    border-radius: 7px;
}}
QLineEdit#paletteInput {{
    background: {p["input_bg"]};
    border: 1px solid {p["border"]};
    border-radius: 5px;
    padding: 9px 12px;
    font-size: 13.5px;
}}
QLineEdit#paletteInput:focus {{
    border-color: {p["accent"]};
}}
QListWidget#paletteList {{
    background: transparent;
    border: none;
}}
QListWidget#paletteList::item {{
    padding: 8px 10px;
    border-radius: 4px;
    margin: 1px 0;
}}
QListWidget#paletteList::item:selected {{
    background: {p["accent_soft"]};
    color: {p["text"]};
}}

/* Scrollbars */
QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p["scroll"]};
    border-radius: 3px;
    min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p["scroll_hover"]};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p["scroll"]};
    border-radius: 3px;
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
