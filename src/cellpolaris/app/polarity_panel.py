"""
CellPolariS — Polarity Calculation Panel  (v4.1, professional reorganization)
══════════════════════════════════════════════════════════════════════════════

Reorganised UI mirroring the Segmentation / Morphology Correction panels:
  • Mode is a read-only chip in the header (Image Mode set on the I/O tab).
  • No duplicate breadcrumb (the host renders the global one already).
  • Step-numbered cards: Folders → Channels → Parameters → (Live extras) → Output.
  • Core Parameters and Normalization Mode sit side-by-side.
  • Channel selection (default = all detected channels under
    `<input>/<Channel>/*.tif*`) — output is written to `<output>/<Channel>/…`,
    one folder per channel, ready for the Visualization panel.

Output rule (Fixed Cell mode)
  Without normalization → Angle_vs_Avg_Intensity.csv
                          + Polarity_Summary_1st_Normalization.csv
  With  / Both          → above
                          + Polarity_Summary_normalized.csv

ALGORITHM (shared core)
  STEP 0  Cell mask — filled disk to the farthest nonzero pixel from centre.
  STEP 1  Per-angle wedge profile (angle_bin = 6° default)
  STEP 2  Multipole decomposition  V_m = |Σ avg[a]·exp(i·m·a)|·Δθ
  STEP 3  Per-cell normalisation  (intensity_range | z_score | percentile)
  STEP 4  (Live) Hemisphere scoring + auto background subtraction.

AUTHORS : Soumen Bera / CellPolariS Team
VERSION : 4.1
"""

from __future__ import annotations

import csv
import gc
import glob
import os
import re
import sys
import warnings
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QComboBox, QCheckBox, QSpinBox,
    QDoubleSpinBox, QTextEdit, QFileDialog, QFrame, QGroupBox,
    QScrollArea, QProgressBar, QMessageBox, QRadioButton,
    QButtonGroup, QGridLayout, QStackedWidget, QSizePolicy,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QFont, QColor

# === CellPolariS v0.2 Step 5 — shared panel-status card =====================
from .panel_status_card import PanelStatusCard, PanelState, derive_state_from_context

# v0.1.4: robust folder opener — handles mapped Z: drives etc.
try:
    from .path_open_helper import open_in_file_manager as _open_in_fm
except Exception:                                                    # pragma: no cover
    _open_in_fm = None

warnings.filterwarnings("ignore")


# ══════════════════════════════════════════════════════════════
#  Dependency flags  (still used by validate())
# ══════════════════════════════════════════════════════════════
def _has(pkg: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(pkg) is not None


HAS_NUMPY    = _has("numpy")
HAS_TIFFFILE = _has("tifffile")
HAS_PANDAS   = _has("pandas")
HAS_SKIMAGE  = _has("skimage")
_ALL_OK = all([HAS_NUMPY, HAS_PANDAS])

# ── timepoint pattern ──────────────────────────────────────────
# Accept flexible-width timepoint tokens (e.g. t0, t01, t00036, t000123).
# CellPolariS pipeline filenames look like:  frame_p0000_t00036_z001_C0001_<name>_circular.tif
# Some upstream tools pad to 5 digits, others to 6 — match either.
_TP_PAT = re.compile(r'(?:^|_)(T\d{1,7})(?=_|\.|$)', re.IGNORECASE)
TWO_PI  = 2.0 * np.pi


# ══════════════════════════════════════════════════════════════
#  Output-CSV column aliases  (v0.1.4)
# ──────────────────────────────────────────────────────────────
#  R_1st_norm is the m=1 multipole magnitude — i.e. the dipole
#  polarity score reported in the manuscript.  The original column
#  name uses physics-jargon ("R_1st_norm" = first-normalisation
#  radial amplitude), which is non-obvious to biologist end users
#  and conflicted with the user-guide naming ("R1", "Polarity
#  Score").  Rather than rename and risk breaking external analysis
#  scripts that key on the original column, we add user-facing
#  ALIAS columns: every per-cell polarity summary CSV now contains
#  Polarity_Score (and R1, T1_angle, ...) as duplicate columns of
#  their source.  The source columns are kept verbatim.
#
#  Format: (source_column, alias_column).  An alias is added only
#  when (a) the source exists in the table and (b) the alias is
#  not already a column.  This makes the rule robust to the two
#  slightly different schemas used by the fixed-cell and time-lapse
#  code paths (the latter writes Polarity_Summary_normalized.csv
#  with columns already named R1_percent / T1_angle / Area).
# ══════════════════════════════════════════════════════════════
_POLARITY_ALIASES = [
    # Primary user-facing polarity-score columns
    ("R_1st_norm",          "Polarity_Score"),
    ("R_1st_norm",          "R1"),
    ("R_1st_norm_percent",  "Polarity_Score_percent"),
    ("R_1st_norm_percent",  "R1_percent"),
    # 2nd-normalisation schema (Polarity_Summary_normalized.csv) —
    # already uses R1_percent, just needs the Polarity_Score alias.
    ("R1_percent",          "Polarity_Score_percent"),
    # Quadrupole (m=2) — make the user-guide names available too
    ("R2_1st_norm",         "R2"),
    ("R2_1st_norm_percent", "R2_percent"),
    # Orientation angle of the dipole
    ("T_angle",             "T1_angle"),
]


def _add_polarity_aliases(rows_or_df):
    """Add user-facing alias columns (Polarity_Score, R1, ...) to a
    per-cell polarity summary table.  Accepts either a pandas
    DataFrame or a list-of-dicts (the two row containers used in
    polarity_panel).  The original source columns are preserved
    verbatim; aliases are added only when their source exists and
    the alias is not already a column.  Returns the input so the
    call can be chained.
    """
    try:
        import pandas as _pd
        is_df = isinstance(rows_or_df, _pd.DataFrame)
    except Exception:
        is_df = False

    if is_df:
        df = rows_or_df
        for src, alias in _POLARITY_ALIASES:
            if src in df.columns and alias not in df.columns:
                df[alias] = df[src]
        return df

    if isinstance(rows_or_df, list) and rows_or_df:
        first_keys = set(rows_or_df[0].keys())
        applicable = [(src, alias) for src, alias in _POLARITY_ALIASES
                      if src in first_keys and alias not in first_keys]
        for row in rows_or_df:
            for src, alias in applicable:
                if src in row:
                    row[alias] = row[src]
    return rows_or_df


# ══════════════════════════════════════════════════════════════
#  Stylesheet (kept identical to the rest of the suite)
# ══════════════════════════════════════════════════════════════
_STYLE = """
QWidget{background:#0F1923;color:#E2EAF0;
    font-family:'Segoe UI','SF Pro Display','Helvetica Neue',sans-serif;
    font-size:13px;}
QScrollArea{border:none;background:transparent;}
QLineEdit{background:#162030;border:1.5px solid #2A3A4A;border-radius:7px;
    padding:6px 10px;color:#E2EAF0;}
QLineEdit:focus{border-color:#00C9A7;}
QLineEdit::placeholder{color:#3A5060;}
QComboBox{background:#162030;border:1.5px solid #2A3A4A;border-radius:7px;
    padding:5px 10px;color:#E2EAF0;min-width:150px;}
QComboBox:hover{border-color:#00C9A7;}
QComboBox:disabled{color:#3A5060;border-color:#1A2A3A;background:#10161E;}
QComboBox::drop-down{border:none;width:22px;}
QComboBox::down-arrow{border-left:5px solid transparent;
    border-right:5px solid transparent;border-top:6px solid #00C9A7;
    width:0;height:0;margin-right:6px;}
QComboBox QAbstractItemView{background:#162030;border:1.5px solid #00C9A7;
    color:#E2EAF0;selection-background-color:#00C9A7;selection-color:#0F1923;
    outline:0;padding:4px;}
QComboBox QAbstractItemView::item{background:#162030;color:#E2EAF0;
    padding:6px 12px;min-height:22px;border:none;}
QComboBox QAbstractItemView::item:hover{background:#1E3040;color:#00C9A7;}
QComboBox QAbstractItemView::item:selected{background:#00C9A7;color:#0F1923;}
QCheckBox{spacing:8px;color:#B0C4D8;}
QCheckBox::indicator{width:16px;height:16px;border-radius:4px;
    border:2px solid #2A3A4A;background:#162030;}
QCheckBox::indicator:checked{background:#00C9A7;border-color:#00C9A7;}
QRadioButton{spacing:8px;color:#B0C4D8;font-size:13px;}
QRadioButton:disabled{color:#3A5060;}
QRadioButton::indicator{width:16px;height:16px;border-radius:8px;
    border:2px solid #2A3A4A;background:#162030;}
QRadioButton::indicator:checked{background:#00C9A7;border-color:#00C9A7;}
QSpinBox,QDoubleSpinBox{background:#162030;border:1.5px solid #2A3A4A;
    border-radius:7px;padding:5px 8px;color:#E2EAF0;}
QSpinBox:focus,QDoubleSpinBox:focus{border-color:#00C9A7;}
QGroupBox{border:1.5px solid #1E3040;border-radius:10px;margin-top:14px;
    padding:12px;font-size:12px;font-weight:600;}
QGroupBox::title{subcontrol-origin:margin;subcontrol-position:top left;
    padding:0 8px;left:12px;top:-1px;color:#00C9A7;
    font-size:11px;font-weight:700;letter-spacing:1.5px;}
QTextEdit{background:#0A1018;border:1.5px solid #1E2E3E;border-radius:8px;
    padding:8px;color:#7ECFA0;
    font-family:'Cascadia Code','Fira Code','Consolas',monospace;font-size:12px;}
QProgressBar{background:#1A2A3A;border:none;border-radius:5px;height:8px;}
QProgressBar::chunk{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 #00C9A7,stop:1 #0088FF);border-radius:5px;}
QScrollBar:vertical{background:#0F1923;width:7px;border-radius:4px;}
QScrollBar::handle:vertical{background:#2E4057;border-radius:4px;min-height:24px;}
QScrollBar::handle:vertical:hover{background:#00C9A7;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QToolTip{background:#0A1520;color:#00C9A7;border:1px solid #00C9A7;
    border-radius:5px;padding:4px 8px;font-size:12px;}
"""

# ──────────────────────────────────────────────────────────────
#  Colour tokens
# ──────────────────────────────────────────────────────────────
_COL_FIXED = "#F0A500"   # amber  – fixed cell
_COL_LIVE  = "#00C9A7"   # teal   – live cell
_COL_WARN  = "#FF6B6B"
_COL_INFO  = "#7ECFA0"
_COL_DIM   = "#3A5060"


# ══════════════════════════════════════════════════════════════
#  Helper label / widget factories
#  (Font sizes aligned with Segmentation / Morphology panels)
# ══════════════════════════════════════════════════════════════
def _title(t: str) -> QLabel:
    """Big page title – matches Segmentation / Morphology."""
    l = QLabel(t)
    l.setStyleSheet("color:#E8F0F6;font-size:24px;font-weight:800;background:transparent;"
                    "letter-spacing:0.3px;")
    return l


def _sec(t: str, col: str = "#00C9A7") -> QLabel:
    """Section label.

    v3.1.4 — All section headers across every panel now share the I/O
    panel's clean off-white style (matches ``cellpolaris_gui._step_section``).
    The ``col`` argument is preserved for call-site compatibility but is
    ignored: forcing a single colour is the whole point of the unification.
    """
    l = QLabel(t.upper())
    l.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;padding-bottom:4px;"
    )
    return l


def _step_sec(num: int, t: str, col: str = "#00C9A7") -> QLabel:
    """Numbered step header.

    v3.1.4 — Unified style with every other panel.  The trailing ``col``
    argument (used by call sites that wanted a Live-Cell-blue accent on
    Step 4 / 5) is intentionally ignored so the visual style is uniform.
    The Live/Fixed mode chip in the panel header already conveys mode.
    """
    l = QLabel(f"  {num}    {t.upper()}")
    l.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;padding-bottom:4px;"
    )
    return l


def _field(t: str) -> QLabel:
    l = QLabel(t)
    l.setStyleSheet("color:#9AB4C8;font-size:13px;background:transparent;")
    return l


def _hint(t: str) -> QLabel:
    l = QLabel(t)
    l.setStyleSheet("color:#5A7088;font-size:12px;background:transparent;font-style:italic;")
    l.setWordWrap(True)
    return l


def _mode_chip(text: str, col: str = "#00C9A7") -> QLabel:
    """Read-only mode indicator chip (top-right)."""
    l = QLabel(text)
    l.setStyleSheet(
        f"color:{col};background:{col}15;border:1px solid {col}55;"
        f"border-radius:14px;padding:5px 14px;font-size:12px;font-weight:600;"
        "letter-spacing:0.5px;")
    return l


def _div() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.Shape.HLine)
    f.setStyleSheet("color:#1E3040;background:#1E3040;")
    f.setFixedHeight(1)
    return f


# ──────────────────────────────────────────────────────────────
#  Combo-popup styling helper
#  The popup view of a QComboBox is a *top-level* window. On some
#  hosts the panel's embedded stylesheet doesn't propagate to it,
#  producing a light/washed-out dropdown.  We apply the dark theme
#  directly on the view widget so it renders correctly everywhere.
# ──────────────────────────────────────────────────────────────
_COMBO_VIEW_STYLE = (
    "QAbstractItemView{background:#162030;color:#E2EAF0;"
    "border:1.5px solid #00C9A7;outline:0;padding:4px;}"
    "QAbstractItemView::item{background:#162030;color:#E2EAF0;"
    "padding:6px 12px;min-height:22px;border:none;}"
    "QAbstractItemView::item:hover{background:#1E3040;color:#00C9A7;}"
    "QAbstractItemView::item:selected{background:#00C9A7;color:#0F1923;}"
)


def _enforce_combo_popup_style(combo: QComboBox) -> None:
    """Apply the dark popup stylesheet directly on the combo's view."""
    try:
        view = combo.view()
        if view is not None:
            view.setStyleSheet(_COMBO_VIEW_STYLE)
    except Exception:
        pass


class _Card(QFrame):
    def __init__(self):
        super().__init__()
        self.setStyleSheet(
            "QFrame{background:#131E2A;border:1px solid #1E3040;border-radius:12px;}")
        self._l = QVBoxLayout(self)
        self._l.setContentsMargins(18, 16, 18, 16)
        self._l.setSpacing(10)

    def inner(self) -> QVBoxLayout:
        return self._l


# ─────────────────────────────────────────────────────────────
#  Collapsible accordion card  (matches Setup / Segmentation /
#  Morphology style).  Local copy — kept independent of other
#  panels to avoid cross-panel coupling.
# ─────────────────────────────────────────────────────────────
class _AccordionHeader(QFrame):
    """Clickable header strip used by :class:`CollapsibleCard`."""
    clicked = pyqtSignal()

    def mousePressEvent(self, ev) -> None:  # type: ignore[override]
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)


