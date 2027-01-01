from __future__ import annotations

"""
CellPolariS - File Organization Panel  (v0.2.2 - User-Friendly Step Labels)
===========================================================================

Upgrade highlights vs. v0.2.1
-----------------------------
* User-friendly section names throughout the workflow:
    - "CellPolariS Filename Format"  (was: "Standard Output Format")
    - Step 1  "Load Files"           (was: "Source & Filters")
    - Step 2  "Split Filename into Parts"
                                     (was: "Example & Delimiter";
                                      the technical word *token* is replaced
                                      with the user-friendly *part* everywhere
                                      it appears in the UI)
    - Step 3  "Assign Each Part a Role"
    - Step 4  "Preview Renamed File Names"
    - Step 5  "Test Renaming"
    - Step 6  "Output & Apply"  (unchanged)
* New collapsible "Access Folder (optional)" card sits just below the
  Dataset Summary — it mirrors the Setup page chips for Source / Output
  paths (Open + Copy buttons) and hides by default to keep the page
  compact.
* "Apply Renaming to All Files" is now a compact, centred pill button —
  no longer a full-width banner.

Carried over from v0.2.1
------------------------
* Two-column compact layout - all six steps fit in one viewport.
* Image-mode picker is on the top bar / I-O tab.
* Source folder auto-fills from PipelineContext (``data_folder``).
* CellPolariS Standard Output Format for both fixed and live cell data:

      ``{ExperimentID}_p{Position}_t{Timepoint}_z{ZSlice}_w{Channel}.tif``

  e.g. ``251210JN03_p0191_t00001_z001_w00.png``.
* Step 5 shows the per-batch summary banner (total / OK / warnings /
  duplicates / errors).
* Dataset Summary computes unique values per role and publishes the
  shape to ``PipelineContext`` for every downstream panel.

The panel still runs standalone for local testing.
"""

import csv
import os
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import (
    Qt,
    QEasingCurve,
    QPropertyAnimation,
    QSignalBlocker,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

try:  # pragma: no cover - optional during standalone runs
    from .pipeline_context import PipelineState
except Exception:  # pragma: no cover
    PipelineState = Any  # type: ignore

# v0.1.4: robust folder opener — handles mapped Z: drives etc.
try:
    from .path_open_helper import open_in_file_manager as _open_in_fm
except Exception:                                                    # pragma: no cover
    _open_in_fm = None


# =============================================================================
# Standard schema  (Position / Timepoint / ZSlice / Channel)
# =============================================================================
# The CellPolariS standard file-name carries five tokens:
#
#     ExperimentID _ p<Position> _ t<Timepoint> _ z<ZSlice> _ w<Channel>
#
# For fixed-cell data the timepoint defaults to t00001 because there is
# only one frame; the rest of the schema is identical.  CellLine and
# Condition are *metadata* attached to the experiment in PipelineContext
# and are no longer baked into the file name.
# -----------------------------------------------------------------------------
STANDARD_FIELDS: List[str] = [
    "ExperimentID",
    "Position",
    "Timepoint",
    "ZSlice",
    "Channel",
    "SKIP",
    "UNKNOWN",
]

FIELD_COLORS: Dict[str, str] = {
    "ExperimentID": "#00C9A7",   # teal
    "Position":     "#74B9FF",   # sky
    "Timepoint":    "#FD79A8",   # rose
    "ZSlice":       "#55EFC4",   # mint
    "Channel":      "#FDCB6E",   # amber
    "SKIP":         "#636E72",   # slate
    "UNKNOWN":      "#FF6B6B",   # coral
}

FIELD_GLYPH: Dict[str, str] = {
    "ExperimentID": "🧪",
    "Position":     "📍",
    "Timepoint":    "⏱",
    "ZSlice":       "📚",
    "Channel":      "🌈",
}

STANDARD_TEMPLATE = "{ExperimentID}_p{Position}_t{Timepoint}_z{ZSlice}_w{Channel}"
STANDARD_EXAMPLE  = "251210JN03_p0191_t00001_z001_w00.tif"

IMAGE_EXTENSIONS = [".ome.tiff", ".ome.tif", ".tiff", ".tif", ".png", ".jpg", ".jpeg"]


# =============================================================================
# Stylesheet
# =============================================================================
PANEL_STYLE = """
QWidget { background:#0F1923; color:#E2EAF0;
          font-family:'Segoe UI','SF Pro Display','Helvetica Neue',sans-serif;
          font-size:14px; }
QScrollArea { border:none; background:transparent; }
QSplitter::handle { background:transparent; }

QLineEdit {
    background:#162030; border:1.5px solid #2A3A4A; border-radius:8px;
    padding:7px 11px; color:#E2EAF0; font-size:14px; }
QLineEdit:focus    { border-color:#00C9A7; }
QLineEdit:disabled { color:#6F8898; background:#101A26; border-color:#1E3040; }
QLineEdit::placeholder { color:#3A5060; }

QComboBox {
    background:#162030; border:1.5px solid #2A3A4A; border-radius:8px;
    padding:6px 11px; color:#E2EAF0; min-width:130px; font-size:14px; }
QComboBox:hover { border-color:#00C9A7; }
QComboBox::drop-down { border:none; width:22px; }
QComboBox::down-arrow {
    border-left:5px solid transparent; border-right:5px solid transparent;
    border-top:6px solid #00C9A7; width:0; height:0; margin-right:6px; }
QComboBox QAbstractItemView {
    background:#162030; border:1.5px solid #00C9A7; color:#E2EAF0;
    selection-background-color:#00C9A7; selection-color:#0F1923;
    outline:0; padding:4px; }
QComboBox QAbstractItemView::item {
    background:#162030; color:#E2EAF0;
    padding:6px 10px; min-height:22px; border:none; }
QComboBox QAbstractItemView::item:hover {
    background:#1E3040; color:#00C9A7; }
QComboBox QAbstractItemView::item:selected {
    background:#00C9A7; color:#0F1923; }

QCheckBox { spacing:8px; color:#B0C4D8; font-size:13px; }
QCheckBox::indicator {
    width:16px; height:16px; border-radius:4px;
    border:2px solid #2A3A4A; background:#162030; }
QCheckBox::indicator:checked {
    background:#00C9A7; border-color:#00C9A7; }

QTextEdit {
    background:#0A1018; border:1.5px solid #1E2E3E; border-radius:8px;
    padding:8px; color:#7ECFA0;
    font-family:'Cascadia Code','Fira Code','Consolas',monospace; font-size:12px; }

QTableWidget {
    background:#0D1820; border:1px solid #1A2A3A; border-radius:8px;
    gridline-color:#1A2A3A; color:#E2EAF0; font-size:13px; }
QTableWidget::item { padding:6px; }
QTableWidget::item:selected { background:#1A3A50; color:#00C9A7; }
QHeaderView::section {
    background:#131E2A; color:#00C9A7; font-size:11px; font-weight:700;
    letter-spacing:1px; padding:8px; border:none; border-right:1px solid #1A2A3A; }

QScrollBar:vertical   { background:#0F1923; width:8px;  border-radius:4px; }
QScrollBar:horizontal { background:#0F1923; height:8px; border-radius:4px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background:#2E4057; border-radius:4px; min-height:24px; min-width:24px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {
    background:#00C9A7; }
QScrollBar::add-line, QScrollBar::sub-line { background:none; height:0; width:0; }

QToolTip { background:#0A1520; color:#00C9A7; border:1px solid #00C9A7;
           border-radius:5px; padding:4px 8px; font-size:12px; }
"""


# ── Combo-box popup fix ─────────────────────────────────────────────────────
# On Windows, QComboBox paints each row of its drop-down popup with the
# native Vista/Win11 item delegate, which ignores most QSS properties — so
# the popup renders white-on-white and the items become invisible (e.g. the
# Role / Delimiter / Missing-tag / Action selectors).  Swapping in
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


# =============================================================================
# Small helper widgets / factories
# =============================================================================
def _section_label(text: str) -> QLabel:
    """Section header used inside cards.

    v3.1.4 — Unified with every other panel.  Previously this was the
    panel's only "cyan + small caps" header (#00C9A7, 11px, letter-spacing 2px);
    now it shares the white I/O-panel style so the Step 1 / Step 2 / …
    headings look identical across the whole application.
    """
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;padding:0 0 4px 0;"
    )
    return lbl


def _field_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet("color:#9AB6CC;font-size:13px;background:transparent;")
    return lbl


def _hint_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        "color:#5A7A92;font-size:12px;background:transparent;font-style:italic;"
    )
    lbl.setWordWrap(True)
    return lbl


class _Card(QFrame):
    """Generic rounded card container with a vertical inner layout."""

    def __init__(self, *, padding: Tuple[int, int, int, int] = (16, 14, 16, 14)) -> None:
        super().__init__()
        self.setStyleSheet(
            "QFrame{background:#131E2A;border:1px solid #1E3040;border-radius:12px;}"
        )
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(*padding)
        self._layout.setSpacing(8)

    def inner(self) -> QVBoxLayout:
        return self._layout


