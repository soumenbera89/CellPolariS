"""
CellPolariS — Segmentation Panel  (v3.1)
═══════════════════════════════════════════════════════════════════════════
NEW IN v3.1  (upgrade from v3.0)
─────────────────────────────────
 LIVE-CELL  OTSU + MORPHOLOGY  (new single-object classical method)
   • "Live Cell – Otsu + Morphology" : normalise → uint8 → Gaussian blur
     → cv2 Otsu threshold → morphological closing → keep largest (or
     largest-and-centered) → OpenCV contour fill.  Matches the
     `otsu_segmentation_largest_region()` reference in Dm_SOP_live-cell.ipynb
     (Cell 2).  Recommended for live-cell frames whose intensity histogram
     is bimodal but which contain bright internal organelles / vesicles that
     fragment the cell after a plain threshold.
   • "Largest + Centered" selection mode (now available to all three live-cell
     classical methods).  Scores each candidate region by
     `area × (1 − d_norm)` where `d_norm` is the normalised distance from the
     region centroid to the image centre.  Useful when stray bright debris
     at the frame edge would otherwise be picked over the true cell.

NEW IN v3.0  (upgrade from v2.0)
─────────────────────────────────
 LIVE-CELL  THRESHOLD  PIPELINE  (single-object, dedicated path)
   • "Live Cell – Fixed Threshold"   : normalise → uint8 → fixed cutoff
     (threshold_value=16 default) → keep N largest → OpenCV contour fill
   • "Live Cell – Auto Otsu"         : same pipeline but threshold is
     auto-computed from the uint8-normalised image via Otsu
   • Both use the proven single-object approach from Dm_SOP_live-cell.ipynb
   • OpenCV contour fill is used when cv2 is available; falls back to
     scipy.ndimage.binary_fill_holes automatically.

 ENHANCED  FIXED-CELL  CLASSICAL  PIPELINE  (morphological operations)
   • Gaussian smoothing  → Otsu / Manual threshold → Binary Opening →
     Binary Closing → Fill holes → Size filter
   • Parameters (sigma, opening radius, closing radius) are all exposed
     in the UI — matches the Neural_Cell_Segmentation_Otsu notebook.
   • Watershed sub-method also benefits from the preprocessing chain.

 UI IMPROVEMENTS
   • Classical tab reorganised:  method selector + Morphological group +
     Live-cell threshold group, each showing/hiding automatically.
   • Live-cell card gains a dedicated "Threshold Settings (Live)" row
     showing normalize-uint8, fixed-threshold, and fill-method controls.
   • Package badge now includes OpenCV (cv2).

 BACKWARD COMPATIBILITY
   • Zero behavioural change for Cellpose, CellposeSAM, and StarDist.
   • Fixed-cell Otsu / Manual / Watershed keep the same interface but
     gain the optional morphological preprocessing controls.
   • ctx / signal wiring is identical to v2.0.

SEGMENTATION METHODS
────────────────────
  ① Cellpose / CellposeSAM        (optional – disabled if absent)
  ② StarDist                      (optional – disabled if absent)
  ③ Auto Threshold (Otsu + Morphology)
  ④ Manual Threshold   (+ Morphology)
  ⑤ Watershed          (+ Morphology)
  ⑥ Live Cell – Fixed Threshold     (single-object SOP pipeline)
  ⑦ Live Cell – Auto Otsu           (single-object SOP pipeline)
  ⑧ Live Cell – Otsu + Morphology   ← NEW in v3.1
                                     (Gaussian blur → cv2 Otsu → closing →
                                     largest [optionally centered] region)

═══════════════════════════════════════════════════════════════════════════
AUTHORS : Soumen Bera  (original)  |  v3.0 / v3.1 upgrades
VERSION : 3.1  —  adds Otsu+Morphology live-cell method and centered
                  region selection (matches Dm_SOP_live-cell.ipynb Cell 2)
═══════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import csv
import gc
import glob
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
import warnings
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from PyQt6.QtCore import (
    Qt,
    QEasingCurve,
    QPropertyAnimation,
    QThread,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import QFont, QColor, QImage, QPixmap, QIntValidator
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QSplitter, QStyledItemDelegate, QTabWidget, QTextEdit,
    QVBoxLayout, QWidget,
)

# === CellPolariS v0.2 Step 5 — shared panel-status card =====================
# Single top-of-page widget used by every workflow panel. Imported lazily-
# friendly (no circular dependency: this module lives at the leaf of the
# import graph; cellpolaris_gui imports SegmentationPanel which imports it).
from .panel_status_card import PanelStatusCard, PanelState, derive_state_from_context

# v0.1.4: robust folder opener — handles mapped Z: drives etc.
try:
    from .path_open_helper import open_in_file_manager as _open_in_fm
except Exception:                                                    # pragma: no cover
    _open_in_fm = None

warnings.filterwarnings("ignore")


# ═══════════════════════════════════════════════════════════════════════════
#  Optional-package availability
# ═══════════════════════════════════════════════════════════════════════════

def _check(pkg: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(pkg) is not None

HAS_CELLPOSE  = _check("cellpose")
HAS_STARDIST  = _check("stardist")
HAS_SKIMAGE   = _check("skimage")
HAS_TIFFFILE  = _check("tifffile")
HAS_PIL       = _check("PIL")
HAS_TORCH     = _check("torch")
HAS_CV2       = _check("cv2")       # NEW — OpenCV for contour-based fill


# ═══════════════════════════════════════════════════════════════════════════
#  Stylesheet  (unchanged from v2.0)
# ═══════════════════════════════════════════════════════════════════════════

_STYLE = """
QWidget{background:#0F1923;color:#E2EAF0;
        font-family:'Segoe UI','SF Pro Display','Helvetica Neue',sans-serif;
        font-size:14px;}