class CollapsibleCard(QFrame):
    """Animated accordion card for optional / advanced disclosures."""

    def __init__(self, title: str, body: QWidget, *,
                 right_hint: str = "",
                 start_expanded: bool = False,
                 accent: str = "#00C9A7") -> None:
        super().__init__()
        self._expanded = start_expanded
        self._accent = accent
        self.setObjectName("CollapsibleCard")
        self.setStyleSheet(
            """
            QFrame#CollapsibleCard {
                background-color: #131E2A;
                border: 1px solid #1E3040;
                border-radius: 12px;
            }
            """
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._header = _AccordionHeader()
        self._header.setObjectName("CollapsibleHeader")
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setStyleSheet(
            """
            QFrame#CollapsibleHeader {
                background: transparent; border: none;
                border-top-left-radius: 12px;
                border-top-right-radius: 12px;
            }
            QFrame#CollapsibleHeader:hover {
                background: rgba(0, 201, 167, 0.06);
            }
            """
        )
        hl = QHBoxLayout(self._header)
        hl.setContentsMargins(16, 11, 16, 11)
        hl.setSpacing(10)

        self._arrow = QLabel("▾" if start_expanded else "▸")
        self._arrow.setFixedWidth(14)
        self._arrow.setStyleSheet(
            f"color:{accent};font-size:12px;font-weight:800;background:transparent;"
        )
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            "color:#E2EAF0;font-size:13px;font-weight:800;"
            "letter-spacing:1px;background:transparent;"
        )

        hl.addWidget(self._arrow)
        hl.addWidget(title_lbl)
        hl.addStretch()

        self._right_hint_lbl: Optional[QLabel] = None
        if right_hint:
            self._right_hint_lbl = QLabel(right_hint)
            self._right_hint_lbl.setStyleSheet(
                "color:#5E7A8C;font-size:11px;background:transparent;"
            )
            hl.addWidget(self._right_hint_lbl)

        self._header.clicked.connect(self.toggle)
        outer.addWidget(self._header)

        self._body_wrap = QFrame()
        self._body_wrap.setStyleSheet("background: transparent; border: none;")
        bw = QVBoxLayout(self._body_wrap)
        bw.setContentsMargins(16, 4, 16, 14)
        bw.setSpacing(10)
        bw.addWidget(body)
        outer.addWidget(self._body_wrap)

        self._anim = QPropertyAnimation(self._body_wrap, b"maximumHeight", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        self._body_wrap.setMaximumHeight(16777215 if start_expanded else 0)

    def is_expanded(self) -> bool:
        return self._expanded

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def set_right_hint(self, text: str) -> None:
        if self._right_hint_lbl is not None:
            self._right_hint_lbl.setText(text)

    def set_expanded(self, expanded: bool) -> None:
        if expanded == self._expanded:
            return
        self._expanded = expanded
        self._arrow.setText("▾" if expanded else "▸")
        start_h = self._body_wrap.maximumHeight()
        if expanded:
            self._body_wrap.setMaximumHeight(16777215)
            end_h = self._body_wrap.sizeHint().height()
            self._body_wrap.setMaximumHeight(start_h)
        else:
            end_h = 0
        self._anim.stop()
        self._anim.setStartValue(int(start_h))
        self._anim.setEndValue(int(end_h))
        self._anim.start()

    def _on_anim_finished(self) -> None:
        if self._expanded:
            self._body_wrap.setMaximumHeight(16777215)


class _PriBtn(QPushButton):
    def __init__(self, t: str):
        super().__init__(t)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)
        self.setStyleSheet("""
            QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #00C9A7,stop:1 #0088FF);color:#0A1520;border:none;
                border-radius:8px;padding:9px 26px;font-weight:700;font-size:13px;}
            QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #00E5BE,stop:1 #2299FF);}
            QPushButton:disabled{background:#1E3040;color:#3A5060;}""")


class _WarnBtn(QPushButton):
    def __init__(self, t: str):
        super().__init__(t)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(38)
        self.setStyleSheet("""
            QPushButton{background:transparent;color:#FF6B6B;
                border:1.5px solid #FF6B6B;border-radius:8px;
                padding:7px 20px;font-weight:600;font-size:12px;}
            QPushButton:hover{background:rgba(255,107,107,0.1);}""")


class _PathRow(QWidget):
    """Label  +  line-edit  +  Browse button  (one row)."""
    def __init__(self, label: str, ph: str = ""):
        super().__init__()
        self.setStyleSheet("background:transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        lbl = _field(label)
        lbl.setFixedWidth(220)
        lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(ph or f"Select {label.lower()} …")
        self.btn = QPushButton("Browse")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFixedHeight(34)
        self.btn.setStyleSheet(
            "QPushButton{background:#1A2A3A;color:#7ECFA0;"
            "border:1px solid #2A3A4A;border-radius:7px;"
            "padding:0 16px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{background:#2A3A4A;color:#00C9A7;"
            "border-color:#00C9A7;}")
        row.addWidget(lbl)
        row.addWidget(self.entry, 1)
        row.addWidget(self.btn)


# ══════════════════════════════════════════════════════════════
#  Output-preview chip  (one CSV file, with active/skipped state)
# ══════════════════════════════════════════════════════════════
class _FileChip(QFrame):
    """
    A single output-file row with state-aware styling.
    Shows:   [✓ / ✗]   filename.csv   description       [SAVED / SKIPPED]
    """

    def __init__(self, filename: str, description: str):
        super().__init__()
        self.filename    = filename
        self.description = description
        self._active     = True

        self.setStyleSheet("QFrame{background:transparent;border:none;}")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        # Status dot (✓ or ✗)
        self._status = QLabel("●")
        self._status.setFixedWidth(18)
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Filename (mono) + description (subtitle)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        self._lbl_name = QLabel(filename)
        self._lbl_name.setStyleSheet(
            "background:transparent;font-family:'Consolas','Menlo',"
            "'DejaVu Sans Mono',monospace;font-size:13px;font-weight:600;")
        self._lbl_desc = QLabel(description)
        self._lbl_desc.setStyleSheet(
            "background:transparent;font-size:11px;font-style:italic;")
        self._lbl_desc.setWordWrap(True)
        text_col.addWidget(self._lbl_name)
        text_col.addWidget(self._lbl_desc)

        # Right-aligned status badge
        self._badge = QLabel("SAVED")
        self._badge.setFixedHeight(22)
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)

        row.addWidget(self._status)
        row.addLayout(text_col, 1)
        row.addWidget(self._badge)

        self.set_active(True)

    def set_active(self, active: bool):
        """Toggle the chip between SAVED (green) and SKIPPED (grey-dimmed)."""
        self._active = active
        if active:
            self._status.setText("✓")
            self._status.setStyleSheet(
                "color:#00C9A7;background:transparent;"
                "font-size:16px;font-weight:700;")
            self._lbl_name.setStyleSheet(
                "color:#E2EAF0;background:transparent;"
                "font-family:'Consolas','Menlo','DejaVu Sans Mono',monospace;"
                "font-size:13px;font-weight:600;")
            self._lbl_desc.setStyleSheet(
                "color:#7090A8;background:transparent;"
                "font-size:11px;font-style:italic;")
            self._badge.setText("SAVED")
            self._badge.setStyleSheet(
                "color:#00C9A7;background:#00C9A722;"
                "border:1px solid #00C9A755;border-radius:9px;"
                "padding:2px 9px;font-size:10px;font-weight:700;letter-spacing:1px;")
        else:
            self._status.setText("✕")
            self._status.setStyleSheet(
                "color:#3A5060;background:transparent;"
                "font-size:14px;font-weight:700;")
            self._lbl_name.setStyleSheet(
                "color:#3A5060;background:transparent;"
                "font-family:'Consolas','Menlo','DejaVu Sans Mono',monospace;"
                "font-size:13px;font-weight:600;text-decoration:line-through;")
            self._lbl_desc.setStyleSheet(
                "color:#2A3A4A;background:transparent;"
                "font-size:11px;font-style:italic;")
            self._badge.setText("SKIPPED")
            self._badge.setStyleSheet(
                "color:#5A7088;background:#1A2A3A;"
                "border:1px solid #2A3A4A;border-radius:9px;"
                "padding:2px 9px;font-size:10px;font-weight:700;letter-spacing:1px;")


class _OutputPreview(QFrame):
    """
    Output-files preview card.  Holds a stack of _FileChip rows that
    react to the current mode (Fixed / Live) and normalisation setting.

    Layout per mode
    ───────────────
      Fixed Cell  : single column, 3 chips (3rd is gated by norm_mode).
      Live  Cell  : two-column grid
                      LEFT   ─ Wedge Profiles    (3 chips)
                      RIGHT  ─ Per-Cell Summaries (3 chips)
    """

    def __init__(self):
        super().__init__()
        self.setStyleSheet(
            "QFrame{background:#0F1A26;border:1px solid #1E3040;border-radius:12px;}")
        L = QVBoxLayout(self)
        L.setContentsMargins(18, 14, 18, 16)
        L.setSpacing(10)

        # ── Header (no step number, distinct accent) ──────────────
        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(10)
        title = QLabel("OUTPUT FILES")
        title.setStyleSheet(
            "color:#F0B040;background:transparent;"
            "font-size:12px;font-weight:700;letter-spacing:1.8px;")
        sub = QLabel("preview of CSVs you'll receive in the per-channel sub-folder")
        sub.setStyleSheet(
            "color:#5A7088;background:transparent;"
            "font-size:11px;font-style:italic;")
        hdr.addWidget(title)
        hdr.addWidget(sub, 1)
        L.addLayout(hdr)

        # Subtle divider under the header
        div = QFrame()
        div.setFrameShape(QFrame.Shape.HLine)
        div.setStyleSheet("color:#1E3040;background:#1E3040;")
        div.setFixedHeight(1)
        L.addWidget(div)

        # ── Fixed-Cell chips ──────────────────────────────────────
        self._fx_angle = _FileChip(
            "Angle_vs_Avg_Intensity.csv",
            "wedge profile per cell — Angle (deg) | Avg_Intensity")
        self._fx_raw = _FileChip(
            "Polarity_Summary_1st_Normalization.csv",
            "File_Name | R_1st_norm | R2_1st_norm | "
            "R_1st_norm_percent | R2_1st_norm_percent | "
            "T_angle | T2_angle | Total_Intensity | Cell_Area | "
            "Mean_Intensity | Is_Reference")
        self._fx_norm = _FileChip(
            "Polarity_Summary_normalized.csv",
            "File_Name | R1_percent | R2_percent | T1_angle | Area | Total_Intensity")

        # ── Live-Cell chips ───────────────────────────────────────
        # Left column — wedge-level profiles
        self._lv_step1_orig = _FileChip(
            "Step1_Angle_vs_Sum_Intensity_Original.csv",
            "raw wedge profile — sum intensity per angle bin")
        self._lv_step1_1st = _FileChip(
            "Step1_Angle_vs_Avg_Intensity_1st_Norm.csv",
            "wedge profile — mean intensity over ring pixels per bin")
        self._lv_step3 = _FileChip(
            "Step3_Hemisphere_Left/Right_Angle_vs_Avg_Intensity.csv",
            "left- and right-hemisphere profiles, axis-aligned")

        # Right column — per-cell summaries
        self._lv_sum_1st = _FileChip(
            "Polarity_Summary_1st_Normalization.csv",
            "per-cell summary — multipole magnitudes, angles, % vs synthetic refs")
        self._lv_hemi = _FileChip(
            "Polarity_Hemisphere_Summary.csv",
            "per-cell summary — R2_L / R2_R / balance / Auto_Threshold")

        # ── Body containers ───────────────────────────────────────
        # Single-column body (used by Fixed Cell).
        self._chip_box = QVBoxLayout()
        self._chip_box.setContentsMargins(0, 0, 0, 0)
        self._chip_box.setSpacing(8)
        self._chip_box_host = QWidget()
        self._chip_box_host.setStyleSheet("background:transparent;")
        self._chip_box_host.setLayout(self._chip_box)
        L.addWidget(self._chip_box_host)

        # Two-column grid body (used by Live Cell).
        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(28)
        self._grid.setVerticalSpacing(8)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1)
        self._grid_host = QWidget()
        self._grid_host.setStyleSheet("background:transparent;")
        self._grid_host.setLayout(self._grid)
        self._grid_host.setVisible(False)
        L.addWidget(self._grid_host)

        # Column-header labels for the two-column live layout.
        self._lbl_col_L = QLabel("WEDGE PROFILES")
        self._lbl_col_R = QLabel("PER-CELL SUMMARIES")
        for lbl in (self._lbl_col_L, self._lbl_col_R):
            lbl.setStyleSheet(
                "color:#5A7088;background:transparent;"
                "font-size:10px;font-weight:700;letter-spacing:1.6px;"
                "padding-bottom:2px;")

        # All chips ever added — used to detach on rebuild.
        self._all_chips = (
            self._fx_angle, self._fx_raw, self._fx_norm,
            self._lv_step1_orig, self._lv_step1_1st,
            self._lv_step3,
            self._lv_sum_1st, self._lv_hemi,
        )

        # Initial paint: Fixed Cell, Without Normalization
        self.update_state(False, "without")

    # ──────────────────────────────────────────────────────────
    def _clear_layouts(self):
        """Detach every chip and column header from both layouts."""
        for c in self._all_chips:
            p = c.parentWidget()
            if p is self._chip_box_host:
                self._chip_box.removeWidget(c)
            elif p is self._grid_host:
                self._grid.removeWidget(c)
            c.setParent(None)
        for lbl in (self._lbl_col_L, self._lbl_col_R):
            if lbl.parentWidget() is self._grid_host:
                self._grid.removeWidget(lbl)
            lbl.setParent(None)

    # ──────────────────────────────────────────────────────────
    def update_state(self, live: bool, norm_mode: str):
        """Re-arrange & re-style chips per current mode/normalisation."""
        self._clear_layouts()

        if live:
            # ── Two-column live layout ────────────────────────────
            self._chip_box_host.setVisible(False)
            self._grid_host.setVisible(True)

            left_col  = [self._lv_step1_orig, self._lv_step1_1st, self._lv_step3]
            right_col = [self._lv_sum_1st, self._lv_hemi]

            # Column headers
            self._grid.addWidget(self._lbl_col_L, 0, 0)
            self._grid.addWidget(self._lbl_col_R, 0, 1)

            # Chip rows (starting at row 1)
            for r, c in enumerate(left_col):
                c.set_active(True)
                self._grid.addWidget(c, r + 1, 0)
            for r, c in enumerate(right_col):
                c.set_active(True)
                self._grid.addWidget(c, r + 1, 1)

        else:
            # ── Single-column fixed layout ────────────────────────
            self._grid_host.setVisible(False)
            self._chip_box_host.setVisible(True)

            self._fx_angle.set_active(True)
            self._fx_raw.set_active(True)
            self._fx_norm.set_active(norm_mode in ("with", "both"))
            for c in (self._fx_angle, self._fx_raw, self._fx_norm):
                self._chip_box.addWidget(c)


# ══════════════════════════════════════════════════════════════
#  Channel-intensity row widget (Live Cell only)
# ══════════════════════════════════════════════════════════════
class _ChannelIntensityRow(QWidget):
    """
    One row in the Channel Intensity Settings table.
    Shows:  [channel label]  [Remove Min ☐]  [Threshold: combo]  [value spinbox]
    """

    METHODS = ["None (no background subtraction)",
               "auto_mirror  (2·peak − start from full image)",
               "Fixed value"]

    def __init__(self, channel: str):
        super().__init__()
        self.channel = channel
        self.setStyleSheet("background:transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)

        lbl = QLabel(f"  {channel}  ")
        lbl.setFixedWidth(100)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color:#E2EAF0;background:#1A2A3A;"
                          "border:1px solid #2A3A4A;border-radius:6px;"
                          "font-weight:700;font-size:12px;padding:3px 0;")

        self.chk_remove = QCheckBox("Remove Min")
        self.chk_remove.setChecked(True)

        self.cmb_method = QComboBox()
        self.cmb_method.addItems(self.METHODS)
        self.cmb_method.setCurrentIndex(1)
        self.cmb_method.setFixedWidth(290)
        _enforce_combo_popup_style(self.cmb_method)

        self.spin_val = QDoubleSpinBox()
        self.spin_val.setRange(0.0, 999999.0)
        self.spin_val.setValue(1000.0)
        self.spin_val.setFixedWidth(110)
        self.spin_val.setVisible(False)
        self.spin_val.setToolTip("Enter the fixed background threshold to subtract.")

        self.cmb_method.currentIndexChanged.connect(self._on_method_change)
        self.chk_remove.toggled.connect(self._on_remove_toggle)

        row.addWidget(lbl)
        row.addWidget(self.chk_remove)
        row.addSpacing(6)
        row.addWidget(_field("Threshold:"))
        row.addWidget(self.cmb_method)
        row.addWidget(self.spin_val)
        row.addStretch()

        self._on_remove_toggle(True)

    def _on_method_change(self, idx: int):
        self.spin_val.setVisible(idx == 2)

    def _on_remove_toggle(self, on: bool):
        self.cmb_method.setEnabled(on)
        self.spin_val.setEnabled(on)

    def get_settings(self) -> dict:
        remove = self.chk_remove.isChecked()
        idx    = self.cmb_method.currentIndex()
        if not remove:
            return {"remove_min": False, "threshold": None}
        if idx == 0:
            return {"remove_min": True, "threshold": None}
        elif idx == 1:
            return {"remove_min": True, "threshold": "auto_mirror"}
        else:
            return {"remove_min": True, "threshold": float(self.spin_val.value())}


