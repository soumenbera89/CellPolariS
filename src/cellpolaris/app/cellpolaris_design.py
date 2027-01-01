"""
cellpolaris_design.py
=====================
**Shared widget components**, v0.2.

Background
----------
Section 15 of the v0.2 professional-polish review noted that even after
``cellpolaris_theme.py`` consolidated the *visual tokens* (colors, fonts,
sizes), the individual workflow panels still defined their own copies
of buttons, banners, status badges, etc.  Each copy drifted slightly —
slightly different padding, slightly different hover color, slightly
different border radius — which is exactly the kind of visual
inconsistency the user noticed.

This module is the **single home** for every reusable composite widget.
Any new panel code (and any panel we refactor) should import its widgets
from here instead of writing inline styles.

What lives here
---------------
**Buttons**

* :class:`PrimaryButton`   — teal→blue gradient CTA  (Run, Apply, Save)
* :class:`SecondaryButton` — outlined teal           (Validate, Preview)
* :class:`GhostButton`     — neutral outline         (Browse, Open Folder, Copy)
* :class:`DangerButton`    — red outline             (Abort, Cancel, Delete)
* :class:`LinkButton`      — borderless text link

**Surfaces & structure**

* :class:`SectionCard`     — bordered card with a labelled header
* :class:`ParameterRow`    — Label + control + optional help icon
* :class:`Divider`         — thin horizontal or vertical separator

**Status & banners**

* :class:`StatusBadge`     — pill-shaped status chip (Ok / Warn / Error / Info)
* :class:`InfoBanner`      — calm contextual banner
* :class:`WarningBanner`   — yellow contextual banner
* :class:`ErrorBanner`     — red contextual banner

**Workflow**

* :class:`EmptyState`      — placeholder shown when a panel has nothing to display
* :class:`RunStatusBar`    — running / progress / ETA / cancel
* :class:`OutputFileList`  — list of saved files with "Open folder" actions
* :class:`PathPicker`      — label + entry + Browse + Open + Copy

Every component:

1. Reads its colors, sizes and fonts from :mod:`cellpolaris_theme` — no
   hex codes are inlined here.
2. Inherits from a standard Qt widget class so existing code that
   expects a ``QPushButton`` / ``QFrame`` / ``QLabel`` continues to work.
3. Sets ``background:transparent`` on neutral surfaces so they nest
   cleanly inside :class:`Card` without producing double-backgrounds.

These components do not replace the legacy classes in
``cellpolaris_gui.py`` or in the per-panel files — those keep working.
They are the canonical home for new code and the refactor target for
later steps.
"""

from __future__ import annotations

from typing import Callable, Optional, Sequence

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QClipboard, QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .cellpolaris_theme import FONT, PALETTE, RADIUS, SIZE


# ════════════════════════════════════════════════════════════════════
#  BUTTONS
# ════════════════════════════════════════════════════════════════════

class PrimaryButton(QPushButton):
    """Teal→blue gradient call-to-action (Run, Apply, Save, Continue)."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SIZE['h_button_pri'])
        P, R, F = PALETTE, RADIUS, FONT
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 {P['accent_teal']}, stop:1 {P['accent_blue']});
                color: {P['bg_window']};
                border: none;
                border-radius: {R['button']}px;
                padding: 9px 26px;
                font-weight: 700;
                font-size: {F['px_button_pri']}px;
                letter-spacing: 0.3px;
            }}
            QPushButton:hover{{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 {P['accent_teal_hi']}, stop:1 {P['accent_blue_hi']});
            }}
            QPushButton:disabled{{
                background: #1E3040;
                color: #3A5060;
            }}
            """
        )


class SecondaryButton(QPushButton):
    """Outlined teal button — Validate, Preview, Apply settings (not the Run)."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SIZE['h_button_sec'])
        P, R, F = PALETTE, RADIUS, FONT
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: transparent;
                color:      {P['accent_teal']};
                border:     1.5px solid {P['accent_teal']};
                border-radius: {R['button']}px;
                padding: 7px 20px;
                font-weight: 600;
                font-size: {F['px_button_sec']}px;
            }}
            QPushButton:hover{{
                background: rgba(0,201,167,0.10);
                border-color: {P['accent_teal_hi']};
                color: {P['accent_teal_hi']};
            }}
            QPushButton:disabled{{
                color: #2A4A40;
                border-color: #2A4A40;
            }}
            """
        )


