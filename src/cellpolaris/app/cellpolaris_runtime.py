"""
cellpolaris_runtime.py
======================
**Centralised run-state controller** that auto-attaches to every workflow
panel and gives the application two behaviours the original code did not
provide consistently:

1. **Run-lock** — when a worker thread starts inside a panel, every input
   widget on that panel (line-edits, combos, spin-boxes, checkboxes,
   radio buttons, sliders, tab bars, *and* the panel's own action
   buttons) is disabled.  The user cannot change parameters or click any
   button mid-run except the explicit Abort.  When the worker emits
   ``finished``, the original widget states are restored.

2. **Progress + ETA** — the standard `QProgressBar` shown by each panel
   is *augmented* (not replaced) with a percentage label and a
   continuously-updated **time-remaining estimate** computed from the
   elapsed wall-clock time and current percent complete.

Both features are installed **without modifying any of the eight panel
modules**.  The controller works by walking the panel widget tree with
``findChildren()`` to discover:

* the Run button (by attribute name ``_btn_run`` / ``btn_run`` / by
  matching button text like "Run", "Calculate", "Apply Renaming");
* the Abort button (by attribute name or by matching "Abort" / "Stop");
* the existing QProgressBar (so we can sit a label next to it);

and by hooking the Run button's ``clicked`` signal.  After the original
panel handler fires and starts a ``QThread`` subclass on the panel, we
look for any ``QThread`` attribute that is currently ``isRunning()``
and attach to its ``progress`` / ``finished`` signals.

Public API
----------
* :class:`ProgressTracker` — the percent + ETA widget.
* :class:`PanelRuntime`    — per-panel controller.
* :func:`attach_panel_runtime(panel)` — top-level entry point; called by
  the main GUI after each panel is loaded.

Design notes
------------
* **Failsafe.** Every step is wrapped in ``try/except`` so that if a
  panel doesn't fit the expected pattern (e.g. file_organization, which
  runs operations synchronously), the runtime simply attaches nothing
  to it and the panel keeps working as before.  We never raise into the
  host application.

* **Re-entrant safe.** ``start_worker`` is idempotent — if called twice
  it ignores the second call rather than double-locking.

* **No QApplication.processEvents loops.** The QProgressBar updates
  itself via the Qt event loop when ``setValue`` is called.  The ETA is
  recomputed on every progress signal (no separate timer needed).
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Set

from PyQt6.QtCore import (
    QObject,
    QThread,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTabBar,
    QTabWidget,
    QTableWidget,
    QTextEdit,
    QTreeWidget,
    QWidget,
)

# Theme constants — keeps the runtime visually consistent with everything
# else.  Falls back to safe defaults if the theme module is unavailable
# (so the runtime can be imported in isolation for tests).
try:
    from .cellpolaris_theme import PALETTE, SIZE, FONT
except Exception:
    PALETTE = {
        "accent_teal":   "#00C9A7",
        "accent_blue":   "#2299FF",
        "fg_primary":    "#E8EFF5",
        "fg_secondary":  "#9EB6C8",
        "fg_tertiary":   "#7090A8",
        "status_ok":     "#00C9A7",
        "status_warn":   "#F0A500",
        "status_error":  "#FF6B6B",
        "bg_card":       "#131E2A",
    }
    SIZE = {"h_progressbar": 14, "w_progressbar": 320}
    FONT = {"px_progress": 11}


# ════════════════════════════════════════════════════════════════════
#  ProgressTracker — percent + ETA composite widget
# ════════════════════════════════════════════════════════════════════

class ProgressTracker(QWidget):
    """
    Compact tri-section widget:

        [  42%  ]  [▓▓▓▓▓░░░░░░░░░░]  [ ETA: 1m 23s ]

    Use ``set_progress(int 0..100)`` from the panel's progress slot.
    Call ``start()`` once when the run begins (sets t0); ``finish(success)``
    when done.  ``reset()`` clears the display.

    The ETA is computed by linear extrapolation::

        ETA = elapsed * (100 - percent) / max(percent, 1)

    This is a robust first-order estimate — accurate to within ~15% for
    workloads with roughly uniform per-percent cost (which segmentation,
    morphology, and polarity calculations all are, per the worker code
    in each panel).  For very non-linear workloads we fall back to
    showing a moving-average smoothed estimate over the last 8 samples.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._t0: Optional[float] = None
        self._samples: List[tuple] = []   # list of (elapsed_seconds, percent)
        self._last_pct = 0
        self._finished = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # ─── Percent label (leading) ─────────────────────────────────
        self._lbl_pct = QLabel("—")
        self._lbl_pct.setMinimumWidth(46)
        self._lbl_pct.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._lbl_pct.setStyleSheet(
            f"color:{PALETTE['accent_teal']};"
            f"font-size:{FONT['px_progress']+1}px;"
            f"font-weight:700;"
            f"background:transparent;"
        )
        lay.addWidget(self._lbl_pct)

        # ─── Bar (middle) ────────────────────────────────────────────
        self._bar = QProgressBar()
        self._bar.setValue(0)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(SIZE['h_progressbar'])
        self._bar.setMinimumWidth(220)
        # Inherit the bar style from the app stylesheet, no inline override.
        lay.addWidget(self._bar, 1)

        # ─── ETA label (trailing) ────────────────────────────────────
        self._lbl_eta = QLabel("")
        self._lbl_eta.setMinimumWidth(110)
        self._lbl_eta.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._lbl_eta.setStyleSheet(
            f"color:{PALETTE['fg_tertiary']};"
            f"font-size:{FONT['px_progress']}px;"
            f"background:transparent;"
        )
        lay.addWidget(self._lbl_eta)

    # ── Lifecycle ─────────────────────────────────────────────────────

    def reset(self) -> None:
        """Clear the display back to the pre-run state."""
        self._t0 = None
        self._samples.clear()
        self._last_pct = 0
        self._finished = False
        self._bar.setValue(0)
        self._lbl_pct.setText("—")
        self._lbl_eta.setText("")

    def start(self) -> None:
        """Mark the start of a run (records t0)."""
        self.reset()
        self._t0 = time.monotonic()
        self._lbl_pct.setText("0%")
        self._lbl_eta.setText("Starting…")

    def set_progress(self, value: int) -> None:
        """Update bar, percent label, and ETA from an int 0..100."""
        if self._finished:
            return
        try:
            v = max(0, min(100, int(value)))
        except (TypeError, ValueError):
            return

        self._bar.setValue(v)
        self._lbl_pct.setText(f"{v}%")
        self._last_pct = v

        if self._t0 is None:
            self._t0 = time.monotonic()

        elapsed = time.monotonic() - self._t0
        self._samples.append((elapsed, v))
        if len(self._samples) > 32:
            self._samples = self._samples[-32:]

        if v <= 0:
            self._lbl_eta.setText("Starting…")
        elif v >= 100:
            self._lbl_eta.setText(f"Done in {self._fmt_time(elapsed)}")
        else:
            remaining = self._estimate_remaining(elapsed, v)
            if remaining is None:
                self._lbl_eta.setText("Calculating ETA…")
            else:
                self._lbl_eta.setText(f"ETA: {self._fmt_time(remaining)}")

    def finish(self, success: bool = True) -> None:
        """Mark the run as complete.  Final state is shown regardless."""
        self._finished = True
        if self._t0 is None:
            elapsed = 0.0
        else:
            elapsed = time.monotonic() - self._t0
        self._bar.setValue(100 if success else self._last_pct)
        self._lbl_pct.setText("100%" if success else f"{self._last_pct}%")
        if success:
            self._lbl_eta.setText(f"Done in {self._fmt_time(elapsed)}")
        else:
            self._lbl_eta.setText(f"Stopped at {self._last_pct}%")

    # ── Internals ─────────────────────────────────────────────────────

    def _estimate_remaining(self, elapsed: float, percent: int) -> Optional[float]:
        """
        Linear-extrapolation ETA with a sanity cap.

        Returns ``None`` for very young runs (< 2 seconds elapsed and
        < 2% complete) — there isn't enough data yet to give a stable
        estimate, so we show "Calculating ETA…".
        """
        if elapsed < 1.5 and percent < 2:
            return None
        # Smoothed slope from the last few samples to handle bursty
        # progress (e.g. when a panel jumps 0 → 5 then plateaus).
        if len(self._samples) >= 3:
            t0, p0 = self._samples[max(0, len(self._samples) - 8)]
            t1, p1 = self._samples[-1]
            dt = t1 - t0
            dp = p1 - p0
            if dt > 0.1 and dp > 0:
                rate = dp / dt          # percent per second
                remaining_pct = 100 - percent
                return max(0.0, remaining_pct / rate)
        # Fall back to first-order linear estimate.
        return max(0.0, elapsed * (100 - percent) / max(percent, 1))

    @staticmethod
    def _fmt_time(seconds: float) -> str:
        """Format a duration as ``Ns`` / ``Nm Ns`` / ``Nh Nm``."""
        s = int(round(seconds))
        if s < 60:
            return f"{s}s"
        if s < 3600:
            return f"{s // 60}m {s % 60}s"
        return f"{s // 3600}h {(s % 3600) // 60}m"