# ══════════════════════════════════════════════════════════════
#  CORE MATH — SHARED  (preserved verbatim from v3.0)
# ══════════════════════════════════════════════════════════════

def _extract_timepoint(filename: str) -> str:
    m = _TP_PAT.search(os.path.splitext(os.path.basename(filename))[0])
    return m.group(1) if m else ""


def _load_image(path: str) -> np.ndarray:
    if HAS_TIFFFILE:
        import tifffile
        raw = tifffile.imread(path)
    else:
        import cv2
        raw = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if raw is None:
            raise IOError(f"Cannot read: {path}")
    raw = np.asarray(raw, dtype=np.float32)
    while raw.ndim > 2:
        raw = raw[0] if raw.shape[-1] not in (3, 4) else \
              (0.299 * raw[..., 0] + 0.587 * raw[..., 1] + 0.114 * raw[..., 2])
    return raw


def _cell_mask(img: np.ndarray) -> np.ndarray:
    cy, cx = np.array(img.shape) // 2
    binary = img > 0
    if not np.any(binary):
        return binary
    y, x = np.nonzero(binary)
    max_r = np.sqrt(((y - cy) ** 2 + (x - cx) ** 2)).max()
    yy, xx = np.indices(img.shape)
    return ((yy - cy) ** 2 + (xx - cx) ** 2) <= max_r ** 2


def _wedge_mask(img_shape: tuple, cy: float, cx: float,
                angle_deg: float, half_width: float) -> np.ndarray:
    """Boolean mask of pixels whose angle from (cy, cx) lies inside the
    wedge [angle_deg − half_width, angle_deg + half_width).

    Kept for backwards compatibility with any external scripts that import
    it from this module. The internal hot path (_wedge_profiles) no longer
    calls this — it now bins all wedges in a single np.bincount pass
    (100-300× faster on real cell crops)."""
    rows, cols = np.indices(img_shape)
    pang = (np.degrees(np.arctan2(rows - cy, cols - cx)) + 360.0) % 360.0
    lo = (angle_deg - half_width) % 360.0
    hi = (angle_deg + half_width) % 360.0
    return (pang >= lo) & (pang < hi) if lo < hi else (pang >= lo) | (pang < hi)


