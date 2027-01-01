"""
error_dialog.py
===============
Themed **info / warning / error / success / confirm** dialogs that match the
CellPolariS visual language.

Background
----------
The pre-step-6 codebase used ``PyQt6.QtWidgets.QMessageBox`` directly in 49
places.  ``QMessageBox`` follows the OS-native style on Windows and looks
out of place inside CellPolariS's dark, custom-themed window — it lands
with a stark white system surface, a flat platform icon, and a system font
that doesn't match the app's typography.  The four contexts (error,
warning, info, success) are also visually identical except for the icon,
so users can't tell at a glance whether something has gone wrong or merely
finished.

This module replaces those calls with a single shared dialog widget that:

* uses the same dark-card surface as ``Card()`` in ``cellpolaris_gui``;
* shows a bold coloured accent stripe along the left edge that immediately
  signals the *kind* of message (red error, amber warning, blue info,
  teal success);
* renders the icon glyph in the same accent colour;
* supports an optional *details* section (an expandable read-only text
  area for tracebacks or long-form context);
* offers an optional *Copy* button so the user can paste the message and
  any traceback into a bug report without retyping.

Public API
----------
* :class:`MessageKind` — enum identifying which of the four colours and
  icon glyphs to use.
* :class:`ThemedMessageDialog` — the actual dialog widget.  Most callers
  do not construct this directly.
* :func:`show_error(parent, title, message, *, detail=None)`
* :func:`show_warning(parent, title, message, *, detail=None)`
* :func:`show_info(parent, title, message, *, detail=None)`
* :func:`show_success(parent, title, message, *, detail=None)`
* :func:`confirm(parent, title, message, *, ok_text="OK", cancel_text="Cancel",
  destructive=False)` — returns ``True`` if the user accepted.

Each helper returns either an integer ``QDialog.DialogCode`` (for
``show_*``) or a ``bool`` (for :func:`confirm`).

Design notes
------------
* The module is a **leaf** — it imports ``PyQt6`` and (optionally) the
  project palette from ``cellpolaris_theme``, but never imports
  ``cellpolaris_gui`` or any panel module.  This avoids circular imports
  exactly the way ``panel_status_card.py`` does.
* The palette import is wrapped in ``try/except`` and falls back to safe
  hard-coded hex codes so the module can be imported (and headlessly
  tested) without the theme module on the path.
* Every helper accepts a ``parent`` so the dialog is modal to the right
  window and inherits the application stylesheet.
* The dialog uses ``adjustSize()`` to size itself to the message length
  while staying within a sane min/max envelope.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication, QFont
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


# ─────────────────────────────────────────────────────────────────────────
#  Palette  (matches panel_status_card / cellpolaris_gui / cellpolaris_theme)
# ─────────────────────────────────────────────────────────────────────────
# The theme module is preferred; we fall back to hard-coded constants so
# this file can be imported and tested in isolation (the runtime module
# uses the same pattern).
try:                              # pragma: no cover  (theme path is normal)
    from .cellpolaris_theme import PALETTE as _P
    _CLR_CARD_BG     = _P["bg_card"]
    _CLR_CARD_BORDER = _P["border_card"]
    _CLR_OVERLAY     = _P["bg_overlay"]
    _CLR_TEXT        = _P["fg_primary"]
    _CLR_MUTED       = _P["fg_tertiary"]
    _CLR_HINT        = _P["fg_secondary"]
    _CLR_TEAL        = _P["accent_teal"]
    _CLR_BLUE        = _P["accent_blue"]
    _CLR_AMBER       = _P["status_warn"]
    _CLR_RED         = _P["status_error"]
except Exception:                 # pragma: no cover — defensive fallback
    _CLR_CARD_BG     = "#131E2A"
    _CLR_CARD_BORDER = "#1E3040"
    _CLR_OVERLAY     = "#0A1520"
    _CLR_TEXT        = "#E8EFF5"
    _CLR_MUTED       = "#7090A8"
    _CLR_HINT        = "#A8C0D2"
    _CLR_TEAL        = "#00C9A7"
    _CLR_BLUE        = "#2299FF"
    _CLR_AMBER       = "#F0A500"
    _CLR_RED         = "#FF6B6B"


# ─────────────────────────────────────────────────────────────────────────
#  Message kinds
# ─────────────────────────────────────────────────────────────────────────
class MessageKind(Enum):
    """The four message flavours, each with a colour and glyph."""

    INFO     = "info"
    SUCCESS  = "success"
    WARNING  = "warning"
    ERROR    = "error"


# (Accent colour, Unicode glyph, descriptive name).  The glyphs are
# Unicode characters that render reliably on every desktop platform
# without requiring an icon font.
_KIND_VISUAL = {
    MessageKind.INFO:     (_CLR_BLUE,  "ℹ",  "Information"),
    MessageKind.SUCCESS:  (_CLR_TEAL,  "✓",  "Success"),
    MessageKind.WARNING:  (_CLR_AMBER, "!",  "Warning"),
    MessageKind.ERROR:    (_CLR_RED,   "✕",  "Error"),
}


# ─────────────────────────────────────────────────────────────────────────
#  The dialog
# ─────────────────────────────────────────────────────────────────────────
class ThemedMessageDialog(QDialog):
    """
    Themed modal dialog for info / success / warning / error / confirm
    messages.

    The visual layout is::

        ┌────────────────────────────────────────────────────────────┐
        │ ▌  ✕   TITLE                                                │
        │ ▌                                                           │
        │ ▌  Message body wrapped to the dialog width …               │
        │ ▌                                                           │
        │ ▌  ▾ Show details                                           │
        │ ▌  ┌──────────────────────────────────────────────────┐    │
        │ ▌  │ Optional traceback / long-form detail …          │    │
        │ ▌  └──────────────────────────────────────────────────┘    │
        │ ▌                                                           │
        │ ▌                          [ Copy ]   [ OK ]                │
        └────────────────────────────────────────────────────────────┘

    The thick left stripe ▌ takes the accent colour of the message kind
    so the four flavours are visually distinct at a glance.

    Parameters
    ----------
    kind
        One of :class:`MessageKind`.  Sets the stripe colour, icon, and
        default window title.
    title
        Title shown at the top of the dialog body (and on the OS title
        bar).
    message
        Primary message.  Plain text; rendered with word-wrap.
    detail
        Optional long-form detail (traceback, multi-line context).
        When supplied, a "Show details" toggle is shown and the detail
        text appears inside a read-only :class:`QTextEdit` below.  When
        ``None``, no toggle is shown.
    ok_text
        Caption for the primary accept button (default: ``"OK"``).
    cancel_text
        Optional secondary button.  When non-``None``, a Cancel button
        is added and the dialog returns ``rejected`` if it is clicked.
        Useful for confirmation dialogs.
    destructive
        When ``True`` and ``cancel_text`` is set, the primary button
        gets a red outline to signal that the action is destructive.
        Has no effect on plain ``show_*`` dialogs.
    show_copy
        When ``True``, a small "Copy" button is added to the button row
        that copies the title + message + detail to the clipboard.  Off
        by default for info/success; on by default for warning/error.
    parent
        Owning widget — usually the main window — so the dialog inherits
        the application stylesheet and is modal to the right window.
    """

    def __init__(
        self,
        kind:           MessageKind,
        title:          str,
        message:        str,
        *,
        detail:         Optional[str]  = None,
        ok_text:        str            = "OK",
        cancel_text:    Optional[str]  = None,
        destructive:    bool           = False,
        show_copy:      Optional[bool] = None,
        parent:         Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)

        self._kind     = kind
        self._title    = title
        self._message  = message
        self._detail   = detail or ""

        accent, glyph, default_name = _KIND_VISUAL[kind]

        self.setWindowTitle(title or default_name)
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setMaximumWidth(680)
        # Card-on-overlay surface — distinct from the main window so the
        # modal stands out without being jarring.
        self.setStyleSheet(
            f"QDialog{{background:{_CLR_CARD_BG};"
            f"border:1px solid {_CLR_CARD_BORDER};}}"
        )

        # ── Root grid: accent stripe on the left, content on the right ──
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        stripe = QFrame()
        stripe.setFixedWidth(6)
        stripe.setStyleSheet(
            f"background:{accent};border:none;border-top-left-radius:4px;"
            f"border-bottom-left-radius:4px;"
        )
        outer.addWidget(stripe)

        body = QWidget()
        body.setStyleSheet("background:transparent;")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(20, 18, 20, 16)
        body_lay.setSpacing(12)
        outer.addWidget(body, 1)

        # ── Header: glyph + title ────────────────────────────────────────
        head_row = QHBoxLayout()
        head_row.setSpacing(12)

        self._glyph_lbl = QLabel(glyph)
        self._glyph_lbl.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self._glyph_lbl.setFixedSize(34, 34)
        self._glyph_lbl.setStyleSheet(
            f"color:{accent};background:{accent}22;"
            f"border:1.5px solid {accent}55;"
            f"border-radius:17px;"
            f"font-size:18px;font-weight:900;"
        )
        head_row.addWidget(self._glyph_lbl)

        self._title_lbl = QLabel(title or default_name)
        self._title_lbl.setStyleSheet(
            f"color:{_CLR_TEXT};font-size:16px;font-weight:700;"
            "background:transparent;"
        )
        self._title_lbl.setWordWrap(True)
        head_row.addWidget(self._title_lbl, 1)
        body_lay.addLayout(head_row)

        # ── Message ──────────────────────────────────────────────────────
        self._msg_lbl = QLabel(message or "")
        self._msg_lbl.setWordWrap(True)
        self._msg_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        # Allow simple HTML so callers can embed <b>, <i>, links etc.
        # (Same convention as the existing _show_about_dialog which uses
        # HTML inside QMessageBox.setText().)
        self._msg_lbl.setTextFormat(Qt.TextFormat.RichText)
        self._msg_lbl.setOpenExternalLinks(True)
        self._msg_lbl.setStyleSheet(
            f"color:{_CLR_HINT};font-size:13px;background:transparent;"
            "padding-left:2px;"
        )
        body_lay.addWidget(self._msg_lbl)

        # ── Optional detail (collapsible) ────────────────────────────────
        self._detail_toggle: Optional[QPushButton] = None
        self._detail_edit:   Optional[QTextEdit]   = None
        if self._detail:
            self._detail_toggle = QPushButton("▸ Show details")
            self._detail_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            self._detail_toggle.setCheckable(True)
            self._detail_toggle.setFlat(True)
            self._detail_toggle.setStyleSheet(
                "QPushButton{background:transparent;border:none;"
                f"color:{_CLR_MUTED};font-size:12px;font-weight:600;"
                "text-align:left;padding:2px 0;}"
                f"QPushButton:hover{{color:{_CLR_TEAL};}}"
                f"QPushButton:checked{{color:{accent};}}"
            )
            self._detail_toggle.toggled.connect(self._on_detail_toggled)
            body_lay.addWidget(self._detail_toggle)

            self._detail_edit = QTextEdit()
            self._detail_edit.setReadOnly(True)
            self._detail_edit.setPlainText(self._detail)
            self._detail_edit.setMinimumHeight(110)
            self._detail_edit.setMaximumHeight(220)
            self._detail_edit.setStyleSheet(
                f"QTextEdit{{background:{_CLR_OVERLAY};"
                f"color:{_CLR_HINT};"
                f"border:1px solid {_CLR_CARD_BORDER};"
                "border-radius:6px;padding:8px;"
                "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
                "font-size:12px;}"
            )
            self._detail_edit.setVisible(False)
            body_lay.addWidget(self._detail_edit)

        # ── Button row ───────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        # Default Copy visibility: enabled for warning/error, off for info/success.
        if show_copy is None:
            show_copy = kind in (MessageKind.WARNING, MessageKind.ERROR)

        if show_copy:
            self._btn_copy = QPushButton("Copy")
            self._btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
            self._btn_copy.setMinimumWidth(80)
            self._btn_copy.setFixedHeight(34)
            self._btn_copy.setStyleSheet(_ghost_btn_css())
            self._btn_copy.setToolTip("Copy the title, message and details to the clipboard")
            self._btn_copy.clicked.connect(self._on_copy_clicked)
            btn_row.addWidget(self._btn_copy)
        else:
            self._btn_copy = None  # type: ignore[assignment]

        if cancel_text:
            self._btn_cancel = QPushButton(cancel_text)
            self._btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
            self._btn_cancel.setMinimumWidth(100)
            self._btn_cancel.setFixedHeight(34)
            self._btn_cancel.setStyleSheet(_ghost_btn_css())
            self._btn_cancel.clicked.connect(self.reject)
            btn_row.addWidget(self._btn_cancel)
        else:
            self._btn_cancel = None  # type: ignore[assignment]

        self._btn_ok = QPushButton(ok_text)
        self._btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_ok.setMinimumWidth(100)
        self._btn_ok.setFixedHeight(34)
        # Destructive primary button (e.g. "Delete") gets a red outline;
        # plain primary buttons use the accent of the message kind.
        primary_color = _CLR_RED if destructive else accent
        self._btn_ok.setStyleSheet(_primary_btn_css(primary_color))
        self._btn_ok.setDefault(True)
        self._btn_ok.setAutoDefault(True)
        self._btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(self._btn_ok)

        body_lay.addLayout(btn_row)

        # Adjust to content (within the min/max envelope).
        self.adjustSize()

    # ── Slots ─────────────────────────────────────────────────────────────
    def _on_detail_toggled(self, checked: bool) -> None:
        if self._detail_edit is None or self._detail_toggle is None:
            return
        self._detail_edit.setVisible(checked)
        self._detail_toggle.setText(
            "▾ Hide details" if checked else "▸ Show details"
        )
        # Resize to fit the newly-revealed detail panel.
        self.adjustSize()

    def _on_copy_clicked(self) -> None:
        """Copy title + message + (optional) detail to the clipboard."""
        clip = QGuiApplication.clipboard()
        if clip is None:                           # pragma: no cover
            return
        parts = [self._title, "", self._message]
        if self._detail:
            parts += ["", "Details:", self._detail]
        clip.setText("\n".join(p for p in parts if p is not None))

    # ── Introspection helpers (for tests) ─────────────────────────────────
    @property
    def kind(self) -> MessageKind:
        return self._kind

    @property
    def title_label(self) -> QLabel:
        return self._title_lbl

    @property
    def message_label(self) -> QLabel:
        return self._msg_lbl

    @property
    def detail_text(self) -> str:
        return self._detail

    @property
    def ok_button(self) -> QPushButton:
        return self._btn_ok

    @property
    def cancel_button(self) -> Optional[QPushButton]:
        return self._btn_cancel

    @property
    def copy_button(self) -> Optional[QPushButton]:
        return self._btn_copy


# ─────────────────────────────────────────────────────────────────────────
#  Internal styling helpers
# ─────────────────────────────────────────────────────────────────────────
def _ghost_btn_css() -> str:
    """Subtle outline button — used for Copy and Cancel."""
    return (
        "QPushButton{"
        f"background:transparent;color:{_CLR_HINT};"
        f"border:1px solid {_CLR_CARD_BORDER};"
        "border-radius:6px;padding:6px 14px;"
        "font-size:13px;font-weight:600;"
        "}"
        "QPushButton:hover{"
        f"background:#1F3146;color:{_CLR_TEAL};"
        f"border-color:{_CLR_TEAL};"
        "}"
        "QPushButton:pressed{background:#192838;}"
    )


def _primary_btn_css(color: str) -> str:
    """Filled accent button — used for the dialog's accept action."""
    return (
        "QPushButton{"
        f"background:{color};color:{_CLR_OVERLAY};"
        f"border:1px solid {color};"
        "border-radius:6px;padding:6px 16px;"
        "font-size:13px;font-weight:700;letter-spacing:0.3px;"
        "}"
        "QPushButton:hover{"
        f"background:{color}DD;"
        "}"
        "QPushButton:pressed{"
        f"background:{color}AA;"
        "}"
    )


