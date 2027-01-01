"""
CellPolariS — Density & Visualization Panel  (v5.0)
══════════════════════════════════════════════════════════════════════════
Standalone PyQt6 module.  Place in the same folder as cellpolaris_gui.py.

    from density_panel import DensityPanel

TWO OPERATING MODES  (mutual exclusion — Fixed ON disables Live and vice‑versa)

  ┌─ FIXED CELL MODE ──────────────────────────────────────────────────┐
  │  Tab 1  Angle Profile     Angle 0–360 vs avg intensity per cell    │
  │                           (from Angle_vs_Avg_Intensity.csv)         │
  │  Tab 2  R1 vs R2 Density  KDE contour with quadrant statistics     │
  └────────────────────────────────────────────────────────────────────┘

  ┌─ LIVE CELL MODE ────────────────────────────────────────────────────┐
  │  Tab 1  Angle Profile     User selects timepoint → shows angular    │
  │                           profile from Step1_Angle_vs_Avg_Intensity │
  │                           _1st_Norm.csv (cols = cell+TP, rows=angle)│
  │  Tab 2  Hemisphere L / R  Two side‑by‑side plots (angle 0–180 vs   │
  │                           hemisphere score) from                     │
  │                           Step3_Hemisphere_Left/Right_Angle_vs_Avg  │
  │                           _Intensity.csv                             │
  └────────────────────────────────────────────────────────────────────┘

Dependencies:
  Required:  PyQt6, matplotlib, numpy, pandas, scipy
══════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import os
import re
import sys
import traceback
import warnings
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

warnings.filterwarnings("ignore")

# ─────────────────────────────────────────────────────────────
#  Optional dependency flags
# ─────────────────────────────────────────────────────────────
def _has(pkg: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(pkg) is not None

HAS_MPL    = _has("matplotlib")
HAS_PANDAS = _has("pandas")
HAS_SCIPY  = _has("scipy")
_CORE_OK   = all([HAS_MPL, HAS_PANDAS, HAS_SCIPY])

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QComboBox, QCheckBox, QSpinBox,
    QDoubleSpinBox, QTextEdit, QFileDialog, QFrame, QScrollArea,
    QSplitter, QTabWidget, QMessageBox, QSizePolicy,
    QRadioButton, QGridLayout, QColorDialog,
    QGroupBox, QStackedWidget, QButtonGroup, QStyledItemDelegate,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QColor

# === CellPolariS v0.2 Step 5 — shared panel-status card =====================
from .panel_status_card import PanelStatusCard, PanelState, derive_state_from_context

if HAS_MPL:
    import matplotlib
    matplotlib.use("QtAgg")
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigCanvas
    from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavToolbar
    from matplotlib.figure import Figure
    from matplotlib import rcParams
    from matplotlib.ticker import AutoMinorLocator

    rcParams['font.family']       = 'sans-serif'
    rcParams['font.sans-serif']   = ['Arial', 'Helvetica', 'DejaVu Sans']
    rcParams['font.size']         = 7
    rcParams['axes.linewidth']    = 0.5
    rcParams['xtick.major.width'] = 0.5
    rcParams['ytick.major.width'] = 0.5
    rcParams['xtick.major.size']  = 2.5
    rcParams['ytick.major.size']  = 2.5
    rcParams['xtick.minor.width'] = 0.3
    rcParams['ytick.minor.width'] = 0.3
    rcParams['xtick.minor.size']  = 1.5
    rcParams['ytick.minor.size']  = 1.5
    rcParams['pdf.fonttype']      = 42
    rcParams['ps.fonttype']       = 42

# ─────────────────────────────────────────────────────────────
#  Stylesheet
# ─────────────────────────────────────────────────────────────
_STYLE = """
QWidget{background:#0F1923;color:#E2EAF0;
    font-family:'Segoe UI','SF Pro Display','Helvetica Neue',sans-serif;
    font-size:12px;}
