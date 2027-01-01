"""
CellPolariS — Morphology Correction Panel
══════════════════════════════════════════════════════════════════════════
Standalone PyQt6 module.  Place in the same folder as cellpolaris_gui.py
and import with:

    from morphology_panel import MorphologyPanel

What this panel does
────────────────────
Applies the Bijective Circular Transform (v24.8) to each extracted cell
image, converting every cell into a standardised circular frame ready for
polarity analysis.

Two input modes
───────────────
  MODE A — Extracted cells only (no separate mask)
    • Input folder = cells/{ChannelName}/ from the segmentation step
    • Mask is derived automatically as:  img > 0  (non-zero pixels)
    • Use this when cells were already extracted with background zeroed out

  MODE B — Extracted cells + separate mask files
    • Input folder = cells/{ChannelName}/
    • Mask folder  = cells/masks/  (or any folder with *_mask.tiff files)
    • Mask matched by stripping the channel-name suffix:
        260109SP04_1A_C0001_Tubulin.tiff  →  260109SP04_1A_C0001_mask.tiff

Layer selection (directly from the transform code)
───────────────────────────────────────────────────
  'all'      → every erosion shell  (default, recommended)
  'boundary' → outermost N shells   (cell cortex / membrane signal)
  'center'   → innermost N shells   (cell core / nucleus signal)

Skip option
───────────
  A prominent "Skip" button lets the user bypass this step entirely,
  passing the segmentation output straight to Polarity Calculation.

Dependencies (all standard science packages — no DL framework needed)
──────────────────────────────────────────────────────────────────────
  numpy, opencv-python (cv2), scipy, scikit-image, tqdm

══════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import csv
import gc
import glob
import json
import os
import re
import sys
import time
import traceback
import warnings
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple, Dict

import numpy as np

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QComboBox, QCheckBox, QSpinBox,
    QDoubleSpinBox, QTextEdit, QFileDialog, QFrame, QGroupBox,
    QScrollArea, QProgressBar, QMessageBox, QSizePolicy,
    QButtonGroup, QRadioButton, QGridLayout, QTabWidget,
    QStyledItemDelegate,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QFont, QColor, QImage, QPixmap

# === CellPolariS v0.2 Step 5 — shared panel-status card =====================
from .panel_status_card import PanelStatusCard, PanelState, derive_state_from_context

warnings.filterwarnings("ignore")

# ─────────────────────────────────────────────────────────────
#  Dependency checks
# ─────────────────────────────────────────────────────────────
def _has(pkg: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(pkg) is not None

HAS_CV2     = _has("cv2")
HAS_SCIPY   = _has("scipy")
HAS_SKIMAGE = _has("skimage")
HAS_NUMPY   = _has("numpy")
HAS_TIFFFILE= _has("tifffile")
HAS_TQDM    = _has("tqdm")

_ALL_DEPS_OK = all([HAS_CV2, HAS_SCIPY, HAS_SKIMAGE, HAS_NUMPY])

# ─────────────────────────────────────────────────────────────
#  Stylesheet (self-contained)
# ─────────────────────────────────────────────────────────────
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
    padding:6px 11px;color:#E2EAF0;min-width:140px;font-size:13px;}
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
QRadioButton{spacing:9px;color:#C0D0DC;font-size:13px;}
QRadioButton::indicator{width:17px;height:17px;border-radius:9px;
    border:2px solid #2A3A4A;background:#162030;}
QRadioButton::indicator:checked{background:#00C9A7;border-color:#00C9A7;}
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
# in the Smoothing / Colormap / Channel / Cell dropdowns.  Swapping in
# QStyledItemDelegate forces Qt's own paint path, which respects the QSS
# rules above (the ``QComboBox QAbstractItemView::item …`` selectors).
# We also pin a per-widget stylesheet copy of those rules so the fix
# survives when this panel is hosted inside an app whose global QSS lacks
# the item-level selectors.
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


# ─────────────────────────────────────────────────────────────
#  Small reusable widgets
# ─────────────────────────────────────────────────────────────
def _title(text: str) -> QLabel:
    l = QLabel(text)
    l.setStyleSheet("color:#E8F0F6;font-size:24px;font-weight:800;background:transparent;"
                    "letter-spacing:0.3px;")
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
    l.setStyleSheet("color:#5A7088;font-size:12px;background:transparent;font-style:italic;")
    l.setWordWrap(True)
    return l

def _mode_chip(text: str) -> QLabel:
    """Read-only mode indicator chip."""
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


# ─────────────────────────────────────────────────────────────
#  Collapsible accordion card  (matches Setup / Segmentation style)
#  Local copy — kept independent of segmentation_panel to avoid
#  cross-panel coupling.
# ─────────────────────────────────────────────────────────────
class _AccordionHeader(QFrame):
    """Clickable header strip used by :class:`CollapsibleCard`."""
    clicked = pyqtSignal()

    def mousePressEvent(self, ev) -> None:  # type: ignore[override]
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)


class CollapsibleCard(QFrame):
    """Animated accordion card for optional / advanced disclosures.

    Used by the Morphology panel to fold the path inputs and the
    duplicate top-of-page status card behind a single click —
    same look-and-feel as the Setup and Segmentation pages.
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


