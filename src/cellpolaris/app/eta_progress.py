"""
eta_progress.py
===============
Drop-in replacement for ``QProgressBar`` that displays a smoothed
**elapsed** and **ETA** alongside the progress bar.

Background
----------
``cellpolaris_runtime.ProgressTracker`` already provides a three-section
horizontal strip (``[ pct ]  [ bar ]  [ ETA ]``) that the runtime
controller attaches to every workflow panel.  That widget is the right
shape for the centralised runtime, but it is *not* a drop-in replacement
for ``QProgressBar`` — its public API is bespoke (``set_progress`` /
``start`` / ``finish``) and panels that already create a plain
``QProgressBar()`` cannot simply substitute one for the other.

This module provides :class:`ETAProgressBar`, a composite widget that

* has the **same outward shape** as a ``QProgressBar`` (single horizontal
  widget),
* mirrors the standard ``setValue`` / ``value`` / ``setRange`` /
  ``setMinimum`` / ``setMaximum`` / ``reset`` / ``valueChanged`` API
  exactly,
* and additionally shows a small text strip *underneath* the bar with
  the elapsed time and a smoothed ETA.

Because the API mirrors ``QProgressBar`` exactly, replacing a bar in any
existing layout is a one-line change::

    bar = QProgressBar()       →     bar = ETAProgressBar()
    bar.setRange(0, 100)
    bar.setValue(42)

The widget owns a private ``QProgressBar`` so the master stylesheet's
``QProgressBar`` rules (gradient chunk, height, radius) still apply —
the visual is identical to the existing bars by design.

Public API
----------
* :class:`ETAProgressBar` — the widget.
* :func:`format_duration(seconds)` — public helper used by both this
  module and tests; falls back to nicely-rounded ``Ns / Nm Ns / Nh Nm``.

Design notes
------------
* Pure leaf module — imports ``PyQt6`` only.  Theme constants come from
  ``cellpolaris_theme`` if available, with hard-coded fallbacks (same
  pattern as ``error_dialog.py``).
* The widget keeps a small ring buffer of (elapsed, percent) samples
  and computes ETA from the **slope of the last N samples**.  This is
  more stable than ``elapsed * (1 - pct) / pct`` when progress is
  bursty (a panel that jumps 0 → 5% on initialisation, then plateaus,
  shouldn't report a "ETA: 5s" that immediately balloons).
* The smoothing window adapts to data availability: with fewer than
  three samples, we fall back to first-order linear extrapolation.
* ``start()`` is optional — calling ``setValue`` for the first time
  records t0 automatically, so the widget works as a true drop-in.
"""

from __future__ import annotations

import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


# ─────────────────────────────────────────────────────────────────────────
#  Palette  (matches the rest of the project)
# ─────────────────────────────────────────────────────────────────────────
try:                              # pragma: no cover  (theme path is normal)
    from .cellpolaris_theme import PALETTE as _P, FONT as _F, SIZE as _S
    _CLR_TEAL    = _P["accent_teal"]
    _CLR_MUTED   = _P["fg_tertiary"]
    _CLR_HINT    = _P["fg_secondary"]
    _CLR_ERROR   = _P["status_error"]
    _PX_PROGRESS = _F["px_progress"]
    _H_BAR       = _S["h_progressbar"]
except Exception:                 # pragma: no cover — defensive fallback
    _CLR_TEAL    = "#00C9A7"
    _CLR_MUTED   = "#7090A8"
    _CLR_HINT    = "#A8C0D2"
    _CLR_ERROR   = "#FF6B6B"
    _PX_PROGRESS = 12
    _H_BAR       = 14


# Maximum number of (elapsed, percent) samples we keep for the smoothing
# window.  Eight is enough to filter typical bursty workloads without
# letting old samples dominate when the workload speeds up or slows down.
_MAX_SAMPLES = 32
_SMOOTH_WINDOW = 8