QScrollArea{border:none;background:transparent;}
QLineEdit{background:#162030;border:1.5px solid #2A3A4A;border-radius:6px;
    padding:5px 9px;color:#E2EAF0;}
QLineEdit:focus{border-color:#00C9A7;}
QComboBox{background:#162030;border:1.5px solid #2A3A4A;border-radius:6px;
    padding:4px 9px;color:#E2EAF0;}
QComboBox:hover{border-color:#00C9A7;}
QComboBox::drop-down{border:none;width:20px;}
QComboBox::down-arrow{border-left:4px solid transparent;
    border-right:4px solid transparent;border-top:5px solid #00C9A7;
    width:0;height:0;margin-right:5px;}
QComboBox QAbstractItemView{background:#162030;border:1.5px solid #00C9A7;
    color:#E2EAF0;selection-background-color:#00C9A7;selection-color:#0F1923;
    outline:0;padding:4px;}
QComboBox QAbstractItemView::item{background:#162030;color:#E2EAF0;
    padding:6px 10px;min-height:22px;border:none;}
QComboBox QAbstractItemView::item:hover{background:#1E3040;color:#00C9A7;}
QComboBox QAbstractItemView::item:selected{background:#00C9A7;color:#0F1923;}
QCheckBox{spacing:6px;color:#B0C4D8;}
QCheckBox::indicator{width:15px;height:15px;border-radius:3px;
    border:2px solid #2A3A4A;background:#162030;}
QCheckBox::indicator:checked{background:#00C9A7;border-color:#00C9A7;}
QRadioButton{spacing:6px;color:#B0C4D8;}
QRadioButton::indicator{width:15px;height:15px;border-radius:8px;
    border:2px solid #2A3A4A;background:#162030;}
QRadioButton::indicator:checked{background:#00C9A7;border-color:#00C9A7;}
QSpinBox,QDoubleSpinBox{background:#162030;border:1.5px solid #2A3A4A;
    border-radius:6px;padding:4px 7px;color:#E2EAF0;}
QSpinBox:focus,QDoubleSpinBox:focus{border-color:#00C9A7;}
QSpinBox::up-button,QSpinBox::down-button,
QDoubleSpinBox::up-button,QDoubleSpinBox::down-button{
    background:#2A3A4A;border:none;border-radius:2px;width:14px;}
QGroupBox{border:1px solid #1E3040;border-radius:7px;margin-top:11px;
    padding:8px 10px 8px 10px;font-size:11px;font-weight:600;}
QGroupBox::title{subcontrol-origin:margin;subcontrol-position:top left;
    padding:0 6px;left:10px;top:-1px;color:#00C9A7;
    font-size:10px;font-weight:700;letter-spacing:1.5px;}
QTabWidget::pane{border:1px solid #1E3040;border-radius:0 8px 8px 8px;
    background:#0F1923;}
QTabBar::tab{background:#162030;color:#607080;padding:8px 18px;
    border-top-left-radius:6px;border-top-right-radius:6px;
    font-weight:600;font-size:12px;margin-right:2px;}
QTabBar::tab:selected{background:#0F1923;color:#00C9A7;
    border-bottom:2px solid #00C9A7;}
QTabBar::tab:hover{color:#B0D8C0;}
QTextEdit{background:#0A1018;border:1px solid #1E2E3E;border-radius:6px;
    padding:6px;color:#7ECFA0;
    font-family:'Cascadia Code','Fira Code','Consolas',monospace;font-size:11px;}
QProgressBar{background:#1A2A3A;border:none;border-radius:4px;height:6px;}
QProgressBar::chunk{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 #00C9A7,stop:1 #0088FF);border-radius:4px;}
QSplitter::handle{background:#1A2A3A;}
QScrollBar:vertical{background:#0F1923;width:6px;border-radius:3px;}
QScrollBar::handle:vertical{background:#2E4057;border-radius:3px;min-height:20px;}
QScrollBar::handle:vertical:hover{background:#00C9A7;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QToolTip{background:#0A1520;color:#00C9A7;border:1px solid #00C9A7;
    border-radius:4px;padding:3px 7px;font-size:11px;}
"""


# ── Combo-box popup fix ─────────────────────────────────────────────────────
# On Windows, QComboBox paints each row of its drop-down popup with the
# native Vista/Win11 item delegate, which ignores most QSS properties — so
# the popup renders white-on-white and the items become invisible (e.g. the
# Cell selector, Smoothing, Colormap, Plot type combos).  Swapping in
# QStyledItemDelegate forces Qt's own paint path, which respects the QSS
# rules above.  We also pin a per-widget stylesheet copy so the fix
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
    padding:6px 10px; min-height:22px; border:none;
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
#  Helper widgets
# ─────────────────────────────────────────────────────────────
def _sec(t):
    """Section label.

    v3.1.4 — Unified white style across every panel.  Previously this was
    cyan at only 9px which made the Visualization panel's section headers
    visibly out of step with every other page in the workflow.
    """
    l = QLabel(t.upper())
    l.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;padding-bottom:2px;"
    )
    return l

def _field(t):
    l = QLabel(t)
    l.setStyleSheet("color:#8AAABF;font-size:11px;background:transparent;")
    return l

def _hint(t):
    l = QLabel(t)
    l.setStyleSheet("color:#3A5870;font-size:10px;background:transparent;font-style:italic;")
    l.setWordWrap(True)
    return l

def _div():
    f = QFrame(); f.setFrameShape(QFrame.Shape.HLine)
    f.setStyleSheet("color:#1E3040;background:#1E3040;"); f.setFixedHeight(1)
    return f

def _spin(lo, hi, val, step=1.0, dec=1, w=80):
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setValue(val)
    s.setSingleStep(step); s.setDecimals(dec)
    s.setFixedWidth(w)
    return s

def _ispin(lo, hi, val, w=72):
    s = QSpinBox()
    s.setRange(lo, hi); s.setValue(val)
    s.setFixedWidth(w)
    return s


# ─────────────────────────────────────────────────────────────
#  Collapsible accordion card  (matches Setup / Segmentation /
#  Morphology / Polarity style).  Local copy — kept independent
#  of other panels to avoid cross-panel coupling.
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
    def __init__(self, t):
        super().__init__(t)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(34)
        self.setStyleSheet("""
            QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #00C9A7,stop:1 #0088FF);color:#0A1520;border:none;
                border-radius:7px;padding:6px 18px;font-weight:700;font-size:12px;}
            QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #00E5BE,stop:1 #2299FF);}
            QPushButton:disabled{background:#1E3040;color:#3A5060;}""")


class _SecBtn(QPushButton):
    def __init__(self, t):
        super().__init__(t)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(32)
        self.setStyleSheet("""
            QPushButton{background:transparent;color:#00C9A7;
                border:1.5px solid #00C9A7;border-radius:7px;
                padding:5px 14px;font-weight:600;font-size:11px;}
            QPushButton:hover{background:rgba(0,201,167,0.1);}
            QPushButton:disabled{color:#2A4A4A;border-color:#2A4A4A;}""")


class _ColorBtn(QPushButton):
    """Small colour swatch button."""
    color_changed = pyqtSignal(str)

    def __init__(self, hex_color: str = "#00C9A7"):
        super().__init__()
        self._color = hex_color
        self.setFixedSize(28, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_style()
        self.clicked.connect(self._pick)

    def _update_style(self):
        self.setStyleSheet(
            f"QPushButton{{background:{self._color};border:1px solid #3A5060;"
            f"border-radius:4px;}} QPushButton:hover{{border-color:#00C9A7;}}")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._color), self)
        if c.isValid():
            self._color = c.name()
            self._update_style()
            self.color_changed.emit(self._color)

    def color(self) -> str:
        return self._color


class _MplCanvas(QWidget):
    """Matplotlib figure embedded in Qt with compact toolbar + placeholder."""

    def __init__(self, nrows=1, ncols=1, figsize=(5, 4)):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background:#0D1620;border-radius:0px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.fig = Figure(figsize=figsize, facecolor='white', dpi=100)
        self.canvas = FigCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding,
                                   QSizePolicy.Policy.Expanding)

        self.toolbar = NavToolbar(self.canvas, self)
        self.toolbar.setFixedHeight(30)
        self.toolbar.setStyleSheet(
            "QToolBar{background:#131E2A;border:none;border-bottom:1px solid #1A2A3A;"
            "padding:1px 4px;spacing:2px;}"
            "QToolButton{background:#1A2A3A;color:#7ECFA0;border-radius:3px;"
            "padding:2px 4px;margin:1px;font-size:10px;min-width:22px;}"
            "QToolButton:hover{background:#00C9A7;color:#0A1520;}"
            "QToolButton:checked{background:#00C9A7;color:#0A1520;}")

        self._placeholder = QLabel(
            "Generate a plot using the controls on the left.\n\n"
            "Load a polarity results folder first  →  Load Data")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setStyleSheet(
            "color:#2A4A5A;font-size:13px;background:#0D1620;"
            "border-radius:6px;padding:20px;")
        self._placeholder.setSizePolicy(QSizePolicy.Policy.Expanding,
                                         QSizePolicy.Policy.Expanding)

        lay.addWidget(self.toolbar)
        lay.addWidget(self._placeholder, 1)
        lay.addWidget(self.canvas, 1)
        self.canvas.hide()

        self._nrows = nrows
        self._ncols = ncols
        self._has_content = False

    def show_plot(self):
        if not self._has_content:
            self._placeholder.hide()
            self.canvas.show()
            self._has_content = True

    def reset_placeholder(self, text: str = ""):
        """Show placeholder again (e.g. after mode switch)."""
        if text:
            self._placeholder.setText(text)
        self._has_content = False
        self.canvas.hide()
        self._placeholder.show()
        self.fig.clear()

    def clear(self):
        self.fig.clear()
        self.canvas.draw_idle()

    def get_ax(self, row=1, col=1):
        return self.fig.add_subplot(self._nrows, self._ncols,
                                     (row - 1) * self._ncols + col)


# ══════════════════════════════════════════════════════════════
#  SCROLLABLE LEFT CONTROL PANEL
# ══════════════════════════════════════════════════════════════

class _ScrollCtrl(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(300)
        self.setMaximumWidth(520)
        self.setStyleSheet(
            "QScrollArea{border:none;background:#0D1620;"
            "border-right:1px solid #1A2A3A;}")
        self._content = QWidget()
        self._content.setStyleSheet("background:#0D1620;")
        self._lay = QVBoxLayout(self._content)
        self._lay.setContentsMargins(14, 12, 14, 12)
        self._lay.setSpacing(6)
        self.setWidget(self._content)

    def add(self, w):
        self._lay.addWidget(w)

    def stretch(self):
        self._lay.addStretch()


# ══════════════════════════════════════════════════════════════
#  DATA STORE
# ══════════════════════════════════════════════════════════════

# Accept flexible-width timepoint tokens (e.g. t0, t01, t00036, t000123).
# CellPolariS pipeline columns look like:  frame_p0000_t00036_z001_C0001_<name>_circular.tif
# Some upstream tools pad to 5 digits, others to 6 — match either.
_TP_PAT = re.compile(r'(?:^|_)(T\d{1,7})(?=_|\.|$)', re.IGNORECASE)


class DataStore:
    """Holds all loaded DataFrames for both Fixed and Live modes."""

    def __init__(self):
        self.folder         : str        = ""
        self.loaded_files   : List[str]  = []

        # Fixed-mode CSVs
        # `summary_1st_df` <- Polarity_Summary_1st_Normalization.csv  (always written)
        # `norm_df`        <- Polarity_Summary_normalized.csv         (only "with"/"both")
        # `angle_df`       <- Angle_vs_Avg_Intensity.csv              (always)
        self.summary_1st_df = None
        self.norm_df        = None
        self.angle_df       = None

        # Live-mode CSVs
        self.step1_angle_df = None   # Step1_Angle_vs_Avg_Intensity_1st_Norm.csv
        self.hemi_left_df   = None   # Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv
        self.hemi_right_df  = None   # Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv

    # ── loader ────────────────────────────────────────────────
    def load(self, folder: str) -> List[str]:
        import pandas as pd
        self.folder       = folder
        self.loaded_files = []
        msgs              = []

        # ── Fixed polarity summaries ───────────────────────────
        for attr, fname in [
            ("summary_1st_df", "Polarity_Summary_1st_Normalization.csv"),
            ("norm_df",        "Polarity_Summary_normalized.csv"),
        ]:
            path = os.path.join(folder, fname)
            if os.path.exists(path):
                try:
                    df = pd.read_csv(path, index_col=None)
                    setattr(self, attr, df)
                    self.loaded_files.append(fname)
                    msgs.append(f"  ✓ {fname}  ({len(df)} rows)")
                except Exception as e:
                    msgs.append(f"  ⚠ {fname}: {e}")
            else:
                msgs.append(f"  –  {fname}  (not found)")

        # ── Fixed angle profile (360°) ─────────────────────────
        self.angle_df = self._load_angle_csv(
            folder, "Angle_vs_Avg_Intensity.csv", msgs)

        # ── Live Step1 angle profile (360°, 1st-norm) ──────────
        self.step1_angle_df = self._load_angle_csv(
            folder, "Step1_Angle_vs_Avg_Intensity_1st_Norm.csv", msgs)

        # ── Live Step3 hemisphere L / R (0–180°) ──────────────
        self.hemi_left_df = self._load_angle_csv(
            folder, "Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv", msgs)
        self.hemi_right_df = self._load_angle_csv(
            folder, "Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv", msgs)

        return msgs

    def _load_angle_csv(self, folder: str, fname: str,
                        msgs: List[str]):
        """Load an angle-indexed CSV.  Returns DataFrame or None."""
        import pandas as pd
        path = os.path.join(folder, fname)
        if not os.path.exists(path):
            msgs.append(f"  –  {fname}  (not found)")
            return None
        try:
            df = pd.read_csv(path, index_col=0)
            df.index.name = "Angle_deg"
            df = df.dropna(axis=1, how="all")
            self.loaded_files.append(fname)
            n_angles = len(df)
            n_cells  = len(df.columns)
            step = ((df.index[-1] - df.index[0]) / max(1, n_angles - 1)
                    if n_angles > 1 else 6)
            msgs.append(
                f"  ✓ {fname}  ({n_cells} cols × {n_angles} angles, step≈{step:.0f}°)")
            return df
        except Exception as e:
            msgs.append(f"  ⚠ {fname}: {e}")
            return None

    # ── convenience ───────────────────────────────────────────
    def bipolar_source(self):
        """
        Auto-resolve the source for the Bi-polar Density tab.

        Priority:
          1.  Polarity_Summary_normalized.csv   →  R1_percent, R2_percent
          2.  Polarity_Summary_1st_Normalization.csv
                                                →  R_1st_norm_percent, R2_1st_norm_percent
          3.  None  (no usable source)

        Returns
        -------
        dict | None
            {"df": DataFrame, "xcol": str, "ycol": str,
             "fname": str, "label": str, "n_real": int}
        """
        if self.norm_df is not None and \
           "R1_percent" in self.norm_df.columns and \
           "R2_percent" in self.norm_df.columns:
            df = self.norm_df
            xcol, ycol = "R1_percent", "R2_percent"
            fname = "Polarity_Summary_normalized.csv"
            label = "Per-cell normalised  (R1_percent, R2_percent)"
        elif self.summary_1st_df is not None and \
             "R_1st_norm_percent"  in self.summary_1st_df.columns and \
             "R2_1st_norm_percent" in self.summary_1st_df.columns:
            df = self.summary_1st_df
            xcol, ycol = "R_1st_norm_percent", "R2_1st_norm_percent"
            fname = "Polarity_Summary_1st_Normalization.csv"
            label = "1st-normalisation  (R_1st_norm_percent, R2_1st_norm_percent)"
        else:
            return None

        # Count real (non-reference) cells
        if "Is_Reference" in df.columns:
            real_mask = df["Is_Reference"].astype(str).str.lower().isin(
                ("false", "0", "0.0", "nan", ""))
            # if column is bool, coerce
            try:
                real_mask = ~df["Is_Reference"].astype(bool)
            except Exception:
                pass
            n_real = int(real_mask.sum())
        else:
            # Fall back: drop rows whose File_Name starts with REFERENCE_
            if "File_Name" in df.columns:
                n_real = int((~df["File_Name"].astype(str)
                              .str.upper().str.startswith("REFERENCE_")).sum())
            else:
                n_real = len(df)

        return dict(df=df, xcol=xcol, ycol=ycol,
                    fname=fname, label=label, n_real=n_real)

    def angles_fixed(self) -> np.ndarray:
        if self.angle_df is not None:
            return self.angle_df.index.to_numpy(dtype=float)
        return np.arange(0, 360, 6, dtype=float)

    def angles_live(self) -> np.ndarray:
        if self.step1_angle_df is not None:
            return self.step1_angle_df.index.to_numpy(dtype=float)
        return np.arange(0, 360, 6, dtype=float)

    def angles_hemi(self, side: str = "left") -> np.ndarray:
        df = self.hemi_left_df if side == "left" else self.hemi_right_df
        if df is not None:
            return df.index.to_numpy(dtype=float)
        return np.arange(0, 181, 3, dtype=float)

    def cell_names_fixed(self, exclude_refs: bool = True) -> List[str]:
        if self.angle_df is None:
            return []
        cols = list(self.angle_df.columns)
        if exclude_refs:
            cols = [c for c in cols
                    if not str(c).upper().startswith("REFERENCE_")]
        return cols

    def profile(self, df, col_name: str) -> np.ndarray:
        if df is None or col_name not in df.columns:
            return np.zeros(len(df) if df is not None else 60)
        return df[col_name].fillna(0).to_numpy(dtype=float)

    def extract_timepoints(self, df) -> List[str]:
        """Return sorted unique T###### strings found in column names."""
        if df is None:
            return []
        tps = set()
        for col in df.columns:
            m = _TP_PAT.search(str(col))
            if m:
                tps.add(m.group(1).upper())
        return sorted(tps, key=lambda t: int(re.sub(r'\D', '', t)))

    def cols_for_timepoint(self, df, tp: str) -> List[str]:
        """Return all column names that contain a given timepoint string.

        Guards against placeholder labels (e.g. "(no timepoints detected)")
        and free-form text that is not a real TXXXX token.
        """
        if df is None or not tp:
            return list(df.columns) if df is not None else []
        # Reject placeholder labels and anything that isn't a TXXXX-style token.
        if not _TP_PAT.search("_" + tp + "_"):
            return []
        return [c for c in df.columns
                if tp.upper() in str(c).upper()]


# ══════════════════════════════════════════════════════════════
#  KDE WORKER THREAD
# ══════════════════════════════════════════════════════════════

class KdeWorker(QThread):
    done  = pyqtSignal(object, object, object, object)
    error = pyqtSignal(str)

    def __init__(self, R1, R2, grid_n, bw):
        super().__init__()
        self._R1 = R1; self._R2 = R2
        self._n = grid_n; self._bw = bw

    def run(self):
        try:
            from scipy.stats import gaussian_kde
            xy  = np.vstack([self._R1, self._R2])
            kde = gaussian_kde(xy, bw_method=self._bw)
            xg  = np.linspace(self._R1.min(), self._R1.max(), self._n)
            yg  = np.linspace(self._R2.min(), self._R2.max(), self._n)
            Xg, Yg = np.meshgrid(xg, yg)
            Z = kde(np.vstack([Xg.ravel(), Yg.ravel()])).reshape(Xg.shape)
            info = dict(vmin=float(Z.min()), vmax=float(Z.max()))
            self.done.emit(Xg, Yg, Z, info)
        except Exception:
            self.error.emit(traceback.format_exc())


# ══════════════════════════════════════════════════════════════
#  FIXED TAB 1 — ANGLE PROFILE  (Angle_vs_Avg_Intensity.csv)
# ══════════════════════════════════════════════════════════════

class _FixedAngleProfile(QWidget):
    """
    Fixed‑cell angle profile:  angle 0–360° vs avg intensity.
    Source: Angle_vs_Avg_Intensity.csv
    """
    log_msg = pyqtSignal(str, str)

    def __init__(self, store: DataStore):
        super().__init__()
        self._store = store

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        splitter.setStyleSheet("QSplitter::handle{background:#1A2A3A;}"
                                "QSplitter::handle:hover{background:#00C9A7;}")
        outer.addWidget(splitter)
        ctrl = _ScrollCtrl()

        # ── Cell selector ──────────────────────────────────────
        grp_cell = QGroupBox("CELL SELECTOR")
        gc = QVBoxLayout(grp_cell); gc.setSpacing(5)
        gc.addWidget(_field("Select cell / file:"))
        self._cmb_cell = QComboBox(); self._cmb_cell.setFixedWidth(280)
        _polish_combo(self._cmb_cell)
        gc.addWidget(self._cmb_cell)
        self._chk_excl_ref = QCheckBox("Hide reference cells")
        self._chk_excl_ref.setChecked(True)
        self._chk_excl_ref.toggled.connect(self._populate_cells)
        gc.addWidget(self._chk_excl_ref)
        ctrl.add(grp_cell)

        # ── Plot type ──────────────────────────────────────────
        grp_pt = QGroupBox("PLOT TYPE")
        gp = QVBoxLayout(grp_pt); gp.setSpacing(4)
        self._rb_cart  = QRadioButton("Cartesian  (angle vs intensity)")
        self._rb_polar = QRadioButton("Polar / Rose")
        self._rb_cart.setChecked(True)
        gp.addWidget(self._rb_cart); gp.addWidget(self._rb_polar)
        ctrl.add(grp_pt)

        # ── Style ──────────────────────────────────────────────
        grp_st = QGroupBox("STYLE")
        gs = QGridLayout(grp_st); gs.setSpacing(5)
        gs.addWidget(_field("Cell colour:"), 0, 0)
        self._col_cell = _ColorBtn("#00C9A7"); gs.addWidget(self._col_cell, 0, 1)
        gs.addWidget(_field("Line width:"), 1, 0)
        self._spin_lw = _spin(0.3, 5.0, 1.2, 0.1, 1, 70)
        gs.addWidget(self._spin_lw, 1, 1)
        self._chk_fill = QCheckBox("Fill area under curve")
        gs.addWidget(self._chk_fill, 2, 0, 1, 2)
        ctrl.add(grp_st)

        # ── Save ───────────────────────────────────────────────
        grp_sv = QGroupBox("SAVE")
        gsv = QGridLayout(grp_sv); gsv.setSpacing(5)
        self._spin_dpi = _ispin(72, 1200, 300, 70)
        gsv.addWidget(_field("DPI:"), 0, 0); gsv.addWidget(self._spin_dpi, 0, 1)
        btn_sv = _SecBtn("💾  Save PDF + PNG")
        btn_sv.clicked.connect(self._save)
        gsv.addWidget(btn_sv, 1, 0, 1, 2)
        ctrl.add(grp_sv)

        self._btn_plot = _PriBtn("📈  Plot Angle Profile")
        self._btn_plot.clicked.connect(self._plot)
        ctrl.add(self._btn_plot)
        ctrl.stretch()

        # ── Live reactivity ──────────────────────────────────────────────
        # All visual controls should re-render the plot immediately when
        # changed.  ``_auto_replot`` no-ops silently until data is loaded,
        # so wiring these here is safe even on a freshly-opened tab.
        self._cmb_cell.currentTextChanged.connect(self._auto_replot)
        self._chk_excl_ref.toggled.connect(self._auto_replot)
        self._rb_cart.toggled.connect(self._auto_replot)
        self._rb_polar.toggled.connect(self._auto_replot)
        self._col_cell.color_changed.connect(self._auto_replot)
        self._spin_lw.valueChanged.connect(self._auto_replot)
        self._chk_fill.toggled.connect(self._auto_replot)

        right = QWidget(); right.setStyleSheet("background:#0A1018;")
        rl = QVBoxLayout(right); rl.setContentsMargins(8, 8, 8, 8)
        self._canvas = _MplCanvas(figsize=(5.5, 4.5))
        rl.addWidget(self._canvas)
        splitter.addWidget(ctrl)
        splitter.addWidget(right)
        splitter.setSizes([400, 900])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

    def refresh_data(self):
        self._populate_cells()

    def _populate_cells(self):
        excl  = self._chk_excl_ref.isChecked()
        cells = self._store.cell_names_fixed(exclude_refs=excl)
        cur   = self._cmb_cell.currentText()
        self._cmb_cell.clear()
        self._cmb_cell.addItems(cells)
        if cur in cells:
            self._cmb_cell.setCurrentText(cur)

    def _get_profile(self, name: str) -> np.ndarray:
        # Source-of-truth: Angle_vs_Avg_Intensity.csv — no client-side math.
        w = self._store.profile(self._store.angle_df, name)
        return np.nan_to_num(w, nan=0.0, posinf=0.0, neginf=0.0)

    def _auto_replot(self, *_args):
        """Silent live-replot for reactive controls (plot type, colour,
        line-width, fill, cell selector, hide-reference toggle).

        Differs from :meth:`_plot` in two ways:
          • it never raises a QMessageBox — if data is missing, it just
            no-ops, so toggling controls before loading data is harmless;
          • it never re-runs heavy I/O — only redraws the current cell
            with the current style options on the existing canvas.
        """
        cell = self._cmb_cell.currentText()
        if not cell or self._store.angle_df is None:
            return  # nothing to draw yet — silently skip
        try:
            angles = self._store.angles_fixed()
            w_cell = self._get_profile(cell)
        except Exception:
            return
        if len(angles) != len(w_cell):
            return
        try:
            self._draw(angles, w_cell, cell)
        except Exception:
            # Never let a transient draw failure bubble up to a UI signal.
            pass

    def _plot(self):
        cell = self._cmb_cell.currentText()
        if not cell:
            QMessageBox.information(self, "No cell", "Select a cell first."); return
        if self._store.angle_df is None:
            QMessageBox.warning(self, "No data",
                "Load a folder containing Angle_vs_Avg_Intensity.csv."); return
        angles = self._store.angles_fixed()
        w_cell = self._get_profile(cell)
        if len(angles) != len(w_cell):
            QMessageBox.critical(self, "Dimension mismatch",
                f"angles: {len(angles)}, profile: {len(w_cell)}."); return

        self._draw(angles, w_cell, cell)

    def _draw(self, angles, w_cell, cell_name, fig=None):
        use_polar = self._rb_polar.isChecked()
        save_mode = fig is not None
        if not save_mode:
            fig = self._canvas.fig
        fig.clear(); fig.patch.set_facecolor('white')

        if use_polar:
            ax = fig.add_subplot(111, projection='polar')
            ang_r = np.deg2rad(np.append(angles, angles[0]))
            wc    = np.append(w_cell, w_cell[0])
            ax.plot(ang_r, wc, color=self._col_cell.color(),
                    lw=self._spin_lw.value(), label=cell_name[-30:])
            if self._chk_fill.isChecked():
                ax.fill(ang_r, wc, color=self._col_cell.color(), alpha=0.15)
            ax.set_theta_zero_location("E")
            ax.set_theta_direction(-1)
        else:
            ax = fig.add_subplot(111)
            ax.set_facecolor('white')
            ax.plot(angles, w_cell, color=self._col_cell.color(),
                    lw=self._spin_lw.value(), label=cell_name[-40:])
            if self._chk_fill.isChecked():
                ax.fill_between(angles, w_cell,
                                color=self._col_cell.color(), alpha=0.12)
            ax.set_xlabel("Angle (°)", fontsize=7)
            ax.set_ylabel("Avg intensity", fontsize=7)
            ax.set_xlim(0, 360)
            ax.xaxis.set_minor_locator(AutoMinorLocator())
            ax.grid(True, lw=0.2, alpha=0.3)

        ax.legend(fontsize=6, loc='upper right')
        ax.tick_params(labelsize=6)
        ax.set_title(cell_name[-60:], fontsize=7)
        fig.tight_layout(pad=0.5)
        if not save_mode:
            self._canvas.canvas.draw_idle()
            self._canvas.show_plot()

    def _save(self):
        cell = self._cmb_cell.currentText()
        if not cell or self._store.angle_df is None:
            return
        folder = self._store.folder or os.path.expanduser("~")
        dpi    = self._spin_dpi.value()
        safe   = re.sub(r'[^\w\-_.]', '_', cell)[:50]
        stem   = f"Fixed_Angle_Profile_{safe}"
        angles = self._store.angles_fixed()
        w_cell = self._get_profile(cell)
        fig_s = Figure(figsize=(4.5, 3.5), dpi=dpi, facecolor='white')
        self._draw(angles, w_cell, cell, fig=fig_s)
        for ext in ("pdf", "png"):
            fig_s.savefig(os.path.join(folder, f"{stem}.{ext}"),
                          dpi=dpi, bbox_inches='tight', format=ext)
        import matplotlib.pyplot as _plt; _plt.close(fig_s)
        self.log_msg.emit(f"  💾 {stem}.pdf + .png → {folder}", "#00C9A7")


# ══════════════════════════════════════════════════════════════
#  FIXED TAB 2 — R1 vs R2 KDE DENSITY
# ══════════════════════════════════════════════════════════════

class _FixedKdeDensity(QWidget):
    """KDE density contour of R1 vs R2 with quadrant statistics."""
    log_msg = pyqtSignal(str, str)

    def __init__(self, store: DataStore):
        super().__init__()
        self._store = store
        self._kde_w = None
        self._Xg = self._Yg = self._Z = None
        self._R1 = self._R2 = None
        self._xcol = self._ycol = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        splitter.setStyleSheet("QSplitter::handle{background:#1A2A3A;}"
                                "QSplitter::handle:hover{background:#00C9A7;}")
        outer.addWidget(splitter)
        ctrl = _ScrollCtrl()

        # ── Source (auto-detected — no user pick) ─────────────
        # Priority:
        #   1.  Polarity_Summary_normalized.csv      → R1_percent   / R2_percent
        #   2.  Polarity_Summary_1st_Normalization.csv → R_1st_norm_percent
        #                                              / R2_1st_norm_percent
        grp_src = QGroupBox("DATA SOURCE  (auto-detected)")
        gl = QVBoxLayout(grp_src); gl.setSpacing(4)
        self._lbl_src_file = QLabel("—")
        self._lbl_src_file.setStyleSheet(
            "color:#E2EAF0;font-family:'Consolas','Menlo','DejaVu Sans Mono',"
            "monospace;font-size:11px;font-weight:600;background:transparent;")
        self._lbl_src_file.setWordWrap(True)
        self._lbl_src_cols = QLabel("—")
        self._lbl_src_cols.setStyleSheet(
            "color:#7090A8;font-size:10px;background:transparent;font-style:italic;")
        self._lbl_src_cols.setWordWrap(True)
        self._lbl_src_n = QLabel("Cells detected: —")
        self._lbl_src_n.setStyleSheet(
            "color:#8AAABF;font-size:11px;background:transparent;")
        gl.addWidget(self._lbl_src_file)
        gl.addWidget(self._lbl_src_cols)
        gl.addWidget(self._lbl_src_n)
        ctrl.add(grp_src)

        # ── Cell-count gate banner (Bi-polar Density requires ≥50) ──
        self._lbl_gate = QLabel()
        self._lbl_gate.setWordWrap(True)
        self._lbl_gate.setStyleSheet(
            "color:#F0A500;background:rgba(240,165,0,0.10);"
            "border:1px solid rgba(240,165,0,0.45);border-radius:6px;"
            "padding:6px 8px;font-size:11px;")
        self._lbl_gate.setVisible(False)
        ctrl.add(self._lbl_gate)

        # ── Axis limits ────────────────────────────────────────
        grp_ax = QGroupBox("AXIS LIMITS")
        ga = QGridLayout(grp_ax); ga.setSpacing(5)
        self._xmin = _spin(0, 500, 0,   5)
        self._xmax = _spin(0, 500, 120, 5)
        self._ymin = _spin(0, 500, 0,   5)
        self._ymax = _spin(0, 500, 120, 5)
        for i, (lbl, sp) in enumerate([("X min", self._xmin),
                                        ("X max", self._xmax),
                                        ("Y min", self._ymin),
                                        ("Y max", self._ymax)]):
            ga.addWidget(_field(lbl), i // 2, (i % 2) * 2)
            ga.addWidget(sp,          i // 2, (i % 2) * 2 + 1)
        ctrl.add(grp_ax)

        # ── Quadrant thresholds ────────────────────────────────
        grp_q = QGroupBox("QUADRANT THRESHOLDS")
        gq = QGridLayout(grp_q); gq.setSpacing(5)
        self._r1_thr = _spin(0, 500, 20, 5)
        self._r2_thr = _spin(0, 500, 30, 5)
        gq.addWidget(_field("R1 threshold:"), 0, 0); gq.addWidget(self._r1_thr, 0, 1)
        gq.addWidget(_field("R2 threshold:"), 1, 0); gq.addWidget(self._r2_thr, 1, 1)
        self._chk_show_q  = QCheckBox("Show quadrant % labels")
        self._chk_show_q.setChecked(True)
        self._chk_qlines  = QCheckBox("Show quadrant lines")
        self._chk_qlines.setChecked(True)
        gq.addWidget(self._chk_show_q,  2, 0, 1, 2)
        gq.addWidget(self._chk_qlines,  3, 0, 1, 2)
        ctrl.add(grp_q)

        # ── KDE settings ───────────────────────────────────────
        grp_kde = QGroupBox("KDE SETTINGS")
        gk = QGridLayout(grp_kde); gk.setSpacing(5)
        self._cmb_cmap = QComboBox()
        _polish_combo(self._cmb_cmap)
        self._cmb_cmap.addItems(["jet","viridis","plasma","inferno",
                                   "hot","cool","Blues","Greens","RdYlBu_r"])
        self._cmb_cmap.setFixedWidth(200)
        gk.addWidget(_field("Colormap:"), 0, 0); gk.addWidget(self._cmb_cmap, 0, 1)
        self._spin_levels = _ispin(4, 64, 16, 60)
        gk.addWidget(_field("N levels:"), 1, 0); gk.addWidget(self._spin_levels, 1, 1)
        self._spin_grid = _ispin(50, 1000, 300, 70)
        gk.addWidget(_field("Grid N:"), 2, 0); gk.addWidget(self._spin_grid, 2, 1)
        self._cmb_bw = QComboBox()
        _polish_combo(self._cmb_bw)
        self._cmb_bw.addItems(["scott","silverman","0.1","0.2","0.5","1.0"])
        self._cmb_bw.setFixedWidth(140)
        gk.addWidget(_field("Bandwidth:"), 3, 0); gk.addWidget(self._cmb_bw, 3, 1)
        self._chk_log   = QCheckBox("Log-spaced levels")
        self._chk_diag  = QCheckBox("Draw diagonal (y=x)")
        self._chk_equal = QCheckBox("Equal aspect ratio")
        self._chk_equal.setChecked(True)
        for chk in (self._chk_log, self._chk_diag, self._chk_equal):
            gk.addWidget(chk, gk.rowCount(), 0, 1, 2)
        ctrl.add(grp_kde)

        # ── Save ───────────────────────────────────────────────
        grp_save = QGroupBox("SAVE")
        gs = QGridLayout(grp_save); gs.setSpacing(5)
        self._spin_dpi = _ispin(72, 1200, 300, 70)
        gs.addWidget(_field("DPI:"), 0, 0); gs.addWidget(self._spin_dpi, 0, 1)
        self._entry_stem = QLineEdit("Density_Contour_R1_vs_R2")
        gs.addWidget(_field("Filename:"), 1, 0); gs.addWidget(self._entry_stem, 1, 1)
        btn_save = _SecBtn("💾  Save PDF + PNG")
        btn_save.clicked.connect(self._save)
        gs.addWidget(btn_save, 2, 0, 1, 2)
        ctrl.add(grp_save)

        self._btn_plot = _PriBtn("📊  Generate Density Plot")
        self._btn_plot.clicked.connect(self._plot)
        ctrl.add(self._btn_plot)
        ctrl.stretch()

        right = QWidget(); right.setStyleSheet("background:#0F1923;")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self._canvas = _MplCanvas(figsize=(5.5, 5.0))
        rl.addWidget(self._canvas)
        splitter.addWidget(ctrl)
        splitter.addWidget(right)
        splitter.setSizes([400, 900])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

    MIN_CELLS = 50   # Bi-polar Density gate

    def refresh_data(self):
        """Auto-detect source, populate the info card, gate the plot button."""
        info = self._store.bipolar_source()
        if info is None:
            self._lbl_src_file.setText("(no compatible CSV found)")
            self._lbl_src_cols.setText(
                "Expected: Polarity_Summary_normalized.csv  or  "
                "Polarity_Summary_1st_Normalization.csv")
            self._lbl_src_n.setText("Cells detected: 0")
            self._lbl_gate.setText(
                "⚠  No usable polarity-summary CSV in this folder. "
                "Run Polarity Calculation first.")
            self._lbl_gate.setVisible(True)
            self._btn_plot.setEnabled(False)
            self._canvas.reset_placeholder(
                "Bi-polar Density needs Polarity_Summary_normalized.csv\n"
                "or Polarity_Summary_1st_Normalization.csv to be present.")
            return

        n = int(info["n_real"])
        self._lbl_src_file.setText(info["fname"])
        self._lbl_src_cols.setText(f"X = {info['xcol']}     Y = {info['ycol']}")
        self._lbl_src_n.setText(f"Cells detected: {n}  (excluding references)")

        if n < self.MIN_CELLS:
            self._lbl_gate.setText(
                f"Bi-polar Density needs at least {self.MIN_CELLS} cells for a "
                f"reliable KDE.\nCurrently {n} cell(s) detected — process more "
                f"data in the Polarity panel and reload.")
            self._lbl_gate.setVisible(True)
            self._btn_plot.setEnabled(False)
            self._canvas.reset_placeholder(
                f"Bi-polar Density requires ≥ {self.MIN_CELLS} cells.\n"
                f"Currently detected: {n}")
        else:
            self._lbl_gate.setVisible(False)
            self._btn_plot.setEnabled(True)

    def _get_xy(self):
        info = self._store.bipolar_source()
        if info is None:
            raise ValueError("No compatible polarity-summary CSV is loaded.")
        df    = info["df"]
        xcol  = info["xcol"]
        ycol  = info["ycol"]

        # Always exclude reference rows for KDE — they distort the density.
        if "Is_Reference" in df.columns:
            try:
                df = df[~df["Is_Reference"].astype(bool)]
            except Exception:
                df = df[df["Is_Reference"].astype(str).str.lower()
                        .isin(("false","0","0.0","nan",""))]
        elif "File_Name" in df.columns:
            df = df[~df["File_Name"].astype(str).str.upper()
                    .str.startswith("REFERENCE_")]

        if xcol not in df.columns or ycol not in df.columns:
            raise ValueError(f"Columns not found: {xcol}, {ycol}")
        sub = df[[xcol, ycol]].dropna()
        if len(sub) < self.MIN_CELLS:
            raise ValueError(
                f"Only {len(sub)} valid rows — need at least {self.MIN_CELLS} for KDE.")
        return sub[xcol].to_numpy(), sub[ycol].to_numpy(), xcol, ycol

    def _plot(self):
        try:
            R1, R2, xcol, ycol = self._get_xy()
        except Exception as e:
            QMessageBox.warning(self, "Data error", str(e)); return

        bw_txt = self._cmb_bw.currentText()
        try:    bw = float(bw_txt)
        except: bw = bw_txt

        self._btn_plot.setEnabled(False)
        self._btn_plot.setText("Computing KDE …")
        self._R1 = R1; self._R2 = R2
        self._xcol = xcol; self._ycol = ycol

        self._kde_w = KdeWorker(R1, R2, self._spin_grid.value(), bw)
        self._kde_w.done.connect(self._on_kde_done)
        self._kde_w.error.connect(self._on_kde_err)
        self._kde_w.start()

    def _on_kde_done(self, Xg, Yg, Z, info):
        self._Xg = Xg; self._Yg = Yg; self._Z = Z
        self._btn_plot.setEnabled(True)
        self._btn_plot.setText("📊  Generate Density Plot")
        self._draw(Xg, Yg, Z, info)

    def _on_kde_err(self, msg):
        self._btn_plot.setEnabled(True)
        self._btn_plot.setText("📊  Generate Density Plot")
        QMessageBox.critical(self, "KDE error", msg[:500])

    def _draw(self, Xg, Yg, Z, info, fig=None, dpi=None):
        from matplotlib.colors import Normalize, LogNorm

        R1 = self._R1; R2 = self._R2
        xcol = self._xcol; ycol = self._ycol
        r1t  = self._r1_thr.value(); r2t  = self._r2_thr.value()
        xmin = self._xmin.value();   xmax = self._xmax.value()
        ymin = self._ymin.value();   ymax = self._ymax.value()
        cmap = self._cmb_cmap.currentText()
        nlev = self._spin_levels.value()
        log  = self._chk_log.isChecked()

        vmin, vmax = info["vmin"], info["vmax"]
        if log:
            norm   = LogNorm(vmin=max(vmin, 1e-20), vmax=vmax)
            levels = np.logspace(np.log10(max(vmin, 1e-20)),
                                  np.log10(vmax), nlev)
        else:
            norm   = Normalize(vmin=vmin, vmax=vmax)
            levels = np.linspace(vmin, vmax, nlev)

        save_mode = fig is not None
        if not save_mode:
            fig = self._canvas.fig

        fig.clear(); fig.patch.set_facecolor('white')
        ax = fig.add_subplot(111)
        ax.set_facecolor('white')

        base_lw = 0.5
        lw = np.full(len(levels), base_lw)
        lw[-2:] = base_lw + 0.3

        ax.contour(Xg, Yg, Z, levels=levels, cmap=cmap, norm=norm, linewidths=lw)

        if self._chk_diag.isChecked():
            ax.plot([xmin, xmax], [ymin, ymax], 'k-', lw=0.6, alpha=0.6)

        if self._chk_qlines.isChecked():
            ax.axvline(r1t, color='black', lw=0.5, ls=':', zorder=10)
            ax.axhline(r2t, color='black', lw=0.5, ls=':', zorder=10)

        if self._chk_show_q.isChecked():
            n  = len(R1)
            bl = (R1 <= r1t) & (R2 <= r2t)
            br = (R1 >  r1t) & (R2 <= r2t)
            tl = (R1 <= r1t) & (R2 >  r2t)
            tr = (R1 >  r1t) & (R2 >  r2t)
            tp = dict(fontsize=5, ha='center', va='center',
                      bbox=dict(boxstyle='round,pad=0.2', fc='white',
                                ec='none', alpha=0.85))
            mid = lambda lo, hi: (lo + hi) / 2
            ax.text(mid(xmin, r1t), mid(ymin, r2t), f"{bl.sum()/n*100:.1f}%", **tp)
            ax.text(mid(r1t,  xmax), mid(ymin, r2t), f"{br.sum()/n*100:.1f}%", **tp)
            ax.text(mid(xmin, r1t), mid(r2t,  ymax), f"{tl.sum()/n*100:.1f}%", **tp)
            ax.text(mid(r1t,  xmax), mid(r2t,  ymax), f"{tr.sum()/n*100:.1f}%", **tp)

        ax.set_xlim(xmin, xmax); ax.set_ylim(ymin, ymax)
        ax.set_xlabel(xcol, fontsize=7); ax.set_ylabel(ycol, fontsize=7)
        ax.tick_params(labelsize=6)
        ax.grid(True, which='major', ls='-',  lw=0.2, alpha=0.3, color='gray')
        ax.grid(True, which='minor', ls=':', lw=0.12, alpha=0.2, color='gray')
        ax.xaxis.set_minor_locator(AutoMinorLocator())
        ax.yaxis.set_minor_locator(AutoMinorLocator())
        if self._chk_equal.isChecked():
            ax.set_aspect('equal', adjustable='box')
        ax.set_title(f"KDE Density  (n={len(R1)})", fontsize=7)
        fig.tight_layout(pad=0.5)

        if not save_mode:
            self._canvas.canvas.draw_idle()
            self._canvas.show_plot()

    def _save(self):
        if self._Xg is None:
            QMessageBox.information(self, "Not ready", "Generate the plot first."); return
        folder = self._store.folder or os.path.expanduser("~")
        stem   = self._entry_stem.text().strip() or "Density_Contour"
        dpi    = self._spin_dpi.value()
        fig_s  = Figure(figsize=(3.5, 3.5), dpi=dpi, facecolor='white')
        self._draw(self._Xg, self._Yg, self._Z,
                   {"vmin": float(self._Z.min()), "vmax": float(self._Z.max())},
                   fig=fig_s, dpi=dpi)
        for ext in ("pdf", "png"):
            fig_s.savefig(os.path.join(folder, f"{stem}.{ext}"),
                          dpi=dpi, bbox_inches='tight', format=ext)
        import matplotlib.pyplot as _plt; _plt.close(fig_s)
        self.log_msg.emit(f"  💾 {stem}.pdf + .png → {folder}", "#00C9A7")


# ══════════════════════════════════════════════════════════════
#  LIVE TAB 1 — ANGLE PROFILE BY TIMEPOINT
#  Source: Step1_Angle_vs_Avg_Intensity_1st_Norm.csv
# ══════════════════════════════════════════════════════════════

class _LiveAngleProfile(QWidget):
    """
    Live‑cell angle profile.
    Columns in Step1_Angle_vs_Avg_Intensity_1st_Norm.csv are cell+timepoint names.
    User selects one or more timepoints; all cell columns matching that timepoint
    are overlaid on a single cartesian plot (angle 0–360°).
    """
    log_msg = pyqtSignal(str, str)

    _PALETTE = [
        "#00C9A7","#FF6B6B","#F0A500","#0088FF","#A78BFA",
        "#34D399","#FB923C","#38BDF8","#F472B6","#A3E635",
    ]

    def __init__(self, store: DataStore):
        super().__init__()
        self._store = store

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        splitter.setStyleSheet("QSplitter::handle{background:#1A2A3A;}"
                                "QSplitter::handle:hover{background:#00C9A7;}")
        outer.addWidget(splitter)
        ctrl = _ScrollCtrl()

        # ── Info ───────────────────────────────────────────────
        grp_info = QGroupBox("DATA INFO")
        gi = QVBoxLayout(grp_info); gi.setSpacing(4)
        self._lbl_info = QLabel("No data loaded.")
        self._lbl_info.setStyleSheet(
            "color:#607080;font-size:11px;background:transparent;")
        self._lbl_info.setWordWrap(True)
        gi.addWidget(self._lbl_info)
        ctrl.add(grp_info)

        # ── Timepoint selector ─────────────────────────────────
        grp_tp = QGroupBox("TIMEPOINT SELECTION")
        gtp = QVBoxLayout(grp_tp); gtp.setSpacing(5)
        gtp.addWidget(_field("Select timepoint:"))
        self._cmb_tp = QComboBox(); self._cmb_tp.setFixedWidth(200)
        _polish_combo(self._cmb_tp)
        gtp.addWidget(self._cmb_tp)
        gtp.addWidget(_hint("Each timepoint column is one cell acquisition.\n"
                            "All columns matching the selected timepoint\n"
                            "will be overlaid on the plot."))
        ctrl.add(grp_tp)

        # ── Column / cell filter ───────────────────────────────
        grp_col = QGroupBox("COLUMN SELECTOR")
        gcol = QVBoxLayout(grp_col); gcol.setSpacing(5)
        gcol.addWidget(_field("Or select a specific column:"))
        self._cmb_col = QComboBox(); self._cmb_col.setFixedWidth(280)
        _polish_combo(self._cmb_col)
        gcol.addWidget(self._cmb_col)
        self._chk_use_tp = QCheckBox("Use timepoint (all matching columns)")
        self._chk_use_tp.setChecked(True)
        gcol.addWidget(self._chk_use_tp)
        ctrl.add(grp_col)

        self._cmb_tp.currentIndexChanged.connect(self._on_tp_changed)

        # ── Y axis ─────────────────────────────────────────────
        grp_y = QGroupBox("Y AXIS")
        gy = QVBoxLayout(grp_y); gy.setSpacing(4)
        self._rb_raw_y  = QRadioButton("Raw (1st normalisation)")
        self._rb_norm_y = QRadioButton("Further normalised (÷ cell max)")
        self._rb_raw_y.setChecked(True)
        gy.addWidget(self._rb_raw_y); gy.addWidget(self._rb_norm_y)
        ctrl.add(grp_y)

        # ── Style ──────────────────────────────────────────────
        grp_st = QGroupBox("STYLE")
        gs = QGridLayout(grp_st); gs.setSpacing(5)
        gs.addWidget(_field("Line width:"), 0, 0)
        self._spin_lw = _spin(0.3, 5.0, 1.2, 0.1, 1, 70)
        gs.addWidget(self._spin_lw, 0, 1)
        self._chk_fill = QCheckBox("Fill area under curves")
        self._chk_legend = QCheckBox("Show legend")
        self._chk_legend.setChecked(True)
        self._chk_grid = QCheckBox("Show grid")
        self._chk_grid.setChecked(True)
        for chk in (self._chk_fill, self._chk_legend, self._chk_grid):
            gs.addWidget(chk, gs.rowCount(), 0, 1, 2)
        ctrl.add(grp_st)

        # ── Save ───────────────────────────────────────────────
        grp_sv = QGroupBox("SAVE")
        gsv = QGridLayout(grp_sv); gsv.setSpacing(5)
        self._spin_dpi = _ispin(72, 1200, 300, 70)
        gsv.addWidget(_field("DPI:"), 0, 0); gsv.addWidget(self._spin_dpi, 0, 1)
        btn_sv = _SecBtn("💾  Save PDF + PNG")
        btn_sv.clicked.connect(self._save)
        gsv.addWidget(btn_sv, 1, 0, 1, 2)
        ctrl.add(grp_sv)

        self._btn_plot = _PriBtn("📈  Plot Angle Profile")
        self._btn_plot.clicked.connect(self._plot)
        ctrl.add(self._btn_plot)
        ctrl.stretch()

        right = QWidget(); right.setStyleSheet("background:#0A1018;")
        rl = QVBoxLayout(right); rl.setContentsMargins(8, 8, 8, 8)
        self._canvas = _MplCanvas(figsize=(5.5, 4.5))
        rl.addWidget(self._canvas)
        splitter.addWidget(ctrl)
        splitter.addWidget(right)
        splitter.setSizes([400, 900])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

    def refresh_data(self):
        df = self._store.step1_angle_df
        if df is None:
            self._lbl_info.setText(
                "Step1_Angle_vs_Avg_Intensity_1st_Norm.csv not found.\n"
                "Run Live Cell Polarity Calculation first.")
            return
        tps   = self._store.extract_timepoints(df)
        ncols = len(df.columns)
        nang  = len(df)
        self._lbl_info.setText(
            f"Loaded: {ncols} columns × {nang} angles\n"
            f"Timepoints detected: {len(tps)}")

        cur_tp = self._cmb_tp.currentText()
        self._cmb_tp.clear()
        self._cmb_tp.addItems(tps if tps else ["(no timepoints detected)"])
        if cur_tp in tps:
            self._cmb_tp.setCurrentText(cur_tp)

        # All columns
        cur_col = self._cmb_col.currentText()
        self._cmb_col.clear()
        self._cmb_col.addItems(list(df.columns))
        if cur_col in df.columns:
            self._cmb_col.setCurrentText(cur_col)

        # If no timepoints are detected, "Use timepoint" mode cannot work —
        # auto-fall-back to single-column mode so the Plot button still works.
        if not tps:
            self._chk_use_tp.setChecked(False)
            self._chk_use_tp.setEnabled(False)
            self._chk_use_tp.setToolTip(
                "No T##### tokens were found in any column name.\n"
                "Falling back to single-column plotting.")
        else:
            self._chk_use_tp.setEnabled(True)
            self._chk_use_tp.setToolTip("")

    def _on_tp_changed(self):
        """Update the single-column combobox to the first match of selected TP."""
        df = self._store.step1_angle_df
        if df is None: return
        tp = self._cmb_tp.currentText()
        matching = self._store.cols_for_timepoint(df, tp)
        if matching:
            self._cmb_col.setCurrentText(matching[0])

    def _get_series(self) -> List[Tuple[str, np.ndarray, str]]:
        """Return list of (label, profile, color) to plot."""
        df = self._store.step1_angle_df
        if df is None:
            return []
        if self._chk_use_tp.isChecked():
            tp   = self._cmb_tp.currentText()
            cols = self._store.cols_for_timepoint(df, tp)
        else:
            cols = [self._cmb_col.currentText()]

        series = []
        for i, col in enumerate(cols):
            if col not in df.columns:
                continue
            w = df[col].fillna(0).to_numpy(dtype=float)
            w = np.nan_to_num(w, nan=0.0, posinf=0.0, neginf=0.0)
            if self._rb_norm_y.isChecked() and w.max() > 0:
                w = w / w.max()
            color = self._PALETTE[i % len(self._PALETTE)]
            series.append((col, w, color))
        return series

    def _plot(self):
        df = self._store.step1_angle_df
        if df is None:
            QMessageBox.warning(self, "No data",
                "Load a folder containing Step1_Angle_vs_Avg_Intensity_1st_Norm.csv."); return
        series = self._get_series()
        if not series:
            if self._chk_use_tp.isChecked():
                msg = ("No columns match the selected timepoint "
                       f"'{self._cmb_tp.currentText()}'.\n\n"
                       "Tip: uncheck 'Use timepoint (all matching columns)' "
                       "and pick a column from the dropdown above.")
            else:
                msg = ("The selected column was not found in the loaded CSV.\n"
                       "Try re-loading the folder or pick another column.")
            QMessageBox.information(self, "No columns", msg); return
        angles = self._store.angles_live()
        self._draw(angles, series)

    def _draw(self, angles, series, fig=None):
        save_mode = fig is not None
        if not save_mode:
            fig = self._canvas.fig
        fig.clear(); fig.patch.set_facecolor('white')
        ax = fig.add_subplot(111)
        ax.set_facecolor('white')

        for label, w, color in series:
            if len(angles) != len(w):
                continue
            ax.plot(angles, w, color=color, lw=self._spin_lw.value(),
                    label=label[-45:])
            if self._chk_fill.isChecked():
                ax.fill_between(angles, w, color=color, alpha=0.10)

        ax.set_xlabel("Angle (°)", fontsize=7)
        ylabel = ("Normalised avg intensity" if self._rb_norm_y.isChecked()
                  else "Avg intensity (1st norm)")
        ax.set_ylabel(ylabel, fontsize=7)
        ax.set_xlim(0, 360)
        ax.xaxis.set_minor_locator(AutoMinorLocator())
        ax.tick_params(labelsize=6)
        if self._chk_grid.isChecked():
            ax.grid(True, lw=0.2, alpha=0.3)
        tp_lbl = self._cmb_tp.currentText()
        n_shown = len(series)
        ax.set_title(f"Live Angle Profile  |  TP: {tp_lbl}  |  n={n_shown} column(s)",
                     fontsize=7)
        if self._chk_legend.isChecked() and n_shown <= 20:
            ax.legend(fontsize=5, loc='upper right',
                      framealpha=0.7, ncol=max(1, n_shown // 6))
        fig.tight_layout(pad=0.5)
        if not save_mode:
            self._canvas.canvas.draw_idle()
            self._canvas.show_plot()

    def _save(self):
        df = self._store.step1_angle_df
        if df is None: return
        series  = self._get_series()
        if not series: return
        folder  = self._store.folder or os.path.expanduser("~")
        dpi     = self._spin_dpi.value()
        tp_safe = re.sub(r'[^\w\-_.]', '_', self._cmb_tp.currentText())[:30]
        stem    = f"Live_Angle_Profile_{tp_safe}"
        angles  = self._store.angles_live()
        fig_s   = Figure(figsize=(5.5, 4.0), dpi=dpi, facecolor='white')
        self._draw(angles, series, fig=fig_s)
        for ext in ("pdf", "png"):
            fig_s.savefig(os.path.join(folder, f"{stem}.{ext}"),
                          dpi=dpi, bbox_inches='tight', format=ext)
        import matplotlib.pyplot as _plt; _plt.close(fig_s)
        self.log_msg.emit(f"  💾 {stem}.pdf + .png → {folder}", "#00C9A7")


# ══════════════════════════════════════════════════════════════
#  LIVE TAB 2 — HEMISPHERE L / R ANGULAR PROFILES
#  Sources: Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv
#           Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv
#  Columns = cell+timepoint names, Rows = angles 0–180
# ══════════════════════════════════════════════════════════════

class _LiveHemiLR(QWidget):
    """
    Two side‑by‑side hemisphere score profiles:
      LEFT panel  : Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv
      RIGHT panel : Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv
    X‑axis: angle 0–180°,  Y‑axis: hemisphere score (intensity)
    User selects a timepoint or specific column; both panels sync.
    """
    log_msg = pyqtSignal(str, str)

    _PALETTE = [
        "#00C9A7","#FF6B6B","#F0A500","#0088FF","#A78BFA",
        "#34D399","#FB923C","#38BDF8","#F472B6","#A3E635",
    ]

    def __init__(self, store: DataStore):
        super().__init__()
        self._store = store

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        splitter.setStyleSheet("QSplitter::handle{background:#1A2A3A;}"
                                "QSplitter::handle:hover{background:#00C9A7;}")
        outer.addWidget(splitter)
        ctrl = _ScrollCtrl()

        # ── Info ───────────────────────────────────────────────
        grp_info = QGroupBox("DATA INFO")
        gi = QVBoxLayout(grp_info); gi.setSpacing(4)
        self._lbl_info = QLabel("No data loaded.")
        self._lbl_info.setStyleSheet(
            "color:#607080;font-size:11px;background:transparent;")
        self._lbl_info.setWordWrap(True)
        gi.addWidget(self._lbl_info)
        ctrl.add(grp_info)

        # ── Selection mode ─────────────────────────────────────
        grp_mode = QGroupBox("SELECTION MODE")
        gm = QVBoxLayout(grp_mode); gm.setSpacing(5)
        self._rb_by_tp  = QRadioButton("By Timepoint  (overlay all matching columns)")
        self._rb_by_col = QRadioButton("By specific column name")
        self._rb_by_tp.setChecked(True)
        gm.addWidget(self._rb_by_tp)
        gm.addWidget(self._rb_by_col)

        gm.addWidget(_field("Timepoint:"))
        self._cmb_tp = QComboBox(); self._cmb_tp.setFixedWidth(160)
        _polish_combo(self._cmb_tp)
        gm.addWidget(self._cmb_tp)

        gm.addWidget(_field("Specific column:"))
        self._cmb_col = QComboBox(); self._cmb_col.setFixedWidth(280)
        _polish_combo(self._cmb_col)
        gm.addWidget(self._cmb_col)
        ctrl.add(grp_mode)

        self._cmb_tp.currentIndexChanged.connect(self._on_tp_changed)

        # ── Y axis ─────────────────────────────────────────────
        grp_y = QGroupBox("Y AXIS")
        gy = QGridLayout(grp_y); gy.setSpacing(5)
        self._chk_norm_y = QCheckBox("Normalise (÷ column max)")
        gy.addWidget(self._chk_norm_y, 0, 0, 1, 2)
        self._chk_auto_y = QCheckBox("Auto Y range")
        self._chk_auto_y.setChecked(True)
        gy.addWidget(self._chk_auto_y, 1, 0, 1, 2)
        gy.addWidget(_field("Y min:"), 2, 0)
        self._ymin = _spin(-1e6, 1e6, 0, 10, 1, 80)
        gy.addWidget(self._ymin, 2, 1)
        gy.addWidget(_field("Y max:"), 3, 0)
        self._ymax = _spin(-1e6, 1e6, 100, 10, 1, 80)
        gy.addWidget(self._ymax, 3, 1)
        ctrl.add(grp_y)

        # ── Style ──────────────────────────────────────────────
        grp_st = QGroupBox("STYLE")
        gs = QGridLayout(grp_st); gs.setSpacing(5)
        gs.addWidget(_field("Line width:"), 0, 0)
        self._spin_lw = _spin(0.3, 5.0, 1.2, 0.1, 1, 70)
        gs.addWidget(self._spin_lw, 0, 1)
        gs.addWidget(_field("Alpha:"), 1, 0)
        self._spin_alpha = _spin(0.1, 1.0, 0.85, 0.05, 2, 70)
        gs.addWidget(self._spin_alpha, 1, 1)
        self._chk_fill    = QCheckBox("Fill area under curves")
        self._chk_legend  = QCheckBox("Show legend")
        self._chk_legend.setChecked(True)
        self._chk_grid    = QCheckBox("Show grid")
        self._chk_grid.setChecked(True)
        self._chk_markers = QCheckBox("Show data markers")
        for chk in (self._chk_fill, self._chk_legend,
                     self._chk_grid, self._chk_markers):
            gs.addWidget(chk, gs.rowCount(), 0, 1, 2)
        ctrl.add(grp_st)

        # ── Save ───────────────────────────────────────────────
        grp_sv = QGroupBox("SAVE")
        gsv = QGridLayout(grp_sv); gsv.setSpacing(5)
        self._spin_dpi = _ispin(72, 1200, 300, 70)
        gsv.addWidget(_field("DPI:"), 0, 0); gsv.addWidget(self._spin_dpi, 0, 1)
        btn_sv = _SecBtn("💾  Save PDF + PNG")
        btn_sv.clicked.connect(self._save)
        gsv.addWidget(btn_sv, 1, 0, 1, 2)
        ctrl.add(grp_sv)

        self._btn_plot = _PriBtn("⬡  Plot Hemisphere L / R")
        self._btn_plot.clicked.connect(self._plot)
        ctrl.add(self._btn_plot)
        ctrl.stretch()

        # ── Right: two canvases side by side ──────────────────
        right = QWidget(); right.setStyleSheet("background:#0A1018;")
        rl = QVBoxLayout(right); rl.setContentsMargins(4, 4, 4, 4)

        # Title bar
        title_bar = QHBoxLayout(); title_bar.setSpacing(0)
        for txt, col in [("◀  LEFT HEMISPHERE", "#00C9A7"),
                          ("RIGHT HEMISPHERE  ▶", "#FF6B6B")]:
            lbl = QLabel(txt)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(
                f"color:{col};font-size:10px;font-weight:700;"
                f"letter-spacing:1.5px;background:transparent;padding:4px 0;")
            title_bar.addWidget(lbl, 1)
        rl.addLayout(title_bar)

        canvas_row = QHBoxLayout(); canvas_row.setSpacing(4)
        self._canvas_L = _MplCanvas(figsize=(4.5, 4.0))
        self._canvas_R = _MplCanvas(figsize=(4.5, 4.0))
        canvas_row.addWidget(self._canvas_L, 1)
        canvas_row.addWidget(self._canvas_R, 1)
        rl.addLayout(canvas_row, 1)

        splitter.addWidget(ctrl)
        splitter.addWidget(right)
        splitter.setSizes([400, 900])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

    def refresh_data(self):
        df_L = self._store.hemi_left_df
        df_R = self._store.hemi_right_df
        if df_L is None and df_R is None:
            self._lbl_info.setText(
                "Step3 hemisphere CSVs not found.\n"
                "Run Live Cell Polarity Calculation first.")
            return
        df   = df_L if df_L is not None else df_R
        tps  = self._store.extract_timepoints(df)
        ncols = len(df.columns)
        nang  = len(df)
        self._lbl_info.setText(
            f"L: {'✓' if df_L is not None else '✗'}  "
            f"R: {'✓' if df_R is not None else '✗'}\n"
            f"{ncols} columns × {nang} angles\n"
            f"Timepoints: {len(tps)}")

        cur_tp = self._cmb_tp.currentText()
        self._cmb_tp.clear()
        self._cmb_tp.addItems(tps if tps else ["(no TP detected)"])
        if cur_tp in tps:
            self._cmb_tp.setCurrentText(cur_tp)

        cur_col = self._cmb_col.currentText()
        self._cmb_col.clear()
        self._cmb_col.addItems(list(df.columns))
        if cur_col in df.columns:
            self._cmb_col.setCurrentText(cur_col)

        # If no timepoints are detected, the "By Timepoint" mode cannot work —
        # auto-switch to "By specific column" so the Plot button still works.
        if not tps:
            self._rb_by_tp.setEnabled(False)
            self._rb_by_col.setChecked(True)
            self._rb_by_tp.setToolTip(
                "No T##### tokens were found in any column name.\n"
                "Use 'By specific column name' instead.")
        else:
            self._rb_by_tp.setEnabled(True)
            self._rb_by_tp.setToolTip("")

    def _on_tp_changed(self):
        _left = self._store.hemi_left_df
        df = _left if _left is not None else self._store.hemi_right_df
        if df is None: return
        tp = self._cmb_tp.currentText()
        matching = self._store.cols_for_timepoint(df, tp)
        if matching:
            self._cmb_col.setCurrentText(matching[0])

    def _get_series(self, df) -> List[Tuple[str, np.ndarray, str]]:
        """Return list of (label, profile, color) for the given hemisphere df."""
        if df is None:
            return []
        if self._rb_by_tp.isChecked():
            tp   = self._cmb_tp.currentText()
            cols = self._store.cols_for_timepoint(df, tp)
        else:
            cols = [self._cmb_col.currentText()]

        series = []
        for i, col in enumerate(cols):
            if col not in df.columns:
                continue
            w = df[col].fillna(0).to_numpy(dtype=float)
            w = np.nan_to_num(w, nan=0.0, posinf=0.0, neginf=0.0)
            if self._chk_norm_y.isChecked() and w.max() > 0:
                w = w / w.max()
            color = self._PALETTE[i % len(self._PALETTE)]
            series.append((col, w, color))
        return series

    def _plot(self):
        df_L = self._store.hemi_left_df
        df_R = self._store.hemi_right_df
        if df_L is None and df_R is None:
            QMessageBox.warning(self, "No data",
                "Load a folder containing Step3 hemisphere CSVs."); return
        ang_L = self._store.angles_hemi("left")
        ang_R = self._store.angles_hemi("right")
        ser_L = self._get_series(df_L)
        ser_R = self._get_series(df_R)
        self._draw(ang_L, ser_L, ang_R, ser_R)

    def _draw_one_ax(self, ax, angles, series, side_label: str):
        """Render one hemisphere panel onto ax."""
        color_title = "#00C9A7" if "LEFT" in side_label.upper() else "#FF6B6B"
        lw    = self._spin_lw.value()
        alpha = self._spin_alpha.value()
        marker = "o" if self._chk_markers.isChecked() else None
        ms     = 2.5

        for label, w, color in series:
            if len(angles) != len(w):
                continue
            ax.plot(angles, w, color=color, lw=lw, alpha=alpha,
                    marker=marker, ms=ms, label=label[-45:])
            if self._chk_fill.isChecked():
                ax.fill_between(angles, w, color=color, alpha=0.09)

        if not self._chk_auto_y.isChecked():
            ax.set_ylim(self._ymin.value(), self._ymax.value())

        ax.set_xlim(0, 180)
        ax.set_xlabel("Angle (°)", fontsize=7)
        ylabel = ("Norm. hemisphere score" if self._chk_norm_y.isChecked()
                  else "Hemisphere score (intensity)")
        ax.set_ylabel(ylabel, fontsize=7)
        ax.tick_params(labelsize=6)
        ax.xaxis.set_minor_locator(AutoMinorLocator())
        if self._chk_grid.isChecked():
            ax.grid(True, lw=0.2, alpha=0.3)
        ax.set_title(side_label, fontsize=7, color=color_title, fontweight='bold')
        if self._chk_legend.isChecked() and len(series) <= 20:
            ax.legend(fontsize=5, loc='upper right', framealpha=0.7,
                      ncol=max(1, len(series) // 6))

    def _draw(self, ang_L, ser_L, ang_R, ser_R, fig_L=None, fig_R=None):
        save_mode = (fig_L is not None)

        if not save_mode:
            fig_L = self._canvas_L.fig
            fig_R = self._canvas_R.fig

        for fig, angles, series, lbl in [
            (fig_L, ang_L, ser_L, "LEFT HEMISPHERE"),
            (fig_R, ang_R, ser_R, "RIGHT HEMISPHERE"),
        ]:
            fig.clear(); fig.patch.set_facecolor('white')
            ax = fig.add_subplot(111)
            ax.set_facecolor('white')
            if series:
                self._draw_one_ax(ax, angles, series, lbl)
            else:
                ax.text(0.5, 0.5, f"{lbl}\n(no data)",
                        ha='center', va='center', transform=ax.transAxes,
                        fontsize=9, color='gray')
            fig.tight_layout(pad=0.5)

        if not save_mode:
            self._canvas_L.canvas.draw_idle(); self._canvas_L.show_plot()
            self._canvas_R.canvas.draw_idle(); self._canvas_R.show_plot()

    def _save(self):
        df_L = self._store.hemi_left_df
        df_R = self._store.hemi_right_df
        if df_L is None and df_R is None:
            QMessageBox.information(self, "No data", "Load data first."); return
        ang_L  = self._store.angles_hemi("left")
        ang_R  = self._store.angles_hemi("right")
        ser_L  = self._get_series(df_L)
        ser_R  = self._get_series(df_R)
        folder = self._store.folder or os.path.expanduser("~")
        dpi    = self._spin_dpi.value()
        tp_safe = re.sub(r'[^\w\-_.]', '_', self._cmb_tp.currentText())[:30]

        fig_L = Figure(figsize=(4.5, 4.0), dpi=dpi, facecolor='white')
        fig_R = Figure(figsize=(4.5, 4.0), dpi=dpi, facecolor='white')
        self._draw(ang_L, ser_L, ang_R, ser_R, fig_L=fig_L, fig_R=fig_R)

        for fig, tag in [(fig_L, "HemiLeft"), (fig_R, "HemiRight")]:
            stem = f"Live_{tag}_{tp_safe}"
            for ext in ("pdf", "png"):
                fig.savefig(os.path.join(folder, f"{stem}.{ext}"),
                            dpi=dpi, bbox_inches='tight', format=ext)
            self.log_msg.emit(f"  💾 {stem}.pdf + .png → {folder}", "#00C9A7")
        import matplotlib.pyplot as _plt
        _plt.close(fig_L); _plt.close(fig_R)


# ══════════════════════════════════════════════════════════════
#  CHANNEL HIERARCHY SELECTOR
#  Scans a loaded folder for nested sub-folders containing the
#  result CSVs, and exposes a Channel → (Subchannel →) leaf path.
#  Cell-file selection lives inside Tab 1 (existing CELL SELECTOR).
# ══════════════════════════════════════════════════════════════

# CSVs that mark a folder as a "polarity-results leaf".
_LEAF_CSV_MARKERS = (
    "Polarity_Summary_1st_Normalization.csv",
    "Polarity_Summary_normalized.csv",
    "Angle_vs_Avg_Intensity.csv",
    "Step1_Angle_vs_Avg_Intensity_1st_Norm.csv",
    "Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv",
    "Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv",
)


def _is_leaf_csv_dir(folder: str) -> bool:
    return os.path.isdir(folder) and any(
        os.path.exists(os.path.join(folder, f)) for f in _LEAF_CSV_MARKERS)


def _scan_hierarchy(root: str, max_depth: int = 3) -> List[List[str]]:
    """
    Walk `root` and return every leaf path (relative to root) that contains
    polarity result CSVs, as a list of segments.  An empty list means the
    root itself is the leaf.

    Examples
    --------
    root/Tubulin/                            → [["Tubulin"]]
    root/Tubulin/, root/Actin/               → [["Tubulin"], ["Actin"]]
    root/Cond_A/Tubulin/, root/Cond_A/Actin/ → [["Cond_A","Tubulin"],
                                                ["Cond_A","Actin"]]
    root  (CSVs directly here)               → [[]]
    """
    if not root or not os.path.isdir(root):
        return []
    if _is_leaf_csv_dir(root):
        return [[]]

    leaves: List[List[str]] = []

    def walk(current: str, segs: List[str], depth: int):
        if depth > max_depth:
            return
        try:
            entries = sorted(os.listdir(current))
        except OSError:
            return
        for name in entries:
            if name.startswith("."):
                continue
            sub = os.path.join(current, name)
            if not os.path.isdir(sub):
                continue
            if _is_leaf_csv_dir(sub):
                leaves.append(segs + [name])
            else:
                walk(sub, segs + [name], depth + 1)

    walk(root, [], 1)
    return leaves


class _HierarchyBar(QFrame):
    """
    Dataset-structure section card.  Sits above the Angle Profile / Bi-polar
    Density tabs and exposes the folder hierarchy as cascading dropdowns:

        CHANNEL ▼          POPULATION ▼          CONDITION ▼
        (Tubulin, Actin)   (WT, KO)              (Day1, Day2)

    The widget builds itself from whatever depth it discovers under the loaded
    root, so two levels work as readily as three.  Hidden entirely when the
    loaded folder itself contains the result CSVs (i.e. nothing to choose).
    Emits `path_changed(list[str])` when the selection lands on a real leaf.
    """
    path_changed = pyqtSignal(list)

    # Friendly labels per depth.  Falls through to "Level N" beyond depth 4.
    _LABELS = ("Channel", "Population", "Condition", "Sub-condition")

    def __init__(self):
        super().__init__()
        self.setStyleSheet(
            "QFrame{background:#0F1A26;border-bottom:1px solid #1A2A3A;}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 12)
        outer.setSpacing(6)

        # Header row — section title + summary on the right
        head = QHBoxLayout(); head.setSpacing(10)
        title = QLabel("DATASET STRUCTURE")
        title.setStyleSheet(
            "color:#00C9A7;background:transparent;"
            "font-size:10px;font-weight:700;letter-spacing:1.8px;")
        head.addWidget(title)
        sub = QLabel("auto-detected from the result folder tree")
        sub.setStyleSheet(
            "color:#5A7088;background:transparent;"
            "font-size:10px;font-style:italic;")
        head.addWidget(sub)
        head.addStretch()
        self._info = QLabel("")
        self._info.setStyleSheet(
            "color:#7090A8;background:transparent;font-size:10px;")
        head.addWidget(self._info)
        outer.addLayout(head)

        # Cascading dropdown row
        self._segments_box = QHBoxLayout()
        self._segments_box.setSpacing(10)
        self._segments_box.setContentsMargins(0, 2, 0, 0)
        outer.addLayout(self._segments_box)

        self._leaves: List[List[str]] = []
        self._combos: List[QComboBox] = []
        self._signals_blocked = False
        self.setVisible(False)

    # ── public ────────────────────────────────────────────────
    def set_root(self, root: str) -> Optional[List[str]]:
        """
        Re-scan the root.  Returns the initial path (segments) the caller
        should load, or None if no result folder was found.
        """
        leaves = _scan_hierarchy(root)
        self._leaves = leaves
        self._clear_combos()

        if not leaves:
            self._info.setText("no result folders found")
            self.setVisible(False)
            return None

        if leaves == [[]]:
            # Root itself is the leaf — no choice needed, hide the section.
            self.setVisible(False)
            return []

        depth   = max(len(seg) for seg in leaves)
        self._build_combos(depth)
        n_total = len(leaves)
        self._info.setText(f"{n_total} dataset(s)")
        self.setVisible(True)

        # Auto-select first leaf
        first = leaves[0]
        self._set_path(first)
        return list(first)

    def current_path(self) -> List[str]:
        return [c.currentText() for c in self._combos if c.currentText()]

    # ── internal ──────────────────────────────────────────────
    def _clear_combos(self):
        while self._segments_box.count():
            item = self._segments_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
        self._combos = []

    def _segment_block(self, label_text: str, combo: QComboBox) -> QWidget:
        """One labelled block:   LABEL  \n  [combo ▼]   """
        wrap = QWidget()
        wrap.setStyleSheet("background:transparent;")
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(3)
        lbl = QLabel(label_text.upper())
        lbl.setStyleSheet(
            "color:#8AAABF;background:transparent;"
            "font-size:9px;font-weight:700;letter-spacing:1.2px;")
        col.addWidget(lbl)
        col.addWidget(combo)
        return wrap

    def _build_combos(self, n: int):
        for i in range(n):
            cmb = QComboBox()
            _polish_combo(cmb)
            cmb.setMinimumWidth(180)
            cmb.setFixedHeight(28)
            cmb.currentIndexChanged.connect(self._on_changed)
            self._combos.append(cmb)
            label = self._LABELS[i] if i < len(self._LABELS) else f"Level {i + 1}"
            block = self._segment_block(label, cmb)
            self._segments_box.addWidget(block)

            # Chevron between blocks
            if i < n - 1:
                arrow = QLabel("›")
                arrow.setStyleSheet(
                    "color:#3A5060;background:transparent;"
                    "font-size:18px;font-weight:300;padding-bottom:2px;")
                arrow.setAlignment(Qt.AlignmentFlag.AlignVCenter
                                   | Qt.AlignmentFlag.AlignHCenter)
                self._segments_box.addWidget(arrow)

        self._segments_box.addStretch()
        self._refresh_combo_options()

    def _refresh_combo_options(self):
        """Repopulate cascading combos from `self._leaves` and current path."""
        self._signals_blocked = True
        try:
            current = [c.currentText() for c in self._combos]
            for i, cmb in enumerate(self._combos):
                opts: List[str] = []
                seen = set()
                for seg in self._leaves:
                    if len(seg) <= i:
                        continue
                    if all(seg[j] == current[j] for j in range(i)
                           if j < len(current) and current[j]):
                        v = seg[i]
                        if v not in seen:
                            seen.add(v); opts.append(v)
                cmb.blockSignals(True)
                cmb.clear()
                cmb.addItems(opts)
                if current[i] in opts:
                    cmb.setCurrentText(current[i])
                cmb.blockSignals(False)
        finally:
            self._signals_blocked = False

    def _set_path(self, segs: List[str]):
        self._signals_blocked = True
        try:
            for i, cmb in enumerate(self._combos):
                if i < len(segs):
                    cmb.blockSignals(True)
                    cmb.setCurrentText(segs[i])
                    cmb.blockSignals(False)
            self._refresh_combo_options()
        finally:
            self._signals_blocked = False

    def _on_changed(self):
        if self._signals_blocked:
            return
        self._refresh_combo_options()
        path = self.current_path()
        if path and any(seg == path for seg in self._leaves):
            self.path_changed.emit(path)


# ══════════════════════════════════════════════════════════════
#  MAIN PANEL
# ══════════════════════════════════════════════════════════════

class _DensityPanelBase(QWidget):
    """
    Top‑level widget.
    Switches between Fixed Cell and Live Cell tab sets.
    Fixed ON  → Live tabs disabled (and vice‑versa).
    """

    def __init__(self, console=None):
        super().__init__()
        self._console = console
        self._store   = DataStore()
        self.setStyleSheet("background:transparent;")

        main = QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)

        # ── Step 5: shared status card ───────────────────────────────────
        # Visualization is a viewer (no Run/worker cycle): the card cycles
        # through NOT_STARTED → READY (folder set) → DONE (load complete).
        # Wrapped in an ACCESS FOLDER (optional) collapsible — same pattern
        # as Setup / Segmentation / Morphology / Polarity.  Collapsed by
        # default so the plotting controls sit at the top of the page.
        self._panel_status_card = PanelStatusCard(
            stage_label="Polarity Visualization",
            subtitle="Inspect angular profiles, R1/R2 density, and per-channel summaries.",
            input_label="POLARITY CSV",
            output_label="EXPORTS",
        )
        self._access_folder_section = CollapsibleCard(
            title="ACCESS FOLDER (optional)",
            body=self._panel_status_card,
            right_hint="Show / hide polarity-CSV & exports paths",
            start_expanded=False,
        )
        # Card sits inside a thin margin so it doesn't touch the top_bar.
        _card_wrap = QFrame()
        _card_wrap.setStyleSheet("background:transparent;")
        _wl = QVBoxLayout(_card_wrap)
        _wl.setContentsMargins(14, 10, 14, 6)
        _wl.setSpacing(6)
        _wl.addWidget(self._access_folder_section)
        main.addWidget(_card_wrap)

        # ── Manual data-load disclosure ─────────────────────────
        # The polarity-CSV folder is auto-populated and auto-loaded
        # from the upstream Polarity stage (see ``apply_context`` and
        # ``_load_folder(..., auto=True)`` below).  The Browse / Load
        # Data widgets are therefore hidden inside a collapsible —
        # users only need them for one-off manual loads or to point
        # at a different results folder.
        top_bar = QFrame()
        top_bar.setStyleSheet(
            "QFrame{background:#090E14;border:none;}")
        tb_outer = QVBoxLayout(top_bar)
        tb_outer.setContentsMargins(0, 0, 0, 0)
        tb_outer.setSpacing(0)

        # Single row: folder path + Browse + Load Data
        tb1 = QHBoxLayout(); tb1.setSpacing(8)
        lbl = QLabel("📂")
        lbl.setStyleSheet("color:#00C9A7;font-size:14px;background:transparent;")
        lbl.setFixedWidth(20)
        self._entry_folder = QLineEdit()
        self._entry_folder.setPlaceholderText(
            "Select polarity results folder …")
        btn_browse = QPushButton("Browse")
        btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_browse.setFixedHeight(28)
        btn_browse.setStyleSheet(
            "QPushButton{background:#1A2A3A;color:#7ECFA0;"
            "border:1px solid #2A3A4A;border-radius:5px;"
            "padding:0 10px;font-size:11px;font-weight:600;}"
            "QPushButton:hover{background:#2A3A4A;color:#00C9A7;"
            "border-color:#00C9A7;}")
        btn_browse.clicked.connect(self._browse)
        btn_load = _PriBtn("📥  Load Data")
        btn_load.setFixedHeight(28)
        btn_load.setMinimumWidth(100)
        btn_load.clicked.connect(self._load)
        tb1.addWidget(lbl); tb1.addWidget(self._entry_folder, 1)
        tb1.addWidget(btn_browse); tb1.addWidget(btn_load)

        # Mode is owned externally (I/O tab via ctx).  Keep hidden radios
        # so subclasses that drive ._rb_fixed / ._rb_live keep working.
        self._rb_fixed = QRadioButton(); self._rb_fixed.setChecked(True)
        self._rb_live  = QRadioButton()
        self._rb_fixed.setVisible(False); self._rb_live.setVisible(False)
        self._mode_grp = QButtonGroup(self)
        self._mode_grp.addButton(self._rb_fixed, 0)
        self._mode_grp.addButton(self._rb_live,  1)
        self._rb_fixed.toggled.connect(self._on_mode_changed)

        tb_outer.addLayout(tb1)

        # Wrap the manual load controls in a collapsible (hidden by default).
        self._load_data_section = CollapsibleCard(
            title="LOAD DATA FOR VISUALIZATION (optional)",
            body=top_bar,
            right_hint="Auto-loaded from Polarity Calculation",
            start_expanded=False,
        )
        _load_wrap = QFrame()
        _load_wrap.setStyleSheet("background:transparent;")
        _lwl = QVBoxLayout(_load_wrap)
        _lwl.setContentsMargins(14, 0, 14, 6)
        _lwl.setSpacing(0)
        _lwl.addWidget(self._load_data_section)
        main.addWidget(_load_wrap)

        # ── Hierarchical Channel / Subchannel selector ─────────
        # Sits above the tabs.  Visible only when the loaded folder
        # contains nested result folders.
        self._hier = _HierarchyBar()
        self._hier.path_changed.connect(self._on_hierarchy_changed)
        main.addWidget(self._hier)

        # The legacy mode_strip / mode_badge are kept as hidden stubs
        # so any external code referring to them does not crash.
        self._mode_strip = QFrame(); self._mode_strip.setVisible(False)
        self._lbl_mode_badge = QLabel(); self._lbl_mode_badge.setVisible(False)

        # ── Stacked tab widgets ────────────────────────────────
        self._stack = QStackedWidget()

        # — Fixed tabs —
        self._fixed_tabs = QTabWidget()
        self._tab_fixed_angle   = _FixedAngleProfile(self._store)
        self._tab_fixed_density = _FixedKdeDensity(self._store)
        self._fixed_tabs.addTab(self._tab_fixed_angle,   "📈  Angle Profile")
        self._fixed_tabs.addTab(self._tab_fixed_density, "📊  Bi-polar Density")

        # — Live tabs —
        self._live_tabs = QTabWidget()
        self._tab_live_angle = _LiveAngleProfile(self._store)
        self._tab_live_hemi  = _LiveHemiLR(self._store)
        self._live_tabs.addTab(self._tab_live_angle, "📈  Angle Profile")
        self._live_tabs.addTab(self._tab_live_hemi,  "⬡   Hemisphere L / R")

        self._stack.addWidget(self._fixed_tabs)   # index 0
        self._stack.addWidget(self._live_tabs)    # index 1
        self._fixed_only_widgets = [self._fixed_tabs]
        self._live_only_widgets = [self._live_tabs]
        self._common_widgets = []
        main.addWidget(self._stack, 1)

        # ── Log bar ────────────────────────────────────────────
        log_bar = QFrame()
        log_bar.setStyleSheet(
            "QFrame{background:#090E14;border-top:1px solid #1A2A3A;}")
        log_bar.setFixedHeight(64)
        lb = QHBoxLayout(log_bar)
        lb.setContentsMargins(12, 6, 12, 6)
        lb.setSpacing(8)
        sec_lbl = QLabel("LOG")
        sec_lbl.setStyleSheet(
            "color:#00C9A7;font-size:9px;font-weight:700;"
            "letter-spacing:2px;background:transparent;")
        sec_lbl.setFixedWidth(30)
        self._log_txt = QTextEdit()
        self._log_txt.setReadOnly(True)
        self._log_txt.setStyleSheet(
            "QTextEdit{background:#080E16;border:none;border-radius:4px;"
            "padding:4px;color:#7ECFA0;"
            "font-family:'Cascadia Code','Consolas',monospace;font-size:10px;}")
        clr = QPushButton("✕")
        clr.setFixedSize(22, 22)
        clr.setCursor(Qt.CursorShape.PointingHandCursor)
        clr.setToolTip("Clear log")
        clr.setStyleSheet(
            "QPushButton{background:transparent;color:#3A5060;"
            "border:1px solid #2A3A4A;border-radius:4px;font-size:10px;}"
            "QPushButton:hover{color:#FF6B6B;border-color:#FF6B6B;}")
        clr.clicked.connect(lambda: self._log_txt.clear())
        lb.addWidget(sec_lbl)
        lb.addWidget(self._log_txt, 1)
        lb.addWidget(clr)
        main.addWidget(log_bar)

        # Wire log signals
        for tab in (self._tab_fixed_angle, self._tab_fixed_density,
                    self._tab_live_angle,  self._tab_live_hemi):
            tab.log_msg.connect(self._log)

        # Initial mode badge
        self._on_mode_changed()

        if not _CORE_OK:
            self._log("⚠  Missing core packages (pandas, scipy, matplotlib). "
                      "Run: pip install pandas scipy matplotlib", "#FF6B6B")

    # ── mode switching ────────────────────────────────────────
    def _on_mode_changed(self):
        # Mode is owned by the I/O tab via ctx; we just swap the tab stack.
        self._stack.setCurrentIndex(0 if self._rb_fixed.isChecked() else 1)

    # ── hierarchy navigation ──────────────────────────────────
    def _on_hierarchy_changed(self, segments):
        """User picked a different Channel / Subchannel — reload that leaf."""
        root = self._entry_folder.text().strip()
        if not root or not os.path.isdir(root):
            return
        leaf = os.path.join(root, *segments) if segments else root
        if not os.path.isdir(leaf):
            return
        self._log(f"→ Channel path: {' / '.join(segments) or '(root)'}", "#00C9A7")
        msgs = self._store.load(leaf)
        for m in msgs:
            col = "#00C9A7" if "✓" in m else ("#F0A500" if "⚠" in m else "#3A5870")
            self._log(m, col)
        self._refresh_all_tabs()

    # ── file / data helpers ───────────────────────────────────
    def _browse(self):
        p = QFileDialog.getExistingDirectory(self, "Select polarity results folder")
        if p:
            self._entry_folder.setText(p)

    def _load(self):
        folder = self._entry_folder.text().strip()
        if not folder or not os.path.isdir(folder):
            QMessageBox.warning(self, "Invalid folder",
                                "Please select a valid folder first.")
            return
        self._log(f"Loading from: {folder}", "#607080")

        # Scan for nested channel/subchannel structure.
        initial = self._hier.set_root(folder)
        if initial is None:
            self._log("⚠  No polarity-result folders detected.", "#F0A500")
            return

        leaf = os.path.join(folder, *initial) if initial else folder
        if initial:
            self._log(f"→ Channel path: {' / '.join(initial)}", "#00C9A7")

        msgs = self._store.load(leaf)
        for m in msgs:
            col = "#00C9A7" if "✓" in m else ("#F0A500" if "⚠" in m else "#3A5870")
            self._log(m, col)
        if not self._store.loaded_files:
            self._log("⚠  No recognised CSV files found.", "#F0A500")
            return
        self._log(f"✓  Loaded {len(self._store.loaded_files)} file(s)", "#00C9A7")
        self._refresh_all_tabs()
        if self._console:
            self._console.log(f"Density panel: loaded {leaf}", "#00C9A7")

    def _refresh_all_tabs(self):
        for tab in (self._tab_fixed_angle, self._tab_fixed_density,
                    self._tab_live_angle,  self._tab_live_hemi):
            try:
                tab.refresh_data()
            except Exception as e:
                self._log(f"  ⚠ refresh error: {e}", "#F0A500")

    def _log(self, msg: str, col: str = "#7ECFA0"):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_txt.append(
            f'<span style="color:#3A5060;">[{ts}]</span> '
            f'<span style="color:{col};">{msg}</span>')
        self._log_txt.ensureCursorVisible()
        if self._console:
            self._console.log(msg, col)



# ══════════════════════════════════════════════════════════════
#  Pipeline / context integration upgrade  (Step 7 professional)
# ══════════════════════════════════════════════════════════════

_RESULT_CSV_MARKERS = (
    "Polarity_Summary_1st_Normalization.csv",
    "Polarity_Summary_normalized.csv",
    "Angle_vs_Avg_Intensity.csv",
    "Step1_Angle_vs_Avg_Intensity_1st_Norm.csv",
    "Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv",
    "Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv",
)


def _state_value(state, *names: str):
    if state is None:
        return ""
    for name in names:
        try:
            val = getattr(state, name)
        except Exception:
            continue
        if val not in (None, ""):
            return val
    return ""


def _state_stage_done(state, key: str) -> bool:
    if state is None:
        return False
    try:
        done_map = getattr(state, "stage_done", None)
        if isinstance(done_map, dict):
            return bool(done_map.get(key, False))
    except Exception:
        pass
    try:
        legacy = getattr(state, "done_stages", None)
        if isinstance(legacy, (set, list, tuple)):
            return key in set(legacy)
    except Exception:
        pass
    return False


def _folder_has_polarity_results(folder: str) -> bool:
    folder = (folder or "").strip()
    return bool(folder) and os.path.isdir(folder) and any(
        os.path.exists(os.path.join(folder, fname)) for fname in _RESULT_CSV_MARKERS
    )


def _candidate_polarity_result_dirs(folder: str) -> List[str]:
    folder = (folder or "").strip()
    if not folder or not os.path.isdir(folder):
        return []
    candidates: List[str] = []
    try:
        for name in sorted(os.listdir(folder)):
            fp = os.path.join(folder, name)
            if os.path.isdir(fp) and _folder_has_polarity_results(fp):
                candidates.append(fp)
    except Exception:
        return []
    return candidates


_original_datastore_load = DataStore.load


def _patched_datastore_load(self, folder: str):
    """Reset all cached DataFrames before each new folder load."""
    self.summary_1st_df = None
    self.norm_df = None
    self.angle_df = None
    self.step1_angle_df = None
    self.hemi_left_df = None
    self.hemi_right_df = None
    return _original_datastore_load(self, folder)


DataStore.load = _patched_datastore_load


class DensityPanel(_DensityPanelBase):
    """
    Backward-compatible visualization panel that auto-connects to Polarity output.

    The class name remains DensityPanel so the existing GUI page loader continues
    to work unchanged, but the user-facing panel should now be considered the
    Polarity Visualization panel.
    """

    def __init__(self, console=None, ctx=None, parent=None):
        super().__init__(console=console)
        if parent is not None:
            self.setParent(parent)
        self._ctx = ctx
        self._last_ctx_folder = ""
        self._last_autoloaded_folder = ""
        self._entry_folder.setPlaceholderText(
            "Polarity results folder will auto-fill here after Polarity Calculation …"
        )

        # The legacy "Auto-connected …" / "Multiple polarity-result folders …"
        # banner is gone — its function is fully replaced by the new
        # CHANNEL / POPULATION dropdown section in the parent class.
        # We keep a hidden stub so any external code referencing _ctx_banner
        # does not break.
        self._ctx_banner = QLabel()
        self._ctx_banner.setVisible(False)

        if ctx is not None:
            try:
                ctx.state_changed.connect(self._on_state_changed)
                self._on_state_changed(ctx.state if hasattr(ctx, "state") else ctx)
            except Exception:
                pass

    # ── context wiring ───────────────────────────────────────
    def _apply_mode_flag(self, is_live: bool):
        self._rb_fixed.blockSignals(True)
        self._rb_live.blockSignals(True)
        self._rb_live.setChecked(bool(is_live))
        self._rb_fixed.setChecked(not bool(is_live))
        self._rb_fixed.blockSignals(False)
        self._rb_live.blockSignals(False)
        # Lock radios — mode is owned by the I/O tab when context is connected
        _TIP = "Analysis mode is set on the I/O Configuration tab and propagates here automatically."
        for rb in (self._rb_fixed, self._rb_live):
            rb.setEnabled(False)
            rb.setToolTip(_TIP)
        super()._on_mode_changed()
        try:
            from . import mode_bridge as _mb
            _mb.apply_ctx_mode(self, is_live)
        except Exception:
            pass

    def _sync_mode_from_loaded_files(self, prefer_live: Optional[bool] = None):
        has_live = any([
            self._store.step1_angle_df is not None,
            self._store.hemi_left_df is not None,
            self._store.hemi_right_df is not None,
        ])
        has_fixed = any([
            self._store.summary_1st_df is not None,
            self._store.norm_df is not None,
            self._store.angle_df is not None,
        ])

        if prefer_live is True and has_live:
            self._apply_mode_flag(True)
        elif prefer_live is False and has_fixed and not has_live:
            self._apply_mode_flag(False)
        elif has_live and not has_fixed:
            self._apply_mode_flag(True)
        elif has_fixed and not has_live:
            self._apply_mode_flag(False)

    def _resolve_results_folder(self, folder: str) -> str:
        folder = (folder or "").strip()
        if not folder or not os.path.isdir(folder):
            return folder
        if _folder_has_polarity_results(folder):
            return folder
        candidates = _candidate_polarity_result_dirs(folder)
        if len(candidates) == 1:
            return candidates[0]
        return folder

    def _on_state_changed(self, state) -> None:
        """
        Silent context wiring.  No more pop-up banners — the new
        CHANNEL / POPULATION section handles any disambiguation visually.
        """
        try:
            source  = _state_value(state, "polarity_csv", "polarity_csv_folder", "save_data_to")
            is_live = bool(getattr(state, "is_live", False))
            self._apply_mode_flag(is_live)

            if not source:
                self._refresh_status_card()
                return

            source   = os.path.normpath(source)
            resolved = self._resolve_results_folder(source)
            current  = self._entry_folder.text().strip()

            if not current or current == self._last_ctx_folder or current == source:
                self._entry_folder.setText(resolved or source)
                self._last_ctx_folder = self._entry_folder.text().strip()

            # Auto-load whenever Polarity stage is done AND a leaf is reachable
            # from `resolved` (either directly or via channel/population sub-folders).
            if _state_stage_done(state, "polarity") and resolved and os.path.isdir(resolved):
                reachable = (_folder_has_polarity_results(resolved)
                             or bool(_scan_hierarchy(resolved)))
                if reachable and (
                        resolved != self._last_autoloaded_folder
                        or self._store.folder != resolved
                        or not self._store.loaded_files):
                    self._load_folder(resolved, auto=True, prefer_live=is_live)
        except Exception as e:
            self._log(f"⚠ Context sync error: {e}", "#F0A500")

        # Step 5: keep status card in sync.
        self._refresh_status_card()

    # ── Step 5: status card driver ────────────────────────────────────────
    def _refresh_status_card(
        self,
        *,
        forced_state: Optional[PanelState] = None,
        status_text:  Optional[str]        = None,
        status_color: Optional[str]        = None,
    ) -> None:
        """Re-derive Visualization's status card from ctx + store state.

        Visualization has no Run cycle, so:
          * folder set but nothing loaded yet  → READY
          * files loaded successfully          → DONE
          * no folder yet                      → NOT_STARTED
        """
        if not hasattr(self, "_panel_status_card"):
            return

        in_path  = self._entry_folder.text().strip() if hasattr(self, "_entry_folder") else ""
        loaded   = bool(getattr(self._store, "loaded_files", None))
        if forced_state is not None:
            new_state = forced_state
        elif not in_path:
            new_state = PanelState.NOT_STARTED
        elif loaded:
            new_state = PanelState.DONE
        else:
            new_state = PanelState.READY

        # Output chip mirrors the export target (same folder by convention).
        self._panel_status_card.update_from(
            state=new_state,
            input_path=in_path,
            output_path=in_path if loaded else "",
            status_text=status_text,
            status_color=status_color,
        )

    # ── load helpers ─────────────────────────────────────────
    def _browse(self):
        p = QFileDialog.getExistingDirectory(self, "Select polarity results folder")
        if p:
            self._entry_folder.setText(self._resolve_results_folder(p))

    def _load_folder(self, folder: str, auto: bool = False,
                     prefer_live: Optional[bool] = None) -> bool:
        folder = self._resolve_results_folder(folder)
        if folder:
            self._entry_folder.setText(folder)

        if not folder or not os.path.isdir(folder):
            if not auto:
                QMessageBox.warning(self, "Invalid folder",
                                    "Please select a valid folder first.")
            return False

        if auto and not _folder_has_polarity_results(folder) \
                and not _candidate_polarity_result_dirs(folder) \
                and not _scan_hierarchy(folder):
            return False

        super()._load()
        loaded_ok = bool(self._store.loaded_files)
        self._sync_mode_from_loaded_files(prefer_live)

        if loaded_ok:
            self._last_autoloaded_folder = folder
            if auto:
                self._log("✓  Visualization auto-loaded the latest Polarity results from the shared pipeline output.", "#00C9A7")
        elif auto:
            self._log("⚠  Connected to Polarity output, but no recognised visualization CSVs were found yet.", "#F0A500")

        # Step 5: status card → DONE on successful load, READY otherwise.
        self._refresh_status_card(
            status_text=(
                "Loaded — explore tabs to inspect the polarity results."
                if loaded_ok else None
            ),
        )
        return loaded_ok

    def _load(self):
        folder = self._entry_folder.text().strip()
        return self._load_folder(folder, auto=False, prefer_live=self._rb_live.isChecked())


PolarityVisualizationPanel = DensityPanel

# ══════════════════════════════════════════════════════════════
#  Standalone test
# ══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    win = QWidget()
    win.setWindowTitle("CellPolariS — Polarity Visualization Panel  v6.0")
    win.resize(1280, 860)
    lay = QVBoxLayout(win)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(DensityPanel())
    win.show()
    sys.exit(app.exec())
