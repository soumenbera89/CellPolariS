"""
about_dialog.py
===============
Three-tab **About** dialog for CellPolariS.

Background
----------
The pre-step-6 codebase shipped a placeholder ``_show_about_dialog``
inside ``cellpolaris_gui.py`` that fired a stock ``QMessageBox`` with a
hard-coded HTML string (name, version, organisation, one-line
description).  The placeholder was good enough to verify the sidebar
"About" link was wired, but it was visually inconsistent with the rest
of the dark-themed app and offered no path for users to copy a citation.

This module replaces that placeholder with a polished, three-tab dialog:

* **About**     — wordmark, version, organisation, tagline, dependency
                  list, and a one-paragraph mission statement.
* **Citation**  — APA-style sentence the user can copy, a properly
                  formatted BibTeX entry inside a read-only text area
                  with its own *Copy BibTeX* button, and an optional
                  DOI link.
* **System**    — Python version, PyQt version, operating-system
                  description, install directory, current working
                  directory.  Also gathered via :func:`gather_system_info`
                  for bug-report attachments.

Public API
----------
* :class:`AboutDialog` — the dialog widget.
* :func:`show_about(parent=None, ...)` — convenience helper.
* :func:`gather_system_info()` — returns a ``dict[str, str]`` snapshot
  of the runtime environment (also used by the *System* tab).
* Module constants :data:`DEFAULT_BIBTEX`, :data:`DEFAULT_APA`,
  :data:`DEFAULT_TAGLINE`, :data:`DEFAULT_DEPENDENCIES`.

Design notes
------------
* Leaf module — imports ``PyQt6`` and (optionally) ``cellpolaris_theme``.
  Never imports ``cellpolaris_gui`` or any panel.
* All caller-visible content (version, organisation, citation, etc.) is
  injected via :class:`AboutDialog`'s constructor parameters so this
  module never has to know which release is current — the host module
  passes its own ``APP_VERSION`` / ``APP_TITLE`` / ``ORG_NAME`` constants.
* The BibTeX viewer uses a fixed-width font and a dark surface so it
  reads as code.
"""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


# ─────────────────────────────────────────────────────────────────────────
#  Palette
# ─────────────────────────────────────────────────────────────────────────
try:                              # pragma: no cover
    from .cellpolaris_theme import PALETTE as _P
    _CLR_CARD_BG     = _P["bg_card"]
    _CLR_CARD_BORDER = _P["border_card"]
    _CLR_OVERLAY     = _P["bg_overlay"]
    _CLR_TEXT        = _P["fg_primary"]
    _CLR_HINT        = _P["fg_secondary"]
    _CLR_MUTED       = _P["fg_tertiary"]
    _CLR_TEAL        = _P["accent_teal"]
    _CLR_BLUE        = _P["accent_blue"]
except Exception:                 # pragma: no cover — defensive fallback
    _CLR_CARD_BG     = "#131E2A"
    _CLR_CARD_BORDER = "#1E3040"
    _CLR_OVERLAY     = "#0A1520"
    _CLR_TEXT        = "#E8EFF5"
    _CLR_HINT        = "#A8C0D2"
    _CLR_MUTED       = "#7090A8"
    _CLR_TEAL        = "#00C9A7"
    _CLR_BLUE        = "#2299FF"


# ─────────────────────────────────────────────────────────────────────────
#  Default content
# ─────────────────────────────────────────────────────────────────────────
DEFAULT_TAGLINE = (
    "A user-friendly tool to quantify Cell Polarity at scale in fixed "
    "and living cells over time."
)

#: Default author list (display name, superscript affiliation tags).
#: Each tag is one or more digits separated by commas.
DEFAULT_AUTHORS: List[tuple] = [
    ("Soumen Bera",     "1"),
    ("Shalmali Pendse", "1"),
    ("Marcus Harrell",  "1"),
    ("Jessica Nunes",   "1"),
    ("Dirk Loeffler",   "1,2,3"),
]

#: Default affiliations, keyed by their superscript tag.
DEFAULT_AFFILIATIONS: List[tuple] = [
    ("1",
     "Department of Hematology, St. Jude Children's Research Hospital, "
     "Memphis, TN 38105, USA"),
    ("2",
     "Comprehensive Cancer Center, St. Jude Children's Research Hospital, "
     "Memphis, TN, USA"),
    ("3",
     "Department of Pathology and Laboratory Medicine, The University of "
     "Tennessee, Memphis, TN 38163, USA"),
]