def _wedge_profiles(img: np.ndarray, mask: np.ndarray,
                    angle_bin: float = 6.0,
                    baseline: float = 0.0,
                    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Per-wedge (sum, mean) profile for a circular-transformed cell whose
    signal lies on concentric RINGS separated by structural zero gaps.

    Pixel population per wedge is LOCKED from the ORIGINAL image
    (before any baseline subtraction):

        cell_signal = mask  ∩  (img > 0)        # ring pixels only
        P_k         = wedge_k  ∩  cell_signal   # for each angle bin k
        n_k         = |P_k|                     # FIXED — pre-subtraction

    If `baseline > 0`, each pixel value is replaced by max(I − baseline, 0)
    AT FIXED COORDINATES. Pixels clipped to 0 by subtraction remain in P_k
    (they contribute 0 to the sum but still occupy the denominator), so
    the same average is comparable with and without subtraction.
    Inter-ring structural zeros are NEVER in P_k.

    Parameters
    ----------
    img        : raw 2-D intensity image (any dtype with ≥ 0 values)
    mask       : disk cell mask (output of _cell_mask)
    angle_bin  : wedge width in degrees
    baseline   : per-pixel value to subtract before clipping; 0 disables.

    Returns
    -------
    angles_deg : ndarray (N,)   wedge centres
    avgs       : ndarray (N,)   sum / n_k   (or 0 where n_k = 0)
    sums       : ndarray (N,)   Σ over P_k of max(I − baseline, 0)

    Implementation notes
    --------------------
    The original implementation built a full-image per-wedge boolean mask
    inside a 60-iteration loop (one iteration per wedge for the default
    6° binning). Each iteration recomputed ``np.indices`` and per-pixel
    ``arctan2`` over the entire image, yet the angle field depends ONLY
    on (cy, cx) and image shape — NOT on the wedge being tested. This
    meant ~3.9M redundant arctan2 calls per 256² cell and ~16M per 512²
    cell.

    The current implementation computes the per-pixel angle field ONCE,
    restricted to cell-signal pixels for memory thrift, assigns each
    pixel to its wedge via integer division of `(angle + half-bin) /
    angle_bin` (which exactly reproduces the original
    ``[center − hw, center + hw)`` convention including the wraparound
    for the wedge centred on 0°), then accumulates all wedge sums and
    counts in a single ``np.bincount`` pass.

    Measured speedup on synthetic 256² ring cells: ~140×.
    On 512² cells: ~300×. Output is bit-identical to the original loop
    for all baseline values and all angle_bin settings (verified by
    side-by-side regression test).
    """
    cy, cx = np.array(img.shape) // 2
    n_bins = int(round(360.0 / angle_bin))
    angles_deg = np.arange(0.0, 360.0, angle_bin, dtype=np.float64)
    hw = angle_bin / 2.0

    # Lock the cell-signal pixel set BEFORE subtraction.
    cell_signal = mask & (img > 0)

    avgs = np.zeros(n_bins, dtype=np.float64)
    sums = np.zeros(n_bins, dtype=np.float64)
    if not cell_signal.any():
        return angles_deg, avgs, sums

    # Compute the per-pixel angle only at cell-signal coordinates.
    # Keeping this restricted (rather than building a full HxW angle field)
    # keeps peak memory linear in the number of ring pixels, which matters
    # for big crops.
    ys, xs = np.nonzero(cell_signal)
    pang = (np.degrees(np.arctan2(ys.astype(np.float64) - cy,
                                   xs.astype(np.float64) - cx))
            + 360.0) % 360.0

    # Bin each pixel by its angle.
    #
    # The original per-wedge predicate was
    #     (pang >= center - hw) & (pang < center + hw)        when not wrapping
    #     (pang >= center - hw) | (pang < center + hw)        when wrapping
    # i.e. half-open intervals [center - hw, center + hw), with the wedge
    # centred at 0° picking up both [357°, 360°) and [0°, 3°).
    #
    # Shifting pang by `+ hw` before integer division places every angle
    # into exactly the same wedge as the original predicate, including
    # the 0° wraparound: pang in [357°, 360°) maps to bin (60 % 60) = 0,
    # pang in [0°, 3°) also maps to bin 0. (Verified against the original
    # by exhaustive boundary tests.)
    bin_idx = (np.floor((pang + hw) / angle_bin).astype(np.int64)) % n_bins

    # Pull the original pixel values at the LOCKED cell-signal positions,
    # apply baseline subtraction (with clip at 0) AFTER the count is fixed
    # so n_k is invariant to baseline — matching the original contract.
    vals = img[ys, xs].astype(np.float32)
    if baseline > 0.0:
        vals = np.maximum(vals - float(baseline), 0.0)

    sums   = np.bincount(bin_idx, weights=vals, minlength=n_bins).astype(np.float64)
    counts = np.bincount(bin_idx,                minlength=n_bins).astype(np.float64)
    np.divide(sums, counts, out=avgs, where=counts > 0)
    return angles_deg, avgs, sums


def _multipole(w: np.ndarray, angles_deg: np.ndarray,
               m: int, angle_bin: float) -> Tuple[float, float]:
    ar = np.deg2rad(angles_deg)
    z  = np.sum(w * np.exp(1j * m * ar))
    V  = float(np.abs(z)) * np.deg2rad(angle_bin)
    T  = ((float(np.degrees(np.angle(z))) / m) + 360.0) % 360.0
    return V, T


def _per_cell_denom(w: np.ndarray, method: str) -> float:
    if method == "z_score":
        d = float(w.std(ddof=0))
    elif method == "percentile":
        d = float(np.percentile(w, 98) - np.percentile(w, 2))
    else:
        d = float(w.max() - w.min())
    return d if d > 0 else 1.0


def _hemi_sum(sums: np.ndarray, angles_deg: np.ndarray, centre_deg: float) -> float:
    diff = (angles_deg - centre_deg + 180.0) % 360.0 - 180.0
    return float(sums[np.abs(diff) <= 90.0].sum())


def _optimal_axis(avgs: np.ndarray, angles_deg: np.ndarray, step: float = 6.0) -> float:
    best, best_val = 0.0, -1.0
    for a in np.arange(0.0, 180.0, step):
        for cand in (a, a + 180.0):
            diff = (angles_deg - cand + 180.0) % 360.0 - 180.0
            val  = float(avgs[np.abs(diff) <= 90.0].sum())
            if val > best_val:
                best_val, best = val, cand
    return best


# ══════════════════════════════════════════════════════════════
#  CORE MATH — LIVE CELL SPECIFIC (v4.3.3)  — preserved verbatim
# ══════════════════════════════════════════════════════════════

def _auto_threshold_mirror(img: np.ndarray,
                            start_pct: float = 1.0,
                            ignore_zeros: bool = True) -> float:
    vals = np.asarray(img).ravel()
    vals = vals[np.isfinite(vals)]
    if ignore_zeros:
        vals = vals[vals > 0]
    if vals.size < 50:
        return float(vals.mean()) if vals.size else 0.0

    start = float(np.percentile(vals, start_pct))

    if np.issubdtype(vals.dtype, np.integer) and vals.max() <= 65535:
        v = vals.astype(np.uint16, copy=False)
        hist = np.bincount(v, minlength=65536)
        peak = float(np.argmax(hist))
    else:
        lo = float(np.percentile(vals, 0.1))
        hi = float(np.percentile(vals, 99.9))
        if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
            return float(np.median(vals))
        counts, edges = np.histogram(vals, bins=2048, range=(lo, hi))
        peak = float(0.5 * (edges[np.argmax(counts)] + edges[np.argmax(counts) + 1]))

    return max(0.0, float(2.0 * peak - start))


def _resolve_baseline(th_setting, w: np.ndarray,
                       raw_img: Optional[np.ndarray] = None,
                       is_ref: bool = False) -> float:
    if is_ref:
        return 0.0
    if isinstance(th_setting, (int, float, np.number)):
        return float(th_setting)
    if th_setting is None:
        nz = w[w > 0]
        return float(nz.mean()) if nz.size else 0.0
    if isinstance(th_setting, str) and th_setting.strip().lower() in \
            ("auto_mirror", "mirror_mode", "auto_peak_mirror"):
        if raw_img is not None:
            return _auto_threshold_mirror(raw_img)
        nz = w[w > 0]
        return float(nz.mean()) if nz.size else 0.0
    return 0.0


def _compute_pixel_baseline(th_setting,
                             img: np.ndarray,
                             mask: np.ndarray,
                             raw_thresholds: Dict[str, float],
                             stem: str,
                             remove_min: bool,
                             is_ref: bool) -> float:
    """
    Resolve the per-pixel baseline τ used by _wedge_profiles(baseline=τ)
    for the Live-Cell pipeline.  Pure function, no side effects.

      • remove_min off  → 0  (no subtraction)
      • synthetic ref   → 0
      • numeric setting → that value, applied to every cell
      • 'auto_mirror'   → per-cell value pre-computed in raw_thresholds[stem]
      • None            → mean of non-zero pixels inside the cell mask
                          (intra-cell mean intensity)

    The baseline is computed from the ORIGINAL image, *before* any
    subtraction, so the wedge pixel set (locked at img > 0) is unaffected.
    """
    if not remove_min or is_ref:
        return 0.0
    if isinstance(th_setting, (int, float, np.number)):
        return float(th_setting)
    if isinstance(th_setting, str) and th_setting.strip().lower() in \
            ("auto_mirror", "mirror_mode", "auto_peak_mirror"):
        return float(raw_thresholds.get(stem, 0.0))
    # th_setting is None  →  per-pixel cell mean of non-zero original pixels
    nz = img[mask & (img > 0)]
    return float(nz.mean()) if nz.size else 0.0


def _multipole_raw(w: np.ndarray, angles_rad: np.ndarray,
                   m: int, dtheta: float) -> Tuple[float, float]:
    z = np.sum(w * np.exp(1j * m * angles_rad))
    V = float(np.abs(z)) * float(dtheta)
    T = float((np.degrees(np.angle(z)) + 360.0) % 360.0) / m
    return V, T


def _hemi_raw_score(w: np.ndarray, angles_deg: np.ndarray,
                    axis_deg: float, hw: float = 90.0,
                    angle_bin: float = 6.0) -> float:
    angles_rad = np.deg2rad(angles_deg)
    dtheta     = np.deg2rad(angle_bin)
    diff = (angles_deg - axis_deg + 180.0) % 360.0 - 180.0
    weights = ((diff >= -hw) & (diff < hw)).astype(float)
    weights /= (weights.sum() + 1e-12)
    z = np.sum((w * weights) * np.exp(1j * angles_rad))
    return float(np.abs(z)) * dtheta


def _hemi_profile(w: np.ndarray, angles_deg: np.ndarray,
                  centre_deg: float, hw: float, local_grid: np.ndarray
                  ) -> np.ndarray:
    if not np.isfinite(centre_deg):
        return np.full_like(local_grid, np.nan)
    diff = (angles_deg - centre_deg + 180.0) % 360.0 - 180.0
    idx  = np.where((diff >= -hw) & (diff < hw))[0]
    if idx.size == 0:
        return np.full_like(local_grid, np.nan)
    diff_sel = diff[idx]
    w_sel    = w[idx]
    order    = np.argsort(diff_sel)
    local_x  = diff_sel[order] + hw
    local_y  = w_sel[order]
    out = np.full_like(local_grid, np.nan, dtype=float)
    valid = (local_grid >= local_x[0]) & (local_grid <= local_x[-1])
    if np.any(valid):
        out[valid] = np.interp(local_grid[valid], local_x, local_y)
    return out


def _compute_divline(axis_mode: str, T1: float,
                     user_axis: float, ch_axes: dict, stem: str) -> float:
    if axis_mode == "fixed":
        return float(user_axis)
    if axis_mode == "polarity":
        return (T1 - 90.0) % 360.0 if np.isfinite(T1) else float(user_axis)
    if stem in ch_axes:
        return float(ch_axes[stem])
    trimmed = re.sub(r'_[^_]+$', '', stem)
    if trimmed in ch_axes:
        return float(ch_axes[trimmed])
    return float(user_axis)


def _extract_stem(filename: str, layer: str) -> str:
    name = os.path.splitext(os.path.basename(filename))[0]
    for suf in (f"_{layer}_circular", f"_{layer}"):
        if name.lower().endswith(suf.lower()):
            return name[: -len(suf)]
    if name.lower().endswith("_circular"):
        return name[:-9]
    return name


# ── Synthetic reference cells ──────────────────────────────────

def _ref_m1(H=370, W=370, r=90, high=65535, low=1):
    cy, cx = H // 2, W // 2
    y, x = np.ogrid[:H, :W]
    mask = ((y - cy) ** 2 + (x - cx) ** 2) <= r ** 2
    theta = np.mod(np.arctan2(y - cy, x - cx), TWO_PI)
    phi0 = np.deg2rad(180.0)
    in_lobe = np.abs((theta - phi0 + np.pi) % TWO_PI - np.pi) <= (np.pi / 2)
    img = np.zeros((H, W), dtype=np.float32)
    img[mask & in_lobe]  = float(high)
    img[mask & ~in_lobe] = float(low)
    return img, mask


def _ref_m_lobes(m: int, H=370, W=370, r=90, high=65535, low=1, phi0_deg=0.0):
    cy, cx = H // 2, W // 2
    y, x = np.ogrid[:H, :W]
    mask = ((y - cy) ** 2 + (x - cx) ** 2) <= r ** 2
    theta  = np.mod(np.arctan2(y - cy, x - cx), TWO_PI)
    period = TWO_PI / m
    hw     = np.pi / (2 * m)
    phi0   = np.deg2rad(phi0_deg)
    ang_rel = (theta - phi0 + period / 2) % period - period / 2
    img = np.zeros((H, W), dtype=np.float32)
    img[mask & (np.abs(ang_rel) <= hw)]  = float(high)
    img[mask & (np.abs(ang_rel) > hw)]   = float(low)
    return img, mask


def _ref_m2A(H=370, W=370, r=90, high=65535, low=1,
              lobe_width_deg=120.0, phi0_deg=0.0):
    cy, cx = H // 2, W // 2
    y, x = np.ogrid[:H, :W]
    mask = ((y - cy) ** 2 + (x - cx) ** 2) <= r ** 2
    theta = np.mod(np.arctan2(y - cy, x - cx), TWO_PI)
    lobe_half = np.deg2rad(lobe_width_deg / 2.0)
    c0 = np.deg2rad(phi0_deg)
    c1 = c0 + np.pi
    def adiff(t, c):
        return (t - c + np.pi) % TWO_PI - np.pi
    in_lobe = (np.abs(adiff(theta, c0)) <= lobe_half) | \
              (np.abs(adiff(theta, c1)) <= lobe_half)
    img = np.zeros((H, W), dtype=np.float32)
    img[mask & in_lobe]  = float(high)
    img[mask & ~in_lobe] = float(low)
    return img, mask


def _analyse_one_fixed(img: np.ndarray, angle_bin: float,
                       norm_method: str) -> Optional[dict]:
    mask = _cell_mask(img)
    if not np.any(mask):
        return None
    angles, avgs, sums = _wedge_profiles(img, mask, angle_bin)
    V1, T1 = _multipole(avgs, angles, 1, angle_bin)
    V2, T2 = _multipole(avgs, angles, 2, angle_bin)
    denom   = _per_cell_denom(avgs, norm_method)
    return dict(
        angles=angles, avgs=avgs, sums=sums,
        V1=V1, V2=V2, T1=T1, T2=T2,
        R1=V1 / denom, R2=V2 / denom,
        denom=denom,
        total_intensity=float(img[mask].sum()),
        area=int(mask.sum()),
    )


# ══════════════════════════════════════════════════════════════
#  Channel discovery helper (shared between workers + UI)
# ══════════════════════════════════════════════════════════════
def _discover_channel_dirs(in_folder: str,
                           requested: List[str]
                           ) -> Tuple[List[Tuple[str, str]], List[str]]:
    """
    Resolve channel folders inside `in_folder`.

    Returns
    -------
    (channel_dirs, missing)
        channel_dirs : list of (channel_name, full_path)
                       Empty channel_name means flat-folder mode.
        missing      : list of requested channel names not found.

    Behaviour
    ---------
    1. If `in_folder` contains TIFF files directly  → flat mode
       → returns [("", in_folder)].
    2. Otherwise we look for sub-directories.  When `requested` is empty
       we return every sub-directory; otherwise we keep only those whose
       name (case-insensitive) matches a requested channel.
    """
    if not in_folder or not os.path.isdir(in_folder):
        return [], list(requested or [])

    # Flat mode: TIFF files directly inside?
    flat_files = (glob.glob(os.path.join(in_folder, "*.tif")) +
                  glob.glob(os.path.join(in_folder, "*.tiff")))
    if flat_files:
        return [("", in_folder)], []

    sub_dirs = sorted(
        d for d in os.listdir(in_folder)
        if os.path.isdir(os.path.join(in_folder, d)) and not d.startswith("."))
    found = [(d, os.path.join(in_folder, d)) for d in sub_dirs]
    if not found:
        return [], list(requested or [])

    if not requested:
        return found, []

    chosen, missing = [], []
    lower_map = {d.lower(): (d, p) for d, p in found}
    for r in requested:
        key = r.strip().lower()
        if key in lower_map:
            chosen.append(lower_map[key])
        else:
            missing.append(r)
    return chosen, missing


def _detect_channels_for_label(in_folder: str) -> List[str]:
    """UI helper — return the list of channel sub-directories in `in_folder`."""
    if not in_folder or not os.path.isdir(in_folder):
        return []
    flat_files = (glob.glob(os.path.join(in_folder, "*.tif")) +
                  glob.glob(os.path.join(in_folder, "*.tiff")))
    if flat_files:
        return []  # flat mode → no channel sub-folders
    return sorted(
        d for d in os.listdir(in_folder)
        if os.path.isdir(os.path.join(in_folder, d)) and not d.startswith("."))


# ══════════════════════════════════════════════════════════════
#  FIXED CELL WORKER  — iterates channel sub-folders if present
# ══════════════════════════════════════════════════════════════

class FixedCellWorker(QThread):
    progress = pyqtSignal(int)
    log      = pyqtSignal(str, str)
    finished = pyqtSignal(bool, str)

    def __init__(self, params: dict):
        super().__init__()
        self.params = params
        self._abort = False

    def abort(self):
        self._abort = True

    def _log(self, msg: str, col: str = _COL_INFO):
        self.log.emit(msg, col)

    def _prog(self, v: int):
        self.progress.emit(int(v))

    @staticmethod
    def _tiffs(folder: str) -> List[str]:
        return sorted(
            glob.glob(os.path.join(folder, "*.tiff")) +
            glob.glob(os.path.join(folder, "*.tif"))
        )

    @staticmethod
    def _safe_pct(val, ref):
        return val / ref * 100.0 if (ref and np.isfinite(ref) and ref != 0.0) else float("nan")

    # ─────────────────────────────────────────────────────────
    def run(self):
        if not _ALL_OK:
            msg = "Missing packages: numpy, pandas"
            self._log(f"✗ {msg}", _COL_WARN)
            self.finished.emit(False, msg)
            return

        p            = self.params
        in_folder    = p["in_folder"]
        out_folder   = p["out_folder"]
        angle_bin    = float(p.get("angle_bin", 6.0))
        norm_mode    = p.get("norm_mode", "without")
        norm_method  = p.get("norm_method", "intensity_range")
        requested_ch = list(p.get("channels", []) or [])

        os.makedirs(out_folder, exist_ok=True)

        self._log("══ Fixed Cell Polarity Calculation ══")
        self._log(f"  Input        : {in_folder}")
        self._log(f"  Output       : {out_folder}")
        self._log(f"  Mode         : {norm_mode}   method: {norm_method}   bin: {angle_bin}°")

        # ── Channel discovery ────────────────────────────────────────
        channel_dirs, missing = _discover_channel_dirs(in_folder, requested_ch)
        if missing:
            self._log("  ⚠  Requested channel(s) not found: " + ", ".join(missing), _COL_WARN)
        if not channel_dirs:
            self.finished.emit(False, "No TIFFs and no channel sub-folders found in input.")
            return

        flat_mode = (len(channel_dirs) == 1 and channel_dirs[0][0] == "")
        if flat_mode:
            self._log("  Channels     : (flat folder — single channel run)")
        else:
            names = [n for n, _ in channel_dirs]
            self._log("  Channels     : " + ", ".join(names))

        self._prog(2)

        # ── Build references ONCE (independent of channel) ───────────
        self._log("  Building synthetic references …")
        ref_m1_img, _ = _ref_m1()
        ref_m2_img, _ = _ref_m_lobes(2)
        ref_m1 = _analyse_one_fixed(ref_m1_img, angle_bin, norm_method)
        ref_m2 = _analyse_one_fixed(ref_m2_img, angle_bin, norm_method)
        if ref_m1 is None or ref_m2 is None:
            self.finished.emit(False, "Reference computation failed.")
            return
        V1_ref = ref_m1["V1"]
        V2_ref = ref_m2["V2"]            # m=2 magnitude — denominator for R2_1st_norm_percent
        R1_ref = ref_m1["R1"]
        R2_ref = ref_m2["R2"]
        self._log(f"    REF_m1  V1={V1_ref:.2f}  R1={R1_ref:.6f}  T1={ref_m1['T1']:.1f}°", "#00C9A7")
        self._log(f"    REF_m2  V2={V2_ref:.2f}  R2={R2_ref:.6f}", "#00C9A7")

        # ── Iterate channels ─────────────────────────────────────────
        n_ch = len(channel_dirs)
        total_ok = total_fail = 0
        ch_progress_share = 95.0 / n_ch

        for ci, (ch_name, ch_path) in enumerate(channel_dirs):
            if self._abort:
                self._log("⛔  Aborted.", _COL_WARN)
                break

            ch_label = ch_name if ch_name else "(flat)"
            self._log(f"  ── Channel: {ch_label} ──", "#00C9A7")

            # Output sub-folder per channel (skip when flat)
            ch_out = out_folder if flat_mode else os.path.join(out_folder, ch_name)
            os.makedirs(ch_out, exist_ok=True)

            tiffs = self._tiffs(ch_path)
            if not tiffs:
                self._log(f"    (no TIFFs in {ch_path})", _COL_WARN)
                continue
            self._log(f"    {len(tiffs)} cell image(s)")

            ok, fail = self._process_channel(
                tiffs            = tiffs,
                out_subfolder    = ch_out,
                angle_bin        = angle_bin,
                norm_mode        = norm_mode,
                norm_method      = norm_method,
                ref_m1           = ref_m1,
                ref_m2           = ref_m2,
                V1_ref           = V1_ref,
                V2_ref           = V2_ref,
                R1_ref           = R1_ref,
                R2_ref           = R2_ref,
                progress_base    = 5 + ci * ch_progress_share,
                progress_share   = ch_progress_share,
            )
            total_ok   += ok
            total_fail += fail

        if self._abort:
            self.finished.emit(False, "Aborted by user.")
            return

        if total_ok == 0:
            self.finished.emit(False, "No cells processed successfully.")
            return

        self._prog(100)
        ch_summary = "1 folder" if flat_mode else f"{n_ch} channel(s)"
        summary = (f"✓  Done — {total_ok} cell(s)  ({total_fail} failed)   "
                   f"·  {ch_summary}   →  {out_folder}")
        self._log(summary, _COL_INFO if total_fail == 0 else _COL_WARN)
        self.finished.emit(True, summary)

    # ─────────────────────────────────────────────────────────
    def _process_channel(self, *, tiffs: List[str], out_subfolder: str,
                         angle_bin: float, norm_mode: str, norm_method: str,
                         ref_m1: dict, ref_m2: dict,
                         V1_ref: float, V2_ref: float,
                         R1_ref: float, R2_ref: float,
                         progress_base: float, progress_share: float
                         ) -> Tuple[int, int]:
        # ─────────────────────────────────────────────────────────
        # Schema mirrors the time-lapse Polarity_Summary_1st_Normalization.csv
        # so the downstream Visualization panel can ingest Fixed-Cell and
        # Live-Cell outputs uniformly.
        #
        # Per-channel reference convention (CRITICAL):
        #   R_1st_norm_percent  =  V1_cell / REFERENCE_m1.V1 * 100
        #   R2_1st_norm_percent =  V2_cell / REFERENCE_m2.V2 * 100
        # i.e. each multipole order is normalised against the synthetic
        # reference of the *same* order.
        # ─────────────────────────────────────────────────────────
        first_rows: list = []     # 1st-normalisation summary  (always written)
        norm_rows:  list = []     # per-cell normalised summary (gated by norm_mode)
        angle_cols: Dict[str, np.ndarray] = {}
        ok = fail = 0
        total = len(tiffs)

        for i, fp in enumerate(tiffs):
            if self._abort:
                break
            self._prog(progress_base + (i / max(total, 1)) * progress_share * 0.95)
            fname = os.path.basename(fp)

            try:
                img = _load_image(fp)
                res = _analyse_one_fixed(img, angle_bin, norm_method)
                if res is None:
                    self._log(f"    [skip] {fname}  — empty mask", _COL_DIM)
                    fail += 1
                    continue

                area      = res["area"]
                total_int = res["total_intensity"]
                mean_int  = (total_int / area) if area else float("nan")

                R1_pct_1st = self._safe_pct(res["V1"], V1_ref)   # vs REFERENCE_m1.V1
                R2_pct_1st = self._safe_pct(res["V2"], V2_ref)   # vs REFERENCE_m2.V2

                first_rows.append({
                    "File_Name"             : fname,
                    "R_1st_norm"            : round(res["V1"], 6),
                    "R2_1st_norm"           : round(res["V2"], 6),
                    "R_1st_norm_percent"    : round(R1_pct_1st, 4),
                    "R2_1st_norm_percent"   : round(R2_pct_1st, 4),
                    "T_angle"               : round(res["T1"], 3),
                    "T2_angle"              : round(res["T2"], 3),
                    "Total_Intensity"       : round(total_int, 2),
                    "Cell_Area"             : int(area),
                    "Mean_Intensity"        : round(mean_int, 4),
                    "Is_Reference"          : False,
                })

                # Per-cell normalised summary (unchanged schema — user confirmed OK)
                R1_pct = self._safe_pct(res["R1"], R1_ref)
                R2_pct = self._safe_pct(res["R2"], R2_ref)
                norm_rows.append({
                    "File_Name"       : fname,
                    "R1_percent"      : round(R1_pct, 4),
                    "R2_percent"      : round(R2_pct, 4),
                    "T1_angle"        : round(res["T1"], 2),
                    "Area"            : int(area),
                    "Total_Intensity" : round(total_int, 2),
                })

                angle_cols[fname] = res["avgs"]
                ok += 1

            except Exception as e:
                fail += 1
                self._log(f"    ✗ {fname}: {e}", _COL_WARN)

            gc.collect()

        if ok == 0:
            return 0, fail

        # ── Append synthetic-reference rows  ─────────────────────────
        # These rows are the denominators themselves; their *_percent
        # values are 100 % by construction (V_ref / V_ref = 1).
        for ref_name, ref_res in [("REFERENCE_m1", ref_m1), ("REFERENCE_m2", ref_m2)]:
            ref_area      = ref_res["area"]
            ref_total_int = ref_res["total_intensity"]
            ref_mean_int  = (ref_total_int / ref_area) if ref_area else float("nan")

            first_rows.append({
                "File_Name"             : ref_name,
                "R_1st_norm"            : round(ref_res["V1"], 6),
                "R2_1st_norm"           : round(ref_res["V2"], 6),
                "R_1st_norm_percent"    : round(self._safe_pct(ref_res["V1"], V1_ref), 4),
                "R2_1st_norm_percent"   : round(self._safe_pct(ref_res["V2"], V2_ref), 4),
                "T_angle"               : round(ref_res["T1"], 3),
                "T2_angle"              : round(ref_res["T2"], 3),
                "Total_Intensity"       : round(ref_total_int, 2),
                "Cell_Area"             : int(ref_area),
                "Mean_Intensity"        : round(ref_mean_int, 4),
                "Is_Reference"          : True,
            })
            norm_rows.append({
                "File_Name"       : ref_name,
                "R1_percent"      : round(self._safe_pct(ref_res["R1"], R1_ref), 4),
                "R2_percent"      : round(self._safe_pct(ref_res["R2"], R2_ref), 4),
                "T1_angle"        : round(ref_res["T1"], 2),
                "Area"            : int(ref_area),
                "Total_Intensity" : round(ref_total_int, 2),
            })
            angle_cols[ref_name] = ref_res["avgs"]

        # ── Save per-channel outputs  ────────────────────────────────
        # Output rule:
        #   Without normalization → Angle_vs_Avg_Intensity.csv
        #                           + Polarity_Summary_1st_Normalization.csv
        #   With / Both           → above
        #                           + Polarity_Summary_normalized.csv
        angles_deg = np.arange(0.0, 360.0, angle_bin)
        self._save_angle_csv(angle_cols, angles_deg, out_subfolder,
                             "Angle_vs_Avg_Intensity.csv")
        self._save_csv(first_rows, out_subfolder,
                       "Polarity_Summary_1st_Normalization.csv")
        if norm_mode in ("with", "both"):
            self._save_csv(norm_rows, out_subfolder, "Polarity_Summary_normalized.csv")

        return ok, fail

    # ─────────────────────────────────────────────────────────
    def _save_csv(self, rows: list, folder: str, name: str):
        if not rows:
            return
        # v0.1.4: add user-facing alias columns (Polarity_Score, R1, ...)
        # before writing.  No-op if the table has no recognised source
        # columns, so this is safe to call on any rows passed through here.
        _add_polarity_aliases(rows)
        try:
            with open(os.path.join(folder, name), "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
            self._log(f"    💾 {name}  ({len(rows)} rows)")
        except Exception as e:
            self._log(f"    ⚠ Could not save {name}: {e}", _COL_WARN)

    def _save_angle_csv(self, cols: Dict[str, np.ndarray],
                        angles: np.ndarray, folder: str, name: str):
        try:
            with open(os.path.join(folder, name), "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["Angle_deg"] + list(cols.keys()))
                for i, a in enumerate(angles):
                    w.writerow([round(float(a), 2)] + [
                        round(float(v[i]), 4) if i < len(v) else ""
                        for v in cols.values()])
            self._log(f"    💾 {name}")
        except Exception as e:
            self._log(f"    ⚠ Could not save {name}: {e}", _COL_WARN)


# ══════════════════════════════════════════════════════════════
#  LIVE CELL WORKER  (v4.3.3 algorithm, with channel iteration)
# ══════════════════════════════════════════════════════════════

class LiveCellWorker(QThread):
    progress = pyqtSignal(int)
    log      = pyqtSignal(str, str)
    finished = pyqtSignal(bool, str)

    def __init__(self, params: dict):
        super().__init__()
        self.params = params
        self._abort = False

    def abort(self):
        self._abort = True

    def _log(self, msg: str, col: str = _COL_INFO):
        self.log.emit(msg, col)

    def _prog(self, v: int):
        self.progress.emit(int(v))

    @staticmethod
    def _tiffs(folder: str) -> List[str]:
        return sorted(
            glob.glob(os.path.join(folder, "*.tiff")) +
            glob.glob(os.path.join(folder, "*.tif"))
        )

    # ─────────────────────────────────────────────────────────
    def run(self):
        if not _ALL_OK:
            msg = "Missing packages: numpy, pandas"
            self._log(f"✗ {msg}", _COL_WARN)
            self.finished.emit(False, msg)
            return

        try:
            import pandas as pd
        except ImportError:
            self.finished.emit(False, "pandas not found — pip install pandas")
            return

        p               = self.params
        in_folder       = p["in_folder"]
        out_folder      = p["out_folder"]
        angle_bin       = float(p.get("angle_bin", 6.0))
        norm_method     = p.get("norm_method", "intensity_range")
        max_harmonic    = int(p.get("max_harmonic", 3))
        axis_mode       = p.get("axis_mode", "polarity")
        user_axis       = float(p.get("user_axis", 0.0))
        axis_folder     = p.get("axis_folder", "")
        hemi_hw         = float(p.get("hemi_hw", 90.0))
        ch_settings     = p.get("channel_settings", {})
        layer           = p.get("layer", "")
        requested_ch    = list(p.get("channels", []) or [])

        os.makedirs(out_folder, exist_ok=True)

        self._log("══ Live Cell Polarity Calculation (v4.3.3) ══")
        self._log(f"  Input    : {in_folder}")
        self._log(f"  Output   : {out_folder}")
        self._log(f"  Method   : {norm_method}   bin: {angle_bin}°   harmonics: {max_harmonic}")
        self._log(f"  Axis     : {axis_mode}")

        # ── Channel discovery (same logic as Fixed Cell) ─────────────
        channel_dirs, missing = _discover_channel_dirs(in_folder, requested_ch)
        if missing:
            self._log("  ⚠  Requested channel(s) not found: " + ", ".join(missing), _COL_WARN)
        if not channel_dirs:
            self.finished.emit(False, "No TIFFs and no channel sub-folders found in input.")
            return

        flat_mode = (len(channel_dirs) == 1 and channel_dirs[0][0] == "")
        if flat_mode:
            self._log("  Channels : (flat folder — single channel run)")
        else:
            names = [n for n, _ in channel_dirs]
            self._log("  Channels : " + ", ".join(names))

        self._prog(2)

        n_ch = len(channel_dirs)
        ch_progress_share = 95.0 / n_ch
        total_cells = 0

        for ci, (ch_name, ch_path) in enumerate(channel_dirs):
            if self._abort:
                self._log("⛔  Aborted.", _COL_WARN)
                break

            ch_label = ch_name if ch_name else "(flat)"
            self._log(f"  ── Channel: {ch_label} ──", "#00C9A7")
            ch_out = out_folder if flat_mode else os.path.join(out_folder, ch_name)
            os.makedirs(ch_out, exist_ok=True)

            try:
                n_proc = self._process_channel_live(
                    pd              = pd,
                    in_folder       = ch_path,
                    out_folder      = ch_out,
                    angle_bin       = angle_bin,
                    norm_method     = norm_method,
                    max_harmonic    = max_harmonic,
                    axis_mode       = axis_mode,
                    user_axis       = user_axis,
                    axis_folder     = axis_folder,
                    hemi_hw         = hemi_hw,
                    ch_settings     = ch_settings,
                    layer           = layer or ch_name,
                    progress_base   = 5 + ci * ch_progress_share,
                    progress_share  = ch_progress_share,
                )
                total_cells += n_proc
            except Exception as e:
                self._log(f"  ✗ Channel '{ch_label}' failed: {e}", _COL_WARN)

        if self._abort:
            self.finished.emit(False, "Aborted by user.")
            return

        self._prog(100)
        ch_summary = "1 folder" if flat_mode else f"{n_ch} channel(s)"
        summary = f"✓  Done — {total_cells} cell(s)   ·  {ch_summary}   →  {out_folder}"
        self._log(summary, _COL_INFO)
        self.finished.emit(True, summary)

    # ─────────────────────────────────────────────────────────
    #  Per-channel processing  (v4.3.3 algorithm — preserved)
    # ─────────────────────────────────────────────────────────
    def _process_channel_live(self, *, pd, in_folder: str, out_folder: str,
                              angle_bin: float, norm_method: str,
                              max_harmonic: int, axis_mode: str,
                              user_axis: float, axis_folder: str,
                              hemi_hw: float, ch_settings: dict, layer: str,
                              progress_base: float, progress_share: float
                              ) -> int:
        # Pre-compute channel axes for axis_mode=channel
        ch_axes: Dict[str, float] = {}
        if axis_mode == "channel":
            if axis_folder and os.path.isdir(axis_folder):
                ch_tiffs = self._tiffs(axis_folder)
                self._log(f"    Axis folder: {len(ch_tiffs)} files")
                for fp in ch_tiffs:
                    try:
                        img  = _load_image(fp)
                        mask = _cell_mask(img)
                        if not np.any(mask):
                            continue
                        _, avgs, _ = _wedge_profiles(img, mask, angle_bin)
                        ang = np.arange(0.0, 360.0, angle_bin)
                        stem = re.sub(r'_circle$', '',
                                      os.path.splitext(os.path.basename(fp))[0],
                                      flags=re.IGNORECASE)
                        ch_axes[stem] = _optimal_axis(avgs, ang, angle_bin)
                    except Exception as e:
                        self._log(f"    axis err {os.path.basename(fp)}: {e}", _COL_WARN)
            else:
                self._log("    ⚠  Axis folder missing → falling back to Polarity T1.", _COL_WARN)
                axis_mode = "polarity"

        tiffs = [fp for fp in self._tiffs(in_folder)
                 if "_mask" not in os.path.basename(fp).lower()]
        if not tiffs:
            self._log("    (no TIFFs)", _COL_WARN)
            return 0
        self._log(f"    {len(tiffs)} image file(s)")

        try:
            sample_img = _load_image(tiffs[0])
            nz = sample_img[sample_img > 0]
            high_val    = 255 if (nz.size and nz.max() <= 255) else 65535
            sample_dtype = sample_img.dtype
        except Exception:
            high_val, sample_dtype = 65535, np.uint16

        raw_thresholds: Dict[str, float] = {}
        settings = ch_settings if ch_settings else {}
        remove_min = settings.get("remove_min", False)
        threshold  = settings.get("threshold", None)

        if remove_min and isinstance(threshold, str) and \
                threshold.strip().lower() in ("auto_mirror", "mirror_mode"):
            self._log("    Computing per-cell auto_mirror thresholds …")
            for fp in tiffs:
                try:
                    img  = _load_image(fp)
                    stem = _extract_stem(os.path.basename(fp), layer)
                    raw_thresholds[stem] = _auto_threshold_mirror(img)
                except Exception:
                    pass
            self._log(f"    ✓ Thresholds cached for {len(raw_thresholds)} cells.")

        angles_deg  = np.arange(0.0, 360.0, angle_bin, dtype=float)
        angles_rad  = np.deg2rad(angles_deg)
        dtheta      = np.deg2rad(angle_bin)
        local_grid  = np.arange(0.0, 2.0 * hemi_hw + 1e-9, angle_bin)

        all_imgs, all_masks, all_names = [], [], []
        sum_dict: Dict[str, np.ndarray]  = {}
        avg_dict: Dict[str, np.ndarray]  = {}
        t1_dict:  Dict[str, float]       = {}
        first_rows: List[dict]           = []
        total = len(tiffs)

        for i, fp in enumerate(tiffs):
            if self._abort:
                break
            self._prog(progress_base + (i / total) * progress_share * 0.5)
            fname = os.path.basename(fp)
            stem  = _extract_stem(fname, layer)
            tp    = _extract_timepoint(fname)

            try:
                img  = _load_image(fp)
                mask = _cell_mask(img).astype(bool)
                if not np.any(mask):
                    continue

                _, avgs, sums = _wedge_profiles(img, mask, angle_bin)
                V1, T1 = _multipole_raw(avgs, angles_rad, 1, dtheta)
                V2, T2 = _multipole_raw(avgs, angles_rad, 2, dtheta) if max_harmonic >= 2 else (np.nan, np.nan)
                V3, T3 = _multipole_raw(avgs, angles_rad, 3, dtheta) if max_harmonic >= 3 else (np.nan, np.nan)

                sum_dict[fname] = sums
                avg_dict[fname] = avgs
                t1_dict[fname]  = T1
                all_imgs.append(img)
                all_masks.append(mask)
                all_names.append(fname)

                total_int = float(img[mask].sum())
                cell_area = int(mask.sum())
                divline = _compute_divline(axis_mode, T1, user_axis, ch_axes, stem)

                first_rows.append({
                    "File_Name"        : fname,
                    "Timepoint"        : tp,
                    "R_1st_norm"       : round(V1, 6),
                    "R2_1st_norm"      : round(V2, 6) if np.isfinite(V2) else "",
                    "R3_1st_norm"      : round(V3, 6) if np.isfinite(V3) else "",
                    "T_angle"          : round(T1, 3),
                    "T2_angle"         : round(T2, 3) if np.isfinite(T2) else "",
                    "Total_Intensity"  : round(total_int, 2),
                    "Cell_Area"        : cell_area,
                    "Mean_Intensity"   : round(total_int / cell_area, 4),
                    "Axis_Angle_Used"  : round(divline, 3),
                    "Axis_Mode"        : axis_mode,
                    "Is_Reference"     : False,
                })

            except Exception as e:
                self._log(f"    ✗ {fname}: {e}", _COL_WARN)

            gc.collect()

        if self._abort or not first_rows:
            return 0

        # Synthetic references
        REF_DEFS = [
            ("REFERENCE_m1",  lambda: _ref_m1(high=high_val)),
            ("REFERENCE_m2",  lambda: _ref_m_lobes(2, high=high_val)),
            ("REFERENCE_m2A", lambda: _ref_m2A(high=high_val)),
            ("REFERENCE_m3",  lambda: _ref_m_lobes(3, high=high_val)),
        ]
        for ref_name, ref_fn in REF_DEFS:
            ref_img, ref_mask = ref_fn()
            ref_img  = ref_img.astype(sample_dtype)
            _, avgs, sums = _wedge_profiles(ref_img.astype(np.float32), ref_mask, angle_bin)
            V1r, T1r = _multipole_raw(avgs, angles_rad, 1, dtheta)
            V2r, T2r = _multipole_raw(avgs, angles_rad, 2, dtheta) if max_harmonic >= 2 else (np.nan, np.nan)
            V3r, T3r = _multipole_raw(avgs, angles_rad, 3, dtheta) if max_harmonic >= 3 else (np.nan, np.nan)
            sum_dict[ref_name] = sums
            avg_dict[ref_name] = avgs
            t1_dict[ref_name]  = T1r
            all_imgs.append(ref_img.astype(np.float32))
            all_masks.append(ref_mask)
            all_names.append(ref_name)
            total_ref = float(ref_img[ref_mask].sum())
            divline_r = (T1r - 90.0) % 360.0
            first_rows.append({
                "File_Name"       : ref_name,
                "Timepoint"       : "",
                "R_1st_norm"      : round(V1r, 6),
                "R2_1st_norm"     : round(V2r, 6) if np.isfinite(V2r) else "",
                "R3_1st_norm"     : round(V3r, 6) if np.isfinite(V3r) else "",
                "T_angle"         : round(T1r, 3),
                "T2_angle"        : round(T2r, 3) if np.isfinite(T2r) else "",
                "Total_Intensity" : round(total_ref, 2),
                "Cell_Area"       : int(ref_mask.sum()),
                "Mean_Intensity"  : round(total_ref / ref_mask.sum(), 4),
                "Axis_Angle_Used" : round(divline_r, 3),
                "Axis_Mode"       : "polarity",
                "Is_Reference"    : True,
            })

        first_df = pd.DataFrame(first_rows)
        for ref_col, raw_col, pct_col in [
            ("REFERENCE_m1", "R_1st_norm",  "R_1st_norm_percent"),
            ("REFERENCE_m2", "R2_1st_norm", "R2_1st_norm_percent"),
            ("REFERENCE_m3", "R3_1st_norm", "R3_1st_norm_percent"),
        ]:
            ref_val_rows = first_df.loc[first_df["File_Name"] == ref_col, raw_col].values
            if len(ref_val_rows) and ref_val_rows[0] not in ("", None) and \
                    float(ref_val_rows[0]) != 0:
                rv = float(ref_val_rows[0])
                first_df[pct_col] = first_df[raw_col].apply(
                    lambda x: round(x / rv * 100.0, 4) if x not in ("", None) else "")
            else:
                first_df[pct_col] = ""

        # v0.1.4: add user-facing alias columns (Polarity_Score, R1,
        # R1_percent, R2, R2_percent, T1_angle) as duplicates of the
        # physics-jargon source columns.  Originals are preserved for
        # backward compatibility with downstream scripts.
        _add_polarity_aliases(first_df)

        first_df.to_csv(os.path.join(out_folder, "Polarity_Summary_1st_Normalization.csv"),
                        index=False)
        self._log("    💾 Polarity_Summary_1st_Normalization.csv")

        sum_mat = np.column_stack([sum_dict[n] for n in all_names])
        avg_mat = np.column_stack([avg_dict[n] for n in all_names])

        pd.DataFrame(sum_mat, index=angles_deg, columns=all_names).to_csv(
            os.path.join(out_folder, "Step1_Angle_vs_Sum_Intensity_Original.csv"))
        pd.DataFrame(avg_mat, index=angles_deg, columns=all_names).to_csv(
            os.path.join(out_folder, "Step1_Angle_vs_Avg_Intensity_1st_Norm.csv"))
        self._log("    💾 Step1_Angle_vs_Sum/Avg_Intensity CSVs")

        # Hemisphere analysis  —  uses RING-LOCKED, per-pixel baseline subtraction
        # (recomputed via _wedge_profiles(baseline=τ)) so n_k is invariant to τ and
        # intra-ring intensity heterogeneity is correctly resolved.
        auto_thr_list, R2_L_list, R2_R_list = [], [], []
        balance_list, axis_used_list = [], []
        hemi_L_profs, hemi_R_profs = [], []

        for j, name in enumerate(all_names):
            w_avg  = avg_mat[:, j]                       # raw, un-subtracted
            is_ref = name.upper().startswith("REFERENCE_")
            img_j  = all_imgs[j]
            mask_j = all_masks[j]
            stem_j = _extract_stem(name, layer)

            baseline = _compute_pixel_baseline(
                threshold, img_j, mask_j,
                raw_thresholds, stem_j,
                remove_min, is_ref,
            )
            auto_thr_list.append(baseline)

            # Per-pixel subtraction with locked counts (rings only, gaps excluded)
            if baseline > 0.0:
                _, w_hemi, _ = _wedge_profiles(img_j, mask_j, angle_bin,
                                                baseline=baseline)
            else:
                w_hemi = w_avg

            T1_j = t1_dict.get(name, user_axis)
            if is_ref:
                divline = (T1_j - 90.0) % 360.0 if np.isfinite(T1_j) else user_axis
            else:
                divline = _compute_divline(axis_mode, T1_j, user_axis, ch_axes, stem_j)

            axis_L  = (divline + 90.0)  % 360.0
            axis_R  = (divline + 270.0) % 360.0

            R2_L = _hemi_raw_score(w_hemi, angles_deg, axis_L, hemi_hw, angle_bin)
            R2_R = _hemi_raw_score(w_hemi, angles_deg, axis_R, hemi_hw, angle_bin)
            bal  = (R2_L - R2_R) / (abs(R2_L) + abs(R2_R) + 1e-12)

            R2_L_list.append(R2_L)
            R2_R_list.append(R2_R)
            balance_list.append(bal)
            axis_used_list.append(divline)
            hemi_L_profs.append(_hemi_profile(w_avg, angles_deg, axis_L, hemi_hw, local_grid))
            hemi_R_profs.append(_hemi_profile(w_avg, angles_deg, axis_R, hemi_hw, local_grid))

        pd.DataFrame(np.vstack(hemi_L_profs).T, index=local_grid, columns=all_names).to_csv(
            os.path.join(out_folder, "Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv"))
        pd.DataFrame(np.vstack(hemi_R_profs).T, index=local_grid, columns=all_names).to_csv(
            os.path.join(out_folder, "Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv"))
        self._log("    💾 Step3_Hemisphere_Left/Right_Angle_vs_Avg_Intensity.csv")

        hemi_df = first_df[["File_Name", "Timepoint", "Total_Intensity",
                             "Cell_Area", "Mean_Intensity", "Is_Reference"]].copy()
        hemi_df["R2_L"]            = R2_L_list
        hemi_df["R2_R"]            = R2_R_list
        hemi_df["R2_balance"]      = balance_list
        hemi_df["Axis_Angle_Used"] = axis_used_list
        hemi_df["Axis_Mode"]       = [("polarity" if n.upper().startswith("REFERENCE_")
                                       else axis_mode) for n in all_names]
        hemi_df["Auto_Threshold"]  = auto_thr_list

        if "REFERENCE_m1" in all_names:
            ref_idx = all_names.index("REFERENCE_m1")
            w_ref   = avg_mat[:, ref_idx]
            div_ref = axis_used_list[ref_idx]
            axL_ref = (div_ref + 90.0)  % 360.0
            axR_ref = (div_ref + 270.0) % 360.0
            ref_half_per_row = np.full(len(all_names), np.nan)
            for i, nm in enumerate(all_names):
                if nm.upper().startswith("REFERENCE_"):
                    continue
                B = float(auto_thr_list[i]) if remove_min else 0.0
                w_r_adj = np.maximum(w_ref - B, 0.0) if B > 0 else w_ref
                rL = _hemi_raw_score(w_r_adj, angles_deg, axL_ref, hemi_hw, angle_bin)
                rR = _hemi_raw_score(w_r_adj, angles_deg, axR_ref, hemi_hw, angle_bin)
                ref_half_per_row[i] = max(rL, rR)
            hemi_df["R2_L_percent"] = np.where(
                np.isfinite(ref_half_per_row) & (ref_half_per_row != 0),
                hemi_df["R2_L"].values / ref_half_per_row * 100.0, np.nan)
            hemi_df["R2_R_percent"] = np.where(
                np.isfinite(ref_half_per_row) & (ref_half_per_row != 0),
                hemi_df["R2_R"].values / ref_half_per_row * 100.0, np.nan)
        else:
            hemi_df["R2_L_percent"] = np.nan
            hemi_df["R2_R_percent"] = np.nan

        hemi_df.to_csv(os.path.join(out_folder, "Polarity_Hemisphere_Summary.csv"), index=False)
        self._log("    💾 Polarity_Hemisphere_Summary.csv")

        # Live-Cell mode does not apply a per-cell intensity normalisation,
        # so no Polarity_Summary_<Method>_Normalization.csv is produced.
        # The two summaries we ship are:
        #   • Polarity_Summary_1st_Normalization.csv  (raw multipoles & % vs refs)
        #   • Polarity_Hemisphere_Summary.csv         (R2_L / R2_R / Auto_Threshold)

        n_cells = len([r for r in first_rows if not r["Is_Reference"]])
        return n_cells


# ══════════════════════════════════════════════════════════════
#  POLARITY PANEL  (main QWidget)  — v4.1 reorganised UI
# ══════════════════════════════════════════════════════════════

class PolarityPanel(QWidget):
    """
    Polarity Calculation panel — v4.1 (reorganised, professional layout).

    Layout (top → bottom)
    ─────────────────────
    Header              : title + subtitle + read-only mode chip
    Step ① Folders      : input + output (auto from Morphology Correction)
    Step ② Channels     : comma-separated, blank = all detected
    Step ③ Parameters   : two columns
                          ├─ Core Parameters       (Angular bin)
                          └─ Normalization Mode    (radios + method combo,
                                                   combo fades when 'Without')
    Step ④ Live extras  : (Live Cell only) — Background / Hemisphere settings
    Step ⑤ Output Files : description that updates with mode
    Run row             : Run · Abort · Open Output Folder
    Progress + log
    """

    stage_completed = pyqtSignal(str)   # emits output folder on success

    # ─────────────────────────────────────────────────────────
    def __init__(self, console=None, ctx=None, parent=None):
        super().__init__(parent)
        self._console      = console
        self._ctx          = ctx
        self._worker: Optional[QThread] = None
        self._is_live      = False
        self._auto_in_text = ""
        self._auto_out_text = ""
        self.setStyleSheet("background:transparent;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # NOTE: panel-level breadcrumb has been removed — the host renders
        # the global one already.  We keep an attribute for backward
        # compatibility with code that may reference `_breadcrumb`.
        self._breadcrumb = QWidget()
        self._breadcrumb.setVisible(False)

        # Hidden mode buttons — kept so external `mode_bridge` modules and
        # any introspection-based tooling continue to work unchanged.
        self._btn_fixed = QPushButton("Fixed Cell")
        self._btn_live  = QPushButton("Live Cell")
        self._btn_fixed.setVisible(False)
        self._btn_live.setVisible(False)

        # ── Scroll area ─────────────────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        content = QWidget()
        content.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(content)
        self._lay.setContentsMargins(30, 24, 30, 30)
        self._lay.setSpacing(16)
        self._build_ui()
        scroll.setWidget(content)
        outer.addWidget(scroll)

        if ctx is not None:
            try:
                ctx.state_changed.connect(self._on_state_changed)
                self._on_state_changed(ctx.state if hasattr(ctx, "state") else ctx)
            except Exception:
                pass

    # ─────────────────────────────────────────────────────────
    #  UI construction
    # ─────────────────────────────────────────────────────────
    def _build_ui(self):
        L = self._lay

        # ════════════════════════════════════════════════════════════
        #  HEADER  — single concise subtitle.  Page name comes from the
        #  host topbar.  The "Compute …" italic description and the
        #  "● Fixed Cell / ● Live Cell" mode chip were both removed:
        #  the former duplicated text shown immediately below, the
        #  latter duplicated the read-only mode set on the I/O tab.
        # ════════════════════════════════════════════════════════════
        # === CellPolariS single-header patch v1 ===
        # Mode chip kept as a HIDDEN attribute so ``_set_mode()`` keeps
        # working (it still calls ``self._chip_mode.setText / setStyleSheet``).
        self._chip_mode = _mode_chip("● Fixed Cell", _COL_FIXED)
        self._chip_mode.setVisible(False)

        # ── Step 5: shared status card ───────────────────────────────────
        # Wrapped in an "ACCESS FOLDER (optional)" collapsible — same
        # pattern as Setup / Segmentation / Morphology.  Collapsed by
        # default so the workflow steps sit at the top of the page.
        self._panel_status_card = PanelStatusCard(
            stage_label="Polarity Calculation",
            subtitle="Compute per-cell polarity and per-channel analysis CSVs.",
            input_label="CIRCULAR",
            output_label="POLARITY CSV",
        )
        self._access_folder_section = CollapsibleCard(
            title="ACCESS FOLDER (optional)",
            body=self._panel_status_card,
            right_hint="Show / hide circular & polarity-CSV paths",
            start_expanded=False,
        )
        L.addWidget(self._access_folder_section)

        # ════════════════════════════════════════════════════════════
        #  Prerequisite warning  (hidden by default)
        # ════════════════════════════════════════════════════════════
        self._prereq_banner = QLabel()
        self._prereq_banner.setWordWrap(True)
        self._prereq_banner.setVisible(False)
        self._prereq_banner.setStyleSheet(
            "color:#E8C97A;background:#2A1F08;"
            "border:1.5px solid #8A6010;border-radius:8px;"
            "padding:9px 14px;font-size:12px;")
        L.addWidget(self._prereq_banner)

        # ════════════════════════════════════════════════════════════
        #  Step ① — Load Corrected Image Folder
        #  (was "Folders").  Renamed for clarity — the input is the
        #  output of the Morphology Correction step.  The actual path
        #  inputs auto-populate from Morphology and are therefore
        #  hidden behind a "Manual override" disclosure.
        # ════════════════════════════════════════════════════════════
        dir_card = _Card()
        dir_card.inner().addWidget(_step_sec(1, "Load Corrected Image Folder"))
        dir_card.inner().addWidget(_hint(
            "Auto-linked from Morphology Correction.  "
            "Output paths feed directly into the Visualization tab."))

        self._row_in = _PathRow("Input folder",
                                 "Circular-transform TIFFs / channel sub-folders")
        self._row_in.btn.clicked.connect(lambda: self._browse(self._row_in.entry))
        self._row_in.entry.editingFinished.connect(self._refresh_detected_channels)

        self._row_out = _PathRow("Output folder",
                                  "Per-channel result CSVs will be saved here")
        self._row_out.btn.clicked.connect(lambda: self._browse(self._row_out.entry))

        _paths_body = QWidget()
        _paths_body.setStyleSheet("background:transparent;")
        _paths_lay = QVBoxLayout(_paths_body)
        _paths_lay.setContentsMargins(0, 0, 0, 0)
        _paths_lay.setSpacing(8)
        _paths_lay.addWidget(self._row_in)
        _paths_lay.addWidget(self._row_out)

        self._paths_section = CollapsibleCard(
            title="MANUAL OVERRIDE (optional)",
            body=_paths_body,
            right_hint="Auto-linked from Morphology Correction",
            start_expanded=False,
        )
        dir_card.inner().addWidget(self._paths_section)

        L.addWidget(dir_card)

        # ════════════════════════════════════════════════════════════
        #  Row B  —  Step 2 | Step 3
        #     Step 2 — Insert Channels for Calculation (was "Channels")
        #     Step 3 — Angular Bin                    (was "Core Parameters")
        # ════════════════════════════════════════════════════════════
        ch_card = _Card()
        ch_card.inner().addWidget(_step_sec(2, "Insert Channels for Calculation"))
        ch_card.inner().addWidget(_hint(
            "Blank = all detected channels.  Or list a subset: Tubulin, Actin, CDC42."))

        self._entry_channels = QLineEdit()
        self._entry_channels.setPlaceholderText(
            "Comma-separated channel names  (blank = all detected channels)")
        ch_card.inner().addWidget(self._entry_channels)

        self._lbl_channel_info = _hint(
            "Detected channels will appear here once the input folder is set.")
        ch_card.inner().addWidget(self._lbl_channel_info)
        ch_card.inner().addStretch()

        core_card = _Card()
        core_card.inner().addWidget(_step_sec(3, "Angular Bin"))
        core_card.inner().addWidget(_hint(
            "Wedge width for the per-cell intensity profile.  "
            "6° → 60 angles per cell (publication-grade)."))

        core_grid = QGridLayout()
        core_grid.setSpacing(10)
        core_grid.addWidget(_field("Angular bin (°):"), 0, 0)
        self._spin_bin = QSpinBox()
        self._spin_bin.setRange(1, 30)
        self._spin_bin.setValue(6)
        self._spin_bin.setFixedWidth(80)
        self._spin_bin.setToolTip(
            "Width of each angular wedge.  Smaller bin = finer angular "
            "resolution but noisier per-cell averages.")
        core_grid.addWidget(self._spin_bin, 0, 1)
        core_grid.setColumnStretch(2, 1)
        core_card.inner().addLayout(core_grid)
        core_card.inner().addStretch()

        row_23 = QHBoxLayout()
        row_23.setSpacing(16)
        row_23.addWidget(ch_card,   1)
        row_23.addWidget(core_card, 1)
        L.addLayout(row_23)

        # ════════════════════════════════════════════════════════════
        #  Row C  —  Step 4 (Fixed) :  Normalization Mode   (left, half)
        #            Step 4 (Live)  :  Background           (left, half)
        #            Step 5 (Live)  :  Hemisphere Axis      (right, half)
        # ════════════════════════════════════════════════════════════

        # ── Normalization card (Fixed Cell only) ─────────────────────
        # Renamed: "Normalization Mode" → "Choose Normalization Mode".
        # The light-letter "Without — … / With — … / Both — …" block was
        # removed at the user's request; each radio button is now
        # self-describing.
        norm_card = _Card()
        norm_card.inner().addWidget(_step_sec(4, "Choose Normalization Mode"))

        rb_row = QVBoxLayout()
        rb_row.setSpacing(6)
        self._rb_norm_without = QRadioButton("Without Intensity Normalization")
        self._rb_norm_with    = QRadioButton("With Intensity Normalization")
        self._rb_norm_both    = QRadioButton("Both")
        self._rb_norm_without.setChecked(True)
        self._norm_grp = QButtonGroup(self)
        for rb in (self._rb_norm_without, self._rb_norm_with, self._rb_norm_both):
            self._norm_grp.addButton(rb)
            rb_row.addWidget(rb)
        norm_card.inner().addLayout(rb_row)

        # Method dropdown — disabled when Without is chosen
        method_row = QHBoxLayout()
        method_row.setSpacing(10)
        self._lbl_method = _field("Method:")
        method_row.addWidget(self._lbl_method)
        self._cmb_norm = QComboBox()
        self._cmb_norm.addItems([
            "intensity_range  (max − min)",
            "z_score  (÷ std dev)",
            "percentile  (98th − 2nd pct)",
        ])
        self._cmb_norm.setMinimumWidth(240)
        self._cmb_norm.setToolTip(
            "Per-cell denominator for polarity normalisation.\n"
            "intensity_range is the most interpretable for publication.")
        _enforce_combo_popup_style(self._cmb_norm)
        method_row.addWidget(self._cmb_norm, 1)
        norm_card.inner().addLayout(method_row)
        norm_card.inner().addStretch()

        for rb in (self._rb_norm_without, self._rb_norm_with, self._rb_norm_both):
            rb.toggled.connect(self._on_norm_mode_toggle)
        self._on_norm_mode_toggle()  # initial state

        # Host widget: Normalization card on the left, empty stretch on the
        # right so the card occupies the same half-width slot as in Live mode.
        self._fixed_row_host = QWidget()
        self._fixed_row_host.setStyleSheet("background:transparent;")
        _frl = QHBoxLayout(self._fixed_row_host)
        _frl.setContentsMargins(0, 0, 0, 0)
        _frl.setSpacing(16)
        _frl.addWidget(norm_card, 1)
        _frl.addStretch(1)
        self._norm_card = norm_card                            # kept for legacy refs
        L.addWidget(self._fixed_row_host)

        # Live-Cell row: Background (step 4) | Hemisphere Axis (step 5)
        self._fixed_section = self._build_fixed_section()      # back-compat stub
        self._live_section  = self._build_live_section()       # 2-column QHBox
        self._live_section.setVisible(False)                   # hidden by default
        L.addWidget(self._live_section)

        # `_stack` kept as a hidden placeholder for any external code that
        # still references it (mode_bridge etc.).  No layout impact.
        self._stack = QStackedWidget()
        self._stack.setVisible(False)
        self._stack.setMaximumHeight(0)

        # ════════════════════════════════════════════════════════════
        #  Output Files preview (NOT a numbered step — it's a preview
        #  of what the user will receive, with per-file SAVED/SKIPPED
        #  status that reacts to the chosen normalisation mode).
        #
        #  Wrapped in a collapsible so the page stays compact; the
        #  user can click to expand when they want to inspect the
        #  exact CSV layout.
        # ════════════════════════════════════════════════════════════
        self._out_preview = _OutputPreview()
        self._output_files_section = CollapsibleCard(
            title="OUTPUT FILES (click to preview)",
            body=self._out_preview,
            right_hint="Show / hide CSV file list",
            start_expanded=False,
        )
        L.addWidget(self._output_files_section)

        # `_out_card` / `_out_hint` are kept as hidden compatibility
        # placeholders so external code referring to them does not break.
        self._out_card = QFrame()
        self._out_card.setVisible(False)
        self._out_card.setMaximumHeight(0)
        self._out_hint = QLabel("")
        self._out_hint.setVisible(False)

        # ════════════════════════════════════════════════════════════
        #  Bottom action bar — single tight row
        #  [Run] [Abort]   [status chips]   [progress bar]   [Open Folder]
        # ════════════════════════════════════════════════════════════
        bottom_card = _Card()
        bb = QHBoxLayout()
        bb.setSpacing(10)

        self._btn_run   = _PriBtn("▶   Calculate Polarity")
        self._btn_abort = _WarnBtn("⏹  Abort")
        self._btn_abort.setEnabled(False)
        self._btn_run.clicked.connect(self._run)
        self._btn_abort.clicked.connect(self._abort)
        bb.addWidget(self._btn_run)
        bb.addWidget(self._btn_abort)

        bb.addSpacing(16)

        # Inline status chips — sit between buttons and progress bar
        self._chip_cells = QLabel()
        self._chip_time  = QLabel()
        for chip in (self._chip_cells, self._chip_time):
            chip.setVisible(False)
            chip.setStyleSheet(
                "color:#00C9A7;background:#00C9A722;border:1px solid #00C9A755;"
                "border-radius:8px;padding:3px 10px;font-size:11px;font-weight:600;")
            bb.addWidget(chip)

        bb.addStretch(1)

        self._prog_bar = QProgressBar()
        self._prog_bar.setValue(0)
        self._prog_bar.setFixedWidth(280)
        self._prog_bar.setFixedHeight(14)
        bb.addWidget(self._prog_bar)

        bb.addSpacing(12)

        self._btn_open_out = QPushButton("Open Output Folder")
        self._btn_open_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_open_out.setFixedHeight(36)
        self._btn_open_out.setStyleSheet(
            "QPushButton{background:transparent;color:#7ECFA0;"
            "border:1px solid #2A3A4A;border-radius:7px;"
            "padding:6px 16px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{color:#00C9A7;border-color:#00C9A7;}"
            "QPushButton:disabled{color:#2A3A4A;border-color:#1A2A3A;}")
        self._btn_open_out.setEnabled(False)
        self._btn_open_out.clicked.connect(self._open_output_folder)
        bb.addWidget(self._btn_open_out)

        bottom_card.inner().addLayout(bb)
        L.addWidget(bottom_card)

        # ── Session log ─────────────────────────────────────────────
        log_card = _Card()
        log_hdr = QHBoxLayout()
        log_hdr.addWidget(_sec("Session Log"))
        log_hdr.addStretch()

        copy_btn = QPushButton("Copy")
        copy_btn.setFixedWidth(56)
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setStyleSheet(
            "QPushButton{background:transparent;color:#3A5060;"
            "border:1px solid #2A3A4A;border-radius:5px;"
            "padding:2px 8px;font-size:11px;}"
            "QPushButton:hover{color:#00C9A7;border-color:#00C9A7;}")
        copy_btn.clicked.connect(
            lambda: QApplication.clipboard().setText(self._log_txt.toPlainText()))

        clr_btn = QPushButton("Clear")
        clr_btn.setFixedWidth(56)
        clr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clr_btn.setStyleSheet(
            "QPushButton{background:transparent;color:#3A5060;"
            "border:1px solid #2A3A4A;border-radius:5px;"
            "padding:2px 8px;font-size:11px;}"
            "QPushButton:hover{color:#FF6B6B;border-color:#FF6B6B;}")
        clr_btn.clicked.connect(lambda: self._log_txt.clear())

        log_hdr.addWidget(copy_btn)
        log_hdr.addWidget(clr_btn)
        log_card.inner().addLayout(log_hdr)

        self._log_txt = QTextEdit()
        self._log_txt.setReadOnly(True)
        self._log_txt.setFixedHeight(220)
        log_card.inner().addWidget(self._log_txt)
        L.addWidget(log_card)
        L.addStretch()

        # Initialise to Fixed Cell mode
        self._set_mode(False)

    # ─────────────────────────────────────────────────────────
    #  Fixed Cell extras section (intentionally empty —
    #  Normalization Mode now lives in Step ③)
    # ─────────────────────────────────────────────────────────
    def _build_fixed_section(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        # An empty placeholder.  All Fixed-Cell options are surfaced in
        # Step ③ above; this keeps the QStackedWidget API consistent.
        QVBoxLayout(w).setContentsMargins(0, 0, 0, 0)
        return w

    # ─────────────────────────────────────────────────────────
    #  Live Cell extras section
    #  Step 4 — Background  (Live Cell)
    #  Step 5 — Hemisphere Axis  (Live Cell)
    #  (Advanced parameters — max harmonic & hemi half-width — are now
    #  silent internal defaults: 3 and 90°. The widgets still exist as
    #  hidden compatibility placeholders so _run() can read their values.)
    # ─────────────────────────────────────────────────────────
    def _build_live_section(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        lay = QHBoxLayout(w)                  # ◄ horizontal — Step 4 | Step 5
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        # ════════════════════════════════════════════════════════
        #  Step 4 — Remove Background Intensity  (Live Cell)   — left column
        #  (was "Background (Live Cell)")
        # ════════════════════════════════════════════════════════
        bg_card = _Card()
        bg_card.inner().addWidget(_step_sec(4, "Remove Background Intensity", _COL_LIVE))
        bg_card.inner().addWidget(_hint(
            "Per-cell background threshold (auto_mirror): "
            "threshold = 2×peak − start, then I_corrected = max(I − threshold, 0).  "
            "Per-wedge pixel count stays invariant to subtraction."))

        lr = QHBoxLayout()
        lr.addWidget(_field("Channel / Layer name:"))
        self._edit_layer = QLineEdit()
        self._edit_layer.setPlaceholderText("e.g. Actin, MemGlow, DAPI …")
        self._edit_layer.setFixedWidth(220)
        self._edit_layer.setToolTip(
            "Name of the analysis channel.  Must match the layer tag in the "
            "circular-transform filenames (e.g. Actin in *_Actin_circular.tif*).")
        lr.addWidget(self._edit_layer)
        lr.addStretch()
        bg_card.inner().addLayout(lr)

        bg_card.inner().addWidget(_div())
        self._ch_intensity_row = _ChannelIntensityRow("Analysis")
        bg_card.inner().addWidget(self._ch_intensity_row)
        bg_card.inner().addStretch()
        lay.addWidget(bg_card, 1)

        # ── Hidden Advanced placeholder ───────────────────────────
        # max_harmonic and hemisphere half-width are silent internal
        # defaults (3 and 90°).  The spin boxes still exist so _run()
        # can read their values; the host widget is zero-height/hidden.
        self._spin_harmonic = QSpinBox()
        self._spin_harmonic.setRange(1, 5)
        self._spin_harmonic.setValue(3)

        self._spin_hemi_hw = QDoubleSpinBox()
        self._spin_hemi_hw.setRange(30.0, 180.0)
        self._spin_hemi_hw.setValue(90.0)
        self._spin_hemi_hw.setSingleStep(5.0)

        self._adv_card_hidden = QWidget()
        self._adv_card_hidden.setVisible(False)
        self._adv_card_hidden.setMaximumHeight(0)
        self._adv_card_hidden.setMaximumWidth(0)
        _adv_layout = QVBoxLayout(self._adv_card_hidden)
        _adv_layout.setContentsMargins(0, 0, 0, 0)
        _adv_layout.addWidget(self._spin_harmonic)
        _adv_layout.addWidget(self._spin_hemi_hw)
        # Attach as child of bg_card so it lives in the widget tree
        # without consuming any layout space.
        self._adv_card_hidden.setParent(bg_card)

        # ════════════════════════════════════════════════════════
        #  Step 5 — Choose Hemisphere Axis  (Live Cell)   — right column
        #  (was "Hemisphere Axis (Live Cell)").  Light-letter
        #  definitions and radio labels were renamed per user spec:
        #    • Fixed angle              — user-defined angle to divide
        #    • Polarity angle           — axis perpendicular to the
        #                                 polarity (dipole) angle
        #    • Reference channel position — axis from a reference
        #                                 channel (e.g. max DAPI
        #                                 position within the cell)
        # ════════════════════════════════════════════════════════
        axis_card = _Card()
        axis_card.inner().addWidget(_step_sec(5, "Choose Hemisphere Axis", _COL_LIVE))
        axis_card.inner().addWidget(_hint(
            "The axis divides each cell into Left and Right hemispheres.\n"
            "Fixed angle  — user-defined angle to divide.\n"
            "Polarity angle  — axis perpendicular to the polarity angle.\n"
            "Reference channel position  — axis from a reference channel "
            "(e.g. max DAPI position within the cell)."))

        self._rb_axis_fixed = QRadioButton("Fixed angle")
        self._rb_axis_pol   = QRadioButton("Polarity angle")
        self._rb_axis_ch    = QRadioButton("Reference channel position")
        self._rb_axis_pol.setChecked(True)

        self._axis_grp = QButtonGroup(self)
        for rb in (self._rb_axis_fixed, self._rb_axis_pol, self._rb_axis_ch):
            self._axis_grp.addButton(rb)
            axis_card.inner().addWidget(rb)

        # Fixed-angle conditional row
        self._fixed_row = QWidget()
        self._fixed_row.setStyleSheet("background:transparent;")
        fr = QHBoxLayout(self._fixed_row)
        fr.setContentsMargins(28, 0, 0, 0)
        fr.addWidget(_field("Dividing-line angle (°):"))
        self._spin_user_axis = QDoubleSpinBox()
        self._spin_user_axis.setRange(0.0, 359.9)
        self._spin_user_axis.setValue(0.0)
        self._spin_user_axis.setSingleStep(1.0)
        self._spin_user_axis.setFixedWidth(100)
        fr.addWidget(self._spin_user_axis)
        fr.addSpacing(10)
        fr.addWidget(_hint("L centred at axis + 90°, R at axis + 270°"))
        fr.addStretch()
        self._fixed_row.setVisible(False)
        axis_card.inner().addWidget(self._fixed_row)

        # Channel-folder conditional row
        self._ch_axis_row = QWidget()
        self._ch_axis_row.setStyleSheet("background:transparent;")
        cr = QVBoxLayout(self._ch_axis_row)
        cr.setContentsMargins(28, 0, 0, 0)
        cr.setSpacing(4)
        self._row_axis = _PathRow(
            "Axis channel folder",
            "e.g. …/Transformed_Circular/DAPI/")
        self._row_axis.btn.clicked.connect(lambda: self._browse(self._row_axis.entry))
        cr.addWidget(self._row_axis)
        cr.addWidget(_hint(
            "Folder containing circular-transform TIFFs for the reference channel."))
        self._ch_axis_row.setVisible(False)
        axis_card.inner().addWidget(self._ch_axis_row)
        axis_card.inner().addStretch()

        self._rb_axis_fixed.toggled.connect(lambda c: self._fixed_row.setVisible(c))
        self._rb_axis_ch.toggled.connect(lambda c: self._ch_axis_row.setVisible(c))

        lay.addWidget(axis_card, 1)
        return w

    # ─────────────────────────────────────────────────────────
    #  Mode switching  (driven by the I/O tab via ctx)
    # ─────────────────────────────────────────────────────────
    def _set_mode(self, live: bool):
        self._is_live = live
        # Toggle the row-C hosts:
        #   Live  →  Background | Hemisphere Axis   (live_section)
        #   Fixed →  Normalization Mode             (fixed_row_host)
        self._live_section.setVisible(live)
        if hasattr(self, "_fixed_row_host"):
            self._fixed_row_host.setVisible(not live)
        # Force "Without" while in Live mode so the (hidden) Normalization
        # widgets contribute no surprises downstream.
        if live and hasattr(self, "_rb_norm_without"):
            self._rb_norm_without.setChecked(True)
        # Keep _stack consistent for any external code that reads it
        try:
            self._stack.setCurrentIndex(1 if live else 0)
        except Exception:
            pass

        # Update the read-only chip
        if live:
            self._chip_mode.setText("● Live Cell")
            self._chip_mode.setStyleSheet(
                f"color:{_COL_LIVE};background:{_COL_LIVE}15;"
                f"border:1px solid {_COL_LIVE}55;border-radius:14px;"
                "padding:5px 14px;font-size:12px;font-weight:600;letter-spacing:0.5px;")
        else:
            self._chip_mode.setText("● Fixed Cell")
            self._chip_mode.setStyleSheet(
                f"color:{_COL_FIXED};background:{_COL_FIXED}15;"
                f"border:1px solid {_COL_FIXED}55;border-radius:14px;"
                "padding:5px 14px;font-size:12px;font-weight:600;letter-spacing:0.5px;")

        # Refresh the output description
        self._refresh_output_desc()

        # Optional mode_bridge integration (if present)
        try:
            from . import mode_bridge as _mb
            _mb.apply_ctx_mode(self, live)
        except Exception:
            pass

    # ─────────────────────────────────────────────────────────
    def _on_norm_mode_toggle(self):
        """Enable / fade the normalisation method combo according to the
        selected normalisation mode.  In Without Normalization the combo
        is shown but disabled (greyed out)."""
        active = self._rb_norm_with.isChecked() or self._rb_norm_both.isChecked()
        self._cmb_norm.setEnabled(active)
        col = "#9AB4C8" if active else "#3A5060"
        self._lbl_method.setStyleSheet(f"color:{col};font-size:13px;background:transparent;")
        self._refresh_output_desc()

    def _refresh_output_desc(self):
        if hasattr(self, "_out_preview"):
            self._out_preview.update_state(self._is_live, self._norm_mode_str())
        # Legacy text label kept for any external consumer
        if hasattr(self, "_out_hint"):
            self._out_hint.setText(self._output_desc(self._is_live, self._norm_mode_str()))

    @staticmethod
    def _output_desc(live: bool, norm_mode: str) -> str:
        """Output-files description.  Per-channel files written under
        <output>/<Channel>/ when channel sub-folders are present."""
        if live:
            return ("Live Cell — per-channel folder:\n"
                    "  Polarity_Summary_1st_Normalization.csv\n"
                    "  Polarity_Hemisphere_Summary.csv  (with Auto_Threshold)\n"
                    "  Step1_Angle_vs_Sum_Intensity_Original.csv\n"
                    "  Step1_Angle_vs_Avg_Intensity_1st_Norm.csv\n"
                    "  Step3_Hemisphere_Left/Right_Angle_vs_Avg_Intensity.csv")

        # Fixed Cell — per-channel folder
        always = ("Always saved (per channel):\n"
                  "  •  Angle_vs_Avg_Intensity.csv\n"
                  "  •  Polarity_Summary_1st_Normalization.csv     "
                  "(File_Name | R_1st_norm | R2_1st_norm | "
                  "R_1st_norm_percent | R2_1st_norm_percent | "
                  "T_angle | T2_angle | Total_Intensity | Cell_Area | "
                  "Mean_Intensity | Is_Reference)")
        if norm_mode in ("with", "both"):
            extra = ("\n\nAdditionally saved (With / Both):\n"
                     "  •  Polarity_Summary_normalized.csv     "
                     "(File_Name | R1_percent | R2_percent | T1_angle | Area | Total_Intensity)")
        else:
            extra = ("\n\nNot saved in Without Normalization mode:\n"
                     "  •  Polarity_Summary_normalized.csv")
        return always + extra

    # ─────────────────────────────────────────────────────────
    #  Detected channels label (Step ②)
    # ─────────────────────────────────────────────────────────
    def _refresh_detected_channels(self):
        in_folder = self._row_in.entry.text().strip()
        if not in_folder:
            self._lbl_channel_info.setText(
                "Detected channels will appear here once the input folder is set.")
            return
        if not os.path.isdir(in_folder):
            self._lbl_channel_info.setText(
                "⚠  Input folder does not exist yet.")
            return

        channels = _detect_channels_for_label(in_folder)
        if not channels:
            n_tiffs = len(glob.glob(os.path.join(in_folder, "*.tif*")))
            if n_tiffs:
                self._lbl_channel_info.setText(
                    f"Flat folder detected — {n_tiffs} TIFF file(s) will be processed "
                    "as a single channel.")
            else:
                self._lbl_channel_info.setText(
                    "⚠  No channel sub-folders or TIFFs found in the input folder.")
        else:
            self._lbl_channel_info.setText(
                "Detected channels:  " + ", ".join(channels))

    # ─────────────────────────────────────────────────────────
    #  Pipeline / context wiring
    # ─────────────────────────────────────────────────────────
    def _sync_line_edit_from_context(self, widget: QLineEdit, value: str, cache_attr: str) -> None:
        value = (value or "").strip()
        if not value:
            return
        current = widget.text().strip()
        previous_auto = getattr(self, cache_attr, "")
        if not current or current == previous_auto:
            widget.setText(value)
            setattr(self, cache_attr, value)
        elif current == value:
            setattr(self, cache_attr, value)

    def _on_state_changed(self, state) -> None:
        try:
            best_input = (getattr(state, "circular_folder", None) or
                          getattr(state, "masks_folder", None))
            if best_input:
                self._sync_line_edit_from_context(self._row_in.entry, best_input, "_auto_in_text")

            save_to = getattr(state, "save_data_to", None)
            if save_to:
                self._sync_line_edit_from_context(self._row_out.entry, save_to, "_auto_out_text")

            is_live = bool(getattr(state, "is_live", False))
            self._set_mode(is_live)

            self._refresh_prereq_banner(state)
            self._refresh_detected_channels()
        except Exception:
            pass

        # Step 5: keep status card in sync with current ctx + UI.
        self._refresh_status_card()

    # ── Step 5: status card driver ────────────────────────────────────────
    def _refresh_status_card(
        self,
        *,
        forced_state: Optional[PanelState] = None,
        status_text:  Optional[str]        = None,
        status_color: Optional[str]        = None,
    ) -> None:
        """Re-derive Polarity Calculation's status card from ctx + UI."""
        if not hasattr(self, "_panel_status_card"):
            return

        in_path  = self._row_in.entry.text().strip()  if hasattr(self, "_row_in")  else ""
        out_path = self._row_out.entry.text().strip() if hasattr(self, "_row_out") else ""

        if forced_state is not None:
            new_state = forced_state
        else:
            ctx_state = getattr(self._ctx, "state", None) if self._ctx is not None else None
            new_state = derive_state_from_context(
                ctx_state, "polarity",
                has_input=bool(in_path),
            )

        self._panel_status_card.update_from(
            state=new_state,
            input_path=in_path,
            output_path=out_path,
            status_text=status_text,
            status_color=status_color,
        )

    def _refresh_prereq_banner(self, state=None) -> None:
        if state is None and self._ctx is not None:
            try:
                state = self._ctx.state if hasattr(self._ctx, "state") else self._ctx
            except Exception:
                state = None

        if state is None:
            self._prereq_banner.setVisible(False)
            return

        done_map = getattr(state, "stage_done", {}) or {}
        if not done_map:
            legacy_done = set(getattr(state, "done_stages", set()) or [])
            done_map = {
                "segmentation": ("segment" in legacy_done or "segmentation" in legacy_done),
                "morphology": ("morphology" in legacy_done),
            }

        seg_done = bool(done_map.get("segmentation", False))
        morph_done = bool(done_map.get("morphology", False))
        morph_skipped = bool(getattr(state, "morphology_skipped", False))
        circular = getattr(state, "circular_folder", None)
        masks    = getattr(state, "masks_folder", None)

        if not seg_done and not (circular or masks):
            self._prereq_banner.setText(
                "⚠   Segmentation has not been completed yet.  "
                "Polarity needs the morphology-corrected folder or the "
                "segmentation masks folder to run reliably.")
            self._prereq_banner.setVisible(True)
        elif seg_done and not morph_done and not morph_skipped and not circular and masks:
            self._prereq_banner.setText(
                "ℹ   Morphology correction has not been run.  "
                "Using the segmentation masks folder as input.  "
                "Run Morphology first for best results.")
            self._prereq_banner.setVisible(True)
        else:
            self._prereq_banner.setVisible(False)

    # ─────────────────────────────────────────────────────────
    #  Helpers
    # ─────────────────────────────────────────────────────────
    def _channels_list(self) -> List[str]:
        raw = self._entry_channels.text().strip()
        if not raw:
            return []
        return [c.strip() for c in raw.split(",") if c.strip()]

    def _browse(self, entry: QLineEdit):
        p = QFileDialog.getExistingDirectory(self, "Select folder")
        if p:
            entry.setText(p)
            if entry is self._row_in.entry:
                self._refresh_detected_channels()

    def _open_output_folder(self):
        p = self._row_out.entry.text().strip()
        if p and os.path.isdir(p):
            # v0.1.4: robust opener (handles mapped Z: drives etc.).
            if _open_in_fm is not None:
                _open_in_fm(p, parent=self)
                return
            import subprocess, platform
            if platform.system() == "Windows":
                os.startfile(p)
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", p])
            else:
                subprocess.Popen(["xdg-open", p])

    def _norm_method_str(self) -> str:
        txt = self._cmb_norm.currentText()
        if "z_score"    in txt: return "z_score"
        if "percentile" in txt: return "percentile"
        return "intensity_range"

    def _axis_mode_str(self) -> str:
        if self._rb_axis_fixed.isChecked(): return "fixed"
        if self._rb_axis_ch.isChecked():    return "channel"
        return "polarity"

    def _norm_mode_str(self) -> str:
        if self._rb_norm_with.isChecked():   return "with"
        if self._rb_norm_both.isChecked():   return "both"
        return "without"

    # ─────────────────────────────────────────────────────────
    def _validate(self) -> Optional[str]:
        if not _ALL_OK:
            return "Missing packages: numpy, pandas.  Run: pip install numpy pandas"
        if not self._row_in.entry.text().strip():
            return "Please set the Input folder (circular-transform TIFFs)."
        if not self._row_out.entry.text().strip():
            return "Please set the Output folder."
        if self._is_live:
            if (self._rb_axis_ch.isChecked() and
                    not self._row_axis.entry.text().strip()):
                return ("Channel axis mode requires an Axis channel folder.\n"
                        "Please browse to the reference channel folder or "
                        "switch to 'Polarity T1' mode.")
        return None

    # ─────────────────────────────────────────────────────────
    def _log_entry(self, msg: str, col: str = _COL_INFO):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_txt.append(
            f'<span style="color:#3A5060;">[{ts}]</span> '
            f'<span style="color:{col};">{msg}</span>')
        self._log_txt.ensureCursorVisible()
        if self._console:
            self._console.log(msg, col)

    # ─────────────────────────────────────────────────────────
    def _run(self):
        err = self._validate()
        if err:
            QMessageBox.warning(self, "Validation error", err)
            return

        mode_label = "Live Cell" if self._is_live else "Fixed Cell"
        self._log_entry(
            f"══ Polarity Calculation — {mode_label} mode ══",
            _COL_LIVE if self._is_live else _COL_FIXED)
        self._prog_bar.setValue(0)
        self._btn_run.setEnabled(False)
        self._btn_abort.setEnabled(True)
        self._btn_open_out.setEnabled(False)
        self._chip_cells.setVisible(False)
        self._chip_time.setVisible(False)

        # Step 5: status card → RUNNING
        self._refresh_status_card(
            forced_state=PanelState.RUNNING,
            status_text="Computing per-cell polarity …",
        )

        if self._console:
            self._console.set_status(f"Polarity ({mode_label}) running …", "#F0A500")
            self._console.set_progress(0)

        if self._is_live:
            ch_settings = self._ch_intensity_row.get_settings()
            params = dict(
                in_folder        = self._row_in.entry.text().strip(),
                out_folder       = self._row_out.entry.text().strip(),
                angle_bin        = self._spin_bin.value(),
                norm_method      = self._norm_method_str(),
                max_harmonic     = self._spin_harmonic.value(),
                axis_mode        = self._axis_mode_str(),
                user_axis        = self._spin_user_axis.value(),
                axis_folder      = self._row_axis.entry.text().strip(),
                hemi_hw          = self._spin_hemi_hw.value(),
                layer            = self._edit_layer.text().strip(),
                channel_settings = ch_settings,
                channels         = self._channels_list(),
            )
            self._worker = LiveCellWorker(params)
        else:
            params = dict(
                in_folder   = self._row_in.entry.text().strip(),
                out_folder  = self._row_out.entry.text().strip(),
                angle_bin   = self._spin_bin.value(),
                norm_mode   = self._norm_mode_str(),
                norm_method = self._norm_method_str(),
                axis_mode   = "polarity",
                user_axis   = 0.0,
                axis_folder = "",
                channels    = self._channels_list(),
            )
            self._worker = FixedCellWorker(params)

        self._worker.progress.connect(self._on_progress)
        self._worker.log.connect(self._log_entry)
        self._worker.finished.connect(self._on_done)
        self._worker.start()

    def _abort(self):
        if self._worker:
            self._worker.abort()
        self._log_entry("⛔  Abort requested …", _COL_WARN)

    def _on_progress(self, v: int):
        self._prog_bar.setValue(v)
        if self._console:
            self._console.set_progress(v)

    def _on_done(self, success: bool, summary: str):
        self._btn_run.setEnabled(True)
        self._btn_abort.setEnabled(False)
        col = _COL_INFO if success else _COL_WARN
        self._log_entry(summary, col)

        if success:
            self._btn_open_out.setEnabled(True)
            m = re.search(r"(\d+)\s+cell", summary)
            if m:
                self._chip_cells.setText(f"  ✓  {m.group(1)} cell(s) processed  ")
                self._chip_cells.setVisible(True)
            self._chip_time.setText("  ✓  Done  ")
            self._chip_time.setVisible(True)

            # Pipeline context update — feeds the Visualization tab
            if self._ctx is not None:
                try:
                    out = self._row_out.entry.text().strip()
                    # === CellPolariS channel-aware patch v1 ===
                    # Capture the active channel so the clustering panel
                    # can default to it when offering the channel picker.
                    chosen_channel = ""
                    try:
                        # Most builds carry the active channels list on self._params
                        ch_list = list(getattr(self, "_params", {}).get("channels", []) or [])
                        if ch_list:
                            chosen_channel = str(ch_list[0])
                    except Exception:
                        chosen_channel = ""

                    self._ctx.update(
                        polarity_csv=out,
                        save_data_to=out,
                        polarity_channel=chosen_channel,
                    )
                    self._ctx.mark_done("polarity")
                    self.stage_completed.emit(out)
                except Exception:
                    pass

        if self._console:
            self._console.set_status(
                "Polarity done ✓" if success else "Polarity — check log", col)
            self._console.set_progress(100 if success else 0)

        # Step 5: status card → DONE / ERROR
        if success:
            n_cells = ""
            m = re.search(r"(\d+)\s+cell", summary)
            if m:
                n_cells = m.group(1)
            done_msg = "Polarity Calculation complete"
            if n_cells:
                done_msg += f" — {n_cells} cell(s) processed."
            else:
                done_msg += "."
            self._refresh_status_card(
                forced_state=PanelState.DONE,
                status_text=done_msg,
            )
        else:
            self._refresh_status_card(
                forced_state=PanelState.ERROR,
                status_text="Polarity Calculation failed — see log for details.",
            )


# ══════════════════════════════════════════════════════════════
#  Standalone test
# ══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    win = QWidget()
    win.setWindowTitle("CellPolariS — Polarity Calculation Panel v4.1")
    win.resize(1140, 980)
    lay = QVBoxLayout(win)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(PolarityPanel())
    win.show()
    sys.exit(app.exec())