class GhostButton(QPushButton):
    """Subtle outline button — Browse, Open Folder, Reset, Copy."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SIZE['h_button_sec'])
        P, R, F = PALETTE, RADIUS, FONT
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: {P['bg_panel']};
                color:      {P['fg_secondary']};
                border:     1px solid {P['border_card']};
                border-radius: {R['button']}px;
                padding: 6px 16px;
                font-weight: 600;
                font-size: {F['px_button_sec']}px;
            }}
            QPushButton:hover{{
                background:   #1F3146;
                color:        {P['accent_teal']};
                border-color: {P['accent_teal']};
            }}
            QPushButton:disabled{{
                background:   #15202E;
                color:        {P['fg_muted']};
                border-color: #1A2535;
            }}
            """
        )


class DangerButton(QPushButton):
    """Red-outlined button — Abort, Stop, Cancel, Delete."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SIZE['h_button_sec'])
        P, R, F = PALETTE, RADIUS, FONT
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: transparent;
                color:      {P['status_error']};
                border:     1.5px solid {P['status_error']};
                border-radius: {R['button']}px;
                padding: 7px 20px;
                font-weight: 600;
                font-size: {F['px_button_sec']}px;
            }}
            QPushButton:hover    {{ background: rgba(255,107,107,0.10); }}
            QPushButton:disabled {{
                color:        #4A2D2D;
                border-color: #4A2D2D;
            }}
            """
        )