# ─────────────────────────────────────────────────────────────────────────
#  Public helpers — these are the API most callers use
# ─────────────────────────────────────────────────────────────────────────
def show_info(
    parent: Optional[QWidget],
    title:  str,
    message: str,
    *,
    detail:  Optional[str] = None,
    ok_text: str           = "OK",
) -> int:
    """Show an informational dialog.  Returns the ``QDialog.DialogCode``."""
    dlg = ThemedMessageDialog(
        MessageKind.INFO, title, message,
        detail=detail, ok_text=ok_text, parent=parent,
    )
    return dlg.exec()


def show_success(
    parent: Optional[QWidget],
    title:  str,
    message: str,
    *,
    detail:  Optional[str] = None,
    ok_text: str           = "OK",
) -> int:
    """Show a success dialog (teal accent, ✓ glyph)."""
    dlg = ThemedMessageDialog(
        MessageKind.SUCCESS, title, message,
        detail=detail, ok_text=ok_text, parent=parent,
    )
    return dlg.exec()


def show_warning(
    parent: Optional[QWidget],
    title:  str,
    message: str,
    *,
    detail:  Optional[str] = None,
    ok_text: str           = "OK",
) -> int:
    """Show a warning dialog (amber accent, ! glyph, Copy button enabled)."""
    dlg = ThemedMessageDialog(
        MessageKind.WARNING, title, message,
        detail=detail, ok_text=ok_text, parent=parent,
    )
    return dlg.exec()