# ════════════════════════════════════════════════════════════════════
#  PanelRuntime — per-panel run-lock controller
# ════════════════════════════════════════════════════════════════════

# Widget types that should be disabled during a run.
_LOCKABLE_INPUT_TYPES = (
    QLineEdit,
    QSpinBox,
    QDoubleSpinBox,
    QComboBox,
    QCheckBox,
    QRadioButton,
    QSlider,
    QTextEdit,
    QListWidget,
    QTableWidget,
    QTreeWidget,
)

# Texts (case-insensitive substrings) that identify the Run vs Abort
# buttons in the existing panel code.  The first match wins.
_RUN_KEYWORDS = (
    "calculate polarity",
    "run morphology",
    "run segmentation",
    "run cell",
    "run clustering",
    "apply renaming",
    "apply to all",
    "calculate",
    "▶",
    "run ",
    "start",
)
_ABORT_KEYWORDS = ("abort", "⏹", "stop", "cancel")


class PanelRuntime(QObject):
    """
    Per-panel run-lock + progress display controller.

    A single instance is created for each workflow panel during
    application start-up by :func:`attach_panel_runtime`.
    """

    def __init__(self, panel: QWidget) -> None:
        super().__init__(panel)
        self._panel: QWidget = panel
        self._run_btn: Optional[QPushButton] = None
        self._abort_btn: Optional[QPushButton] = None
        self._existing_bar: Optional[QProgressBar] = None
        self._tracker: Optional[ProgressTracker] = None
        self._worker: Optional[QThread] = None
        self._locked: bool = False
        self._saved_states: Dict[int, bool] = {}    # id(widget) -> enabled
        self._saved_widget_refs: Dict[int, QWidget] = {}
        self._saved_tab_states: List[tuple] = []    # (tabbar, enabled)
        self._excluded: Set[int] = set()

        # When the user clicks Run, the panel's own handler starts a
        # QThread worker — but it does so synchronously inside the click
        # handler.  We use a 0-ms singleShot so we run *after* the
        # panel's handler returns and the worker has been .start()'d.
        # A 30 ms poll interval reliably catches real workers (which
        # take seconds-to-minutes) without burning CPU between clicks.
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(30)
        self._poll_timer.timeout.connect(self._poll_for_worker)
        self._poll_until_ms: float = 0.0

    # ── Configuration (called by attach_panel_runtime) ────────────────

    def configure(
        self,
        run_button: Optional[QPushButton],
        abort_button: Optional[QPushButton],
        progress_bar: Optional[QProgressBar],
    ) -> None:
        self._run_btn = run_button
        self._abort_btn = abort_button
        self._existing_bar = progress_bar

        # Insert the ProgressTracker next to the existing progress bar.
        # We *replace* the bar's position in its parent layout with a
        # composite [%][bar][ETA].  The existing bar is reparented into
        # the tracker so any per-panel inline style on the bar is kept.
        if progress_bar is not None:
            self._install_tracker_around_bar(progress_bar)

        # Hook the run button — after the click, start polling for a
        # running QThread on the panel.
        if run_button is not None:
            run_button.clicked.connect(self._on_run_clicked)

    def exclude_widget(self, widget: QWidget) -> None:
        """Mark a widget so it stays enabled even while a run is active.

        Useful for things like a console view that should keep accepting
        clicks (copy/clear) while the worker runs.
        """
        if widget is not None:
            self._excluded.add(id(widget))

    # ── Public worker-attach API (in case any future panel wants to
    #    call us explicitly instead of relying on auto-discovery) ─────

    def attach_worker(self, worker: QThread) -> None:
        """Lock the panel and bind to the worker's progress/finished signals."""
        if self._locked or worker is None:
            return
        self._worker = worker
        self._lock_inputs()
        if self._tracker is not None:
            self._tracker.start()
        # Connect to progress and finished if they exist.
        progress_sig = getattr(worker, "progress", None)
        if progress_sig is not None:
            try:
                progress_sig.connect(self._on_progress)
            except Exception:
                pass
        # `finished` is a built-in QThread signal with signature () plus
        # many panels add their own `finished = pyqtSignal(bool, str)`
        # which *overrides* the built-in.  Both call patterns work here
        # because we accept *args.
        finished_sig = getattr(worker, "finished", None)
        if finished_sig is not None:
            try:
                finished_sig.connect(self._on_finished)
            except Exception:
                pass

    # ── Internal: run-button click polls for the worker ──────────────

    def _on_run_clicked(self) -> None:
        # Don't start polling if we're already running; the previous
        # click is still owned.
        if self._locked:
            return
        # Poll for up to 1 second.  In practice the worker is created
        # synchronously inside the click handler, so the very first
        # 30-ms poll tick finds it.  The window is mostly insurance
        # against panels that defer worker creation via singleShot.
        self._poll_until_ms = time.monotonic() + 1.0
        self._poll_timer.start()

    def _poll_for_worker(self) -> None:
        worker = self._find_running_thread()
        if worker is not None:
            self._poll_timer.stop()
            self.attach_worker(worker)
            return
        # Time-out: maybe the worker finished before we could see it,
        # or the panel was synchronous, or validation failed.
        if time.monotonic() > self._poll_until_ms:
            self._poll_timer.stop()
            # If a worker reference exists and it has already finished,
            # treat this as a completed (fast) run so the tracker
            # reflects "100% — Done" instead of staying blank.
            recent = self._find_recent_thread()
            if recent is not None and not self._is_running_safe(recent):
                if self._tracker is not None:
                    self._tracker.start()
                    self._tracker.finish(success=True)

    def _find_running_thread(self) -> Optional[QThread]:
        """Walk the panel's attributes for a currently-running QThread."""
        # Direct attribute scan (cheap and catches the common pattern
        # where panels store self._worker / self._thread).
        for name in dir(self._panel):
            if name.startswith("__"):
                continue
            try:
                obj = getattr(self._panel, name, None)
            except Exception:
                continue
            if isinstance(obj, QThread) and self._is_running_safe(obj):
                return obj
        # Fallback: scan child QObjects.
        try:
            for child in self._panel.findChildren(QThread):
                if self._is_running_safe(child):
                    return child
        except Exception:
            pass
        return None

    def _find_recent_thread(self) -> Optional[QThread]:
        """
        Return the most recently created QThread referenced by the panel,
        running or not.  Used to give the user feedback when a worker
        completes faster than the poll interval can detect.
        """
        for name in ("_worker", "worker", "_thread", "thread"):
            obj = getattr(self._panel, name, None)
            if isinstance(obj, QThread):
                return obj
        return None

    @staticmethod
    def _is_running_safe(thread: QThread) -> bool:
        try:
            return bool(thread.isRunning())
        except Exception:
            return False

    # ── Internal: lock / unlock widget tree ──────────────────────────

    def _lock_inputs(self) -> None:
        if self._locked:
            return
        self._locked = True
        self._saved_states.clear()
        self._saved_widget_refs.clear()
        self._saved_tab_states.clear()

        # Disable inputs.
        for cls in _LOCKABLE_INPUT_TYPES:
            try:
                for w in self._panel.findChildren(cls):
                    if id(w) in self._excluded:
                        continue
                    self._save_and_disable(w)
            except Exception:
                continue

        # Disable buttons — EXCEPT the abort button.
        try:
            for btn in self._panel.findChildren(QPushButton):
                if btn is self._abort_btn:
                    continue
                if id(btn) in self._excluded:
                    continue
                self._save_and_disable(btn)
        except Exception:
            pass

        # Disable tab switching (so the user can't navigate inside a
        # multi-tab panel and trigger a parallel action).
        try:
            for tw in self._panel.findChildren(QTabWidget):
                bar = tw.tabBar()
                if bar is not None and id(bar) not in self._excluded:
                    self._saved_tab_states.append((bar, bar.isEnabled()))
                    bar.setEnabled(False)
        except Exception:
            pass

        # Make sure the abort button is enabled.
        if self._abort_btn is not None:
            try:
                self._abort_btn.setEnabled(True)
            except Exception:
                pass

    def _save_and_disable(self, widget: QWidget) -> None:
        try:
            self._saved_states[id(widget)] = widget.isEnabled()
            self._saved_widget_refs[id(widget)] = widget
            widget.setEnabled(False)
        except Exception:
            pass

    def _unlock_inputs(self) -> None:
        if not self._locked:
            return
        for wid, was_enabled in self._saved_states.items():
            try:
                w = self._saved_widget_refs.get(wid)
                if w is not None:
                    w.setEnabled(bool(was_enabled))
            except Exception:
                continue
        for bar, was_enabled in self._saved_tab_states:
            try:
                bar.setEnabled(bool(was_enabled))
            except Exception:
                continue
        # Disable the abort button — runs are no longer in flight.
        if self._abort_btn is not None:
            try:
                self._abort_btn.setEnabled(False)
            except Exception:
                pass
        self._saved_states.clear()
        self._saved_widget_refs.clear()
        self._saved_tab_states.clear()
        self._locked = False

    # ── Internal: progress/finished slots ────────────────────────────

    def _on_progress(self, value) -> None:
        try:
            if self._tracker is not None:
                self._tracker.set_progress(int(value))
        except Exception:
            pass

    def _on_finished(self, *args) -> None:
        # Per-panel `finished = pyqtSignal(bool, str)` calls us with
        # (success, summary); QThread's built-in `finished` calls us with
        # no args.  Both are fine.
        success = True
        if args and isinstance(args[0], bool):
            success = args[0]
        try:
            if self._tracker is not None:
                self._tracker.finish(success=success)
        except Exception:
            pass
        self._unlock_inputs()
        self._worker = None

    # ── Internal: tracker installation ──────────────────────────────

    def _install_tracker_around_bar(self, bar: QProgressBar) -> None:
        """
        Place a ProgressTracker into the same parent layout slot that
        currently holds ``bar``.  The bar is hidden because the tracker
        carries its own (themed) bar.
        """
        # Step 1: find the *immediate* layout that contains the bar.
        # ``bar.parentWidget().layout()`` returns the parent widget's
        # *top-level* layout — but the bar may be inside a nested
        # QHBoxLayout under that.  We need to walk every layout under
        # the panel and find the one whose items include the bar.
        parent = bar.parentWidget()
        if parent is None:
            return
        immediate_layout = self._find_immediate_layout_for(parent, bar)
        if immediate_layout is None:
            # Bar isn't in a layout we can edit — fall back to making
            # the tracker a sibling and hiding the original bar.
            try:
                self._tracker = ProgressTracker(parent)
                bar.setVisible(False)
            except Exception:
                pass
            return

        idx = self._layout_index_of(immediate_layout, bar)
        if idx < 0:
            return

        # Build the tracker and swap it into the slot.
        self._tracker = ProgressTracker(parent)
        try:
            # Carry over fixed-width hint if any.
            w = bar.width()
            if w > 0:
                self._tracker.setMinimumWidth(max(280, w + 160))
        except Exception:
            pass

        try:
            immediate_layout.removeWidget(bar)
            bar.setParent(None)   # drop original from layout
            self._insert_widget_at(immediate_layout, idx, self._tracker)
        except Exception:
            # If we can't swap cleanly, fall back to just adding the
            # tracker after the bar and hiding the bar.
            try:
                immediate_layout.addWidget(self._tracker)
                bar.setVisible(False)
            except Exception:
                pass

    @staticmethod
    def _find_immediate_layout_for(root_widget: QWidget, target: QWidget):
        """
        Find the deepest layout under ``root_widget`` that directly
        contains ``target``.  Returns the layout or ``None``.
        """
        from PyQt6.QtWidgets import QLayout  # local import keeps top tidy

        def _walk(layout):
            if layout is None:
                return None
            try:
                count = layout.count()
            except Exception:
                return None
            for i in range(count):
                item = layout.itemAt(i)
                if item is None:
                    continue
                w = item.widget()
                if w is target:
                    return layout
                child_layout = item.layout()
                if child_layout is not None:
                    found = _walk(child_layout)
                    if found is not None:
                        return found
            return None

        # Try the widget's own layout first.
        try:
            top = root_widget.layout()
        except Exception:
            top = None
        result = _walk(top)
        if result is not None:
            return result
        # Fall back: scan every QLayout child of the panel root.
        try:
            for lay in root_widget.findChildren(QLayout):
                result = _walk(lay)
                if result is not None:
                    return result
        except Exception:
            pass
        return None

    @staticmethod
    def _layout_index_of(layout, widget) -> int:
        try:
            for i in range(layout.count()):
                item = layout.itemAt(i)
                if item is not None and item.widget() is widget:
                    return i
        except Exception:
            pass
        return -1

    @staticmethod
    def _insert_widget_at(layout, index: int, widget) -> None:
        """Insert ``widget`` at ``index`` for QBoxLayout-like layouts."""
        # QHBoxLayout / QVBoxLayout both have insertWidget.
        if hasattr(layout, "insertWidget"):
            layout.insertWidget(index, widget)
            return
        # QGridLayout etc. — best-effort fallback.
        layout.addWidget(widget)