class _PrimaryBtn(QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(38)
        self.setStyleSheet("""
            QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #00C9A7,stop:1 #0088FF);color:#0A1520;border:none;
                border-radius:8px;padding:8px 22px;font-weight:700;font-size:13px;}
            QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #00E5BE,stop:1 #2299FF);}
            QPushButton:disabled{background:#1E3040;color:#3A5060;}""")


class _SecBtn(QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(36)
        self.setStyleSheet("""
            QPushButton{background:transparent;color:#00C9A7;
                border:1.5px solid #00C9A7;border-radius:8px;
                padding:7px 18px;font-weight:600;font-size:12px;}
            QPushButton:hover{background:rgba(0,201,167,0.1);}
            QPushButton:disabled{color:#2A4A4A;border-color:#2A4A4A;}""")


class _WarnBtn(QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(36)
        self.setStyleSheet("""
            QPushButton{background:transparent;color:#FF6B6B;
                border:1.5px solid #FF6B6B;border-radius:8px;
                padding:7px 18px;font-weight:600;font-size:12px;}
            QPushButton:hover{background:rgba(255,107,107,0.1);}""")


class _SkipBtn(QPushButton):
    """Large prominent skip button."""
    def __init__(self):
        super().__init__("⏭   Skip Morphology Correction  (forward segmentation output to Polarity)")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(46)
        self.setStyleSheet("""
            QPushButton{background:#141E2C;color:#7090A8;
                border:2px dashed #2A3A4A;border-radius:10px;
                padding:10px 24px;font-weight:600;font-size:13px;}
            QPushButton:hover{background:#1A2540;color:#A0C0D8;
                border-color:#4A6080;}""")


class _PathRow(QWidget):
    def __init__(self, label: str, placeholder: str = ""):
        super().__init__()
        self.setStyleSheet("background:transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        lbl = _field(label)
        lbl.setFixedWidth(170)
        lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(placeholder or f"Select {label.lower()} …")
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


class _PkgBadge(QLabel):
    def __init__(self, pkg: str, ok: bool):
        super().__init__()
        if ok:
            self.setText(f"  ✓ {pkg}  ")
            self.setStyleSheet(
                "color:#00C9A7;background:#00C9A722;border:1px solid #00C9A755;"
                "border-radius:8px;padding:2px 6px;font-size:11px;font-weight:600;")
        else:
            self.setText(f"  ✗ {pkg}  ")
            self.setStyleSheet(
                "color:#F0A500;background:#F0A50022;border:1px solid #F0A50055;"
                "border-radius:8px;padding:2px 6px;font-size:11px;font-weight:600;")
            self.setToolTip(f"Install:  pip install {pkg.lower()}")


# ══════════════════════════════════════════════════════════════
#  BIJECTIVE CIRCULAR TRANSFORM  (embedded from v24.8 FINAL)
#  Exact algorithm — no modifications
# ══════════════════════════════════════════════════════════════
class _Transform:
    """
    Wraps the v24.8 FINAL bijective circular transform.
    Imported lazily inside the worker thread.
    """

    @staticmethod
    def compute_shape_center(mask):
        from scipy.ndimage import distance_transform_edt
        from skimage.morphology import medial_axis
        m = mask.astype(bool)
        if not np.any(m):
            return 0.0, 0.0
        dt = distance_transform_edt(m)
        try:
            skel = medial_axis(m)
            sy, sx = np.where(skel)
            if sy.size > 0:
                w = dt[sy, sx].astype(np.float64)
                ws = w.sum()
                if ws > 0:
                    return float((sy * w).sum() / ws), float((sx * w).sum() / ws)
        except Exception:
            pass
        max_val = dt.max()
        if max_val > 0:
            yy, xx = np.where(dt >= max_val - 1e-9)
            return float(yy.mean()), float(xx.mean())
        ys, xs = np.where(m)
        return float(ys.mean()), float(xs.mean())

    @staticmethod
    def find_optimal_anchor_angle(mask, cy, cx):
        TWO_PI = 2.0 * np.pi
        ys, xs = np.where(mask > 0)
        if len(ys) < 10:
            return -np.pi / 2
        dy = ys.astype(np.float64) - cy
        dx = xs.astype(np.float64) - cx
        cov = np.cov(dx, dy)
        evals, evecs = np.linalg.eig(cov)
        evals, evecs = np.real(evals), np.real(evecs)  # NumPy >= 2.4: eig() returns complex
        idx = np.argsort(evals)[::-1]
        mv = evecs[:, idx[0]]
        return float(np.arctan2(mv[1], mv[0]) % TWO_PI)

    @staticmethod
    def single_pixel_erosion(binary_image):
        import cv2
        cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        return (cv2.erode(binary_image.astype(np.uint8),
                          cross, iterations=1) > 0).astype(np.uint8)

    @staticmethod
    def angular_diff(a1, a2):
        TWO_PI = 2.0 * np.pi
        diff = abs(a1 - a2) % TWO_PI
        return min(diff, TWO_PI - diff)

    @staticmethod
    def order_first_shell_aligned(shell_ys, shell_xs, cy, cx, target_angle):
        import cv2
        TWO_PI = 2.0 * np.pi
        n = len(shell_ys)
        if n <= 1:
            return np.arange(n, dtype=np.int32)
        min_y, max_y = int(shell_ys.min()), int(shell_ys.max())
        min_x, max_x = int(shell_xs.min()), int(shell_xs.max())
        pad = 2
        h = max_y - min_y + 1 + 2 * pad
        w = max_x - min_x + 1 + 2 * pad
        img = np.zeros((h, w), dtype=np.uint8)
        ly = (shell_ys - min_y + pad).astype(np.int32)
        lx = (shell_xs - min_x + pad).astype(np.int32)
        img[ly, lx] = 255
        contours, _ = cv2.findContours(img, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        if not contours:
            angles = np.arctan2(shell_ys - cy, shell_xs - cx) % TWO_PI
            return np.argsort(angles).astype(np.int32)
        all_pts = []
        for cnt in contours:
            all_pts.extend([(int(p[0][1]), int(p[0][0])) for p in cnt])
        pos_map = {pt: i for i, pt in enumerate(all_pts)}
        pixpos = []
        for i in range(n):
            pt = (int(ly[i]), int(lx[i]))
            if pt in pos_map:
                pixpos.append((float(pos_map[pt]), i))
            else:
                ang = np.arctan2(
                    ly[i] - (cy - min_y + pad),
                    lx[i] - (cx - min_x + pad)) % TWO_PI
                pixpos.append((ang * n, i))
        pixpos.sort(key=lambda t: t[0])
        order = np.array([i for _, i in pixpos], dtype=np.int32)
        ordered_ys = shell_ys[order]
        ordered_xs = shell_xs[order]
        angles = np.arctan2(ordered_ys - cy, ordered_xs - cx) % TWO_PI
        diffs = np.abs(np.arctan2(np.sin(angles - target_angle),
                                   np.cos(angles - target_angle)))
        return np.roll(order, -int(np.argmin(diffs)))

    @staticmethod
    def order_shell_angle_guarded(shell_ys, shell_xs, parent_ys, parent_xs,
                                   parent_order, parent_pos_img, cy, cx):
        from scipy.spatial import cKDTree
        TWO_PI = 2.0 * np.pi
        n = len(shell_ys)
        if n <= 1:
            return np.arange(n, dtype=np.int32), np.zeros(n, dtype=np.int32)
        opy = parent_ys[parent_order].astype(np.int32)
        opx = parent_xs[parent_order].astype(np.int32)
        Np = len(opy)
        if Np == 0:
            return np.arange(n, dtype=np.int32), np.zeros(n, dtype=np.int32)
        parent_pos_img.fill(-1)
        parent_pos_img[opy, opx] = np.arange(Np, dtype=np.int32)
        H, W = parent_pos_img.shape
        child_info = []
        need_tree = False
        for i in range(n):
            y, x = int(shell_ys[i]), int(shell_xs[i])
            child_ang = np.arctan2(y - cy, x - cx)
            candidates = []
            for dy in range(-2, 3):
                yy = y + dy
                if 0 <= yy < H:
                    for dx in range(-2, 3):
                        xx = x + dx
                        if 0 <= xx < W:
                            p = int(parent_pos_img[yy, xx])
                            if p >= 0:
                                py, px = opy[p], opx[p]
                                pang = np.arctan2(py - cy, px - cx)
                                d = abs(child_ang - pang) % TWO_PI
                                if min(d, TWO_PI - d) < 1.6:
                                    candidates.append(p)
            if candidates:
                if len(candidates) == 1:
                    ppos = candidates[0]
                else:
                    angs = TWO_PI * np.array(candidates) / Np
                    z = np.exp(1j * angs).mean()
                    mean_pos = ((np.angle(z) + TWO_PI) % TWO_PI) * Np / TWO_PI
                    ppos = min(candidates,
                               key=lambda c: min(abs(c - mean_pos),
                                                  Np - abs(c - mean_pos)))
            else:
                ppos = -1
                need_tree = True
            child_info.append([float(ppos), 0.0, i])
        if need_tree:
            tree = cKDTree(np.column_stack([opy, opx]))
            for j in range(n):
                if child_info[j][0] < 0:
                    _, idx = tree.query(
                        [int(shell_ys[child_info[j][2]]),
                         int(shell_xs[child_info[j][2]])], k=1)
                    child_info[j][0] = float(idx)
        parent_assignments = np.array([int(ci[0]) for ci in child_info],
                                       dtype=np.int32)
        for j in range(n):
            ppos = int(child_info[j][0]) % Np
            py, px = opy[ppos], opx[ppos]
            y, x = int(shell_ys[child_info[j][2]]), int(shell_xs[child_info[j][2]])
            child_info[j][1] = float(np.arctan2(y - py, x - px) % TWO_PI)
        child_info.sort(key=lambda t: (t[0], t[1]))
        sorted_indices = np.array([int(t[2]) for t in child_info], dtype=np.int32)
        sorted_pa = parent_assignments[sorted_indices]
        parent_indices = np.array([t[0] for t in child_info])
        ideal = (parent_indices / Np) * n
        diffs = ((ideal - np.arange(n) + n / 2) % n) - n / 2
        shift = int(np.round(np.median(diffs)))
        if shift != 0:
            sorted_indices = np.roll(sorted_indices, shift)
            sorted_pa = np.roll(sorted_pa, shift)
        return sorted_indices, sorted_pa

    # ── fix helpers ───────────────────────────────────────────
    @staticmethod
    def _8neighbors(shell_ys, shell_xs):
        n = len(shell_ys)
        if n < 2:
            return []
        coord_to_idx = {(int(shell_ys[i]), int(shell_xs[i])): i for i in range(n)}
        pairs = []
        for i in range(n):
            y, x = int(shell_ys[i]), int(shell_xs[i])
            for dy, dx in [(0,1),(1,-1),(1,0),(1,1)]:
                if (y+dy, x+dx) in coord_to_idx:
                    j = coord_to_idx[(y+dy, x+dx)]
                    if i < j:
                        pairs.append((i, j))
        return pairs

    @staticmethod
    def _circ_dist(i1, i2, n):
        if n <= 1:
            return 0
        d = abs(i1 - i2)
        return min(d, n - d)

    @classmethod
    def _fix_inp(cls, order, shell_ys, shell_xs, max_iter=10):
        n = len(order)
        if n < 4:
            return order
        result = order.copy()
        for _ in range(max_iter):
            oys, oxs = shell_ys[result], shell_xs[result]
            pairs = cls._8neighbors(oys, oxs)
            viols = [(i, j, cls._circ_dist(i, j, n))
                     for i, j in pairs if cls._circ_dist(i, j, n) >= 2]
            if not viols:
                break
            viols.sort(key=lambda x: -x[2])
            idx1, idx2, _ = viols[0]
            best_r, best_c = None, len(viols)
            for a, b in [(idx1,(idx1-1)%n),(idx1,(idx1+1)%n),
                         (idx2,(idx2-1)%n),(idx2,(idx2+1)%n)]:
                if a == b:
                    continue
                test = result.copy()
                test[a], test[b] = test[b], test[a]
                tv = [(i,j,cls._circ_dist(i,j,n))
                      for i,j in cls._8neighbors(shell_ys[test], shell_xs[test])
                      if cls._circ_dist(i,j,n) >= 2]
                if len(tv) < best_c:
                    best_c, best_r = len(tv), test
            if best_r is not None and best_c < len(viols):
                result = best_r
            else:
                break
        return result

    @staticmethod
    def _fix_seam(sorted_idx, parent_a, shell_ys, shell_xs, Np, seam_w=3):
        n = len(sorted_idx)
        if n < 4 or Np < 4:
            return sorted_idx
        result = sorted_idx.copy()
        pa = parent_a.copy()
        def is_seam(p): return p < seam_w or p >= Np - seam_w
        def correct_order(p1, p2):
            if p1 >= Np - seam_w and p2 < seam_w: return True
            if p2 >= Np - seam_w and p1 < seam_w: return False
            return p1 < p2
        for _ in range(3):
            improved = False
            for i in range(n):
                j = (i+1) % n
                if not (is_seam(pa[i]) and is_seam(pa[j])): continue
                crosses = ((pa[i] < seam_w and pa[j] >= Np - seam_w) or
                           (pa[j] < seam_w and pa[i] >= Np - seam_w))
                if crosses and not correct_order(pa[i], pa[j]):
                    result[i], result[j] = result[j], result[i]
                    pa[i], pa[j] = pa[j], pa[i]
                    improved = True
                    break
            if not improved:
                break
        return result

    @staticmethod
    def _fix_connectivity(sorted_idx, shell_ys, shell_xs, max_fixes=5):
        n = len(sorted_idx)
        if n < 4:
            return sorted_idx
        result = sorted_idx.copy()
        def are_8nb(a, b):
            y1,x1 = int(shell_ys[result[a]]), int(shell_xs[result[a]])
            y2,x2 = int(shell_ys[result[b]]), int(shell_xs[result[b]])
            return abs(y1-y2) <= 1 and abs(x1-x2) <= 1 and (y1!=y2 or x1!=x2)
        for _ in range(max_fixes):
            improved = False
            for i in range(n):
                j  = (i+1) % n
                k  = (i+2) % n
                if not are_8nb(i, j) and are_8nb(i, k):
                    result[j], result[k] = result[k], result[j]
                    improved = True
                    break
            if not improved:
                break
        return result

    @classmethod
    def _order_shell_robust(cls, shell_ys, shell_xs, prev_ys, prev_xs,
                             prev_order, parent_pos_img, cy, cx):
        Np = len(prev_ys)
        order, pa = cls.order_shell_angle_guarded(
            shell_ys, shell_xs, prev_ys, prev_xs, prev_order,
            parent_pos_img, cy, cx)
        order = cls._fix_inp(order, shell_ys, shell_xs, 5)
        order = cls._fix_seam(order, pa, shell_ys, shell_xs, Np, 3)
        order = cls._fix_connectivity(order, shell_ys, shell_xs, 3)
        return order, pa

    @classmethod
    def extract_shells(cls, mask, cy, cx, start_angle, max_iter=500):
        current = mask.copy().astype(np.uint8)
        shells = []
        prev_ys = prev_xs = prev_order = None
        parent_pos_img = np.empty(mask.shape, dtype=np.int32)
        for _ in range(max_iter):
            eroded = cls.single_pixel_erosion(current)
            shell_mask = (current > 0) & (eroded == 0)
            if not np.any(shell_mask):
                break
            ys, xs = np.where(shell_mask)
            ys, xs = ys.astype(np.int32), xs.astype(np.int32)
            if prev_ys is None:
                order = cls.order_first_shell_aligned(ys, xs, cy, cx, start_angle)
            else:
                order, _ = cls._order_shell_robust(
                    ys, xs, prev_ys, prev_xs, prev_order,
                    parent_pos_img, cy, cx)
            shells.append((ys[order], xs[order]))
            prev_ys, prev_xs, prev_order = ys, xs, order
            current = eroded
        return shells

    @classmethod
    def allocate_ring(cls, n_positions, radius_start, center, output_size,
                      used, start_angle, phase_corr):
        TWO_PI = 2.0 * np.pi
        cy, cx = center
        H, W   = output_size
        r      = float(radius_start)
        theta_start = start_angle + phase_corr
        for _ in range(50000):
            n_samples = max(8 * n_positions, 2000)
            theta = np.linspace(theta_start, theta_start - TWO_PI,
                                 n_samples, endpoint=False)
            y = np.round(cy + r * np.sin(theta)).astype(np.int32)
            x = np.round(cx + r * np.cos(theta)).astype(np.int32)
            if y.min() < 0 or y.max() >= H or x.min() < 0 or x.max() >= W:
                raise RuntimeError("Canvas too small")
            seen, available = set(), []
            for yi, xi in zip(y, x):
                pos = (yi, xi)
                if pos not in used and pos not in seen:
                    seen.add(pos)
                    available.append(pos)
            if len(available) >= n_positions:
                if len(available) > 1:
                    angs = np.arctan2(
                        np.array([p[0] for p in available]) - cy,
                        np.array([p[1] for p in available]) - cx) % TWO_PI
                    diffs = np.abs(np.arctan2(
                        np.sin(angs - start_angle),
                        np.cos(angs - start_angle)))
                    best = int(np.argmin(diffs))
                    if best > 0:
                        available = available[best:] + available[:best]
                idx = np.floor(
                    np.arange(n_positions) * (len(available) / n_positions)
                ).astype(np.int32)
                sel = [available[i] for i in idx]
                return (np.array([p[0] for p in sel]),
                        np.array([p[1] for p in sel]), r)
            r += 1.0
        raise RuntimeError("Ring allocation failed")

    @classmethod
    def transform(cls, gray: np.ndarray, mask: np.ndarray,
                  layer_type: str = 'all', layer_count: int = 5,
                  margin: int = 10, headroom: int = 300,
                  min_gap: float = 2.0) -> Tuple[np.ndarray, Optional[tuple]]:
        """
        Bijective circular transform v24.8 FINAL.

        Parameters
        ----------
        gray        : 2-D grayscale image (uint8 / uint16)
        mask        : binary mask, same shape as gray
        layer_type  : 'all' | 'boundary' | 'center'
        layer_count : shells to keep when layer_type != 'all'
        margin      : canvas padding in pixels
        headroom    : extra radius buffer in pixels
        min_gap     : minimum gap between consecutive rings in pixels

        Returns
        -------
        (circle_image, mapping)  or  (zeros, None) on empty mask
        """
        TWO_PI = 2.0 * np.pi
        cy, cx = cls.compute_shape_center(mask)
        start_angle = cls.find_optimal_anchor_angle(mask, cy, cx)

        # 1. Extract ALL shells  [0]=outermost  [-1]=innermost
        shells = cls.extract_shells(mask, cy, cx, start_angle)
        if not shells:
            return np.zeros((101, 101), dtype=gray.dtype), None

        # 2. Layer selection
        lc = max(1, int(layer_count))
        if layer_type == 'boundary':
            shells = shells[:lc]
        elif layer_type == 'center':
            shells = shells[-lc:]
        # else 'all' → keep everything

        # 3. Reverse: innermost → smallest ring radius
        shells_rev  = shells[::-1]
        shell_sizes = [len(s[0]) for s in shells_rev]
        init_radii  = [n / TWO_PI for n in shell_sizes]

        max_r  = max(init_radii) + len(shells_rev) * min_gap + margin + headroom
        canvas = int(np.ceil(2 * max_r)) | 1
        H, W   = canvas, canvas
        out_cy, out_cx = H // 2, W // 2

        # Phase correction
        outer_r     = init_radii[-1]
        y_ideal     = int(np.round(out_cy + outer_r * np.sin(start_angle)))
        x_ideal     = int(np.round(out_cx + outer_r * np.cos(start_angle)))
        actual_ang  = float(np.arctan2(y_ideal - out_cy, x_ideal - out_cx) % TWO_PI)
        phase_corr  = start_angle - actual_ang

        circle = np.zeros((H, W), dtype=gray.dtype)
        used   = set()
        src_y_all, src_x_all, dst_y_all, dst_x_all = [], [], [], []
        prev_r = 0.0

        for i, (ys, xs) in enumerate(shells_rev):
            if len(ys) == 0:
                continue
            min_r = max(init_radii[i], prev_r + min_gap)
            y_out, x_out, act_r = cls.allocate_ring(
                len(ys), min_r, (out_cy, out_cx),
                (H, W), used, start_angle, phase_corr)
            circle[y_out, x_out] = gray[ys, xs]
            used.update(zip(y_out.tolist(), x_out.tolist()))
            src_y_all.append(ys);    src_x_all.append(xs)
            dst_y_all.append(y_out); dst_x_all.append(x_out)
            prev_r = act_r

        mapping = (
            np.concatenate(src_y_all), np.concatenate(src_x_all),
            np.concatenate(dst_y_all), np.concatenate(dst_x_all),
        )
        return circle, mapping


# ══════════════════════════════════════════════════════════════
#  WORKER THREAD
# ══════════════════════════════════════════════════════════════

from typing import Any


def _state_get(state: Any, *names: str) -> str:
    """Return the first non-empty string-like attribute present on a state object."""
    if state is None:
        return ""
    for name in names:
        try:
            value = getattr(state, name)
        except Exception:
            continue
        if value:
            return str(value)
    return ""


def _norm_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


class MorphWorker(QThread):
    """
    Background worker for the morphology / circular-transform stage.

    Professional upgrades in this version
    -------------------------------------
    • Accepts either a cells/ folder, a single channel folder, or a broader
      segmentation output folder and normalises it automatically.
    • Auto-detects channel subfolders when the user leaves the channel list
      blank, which matches how SegmentationPanel writes cells/{channel}/.
    • Infers the per-cell mask folder (cells/masks/) when separate-mask mode
      is enabled but the user did not supply it explicitly.
    • Emits a rich result payload so the panel and the shared pipeline context
      can update downstream tabs safely.
    """

    progress = pyqtSignal(int)
    log = pyqtSignal(str, str)
    result_ready = pyqtSignal(dict)
    finished = pyqtSignal(bool, str)

    _IMAGE_EXTS = {".tif", ".tiff", ".png", ".jpg", ".jpeg"}
    _IGNORE_DIRS = {"masks", "visualization", "verification", "__macosx", "preview"}

    def __init__(self, params: dict):
        super().__init__()
        self.params = params
        self._abort = False

    def abort(self):
        self._abort = True

    def _log(self, msg: str, col: str = "#7ECFA0"):
        self.log.emit(msg, col)

    def _prog(self, v: int):
        self.progress.emit(v)

    @classmethod
    def _is_supported_image(cls, filename: str) -> bool:
        lower = filename.lower()
        return any(lower.endswith(ext) for ext in cls._IMAGE_EXTS)

    @classmethod
    def _iter_image_files(cls, folder: str) -> List[str]:
        if not os.path.isdir(folder):
            return []
        files: List[str] = []
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and cls._is_supported_image(name):
                files.append(path)
        return files

    @classmethod
    def _normalise_input_folder(cls, in_folder: str) -> Tuple[str, str]:
        """
        Accept a few common user-selected upstream paths and convert them into
        the actual cells folder expected by the circular-transform stage.
        """
        folder = os.path.abspath(in_folder)
        if not os.path.isdir(folder):
            return folder, ""

        cells_child = os.path.join(folder, "cells")
        if os.path.isdir(cells_child):
            return cells_child, f"  ↳ Auto-detected cells folder: {cells_child}"

        base = os.path.basename(folder).lower()
        if base == "masks":
            sibling_cells = os.path.join(os.path.dirname(folder), "cells")
            if os.path.isdir(sibling_cells):
                return sibling_cells, f"  ↳ Using sibling cells folder: {sibling_cells}"

        return folder, ""

    @classmethod
    def _infer_mask_folder(cls, in_folder: str, explicit_mask_folder: str = "") -> str:
        if explicit_mask_folder and os.path.isdir(explicit_mask_folder):
            return explicit_mask_folder

        candidates = [
            os.path.join(in_folder, "masks"),
            os.path.join(os.path.dirname(in_folder), "cells", "masks"),
            os.path.join(os.path.dirname(in_folder), "masks"),
        ]
        for candidate in candidates:
            if os.path.isdir(candidate):
                return candidate
        return explicit_mask_folder or ""

    @classmethod
    def _discover_channel_dirs(
        cls,
        in_folder: str,
        requested_channels: List[str],
    ) -> Tuple[List[Tuple[str, str]], List[str]]:
        if not os.path.isdir(in_folder):
            return [], list(requested_channels or [])

        existing: List[Tuple[str, str]] = []
        for name in sorted(os.listdir(in_folder)):
            path = os.path.join(in_folder, name)
            if not os.path.isdir(path):
                continue
            if name.startswith(".") or name.lower() in cls._IGNORE_DIRS:
                continue
            if cls._iter_image_files(path):
                existing.append((name, path))

        if not requested_channels:
            return existing, []

        matched: List[Tuple[str, str]] = []
        missing: List[str] = []
        by_norm = {_norm_token(name): (name, path) for name, path in existing}

        for requested in requested_channels:
            key = _norm_token(requested)
            hit = by_norm.get(key)
            if hit is None:
                for name, path in existing:
                    norm_name = _norm_token(name)
                    if key in norm_name or norm_name in key:
                        hit = (name, path)
                        break
            if hit is None:
                missing.append(requested)
            elif hit not in matched:
                matched.append(hit)

        return matched, missing

    @staticmethod
    def _build_mask_lookup(mask_folder: str) -> Dict[str, str]:
        lookup: Dict[str, str] = {}
        if not os.path.isdir(mask_folder):
            return lookup
        for name in os.listdir(mask_folder):
            if not MorphWorker._is_supported_image(name):
                continue
            path = os.path.join(mask_folder, name)
            if os.path.isfile(path):
                lookup[Path(name).stem.lower()] = path
        return lookup

    @staticmethod
    def _mask_candidate_stems(image_filename: str) -> List[str]:
        stem = Path(image_filename).stem
        candidates: List[str] = []

        m = re.match(r'^(.*?_C\d{4})(?:_.+)?$', stem, re.IGNORECASE)
        if m:
            candidates.append(f"{m.group(1)}_mask")

        c = re.search(r'(.*?)(?:_([^_]+))?(_C\d{4})$', stem, re.IGNORECASE)
        if c:
            prefix = c.group(1) or ''
            cpart = c.group(3)
            candidates.append(f"{prefix}{cpart}_mask")

        candidates.append(f"{stem}_mask")
        return list(dict.fromkeys(x.lower() for x in candidates if x))

    @classmethod
    def _resolve_mask_path(cls, image_filename: str, mask_lookup: Dict[str, str]) -> Optional[str]:
        for candidate in cls._mask_candidate_stems(image_filename):
            hit = mask_lookup.get(candidate)
            if hit:
                return hit
        return None

    @staticmethod
    def _load_image(path: str) -> np.ndarray:
        """
        Load a 2-D image preserving its source dtype.

        Prefer ``tifffile`` for TIFFs when available because OpenCV's
        ``COLOR_BGR2GRAY`` can lose precision on 16-bit 3-channel data,
        and ``cv2.imread`` may also re-interpret channel order.
        Falls back to OpenCV for all non-TIFF formats and when tifffile
        is missing.
        """
        import cv2
        # --- preferred path: tifffile for .tif/.tiff -----------------
        if HAS_TIFFFILE and path.lower().endswith((".tif", ".tiff")):
            try:
                import tifffile
                img = np.asarray(tifffile.imread(path))
                # RGB(A) → gray, in floating point, then cast back to source dtype
                if img.ndim == 3 and img.shape[-1] in (3, 4):
                    orig_dtype = img.dtype
                    r = img[..., 0].astype(np.float32)
                    g = img[..., 1].astype(np.float32)
                    b = img[..., 2].astype(np.float32)
                    gray_f = 0.299 * r + 0.587 * g + 0.114 * b
                    if np.issubdtype(orig_dtype, np.integer):
                        info = np.iinfo(orig_dtype)
                        img = np.clip(gray_f, info.min, info.max).astype(orig_dtype)
                    else:
                        img = gray_f.astype(orig_dtype)
                elif img.ndim > 2:
                    # Multi-page or stack → take the first plane (intensity)
                    img = img[0]
                return img
            except Exception:
                pass  # fall through to OpenCV
        # --- fallback path: OpenCV -----------------------------------
        img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise IOError(f"Cannot read: {path}")
        if img.ndim == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return img

    @staticmethod
    def _save_image(path: str, img: np.ndarray):
        import cv2
        cv2.imwrite(path, img)

    def run(self):
        if not _ALL_DEPS_OK:
            missing = [p for p, ok in [("cv2", HAS_CV2), ("scipy", HAS_SCIPY), ("skimage", HAS_SKIMAGE)] if not ok]
            msg = f"Missing packages: {', '.join(missing)}. Run: pip install opencv-python scipy scikit-image"
            self._log(f"✗  {msg}", "#FF6B6B")
            self.finished.emit(False, msg)
            return

        p = self.params
        in_folder = p.get("in_folder", "")
        mask_mode = p.get("mask_mode", "auto")
        out_folder = p.get("out_folder", "")
        layer_type = p.get("layer_type", "all")
        layer_count = int(p.get("layer_count", 5))
        margin = int(p.get("margin", 10))
        headroom = int(p.get("headroom", 300))
        min_gap = float(p.get("min_gap", 2.0))
        save_mapping = bool(p.get("save_mapping", False))
        channels = list(p.get("channels", []) or [])

        in_folder, normalise_note = self._normalise_input_folder(in_folder)
        mask_folder = self._infer_mask_folder(in_folder, p.get("mask_folder", ""))

        self._log("══ Morphology Correction started ══")
        self._log(f"  Input  : {in_folder}")
        self._log(f"  Output : {out_folder}")
        self._log(f"  Mask mode  : {mask_mode}")
        self._log(f"  Layer type : {layer_type!r}   count: {layer_count}")
        if normalise_note:
            self._log(normalise_note, "#00C9A7")
        if mask_mode == "separate" and mask_folder:
            self._log(f"  Mask folder: {mask_folder}")
        self._prog(2)

        channel_dirs, missing_channels = self._discover_channel_dirs(in_folder, channels)
        mask_lookup = self._build_mask_lookup(mask_folder) if (mask_mode == "separate" and mask_folder) else {}

        all_tasks: List[dict] = []

        if channel_dirs:
            if channels:
                self._log("  Channels   : " + ", ".join(name for name, _ in channel_dirs))
            else:
                self._log("  Channels   : auto-detected → " + ", ".join(name for name, _ in channel_dirs), "#00C9A7")
            if missing_channels:
                self._log("  ⚠  Requested channel(s) not found: " + ", ".join(missing_channels), "#F0A500")

            for channel_name, channel_dir in channel_dirs:
                ch_out = os.path.join(out_folder, channel_name)
                os.makedirs(ch_out, exist_ok=True)
                for fp in self._iter_image_files(channel_dir):
                    fname = os.path.basename(fp)
                    base = Path(fname).stem
                    out_p = os.path.join(ch_out, f"{base}_circular.tif")
                    mask_p = None
                    if mask_mode == "separate":
                        mask_p = self._resolve_mask_path(fname, mask_lookup)
                    all_tasks.append({
                        "img": fp,
                        "mask": mask_p,
                        "out": out_p,
                        "channel": channel_name,
                    })
        else:
            files = self._iter_image_files(in_folder)
            if files:
                os.makedirs(out_folder, exist_ok=True)
                channel_name = os.path.basename(in_folder.rstrip(os.sep)) or "default"
                self._log("  Input mode : flat-folder / single-channel", "#00C9A7")
                for fp in files:
                    fname = os.path.basename(fp)
                    base = Path(fname).stem
                    out_p = os.path.join(out_folder, f"{base}_circular.tif")
                    mask_p = None
                    if mask_mode == "separate":
                        mask_p = self._resolve_mask_path(fname, mask_lookup)
                    all_tasks.append({
                        "img": fp,
                        "mask": mask_p,
                        "out": out_p,
                        "channel": channel_name,
                    })

        total = len(all_tasks)
        if total == 0:
            msg = (
                "No image files found. Point the input to the segmentation cells folder "
                "(cells/) or a single channel folder containing TIFF files."
            )
            self._log(f"✗  {msg}", "#FF6B6B")
            self.finished.emit(False, msg)
            return

        self._log(f"  ✓  {total} cell image(s) queued for transform.")
        self._prog(5)

        if mask_mode == "separate":
            if not mask_folder or not mask_lookup:
                self._log(
                    "  ⚠  Separate-mask mode selected, but no usable cells/masks folder was found.",
                    "#F0A500",
                )
            else:
                no_mask = [t for t in all_tasks if t["mask"] is None]
                if no_mask:
                    self._log(
                        f"  ⚠  {len(no_mask)} file(s) have no matching cell mask and will be skipped.",
                        "#F0A500",
                    )
                else:
                    self._log("  ✓  All files matched to per-cell masks.", "#00C9A7")

        ok = fail = skip = 0
        manifest_rows: List[dict] = []
        t0 = time.time()

        # ── Parallelism decision  (added v0.2) ───────────────────────────
        # The circular transform is pure NumPy + OpenCV; both release the
        # GIL during their heavy operations, so a ThreadPool gives real
        # speedup with shared memory (no pickling cost) and the abort flag
        # stays directly visible to all worker threads.
        n_workers_req = max(1, int(p.get("n_workers", 1)))
        use_threads = n_workers_req > 1 and total > 1
        if use_threads:
            self._log(
                f"  ⚡  Parallel mode: {n_workers_req} worker thread(s). "
                f"Speedup depends on workload (NumPy/OpenCV steps benefit; "
                f"Python loop sections of the ring layout do not).",
                "#00C9A7")
        else:
            self._log("  ⓘ  Serial mode (1 worker).", "#6A8298")

        # ── Per-task worker (used by both serial and parallel paths) ────
        # Returns a small result dict so the main thread can update
        # bookkeeping in one place and the actual heavy work — image
        # I/O + the circular transform — happens off the GUI thread.
        def _run_one(task: dict) -> dict:
            img_path = task["img"]
            mask_path = task["mask"]
            out_path = task["out"]
            fname = os.path.basename(img_path)
            try:
                gray = self._load_image(img_path)

                if mask_mode == "auto":
                    mask = (gray > 0).astype(np.uint8)
                else:
                    if mask_path is None:
                        return {"status": "skip", "fname": fname,
                                "reason": "no matching per-cell mask found"}
                    mask_raw = self._load_image(mask_path)
                    mask = (mask_raw > 0).astype(np.uint8)
                    if mask.shape != gray.shape:
                        import cv2
                        mask = cv2.resize(
                            mask, (gray.shape[1], gray.shape[0]),
                            interpolation=cv2.INTER_NEAREST)

                if not np.any(mask):
                    return {"status": "skip", "fname": fname,
                            "reason": "empty mask"}

                circle, mapping = _Transform.transform(
                    gray,
                    mask,
                    layer_type=layer_type,
                    layer_count=layer_count,
                    margin=margin,
                    headroom=headroom,
                    min_gap=min_gap,
                )

                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                self._save_image(out_path, circle)

                if save_mapping and mapping is not None:
                    map_path = re.sub(r"(?i)_circular\.tif$",
                                       "_mapping.npz", out_path)
                    np.savez_compressed(
                        map_path,
                        src_y=mapping[0], src_x=mapping[1],
                        dst_y=mapping[2], dst_x=mapping[3])

                return {
                    "status": "ok",
                    "fname": fname,
                    "manifest_row": {
                        "source_image":   os.path.abspath(img_path),
                        "circular_image": os.path.abspath(out_path),
                        "channel":        task.get("channel", ""),
                        "mask_image":     os.path.abspath(mask_path) if mask_path else "",
                    },
                }
            except Exception as e:
                return {
                    "status": "fail",
                    "fname": fname,
                    "error":  str(e),
                    "tb":     traceback.format_exc(),
                }

        def _record(idx: int, res: dict) -> None:
            """Apply one task's result to the running totals + logs."""
            nonlocal ok, fail, skip
            status = res.get("status")
            fname = res.get("fname", "?")
            if status == "ok":
                ok += 1
                manifest_rows.append(res["manifest_row"])
                if ok % 50 == 0:
                    elapsed_inner = max(time.time() - t0, 1e-6)
                    rate = ok / elapsed_inner
                    eta = (total - idx - 1) / max(rate, 1e-6)
                    self._log(
                        f"  [{idx+1}/{total}]  {ok} done  |  "
                        f"{rate:.1f} cells/s  |  ETA {eta:.0f}s")
            elif status == "skip":
                skip += 1
                self._log(
                    f"  [skip] {fname}  — {res.get('reason','skipped')}",
                    "#607080")
            else:  # fail
                fail += 1
                self._log(f"  ✗  {fname}: {res.get('error','?')}", "#FF6B6B")
                if p.get("verbose_errors", False):
                    self._log(res.get("tb", ""), "#FF4444")

        if use_threads:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=n_workers_req,
                                     thread_name_prefix="cellpolaris-morph") as ex:
                fut_to_idx = {}
                for idx, task in enumerate(all_tasks):
                    if self._abort:
                        break
                    fut_to_idx[ex.submit(_run_one, task)] = idx

                completed = 0
                for fut in as_completed(fut_to_idx):
                    if self._abort:
                        for pending in fut_to_idx:
                            if not pending.done():
                                pending.cancel()
                        self._log("⛔  Aborted by user.", "#FF6B6B")
                        break
                    idx = fut_to_idx[fut]
                    completed += 1
                    pct = 5 + int(90 * completed / max(total, 1))
                    self._prog(pct)
                    try:
                        res = fut.result()
                    except Exception as e:
                        res = {"status": "fail", "fname": "?",
                               "error": str(e),
                               "tb": traceback.format_exc()}
                    _record(idx, res)

                    if completed % max(8, n_workers_req * 4) == 0:
                        gc.collect()
        else:
            # Serial path — original semantics preserved exactly.
            for i, task in enumerate(all_tasks):
                if self._abort:
                    self._log("⛔  Aborted by user.", "#FF6B6B")
                    break
                pct = 5 + int(90 * i / max(total, 1))
                self._prog(pct)
                _record(i, _run_one(task))
                gc.collect()

        elapsed = max(time.time() - t0, 1e-6)
        rate = ok / elapsed
        summary = f"✓  Done — {ok} transformed, {skip} skipped, {fail} failed out of {total}  ({rate:.1f} cells/s)"
        self._log(summary, "#00C9A7" if fail == 0 else "#F0A500")
        manifest_csv = os.path.join(out_folder, "circular_manifest.csv")
        manifest_json = os.path.join(out_folder, "circular_manifest.json")
        if manifest_rows:
            try:
                with open(manifest_csv, "w", encoding="utf-8", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=["source_image", "circular_image", "channel", "mask_image"])
                    writer.writeheader()
                    writer.writerows(manifest_rows)
                with open(manifest_json, "w", encoding="utf-8") as f:
                    json.dump({"files": manifest_rows}, f, indent=2)
                self._log(f"  ✓  Manifest saved: {manifest_csv}", "#00C9A7")
            except Exception as e:
                self._log(f"  ⚠  Could not save circular manifest: {e}", "#F0A500")

        self.result_ready.emit({
            "circular_folder": out_folder,
            "input_folder": in_folder,
            "mask_folder": mask_folder,
            "manifest_csv": manifest_csv if manifest_rows else "",
            "manifest_json": manifest_json if manifest_rows else "",
            "ok": ok,
            "skip": skip,
            "fail": fail,
            "total": total,
        })
        self.finished.emit(fail == 0, summary)
        self._prog(100)


class MorphologyPanel(QWidget):
    """
    Professional morphology / circular-transform panel.

    Key workflow upgrades
    ---------------------
    • Auto-links from Segmentation through the shared PipelineContext.
    • Supports intentional skip while still unblocking Polarity.
    • Auto-detects the right cells/ input folder even when the upstream state
      only exposes masks_folder or the user selects the segmentation root.
    • Adds a biologist-friendly smooth-visualisation preview with selectable
      colormap and reproducible display scale.
    """

    stage_completed = pyqtSignal(str)
    stage_skipped = pyqtSignal(str)
    step_skipped = pyqtSignal(str)  # backward-compatibility for older GUI glue

    def __init__(self, console=None, ctx=None, parent=None):
        super().__init__(parent)
        self._console = console
        self._ctx = ctx
        self._worker: Optional[MorphWorker] = None
        self._last_result: Dict[str, Any] = {}
        self._last_preview_path: str = ""
        self._auto_in_text = ""
        self._auto_mask_text = ""
        self._auto_out_text = ""
        self._auto_viz_text = ""
        self.setStyleSheet("background:transparent;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        content = QWidget()
        content.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(content)
        self._lay.setContentsMargins(24, 22, 24, 22)
        self._lay.setSpacing(16)
        self._build_ui()
        self._fixed_only_widgets = []
        self._live_only_widgets = []
        self._common_widgets = []
        scroll.setWidget(content)
        outer.addWidget(scroll)

        if ctx is not None and hasattr(ctx, "state_changed"):
            ctx.state_changed.connect(self._on_state_changed)
            try:
                self._on_state_changed(ctx.state)
            except Exception:
                pass

    def _build_ui(self):
        L = self._lay

        # ════════════════════════════════════════════════════════════════
        #  HEADER  — title + concise subtitle (mode indicator removed; mode
        #  is configured on the I/O tab and the chip duplicated that info)
        # ════════════════════════════════════════════════════════════════
        # === CellPolariS single-header patch v1 ===
        # Page name comes from the host topbar.
        hdr = QHBoxLayout()
        hdr.setSpacing(14)
        title = _title("")
        title.setVisible(False)
        sub = QLabel(
            "Correcting irregular cell shapes using a morphological transform "
            "into circular shapes")
        sub.setStyleSheet(
            "color:#7090A8;font-size:13px;background:transparent;font-style:italic;")
        sub.setWordWrap(True)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addWidget(sub)
        hdr.addLayout(title_col, 1)
        # Mode chip kept as a hidden attribute so ``_set_mode`` (and any
        # external code that still touches it) keeps working without an
        # AttributeError.  It is NOT added to the header layout — image
        # mode is set on the I/O tab and the chip duplicated that info.
        self._lbl_mode = _mode_chip("● Fixed Cell")
        self._lbl_mode.setVisible(False)
        L.addLayout(hdr)

        # ── Step 5: shared status card ───────────────────────────────────
        # Stage label + state pill + CELLS/CIRCULAR chips + status footer.
        # Distinct from other stages: morphology can transition to SKIPPED
        # via the prominent Skip button, which is reflected by the pill.
        #
        # v0.2.2-ui-polish:  the CELLS / CIRCULAR path chips and the status
        # pill duplicate information that's already visible on the File
        # Organization tab and the bottom action bar.  We keep
        # ``_panel_status_card`` so consistency tests still find it and
        # ``_refresh_status_card()`` keeps working — but the card now lives
        # inside a collapsible disclosure that mirrors the Setup /
        # Segmentation "ACCESS FOLDER (optional)" pattern.  Collapsed by
        # default so the workflow steps sit at the top.
        self._panel_status_card = PanelStatusCard(
            stage_label="Morphology Correction",
            subtitle="Transform irregular cell shapes into circular references.",
            input_label="CELLS",
            output_label="CIRCULAR",
        )
        self._access_folder_section = CollapsibleCard(
            title="ACCESS FOLDER (optional)",
            body=self._panel_status_card,
            right_hint="Show / hide cells & circular paths",
            start_expanded=False,
        )
        L.addWidget(self._access_folder_section)

        # ════════════════════════════════════════════════════════════════
        #  SKIP CARD  — kept; still the most prominent optional control
        # ════════════════════════════════════════════════════════════════
        skip_card = _Card()
        skip_card.inner().addWidget(_sec("Optional Step"))
        self._btn_skip = _SkipBtn()
        self._btn_skip.clicked.connect(self._on_skip)
        skip_card.inner().addWidget(self._btn_skip)
        self._lbl_skip_note = _hint(
            "Skip forwards segmentation output directly to Polarity (no circular normalisation).")
        skip_card.inner().addWidget(self._lbl_skip_note)
        L.addWidget(skip_card)

        # ════════════════════════════════════════════════════════════════
        #  TWO-COLUMN MAIN BODY
        #     LEFT  — workflow steps 1-4
        #     RIGHT — Circular Visualization (advanced / optional)
        # ════════════════════════════════════════════════════════════════
        main_split = QHBoxLayout()
        main_split.setSpacing(18)

        # ┌────────────────────────────────────────────────────────────┐
        # │ LEFT COLUMN — workflow                                     │
        # └────────────────────────────────────────────────────────────┘
        left_col = QVBoxLayout()
        left_col.setSpacing(14)

        # ── Step ① — Load Segmentation Folders ───────────────────────────
        # Renamed from "Folders" to make the step's intent explicit.
        # The actual path inputs are auto-linked from Segmentation and
        # therefore hidden inside a collapsible "Manual override" section.
        dir_card = _Card()
        dir_card.inner().addWidget(_step_sec(1, "Load Segmentation Folders"))
        # Single concise live-state line (auto-link feedback).
        self._lbl_link_state = _hint("Waiting for Segmentation output …")
        dir_card.inner().addWidget(self._lbl_link_state)

        # Path inputs — hidden behind a collapsible disclosure because they
        # are auto-linked from the Segmentation step (manual edit is rare).
        self._row_in = _PathRow("Input (cells/) folder",
                                  "e.g. …/SegmentationOutput/cells/")
        self._row_in.btn.clicked.connect(lambda: self._browse(self._row_in.entry))
        self._row_in.entry.editingFinished.connect(self._on_input_path_changed)

        self._row_out = _PathRow("Output folder",
                                  "e.g. …/Segmentation/circular_transform/")
        self._row_out.btn.clicked.connect(lambda: self._browse(self._row_out.entry))
        self._row_out.entry.editingFinished.connect(self._on_out_folder_changed)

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
            right_hint="Auto-linked from Segmentation",
            start_expanded=False,
        )
        dir_card.inner().addWidget(self._paths_section)
        left_col.addWidget(dir_card)

        # ── Step ② — Choose the Mask ─────────────────────────────────────
        # Renamed from "Mask Source" — same content, clearer imperative.
        mask_card = _Card()
        mask_card.inner().addWidget(_step_sec(2, "Choose the Mask"))
        mask_card.inner().addWidget(_hint(
            "Mode A: background already zero (recommended).  "
            "Mode B: separate per-cell masks (cells/masks/)."))

        rb_row = QHBoxLayout()
        rb_row.setSpacing(28)
        self._rb_auto = QRadioButton("Mode A — Cells only (background = 0)")
        self._rb_separate = QRadioButton("Mode B — Separate per-cell masks")
        self._rb_auto.setChecked(True)
        self._rb_auto.toggled.connect(self._on_mask_mode_toggle)
        rb_row.addWidget(self._rb_auto)
        rb_row.addWidget(self._rb_separate)
        rb_row.addStretch()
        mask_card.inner().addLayout(rb_row)

        self._row_mask = _PathRow("Mask folder", "e.g. …/cells/masks/")
        self._row_mask.btn.clicked.connect(lambda: self._browse(self._row_mask.entry))
        self._row_mask.setVisible(False)
        mask_card.inner().addWidget(self._row_mask)

        # Hidden hint (kept as attribute for backward compat); the inline
        # one-line hint above replaces the previous two-line block.
        self._lbl_mask_hint = _hint(
            "Mask folder auto-fills from Segmentation when Mode B is selected.")
        self._lbl_mask_hint.setVisible(False)
        mask_card.inner().addWidget(self._lbl_mask_hint)
        left_col.addWidget(mask_card)

        # ── Step ③ — Choose Channels for Correction ──────────────────────
        # Renamed from "Channels" — clarifies the action.
        ch_card = _Card()
        ch_card.inner().addWidget(_step_sec(3, "Choose Channels for Correction"))
        ch_card.inner().addWidget(_hint(
            "Blank = all detected channels.  Or list a subset: CDC42, Actin, Tubulin."))
        self._entry_channels = QLineEdit()
        self._entry_channels.setPlaceholderText(
            "Comma-separated channel names  (blank = transform all detected channels)")
        ch_card.inner().addWidget(self._entry_channels)
        self._lbl_channel_info = _hint(
            "Detected channels will appear here once Segmentation has run "
            "or the input folder is selected.")
        ch_card.inner().addWidget(self._lbl_channel_info)
        left_col.addWidget(ch_card)

        # ── Step ④ — Select Intercellular Layer of Pixels ────────────────
        # Renamed from "Layer Selection".  We expose the algorithm's
        # internal term ("erosion shells") to the user as "layers" — the
        # transform code still calls them shells internally, but every
        # user-facing string says "layer" for consistency with the
        # step name.
        layer_card = _Card()
        layer_card.inner().addWidget(_step_sec(4, "Select Intercellular Layer of Pixels"))
        layer_card.inner().addWidget(_hint(
            "‘All layers’ suits most polarity workflows.  "
            "Boundary = membrane / cortex signal.  Center = inner-cell signal."))

        layer_row = QHBoxLayout()
        layer_row.setSpacing(14)
        layer_row.addWidget(_field("Use layers:"))
        self._cmb_layer_type = QComboBox()
        _polish_combo(self._cmb_layer_type)
        self._cmb_layer_type.addItems([
            "all  — every layer (recommended)",
            "boundary  — outermost N layers",
            "center  — innermost N layers",
        ])
        self._cmb_layer_type.setMinimumWidth(280)
        self._cmb_layer_type.currentIndexChanged.connect(self._on_layer_type)
        layer_row.addWidget(self._cmb_layer_type)
        layer_row.addSpacing(20)
        self._lbl_count = _field("N layers:")
        layer_row.addWidget(self._lbl_count)
        self._spin_layer_count = QSpinBox()
        self._spin_layer_count.setRange(1, 500)
        self._spin_layer_count.setValue(5)
        self._spin_layer_count.setFixedWidth(80)
        self._spin_layer_count.setEnabled(False)
        layer_row.addWidget(self._spin_layer_count)
        layer_row.addStretch()
        layer_card.inner().addLayout(layer_row)

        legend = QLabel(
            "  [outer boundary]  ●●●●●●●●●●●●●●●●●●  [inner center]\n"
            "    boundary  ←      all layers      →  center")
        legend.setStyleSheet(
            "color:#3D6F60;font-family:monospace;font-size:12px;"
            "background:#0A1520;border:1px solid #1A2A3A;border-radius:6px;"
            "padding:9px 12px;")
        layer_card.inner().addWidget(legend)

        # ── Parallel workers (hidden in v0.2.2)  ─────────────────────────
        # The widget is kept alive for backward compatibility (the worker
        # thread still reads ``self._spin_workers.value()``) but is no
        # longer added to the visible layout — it had become noise for
        # everyday users.  Default = (CPU count − 2), capped at 4.
        try:
            _cpu_default_morph = max(1, min(4, (os.cpu_count() or 4) - 2))
        except Exception:
            _cpu_default_morph = 2
        self._spin_workers = QSpinBox()
        self._spin_workers.setRange(1, 32)
        self._spin_workers.setValue(_cpu_default_morph)
        self._spin_workers.setFixedWidth(80)
        self._spin_workers.setVisible(False)

        left_col.addWidget(layer_card)

        left_col.addStretch()
        left_widget = QWidget()
        left_widget.setStyleSheet("background:transparent;")
        left_widget.setLayout(left_col)
        left_widget.setMinimumWidth(560)

        # ┌────────────────────────────────────────────────────────────┐
        # │ RIGHT COLUMN — Morphology Visualization                    │
        # │ (was "Circular Visualization (optional)" — renamed and     │
        # │ always-on so it appears automatically once Morphology      │
        # │ Correction finishes.)                                      │
        # └────────────────────────────────────────────────────────────┘
        viz_card = _Card()

        # Header — no toggle switch.  Visualization is on by default and
        # populated automatically when the run completes.
        viz_hdr = QHBoxLayout()
        viz_hdr.setSpacing(10)
        viz_hdr.addWidget(_step_sec(5, "Morphology Visualization"))
        viz_hdr.addStretch()
        # ``_chk_show_viz`` kept as a hidden, permanently-checked attribute
        # so the rest of the panel (refresh, preview, run) continues to
        # work unchanged.  The user-facing toggle has been removed —
        # visualization is always available after Morphology Correction.
        self._chk_show_viz = QCheckBox("Show comparison")
        self._chk_show_viz.setChecked(True)
        self._chk_show_viz.setVisible(False)
        self._chk_show_viz.toggled.connect(self._on_show_viz_toggled)
        viz_card.inner().addLayout(viz_hdr)

        viz_card.inner().addWidget(_hint(
            "Inspection / publication-quality figures only — does not change "
            "the values used by Polarity."))

        # ── Cell picker (channel + cell number)  ─────────────────────────
        picker_row = QHBoxLayout()
        picker_row.setSpacing(10)
        picker_row.addWidget(_field("Channel:"))
        self._cmb_viz_channel = QComboBox()
        _polish_combo(self._cmb_viz_channel)
        self._cmb_viz_channel.setMinimumWidth(160)
        self._cmb_viz_channel.setToolTip(
            "Pick the channel folder under circular_transform/. "
            "Defaults to the segmentation channel automatically.")
        self._cmb_viz_channel.currentTextChanged.connect(self._on_viz_channel_changed)
        picker_row.addWidget(self._cmb_viz_channel)

        picker_row.addSpacing(14)
        picker_row.addWidget(_field("Cell:"))
        self._cmb_viz_cell = QComboBox()
        _polish_combo(self._cmb_viz_cell)
        self._cmb_viz_cell.setMinimumWidth(220)
        self._cmb_viz_cell.setToolTip(
            "Single circular-transformed cell to preview. "
            "The corresponding raw segmented cell is loaded automatically "
            "from the cells/{channel}/ folder.")
        self._cmb_viz_cell.currentIndexChanged.connect(self._on_viz_cell_changed)
        picker_row.addWidget(self._cmb_viz_cell, 1)

        self._btn_viz_refresh = QPushButton("⟳")
        self._btn_viz_refresh.setFixedSize(34, 34)
        self._btn_viz_refresh.setToolTip("Re-scan the output folder for new cells.")
        self._btn_viz_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_viz_refresh.setStyleSheet(
            "QPushButton{background:#1A2A3A;color:#7ECFA0;border:1px solid #2A3A4A;"
            "border-radius:7px;font-size:14px;font-weight:700;}"
            "QPushButton:hover{background:#2A3A4A;color:#00C9A7;border-color:#00C9A7;}")
        self._btn_viz_refresh.clicked.connect(self._refresh_viz_cell_picker)
        # Hide the manual ⟳ rescan button — auto-rescan already runs on
        # input/output folder changes and at the end of every Morphology run,
        # so the user never needs to click it.  Kept in the widget tree so
        # the .clicked.connect wiring above stays harmless.
        self._btn_viz_refresh.setVisible(False)
        picker_row.addWidget(self._btn_viz_refresh)
        viz_card.inner().addLayout(picker_row)

        # Manual override (custom path) — collapsible
        self._entry_viz_input = QLineEdit()
        self._entry_viz_input.setVisible(False)   # hidden — kept for backward compat

        # ── Preview area + colorbar  ─────────────────────────────────────
        self._preview_box = QFrame()
        self._preview_box.setStyleSheet(
            "QFrame{background:#0A1520;border:1px solid #1E3040;border-radius:10px;}")
        preview_lay = QVBoxLayout(self._preview_box)
        preview_lay.setContentsMargins(14, 12, 14, 12)
        preview_lay.setSpacing(8)

        # Header strip with two captions: BEFORE | AFTER
        cap_row = QHBoxLayout()
        cap_row.setSpacing(10)
        cap_left = QLabel("● BEFORE — raw segmented cell")
        cap_left.setStyleSheet(
            "color:#9AB4C8;font-size:12px;font-weight:600;background:transparent;")
        # AFTER caption is updated at runtime to reflect smoothing on/off.
        self._lbl_after_caption = QLabel(
            "AFTER — circular transform  (raw, intensities preserved)  ●")
        self._lbl_after_caption.setStyleSheet(
            "color:#00C9A7;font-size:12px;font-weight:600;background:transparent;")
        self._lbl_after_caption.setAlignment(Qt.AlignmentFlag.AlignRight)
        cap_row.addWidget(cap_left)
        cap_row.addStretch()
        cap_row.addWidget(self._lbl_after_caption)
        preview_lay.addLayout(cap_row)

        pv_row = QHBoxLayout()
        pv_row.setSpacing(10)
        self._lbl_preview = QLabel(
            "Pick a channel and a cell above to render the before / after preview.")
        self._lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_preview.setWordWrap(True)
        self._lbl_preview.setMinimumSize(440, 280)
        self._lbl_preview.setStyleSheet(
            "QLabel{background:#070D14;border:1px solid #1A2A3A;border-radius:8px;"
            "color:#5A7088;padding:14px;font-size:13px;}")
        pv_row.addWidget(self._lbl_preview, 1)

        scale_col = QVBoxLayout()
        scale_col.setSpacing(4)
        self._lbl_scale_high = QLabel("—")
        self._lbl_scale_high.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_scale_high.setStyleSheet(
            "color:#9AB4C8;background:transparent;font-size:11px;font-weight:600;")
        self._lbl_colorbar = QLabel()
        self._lbl_colorbar.setFixedSize(28, 240)
        self._lbl_colorbar.setStyleSheet(
            "background:#070D14;border:1px solid #1A2A3A;border-radius:6px;")
        self._lbl_scale_low = QLabel("—")
        self._lbl_scale_low.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_scale_low.setStyleSheet(
            "color:#9AB4C8;background:transparent;font-size:11px;font-weight:600;")
        scale_col.addWidget(self._lbl_scale_high)
        scale_col.addWidget(self._lbl_colorbar, 1, Qt.AlignmentFlag.AlignHCenter)
        scale_col.addWidget(self._lbl_scale_low)
        pv_row.addLayout(scale_col)
        preview_lay.addLayout(pv_row, 1)

        # Color-meaning legend.  Intensity per layer is preserved by the
        # transform, so cortical channels keep their bright outer ring on
        # both sides of the comparison.
        self._lbl_color_legend = QLabel(
            "Shared color scale — low → blue, high → red. "
            "Intensity is preserved per layer, so a bright cortex stays the bright outer ring after the transform.")
        self._lbl_color_legend.setWordWrap(True)
        self._lbl_color_legend.setStyleSheet(
            "color:#5A7088;font-size:11px;background:transparent;font-style:italic;")
        preview_lay.addWidget(self._lbl_color_legend)

        self._lbl_preview_info = _hint("No preview loaded yet.")
        preview_lay.addWidget(self._lbl_preview_info)
        viz_card.inner().addWidget(self._preview_box, 1)

        # ── Advanced controls (collapsible / always shown but compact) ────
        adv_box = QFrame()
        adv_box.setStyleSheet(
            "QFrame{background:transparent;border:none;}")
        adv_lay = QVBoxLayout(adv_box)
        adv_lay.setContentsMargins(0, 4, 0, 0)
        adv_lay.setSpacing(8)

        adv_lay.addWidget(_sec("Display Options"))

        # ── Apply-smoothing toggle ───────────────────────────────
        # Default OFF — the AFTER pane shows the RAW circular transform
        # (same intensities as the source).  ON applies edge-preserving
        # smoothing for publication figures only; it never changes the
        # values that feed the Polarity tab.
        smooth_toggle_row = QHBoxLayout()
        self._chk_apply_smooth = QCheckBox(
            "Apply smoothing  —  publication-figure only")
        self._chk_apply_smooth.setChecked(False)
        self._chk_apply_smooth.setToolTip(
            "OFF: AFTER = raw transform (intensities preserved).\n"
            "ON:  AFTER is smoothed — publication figures only; "
            "Polarity values are unaffected.")
        self._chk_apply_smooth.toggled.connect(self._on_apply_smooth_toggled)
        smooth_toggle_row.addWidget(self._chk_apply_smooth)
        smooth_toggle_row.addStretch()
        adv_lay.addLayout(smooth_toggle_row)

        # ── Smoothing controls (only meaningful when toggle is ON) ──────
        smooth_row = QHBoxLayout()
        smooth_row.setSpacing(10)
        self._lbl_smooth_field = _field("Smoothing:")
        smooth_row.addWidget(self._lbl_smooth_field)
        self._cmb_smooth = QComboBox()
        _polish_combo(self._cmb_smooth)
        self._cmb_smooth.addItems([
            "adaptive  (edge-preserving, recommended)",
            "bilateral",
            "guided filter",
            "none  (inpaint only)",
        ])
        self._cmb_smooth.setMinimumWidth(250)
        smooth_row.addWidget(self._cmb_smooth)
        smooth_row.addSpacing(8)
        self._chk_multipass = QCheckBox("Multi-pass inpaint")
        self._chk_multipass.setChecked(True)
        smooth_row.addWidget(self._chk_multipass)
        smooth_row.addStretch()
        adv_lay.addLayout(smooth_row)

        # Color / display range — always meaningful
        opt_row2 = QHBoxLayout()
        opt_row2.setSpacing(10)
        opt_row2.addWidget(_field("Colormap:"))
        self._cmb_colormap = QComboBox()
        _polish_combo(self._cmb_colormap)
        # Gray first → raw microscopy convention; Turbo / Viridis are
        # publication enhancements the user can opt into.
        self._cmb_colormap.addItems(
            ["Gray  (raw, recommended)", "Turbo", "Viridis", "Plasma",
             "Inferno", "Magma", "Cividis", "Jet"])
        self._cmb_colormap.setMinimumWidth(190)
        self._cmb_colormap.setToolTip(
            "Gray = raw microscopy convention.\n"
            "Turbo / Viridis / … = false-color publication figures.")
        opt_row2.addWidget(self._cmb_colormap)
        opt_row2.addSpacing(8)
        opt_row2.addWidget(_field("Low %:"))
        self._spin_pct_low = QDoubleSpinBox()
        self._spin_pct_low.setRange(0.0, 99.0)
        self._spin_pct_low.setDecimals(1)
        self._spin_pct_low.setSingleStep(0.5)
        self._spin_pct_low.setValue(1.0)
        self._spin_pct_low.setFixedWidth(80)
        opt_row2.addWidget(self._spin_pct_low)
        opt_row2.addWidget(_field("High %:"))
        self._spin_pct_high = QDoubleSpinBox()
        self._spin_pct_high.setRange(1.0, 100.0)
        self._spin_pct_high.setDecimals(1)
        self._spin_pct_high.setSingleStep(0.5)
        self._spin_pct_high.setValue(99.0)
        self._spin_pct_high.setFixedWidth(80)
        opt_row2.addWidget(self._spin_pct_high)
        opt_row2.addStretch()
        adv_lay.addLayout(opt_row2)

        save_row = QHBoxLayout()
        save_row.setSpacing(20)
        self._chk_viz_colormap = QCheckBox("Save colorized PNG")
        self._chk_viz_colormap.setChecked(True)
        self._chk_viz_gray = QCheckBox("Save grayscale preview PNG")
        self._chk_viz_gray.setChecked(True)
        save_row.addWidget(self._chk_viz_colormap)
        save_row.addWidget(self._chk_viz_gray)
        save_row.addStretch()
        adv_lay.addLayout(save_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._btn_viz_preview = _SecBtn("👁   Refresh preview")
        self._btn_viz_preview.clicked.connect(self._on_preview_clicked)
        self._btn_viz_run = _SecBtn("🖼   Save all to PNG")
        self._btn_viz_run.setToolTip(
            "Process every circular cell in the selected channel and write "
            "publication PNGs to <output>/visualization/.")
        self._btn_viz_run.clicked.connect(self._run_visualization)
        btn_row.addWidget(self._btn_viz_preview)
        btn_row.addWidget(self._btn_viz_run)
        btn_row.addStretch()
        adv_lay.addLayout(btn_row)

        viz_card.inner().addWidget(adv_box)
        viz_card.inner().addStretch(1)  # absorb extra height when preview is hidden

        # Wrap viz card in a column so it sits flush
        right_col = QVBoxLayout()
        right_col.setSpacing(14)
        right_col.addWidget(viz_card, 1)

        # Status card on the right (status / progress / handoff line)
        self._status_card = _Card()
        self._status_card.inner().addWidget(_sec("Status"))
        self._lbl_status = QLabel(
            "⬜  Morphology Correction has not been run yet.\n"
            "    Results will be forwarded to Polarity automatically.")
        self._lbl_status.setStyleSheet(
            "color:#7090A8;font-size:13px;background:transparent;")
        self._lbl_status.setWordWrap(True)
        self._status_card.inner().addWidget(self._lbl_status)
        right_col.addWidget(self._status_card)

        right_widget = QWidget()
        right_widget.setStyleSheet("background:transparent;")
        right_widget.setLayout(right_col)
        right_widget.setMinimumWidth(560)

        # Wire main split: slightly more space for the viz column.
        main_split.addWidget(left_widget,  5)
        main_split.addWidget(right_widget, 6)
        L.addLayout(main_split)

        # ════════════════════════════════════════════════════════════════
        #  BOTTOM ACTION BAR  — always visible
        # ════════════════════════════════════════════════════════════════
        bottom_bar = _Card()
        bb = QHBoxLayout()
        bb.setSpacing(14)
        bb.setContentsMargins(0, 0, 0, 0)

        self._btn_run = _PrimaryBtn("▶   Run Morphology Correction")
        self._btn_run.setMinimumWidth(260)
        self._btn_run.setMinimumHeight(42)
        self._btn_abort = _WarnBtn("⏹  Abort")
        self._btn_abort.setMinimumHeight(42)
        self._btn_abort.setEnabled(False)
        self._btn_run.clicked.connect(self._run)
        self._btn_abort.clicked.connect(self._abort)
        bb.addWidget(self._btn_run)
        bb.addWidget(self._btn_abort)

        bb.addSpacing(20)
        self._lbl_status_inline = QLabel("Ready.")
        self._lbl_status_inline.setStyleSheet(
            "color:#7090A8;font-size:13px;background:transparent;font-style:italic;")
        bb.addWidget(self._lbl_status_inline, 1)

        self._prog_bar = QProgressBar()
        self._prog_bar.setValue(0)
        self._prog_bar.setFixedWidth(280)
        bb.addWidget(self._prog_bar)

        # "View Log" button — pops the full log; the file is auto-saved
        # to <output>/morphology_log.txt after every run.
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

        # Hidden log buffer (kept for backend compat; surfaced via dialog)
        self._log_txt = QTextEdit()
        self._log_txt.setReadOnly(True)
        self._log_txt.setVisible(False)

        # v3.1 fix: visualization is always on (the user-facing toggle was
        # removed earlier — see _chk_show_viz declaration above), so the
        # preview frame must be made visible at init instead of collapsed.
        self._on_show_viz_toggled(True)

        # Live-refresh: any change to display options re-renders the preview
        # (only when the comparison panel is currently visible).
        for sig in (
            self._cmb_colormap.currentIndexChanged,
            self._spin_pct_low.valueChanged,
            self._spin_pct_high.valueChanged,
            self._cmb_smooth.currentIndexChanged,
            self._chk_multipass.toggled,
        ):
            sig.connect(lambda *_: self._maybe_refresh_preview())

    def _set_mode(self, is_live: bool):
        if is_live:
            self._lbl_mode.setText("● Live Cell / Timelapse")
            self._lbl_mode.setStyleSheet(
                "color:#2299FF;background:#2299FF15;border:1px solid #2299FF55;"
                "border-radius:14px;padding:5px 14px;font-size:12px;font-weight:600;"
                "letter-spacing:0.5px;")
        else:
            self._lbl_mode.setText("● Fixed Cell")
            self._lbl_mode.setStyleSheet(
                "color:#00C9A7;background:#00C9A715;border:1px solid #00C9A755;"
                "border-radius:14px;padding:5px 14px;font-size:12px;font-weight:600;"
                "letter-spacing:0.5px;")
        try:
            from . import mode_bridge as _mb
            _mb.apply_ctx_mode(self, is_live)
        except Exception:
            pass

    def _best_cells_input_from_state(self, state: Any) -> str:
        candidates = []
        direct_cells = _state_get(state, "cells_folder")
        if direct_cells:
            candidates.append(direct_cells)

        save_seg = _state_get(state, "save_segmentation_to")
        if save_seg:
            candidates.append(os.path.join(save_seg, "cells"))
            candidates.append(save_seg)

        masks_folder = _state_get(state, "masks_folder")
        if masks_folder:
            mf = Path(masks_folder)
            candidates.append(str(mf.parent / "cells"))
            if mf.name.lower() == "masks":
                candidates.append(str(mf.parent / "cells"))
                candidates.append(str(mf.parent))

        for candidate in candidates:
            norm, _ = MorphWorker._normalise_input_folder(candidate)
            if norm and os.path.isdir(norm):
                return norm

        for candidate in candidates:
            norm, _ = MorphWorker._normalise_input_folder(candidate)
            if norm:
                return norm
        return ""

    def _best_mask_folder_from_state(self, state: Any, input_folder: str = "") -> str:
        candidates = []
        direct_masks = _state_get(state, "cells_mask_folder")
        if direct_masks:
            candidates.append(direct_masks)
        if input_folder:
            candidates.append(os.path.join(input_folder, "masks"))
            candidates.append(os.path.join(os.path.dirname(input_folder), "cells", "masks"))
        save_seg = _state_get(state, "save_segmentation_to")
        if save_seg:
            candidates.append(os.path.join(save_seg, "cells", "masks"))
        masks_folder = _state_get(state, "masks_folder")
        if masks_folder:
            mf = Path(masks_folder)
            candidates.append(str(mf.parent / "cells" / "masks"))
            candidates.append(str(mf.parent / "masks"))
        for candidate in candidates:
            if candidate and os.path.isdir(candidate):
                return candidate
        for candidate in candidates:
            if candidate:
                return candidate
        return ""

    def _suggest_output_from_input(self, input_folder: str, state: Any = None) -> str:
        explicit = _state_get(state, "save_morphology_to") if state is not None else ""
        if explicit:
            return explicit
        if not input_folder:
            return ""
        root = Path(input_folder)
        name = root.name.lower()
        if name == "cells":
            return str(root.parent / "circular_transform")
        if root.parent and root.parent.name.lower() == "cells":
            return str(root.parent.parent / "circular_transform")
        return str(root / "circular_transform")

    def _update_channel_info(self, input_folder: str = "", state: Any = None):
        names = []
        if state is not None:
            channel_map = getattr(state, "channel_map", {}) or {}
            if isinstance(channel_map, dict):
                names = [str(v) for v in channel_map.values() if v]
            elif isinstance(channel_map, (list, tuple)):
                names = [str(x) for x in channel_map if x]
        if not names and input_folder and os.path.isdir(input_folder):
            existing, _ = MorphWorker._discover_channel_dirs(input_folder, [])
            names = [name for name, _ in existing]
        if names:
            self._lbl_channel_info.setText("Detected channels: " + ", ".join(names))
        else:
            self._lbl_channel_info.setText("Detected channels will appear here after Segmentation or folder selection.")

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
        best_input = self._best_cells_input_from_state(state)
        if best_input:
            self._sync_line_edit_from_context(self._row_in.entry, best_input, "_auto_in_text")

        best_mask = self._best_mask_folder_from_state(state, best_input or self._row_in.entry.text().strip())
        if best_mask:
            self._sync_line_edit_from_context(self._row_mask.entry, best_mask, "_auto_mask_text")

        best_output = self._suggest_output_from_input(best_input or self._row_in.entry.text().strip(), state)
        if best_output:
            self._sync_line_edit_from_context(self._row_out.entry, best_output, "_auto_out_text")

        self._set_mode(bool(getattr(state, "is_live", False)))
        self._update_channel_info(best_input or self._row_in.entry.text().strip(), state)

        if best_input:
            self._lbl_link_state.setText(
                "Auto-linked from Segmentation. The morphology input will use: " + best_input
            )
        else:
            self._lbl_link_state.setText(
                "Waiting for Segmentation output… You can also browse to a cells/ folder manually."
            )

        if _state_get(state, "circular_folder"):
            self._sync_line_edit_from_context(self._entry_viz_input, _state_get(state, "circular_folder"), "_auto_viz_text")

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
        """Re-derive Morphology Correction's status card from ctx + UI."""
        if not hasattr(self, "_panel_status_card"):
            return

        in_path  = self._row_in.entry.text().strip()  if hasattr(self, "_row_in")  else ""
        out_path = self._row_out.entry.text().strip() if hasattr(self, "_row_out") else ""

        if forced_state is not None:
            new_state = forced_state
        else:
            ctx_state = getattr(self._ctx, "state", None) if self._ctx is not None else None
            new_state = derive_state_from_context(
                ctx_state, "morphology",
                has_input=bool(in_path),
                skipped_attr="morphology_skipped",
            )

        # Skipped state: the upstream output IS what was forwarded — surface
        # that in the chip so the user can see exactly what reached Polarity.
        if new_state == PanelState.SKIPPED:
            ctx_state = getattr(self._ctx, "state", None) if self._ctx is not None else None
            forwarded = (getattr(ctx_state, "circular_folder", "") or "").strip() if ctx_state else ""
            self._panel_status_card.update_from(
                state=new_state,
                input_path=in_path,
                output_path=forwarded or in_path,
                status_text=status_text or "Morphology skipped — upstream output forwarded to Polarity.",
                status_color=status_color,
            )
            return

        self._panel_status_card.update_from(
            state=new_state,
            input_path=in_path,
            output_path=out_path,
            status_text=status_text,
            status_color=status_color,
        )

    def _on_input_path_changed(self):
        raw = self._row_in.entry.text().strip()
        if not raw:
            return
        norm, note = MorphWorker._normalise_input_folder(raw)
        if norm != raw:
            self._row_in.entry.setText(norm)
            self._log_entry(note, "#00C9A7")
        if not self._row_mask.entry.text().strip():
            inferred_mask = MorphWorker._infer_mask_folder(norm)
            if inferred_mask:
                self._row_mask.entry.setText(inferred_mask)
        if not self._row_out.entry.text().strip():
            self._row_out.entry.setText(self._suggest_output_from_input(norm))
        self._update_channel_info(norm)
        # Refresh the visualization picker if the user has opened the section.
        if hasattr(self, "_chk_show_viz") and self._chk_show_viz.isChecked():
            self._refresh_viz_cell_picker()

    def _on_out_folder_changed(self):
        """Re-scan the output folder for circular cells when the user edits it."""
        if hasattr(self, "_chk_show_viz") and self._chk_show_viz.isChecked():
            self._refresh_viz_cell_picker()

    def _browse(self, entry: QLineEdit):
        p = QFileDialog.getExistingDirectory(self, "Select folder")
        if p:
            entry.setText(p)
            if entry is self._row_in.entry:
                self._on_input_path_changed()
            elif entry is self._row_out.entry:
                self._on_out_folder_changed()

    def _browse_viz_file(self):
        # Kept for backward compatibility — no UI control invokes this in v3.1
        p, _ = QFileDialog.getOpenFileName(
            self, "Select circular transform TIFF", "", "TIFF files (*.tif *.tiff)")
        if p:
            self._entry_viz_input.setText(p)
            self._refresh_visualization_preview(silent=True)

    def _browse_viz_folder(self):
        # Kept for backward compatibility
        p = QFileDialog.getExistingDirectory(self, "Select folder of circular transform TIFFs")
        if p:
            self._entry_viz_input.setText(p)
            self._refresh_visualization_preview(silent=True)

    # ─────────────────────────────────────────────────────────────────
    #  Circular Visualization — channel + cell pickers
    # ─────────────────────────────────────────────────────────────────

    def _on_show_viz_toggled(self, checked: bool):
        """Collapse / expand the visualization area."""
        if not hasattr(self, "_preview_box"):
            return
        # Show the preview FRAME based on `checked`, but ALWAYS leave the
        # channel/cell dropdowns enabled.  Disabling them while the user
        # is mid-workflow (before the output folder has been populated by
        # a successful run) means they stay greyed-out even after the
        # run finishes — see _refresh_viz_cell_picker and
        # _populate_cell_dropdown for the matching changes.  When no data
        # exists the dropdowns show a single placeholder item.
        self._preview_box.setVisible(checked)
        self._cmb_viz_channel.setEnabled(True)
        self._cmb_viz_cell.setEnabled(True)
        self._btn_viz_refresh.setEnabled(checked)
        self._btn_viz_preview.setEnabled(checked)
        self._btn_viz_run.setEnabled(checked)
        if checked:
            self._refresh_viz_cell_picker()

    def _on_apply_smooth_toggled(self, checked: bool):
        """Enable/disable the smoothing sub-controls and refresh the preview."""
        # Visually de-emphasise the sub-controls when smoothing is off.
        if hasattr(self, "_cmb_smooth"):
            self._cmb_smooth.setEnabled(checked)
            self._chk_multipass.setEnabled(checked)
            if hasattr(self, "_lbl_smooth_field"):
                self._lbl_smooth_field.setStyleSheet(
                    f"color:{'#9AB4C8' if checked else '#3A5060'};"
                    "font-size:13px;background:transparent;")
        self._maybe_refresh_preview()

    def _maybe_refresh_preview(self):
        """Refresh the comparison preview only when the panel is currently
        showing and a cell is selected. No-op otherwise."""
        if not getattr(self, "_chk_show_viz", None):
            return
        if not self._chk_show_viz.isChecked():
            return
        path = self._entry_viz_input.text().strip()
        if not path:
            return
        try:
            self._refresh_visualization_preview(silent=True)
        except Exception:
            pass

    def _seg_channel_default(self) -> str:
        """Best-effort default for the visualization channel.
        Order: explicit ctx.seg_channel  →  ctx.channel_order[0]  →  first detected."""
        state = self._ctx.state if self._ctx else None
        if state is not None:
            for attr in ("seg_channel", "segmentation_channel"):
                v = getattr(state, attr, "")
                if v:
                    return str(v)
            order = getattr(state, "channel_order", None) or []
            if isinstance(order, (list, tuple)) and order:
                return str(order[0])
        return ""

    def _viz_channel_dirs(self) -> List[Tuple[str, str]]:
        """Return [(channel_name, abs_path), ...] of channel sub-folders inside
        the morphology output folder.  These are produced by the worker as
        circular_transform/{ChannelName}/."""
        out_folder = self._row_out.entry.text().strip()
        if not out_folder or not os.path.isdir(out_folder):
            return []
        items: List[Tuple[str, str]] = []
        try:
            for name in sorted(os.listdir(out_folder)):
                full = os.path.join(out_folder, name)
                if not os.path.isdir(full):
                    continue
                if name.lower() in {"visualization", "preview", "__macosx", "logs"}:
                    continue
                # Must contain at least one circular tiff to count.
                has_tiff = False
                try:
                    for fn in os.listdir(full):
                        low = fn.lower()
                        if low.endswith((".tif", ".tiff")):
                            has_tiff = True
                            break
                except Exception:
                    pass
                if has_tiff:
                    items.append((name, full))
        except Exception:
            pass
        return items

    def _refresh_viz_cell_picker(self):
        """Scan circular_transform/ for available channels and populate
        the channel + cell drop-downs."""
        if not hasattr(self, "_cmb_viz_channel"):
            return
        prev_channel = self._cmb_viz_channel.currentText()

        self._cmb_viz_channel.blockSignals(True)
        self._cmb_viz_channel.clear()

        channels = self._viz_channel_dirs()
        if not channels:
            self._cmb_viz_channel.addItem("— no circular channels found —")
            # Keep the dropdown ENABLED even with a placeholder so the user
            # can still interact with it; the dropdown will repopulate as
            # soon as channels become available (after the morphology run).
            self._cmb_viz_channel.setEnabled(True)
            self._cmb_viz_cell.blockSignals(True)
            self._cmb_viz_cell.clear()
            self._cmb_viz_cell.addItem("— run morphology correction first —")
            self._cmb_viz_cell.setEnabled(True)
            self._cmb_viz_cell.blockSignals(False)
            self._cmb_viz_channel.blockSignals(False)
            self._lbl_preview.setText(
                "Run Morphology Correction (or set a valid output folder) "
                "to enable the comparison preview.")
            self._lbl_preview.setPixmap(QPixmap())
            self._lbl_preview_info.setText("No circular cells found yet.")
            return

        for name, _ in channels:
            self._cmb_viz_channel.addItem(name)

        # Default selection: previous → segmentation channel → first
        chosen = ""
        names = [n for n, _ in channels]
        if prev_channel in names:
            chosen = prev_channel
        if not chosen:
            seg_default = self._seg_channel_default()
            if seg_default in names:
                chosen = seg_default
        if not chosen:
            chosen = names[0]
        self._cmb_viz_channel.setCurrentText(chosen)
        self._cmb_viz_channel.setEnabled(True)
        self._cmb_viz_channel.blockSignals(False)

        self._populate_cell_dropdown(chosen)

    def _populate_cell_dropdown(self, channel: str):
        """List every circular tiff inside the chosen channel folder."""
        out_folder = self._row_out.entry.text().strip()
        cell_dir = os.path.join(out_folder, channel) if channel and out_folder else ""

        self._cmb_viz_cell.blockSignals(True)
        self._cmb_viz_cell.clear()
        self._viz_cell_paths: List[str] = []

        if not cell_dir or not os.path.isdir(cell_dir):
            self._cmb_viz_cell.addItem("— no cells in this channel —")
            # Stay enabled — placeholder is informational, not a hard lock.
            self._cmb_viz_cell.setEnabled(True)
            self._cmb_viz_cell.blockSignals(False)
            return

        try:
            files = sorted(
                f for f in os.listdir(cell_dir)
                if f.lower().endswith((".tif", ".tiff")))
        except Exception:
            files = []

        if not files:
            self._cmb_viz_cell.addItem("— no cells in this channel —")
            self._cmb_viz_cell.setEnabled(True)
            self._cmb_viz_cell.blockSignals(False)
            return

        for fn in files:
            stem = os.path.splitext(fn)[0]
            label = self._friendly_cell_label(stem)
            self._cmb_viz_cell.addItem(label)
            self._viz_cell_paths.append(os.path.join(cell_dir, fn))

        self._cmb_viz_cell.setEnabled(True)
        self._cmb_viz_cell.blockSignals(False)

        # Auto-render preview for the first cell when the panel is enabled.
        if self._chk_show_viz.isChecked() and self._viz_cell_paths:
            self._entry_viz_input.setText(self._viz_cell_paths[0])
            self._refresh_visualization_preview(silent=True)

    @staticmethod
    def _friendly_cell_label(stem: str) -> str:
        """Render a compact, sortable cell label.
        E.g. 260109SP04_1A_C0001_Tubulin_circular  →  Cell #0001 — 260109SP04_1A"""
        s = re.sub(r"(?i)(?:_circular|_circle)$", "", stem)
        m = re.search(r"_C(\d{3,5})_", s)
        if m:
            cell_id = int(m.group(1))
            prefix = s[: m.start()]
            return f"Cell #{cell_id:04d}  —  {prefix}"
        return stem

    def _on_viz_channel_changed(self, channel: str):
        if channel and not channel.startswith("—"):
            self._populate_cell_dropdown(channel)
            # Defensive: ensure preview re-renders for the new channel even
            # when the cell-index hasn't changed (e.g. both channels had a
            # cell at index 0 → no currentIndexChanged cascade fires).
            try:
                if (self._chk_show_viz.isChecked()
                        and getattr(self, "_viz_cell_paths", None)):
                    self._refresh_visualization_preview(silent=True)
            except Exception:
                pass

    def _on_viz_cell_changed(self, idx: int):
        if 0 <= idx < len(getattr(self, "_viz_cell_paths", [])):
            self._entry_viz_input.setText(self._viz_cell_paths[idx])
            if self._chk_show_viz.isChecked():
                self._refresh_visualization_preview(silent=True)

    def _on_preview_clicked(self):
        """Manual refresh button — render preview for the currently
        selected cell, even if the auto-refresh missed it."""
        if not self._chk_show_viz.isChecked():
            self._chk_show_viz.setChecked(True)
            return  # toggling will trigger refresh
        idx = self._cmb_viz_cell.currentIndex()
        if 0 <= idx < len(getattr(self, "_viz_cell_paths", [])):
            self._entry_viz_input.setText(self._viz_cell_paths[idx])
        self._refresh_visualization_preview(silent=False)

    def _on_mask_mode_toggle(self, checked: bool):
        self._row_mask.setVisible(not checked)

    def _on_layer_type(self, idx: int):
        self._spin_layer_count.setEnabled(idx != 0)
        self._lbl_count.setStyleSheet(
            f"color:{'#9AB4C8' if idx != 0 else '#3A5060'};font-size:13px;background:transparent;"
        )

    def _layer_type_str(self) -> str:
        return ["all", "boundary", "center"][self._cmb_layer_type.currentIndex()]

    def _channels_list(self) -> List[str]:
        raw = self._entry_channels.text().strip()
        if not raw:
            return []
        return [c.strip() for c in raw.split(",") if c.strip()]

    def _effective_skip_source(self) -> str:
        src = ""
        if self._ctx is not None:
            src = _state_get(self._ctx.state, "masks_folder")
        if not src:
            src = self._row_in.entry.text().strip()
            norm, _ = MorphWorker._normalise_input_folder(src)
            src = norm
        return src

    def _on_skip(self):
        src = self._effective_skip_source()
        self._log_entry(
            "⏭  Morphology Correction skipped — the upstream segmentation output will be forwarded to Polarity.",
            "#607080",
        )
        if self._console:
            self._console.log("⏭  Morphology Correction skipped.", "#607080")

        if self._ctx is not None:
            try:
                current = _state_get(self._ctx.state, "circular_folder")
                self._ctx.update(circular_folder=src, morphology_skipped=True)
                if current and current != src and hasattr(self._ctx, "reset_downstream"):
                    self._ctx.reset_downstream("polarity")
                if hasattr(self._ctx, "mark_skipped"):
                    self._ctx.mark_skipped("morphology", "Masks forwarded directly to Polarity")
                elif hasattr(self._ctx, "mark_done"):
                    self._ctx.mark_done("morphology")
            except Exception as e:
                self._log_entry(f"  ⚠  Context update failed: {e}", "#F0A500")

        self.stage_skipped.emit(src)
        self.step_skipped.emit(src)

        # Step 5: status card → SKIPPED (uses ctx-state derive path now
        # that morphology_skipped=True is committed).
        self._refresh_status_card()

    def _validate(self) -> Optional[str]:
        if not _ALL_DEPS_OK:
            missing = [p for p, ok in [("opencv-python", HAS_CV2), ("scipy", HAS_SCIPY), ("scikit-image", HAS_SKIMAGE)] if not ok]
            return f"Missing packages: {', '.join(missing)}. Run:  pip install {' '.join(missing)}"
        if not self._row_in.entry.text().strip():
            return "Please set the input folder produced by Segmentation (normally cells/)."
        if not self._row_out.entry.text().strip():
            return "Please set the output folder for circular-transform images."
        if self._rb_separate.isChecked() and not self._row_mask.entry.text().strip():
            return "Mode B requires the per-cell mask folder (normally cells/masks/)."
        if self._spin_pct_low.value() >= self._spin_pct_high.value():
            return "For visualization, Low % must be smaller than High %."
        return None

    def _prepare_runtime_paths(self):
        in_folder_raw = self._row_in.entry.text().strip()
        in_folder, note = MorphWorker._normalise_input_folder(in_folder_raw)
        if note and in_folder != in_folder_raw:
            self._row_in.entry.setText(in_folder)
            self._log_entry(note, "#00C9A7")

        if not self._row_out.entry.text().strip():
            self._row_out.entry.setText(self._suggest_output_from_input(in_folder, self._ctx.state if self._ctx is not None else None))

        if self._rb_separate.isChecked() and not self._row_mask.entry.text().strip():
            inferred = MorphWorker._infer_mask_folder(in_folder)
            if inferred:
                self._row_mask.entry.setText(inferred)
                self._log_entry(f"  ↳ Auto-detected per-cell mask folder: {inferred}", "#00C9A7")

    def _run(self):
        self._prepare_runtime_paths()
        err = self._validate()
        if err:
            QMessageBox.warning(self, "Validation error", err)
            return

        params = dict(
            in_folder=self._row_in.entry.text().strip(),
            mask_mode="auto" if self._rb_auto.isChecked() else "separate",
            mask_folder=self._row_mask.entry.text().strip(),
            out_folder=self._row_out.entry.text().strip(),
            layer_type=self._layer_type_str(),
            layer_count=self._spin_layer_count.value(),
            margin=10,
            headroom=300,
            min_gap=2.0,
            channels=self._channels_list(),
            save_mapping=False,
            verbose_errors=False,
            n_workers=int(self._spin_workers.value()),
        )

        self._log_entry("══ Morphology Correction started ══")
        self._prog_bar.setValue(0)
        self._btn_run.setEnabled(False)
        self._btn_abort.setEnabled(True)
        self._btn_skip.setEnabled(False)
        self._set_status("Running …", "#F0A500")

        # Step 5: status card → RUNNING
        self._refresh_status_card(
            forced_state=PanelState.RUNNING,
            status_text="Transforming cells into circular references …",
        )

        if self._console:
            self._console.set_status("Morphology Correction running …", "#F0A500")
            self._console.set_progress(0)

        self._worker = MorphWorker(params)
        self._worker.progress.connect(self._on_progress)
        self._worker.log.connect(self._log_entry)
        self._worker.result_ready.connect(self._on_result)
        self._worker.finished.connect(self._on_done)
        self._worker.start()

    def _abort(self):
        if self._worker:
            self._worker.abort()
        self._log_entry("⛔  Abort requested …", "#F0A500")

    def _on_progress(self, v: int):
        self._prog_bar.setValue(v)
        if self._console:
            self._console.set_progress(v)

    def _on_result(self, result: dict):
        self._last_result = result or {}

    def _on_done(self, success: bool, summary: str):
        self._btn_run.setEnabled(True)
        self._btn_abort.setEnabled(False)
        self._btn_skip.setEnabled(True)

        col = "#00C9A7" if success else "#F0A500"
        if success:
            n = self._last_result.get("cell_count", "")
            head = f"✅  Morphology Correction complete"
            if n:
                head += f" — {n} cells transformed"
            out = self._row_out.entry.text().strip()
            self._set_status(
                head + f"\n    Output: {out}\n    → Forwarded to Polarity automatically.",
                "#00C9A7")
        else:
            self._set_status("⚠  Finished with warnings — see log.", col)

        self._log_entry(summary, col)

        # Persist the full log to disk so the inline UI can stay clean.
        self._autosave_log_to_output()

        if self._console:
            self._console.set_status(
                "Morphology Correction complete" if success else "Morphology Correction — check log",
                col,
            )
            self._console.set_progress(100 if success else 0)

        if success:
            out = self._row_out.entry.text().strip()
            # Refresh the visualization picker so newly-produced cells appear
            # in the channel/cell drop-downs, then auto-render the first cell
            # so users see the before/after preview without clicking Refresh.
            if hasattr(self, "_chk_show_viz"):
                self._refresh_viz_cell_picker()
                try:
                    self._refresh_visualization_preview(silent=True)
                except Exception as exc:
                    self._log_entry(
                        f"  ⚠  Visualization preview could not be rendered: {exc}",
                        "#F0A500",
                    )

            if self._ctx is not None:
                try:
                    current = _state_get(self._ctx.state, "circular_folder")
                    polarity_done = False
                    try:
                        polarity_done = bool(getattr(self._ctx.state, "stage_done", {}).get("polarity", False))
                    except Exception:
                        polarity_done = False
                    self._ctx.update(circular_folder=out, save_morphology_to=out, morphology_skipped=False)
                    if polarity_done and current and current != out and hasattr(self._ctx, "reset_downstream"):
                        self._ctx.reset_downstream("polarity")
                    if hasattr(self._ctx, "mark_done"):
                        self._ctx.mark_done("morphology")
                except Exception as e:
                    self._log_entry(f"  ⚠  Context update failed: {e}", "#F0A500")

            self.stage_completed.emit(out)
            # Step 5: status card → DONE
            n_cells = self._last_result.get("cell_count", "")
            done_msg = "Morphology Correction complete"
            if n_cells:
                done_msg += f" — {n_cells} cells transformed."
            else:
                done_msg += "."
            self._refresh_status_card(
                forced_state=PanelState.DONE,
                status_text=done_msg,
            )
        else:
            # Step 5: status card → ERROR
            self._refresh_status_card(
                forced_state=PanelState.ERROR,
                status_text="Morphology Correction finished with warnings — see log.",
            )

    def _log_entry(self, msg: str, col: str = "#7ECFA0"):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_txt.append(
            f'<span style="color:#3A5060;">[{ts}]</span> '
            f'<span style="color:{col};">{msg}</span>'
        )
        self._log_txt.ensureCursorVisible()
        # Mirror the latest line to the inline status label so the user
        # has feedback even though the log card has been removed from the UI.
        if hasattr(self, "_lbl_status_inline"):
            short = msg.strip()
            if len(short) > 110:
                short = short[:107] + "…"
            self._lbl_status_inline.setText(short)
            self._lbl_status_inline.setStyleSheet(
                f"color:{col};font-size:13px;background:transparent;")
        if self._console:
            self._console.log(msg, col)

    def _set_status(self, text: str, col: str = "#607080"):
        # Update the right-side persistent status card.
        self._lbl_status.setText(text)
        self._lbl_status.setStyleSheet(
            f"color:{col};background:transparent;font-size:13px;"
        )

    def _show_log_dialog(self):
        """Pop the accumulated log in a dialog (the inline log card is removed)."""
        from PyQt6.QtWidgets import QDialog
        dlg = QDialog(self)
        dlg.setWindowTitle("Morphology Log")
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

        title = QLabel("Morphology Log")
        title.setStyleSheet(
            "color:#E8F0F6;font-size:18px;font-weight:700;background:transparent;")
        v.addWidget(title)

        info = QLabel(
            "The full log is also written to "
            "<span style='color:#00C9A7;'>&lt;output&gt;/morphology_log.txt</span> "
            "after every run.")
        info.setStyleSheet("color:#7090A8;font-size:12px;background:transparent;")
        v.addWidget(info)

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
            self, "Save morphology log", "morphology_log.txt",
            "Text files (*.txt)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(viewer.toPlainText())
            except Exception as e:
                QMessageBox.warning(self, "Save failed", str(e))

    def _autosave_log_to_output(self):
        """Persist the full log to <output>/morphology_log.txt after a run."""
        out = self._row_out.entry.text().strip()
        if not out or not os.path.isdir(out):
            return
        try:
            with open(os.path.join(out, "morphology_log.txt"),
                      "w", encoding="utf-8") as f:
                f.write(self._log_txt.toPlainText())
        except Exception:
            pass

    @staticmethod
    def _load_visual_input(fp: str) -> np.ndarray:
        import cv2 as _cv2
        if HAS_TIFFFILE:
            import tifffile as _tf
            raw = _tf.imread(fp)
        else:
            raw = _cv2.imread(fp, _cv2.IMREAD_UNCHANGED)
            if raw is None:
                raise IOError(f"Cannot read: {fp}")
        raw = np.asarray(raw)
        while raw.ndim > 2:
            if raw.shape[-1] in (3, 4):
                r = raw[..., 0].astype(np.float32)
                g = raw[..., 1].astype(np.float32)
                b = raw[..., 2].astype(np.float32)
                raw = (0.299 * r + 0.587 * g + 0.114 * b).astype(raw.dtype)
            else:
                raw = raw[0]
        return raw

    @staticmethod
    def _smooth_circular_image(raw: np.ndarray, smooth_method: str, use_multipass: bool) -> np.ndarray:
        import cv2 as _cv2
        import numpy as _np

        raw = _np.asarray(raw)
        orig_dtype = raw.dtype
        imgf = raw.astype(_np.float32)
        eps = 0.0 if _np.issubdtype(orig_dtype, _np.integer) else 1e-6

        binary = (imgf > eps).astype(_np.uint8)
        k = _cv2.getStructuringElement(_cv2.MORPH_ELLIPSE, (21, 21))
        closed = _cv2.morphologyEx(binary, _cv2.MORPH_CLOSE, k, iterations=2)
        nlab, labels, stats, _ = _cv2.connectedComponentsWithStats(closed, connectivity=8)
        if nlab <= 1:
            inside = closed.astype(bool)
        else:
            areas = stats[1:, _cv2.CC_STAT_AREA]
            best = 1 + int(_np.argmax(areas))
            disk = labels == best
            h, w = disk.shape
            ff = disk.astype(_np.uint8).copy()
            brd = _np.zeros((h + 2, w + 2), _np.uint8)
            _cv2.floodFill(ff, brd, (0, 0), 2)
            inside = ~(ff == 2)

        gap = inside & (imgf <= eps)
        frac = gap.sum() / max(int(inside.sum()), 1)
        if frac > 0.95:
            raise RuntimeError(f"Gap fraction {frac * 100:.0f}% — image may be empty")

        valid = imgf[inside & ~gap]
        p_lo = float(_np.percentile(valid, 0.5)) if valid.size else 0.0
        p_hi = float(_np.percentile(valid, 99.95)) if valid.size else 1.0
        if p_hi <= p_lo:
            p_hi = p_lo + 1.0

        scaled = _np.clip((imgf - p_lo) / (p_hi - p_lo), 0, 1)
        img8 = (scaled * 255).astype(_np.uint8)
        mask8 = (gap.astype(_np.uint8) * 255)

        if use_multipass:
            current = img8.copy()
            rem = mask8.copy()
            kern = _cv2.getStructuringElement(_cv2.MORPH_ELLIPSE, (3, 3))
            for pass_i in range(3):
                if not rem.max():
                    break
                r = max(2, 5 // (3 - pass_i))
                current = _cv2.inpaint(current, rem, r, _cv2.INPAINT_TELEA)
                rem = _cv2.erode(rem, kern, iterations=2)
            filled8 = current
        else:
            filled8 = _cv2.inpaint(img8, mask8, 5, _cv2.INPAINT_TELEA)

        if smooth_method == "adaptive":
            sx = _cv2.Sobel(filled8, _cv2.CV_32F, 1, 0, ksize=3)
            sy = _cv2.Sobel(filled8, _cv2.CV_32F, 0, 1, ksize=3)
            grad = _np.sqrt(sx ** 2 + sy ** 2) / (_np.sqrt(sx ** 2 + sy ** 2).max() + 1e-6)
            strong = _cv2.bilateralFilter(filled8, 9, 40, 9)
            weak = _cv2.bilateralFilter(filled8, 5, 15, 5)
            alpha = _np.clip(grad * 3, 0, 1)
            smooth8 = (alpha * weak + (1 - alpha) * strong).astype(_np.uint8)
        elif smooth_method == "bilateral":
            smooth8 = _cv2.bilateralFilter(filled8, 7, 25, 7)
        elif smooth_method == "guided":
            I = filled8.astype(_np.float32) / 255.0
            mean_I = _cv2.boxFilter(I, -1, (4, 4))
            mean_II = _cv2.boxFilter(I * I, -1, (4, 4))
            var_I = mean_II - mean_I ** 2
            a = var_I / (var_I + 100 / 255.0 ** 2)
            b = mean_I - a * mean_I
            ma = _cv2.boxFilter(a, -1, (4, 4))
            mb = _cv2.boxFilter(b, -1, (4, 4))
            q = _np.clip(ma * I + mb, 0, 1)
            smooth8 = (q * 255).astype(_np.uint8)
        else:
            smooth8 = filled8

        out8 = _np.zeros_like(img8)
        out8[inside] = smooth8[inside]

        out_f = (out8.astype(_np.float32) / 255.0) * (p_hi - p_lo) + p_lo
        out_f[~inside] = 0
        if _np.issubdtype(orig_dtype, _np.integer):
            out = _np.clip(out_f, 0, _np.iinfo(orig_dtype).max).astype(orig_dtype)
        else:
            out = out_f.astype(orig_dtype)
        return out

    @staticmethod
    def _foreground_bbox(arr: np.ndarray) -> Tuple[int, int, int, int]:
        data = np.asarray(arr)
        if data.ndim > 2:
            data = np.max(data, axis=0)
        ys, xs = np.where(data > 0)
        if ys.size == 0 or xs.size == 0:
            h, w = data.shape[:2]
            return 0, h - 1, 0, w - 1
        return int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())

    @classmethod
    def _matched_compare_views(cls, before: np.ndarray, after: np.ndarray, pad: int = 12) -> Tuple[np.ndarray, np.ndarray]:
        """
        Crop each image to its OWN tight bounding box, then resize BOTH to
        the same display canvas so cells always appear visually equal in size.
        This prevents the before/after images from looking different-sized
        even when the original cell occupied only a small portion of its frame.
        """
        before = np.asarray(before)
        after  = np.asarray(after)
        by0, by1, bx0, bx1 = cls._foreground_bbox(before)
        ay0, ay1, ax0, ax1 = cls._foreground_bbox(after)

        def _centre(y0: int, y1: int, x0: int, x1: int) -> Tuple[float, float]:
            return (y0 + y1) / 2.0, (x0 + x1) / 2.0

        bcy, bcx = _centre(by0, by1, bx0, bx1)
        acy, acx = _centre(ay0, ay1, ax0, ax1)

        # Each image gets its OWN tight crop size (bounding box + padding)
        b_side = int(max(by1 - by0 + 1, bx1 - bx0 + 1) + 2 * pad)
        a_side = int(max(ay1 - ay0 + 1, ax1 - ax0 + 1) + 2 * pad)
        b_side = max(b_side, 32)
        a_side = max(a_side, 32)

        def _crop_square(arr: np.ndarray, cy: float, cx: float, side_len: int) -> np.ndarray:
            arr = np.asarray(arr)
            half = side_len / 2.0
            y0 = int(round(cy - half))
            x0 = int(round(cx - half))
            y1 = y0 + side_len
            x1 = x0 + side_len
            out = np.zeros((side_len, side_len), dtype=arr.dtype)
            src_y0 = max(0, y0);  src_x0 = max(0, x0)
            src_y1 = min(arr.shape[0], y1);  src_x1 = min(arr.shape[1], x1)
            dst_y0 = src_y0 - y0;  dst_x0 = src_x0 - x0
            dst_y1 = dst_y0 + (src_y1 - src_y0)
            dst_x1 = dst_x0 + (src_x1 - src_x0)
            out[dst_y0:dst_y1, dst_x0:dst_x1] = arr[src_y0:src_y1, src_x0:src_x1]
            return out

        b_crop = _crop_square(before, bcy, bcx, b_side)
        a_crop = _crop_square(after,  acy, acx, a_side)

        # Normalise BOTH to the same display side so visual sizes are equal.
        # IMPORTANT: we use INTER_LINEAR (not INTER_CUBIC) because cubic
        # interpolation overshoots at sharp edges — when a masked cell crop
        # has a hard transition from 0 (background) to a saturated cortex
        # (e.g. clipped Tubulin signal at uint16 max), cubic resize creates
        # a synthetic ringing artifact that looks like a "drawn" 1-pixel
        # boundary. Linear interpolation has no overshoot and preserves
        # the actual intensity profile faithfully. Source pixel values are
        # never amplified beyond what was in the file.
        display_side = max(b_side, a_side, 64)
        if b_side != display_side or a_side != display_side:
            try:
                import cv2 as _cv2
                if b_crop.shape[0] != display_side:
                    interp_b = (_cv2.INTER_AREA if display_side < b_side
                                else _cv2.INTER_LINEAR)
                    b_f = b_crop.astype(np.float32)
                    b_f = _cv2.resize(b_f, (display_side, display_side),
                                       interpolation=interp_b)
                    # Clip to the original value range to prevent any
                    # numerical overshoot from sneaking past as bright pixels.
                    src_max = float(before.max()) if before.size else 0.0
                    b_f = np.clip(b_f, 0, src_max)
                    b_crop = b_f.astype(before.dtype)
                if a_crop.shape[0] != display_side:
                    interp_a = (_cv2.INTER_AREA if display_side < a_side
                                else _cv2.INTER_LINEAR)
                    a_f = a_crop.astype(np.float32)
                    a_f = _cv2.resize(a_f, (display_side, display_side),
                                       interpolation=interp_a)
                    src_max = float(after.max()) if after.size else 0.0
                    a_f = np.clip(a_f, 0, src_max)
                    a_crop = a_f.astype(after.dtype)
            except Exception:
                # If cv2 resize fails, just zero-pad both to display_side
                def _pad_to(arr, target):
                    if arr.shape[0] == target:
                        return arr
                    out = np.zeros((target, target), dtype=arr.dtype)
                    s = arr.shape[0]
                    off = (target - s) // 2
                    out[off:off + s, off:off + s] = arr
                    return out
                b_crop = _pad_to(b_crop, display_side)
                a_crop = _pad_to(a_crop, display_side)

        return b_crop, a_crop

    @staticmethod
    def _shared_display_limits(arrays: List[np.ndarray], low_pct: float, high_pct: float) -> Tuple[float, float]:
        vals = []
        for arr in arrays:
            f = np.asarray(arr, dtype=np.float32)
            nz = f[f > 0]
            if nz.size:
                vals.append(nz)
        if not vals:
            return 0.0, 1.0
        merged = np.concatenate(vals)
        low_pct = max(0.0, min(low_pct, 99.9))
        high_pct = max(low_pct + 0.1, min(high_pct, 100.0))
        lo = float(np.percentile(merged, low_pct))
        hi = float(np.percentile(merged, high_pct))
        if hi <= lo:
            hi = lo + 1.0
        return lo, hi

    @staticmethod
    def _preview_uint8_with_limits(arr: np.ndarray, lo: float, hi: float) -> np.ndarray:
        f = np.asarray(arr, dtype=np.float32)
        if hi <= lo:
            hi = lo + 1.0
        prev = np.clip((f - lo) / (hi - lo), 0, 1)
        prev[f <= 0] = 0
        return (prev * 255).astype(np.uint8)

    @staticmethod
    def _contrast_preview_uint8(arr: np.ndarray, low_pct: float, high_pct: float) -> Tuple[np.ndarray, float, float]:
        f = arr.astype(np.float32)
        vals = f[f > 0]
        if vals.size == 0:
            return np.zeros_like(arr, dtype=np.uint8), 0.0, 1.0
        low_pct = max(0.0, min(low_pct, 99.9))
        high_pct = max(low_pct + 0.1, min(high_pct, 100.0))
        lo = float(np.percentile(vals, low_pct))
        hi = float(np.percentile(vals, high_pct))
        if hi <= lo:
            hi = lo + 1.0
        prev = np.clip((f - lo) / (hi - lo), 0, 1)
        prev[f <= 0] = 0
        return (prev * 255).astype(np.uint8), lo, hi

    @staticmethod
    def _normalise_colormap_name(name: str) -> str:
        """Strip any trailing annotation like ' (raw, recommended)' so the
        dropdown's user-facing text resolves to a clean colormap key."""
        if not name:
            return "Gray"
        token = name.split("(")[0].strip()
        return token or "Gray"

    @staticmethod
    def _colormap_code(name: str):
        import cv2 as _cv2
        name = MorphologyPanel._normalise_colormap_name(name)
        mapping = {
            "Turbo": getattr(_cv2, "COLORMAP_TURBO", _cv2.COLORMAP_JET),
            "Viridis": getattr(_cv2, "COLORMAP_VIRIDIS", _cv2.COLORMAP_JET),
            "Plasma": getattr(_cv2, "COLORMAP_PLASMA", _cv2.COLORMAP_JET),
            "Inferno": getattr(_cv2, "COLORMAP_INFERNO", _cv2.COLORMAP_JET),
            "Magma": getattr(_cv2, "COLORMAP_MAGMA", _cv2.COLORMAP_JET),
            "Cividis": getattr(_cv2, "COLORMAP_CIVIDIS", _cv2.COLORMAP_JET),
            "Jet": _cv2.COLORMAP_JET,
            "Gray": None,
        }
        return mapping.get(name, getattr(_cv2, "COLORMAP_TURBO", _cv2.COLORMAP_JET))

    @classmethod
    def _apply_display_colormap(cls, preview8: np.ndarray, colormap_name: str) -> np.ndarray:
        import cv2 as _cv2
        colormap_name = cls._normalise_colormap_name(colormap_name)
        if colormap_name == "Gray":
            rgb = _cv2.cvtColor(preview8, _cv2.COLOR_GRAY2RGB)
            rgb[preview8 == 0] = 0
            return rgb
        code = cls._colormap_code(colormap_name)
        bgr = _cv2.applyColorMap(preview8, code)
        rgb = _cv2.cvtColor(bgr, _cv2.COLOR_BGR2RGB)
        rgb[preview8 == 0] = 0
        return rgb

    @staticmethod
    def _rgb_to_pixmap(img_rgb: np.ndarray, max_w: int, max_h: int) -> QPixmap:
        rgb = np.ascontiguousarray(img_rgb)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888)
        return QPixmap.fromImage(qimg.copy()).scaled(
            max_w,
            max_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    @classmethod
    def _render_colorbar_pixmap(cls, colormap_name: str, height: int = 220, width: int = 24) -> QPixmap:
        import cv2 as _cv2
        # Strip any annotation like " (raw, recommended)" before comparing.
        colormap_name = cls._normalise_colormap_name(colormap_name)
        grad = np.linspace(255, 0, height, dtype=np.uint8).reshape(height, 1)
        grad = np.repeat(grad, width, axis=1)
        if colormap_name == "Gray":
            rgb = _cv2.cvtColor(grad, _cv2.COLOR_GRAY2RGB)
        else:
            bgr = _cv2.applyColorMap(grad, cls._colormap_code(colormap_name))
            rgb = _cv2.cvtColor(bgr, _cv2.COLOR_BGR2RGB)
        return cls._rgb_to_pixmap(rgb, width, height)

    @staticmethod
    def _find_first_tiff(path: str) -> str:
        if not path:
            return ""
        if os.path.isfile(path):
            return path
        if not os.path.isdir(path):
            return ""

        preferred = []
        fallback = []
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d.lower() not in {"visualization", "preview", "__macosx"}]
            for name in sorted(files):
                lower = name.lower()
                if lower.endswith((".tif", ".tiff")):
                    full = os.path.join(root, name)
                    if "_circular" in lower or "_circle" in lower:
                        preferred.append(full)
                    else:
                        fallback.append(full)
        return (preferred or fallback or [""])[0]

    def _current_visualization_source(self) -> str:
        path = self._entry_viz_input.text().strip()
        if path:
            hit = self._find_first_tiff(path)
            if hit:
                return hit
        out_folder = self._row_out.entry.text().strip()
        if out_folder:
            return self._find_first_tiff(out_folder)
        return ""

    @staticmethod
    def _strip_circular_suffix(stem: str) -> str:
        return re.sub(r"(?i)(?:_circular|_circle)$", "", stem)

    @staticmethod
    def _read_manifest_map(manifest_path: str) -> Dict[str, str]:
        mapping: Dict[str, str] = {}
        if not os.path.isfile(manifest_path):
            return mapping
        try:
            if manifest_path.lower().endswith('.json'):
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    rows = json.load(f)
                if isinstance(rows, dict):
                    rows = rows.get('files', [])
                iterable = rows or []
            else:
                with open(manifest_path, 'r', encoding='utf-8', newline='') as f:
                    iterable = list(csv.DictReader(f))
            for row in iterable:
                circ = str(row.get('circular_image', '') or '').strip()
                src = str(row.get('source_image', '') or '').strip()
                if not circ or not src:
                    continue
                mapping[os.path.normcase(os.path.abspath(circ))] = src
                mapping[os.path.basename(circ).lower()] = src
        except Exception:
            return {}
        return mapping

    @staticmethod
    def _manifest_candidates_for(circular_fp: str) -> List[str]:
        cands: List[str] = []
        p = Path(circular_fp).resolve()
        parents = [p.parent, p.parent.parent, p.parent.parent.parent]
        seen = set()
        for base in parents:
            base_s = str(base)
            if not base_s or base_s in seen:
                continue
            seen.add(base_s)
            for name in ('circular_manifest.csv', 'circular_manifest.json'):
                cand = os.path.join(base_s, name)
                if os.path.isfile(cand):
                    cands.append(cand)
        return cands

    def _candidate_cells_roots(self) -> List[str]:
        roots: List[str] = []

        def add(path: str):
            if not path:
                return
            ap = os.path.abspath(path)
            if os.path.isdir(ap) and ap not in roots:
                roots.append(ap)

        state = self._ctx.state if self._ctx else None
        add(_state_get(state, 'cells_folder'))

        masks_folder = _state_get(state, 'masks_folder')
        if masks_folder:
            mf = Path(masks_folder)
            if mf.name.lower() == 'masks':
                add(str(mf.parent / 'cells'))
                add(str(mf.parent))
            else:
                add(str(mf / 'cells'))
                add(str(mf))

        save_seg = _state_get(state, 'save_segmentation_to')
        if save_seg:
            add(os.path.join(save_seg, 'cells'))
            add(save_seg)

        return roots

    def _find_original_source_for_circular(self, circular_fp: str) -> str:
        abs_circ = os.path.normcase(os.path.abspath(circular_fp))
        base_name = os.path.basename(circular_fp).lower()

        for manifest in self._manifest_candidates_for(circular_fp):
            mapping = self._read_manifest_map(manifest)
            hit = mapping.get(abs_circ) or mapping.get(base_name)
            if hit and os.path.isfile(hit):
                return hit

        stem = self._strip_circular_suffix(Path(circular_fp).stem)
        channel_name = Path(circular_fp).parent.name
        exts = ('.tif', '.tiff', '.png', '.jpg', '.jpeg')

        for root in self._candidate_cells_roots():
            direct_dirs = [Path(root) / channel_name, Path(root)]
            for folder in direct_dirs:
                for ext in exts:
                    cand = folder / f'{stem}{ext}'
                    if cand.is_file():
                        return str(cand)
            root_path = Path(root)
            for ext in exts:
                hits = list(root_path.rglob(f'{stem}{ext}'))
                if hits:
                    return str(hits[0])
        return ''

    def _refresh_visualization_preview(self, silent: bool = False):
        source = self._current_visualization_source()
        if not source:
            if not silent:
                QMessageBox.information(
                    self, "Preview",
                    "Pick a channel and a cell on the right, then enable Show comparison.")
            self._lbl_preview.setText(
                "Pick a channel and a cell, then enable Show comparison "
                "to render the before/after preview.")
            self._lbl_preview.setPixmap(QPixmap())
            self._lbl_preview_info.setText("No preview loaded yet.")
            return

        try:
            circular_raw = self._load_visual_input(source)
            original_source = self._find_original_source_for_circular(source)
            original_raw = (self._load_visual_input(original_source)
                            if original_source else circular_raw)

            # ── Decide what AFTER is ────────────────────────────────────
            # Default behaviour (FIX): the AFTER panel shows the RAW circular
            # transform — same intensities as the input, just reshaped to a
            # circular frame.  Cortical channels (Tubulin, Actin, ...) keep
            # their bright outer ring exactly as in the original cell, so
            # the comparison honestly demonstrates "shape changed, intensity
            # preserved per erosion shell".
            #
            # The previous build always passed the circular image through
            # bilateral / adaptive smoothing, which flattened the cortex
            # peak — producing the misleading impression that morphology
            # correction "kills" the boundary signal.  Smoothing is now
            # opt-in via the "Apply smoothing" checkbox and clearly labelled
            # as a publication-figure-only step.
            smooth_on = bool(getattr(self, "_chk_apply_smooth", None)
                             and self._chk_apply_smooth.isChecked())
            if smooth_on:
                smooth_map = {0: "adaptive", 1: "bilateral", 2: "guided", 3: "none"}
                smooth_method = smooth_map.get(self._cmb_smooth.currentIndex(), "adaptive")
                after_img = self._smooth_circular_image(
                    circular_raw, smooth_method, self._chk_multipass.isChecked())
                after_caption = "AFTER — circular transform  (smoothed)"
                after_short = f"smoothed ({smooth_method})"
            else:
                after_img = circular_raw
                after_caption = "AFTER — circular transform  (raw, intensities preserved)"
                after_short = "raw"

            compare_before, compare_after = self._matched_compare_views(
                original_raw, after_img)

            low_pct = float(self._spin_pct_low.value())
            high_pct = float(self._spin_pct_high.value())
            lo, hi = self._shared_display_limits(
                [compare_before, compare_after], low_pct, high_pct)
            before_prev8 = self._preview_uint8_with_limits(compare_before, lo, hi)
            after_prev8 = self._preview_uint8_with_limits(compare_after, lo, hi)

            colormap_name = self._cmb_colormap.currentText()
            left_rgb = self._apply_display_colormap(before_prev8, colormap_name)
            right_rgb = self._apply_display_colormap(after_prev8, colormap_name)

            # Equalise heights (in case of small rounding differences) and
            # join with a thin neutral separator.
            if left_rgb.shape[0] != right_rgb.shape[0]:
                H = max(left_rgb.shape[0], right_rgb.shape[0])
                def pad(img):
                    if img.shape[0] == H:
                        return img
                    pad_top = (H - img.shape[0]) // 2
                    pad_bot = H - img.shape[0] - pad_top
                    return np.pad(img, ((pad_top, pad_bot), (0, 0), (0, 0)),
                                  mode='constant')
                left_rgb = pad(left_rgb)
                right_rgb = pad(right_rgb)
            separator = np.zeros((left_rgb.shape[0], 10, 3), dtype=np.uint8)
            composite = np.concatenate([left_rgb, separator, right_rgb], axis=1)

            self._lbl_preview.setPixmap(self._rgb_to_pixmap(composite, 460, 320))
            self._lbl_preview.setText("")
            self._lbl_colorbar.setPixmap(
                self._render_colorbar_pixmap(colormap_name, 240, 24))
            self._lbl_scale_high.setText(f"{hi:.1f}")
            self._lbl_scale_low.setText(f"{lo:.1f}")

            # Update the right-pane caption so the user always sees whether
            # smoothing is on or off.
            if hasattr(self, "_lbl_after_caption"):
                self._lbl_after_caption.setText(after_caption + "  ●")

            source_note = (
                f"Original source: {os.path.basename(original_source)}"
                if original_source
                else "Original raw cell not found — showing the circular image on both sides as a fallback."
            )
            self._lbl_preview_info.setText(
                f"Circular image: {os.path.basename(source)}\n"
                f"{source_note}\n"
                f"AFTER mode: {after_short}   |   Colormap: {colormap_name}   |   "
                f"Display scale: {low_pct:.1f}–{high_pct:.1f}%   |   "
                f"Range: {lo:.2f} to {hi:.2f}")
            self._last_preview_path = source
        except Exception as e:
            self._lbl_preview.setPixmap(QPixmap())
            self._lbl_preview.setText("Preview could not be generated.")
            self._lbl_preview_info.setText(str(e))
            if not silent:
                QMessageBox.warning(self, "Preview failed", str(e))

    def _run_visualization(self):
        viz_input = self._entry_viz_input.text().strip() or self._row_out.entry.text().strip()
        if not viz_input:
            QMessageBox.warning(self, "Input required", "Please select a circular-transform TIFF or a folder of them.")
            return
        out_base = self._row_out.entry.text().strip()
        if not out_base:
            QMessageBox.warning(self, "Output required", "Please set the morphology output folder first.")
            return
        if self._spin_pct_low.value() >= self._spin_pct_high.value():
            QMessageBox.warning(self, "Display scale", "Low % must be smaller than High %.")
            return

        if os.path.isfile(viz_input):
            files = [viz_input]
        elif os.path.isdir(viz_input):
            files = []
            for root, dirs, names in os.walk(viz_input):
                dirs[:] = [d for d in dirs if d.lower() not in {"visualization", "preview", "__macosx"}]
                for name in sorted(names):
                    if name.lower().endswith((".tif", ".tiff")):
                        files.append(os.path.join(root, name))
        else:
            QMessageBox.warning(self, "Not found", f"Path does not exist:\n{viz_input}")
            return

        if not files:
            QMessageBox.warning(self, "No files", "No .tif / .tiff files found at that path.")
            return

        viz_dir = os.path.join(out_base, "visualization")
        os.makedirs(viz_dir, exist_ok=True)

        # Honor the "Apply smoothing" toggle.  When OFF, batch saves use the
        # raw circular transform exactly as written to disk.  When ON, the
        # selected smoothing pipeline is applied to each cell.
        smooth_on = bool(getattr(self, "_chk_apply_smooth", None)
                         and self._chk_apply_smooth.isChecked())
        smooth_map = {0: "adaptive", 1: "bilateral", 2: "guided", 3: "none"}
        smooth_method = (smooth_map.get(self._cmb_smooth.currentIndex(), "adaptive")
                         if smooth_on else "raw")
        use_multipass = self._chk_multipass.isChecked()
        save_colormap = self._chk_viz_colormap.isChecked()
        save_gray = self._chk_viz_gray.isChecked()
        colormap_name = self._cmb_colormap.currentText()
        low_pct = float(self._spin_pct_low.value())
        high_pct = float(self._spin_pct_high.value())

        self._log_entry(f"══ Circular Visualization  ({len(files)} file(s)) ══")
        self._log_entry(f"  AFTER mode : {smooth_method}")
        self._log_entry(f"  Colormap   : {colormap_name}   display scale: {low_pct:.1f}-{high_pct:.1f} percentile")
        self._log_entry(f"  Output     : {viz_dir}")
        self._prog_bar.setValue(0)

        ok = fail = 0
        first_ok = ""
        for i, fp in enumerate(files):
            pct = int(100 * i / max(len(files), 1))
            self._prog_bar.setValue(pct)
            QApplication.processEvents()
            try:
                self._save_visualization_outputs(
                    fp=fp,
                    viz_dir=viz_dir,
                    smooth_method=smooth_method,
                    use_multipass=use_multipass,
                    colormap_name=colormap_name,
                    low_pct=low_pct,
                    high_pct=high_pct,
                    save_colormap=save_colormap,
                    save_gray=save_gray,
                )
                ok += 1
                if not first_ok:
                    first_ok = fp
            except Exception as e:
                fail += 1
                self._log_entry(f"  ✗  {os.path.basename(fp)}: {e}", "#FF6B6B")

        self._prog_bar.setValue(100)
        col = "#00C9A7" if fail == 0 else "#F0A500"
        self._log_entry(f"  ✓  {ok} saved,  {fail} failed  →  {viz_dir}", col)

        if first_ok:
            self._entry_viz_input.setText(first_ok)
            self._refresh_visualization_preview(silent=True)

    def _save_visualization_outputs(
        self,
        fp: str,
        viz_dir: str,
        smooth_method: str,
        use_multipass: bool,
        colormap_name: str,
        low_pct: float,
        high_pct: float,
        save_colormap: bool,
        save_gray: bool,
    ):
        import cv2 as _cv2
        raw = self._load_visual_input(fp)
        # smooth_method == "raw"  →  no smoothing applied; AFTER == raw circular
        if smooth_method == "raw":
            smooth = raw
            tiff_suffix = "_raw_circular"
        else:
            smooth = self._smooth_circular_image(raw, smooth_method, use_multipass)
            tiff_suffix = "_smooth"
        base = Path(fp).stem
        original_source = self._find_original_source_for_circular(fp)

        tiff_path = os.path.join(viz_dir, f"{base}{tiff_suffix}.tiff")
        if HAS_TIFFFILE:
            import tifffile as _tf
            _tf.imwrite(tiff_path, smooth)
        else:
            _cv2.imwrite(tiff_path, smooth)

        compare_before = self._load_visual_input(original_source) if original_source else raw
        compare_before, compare_after = self._matched_compare_views(compare_before, smooth)
        lo, hi = self._shared_display_limits([compare_before, compare_after], low_pct, high_pct)
        preview8 = self._preview_uint8_with_limits(smooth, lo, hi)
        compare_before8 = self._preview_uint8_with_limits(compare_before, lo, hi)
        compare_after8 = self._preview_uint8_with_limits(compare_after, lo, hi)

        if save_gray:
            _cv2.imwrite(os.path.join(viz_dir, f"{base}_smooth_preview.png"), preview8)
            compare_gray = np.concatenate([compare_before8, np.zeros((compare_before8.shape[0], 10), dtype=np.uint8), compare_after8], axis=1)
            _cv2.imwrite(os.path.join(viz_dir, f"{base}_compare_preview.png"), compare_gray)

        if save_colormap:
            rgb = self._apply_display_colormap(preview8, colormap_name)
            bgr = _cv2.cvtColor(rgb, _cv2.COLOR_RGB2BGR)
            _cv2.imwrite(os.path.join(viz_dir, f"{base}_smooth_colormap.png"), bgr)
            before_rgb = self._apply_display_colormap(compare_before8, colormap_name)
            after_rgb = self._apply_display_colormap(compare_after8, colormap_name)
            compare_rgb = np.concatenate([before_rgb, np.zeros((before_rgb.shape[0], 10, 3), dtype=np.uint8), after_rgb], axis=1)
            compare_bgr = _cv2.cvtColor(compare_rgb, _cv2.COLOR_RGB2BGR)
            _cv2.imwrite(os.path.join(viz_dir, f"{base}_compare_colormap.png"), compare_bgr)

        meta = {
            "circular_source_file": fp,
            "original_segmentation_source_file": original_source,
            "saved_tiff": tiff_path,
            "smoothing": smooth_method,
            "multi_pass_inpaint": bool(use_multipass),
            "display_colormap": colormap_name,
            "display_low_percentile": low_pct,
            "display_high_percentile": high_pct,
            "display_min_intensity": lo,
            "display_max_intensity": hi,
            "compare_crop_shape": list(compare_before.shape),
            "compare_preview_uses_shared_scale": True,
        }
        with open(os.path.join(viz_dir, f"{base}_smooth_metadata.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

        self._log_entry(f"  ✓  {os.path.basename(tiff_path)}")


# ══════════════════════════════════════════════════════════════
#  Standalone test entry point
# ══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    win = QWidget()
    win.setWindowTitle("CellPolariS — Morphology Correction Panel")
    lay = QVBoxLayout(win)
    p = MorphologyPanel()
    lay.addWidget(p)
    win.resize(1380, 950)
    win.show()
    sys.exit(app.exec())
