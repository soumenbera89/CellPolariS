"""
field_validator.py
==================
Reusable helpers that turn a QLineEdit's border red when its value is missing
or invalid, and green when it's valid.  Used to address requirement #11
(red/green field indicators) without sprinkling per-panel logic.

Public API
----------
- ``attach_path_validator(line_edit, kind, required=True, on_change=None)``
- ``attach_value_validator(line_edit, predicate, label, required=True)``
- ``set_field_state(line_edit, ok, message="")``     # manual override

The helpers are PyQt6-aware but degrade gracefully if the host is missing
some symbols (e.g. running under PyQt5 — no-op rather than crash).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Literal, Optional

try:
    from PyQt6.QtCore import Qt  # noqa: F401  (kept for API parity)
    from PyQt6.QtWidgets import QLineEdit
    _PYQT6_OK = True
except Exception:  # pragma: no cover
    _PYQT6_OK = False
    QLineEdit = object  # type: ignore[assignment]


PathKind = Literal["file", "dir", "either", "any"]


# ─── Style snippets ──────────────────────────────────────────────────────
_OK_STYLE  = (
    "QLineEdit{background-color:#1F3340;border:1.5px solid #2DA37A;"
    "border-radius:7px;padding:8px 12px;color:#E8EFF5;font-size:14px;}"
    "QLineEdit:focus{border-color:#00C9A7;}"
)
_BAD_STYLE = (
    "QLineEdit{background-color:#3A2330;border:1.5px solid #C25060;"
    "border-radius:7px;padding:8px 12px;color:#E8EFF5;font-size:14px;}"
    "QLineEdit:focus{border-color:#FF7A8A;}"
)
_NEUTRAL_STYLE = ""   # empty → falls back to global QSS


def set_field_state(line_edit, ok: Optional[bool], message: str = "") -> None:
    """
    Apply red / green / neutral style.  ``ok`` may be:
      - True   → green border (valid)
      - False  → red border   (invalid / missing)
      - None   → neutral / inherit global QSS
    The message is set as the widget's tool-tip (so the user can hover to
    see why it was rejected).
    """
    if not _PYQT6_OK or line_edit is None:
        return
    if ok is True:
        line_edit.setStyleSheet(_OK_STYLE)
    elif ok is False:
        line_edit.setStyleSheet(_BAD_STYLE)
    else:
        line_edit.setStyleSheet(_NEUTRAL_STYLE)
    if message:
        line_edit.setToolTip(message)
    else:
        line_edit.setToolTip("")


def _evaluate_path(text: str, kind: PathKind, required: bool) -> tuple[Optional[bool], str]:
    text = (text or "").strip()
    if not text:
        if required:
            return False, "Required — please pick a path."
        return None, ""
    p = Path(text)
    if kind == "file":
        if not p.exists():
            return False, f"File does not exist: {text}"
        if not p.is_file():
            return False, "Path exists but is not a file."
        return True, "✓ File exists."
    if kind == "dir":
        if not p.exists():
            return False, f"Folder does not exist: {text}"
        if not p.is_dir():
            return False, "Path exists but is not a folder."
        return True, "✓ Folder exists."
    if kind == "either":
        if not p.exists():
            return False, f"Path does not exist: {text}"
        return True, "✓ Path exists."
    # "any" — accept anything non-empty
    return True, ""


def attach_path_validator(
    line_edit,
    kind: PathKind = "either",
    required: bool = True,
    on_change: Optional[Callable[[bool], None]] = None,
) -> Callable[[], Optional[bool]]:
    """
    Attach a live validator to a QLineEdit holding a path.

    Parameters
    ----------
    line_edit : QLineEdit
        The widget to monitor.  The function ``textChanged`` signal is used.
    kind : "file" | "dir" | "either" | "any"
        What the path must point to.  ``"any"`` skips existence checks.
    required : bool
        If True (default), an empty value is treated as invalid.
    on_change : callable(bool) -> None, optional
        Invoked with the new validity state every time the field changes.
        Useful to enable / disable a Run button based on the state.

    Returns
    -------
    callable
        A re-validate function that callers can invoke after programmatic
        changes (since textChanged does fire then, but external state — e.g.
        a folder being moved — does not).
    """
    if not _PYQT6_OK or line_edit is None:
        return lambda: None

    def _check() -> Optional[bool]:
        ok, msg = _evaluate_path(line_edit.text(), kind, required)
        set_field_state(line_edit, ok, msg)
        if on_change is not None:
            try:
                on_change(bool(ok))
            except Exception:
                pass
        return ok

    line_edit.textChanged.connect(lambda _t: _check())
    _check()  # initial state
    return _check


def attach_value_validator(
    line_edit,
    predicate: Callable[[str], bool],
    label: str = "Invalid value",
    required: bool = True,
    on_change: Optional[Callable[[bool], None]] = None,
) -> Callable[[], Optional[bool]]:
    """
    Attach a custom predicate-based validator (for non-path values).

    ``predicate(text) -> bool`` returns True when the value is acceptable.
    """
    if not _PYQT6_OK or line_edit is None:
        return lambda: None

    def _check() -> Optional[bool]:
        text = (line_edit.text() or "").strip()
        if not text:
            ok = None if not required else False
            msg = "" if not required else "Required."
        else:
            try:
                ok = bool(predicate(text))
                msg = "" if ok else label
            except Exception as exc:
                ok = False
                msg = f"{label}: {exc}"
        set_field_state(line_edit, ok, msg)
        if on_change is not None:
            try:
                on_change(bool(ok))
            except Exception:
                pass
        return ok

    line_edit.textChanged.connect(lambda _t: _check())
    _check()
    return _check