class _CompactBtn(QPushButton):
    """Smaller pill-shaped gradient action button used inside steps."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(30)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            """
            QPushButton{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00C9A7,stop:1 #0088FF);
                color:#0A1520;border:none;border-radius:15px;
                padding:5px 18px;font-weight:700;font-size:12px;}
            QPushButton:hover{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00E5BE,stop:1 #2299FF);}
            QPushButton:disabled{background:#1E3040;color:#3A5060;}
            """
        )


class _PrimaryBtn(QPushButton):
    """Full-width gradient button reserved for the final apply step."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)
        self.setStyleSheet(
            """
            QPushButton{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00C9A7,stop:1 #0088FF);
                color:#0A1520;border:none;border-radius:10px;
                padding:9px 22px;font-weight:800;font-size:14px;
                letter-spacing:0.6px;}
            QPushButton:hover{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00E5BE,stop:1 #2299FF);}
            QPushButton:disabled{background:#1E3040;color:#3A5060;}
            """
        )


class _GhostBtn(QPushButton):
    """Outline / secondary action button (Browse, Export, etc.)."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(30)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            """
            QPushButton{background:transparent;color:#00C9A7;
                border:1.5px solid #00C9A7;border-radius:15px;
                padding:5px 16px;font-weight:600;font-size:12px;}
            QPushButton:hover{background:rgba(0,201,167,0.10);}
            QPushButton:disabled{color:#3A5060;border-color:#3A5060;}
            """
        )


class _Divider(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.HLine)
        self.setStyleSheet("background:#1E3040;color:#1E3040;")
        self.setFixedHeight(1)


# =============================================================================
# Collapsible accordion card  (matches the Setup page disclosure style)
# =============================================================================
def _shorten_path(path: str, max_chars: int = 64) -> str:
    """Compact display variant of an absolute path."""
    path = (path or "").strip()
    if not path or len(path) <= max_chars:
        return path
    tail = path[-(max_chars - 1):]
    sep_idx = max(tail.find("/"), tail.find("\\"))
    if sep_idx > 0 and sep_idx < max_chars - 4:
        tail = tail[sep_idx:]
    return "…" + tail


class _AccordionHeader(QFrame):
    """Clickable header strip used by :class:`CollapsibleCard`."""

    clicked = pyqtSignal()

    def mousePressEvent(self, ev) -> None:  # type: ignore[override]
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)


class CollapsibleCard(QFrame):
    """Animated accordion card for optional / advanced disclosures.

    Mirrors the look of the Setup page's collapsible "Access Folder"
    section so the whole application feels consistent.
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

        # ---- clickable header ----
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
            "letter-spacing:1.2px;background:transparent;"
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

        # ---- animated body ----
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

    # ---- public API ----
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


class AccessPathChip(QFrame):
    """Compact path row: [label] [shortened path] [Open] [Copy].

    Matches the Setup page's ``ShortPathChip`` look so the Access Folder
    section feels native across the application.
    """

    def __init__(self, label_text: str, accent: str = "#00C9A7") -> None:
        super().__init__()
        self._full_path: str = ""
        self._accent = accent
        self.setStyleSheet(
            "QFrame{background:#0A1018;border:1px solid #1A2A3A;border-radius:8px;}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 7, 8, 7)
        lay.setSpacing(8)

        self.lbl = QLabel(label_text)
        self.lbl.setFixedWidth(96)
        self.lbl.setStyleSheet(
            f"color:{accent};font-size:11px;font-weight:700;"
            "letter-spacing:0.5px;background:transparent;"
        )
        self.lbl.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.path_lbl = QLabel("—")
        self.path_lbl.setStyleSheet(
            "color:#D5E0EA;font-size:12px;background:transparent;"
            "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
        )
        self.path_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self.btn_open = QPushButton("Open")
        self.btn_copy = QPushButton("Copy")
        for b, tip in (
            (self.btn_open, "Open this folder in the system file browser"),
            (self.btn_copy, "Copy the full path to the clipboard"),
        ):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(26)
            b.setMinimumWidth(58)
            b.setToolTip(tip)
            b.setStyleSheet(
                """
                QPushButton {
                    background: #162030;
                    color: #8AAABF;
                    border: 1px solid #1E3040;
                    border-radius: 6px;
                    padding: 2px 10px;
                    font-size: 11px;
                    font-weight: 600;
                }
                QPushButton:hover:!disabled {
                    background: #1E2E40;
                    color: #00C9A7;
                    border-color: #00C9A7;
                }
                QPushButton:disabled {
                    color: #3A5060;
                    border-color: #1A2A3A;
                    background: #0C1620;
                }
                """
            )
        self.btn_open.clicked.connect(self._open)
        self.btn_copy.clicked.connect(self._copy)

        lay.addWidget(self.lbl)
        lay.addWidget(self.path_lbl, 1)
        lay.addWidget(self.btn_open)
        lay.addWidget(self.btn_copy)
        self.set_path("")

    # ---- public ----
    def set_path(self, path: str, exists_hint: Optional[bool] = None) -> None:
        path = (path or "").strip()
        self._full_path = path
        if not path:
            self.path_lbl.setText("— not set —")
            self.path_lbl.setStyleSheet(
                "color:#5E7A8C;font-size:12px;font-style:italic;"
                "background:transparent;"
            )
            self.path_lbl.setToolTip("")
            self.btn_open.setEnabled(False)
            self.btn_copy.setEnabled(False)
            return
        self.path_lbl.setText(_shorten_path(path))
        self.path_lbl.setStyleSheet(
            "color:#D5E0EA;font-size:12px;background:transparent;"
            "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
        )
        self.path_lbl.setToolTip(path)
        on_disk = os.path.isdir(path) if exists_hint is None else bool(exists_hint)
        self.btn_open.setEnabled(on_disk)
        self.btn_open.setToolTip(
            "Open this folder in the system file browser" if on_disk
            else "Folder doesn't exist yet — will be created on Apply"
        )
        self.btn_copy.setEnabled(True)

    def full_path(self) -> str:
        return self._full_path

    # ---- internal ----
    def _open(self) -> None:
        if not self._full_path:
            return
        # v0.1.4: robust opener (handles Windows network drives).
        if _open_in_fm is not None:
            _open_in_fm(self._full_path, parent=self)
            return
        if os.path.isdir(self._full_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._full_path))

    def _copy(self) -> None:
        if not self._full_path:
            return
        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(self._full_path)


class _CenteredApplyBtn(QPushButton):
    """Compact, centred gradient button reserved for the final apply step."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(
            """
            QPushButton{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00C9A7,stop:1 #0088FF);
                color:#0A1520;border:none;border-radius:17px;
                padding:6px 28px;font-weight:800;font-size:13px;
                letter-spacing:0.4px;}
            QPushButton:hover{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00E5BE,stop:1 #2299FF);}
            QPushButton:disabled{background:#1E3040;color:#3A5060;}
            """
        )


# =============================================================================
# Token badge  (chip + role combo)
# =============================================================================
class TokenBadge(QWidget):
    """One token of the example file name + a dropdown for its role."""

    def __init__(self, token_text: str, index: int,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.chip = QLabel(token_text if token_text else "<empty>")
        self.chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chip.setFixedHeight(34)
        self.chip.setMinimumWidth(96)
        self.chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.chip.setToolTip(f"Part #{index + 1}: '{token_text}'")

        self.role_cb = QComboBox()
        _polish_combo(self.role_cb)
        self.role_cb.addItems(STANDARD_FIELDS)
        self.role_cb.setFixedWidth(self.chip.minimumWidth() + 30)
        self.role_cb.currentTextChanged.connect(self._update_color)
        self._update_color(self.role_cb.currentText())

        layout.addWidget(self.chip)
        layout.addWidget(self.role_cb)

    def _update_color(self, role: str) -> None:
        color = FIELD_COLORS.get(role, "#607080")
        self.chip.setStyleSheet(
            f"background:{color}22; color:{color};"
            f"border:1.5px solid {color}77; border-radius:7px;"
            "padding:0 8px; font-size:13px;"
            "font-family:'Cascadia Code','Consolas',monospace;font-weight:700;"
        )

    def get_token(self) -> str:
        return self.chip.text()

    def get_role(self) -> str:
        return self.role_cb.currentText()

    def set_role(self, role: str) -> None:
        idx = self.role_cb.findText(role)
        if idx >= 0:
            self.role_cb.setCurrentIndex(idx)
        self._update_color(self.role_cb.currentText())


# =============================================================================
# Filename heuristics and normalization
# =============================================================================
CHANNEL_PATTERNS = [
    re.compile(r"^(?:c|ch|channel|w)[ _-]*0*(\d+)$", re.IGNORECASE),
]
TIMEPOINT_PATTERNS = [
    re.compile(r"^(?:t|tp|time|timepoint|frame)[ _-]*0*(\d+)$", re.IGNORECASE),
]
ZSLICE_PATTERNS = [
    re.compile(r"^(?:z|zs|zslice|slice|plane)[ _-]*0*(\d+)$", re.IGNORECASE),
]
POSITION_PATTERNS = [
    re.compile(r"^(?:p|pos|position|roi|fov|xy|site|field)[ _-]*0*(\d+)$",
               re.IGNORECASE),
    re.compile(r"^[A-H]\d{1,2}$", re.IGNORECASE),
    re.compile(r"^\d{1,2}[A-H]$", re.IGNORECASE),
]
EXPERIMENT_PATTERNS = [
    re.compile(r"^\d{6,8}[A-Za-z0-9_-]*$"),
    re.compile(r"^(?:exp|experiment)[A-Za-z0-9_-]*$", re.IGNORECASE),
]

SAFE_SEPARATORS  = re.compile(r"[\\/:*?\"<>|\s]+")
MULTI_UNDERSCORES = re.compile(r"_+")


def sanitize_component(value: str, *, fallback: str = "NA") -> str:
    text = (value or "").strip()
    if not text:
        return fallback
    text = SAFE_SEPARATORS.sub("_", text)
    for ch in "()[]{}":
        text = text.replace(ch, "")
    text = text.replace(",", "_")
    text = MULTI_UNDERSCORES.sub("_", text).strip("._-")
    return text or fallback


def normalize_extension(ext: str) -> str:
    ext = (ext or "").strip()
    if not ext:
        return ".tif"
    if not ext.startswith("."):
        ext = "." + ext
    return ext.lower()


def parse_extension_filter(text: str) -> List[str]:
    raw = [chunk.strip() for chunk in (text or "").replace(";", ",").split(",")
           if chunk.strip()]
    return [normalize_extension(c) for c in raw] or IMAGE_EXTENSIONS[:]


def full_image_extension(name: str) -> str:
    lowered = name.lower()
    for ext in IMAGE_EXTENSIONS:
        if lowered.endswith(ext):
            return ext
    return normalize_extension(Path(name).suffix or ".tif")


def strip_full_image_extension(name: str) -> str:
    lowered = name.lower()
    for ext in IMAGE_EXTENSIONS:
        if lowered.endswith(ext):
            return name[:-len(ext)]
    suffix = Path(name).suffix
    return name[:-len(suffix)] if suffix else name


def _first_match(token: str, patterns: Sequence[re.Pattern[str]]) -> Optional[str]:
    for pat in patterns:
        m = pat.match(token)
        if m:
            return m.group(1) if m.groups() else token
    return None


def guess_roles(tokens: List[str], is_live: bool) -> List[str]:
    """Conservative first-pass guesser for common microscopy file names."""
    roles = ["UNKNOWN"] * len(tokens)
    taken: set[str] = set()

    for idx, raw in enumerate(tokens):
        token = (raw or "").strip()
        if not token:
            roles[idx] = "SKIP"
            continue
        if _first_match(token, CHANNEL_PATTERNS):
            roles[idx] = "Channel"; taken.add("Channel"); continue
        if _first_match(token, TIMEPOINT_PATTERNS):
            roles[idx] = "Timepoint"; taken.add("Timepoint"); continue
        if _first_match(token, ZSLICE_PATTERNS):
            roles[idx] = "ZSlice"; taken.add("ZSlice"); continue
        if any(p.match(token) for p in POSITION_PATTERNS):
            roles[idx] = "Position"; taken.add("Position"); continue
        if any(p.match(token) for p in EXPERIMENT_PATTERNS) and "ExperimentID" not in taken:
            roles[idx] = "ExperimentID"; taken.add("ExperimentID"); continue

    # Soft fallback - first remaining token with digits becomes ExperimentID.
    if "ExperimentID" not in taken:
        for idx, raw in enumerate(tokens):
            if roles[idx] == "UNKNOWN" and re.search(r"\d", raw or ""):
                roles[idx] = "ExperimentID"
                taken.add("ExperimentID")
                break

    if not is_live:
        # Fixed-cell data has only one timepoint - keep parsed but allow
        # implicit default; we do *not* force SKIP because the user might
        # still want to record t00001 in the standard name.
        pass

    return roles


# ----- per-field normalizers -----------------------------------------------
def _digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def normalize_position(value: str) -> Tuple[str, Optional[str]]:
    """Return zero-padded 4-digit position string (no 'p' prefix)."""
    token = (value or "").strip()
    match = _first_match(token, POSITION_PATTERNS)
    digits = match if match and match.isdigit() else _digits(token)
    if digits:
        return f"{int(digits):04d}", None
    if token:
        return "0000", f"Could not parse Position '{value}'. Using p0000."
    return "0000", None


def normalize_timepoint(value: str, *,
                        fallback_digits: int = 1) -> Tuple[str, Optional[str]]:
    """Return zero-padded 5-digit timepoint string (no 't' prefix)."""
    token = (value or "").strip()
    match = _first_match(token, TIMEPOINT_PATTERNS)
    digits = match if match and match.isdigit() else _digits(token)
    if digits:
        return f"{int(digits):05d}", None
    if token:
        return f"{fallback_digits:05d}", \
               f"Could not parse Timepoint '{value}'. Using t{fallback_digits:05d}."
    return f"{fallback_digits:05d}", None


def normalize_zslice(value: str) -> Tuple[str, Optional[str]]:
    """Return zero-padded 3-digit z-slice string (no 'z' prefix)."""
    token = (value or "").strip()
    match = _first_match(token, ZSLICE_PATTERNS)
    digits = match if match and match.isdigit() else _digits(token)
    if digits:
        return f"{int(digits):03d}", None
    if token:
        return "001", f"Could not parse ZSlice '{value}'. Using z001."
    return "001", None


def normalize_channel(value: str) -> Tuple[str, Optional[str]]:
    """Return zero-padded 2-digit channel string (no 'w' prefix)."""
    token = (value or "").strip()
    match = _first_match(token, CHANNEL_PATTERNS)
    digits = match if match and match.isdigit() else _digits(token)
    if digits:
        return f"{int(digits):02d}", None
    if token:
        return "00", f"Could not parse Channel '{value}'. Using w00."
    return "00", None


def build_standard_name(
    token_role_pairs: Sequence[Tuple[str, str]],
    is_live: bool,
    *,
    ext: str = ".tif",
    defaults: Optional[Dict[str, str]] = None,
) -> Tuple[str, List[str]]:
    """Render the tokens into the CellPolariS standard name.

    Always produces ``EID_p####_t#####_z###_w##.<ext>`` regardless of
    fixed/live cell mode - for fixed cells the timepoint defaults to
    ``t00001`` so downstream code can rely on a single, uniform schema.
    """
    defaults = dict(defaults or {})
    warnings: List[str] = []
    mapping: Dict[str, str] = {}
    counter: Counter[str] = Counter()

    for tok, role in token_role_pairs:
        if role in ("", "SKIP", "UNKNOWN"):
            continue
        counter[role] += 1
        if counter[role] > 1:
            warnings.append(
                f"Role '{role}' was assigned more than once. The last part wins.")
        mapping[role] = (tok or "").strip()

    # ExperimentID --------------------------------------------------------
    eid = mapping.get("ExperimentID") or defaults.get("ExperimentID", "")
    if not eid:
        warnings.append("Required field 'ExperimentID' is missing. Using placeholder.")
    eid = sanitize_component(eid, fallback="UNKNOWN_EID")

    # Position / ZSlice / Channel / Timepoint ----------------------------
    pos,  warn_p = normalize_position(mapping.get("Position",  ""))
    if warn_p: warnings.append(warn_p)

    zsl,  warn_z = normalize_zslice(mapping.get("ZSlice",    ""))
    if warn_z: warnings.append(warn_z)

    ch,   warn_c = normalize_channel(mapping.get("Channel",  ""))
    if warn_c: warnings.append(warn_c)

    if is_live:
        if "Timepoint" not in mapping and not defaults.get("Timepoint"):
            warnings.append(
                "Required field 'Timepoint' is missing in live-cell mode. Using t00001.")
        tp_input = mapping.get("Timepoint") or defaults.get("Timepoint", "")
        tp, warn_t = normalize_timepoint(tp_input, fallback_digits=1)
    else:
        # Fixed-cell - use parsed timepoint if present, else default to 1.
        tp_input = mapping.get("Timepoint") or defaults.get("Timepoint", "")
        tp, warn_t = normalize_timepoint(tp_input, fallback_digits=1)
    if warn_t: warnings.append(warn_t)

    parts = {
        "ExperimentID": eid,
        "Position":     pos,
        "Timepoint":    tp,
        "ZSlice":       zsl,
        "Channel":      ch,
    }
    name = STANDARD_TEMPLATE.format(**parts)
    name = MULTI_UNDERSCORES.sub("_", name).strip("._-") + normalize_extension(ext)
    return name, warnings


# =============================================================================
# Main panel
# =============================================================================
class FileOrgPanel(QWidget):
    """Compact, context-aware File Organization panel."""

    log_signal = pyqtSignal(str, str)
    stage_completed = pyqtSignal(str)

    # ------------------------------------------------------------------ ctor
    def __init__(self, console: Any = None, ctx: Any = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._console = console
        self._ctx = ctx
        self._tokens: List[TokenBadge] = []
        self._file_list: List[Path] = []
        self._is_live = False
        self._auto_src_text = ""
        self._auto_kw_text  = ""
        self._auto_out_text = ""
        self._dataset_summary: Dict[str, List[str]] = {}

        self.setStyleSheet("background:transparent;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setStyleSheet("background:transparent;")
        self._layout = QVBoxLayout(content)
        self._layout.setContentsMargins(24, 18, 24, 18)
        self._layout.setSpacing(12)

        self._build_ui()

        scroll.setWidget(content)
        outer.addWidget(scroll)

        # Hook into shared pipeline context if available.
        if self._ctx is not None and hasattr(self._ctx, "state_changed"):
            self._ctx.state_changed.connect(self._on_state_changed)
            try:
                self._on_state_changed(self._ctx.state)
            except Exception:
                pass

    # ===================================================================
    #                              UI build
    # ===================================================================
    def _build_ui(self) -> None:
        layout = self._layout

        # ----- Header -------------------------------------------------------
        # === CellPolariS single-header patch v1 ===
        # Page name comes from the host topbar (cellpolaris_gui::page_title).
        # The hint label that follows is the action subtitle for this page.
        title = QLabel("")
        title.setVisible(False)
        layout.addWidget(_hint_label(
            "Map your microscope naming convention to the CellPolariS standard "
            "format. The source folder, mode, and filters come automatically from "
            "the I-O tab. After you apply, the organized folder and dataset shape "
            "are published to every downstream panel."
        ))

        # ----- Standard format card (always visible, compact) ---------------
        layout.addWidget(self._build_format_card())

        # ----- Two-column body ---------------------------------------------
        # The RIGHT column is built first because it creates ``_entry_out``
        # (Step 6's output-folder line edit), which the LEFT column's new
        # Access-Folder card needs to read on construction.
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(12)
        splitter.setChildrenCollapsible(False)
        splitter.setStyleSheet("QSplitter::handle{background:transparent;}")

        right = self._build_right_column()
        left  = self._build_left_column()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        splitter.setSizes([560, 720])

        layout.addWidget(splitter, 1)

    # ---- standard format card ----------------------------------------------
    def _build_format_card(self) -> _Card:
        card = _Card(padding=(18, 12, 18, 12))
        card.inner().addWidget(_section_label("CellPolariS Filename Format"))

        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(14)

        fmt_label = QLabel(
            "<span style='color:#00C9A7;'>{ExperimentID}</span>"
            "<span style='color:#5A7A92;'>_</span>"
            "<span style='color:#74B9FF;'>p{Position}</span>"
            "<span style='color:#5A7A92;'>_</span>"
            "<span style='color:#FD79A8;'>t{Timepoint}</span>"
            "<span style='color:#5A7A92;'>_</span>"
            "<span style='color:#55EFC4;'>z{ZSlice}</span>"
            "<span style='color:#5A7A92;'>_</span>"
            "<span style='color:#FDCB6E;'>w{Channel}</span>"
            "<span style='color:#5A7A92;'>.tif</span>"
        )
        fmt_label.setStyleSheet(
            "font-family:'Cascadia Code','Consolas',monospace;"
            "font-size:14px;background:#0A1520;border:1px solid #1A2A3A;"
            "border-radius:7px;padding:8px 14px;")
        fmt_row.addWidget(fmt_label, 1)

        ex_label = QLabel(
            "Example:&nbsp;&nbsp;<span style='color:#7ECFA0;font-family:monospace;'>"
            f"{STANDARD_EXAMPLE}</span>")
        ex_label.setStyleSheet("color:#9AB6CC;font-size:13px;background:transparent;")
        fmt_row.addWidget(ex_label)

        card.inner().addLayout(fmt_row)
        card.inner().addWidget(_hint_label(
            "Field widths: position p<4>, timepoint t<5>, z-slice z<3>, "
            "channel w<2>. Same format for fixed-cell (t00001 default) and "
            "live-cell datasets."
        ))
        return card

    # ---- left column -------------------------------------------------------
    def _build_left_column(self) -> QWidget:
        col = QWidget()
        col.setStyleSheet("background:transparent;")
        v = QVBoxLayout(col)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        v.addWidget(self._build_step1_card())
        v.addWidget(self._build_step2_card())
        v.addWidget(self._build_step3_card())
        v.addWidget(self._build_summary_card())
        v.addWidget(self._build_access_folder_section())
        v.addStretch(1)
        return col

    # ---- right column ------------------------------------------------------
    def _build_right_column(self) -> QWidget:
        col = QWidget()
        col.setStyleSheet("background:transparent;")
        v = QVBoxLayout(col)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        v.addWidget(self._build_step4_card())
        v.addWidget(self._build_step5_card(), 1)
        v.addWidget(self._build_step6_card())
        v.addWidget(self._build_log_card())
        return col

    # ---- Step 1 - filters (source folder is auto-injected) -----------------
    def _build_step1_card(self) -> _Card:
        card = _Card()
        card.inner().addWidget(_section_label("Step 1 - Load Files"))

        # Source-folder line is read-only: it mirrors the I-O panel.
        src_row = QHBoxLayout()
        src_row.setSpacing(8)
        src_row.addWidget(_field_label("Source:"))
        self._entry_src = QLineEdit()
        self._entry_src.setPlaceholderText(
            "Auto-filled from the I / O tab (data folder).")
        self._entry_src.setReadOnly(True)
        self._entry_src.setStyleSheet(
            "QLineEdit{background:#101A26;color:#7ECFA0;font-family:monospace;"
            "font-size:13px;border:1.5px solid #1E3040;border-radius:8px;"
            "padding:7px 11px;}")
        src_row.addWidget(self._entry_src, 1)
        card.inner().addLayout(src_row)

        # Filters row.
        filt_row = QHBoxLayout()
        filt_row.setSpacing(10)

        filt_row.addWidget(_field_label("Extensions:"))
        self._entry_ext = QLineEdit(".tif, .tiff, .ome.tif, .ome.tiff, .png")
        self._entry_ext.setMinimumWidth(190)
        filt_row.addWidget(self._entry_ext)

        filt_row.addSpacing(6)
        filt_row.addWidget(_field_label("Keyword:"))
        self._entry_kw = QLineEdit()
        self._entry_kw.setPlaceholderText("DAPI, GFP, w00, control ...")
        self._entry_kw.setMinimumWidth(170)
        filt_row.addWidget(self._entry_kw, 1)

        btn_load = _CompactBtn("Load Files")
        btn_load.clicked.connect(self._load_files)
        filt_row.addWidget(btn_load)

        card.inner().addLayout(filt_row)
        return card

    # ---- Step 2 - example & delimiter --------------------------------------
    def _build_step2_card(self) -> _Card:
        card = _Card()
        card.inner().addWidget(_section_label("Step 2 - Split Filename into Parts"))

        ex_row = QHBoxLayout()
        ex_row.setSpacing(8)
        ex_row.addWidget(_field_label("Example:"))
        self._entry_example = QLineEdit()
        self._entry_example.setPlaceholderText(
            "e.g. 251210JN03_p0191_t00001_z001_w00")
        ex_row.addWidget(self._entry_example, 1)
        card.inner().addLayout(ex_row)

        delim_row = QHBoxLayout()
        delim_row.setSpacing(10)
        delim_row.addWidget(_field_label("Delimiter:"))
        self._cmb_delim = QComboBox()
        _polish_combo(self._cmb_delim)
        self._cmb_delim.addItems([
            "_  (underscore)",
            "  (space)",
            "-  (hyphen)",
            ".  (dot)",
            "Custom ...",
        ])
        self._cmb_delim.setMinimumWidth(150)
        self._cmb_delim.currentTextChanged.connect(self._on_delim_change)
        delim_row.addWidget(self._cmb_delim)

        self._entry_custom_delim = QLineEdit()
        self._entry_custom_delim.setPlaceholderText("custom")
        self._entry_custom_delim.setMaximumWidth(80)
        self._entry_custom_delim.setEnabled(False)
        delim_row.addWidget(self._entry_custom_delim)

        delim_row.addSpacing(4)
        self._chk_strip_ext = QCheckBox("Strip extension")
        self._chk_strip_ext.setChecked(True)
        delim_row.addWidget(self._chk_strip_ext)

        delim_row.addStretch(1)
        btn_split = _CompactBtn("Split into Parts")
        btn_split.clicked.connect(self._split_example)
        delim_row.addWidget(btn_split)
        card.inner().addLayout(delim_row)
        return card

    # ---- Step 3 - assign roles ---------------------------------------------
    def _build_step3_card(self) -> _Card:
        card = _Card()
        card.inner().addWidget(_section_label("Step 3 - Assign Each Part a Role"))

        self._tok_scroll = QScrollArea()
        self._tok_scroll.setWidgetResizable(True)
        self._tok_scroll.setFixedHeight(110)
        self._tok_scroll.setStyleSheet(
            "QScrollArea{border:1px solid #1E3040;border-radius:8px;"
            "background:#0D1820;}")
        self._tok_container = QWidget()
        self._tok_container.setStyleSheet("background:transparent;")
        self._tok_row = QHBoxLayout(self._tok_container)
        self._tok_row.setContentsMargins(10, 8, 10, 8)
        self._tok_row.setSpacing(10)
        self._tok_row.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._tok_scroll.setWidget(self._tok_container)
        card.inner().addWidget(self._tok_scroll)

        self._tok_placeholder = QLabel(
            "Run Step 2 to populate parts here. SKIP ignores a part, "
            "UNKNOWN parks it for later review.")
        self._tok_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tok_placeholder.setStyleSheet(
            "color:#3A5870;font-size:12px;font-style:italic;background:transparent;")
        self._tok_row.addWidget(self._tok_placeholder)

        # Missing-field fallback row -------------------------------------
        miss_row = QHBoxLayout()
        miss_row.setSpacing(8)
        miss_row.addWidget(_field_label("Missing-field fallback:"))
        self._cmb_missing = QComboBox()
        _polish_combo(self._cmb_missing)
        self._cmb_missing.addItems([
            "Use 'NA' as placeholder",
            "Use a fixed default value",
            "Review missing fields manually",
        ])
        self._cmb_missing.setMinimumWidth(220)
        miss_row.addWidget(self._cmb_missing)

        self._entry_default_val = QLineEdit()
        self._entry_default_val.setPlaceholderText("default value ...")
        self._entry_default_val.setMaximumWidth(140)
        miss_row.addWidget(self._entry_default_val)
        miss_row.addStretch(1)
        card.inner().addLayout(miss_row)
        return card

    # ---- NEW Dataset Summary card -----------------------------------------
    def _build_summary_card(self) -> _Card:
        card = _Card()
        card.inner().addWidget(_section_label("Dataset Summary"))
        card.inner().addWidget(_hint_label(
            "Auto-computed across all loaded files once parts are assigned. "
            "These counts are also published to Segmentation, Morphology, "
            "Polarity, Visualize, and Cluster."
        ))

        grid = QGridLayout()
        grid.setSpacing(10)
        self._summary_tiles: Dict[str, Tuple[QLabel, QLabel]] = {}

        order = ["ExperimentID", "Position", "Timepoint", "ZSlice", "Channel"]
        labels = {
            "ExperimentID": "Experiments",
            "Position":     "Positions",
            "Timepoint":    "Timepoints",
            "ZSlice":       "Z-Slices",
            "Channel":      "Channels",
        }
        for i, key in enumerate(order):
            tile, count_lbl, name_lbl = self._make_summary_tile(
                FIELD_GLYPH.get(key, "•"),
                labels[key],
                FIELD_COLORS.get(key, "#607080"))
            self._summary_tiles[key] = (count_lbl, name_lbl)
            grid.addWidget(tile, i // 5, i % 5)

        card.inner().addLayout(grid)
        return card

    def _make_summary_tile(self, glyph: str, label: str,
                           color: str) -> Tuple[QFrame, QLabel, QLabel]:
        tile = QFrame()
        tile.setStyleSheet(
            f"QFrame{{background:#0D1820;border:1px solid {color}55;"
            f"border-radius:10px;}}")
        tile.setMinimumWidth(108)
        v = QVBoxLayout(tile)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(2)

        head = QHBoxLayout()
        head.setSpacing(6)
        gly = QLabel(glyph)
        gly.setStyleSheet(f"color:{color};font-size:14px;background:transparent;")
        head.addWidget(gly)
        ttl = QLabel(label)
        ttl.setStyleSheet(
            "color:#9AB6CC;font-size:11px;font-weight:700;"
            "letter-spacing:1px;background:transparent;")
        head.addWidget(ttl, 1)
        v.addLayout(head)

        count = QLabel("—")
        count.setStyleSheet(
            f"color:{color};font-size:22px;font-weight:800;background:transparent;")
        v.addWidget(count)

        name = QLabel("not assigned")
        name.setStyleSheet(
            "color:#5A7A92;font-size:11px;background:transparent;")
        name.setWordWrap(True)
        v.addWidget(name)
        return tile, count, name

    # ---- NEW Access Folder (optional) collapsible -------------------------
    def _build_access_folder_section(self) -> CollapsibleCard:
        """Collapsible Source / Output chips, mirrors the Setup page.

        The body is just two ``AccessPathChip`` rows; their text is kept in
        sync with the Step 1 source folder and the Step 6 output folder by
        :meth:`_refresh_access_folder_chips`, which is called from
        ``_on_state_changed`` and after every successful apply.
        """
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        b_lay = QVBoxLayout(body)
        b_lay.setContentsMargins(0, 0, 0, 0)
        b_lay.setSpacing(8)

        b_lay.addWidget(_hint_label(
            "Quick-access to the input (source) and output folders. "
            "Click Open to reveal a folder in the system file browser, "
            "or Copy to put the full path on your clipboard."))

        self._chip_source = AccessPathChip("SOURCE", accent="#74B9FF")
        self._chip_output = AccessPathChip("OUTPUT", accent="#00C9A7")
        b_lay.addWidget(self._chip_source)
        b_lay.addWidget(self._chip_output)

        self._access_section = CollapsibleCard(
            title="ACCESS FOLDER (optional)",
            body=body,
            right_hint="Show / hide source & output paths",
            start_expanded=False,
        )

        # Live-sync chips with the line edits so users always see the truth.
        self._entry_src.textChanged.connect(
            lambda _t: self._refresh_access_folder_chips())
        self._entry_out.textChanged.connect(
            lambda _t: self._refresh_access_folder_chips())
        self._refresh_access_folder_chips()
        return self._access_section

    def _refresh_access_folder_chips(self) -> None:
        """Sync the Access Folder chips with the line-edit values."""
        if not hasattr(self, "_chip_source") or not hasattr(self, "_chip_output"):
            return
        self._chip_source.set_path(self._entry_src.text().strip())
        self._chip_output.set_path(self._entry_out.text().strip())

    # ---- Step 4 - preview --------------------------------------------------
    def _build_step4_card(self) -> _Card:
        card = _Card()
        card.inner().addWidget(_section_label("Step 4 - Preview Renamed File Names"))

        self._lbl_preview_orig = QLabel("Original:   —")
        self._lbl_preview_orig.setStyleSheet(
            "font-family:'Cascadia Code','Consolas',monospace;font-size:13px;"
            "color:#7088A0;background:#0A1018;border:1px solid #1A2A3A;"
            "border-radius:6px;padding:8px 12px;")
        card.inner().addWidget(self._lbl_preview_orig)

        self._lbl_preview_new = QLabel("Standard:   —")
        self._lbl_preview_new.setStyleSheet(
            "font-family:'Cascadia Code','Consolas',monospace;font-size:13px;"
            "color:#00C9A7;background:#0A1018;border:1px solid #00C9A755;"
            "border-radius:6px;padding:8px 12px;")
        card.inner().addWidget(self._lbl_preview_new)

        self._lbl_warnings = QLabel("Run Step 2 to see a preview.")
        self._lbl_warnings.setStyleSheet(
            "font-size:12px;color:#607080;background:transparent;")
        self._lbl_warnings.setWordWrap(True)
        card.inner().addWidget(self._lbl_warnings)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_preview = _CompactBtn("Refresh Preview")
        btn_preview.clicked.connect(self._refresh_preview)
        btn_row.addWidget(btn_preview)
        card.inner().addLayout(btn_row)
        return card

    # ---- Step 5 - batch preview with summary banner ------------------------
    def _build_step5_card(self) -> _Card:
        card = _Card()
        card.inner().addWidget(_section_label("Step 5 - Test Renaming"))

        # Professional summary banner ------------------------------------
        banner = QFrame()
        banner.setStyleSheet(
            "QFrame{background:#0A1520;border:1px solid #1E3040;border-radius:8px;}")
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(18)

        self._stat_total = self._make_stat_chip("Total", "0", "#9AB6CC")
        self._stat_ok    = self._make_stat_chip("OK",    "0", "#00C9A7")
        self._stat_warn  = self._make_stat_chip("Warnings", "0", "#F0A500")
        self._stat_dup   = self._make_stat_chip("Duplicates", "0", "#FF6B6B")
        self._stat_err   = self._make_stat_chip("Errors", "0", "#FF6B6B")

        for chip in (self._stat_total, self._stat_ok, self._stat_warn,
                     self._stat_dup, self._stat_err):
            bl.addWidget(chip)
        bl.addStretch(1)

        self._lbl_status_msg = QLabel("Awaiting Step 2 …")
        self._lbl_status_msg.setStyleSheet(
            "color:#607080;font-size:12px;font-style:italic;background:transparent;")
        bl.addWidget(self._lbl_status_msg)

        card.inner().addWidget(banner)

        # Table ----------------------------------------------------------
        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(
            ["Original File Name", "Proposed Standard Name", "Status"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setMinimumHeight(180)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
        self._table.verticalHeader().setDefaultSectionSize(26)
        card.inner().addWidget(self._table, 1)

        # Action buttons -------------------------------------------------
        btn_row = QHBoxLayout()
        btn_generate = _CompactBtn("Generate All Names")
        btn_generate.clicked.connect(self._generate_all_names)
        btn_row.addWidget(btn_generate)
        btn_export = _GhostBtn("Export Map (CSV)")
        btn_export.clicked.connect(self._export_csv)
        btn_row.addWidget(btn_export)
        btn_row.addStretch(1)
        card.inner().addLayout(btn_row)
        return card

    def _make_stat_chip(self, label: str, value: str, color: str) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        w.setMinimumWidth(72)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        lbl = QLabel(label.upper())
        lbl.setStyleSheet(
            "color:#5A7A92;font-size:10px;font-weight:700;"
            "letter-spacing:1px;background:transparent;")
        val = QLabel(value)
        val.setMinimumWidth(40)
        val.setStyleSheet(
            f"color:{color};font-size:18px;font-weight:800;background:transparent;")
        v.addWidget(lbl)
        v.addWidget(val)

        # Stash the value-label so we can update it later.
        w._value_label = val  # type: ignore[attr-defined]
        return w

    @staticmethod
    def _set_chip(chip: QWidget, value: str) -> None:
        lbl = getattr(chip, "_value_label", None)
        if isinstance(lbl, QLabel):
            lbl.setText(value)

    # ---- Step 6 - apply ----------------------------------------------------
    def _build_step6_card(self) -> _Card:
        card = _Card()
        card.inner().addWidget(_section_label("Step 6 - Output & Apply"))

        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        self._entry_out = QLineEdit()
        self._entry_out.setPlaceholderText(
            "Folder for organized files (auto-filled from I/O if blank) …")
        out_row.addWidget(self._entry_out, 1)
        btn_browse = _GhostBtn("Browse")
        btn_browse.clicked.connect(self._browse_out)
        out_row.addWidget(btn_browse)
        card.inner().addLayout(out_row)

        op_row = QHBoxLayout()
        op_row.setSpacing(8)
        op_row.addWidget(_field_label("Action:"))
        self._cmb_action = QComboBox()
        _polish_combo(self._cmb_action)
        self._cmb_action.addItems([
            "Copy with new name (safe – keeps originals)",
            "Rename in place (uses source folder as organized output)",
            "Rename + Move to output folder",
        ])
        op_row.addWidget(self._cmb_action, 1)
        card.inner().addLayout(op_row)

        btn_run = _CenteredApplyBtn("Apply Renaming to All Files")
        btn_run.clicked.connect(self._apply_rename)

        run_row = QHBoxLayout()
        run_row.addStretch(1)
        run_row.addWidget(btn_run)
        run_row.addStretch(1)
        card.inner().addLayout(run_row)
        return card

    # ---- Log card ----------------------------------------------------------
    def _build_log_card(self) -> _Card:
        card = _Card(padding=(14, 8, 14, 10))
        card.inner().setSpacing(4)
        card.inner().addWidget(_section_label("Log"))
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFixedHeight(74)
        card.inner().addWidget(self._log)
        return card

    # ===================================================================
    #                         Context integration
    # ===================================================================
    def _log_msg(self, msg: str, color: str = "#7ECFA0") -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self._log.append(
            f'<span style="color:#3A5060;">[{stamp}]</span> '
            f'<span style="color:{color};">{msg}</span>')
        self._log.ensureCursorVisible()
        if self._console is not None and hasattr(self._console, "log"):
            try:
                self._console.log(msg, color)
            except Exception:
                pass
        self.log_signal.emit(msg, color)

    def _sync_line_edit_from_context(self, widget: QLineEdit, value: str,
                                     cache_attr: str) -> None:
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

    def _on_state_changed(self, state: PipelineState) -> None:
        # Source folder: read-only mirror of I/O.
        data_folder = (getattr(state, "data_folder", "") or "").strip()
        if data_folder:
            previous = self._auto_src_text
            current = self._entry_src.text().strip()
            if not current or current == previous:
                self._entry_src.setText(data_folder)
            self._auto_src_text = data_folder

        self._sync_line_edit_from_context(
            self._entry_kw, getattr(state, "file_filter", "") or "", "_auto_kw_text")
        self._sync_line_edit_from_context(
            self._entry_out, getattr(state, "save_images_to", "") or "", "_auto_out_text")
        self._set_mode(bool(getattr(state, "is_live", False)), silent=True)

    def _set_mode(self, is_live: bool, *, silent: bool) -> None:
        changed = self._is_live != is_live
        self._is_live = is_live
        if changed and not silent:
            self._log_msg(
                f"Mode set to: {'Live Cell' if is_live else 'Fixed Cell'}",
                "#9AB6CC")
        try:
            from . import mode_bridge as _mb
            _mb.apply_ctx_mode(self, is_live)
        except Exception:
            pass
        if self._tokens:
            self._refresh_preview()

    # ===================================================================
    #                          Small UI helpers
    # ===================================================================
    def _browse_out(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self._entry_out.setText(folder)

    def _get_delimiter(self) -> str:
        text = self._cmb_delim.currentText()
        if text.startswith("_"):
            return "_"
        if text.startswith(" "):
            return " "
        if text.startswith("-"):
            return "-"
        if text.startswith("."):
            return "."
        return self._entry_custom_delim.text().strip() or "_"

    def _on_delim_change(self, text: str) -> None:
        self._entry_custom_delim.setEnabled(text.startswith("Custom"))

    def _split_tokens(self, text: str, delimiter: str) -> List[str]:
        return [part for part in text.split(delimiter) if part]

    def _keyword_terms(self) -> List[str]:
        return [p.strip().lower() for p in re.split(r"[,;]", self._entry_kw.text())
                if p.strip()]

    def _matches_keyword_filter(self, path: Path) -> bool:
        terms = self._keyword_terms()
        if not terms:
            return True
        lowered = path.name.lower()
        return any(t in lowered for t in terms)

    def _matches_extension_filter(self, path: Path,
                                  extensions: Sequence[str]) -> bool:
        lowered = path.name.lower()
        return any(lowered.endswith(ext) for ext in extensions)

    def _status_item(self, text: str, color: str,
                     tooltip: str = "") -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setForeground(QColor(color))
        if tooltip:
            item.setToolTip(tooltip)
        return item

    def _current_defaults(self) -> Dict[str, str]:
        defaults: Dict[str, str] = {}
        if self._ctx is not None and hasattr(self._ctx, "state"):
            state = self._ctx.state
            value = getattr(state, "experiment_id", "") or ""
            if value:
                defaults["ExperimentID"] = sanitize_component(value)
        if self._cmb_missing.currentText().startswith("Use a fixed"):
            fixed = sanitize_component(self._entry_default_val.text().strip(), fallback="")
            if fixed:
                defaults["__fallback__"] = fixed
        return defaults

    def _example_extension(self) -> str:
        ex = self._entry_example.text().strip()
        if ex:
            return full_image_extension(ex)
        if self._file_list:
            return full_image_extension(self._file_list[0].name)
        return parse_extension_filter(self._entry_ext.text().strip())[0]

    # ===================================================================
    #                       Step 1 - load files
    # ===================================================================
    def _load_files(self) -> None:
        folder = self._entry_src.text().strip()
        if not folder or not os.path.isdir(folder):
            self._log_msg(
                "No valid source folder yet. Set 'Data folder' in the I/O tab.",
                "#F0A500")
            return

        extensions = parse_extension_filter(self._entry_ext.text().strip())
        try:
            files = [p for p in Path(folder).iterdir()
                     if p.is_file()
                     and self._matches_extension_filter(p, extensions)
                     and self._matches_keyword_filter(p)]
        except Exception as exc:
            self._log_msg(f"Could not read source folder: {exc}", "#FF6B6B")
            return

        self._file_list = sorted(files, key=lambda p: p.name.lower())
        self._populate_table_originals()

        if not self._file_list:
            self._log_msg(
                "No files matched the current extension and keyword filters.",
                "#F0A500")
            self._update_summary_banner(total=0, ok=0, warn=0, dup=0, err=0,
                                        message="No files matched filters.")
            return

        if not self._entry_example.text().strip():
            first = self._file_list[0].name
            self._entry_example.setText(
                strip_full_image_extension(first)
                if self._chk_strip_ext.isChecked() else first)

        self._log_msg(f"Found {len(self._file_list)} matching file(s).", "#00C9A7")
        self._update_summary_banner(
            total=len(self._file_list), ok=0, warn=0, dup=0, err=0,
            message=f"{len(self._file_list)} files loaded - run Step 2 next.")
        self._compute_dataset_summary()

    def _populate_table_originals(self) -> None:
        self._table.setRowCount(0)
        for path in self._file_list:
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(path.name))
            self._table.setItem(row, 1, QTableWidgetItem("— not yet generated —"))
            self._table.setItem(row, 2, self._status_item("Pending", "#607080"))

    # ===================================================================
    #                  Step 2 / 3 - split tokens, assign roles
    # ===================================================================
    def _clear_tokens(self) -> None:
        for badge in self._tokens:
            badge.deleteLater()
        self._tokens.clear()
        self._tok_placeholder.setVisible(True)

    def _split_example(self) -> None:
        self._clear_tokens()
        example = self._entry_example.text().strip()
        if not example:
            self._log_msg("Type or load an example file name first.", "#F0A500")
            return

        target = (strip_full_image_extension(example)
                  if self._chk_strip_ext.isChecked() else example)
        raw_tokens = self._split_tokens(target, self._get_delimiter())
        if not raw_tokens:
            self._log_msg("No parts were found - check the delimiter setting.",
                          "#F0A500")
            return

        self._tok_placeholder.setVisible(False)
        roles = guess_roles(raw_tokens, self._is_live)
        for index, (token, role) in enumerate(zip(raw_tokens, roles)):
            badge = TokenBadge(token, index)
            badge.set_role(role)
            badge.role_cb.currentTextChanged.connect(self._on_role_changed)
            self._tok_row.addWidget(badge)
            self._tokens.append(badge)

        self._log_msg(
            f"Split example into {len(raw_tokens)} part(s): "
            + " | ".join(raw_tokens), "#00C9A7")
        self._refresh_preview()
        self._compute_dataset_summary()

    def _on_role_changed(self, _text: str) -> None:
        self._refresh_preview()
        self._compute_dataset_summary()

    # ===================================================================
    #                          Step 4 - preview
    # ===================================================================
    def _preview_pairs(self) -> List[Tuple[str, str]]:
        return [(b.get_token(), b.get_role()) for b in self._tokens]

    def _refresh_preview(self) -> None:
        if not self._tokens:
            self._lbl_preview_orig.setText("Original:   —")
            self._lbl_preview_new.setText("Standard:   —")
            self._lbl_warnings.setText("Run Step 2 to populate parts.")
            self._lbl_warnings.setStyleSheet(
                "font-size:12px;color:#607080;background:transparent;")
            return

        warnings_extra: List[str] = []
        if self._cmb_missing.currentText().startswith("Review missing fields"):
            warnings_extra.append(
                "Manual review mode is selected. Missing fields keep "
                "placeholders until you edit them in the table.")

        new_name, warnings = build_standard_name(
            self._preview_pairs(),
            self._is_live,
            ext=self._example_extension(),
            defaults=self._current_defaults(),
        )
        warnings.extend(warnings_extra)

        self._lbl_preview_orig.setText(
            f"Original:   {self._entry_example.text().strip() or '—'}")
        self._lbl_preview_new.setText(f"Standard:   {new_name}")
        self._lbl_warnings.setText(
            "  •  ".join(warnings) if warnings else "✓ No issues detected.")
        self._lbl_warnings.setStyleSheet(
            f"font-size:12px;color:{'#F0A500' if warnings else '#00C9A7'};"
            "background:transparent;")

    # ===================================================================
    #                Step 5 - batch generation, summary banner
    # ===================================================================
    def _tokens_for_file(self, path: Path, expected_count: int) -> List[str]:
        source = (strip_full_image_extension(path.name)
                  if self._chk_strip_ext.isChecked() else path.name)
        tokens = self._split_tokens(source, self._get_delimiter())
        while len(tokens) < expected_count:
            tokens.append("")
        return tokens[:expected_count]

    def _generate_all_names(self) -> None:
        if not self._tokens:
            self._log_msg("Assign part roles first in Steps 2 and 3.", "#F0A500")
            return
        if not self._file_list:
            self._log_msg("Load a file list first in Step 1.", "#F0A500")
            return

        roles = [b.get_role() for b in self._tokens]
        expected = len(roles)
        defaults = self._current_defaults()
        results: List[Tuple[int, str, List[str]]] = []

        for row, path in enumerate(self._file_list):
            pairs = list(zip(self._tokens_for_file(path, expected), roles))
            new_name, warnings = build_standard_name(
                pairs, self._is_live,
                ext=full_image_extension(path.name),
                defaults=defaults,
            )
            results.append((row, new_name, warnings))

        dup_counts = Counter(name for _, name, _ in results if name)
        ok_count = warn_count = dup_rows = 0

        for row, new_name, warnings in results:
            row_warns = list(warnings)
            if dup_counts.get(new_name, 0) > 1:
                row_warns.append(
                    "Duplicate proposed name detected. Edit the mapping or file "
                    "name before applying.")
                dup_rows += 1
                self._table.setItem(row, 1, self._status_item(
                    new_name, "#FF6B6B", "\n".join(row_warns)))
                self._table.setItem(row, 2, self._status_item(
                    "Duplicate", "#FF6B6B", "\n".join(row_warns)))
            elif row_warns:
                warn_count += 1
                self._table.setItem(row, 1, self._status_item(
                    new_name, "#F0A500", "\n".join(row_warns)))
                self._table.setItem(row, 2, self._status_item(
                    "Warning", "#F0A500", "\n".join(row_warns)))
            else:
                ok_count += 1
                self._table.setItem(row, 1, self._status_item(new_name, "#00C9A7"))
                self._table.setItem(row, 2, self._status_item("OK", "#00C9A7"))

        total = len(results)
        self._update_summary_banner(
            total=total, ok=ok_count, warn=warn_count, dup=dup_rows, err=0,
            message=("All clear ✓"
                     if (warn_count == 0 and dup_rows == 0)
                     else f"{warn_count + dup_rows} row(s) need attention"))

        line = (f"Names generated — total {total}, OK {ok_count}, "
                f"warnings {warn_count}, duplicates {dup_rows}.")
        self._log_msg(line, "#00C9A7" if warn_count + dup_rows == 0 else "#F0A500")

        # Refresh dataset summary now that we know what every file resolves to.
        self._compute_dataset_summary()

    def _update_summary_banner(self, *, total: int, ok: int, warn: int,
                               dup: int, err: int, message: str = "") -> None:
        self._set_chip(self._stat_total, str(total))
        self._set_chip(self._stat_ok,    str(ok))
        self._set_chip(self._stat_warn,  str(warn))
        self._set_chip(self._stat_dup,   str(dup))
        self._set_chip(self._stat_err,   str(err))
        if message:
            color = ("#00C9A7" if (warn == 0 and dup == 0 and err == 0)
                     else "#F0A500")
            self._lbl_status_msg.setText(message)
            self._lbl_status_msg.setStyleSheet(
                f"color:{color};font-size:12px;background:transparent;")

    # ===================================================================
    #                       Dataset summary (NEW)
    # ===================================================================
    def _compute_dataset_summary(self) -> None:
        """Compute unique values per role across the loaded file list and
        publish the result to PipelineContext."""
        if not self._tokens or not self._file_list:
            self._reset_summary()
            return

        roles = [b.get_role() for b in self._tokens]
        if not any(r in ("ExperimentID", "Position", "Timepoint", "ZSlice", "Channel")
                   for r in roles):
            self._reset_summary()
            return

        per_role_raw: Dict[str, List[str]] = {
            "ExperimentID": [], "Position": [], "Timepoint": [],
            "ZSlice": [], "Channel": [],
        }

        for path in self._file_list:
            tokens = self._tokens_for_file(path, len(roles))
            for tok, role in zip(tokens, roles):
                if role in per_role_raw and tok:
                    per_role_raw[role].append(tok)

        summary: Dict[str, List[str]] = {}
        normalized: Dict[str, List[str]] = {}
        for role, raw_values in per_role_raw.items():
            if role == "ExperimentID":
                norm = [sanitize_component(v) for v in raw_values]
            elif role == "Position":
                norm = [normalize_position(v)[0] for v in raw_values]
            elif role == "Timepoint":
                norm = [normalize_timepoint(v)[0] for v in raw_values]
            elif role == "ZSlice":
                norm = [normalize_zslice(v)[0] for v in raw_values]
            elif role == "Channel":
                norm = [normalize_channel(v)[0] for v in raw_values]
            else:
                norm = []
            summary[role] = sorted(set(norm))
            normalized[role] = norm

        self._dataset_summary = summary
        self._render_summary(summary)
        self._publish_dataset_summary_to_context(summary)

    def _reset_summary(self) -> None:
        self._dataset_summary = {}
        for role, (count_lbl, name_lbl) in self._summary_tiles.items():
            count_lbl.setText("—")
            name_lbl.setText("not assigned")

    def _render_summary(self, summary: Dict[str, List[str]]) -> None:
        for role, (count_lbl, name_lbl) in self._summary_tiles.items():
            values = summary.get(role, [])
            if not values:
                count_lbl.setText("—")
                name_lbl.setText("not assigned")
                continue
            count_lbl.setText(str(len(values)))
            preview = ", ".join(values[:4])
            if len(values) > 4:
                preview += f", … (+{len(values) - 4})"
            name_lbl.setText(preview)

    def _publish_dataset_summary_to_context(
            self, summary: Dict[str, List[str]]) -> None:
        """Push counts and unique values to PipelineContext, swallowing
        errors gracefully if the underlying state dataclass doesn't carry
        these fields."""
        if self._ctx is None or not hasattr(self._ctx, "update"):
            return
        payload: Dict[str, Any] = {
            "experiment_ids":    summary.get("ExperimentID", []),
            "positions":         summary.get("Position", []),
            "timepoints":        summary.get("Timepoint", []),
            "zslices":           summary.get("ZSlice", []),
            "channels":          summary.get("Channel", []),
            "num_experiments":   len(summary.get("ExperimentID", [])),
            "num_positions":     len(summary.get("Position", [])),
            "num_timepoints":    len(summary.get("Timepoint", [])),
            "num_zslices":       len(summary.get("ZSlice", [])),
            "num_channels":      len(summary.get("Channel", [])),
            "dataset_summary":   summary,
        }
        try:
            self._ctx.update(**payload)
        except TypeError:
            # Older PipelineState may reject unknown kwargs - retry one by one.
            for k, v in payload.items():
                try:
                    self._ctx.update(**{k: v})
                except Exception:
                    pass
        except Exception as exc:
            self._log_msg(
                f"Could not publish dataset summary: {exc}", "#F0A500")

    # ===================================================================
    #                            CSV export
    # ===================================================================
    def _export_csv(self) -> None:
        if self._table.rowCount() == 0:
            self._log_msg("Nothing to export yet. Generate names first.", "#F0A500")
            return
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Save Name Map", "name_map.csv", "CSV Files (*.csv)")
        if not save_path:
            return
        try:
            with open(save_path, "w", newline="", encoding="utf-8") as h:
                w = csv.writer(h)
                w.writerow(["original_name", "standard_name", "status"])
                for row in range(self._table.rowCount()):
                    w.writerow([
                        self._table.item(row, 0).text() if self._table.item(row, 0) else "",
                        self._table.item(row, 1).text() if self._table.item(row, 1) else "",
                        self._table.item(row, 2).text() if self._table.item(row, 2) else "",
                    ])
            self._log_msg(f"Name map exported to {save_path}", "#00C9A7")
        except Exception as exc:
            self._log_msg(f"CSV export failed: {exc}", "#FF6B6B")

    # ===================================================================
    #                       Step 6 - apply rename
    # ===================================================================
    def _effective_output_folder(self) -> Path:
        action = self._cmb_action.currentText().lower()
        source_folder = Path(self._entry_src.text().strip())
        out_folder = self._entry_out.text().strip()
        if "rename in place" in action:
            return source_folder
        if not out_folder:
            raise ValueError("Please set an output folder for copy or move actions.")
        return Path(out_folder)

    def _planned_destination(self, src_path: Path, new_name: str) -> Path:
        action = self._cmb_action.currentText().lower()
        if "rename in place" in action:
            return src_path.with_name(new_name)
        return self._effective_output_folder() / new_name

    def _validate_plan(self) -> Tuple[bool,
                                      List[Tuple[int, Path, Path, str]],
                                      List[str]]:
        operations: List[Tuple[int, Path, Path, str]] = []
        issues: List[str] = []

        if not self._file_list:
            return False, operations, ["No files are loaded."]
        if self._table.rowCount() == 0:
            return False, operations, ["No generated names are available."]
        if (not self._entry_src.text().strip()
                or not Path(self._entry_src.text().strip()).is_dir()):
            issues.append("Source folder is missing or invalid.")

        try:
            self._effective_output_folder()
        except Exception as exc:
            issues.append(str(exc))

        for row, src_path in enumerate(self._file_list):
            new_item = self._table.item(row, 1)
            new_name = new_item.text().strip() if new_item else ""
            if (not new_name
                    or new_name in {"— not yet generated —", "NAME_BUILD_ERROR"}):
                issues.append(f"Row {row + 1} has no valid generated file name.")
                continue
            operations.append(
                (row, src_path, self._planned_destination(src_path, new_name), new_name))

        dest_counts = Counter(str(d) for _, _, d, _ in operations)
        for _, src_path, dest_path, new_name in operations:
            if dest_counts[str(dest_path)] > 1:
                issues.append(f"Duplicate destination detected for '{new_name}'.")
            if (dest_path.exists()
                    and dest_path.resolve() != src_path.resolve()):
                issues.append(
                    f"Destination already exists and would be overwritten: "
                    f"{dest_path.name}")
        return len(issues) == 0, operations, issues

    def _apply_rename(self) -> None:
        if self._table.rowCount() == 0:
            self._log_msg("Generate names first in Step 5.", "#F0A500")
            return

        ok, operations, issues = self._validate_plan()
        if not ok:
            for issue in issues[:8]:
                self._log_msg(issue, "#FF6B6B")
            if len(issues) > 8:
                self._log_msg(f"… plus {len(issues) - 8} more issue(s).", "#FF6B6B")
            QMessageBox.warning(
                self, "File Organization",
                "Please resolve the naming/output issues before applying the "
                "batch operation.")
            return

        action = self._cmb_action.currentText().lower()
        output_root = self._effective_output_folder()
        if "copy" in action or "move" in action:
            output_root.mkdir(parents=True, exist_ok=True)

        processed = unchanged = errors = 0

        for row, src_path, dest_path, new_name in operations:
            try:
                if src_path.resolve() == dest_path.resolve():
                    unchanged += 1
                    self._table.setItem(row, 2, self._status_item(
                        "No change", "#607080"))
                    continue
                if "copy" in action:
                    shutil.copy2(src_path, dest_path)
                elif "move" in action:
                    shutil.move(str(src_path), str(dest_path))
                else:
                    src_path.rename(dest_path)
                processed += 1
                self._table.setItem(row, 2, self._status_item("Done", "#00C9A7"))
            except Exception as exc:
                errors += 1
                self._table.setItem(row, 2, self._status_item(
                    "Error", "#FF6B6B", str(exc)))
                self._log_msg(f"{src_path.name}: {exc}", "#FF6B6B")

        success = errors == 0
        organized_folder = str(output_root.resolve())

        # Refresh banner with final outcome.
        total_ops = len(operations)
        self._update_summary_banner(
            total=total_ops, ok=processed, warn=0, dup=0, err=errors,
            message=("All files organized ✓"
                     if success else f"{errors} error(s) - see log"))

        if success:
            summary = (f"Organization complete - {processed} processed"
                       + (f", {unchanged} unchanged" if unchanged else "") + ".")
            self._log_msg(summary, "#00C9A7")
        else:
            summary = f"File organization finished with {errors} error(s)."
            self._log_msg(summary, "#F0A500")

        self._on_done(success, summary,
                      organized_folder=organized_folder if success else "")

    def _on_done(self, success: bool, summary: str, *,
                 organized_folder: str) -> None:
        if not success or not organized_folder:
            return

        if (not self._entry_out.text().strip()
                and "rename in place" not in self._cmb_action.currentText().lower()):
            self._entry_out.setText(organized_folder)

        if self._ctx is not None and hasattr(self._ctx, "update"):
            try:
                state = getattr(self._ctx, "state", None)
                previous_folder = (getattr(state, "organized_folder", "")
                                   if state is not None else "")
                downstream_done = False
                if state is not None:
                    stage_done = getattr(state, "stage_done", {}) or {}
                    downstream_done = any(
                        stage_done.get(k, False)
                        for k in ("segmentation", "morphology", "polarity"))
                if (previous_folder and previous_folder != organized_folder
                        and downstream_done
                        and hasattr(self._ctx, "reset_downstream")):
                    self._ctx.reset_downstream("segmentation")
                self._ctx.update(organized_folder=organized_folder)
                # Re-publish dataset summary now that organization is done.
                if self._dataset_summary:
                    self._publish_dataset_summary_to_context(self._dataset_summary)
                if hasattr(self._ctx, "mark_done"):
                    self._ctx.mark_done("file_org")
            except Exception as exc:
                self._log_msg(
                    f"Could not publish File Organization output to shared "
                    f"context: {exc}", "#F0A500")
            else:
                self._log_msg(
                    "Shared workflow context updated. Segmentation can now "
                    "auto-fill from the organized folder and dataset summary.",
                    "#00C9A7")

        self.stage_completed.emit(organized_folder)


# =============================================================================
# Standalone test entry point
# =============================================================================
if __name__ == "__main__":  # pragma: no cover
    import sys

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(PANEL_STYLE)

    window = QWidget()
    window.setWindowTitle("CellPolariS - File Organization Panel (v3)")
    window.resize(1380, 860)
    layout = QVBoxLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(FileOrgPanel())
    window.show()
    sys.exit(app.exec())