#: Default BibTeX entry, matching the citation block in
#: ``CELLPOLARIS_USER_GUIDE.md``.
DEFAULT_BIBTEX = (
    "@article{bera2026cellpolaris,\n"
    "  author  = {Bera, Soumen and Pendse, Shalmali and Harrell, Marcus "
    "and Nunes, Jessica and Loeffler, Dirk},\n"
    "  title   = {CellPolariS: a user-friendly tool to quantify cell "
    "polarity at scale in fixed and living cells over time},\n"
    "  year    = {2026},\n"
    "  journal = {Manuscript in preparation},\n"
    "}"
)

#: Default APA-style citation sentence.
DEFAULT_APA = (
    "Bera, S., Pendse, S., Harrell, M., Nunes, J., & Loeffler, D. (2026). "
    "CellPolariS: a user-friendly tool to quantify cell polarity at scale "
    "in fixed and living cells over time. Manuscript in preparation."
)

#: Dependency rows shown on the About tab.  Each item is a (name,
#: short purpose) pair.  Versions are intentionally NOT included so
#: the About dialog never lies if the environment drifts; users who
#: want exact versions can read them on the System tab.
DEFAULT_DEPENDENCIES: List[tuple] = [
    ("PyQt6",         "GUI framework"),
    ("NumPy",         "Numerical arrays"),
    ("SciPy",         "Scientific routines"),
    ("scikit-image",  "Image analysis"),
    ("tifffile",      "TIFF & OME-TIFF I/O"),
    ("OpenCV",        "Image processing"),
    ("matplotlib",    "Plot rendering"),
    ("pandas",        "Tabular data"),
    ("openpyxl",      "Excel I/O"),
]


# ─────────────────────────────────────────────────────────────────────────
#  System info
# ─────────────────────────────────────────────────────────────────────────
def gather_system_info() -> Dict[str, str]:
    """
    Snapshot the runtime environment as a dict suitable for the
    *System* tab and for bug-report attachments.

    All probes are wrapped in ``try/except`` so the function never
    raises in user-facing code — unknown fields land as ``"unknown"``.
    """
    info: Dict[str, str] = {}

    try:
        info["Python"] = f"{sys.version.split()[0]} ({platform.python_implementation()})"
    except Exception:
        info["Python"] = "unknown"

    # PyQt version
    try:
        from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR
        info["Qt"]   = QT_VERSION_STR
        info["PyQt"] = PYQT_VERSION_STR
    except Exception:
        info["Qt"]   = "unknown"
        info["PyQt"] = "unknown"

    # Operating system
    try:
        info["OS"] = f"{platform.system()} {platform.release()} ({platform.machine()})"
    except Exception:
        info["OS"] = "unknown"

    # Working / install directories
    try:
        info["Working dir"] = os.getcwd()
    except Exception:
        info["Working dir"] = "unknown"
    try:
        info["Install dir"] = os.path.dirname(os.path.abspath(__file__))
    except Exception:
        info["Install dir"] = "unknown"

    return info


# ─────────────────────────────────────────────────────────────────────────
#  Internal styling helpers
# ─────────────────────────────────────────────────────────────────────────
def _ghost_btn_css() -> str:
    return (
        "QPushButton{"
        f"background:transparent;color:{_CLR_HINT};"
        f"border:1px solid {_CLR_CARD_BORDER};"
        "border-radius:6px;padding:6px 14px;"
        "font-size:12px;font-weight:600;"
        "}"
        "QPushButton:hover{"
        f"background:#1F3146;color:{_CLR_TEAL};"
        f"border-color:{_CLR_TEAL};"
        "}"
    )


def _primary_btn_css() -> str:
    return (
        "QPushButton{"
        f"background:{_CLR_TEAL};color:{_CLR_OVERLAY};"
        f"border:1px solid {_CLR_TEAL};"
        "border-radius:6px;padding:6px 18px;"
        "font-size:13px;font-weight:700;"
        "}"
        f"QPushButton:hover{{background:{_CLR_TEAL}DD;}}"
    )