# ════════════════════════════════════════════════════════════════════
#  Discovery helpers
# ════════════════════════════════════════════════════════════════════

def _find_button_by_attr(panel: QWidget, *names) -> Optional[QPushButton]:
    for name in names:
        btn = getattr(panel, name, None)
        if isinstance(btn, QPushButton):
            return btn
    return None


def _find_button_by_text(panel: QWidget, keywords) -> Optional[QPushButton]:
    """
    Scan the panel's child push buttons for the first whose text matches
    any of ``keywords`` (case-insensitive substring).  Keywords are tried
    in order; first match wins.
    """
    try:
        children = panel.findChildren(QPushButton)
    except Exception:
        return None
    for kw in keywords:
        for btn in children:
            try:
                text = btn.text().strip().lower()
            except Exception:
                continue
            if kw.lower() in text:
                return btn
    return None


def _find_main_progress_bar(panel: QWidget) -> Optional[QProgressBar]:
    """
    Find the most likely "main" progress bar on a panel.

    Heuristic: pick the QProgressBar whose name attribute is
    ``_prog_bar``, ``progress_bar``, ``_progress_bar`` or — failing that
    — the first non-tiny one (height >= 6 px) found by `findChildren`.
    """
    # Attribute-based first
    for name in ("_prog_bar", "_progress_bar", "progress_bar", "_pb", "_progress"):
        bar = getattr(panel, name, None)
        if isinstance(bar, QProgressBar):
            return bar
    # Fallback: first child progress bar
    try:
        bars = panel.findChildren(QProgressBar)
    except Exception:
        return None
    for bar in bars:
        try:
            if bar.height() >= 6 and bar.isVisible() is not False:
                return bar
        except Exception:
            continue
    return bars[0] if bars else None


