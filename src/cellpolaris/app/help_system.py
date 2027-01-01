"""
help_system.py
==============
Contextual help — a small "(?)" :class:`HelpIcon` widget and a
:class:`TooltipRegistry` for sharing tooltip / long-help strings across
the codebase.

Background
----------
CellPolariS is a fairly deep scientific tool: every workflow panel has
half a dozen settings whose meaning (intensity threshold, watershed
parameters, polarity harmonic, *etc.*) isn't obvious to someone reading
the UI for the first time.  Until now help has lived in two places:

* per-widget ``setToolTip`` calls scattered through every panel
  (currently 96 instances across the codebase);
* the bundled ``CELLPOLARIS_USER_GUIDE.md``, which is too long to
  consult in the middle of a run.

This module bridges the gap with two complementary primitives:

1. **A small (?) icon next to any control.**  Hovering it shows the
   short tooltip; clicking it opens a small themed popup with a longer
   HTML-rendered explanation.  No regression risk — the icon is opt-in
   per call site.

2. **A central registry** for help strings.  Each panel can register its
   tooltips once at startup (e.g. ``"segmentation.threshold"``) and then
   refer to them by key everywhere the same parameter appears.  Future
   localisation hooks can plug into the registry without touching the
   call sites.

Public API
----------
* :class:`HelpIcon` — the click-for-popover widget.
* :class:`HelpEntry` — a (short, long_html) record produced by the
  registry.
* :class:`TooltipRegistry` — a module-level singleton (also usable as
  classmethods).

  - ``TooltipRegistry.register(key, short, long_html=None) -> HelpEntry``
  - ``TooltipRegistry.get(key) -> Optional[HelpEntry]``
  - ``TooltipRegistry.has(key) -> bool``
  - ``TooltipRegistry.keys() -> list[str]``
  - ``TooltipRegistry.clear()``  *(used in tests)*
  - ``TooltipRegistry.install_on(widget, key)`` — set the widget's
    ``toolTip`` from the registry without adding an icon.
  - ``TooltipRegistry.make_icon(key, parent=None) -> HelpIcon`` — build
    a :class:`HelpIcon` pre-loaded with the entry under ``key``.

* :func:`pre_register_defaults()` — populate the registry with the
  default CellPolariS keys (called once at module import time so the
  registry is populated even before ``cellpolaris_gui`` runs).

Design notes
------------
* Pure leaf module — imports ``PyQt6`` only, with optional theme
  constants behind a ``try/except`` (same pattern as the other Step 6
  modules).  Never imports any panel module or the main GUI.
* The HelpIcon is a ``QLabel`` for visual fidelity (no button chrome)
  and intercepts mouse events explicitly.  This keeps it tiny (16×16
  by default) and a good neighbour to label / line-edit rows.
* The popover is a ``QFrame`` shown with the ``Qt.Popup`` window flag
  so it dismisses on outside-click automatically.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QPoint, pyqtSignal
from PyQt6.QtGui import QCursor, QMouseEvent, QEnterEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


# ─────────────────────────────────────────────────────────────────────────
#  Palette
# ─────────────────────────────────────────────────────────────────────────
try:                              # pragma: no cover  (theme path is normal)
    from .cellpolaris_theme import PALETTE as _P
    _CLR_CARD_BG     = _P["bg_card"]
    _CLR_CARD_BORDER = _P["border_card"]
    _CLR_OVERLAY     = _P["bg_overlay"]
    _CLR_TEXT        = _P["fg_primary"]
    _CLR_HINT        = _P["fg_secondary"]
    _CLR_MUTED       = _P["fg_tertiary"]
    _CLR_TEAL        = _P["accent_teal"]
except Exception:                 # pragma: no cover — defensive fallback
    _CLR_CARD_BG     = "#131E2A"
    _CLR_CARD_BORDER = "#1E3040"
    _CLR_OVERLAY     = "#0A1520"
    _CLR_TEXT        = "#E8EFF5"
    _CLR_HINT        = "#A8C0D2"
    _CLR_MUTED       = "#7090A8"
    _CLR_TEAL        = "#00C9A7"


# ─────────────────────────────────────────────────────────────────────────
#  HelpEntry  (a small dataclass record)
# ─────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class HelpEntry:
    """One help record — a short tooltip and an optional long HTML body."""

    key:       str
    short:     str
    long_html: Optional[str] = None

    def has_long(self) -> bool:
        return bool(self.long_html and self.long_html.strip())


# ─────────────────────────────────────────────────────────────────────────
#  Help popover (used internally by HelpIcon)
# ─────────────────────────────────────────────────────────────────────────
class _HelpPopover(QFrame):
    """
    Self-dismissing themed popover used by :class:`HelpIcon` on click.

    The popover uses the ``Qt.Popup`` window flag so the Qt event loop
    closes it automatically when the user clicks anywhere outside it
    (or presses ``Escape``).
    """

    def __init__(
        self,
        title:     str,
        body_html: str,
        parent:    Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(
            f"_HelpPopover{{background:{_CLR_CARD_BG};"
            f"border:1px solid {_CLR_TEAL};"
            "border-radius:8px;}"
        )
        self.setMinimumWidth(280)
        self.setMaximumWidth(420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            f"color:{_CLR_TEAL};font-size:12px;font-weight:700;"
            "letter-spacing:1px;background:transparent;border:none;"
        )
        title_lbl.setWordWrap(True)
        lay.addWidget(title_lbl)

        body_lbl = QLabel(body_html or "")
        body_lbl.setTextFormat(Qt.TextFormat.RichText)
        body_lbl.setWordWrap(True)
        body_lbl.setOpenExternalLinks(True)
        body_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        body_lbl.setStyleSheet(
            f"color:{_CLR_HINT};font-size:13px;line-height:1.45;"
            "background:transparent;border:none;"
        )
        lay.addWidget(body_lbl)

        self.adjustSize()


# ─────────────────────────────────────────────────────────────────────────
#  HelpIcon
# ─────────────────────────────────────────────────────────────────────────
class HelpIcon(QLabel):
    """
    A small (16×16 by default) ``(?)`` icon that

    * shows the *short* tooltip on hover, and
    * opens a themed popover containing the *long* HTML body on click.

    Construct directly from strings::

        icon = HelpIcon(short="Otsu threshold value (0..255).",
                        long_html="<p>Set the absolute threshold …</p>")

    or via the registry::

        icon = TooltipRegistry.make_icon("segmentation.threshold")

    The icon is a ``QLabel`` for visual fidelity; we override the mouse
    handlers explicitly rather than subclassing a button so the chrome
    stays minimal and the icon doesn't accidentally consume Tab focus.
    """

    #: Emitted on click; useful for tests that want to assert wiring.
    clicked = pyqtSignal()

    def __init__(
        self,
        short:     str = "",
        long_html: Optional[str] = None,
        *,
        title:     Optional[str] = None,
        size:      int = 16,
        parent:    Optional[QWidget] = None,
    ) -> None:
        super().__init__("?", parent)
        self._short:     str           = short or ""
        self._long_html: Optional[str] = long_html
        self._title:     str           = title or "Help"

        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(QCursor(Qt.CursorShape.WhatsThisCursor))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._apply_style(hovered=False)
        if self._short:
            self.setToolTip(self._short)

    # ── Public API ────────────────────────────────────────────────────────
    def set_help(
        self,
        short:     Optional[str] = None,
        long_html: Optional[str] = None,
        *,
        title:     Optional[str] = None,
    ) -> None:
        """Update the icon's tooltip / long body / popover title."""
        if short is not None:
            self._short = short
            self.setToolTip(short)
        if long_html is not None:
            self._long_html = long_html
        if title is not None:
            self._title = title

    @property
    def short_text(self) -> str:
        return self._short

    @property
    def long_html(self) -> Optional[str]:
        return self._long_html

    @property
    def title(self) -> str:
        return self._title

    # ── Event hooks ───────────────────────────────────────────────────────
    def enterEvent(self, ev: QEnterEvent) -> None:  # noqa: D401  (Qt API name)
        self._apply_style(hovered=True)
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:               # noqa: D401  (Qt API name)
        self._apply_style(hovered=False)
        super().leaveEvent(ev)

    def mouseReleaseEvent(self, ev: QMouseEvent) -> None:  # noqa: D401
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            self._show_popover()
        super().mouseReleaseEvent(ev)

    # ── Helpers ───────────────────────────────────────────────────────────
    def _apply_style(self, hovered: bool) -> None:
        color = _CLR_TEAL if hovered else _CLR_MUTED
        self.setStyleSheet(
            f"QLabel{{color:{color};"
            f"background:transparent;"
            f"border:1px solid {color};"
            "border-radius:8px;"
            "font-size:10px;font-weight:800;"
            "letter-spacing:0;}"
        )

    def _show_popover(self) -> None:
        """Show the long-form popover anchored just below the icon."""
        long_html = self._long_html or f"<p>{self._short or 'No help available.'}</p>"
        pop = _HelpPopover(self._title, long_html, parent=self.window() or self)
        # Anchor under the icon, nudged a few pixels for breathing room.
        pos = self.mapToGlobal(QPoint(0, self.height() + 4))
        pop.move(pos)
        pop.show()
        pop.setFocus(Qt.FocusReason.PopupFocusReason)


