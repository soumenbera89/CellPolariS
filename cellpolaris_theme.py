"""
cellpolaris_theme.py
====================
**Single source of truth** for every color, font size, and widget style used
anywhere in CellPolariS.

Why this module exists
----------------------
The pre-upgrade codebase had each of the eight workflow panels (Home, I/O,
Files, Segment, Morph, Polarity, Visualize, Cluster) duplicate its own
slightly-different copies of `_Card`, `_PriBtn`, `_WarnBtn`, etc.  The
hex codes drifted between panels:

    cellpolaris_gui.py     background:  #1B2A3D
    segmentation_panel.py  background:  #162030   card: #131E2A
    morphology_panel.py    background:  #162030   card: #131E2A
    polarity_panel.py      background:  #162030   card: #131E2A
    file_organization_panel.py  card:   #15212F   border: #2A3F58
    density_panel.py       card:        #1A293D
    clustering_panel.py    mixed:       #1F3146 / #14222F / ...

Result: each tab looked subtly different.  Inputs had slightly different
heights, group-box titles had slightly different teal shades, etc.

This module fixes that by:

1. Defining every color/size/font as a named **constant** (the ``PALETTE``,
   ``SIZE``, ``RADIUS`` and ``FONT`` dictionaries below).
2. Building **one master Qt Style Sheet** (``MASTER_STYLESHEET``) that is
   applied at the ``QApplication`` level.  Because Qt's stylesheet
   inheritance works top-down, an application-level sheet sets the
   baseline for every widget in every panel — even widgets that have their
   own inline ``setStyleSheet`` calls inherit the parts they don't
   explicitly override (e.g. ``QToolTip``, ``QScrollBar``, ``QMessageBox``).
3. Providing **shared widget classes** (``Card``, ``PrimaryButton``,
   ``WarningButton``, ``GhostButton``, ``FieldLabel``, ``PathRow``,
   ``SectionHeader``) that any new code should use instead of writing
   inline styles.

Existing panels keep working unchanged — the master stylesheet covers the
baseline and the auto-runtime in :mod:`cellpolaris_runtime` standardises
the run-lock and progress display.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


# ════════════════════════════════════════════════════════════════════
#  PALETTE — every named color used by the application
# ════════════════════════════════════════════════════════════════════
# All hex codes referenced anywhere in the GUI should be picked from
# this dictionary.  When the brand colors change, edit them once here.

PALETTE = {
    # ─── Backgrounds (lightest → darkest) ───────────────────────────
    "bg_window":      "#1B2A3D",   # Main window canvas
    "bg_panel":       "#16263A",   # Per-panel surface
    "bg_card":        "#131E2A",   # Card / group surface (inside panels)
    "bg_input":       "#22324A",   # Line-edit, combo, spin-box surface
    "bg_console":     "#0F1A26",   # Console / log readout
    "bg_overlay":     "#0A1520",   # Tooltip / popover

    # ─── Borders (v0.2: softer to reduce "grid-heavy" feel) ────────
    # Original v0.1 borders were strongly visible at every nesting
    # level which made each panel feel boxy.  Per Section 3 of the
    # feedback we move card outlines very close to the card fill so
    # they read as gentle separators, not hard grid lines.
    "border_card":    "#1B2C3E",   # Card outline (very subtle)
    "border_subtle":  "#1A2A3A",   # Dividers / faint separators
    "border_input":   "#33465E",   # Input field outline (was #3A4D68)
    "border_strong":  "#2C4060",   # Console / read-only outline
    "border_focus":   "#00C9A7",   # Focus ring on inputs

    # ─── Foregrounds (text) ─────────────────────────────────────────
    "fg_primary":     "#E8EFF5",   # Body text
    "fg_secondary":   "#A8C0D2",   # Labels and helper text (slightly brighter)
    # v0.1.4: brightened from #7090A8 (was 4.32:1 on bg_window, 3.85:1
    # on bg_input — both below WCAG AA 4.5:1 for normal text).  New
    # value gives 5.65:1 on bg_window and 5.04:1 on bg_input.
    "fg_tertiary":    "#86A4BB",   # Subtitles, placeholders
    # v0.1.4: brightened from #506882 (was 2.5:1 on bg_window — well
    # below WCAG AA).  New value gives 5.15:1 on bg_window and 4.59:1
    # on bg_input — clears WCAG AA on every background in the palette.
    "fg_muted":       "#869CB6",   # Disabled / very faint
    "fg_console":     "#9EE0BC",   # Console body
    "fg_field_label": "#CCDAE8",   # Form field label (slightly brighter)

    # ─── Brand accents ──────────────────────────────────────────────
    "accent_teal":    "#00C9A7",   # Primary brand accent (FIXED-cell mode)
    "accent_blue":    "#2299FF",   # Secondary brand accent (LIVE-cell mode)
    "accent_teal_hi": "#00E5BE",   # Hover variant of teal
    "accent_blue_hi": "#4FB0FF",   # Hover variant of blue

    # ─── Status colors ──────────────────────────────────────────────
    "status_ok":      "#00C9A7",   # Success
    "status_info":    "#7ECFA0",   # Informational
    "status_warn":    "#F0A500",   # Warning
    "status_error":   "#FF6B6B",   # Error
    "status_done":    "#00C9A7",   # Done / completed

    # ─── Workflow-stage state colors (v0.2) ─────────────────────────
    # The feedback (Section 1) prescribed a 5-state color system for
    # the stage tracker.  These are exposed as named tokens so every
    # widget that paints stage state uses the *same* color.
    "stage_not_started":   "#5E7489",   # Gray   – not started
    "stage_current":       "#00C9A7",   # Teal   – current stage
    "stage_completed":     "#7BC9A0",   # Green  – completed
    "stage_needs_attn":    "#F0A500",   # Yellow – needs attention
    "stage_failed":        "#FF6B6B",   # Red    – failed

    # ─── Special ────────────────────────────────────────────────────
    "shadow":         "#000000",   # Drop-shadow color
    "transparent":    "transparent",
}


# ════════════════════════════════════════════════════════════════════
#  SIZE — every pixel size in the application
# ════════════════════════════════════════════════════════════════════
# Defined here so all panels stay aligned (button heights match input
# heights, card paddings match section paddings, etc.).

SIZE = {
    # ─── Widget heights (v0.2: a notch taller for breathing room) ──
    "h_input":          36,   # QLineEdit, QComboBox, QSpinBox  (was 34)
    "h_button_pri":     42,   # Primary action button           (was 40)
    "h_button_sec":     38,   # Secondary / browse button       (was 36)
    "h_button_small":   32,   # Small / inline ghost button     (was 30)
    "h_chip":           28,   # Mode chip / status chip         (was 26)
    "h_progressbar":    14,   # Progress bar
    "h_action_strip":   46,   # Page subtitle strip             (was 44)

    # ─── Widget widths ──────────────────────────────────────────────
    "w_field_label":   220,   # Right-aligned form-field label
    "w_button_pri":    180,   # Primary action button (preferred)
    "w_progressbar":   320,   # Progress bar
    "w_sidebar":       192,   # Left navigation rail

    # ─── Paddings & margins (v0.2: more generous) ──────────────────
    "pad_input_v":       8,   # Vertical padding inside an input   (was 7)
    "pad_input_h":      12,   # Horizontal padding inside an input
    "pad_card_v":       20,   # Vertical inset of card content     (was 16)
    "pad_card_h":       22,   # Horizontal inset of card content   (was 18)
    "pad_panel_v":      22,   # Vertical inset of panel root       (was 18)
    "pad_panel_h":      28,   # Horizontal inset of panel root     (was 24)

    # ─── Spacings (v0.2: gentler vertical rhythm) ──────────────────
    "gap_form":         12,   # Vertical gap between form rows     (was 10)
    "gap_section":      18,   # Vertical gap between cards         (was 14)
    "gap_inline":        8,   # Horizontal gap between siblings
    "gap_button_row":   10,   # Gap inside a button strip
}


# ════════════════════════════════════════════════════════════════════
#  RADIUS — every border-radius value
# ════════════════════════════════════════════════════════════════════

RADIUS = {
    "input":      7,
    "button":     8,
    "card":      12,
    "chip":      10,
    "progress":   5,
    "tooltip":    5,
}


# ════════════════════════════════════════════════════════════════════
#  FONT — sizes & weights
# ════════════════════════════════════════════════════════════════════

FONT = {
    "family":           '"Segoe UI", "SF Pro Display", "Helvetica Neue", sans-serif',
    "family_mono":      '"Cascadia Code", "Fira Code", "Consolas", monospace',

    # ─── Font sizes, v0.2 (px) ─────────────────────────────────────
    # The v0.1 stack was too small on a large monitor.  Per the
    # professional-polish review (Section 2 "Improve typography and
    # readability"), the body & label sizes are bumped one notch and
    # the page title becomes prominent enough to anchor each screen.
    #
    #   body     14 → 15   (minimum-recommended size)
    #   label    13 → 14
    #   page     20 → 24   (clearer hierarchy)
    #   section  12 → 13   (still smaller than body, but readable)
    #   button   13 → 14   (primary CTAs now feel weighty)
    #   helper   11 → 12   (no longer at the edge of legibility)
    #
    # Qt accepts "Npx" in stylesheets — these are integers because we
    # interpolate them into f-strings as `{N}px`.
    "px_body":           15,   # Normal body text
    "px_label":          14,   # Form field labels (generic)
    "px_field_label":    14,   # Form field labels (explicit name)
    "px_button_pri":     14,   # Primary button text
    "px_button_sec":     13,   # Secondary button text
    "px_title_section":  13,   # Card / group-box title (uppercase eyebrow)
    "px_title_card":     16,   # Card / section header (cased, not eyebrow)
    "px_title_page":     24,   # Page title (top bar)
    "px_subtitle":       14,   # Page subtitle
    "px_chip":           12,   # Mode chip
    "px_progress":       12,   # Progress percent / ETA label
    "px_console":        13,   # Console body
    "px_tooltip":        13,   # Tooltip body
    "px_small":          12,   # Captions
    "px_hero":           36,   # Hero/dashboard wordmark (used by Home v2)
}


# ════════════════════════════════════════════════════════════════════
#  MASTER STYLESHEET — applied at QApplication level
# ════════════════════════════════════════════════════════════════════
# This stylesheet defines the baseline appearance of every Qt widget in
# the application.  Per-panel inline stylesheets can still override
# specific aspects, but every widget that doesn't have an inline
# override inherits these values, so the entire app stays consistent.

def build_master_stylesheet() -> str:
    """Build the application-wide Qt Style Sheet from PALETTE/SIZE/FONT."""
    P, S, R, F = PALETTE, SIZE, RADIUS, FONT
    return f"""