def _section_header(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(
        f"color:{_CLR_TEAL};font-size:11px;font-weight:700;letter-spacing:1.5px;"
        "background:transparent;border:none;padding-top:4px;"
    )
    return lbl


def _body_label(text: str, *, color: str = _CLR_HINT, italic: bool = False) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
        | Qt.TextInteractionFlag.LinksAccessibleByMouse
    )
    style = f"color:{color};font-size:13px;background:transparent;border:none;"
    if italic:
        style += "font-style:italic;"
    lbl.setStyleSheet(style)
    return lbl


def _key_value_row(key: str, value: str) -> QWidget:
    """A small two-column row used on the System tab."""
    row = QFrame()
    row.setStyleSheet("background:transparent;border:none;")
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)

    k = QLabel(key)
    k.setFixedWidth(110)
    k.setStyleSheet(
        f"color:{_CLR_MUTED};font-size:12px;font-weight:600;"
        "background:transparent;border:none;"
    )
    k.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

    v = QLabel(value or "—")
    v.setWordWrap(True)
    v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    v.setStyleSheet(
        f"color:{_CLR_TEXT};font-size:12px;"
        "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
        "background:transparent;border:none;"
    )
    v.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

    lay.addWidget(k)
    lay.addWidget(v, 1)
    return row