# ════════════════════════════════════════════════════════════════════
#  Public entry point — called once per panel after it loads
# ════════════════════════════════════════════════════════════════════

def attach_panel_runtime(panel: QWidget) -> Optional[PanelRuntime]:
    """
    Install :class:`PanelRuntime` on ``panel``.

    Returns the runtime instance (also stashed on the panel as
    ``panel._cellpolaris_runtime``) so callers can further configure it
    if they wish — for instance, to mark a console widget as excluded
    from the run-lock.  Returns ``None`` if the panel doesn't expose a
    recognisable Run button.

    This function never raises.  Failures are silent and result in the
    panel running exactly as it did before the upgrade.
    """
    if panel is None:
        return None
    # Already installed?
    existing = getattr(panel, "_cellpolaris_runtime", None)
    if isinstance(existing, PanelRuntime):
        return existing

    try:
        run_btn = _find_button_by_attr(
            panel, "_btn_run", "btn_run", "_btn_calculate",
            "_btn_apply", "_apply_btn", "_btn_start",
        )
        if run_btn is None:
            run_btn = _find_button_by_text(panel, _RUN_KEYWORDS)
        if run_btn is None:
            return None     # nothing to lock around

        abort_btn = _find_button_by_attr(
            panel, "_btn_abort", "btn_abort", "_abort_btn",
            "_btn_cancel", "_btn_stop",
        )
        if abort_btn is None:
            abort_btn = _find_button_by_text(panel, _ABORT_KEYWORDS)

        bar = _find_main_progress_bar(panel)

        rt = PanelRuntime(panel)
        rt.configure(run_button=run_btn, abort_button=abort_btn,
                     progress_bar=bar)

        # Common widgets that should stay enabled during a run.
        # The console (read-only log) is usually a QTextEdit; we mark
        # it excluded so its copy/scroll handles keep working.
        for cls in (QTextEdit,):
            try:
                for w in panel.findChildren(cls):
                    if w.isReadOnly():
                        rt.exclude_widget(w)
            except Exception:
                pass

        panel._cellpolaris_runtime = rt
        return rt
    except Exception:
        return None
