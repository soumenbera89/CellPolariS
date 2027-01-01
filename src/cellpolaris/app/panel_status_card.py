"""
panel_status_card.py
====================
Shared **status card** used at the top of every workflow panel.

Background
----------
The I/O Configuration panel already renders a polished ``AnalysisSummaryCard``
at the top of the page (analysis name, mode pill, input chip, workspace chip,
status footer).  Every other workflow panel — Segmentation, Morphology,
Polarity, Visualization, Clustering — used to invent its own header
elements: an inline handoff label here, a connection banner there, a status
chip somewhere else.  The visual inconsistency was the user-facing symptom
of a deeper duplication problem.

This module provides a single, generic widget — ``PanelStatusCard`` — that
mirrors ``AnalysisSummaryCard``'s look but is parameterised by the stage:

  * **Stage label**          e.g. "SEGMENTATION", "MORPHOLOGY CORRECTION"
  * **State pill**           NOT STARTED / READY / RUNNING / DONE / SKIPPED / ERROR
  * **Input chip**           any folder/CSV the stage *reads*
  * **Output chip**          any folder/CSV the stage *writes*
  * **Status footer**        one-line message that mirrors the validation
                             or run-result, colour-coded to the state

A panel uses it like::

    from panel_status_card import PanelStatusCard, PanelState

    self._status_card = PanelStatusCard("SEGMENTATION", input_label="INPUT", output_label="MASKS")
    L.addWidget(self._status_card)
    ...
    self._status_card.update_from(
        state=PanelState.RUNNING,
        input_path=in_folder,
        output_path=out_folder,
        status_text="Generating masks …",
    )

Design notes
------------
* The card is a ``QFrame`` (NOT a ``Card`` subclass).  ``Card`` lives in
  ``cellpolaris_gui.py``; the workflow panels are imported *by*
  ``cellpolaris_gui``, so depending the other direction would create a
  circular import.  Styling is hand-rolled to match ``Card`` exactly.
* The path-chip is a small, self-contained widget with the same
  ``Open`` + ``Copy`` API as ``ShortPathChip`` in the host module.  It is
  re-implemented here for the same circular-import reason.
* All colours come from the project palette already used in
  ``panel_header.py`` and ``pipeline_context.py``.
* The single ``update_from(…)`` method is the only public mutator.  It is
  keyword-only and every argument is optional so panels can update just
  what's changed without re-passing the rest.
"""

from __future__ import annotations

import os
from enum import Enum
from typing import Optional

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# v0.1.4: robust folder opener — handles mapped Z: drives etc.
try:
    from .path_open_helper import open_in_file_manager as _open_in_fm
except Exception:                                                    # pragma: no cover
    _open_in_fm = None


# ─────────────────────────────────────────────────────────────────────────
#  Palette  (mirrors panel_header / pipeline_context / cellpolaris_gui)
# ─────────────────────────────────────────────────────────────────────────
_CLR_CARD_BG     = "#131E2A"
_CLR_CARD_BORDER = "#1E3040"
_CLR_CHIP_BG     = "#0A1018"
_CLR_CHIP_BORDER = "#1A2A3A"

_CLR_TITLE       = "#E2EAF0"
_CLR_TEXT        = "#D5E0EA"
_CLR_MUTED       = "#5E7A8C"
_CLR_HINT        = "#8AAABF"

_CLR_TEAL        = "#00C9A7"
_CLR_AMBER       = "#F0A500"
_CLR_RED         = "#FF6B6B"
_CLR_BLUE        = "#2299FF"
_CLR_GREY        = "#607080"


# ─────────────────────────────────────────────────────────────────────────
#  State enum
# ─────────────────────────────────────────────────────────────────────────
class PanelState(Enum):
    """Lifecycle states a workflow panel can be in."""

    NOT_STARTED = "not_started"
    READY       = "ready"
    RUNNING     = "running"
    DONE        = "done"
    SKIPPED     = "skipped"
    ERROR       = "error"


# Visual style for each state (pill label, accent colour).
_STATE_VISUAL = {
    PanelState.NOT_STARTED: ("NOT STARTED", _CLR_GREY),
    PanelState.READY:       ("READY",       _CLR_BLUE),
    PanelState.RUNNING:     ("RUNNING",     _CLR_AMBER),
    PanelState.DONE:        ("DONE",        _CLR_TEAL),
    PanelState.SKIPPED:     ("SKIPPED",     _CLR_GREY),
    PanelState.ERROR:       ("ERROR",       _CLR_RED),
}

