"""
CellPolariS — Mode Bridge Utility
══════════════════════════════════════════════════════════════════════════
Central utility that enforces a SINGLE source of truth for the Fixed/Live
analysis mode:  the I/O Configuration tab.

When PipelineContext broadcasts ``state_changed``, every panel that holds
local mode toggle widgets calls ``apply_ctx_mode(panel, is_live)`` to:

  1. Synchronise all known toggle variants (QCheckBox, QRadioButton, QPushButton).
  2. Lock them so they cannot be overridden locally.
  3. Show a read-only mode badge confirming the mode is controlled globally.
  4. Enable/disable the correct option-group containers for the active mode.

Usage inside a panel's ``_on_state_changed(state)``::

    from mode_bridge import apply_ctx_mode
    is_live = bool(getattr(state, "is_live", False))
    apply_ctx_mode(self, is_live)
══════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

from typing import Any, Optional, Sequence

_CLR_LIVE   = "#2299FF"
_CLR_FIXED  = "#00C9A7"
_CLR_MUTED  = "#607080"
_TIP = "Analysis mode is set on the I/O Configuration tab and propagates here automatically."

# ──────────────────────────────────────────────────────────────────────────────
#  Public helpers
# ──────────────────────────────────────────────────────────────────────────────

def apply_ctx_mode(panel: Any, is_live: bool) -> None:
    """
    Synchronise *panel*'s Fixed/Live toggle widgets to *is_live* and lock them.

    Safe to call on any panel; silently skips widget types that are absent.
    """
    _sync_radio_buttons(panel, is_live)
    _sync_checkboxes(panel, is_live)
    _sync_mode_push_buttons(panel, is_live)
    _sync_mode_badge(panel, is_live)
    _apply_mode_visibility(panel, is_live)


def set_group_enabled(container: Any, enabled: bool) -> None:
    """Enable or disable a QWidget/QGroupBox and all its children."""
    try:
        container.setEnabled(enabled)
    except Exception:
        pass


# ──────────────────────────────────────────────────────────────────────────────
#  Internal helpers
# ──────────────────────────────────────────────────────────────────────────────

def _block_set_unblock(widget: Any, value: bool) -> None:
    try:
        widget.blockSignals(True)
        widget.setChecked(value)
        widget.blockSignals(False)
    except Exception:
        pass


def _lock_widget(widget: Any) -> None:
    try:
        widget.setEnabled(False)
        widget.setToolTip(_TIP)
    except Exception:
        pass


def _sync_radio_buttons(panel: Any, is_live: bool) -> None:
    """Handle _rb_fixed / _rb_live (QRadioButton or QCheckBox)."""
    rb_fixed = getattr(panel, "_rb_fixed", None)
    rb_live  = getattr(panel, "_rb_live",  None)
    if rb_fixed is not None:
        _block_set_unblock(rb_fixed, not is_live)
        _lock_widget(rb_fixed)
    if rb_live is not None:
        _block_set_unblock(rb_live, is_live)
        _lock_widget(rb_live)


def _sync_checkboxes(panel: Any, is_live: bool) -> None:
    """Handle any additional checkbox-style mode widgets."""
    for attr, state in [
        ("_chk_fixed", not is_live),
        ("_chk_live",  is_live),
    ]:
        w = getattr(panel, attr, None)
        if w is not None:
            _block_set_unblock(w, state)
            _lock_widget(w)


def _sync_mode_push_buttons(panel: Any, is_live: bool) -> None:
    """
    Handle push-button style toggles used in Polarity and Clustering panels:
      _btn_fixed / _btn_live            (PolarityPanel)
      _btn_mode_fixed / _btn_mode_live  (ClusteringPanel)
    """
    pairs = [
        ("_btn_fixed",      not is_live),
        ("_btn_live",       is_live),
        ("_btn_mode_fixed", not is_live),
        ("_btn_mode_live",  is_live),
    ]
    for attr, _active in pairs:
        btn = getattr(panel, attr, None)
        if btn is None:
            continue
        _lock_widget(btn)
        # Reflect checked state if the button supports it
        try:
            btn.setChecked(_active)
        except Exception:
            pass


def _sync_mode_badge(panel: Any, is_live: bool) -> None:
    """Update the read-only mode badge (_ctx_mode_lbl / _lbl_mode) on the panel."""
    color = _CLR_LIVE if is_live else _CLR_FIXED
    icon  = "🎥" if is_live else "🔬"
    text  = f"Live Cell" if is_live else f"Fixed Cell"
    style = (
        f"color:{color};background:{color}22;border:1px solid {color}55;"
        "border-radius:10px;padding:4px 12px;font-size:11px;font-weight:700;"
    )
    badge_tag = (
        f"{icon}  {text}  —  mode set by I/O tab"
    )

    for attr in ("_ctx_mode_lbl", "_lbl_mode"):
        w = getattr(panel, attr, None)
        if w is not None:
            try:
                w.setText(badge_tag)
                w.setStyleSheet(style)
            except Exception:
                pass


def _apply_mode_visibility(panel: Any, is_live: bool) -> None:
    """
    Show/hide option-group containers registered on the panel.

    Panels may declare:
        _live_only_widgets  = list of widgets shown ONLY in Live mode
        _fixed_only_widgets = list of widgets shown ONLY in Fixed mode
        _common_widgets     = list of widgets shown in BOTH modes (always visible)
    """
    live_only:  list = getattr(panel, "_live_only_widgets",  [])
    fixed_only: list = getattr(panel, "_fixed_only_widgets", [])
    common:     list = getattr(panel, "_common_widgets",      [])

    for w in live_only:
        try:
            w.setVisible(is_live)
        except Exception:
            pass
    for w in fixed_only:
        try:
            w.setVisible(not is_live)
        except Exception:
            pass
    for w in common:
        try:
            w.setVisible(True)
        except Exception:
            pass


# ──────────────────────────────────────────────────────────────────────────────
#  Mode badge factory (call from panel __init__ to create a lockable badge)
# ──────────────────────────────────────────────────────────────────────────────

def make_ctx_mode_label(parent=None):
    """
    Create a read-only mode badge QLabel and return it.

    Assign the result to ``panel._ctx_mode_lbl`` so that ``apply_ctx_mode``
    can update it automatically::

        self._ctx_mode_lbl = mode_bridge.make_ctx_mode_label()
        header_layout.addWidget(self._ctx_mode_lbl)
    """
    try:
        from PyQt6.QtWidgets import QLabel
        lbl = QLabel("🔬  Fixed Cell  —  mode set by I/O tab", parent)
        lbl.setStyleSheet(
            f"color:{_CLR_FIXED};background:{_CLR_FIXED}22;border:1px solid {_CLR_FIXED}55;"
            "border-radius:10px;padding:4px 12px;font-size:11px;font-weight:700;"
        )
        lbl.setToolTip(_TIP)
        return lbl
    except Exception:
        return None


__all__ = [
    "apply_ctx_mode",
    "set_group_enabled",
    "make_ctx_mode_label",
]