/* ════════════════════════════════════════════════════════════════════
   CellPolariS — Unified Master Stylesheet (v3)
   This sheet is applied at the QApplication level.  All values come from
   cellpolaris_theme.PALETTE / SIZE / RADIUS / FONT — edit them there.
   ══════════════════════════════════════════════════════════════════ */

/* ───── Base ───────────────────────────────────────────────────── */
QMainWindow, QWidget {{
    background-color: {P['bg_window']};
    color:            {P['fg_primary']};
    font-family:      {F['family']};
    font-size:        {F['px_body']}px;
}}

QDialog, QMessageBox {{
    background-color: {P['bg_window']};
    color:            {P['fg_primary']};
}}

QToolTip {{
    background:    {P['bg_overlay']};
    color:         {P['accent_teal']};
    border:        1px solid {P['accent_teal']};
    border-radius: {R['tooltip']}px;
    padding:       5px 9px;
    font-size:     {F['px_tooltip']}px;
}}

/* ───── Scrollbars ─────────────────────────────────────────────── */
QScrollBar:vertical {{
    background: {P['bg_window']};
    width: 10px;
    border-radius: 5px;
}}
QScrollBar::handle:vertical {{
    background: #3C5470;
    border-radius: 5px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {P['accent_teal']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}

QScrollBar:horizontal {{
    background: {P['bg_window']};
    height: 10px;
    border-radius: 5px;
}}
QScrollBar::handle:horizontal {{
    background: #3C5470;
    border-radius: 5px;
}}
QScrollBar::handle:horizontal:hover {{ background: {P['accent_teal']}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ───── Inputs (QLineEdit) ─────────────────────────────────────── */
QLineEdit {{
    background-color: {P['bg_input']};
    border:           1.5px solid {P['border_input']};
    border-radius:    {R['input']}px;
    padding:          {S['pad_input_v']}px {S['pad_input_h']}px;
    color:            {P['fg_primary']};
    font-size:        {F['px_body']}px;
    min-height:       {S['h_input'] - 2 * S['pad_input_v'] - 3}px;
}}
QLineEdit:focus       {{ border-color: {P['border_focus']}; background-color: #283A55; }}
QLineEdit:hover       {{ border-color: #4C6488; }}
QLineEdit::placeholder{{ color: #6B85A4; }}
QLineEdit:disabled    {{
    background-color: #1A2535;
    color:            {P['fg_muted']};
    border-color:     #2A3A50;
}}

/* ───── Text edits (multi-line) ────────────────────────────────── */
QTextEdit {{
    background-color: {P['bg_console']};
    border:           1.5px solid {P['border_strong']};
    border-radius:    {R['input']+1}px;
    padding:          8px;
    color:            {P['fg_console']};
    font-family:      {F['family_mono']};
    font-size:        {F['px_console']}px;
}}
QTextEdit:disabled {{
    color: {P['fg_muted']};
}}

/* ───── Combo boxes ────────────────────────────────────────────── */
QComboBox {{
    background-color: {P['bg_input']};
    border:           1.5px solid {P['border_input']};
    border-radius:    {R['input']}px;
    padding:          {S['pad_input_v']}px {S['pad_input_h']}px;
    color:            {P['fg_primary']};
    font-size:        {F['px_body']}px;
    min-height:       {S['h_input'] - 2 * S['pad_input_v'] - 3}px;
    min-width:        140px;
}}
QComboBox:hover    {{ border-color: {P['border_focus']}; }}
QComboBox:disabled {{
    background-color: #1A2535;
    color:            {P['fg_muted']};
    border-color:     #2A3A50;
}}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{
    image: none;
    border-left:  5px solid transparent;
    border-right: 5px solid transparent;
    border-top:   6px solid {P['accent_teal']};
    width: 0; height: 0;
    margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background-color:         {P['bg_input']};
    border:                   1.5px solid {P['accent_teal']};
    border-radius:            {R['input']}px;
    color:                    {P['fg_primary']};
    selection-background-color: {P['accent_teal']};
    selection-color:          {P['bg_window']};
    padding: 4px;
    outline: 0;
}}

/* ───── Check boxes & radio buttons ────────────────────────────── */
QCheckBox, QRadioButton {{
    spacing: 8px;
    color:   {P['fg_field_label']};
    font-size: {F['px_body']}px;
    background: transparent;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 18px; height: 18px;
    border: 2px solid {P['border_input']};
    background: {P['bg_input']};
}}
QCheckBox::indicator           {{ border-radius: 4px; }}
QRadioButton::indicator        {{ border-radius: 9px; }}
QCheckBox::indicator:hover,
QRadioButton::indicator:hover  {{ border-color: {P['accent_teal']}; }}
QCheckBox::indicator:checked,
QRadioButton::indicator:checked{{
    background-color: {P['accent_teal']};
    border-color:     {P['accent_teal']};
}}
QCheckBox:disabled, QRadioButton:disabled {{
    color: {P['fg_muted']};
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background: #1A2535;
    border-color: #2A3A50;
}}

/* ───── Spin boxes ─────────────────────────────────────────────── */
QSpinBox, QDoubleSpinBox {{
    background-color: {P['bg_input']};
    border:           1.5px solid {P['border_input']};
    border-radius:    {R['input']}px;
    padding:          {S['pad_input_v']}px {S['pad_input_h']}px;
    color:            {P['fg_primary']};
    font-size:        {F['px_body']}px;
    min-height:       {S['h_input'] - 2 * S['pad_input_v'] - 3}px;
}}
QSpinBox:focus, QDoubleSpinBox:focus    {{ border-color: {P['border_focus']}; }}
QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: #1A2535;
    color:            {P['fg_muted']};
    border-color:     #2A3A50;
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    background: {P['border_input']};
    border: none;
    border-radius: 3px;
    width: 18px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background: {P['accent_teal']};
}}

/* ───── Progress bar ───────────────────────────────────────────── */
QProgressBar {{
    background-color: #1A2A3A;
    border: none;
    border-radius: {R['progress']}px;
    height: {S['h_progressbar']}px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {P['accent_teal']}, stop:1 {P['accent_blue']});
    border-radius: {R['progress']}px;
}}

/* ───── Group boxes ────────────────────────────────────────────── */
QGroupBox {{
    border:        1.5px solid {P['border_card']};
    border-radius: {R['card']-2}px;
    margin-top:    14px;
    padding:       14px;
    font-size:     {F['px_title_section']}px;
    font-weight:   600;
    color:         {P['status_info']};
    background:    transparent;
}}
QGroupBox::title {{
    subcontrol-origin:   margin;
    subcontrol-position: top left;
    padding: 0 8px;
    left: 14px;
    top:  -1px;
    color: {P['accent_teal']};
    font-size: {F['px_title_section']}px;
    font-weight: 700;
    letter-spacing: 1.5px;
    text-transform: uppercase;
}}

/* ───── Tabs ───────────────────────────────────────────────────── */
QTabWidget::pane {{
    border: 1px solid {P['border_card']};
    border-radius: {R['card']-4}px;
    background: transparent;
    top: -1px;
}}
QTabBar::tab {{
    background:    {P['bg_card']};
    color:         {P['fg_tertiary']};
    border:        1px solid {P['border_card']};
    border-bottom: none;
    border-top-left-radius:  {R['input']}px;
    border-top-right-radius: {R['input']}px;
    padding: 9px 22px;
    margin-right: 4px;
    font-size: {F['px_body']}px;
}}
QTabBar::tab:selected {{
    background: {P['bg_panel']};
    color:      {P['accent_teal']};
    border-color: {P['accent_teal']};
}}
QTabBar::tab:hover:!selected {{ color: {P['fg_primary']}; }}
QTabBar::tab:disabled {{ color: {P['fg_muted']}; }}

/* ───── Tables ─────────────────────────────────────────────────── */
QTableWidget, QTableView {{
    background-color: {P['bg_card']};
    color:            {P['fg_primary']};
    gridline-color:   {P['border_card']};
    border:           1px solid {P['border_card']};
    border-radius:    {R['input']}px;
    selection-background-color: {P['accent_teal']};
    selection-color:  {P['bg_window']};
    font-size:        {F['px_body']}px;
}}
QHeaderView::section {{
    background:   {P['bg_panel']};
    color:        {P['accent_teal']};
    padding:      6px 10px;
    border:       none;
    border-right: 1px solid {P['border_card']};
    border-bottom:1px solid {P['border_card']};
    font-size:    {F['px_label']}px;
    font-weight:  700;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}

/* ───── Push buttons (baseline — most panels still set their own) ─ */
QPushButton {{
    background-color: {P['bg_card']};
    color:            {P['status_info']};
    border:           1px solid {P['border_card']};
    border-radius:    {R['button']}px;
    padding:          6px 16px;
    font-size:        {F['px_button_sec']}px;
    font-weight:      600;
}}
QPushButton:hover    {{ color: {P['accent_teal']}; border-color: {P['accent_teal']}; }}
QPushButton:disabled {{
    background-color: #15202E;
    color:            {P['fg_muted']};
    border-color:     #1A2535;
}}

/* ───── Sliders ────────────────────────────────────────────────── */
QSlider::groove:horizontal {{
    background: {P['bg_input']};
    height: 5px;
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {P['accent_teal']};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QSlider:disabled QSlider::handle:horizontal {{
    background: {P['fg_muted']};
}}

/* ───── Menus ──────────────────────────────────────────────────── */
QMenu {{
    background-color: {P['bg_input']};
    color:            {P['fg_primary']};
    border:           1px solid {P['accent_teal']};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 24px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {P['accent_teal']};
    color:            {P['bg_window']};
}}
"""


# Module-level convenience constant.
MASTER_STYLESHEET: str = build_master_stylesheet()


# ════════════════════════════════════════════════════════════════════
#  SHARED WIDGET CLASSES
# ════════════════════════════════════════════════════════════════════
# Any *new* panel code (or panels you choose to refactor) should use
# these in place of inline-styled QFrame / QPushButton / QLabel.

class Card(QFrame):
    """Bordered surface used to group related controls."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            f"QFrame{{background:{PALETTE['bg_card']};"
            f"border:1px solid {PALETTE['border_card']};"
            f"border-radius:{RADIUS['card']}px;}}"
        )
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(
            SIZE['pad_card_h'], SIZE['pad_card_v'],
            SIZE['pad_card_h'], SIZE['pad_card_v'],
        )
        self._lay.setSpacing(SIZE['gap_form'])

    def inner(self) -> QVBoxLayout:
        """Return the card's internal vertical layout."""
        return self._lay


class PrimaryButton(QPushButton):
    """Gradient-filled primary call-to-action."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SIZE['h_button_pri'])
        P, R, F = PALETTE, RADIUS, FONT
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 {P['accent_teal']}, stop:1 {P['accent_blue']});
                color: {P['bg_window']};
                border: none;
                border-radius: {R['button']}px;
                padding: 9px 26px;
                font-weight: 700;
                font-size: {F['px_button_pri']}px;
            }}
            QPushButton:hover{{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 {P['accent_teal_hi']}, stop:1 {P['accent_blue_hi']});
            }}
            QPushButton:disabled{{
                background: #1E3040;
                color: #3A5060;
            }}
            """
        )


class WarningButton(QPushButton):
    """Red-outlined button — used for Abort, Stop, Cancel."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SIZE['h_button_sec'])
        P, R, F = PALETTE, RADIUS, FONT
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: transparent;
                color:      {P['status_error']};
                border:     1.5px solid {P['status_error']};
                border-radius: {R['button']}px;
                padding: 7px 20px;
                font-weight: 600;
                font-size: {F['px_button_sec']}px;
            }}
            QPushButton:hover    {{ background: rgba(255,107,107,0.1); }}
            QPushButton:disabled {{
                color:        #4A2D2D;
                border-color: #4A2D2D;
            }}
            """
        )


class GhostButton(QPushButton):
    """Subtle outline button — Browse, Open Folder, Reset, etc."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SIZE['h_button_sec'])
        P, R, F = PALETTE, RADIUS, FONT
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: {P['bg_panel']};
                color:      {P['status_info']};
                border:     1px solid {P['border_card']};
                border-radius: {R['button']}px;
                padding: 6px 16px;
                font-weight: 600;
                font-size: {F['px_button_sec']}px;
            }}
            QPushButton:hover {{
                background:   #1F3146;
                color:        {P['accent_teal']};
                border-color: {P['accent_teal']};
            }}
            QPushButton:disabled {{
                background:   #15202E;
                color:        {P['fg_muted']};
                border-color: #1A2535;
            }}
            """
        )


class FieldLabel(QLabel):
    """Right-aligned label used as the leading element of a form row."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setFixedWidth(SIZE['w_field_label'])
        self.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.setStyleSheet(
            f"color:{PALETTE['fg_field_label']};"
            f"font-size:{FONT['px_field_label']}px;"
            f"background:transparent;"
        )


class SectionHeader(QLabel):
    """Small uppercase section header (used inside Cards)."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text.upper(), parent)
        self.setStyleSheet(
            f"color:{PALETTE['accent_teal']};"
            f"font-size:{FONT['px_title_section']}px;"
            f"font-weight:700;"
            f"letter-spacing:1.5px;"
            f"background:transparent;"
        )


class PathRow(QWidget):
    """A complete folder/file selection row: [Label] [Entry] [Browse]."""

    def __init__(
        self,
        label: str,
        placeholder: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SIZE['gap_inline'])

        self.label = FieldLabel(label)
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(
            placeholder or f"Select {label.lower()} …"
        )
        self.button = GhostButton("Browse")
        self.button.setMinimumWidth(90)

        row.addWidget(self.label)
        row.addWidget(self.entry, 1)
        row.addWidget(self.button)