def show_error(
    parent: Optional[QWidget],
    title:  str,
    message: str,
    *,
    detail:  Optional[str] = None,
    ok_text: str           = "OK",
) -> int:
    """Show an error dialog (red accent, ✕ glyph, Copy button enabled)."""
    dlg = ThemedMessageDialog(
        MessageKind.ERROR, title, message,
        detail=detail, ok_text=ok_text, parent=parent,
    )
    return dlg.exec()


def confirm(
    parent: Optional[QWidget],
    title:  str,
    message: str,
    *,
    ok_text:     str  = "OK",
    cancel_text: str  = "Cancel",
    destructive: bool = False,
    kind:        MessageKind = MessageKind.WARNING,
    detail:      Optional[str] = None,
) -> bool:
    """
    Show a confirmation dialog.

    Returns ``True`` if the user accepted, ``False`` if they cancelled
    (or closed the dialog by other means).
    """
    dlg = ThemedMessageDialog(
        kind, title, message,
        detail=detail,
        ok_text=ok_text,
        cancel_text=cancel_text,
        destructive=destructive,
        show_copy=False,
        parent=parent,
    )
    return dlg.exec() == QDialog.DialogCode.Accepted


__all__ = [
    "MessageKind",
    "ThemedMessageDialog",
    "show_info",
    "show_success",
    "show_warning",
    "show_error",
    "confirm",
]