QScrollArea{border:none;background:transparent;}
QLineEdit{background:#162030;border:1.5px solid #2A3A4A;border-radius:7px;
          padding:7px 11px;color:#E2EAF0;font-size:13px;}
QLineEdit:focus{border-color:#00C9A7;}
QLineEdit::placeholder{color:#3A5060;}
QComboBox{background:#162030;border:1.5px solid #2A3A4A;border-radius:7px;
          padding:6px 11px;color:#E2EAF0;min-width:150px;font-size:13px;}
QComboBox:hover{border-color:#00C9A7;}
QComboBox::drop-down{border:none;width:24px;}
QComboBox::down-arrow{border-left:5px solid transparent;
    border-right:5px solid transparent;border-top:6px solid #00C9A7;
    width:0;height:0;margin-right:7px;}
QComboBox QAbstractItemView{background:#162030;border:1.5px solid #00C9A7;
    color:#E2EAF0;selection-background-color:#00C9A7;selection-color:#0F1923;
    font-size:13px;outline:0;padding:4px;}
QComboBox QAbstractItemView::item{background:#162030;color:#E2EAF0;
    padding:6px 11px;min-height:22px;border:none;}
QComboBox QAbstractItemView::item:hover{background:#1E3040;color:#00C9A7;}
QComboBox QAbstractItemView::item:selected{background:#00C9A7;color:#0F1923;}
QCheckBox{spacing:9px;color:#C0D0DC;font-size:13px;}
QCheckBox::indicator{width:17px;height:17px;border-radius:4px;
    border:2px solid #2A3A4A;background:#162030;}
QCheckBox::indicator:checked{background:#00C9A7;border-color:#00C9A7;}
QSpinBox,QDoubleSpinBox{background:#162030;border:1.5px solid #2A3A4A;
    border-radius:7px;padding:6px 9px;color:#E2EAF0;font-size:13px;}
QSpinBox:focus,QDoubleSpinBox:focus{border-color:#00C9A7;}
QSpinBox::up-button,QSpinBox::down-button,
QDoubleSpinBox::up-button,QDoubleSpinBox::down-button{
    background:#2A3A4A;border:none;border-radius:3px;width:16px;}
QGroupBox{border:1.5px solid #1E3040;border-radius:10px;margin-top:16px;
    padding:14px;font-size:13px;font-weight:600;}
QGroupBox::title{subcontrol-origin:margin;subcontrol-position:top left;
    padding:0 8px;left:12px;top:-2px;color:#00C9A7;
    font-size:12px;font-weight:700;letter-spacing:1.5px;}
QTextEdit{background:#0A1018;border:1.5px solid #1E2E3E;border-radius:8px;
    padding:9px;color:#7ECFA0;
    font-family:'Cascadia Code','Fira Code','Consolas',monospace;font-size:13px;}
QProgressBar{background:#1A2A3A;border:none;border-radius:5px;height:9px;}
QProgressBar::chunk{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 #00C9A7,stop:1 #0088FF);border-radius:5px;}
QTabWidget::pane{border:1.5px solid #1E3040;border-radius:0 8px 8px 8px;
    background:#0F1923;}
QTabBar::tab{background:#162030;color:#7C90A0;padding:9px 22px;
    border-top-left-radius:7px;border-top-right-radius:7px;
    font-weight:600;font-size:13px;margin-right:2px;}
QTabBar::tab:selected{background:#0F1923;color:#00C9A7;
    border-bottom:2px solid #00C9A7;}
QTabBar::tab:hover{color:#B0D8C0;}
QScrollBar:vertical{background:#0F1923;width:8px;border-radius:4px;}
QScrollBar::handle:vertical{background:#2E4057;border-radius:4px;min-height:24px;}
QScrollBar::handle:vertical:hover{background:#00C9A7;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QScrollBar:horizontal{background:#0F1923;height:8px;border-radius:4px;}
QScrollBar::handle:horizontal{background:#2E4057;border-radius:4px;min-width:24px;}
QScrollBar::handle:horizontal:hover{background:#00C9A7;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;}
QToolTip{background:#0A1520;color:#00C9A7;border:1px solid #00C9A7;
    border-radius:5px;padding:5px 9px;font-size:12px;}
"""


# ── Combo-box popup fix ─────────────────────────────────────────────────────
# On Windows, QComboBox paints each row of its drop-down popup with the
# native Vista/Win11 item delegate, which ignores most QSS properties.
# The result is the white-on-white invisible-text popup users were seeing
# under the segmentation method dropdowns.  Swapping in QStyledItemDelegate
# forces Qt's own paint path, which respects the QSS rules above (the
# ``QComboBox QAbstractItemView::item …`` selectors).  We also pin a
# per-widget stylesheet copy of those rules so the fix survives when the
# panel is hosted inside an app whose global QSS lacks the item-level
# selectors.
_COMBO_POPUP_QSS = """
QComboBox QAbstractItemView{
    background:#162030; border:1.5px solid #00C9A7;
    color:#E2EAF0; selection-background-color:#00C9A7;
    selection-color:#0F1923; outline:0; padding:4px;
}
QComboBox QAbstractItemView::item{
    background:#162030; color:#E2EAF0;
    padding:6px 11px; min-height:22px; border:none;
}
QComboBox QAbstractItemView::item:hover{
    background:#1E3040; color:#00C9A7;
}
QComboBox QAbstractItemView::item:selected{
    background:#00C9A7; color:#0F1923;
}
"""


def _polish_combo(combo: QComboBox) -> None:
    """Make a QComboBox drop-down honour the dark theme on every platform.

    Call once, right after constructing a QComboBox.  Safe to call multiple
    times — each call simply re-installs the styled delegate and re-applies
    the popup QSS to the widget.
    """
    combo.setItemDelegate(QStyledItemDelegate(combo))
    existing = combo.styleSheet() or ""
    if _COMBO_POPUP_QSS.strip() not in existing:
        combo.setStyleSheet(existing + _COMBO_POPUP_QSS)


# ═══════════════════════════════════════════════════════════════════════════
#  Shared helper widgets  (unchanged from v2.0)
# ═══════════════════════════════════════════════════════════════════════════

def _title(text: str, size: int = 24) -> QLabel:
    l = QLabel(text)
    l.setStyleSheet(f"color:#E8F0F6;font-size:{size}px;"
                    "font-weight:800;background:transparent;letter-spacing:0.3px;")
    return l

def _sec(text: str) -> QLabel:
    """Section label.

    v3.1.4 — Unified white style (matches I/O panel ``_step_section``).
    """
    l = QLabel(text.upper())
    l.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;padding-bottom:4px;"
    )
    return l

def _step_sec(num: int, text: str) -> QLabel:
    """Step-numbered section header for the workflow.

    v3.1.4 — Unified white style across every panel.
    """
    l = QLabel(f"  {num}    {text.upper()}")
    l.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;padding-bottom:4px;"
    )
    return l

def _field(text: str) -> QLabel:
    l = QLabel(text)
    l.setStyleSheet("color:#9AB4C8;font-size:13px;background:transparent;")
    return l

def _hint(text: str) -> QLabel:
    l = QLabel(text)
    l.setStyleSheet("color:#5A7088;font-size:12px;background:transparent;"
                    "font-style:italic;")
    l.setWordWrap(True)
    return l

def _badge(text: str, ok: bool) -> QLabel:
    l = QLabel(text)
    if ok:
        l.setStyleSheet("color:#00C9A7;background:#00C9A722;border:1px solid #00C9A755;"
                        "border-radius:8px;padding:3px 10px;font-size:12px;font-weight:600;")
    else:
        l.setStyleSheet("color:#F0A500;background:#F0A50022;border:1px solid #F0A50055;"
                        "border-radius:8px;padding:3px 10px;font-size:12px;font-weight:600;")
    return l

def _mode_chip(text: str) -> QLabel:
    """Read-only mode indicator chip (replaces removed Image Mode card)."""
    l = QLabel(text)
    l.setStyleSheet(
        "color:#00C9A7;background:#00C9A715;border:1px solid #00C9A755;"
        "border-radius:14px;padding:5px 14px;font-size:12px;font-weight:600;"
        "letter-spacing:0.5px;")
    return l

def _divider() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.Shape.HLine)
    f.setStyleSheet("color:#1E3040;background:#1E3040;")
    f.setFixedHeight(1)
    return f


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


class _Btn(QPushButton):
    _PRI  = ("QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
             "stop:0 #00C9A7,stop:1 #0088FF);color:#0A1520;border:none;"
             "border-radius:8px;padding:8px 20px;font-weight:700;font-size:13px;}"
             "QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
             "stop:0 #00E5BE,stop:1 #2299FF);}"
             "QPushButton:disabled{background:#1E3040;color:#3A5060;}")
    _SEC  = ("QPushButton{background:transparent;color:#00C9A7;"
             "border:1.5px solid #00C9A7;border-radius:8px;"
             "padding:7px 16px;font-weight:600;font-size:12px;}"
             "QPushButton:hover{background:rgba(0,201,167,0.1);}"
             "QPushButton:disabled{color:#2A4A4A;border-color:#2A4A4A;}")
    _WARN = ("QPushButton{background:transparent;color:#FF6B6B;"
             "border:1.5px solid #FF6B6B;border-radius:8px;"
             "padding:7px 16px;font-weight:600;font-size:12px;}"
             "QPushButton:hover{background:rgba(255,107,107,0.1);}")
    # Filled-amber style for exploratory actions (Test Segmentation).
    # Visually prominent like _PRI but warm-toned to signal "iterative /
    # exploratory" vs the cool teal _PRI which signals "commit / final".
    # Same dark-text-on-bright-fill pattern as _PRI for visual parity.
    _TEST = ("QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
             "stop:0 #F0A500,stop:1 #FF8C42);color:#1A0F00;border:none;"
             "border-radius:8px;padding:8px 20px;font-weight:700;font-size:13px;}"
             "QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
             "stop:0 #FFBC30,stop:1 #FF9F5A);}"
             "QPushButton:disabled{background:#302418;color:#5A4630;}")

    def __init__(self, text: str, style: str = "pri"):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(36)
        self.setStyleSheet(
            self._PRI  if style == "pri"  else
            self._WARN if style == "warn" else
            self._TEST if style == "test" else
            self._SEC)


class _PathRow(QWidget):
    def __init__(self, label: str, ph: str = ""):
        super().__init__()
        self.setStyleSheet("background:transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        lbl = _field(label)
        lbl.setFixedWidth(170)
        lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(ph or f"Select {label.lower()} …")
        self.entry.setMinimumHeight(34)
        self.btn = QPushButton("Browse")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFixedHeight(34)
        self.btn.setStyleSheet(
            "QPushButton{background:#1A2A3A;color:#7ECFA0;"
            "border:1px solid #2A3A4A;border-radius:7px;"
            "padding:0 16px;font-size:13px;font-weight:600;}"
            "QPushButton:hover{background:#2A3A4A;color:#00C9A7;"
            "border-color:#00C9A7;}")
        row.addWidget(lbl)
        row.addWidget(self.entry, 1)
        row.addWidget(self.btn)


# ═══════════════════════════════════════════════════════════════════════════
#  Collapsible accordion card  (matches the Setup page disclosure style)
# ═══════════════════════════════════════════════════════════════════════════
class _AccordionHeader(QFrame):
    """Clickable header strip used by :class:`CollapsibleCard`."""

    clicked = pyqtSignal()

    def mousePressEvent(self, ev) -> None:  # type: ignore[override]
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)


class CollapsibleCard(QFrame):
    """Animated accordion card for optional / advanced disclosures.

    Used by the Segmentation panel to fold the path inputs, the regex /
    extension knobs, and the duplicate top-of-page status card behind
    a single click — same look-and-feel as the Setup page.
    """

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


# ═══════════════════════════════════════════════════════════════════════════
#  WORKER THREAD
# ═══════════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════════
#  CELL VERIFICATION WIDGET  (single-cell thumbnail grid + navigation)
# ═══════════════════════════════════════════════════════════════════════════

class _CellThumb(QFrame):
    """
    A single thumbnail card.  Renders a fixed-size preview plus a small caption.

    Thumbs are *always* clickable — there is no separate "selection mode".
    Clicking toggles a selected state shown by a red border, faint red tint,
    and a small ✕ badge in the top-right corner.  An always-visible (but
    subtle) selection affordance appears on hover, telling the user the card
    is interactive.
    """
    # Visual constants (palette tweaks live in one place).
    BORDER_DEFAULT  = "#2A3F58"
    BORDER_HOVER    = "#00C9A7"
    BORDER_SELECTED = "#E25563"
    BG_DEFAULT      = "#152332"
    BG_HOVER        = "#1A2C42"
    BG_SELECTED     = "#2C1E29"
    THUMB_IMG_BG    = "#0A141F"

    clicked = pyqtSignal(object)  # emits self

    def __init__(self, path: str, label: str, thumb_size: int):
        super().__init__()
        self._path       = path
        self._thumb_size = thumb_size
        self._selected   = False
        self._selectable = True   # always selectable in modeless design
        self._badge: Optional[QLabel] = None
        self.setFixedSize(thumb_size + 22, thumb_size + 36)
        self.setToolTip(
            f"{os.path.basename(path)}\n\nClick to mark for removal.")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 5)
        v.setSpacing(5)

        # Container for the image label PLUS the badge (so we can overlay).
        self._img_wrap = QWidget(self)
        self._img_wrap.setFixedSize(thumb_size, thumb_size)
        self._img_wrap.setStyleSheet("background:transparent;")
        self._img_lbl = QLabel(self._img_wrap)
        self._img_lbl.setFixedSize(thumb_size, thumb_size)
        self._img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_lbl.setStyleSheet(
            f"background:{self.THUMB_IMG_BG};"
            f"border:1px solid #1A2A3A;border-radius:6px;")

        self._txt_lbl = QLabel(label)
        self._txt_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._txt_lbl.setStyleSheet(
            "color:#A8BACB;font-size:11px;font-weight:600;"
            "background:transparent;letter-spacing:0.4px;")

        v.addWidget(self._img_wrap, 0, Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self._txt_lbl)

        self._apply_frame_style()

    # ── Visual state -----------------------------------------------------
    def _apply_frame_style(self):
        if self._selected:
            border, bg = self.BORDER_SELECTED, self.BG_SELECTED
        else:
            border, bg = self.BORDER_DEFAULT, self.BG_DEFAULT
        hover_border = (
            self.BORDER_SELECTED if self._selected else self.BORDER_HOVER)
        hover_bg = (
            self.BG_SELECTED if self._selected else self.BG_HOVER)
        self.setStyleSheet(
            "_CellThumb{background:%s;border:1.5px solid %s;border-radius:9px;}"
            "_CellThumb:hover{background:%s;border-color:%s;}"
            % (bg, border, hover_bg, hover_border)
        )

    def set_pixmap(self, pix: Optional[QPixmap], placeholder: str = "—"):
        if pix is not None and not pix.isNull():
            self._img_lbl.setPixmap(pix)
        else:
            self._img_lbl.setText(placeholder)
            self._img_lbl.setStyleSheet(
                f"background:{self.THUMB_IMG_BG};color:#3A5060;"
                "font-size:18px;border-radius:6px;border:1px solid #1A2A3A;")

    # Kept for backward compatibility with any external caller — in the new
    # modeless design selection is always available, so we just sync the
    # cursor and clear any prior selection on a "disable" call.
    def set_selectable(self, on: bool):
        self._selectable = bool(on)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if on
            else Qt.CursorShape.ArrowCursor)
        if not on and self._selected:
            self.set_selected(False)

    def is_selectable(self) -> bool:
        return self._selectable

    def is_selected(self) -> bool:
        return self._selected

    def path(self) -> str:
        return self._path

    def set_selected(self, on: bool):
        on = bool(on)
        if on == self._selected:
            return
        self._selected = on
        self._apply_frame_style()
        # Manage the corner ✕ badge.
        if on and self._badge is None:
            b = QLabel("✕", self._img_wrap)
            b.setAlignment(Qt.AlignmentFlag.AlignCenter)
            b.setFixedSize(22, 22)
            b.move(self._thumb_size - 26, 4)
            b.setStyleSheet(
                "QLabel{background:#E25563;color:#FFFFFF;"
                "border-radius:11px;font-size:13px;font-weight:700;}")
            b.setToolTip("Marked for removal · click cell again to unmark")
            b.show()
            self._badge = b
        elif not on and self._badge is not None:
            self._badge.deleteLater()
            self._badge = None

    # ── Click handling ---------------------------------------------------
    def mousePressEvent(self, ev):
        if self._selectable and ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self)
            ev.accept()
        else:
            super().mousePressEvent(ev)


class CellVerificationWidget(QFrame):
    """
    Modeless single-cell verification grid with selection + soft deletion.

    DESIGN  (v3.1.1 — UX fix)
    ─────────────────────────
    The previous version required users to first click a "Select cells to
    remove…" *mode toggle* before any thumb became clickable.  Two real
    failure modes followed:

      • The mode toggle was a dashed-border button that read as a placeholder
        input — users clicked it expecting a list and saw nothing happen.
      • Even when the toggle worked, the new state appeared on the *right*
        of the toolbar — visually subtle on a wide column.

    This version removes the mode entirely.  Thumbs are always clickable.
    A persistent toolbar shows the current selection count and the Remove
    button (greyed out at 0 selected, prominent red when ≥ 1 selected).

    Navigation is also redesigned: with hundreds of cells the user no longer
    needs to click "Next" 50+ times — a small page-jump field next to the
    page label accepts a number and Enter or "Go".

    Public API is unchanged: emit :pyattr:`cells_changed(n_removed,
    n_remaining)` after a successful deletion, expose
    :py:meth:`load_from_result(result, seg_channel)` for the parent panel.
    """

    THUMB  = 150
    COLS   = 4
    PAGE   = 12

    # Emits  (n_removed, n_remaining)
    cells_changed = pyqtSignal(int, int)

    def __init__(self):
        super().__init__()
        self.setStyleSheet(
            "QFrame{background:#15212F;border:1px solid #2A3F58;border-radius:12px;}")
        self._paths:       List[str] = []
        self._page         = 0
        # Persistent selection across pages: keys are absolute file paths.
        self._selected_paths: set = set()
        # Path -> _CellThumb (only for thumbs visible on the current page).
        self._page_thumbs: dict = {}
        # Last segmentation result (used to re-resolve paths after deletion).
        self._last_result: dict = {}
        self._last_seg_channel: str = ""
        self._build()

    # ── build UI ─────────────────────────────────────────────────────────
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        # ── Header: title + count
        hdr = QHBoxLayout()
        title_lbl = QLabel("SINGLE-CELL VERIFICATION")
        title_lbl.setStyleSheet(
            "color:#00C9A7;font-size:12px;font-weight:700;"
            "letter-spacing:1.8px;background:transparent;")
        self._lbl_count = QLabel("Run segmentation to load cells")
        self._lbl_count.setStyleSheet(
            "color:#7090A8;font-size:12px;background:transparent;font-style:italic;")
        hdr.addWidget(title_lbl)
        hdr.addStretch()
        hdr.addWidget(self._lbl_count)
        lay.addLayout(hdr)

        legend = QLabel(
            "Raw crop with context · thin amber line = mask boundary · "
            "soft teal tint = mask interior · click any cell to mark/unmark "
            "for removal · use ← → or Page Up / Page Down to navigate")
        legend.setWordWrap(True)
        legend.setStyleSheet(
            "color:#5C7392;font-size:11px;background:transparent;font-style:italic;")
        lay.addWidget(legend)

        # ── Always-visible selection toolbar ─────────────────────────────
        self._toolbar = self._build_toolbar()
        lay.addWidget(self._toolbar)

        # ── Scrollable grid area
        self._grid_content = QWidget()
        self._grid_content.setStyleSheet("background:transparent;")
        self._grid = QGridLayout(self._grid_content)
        self._grid.setSpacing(12)
        self._grid.setContentsMargins(2, 4, 2, 4)

        scroll = QScrollArea()
        scroll.setWidget(self._grid_content)
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(500)
        scroll.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        lay.addWidget(scroll, 1)

        # ── Navigation row (with page-jump input) ─────────────────────────
        lay.addLayout(self._build_nav_row())

        # ── Keyboard shortcuts (PageUp/Down, ←/→, Home/End) ───────────────
        # Independent fallback path for navigation in case mouse clicks
        # ever feel unresponsive on a given platform / DPI scale.
        self._install_shortcuts()

        self._refresh()

    def _build_toolbar(self) -> QFrame:
        """Persistent selection toolbar — visible in every state.

        Layout:
          [● 0 selected  ·  Select page · Clear all]   [⤺ Recycle bin]   [Remove …]

        Buttons are always present; the Remove button is disabled when
        nothing is selected.  This is more robust than a mode toggle —
        every click on a thumb has the same effect at all times.
        """
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame{background:#1A293D;border:1px solid #2A3F58;"
            "border-radius:8px;}")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(10)

        # Selection count indicator
        self._sel_dot = QLabel("●")
        self._sel_dot.setStyleSheet(
            "color:#3A4D68;font-size:16px;background:transparent;")
        h.addWidget(self._sel_dot)

        self._lbl_sel_count = QLabel("0 selected")
        self._lbl_sel_count.setStyleSheet(
            "color:#A8BACB;font-size:13px;font-weight:700;"
            "background:transparent;")
        h.addWidget(self._lbl_sel_count)

        sep = QLabel(" · ")
        sep.setStyleSheet("color:#3A4D68;background:transparent;")
        h.addWidget(sep)

        small_btn_style = (
            "QPushButton{background:transparent;color:#A8DCC5;"
            "border:1px solid #2D4666;border-radius:6px;"
            "padding:4px 12px;font-size:11px;font-weight:600;}"
            "QPushButton:hover{color:#00C9A7;border-color:#00C9A7;}"
            "QPushButton:disabled{color:#34465A;border-color:#1D2D40;}")

        self._btn_select_page = QPushButton("Select page")
        self._btn_select_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_select_page.setStyleSheet(small_btn_style)
        self._btn_select_page.setToolTip(
            "Mark every cell on the current page for removal.")
        self._btn_select_page.clicked.connect(self._select_page)
        h.addWidget(self._btn_select_page)

        self._btn_clear_sel = QPushButton("Clear all")
        self._btn_clear_sel.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_clear_sel.setStyleSheet(small_btn_style)
        self._btn_clear_sel.setToolTip(
            "Un-mark all selected cells (across every page).")
        self._btn_clear_sel.clicked.connect(self._clear_selection)
        h.addWidget(self._btn_clear_sel)

        h.addStretch()

        # "Open recycle bin" — visible only when at least one removal has
        # happened (we discover it from disk).
        self._btn_recycle = QPushButton("⤺  Recycle bin")
        self._btn_recycle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_recycle.setStyleSheet(
            "QPushButton{background:transparent;color:#7090A8;"
            "border:1px solid #2A3F58;border-radius:6px;"
            "padding:4px 12px;font-size:11px;font-weight:600;}"
            "QPushButton:hover{color:#00C9A7;border-color:#00C9A7;}")
        self._btn_recycle.clicked.connect(self._open_recycle_bin)
        self._btn_recycle.setVisible(False)
        self._btn_recycle.setToolTip(
            "Open the .deleted/ folder under the segmentation output.\n"
            "Each removal lives in its own timestamped sub-folder for recovery.")
        h.addWidget(self._btn_recycle)

        # Remove button — primary action, prominent red when enabled.
        self._btn_remove = QPushButton("Remove selected…")
        self._btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_remove.setStyleSheet(
            "QPushButton{background:#C84855;color:#FFFFFF;"
            "border:none;border-radius:6px;"
            "padding:6px 16px;font-size:12px;font-weight:700;}"
            "QPushButton:hover{background:#D85565;}"
            "QPushButton:pressed{background:#A03844;}"
            "QPushButton:disabled{background:#3A2B30;color:#6C5560;}")
        self._btn_remove.clicked.connect(self._on_remove_clicked)
        h.addWidget(self._btn_remove)

        return bar

    def _build_nav_row(self) -> QHBoxLayout:
        """Bottom navigation: Prev · Page input · cells X–Y · Next.

        BUGFIX (v3.1.2): the previous style used near-identical dark navy
        for both enabled (#1F3146) and disabled (#172335) backgrounds.
        Users on real monitors reported the Next button looked dead when
        it was actually clickable.  This version uses a high-contrast
        teal-on-dark for enabled and a heavily faded form for disabled
        so the two states are unmistakable.

        Keyboard shortcuts (Page Up / Page Down / ← / → / Home / End)
        are also wired up via :py:meth:`_install_shortcuts` so users have
        a guaranteed second path even if mouse clicks are ever missed.
        """
        nav = QHBoxLayout()

        # ENABLED:                always-active "I'm clickable" look.
        # HOVER  :                solid teal accent.
        # PRESSED:                slightly darker.
        # [boundary="true"]:      visual "you're at the end" hint — not a
        #                         real disabled state.  Click still fires
        #                         and is a safe no-op via bounds-check.
        _btn_style = (
            "QPushButton{background:#1A3A4A;color:#7EE5C5;"
            "border:1.5px solid #00C9A7;border-radius:8px;"
            "padding:8px 22px;font-size:13px;font-weight:700;"
            "letter-spacing:0.4px;}"
            "QPushButton:hover{background:#00C9A7;color:#0A1520;"
            "border-color:#00E5BE;}"
            "QPushButton:pressed{background:#008C73;color:#0A1520;}"
            'QPushButton[boundary="true"]{background:transparent;'
            "color:#2E4054;border:1px dashed #243A52;}"
            'QPushButton[boundary="true"]:hover{background:transparent;'
            "color:#3E5070;border-color:#34465A;}"
        )

        self._btn_prev = QPushButton("◀  Prev")
        self._btn_next = QPushButton("Next  ▶")
        for b in (self._btn_prev, self._btn_next):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(40)
            b.setMinimumWidth(120)
            # Start "at boundary" — _refresh() will lift this as soon as
            # a page is loaded.  Pre-setting the property here ensures the
            # very first paint reads the correct selector.
            b.setProperty("boundary", "true")
            b.setStyleSheet(_btn_style)
        self._btn_prev.clicked.connect(self._prev)
        self._btn_next.clicked.connect(self._next)
        self._btn_prev.setToolTip("Previous page  (Page Up · ← )")
        self._btn_next.setToolTip("Next page  (Page Down · → )")

        # Page-jump input — typing a page number and pressing Enter (or
        # clicking Go) jumps directly to it.  With 50+ pages this is much
        # better than clicking Next dozens of times.
        self._page_input = QLineEdit()
        self._page_input.setFixedWidth(54)
        self._page_input.setFixedHeight(32)
        self._page_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._page_input.setValidator(QIntValidator(1, 999999, self))
        self._page_input.setPlaceholderText("1")
        self._page_input.setStyleSheet(
            "QLineEdit{background:#0F1923;color:#E2EAF0;"
            "border:1.5px solid #2D4666;border-radius:6px;"
            "padding:2px 4px;font-size:13px;font-weight:700;}"
            "QLineEdit:focus{border-color:#00C9A7;}"
            "QLineEdit:disabled{color:#34465A;border-color:#1D2D40;}")
        self._page_input.returnPressed.connect(self._jump_to_page_input)
        self._page_input.setToolTip(
            "Type a page number and press Enter (or click Go) to jump.")

        self._btn_go = QPushButton("Go")
        self._btn_go.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_go.setFixedHeight(32)
        self._btn_go.setMinimumWidth(46)
        self._btn_go.setStyleSheet(
            "QPushButton{background:#1A3A4A;color:#7EE5C5;"
            "border:1.5px solid #00C9A7;border-radius:6px;"
            "padding:2px 12px;font-size:12px;font-weight:700;}"
            "QPushButton:hover{background:#00C9A7;color:#0A1520;}"
            "QPushButton:disabled{background:transparent;color:#2E4054;"
            "border:1px dashed #243A52;}")
        self._btn_go.clicked.connect(self._jump_to_page_input)

        self._lbl_page = QLabel("")
        self._lbl_page.setStyleSheet(
            "color:#A8BACB;font-size:12px;background:transparent;"
            "font-weight:600;")
        self._lbl_page.setAlignment(Qt.AlignmentFlag.AlignCenter)

        nav.addWidget(self._btn_prev)
        nav.addStretch()
        # Page widget cluster (input + Go + page-info label)
        pw = QHBoxLayout()
        pw.setSpacing(6)
        pg_lbl = QLabel("Page")
        pg_lbl.setStyleSheet(
            "color:#7090A8;font-size:12px;background:transparent;")
        pw.addWidget(pg_lbl)
        pw.addWidget(self._page_input)
        pw.addWidget(self._btn_go)
        pw.addWidget(self._lbl_page)
        nav.addLayout(pw)
        nav.addStretch()
        nav.addWidget(self._btn_next)
        return nav

    def _install_shortcuts(self):
        """Keyboard fallbacks for page navigation.

        Mouse clicks on QPushButtons under Qt stylesheets occasionally
        feel unresponsive on Windows + high-DPI scaling.  These bindings
        guarantee a second, independent path that does not depend on the
        button's hit-testing or paint state at all.

          Page Down · Right Arrow · Space  → next page
          Page Up   · Left Arrow           → previous page
          Home                             → first page
          End                              → last page
        """
        from PyQt6.QtGui import QShortcut, QKeySequence
        # Shortcuts must be parented to *this widget*, not the application,
        # so they only fire when the verification widget (or a child) has
        # keyboard focus.  Avoids stealing keys from the parent panel.
        def _mk(seq, slot):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)
            return sc

        _mk(Qt.Key.Key_PageDown, self._next)
        _mk(Qt.Key.Key_Right,    self._next)
        _mk(Qt.Key.Key_PageUp,   self._prev)
        _mk(Qt.Key.Key_Left,     self._prev)
        _mk(Qt.Key.Key_Home,     lambda: self._goto_page(0))
        _mk(Qt.Key.Key_End,      lambda: self._goto_page(self._max_page()))
        # Accept focus so the widget receives keypresses without an
        # explicit click first.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _goto_page(self, page_idx: int):
        """Common helper used by keyboard shortcuts."""
        mp = self._max_page()
        page_idx = max(0, min(int(page_idx), mp))
        if page_idx != self._page:
            self._page = page_idx
            self._refresh()

    def _set_nav_boundary(self, prev_at_edge: bool, next_at_edge: bool):
        """Mark Prev/Next as "at boundary" without toggling setEnabled.

        Implementation note: Qt stylesheet pseudo-states like ``:disabled``
        can fail to re-evaluate after a runtime ``setEnabled`` flip on
        some platforms / DPI scales — buttons stay painted faded even
        after ``isEnabled() == True``.  By signalling the "edge of range"
        state with a *custom property* (``boundary``) and reading it from
        the stylesheet via the attribute selector ``[boundary="true"]``,
        we sidestep that entire failure mode.  An explicit
        ``style().polish()`` cycle on every state change guarantees the
        new selector takes effect immediately.
        """
        for btn, at_edge in ((self._btn_prev, prev_at_edge),
                             (self._btn_next, next_at_edge)):
            cur = btn.property("boundary")
            new = "true" if at_edge else "false"
            if cur != new:
                btn.setProperty("boundary", new)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
                btn.update()

    # ── public API ────────────────────────────────────────────────────────
    def load_from_result(self, result: dict, seg_channel: str = ""):
        """Called after segmentation worker finishes (or after a deletion)."""
        import glob as _glob
        self._last_result      = dict(result or {})
        self._last_seg_channel = seg_channel or ""

        cells_folder   = self._last_result.get("cells_folder", "")
        masks_folder   = self._last_result.get("masks_folder", "")
        preview_folder = self._last_result.get("cell_verification_folder", "")
        out_folder     = os.path.dirname(masks_folder) if masks_folder else ""

        paths: List[str] = []

        # 1. Preferred: raw single-cell verification PNGs generated by worker.
        preview_dirs = []
        if preview_folder:
            preview_dirs.append(preview_folder)
        if out_folder:
            preview_dirs.append(os.path.join(out_folder, "verification_cells"))
        for d in preview_dirs:
            if d and os.path.isdir(d):
                for ext in ("*.png", "*.tif", "*.tiff"):
                    paths.extend(_glob.glob(os.path.join(d, ext)))
                if paths:
                    break

        # 2. Backward-compatible fallback: old individual cell crops.
        if not paths and cells_folder and os.path.isdir(cells_folder):
            search_dirs = []
            if seg_channel:
                cd = os.path.join(cells_folder, seg_channel)
                if os.path.isdir(cd):
                    search_dirs.append(cd)
            if not search_dirs:
                for name in sorted(os.listdir(cells_folder)):
                    p = os.path.join(cells_folder, name)
                    if os.path.isdir(p) and name.lower() != "masks":
                        search_dirs.append(p)
                        break
            for d in search_dirs:
                for ext in ("*.tif", "*.tiff", "*.png"):
                    paths.extend(_glob.glob(os.path.join(d, ext)))
                if paths:
                    break

        # 3. Final fallback: whole-image verification PNGs.
        if not paths and out_folder:
            vd = os.path.join(out_folder, "verification")
            if os.path.isdir(vd):
                for ext in ("*.png", "*.tif", "*.tiff"):
                    paths.extend(_glob.glob(os.path.join(vd, ext)))

        self._paths = sorted(set(paths), key=self._natural_sort_key)
        # When the underlying set changes, drop stale selections.
        self._selected_paths &= set(self._paths)
        # New result → reset to first page so the user sees the head.
        self._page = 0
        self._update_recycle_visibility()
        self._refresh()

    # ── selection helpers ────────────────────────────────────────────────
    def _select_page(self):
        """Select every selectable thumb on the current page."""
        for t in self._page_thumbs.values():
            t.set_selected(True)
            self._selected_paths.add(t.path())
        self._sync_selection_chrome()

    def _clear_selection(self):
        self._selected_paths.clear()
        for t in self._page_thumbs.values():
            t.set_selected(False)
        self._sync_selection_chrome()

    def _on_thumb_clicked(self, thumb: "_CellThumb"):
        path = thumb.path()
        # Identifiable-only: don't allow selecting fallback whole-image PNGs.
        try:
            from .cell_deletion import parse_cell_identity as _pid
        except Exception:
            _pid = lambda _p: True   # if module is gone, allow selection
        if _pid is not None and _pid(path) is None:
            QMessageBox.information(
                self, "Cannot select",
                "This preview is a whole-image overview without a per-cell "
                "identity.  Re-run segmentation with verification enabled to "
                "produce single-cell crops you can select.")
            return
        if path in self._selected_paths:
            self._selected_paths.remove(path)
            thumb.set_selected(False)
        else:
            self._selected_paths.add(path)
            thumb.set_selected(True)
        self._sync_selection_chrome()

    def _sync_selection_chrome(self):
        n = len(self._selected_paths)
        plural = "" if n == 1 else "s"
        self._lbl_sel_count.setText(f"{n} selected")
        # Dim the dot/count to grey at 0; bright red when active.
        if n > 0:
            self._sel_dot.setStyleSheet(
                "color:#E25563;font-size:16px;background:transparent;")
            self._lbl_sel_count.setStyleSheet(
                "color:#E8EFF5;font-size:13px;font-weight:700;"
                "background:transparent;")
        else:
            self._sel_dot.setStyleSheet(
                "color:#3A4D68;font-size:16px;background:transparent;")
            self._lbl_sel_count.setStyleSheet(
                "color:#A8BACB;font-size:13px;font-weight:700;"
                "background:transparent;")
        self._btn_remove.setEnabled(n > 0)
        self._btn_remove.setText(
            f"Remove {n} cell{plural}…" if n > 0 else "Remove selected…")
        self._btn_clear_sel.setEnabled(n > 0)

    # ── deletion flow ─────────────────────────────────────────────────────
    def _on_remove_clicked(self):
        """Open the confirmation dialog and, on accept, run the engine."""
        if not self._selected_paths:
            return
        # Late-import the deletion engine so a missing dependency cannot break
        # the panel at startup.
        try:
            from .cell_deletion import (
                parse_cell_identity as _pid,
                OutputFolders, build_deletion_plan, execute_deletion,
                CellDeletionConfirmDialog,
            )
        except Exception as exc:
            QMessageBox.warning(
                self, "Deletion unavailable",
                f"Cell deletion module failed to load:\n{exc}")
            return

        identities = []
        for p in self._selected_paths:
            ci = _pid(p)
            if ci is not None:
                identities.append(ci)
        if not identities:
            QMessageBox.information(
                self, "Nothing to remove",
                "None of the selected previews carry a per-cell identity.")
            return

        folders = OutputFolders.from_result(self._last_result)
        if not folders.out_folder:
            QMessageBox.warning(
                self, "Output folder unknown",
                "The segmentation output folder could not be resolved.\n"
                "Re-run segmentation before removing cells.")
            return

        plan = build_deletion_plan(identities, folders)
        if plan.n_cells == 0:
            QMessageBox.information(
                self, "Nothing to remove", "No artefacts matched the selection.")
            return

        dlg = CellDeletionConfirmDialog(plan, folders, parent=self)
        from PyQt6.QtWidgets import QDialog
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        # Show a wait cursor — the operation is brief but can touch tens of files.
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = execute_deletion(plan, folders)
        finally:
            QApplication.restoreOverrideCursor()

        # Feedback
        if result.ok and result.n_failed == 0:
            msg = (f"Removed {result.cells_removed} cell"
                   f"{'s' if result.cells_removed != 1 else ''} "
                   f"across {result.images_affected} image"
                   f"{'s' if result.images_affected != 1 else ''}.\n\n"
                   f"Artefacts moved to:\n{result.recycle_bin}\n\n"
                   f"CSV rows dropped: {result.csv_rows_removed}\n"
                   f"Masks updated:    {result.mask_updates}")
            QMessageBox.information(self, "Cells removed", msg)
        else:
            tail = "\n".join(result.failures[:8])
            extra = f"\n…and {len(result.failures) - 8} more" \
                if len(result.failures) > 8 else ""
            QMessageBox.warning(
                self, "Removed with warnings",
                f"Removed {result.cells_removed} cell(s) but "
                f"{result.n_failed} sub-operation(s) failed:\n\n{tail}{extra}\n\n"
                f"Recycle bin: {result.recycle_bin or '(not created)'}")

        # Clean up state + refresh
        self._selected_paths.clear()
        # Re-resolve paths from disk (the verification PNGs are now gone).
        self.load_from_result(self._last_result, self._last_seg_channel)
        # Notify parent
        n_remaining = len(self._paths)
        self.cells_changed.emit(result.cells_removed, n_remaining)

    # ── recycle-bin helper -------------------------------------------------
    def _update_recycle_visibility(self):
        """Show the 'Recycle bin' button only if a `.deleted/` folder exists."""
        masks_folder = (self._last_result or {}).get("masks_folder", "")
        if not masks_folder:
            self._btn_recycle.setVisible(False)
            return
        out = os.path.dirname(masks_folder)
        rb  = os.path.join(out, ".deleted")
        self._btn_recycle.setVisible(os.path.isdir(rb))

    def _open_recycle_bin(self):
        masks_folder = (self._last_result or {}).get("masks_folder", "")
        if not masks_folder:
            return
        rb = os.path.join(os.path.dirname(masks_folder), ".deleted")
        if not os.path.isdir(rb):
            QMessageBox.information(
                self, "Recycle bin empty",
                "No cells have been removed yet for this segmentation run.")
            return
        try:
            # v0.1.4: route through robust opener (handles Windows
            # network drives gracefully, copies to clipboard with
            # user-visible message on failure).
            if _open_in_fm is not None:
                _open_in_fm(rb, parent=self)
                return
            if sys.platform.startswith("win"):
                os.startfile(rb)             # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                import subprocess
                subprocess.Popen(["open", rb])
            else:
                import subprocess
                subprocess.Popen(["xdg-open", rb])
        except Exception as exc:
            QMessageBox.warning(self, "Could not open folder",
                                f"{rb}\n\n{exc}")

    # ── pagination ----------------------------------------------------------
    @staticmethod
    def _natural_sort_key(fp: str):
        name = os.path.basename(fp)
        return [int(t) if t.isdigit() else t.lower()
                for t in re.split(r"(\d+)", name)]

    def _prev(self):
        if self._page > 0:
            self._page -= 1
            self._refresh()

    def _next(self):
        if self._page < self._max_page():
            self._page += 1
            self._refresh()

    def _jump_to_page_input(self):
        """Read the page-input box and jump to that page (1-based)."""
        txt = self._page_input.text().strip()
        if not txt:
            return
        try:
            target = int(txt) - 1   # convert 1-based to 0-based
        except ValueError:
            return
        mp = self._max_page()
        target = max(0, min(target, mp))
        if target != self._page:
            self._page = target
            self._refresh()
        # Sync the box back to the canonical page number, in case of clamping.
        self._page_input.setText(str(self._page + 1))

    def _max_page(self) -> int:
        return max(0, (len(self._paths) - 1) // self.PAGE)

    def _refresh(self):
        # Clear existing grid items.  `deleteLater()` is async, so we also
        # unparent immediately — otherwise the old widget keeps painting at
        # its previous geometry until the event loop catches up (visible as
        # a "ghost" of the empty-state placeholder behind the new thumbs on
        # the first real load).
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item and item.widget():
                w = item.widget()
                w.setParent(None)
                w.deleteLater()
        self._page_thumbs.clear()

        n = len(self._paths)
        if n == 0:
            holder = QLabel(
                "No cell verification previews yet.\n\n"
                "Run segmentation with “Verification PNG” enabled\n"
                "to populate the per-cell preview grid here.")
            holder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            holder.setWordWrap(True)
            holder.setStyleSheet(
                "color:#5C7392;font-size:13px;background:transparent;"
                "font-style:italic;padding:30px;")
            self._grid.addWidget(holder, 0, 0, 1, self.COLS)
            self._lbl_count.setText("No cells loaded")
            # IMPORTANT: nav buttons stay enabled at all times (see below).
            # We simply update their "boundary" property so the stylesheet
            # paints them faded.  The click handlers (_prev / _next) are
            # bounds-checked and become safe no-ops when there is nothing
            # to navigate.
            self._set_nav_boundary(prev_at_edge=True, next_at_edge=True)
            self._page_input.setText("")
            self._lbl_page.setText("")
            self._sync_selection_chrome()
            return

        start = self._page * self.PAGE
        end   = min(start + self.PAGE, n)
        for k, fp in enumerate(self._paths[start:end]):
            row, col = divmod(k, self.COLS)
            thumb = self._make_thumb(fp, start + k + 1)
            self._grid.addWidget(thumb, row, col)
            self._page_thumbs[fp] = thumb

        self._lbl_count.setText(f"{n} cell previews")
        mp = self._max_page()
        self._lbl_page.setText(
            f"of {mp + 1}  ·  cells {start + 1}–{end}")
        self._page_input.setText(str(self._page + 1))
        # ── Navigation state (BUGFIX v3.1.3) ──────────────────────────────
        # Previously we called setEnabled(False) on Prev/Next at page
        # boundaries.  This created two problems on the user's machine:
        #
        #   1.  Qt stylesheet caching:  when ``setEnabled`` flipped from
        #       True→False→True across two ``_refresh`` calls (once on the
        #       initial empty load, then again after the worker emits its
        #       result), the ``:disabled`` pseudo-state did not always
        #       re-evaluate visually — buttons stayed painted faded even
        #       though ``isEnabled() == True``.  ``style().polish()`` is
        #       the documented fix.
        #   2.  Even when correctly painted, the user could not tell the
        #       difference between Qt's native disabled-look and an
        #       "I'm at the edge" hint.
        #
        # The robust solution: the buttons are NEVER toggled with
        # ``setEnabled`` after construction.  Instead we set a custom
        # ``boundary`` property that the stylesheet keys off — and the
        # click handlers are bounds-checked so clicking Next on the last
        # page (or Prev on the first) is a safe no-op.  This eliminates
        # the entire class of "looks disabled but isn't" / "is disabled
        # but should not be" bugs.
        self._set_nav_boundary(prev_at_edge=(self._page <= 0),
                               next_at_edge=(self._page >= mp))

        # Apply selection chrome to the freshly built page.
        for fp, t in self._page_thumbs.items():
            if fp in self._selected_paths:
                t.set_selected(True)
        self._sync_selection_chrome()

    def _make_thumb(self, fp: str, num: int) -> _CellThumb:
        T = self.THUMB
        thumb = _CellThumb(fp, self._label_from_filename(fp, num), T)
        try:
            px = self._make_pixmap(fp, T)
            thumb.set_pixmap(px)
        except Exception:
            thumb.set_pixmap(None, placeholder="?")
        thumb.clicked.connect(self._on_thumb_clicked)
        if fp in self._selected_paths:
            thumb.set_selected(True)
        return thumb

    @staticmethod
    def _label_from_filename(fp: str, num: int) -> str:
        name = os.path.basename(fp)
        m = re.search(r"_C(\d+)", name, flags=re.IGNORECASE)
        return f"#{int(m.group(1))}" if m else f"#{num}"

    @staticmethod
    def _scale_pixmap(px: QPixmap, thumb: int) -> QPixmap:
        return px.scaled(
            thumb, thumb,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    @staticmethod
    def _normalise_to_uint8(arr: np.ndarray) -> np.ndarray:
        arr = np.asarray(arr, dtype=np.float32)
        finite = arr[np.isfinite(arr)]
        if finite.size == 0:
            return np.zeros(arr.shape, dtype=np.uint8)
        lo = float(np.percentile(finite, 1.0))
        hi = float(np.percentile(finite, 99.8))
        if hi <= lo:
            hi = lo + 1.0
        return (np.clip((arr - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)

    @staticmethod
    def _make_pixmap(fp: str, thumb: int) -> Optional[QPixmap]:
        # PNG verification previews already contain the professional overlay;
        # load them directly to preserve colours exactly.
        if fp.lower().endswith((".png", ".jpg", ".jpeg")):
            px = QPixmap(fp)
            return CellVerificationWidget._scale_pixmap(px, thumb) if not px.isNull() else None

        raw = None
        if fp.lower().endswith((".tif", ".tiff")) and HAS_TIFFFILE:
            try:
                import tifffile as _tf
                raw = _tf.imread(fp)
            except Exception:
                raw = None
        if raw is None and HAS_CV2:
            try:
                import cv2 as _cv2
                r = _cv2.imread(fp, _cv2.IMREAD_UNCHANGED)
                if r is not None:
                    if r.ndim == 3 and r.shape[-1] >= 3:
                        r = _cv2.cvtColor(r, _cv2.COLOR_BGR2RGB)
                    raw = r
            except Exception:
                raw = None
        if raw is None:
            return None

        raw = np.asarray(raw)
        while raw.ndim > 2:
            if raw.ndim == 3 and raw.shape[-1] in (3, 4):
                break
            raw = np.max(raw, axis=0 if raw.shape[0] <= raw.shape[-1] else -1)

        if raw.ndim == 3 and raw.shape[-1] in (3, 4):
            rgb = raw[..., :3]
            if rgb.dtype != np.uint8:
                rgb = CellVerificationWidget._normalise_to_uint8(rgb)
            else:
                rgb = rgb.copy()
        else:
            img8 = CellVerificationWidget._normalise_to_uint8(raw)
            rgb = np.stack([img8, img8, img8], axis=-1)

        h, w = rgb.shape[:2]
        if h <= 0 or w <= 0:
            return None
        rgb = np.ascontiguousarray(rgb.astype(np.uint8))
        qi = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888)
        return CellVerificationWidget._scale_pixmap(QPixmap.fromImage(qi.copy()), thumb)





class SegWorker(QThread):
    """
    Background segmentation worker.

    Signals
    ───────
    progress     (int 0-100)
    log          (message: str, colour: str)
    result_ready (dict)
    finished     (bool success, str summary)
    """
    progress     = pyqtSignal(int)
    log          = pyqtSignal(str, str)
    result_ready = pyqtSignal(dict)
    finished     = pyqtSignal(bool, str)

    _TP_RE = re.compile(r'_[Tt](\d+)_', re.IGNORECASE)

    def __init__(self, params: dict):
        super().__init__()
        self.params  = params
        self._abort  = False

    def abort(self):
        self._abort = True

    def _log(self, msg: str, col: str = "#7ECFA0"):
        self.log.emit(msg, col)

    def _prog(self, v: int):
        self.progress.emit(min(100, max(0, int(v))))

    # ── entry point ───────────────────────────────────────────────────────
    def run(self):
        p = self.params
        try:
            method      = p["method"]
            seg_folder  = p["seg_folder"]
            ext_folder  = p["ext_folder"] or seg_folder
            out_folder  = p["out_folder"]
            ch_map      = p["channel_map"]
            ch_order    = p["channel_order"]
            seg_channel = p["seg_channel"]
            nuc_channel = p["nuc_channel"]
            is_live     = p["is_live"]

            self._log(f"▶  Starting segmentation  [{method}]  "
                      f"[mode: {'Live / Timelapse' if is_live else 'Fixed'}]")
            self._prog(2)

            os.makedirs(out_folder, exist_ok=True)
            os.makedirs(os.path.join(out_folder, "masks"),        exist_ok=True)
            os.makedirs(os.path.join(out_folder, "verification"), exist_ok=True)
            if p.get("save_verify", True):
                vc_dir = os.path.join(out_folder, "verification_cells")
                os.makedirs(vc_dir, exist_ok=True)
                # Prevent stale previews from earlier runs in the same output folder.
                for old_preview in glob.glob(os.path.join(vc_dir, "*.png")):
                    try:
                        os.remove(old_preview)
                    except Exception:
                        pass
            if p["save_cells"]:
                os.makedirs(os.path.join(out_folder, "cells"),    exist_ok=True)

            self._log("  🔍  Scanning for image files …")
            matched = self._match_files(seg_folder, ch_map, p["ch_pattern"])
            if not matched:
                self.finished.emit(False,
                    "No matched file sets found. Check folder, channel map, and pattern.")
                return

            total = len(matched)
            self._log(f"  ✓  {total} image set(s) found.")
            if is_live:
                tps = sorted({self._extract_timepoint(b) for b in matched})
                self._log(f"  🕐  Timepoints detected: {[t for t in tps if t is not None]}")
            self._prog(5)

            segmenter = self._build_segmenter(method, p)
            if segmenter is None:
                return

            ok, fail = 0, 0
            all_features: list = []
            all_summary_rows: list = []

            sorted_bases = sorted(matched.keys(),
                                   key=lambda b: (self._extract_timepoint(b) or 0, b))

            # ── Test / preview mode  (added v0.2.2) ──────────────────────
            # When the user clicked "Test Segmentation" instead of the full
            # "Run Segmentation" button, we segment only the first N images,
            # write to a temp folder, and never touch the pipeline context
            # (handled in the panel's _on_preview_result handler).  This makes
            # iterative parameter tuning cheap: ~5 seconds instead of minutes,
            # and absolutely no risk of clobbering a real output folder or
            # sending stale masks downstream to Morphology / Polarity.
            #
            # The flag is named "preview_mode" internally because that's the
            # accurate technical term — the user-facing label says "Test".
            if p.get("preview_mode"):
                n_prev = max(1, int(p.get("preview_n_images", 5)))
                full_avail = len(sorted_bases)
                sorted_bases = sorted_bases[:n_prev]
                total = len(sorted_bases)
                if full_avail <= n_prev:
                    self._log(
                        f"  🔬  TEST MODE — only {full_avail} image(s) "
                        f"available, testing all of them. Outputs go to a "
                        f"temporary folder and will NOT be forwarded to "
                        f"downstream stages.",
                        "#F0A500")
                else:
                    self._log(
                        f"  🔬  TEST MODE — segmenting first {total} of "
                        f"{full_avail} image(s). Outputs go to a temporary "
                        f"folder and will NOT be forwarded to downstream "
                        f"stages.",
                        "#F0A500")

            # ── Parallelism decision  (added v0.2) ───────────────────────
            # NumPy / SciPy / scikit-image / tifffile all release the GIL
            # during their heavy operations, so a ThreadPool gives real
            # speedups for classical methods with NO pickling cost and
            # NO model duplication. For Cellpose / StarDis the underlying
            # model isn't trivially thread-safe (PyTorch keeps per-thread
            # CUDA state, and on a single GPU only one inference truly
            # runs at a time anyway), so we stay serial there — those
            # users should bump `batch_size` instead, which exposes the
            # model's own intra-batch parallelism.
            n_workers_req = max(1, int(p.get("n_workers", 1)))
            is_classical_method = (segmenter.get("type") == "classical")
            use_threads = (n_workers_req > 1) and is_classical_method
            n_workers = n_workers_req if use_threads else 1

            if use_threads:
                self._log(
                    f"  ⚡  Parallel mode: {n_workers} worker thread(s) "
                    f"(classical method). Speedup depends on workload: "
                    f"GIL-releasing steps (gaussian, threshold, opening, closing, "
                    f"tifffile I/O) parallelise well; Python-level steps "
                    f"(regionprops, region selection) do not.",
                    "#00C9A7")
            elif n_workers_req > 1 and not is_classical_method:
                self._log(
                    f"  ⓘ  Workers requested = {n_workers_req}, but "
                    f"{segmenter.get('type','?')} models stay serial "
                    f"(use Batch size for GPU parallelism instead).",
                    "#6A8298")
            else:
                self._log("  ⓘ  Serial mode (1 worker).", "#6A8298")

            # Helper to record one frame's result into the running totals.
            # Reused by both the serial and parallel paths so the accounting
            # logic stays in exactly one place.
            def _record_result(base: str, result: Optional[dict],
                               err: Optional[BaseException] = None) -> None:
                nonlocal ok, fail
                tp = self._extract_timepoint(base)
                if err is not None:
                    fail += 1
                    self._log(f"    ✗  {base}: {err}", "#FF6B6B")
                    self._log(traceback.format_exc(), "#FF6B6B")
                    all_summary_rows.append({
                        "base_name": base, "timepoint": tp or "",
                        "cell_count": 0,   "status": f"error: {err}",
                    })
                elif result:
                    ok += 1
                    all_features.extend(result.get("features", []))
                    all_summary_rows.append({
                        "base_name":  base,
                        "timepoint":  tp if tp is not None else "",
                        "cell_count": result.get("cells", 0),
                        "status":     "ok",
                    })
                else:
                    fail += 1
                    all_summary_rows.append({
                        "base_name": base, "timepoint": tp or "",
                        "cell_count": 0,   "status": "failed",
                    })

            if use_threads:
                # ── Parallel path ────────────────────────────────────────
                from concurrent.futures import ThreadPoolExecutor, as_completed
                t_start = time.time()
                with ThreadPoolExecutor(max_workers=n_workers,
                                         thread_name_prefix="cellpolaris-seg") as ex:
                    fut_to_base = {}
                    for base in sorted_bases:
                        if self._abort:
                            break
                        fut = ex.submit(
                            self._process_one,
                            base, matched[base], segmenter, method, p,
                            seg_folder, ext_folder, out_folder,
                            ch_order, seg_channel, nuc_channel,
                        )
                        fut_to_base[fut] = base

                    completed = 0
                    for fut in as_completed(fut_to_base):
                        base = fut_to_base[fut]
                        completed += 1
                        if self._abort:
                            # Cancel everything still pending — already-running
                            # work will finish quickly because each frame is
                            # tiny relative to the whole batch.
                            for pending in fut_to_base:
                                if not pending.done():
                                    pending.cancel()
                            self._log("⛔  Aborted by user.", "#FF6B6B")
                            break

                        pct = 5 + int(90 * completed / total)
                        self._prog(pct)
                        short = base[-60:] if len(base) > 60 else base
                        tp = self._extract_timepoint(base)
                        tp_str = f"  [T{tp:04d}]" if tp is not None else ""
                        self._log(f"  [{completed}/{total}]{tp_str}  {short}")

                        try:
                            result = fut.result()
                            _record_result(base, result)
                        except Exception as e:
                            _record_result(base, None, err=e)

                        # Per-batch GC keeps memory steady when running
                        # thousands of frames.
                        if completed % max(8, n_workers * 2) == 0:
                            gc.collect()

                elapsed = max(time.time() - t_start, 1e-6)
                self._log(
                    f"  ⚡  Parallel pass complete: "
                    f"{ok + fail}/{total} frames in {elapsed:.1f}s "
                    f"→ {(ok + fail)/elapsed:.1f} frames/s "
                    f"on {n_workers} thread(s).",
                    "#00C9A7")
            else:
                # ── Serial path (original, byte-for-byte preserved) ─────
                for i, base in enumerate(sorted_bases, 1):
                    if self._abort:
                        self._log("⛔  Aborted by user.", "#FF6B6B")
                        break

                    pct = 5 + int(90 * (i - 1) / total)
                    self._prog(pct)
                    short = base[-60:] if len(base) > 60 else base
                    tp = self._extract_timepoint(base)
                    tp_str = f"  [T{tp:04d}]" if tp is not None else ""
                    self._log(f"  [{i}/{total}]{tp_str}  {short}")

                    try:
                        result = self._process_one(
                            base, matched[base], segmenter, method, p,
                            seg_folder, ext_folder, out_folder,
                            ch_order, seg_channel, nuc_channel
                        )
                        _record_result(base, result)
                    except Exception as e:
                        _record_result(base, None, err=e)

                    gc.collect()

            cells_csv = ""
            if p["save_csv"] and all_features:
                cells_csv = self._save_csv(all_features, out_folder)

            summary_csv = self._save_summary(all_summary_rows, out_folder)

            self._prog(100)
            summary = (f"✓  Done — {ok} succeeded, {fail} failed "
                       f"out of {total} image set(s).")
            col = "#00C9A7" if fail == 0 else "#F0A500"
            self._log(summary, col)
            if summary_csv:
                self._log(f"  📋  Summary CSV: {summary_csv}")

            self.result_ready.emit({
                "masks_folder": os.path.join(out_folder, "masks"),
                "cells_folder": os.path.join(out_folder, "cells"),
                "cells_mask_folder": os.path.join(out_folder, "cells", "masks"),
                "cell_verification_folder": (
                    os.path.join(out_folder, "verification_cells")
                    if p.get("save_verify", True) else ""
                ),
                "cells_csv":    cells_csv,
                "summary_csv":  summary_csv,
                "cell_count":   sum(r["cell_count"] for r in all_summary_rows),
                "ok":           ok,
                "fail":         fail,
                "total":        total,
                "is_live":      is_live,
                "preview_mode": bool(p.get("preview_mode", False)),
            })
            self.finished.emit(fail == 0, summary)

        except Exception as e:
            self._log(f"✗  Fatal error: {e}", "#FF6B6B")
            self._log(traceback.format_exc(), "#FF6B6B")
            self.finished.emit(False, str(e))

    # ═════════════════════════════════════════════════════════════════════
    #  File matching
    # ═════════════════════════════════════════════════════════════════════

    def _match_files(self, folder: str, ch_map: dict, ch_pattern: str) -> dict:
        groups: dict = defaultdict(dict)
        pat = re.compile(ch_pattern, re.IGNORECASE)
        all_files = []
        for ext in ("*.tif", "*.tiff", "*.TIF", "*.TIFF"):
            all_files.extend(glob.glob(os.path.join(folder, ext)))
        self._log(f"    Total files found: {len(all_files)}")

        # === CellPolariS dynamic-channel patch (merged from v3.0 upgraded) ===
        # Case-insensitive channel lookup: support 'w00'/'W00' and 'C1'/'c1'
        # equivalently. Also support the legacy convention where the user
        # typed e.g. 'C1' and the regex captures only the digits ('1'), and
        # the new convention where the user's keys are 'w00' but the regex
        # captures just '00'.  We cascade through: full tag → digits → zero-
        # padded digits, so any of these resolve to the same channel name.
        ch_lookup: dict = {}
        for k, v in ch_map.items():
            ch_lookup[str(k).strip().lower()] = v
            # Numeric-only fallback (regex captured digits without prefix).
            digits = re.sub(r"\D", "", str(k))
            if digits:
                ch_lookup[digits.lstrip("0") or "0"] = v
                ch_lookup[digits.zfill(2)] = v  # zero-padded form

        for fp in all_files:
            fname = os.path.basename(fp)
            m = pat.search(fname)
            if not m:
                continue
            raw = m.group(1)
            # Try full tag (case-insensitive) first, then fall back to digits.
            key = raw.lower()
            if key not in ch_lookup:
                digits = re.sub(r"\D", "", raw)
                key = digits.lstrip("0") or digits or key
            base = fname[: m.start()].rstrip("_").rstrip(".")
            name = ch_lookup.get(key)
            if name is None:
                name = ch_lookup.get(raw.lower())
            if name is None:
                continue
            groups[base][name] = fp

        expected = set(ch_map.values())
        matched  = {k: v for k, v in groups.items()
                    if set(v.keys()) == expected}
        self._log(f"    Matched complete sets: {len(matched)}")
        return matched

    @staticmethod
    def _extract_timepoint(base: str) -> Optional[int]:
        m = re.search(r'[_\-][Tt](\d+)[_\-]', base)
        return int(m.group(1)) if m else None

    # ═════════════════════════════════════════════════════════════════════
    #  Segmenter construction
    # ═════════════════════════════════════════════════════════════════════

    def _build_segmenter(self, method: str, p: dict) -> Optional[dict]:

        if method in ("Cellpose", "CellposeSAM"):
            if not HAS_CELLPOSE:
                self._log("✗  Cellpose not installed.  Run: pip install cellpose", "#FF6B6B")
                self.finished.emit(False, "Cellpose not installed.")
                return None
            try:
                from cellpose import models
                try:
                    from cellpose import version as cpv
                    is_v4 = cpv.startswith("4.")
                except Exception:
                    is_v4 = False

                use_gpu = False
                if p.get("use_gpu", False) and HAS_TORCH:
                    import torch
                    use_gpu = torch.cuda.is_available()
                    if not use_gpu:
                        self._log("  ⚠  GPU requested but CUDA not available — "
                                  "falling back to CPU.", "#F0A500")

                model_name = ("cpsam" if method == "CellposeSAM"
                              else p.get("cp_model", "cyto3"))

                model = None
                for name in [model_name, "cyto3", "cyto2"]:
                    try:
                        self._log(f"  🔬  Loading Cellpose model: {name} "
                                  f"({'GPU' if use_gpu else 'CPU'})")
                        model = models.CellposeModel(
                            pretrained_model=name, gpu=use_gpu)
                        self._log(f"  ✓  Model '{name}' loaded.")
                        break
                    except Exception as e:
                        self._log(f"  ⚠  Could not load '{name}': {e}", "#F0A500")

                if model is None:
                    self.finished.emit(False, "No Cellpose model could be loaded.")
                    return None
                return {"type": "cellpose", "model": model, "is_v4": is_v4}

            except Exception as e:
                self._log(f"✗  Cellpose init failed: {e}", "#FF6B6B")
                self.finished.emit(False, str(e))
                return None

        elif method == "StarDist":
            if not HAS_STARDIST:
                self._log("✗  StarDist not installed.  Run: pip install stardist", "#FF6B6B")
                self.finished.emit(False, "StarDist not installed.")
                return None
            try:
                from stardist.models import StarDist2D
                sd_model = p.get("sd_model", "2D_versatile_fluo")
                self._log(f"  🌟  Loading StarDist model: {sd_model}")
                model = StarDist2D.from_pretrained(sd_model)
                self._log("  ✓  StarDist model loaded.")
                return {"type": "stardist", "model": model}
            except Exception as e:
                self._log(f"✗  StarDist init failed: {e}", "#FF6B6B")
                self.finished.emit(False, str(e))
                return None

        elif method in ("Auto Threshold (Otsu)", "Manual Threshold", "Watershed",
                        "Live Cell – Fixed Threshold", "Live Cell – Auto Otsu",
                        "Live Cell – Otsu + Morphology"):
            if not HAS_SKIMAGE:
                self._log("✗  scikit-image not installed.  "
                          "Run: pip install scikit-image", "#FF6B6B")
                self.finished.emit(False, "scikit-image not installed.")
                return None
            # Report OpenCV availability for live-cell methods
            if "Live Cell" in method:
                if HAS_CV2:
                    self._log("  ✓  OpenCV (cv2) detected — using contour-based hole fill.")
                else:
                    self._log("  ⚠  OpenCV not found — using scipy binary_fill_holes instead.\n"
                              "      Install with: pip install opencv-python", "#F0A500")
            return {"type": "classical", "method": method}

        self._log(f"✗  Unknown method: {method}", "#FF6B6B")
        self.finished.emit(False, f"Unknown method: {method}")
        return None

    # ═════════════════════════════════════════════════════════════════════
    #  Process one image set
    # ═════════════════════════════════════════════════════════════════════

    def _process_one(self, base: str, ch_files: dict, segmenter: dict,
                     method: str, p: dict,
                     seg_folder: str, ext_folder: str, out_folder: str,
                     ch_order: list, seg_channel: str,
                     nuc_channel: Optional[str]) -> Optional[dict]:

        if HAS_TIFFFILE:
            import tifffile as _tf
            _read = _tf.imread
        else:
            import skimage.io as _sio
            _read = _sio.imread

        multi = []
        multi_src_dtypes = []          # ← track source dtype per channel
        for ch in ch_order:
            fp = ch_files.get(ch)
            if fp is None:
                self._log(f"    ⚠  Channel '{ch}' missing for {base}", "#F0A500")
                return None
            raw = _read(fp)
            multi_src_dtypes.append(raw.dtype)
            img = raw.astype(np.float32)
            while img.ndim > 2:
                img = np.max(img, axis=0 if img.shape[0] <= img.shape[-1] else -1)
            multi.append(img)
        multi = np.stack(multi, axis=0)   # (C, H, W)

        seg_idx = ch_order.index(seg_channel) if seg_channel in ch_order else 0
        seg_img = multi[seg_idx]
        # Preserve the unprocessed segmentation-channel slice for verification.
        # The displayed previews should include the original local background,
        # even when BG subtraction or live-cell enhancement is used for detection.
        raw_seg_img = np.array(seg_img, copy=True)

        nuc_img = None
        if nuc_channel and nuc_channel in ch_order:
            nuc_img = multi[ch_order.index(nuc_channel)]

        if p.get("bg_sub", False):
            bg_val = float(p.get("bg_val", 0))
            seg_img = np.clip(seg_img - bg_val, 0, None)
            if nuc_img is not None:
                nuc_img = np.clip(nuc_img - bg_val, 0, None)

        is_live = p.get("is_live", False)
        if is_live and segmenter["type"] in ("cellpose", "stardist"):
            seg_img = self._enhance_live_cell(seg_img, p)

        masks = self._segment(seg_img, nuc_img, segmenter, p)
        if masks is None:
            return None

        n_raw = int(len(np.unique(masks)) - 1)

        # ── Live post-processing for Cellpose/StarDist methods ────────────
        # (Live Cell threshold methods handle this internally)
        if is_live and segmenter["type"] in ("cellpose", "stardist"):
            masks = self._postprocess_live_cell(masks, p)
            n_kept = int(len(np.unique(masks)) - 1)
            self._log(
                f"    Live-cell post-process: {n_raw} raw → {n_kept} kept "
                f"(fill={p.get('live_fill_holes', True)}, keep={p.get('live_n_keep', 1)})"
            )

        masks = self._filter(masks, multi, p)
        n_after = int(len(np.unique(masks)) - 1)
        self._log(f"    cells: raw={n_raw}  after-filter={n_after}")

        from skimage.measure import label as sk_label
        masks = sk_label(masks > 0).astype(np.uint16)

        self._save_mask(masks, base, out_folder)
        if p.get("save_verify", True):
            # Whole-image overview plus single-cell raw-context previews.
            self._save_verification(raw_seg_img, masks, base, out_folder)
            self._save_cell_verification_crops(
                raw_seg_img, masks, base, out_folder,
                pad=int(p.get("cell_pad", 15))
            )

        features = []
        if p.get("save_cells", False):
            ext_ch = self._find_ext_files(base, ext_folder, p["channel_map"], p["ch_pattern"])
            if ext_ch:
                _r2 = (lambda fp: __import__("tifffile").imread(fp)) if HAS_TIFFFILE \
                      else (lambda fp: __import__("skimage.io", fromlist=["imread"]).imread(fp))
                ext_list = []
                extract_src_dtypes = list(multi_src_dtypes)   # start with seg dtypes
                for idx_ch, ch in enumerate(ch_order):
                    fp2 = ext_ch.get(ch)
                    if fp2:
                        raw2 = _r2(fp2)
                        extract_src_dtypes[idx_ch] = raw2.dtype
                        img2 = raw2.astype(np.float32)
                        while img2.ndim > 2:
                            img2 = np.max(img2, axis=0 if img2.shape[0] <= img2.shape[-1] else -1)
                        ext_list.append(img2)
                    else:
                        ext_list.append(np.zeros_like(multi[0]))
                ext_multi = np.stack(ext_list, axis=0)
            else:
                ext_multi = multi
                extract_src_dtypes = multi_src_dtypes
            self._extract_cells(masks, ext_multi, ch_order, base, out_folder, p,
                                src_dtypes=extract_src_dtypes)

        if p.get("save_csv", True):
            features = self._collect_features(masks, multi, ch_order, base)

        return {"cells": n_after, "features": features}

    # ═════════════════════════════════════════════════════════════════════
    #  Segmentation dispatch
    # ═════════════════════════════════════════════════════════════════════

    def _segment(self, seg_img: np.ndarray, nuc_img, segmenter: dict,
                 p: dict) -> Optional[np.ndarray]:
        stype = segmenter["type"]

        # ── CELLPOSE ─────────────────────────────────────────────────────
        if stype == "cellpose":
            model   = segmenter["model"]
            is_v4   = segmenter["is_v4"]
            is_live = p.get("is_live", False)

            diam    = p.get("cp_diam") or None
            cprob   = float(p.get("cp_cellprob", -0.5))
            flow    = float(p.get("cp_flow",      0.4))
            min_sz  = int(p.get("cp_min_size",    50))
            batch   = int(p.get("cp_batch",        8))

            if is_live:
                cprob   = float(p.get("live_cp_cellprob", -2.0))
                flow    = float(p.get("live_cp_flow",      0.8))
                nuc_img = None   # whole-cell mode for live

            if nuc_img is not None:
                inp      = (np.stack([seg_img, nuc_img], axis=-1) if is_v4
                            else np.stack([seg_img, nuc_img], axis=0))
                channels = [1, 2]
            else:
                inp      = seg_img
                channels = [0, 0]

            try:
                import inspect
                sig    = inspect.signature(model.eval).parameters
                kwargs = dict(normalize=True, batch_size=batch,
                              cellprob_threshold=cprob, flow_threshold=flow,
                              channels=channels)
                if diam and "diameter" in sig:
                    kwargs["diameter"] = diam
                if "min_size" in sig:
                    kwargs["min_size"] = min_sz
                if "tile" in sig:
                    kwargs["tile"] = True
                out   = model.eval(inp, **{k: v for k, v in kwargs.items() if k in sig})
                masks = out[0] if isinstance(out, tuple) else out
                return np.asarray(masks, dtype=np.uint16)
            except Exception as e:
                self._log(f"    ✗  Cellpose eval error: {e}", "#FF6B6B")
                return None

        # ── STARDIST ─────────────────────────────────────────────────────
        elif stype == "stardist":
            model = segmenter["model"]
            try:
                from csbdeep.utils import normalize as csb_norm
                img_n = csb_norm(seg_img, 1, 99.8)
                labels, _ = model.predict_instances(img_n)
                return labels.astype(np.uint16)
            except Exception as e:
                self._log(f"    ✗  StarDist error: {e}", "#FF6B6B")
                return None

        # ── CLASSICAL ────────────────────────────────────────────────────
        elif stype == "classical":
            method = segmenter["method"]
            try:
                if method in ("Live Cell – Fixed Threshold",
                              "Live Cell – Auto Otsu",
                              "Live Cell – Otsu + Morphology"):
                    # ── Dedicated live-cell single-object pipeline ────────
                    return self._segment_live_classical(seg_img, p, method)
                else:
                    # ── Enhanced fixed-cell classical pipeline ────────────
                    return self._segment_fixed_classical(seg_img, p, method)
            except Exception as e:
                self._log(f"    ✗  Classical error: {e}", "#FF6B6B")
                self._log(traceback.format_exc(), "#FF6B6B")
                return None

        return None

    # ═════════════════════════════════════════════════════════════════════
    #  Live-cell single-object threshold pipeline
    #        Based on Dm_SOP_live-cell.ipynb
    #          • Cell 0  →  segmentation_largest_region()      (fixed thr)
    #          • Cell 2  →  otsu_segmentation_largest_region()  (Otsu+morph)
    # ═════════════════════════════════════════════════════════════════════

    def _segment_live_classical(self, seg_img: np.ndarray,
                                 p: dict, method: str) -> np.ndarray:
        """
        Dedicated live-cell segmentation for single-object frames.

        Pipeline
        ────────
        1. (Optional) Normalise to uint8  — puts all images on the same 0-255 scale
           so the fixed threshold is meaningful regardless of original bit depth.
        2. Threshold
           • Fixed             — user-specified cutoff (default 16 on uint8 scale)
           • Auto Otsu         — skimage Otsu on the uint8-normalised image
           • Otsu + Morphology — cv2.GaussianBlur(kernel) → cv2 Otsu →
                                 cv2.morphologyEx(MORPH_CLOSE, kernel)
                                 (matches notebook Cell 2 exactly)
        3. Label connected components.
        4. Select region(s):
           • "Largest"           — keep N largest by area (legacy)
           • "Largest + Centered" — score = area × (1 − d_norm), where
                                   d_norm = ||centroid − image_centre|| /
                                            half_diagonal.  Penalises bright
                                            debris near the frame edges.
        5. Fill holes
           • OpenCV contour-based fill  (when cv2 is available)  — most robust
             for irregular cell shapes; matches the SOP notebook exactly.
           • scipy binary_fill_holes    (fallback when cv2 absent)
        """
        from skimage.measure import label as sk_label, regionprops

        normalize_u8  = bool(p.get("live_cl_normalize_uint8", True))
        thr_val       = int(p.get("live_cl_thr", 16))
        opencv_fill   = bool(p.get("live_cl_opencv_fill", True)) and HAS_CV2
        n_keep        = int(p.get("live_n_keep", 1))
        sel_mode      = str(p.get("live_cl_selection", "Largest"))
        # Otsu + Morphology kernel sizes (odd ints; default 5 as in notebook)
        gauss_k       = int(p.get("live_cl_gauss_k", 5))
        close_k       = int(p.get("live_cl_close_k", 5))
        if gauss_k % 2 == 0:   gauss_k += 1       # cv2 requires odd kernels
        if close_k <= 0:       close_k  = 1

        is_otsu_morph = ("Otsu + Morphology" in method)

        img = seg_img.copy().astype(np.float32)

        # ── 1.  Normalize to uint8 ────────────────────────────────────────
        if normalize_u8:
            mn, mx = float(img.min()), float(img.max())
            if mx > mn:
                if HAS_CV2:
                    import cv2 as _cv2
                    img_u8 = _cv2.normalize(img, None, 0, 255,
                                            _cv2.NORM_MINMAX).astype(np.uint8)
                else:
                    img_u8 = ((img - mn) / (mx - mn) * 255).astype(np.uint8)
            else:
                img_u8 = np.zeros_like(img, dtype=np.uint8)
        else:
            img_u8 = img.astype(np.uint8)

        # ── 2.  Threshold ─────────────────────────────────────────────────
        if is_otsu_morph:
            # ── 2a. cv2 Otsu after Gaussian blur (Dm_SOP Cell 2 pipeline) ─
            if not HAS_CV2:
                # Graceful fallback: emulate the same pipeline using skimage
                from skimage.filters import threshold_otsu, gaussian
                self._log("    ⚠  cv2 unavailable for Otsu+Morphology — "
                          "using skimage Gaussian + Otsu fallback.", "#F0A500")
                sigma = max(0.5, gauss_k / 6.0)   # k≈6σ rule of thumb
                img_blur = (gaussian(img_u8, sigma=sigma,
                                     preserve_range=True)).astype(np.uint8)
                t = float(threshold_otsu(img_blur))
                binary_u8 = (img_blur > t).astype(np.uint8) * 255
                # Morphological closing via skimage
                from skimage.morphology import binary_closing, square
                binary_u8 = (binary_closing(binary_u8 > 0,
                                            footprint=square(close_k))
                             .astype(np.uint8) * 255)
                self._log(f"    Live-cell Otsu+Morph threshold (skimage) = {t:.1f}")
            else:
                import cv2 as _cv2
                img_blur = _cv2.GaussianBlur(img_u8, (gauss_k, gauss_k), 0)
                t, binary_u8 = _cv2.threshold(
                    img_blur, 0, 255,
                    _cv2.THRESH_BINARY + _cv2.THRESH_OTSU)
                kernel = np.ones((close_k, close_k), np.uint8)
                binary_u8 = _cv2.morphologyEx(
                    binary_u8, _cv2.MORPH_CLOSE, kernel, iterations=1)
                self._log(f"    Live-cell Otsu+Morph threshold (cv2) = {t:.1f} "
                          f"[gauss={gauss_k}, close={close_k}]")
            binary = binary_u8 > 0

        elif "Auto Otsu" in method:
            from skimage.filters import threshold_otsu
            thr_val = float(threshold_otsu(img_u8))
            self._log(f"    Live-cell Otsu threshold (uint8) = {thr_val:.1f}")
            binary = img_u8 > thr_val

        else:
            # Fixed Threshold
            binary = img_u8 > thr_val

        # ── 3.  Label ────────────────────────────────────────────────────
        labeled = sk_label(binary)
        regions = regionprops(labeled)

        if not regions:
            self._log("    ⚠  No regions detected after thresholding.", "#F0A500")
            return np.zeros_like(labeled, dtype=np.uint16)

        # ── 4.  Region selection ─────────────────────────────────────────
        H, W = labeled.shape[:2]
        cy_img, cx_img = (H - 1) / 2.0, (W - 1) / 2.0
        half_diag = float(np.hypot(H, W) / 2.0) or 1.0

        def _centeredness(r):
            ry, rx = r.centroid
            d = float(np.hypot(ry - cy_img, rx - cx_img))
            return max(0.0, 1.0 - d / half_diag)        # 1=centre, 0=corner

        if "Centered" in sel_mode:
            # score combines area and centeredness
            scored = sorted(
                regions,
                key=lambda r: r.area * _centeredness(r),
                reverse=True)
            top_regions = scored[:n_keep]
            chosen = top_regions[0]
            self._log(
                f"    Live-cell [Largest+Centered]: {len(regions)} region(s) → "
                f"keeping {len(top_regions)} | "
                f"chosen area={chosen.area}px, "
                f"centeredness={_centeredness(chosen):.3f}")
        else:
            top_regions = sorted(regions, key=lambda r: r.area, reverse=True)[:n_keep]
            self._log(
                f"    Live-cell [Largest]: {len(regions)} region(s) found → "
                f"keeping {len(top_regions)}")

        # ── 5.  Fill holes and build output ──────────────────────────────
        out = np.zeros_like(labeled, dtype=np.uint16)
        for new_id, r in enumerate(top_regions, 1):
            cell_mask = (labeled == r.label)

            if opencv_fill:
                # OpenCV contour-based fill — identical to SOP notebook
                import cv2 as _cv2
                contour_src = (cell_mask * 255).astype(np.uint8)
                contours, _ = _cv2.findContours(
                    contour_src, _cv2.RETR_EXTERNAL, _cv2.CHAIN_APPROX_SIMPLE)
                if contours:
                    largest_c = max(contours, key=_cv2.contourArea)
                    filled = np.zeros_like(cell_mask, dtype=np.uint8)
                    _cv2.drawContours(filled, [largest_c], -1, 1, thickness=-1)
                    out[filled > 0] = new_id
                    self._log(f"    Region {new_id}: area={r.area}px "
                              f"→ filled area={int(filled.sum())}px (OpenCV)")
                else:
                    out[cell_mask] = new_id
            else:
                # scipy fallback
                from scipy.ndimage import binary_fill_holes
                filled = binary_fill_holes(cell_mask)
                out[filled] = new_id
                self._log(f"    Region {new_id}: area={r.area}px "
                          f"→ filled area={int(filled.sum())}px (scipy)")

        return out.astype(np.uint16)

    # ═════════════════════════════════════════════════════════════════════
    #  NEW — Enhanced fixed-cell classical pipeline
    #        Based on Neural_Cell_Segmentation_Otsu notebook
    # ═════════════════════════════════════════════════════════════════════

    def _segment_fixed_classical(self, seg_img: np.ndarray,
                                  p: dict, method: str) -> np.ndarray:
        """
        Enhanced classical segmentation with full morphological pipeline.

        Pipeline (matches Neural_Cell_Segmentation notebook):
        1. Normalise to [0, 1] float
        2. Gaussian smoothing  (configurable sigma, default 1.0)
        3. Threshold           (Otsu auto or manual)
        4. Binary Opening      (removes small bright noise; disk radius configurable)
        5. Binary Closing      (fills small gaps; disk radius configurable)
        6. Fill holes          (removes internal holes from cell bodies)
        7. Label + size filter
        8. (Watershed mode) distance-transform watershed for touching cells
        """
        from skimage.filters import threshold_otsu
        from skimage.measure import label as sk_label, regionprops
        from skimage.morphology import remove_small_objects

        img = seg_img.astype(np.float32)
        mn, mx = float(img.min()), float(img.max())

        # ── 1.  Normalise to [0, 1] ───────────────────────────────────────
        img_norm = (img - mn) / (mx - mn + 1e-10)

        # ── 2.  Gaussian smooth ───────────────────────────────────────────
        sigma = float(p.get("cl_smooth_sigma", 1.0))
        if sigma > 0 and HAS_SKIMAGE:
            from skimage.filters import gaussian
            img_smooth = gaussian(img_norm, sigma=sigma)
        else:
            img_smooth = img_norm

        # ── 3.  Threshold ─────────────────────────────────────────────────
        if method == "Manual Threshold":
            # Map the raw threshold value into the [0, 1] normalised space
            thr_raw = float(p.get("manual_thr", 128))
            thr = (thr_raw - mn) / (mx - mn + 1e-10)
            self._log(f"    Manual threshold = {thr_raw} ({thr:.4f} normalised)")
        else:
            thr = threshold_otsu(img_smooth)
            self._log(f"    Otsu threshold = {thr:.4f} (normalised)")

        binary = img_smooth > thr

        # ── 4.  Binary Opening ────────────────────────────────────────────
        open_r = int(p.get("cl_open_radius", 2))
        if open_r > 0:
            from skimage.morphology import binary_opening, disk as sk_disk
            binary = binary_opening(binary, sk_disk(open_r))
            self._log(f"    Binary opening  (radius={open_r})")

        # ── 5.  Binary Closing ────────────────────────────────────────────
        close_r = int(p.get("cl_close_radius", 3))
        if close_r > 0:
            from skimage.morphology import binary_closing, disk as sk_disk
            binary = binary_closing(binary, sk_disk(close_r))
            self._log(f"    Binary closing  (radius={close_r})")

        # ── 6.  Fill holes ────────────────────────────────────────────────
        if bool(p.get("cl_fill_holes", True)):
            from scipy.ndimage import binary_fill_holes
            binary = binary_fill_holes(binary)

        # ── 7. / 8.  Watershed ───────────────────────────────────────────
        if method == "Watershed":
            from scipy import ndimage as ndi
            from skimage.feature import peak_local_max
            from skimage.segmentation import watershed

            dist = ndi.distance_transform_edt(binary)
            coords = peak_local_max(
                dist,
                min_distance=int(p.get("ws_min_dist", 10)),
                labels=binary)
            marker_arr = np.zeros(dist.shape, dtype=bool)
            if coords.size:
                marker_arr[tuple(coords.T)] = True
            markers = sk_label(marker_arr)
            masks = watershed(-dist, markers, mask=binary)
        else:
            masks = sk_label(binary)

        # ── Size filter ───────────────────────────────────────────────────
        min_sz  = int(p.get("cp_min_size", 50))
        max_area = p.get("flt_max_area")
        max_area = int(max_area) if max_area else None

        if max_area is not None:
            filtered = np.zeros_like(masks)
            new_id = 1
            for r in regionprops(masks):
                if min_sz <= r.area <= max_area:
                    filtered[masks == r.label] = new_id
                    new_id += 1
            masks = filtered
        else:
            masks_bool = remove_small_objects(masks.astype(bool), min_size=min_sz)
            masks = sk_label(masks_bool)

        # ── Region selection  (single-cell-per-frame option) ─────────────
        # Final post-step: when the user knows each frame contains exactly
        # one true cell, collapse the label image to a single region using
        # either largest-area or area-weighted-centeredness. The scoring
        # formula here matches _segment_live_classical exactly so the two
        # pipelines stay consistent.
        sel_mode = str(p.get("cl_region_selection", "All regions"))
        if sel_mode != "All regions":
            regions = regionprops(masks)
            if len(regions) > 1:
                H, W = masks.shape[:2]
                cy_img, cx_img = (H - 1) / 2.0, (W - 1) / 2.0
                half_diag = float(np.hypot(H, W) / 2.0) or 1.0

                def _centeredness(r):
                    ry, rx = r.centroid
                    d = float(np.hypot(ry - cy_img, rx - cx_img))
                    return max(0.0, 1.0 - d / half_diag)   # 1=centre, 0=corner

                if "Centered" in sel_mode:
                    chosen = max(regions,
                                 key=lambda r: r.area * _centeredness(r))
                    self._log(
                        f"    Region selection [Single largest + Centered]: "
                        f"{len(regions)} region(s) → keeping 1 | "
                        f"chosen area={chosen.area}px, "
                        f"centeredness={_centeredness(chosen):.3f}")
                else:
                    chosen = max(regions, key=lambda r: r.area)
                    self._log(
                        f"    Region selection [Single largest]: "
                        f"{len(regions)} region(s) → keeping 1 | "
                        f"chosen area={chosen.area}px")
                # Keep only the chosen region; relabel as a single object.
                single = (masks == chosen.label).astype(np.uint16)
                return single
            elif len(regions) == 1:
                self._log(
                    f"    Region selection [{sel_mode}]: "
                    f"only 1 region in this frame, kept as-is")

        return sk_label(masks > 0).astype(np.uint16)

    # ═════════════════════════════════════════════════════════════════════
    #  Live-cell post-processing for Cellpose / StarDist output
    # ═════════════════════════════════════════════════════════════════════

    def _postprocess_live_cell(self, masks: np.ndarray, p: dict) -> np.ndarray:
        """
        Keep the N largest objects and fill holes.
        Applied ONLY to Cellpose / StarDist outputs in live mode.
        (Live Cell threshold methods handle this internally.)
        """
        from scipy.ndimage import binary_fill_holes
        from skimage.measure import label as sk_label, regionprops

        n_keep = int(p.get("live_n_keep", 1))
        fill   = bool(p.get("live_fill_holes", True))

        binary = masks > 0
        if fill:
            binary = binary_fill_holes(binary)

        labeled = sk_label(binary)
        if labeled.max() == 0:
            return labeled.astype(np.uint16)

        props   = sorted(regionprops(labeled), key=lambda r: r.area, reverse=True)
        out     = np.zeros_like(labeled)
        for new_id, r in enumerate(props[:n_keep], 1):
            out[labeled == r.label] = new_id

        return out.astype(np.uint16)

    def _enhance_live_cell(self, img: np.ndarray, p: dict) -> np.ndarray:
        """CLAHE contrast enhancement for dim live-cell images (Cellpose / StarDist)."""
        if not p.get("live_enhance", False):
            return img
        try:
            from skimage.exposure import equalize_adapthist
            mn, mx = img.min(), img.max()
            if mx == mn:
                return img
            norm     = (img - mn) / (mx - mn)
            enhanced = equalize_adapthist(norm, clip_limit=0.02)
            return (enhanced * (mx - mn) + mn).astype(img.dtype)
        except Exception as e:
            self._log(f"    ⚠  CLAHE skipped: {e}", "#F0A500")
            return img

    # ═════════════════════════════════════════════════════════════════════
    #  Filtering
    # ═════════════════════════════════════════════════════════════════════

    def _filter(self, masks: np.ndarray, multi: np.ndarray, p: dict) -> np.ndarray:
        from skimage.measure import regionprops, label as sk_label

        out = masks.copy()

        if p.get("flt_boundary", True):
            border_ids = np.unique(np.concatenate(
                [out[0, :], out[-1, :], out[:, 0], out[:, -1]]))
            for cid in border_ids[border_ids != 0]:
                out[out == cid] = 0

        sat_thr = int(p.get("flt_sat_thr", 65534))
        if p.get("flt_sat", True):
            for cid in np.unique(out)[1:]:
                cell_mask = out == cid
                if any(np.max(multi[i][cell_mask]) >= sat_thr
                       for i in range(multi.shape[0])):
                    out[cell_mask] = 0

        min_a = int(p.get("flt_min_area", 50))
        max_a = p.get("flt_max_area")
        max_a = int(max_a) if max_a else None
        if p.get("flt_area", True):
            labeled = sk_label(out > 0)
            for r in regionprops(labeled):
                if r.area < min_a or (max_a and r.area > max_a):
                    out[out == r.label] = 0

        return out

    # ═════════════════════════════════════════════════════════════════════
    #  Save helpers  (unchanged from v2.0)
    # ═════════════════════════════════════════════════════════════════════

    def _save_mask(self, masks: np.ndarray, base: str, out_folder: str):
        d  = os.path.join(out_folder, "masks")
        os.makedirs(d, exist_ok=True)
        fp = os.path.join(d, f"{base}_fullmask.tiff")
        try:
            if HAS_TIFFFILE:
                import tifffile
                tifffile.imwrite(fp, masks)
            else:
                from skimage.io import imsave
                imsave(fp, masks)
            ids = [int(x) for x in np.unique(masks)[1:]]
            with open(os.path.join(d, f"{base}_metadata.json"), "w") as f:
                json.dump({"cell_count": len(ids), "cell_ids": ids}, f)
        except Exception as e:
            self._log(f"    ⚠  Could not save mask: {e}", "#F0A500")

    @staticmethod
    def _robust_uint8(img: np.ndarray, p_low: float = 1.0,
                      p_high: float = 99.8) -> np.ndarray:
        """Robustly scale a raw fluorescence crop to 8-bit for visualization."""
        arr = np.asarray(img, dtype=np.float32)
        finite = arr[np.isfinite(arr)]
        if finite.size == 0:
            return np.zeros(arr.shape, dtype=np.uint8)
        lo = float(np.percentile(finite, p_low))
        hi = float(np.percentile(finite, p_high))
        if hi <= lo:
            hi = lo + 1.0
        return (np.clip((arr - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)

    @staticmethod
    def _write_rgb_png(rgb: np.ndarray, fp: str):
        rgb = np.ascontiguousarray(rgb.astype(np.uint8))
        try:
            from PIL import Image as PilImage
            PilImage.fromarray(rgb).save(fp)
        except Exception:
            from skimage.io import imsave
            imsave(fp, rgb)

    def _make_mask_overlay(self, raw_crop: np.ndarray, cell_mask: np.ndarray,
                           tint_alpha: float = 0.16) -> np.ndarray:
        """
        Compose a clean verification crop:  raw intensity  +  subtle interior
        tint  +  THIN single-pixel high-contrast boundary line.

        Produces a professional, non-obtrusive outline that does not occlude
        the underlying morphology — much cleaner than the previous dilated
        3-pixel boundary which visually "swallowed" small cells.
        """
        from skimage.segmentation import find_boundaries

        img8 = self._robust_uint8(raw_crop)
        rgb = np.stack([img8, img8, img8], axis=-1).astype(np.float32)

        cell_mask = np.asarray(cell_mask, dtype=bool)
        if np.any(cell_mask):
            # 1) Subtle interior tint (lower alpha — keep raw signal visible)
            tint = np.array([0, 201, 167], dtype=np.float32)        # CellPolariS teal
            rgb[cell_mask] = ((1.0 - tint_alpha) * rgb[cell_mask]
                              + tint_alpha * tint)

            # 2) THIN 1-pixel outer boundary  — clean, professional
            boundary = find_boundaries(cell_mask, mode="outer")

            # Slight intensity boost for the immediate inside ring so the
            # outline reads even on bright backgrounds, without thickening it.
            from scipy.ndimage import binary_erosion
            inner_ring = cell_mask & (~binary_erosion(cell_mask))

            outline_color = np.array([255, 196, 60], dtype=np.float32)  # warm amber
            # Inner ring slightly desaturated → subtle halo, NOT a fat band.
            rgb[inner_ring] = (0.55 * rgb[inner_ring] + 0.45 * outline_color)
            # The crisp 1-px outer boundary itself.
            rgb[boundary] = outline_color

        return np.clip(rgb, 0, 255).astype(np.uint8)

    def _save_verification(self, img2d: np.ndarray, masks: np.ndarray,
                            base: str, out_folder: str):
        """Save whole-image raw overview with thin, clean segmentation boundaries."""
        d = os.path.join(out_folder, "verification")
        os.makedirs(d, exist_ok=True)
        try:
            from skimage.segmentation import find_boundaries

            img8 = self._robust_uint8(img2d)
            rgb = np.stack([img8, img8, img8], axis=-1)
            # Thin, single-pixel outer boundary — professional and non-obtrusive.
            bounds = find_boundaries(masks > 0, mode="outer")
            rgb[bounds] = [255, 196, 60]
            self._write_rgb_png(rgb, os.path.join(d, f"{base}_verification.png"))
        except Exception as e:
            self._log(f"    ⚠  Verification PNG failed: {e}", "#F0A500")

    def _save_cell_verification_crops(self, raw_img2d: np.ndarray, masks: np.ndarray,
                                      base: str, out_folder: str, pad: int = 15):
        """
        Save one professional verification PNG per cell using the raw slice.

        The crop is taken from the original segmentation-channel image with
        `pad` pixels of surrounding background/context around the final mask.
        This preview is independent of the optional masked cell-crop export.
        """
        d = os.path.join(out_folder, "verification_cells")
        os.makedirs(d, exist_ok=True)
        try:
            from skimage.measure import regionprops

            raw = np.asarray(raw_img2d)
            if raw.ndim != 2:
                while raw.ndim > 2:
                    raw = np.max(raw, axis=0 if raw.shape[0] <= raw.shape[-1] else -1)
            H, W = masks.shape
            pad = max(0, int(pad))

            for r in regionprops(masks):
                cid = int(r.label)
                rmin = max(0, int(r.bbox[0]) - pad)
                cmin = max(0, int(r.bbox[1]) - pad)
                rmax = min(H, int(r.bbox[2]) + pad)
                cmax = min(W, int(r.bbox[3]) + pad)
                if rmax <= rmin or cmax <= cmin:
                    continue

                raw_crop = raw[rmin:rmax, cmin:cmax]
                cell_mask = (masks[rmin:rmax, cmin:cmax] == cid)
                rgb = self._make_mask_overlay(raw_crop, cell_mask)
                fp = os.path.join(d, f"{base}_C{cid:04d}_verification.png")
                self._write_rgb_png(rgb, fp)
        except Exception as e:
            self._log(f"    ⚠  Single-cell verification previews failed: {e}", "#F0A500")

    def _extract_cells(self, masks, multi, ch_order, base, out_folder, p,
                       src_dtypes=None):
        """
        Save per-cell crops, preserving the source dtype of each channel.

        Notes
        -----
        Earlier versions always cast crops to uint16, which silently up-
        converted 8-bit inputs to 16-bit on disk (cosmetic, but downstream
        tools see uint16 everywhere). We now save with the original integer
        dtype of the source file. Float sources are clipped and stored as
        uint16 as a safe default. Negative values (e.g. after background
        subtraction) are clipped to 0 before casting to unsigned dtypes.
        """
        from skimage.measure import regionprops, label as sk_label
        pad  = int(p.get("cell_pad", 15))
        H, W = masks.shape
        labeled   = sk_label(masks > 0)
        cells_dir = os.path.join(out_folder, "cells")

        # Resolve per-channel save dtypes once.
        if src_dtypes is None:
            save_dtypes = [np.uint16] * len(ch_order)
        else:
            save_dtypes = []
            for dt in src_dtypes:
                if np.issubdtype(dt, np.integer):
                    save_dtypes.append(np.dtype(dt))
                else:
                    save_dtypes.append(np.dtype(np.uint16))

        for r in regionprops(labeled):
            cid  = r.label
            rmin = max(0, r.bbox[0] - pad)
            cmin = max(0, r.bbox[1] - pad)
            rmax = min(H, r.bbox[2] + pad)
            cmax = min(W, r.bbox[3] + pad)
            cell_mask = (labeled == cid)[rmin:rmax, cmin:cmax]

            for idx, ch in enumerate(ch_order):
                crop = multi[idx][rmin:rmax, cmin:cmax]
                if p.get("mask_outside", True):
                    crop = np.where(cell_mask, crop, 0)

                # Cast back to source dtype, clipping to its representable
                # range so post-segmentation negatives don't wrap to garbage.
                save_dtype = save_dtypes[idx]
                info = np.iinfo(save_dtype)
                crop_out = np.clip(crop, info.min, info.max).astype(save_dtype)

                ch_dir = os.path.join(cells_dir, ch)
                os.makedirs(ch_dir, exist_ok=True)
                fp = os.path.join(ch_dir, f"{base}_C{cid:04d}_{ch}.tiff")
                try:
                    if HAS_TIFFFILE:
                        import tifffile
                        tifffile.imwrite(fp, crop_out)
                    else:
                        from skimage.io import imsave
                        imsave(fp, crop_out, check_contrast=False)
                except Exception:
                    pass

            md  = os.path.join(cells_dir, "masks")
            os.makedirs(md, exist_ok=True)
            mfp = os.path.join(md, f"{base}_C{cid:04d}_mask.tiff")
            try:
                if HAS_TIFFFILE:
                    import tifffile
                    tifffile.imwrite(mfp, (cell_mask * 255).astype(np.uint8))
            except Exception:
                pass

    def _collect_features(self, masks, multi, ch_order, base) -> list:
        from skimage.measure import regionprops, label as sk_label
        labeled  = sk_label(masks > 0)
        features = []
        for r in regionprops(labeled):
            coords = (r.coords[:, 0], r.coords[:, 1])
            perim  = r.perimeter or 1
            circ   = min(1.0, 4 * np.pi * r.area / (perim ** 2))
            feat   = {
                "image_name":  base,
                "timepoint":   self._extract_timepoint(base) or "",
                "cell_id":     r.label,
                "area":        r.area,
                "perimeter":   round(perim, 2),
                "circularity": round(circ, 4),
            }
            for idx, ch in enumerate(ch_order):
                px = multi[idx][coords]
                feat[f"{ch}_mean"]  = round(float(np.mean(px)), 2)
                feat[f"{ch}_total"] = round(float(np.sum(px)),  2)
                feat[f"{ch}_std"]   = round(float(np.std(px)),  2)
                feat[f"{ch}_max"]   = round(float(np.max(px)),  2)
            features.append(feat)
        return features

    def _save_csv(self, features: list, out_folder: str) -> str:
        if not features:
            return ""
        fp   = os.path.join(out_folder, "cell_features.csv")
        cols = list(features[0].keys())
        try:
            with open(fp, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols)
                w.writeheader()
                w.writerows(features)
            self._log(f"  💾  Cell features CSV: {fp}  ({len(features)} cells)")
            return fp
        except Exception as e:
            self._log(f"  ⚠  CSV save failed: {e}", "#F0A500")
            return ""

    def _save_summary(self, rows: list, out_folder: str) -> str:
        if not rows:
            return ""
        fp = os.path.join(out_folder, "segmentation_summary.csv")
        try:
            with open(fp, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
            return fp
        except Exception:
            return ""

    def _find_ext_files(self, seg_base: str, ext_folder: str,
                         ch_map: dict, ch_pattern: str) -> Optional[dict]:
        if ext_folder == self.params["seg_folder"]:
            return None
        norm_base   = re.sub(r"_[Zz]\d+$", "", seg_base)
        ext_matched = self._match_files(ext_folder, ch_map, ch_pattern)
        return ext_matched.get(seg_base) or ext_matched.get(norm_base)


# ═══════════════════════════════════════════════════════════════════════════
#  SEGMENTATION PANEL
# ═══════════════════════════════════════════════════════════════════════════

class SegmentationPanel(QWidget):
    """
    Self-contained segmentation panel  (v3.0).

    Parameters
    ──────────
    console : optional console widget
    ctx     : optional application context

    Signals
    ───────
    stage_completed(masks_folder: str, cells_csv: str)
    """

    stage_completed = pyqtSignal(str, str)

    def __init__(self, console=None, ctx=None, parent=None):
        super().__init__(parent)
        self._console = console
        self._ctx     = ctx
        self._worker: Optional[SegWorker] = None
        self._last_result: dict = {}
        self._auto_seg_text = ""
        self._auto_out_text = ""

        # ── Preview-mode state  (added v0.2.2) ───────────────────────────
        # Preview runs go to throwaway temp folders so users can iterate
        # on segmentation parameters without committing to a full run or
        # polluting the real output folder.  We track every temp dir we
        # create so we can clean them up: before each new preview, on
        # panel close, and on Python exit (atexit safety net).
        self._preview_dirs: List[str] = []
        self._last_preview_result: dict = {}
        self._in_preview_run: bool = False
        import atexit
        atexit.register(self._cleanup_preview_dirs)

        self.setStyleSheet("background:transparent;")

        outer   = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll  = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        content = QWidget()
        content.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(content)
        self._lay.setContentsMargins(24, 22, 24, 22)
        self._lay.setSpacing(16)
        self._build_ui()
        self._fixed_only_widgets = []
        self._live_only_widgets = [w for w in [getattr(self, '_live_card', None)] if w is not None]
        self._common_widgets = []
        scroll.setWidget(content)
        outer.addWidget(scroll)

        if hasattr(self, "_live_card"):
            self._live_card.setVisible(False)

        if ctx is not None and hasattr(ctx, "state_changed"):
            ctx.state_changed.connect(self._on_state_changed)
            if hasattr(ctx, "state"):
                self._on_state_changed(ctx.state)

    # ═════════════════════════════════════════════════════════════════════
    #  Context integration  (unchanged from v2.0)
    # ═════════════════════════════════════════════════════════════════════

    def _sync_line_edit_from_context(self, widget, value, cache_attr):
        value = (value or "").strip()
        if not value:
            return
        current  = widget.text().strip()
        previous = getattr(self, cache_attr, "")
        if not current or current == previous:
            widget.setText(value)
            setattr(self, cache_attr, value)
        elif current == value:
            setattr(self, cache_attr, value)

    def _on_state_changed(self, state) -> None:
        best_input = (getattr(state, "organized_folder", None)
                      or getattr(state, "save_images_to", None)
                      or getattr(state, "data_folder", None))
        if best_input:
            self._sync_line_edit_from_context(
                self._row_seg.entry, str(best_input), "_auto_seg_text")

        save_to = getattr(state, "save_segmentation_to", None)
        if save_to:
            self._sync_line_edit_from_context(
                self._row_out.entry, str(save_to), "_auto_out_text")

        # === CellPolariS dynamic-channel patch v2 ===
        # GROUND TRUTH: the renamed files in the segmentation input folder.
        # File Org's standard format ALWAYS inserts a `_w<digits>` tag —
        # defaulting to `_w00` when the user's original data had no channel
        # role to assign — so scanning the seg folder directly is more
        # reliable than trusting state.channels (which is empty whenever
        # File Org's Channel role is "not assigned"). The publish path was
        # the bug behind the screenshot where the chip strip still showed
        # w01..w05 even though every renamed file ended in `_w00.tiff`.
        seg_folder = self._row_seg.entry.text().strip()
        detected_codes: List[str] = []
        if seg_folder and os.path.isdir(seg_folder):
            detected_codes = self._scan_input_for_channels(seg_folder)

        # Fallback #1: trust whatever File Org explicitly published.
        if not detected_codes:
            chans = getattr(state, "channels", None) or []
            detected_codes = [str(c).zfill(2) if str(c).isdigit() else str(c)
                              for c in chans]

        # Fallback #2: legacy channel_map (tag→name) — infer codes from keys.
        ch_map = getattr(state, "channel_map", None) or {}
        legacy_codes: List[str] = []
        if not detected_codes and ch_map:
            for k in ch_map.keys():
                m = re.search(r"(\d+)", str(k))
                if m:
                    legacy_codes.append(m.group(1).zfill(2))
            legacy_codes = sorted(set(legacy_codes))
            if legacy_codes:
                detected_codes = legacy_codes

        # Only rebuild when the set actually changed. Critically: when the
        # set is now EMPTY but used to be non-empty (e.g. user switched to
        # a folder with no channel tags), we still rebuild to clear stale
        # chips — otherwise the old DAPI/Tubulin/w01..w05 chips persist
        # and mislead the segmenter into looking for files that don't exist.
        if detected_codes != self._last_detected_channels:
            self._rebuild_channel_rows(detected_codes)
            self._last_detected_channels = list(detected_codes)

        # After the chip strip is in sync with the folder, fill in any names
        # the user previously typed (via channel_map) but only for chips
        # that are currently empty. We match by digit code AND by full tag
        # so that e.g. 'C1'→'DAPI', '1'→'DAPI', and 'w01'→'DAPI' all land
        # on the same chip.
        if ch_map and self._ch_entries and not any(
                e.text().strip() for _, e in self._ch_entries):
            mapped: Dict[str, str] = {}
            for k, v in ch_map.items():
                mapped[str(k).strip().lower()] = str(v)
                digits = re.sub(r"\D", "", str(k))
                if digits:
                    mapped[digits.zfill(2)] = str(v)
                    mapped[digits.lstrip("0") or "0"] = str(v)
            for lbl, entry in self._ch_entries:
                tag = lbl.text().strip()             # e.g. 'w00'
                code = re.sub(r"\D", "", tag).zfill(2)
                name = (mapped.get(tag.lower())
                        or mapped.get(code)
                        or mapped.get(code.lstrip("0") or "0"))
                if name and not entry.text().strip():
                    entry.setText(name)
            self._refresh_channel_order_from_entries()

        is_live = getattr(state, "is_live", None)
        if is_live is not None:
            self._set_mode(bool(is_live))

        # Step 5: keep status card in sync with current pipeline state.
        self._refresh_status_card()

    # ── Step 5: status card driver ────────────────────────────────────────
    def _refresh_status_card(
        self,
        *,
        forced_state: Optional[PanelState] = None,
        status_text:  Optional[str]        = None,
        status_color: Optional[str]        = None,
    ) -> None:
        """Re-derive Segmentation's status card from the current ctx + UI."""
        if not hasattr(self, "_panel_status_card"):
            return

        in_path  = self._row_seg.entry.text().strip() if hasattr(self, "_row_seg") else ""
        out_path = self._row_out.entry.text().strip() if hasattr(self, "_row_out") else ""

        if forced_state is not None:
            new_state = forced_state
        else:
            ctx_state = getattr(self._ctx, "state", None) if self._ctx is not None else None
            new_state = derive_state_from_context(
                ctx_state, "segmentation",
                has_input=bool(in_path),
            )

        self._panel_status_card.update_from(
            state=new_state,
            input_path=in_path,
            output_path=out_path,
            status_text=status_text,
            status_color=status_color,
        )

    def _set_mode(self, is_live: bool) -> None:
        from PyQt6.QtCore import QSignalBlocker
        b1 = QSignalBlocker(self._rb_fixed)
        b2 = QSignalBlocker(self._rb_live)
        self._rb_live.setChecked(is_live)
        self._rb_fixed.setChecked(not is_live)
        del b1, b2

        _TIP = "Analysis mode is set on the I/O Configuration tab."
        for rb in (self._rb_fixed, self._rb_live):
            rb.setEnabled(False)
            rb.setToolTip(_TIP)

        # Update mode chip in the header (replaces the removed Image Mode card)
        if hasattr(self, "_chip_mode"):
            if is_live:
                self._chip_mode.setText("● Live Cell / Timelapse")
            else:
                self._chip_mode.setText("● Fixed Cell")

        if hasattr(self, "_live_card"):
            self._live_card.setVisible(is_live)

        # Update classical method list to show/hide live-specific methods
        self._refresh_classical_methods(is_live)

        try:
            from . import mode_bridge as _mb
            _mb.apply_ctx_mode(self, is_live)
        except Exception:
            pass

    # ═════════════════════════════════════════════════════════════════════
    #  UI construction
    # ═════════════════════════════════════════════════════════════════════

    def _build_ui(self):
        L = self._lay

        # ── Compact header row: subtitle only (mode chip removed) ─────────
        # === CellPolariS single-header patch v1 ===
        # Page name comes from the host topbar.  The "● Fixed Cell" chip
        # has been removed because it duplicated the read-only mode that
        # is already configured on the I/O tab.  We keep ``_chip_mode``
        # as a hidden attribute so ``_set_mode()`` and the consistency
        # tests keep working unchanged.
        hdr = QHBoxLayout()
        hdr.setSpacing(14)
        title = _title("")
        title.setVisible(False)
        sub = QLabel("Generate masks, cell crops, and per-cell feature tables")
        sub.setStyleSheet(
            "color:#7090A8;font-size:13px;background:transparent;font-style:italic;")
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(sub)
        hdr.addLayout(title_col)
        hdr.addStretch()

        # Hidden — not added to the header layout.
        self._chip_mode = _mode_chip("● Fixed Cell")
        self._chip_mode.setVisible(False)
        L.addLayout(hdr)

        # ── Access Folder (optional) — collapsible IMAGES/MASKS chips ──────
        # v0.2.2:  the IMAGES / MASKS path chips and the status pill duplicate
        # information that's already visible on the File Organization tab and
        # the bottom action bar.  We keep ``_panel_status_card`` so the
        # consistency tests (``test_step5_consistency.py``) still find it and
        # ``_refresh_status_card()`` keeps working — but the card now lives
        # inside a collapsible disclosure that mirrors the Setup page's
        # "ACCESS FOLDER (optional)" pattern.  Collapsed by default so the
        # workflow steps sit at the top.
        self._panel_status_card = PanelStatusCard(
            stage_label="Segmentation",
            subtitle="Generate masks, single-cell crops, and per-cell feature tables.",
            input_label="IMAGES",
            output_label="MASKS",
        )
        self._access_folder_section = CollapsibleCard(
            title="ACCESS FOLDER (optional)",
            body=self._panel_status_card,
            right_hint="Show / hide images & masks paths",
            start_expanded=False,
        )
        L.addWidget(self._access_folder_section)

        # ── Hidden mode checkboxes (kept for backend compatibility) ───────
        # Image Mode card is REMOVED from the UI per professional reorg
        # (mode is configured on the I/O tab); these widgets remain in
        # memory so the rest of the codebase keeps working unchanged.
        self._rb_fixed = QCheckBox("Fixed Cell")
        self._rb_live  = QCheckBox("Live Cell / Timelapse")
        self._rb_fixed.setChecked(True)
        self._rb_fixed.setVisible(False)
        self._rb_live.setVisible(False)
        self._rb_fixed.stateChanged.connect(self._on_mode_toggle)
        self._rb_live.stateChanged.connect(self._on_mode_toggle)
        self._hint_mode = QLabel("")              # invisible
        self._hint_mode.setVisible(False)

        # ════════════════════════════════════════════════════════════════
        #  TWO-COLUMN MAIN BODY
        #     LEFT  — workflow steps 1-4  (vertical, compact)
        #     RIGHT — Single-cell verification + status (sticky)
        # ════════════════════════════════════════════════════════════════
        main_split = QHBoxLayout()
        main_split.setSpacing(18)

        # ┌────────────────────────────────────────────────────────────┐
        # │ LEFT COLUMN  (workflow)                                    │
        # └────────────────────────────────────────────────────────────┘
        left_col = QVBoxLayout()
        left_col.setSpacing(14)

        # ── Step ① — Segment & Extract Cells Path (optional) ───────────────
        # v0.2.2: renamed and reorganised. The three folder rows are folded
        # behind an "Advanced" disclosure so the workflow steps stack
        # compactly when File Organization has already populated the paths
        # (which is the common case). Power users can still click to expand.
        dir_card = _Card()
        dir_card.inner().addWidget(_step_sec(1, "Segment & Extract Cells Path (optional)"))
        dir_card.inner().addWidget(_hint(
            "Source and output folders are auto-populated from the "
            "File Organization tab — adjust here only if needed."))

        self._row_seg = _PathRow("Segmentation folder", "/path/to/raw_images/")
        self._row_seg.btn.clicked.connect(lambda: self._browse(self._row_seg.entry))

        self._row_ext = _PathRow("Extraction folder (MaxIP)",
                                  "Optional — leave blank to use the segmentation folder")
        self._row_ext.btn.clicked.connect(lambda: self._browse(self._row_ext.entry))

        self._row_out = _PathRow("Output folder", "/path/to/segmentation_output/")
        self._row_out.btn.clicked.connect(lambda: self._browse(self._row_out.entry))

        # Pack the three rows into a single body widget for the disclosure.
        dir_adv_body = QWidget()
        dir_adv_body.setStyleSheet("background:transparent;")
        dir_adv_lay = QVBoxLayout(dir_adv_body)
        dir_adv_lay.setContentsMargins(0, 0, 0, 0)
        dir_adv_lay.setSpacing(8)
        dir_adv_lay.addWidget(self._row_seg)
        dir_adv_lay.addWidget(self._row_ext)
        dir_adv_lay.addWidget(self._row_out)

        self._dir_advanced = CollapsibleCard(
            title="ADVANCED",
            body=dir_adv_body,
            right_hint="Show / hide folder paths",
            start_expanded=False,
        )
        dir_card.inner().addWidget(self._dir_advanced)
        left_col.addWidget(dir_card)

        # ── Step ② — Provide Channel Information ────────────────────────────
        # v0.2.2: renamed "Channels" → "Provide Channel Information".
        # === CellPolariS dynamic-channel patch (merged from v3.0 upgraded) ===
        # Replaces the old hardcoded C1..C5 strip. The chip strip now rebuilds
        # itself from whatever File Organization detected (w00, w01, …) — or
        # from a manual folder scan via the "Detect channels" button below.
        ch_card = _Card()
        ch_card.inner().addWidget(_step_sec(2, "Provide Channel Information"))
        ch_card.inner().addWidget(_hint(
            "Channels are auto-detected from the input folder (filename tags w00, w01, …). "
            "Type a name next to each tag, e.g. w00 = DAPI, w01 = Tubulin. "
            "Run File Organization first for best detection, or click "
            "‘Detect channels from folder’ below."))

        # Dynamic channel grid — populated by _rebuild_channel_rows() based on
        # the channels detected by File Organization (or by scanning the
        # input folder via the 'Detect channels' button below).
        self._ch_grid = QGridLayout()
        self._ch_grid.setSpacing(8)
        self._ch_grid.setContentsMargins(0, 4, 0, 0)
        self._ch_entries: List[Tuple[QLabel, QLineEdit]] = []
        self._ch_placeholder: Optional[QLabel] = None
        self._last_detected_channels: List[str] = []

        ch_grid_wrap = QWidget()
        ch_grid_wrap.setLayout(self._ch_grid)
        ch_card.inner().addWidget(ch_grid_wrap)

        # "Detect channels" mini-button row — for users who skipped File Org
        det_row = QHBoxLayout()
        det_row.setContentsMargins(0, 4, 0, 0)
        det_row.setSpacing(8)
        self._lbl_ch_detected = QLabel("No channels detected yet.")
        self._lbl_ch_detected.setStyleSheet(
            "color:#6A8298;font-size:11px;background:transparent;")
        det_row.addWidget(self._lbl_ch_detected, 1)
        self._btn_detect_channels = QPushButton("⟳  Detect channels from folder")
        self._btn_detect_channels.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_detect_channels.setStyleSheet(
            "QPushButton{background:#0F1B27;color:#00C9A7;"
            "border:1px solid #00C9A7;border-radius:6px;"
            "padding:4px 12px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{background:#14222F;}")
        self._btn_detect_channels.clicked.connect(self._on_detect_channels_clicked)
        det_row.addWidget(self._btn_detect_channels)
        ch_card.inner().addLayout(det_row)

        # Render the initial empty placeholder
        self._rebuild_channel_rows([])

        # Channel order (auto-filled from chip names)
        ord_row = QHBoxLayout()
        ord_lbl = _field("Channel order:")
        ord_lbl.setFixedWidth(170)
        ord_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        ord_row.addWidget(ord_lbl)
        self._entry_order = QLineEdit("")
        self._entry_order.setPlaceholderText(
            "Auto-filled from channel names above (comma-separated)")
        ord_row.addWidget(self._entry_order, 1)
        ch_card.inner().addLayout(ord_row)

        # Seg / Nuc / Ext / Pattern  — single row, 4 controls, very compact
        sn_row = QHBoxLayout()
        sn_row.setSpacing(10)
        sn_lbl = _field("Segmentation channel:")
        sn_lbl.setFixedWidth(170)
        sn_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        sn_row.addWidget(sn_lbl)
        self._cmb_seg_ch = QComboBox()
        _polish_combo(self._cmb_seg_ch)
        # Items are populated dynamically from the chip-strip names — start empty.
        self._cmb_seg_ch.setMinimumWidth(140)
        sn_row.addWidget(self._cmb_seg_ch)
        sn_row.addSpacing(20)
        sn_row.addWidget(_field("Nucleus (2-channel mode):"))
        self._cmb_nuc_ch = QComboBox()
        _polish_combo(self._cmb_nuc_ch)
        self._cmb_nuc_ch.addItem("None")
        self._cmb_nuc_ch.setMinimumWidth(140)
        sn_row.addWidget(self._cmb_nuc_ch)
        sn_row.addStretch()
        ch_card.inner().addLayout(sn_row)

        # File extension + Channel regex live behind an Advanced disclosure —
        # most users never touch them, so they shouldn't claim vertical space.
        fp_row = QHBoxLayout()
        fp_row.setSpacing(10)
        fp_lbl = _field("File extension:")
        fp_lbl.setFixedWidth(170)
        fp_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        fp_row.addWidget(fp_lbl)
        self._entry_ext = QLineEdit(".tif")
        self._entry_ext.setFixedWidth(90)
        fp_row.addWidget(self._entry_ext)
        fp_row.addSpacing(20)
        fp_row.addWidget(_field("Channel regex pattern:"))
        # Default regex updated to the new CellPolariS standard: _w00, _w01, …
        # The worker also accepts legacy _C1 / _C2 via the case-insensitive
        # lookup with numeric fallback in _match_files() (see below).
        self._entry_pattern = QLineEdit(r"_w(\d+)\.(tif|tiff)$")
        self._entry_pattern.setMinimumWidth(220)
        self._entry_pattern.setToolTip(
            "Regex must capture the channel digits in group 1.\n"
            "Default matches the CellPolariS standard: _w00.tif, _w01.tiff, etc.\n"
            "Legacy _C1/_C2 tags are still recognised via the case-insensitive "
            "fallback in the matcher.")
        fp_row.addWidget(self._entry_pattern, 1)

        ch_adv_body = QWidget()
        ch_adv_body.setStyleSheet("background:transparent;")
        ch_adv_lay = QVBoxLayout(ch_adv_body)
        ch_adv_lay.setContentsMargins(0, 0, 0, 0)
        ch_adv_lay.setSpacing(8)
        ch_adv_lay.addLayout(fp_row)

        self._ch_advanced = CollapsibleCard(
            title="ADVANCED OPTIONS",
            body=ch_adv_body,
            right_hint="File extension & channel regex",
            start_expanded=False,
        )
        ch_card.inner().addWidget(self._ch_advanced)

        self._entry_order.textChanged.connect(self._update_ch_combos)
        left_col.addWidget(ch_card)

        # ── Step ③ — Method (tabs) ───────────────────────────────────────
        method_card = _Card()
        method_card.inner().addWidget(_step_sec(3, "Segmentation Method"))
        self._tabs = QTabWidget()
        self._build_tab_cellpose()
        self._build_tab_stardist()
        self._build_tab_classical()
        method_card.inner().addWidget(self._tabs)
        left_col.addWidget(method_card)

        # ── Live-Cell Options card (built but not auto-shown) ─────────────
        self._build_live_card()
        # Place the live card next to the method card; visibility toggles
        # automatically based on Live mode.
        left_col.addWidget(self._live_card)

        # ── Step ④ — Segmentation Filters and Output ─────────────────────
        # v0.2.2: renamed + reflowed for vertical compactness.
        #   • Filters and outputs share two horizontal rows (was four).
        #   • The "Parallel workers" knob — rarely tuned — moves into an
        #     Advanced disclosure at the bottom of the card.
        flt_card = _Card()
        flt_card.inner().addWidget(_step_sec(4, "Segmentation Filters and Output"))

        # --- Filters: two checkboxes per side, single horizontal row -----
        f_row = QHBoxLayout()
        f_row.setSpacing(14)

        # Left half — border + saturated
        self._chk_flt_boundary = QCheckBox("Remove border-touching")
        self._chk_flt_boundary.setChecked(True)
        f_row.addWidget(self._chk_flt_boundary)

        self._chk_flt_sat = QCheckBox("Saturated ≥")
        self._chk_flt_sat.setChecked(True)
        self._spin_sat = QSpinBox()
        self._spin_sat.setRange(1000, 100000)
        self._spin_sat.setValue(65534)
        self._spin_sat.setFixedWidth(85)
        f_row.addWidget(self._chk_flt_sat)
        f_row.addWidget(self._spin_sat)

        f_row.addSpacing(12)

        # Right half — area filter (compact)
        self._chk_flt_area = QCheckBox("Area")
        self._chk_flt_area.setChecked(True)
        f_row.addWidget(self._chk_flt_area)
        f_row.addWidget(_field("min"))
        self._spin_min_area = QSpinBox()
        self._spin_min_area.setRange(1, 1_000_000)
        self._spin_min_area.setValue(50)
        self._spin_min_area.setFixedWidth(80)
        f_row.addWidget(self._spin_min_area)
        f_row.addWidget(_field("max"))
        self._spin_max_area = QSpinBox()
        self._spin_max_area.setRange(0, 10_000_000)
        self._spin_max_area.setValue(0)
        self._spin_max_area.setSpecialValueText("no limit")
        self._spin_max_area.setFixedWidth(95)
        f_row.addWidget(self._spin_max_area)
        f_row.addWidget(_field("px²"))
        f_row.addStretch()
        flt_card.inner().addLayout(f_row)

        # Subtle divider between filters and outputs
        flt_card.inner().addWidget(_divider())

        # --- Outputs: three toggles on the same row as pad spinner -------
        o_row1 = QHBoxLayout()
        o_row1.setSpacing(14)
        self._chk_verify = QCheckBox("Verification PNG")
        self._chk_verify.setChecked(True)
        self._chk_cells = QCheckBox("Cell crops")
        self._chk_cells.setChecked(True)
        self._chk_csv = QCheckBox("Features CSV")
        self._chk_csv.setChecked(True)
        for w in (self._chk_verify, self._chk_cells, self._chk_csv):
            o_row1.addWidget(w)
        o_row1.addSpacing(12)
        o_row1.addWidget(_field("Pad (px):"))
        self._spin_pad = QSpinBox()
        self._spin_pad.setRange(0, 200)
        self._spin_pad.setValue(15)
        self._spin_pad.setToolTip(
            "Pixels of raw background context around each final mask. "
            "Used for both cell crops and verification thumbnails.")
        self._spin_pad.setFixedWidth(70)
        o_row1.addWidget(self._spin_pad)
        o_row1.addStretch()
        flt_card.inner().addLayout(o_row1)

        # --- Crop processing options (compact row) ----------------------
        o_row2 = QHBoxLayout()
        o_row2.setSpacing(14)
        self._chk_mask_outside = QCheckBox("Zero outside mask")
        self._chk_mask_outside.setChecked(True)
        o_row2.addWidget(self._chk_mask_outside)
        self._chk_bg_sub = QCheckBox("BG subtract value")
        self._spin_bg = QSpinBox()
        self._spin_bg.setRange(0, 65535)
        self._spin_bg.setValue(0)
        self._spin_bg.setFixedWidth(80)
        o_row2.addWidget(self._chk_bg_sub)
        o_row2.addWidget(self._spin_bg)
        o_row2.addStretch()
        flt_card.inner().addLayout(o_row2)

        # --- Advanced: parallel workers (collapsed by default) ----------
        # ── Parallel workers row  (added v0.2) ───────────────────────────
        # Per-frame thread parallelism for classical (Otsu/Manual/Watershed
        # and Live Cell threshold) methods. NumPy/SciPy/skimage/tifffile
        # release the GIL during heavy work, so threads here deliver real
        # parallelism without the model-pickling cost of multiprocessing.
        # Cellpose/StarDist stay serial because PyTorch model state isn't
        # trivially thread-safe; their `batch_size` already exposes GPU
        # parallelism inside the model.
        try:
            _cpu_default = max(1, min(4, (os.cpu_count() or 4) - 2))
        except Exception:
            _cpu_default = 2
        o_row3 = QHBoxLayout()
        o_row3.setSpacing(10)
        o_row3.addWidget(_field("Parallel workers:"))
        self._spin_workers = QSpinBox()
        self._spin_workers.setRange(1, 32)
        self._spin_workers.setValue(_cpu_default)
        self._spin_workers.setFixedWidth(80)
        self._spin_workers.setToolTip(
            "Number of worker threads for per-frame processing.\n"
            "  • Applies to classical methods (Otsu / Manual / Watershed,\n"
            "    and the three Live Cell threshold methods).\n"
            "  • Cellpose / StarDist stay serial (single shared model) —\n"
            "    use the Batch size control on the Cellpose tab instead.\n"
            "  • Set to 1 for fully serial execution (useful for debugging).\n"
            "  • Speedup is workload-dependent: GIL-releasing NumPy / SciPy /\n"
            "    skimage / tifffile steps benefit; pure-Python steps (such as\n"
            "    regionprops, region selection) do not. Best gains come from\n"
            "    I/O-heavy datasets and large frames. Start at the default\n"
            "    and tune up if your CPU monitor shows headroom.\n"
            f"  • Default ({_cpu_default}) leaves cores free for the GUI/OS.")
        o_row3.addWidget(self._spin_workers)
        o_row3.addSpacing(8)
        o_row3.addWidget(_hint(
            "Threads parallelise classical methods. "
            "Cellpose/StarDist use the model's own batch_size."))
        o_row3.addStretch()

        flt_adv_body = QWidget()
        flt_adv_body.setStyleSheet("background:transparent;")
        flt_adv_lay = QVBoxLayout(flt_adv_body)
        flt_adv_lay.setContentsMargins(0, 0, 0, 0)
        flt_adv_lay.setSpacing(8)
        flt_adv_lay.addLayout(o_row3)

        self._flt_advanced = CollapsibleCard(
            title="ADVANCED",
            body=flt_adv_body,
            right_hint="Parallel-worker tuning",
            start_expanded=False,
        )
        flt_card.inner().addWidget(self._flt_advanced)

        left_col.addWidget(flt_card)

        left_col.addStretch()
        left_widget = QWidget()
        left_widget.setStyleSheet("background:transparent;")
        left_widget.setLayout(left_col)
        left_widget.setMinimumWidth(620)

        # ┌────────────────────────────────────────────────────────────┐
        # │ RIGHT COLUMN  (verification + status)                      │
        # └────────────────────────────────────────────────────────────┘
        self._verify_widget = CellVerificationWidget()
        # When the user removes cells via the verification grid, refresh the
        # handoff text and re-emit `stage_completed` so downstream panels
        # see the updated cell count without needing a full re-run.
        self._verify_widget.cells_changed.connect(self._on_cells_removed)

        # Pipeline-handoff / status card (compact, just the result line)
        self._handoff_card = _Card()
        self._handoff_card.inner().addWidget(_sec("Status"))
        self._lbl_handoff = QLabel(
            "⬜  Segmentation has not been run yet.\n"
            "    Results will be forwarded to Morphology Correction automatically.")
        self._lbl_handoff.setStyleSheet(
            "color:#7090A8;font-size:13px;background:transparent;")
        self._lbl_handoff.setWordWrap(True)
        self._handoff_card.inner().addWidget(self._lbl_handoff)

        right_col = QVBoxLayout()
        right_col.setSpacing(14)
        right_col.addWidget(self._verify_widget, 1)
        right_col.addWidget(self._handoff_card)
        right_widget = QWidget()
        right_widget.setStyleSheet("background:transparent;")
        right_widget.setLayout(right_col)
        right_widget.setMinimumWidth(620)

        # Wire up the splitter (give controls slightly less room than viz)
        main_split.addWidget(left_widget,  6)
        main_split.addWidget(right_widget, 5)
        L.addLayout(main_split)

        # ── Bottom action bar  (always visible, no scrolling needed) ──────
        bottom_bar = _Card()
        bb = QHBoxLayout()
        bb.setSpacing(14)
        bb.setContentsMargins(0, 0, 0, 0)

        # ── Test Segmentation button  (added v0.2.2) ──────────────────────
        # The recommended starting action. Visually prominent (amber-filled,
        # parity with the primary teal Run button) so users don't overlook
        # it as a secondary option.  Iterative tuning workflow:
        #   Configure params → Test Segmentation (5 images, ~5 sec, temp)
        #   → Inspect the verification grid → tweak → Test again
        #   → when happy, click "Run Segmentation" for the full dataset.
        # Internally still called "preview_mode" because that's exactly what
        # it does technically — a preview/dry-run.  Only user-facing strings
        # use the friendlier "Test" wording.
        self._btn_preview = _Btn("🔬   Test Segmentation", "test")
        self._btn_preview.setMinimumWidth(220)
        self._btn_preview.setMinimumHeight(42)
        self._btn_preview.setToolTip(
            "Quick test on the first 5 images (~5 seconds).\n\n"
            "• Writes to a temporary folder — your output folder is NOT touched.\n"
            "• Results are NOT forwarded to Morphology Correction.\n"
            "• Use this to tune parameters before the full run.\n"
            "• Iterate as many times as you like, then click Run Segmentation.")
        self._btn_preview.clicked.connect(self._run_preview)

        self._btn_run = _Btn("▶   Run Segmentation")
        self._btn_run.setMinimumWidth(220)
        self._btn_run.setMinimumHeight(42)
        self._btn_run.setToolTip(
            "Full segmentation on all images.\n\n"
            "• Writes to your output folder.\n"
            "• Forwards results to Morphology Correction automatically.\n"
            "• Tip: click Test Segmentation first to verify your settings.")
        self._btn_abort = _Btn("⏹  Abort", "warn")
        self._btn_abort.setEnabled(False)
        self._btn_abort.setMinimumHeight(42)
        self._btn_run.clicked.connect(self._run)
        self._btn_abort.clicked.connect(self._abort)
        bb.addWidget(self._btn_preview)
        bb.addWidget(self._btn_run)
        bb.addWidget(self._btn_abort)

        bb.addSpacing(20)
        self._lbl_status_inline = QLabel("Ready.")
        self._lbl_status_inline.setStyleSheet(
            "color:#7090A8;font-size:13px;background:transparent;font-style:italic;")
        bb.addWidget(self._lbl_status_inline, 1)

        self._progress = QProgressBar()
        self._progress.setValue(0)
        self._progress.setFixedWidth(280)
        bb.addWidget(self._progress)

        # Compact "View log" button — opens the log in a popup so the
        # main panel stays clean.  The full log is also written to disk.
        self._btn_view_log = QPushButton("📄  View Log")
        self._btn_view_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_view_log.setStyleSheet(
            "QPushButton{background:transparent;color:#7ECFA0;"
            "border:1px solid #2A3A4A;border-radius:7px;"
            "padding:7px 14px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{color:#00C9A7;border-color:#00C9A7;}")
        self._btn_view_log.clicked.connect(self._show_log_dialog)
        bb.addWidget(self._btn_view_log)

        bottom_bar.inner().addLayout(bb)
        L.addWidget(bottom_bar)

        # ── Hidden log buffer (kept for backend compat & dialog use) ──────
        # The inline "Segmentation Log" card is REMOVED from the UI; logs
        # accumulate silently here, are written to disk after each run,
        # and can be inspected via the "View Log" button.
        self._log_txt = QTextEdit()
        self._log_txt.setReadOnly(True)
        self._log_txt.setVisible(False)

    # ── Cellpose tab ──────────────────────────────────────────────────────
    def _build_tab_cellpose(self):
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 14, 10, 10)
        lay.setSpacing(12)
        enabled = HAS_CELLPOSE

        if not enabled:
            lay.addWidget(_hint(
                "⚠  Cellpose is not installed.\n"
                "Run:  pip install cellpose"))

        m_row = QHBoxLayout()
        m_row.addWidget(_field("Method / model:"))
        self._cmb_cp_method = QComboBox()
        _polish_combo(self._cmb_cp_method)
        self._cmb_cp_method.addItems([
            "CellposeSAM  (cpsam — best for v4+)",
            "Cellpose cyto3  (universal)",
            "Cellpose cyto2",
            "Cellpose nuclei",
        ])
        self._cmb_cp_method.setFixedWidth(280)
        m_row.addWidget(self._cmb_cp_method)
        m_row.addStretch()
        lay.addLayout(m_row)

        gpu_row = QHBoxLayout()
        self._chk_gpu = QCheckBox("Use GPU  (auto-disabled if CUDA unavailable)")
        self._chk_gpu.setChecked(False)
        if HAS_TORCH:
            try:
                import torch
                if torch.cuda.is_available():
                    self._chk_gpu.setChecked(True)
                    self._chk_gpu.setText(
                        f"Use GPU  [{torch.cuda.get_device_name(0)}]")
            except Exception:
                pass
        gpu_row.addWidget(self._chk_gpu)
        gpu_row.addStretch()
        lay.addLayout(gpu_row)

        pg = QGridLayout()
        pg.setSpacing(10)

        pg.addWidget(_field("Diameter (0 = auto):"), 0, 0)
        self._spin_cp_diam = QSpinBox()
        self._spin_cp_diam.setRange(0, 2000)
        self._spin_cp_diam.setValue(0)
        self._spin_cp_diam.setSpecialValueText("auto-detect")
        self._spin_cp_diam.setFixedWidth(100)
        pg.addWidget(self._spin_cp_diam, 0, 1)

        pg.addWidget(_field("Cell probability threshold:"), 0, 2)
        self._dspin_cp_prob = QDoubleSpinBox()
        self._dspin_cp_prob.setRange(-10, 10)
        self._dspin_cp_prob.setValue(-0.5)
        self._dspin_cp_prob.setSingleStep(0.1)
        self._dspin_cp_prob.setFixedWidth(100)
        pg.addWidget(self._dspin_cp_prob, 0, 3)

        pg.addWidget(_field("Flow threshold:"), 1, 0)
        self._dspin_cp_flow = QDoubleSpinBox()
        self._dspin_cp_flow.setRange(0, 10)
        self._dspin_cp_flow.setValue(0.4)
        self._dspin_cp_flow.setSingleStep(0.05)
        self._dspin_cp_flow.setFixedWidth(100)
        pg.addWidget(self._dspin_cp_flow, 1, 1)

        pg.addWidget(_field("Min cell size (px):"), 1, 2)
        self._spin_cp_minsize = QSpinBox()
        self._spin_cp_minsize.setRange(1, 100000)
        self._spin_cp_minsize.setValue(50)
        self._spin_cp_minsize.setFixedWidth(90)
        pg.addWidget(self._spin_cp_minsize, 1, 3)

        pg.addWidget(_field("Batch size:"), 2, 0)
        self._spin_cp_batch = QSpinBox()
        self._spin_cp_batch.setRange(1, 64)
        self._spin_cp_batch.setValue(8)
        self._spin_cp_batch.setFixedWidth(80)
        pg.addWidget(self._spin_cp_batch, 2, 1)
        lay.addLayout(pg)

        lay.addWidget(_hint(
            "CellposeSAM gives best results with cellpose ≥ 4.  "
            "cyto3 is an excellent fallback.\n"
            "Lower cell-prob threshold (e.g. −0.8) → more cells detected.\n"
            "Live cells: see Live Cell Options below for dedicated parameters."))

        for widget in w.findChildren(QWidget):
            widget.setEnabled(enabled)
        lay.addStretch()
        self._tabs.addTab(w, "Cellpose / SAM")

    # ── StarDist tab ──────────────────────────────────────────────────────
    def _build_tab_stardist(self):
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 14, 10, 10)
        lay.setSpacing(12)
        enabled = HAS_STARDIST

        if not enabled:
            lay.addWidget(_hint(
                "⚠  StarDist is not installed.\n"
                "Run:  pip install stardist"))

        m_row = QHBoxLayout()
        m_row.addWidget(_field("Pre-trained model:"))
        self._cmb_sd_model = QComboBox()
        _polish_combo(self._cmb_sd_model)
        self._cmb_sd_model.addItems([
            "2D_versatile_fluo",
            "2D_versatile_he",
            "2D_paper_dsb2018",
        ])
        self._cmb_sd_model.setFixedWidth(240)
        m_row.addWidget(self._cmb_sd_model)
        m_row.addStretch()
        lay.addLayout(m_row)

        lay.addWidget(_hint(
            "StarDist excels at round/convex cells (nuclei, yeast, bacteria).\n"
            "2D_versatile_fluo — fluorescence images (most common).\n"
            "Works for both fixed and live-cell timelapse.  In live mode, the "
            "Live Cell Options card controls post-processing."))

        for widget in w.findChildren(QWidget):
            widget.setEnabled(enabled)
        lay.addStretch()
        self._tabs.addTab(w, "StarDist")

    # ── Classical tab  ────────────────────────────────────────────────────
    def _build_tab_classical(self):
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 14, 10, 10)
        lay.setSpacing(12)
        enabled = HAS_SKIMAGE

        if not enabled:
            lay.addWidget(_hint(
                "⚠  scikit-image is not installed.\n"
                "Run:  pip install scikit-image"))

        # ── Method selector ───────────────────────────────────────────────
        m_row = QHBoxLayout()
        m_row.addWidget(_field("Classical method:"))
        self._cmb_cl_method = QComboBox()
        _polish_combo(self._cmb_cl_method)
        # Fixed-cell methods shown by default; live-cell methods added on mode switch
        self._cmb_cl_method.addItems([
            "Auto Threshold (Otsu)",
            "Manual Threshold",
            "Watershed",
        ])
        self._cmb_cl_method.setFixedWidth(280)
        self._cmb_cl_method.currentTextChanged.connect(self._on_cl_method)
        m_row.addWidget(self._cmb_cl_method)
        m_row.addStretch()
        lay.addLayout(m_row)

        lay.addWidget(_hint(
            "Fixed cell — Otsu, Manual, Watershed.  All three use the enhanced "
            "morphological pipeline (smooth → threshold → open → close → fill).\n"
            "Live cell — switch to Live Cell mode to unlock single-object methods "
            "(Fixed Threshold / Auto Otsu) optimised for single-cell frames."))

        lay.addWidget(_divider())

        # ══════════════════════════════════════════════════════════════════
        #  Group A  — Morphological processing  (fixed-cell methods)
        # ══════════════════════════════════════════════════════════════════
        self._morph_group = QGroupBox("Morphological Processing  (Otsu / Manual / Watershed)")
        self._morph_group.setStyleSheet(
            "QGroupBox{border:1.5px solid #1E3040;border-radius:8px;"
            "margin-top:12px;padding:10px;}"
            "QGroupBox::title{color:#00C9A7;font-size:11px;font-weight:700;"
            "letter-spacing:1.5px;subcontrol-origin:margin;"
            "subcontrol-position:top left;left:12px;padding:0 6px;}")
        mg_lay = QVBoxLayout(self._morph_group)
        mg_lay.setSpacing(8)

        morph_row1 = QHBoxLayout()
        morph_row1.addWidget(_field("Gaussian smooth σ:"))
        self._dspin_cl_sigma = QDoubleSpinBox()
        self._dspin_cl_sigma.setRange(0.0, 20.0)
        self._dspin_cl_sigma.setValue(1.0)
        self._dspin_cl_sigma.setSingleStep(0.5)
        self._dspin_cl_sigma.setFixedWidth(80)
        self._dspin_cl_sigma.setToolTip(
            "Gaussian blur before thresholding.\n"
            "0 = disabled.  1–2 is typical for fluorescence images.")
        morph_row1.addWidget(self._dspin_cl_sigma)
        morph_row1.addSpacing(20)
        morph_row1.addWidget(_field("Opening radius (px):"))
        self._spin_cl_open = QSpinBox()
        self._spin_cl_open.setRange(0, 20)
        self._spin_cl_open.setValue(2)
        self._spin_cl_open.setFixedWidth(70)
        self._spin_cl_open.setToolTip(
            "Binary opening disk radius.\n"
            "Removes small bright noise/debris.\n0 = disabled.")
        morph_row1.addWidget(self._spin_cl_open)
        morph_row1.addSpacing(20)
        morph_row1.addWidget(_field("Closing radius (px):"))
        self._spin_cl_close = QSpinBox()
        self._spin_cl_close.setRange(0, 20)
        self._spin_cl_close.setValue(3)
        self._spin_cl_close.setFixedWidth(70)
        self._spin_cl_close.setToolTip(
            "Binary closing disk radius.\n"
            "Fills small gaps in cell bodies.\n0 = disabled.")
        morph_row1.addWidget(self._spin_cl_close)
        morph_row1.addStretch()
        mg_lay.addLayout(morph_row1)

        morph_row2 = QHBoxLayout()
        self._chk_cl_fill = QCheckBox("Fill holes in binary mask  (removes internal voids)")
        self._chk_cl_fill.setChecked(True)
        morph_row2.addWidget(self._chk_cl_fill)
        morph_row2.addStretch()
        mg_lay.addLayout(morph_row2)

        # ── Region selection (single-cell-per-frame option) ───────────────
        # When every frame should contain only one true cell but the
        # threshold pipeline tends to produce extra spurious regions
        # (small bright debris, organelle fragments, edge artefacts), this
        # picker keeps only the most plausible single cell per frame.
        # The "Largest + Centered" score is the same one already used by
        # the Live Cell – Otsu + Morphology method: area × (1 − d_norm),
        # where d_norm is the centroid-to-image-centre distance normalised
        # by the half-diagonal, so bright debris at the frame edge cannot
        # outscore a smaller but centred true cell.
        morph_row3 = QHBoxLayout()
        morph_row3.addWidget(_field("Region selection:"))
        self._cmb_cl_region_sel = QComboBox()
        _polish_combo(self._cmb_cl_region_sel)
        self._cmb_cl_region_sel.addItems([
            "All regions",
            "Single largest",
            "Single largest + Centered",
        ])
        self._cmb_cl_region_sel.setCurrentText("All regions")
        self._cmb_cl_region_sel.setFixedWidth(220)
        self._cmb_cl_region_sel.setToolTip(
            "All regions               — keep every cell that passes the size filter (default).\n"
            "Single largest            — keep ONLY the largest region by area.\n"
            "Single largest + Centered — keep ONLY the region with the highest\n"
            "                            score = area × (1 − d_norm), where d_norm is\n"
            "                            the distance from the region centroid to the\n"
            "                            image centre, normalised by the half-diagonal.\n"
            "                            Use this when every frame has exactly one true\n"
            "                            cell but Otsu/Watershed split it into multiple\n"
            "                            pieces, or pick up bright edge debris.")
        morph_row3.addWidget(self._cmb_cl_region_sel)
        morph_row3.addSpacing(12)
        morph_row3.addWidget(_hint(
            "Use ‘Single largest + Centered’ for one-cell-per-frame datasets "
            "(e.g. C. elegans timelapses)."))
        morph_row3.addStretch()
        mg_lay.addLayout(morph_row3)

        mg_lay.addWidget(_hint(
            "Pipeline: normalise → Gaussian smooth → threshold → opening → closing → fill holes → region selection.\n"
            "Matches the Neural Cell Segmentation Otsu notebook (region selection is an additional final step)."))

        lay.addWidget(self._morph_group)

        # ── Manual threshold row ──────────────────────────────────────────
        self._thr_row_widget = QWidget()
        self._thr_row_widget.setStyleSheet("background:transparent;")
        thr_inner = QHBoxLayout(self._thr_row_widget)
        thr_inner.setContentsMargins(0, 0, 0, 0)
        thr_inner.addWidget(_field("Manual threshold value  (raw intensity):"))
        self._spin_manual_thr = QSpinBox()
        self._spin_manual_thr.setRange(0, 65535)
        self._spin_manual_thr.setValue(128)
        self._spin_manual_thr.setFixedWidth(110)
        thr_inner.addWidget(self._spin_manual_thr)
        thr_inner.addStretch()
        self._thr_row_widget.setVisible(False)
        lay.addWidget(self._thr_row_widget)

        # ── Watershed row ─────────────────────────────────────────────────
        self._ws_row_widget = QWidget()
        self._ws_row_widget.setStyleSheet("background:transparent;")
        ws_inner = QHBoxLayout(self._ws_row_widget)
        ws_inner.setContentsMargins(0, 0, 0, 0)
        ws_inner.addWidget(_field("Watershed min distance (px):"))
        self._spin_ws_dist = QSpinBox()
        self._spin_ws_dist.setRange(1, 500)
        self._spin_ws_dist.setValue(10)
        self._spin_ws_dist.setFixedWidth(90)
        ws_inner.addWidget(self._spin_ws_dist)
        ws_inner.addStretch()
        self._ws_row_widget.setVisible(False)
        lay.addWidget(self._ws_row_widget)

        # ══════════════════════════════════════════════════════════════════
        #  Group B  — Live-cell threshold settings  (shown in live mode)
        # ══════════════════════════════════════════════════════════════════
        self._live_thr_group = QGroupBox(
            "Live Cell Threshold Settings  (single-object pipeline)")
        self._live_thr_group.setStyleSheet(
            "QGroupBox{border:1.5px solid #00C9A755;border-radius:8px;"
            "margin-top:12px;padding:10px;}"
            "QGroupBox::title{color:#00C9A7;font-size:11px;font-weight:700;"
            "letter-spacing:1.5px;subcontrol-origin:margin;"
            "subcontrol-position:top left;left:12px;padding:0 6px;}")
        ltg_lay = QVBoxLayout(self._live_thr_group)
        ltg_lay.setSpacing(8)

        ltg_lay.addWidget(_hint(
            "These options apply when any of the three Live Cell classical methods "
            "is selected (Fixed Threshold / Auto Otsu / Otsu + Morphology).\n"
            "Pipeline (from Dm_SOP_live-cell notebook):\n"
            "  normalize → uint8  →  threshold  →  (morph close*)  →  "
            "select region(s)  →  fill holes\n"
            "  * morphological closing is applied by the 'Otsu + Morphology' method only."))

        ltg_row1 = QHBoxLayout()
        self._chk_live_cl_norm = QCheckBox(
            "Normalize to uint8 before thresholding  (recommended)")
        self._chk_live_cl_norm.setChecked(True)
        self._chk_live_cl_norm.setToolTip(
            "Maps the full intensity range to 0-255 before applying the threshold.\n"
            "This makes the threshold value comparable across images with different "
            "bit depths or exposure levels.")
        ltg_row1.addWidget(self._chk_live_cl_norm)
        ltg_row1.addStretch()
        ltg_lay.addLayout(ltg_row1)

        ltg_row2 = QHBoxLayout()
        ltg_row2.addWidget(_field("Fixed threshold (uint8 scale, 0–255):"))
        self._spin_live_cl_thr = QSpinBox()
        self._spin_live_cl_thr.setRange(0, 255)
        self._spin_live_cl_thr.setValue(16)
        self._spin_live_cl_thr.setFixedWidth(80)
        self._spin_live_cl_thr.setToolTip(
            "Intensity cutoff on the 0-255 normalised scale.\n"
            "Default 16 works well for most live-cell fluorescence images.\n"
            "Increase to exclude more background; decrease to capture dim cell edges.")
        ltg_row2.addWidget(self._spin_live_cl_thr)
        ltg_row2.addSpacing(12)
        ltg_row2.addWidget(_hint(
            "← used only by Fixed Threshold; the two Otsu methods ignore this"))
        ltg_row2.addStretch()
        ltg_lay.addLayout(ltg_row2)

        ltg_row3 = QHBoxLayout()
        self._chk_live_cl_opencv = QCheckBox(
            "Use OpenCV contour-based hole fill  (most robust for irregular shapes)")
        self._chk_live_cl_opencv.setChecked(True)
        self._chk_live_cl_opencv.setEnabled(HAS_CV2)
        cv2_tip = ("Requires opencv-python.\nFalls back to scipy.ndimage.binary_fill_holes "
                   "automatically if cv2 is absent.\n"
                   "Install: pip install opencv-python") if not HAS_CV2 else \
                  ("Fills the largest external contour so that internal bright organelles "
                   "and vesicles are included in the cell mask — exactly as in the SOP notebook.")
        self._chk_live_cl_opencv.setToolTip(cv2_tip)
        ltg_row3.addWidget(self._chk_live_cl_opencv)
        ltg_row3.addStretch()
        ltg_lay.addLayout(ltg_row3)

        # ── Region selection mode (applies to all three live-cell methods) ──
        ltg_row4 = QHBoxLayout()
        ltg_row4.addWidget(_field("Region selection:"))
        self._cmb_live_cl_sel = QComboBox()
        _polish_combo(self._cmb_live_cl_sel)
        self._cmb_live_cl_sel.addItems(["Largest", "Largest + Centered"])
        self._cmb_live_cl_sel.setCurrentText("Largest")
        self._cmb_live_cl_sel.setFixedWidth(200)
        self._cmb_live_cl_sel.setToolTip(
            "Largest             — pick the N largest regions by area (legacy behaviour).\n"
            "Largest + Centered  — score = area × (1 − d_norm), where d_norm is the\n"
            "                       distance from the region centroid to the image\n"
            "                       centre, normalised by the half-diagonal.  Avoids\n"
            "                       picking bright debris near the frame edges.")
        ltg_row4.addWidget(self._cmb_live_cl_sel)
        ltg_row4.addSpacing(12)
        ltg_row4.addWidget(_hint(
            "Use 'Largest + Centered' for live-cell frames with edge debris."))
        ltg_row4.addStretch()
        ltg_lay.addLayout(ltg_row4)

        # ── Otsu + Morphology specific kernel sizes ────────────────────────
        self._otsu_morph_sub = QGroupBox(
            "Otsu + Morphology  —  kernel sizes  (notebook Cell 2: 5 / 5)")
        self._otsu_morph_sub.setStyleSheet(
            "QGroupBox{border:1px dashed #00C9A766;border-radius:6px;"
            "margin-top:8px;padding:8px;}"
            "QGroupBox::title{color:#7ECFA0;font-size:10px;font-weight:600;"
            "letter-spacing:1.2px;subcontrol-origin:margin;"
            "subcontrol-position:top left;left:10px;padding:0 6px;}")
        oms_lay = QHBoxLayout(self._otsu_morph_sub)
        oms_lay.setSpacing(8)

        oms_lay.addWidget(_field("Gaussian kernel (px, odd):"))
        self._spin_live_cl_gauss = QSpinBox()
        self._spin_live_cl_gauss.setRange(1, 31)
        self._spin_live_cl_gauss.setSingleStep(2)
        self._spin_live_cl_gauss.setValue(5)
        self._spin_live_cl_gauss.setFixedWidth(70)
        self._spin_live_cl_gauss.setToolTip(
            "Kernel size for cv2.GaussianBlur before Otsu thresholding.\n"
            "Must be odd; even values are auto-incremented.\n"
            "Default 5 (= notebook Dm_SOP_live-cell.ipynb Cell 2).")
        oms_lay.addWidget(self._spin_live_cl_gauss)
        oms_lay.addSpacing(20)

        oms_lay.addWidget(_field("Closing kernel (px):"))
        self._spin_live_cl_close = QSpinBox()
        self._spin_live_cl_close.setRange(1, 31)
        self._spin_live_cl_close.setValue(5)
        self._spin_live_cl_close.setFixedWidth(70)
        self._spin_live_cl_close.setToolTip(
            "Square kernel size for cv2.morphologyEx(MORPH_CLOSE).\n"
            "Fills small gaps and connects fragments after thresholding.\n"
            "Default 5 (= notebook Dm_SOP_live-cell.ipynb Cell 2).")
        oms_lay.addWidget(self._spin_live_cl_close)
        oms_lay.addStretch()

        ltg_lay.addWidget(self._otsu_morph_sub)
        self._otsu_morph_sub.setVisible(False)   # only shown for Otsu+Morphology

        self._live_thr_group.setVisible(False)   # shown only in live mode + live method
        lay.addWidget(self._live_thr_group)

        for widget in w.findChildren(QWidget):
            widget.setEnabled(enabled)
        lay.addStretch()
        self._tabs.addTab(w, "Classical (Threshold / Watershed)")

    # ── Live-cell options card  ───────────────────────────────────────────
    def _build_live_card(self):
        self._live_card = _Card()
        self._live_card.inner().addWidget(_sec("Live Cell Options  (Cellpose / StarDist)"))
        self._live_card.inner().addWidget(_hint(
            "These settings apply in Live Cell mode for Cellpose and StarDist methods.\n"
            "For threshold-based live-cell segmentation, use the 'Live Cell' methods "
            "in the Classical tab — their options appear there directly."))

        live_row1 = QHBoxLayout()
        self._chk_fill_holes = QCheckBox("Fill holes  (removes internal organelle artefacts)")
        self._chk_fill_holes.setChecked(True)
        live_row1.addWidget(self._chk_fill_holes)
        live_row1.addStretch()
        self._live_card.inner().addLayout(live_row1)

        live_row2 = QHBoxLayout()
        live_row2.addWidget(_field("Max cells to keep per frame:"))
        self._spin_live_n_keep = QSpinBox()
        self._spin_live_n_keep.setRange(1, 20)
        self._spin_live_n_keep.setValue(1)
        self._spin_live_n_keep.setToolTip(
            "Keeps only the N largest segmented objects.\n"
            "Set to 1 for single-cell live imaging.\n"
            "Increase if the frame genuinely contains multiple cells.")
        self._spin_live_n_keep.setFixedWidth(70)
        live_row2.addWidget(self._spin_live_n_keep)
        live_row2.addSpacing(24)
        self._chk_live_enhance = QCheckBox("Enhance contrast (CLAHE)  — helps dim/low-SNR cells")
        self._chk_live_enhance.setChecked(False)
        live_row2.addWidget(self._chk_live_enhance)
        live_row2.addStretch()
        self._live_card.inner().addLayout(live_row2)

        live_row3 = QHBoxLayout()
        live_row3.addWidget(_field("Cell-prob threshold (live):"))
        self._dspin_live_cp_prob = QDoubleSpinBox()
        self._dspin_live_cp_prob.setRange(-10, 10)
        self._dspin_live_cp_prob.setValue(-2.0)
        self._dspin_live_cp_prob.setSingleStep(0.1)
        self._dspin_live_cp_prob.setFixedWidth(90)
        self._dspin_live_cp_prob.setToolTip(
            "Cellpose only.\n"
            "Lower value → more lenient detection of dim outer boundary.\n"
            "Typical live-cell range: −3.0 to −1.0")
        live_row3.addWidget(self._dspin_live_cp_prob)
        live_row3.addSpacing(24)
        live_row3.addWidget(_field("Flow threshold (live):"))
        self._dspin_live_cp_flow = QDoubleSpinBox()
        self._dspin_live_cp_flow.setRange(0, 10)
        self._dspin_live_cp_flow.setValue(0.8)
        self._dspin_live_cp_flow.setSingleStep(0.05)
        self._dspin_live_cp_flow.setFixedWidth(90)
        self._dspin_live_cp_flow.setToolTip(
            "Cellpose only.\n"
            "Higher value → avoids splitting cell interior.\n"
            "Typical live-cell range: 0.6 – 1.0")
        live_row3.addWidget(self._dspin_live_cp_flow)
        live_row3.addStretch()
        self._live_card.inner().addLayout(live_row3)

        self._live_card.inner().addWidget(_hint(
            "Why does post-processing help for Cellpose/StarDist?\n"
            "Models trained on multi-cell fixed images treat bright organelles as 'cell "
            "edges' and fragment a single live cell into many objects.  Filling holes + "
            "keeping only the largest object corrects this without retraining the model."))

    # ─────────────────────────────────────────────────────────────────────
    #  Mode refresh helpers
    # ─────────────────────────────────────────────────────────────────────

    def _refresh_classical_methods(self, is_live: bool) -> None:
        """Add or remove live-cell classical methods based on current mode."""
        cur = self._cmb_cl_method.currentText()
        self._cmb_cl_method.blockSignals(True)
        self._cmb_cl_method.clear()

        fixed_methods = ["Auto Threshold (Otsu)", "Manual Threshold", "Watershed"]
        live_methods  = ["Live Cell – Fixed Threshold",
                         "Live Cell – Auto Otsu",
                         "Live Cell – Otsu + Morphology"]

        if is_live:
            self._cmb_cl_method.addItems(live_methods + fixed_methods)
            if cur not in live_methods + fixed_methods:
                self._cmb_cl_method.setCurrentIndex(0)
            else:
                self._cmb_cl_method.setCurrentText(cur)
        else:
            self._cmb_cl_method.addItems(fixed_methods)
            if cur in fixed_methods:
                self._cmb_cl_method.setCurrentText(cur)

        self._cmb_cl_method.blockSignals(False)
        self._on_cl_method(self._cmb_cl_method.currentText())

    # ═════════════════════════════════════════════════════════════════════
    #  Signal handlers
    # ═════════════════════════════════════════════════════════════════════

    def _on_mode_toggle(self, _state):
        sender = self.sender()
        if sender is self._rb_fixed and self._rb_fixed.isChecked():
            self._rb_live.setChecked(False)
        elif sender is self._rb_live and self._rb_live.isChecked():
            self._rb_fixed.setChecked(False)
        if not self._rb_fixed.isChecked() and not self._rb_live.isChecked():
            self._rb_fixed.setChecked(True)
        self._set_mode(self._rb_live.isChecked())

    def _on_cl_method(self, text: str):
        is_fixed_thr  = "Manual"            in text
        is_watershed  = "Watershed"         in text
        is_live_cl    = "Live Cell"         in text
        is_otsu_morph = "Otsu + Morphology" in text

        # Show/hide parameter rows
        self._thr_row_widget.setVisible(is_fixed_thr)
        self._ws_row_widget.setVisible(is_watershed)

        # Show morphological group only for non-live methods
        self._morph_group.setVisible(not is_live_cl)

        # Show live-cell threshold group only for live-cell methods
        self._live_thr_group.setVisible(is_live_cl)

        # Show the Otsu+Morphology kernel sub-group only for that specific method
        if hasattr(self, "_otsu_morph_sub"):
            self._otsu_morph_sub.setVisible(is_otsu_morph)

    def _browse(self, entry: QLineEdit):
        p = QFileDialog.getExistingDirectory(self, "Select folder")
        if p:
            entry.setText(p)

    def _update_ch_combos(self, text: str):
        chs = [c.strip() for c in text.split(",") if c.strip()]
        for cmb in (self._cmb_seg_ch, self._cmb_nuc_ch):
            cur = cmb.currentText()
            cmb.clear()
            if cmb is self._cmb_nuc_ch:
                cmb.addItem("None")
            cmb.addItems(chs)
            if cur in chs:
                cmb.setCurrentText(cur)

    # ─────────────────────────────────────────────────────────────────────
    # === CellPolariS dynamic-channel patch (merged from v3.0 upgraded) ===
    #  Dynamic channel rows  (auto-rebuilt when File Org publishes channels,
    #  or when the user clicks "Detect channels from folder").
    # ─────────────────────────────────────────────────────────────────────
    def _clear_channel_grid(self) -> None:
        """Remove every widget currently inside ``self._ch_grid``."""
        while self._ch_grid.count():
            item = self._ch_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._ch_entries.clear()
        self._ch_placeholder = None

    def _rebuild_channel_rows(self, channels: List[str]) -> None:
        """Build one chip per detected channel.

        ``channels`` is a list of zero-padded 2-digit strings such as
        ``['00', '01', '02']`` (matching the standard ``w00``, ``w01`` tags
        produced by File Organization).
        """
        # Preserve existing user-typed names so a re-detect doesn't wipe them.
        prior_names: Dict[str, str] = {}
        for lbl, entry in self._ch_entries:
            prior_names[lbl.text().strip()] = entry.text().strip()

        self._clear_channel_grid()

        if not channels:
            placeholder = QLabel(
                "No channels detected yet.\n"
                "→ Run File Organization first, or click "
                "'Detect channels from folder' below."
            )
            placeholder.setStyleSheet(
                "color:#6A8298;font-size:12px;font-style:italic;"
                "background:#0E1A26;border:1px dashed #1E3040;"
                "border-radius:7px;padding:14px;")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            placeholder.setWordWrap(True)
            self._ch_grid.addWidget(placeholder, 0, 0)
            self._ch_placeholder = placeholder
            self._lbl_ch_detected.setText("No channels detected yet.")
            self._lbl_ch_detected.setStyleSheet(
                "color:#6A8298;font-size:11px;background:transparent;")
            return

        # Clip to a sensible max so the strip doesn't blow out the layout.
        # Past 8 channels we wrap onto a second row.
        MAX_PER_ROW = 8
        for i, code in enumerate(channels):
            tag = f"w{code}"
            wrap = QFrame()
            wrap.setStyleSheet(
                "QFrame{background:#0E1A26;border:1px solid #1E3040;"
                "border-radius:7px;}")
            wlay = QHBoxLayout(wrap)
            wlay.setContentsMargins(8, 4, 8, 4)
            wlay.setSpacing(7)
            tag_lbl = QLabel(tag)
            tag_lbl.setStyleSheet(
                "color:#00C9A7;font-family:monospace;font-weight:700;"
                "font-size:13px;background:transparent;")
            tag_lbl.setFixedWidth(38)
            entry = QLineEdit(prior_names.get(tag, ""))
            entry.setMinimumWidth(110)
            entry.setPlaceholderText(f"name for {tag}")
            entry.setStyleSheet(
                "QLineEdit{background:transparent;border:none;color:#E2EAF0;"
                "font-size:13px;padding:2px 0;}")
            entry.textChanged.connect(self._on_channel_name_changed)
            wlay.addWidget(tag_lbl)
            wlay.addWidget(entry, 1)
            row = i // MAX_PER_ROW
            col = i % MAX_PER_ROW
            self._ch_grid.addWidget(wrap, row, col)
            self._ch_entries.append((tag_lbl, entry))

        # Friendly status line. Call out the "single w00 from File Org
        # default" case explicitly so the user understands why only one
        # chip appeared (rather than thinking the detection failed).
        if channels == ["00"]:
            self._lbl_ch_detected.setText(
                "✓ 1 channel detected:  w00   "
                "(File Org default — your source files had no channel tag, "
                "so every renamed file ends in _w00.tif)")
        else:
            self._lbl_ch_detected.setText(
                f"✓ {len(channels)} channel(s) detected:  "
                + ", ".join(f"w{c}" for c in channels))
        self._lbl_ch_detected.setStyleSheet(
            "color:#00C9A7;font-size:11px;background:transparent;")

        # Rebuild order field from any names already typed
        self._refresh_channel_order_from_entries()

    def _on_channel_name_changed(self, _txt: str = "") -> None:
        """When the user types a name, refresh the comma-separated order field."""
        self._refresh_channel_order_from_entries()

    def _refresh_channel_order_from_entries(self) -> None:
        names = [e.text().strip() for _, e in self._ch_entries if e.text().strip()]
        # Block signals to avoid loops when textChanged fires.
        from PyQt6.QtCore import QSignalBlocker
        blk = QSignalBlocker(self._entry_order)
        self._entry_order.setText(", ".join(names))
        del blk
        # Refresh the seg/nuc combos manually since we just blocked the signal.
        self._update_ch_combos(self._entry_order.text())

    def _scan_input_for_channels(self, folder: str) -> List[str]:
        """Walk ``folder`` and return a sorted list of unique 2-digit channel
        codes detected from filenames matching the standard pattern.

        Recognises both the new ``_w00`` / ``_w01`` style and the legacy
        ``_C1`` / ``_C2`` style for backwards compatibility.
        """
        if not folder or not os.path.isdir(folder):
            return []
        seen: set = set()
        # Match either _w<digits> or _C<digits> right before the extension,
        # OR the same tokens followed by another underscore (e.g. _w00_z01).
        rx_w = re.compile(r"_w(\d+)(?:[_.]|$)", re.IGNORECASE)
        rx_c = re.compile(r"_C(\d+)(?:[_.]|$)")
        VALID_EXT = (".tif", ".tiff", ".png", ".jpg", ".jpeg",
                     ".ome.tif", ".ome.tiff")
        try:
            for entry in os.listdir(folder):
                low = entry.lower()
                if not any(low.endswith(ext) for ext in VALID_EXT):
                    continue
                m = rx_w.search(entry) or rx_c.search(entry)
                if m:
                    raw = m.group(1)
                    # zero-pad to width 2 for a clean w00/w01 display
                    seen.add(raw.zfill(2))
        except OSError:
            return []
        return sorted(seen)

    def _on_detect_channels_clicked(self) -> None:
        """Scan the segmentation input folder and rebuild the channel rows."""
        folder = self._row_seg.entry.text().strip()
        if not folder:
            self._lbl_ch_detected.setText(
                "✗ Set the Segmentation Folder first, then click Detect.")
            self._lbl_ch_detected.setStyleSheet(
                "color:#FF8A6B;font-size:11px;background:transparent;")
            return
        if not os.path.isdir(folder):
            self._lbl_ch_detected.setText(f"✗ Folder not found: {folder}")
            self._lbl_ch_detected.setStyleSheet(
                "color:#FF8A6B;font-size:11px;background:transparent;")
            return
        codes = self._scan_input_for_channels(folder)
        if not codes:
            self._lbl_ch_detected.setText(
                "✗ No channel tags (w00, w01, …) found in this folder.")
            self._lbl_ch_detected.setStyleSheet(
                "color:#F0A500;font-size:11px;background:transparent;")
            self._rebuild_channel_rows([])
            return
        self._rebuild_channel_rows(codes)
        self._last_detected_channels = codes
        # Publish the discovered channels into the shared context so other
        # tabs (e.g. Polarity) can also benefit.
        if self._ctx is not None and hasattr(self._ctx, "update"):
            try:
                self._ctx.update(channels=codes, num_channels=len(codes))
            except Exception:
                pass

    def _log(self, msg: str, col: str = "#7ECFA0"):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_txt.append(
            f'<span style="color:#3A5060;">[{ts}]</span> '
            f'<span style="color:{col};">{msg}</span>')
        self._log_txt.ensureCursorVisible()
        # Inline single-line status — only the latest message is shown.
        if hasattr(self, "_lbl_status_inline"):
            short = msg.strip()
            if len(short) > 110:
                short = short[:107] + "…"
            self._lbl_status_inline.setText(short)
            self._lbl_status_inline.setStyleSheet(
                f"color:{col};font-size:13px;background:transparent;")
        if self._console:
            self._console.log(msg, col)

    def _show_log_dialog(self):
        """Open the accumulated segmentation log in a popup dialog."""
        from PyQt6.QtWidgets import QDialog
        dlg = QDialog(self)
        dlg.setWindowTitle("Segmentation Log")
        dlg.resize(900, 600)
        dlg.setStyleSheet(
            "QDialog{background:#0F1923;}"
            "QPushButton{background:transparent;color:#7ECFA0;"
            "border:1px solid #2A3A4A;border-radius:7px;"
            "padding:7px 16px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{color:#00C9A7;border-color:#00C9A7;}")
        v = QVBoxLayout(dlg)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        title = QLabel("Segmentation Log")
        title.setStyleSheet(
            "color:#E8F0F6;font-size:18px;font-weight:700;background:transparent;")
        v.addWidget(title)

        info = QLabel(
            "The full log is also written to "
            "<span style='color:#00C9A7;'>&lt;output&gt;/segmentation_log.txt</span> "
            "after every run.")
        info.setStyleSheet("color:#7090A8;font-size:12px;background:transparent;")
        v.addWidget(info)

        # Embed the persistent QTextEdit content (re-create a viewer copy
        # so the live buffer stays untouched).
        viewer = QTextEdit()
        viewer.setReadOnly(True)
        viewer.setStyleSheet(
            "QTextEdit{background:#0A1018;border:1px solid #1E2E3E;"
            "border-radius:8px;padding:10px;color:#7ECFA0;"
            "font-family:'Cascadia Code','Fira Code','Consolas',monospace;"
            "font-size:13px;}")
        viewer.setHtml(self._log_txt.toHtml())
        v.addWidget(viewer, 1)

        bb = QHBoxLayout()
        bb.addStretch()
        save_btn = QPushButton("Save to file…")
        save_btn.clicked.connect(lambda: self._save_log_dialog(viewer))
        clr_btn = QPushButton("Clear")
        clr_btn.clicked.connect(lambda: (self._log_txt.clear(), viewer.clear()))
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dlg.accept)
        bb.addWidget(save_btn)
        bb.addWidget(clr_btn)
        bb.addWidget(close_btn)
        v.addLayout(bb)
        dlg.exec()

    def _save_log_dialog(self, viewer):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save segmentation log", "segmentation_log.txt",
            "Text files (*.txt)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(viewer.toPlainText())
            except Exception as e:
                QMessageBox.warning(self, "Save failed", str(e))

    def _autosave_log_to_output(self):
        """Persist the full log to <output>/segmentation_log.txt after a run."""
        out = self._row_out.entry.text().strip()
        if not out or not os.path.isdir(out):
            return
        try:
            with open(os.path.join(out, "segmentation_log.txt"),
                      "w", encoding="utf-8") as f:
                f.write(self._log_txt.toPlainText())
        except Exception:
            pass

    # ═════════════════════════════════════════════════════════════════════
    #  Params & validation
    # ═════════════════════════════════════════════════════════════════════

    def _active_method(self) -> str:
        idx = self._tabs.currentIndex()
        if idx == 0:
            txt = self._cmb_cp_method.currentText()
            return "CellposeSAM" if "SAM" in txt else "Cellpose"
        elif idx == 1:
            return "StarDist"
        return self._cmb_cl_method.currentText()

    def _validate(self) -> Optional[str]:
        if not self._row_seg.entry.text().strip():
            return "Please set the Segmentation Folder."
        if not os.path.isdir(self._row_seg.entry.text().strip()):
            return "Segmentation Folder does not exist."
        if not self._row_out.entry.text().strip():
            return "Please set the Output Folder."
        if not [c.strip() for c in self._entry_order.text().split(",") if c.strip()]:
            return "Channel order is empty."
        if not self._channel_map():
            return "No channel names entered."

        method = self._active_method()
        is_live = self._rb_live.isChecked()
        if "Live Cell" in method and not is_live:
            return ("Live Cell methods require Live Cell mode to be selected.\n"
                    "Enable 'Live Cell / Timelapse' above, or choose a different method.")
        return None

    def _channel_map(self) -> dict:
        return {lbl.text().strip(): e.text().strip()
                for lbl, e in self._ch_entries if e.text().strip()}

    def _channel_order(self) -> list:
        return [c.strip() for c in self._entry_order.text().split(",") if c.strip()]

    def _build_params(self) -> dict:
        method = self._active_method()
        cp_txt = self._cmb_cp_method.currentText()
        if "cyto3" in cp_txt:    cp_model = "cyto3"
        elif "cyto2" in cp_txt:  cp_model = "cyto2"
        elif "nuclei" in cp_txt: cp_model = "nuclei"
        else:                     cp_model = "cpsam"

        nuc      = self._cmb_nuc_ch.currentText()
        max_area = self._spin_max_area.value()

        return dict(
            method        = method,
            seg_folder    = self._row_seg.entry.text().strip(),
            ext_folder    = self._row_ext.entry.text().strip() or None,
            out_folder    = self._row_out.entry.text().strip(),
            channel_map   = self._channel_map(),
            channel_order = self._channel_order(),
            seg_channel   = self._cmb_seg_ch.currentText(),
            nuc_channel   = None if nuc == "None" else nuc,
            file_ext      = self._entry_ext.text().strip() or ".tif",
            ch_pattern    = self._entry_pattern.text().strip() or r"_w(\d+)\.(tif|tiff)$",
            is_live       = self._rb_live.isChecked(),
            # ── Cellpose ──
            cp_model      = cp_model,
            use_gpu       = self._chk_gpu.isChecked(),
            cp_diam       = self._spin_cp_diam.value() or None,
            cp_cellprob   = self._dspin_cp_prob.value(),
            cp_flow       = self._dspin_cp_flow.value(),
            cp_min_size   = self._spin_cp_minsize.value(),
            cp_batch      = self._spin_cp_batch.value(),
            # ── StarDist ──
            sd_model      = self._cmb_sd_model.currentText(),
            # ── Classical (fixed-cell morphological pipeline) ──
            manual_thr         = self._spin_manual_thr.value(),
            ws_min_dist        = self._spin_ws_dist.value(),
            cl_smooth_sigma    = self._dspin_cl_sigma.value(),
            cl_open_radius     = self._spin_cl_open.value(),
            cl_close_radius    = self._spin_cl_close.value(),
            cl_fill_holes      = self._chk_cl_fill.isChecked(),
            cl_region_selection = self._cmb_cl_region_sel.currentText(),
            # ── Live-cell threshold pipeline ──
            live_cl_normalize_uint8 = self._chk_live_cl_norm.isChecked(),
            live_cl_thr             = self._spin_live_cl_thr.value(),
            live_cl_opencv_fill     = self._chk_live_cl_opencv.isChecked(),
            live_cl_selection       = self._cmb_live_cl_sel.currentText(),
            live_cl_gauss_k         = self._spin_live_cl_gauss.value(),
            live_cl_close_k         = self._spin_live_cl_close.value(),
            # ── Live-cell Cellpose / StarDist ──
            live_fill_holes   = self._chk_fill_holes.isChecked(),
            live_n_keep       = self._spin_live_n_keep.value(),
            live_enhance      = self._chk_live_enhance.isChecked(),
            live_cp_cellprob  = self._dspin_live_cp_prob.value(),
            live_cp_flow      = self._dspin_live_cp_flow.value(),
            # ── Filters ──
            flt_boundary  = self._chk_flt_boundary.isChecked(),
            flt_sat       = self._chk_flt_sat.isChecked(),
            flt_sat_thr   = self._spin_sat.value(),
            flt_area      = self._chk_flt_area.isChecked(),
            flt_min_area  = self._spin_min_area.value(),
            flt_max_area  = max_area if max_area > 0 else None,
            # ── Output ──
            save_verify   = self._chk_verify.isChecked(),
            save_cells    = self._chk_cells.isChecked(),
            save_csv      = self._chk_csv.isChecked(),
            cell_pad      = self._spin_pad.value(),
            mask_outside  = self._chk_mask_outside.isChecked(),
            bg_sub        = self._chk_bg_sub.isChecked(),
            bg_val        = self._spin_bg.value(),
            # ── Parallelism ──
            n_workers     = int(self._spin_workers.value()),
        )

    # ═════════════════════════════════════════════════════════════════════
    #  Run / Abort
    # ═════════════════════════════════════════════════════════════════════

    def _run(self):
        err = self._validate()
        if err:
            QMessageBox.warning(self, "Validation error", err)
            return

        params = self._build_params()
        self._in_preview_run = False
        mode   = "Live / Timelapse" if params["is_live"] else "Fixed"
        self._log(f"══ Starting segmentation  [{params['method']}]  [{mode}] ══")
        self._progress.setValue(0)
        self._btn_run.setEnabled(False)
        self._btn_preview.setEnabled(False)
        self._btn_abort.setEnabled(True)
        self._lbl_handoff.setText(
            "🔄  Segmentation running …  "
            "Results will forward to Morphology Correction when complete.")
        self._lbl_handoff.setStyleSheet(
            "color:#F0A500;font-size:12px;background:transparent;")

        # Step 5: flip the status card to RUNNING
        self._refresh_status_card(
            forced_state=PanelState.RUNNING,
            status_text="Generating masks …",
        )

        if self._console:
            self._console.set_status("Segmentation running …", "#F0A500")
            self._console.set_progress(0)

        self._worker = SegWorker(params)
        self._worker.progress.connect(self._on_progress)
        self._worker.log.connect(self._log)
        self._worker.result_ready.connect(self._on_result)
        self._worker.finished.connect(self._on_done)
        self._worker.start()

    def _abort(self):
        """Request the worker stop, with a watchdog that restores the UI
        if the worker thread is wedged in a non-interruptible call.

        v0.1.4 fix:  the previous implementation only set the worker's
        abort flag and emitted a log line.  If the worker was blocked
        inside a C-extension call that does not poll the flag (Cellpose
        inference, scipy filter, OpenCV op), the ``finished`` signal
        would never fire and the Run / Test Segmentation / Abort buttons
        would stay disabled forever — forcing the user to restart the
        whole pipeline.  The watchdog below restores the button state
        after a short grace period so the user can recover without
        restarting CellPolariS.  The worker thread is left to wind down
        in the background; it can no longer corrupt UI state because we
        clear the ``self._worker`` reference at the same time.
        """
        if not self._worker:
            return
        try:
            self._worker.abort()
        except Exception:
            pass
        self._log("⛔  Abort requested … (waiting up to 5 s for worker to stop)",
                  "#F0A500")
        if not hasattr(self, "_abort_watchdog") or self._abort_watchdog is None:
            self._abort_watchdog = QTimer(self)
            self._abort_watchdog.setSingleShot(True)
            self._abort_watchdog.timeout.connect(self._force_reset_after_abort)
        self._abort_watchdog.start(5000)   # 5-second grace period

    def _force_reset_after_abort(self):
        """Watchdog callback: restore UI if the worker did not stop.

        Called by QTimer 5 s after Abort was clicked.  If
        ``_on_done`` / ``_on_preview_done`` has already fired (success
        or normal failure path), the abort button will already be
        disabled and this becomes a no-op.  Otherwise we force-restore
        Run / Test Segmentation / Abort to a recoverable state and warn
        the user that a background thread may still be running.
        """
        if self._btn_abort.isEnabled():
            self._log(
                "⚠  Worker did not respond to abort within 5 s.  UI reset; "
                "a background task may still be running until it reaches a "
                "checkpoint.  Subsequent runs will create a new worker.",
                "#F0A500")
            self._btn_run.setEnabled(True)
            self._btn_preview.setEnabled(True)
            self._btn_abort.setEnabled(False)
            if hasattr(self, "_in_preview_run"):
                self._in_preview_run = False
            if self._console:
                self._console.set_status("Aborted (UI reset)", "#F0A500")
                self._console.set_progress(0)

    def _on_progress(self, v: int):
        self._progress.setValue(v)
        if self._console:
            self._console.set_progress(v)

    def _on_result(self, result: dict):
        self._last_result = result
        # Populate verification grid
        try:
            self._verify_widget.load_from_result(
                result, self._cmb_seg_ch.currentText())
        except Exception:
            pass
        if self._ctx is not None:
            try:
                self._ctx.update(
                    masks_folder      = result.get("masks_folder", ""),
                    cells_folder      = result.get("cells_folder", ""),
                    cells_mask_folder = result.get("cells_mask_folder", ""),
                    cells_csv         = result.get("cells_csv", ""),
                    channel_map       = self._channel_map(),
                    channel_order     = self._channel_order(),
                    seg_method        = self._active_method(),
                    is_live           = self._rb_live.isChecked(),
                )
                if hasattr(self._ctx, "mark_done"):
                    self._ctx.mark_done("segmentation")
                if hasattr(self._ctx, "reset_downstream"):
                    self._ctx.reset_downstream("morphology")
            except Exception as e:
                self._log(f"  ⚠  Context update failed: {e}", "#F0A500")

    def _on_done(self, success: bool, summary: str):
        # v0.1.4: cancel the abort watchdog if it is still pending —
        # the worker reached its finished signal on its own.
        if getattr(self, "_abort_watchdog", None) is not None:
            self._abort_watchdog.stop()
        self._btn_run.setEnabled(True)
        self._btn_preview.setEnabled(True)
        self._btn_abort.setEnabled(False)
        col = "#00C9A7" if success else "#FF6B6B"
        self._log(summary, col)

        # Persist the full segmentation log to disk so the inline UI can
        # remain clean.  Users can open it via "View Log" or read the file.
        self._autosave_log_to_output()

        if self._console:
            label = "Segmentation complete" if success else "Segmentation failed"
            self._console.set_status(label, col)
            self._console.set_progress(100 if success else 0)

        if success:
            masks_folder = self._last_result.get("masks_folder", "")
            cells_csv    = self._last_result.get("cells_csv", "")
            n_cells      = self._last_result.get("cell_count", 0)
            n_ok         = self._last_result.get("ok", 0)
            n_total      = self._last_result.get("total", 0)

            self._lbl_handoff.setText(
                f"✅  Segmentation complete — {n_cells} cells across {n_ok}/{n_total} "
                f"image sets.\n"
                f"    Masks:  {masks_folder}\n"
                f"    CSV  :  {cells_csv or '(not saved)'}\n"
                f"    → Forwarded to Morphology Correction tab automatically.")
            self._lbl_handoff.setStyleSheet(
                "color:#00C9A7;font-size:12px;background:transparent;")
            self.stage_completed.emit(masks_folder, cells_csv)
            # Step 5: status card → DONE
            self._refresh_status_card(
                forced_state=PanelState.DONE,
                status_text=f"Segmentation complete — {n_cells} cell(s) across "
                            f"{n_ok}/{n_total} image sets.",
            )
        else:
            self._lbl_handoff.setText(
                "❌  Segmentation failed.  Check the log for details.")
            self._lbl_handoff.setStyleSheet(
                "color:#FF6B6B;font-size:12px;background:transparent;")
            # Step 5: status card → ERROR
            self._refresh_status_card(
                forced_state=PanelState.ERROR,
                status_text="Segmentation failed — see log for details.",
            )

    # ═════════════════════════════════════════════════════════════════════
    #  Test Segmentation  (added v0.2.2)
    # ─────────────────────────────────────────────────────────────────────
    #  User-facing name: "Test Segmentation".  Internal name: "preview".
    #  Iterative parameter tuning without committing to a full run.
    #
    #  Run on first 5 images only.
    #  Output goes to a tempfile.mkdtemp() folder, NOT the user's output.
    #  Pipeline context is NEVER touched:
    #     • no self._ctx.update(...)
    #     • no mark_done("segmentation")
    #     • no reset_downstream("morphology")
    #     • no self.stage_completed.emit(...)
    #  Status card stays where it was — IDLE if never run, DONE if a real
    #  run already happened. Test never advances pipeline state.
    #  Cells extraction + CSV are disabled for speed (test only needs
    #  the masks + verification PNGs to populate the right-panel grid).
    #  Temp folders are tracked on self._preview_dirs and cleaned up on:
    #     • next test (old dirs deleted before new one is created)
    #     • panel close (closeEvent)
    #     • Python exit (atexit handler registered in __init__)
    # ═════════════════════════════════════════════════════════════════════

    def _run_preview(self):
        """Fast, non-committing segmentation on the first 5 images.

        User-facing label is 'Test Segmentation'.  The internal name stays
        'preview' because that's the accurate technical concept — this is
        a dry-run that previews segmentation results without committing.
        """
        err = self._validate()
        if err:
            QMessageBox.warning(self, "Validation error", err)
            return

        # Clean up any old preview dirs before creating a new one — keeps
        # disk usage bounded even if the user tests dozens of times.
        self._cleanup_preview_dirs()

        try:
            preview_dir = tempfile.mkdtemp(prefix="cellpolaris_test_")
        except OSError as e:
            QMessageBox.critical(
                self, "Test Segmentation failed",
                f"Could not create temporary folder for test run:\n{e}")
            return
        self._preview_dirs.append(preview_dir)

        # Build standard params, then override for test/preview.
        params = self._build_params()
        params["out_folder"]       = preview_dir
        params["preview_mode"]     = True
        params["preview_n_images"] = 5
        # Speed overrides — test only needs masks + verification PNGs.
        params["save_csv"]    = False
        params["save_cells"]  = False
        params["n_workers"]   = 1
        # Force verification PNGs on (the right-panel grid needs them).
        params["save_verify"] = True

        self._in_preview_run = True
        self._last_preview_result = {}

        mode = "Live / Timelapse" if params["is_live"] else "Fixed"
        self._log(
            f"══ Test Segmentation  [{params['method']}]  [{mode}]  —  "
            f"up to 5 images, temporary output ══", "#F0A500")
        self._log(f"   Temp folder: {preview_dir}", "#7090A8")

        self._progress.setValue(0)
        self._btn_preview.setEnabled(False)
        self._btn_run.setEnabled(False)
        self._btn_abort.setEnabled(True)

        self._lbl_handoff.setText(
            "🔬  Test Segmentation running …  up to 5 images.\n"
            "    Results will NOT be saved to your output folder and "
            "will NOT be forwarded downstream.")
        self._lbl_handoff.setStyleSheet(
            "color:#F0A500;font-size:12px;background:transparent;")

        # NOTE: we deliberately do NOT call _refresh_status_card with
        # PanelState.RUNNING here — the pipeline status card reflects
        # *committed* state, and Test Segmentation doesn't commit.
        if self._console:
            self._console.set_status("Test Segmentation running …", "#F0A500")
            self._console.set_progress(0)

        self._worker = SegWorker(params)
        self._worker.progress.connect(self._on_progress)
        self._worker.log.connect(self._log)
        self._worker.result_ready.connect(self._on_preview_result)
        self._worker.finished.connect(self._on_preview_done)
        self._worker.start()

    def _on_preview_result(self, result: dict):
        """Test Segmentation result handler (internally 'preview').

        Key difference from `_on_result`: we ONLY update the verification
        grid so the user can inspect masks visually.  We do NOT touch
        self._ctx, do NOT mark the stage done, and do NOT emit
        stage_completed.  The pipeline state must remain exactly where
        it was before the test started.
        """
        self._last_preview_result = result
        try:
            self._verify_widget.load_from_result(
                result, self._cmb_seg_ch.currentText())
        except Exception as e:
            self._log(f"  ⚠  Test grid update failed: {e}", "#F0A500")

    def _on_preview_done(self, success: bool, summary: str):
        # v0.1.4: cancel the abort watchdog if it is still pending —
        # the test-segmentation worker reached its finished signal.
        if getattr(self, "_abort_watchdog", None) is not None:
            self._abort_watchdog.stop()
        self._in_preview_run = False
        self._btn_preview.setEnabled(True)
        self._btn_run.setEnabled(True)
        self._btn_abort.setEnabled(False)

        col = "#00C9A7" if success else "#FF6B6B"
        self._log(summary, col)

        if self._console:
            label = "Test Segmentation complete" if success else "Test Segmentation failed"
            self._console.set_status(label, col)
            self._console.set_progress(100 if success else 0)

        if success:
            n_cells = int(self._last_preview_result.get("cell_count", 0))
            n_ok    = int(self._last_preview_result.get("ok", 0))
            n_total = int(self._last_preview_result.get("total", 0))
            self._lbl_handoff.setText(
                f"🔬  Test Segmentation complete — {n_cells} cell(s) found "
                f"across {n_ok}/{n_total} image(s).\n"
                f"    Inspect the verification grid on the right.  "
                f"Adjust parameters and Test again, or click "
                f"▶ Run Segmentation to commit to the full dataset.\n"
                f"    (Nothing has been saved to your output folder.)")
            self._lbl_handoff.setStyleSheet(
                "color:#F0A500;font-size:12px;background:transparent;")
        else:
            self._lbl_handoff.setText(
                "❌  Test Segmentation failed.  Check the log for details — "
                "your output folder is untouched.")
            self._lbl_handoff.setStyleSheet(
                "color:#FF6B6B;font-size:12px;background:transparent;")

        # IMPORTANT: do NOT call _refresh_status_card with DONE/ERROR
        # here.  Test Segmentation is a sandbox — it must not change the
        # panel's pipeline status.  We deliberately leave the card alone.

    def _cleanup_preview_dirs(self):
        """Remove every temp folder this panel ever created for Test runs.

        Called from three places, all of which are safe to invoke
        repeatedly (idempotent):
          • the start of every new Test run (so disk usage stays bounded);
          • this widget's closeEvent (panel/window close);
          • atexit (registered in __init__, last-ditch cleanup).
        Errors are swallowed silently — these are temp dirs, the OS will
        garbage-collect them eventually.
        """
        dirs = getattr(self, "_preview_dirs", None) or []
        for d in dirs:
            try:
                if d and os.path.isdir(d):
                    shutil.rmtree(d, ignore_errors=True)
            except Exception:
                pass
        self._preview_dirs = []

    def closeEvent(self, event):  # type: ignore[override]
        # Best-effort cleanup of Test Segmentation temp folders on panel
        # close.  The atexit handler is a second safety net in case
        # closeEvent is never fired (e.g. app force-killed).
        try:
            self._cleanup_preview_dirs()
        except Exception:
            pass
        super().closeEvent(event)

    def _on_cells_removed(self, n_removed: int, n_remaining: int):
        """
        Called by CellVerificationWidget after the user soft-deletes cells via
        the verification grid.  We:
          • cache the updated count back into self._last_result so other code
            that reads it (e.g. context refresh) stays consistent,
          • refresh the handoff status line to reflect the new total,
          • re-emit stage_completed so downstream panels reload the CSV.
        Pipeline-context paths (masks_folder, cells_csv) are unchanged — the
        engine rewrites the same files in place — so we just nudge listeners.
        """
        if n_removed <= 0:
            return

        # Update cached cell count
        try:
            cur = int(self._last_result.get("cell_count", 0))
        except (TypeError, ValueError):
            cur = 0
        new_total = max(0, cur - int(n_removed))
        self._last_result["cell_count"] = new_total

        masks_folder = self._last_result.get("masks_folder", "")
        cells_csv    = self._last_result.get("cells_csv", "")
        n_ok         = self._last_result.get("ok", 0)
        n_total      = self._last_result.get("total", 0)

        self._lbl_handoff.setText(
            f"✅  Segmentation complete — {new_total} cells across "
            f"{n_ok}/{n_total} image sets   "
            f"(− {n_removed} removed via verification grid).\n"
            f"    Masks:  {masks_folder}\n"
            f"    CSV  :  {cells_csv or '(not saved)'}\n"
            f"    → Downstream panels will pick up the updated CSV "
            f"on their next refresh.")
        self._lbl_handoff.setStyleSheet(
            "color:#00C9A7;font-size:12px;background:transparent;")

        plural = "" if n_removed == 1 else "s"
        self._log(
            f"  ◐  Removed {n_removed} cell{plural} via verification grid · "
            f"{new_total} cells remain · artefacts moved to .deleted/",
            "#00C9A7")

        # Refresh pipeline context so downstream stages see the updated state.
        if getattr(self, "_ctx", None) is not None:
            try:
                self._ctx.update(
                    masks_folder = masks_folder,
                    cells_folder = self._last_result.get("cells_folder", ""),
                    cells_csv    = cells_csv,
                )
            except Exception:
                pass

        # Re-emit so any listeners (Morphology auto-forward, etc.) re-read.
        if masks_folder or cells_csv:
            self.stage_completed.emit(masks_folder, cells_csv)


# ═══════════════════════════════════════════════════════════════════════════
#  Standalone test entry point
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)

    win = QWidget()
    win.setWindowTitle("CellPolariS — Segmentation Panel  v3.0")
    win.resize(1150, 950)
    lay = QVBoxLayout(win)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(SegmentationPanel())
    win.show()
    sys.exit(app.exec())