# ─────────────────────────────────────────────────────────────────────────
#  TooltipRegistry
# ─────────────────────────────────────────────────────────────────────────
class TooltipRegistry:
    """
    Module-level registry of :class:`HelpEntry` records, keyed by string.

    The keys follow a dotted convention so panels can namespace their
    help strings::

        "segmentation.threshold"
        "morphology.skip_button"
        "polarity.harmonic"
        "clustering.epsilon"

    Use as classmethods — the registry is process-global.

    Examples
    --------
    >>> TooltipRegistry.register("foo.bar", "short tip", "<p>long body</p>")
    HelpEntry(key='foo.bar', short='short tip', long_html='<p>long body</p>')
    >>> TooltipRegistry.has("foo.bar")
    True
    >>> TooltipRegistry.get("foo.bar").short
    'short tip'
    """

    _entries: Dict[str, HelpEntry] = {}

    # ── Classmethod API ───────────────────────────────────────────────────
    @classmethod
    def register(
        cls,
        key:       str,
        short:     str,
        long_html: Optional[str] = None,
    ) -> HelpEntry:
        """Register or overwrite a help entry; return the entry."""
        if not key:
            raise ValueError("TooltipRegistry.register: key must be non-empty")
        entry = HelpEntry(key=key, short=short, long_html=long_html)
        cls._entries[key] = entry
        return entry

    @classmethod
    def get(cls, key: str) -> Optional[HelpEntry]:
        return cls._entries.get(key)

    @classmethod
    def has(cls, key: str) -> bool:
        return key in cls._entries

    @classmethod
    def keys(cls) -> List[str]:
        return sorted(cls._entries.keys())

    @classmethod
    def clear(cls) -> None:
        """Empty the registry — used in tests."""
        cls._entries.clear()

    @classmethod
    def install_on(cls, widget: QWidget, key: str) -> bool:
        """
        Attach the registry's short tip to ``widget`` via ``setToolTip``.

        Returns ``True`` if the key existed and the tooltip was installed;
        ``False`` if the key is unknown (in which case the widget is
        unchanged).  Never raises — missing help is a non-fatal condition
        in production (the GUI keeps working with no tooltip).
        """
        entry = cls.get(key)
        if entry is None:
            return False
        if entry.short:
            widget.setToolTip(entry.short)
        return True

    @classmethod
    def make_icon(
        cls,
        key:    str,
        parent: Optional[QWidget] = None,
        *,
        size:   int = 16,
    ) -> HelpIcon:
        """
        Construct a :class:`HelpIcon` pre-loaded from the registry.

        If the key is missing, the icon is built with a generic
        placeholder tooltip — the call never raises.  Callers that want
        a hard failure should check :meth:`has` first.
        """
        entry = cls.get(key)
        if entry is None:
            return HelpIcon(short=f"(no help registered for '{key}')",
                            long_html=None,
                            parent=parent,
                            size=size)
        # Use the last dotted segment as a default popover title (e.g.
        # "segmentation.threshold" → "Threshold").
        nice_title = entry.key.rsplit(".", 1)[-1].replace("_", " ").title()
        return HelpIcon(
            short=entry.short,
            long_html=entry.long_html,
            title=nice_title,
            parent=parent,
            size=size,
        )