# ─────────────────────────────────────────────────────────────────────────
#  AboutDialog
# ─────────────────────────────────────────────────────────────────────────
class AboutDialog(QDialog):
    """
    Three-tab About dialog: About | Citation | System.

    Parameters
    ----------
    app_title
        Application name (e.g. ``"CellPolariS"``).
    app_version
        Version string (e.g. ``"0.2.0-beta"``).
    org_name
        Organisation name (e.g. ``"Loeffler Lab"``).
    tagline
        One-paragraph mission statement.
    bibtex
        BibTeX citation entry; rendered in a fixed-width text area on
        the *Citation* tab.
    apa
        APA-style citation sentence; rendered as a single block of body
        text on the *Citation* tab.
    doi_url
        Optional DOI / preprint URL.  When provided, an *Open* button
        appears on the Citation tab.
    dependencies
        List of ``(name, purpose)`` tuples shown on the About tab.
    parent
        Owning widget.
    """

    def __init__(
        self,
        *,
        app_title:    str  = "CellPolariS",
        app_version:  str  = "0.0.0",
        org_name:     str  = "Loeffler Lab",
        tagline:      str  = DEFAULT_TAGLINE,
        bibtex:       str  = DEFAULT_BIBTEX,
        apa:          str  = DEFAULT_APA,
        doi_url:      Optional[str] = None,
        dependencies: Optional[List[tuple]] = None,
        authors:      Optional[List[tuple]] = None,
        affiliations: Optional[List[tuple]] = None,
        parent:       Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._app_title    = app_title
        self._app_version  = app_version
        self._org_name     = org_name
        self._tagline      = tagline
        self._bibtex       = bibtex
        self._apa          = apa
        self._doi_url      = doi_url
        self._deps         = dependencies or DEFAULT_DEPENDENCIES
        self._authors      = authors      or DEFAULT_AUTHORS
        self._affiliations = affiliations or DEFAULT_AFFILIATIONS

        self.setWindowTitle(f"About {app_title}")
        self.setModal(True)
        self.setMinimumSize(560, 420)
        self.resize(620, 500)
        self.setStyleSheet(
            f"QDialog{{background:{_CLR_CARD_BG};"
            f"border:1px solid {_CLR_CARD_BORDER};}}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 22, 22, 18)
        root.setSpacing(16)

        # ── Header band: wordmark + version pill ─────────────────────────
        root.addWidget(self._build_header())

        # ── Tab widget ───────────────────────────────────────────────────
        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(True)
        self._tabs.addTab(self._build_about_tab(),    "About")
        self._tabs.addTab(self._build_citation_tab(), "Citation")
        self._tabs.addTab(self._build_system_tab(),   "System")
        root.addWidget(self._tabs, 1)

        # ── Footer: Close ────────────────────────────────────────────────
        footer = QHBoxLayout()
        footer.addStretch()
        self._btn_close = QPushButton("Close")
        self._btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_close.setMinimumWidth(110)
        self._btn_close.setFixedHeight(34)
        self._btn_close.setStyleSheet(_primary_btn_css())
        self._btn_close.clicked.connect(self.accept)
        self._btn_close.setDefault(True)
        footer.addWidget(self._btn_close)
        root.addLayout(footer)

    # ── Tab builders ──────────────────────────────────────────────────────
    def _build_header(self) -> QWidget:
        """Top band with the wordmark, version, and organisation."""
        band = QFrame()
        band.setStyleSheet(
            f"QFrame{{background:{_CLR_OVERLAY};"
            f"border:1px solid {_CLR_CARD_BORDER};"
            "border-radius:10px;}"
        )
        lay = QHBoxLayout(band)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(14)

        # Left column: wordmark + tagline-style subtitle
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        wm = QLabel(self._app_title)
        wm.setStyleSheet(
            f"color:{_CLR_TEAL};font-size:22px;font-weight:900;"
            "letter-spacing:1px;background:transparent;border:none;"
        )
        text_col.addWidget(wm)

        sub = QLabel("Cell Polarity at Scale")
        sub.setStyleSheet(
            f"color:{_CLR_MUTED};font-size:11px;font-weight:600;"
            "letter-spacing:2px;text-transform:uppercase;"
            "background:transparent;border:none;"
        )
        text_col.addWidget(sub)
        lay.addLayout(text_col)
        lay.addStretch()

        # Right column: version pill + organisation
        right_col = QVBoxLayout()
        right_col.setSpacing(4)
        right_col.setAlignment(Qt.AlignmentFlag.AlignRight)

        version_pill = QLabel(f"v{self._app_version}")
        version_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version_pill.setStyleSheet(
            f"color:{_CLR_TEAL};background:{_CLR_TEAL}22;"
            f"border:1px solid {_CLR_TEAL}55;"
            "border-radius:10px;padding:3px 12px;"
            "font-size:11px;font-weight:800;letter-spacing:1px;"
        )
        version_pill.setSizePolicy(QSizePolicy.Policy.Maximum,
                                   QSizePolicy.Policy.Maximum)

        org = QLabel(self._org_name)
        org.setAlignment(Qt.AlignmentFlag.AlignRight)
        org.setStyleSheet(
            f"color:{_CLR_HINT};font-size:12px;font-weight:600;"
            "background:transparent;border:none;"
        )

        right_col.addWidget(version_pill,
                            alignment=Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(org, alignment=Qt.AlignmentFlag.AlignRight)
        lay.addLayout(right_col)

        return band

    def _build_about_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lay.addWidget(_section_header("About"))
        lay.addWidget(_body_label(self._tagline, italic=True))

        # ── Authors ──────────────────────────────────────────────────────
        # Render as "Name¹, Name¹, Name¹,²,³" with HTML <sup>.
        if self._authors:
            lay.addSpacing(6)
            lay.addWidget(_section_header("Authors"))
            authors_html = ", ".join(
                f"{name}<sup>{tags}</sup>"
                for name, tags in self._authors
            )
            authors_lbl = _body_label(authors_html, color=_CLR_TEXT)
            authors_lbl.setTextFormat(Qt.TextFormat.RichText)
            authors_lbl.setWordWrap(True)
            lay.addWidget(authors_lbl)

        # ── Affiliations ────────────────────────────────────────────────
        if self._affiliations:
            lay.addSpacing(4)
            lay.addWidget(_section_header("Affiliations"))
            aff_frame = QFrame()
            aff_frame.setStyleSheet("background:transparent;border:none;")
            aff_lay = QVBoxLayout(aff_frame)
            aff_lay.setContentsMargins(0, 0, 0, 0)
            aff_lay.setSpacing(3)
            for tag, text in self._affiliations:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(8)
                num = QLabel(f"<sup>{tag}</sup>")
                num.setTextFormat(Qt.TextFormat.RichText)
                num.setFixedWidth(18)
                num.setStyleSheet(
                    f"color:{_CLR_TEXT};font-size:12px;font-weight:600;"
                    "background:transparent;border:none;"
                )
                num.setAlignment(
                    Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                body = QLabel(text)
                body.setWordWrap(True)
                body.setStyleSheet(
                    f"color:{_CLR_MUTED};font-size:12px;"
                    "background:transparent;border:none;"
                )
                row.addWidget(num)
                row.addWidget(body, 1)
                aff_lay.addLayout(row)
            lay.addWidget(aff_frame)

        lay.addSpacing(6)
        lay.addWidget(_section_header("Built with"))

        # Two-column dependency grid for compactness.
        grid = QFrame()
        grid.setStyleSheet("background:transparent;border:none;")
        grid_lay = QVBoxLayout(grid)
        grid_lay.setContentsMargins(0, 0, 0, 0)
        grid_lay.setSpacing(4)

        for name, purpose in self._deps:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
            n = QLabel(name)
            n.setFixedWidth(120)
            n.setStyleSheet(
                f"color:{_CLR_TEXT};font-size:12px;font-weight:600;"
                "background:transparent;border:none;"
            )
            p = QLabel(purpose)
            p.setWordWrap(True)
            p.setStyleSheet(
                f"color:{_CLR_MUTED};font-size:12px;"
                "background:transparent;border:none;"
            )
            row.addWidget(n)
            row.addWidget(p, 1)
            grid_lay.addLayout(row)
        lay.addWidget(grid)

        lay.addStretch()
        lay.addWidget(_body_label(
            "© " + self._org_name + " — distributed for academic research use.",
            color=_CLR_MUTED,
            italic=True,
        ))
        return page

    def _build_citation_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lay.addWidget(_section_header("How to cite"))
        lay.addWidget(_body_label(
            "If you use CellPolariS in your research, please cite the project:",
            color=_CLR_HINT,
        ))

        # APA-style sentence with a Copy button.
        apa_box = QFrame()
        apa_box.setStyleSheet(
            f"QFrame{{background:{_CLR_OVERLAY};"
            f"border:1px solid {_CLR_CARD_BORDER};"
            "border-radius:8px;}"
        )
        apa_lay = QHBoxLayout(apa_box)
        apa_lay.setContentsMargins(12, 10, 12, 10)
        apa_lay.setSpacing(10)
        self._apa_lbl = _body_label(self._apa, color=_CLR_TEXT)
        apa_lay.addWidget(self._apa_lbl, 1)

        self._btn_copy_apa = QPushButton("Copy")
        self._btn_copy_apa.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_copy_apa.setFixedHeight(28)
        self._btn_copy_apa.setMinimumWidth(70)
        self._btn_copy_apa.setStyleSheet(_ghost_btn_css())
        self._btn_copy_apa.clicked.connect(self._copy_apa)
        self._btn_copy_apa.setToolTip("Copy the APA-style citation")
        apa_lay.addWidget(self._btn_copy_apa,
                          alignment=Qt.AlignmentFlag.AlignTop)
        lay.addWidget(apa_box)

        # BibTeX block.
        lay.addSpacing(4)
        lay.addWidget(_section_header("BibTeX"))
        self._bibtex_edit = QTextEdit()
        self._bibtex_edit.setReadOnly(True)
        self._bibtex_edit.setPlainText(self._bibtex)
        self._bibtex_edit.setMinimumHeight(140)
        self._bibtex_edit.setStyleSheet(
            f"QTextEdit{{background:{_CLR_OVERLAY};"
            f"color:{_CLR_TEXT};"
            f"border:1px solid {_CLR_CARD_BORDER};"
            "border-radius:8px;padding:10px;"
            "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
            "font-size:12px;}"
        )
        lay.addWidget(self._bibtex_edit, 1)

        # Bottom button row: Copy BibTeX, optionally Open DOI.
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        if self._doi_url:
            self._btn_doi = QPushButton("Open DOI")
            self._btn_doi.setCursor(Qt.CursorShape.PointingHandCursor)
            self._btn_doi.setMinimumWidth(110)
            self._btn_doi.setFixedHeight(30)
            self._btn_doi.setStyleSheet(_ghost_btn_css())
            self._btn_doi.setToolTip(self._doi_url)
            self._btn_doi.clicked.connect(self._open_doi)
            btn_row.addWidget(self._btn_doi)
        else:
            self._btn_doi = None  # type: ignore[assignment]

        self._btn_copy_bibtex = QPushButton("Copy BibTeX")
        self._btn_copy_bibtex.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_copy_bibtex.setMinimumWidth(130)
        self._btn_copy_bibtex.setFixedHeight(30)
        self._btn_copy_bibtex.setStyleSheet(_ghost_btn_css())
        self._btn_copy_bibtex.clicked.connect(self._copy_bibtex)
        btn_row.addWidget(self._btn_copy_bibtex)

        lay.addLayout(btn_row)
        return page

    def _build_system_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lay.addWidget(_section_header("Runtime environment"))
        lay.addWidget(_body_label(
            "If you report a bug, please include the information below "
            "(click <b>Copy</b> to put it on the clipboard).",
            color=_CLR_MUTED,
        ))

        info_box = QFrame()
        info_box.setStyleSheet(
            f"QFrame{{background:{_CLR_OVERLAY};"
            f"border:1px solid {_CLR_CARD_BORDER};"
            "border-radius:8px;}"
        )
        info_lay = QVBoxLayout(info_box)
        info_lay.setContentsMargins(14, 10, 14, 10)
        info_lay.setSpacing(6)

        self._system_info = gather_system_info()
        # Prepend the app identity so the copied payload is self-contained.
        full_info = {
            f"{self._app_title} version": self._app_version,
            f"{self._app_title} title":   self._app_title,
            "Organisation":               self._org_name,
            **self._system_info,
        }
        for k, v in full_info.items():
            info_lay.addWidget(_key_value_row(k, v))
        lay.addWidget(info_box, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_copy_system = QPushButton("Copy System Info")
        self._btn_copy_system.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_copy_system.setMinimumWidth(160)
        self._btn_copy_system.setFixedHeight(30)
        self._btn_copy_system.setStyleSheet(_ghost_btn_css())
        self._btn_copy_system.clicked.connect(
            lambda: self._copy_text(_render_system_info_for_clipboard(full_info))
        )
        btn_row.addWidget(self._btn_copy_system)
        lay.addLayout(btn_row)
        return page

    # ── Slots ─────────────────────────────────────────────────────────────
    def _copy_apa(self) -> None:
        self._copy_text(self._apa)

    def _copy_bibtex(self) -> None:
        # Prefer the edited contents over the stored attribute in case
        # the user has selected something.  ``toPlainText`` returns the
        # full text either way.
        self._copy_text(self._bibtex_edit.toPlainText())

    def _open_doi(self) -> None:
        if self._doi_url:
            QDesktopServices.openUrl(QUrl(self._doi_url))

    @staticmethod
    def _copy_text(text: str) -> None:
        clip = QGuiApplication.clipboard()
        if clip is not None:                        # pragma: no cover
            clip.setText(text or "")

    # ── Introspection helpers (for tests) ─────────────────────────────────
    @property
    def tabs(self) -> QTabWidget:
        return self._tabs

    @property
    def bibtex_edit(self) -> QTextEdit:
        return self._bibtex_edit

    @property
    def app_version(self) -> str:
        return self._app_version


# ─────────────────────────────────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────────────────────────────────
def _render_system_info_for_clipboard(info: Dict[str, str]) -> str:
    """Format a dict of system-info rows as a human-readable plain-text block."""
    width = max((len(k) for k in info), default=0)
    return "\n".join(f"{k.ljust(width)}  {v}" for k, v in info.items())


def show_about(
    parent:       Optional[QWidget] = None,
    *,
    app_title:    str  = "CellPolariS",
    app_version:  str  = "0.0.0",
    org_name:     str  = "Loeffler Lab",
    tagline:      str  = DEFAULT_TAGLINE,
    bibtex:       str  = DEFAULT_BIBTEX,
    apa:          str  = DEFAULT_APA,
    doi_url:      Optional[str] = None,
    dependencies: Optional[List[tuple]] = None,
    authors:      Optional[List[tuple]] = None,
    affiliations: Optional[List[tuple]] = None,
) -> int:
    """
    Convenience helper: construct and exec_ an :class:`AboutDialog`.

    Returns the dialog's exit code (``QDialog.DialogCode.Accepted`` on
    Close, ``Rejected`` on Esc).
    """
    dlg = AboutDialog(
        app_title=app_title,
        app_version=app_version,
        org_name=org_name,
        tagline=tagline,
        bibtex=bibtex,
        apa=apa,
        doi_url=doi_url,
        dependencies=dependencies,
        authors=authors,
        affiliations=affiliations,
        parent=parent,
    )
    return dlg.exec()


__all__ = [
    "AboutDialog",
    "DEFAULT_AFFILIATIONS",
    "DEFAULT_APA",
    "DEFAULT_AUTHORS",
    "DEFAULT_BIBTEX",
    "DEFAULT_DEPENDENCIES",
    "DEFAULT_TAGLINE",
    "gather_system_info",
    "show_about",
]