# Friendly default footer message for each state.
_STATE_DEFAULT_MESSAGE = {
    PanelState.NOT_STARTED: "Waiting for upstream stage output …",
    PanelState.READY:       "Ready to run.",
    PanelState.RUNNING:     "Stage running — please wait …",
    PanelState.DONE:        "Stage complete.",
    PanelState.SKIPPED:     "Stage skipped — upstream output forwarded downstream.",
    PanelState.ERROR:       "Stage failed — see log for details.",
}


# ─────────────────────────────────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────────────────────────────────
def _shorten_path(path: str, max_chars: int = 56) -> str:
    """Render a long absolute path as ``…/parent/leaf`` for display."""
    if not path:
        return "—"
    if len(path) <= max_chars:
        return path
    tail = path[-(max_chars - 1):]
    sep_idx = tail.find(os.sep)
    if sep_idx > 0 and sep_idx < max_chars - 4:
        tail = tail[sep_idx:]
    return "…" + tail


# ─────────────────────────────────────────────────────────────────────────
#  PathChip  — minimal Open/Copy chip
# ─────────────────────────────────────────────────────────────────────────
class _PathChip(QFrame):
    """
    Compact path row: ``[label]   shortened path   [Open]  [Copy]``.

    Functionally equivalent to ``ShortPathChip`` in ``cellpolaris_gui`` but
    self-contained so this module can be imported by panels without pulling
    in the host module.
    """

    def __init__(self, label_text: str, accent: str = _CLR_TEAL):
        super().__init__()
        self._full_path: str = ""
        self._accent     = accent

        self.setStyleSheet(
            f"QFrame{{background:{_CLR_CHIP_BG};"
            f"border:1px solid {_CLR_CHIP_BORDER};"
            f"border-radius:8px;}}"
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 7, 8, 7)
        lay.setSpacing(8)

        self.lbl = QLabel(label_text)
        self.lbl.setFixedWidth(96)
        self.lbl.setStyleSheet(
            f"color:{accent};font-size:11px;font-weight:700;"
            "letter-spacing:0.5px;background:transparent;border:none;"
        )
        self.lbl.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.path_lbl = QLabel("—")
        self.path_lbl.setStyleSheet(
            f"color:{_CLR_TEXT};font-size:12px;background:transparent;border:none;"
            "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
        )
        self.path_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        _btn_css = (
            "QPushButton{background:#162030;color:#8AAABF;"
            "border:1px solid #1E3040;border-radius:6px;"
            "padding:2px 10px;font-size:11px;font-weight:600;}"
            "QPushButton:hover:!disabled{background:#1E2E40;"
            f"color:{_CLR_TEAL};border-color:{_CLR_TEAL};}}"
            "QPushButton:disabled{color:#3A5060;"
            "border-color:#1A2A3A;background:#0C1620;}"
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
            b.setStyleSheet(_btn_css)
        self.btn_open.clicked.connect(self._open)
        self.btn_copy.clicked.connect(self._copy)

        lay.addWidget(self.lbl)
        lay.addWidget(self.path_lbl, 1)
        lay.addWidget(self.btn_open)
        lay.addWidget(self.btn_copy)

        self.set_path("")

    # ---- public ----------------------------------------------------------
    def set_label(self, text: str) -> None:
        self.lbl.setText(text)

    def set_path(self, path: str, exists_hint: Optional[bool] = None) -> None:
        path = (path or "").strip()
        self._full_path = path
        if not path:
            self.path_lbl.setText("— not set —")
            self.path_lbl.setStyleSheet(
                f"color:{_CLR_MUTED};font-size:12px;font-style:italic;"
                "background:transparent;border:none;"
            )
            self.path_lbl.setToolTip("")
            self.btn_open.setEnabled(False)
            self.btn_copy.setEnabled(False)
            return

        self.path_lbl.setText(_shorten_path(path))
        self.path_lbl.setStyleSheet(
            f"color:{_CLR_TEXT};font-size:12px;background:transparent;border:none;"
            "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
        )
        self.path_lbl.setToolTip(path)
        # If the caller knows whether the path exists, use that; else probe disk.
        if exists_hint is None:
            on_disk = os.path.isdir(path) or os.path.isfile(path)
        else:
            on_disk = bool(exists_hint)
        self.btn_open.setEnabled(on_disk)
        self.btn_open.setToolTip(
            "Open this folder in the system file browser"
            if on_disk
            else "Path doesn't exist yet — will be created by this stage"
        )
        self.btn_copy.setEnabled(True)

    def full_path(self) -> str:
        return self._full_path

    # ---- internal --------------------------------------------------------
    def _open(self) -> None:
        if not self._full_path:
            return
        # v0.1.4: robust opener — handles file→parent-folder fallback
        # and Windows network drives.  The helper does the file→parent
        # promotion internally, so we just pass the original path.
        if _open_in_fm is not None:
            _open_in_fm(self._full_path, parent=self)
            return
        target = self._full_path
        # If the path is a file, open its parent folder so users get
        # context (the file gets revealed by the system file manager).
        if os.path.isfile(target):
            parent = os.path.dirname(target)
            if parent:
                target = parent
        if os.path.isdir(target):
            QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def _copy(self) -> None:
        if not self._full_path:
            return
        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(self._full_path)


# ─────────────────────────────────────────────────────────────────────────
#  PanelStatusCard
# ─────────────────────────────────────────────────────────────────────────
def _pill_css(color: str) -> str:
    """CSS for the colour-coded state pill (matches AnalysisSummaryCard pills)."""
    return (
        f"color:{color};background:{color}22;"
        f"border:1px solid {color}55;border-radius:10px;"
        f"padding:3px 12px;font-size:11px;font-weight:800;"
        f"letter-spacing:1px;"
    )


class PanelStatusCard(QFrame):
    """
    Generic status card placed at the top of every workflow panel.

    Layout::

        ┌─────────────────────────────────────────────────────────┐
        │  STAGE LABEL                                  [ STATE ] │
        │  (one-line subtitle / instruction)                      │
        │  ───────────────────────────────────────────────────── │
        │  INPUT   …/path/to/input          [ Open ][ Copy ]      │
        │  OUTPUT  …/path/to/output         [ Open ][ Copy ]      │
        │                                                         │
        │  status footer text                                     │
        └─────────────────────────────────────────────────────────┘

    Parameters
    ----------
    stage_label   : display text for the top-left title (e.g. "SEGMENTATION")
    subtitle      : one-line description shown below the title (optional)
    input_label   : label text on the input chip (default: "INPUT")
    output_label  : label text on the output chip (default: "OUTPUT")
    accent        : accent colour for the chip labels (default: teal)
    show_input    : set False to hide the input chip (rarely needed)
    show_output   : set False to hide the output chip (rarely needed)
    """

    def __init__(
        self,
        stage_label:  str,
        subtitle:     Optional[str] = None,
        input_label:  str = "INPUT",
        output_label: str = "OUTPUT",
        accent:       str = _CLR_TEAL,
        show_input:   bool = True,
        show_output:  bool = True,
        parent:       Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._state: PanelState = PanelState.NOT_STARTED
        self._accent = accent

        # Card frame styling — must match Card() in cellpolaris_gui.py
        self.setStyleSheet(
            f"PanelStatusCard{{background-color:{_CLR_CARD_BG};"
            f"border:1px solid {_CLR_CARD_BORDER};"
            f"border-radius:12px;}}"
        )
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        # ── Header row: stage label + state pill ─────────────────────────
        head_row = QHBoxLayout()
        head_row.setSpacing(10)

        self._title_lbl = QLabel(stage_label.upper())
        self._title_lbl.setStyleSheet(
            f"color:{_CLR_TITLE};font-size:13px;font-weight:800;"
            "letter-spacing:1px;background:transparent;border:none;"
        )
        head_row.addWidget(self._title_lbl)
        head_row.addStretch()

        self._state_pill = QLabel(_STATE_VISUAL[PanelState.NOT_STARTED][0])
        self._state_pill.setStyleSheet(_pill_css(_CLR_GREY))
        self._state_pill.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum
        )
        head_row.addWidget(self._state_pill)
        root.addLayout(head_row)

        # ── Optional subtitle ────────────────────────────────────────────
        self._subtitle_lbl = QLabel(subtitle or "")
        self._subtitle_lbl.setWordWrap(True)
        self._subtitle_lbl.setStyleSheet(
            f"color:{_CLR_MUTED};font-size:11px;font-style:italic;"
            "background:transparent;border:none;"
        )
        self._subtitle_lbl.setVisible(bool(subtitle))
        root.addWidget(self._subtitle_lbl)

        # ── Separator ─────────────────────────────────────────────────────
        spacer = QFrame()
        spacer.setFrameShape(QFrame.Shape.HLine)
        spacer.setStyleSheet(f"background:{_CLR_CARD_BORDER};max-height:1px;border:none;")
        root.addWidget(spacer)

        # ── Path chips ───────────────────────────────────────────────────
        self.input_chip  = _PathChip(input_label,  accent=accent)
        self.output_chip = _PathChip(output_label, accent=accent)
        self.input_chip.setVisible(show_input)
        self.output_chip.setVisible(show_output)
        root.addWidget(self.input_chip)
        root.addWidget(self.output_chip)

        # ── Status footer ────────────────────────────────────────────────
        self._status_lbl = QLabel(_STATE_DEFAULT_MESSAGE[PanelState.NOT_STARTED])
        self._status_lbl.setStyleSheet(
            f"color:{_CLR_HINT};font-size:12px;background:transparent;border:none;"
            "padding-top:2px;"
        )
        self._status_lbl.setWordWrap(True)
        root.addWidget(self._status_lbl)

    # ── public API ────────────────────────────────────────────────────────
    def state(self) -> PanelState:
        """Return the current panel state."""
        return self._state

    def set_subtitle(self, text: str) -> None:
        """Update (or clear) the subtitle line."""
        self._subtitle_lbl.setText(text or "")
        self._subtitle_lbl.setVisible(bool(text))

    def set_stage_label(self, text: str) -> None:
        """Rename the stage (rarely needed; use at construction time)."""
        self._title_lbl.setText(text.upper())

    def update_from(
        self,
        *,
        state:         Optional[PanelState] = None,
        input_path:    Optional[str] = None,
        output_path:   Optional[str] = None,
        input_label:   Optional[str] = None,
        output_label:  Optional[str] = None,
        status_text:   Optional[str] = None,
        status_color:  Optional[str] = None,
        input_exists:  Optional[bool] = None,
        output_exists: Optional[bool] = None,
    ) -> None:
        """
        Single entry point — panels call this when anything changes.

        Every argument is optional and keyword-only.  Pass only the things
        that have changed; the rest stay as they were.

        ``state`` (when provided) drives:
          * the colour and label of the state pill;
          * the default footer text + colour, unless ``status_text`` /
            ``status_color`` are explicitly supplied.

        ``input_path`` / ``output_path``:
          * Pass an empty string to clear the chip;
          * Pass a value to update it. Use ``input_exists`` / ``output_exists``
            to override the on-disk probe (useful when the path will be
            created at the *next* step and shouldn't show as missing).
        """
        if state is not None:
            self._state = state
            pill_text, pill_color = _STATE_VISUAL[state]
            self._state_pill.setText(pill_text)
            self._state_pill.setStyleSheet(_pill_css(pill_color))

            # If the caller didn't override the footer, fall back to a
            # sensible default that mirrors the new state.
            if status_text is None:
                status_text = _STATE_DEFAULT_MESSAGE[state]
            if status_color is None:
                status_color = pill_color

        if input_label is not None:
            self.input_chip.set_label(input_label)
        if output_label is not None:
            self.output_chip.set_label(output_label)

        if input_path is not None:
            self.input_chip.set_path(input_path, exists_hint=input_exists)
        if output_path is not None:
            self.output_chip.set_path(output_path, exists_hint=output_exists)

        if status_text is not None:
            self._status_lbl.setText(status_text)
            color = status_color or _CLR_HINT
            self._status_lbl.setStyleSheet(
                f"color:{color};font-size:12px;background:transparent;"
                "border:none;padding-top:2px;"
            )

    # ── compatibility shims ──────────────────────────────────────────────
    @property
    def status_label(self) -> QLabel:
        """Direct access to the footer label (rarely needed)."""
        return self._status_lbl

    @property
    def state_pill(self) -> QLabel:
        """Direct access to the state pill (for tests / introspection)."""
        return self._state_pill


# ─────────────────────────────────────────────────────────────────────────
#  Convenience: map a PipelineState/stage to a PanelState
# ─────────────────────────────────────────────────────────────────────────
def derive_state_from_context(
    state_obj,
    stage_key: str,
    *,
    has_input: bool,
    is_running: bool = False,
    has_error: bool = False,
    skipped_attr: Optional[str] = None,
) -> PanelState:
    """
    Helper that converts a ``PipelineState`` snapshot into a ``PanelState``.

    Parameters
    ----------
    state_obj
        The current ``PipelineState`` (from ``ctx.state``).  May be ``None``.
    stage_key
        Key inside ``state_obj.stage_done`` to look up (``"segmentation"``,
        ``"morphology"`` …).
    has_input
        Whether the panel currently has a non-empty input folder configured.
        Used to distinguish NOT_STARTED (no input yet) from READY (input set
        but stage not yet run).
    is_running
        Set to ``True`` while the worker thread is running.
    has_error
        Set to ``True`` when the last run produced an error.
    skipped_attr
        Optional attribute name on ``state_obj`` (e.g. ``"morphology_skipped"``)
        whose truthiness short-circuits to ``SKIPPED``.

    Returns
    -------
    PanelState
    """
    if has_error:
        return PanelState.ERROR
    if is_running:
        return PanelState.RUNNING

    if skipped_attr and state_obj is not None:
        if bool(getattr(state_obj, skipped_attr, False)):
            return PanelState.SKIPPED

    if state_obj is not None:
        stage_done = getattr(state_obj, "stage_done", None) or {}
        if isinstance(stage_done, dict) and stage_done.get(stage_key, False):
            return PanelState.DONE

    return PanelState.READY if has_input else PanelState.NOT_STARTED