# ─────────────────────────────────────────────────────────────────────────
#  Convenience: a labelled help row [Label]  [(?) icon]
# ─────────────────────────────────────────────────────────────────────────
class HelpLabel(QWidget):
    """
    A small composite widget that renders a label followed by a
    :class:`HelpIcon` on its right.  Useful inside form rows where the
    icon would otherwise need a separate layout slot.

    Example
    -------
    ::

        row.addWidget(HelpLabel("Threshold", key="segmentation.threshold"))
        row.addWidget(spin_box)
    """

    def __init__(
        self,
        text:    str,
        *,
        key:     Optional[str] = None,
        short:   Optional[str] = None,
        long_html: Optional[str] = None,
        parent:  Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet("background:transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self.label = QLabel(text)
        self.label.setStyleSheet(
            f"color:{_CLR_HINT};font-size:13px;background:transparent;"
        )
        lay.addWidget(self.label)

        if key is not None:
            self.icon = TooltipRegistry.make_icon(key, parent=self)
        else:
            self.icon = HelpIcon(short=short or "", long_html=long_html, parent=self)
        lay.addWidget(self.icon)
        lay.addStretch()


# ─────────────────────────────────────────────────────────────────────────
#  Default help entries
# ─────────────────────────────────────────────────────────────────────────
# A small starter set of help strings for the most prominent settings.
# Panels can extend this at startup; the registry is process-global.
_DEFAULTS: Dict[str, tuple] = {
    # ════════════════════════════════════════════════════════════════════
    #  GETTING STARTED  —  high-level orientation for new users
    # ════════════════════════════════════════════════════════════════════
    "getting_started.welcome": (
        "New to CellPolariS? Start here.",
        "<h3>👋 Welcome to CellPolariS</h3>"
        "<p>CellPolariS measures how unevenly a fluorescence signal is "
        "distributed inside each cell — its <b>polarity</b>. You start "
        "with raw microscopy images and finish with per-cell polarity "
        "scores, plots, and optional clusters.</p>"
        "<p><b>The seven tabs along the top are a pipeline.</b> "
        "Work through them in order:</p>"
        "<ol>"
        "<li><b>Setup</b> — choose your data folder and analysis mode.</li>"
        "<li><b>Files</b> — organise raw TIFFs into the standard layout.</li>"
        "<li><b>Segment</b> — find cell outlines.</li>"
        "<li><b>Morphology</b> — clean up cell shapes (optional).</li>"
        "<li><b>Polarity</b> — compute the polarity scores.</li>"
        "<li><b>Visualize</b> — density plots and comparisons.</li>"
        "<li><b>Cluster</b> — group cells by polarity signature.</li>"
        "</ol>"
        "<p>Each tab passes its results to the next automatically — you "
        "never copy file paths between steps.</p>"
        "<p>💡 <b>Tip:</b> hover the <code>?</code> icons anywhere to see "
        "what each control does. Click them for a longer explanation.</p>",
    ),
    "getting_started.workflow": (
        "How the seven tabs connect — the CellPolariS pipeline.",
        "<h3>The CellPolariS pipeline</h3>"
        "<p>Your raw microscopy folder flows through seven stages. Each "
        "stage writes into a single <code>Analysis_YYMMDD_HHMM/</code> "
        "workspace, so any tab can be re-run without breaking the next.</p>"
        "<p><b>Tip:</b> the active tab is highlighted in the sidebar. "
        "Each tab has a status card showing whether it's <i>ready</i>, "
        "<i>running</i>, <i>done</i>, or <i>needs attention</i>.</p>"
        "<p>If a downstream tab looks empty, scroll up to the tab before "
        "it — that one is usually the bottleneck.</p>",
    ),
    "getting_started.fixed_vs_live": (
        "Fixed-cell vs Live-cell mode — pick the right one upfront.",
        "<h3>Fixed-cell vs Live-cell mode</h3>"
        "<p><b>Fixed-cell mode</b> — each image is one time-point. Use "
        "this for chemically-fixed samples, IF/IHC, or any one-shot "
        "imaging. CellPolariS processes each image independently.</p>"
        "<p><b>Live-cell mode</b> — each image is one frame in a "
        "time-lapse. File names must contain a timepoint tag like "
        "<code>_T001_</code>, <code>_T002_</code>… CellPolariS groups "
        "frames by timepoint and computes polarity as a trajectory "
        "per cell.</p>"
        "<p>You pick the mode in <b>Setup</b> (Tab 1) and it propagates "
        "through every later tab. Switch modes only by starting a "
        "fresh analysis.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  SETUP TAB
    # ════════════════════════════════════════════════════════════════════
    "io.mode_fixed": (
        "Fixed-cell analysis — one time-point per file.",
        "<p><b>Fixed-cell mode</b> assumes each microscopy file contains a "
        "single time-point of chemically-fixed cells. CellPolariS will "
        "segment, correct morphology, and compute polarity descriptors "
        "per image. Choose this for IF, IHC, or any one-shot imaging.</p>",
    ),
    "io.mode_live": (
        "Live-cell analysis — time-lapse data with multiple frames per cell.",
        "<p><b>Live-cell mode</b> treats each input file as a time-lapse "
        "recording. Segmentation is performed per frame and polarity is "
        "computed as a time-resolved trajectory per cell.</p>"
        "<p>File names must include a timepoint tag like "
        "<code>_T001_</code>, <code>_T002_</code>, … so CellPolariS can "
        "order the frames correctly.</p>",
    ),
    "io.analysis_root": (
        "Root folder where the Analysis_… workspace is created.",
        "<p>CellPolariS creates a self-contained "
        "<code>Analysis_&lt;timestamp&gt;</code> directory inside this "
        "folder. All intermediate masks, polarity tables, and figures "
        "are written there so each run is fully reproducible.</p>"
        "<p>💡 <b>Tip:</b> pick a folder on a fast drive (SSD if "
        "possible) — large datasets can produce many GB of intermediate "
        "files.</p>",
    ),
    "io.data_folder": (
        "Folder containing your raw microscopy TIFFs.",
        "<p>Point this at the folder that holds your raw images. "
        "CellPolariS will scan it for <code>.tif</code> / <code>.tiff</code> "
        "files and read channel + timepoint information from their "
        "filenames.</p>"
        "<p>You don't need to organise the files first — Tab 2 "
        "(File Organization) will rename them into the standard layout.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  FILES TAB (File Organization)
    # ════════════════════════════════════════════════════════════════════
    "files.overview": (
        "Renames raw TIFFs into the standard CellPolariS layout.",
        "<h3>What File Organization does</h3>"
        "<p>Microscopes save files with all kinds of naming conventions. "
        "This tab parses each filename, identifies its components "
        "(ExperimentID, CellLine, Condition, Position, ZSlice, Channel, "
        "and optionally Timepoint), and lets you rename or copy them "
        "into a clean structure that the rest of the pipeline "
        "understands.</p>"
        "<p>You do <b>not</b> need to rename files by hand. A "
        "colour-coded table shows you how each filename component was "
        "interpreted; click any cell to reassign a field.</p>"
        "<p>💡 <b>Tip:</b> if your files already match the pipeline's "
        "naming convention (ending with <code>_C1.tif</code>, "
        "<code>_C2.tif</code>, …), you can skip this tab entirely.</p>",
    ),
    "files.operation": (
        "Copy is the safe default. Use Move or Rename only if disk space matters.",
        "<h3>Choose how files are written</h3>"
        "<ul>"
        "<li><b>Copy</b> (recommended) — writes new files with clean "
        "names; your originals are kept untouched.</li>"
        "<li><b>Move</b> — writes new files with clean names; the "
        "originals are deleted. Saves disk space but you lose your "
        "originals.</li>"
        "<li><b>Rename in place</b> — renames the original files "
        "directly without copying.</li>"
        "</ul>"
        "<p>💡 Until you're confident the parser is reading your "
        "filenames correctly, stick with <b>Copy</b>.</p>",
    ),
    "files.naming_template": (
        "Pattern used to build the new clean filenames.",
        "<p>The default fixed-cell template is "
        "<code>{ExperimentID}_{CellLine}_{Condition}_{Position}_{ZSlice}_{Channel}</code>.</p>"
        "<p>The live-cell template adds <code>{Timepoint}</code> "
        "between Position and ZSlice. You can hand-edit either "
        "template — every <code>{Field}</code> token is replaced "
        "with the value parsed from each filename.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  SEGMENTATION TAB
    # ════════════════════════════════════════════════════════════════════
    "segmentation.overview": (
        "Find the outline of every cell. Always Test before Run.",
        "<h3>Segmentation — the foundation of every later step</h3>"
        "<p>This stage finds the outline of every cell in your images "
        "and saves a <b>mask</b> — a labelled image where each cell is "
        "a unique number. Polarity, Morphology, and Clustering all "
        "depend on these masks, so it's worth getting right.</p>"
        "<h4>The recommended workflow</h4>"
        "<ol>"
        "<li>Set your channel map and pick a method.</li>"
        "<li>Click <b>🔬 Test Segmentation</b> (the amber button).</li>"
        "<li>Look at the verification grid on the right. Are the "
        "outlines clean?</li>"
        "<li>Not happy? Tweak a parameter. Test again. Repeat.</li>"
        "<li>Happy? Click <b>▶ Run Segmentation</b> for the full dataset.</li>"
        "</ol>"
        "<p>💡 <b>Why two buttons?</b> A full run can take minutes. "
        "Testing lets you check 5 images in seconds, so bad settings "
        "are caught early.</p>",
    ),
    "segmentation.test_button": (
        "Quick test on 5 images. Safe — nothing is saved.",
        "<h3>🔬 Test Segmentation</h3>"
        "<p>This is the recommended <b>first</b> action on this tab. "
        "It runs segmentation on the first 5 images only, takes about "
        "5 seconds, and writes to a temporary folder that is "
        "auto-deleted.</p>"
        "<h4>Test Segmentation does NOT:</h4>"
        "<ul>"
        "<li>Save anything to your output folder.</li>"
        "<li>Forward results to Morphology or any downstream stage.</li>"
        "<li>Mark the segmentation step as complete.</li>"
        "<li>Delete or modify any of your original images.</li>"
        "</ul>"
        "<p>It is a 100% safe sandbox for tuning parameters. Use it as "
        "many times as you like.</p>"
        "<p>The results appear in the <b>Single Cell Verification</b> "
        "grid on the right side of the panel. Inspect them, adjust a "
        "slider, click Test again — iterate until you're happy.</p>",
    ),
    "segmentation.run_button": (
        "Full segmentation on all images. Use AFTER Test looks good.",
        "<h3>▶ Run Segmentation</h3>"
        "<p>This is the real commit run. It segments every image in your "
        "input folder, writes masks and verification overlays to your "
        "output folder, and forwards the results to the Morphology "
        "Correction tab.</p>"
        "<p>💡 <b>Strong recommendation:</b> always click <b>🔬 Test "
        "Segmentation</b> first to verify your settings on a few images. "
        "A full run on a large dataset can take many minutes — Test runs "
        "take ~5 seconds.</p>"
        "<p>If you re-run after Morphology / Polarity have already been "
        "computed, those downstream stages will be automatically "
        "invalidated and need to be re-run too.</p>",
    ),
    "segmentation.method": (
        "Which algorithm finds the cell outlines.",
        "<h3>Which method should I pick?</h3>"
        "<table style='margin:6px 0'>"
        "<tr><td><b>CellposeSAM</b></td><td>Best overall. Handles irregular shapes, "
        "varied sizes. Needs <code>cellpose ≥ 4</code>.</td></tr>"
        "<tr><td><b>Cellpose cyto3</b></td><td>Reliable fallback for general cytoplasm. "
        "Slightly faster, slightly less accurate than SAM.</td></tr>"
        "<tr><td><b>StarDist</b></td><td>Best for round / oval objects: nuclei, yeast, "
        "bacteria. Not good for elongated shapes.</td></tr>"
        "<tr><td><b>Auto Threshold (Otsu)</b></td><td>No deep-learning needed. Works "
        "well for high-contrast images.</td></tr>"
        "<tr><td><b>Watershed</b></td><td>Use when cells touch each other and Cellpose "
        "merges them.</td></tr>"
        "</table>"
        "<p>💡 <b>Where to start:</b> CellposeSAM if installed, Otsu "
        "otherwise. Use Test Segmentation to compare methods quickly.</p>",
    ),
    "segmentation.seg_channel": (
        "Which channel to use for finding cell outlines.",
        "<p>This must be a channel where the <b>whole cell</b> is bright "
        "— typically a cytoplasmic marker like Tubulin or Actin, or a "
        "membrane marker.</p>"
        "<p>⚠️ <b>Don't use DAPI</b> as the segmentation channel unless "
        "you specifically want to segment nuclei. DAPI only lights up "
        "the nucleus and Cellpose will miss the cytoplasm.</p>",
    ),
    "segmentation.nuc_channel": (
        "Optional second channel (DAPI) to improve cytoplasm segmentation.",
        "<p>When set, Cellpose runs in <b>two-channel mode</b>: the "
        "segmentation channel guides the cytoplasm boundary and the "
        "nucleus channel anchors each cell to a specific nucleus. This "
        "reduces over-segmentation (one cell being split into pieces).</p>"
        "<p>Leave at <b>None</b> for single-channel segmentation.</p>",
    ),
    "segmentation.threshold": (
        "Intensity threshold for foreground / background separation.",
        "<p>Pixels with intensity above this value are considered "
        "foreground (inside a cell). Set to <b>0</b> to use an "
        "automatic Otsu threshold computed per image.</p>"
        "<p>💡 Lower the threshold if cells are being missed; raise it "
        "if background noise is being picked up as cells.</p>",
    ),
    "segmentation.min_area": (
        "Discard tiny objects smaller than this (in pixels).",
        "<p>Use this to remove noise specks and debris. A typical "
        "starting value for 40× images is <b>500 px²</b>; raise it for "
        "higher magnification.</p>"
        "<p>💡 If real cells are being filtered out, lower this. If "
        "tiny specks keep appearing as cells, raise it.</p>",
    ),
    "segmentation.cp_diameter": (
        "Expected cell diameter in pixels. 0 = let Cellpose decide.",
        "<p>Cellpose is most accurate when it knows roughly how big "
        "cells are. Measure a typical cell in your image (in pixels) "
        "and enter that value.</p>"
        "<p>Set to <b>0</b> to let Cellpose auto-detect — works well "
        "when cells are reasonably uniform in size.</p>",
    ),
    "segmentation.cp_cellprob": (
        "Lower = detect more cells. Default −0.5.",
        "<p>Controls how confident Cellpose must be before calling "
        "something a cell. Lower values mean more permissive — dim "
        "cells get included.</p>"
        "<ul>"
        "<li>Cells being missed? Try <b>−0.8</b> or <b>−1.0</b>.</li>"
        "<li>Background being picked up as cells? Try <b>0.0</b> or "
        "<b>0.5</b>.</li>"
        "</ul>",
    ),
    "segmentation.cp_flow": (
        "Lower = avoid splitting one cell into pieces. Default 0.4.",
        "<p>Controls how strict Cellpose is about cell shape. Lower "
        "values give cleaner, more coherent cells but may miss some. "
        "Higher values catch more cells but may over-segment.</p>"
        "<p>💡 If one cell keeps getting split into multiple pieces, "
        "<b>lower</b> this. If cells are being missed, <b>raise</b> it.</p>",
    ),
    "segmentation.use_gpu": (
        "Enable CUDA GPU acceleration if available.",
        "<p>If your computer has a CUDA-capable NVIDIA GPU, enabling "
        "this makes Cellpose / StarDist ~10× faster. Auto-disabled "
        "if no compatible GPU is found — safe to leave on.</p>",
    ),
    "segmentation.verification": (
        "Save outline overlays. Strongly recommended — keep on.",
        "<p>Saves a <code>verification.png</code> for each input image "
        "showing the segmented outlines overlaid on the original. This "
        "is the easiest way to spot-check segmentation quality after a "
        "full run.</p>"
        "<p>The verification grid on the right side of this panel reads "
        "these PNGs.</p>",
    ),
    "segmentation.cell_crops": (
        "Save per-cell image crops. Required for Morphology / Polarity.",
        "<p>Saves one cropped image per cell, per channel, into the "
        "<code>cells/&lt;channel&gt;/</code> folder. This is what the "
        "Morphology and Polarity stages read.</p>"
        "<p>⚠️ <b>Don't turn this off</b> unless you only need masks and "
        "summary statistics — the downstream stages need the crops.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  MORPHOLOGY TAB
    # ════════════════════════════════════════════════════════════════════
    "morphology.overview": (
        "Standardise every cell into a circular reference image.",
        "<h3>What Morphology Correction does</h3>"
        "<p>Real cells vary in size, orientation, and aspect ratio. The "
        "Morphology stage applies a <b>circular transform</b> that maps "
        "every cell — whatever its original shape — onto a circular "
        "image of equal size. Intensity values are <b>preserved exactly</b> "
        "— only the geometry is standardised.</p>"
        "<p>This makes cells directly comparable in the Polarity stage, "
        "regardless of how they looked in the microscope.</p>"
        "<p>The step is <b>optional</b>: if your cells are already nearly "
        "circular (yeast, rounded suspension cells) or you've applied a "
        "circular transform elsewhere, you can click <b>Skip Morphology "
        "Correction</b> and the Polarity tab will read directly from "
        "the segmentation output.</p>",
    ),
    "morphology.skip_button": (
        "Skip this stage entirely — forward segmentation straight to Polarity.",
        "<p>The Morphology stage applies a circular transform so all "
        "cells share a common shape for downstream polarity analysis. "
        "<b>Skip</b> it if your cells are already nearly circular, you "
        "have applied your own circular transform, or you want to run "
        "polarity directly on the segmented crops.</p>"
        "<p>The Polarity tab will read directly from the Segment tab's "
        "output instead.</p>",
    ),
    "morphology.mask_mode": (
        "How the morphology step finds the cell boundary in each crop.",
        "<h3>Mask source</h3>"
        "<p><b>Mode A — Cells only (background = 0)</b><br>"
        "Use when Segmentation already masked the background to zero. "
        "Standard for brightfield, phase, or wide-field imaging.</p>"
        "<p><b>Mode B — Separate per-cell masks</b><br>"
        "Best for confocal images, where some pixels inside a cell can "
        "be zero. Mode B reads the explicit per-cell binary mask saved "
        "alongside each crop, so it handles these robustly.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  POLARITY TAB
    # ════════════════════════════════════════════════════════════════════
    "polarity.overview": (
        "Compute per-cell polarity scores.",
        "<h3>What polarity means</h3>"
        "<p>Polarity measures how <b>unevenly</b> a signal is "
        "distributed inside a cell. CellPolariS divides each circular "
        "cell into angular wedges (default 6°, giving 60 wedges around "
        "the cell), measures the average intensity in each wedge, and "
        "decomposes that profile into multipole harmonics.</p>"
        "<p>For each cell, CellPolariS computes:</p>"
        "<ul>"
        "<li><b>R1</b> — dipole (one-sided) polarity, as a % of a "
        "synthetic half-moon reference cell.</li>"
        "<li><b>R2</b> — quadrupole (two-sided / bipolar) polarity.</li>"
        "<li><b>T1 angle</b> — direction of the polarity axis (0–360°).</li>"
        "</ul>"
        "<p>R1 = 100% means the cell is as polarised as a perfect "
        "half-moon. R1 = 0% means perfectly uniform. Results are saved "
        "as CSVs per channel.</p>",
    ),
    "polarity.harmonic": (
        "R1 = one-sided polarisation, R2 = bipolar.",
        "<p>The polarity score is the magnitude of the corresponding "
        "harmonic in the multipole expansion of the per-cell intensity "
        "profile, normalised to a synthetic reference cell.</p>"
        "<p><b>R1</b> measures one-sided polarisation — e.g. a protein "
        "concentrated at the leading edge of a migrating cell, or "
        "CDC42 accumulated at one pole.</p>"
        "<p><b>R2</b> measures two-sided (bipolar) signal distribution "
        "— e.g. spindle poles in dividing cells, or signal split "
        "between two opposite edges.</p>",
    ),
    "polarity.angular_bin": (
        "Width of each angular wedge in degrees. Default 6° (= 60 wedges).",
        "<p>The cell is divided into wedges of this angular width and "
        "the average intensity in each wedge becomes one data point in "
        "the per-cell angular profile.</p>"
        "<p>Smaller bins (e.g. 3°) give a finer profile but are noisier "
        "for small cells. Larger bins (e.g. 12°) are smoother but lose "
        "angular resolution. The default <b>6°</b> works well for most "
        "cell types.</p>",
    ),
    "polarity.background": (
        "How to subtract microscope background before measuring polarity.",
        "<p><b>auto_mirror</b> (recommended) — estimates the background "
        "automatically from each cell's intensity histogram. Robust to "
        "varying imaging conditions across an experiment.</p>"
        "<p><b>Remove Min</b> — subtracts the minimum intensity in each "
        "angular bin. Conservative but loses some signal.</p>"
        "<p><b>Fixed value</b> — subtracts a fixed number you specify. "
        "Use only when you have measured the background level of your "
        "microscope.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  VISUALIZE TAB
    # ════════════════════════════════════════════════════════════════════
    "visualize.overview": (
        "Plots and density maps of your polarity data.",
        "<h3>What you can plot</h3>"
        "<p>This tab reads the CSV files from the Polarity tab and "
        "produces publication-quality figures:</p>"
        "<ul>"
        "<li><b>Angle profile</b> — intensity vs angle (0–360°) across "
        "your cells. A flat line means no polarity; a wave-like "
        "pattern reveals where signal accumulates.</li>"
        "<li><b>R1 vs R2 density</b> — scatter / KDE showing the "
        "distribution of dipole vs quadrupole polarity across the "
        "population. Cells near (0,0) are unpolarised; high R1 means "
        "one-sided; high R2 means bipolar.</li>"
        "<li><b>Live-Cell hemisphere plots</b> — left vs right "
        "hemisphere intensity over time for time-lapse data.</li>"
        "</ul>"
        "<p>All plots can be exported as PNG, PDF, or SVG (vector — "
        "editable in Illustrator or Inkscape).</p>",
    ),
    "visualize.density_plot": (
        "Distribution of R1 (dipole) vs R2 (quadrupole) across all cells.",
        "<p>X-axis is R1 (one-sided polarity); Y-axis is R2 (bipolar "
        "polarity). The density estimate shows where most of your "
        "cells sit in polarity space.</p>"
        "<p>Coloured reference points mark synthetic half-moon "
        "(pure R1) and two-lobe (pure R2) reference cells, so you can "
        "judge polarity strength against known geometries.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  CLUSTERING TAB
    # ════════════════════════════════════════════════════════════════════
    "clustering.overview": (
        "Group cells with similar polarity signatures.",
        "<h3>What clustering does</h3>"
        "<p>Clustering groups your cells into sub-populations based on "
        "their angular intensity profiles. It reveals whether your "
        "population is uniform or made of distinct polarity types. "
        "Useful for asking:</p>"
        "<ul>"
        "<li>Are there distinct polarity phenotypes in my dataset?</li>"
        "<li>Does treatment X push cells from cluster A into cluster B?</li>"
        "<li>How many polarity types are there?</li>"
        "</ul>"
        "<p>Inputs are <code>Angle_vs_Avg_Intensity.csv</code> (Fixed "
        "Cell) or hemisphere CSVs (Live Cell) from the Polarity tab. "
        "Outputs include a cluster heatmap, per-cluster statistics, "
        "and a cell-to-cluster assignment CSV.</p>",
    ),
    "clustering.target_clusters": (
        "Maximum number of clusters to look for. Start with 25.",
        "<p>The clustering algorithm will find <b>at most</b> this many "
        "clusters. Small clusters (below the Min cells threshold) are "
        "merged into noise.</p>"
        "<p>💡 <b>How many clusters?</b> Start with 25 and look at the "
        "heatmap. If two clusters look identical, lower this value. "
        "If one cluster visibly contains different cell types, raise "
        "it.</p>",
    ),
    "clustering.min_cluster_size": (
        "Smallest group size that counts as a real cluster.",
        "<p>Clusters smaller than this size are merged into the noise "
        "cluster (label <code>-1</code>) and hidden from the heatmap.</p>"
        "<p>💡 Increase to suppress small spurious clusters; decrease "
        "(try 5 or 3) to find rare sub-populations. Typical starting "
        "value is 10.</p>",
    ),
    "clustering.layout_csv": (
        "Optional metadata CSV — add experimental annotations to plots.",
        "<h3>Layout CSV (optional)</h3>"
        "<p>The Layout CSV lets you attach metadata (CellType, Gene, "
        "Treatment, Donor, Replicate, …) to your cells so heatmaps "
        "can be coloured by experimental factor.</p>"
        "<p>The file must have a header row whose first column(s) are "
        "join keys from your filenames (ExperimentalID, CellLine, "
        "Condition, Position, Timepoint, ZSlice, Channel). Remaining "
        "columns are your annotations.</p>"
        "<p>If you don't provide one, clustering still works — you "
        "just won't get colour-bars by experimental factor.</p>"
        "<p>See section 11 of the User Guide for the full format and "
        "example files.</p>",
    ),

    # ════════════════════════════════════════════════════════════════════
    #  TROUBLESHOOTING
    # ════════════════════════════════════════════════════════════════════
    "troubleshoot.cells_missed": (
        "Segmentation is missing cells — what to try.",
        "<h3>Cells are being missed</h3>"
        "<ol>"
        "<li>Click <b>🔬 Test Segmentation</b> after each change so you "
        "can iterate quickly.</li>"
        "<li>Lower the <b>cell probability threshold</b> (try −0.8 or "
        "−1.0 for Cellpose).</li>"
        "<li>Check the <b>segmentation channel</b> — is it the right "
        "one? Tubulin / Actin should make the whole cell bright.</li>"
        "<li>Lower the <b>min cell size</b> filter.</li>"
        "<li>Try a different method — <b>CellposeSAM</b> is more "
        "permissive than <b>cyto3</b> on dim cells.</li>"
        "</ol>",
    ),
    "troubleshoot.over_segmented": (
        "One cell is being split into multiple pieces.",
        "<h3>Over-segmentation</h3>"
        "<ol>"
        "<li>Lower the <b>flow threshold</b> (try 0.2 or 0.1).</li>"
        "<li>Enable the <b>nucleus channel</b> (DAPI) — two-channel "
        "mode anchors each cell to one nucleus.</li>"
        "<li>Raise the <b>cell probability threshold</b> slightly.</li>"
        "<li>Increase the <b>diameter</b> parameter — Cellpose may be "
        "thinking your cells are smaller than they are.</li>"
        "</ol>",
    ),
    "troubleshoot.merged_cells": (
        "Multiple cells are being merged into one.",
        "<h3>Under-segmentation (merged cells)</h3>"
        "<ol>"
        "<li>Raise the <b>flow threshold</b> (try 0.6 or 0.8).</li>"
        "<li>Decrease the <b>diameter</b> parameter.</li>"
        "<li>Switch to <b>Watershed</b> method, which is designed to "
        "split touching objects.</li>"
        "<li>If cells genuinely touch, consider using a different "
        "segmentation channel that gives clearer gaps between cells.</li>"
        "</ol>",
    ),
    "troubleshoot.slow": (
        "Segmentation is running very slowly.",
        "<h3>Speed tips</h3>"
        "<ul>"
        "<li>Always use <b>🔬 Test Segmentation</b> first to tune "
        "parameters — it processes only 5 images.</li>"
        "<li>Enable <b>Use GPU</b> if you have a CUDA NVIDIA card.</li>"
        "<li>Raise the <b>batch size</b> (8 → 16 → 32) if you have "
        "enough VRAM.</li>"
        "<li>For Classical methods, raise <b>workers</b> to use more "
        "CPU cores.</li>"
        "<li>Disable <b>cell crops</b> only if you don't plan to run "
        "Morphology / Polarity afterwards.</li>"
        "</ul>",
    ),
}


def pre_register_defaults() -> None:
    """Populate the registry with the bundled default keys."""
    for key, (short, long_html) in _DEFAULTS.items():
        TooltipRegistry.register(key, short, long_html)


# Auto-populate at import time so the registry is non-empty for callers
# that import `TooltipRegistry` without going through `cellpolaris_gui`.
pre_register_defaults()


__all__ = [
    "HelpEntry",
    "HelpIcon",
    "HelpLabel",
    "TooltipRegistry",
    "pre_register_defaults",
]