class LinkButton(QPushButton):
    """Borderless text link — 'View details', 'Open log', 'Learn more'."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet(
            f"""
            QPushButton{{
                background: transparent;
                color: {PALETTE['accent_teal']};
                border: none;
                padding: 2px 4px;
                font-size: {FONT['px_body']}px;
                font-weight: 600;
                text-decoration: underline;
            }}
            QPushButton:hover {{ color: {PALETTE['accent_teal_hi']}; }}
            """
        )


# ════════════════════════════════════════════════════════════════════
#  SURFACES & STRUCTURE
# ════════════════════════════════════════════════════════════════════

class Divider(QFrame):
    """Thin neutral separator. Defaults to horizontal."""

    def __init__(self, orientation: str = "h", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        if orientation == "h":
            self.setFrameShape(QFrame.Shape.HLine)
            self.setFixedHeight(1)
        else:
            self.setFrameShape(QFrame.Shape.VLine)
            self.setFixedWidth(1)
        self.setStyleSheet(
            f"color: {PALETTE['border_subtle']}; "
            f"background: {PALETTE['border_subtle']};"
        )


class SectionCard(QFrame):
    """
    Card surface with an optional cased header.

    Use as the standard container for every grouped block of controls:

        card = SectionCard("Input folders", "Files CellPolariS will read from.")
        card.body().addWidget(...)
    """

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        P, R, S, F = PALETTE, RADIUS, SIZE, FONT
        self.setStyleSheet(
            f"QFrame{{background:{P['bg_card']};"
            f"border:1px solid {P['border_card']};"
            f"border-radius:{R['card']}px;}}"
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(
            S['pad_card_h'], S['pad_card_v'],
            S['pad_card_h'], S['pad_card_v'],
        )
        outer.setSpacing(S['gap_form'])

        if title:
            ttl = QLabel(title)
            ttl.setStyleSheet(
                f"color:{P['fg_primary']};"
                f"font-size:{F['px_title_card']}px;"
                f"font-weight:700;"
                f"background:transparent;"
                f"letter-spacing:0.2px;"
            )
            outer.addWidget(ttl)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setWordWrap(True)
            sub.setStyleSheet(
                f"color:{P['fg_tertiary']};"
                f"font-size:{F['px_small']}px;"
                f"background:transparent;"
                f"margin-bottom:4px;"
            )
            outer.addWidget(sub)

        # Body holder — child widgets/layouts get added here.
        self._body_widget = QWidget()
        self._body_widget.setStyleSheet("background:transparent;")
        self._body = QVBoxLayout(self._body_widget)
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setSpacing(S['gap_form'])
        outer.addWidget(self._body_widget)

    def body(self) -> QVBoxLayout:
        """Return the layout inside the card where child widgets go."""
        return self._body


class ParameterRow(QWidget):
    """
    A horizontal form row:  [right-aligned label]  [control]  [(?) help].

    Use for every "label : control" pair.  Keeps label widths consistent
    across all panels.
    """

    def __init__(
        self,
        label: str,
        control: QWidget,
        help_text: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SIZE['gap_inline'])

        self.label = QLabel(label)
        self.label.setFixedWidth(SIZE['w_field_label'])
        self.label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        self.label.setStyleSheet(
            f"color:{PALETTE['fg_field_label']};"
            f"font-size:{FONT['px_field_label']}px;"
            f"background:transparent;"
        )
        lay.addWidget(self.label)
        lay.addWidget(control, 1)

        if help_text:
            help_icon = QLabel("ⓘ")
            help_icon.setToolTip(help_text)
            help_icon.setCursor(Qt.CursorShape.WhatsThisCursor)
            help_icon.setStyleSheet(
                f"color:{PALETTE['fg_tertiary']};"
                f"font-size:{FONT['px_body']}px;"
                f"background:transparent;padding:0 4px;"
            )
            lay.addWidget(help_icon)


# ════════════════════════════════════════════════════════════════════
#  STATUS & BANNERS
# ════════════════════════════════════════════════════════════════════

class StatusBadge(QLabel):
    """
    Pill-shaped status chip.  Kind decides the color:

        StatusBadge("Ready", kind="ok")
        StatusBadge("Pending", kind="info")
        StatusBadge("Needs attention", kind="warn")
        StatusBadge("Failed", kind="error")
    """

    _KIND_COLORS = {
        "ok":      "status_ok",
        "info":    "fg_tertiary",
        "warn":    "status_warn",
        "error":   "status_error",
        "neutral": "fg_tertiary",
    }

    def __init__(
        self,
        text: str = "Ready",
        kind: str = "ok",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._kind = kind
        self.set_status(text, kind)

    def set_status(self, text: str, kind: str = "ok") -> None:
        self._kind = kind
        color_key = self._KIND_COLORS.get(kind, "status_ok")
        color = PALETTE[color_key]
        self.setText(f"● {text}")
        self.setStyleSheet(
            f"color: {color};"
            f"background: transparent;"
            f"border: 1px solid {_rgba(color, 0.40)};"
            f"border-radius: 11px;"
            f"padding: 4px 12px;"
            f"font-size: {FONT['px_small']}px;"
            f"font-weight: 700;"
        )


# Tiny helper: turn "#RRGGBB" into "rgba(r,g,b,alpha)" where alpha ∈ [0,1].
# Qt's stylesheet parser is unreliable about 8-digit hex (`#RRGGBBAA`) — it
# sometimes mixes alpha in ways that produce unexpected hues.  rgba() is
# always parsed correctly.
def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def _banner(text: str, color: str, icon: str = "i") -> QFrame:
    """Internal helper to build a contextual banner of any color.

    The leading vertical accent bar (3px solid color) tells the user
    what kind of banner this is at a glance; the rest of the surface is
    a low-opacity wash of the same color so the banner blends with the
    page rather than shouting at the reader.
    """
    P, F = PALETTE, FONT
    frame = QFrame()
    # qproperty + objectName allows the master stylesheet to leave us alone.
    frame.setObjectName("CPSBanner")
    frame.setStyleSheet(
        f"QFrame#CPSBanner{{"
        f"background: {_rgba(color, 0.10)};"
        f"border: 1px solid {_rgba(color, 0.45)};"
        f"border-left: 3px solid {color};"
        f"border-radius: 8px;}}"
    )
    lay = QHBoxLayout(frame)
    lay.setContentsMargins(14, 10, 14, 10)
    lay.setSpacing(10)

    ico = QLabel(icon)
    ico.setStyleSheet(
        f"color:{color};"
        f"font-size:{F['px_body']+3}px;"
        f"background:transparent;"
        f"font-weight:800;"
        f"border:none;"
    )
    ico.setFixedWidth(22)
    ico.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignTop)
    lay.addWidget(ico, 0, Qt.AlignmentFlag.AlignTop)

    msg = QLabel(text)
    msg.setWordWrap(True)
    msg.setStyleSheet(
        f"color:{P['fg_primary']};"
        f"font-size:{F['px_body']}px;"
        f"background:transparent;"
        f"border:none;"
    )
    lay.addWidget(msg, 1)
    return frame


def InfoBanner(text: str) -> QFrame:
    """Calm informational banner (teal accent)."""
    return _banner(text, PALETTE['accent_teal'], "i")


def WarningBanner(text: str) -> QFrame:
    """Yellow warning banner."""
    return _banner(text, PALETTE['status_warn'], "!")


def ErrorBanner(text: str) -> QFrame:
    """Red error banner."""
    return _banner(text, PALETTE['status_error'], "×")


# ════════════════════════════════════════════════════════════════════
#  WORKFLOW WIDGETS
# ════════════════════════════════════════════════════════════════════

class EmptyState(QWidget):
    """
    Polite placeholder shown when a panel has nothing to display yet.

    The feedback (Sections 8, 11) made this a priority: instead of an
    empty preview area, every panel should explain *why* it's empty and
    *what to do* to fill it.

    Example::

        EmptyState(
            title="No segmentation preview yet.",
            steps=[
                "Confirm input folder",
                "Choose segmentation method",
                "Click Run Segmentation",
            ],
            note="After running, masks and cropped cells will appear here.",
        )
    """

    def __init__(
        self,
        title: str,
        steps: Optional[Sequence[str]] = None,
        note: str = "",
        icon: str = "ⓘ",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        P, F = PALETTE, FONT

        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 40, 40, 40)
        outer.setSpacing(14)
        outer.addStretch()

        ico = QLabel(icon)
        ico.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        ico.setStyleSheet(
            f"color:{P['fg_tertiary']};font-size:42px;background:transparent;"
        )
        outer.addWidget(ico)

        ttl = QLabel(title)
        ttl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        ttl.setWordWrap(True)
        ttl.setStyleSheet(
            f"color:{P['fg_primary']};"
            f"font-size:{F['px_title_card']}px;"
            f"font-weight:700;background:transparent;"
        )
        outer.addWidget(ttl)

        if steps:
            steps_box = QFrame()
            steps_box.setStyleSheet(
                f"QFrame{{background:{P['bg_panel']};"
                f"border:1px solid {P['border_card']};"
                f"border-radius:10px;}}"
            )
            sl = QVBoxLayout(steps_box)
            sl.setContentsMargins(22, 16, 22, 16)
            sl.setSpacing(6)
            for i, step in enumerate(steps, start=1):
                row = QLabel(f"  {i}.   {step}")
                row.setStyleSheet(
                    f"color:{P['fg_secondary']};"
                    f"font-size:{F['px_body']}px;"
                    f"background:transparent;"
                )
                sl.addWidget(row)
            steps_box.setMaximumWidth(440)
            container = QHBoxLayout()
            container.addStretch()
            container.addWidget(steps_box)
            container.addStretch()
            outer.addLayout(container)

        if note:
            n = QLabel(note)
            n.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            n.setWordWrap(True)
            n.setStyleSheet(
                f"color:{P['fg_tertiary']};"
                f"font-size:{F['px_small']}px;"
                f"background:transparent;font-style:italic;"
                f"margin-top:4px;"
            )
            outer.addWidget(n)

        outer.addStretch()


class RunStatusBar(QFrame):
    """
    Compact running-status strip.

    Shows what's running, a 0–100 progress %, ETA, and a Cancel button.
    Designed to live at the bottom of any workflow panel.

    Usage::

        bar = RunStatusBar()
        bar.start("Running segmentation")
        bar.update(percent=33, message="Image 14 / 42 · Cells detected: 382",
                   elapsed="02:14", remaining="04:30")
        bar.finish("Segmentation complete.")
    """

    cancel_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        P, F, R = PALETTE, FONT, RADIUS
        self.setStyleSheet(
            f"QFrame{{background:{P['bg_panel']};"
            f"border:1px solid {P['border_card']};"
            f"border-radius:{R['card']}px;}}"
        )
        self.setMinimumHeight(64)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        lay.setSpacing(14)

        # Left: animated dot + headline + sub-line.
        left = QVBoxLayout()
        left.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(8)
        self._dot = QLabel("●")
        self._dot.setStyleSheet(
            f"color:{P['fg_tertiary']};font-size:14px;background:transparent;"
        )
        head.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self._title = QLabel("Idle")
        self._title.setStyleSheet(
            f"color:{P['fg_primary']};font-weight:700;"
            f"font-size:{F['px_body']}px;background:transparent;"
        )
        head.addWidget(self._title, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch()
        left.addLayout(head)

        self._sub = QLabel("")
        self._sub.setStyleSheet(
            f"color:{P['fg_tertiary']};"
            f"font-size:{F['px_small']}px;background:transparent;"
        )
        left.addWidget(self._sub)
        lay.addLayout(left, 1)

        # Right: percent / ETA, then Cancel.
        right = QVBoxLayout()
        right.setSpacing(2)
        right.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._pct = QLabel("")
        self._pct.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._pct.setStyleSheet(
            f"color:{P['accent_teal']};font-weight:700;"
            f"font-size:{F['px_body']}px;background:transparent;"
        )
        right.addWidget(self._pct)

        self._eta = QLabel("")
        self._eta.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._eta.setStyleSheet(
            f"color:{P['fg_tertiary']};"
            f"font-size:{F['px_small']}px;background:transparent;"
        )
        right.addWidget(self._eta)
        lay.addLayout(right)

        self._cancel = DangerButton("Cancel")
        self._cancel.setMinimumHeight(34)
        self._cancel.setVisible(False)
        self._cancel.clicked.connect(self.cancel_requested.emit)
        lay.addWidget(self._cancel)

    def start(self, title: str) -> None:
        """Switch to a "running" visual state."""
        self._dot.setStyleSheet(
            f"color:{PALETTE['accent_teal']};font-size:14px;background:transparent;"
        )
        self._title.setText(title)
        self._sub.setText("")
        self._pct.setText("0%")
        self._eta.setText("")
        self._cancel.setVisible(True)

    def update(
        self,
        percent: Optional[int] = None,
        message: str = "",
        elapsed: str = "",
        remaining: str = "",
    ) -> None:
        """Push a progress update onto the bar."""
        if message:
            self._sub.setText(message)
        if percent is not None:
            self._pct.setText(f"{int(percent)}%")
        eta_parts = []
        if elapsed:
            eta_parts.append(f"Elapsed {elapsed}")
        if remaining:
            eta_parts.append(f"ETA {remaining}")
        if eta_parts:
            self._eta.setText("  ·  ".join(eta_parts))

    def finish(self, message: str = "Completed.") -> None:
        """Switch to a "done" visual state."""
        self._dot.setStyleSheet(
            f"color:{PALETTE['status_ok']};font-size:14px;background:transparent;"
        )
        self._title.setText("Completed")
        self._sub.setText(message)
        self._pct.setText("100%")
        self._eta.setText("")
        self._cancel.setVisible(False)

    def fail(self, message: str = "Run failed.") -> None:
        """Switch to a "failed" visual state."""
        self._dot.setStyleSheet(
            f"color:{PALETTE['status_error']};font-size:14px;background:transparent;"
        )
        self._title.setText("Failed")
        self._sub.setText(message)
        self._pct.setText("")
        self._eta.setText("")
        self._cancel.setVisible(False)

    def reset(self) -> None:
        """Return to the idle state."""
        self._dot.setStyleSheet(
            f"color:{PALETTE['fg_tertiary']};font-size:14px;background:transparent;"
        )
        self._title.setText("Idle")
        self._sub.setText("")
        self._pct.setText("")
        self._eta.setText("")
        self._cancel.setVisible(False)


class OutputFileList(QWidget):
    """
    Compact "Saved:" panel listing files produced by a stage.

    Used after Polarity Calculation, Clustering, etc.  Shows a checkmark
    next to each filename and a single "Open Output Folder" link.
    """

    open_folder_requested = pyqtSignal(str)   # emits the folder path

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        self._folder: str = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self._title = QLabel("Saved files")
        self._title.setStyleSheet(
            f"color:{PALETTE['fg_secondary']};"
            f"font-size:{FONT['px_label']}px;"
            f"font-weight:700;background:transparent;"
        )
        lay.addWidget(self._title)

        self._list_widget = QWidget()
        self._list_widget.setStyleSheet("background:transparent;")
        self._list = QVBoxLayout(self._list_widget)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(4)
        lay.addWidget(self._list_widget)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 4, 0, 0)
        self._open_btn = GhostButton("Open Output Folder")
        self._open_btn.clicked.connect(self._emit_open)
        footer.addWidget(self._open_btn)
        footer.addStretch()
        lay.addLayout(footer)

    def set_files(self, folder: str, filenames: Sequence[str]) -> None:
        """Replace the displayed file list."""
        self._folder = folder
        # Clear existing rows.
        while self._list.count():
            item = self._list.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for fn in filenames:
            row = QLabel(f"  ✓   {fn}")
            row.setStyleSheet(
                f"color:{PALETTE['fg_primary']};"
                f"font-size:{FONT['px_body']}px;background:transparent;"
            )
            self._list.addWidget(row)

    def _emit_open(self) -> None:
        if self._folder:
            self.open_folder_requested.emit(self._folder)


class PathPicker(QWidget):
    """
    Full path-selection row:  [Label] [Entry] [Browse] [Open] [Copy].

    The Open and Copy buttons are recent additions (Section 6 of the
    feedback) — they let the user verify the path quickly without
    leaving the GUI.
    """

    browse_requested = pyqtSignal()
    open_requested = pyqtSignal(str)
    copied = pyqtSignal(str)

    def __init__(
        self,
        label: str,
        placeholder: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SIZE['gap_inline'])

        self.label = QLabel(label)
        self.label.setFixedWidth(SIZE['w_field_label'])
        self.label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        self.label.setStyleSheet(
            f"color:{PALETTE['fg_field_label']};"
            f"font-size:{FONT['px_field_label']}px;"
            f"background:transparent;"
        )
        lay.addWidget(self.label)

        self.entry = QLineEdit()
        self.entry.setPlaceholderText(
            placeholder or f"Select {label.lower()} …"
        )
        lay.addWidget(self.entry, 1)

        self.btn_browse = GhostButton("Browse")
        self.btn_browse.setMinimumWidth(80)
        self.btn_browse.clicked.connect(self.browse_requested.emit)
        lay.addWidget(self.btn_browse)

        self.btn_open = GhostButton("Open")
        self.btn_open.setMinimumWidth(70)
        self.btn_open.setToolTip("Open this folder in your file browser")
        self.btn_open.clicked.connect(
            lambda: self.open_requested.emit(self.entry.text())
        )
        lay.addWidget(self.btn_open)

        self.btn_copy = GhostButton("Copy")
        self.btn_copy.setMinimumWidth(60)
        self.btn_copy.setToolTip("Copy this path to the clipboard")
        self.btn_copy.clicked.connect(self._do_copy)
        lay.addWidget(self.btn_copy)

    # -- helpers ------------------------------------------------------
    def text(self) -> str:
        return self.entry.text()

    def setText(self, value: str) -> None:
        self.entry.setText(value)

    def _do_copy(self) -> None:
        text = self.entry.text()
        if not text:
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text, QClipboard.Mode.Clipboard)
            self.copied.emit(text)


# ════════════════════════════════════════════════════════════════════
#  STEPPER BAR — slim workflow tracker (Step 2 of v0.2)
# ════════════════════════════════════════════════════════════════════

class StepperBar(QWidget):
    """
    Slim, dedicated workflow tracker.

    The pre-v0.2 implementation crammed the stage tracker into the same
    horizontal slot as the page title and the mode chips, which meant
    the stages got truncated and the bar felt cluttered.  This widget
    is a dedicated, full-width strip that lives on its own row.

    Each stage is a click target:  ●  Label  ─  ●  Label  ─  …

    State is set per stage via :meth:`set_states` which takes a
    ``dict[key, state]`` where ``state`` is one of:

        "not_started"  → gray
        "current"      → teal (highlighted)
        "completed"    → green
        "needs_attn"   → yellow
        "failed"       → red

    Emits :pysig:`stage_clicked(key: str)` when the user clicks a stage.
    """

    stage_clicked = pyqtSignal(str)

    # State → palette key.  Keep the wording in sync with the named
    # tokens defined in cellpolaris_theme.PALETTE.
    _STATE_COLORS = {
        "not_started": "stage_not_started",
        "current":     "stage_current",
        "completed":   "stage_completed",
        "needs_attn":  "stage_needs_attn",
        "failed":      "stage_failed",
    }

    def __init__(
        self,
        stages: Sequence[tuple],   # list of (key: str, label: str)
        parent: Optional[QWidget] = None,
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        self._stages = list(stages)
        self._states: dict = {key: "not_started" for key, _ in self._stages}
        self._dot_labels: dict = {}
        self._text_labels: dict = {}
        self._connectors: list = []
        self._compact = bool(compact)

        # Geometry tokens that switch with `compact`.  These are the
        # only knobs the rest of the class consults — everything else
        # is shape-preserving across the two modes.
        if self._compact:
            self._dot_px       = 12        # dot diameter
            self._dot_font_px  = 9
            self._lbl_font_px  = 10
            self._stage_pad    = (4, 1, 4, 1)
            self._bar_pad      = (4, 4, 4, 4)
            self._line_offset  = 7         # vertical-align the connector with the dot
            self._lbl_spacing  = 2
        else:
            self._dot_px       = 18
            self._dot_font_px  = 11
            self._lbl_font_px  = FONT['px_small']
            self._stage_pad    = (6, 2, 6, 2)
            self._bar_pad      = (8, 8, 8, 8)
            self._line_offset  = 10
            self._lbl_spacing  = 4

        lay = QHBoxLayout(self)
        lay.setContentsMargins(*self._bar_pad)
        lay.setSpacing(0)

        for i, (key, label) in enumerate(self._stages):
            stage = self._build_stage(key, label)
            lay.addWidget(stage)
            if i < len(self._stages) - 1:
                conn = self._build_connector()
                self._connectors.append(conn)
                lay.addWidget(conn, 1)

        self._repaint()

    def _build_stage(self, key: str, label: str) -> QWidget:
        """One stage = dot + label, stacked vertically and clickable."""
        wrap = QWidget()
        wrap.setCursor(Qt.CursorShape.PointingHandCursor)
        wrap.setStyleSheet("background:transparent;")
        wrap.setToolTip(f"Go to {label}")
        wrap.mousePressEvent = lambda _e, k=key: self.stage_clicked.emit(k)

        col = QVBoxLayout(wrap)
        col.setContentsMargins(*self._stage_pad)
        col.setSpacing(self._lbl_spacing)
        col.setAlignment(Qt.AlignmentFlag.AlignCenter)

        dot = QLabel("●")
        dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dot.setFixedHeight(self._dot_px)
        col.addWidget(dot)
        self._dot_labels[key] = dot

        lbl = QLabel(label)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(lbl)
        self._text_labels[key] = lbl

        return wrap

    def _build_connector(self) -> QWidget:
        """
        Thin 1-pixel line connecting adjacent stages.

        Wrapped in a vertical column with a top spacer so the line sits
        at the dot's vertical centre (not vertically-centred across the
        whole stage, which would put it through the labels).
        """
        wrap = QWidget()
        wrap.setStyleSheet("background:transparent;")
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        # Push the connector down so its 2-px line sits on the dot's
        # vertical centre.  `_line_offset` is mode-aware.
        col.addSpacing(self._line_offset)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedHeight(2)
        line.setStyleSheet(
            f"background:{PALETTE['border_subtle']};"
            f"color:{PALETTE['border_subtle']};border:none;"
        )
        col.addWidget(line)
        col.addStretch()
        wrap._line = line  # type: ignore[attr-defined]
        return wrap

    # ── public API ──────────────────────────────────────────────────

    def set_states(self, states: dict) -> None:
        """Update one or more stages.  Unmentioned keys keep their state."""
        for k, v in states.items():
            if k in self._states and v in self._STATE_COLORS:
                self._states[k] = v
        self._repaint()

    def set_current(self, key: str) -> None:
        """
        Mark ``key`` as the current stage.

        Stages before ``key`` that are still "not_started" are promoted
        to "completed" — this matches the user's expectation that
        "if I'm on stage 3, stages 1 and 2 must be done".  Stages
        already marked "failed" / "needs_attn" are left alone.
        """
        seen_current = False
        for k, _ in self._stages:
            if k == key:
                self._states[k] = "current"
                seen_current = True
            elif not seen_current and self._states[k] == "not_started":
                self._states[k] = "completed"
        self._repaint()

    def state_of(self, key: str) -> str:
        return self._states.get(key, "not_started")

    # ── internal ────────────────────────────────────────────────────

    def _color_for(self, state: str) -> str:
        return PALETTE[self._STATE_COLORS.get(state, "stage_not_started")]

    def _repaint(self) -> None:
        dot_px        = self._dot_px
        dot_radius_px = dot_px // 2
        dot_font_px   = self._dot_font_px
        big_font_px   = max(dot_font_px + 3, 12)   # used for the "filled" glyph
        lbl_font_px   = self._lbl_font_px

        for key, _ in self._stages:
            state = self._states[key]
            color = self._color_for(state)

            # Dot.  Current stage gets a ring; completed gets filled;
            # failed / needs_attn get filled with their respective hue.
            dot = self._dot_labels[key]
            if state == "current":
                dot.setStyleSheet(
                    f"color:{color};"
                    f"background:{_rgba(color, 0.22)};"
                    f"border:1.5px solid {color};"
                    f"border-radius:{dot_radius_px}px;"
                    f"font-size:{dot_font_px}px;"
                    f"min-width:{dot_px}px;max-width:{dot_px}px;"
                    f"min-height:{dot_px}px;max-height:{dot_px}px;"
                    f"padding:0;"
                )
            elif state == "not_started":
                dot.setStyleSheet(
                    f"color:transparent;"
                    f"background:transparent;"
                    f"border:1.5px solid {color};"
                    f"border-radius:{dot_radius_px}px;"
                    f"font-size:{dot_font_px}px;"
                    f"min-width:{dot_px}px;max-width:{dot_px}px;"
                    f"min-height:{dot_px}px;max-height:{dot_px}px;"
                )
            else:  # completed, failed, needs_attn
                dot.setStyleSheet(
                    f"color:{color};"
                    f"background:transparent;"
                    f"border:none;"
                    f"font-size:{big_font_px}px;"
                    f"min-width:{dot_px}px;max-width:{dot_px}px;"
                    f"min-height:{dot_px}px;max-height:{dot_px}px;"
                )

            # Label
            lbl = self._text_labels[key]
            if state == "current":
                lbl.setStyleSheet(
                    f"color:{color};"
                    f"font-size:{lbl_font_px}px;"
                    f"font-weight:800;background:transparent;"
                    f"letter-spacing:0.3px;"
                )
            elif state == "not_started":
                lbl.setStyleSheet(
                    f"color:{PALETTE['fg_muted']};"
                    f"font-size:{lbl_font_px}px;"
                    f"font-weight:600;background:transparent;"
                )
            else:
                lbl.setStyleSheet(
                    f"color:{color};"
                    f"font-size:{lbl_font_px}px;"
                    f"font-weight:700;background:transparent;"
                )

        # Connectors: a connector between two adjacent stages is
        # "completed" (teal-tinted) only if the left stage is actually
        # *completed*.  A "current" stage means in-progress, so the
        # line leading away from it stays gray until the stage is done.
        for i, conn_wrap in enumerate(self._connectors):
            left_key = self._stages[i][0]
            left_state = self._states[left_key]
            if left_state == "completed":
                color = self._color_for("completed")
            else:
                color = PALETTE['border_subtle']
            inner = getattr(conn_wrap, "_line", conn_wrap)
            inner.setStyleSheet(
                f"background:{color};color:{color};border:none;"
            )




__all__ = [
    # Buttons
    "PrimaryButton",
    "SecondaryButton",
    "GhostButton",
    "DangerButton",
    "LinkButton",
    # Structure
    "Divider",
    "SectionCard",
    "ParameterRow",
    # Status & banners
    "StatusBadge",
    "InfoBanner",
    "WarningBanner",
    "ErrorBanner",
    # Workflow
    "EmptyState",
    "RunStatusBar",
    "OutputFileList",
    "PathPicker",
    "StepperBar",
]