# Below this elapsed time and percent threshold the ETA estimate is
# considered too noisy to display; we show "Calculating ETA…" instead.
_MIN_ELAPSED_FOR_ETA = 1.5    # seconds
_MIN_PERCENT_FOR_ETA = 2      # percent


# ─────────────────────────────────────────────────────────────────────────
#  Public helper: human-readable duration formatting
# ─────────────────────────────────────────────────────────────────────────
def format_duration(seconds: float) -> str:
    """
    Format ``seconds`` (float) as a short, human-readable string.

    Examples
    --------
    >>> format_duration(0.4)
    '0s'
    >>> format_duration(45)
    '45s'
    >>> format_duration(125)
    '2m 5s'
    >>> format_duration(3725)
    '1h 2m'

    Negative or non-finite values render as ``'—'``.
    """
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return "—"
    if s != s or s < 0:           # NaN or negative
        return "—"
    s = int(round(s))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60}s"
    return f"{s // 3600}h {(s % 3600) // 60}m"


# ─────────────────────────────────────────────────────────────────────────
#  ETAProgressBar
# ─────────────────────────────────────────────────────────────────────────
class ETAProgressBar(QWidget):
    """
    A drop-in replacement for ``QProgressBar`` that also displays
    elapsed time and a smoothed ETA underneath the bar.

    The widget exposes the same public methods as ``QProgressBar``:

      * ``setValue(int)``           — update the current value
      * ``value() -> int``          — current value
      * ``setRange(min, max)``      — set the value range
      * ``setMinimum(int)``         — set the minimum
      * ``setMaximum(int)``         — set the maximum
      * ``minimum() / maximum()``   — current range bounds
      * ``setTextVisible(bool)``    — toggle the percent text inside the bar
      * ``reset()``                 — clear the bar back to its minimum
      * ``valueChanged(int)``       — signal emitted when ``setValue`` runs

    Additional lifecycle helpers:

      * ``start()``    — explicitly mark t0; otherwise t0 is set on the
                         first ``setValue`` call.
      * ``finish(success=True)`` — show "Done in …" / "Stopped at …".
      * ``set_indeterminate(True)`` — show a busy bar with no ETA.

    Parameters
    ----------
    parent
        Owning widget; ``None`` for a top-level widget.
    show_percent_in_bar
        If ``True``, the percent number is painted inside the bar.  The
        default is ``False`` to match the project convention of showing
        percent in the trailing label of ``ProgressTracker``.
    show_eta
        If ``False``, the elapsed/ETA strip is hidden — the widget then
        behaves exactly like a plain ``QProgressBar``.  Useful for
        compact contexts.
    """

    #: Emitted whenever ``setValue`` runs and the underlying bar value changes.
    valueChanged = pyqtSignal(int)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        show_percent_in_bar: bool = False,
        show_eta:            bool = True,
    ) -> None:
        super().__init__(parent)
        self._t0:        Optional[float] = None
        self._samples:   List[Tuple[float, int]] = []
        self._finished:  bool = False
        self._success:   bool = True
        self._show_eta:  bool = show_eta

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        # ── The bar itself: a real QProgressBar so the master stylesheet's
        # gradient-chunk style still applies for free.
        self._bar = QProgressBar(self)
        self._bar.setTextVisible(show_percent_in_bar)
        self._bar.setMinimum(0)
        self._bar.setMaximum(100)
        self._bar.setValue(0)
        self._bar.setFixedHeight(_H_BAR)
        self._bar.setSizePolicy(QSizePolicy.Policy.Expanding,
                                QSizePolicy.Policy.Fixed)
        root.addWidget(self._bar)

        # ── Elapsed / ETA strip (optional).  Two labels split left/right
        # so the layout doesn't shimmy when text length changes.
        if show_eta:
            strip = QHBoxLayout()
            strip.setContentsMargins(0, 0, 0, 0)
            strip.setSpacing(8)

            self._lbl_elapsed = QLabel("")
            self._lbl_elapsed.setStyleSheet(
                f"color:{_CLR_MUTED};font-size:{_PX_PROGRESS}px;"
                "background:transparent;border:none;"
            )
            self._lbl_elapsed.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )

            self._lbl_eta = QLabel("")
            self._lbl_eta.setStyleSheet(
                f"color:{_CLR_HINT};font-size:{_PX_PROGRESS}px;"
                "background:transparent;border:none;"
            )
            self._lbl_eta.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )

            strip.addWidget(self._lbl_elapsed, 1)
            strip.addWidget(self._lbl_eta,     1)
            root.addLayout(strip)
        else:
            self._lbl_elapsed = None   # type: ignore[assignment]
            self._lbl_eta     = None   # type: ignore[assignment]

    # ── QProgressBar-compatible API ──────────────────────────────────────
    def setValue(self, value: int) -> None:
        """Update the bar; (re)compute elapsed and ETA labels."""
        if self._finished:
            return
        try:
            v = int(value)
        except (TypeError, ValueError):
            return

        lo, hi = self._bar.minimum(), self._bar.maximum()
        v = max(lo, min(hi, v))

        # First update bootstraps the timer if start() was not called.
        if self._t0 is None and v > lo:
            self._t0 = time.monotonic()

        self._bar.setValue(v)
        self.valueChanged.emit(v)

        # Convert into percent of the [lo..hi] range so the sampling
        # window is dimensionless.
        if hi > lo:
            pct = int(round(100 * (v - lo) / (hi - lo)))
        else:
            pct = 0
        self._refresh_strip(pct)

    def value(self) -> int:
        return self._bar.value()

    def setRange(self, minimum: int, maximum: int) -> None:
        self._bar.setRange(int(minimum), int(maximum))

    def setMinimum(self, minimum: int) -> None:
        self._bar.setMinimum(int(minimum))

    def setMaximum(self, maximum: int) -> None:
        self._bar.setMaximum(int(maximum))

    def minimum(self) -> int:
        return self._bar.minimum()

    def maximum(self) -> int:
        return self._bar.maximum()

    def setTextVisible(self, visible: bool) -> None:
        self._bar.setTextVisible(bool(visible))

    def reset(self) -> None:
        """Reset the bar and clear the ETA buffer (alias for QProgressBar.reset)."""
        self._t0 = None
        self._samples.clear()
        self._finished = False
        self._success  = True
        self._bar.setValue(self._bar.minimum())
        if self._lbl_elapsed is not None:
            self._lbl_elapsed.setText("")
        if self._lbl_eta is not None:
            self._lbl_eta.setText("")

    # ── Extra lifecycle helpers (beyond plain QProgressBar) ──────────────
    def start(self) -> None:
        """
        Explicitly mark t0 = now.  Optional — the first ``setValue`` call
        will record t0 automatically.  Useful when the run *begins* with
        a long zero-percent phase and you want elapsed to start counting
        immediately.
        """
        self.reset()
        self._t0 = time.monotonic()
        if self._lbl_elapsed is not None:
            self._lbl_elapsed.setText("Elapsed: 0s")
        if self._lbl_eta is not None:
            self._lbl_eta.setText("Starting…")

    def finish(self, success: bool = True) -> None:
        """
        Mark the run as complete.

        * On ``success=True`` the bar fills to its maximum and the trailing
          label shows ``"Done in <elapsed>"``.
        * On ``success=False`` the bar stays at its current value and the
          trailing label shows ``"Stopped at NN%"``; the bar tint changes
          to the error colour.
        """
        self._finished = True
        self._success  = bool(success)
        elapsed = self._elapsed()
        if success:
            self._bar.setValue(self._bar.maximum())
        if self._lbl_elapsed is not None:
            self._lbl_elapsed.setText(
                f"Elapsed: {format_duration(elapsed)}"
                if elapsed > 0 else ""
            )
        if self._lbl_eta is not None:
            if success:
                self._lbl_eta.setText(f"Done in {format_duration(elapsed)}")
                self._lbl_eta.setStyleSheet(
                    f"color:{_CLR_TEAL};font-size:{_PX_PROGRESS}px;"
                    "background:transparent;border:none;font-weight:600;"
                )
            else:
                pct = self._current_percent()
                self._lbl_eta.setText(f"Stopped at {pct}%")
                self._lbl_eta.setStyleSheet(
                    f"color:{_CLR_ERROR};font-size:{_PX_PROGRESS}px;"
                    "background:transparent;border:none;font-weight:600;"
                )

    def set_indeterminate(self, on: bool) -> None:
        """
        Toggle the bar to / from an indeterminate (busy) state.

        Qt's convention for indeterminate progress is ``min == max == 0``;
        we follow that and hide the ETA label while indeterminate.
        """
        if on:
            self._bar.setRange(0, 0)
            if self._lbl_eta is not None:
                self._lbl_eta.setText("Working…")
        else:
            self._bar.setRange(0, 100)
            if self._lbl_eta is not None:
                self._lbl_eta.setText("")

    def is_indeterminate(self) -> bool:
        return self._bar.minimum() == self._bar.maximum() == 0

    # ── Introspection helpers (for tests) ────────────────────────────────
    @property
    def bar(self) -> QProgressBar:
        """The underlying QProgressBar (for tests / advanced styling)."""
        return self._bar

    @property
    def elapsed_label(self) -> Optional[QLabel]:
        return self._lbl_elapsed

    @property
    def eta_label(self) -> Optional[QLabel]:
        return self._lbl_eta

    def elapsed_seconds(self) -> float:
        return self._elapsed()

    def sample_count(self) -> int:
        return len(self._samples)

    # ── Internals ────────────────────────────────────────────────────────
    def _elapsed(self) -> float:
        if self._t0 is None:
            return 0.0
        return max(0.0, time.monotonic() - self._t0)

    def _current_percent(self) -> int:
        lo, hi = self._bar.minimum(), self._bar.maximum()
        if hi <= lo:
            return 0
        return int(round(100 * (self._bar.value() - lo) / (hi - lo)))

    def _refresh_strip(self, percent: int) -> None:
        """Re-render the elapsed and ETA labels for the new percent value."""
        if not self._show_eta:
            return

        elapsed = self._elapsed()
        self._samples.append((elapsed, percent))
        if len(self._samples) > _MAX_SAMPLES:
            self._samples = self._samples[-_MAX_SAMPLES:]

        if self._lbl_elapsed is not None:
            self._lbl_elapsed.setText(f"Elapsed: {format_duration(elapsed)}")

        if self._lbl_eta is None:
            return

        if percent <= 0:
            self._lbl_eta.setText("Starting…")
            return
        if percent >= 100:
            self._lbl_eta.setText(f"Done in {format_duration(elapsed)}")
            return

        remaining = self._estimate_remaining(elapsed, percent)
        if remaining is None:
            self._lbl_eta.setText("Calculating ETA…")
        else:
            self._lbl_eta.setText(f"ETA: {format_duration(remaining)}")

    def _estimate_remaining(
        self,
        elapsed: float,
        percent: int,
    ) -> Optional[float]:
        """
        Smoothed ETA from the slope of the last few samples.

        Falls back to first-order linear extrapolation when fewer than
        three samples have been collected, or when the local slope is
        non-positive (i.e. percent went down — possible on indeterminate
        retries).  Returns ``None`` when there isn't enough data yet to
        give a stable estimate.
        """
        if elapsed < _MIN_ELAPSED_FOR_ETA and percent < _MIN_PERCENT_FOR_ETA:
            return None

        if len(self._samples) >= 3:
            window_start = max(0, len(self._samples) - _SMOOTH_WINDOW)
            t0, p0 = self._samples[window_start]
            t1, p1 = self._samples[-1]
            dt = t1 - t0
            dp = p1 - p0
            if dt > 0.1 and dp > 0:
                rate = dp / dt
                remaining_pct = 100 - percent
                return max(0.0, remaining_pct / rate)

        if percent <= 0:
            return None
        return max(0.0, elapsed * (100 - percent) / percent)


__all__ = ["ETAProgressBar", "format_duration"]
