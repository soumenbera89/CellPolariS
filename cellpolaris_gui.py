"""
CellPolariS - Cell Polarity at Scale
Loeffler Lab | Professional PyQt6 GUI

Upgraded application shell:
- resilient local panel loading (supports canonical and versioned filenames)
- shared I/O configuration state and session persistence
- professional top bar, home dashboard, and workflow control center
- safer console with copy/save/clear actions and HTML escaping
- explicit I/O-to-workflow synchronization so downstream pages stay aligned
"""

from __future__ import annotations

import html
import importlib.util
import json
import os
import re
import sys
import traceback
from dataclasses import asdict, dataclass, field, fields as dataclass_fields
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QByteArray, QEasingCurve, QEvent, QObject, QPropertyAnimation, QSettings, QSignalBlocker, Qt, QSize, QUrl, pyqtSignal
from PyQt6.QtGui import QCloseEvent, QDesktopServices, QFont, QGuiApplication
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QDoubleSpinBox,
    QProgressBar,
    QScrollArea,
    QSlider,
    QSplitter,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


from pipeline_context import PipelineContext, StageStatusBar, PrerequisiteBanner

# v0.1.4: robust cross-platform folder opener — falls back from
# QDesktopServices to os.startfile to explorer.exe to a non-silent
# clipboard fallback.  Fixes the "nothing happens when I click Open
# Output Folder on a mapped Z: drive" bug reported by coauthors.
try:
    from path_open_helper import open_in_file_manager as _open_in_fm
except Exception:                                                    # pragma: no cover
    _open_in_fm = None

try:
    import mode_bridge as _mode_bridge
except Exception:
    _mode_bridge = None  # graceful fallback

# ── Upgrade v3: unified theme + auto run-lock + ETA progress ──────────
# These two modules are sibling files; both are safe-imported with a
# fallback so a missing file degrades gracefully to the v1 behaviour.
try:
    from cellpolaris_theme import MASTER_STYLESHEET as _UNIFIED_STYLESHEET
except Exception:
    _UNIFIED_STYLESHEET = None  # falls back to APP_STYLESHEET below

try:
    from cellpolaris_runtime import attach_panel_runtime as _attach_runtime
except Exception:
    _attach_runtime = None      # auto-locking simply won't activate

# ── v0.2 Step 3: recent-analyses persistence on the Home dashboard ────
# Lives at ~/.cellpolaris/recent.json (overridable via env var for tests).
# If the module is somehow missing, the Home page silently shows an empty
# "Recent analyses" section — never raises.
try:
    import recent_analyses
except Exception:                    # pragma: no cover — defensive only
    class _RecentStub:
        @staticmethod
        def load_recent(): return []
        @staticmethod
        def add_recent(*a, **kw): return []
        @staticmethod
        def remove_recent(*a, **kw): return []
        @staticmethod
        def clear_recent(): return None
        @staticmethod
        def format_relative(s, now=None): return s or ""
        @staticmethod
        def mode_label(m): return "Fixed cell"
    recent_analyses = _RecentStub()  # type: ignore[assignment]
# ──────────────────────────────────────────────────────────────────────

# ── v0.2 Step 6: shared polish modules ────────────────────────────────
# Four leaf modules (no circular dep on this file).  Each is imported
# with a try/except so the GUI still launches if a file is missing —
# the integration falls back to the pre-Step-6 placeholders.
try:
    from about_dialog import AboutDialog as _AboutDialog
except Exception:                           # pragma: no cover
    _AboutDialog = None                     # type: ignore[assignment]

try:
    from error_dialog import (
        show_error      as _themed_show_error,
        show_warning    as _themed_show_warning,
        show_info       as _themed_show_info,
        show_success    as _themed_show_success,
        confirm         as _themed_confirm,
    )
except Exception:                           # pragma: no cover
    _themed_show_error   = None             # type: ignore[assignment]
    _themed_show_warning = None             # type: ignore[assignment]
    _themed_show_info    = None             # type: ignore[assignment]
    _themed_show_success = None             # type: ignore[assignment]
    _themed_confirm      = None             # type: ignore[assignment]

try:
    from help_system import TooltipRegistry as _TooltipRegistry  # noqa: F401
except Exception:                           # pragma: no cover
    _TooltipRegistry = None                 # type: ignore[assignment]
# ──────────────────────────────────────────────────────────────────────

APP_VERSION = "0.1.0"
APP_TITLE = "CellPolariS"
ORG_NAME = "Loeffler Lab"


APP_STYLESHEET = """
/* ── CellPolariS theme v2 ──
   - Lighter, less inky background (was #0F1923 → #1B2A3D)
   - Higher-contrast input fields (was #162030 → #22324A)
   - Larger base font (13 → 14) and slightly larger labels
   The teal accent #00C9A7 is preserved.
*/
QMainWindow, QWidget {
    background-color: #1B2A3D;
    color: #E8EFF5;
    font-family: "Segoe UI", "SF Pro Display", "Helvetica Neue", sans-serif;
    font-size: 14px;
}

QDialog, QMessageBox {
    background-color: #1B2A3D;
    color: #E8EFF5;
}

/* Scrollbars */
QScrollBar:vertical {
    background: #1B2A3D;
    width: 10px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #3C5470;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover { background: #00C9A7; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }

QScrollBar:horizontal {
    background: #1B2A3D;
    height: 10px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background: #3C5470;
    border-radius: 5px;
}
QScrollBar::handle:horizontal:hover { background: #00C9A7; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }

/* Inputs */
QLineEdit {
    background-color: #22324A;
    border: 1.5px solid #3A4D68;
    border-radius: 7px;
    padding: 8px 12px;
    color: #E8EFF5;
    font-size: 14px;
}
QLineEdit:focus {
    border-color: #00C9A7;
    background-color: #283A55;
}
QLineEdit:hover { border-color: #4C6488; }
QLineEdit::placeholder { color: #6B85A4; }

QTextEdit {
    background-color: #15202E;
    border: 1.5px solid #2C4060;
    border-radius: 8px;
    padding: 8px;
    color: #9EE0BC;
    font-family: "Cascadia Code", "Fira Code", "Consolas", monospace;
    font-size: 13px;
}

QComboBox {
    background-color: #22324A;
    border: 1.5px solid #3A4D68;
    border-radius: 7px;
    padding: 8px 12px;
    color: #E8EFF5;
    min-width: 150px;
    font-size: 14px;
}
QComboBox:hover { border-color: #00C9A7; }
QComboBox::drop-down {
    border: none;
    width: 28px;
}
QComboBox::down-arrow {
    image: none;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid #00C9A7;
    width: 0;
    height: 0;
    margin-right: 8px;
}
QComboBox QAbstractItemView {
    background-color: #22324A;
    border: 1.5px solid #00C9A7;
    border-radius: 7px;
    color: #E8EFF5;
    selection-background-color: #00C9A7;
    selection-color: #1B2A3D;
    padding: 4px;
}

QCheckBox {
    spacing: 8px;
    color: #C8D6E5;
    font-size: 14px;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 4px;
    border: 2px solid #3A4D68;
    background: #22324A;
}
QCheckBox::indicator:hover { border-color: #00C9A7; }
QCheckBox::indicator:checked {
    background-color: #00C9A7;
    border-color: #00C9A7;
    image: none;
}

QSpinBox, QDoubleSpinBox {
    background-color: #22324A;
    border: 1.5px solid #3A4D68;
    border-radius: 7px;
    padding: 7px 10px;
    color: #E8EFF5;
    font-size: 14px;
}
QSpinBox:focus, QDoubleSpinBox:focus { border-color: #00C9A7; }
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    background: #3A4D68;
    border: none;
    border-radius: 3px;
    width: 18px;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {
    background: #00C9A7;
}

QProgressBar {
    background-color: #1A2A3A;
    border: none;
    border-radius: 5px;
    height: 8px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #00C9A7, stop:1 #0088FF);
    border-radius: 5px;
}

QGroupBox {
    border: 1.5px solid #1E3040;
    border-radius: 10px;
    margin-top: 14px;
    padding: 14px;
    font-size: 13px;
    font-weight: 600;
    color: #7ECFA0;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 8px;
    left: 14px;
    top: -1px;
    color: #00C9A7;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 1.5px;
    text-transform: uppercase;
}

QToolTip {
    background: #0A1520;
    color: #00C9A7;
    border: 1px solid #00C9A7;
    border-radius: 5px;
    padding: 5px 9px;
    font-size: 12px;
}
"""


@dataclass
class AppConfig:
    analysis_mode: str = "fixed"
    data_folder: str = ""
    file_filter: str = ""
    single_channel: bool = False
    save_images_to: str = ""
    save_data_to: str = ""
    save_segmentation_to: str = ""
    save_morphology_to: str = ""
    time_interval_min: float = 5.0
    total_timepoints: int = 20
    # Standard-format output management.
    output_mode: str = "auto"           # 'auto' = standard layout under input folder,
                                        # 'custom' = use a user-specified analysis root.
    custom_analysis_root: str = ""      # Used only when output_mode == 'custom'.
    analysis_root: str = ""             # Resolved analysis root after apply. Persisted.

    def is_fixed(self) -> bool:
        return self.analysis_mode != "live"

    def is_live(self) -> bool:
        return self.analysis_mode == "live"

    def is_auto_output(self) -> bool:
        return (self.output_mode or "auto").lower() != "custom"

    @classmethod
    def from_dict(cls, payload: dict) -> "AppConfig":
        allowed = {f.name for f in dataclass_fields(cls)}
        clean = {k: v for k, v in payload.items() if k in allowed}
        return cls(**clean)


# ─────────────────────────────────────────────────────────
# Standard output layout — single source of truth
# ─────────────────────────────────────────────────────────
#
# Every analysis writes into a dated, self-contained folder:
#
#   <analysis_root_parent>/
#     Analysis_YYMMDD_HHMM/
#       01_Renamed_Images/         (File Organization)
#       02_Segmentation/           (masks/, cells/, verification_cells/)
#       03_Circular_Transform/     (Morphology Correction)
#       04_Measurements/           (Polarity CSV)
#       05_Visualization/          (Figures & cluster exports)
#
# This is the standard format. All tabs share it through PipelineContext.

ANALYSIS_FOLDER_PATTERN = re.compile(r"^Analysis_\d{6}_\d{4}$")
ANALYSIS_FOLDER_PREFIX = "Analysis_"
ANALYSIS_TIMESTAMP_FMT = "%y%m%d_%H%M"

STANDARD_LAYOUT_ENTRIES: List[Tuple[str, str, str, str]] = [
    # (key, folder_name, short_label, description)
    ("renamed",       "01_Renamed_Images",     "01 · Renamed Images",   "Standardized file names from File Organization."),
    ("segmentation",  "02_Segmentation",       "02 · Segmentation",     "Mask, cropped cells and verification overlays."),
    ("circular",      "03_Circular_Transform", "03 · Circular Transform","Bijective circular transform (Morphology)."),
    ("measurements",  "04_Measurements",       "04 · Measurements",     "Per-cell polarity CSV exports."),
    ("visualization", "05_Visualization",      "05 · Visualization",    "Density, hemisphere and cluster figures."),
]


def make_analysis_folder_name() -> str:
    """Return a fresh Analysis_YYMMDD_HHMM folder name based on the current time."""
    return ANALYSIS_FOLDER_PREFIX + datetime.now().strftime(ANALYSIS_TIMESTAMP_FMT)


def compute_standard_layout(analysis_root: str) -> Dict[str, str]:
    """
    Resolve all standard output paths relative to ``analysis_root``.

    The keys are stable so panels (and the I/O summary) can rely on them.
    """
    root = Path(analysis_root) if analysis_root else None
    if root is None:
        # Return empty placeholders so callers can still render summaries.
        return {key: "" for key, *_ in STANDARD_LAYOUT_ENTRIES} | {
            "analysis_root": "",
            "masks": "",
            "cells": "",
            "verification": "",
        }
    layout = {key: str(root / folder) for key, folder, *_ in STANDARD_LAYOUT_ENTRIES}
    # The segmentation panel writes masks/, cells/ and verification_cells/ inside its parent.
    seg_parent = Path(layout["segmentation"])
    layout["analysis_root"] = str(root)
    layout["masks"] = str(seg_parent / "masks")
    layout["cells"] = str(seg_parent / "cells")
    layout["verification"] = str(seg_parent / "verification_cells")
    return layout


def detect_existing_stages(analysis_root: str) -> Dict[str, bool]:
    """Inspect the standard layout and return which pipeline stages already have output."""
    if not analysis_root or not os.path.isdir(analysis_root):
        return {key: False for key in PIPELINE_CORE_STAGE_KEYS}
    layout = compute_standard_layout(analysis_root)

    def _has_content(path: str) -> bool:
        p = Path(path)
        if not p.is_dir():
            return False
        try:
            return any(p.iterdir())
        except Exception:
            return False

    return {
        "file_org":     _has_content(layout["renamed"]),
        "segmentation": _has_content(layout["masks"]) or _has_content(layout["cells"]),
        "morphology":   _has_content(layout["circular"]),
        "polarity":     _has_content(layout["measurements"]),
    }


def ensure_standard_layout(analysis_root: str) -> Dict[str, str]:
    """Create the standard subfolders under ``analysis_root`` (idempotent)."""
    layout = compute_standard_layout(analysis_root)
    if not layout.get("analysis_root"):
        return layout
    for key, folder, *_ in STANDARD_LAYOUT_ENTRIES:
        try:
            Path(layout[key]).mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    return layout


def list_existing_analysis_roots(parent_folder: str) -> List[str]:
    """Return Analysis_YYMMDD_HHMM subfolders inside ``parent_folder``, newest first."""
    if not parent_folder or not os.path.isdir(parent_folder):
        return []
    matches: List[str] = []
    try:
        for entry in os.scandir(parent_folder):
            if entry.is_dir() and ANALYSIS_FOLDER_PATTERN.match(entry.name):
                matches.append(entry.path)
    except Exception:
        return []
    matches.sort(reverse=True)
    return matches


@dataclass
class ValidationState:
    ok: bool = False
    summary: str = "Setup not validated"
    color: str = "#607080"
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class PageDefinition:
    key: str
    title: str
    nav_label: str
    icon: str
    hint: str
    module_stem: Optional[str] = None
    class_name: Optional[str] = None
    run_method: Optional[str] = None


PAGE_DEFINITIONS: List[PageDefinition] = [
    PageDefinition(
        key="home",
        title="Home",
        nav_label="Home",
        icon="🏠",
        hint="Overview of the workflow and the current session state.",
    ),
    PageDefinition(
        key="io",
        title="Analysis Setup",
        nav_label="Setup",
        icon="📂",
        hint="Define input data, output workspace, and analysis mode.",
    ),
    PageDefinition(
        key="file_org",
        title="File Organization",
        nav_label="Files",
        icon="🗂",
        hint="Standardize file names into the CellPolariS naming convention.",
        module_stem="file_organization_panel",
        class_name="FileOrgPanel",
        run_method="_apply_rename",
    ),
    PageDefinition(
        key="segmentation",
        title="Segmentation",
        nav_label="Segment",
        icon="🔬",
        hint="Generate masks, cropped cells, and per-cell feature tables.",
        module_stem="segmentation_panel",
        class_name="SegmentationPanel",
        run_method="_run",
    ),
    PageDefinition(
        key="morphology",
        title="Morphology Correction",
        nav_label="Morphology",
        icon="⬤",
        hint="Apply the bijective circular transform or skip the stage explicitly.",
        module_stem="morphology_panel",
        class_name="MorphologyPanel",
        run_method="_run",
    ),
    PageDefinition(
        key="polarity",
        title="Polarity Calculation",
        nav_label="Polarity",
        icon="📐",
        hint="Compute per-cell polarity and export analysis CSVs.",
        module_stem="polarity_panel",
        class_name="PolarityPanel",
        run_method="_run",
    ),
    PageDefinition(
        key="density",
        title="Polarity Visualization",
        nav_label="Visualize",
        icon="📊",
        hint="Load polarity CSV results and explore density, angle-profile, and hemisphere views.",
        module_stem="density_panel",
        class_name="DensityPanel",
        run_method=None,
    ),
    PageDefinition(
        key="clustering",
        title="Clustering",
        nav_label="Cluster",
        icon="🧩",
        hint="Cluster angle profiles and generate publication-style outputs.",
        module_stem="clustering_panel",
        class_name="ClusteringPanel",
        run_method="_run_clustering",
    ),
    PageDefinition(
        key="run",
        title="Workflow Control Center",
        nav_label="Run",
        icon="▶",
        hint="Validate the session, jump to a stage, and trigger stage-level actions safely.",
    ),
]

PAGE_INDEX_BY_KEY = {page.key: idx for idx, page in enumerate(PAGE_DEFINITIONS)}


PIPELINE_CORE_STAGE_KEYS: Tuple[str, ...] = (
    "file_org",
    "segmentation",
    "morphology",
    "polarity",
)

PAGE_CURRENT_STAGE: Dict[str, str] = {
    "file_org": "file_org",
    "segmentation": "segmentation",
    "morphology": "morphology",
    "polarity": "polarity",
    "density": "polarity",
    "clustering": "polarity",
}

PAGE_PREREQUISITES: Dict[str, Tuple[str, str]] = {
    "segmentation": (
        "file_org",
        "File Organization has not been run yet. You can still proceed, but please confirm that the segmentation input folder is correct.",
    ),
    "morphology": (
        "segmentation",
        "Segmentation has not been completed yet. Morphology Correction needs the masks folder produced by Segmentation.",
    ),
    "polarity": (
        "segmentation",
        "Segmentation has not been completed yet. Polarity needs either the morphology-corrected folder or the segmentation masks folder before it can run reliably.",
    ),
    "density": (
        "polarity",
        "Polarity Calculation has not been completed yet. Polarity Visualization reads the polarity CSV output folder.",
    ),
    "clustering": (
        "polarity",
        "Polarity Calculation has not been completed yet. Clustering reads the polarity CSV output folder.",
    ),
}


def _state_value(state: object, *names: str, default: str = "") -> str:
    for name in names:
        value = getattr(state, name, "")
        if value:
            return str(value)
    return default


def _state_is_live(state: object) -> bool:
    return bool(getattr(state, "is_live", False))


def _state_stage_done(state: object, stage_key: str) -> bool:
    done = getattr(state, "stage_done", {}) or {}
    return bool(done.get(stage_key, False)) if isinstance(done, dict) else False


def _state_completion_summary(state: object) -> str:
    summary = getattr(state, "completion_summary", None)
    if callable(summary):
        try:
            return str(summary())
        except Exception:
            pass
    done = sum(1 for key in PIPELINE_CORE_STAGE_KEYS if _state_stage_done(state, key))
    return f"{done} / {len(PIPELINE_CORE_STAGE_KEYS)} stages complete"


def _state_leaf_input(state: object) -> str:
    best_leaf_input = getattr(state, "best_leaf_input", None)
    if callable(best_leaf_input):
        try:
            value = best_leaf_input()
            if value:
                return str(value)
        except Exception:
            pass
    return _state_value(state, "polarity_csv", "polarity_csv_folder", "save_data_to")



def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        # PyInstaller onedir: panel modules live in _MEIPASS/panels/
        # Also put that directory on sys.path so panels can import each other.
        panels_dir = Path(sys._MEIPASS) / "panels"
        panels_str = str(panels_dir)
        if panels_str not in sys.path:
            sys.path.insert(0, panels_str)
        return panels_dir
    return Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()


def _display_path(path: str, max_len: int = 56) -> str:
    text = path.strip()
    if not text:
        return "Not set"
    if len(text) <= max_len:
        return text
    head = max(14, max_len // 2 - 3)
    tail = max(18, max_len - head - 3)
    return f"{text[:head]}...{text[-tail:]}"


def _candidate_sort_key(path: Path, stem: str) -> Tuple[int, int, str]:
    exact = f"{stem}.py"
    if path.name == exact:
        return (0, 0, path.name)
    m = re.fullmatch(rf"{re.escape(stem)} \((\d+)\)\.py", path.name)
    if m:
        return (1, -int(m.group(1)), path.name)
    return (2, 0, path.name)


def _resolve_local_module_path(stem: str) -> Optional[Path]:
    base = _base_dir()
    candidates = [p for p in base.glob(f"{stem}*.py") if p.is_file()]
    if not candidates:
        return None
    candidates.sort(key=lambda p: _candidate_sort_key(p, stem))
    return candidates[0]


_MODULE_CACHE: Dict[str, object] = {}


def _load_local_class(module_stem: str, class_name: str):
    cache_key = f"{module_stem}:{class_name}"
    if cache_key in _MODULE_CACHE:
        return _MODULE_CACHE[cache_key]

    module_path = _resolve_local_module_path(module_stem)
    if module_path is None:
        raise FileNotFoundError(
            f"Could not find a local module for '{module_stem}'. Expected either "
            f"'{module_stem}.py' or a versioned file such as '{module_stem} (1).py'."
        )

    module_name = f"cellpolaris_dynamic_{module_stem}_{abs(hash(str(module_path)))}"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to create an import spec for {module_path.name}.")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    panel_class = getattr(module, class_name)
    _MODULE_CACHE[cache_key] = panel_class
    return panel_class


# ─────────────────────────────────────────────────────────
# Reusable widgets
# ─────────────────────────────────────────────────────────

class TitleLabel(QLabel):
    def __init__(self, text: str, size: int = 22, color: str = "#E2EAF0"):
        super().__init__(text)
        font = QFont()
        font.setPointSize(size)
        font.setWeight(QFont.Weight.Bold)
        self.setFont(font)
        self.setStyleSheet(f"color: {color}; background: transparent;")


class SubtitleLabel(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setStyleSheet("color: #7A91A6; font-size: 12px; background: transparent;")
        self.setWordWrap(True)


class SectionLabel(QLabel):
    def __init__(self, text: str):
        super().__init__(text.upper())
        self.setStyleSheet(
            """
            color: #00C9A7;
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 2px;
            background: transparent;
            padding-bottom: 4px;
            """
        )


class FieldLabel(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setStyleSheet("color: #8AAABF; font-size: 12px; background: transparent;")


class Divider(QFrame):
    def __init__(self, orientation: str = "h"):
        super().__init__()
        if orientation == "h":
            self.setFrameShape(QFrame.Shape.HLine)
            self.setFixedHeight(1)
        else:
            self.setFrameShape(QFrame.Shape.VLine)
            self.setFixedWidth(1)
        self.setStyleSheet("color: #1E3040; background: #1E3040;")


class Card(QFrame):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(
            """
            QFrame {
                background-color: #131E2A;
                border: 1px solid #1E3040;
                border-radius: 12px;
            }
            """
        )
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 18, 18, 18)
        self._layout.setSpacing(12)

    def layout(self) -> QVBoxLayout:  # type: ignore[override]
        return self._layout


class PrimaryButton(QPushButton):
    def __init__(self, text: str, icon_char: str = ""):
        super().__init__(f"{icon_char}  {text}" if icon_char else text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(38)
        self.setStyleSheet(
            """
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #00C9A7, stop:1 #0088FF);
                color: #0A1520;
                border: none;
                border-radius: 8px;
                padding: 9px 22px;
                font-weight: 700;
                font-size: 13px;
                letter-spacing: 0.3px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #00E5BE, stop:1 #2299FF);
            }
            QPushButton:disabled {
                background: #1E3040;
                color: #3A5060;
            }
            """
        )


class SecondaryButton(QPushButton):
    def __init__(self, text: str, icon_char: str = ""):
        super().__init__(f"{icon_char}  {text}" if icon_char else text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(36)
        self.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: #00C9A7;
                border: 1.5px solid #00C9A7;
                border-radius: 8px;
                padding: 8px 18px;
                font-weight: 600;
                font-size: 13px;
            }
            QPushButton:hover {
                background: rgba(0,201,167,0.1);
                border-color: #00E5BE;
                color: #00E5BE;
            }
            """
        )


class BrowseButton(QPushButton):
    def __init__(self, text: str = "Browse"):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(28)
        self.setMinimumWidth(76)
        self.setStyleSheet(
            """
            QPushButton {
                background: #162030;
                color: #8AAABF;
                border: 1px solid #1E3040;
                border-radius: 6px;
                padding: 2px 12px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #1E2E40;
                color: #00C9A7;
                border-color: #00C9A7;
            }
            QPushButton:pressed {
                background: #0C1620;
            }
            """
        )


class StatusBadge(QLabel):
    def __init__(self, text: str = "Ready", color: str = "#00C9A7"):
        super().__init__()
        self._color = color
        self.set_status(text, color)

    def set_status(self, text: str, color: str = "#00C9A7"):
        self._color = color
        self.setText(f"● {text}")
        self.setStyleSheet(
            f"""
            color: {color};
            background: {color}22;
            border: 1px solid {color}55;
            border-radius: 11px;
            padding: 5px 14px;
            font-size: 13px;
            font-weight: 700;
            """
        )


class PathRow(QWidget):
    def __init__(self, label_text: str, placeholder: str = ""):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.lbl = FieldLabel(label_text)
        self.lbl.setFixedWidth(170)
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.entry = QLineEdit()
        self.entry.setPlaceholderText(placeholder or f"Select {label_text.lower()}...")

        self.btn = BrowseButton()
        self.badge = StatusBadge("Pending", "#607080")

        lay.addWidget(self.lbl)
        lay.addWidget(self.entry, 1)
        lay.addWidget(self.btn)
        lay.addWidget(self.badge)

    def set_state(self, text: str, color: str):
        self.badge.set_status(text, color)


class ToggleButton(QPushButton):
    toggled_state = pyqtSignal(bool)

    def __init__(self, text_a: str = "Fixed Cell", text_b: str = "Live Cell"):
        super().__init__()
        self._state = True
        self._text_a = text_a
        self._text_b = text_b
        self._update_style()
        self.clicked.connect(self._toggle)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)
        self.setMinimumWidth(240)

    def _toggle(self):
        self._state = not self._state
        self._update_style()
        self.toggled_state.emit(self._state)

    def _update_style(self):
        if self._state:
            self.setText(f"⬡  {self._text_a}  |  {self._text_b}")
            self.setStyleSheet(
                """
                QPushButton {
                    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                        stop:0 #00C9A7, stop:0.5 #007A64, stop:1 #1A2A3A);
                    color: white;
                    border: none;
                    border-radius: 19px;
                    font-weight: 700;
                    font-size: 13px;
                    padding: 0 20px;
                    text-align: left;
                }
                QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00E5BE, stop:0.5 #009A7A, stop:1 #2A3A4A); }
                """
            )
        else:
            self.setText(f"{self._text_a}  |  ⬡  {self._text_b}")
            self.setStyleSheet(
                """
                QPushButton {
                    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                        stop:0 #1A2A3A, stop:0.5 #1A3A60, stop:1 #0066FF);
                    color: white;
                    border: none;
                    border-radius: 19px;
                    font-weight: 700;
                    font-size: 13px;
                    padding: 0 20px;
                    text-align: right;
                }
                QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #2A3A4A, stop:0.5 #2A4A70, stop:1 #2288FF); }
                """
            )

    def is_fixed(self) -> bool:
        return self._state

    def set_fixed_state(self, is_fixed: bool, emit: bool = False):
        changed = self._state != is_fixed
        self._state = is_fixed
        self._update_style()
        if changed and emit:
            self.toggled_state.emit(self._state)


class SummaryTile(Card):
    def __init__(self, title: str, value: str = "Not set", color: str = "#E2EAF0"):
        super().__init__()
        self.layout().setSpacing(4)
        self._title = QLabel(title.upper())
        self._title.setStyleSheet(
            "color:#607080;font-size:10px;font-weight:700;letter-spacing:1.5px;background:transparent;"
        )
        self._value = QLabel(value)
        self._value.setWordWrap(True)
        self._value.setStyleSheet(
            f"color:{color};font-size:14px;font-weight:700;background:transparent;"
        )
        self._sub = QLabel("")
        self._sub.setWordWrap(True)
        self._sub.setStyleSheet("color:#6D8399;font-size:11px;background:transparent;")
        self.layout().addWidget(self._title)
        self.layout().addWidget(self._value)
        self.layout().addWidget(self._sub)

    def set_content(self, value: str, subtext: str = "", color: str = "#E2EAF0"):
        self._value.setText(value)
        self._value.setStyleSheet(
            f"color:{color};font-size:14px;font-weight:700;background:transparent;"
        )
        self._sub.setText(subtext)



class WorkflowProgressWidget(QWidget):
    """Compact horizontal pipeline tracker embedded in the top-bar."""
    navigate_to = pyqtSignal(int)

    _STAGES = [
        ("io",          "Setup"),
        ("file_org",    "Files"),
        ("segmentation","Segment"),
        ("morphology",  "Morph"),
        ("polarity",    "Polarity"),
        ("density",     "Visualize"),
        ("clustering",  "Cluster"),
    ]

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background:transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self._labels: Dict[str, QLabel] = {}
        self._current_page = ""

        for i, (key, label) in enumerate(self._STAGES):
            lbl = QLabel(f" {label} ")
            lbl.setCursor(Qt.CursorShape.PointingHandCursor)
            lbl.setToolTip(f"Go to {label}")
            page_idx = PAGE_INDEX_BY_KEY.get(key, 0)
            lbl.mousePressEvent = lambda _, p=page_idx: self.navigate_to.emit(p)
            self._labels[key] = lbl
            lay.addWidget(lbl)
            if i < len(self._STAGES) - 1:
                arrow = QLabel("›")
                arrow.setStyleSheet(
                    "color:#3A5468;font-size:18px;font-weight:700;"
                    "background:transparent;padding:0 4px;"
                )
                lay.addWidget(arrow)
        self._refresh_styles(set(), "")

    def update_state(self, pipeline_state=None, current_page_key: str = ""):
        self._current_page = current_page_key
        done_keys: set = set()
        if pipeline_state is not None:
            done_map = getattr(pipeline_state, "stage_done", {}) or {}
            done_keys = {k for k, v in done_map.items() if v}
        self._refresh_styles(done_keys, current_page_key)

    def _refresh_styles(self, done_keys: set, current: str):
        # v0.2 — stage-state colors are now sourced from the design system:
        #   not-started  : gray   (#5E7489)
        #   current      : teal   (#00C9A7)  highlighted background
        #   completed    : green  (#7BC9A0)
        #   needs attn   : yellow (#F0A500)   — wired in step 5 (panel polish)
        #   failed       : red    (#FF6B6B)   — wired in step 5
        try:
            from cellpolaris_theme import PALETTE as _P
            c_current   = _P['stage_current']
            c_completed = _P['stage_completed']
            c_neutral   = _P['stage_not_started']
        except Exception:
            c_current, c_completed, c_neutral = "#00C9A7", "#7BC9A0", "#5E7489"

        for key, lbl in self._labels.items():
            if key == current:
                lbl.setStyleSheet(
                    f"color:{c_current};font-size:14px;font-weight:800;"
                    f"background:rgba(0,201,167,0.18);border-radius:6px;"
                    f"padding:4px 12px;border:1px solid {c_current}88;"
                )
            elif key in done_keys:
                lbl.setStyleSheet(
                    f"color:{c_completed};font-size:14px;font-weight:700;"
                    "background:transparent;padding:4px 8px;"
                )
            else:
                lbl.setStyleSheet(
                    f"color:{c_neutral};font-size:14px;font-weight:600;"
                    "background:transparent;padding:4px 8px;"
                )


class GlobalModeIndicator(QWidget):
    """Prominent Fixed/Live mode indicator shown in the topbar."""
    def __init__(self):
        super().__init__()
        self.setStyleSheet("background:transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(6)
        self.setStyleSheet(
            "background:#0A1520;border:1px solid #1E3040;border-radius:8px;"
        )

        self._dot = QLabel("●")
        self._dot.setStyleSheet("font-size:10px;color:#00C9A7;background:transparent;")
        self._lbl = QLabel("Fixed Cell")
        self._lbl.setStyleSheet(
            "color:#00C9A7;font-size:11px;font-weight:700;background:transparent;"
        )
        lay.addWidget(self._dot)
        lay.addWidget(self._lbl)

    def set_mode(self, is_live: bool):
        color = "#2299FF" if is_live else "#00C9A7"
        self.setStyleSheet(
            f"background:{color}11;border:1px solid {color}44;border-radius:8px;"
        )
        self._dot.setStyleSheet(f"font-size:10px;color:{color};background:transparent;")
        self._lbl.setText("🎥  Live Cell" if is_live else "🔬  Fixed Cell")
        self._lbl.setStyleSheet(
            f"color:{color};font-size:11px;font-weight:700;background:transparent;"
        )


class WorkflowPageShell(QWidget):
    """
    Lightweight wrapper that adds pipeline awareness around a specialist panel.

    This lets us place the shared StageStatusBar and prerequisite banner above
    legacy pages without forcing each panel to redraw its own chrome.

    v2: Adds a Back / Next footer so every workflow page gets consistent
    navigation without each panel having to wire it up itself.
    """

    nav_requested = pyqtSignal(int)   # +1 (next) / -1 (back)

    def __init__(self, page: PageDefinition, panel: QWidget, ctx: PipelineContext):
        super().__init__()
        self.page = page
        self.panel = panel
        self.setStyleSheet("background: transparent;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # NOTE (v2): the per-page StageStatusBar ("• 1·File Org • 2·Segment …")
        # has been removed. The topbar's WorkflowProgressWidget already shows
        # the same information at a much larger size, and stacking two
        # progress strips on top of each panel was visually noisy.
        # We keep ``self.status_bar`` as None so external code that may
        # reference it does not break.
        self.status_bar: Optional[StageStatusBar] = None

        self.prereq_banner: Optional[PrerequisiteBanner] = None
        prereq = PAGE_PREREQUISITES.get(page.key)
        if prereq is not None:
            required_stage, message = prereq
            self.prereq_banner = PrerequisiteBanner(required_stage, message, ctx=ctx)
            lay.addWidget(self.prereq_banner)

        lay.addWidget(panel, 1)

        # ── Back / Next footer (theme v2) ─────────────────────────────────
        # One unified footer per page.  The host wires nav_requested to its
        # _switch_page method (delta = +1 next, -1 back).
        footer = QFrame()
        footer.setStyleSheet(
            "QFrame{background:#162237;border-top:1px solid #2A3D55;}"
        )
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(20, 10, 20, 10)
        fl.setSpacing(10)

        self.btn_back = QPushButton("◀  Back")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setStyleSheet(
            "QPushButton{background:#22324A;color:#C8D6E5;border:1px solid #3A4D68;"
            "border-radius:7px;padding:8px 18px;font-size:13px;font-weight:600;}"
            "QPushButton:hover{border-color:#00C9A7;color:#00C9A7;}"
            "QPushButton:disabled{color:#4A5C75;border-color:#2A3A50;}"
        )
        self.btn_back.clicked.connect(lambda: self.nav_requested.emit(-1))

        self.btn_next = QPushButton("Next  ▶")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setStyleSheet(
            "QPushButton{background:#00C9A7;color:#0F1923;border:none;"
            "border-radius:7px;padding:8px 22px;font-size:13px;font-weight:700;}"
            "QPushButton:hover{background:#1FE0BC;}"
            "QPushButton:disabled{background:#2A4A40;color:#5A7C70;}"
        )
        self.btn_next.clicked.connect(lambda: self.nav_requested.emit(+1))

        fl.addWidget(self.btn_back)
        fl.addStretch()
        # Small contextual label e.g. "Step 3 of 9 · Segmentation"
        self.lbl_step = QLabel("")
        self.lbl_step.setStyleSheet(
            "color:#7090A8;font-size:12px;background:transparent;"
        )
        fl.addWidget(self.lbl_step)
        fl.addStretch()
        fl.addWidget(self.btn_next)

        lay.addWidget(footer)

    def set_step_indicator(self, current_index: int, total: int) -> None:
        """Update the 'Step N of M · <title>' text and disable nav at edges."""
        self.lbl_step.setText(
            f"Step {current_index + 1} of {total}  ·  {self.page.title}"
        )
        self.btn_back.setEnabled(current_index > 0)
        self.btn_next.setEnabled(current_index < total - 1)

# ─────────────────────────────────────────────────────────
# Sidebar
# ─────────────────────────────────────────────────────────

class NavButton(QPushButton):
    """Wider sidebar button: icon on left, multi-line label on right.

    Sidebar widened from 108→180→192px (theme v0.2) to accommodate
    readable labels and improve the affordance for less experienced
    users.
    """
    def __init__(self, icon_char: str, label: str, index: int):
        super().__init__()
        self.index = index
        self._icon = icon_char
        self._label = label
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(label)
        self._render()

    def _render(self):
        # Icon on left (large), label on right.
        self.setText(f"  {self._icon}    {self._label}")
        self.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: #8AAABF;
                border: none;
                border-radius: 10px;
                padding: 12px 8px 12px 14px;
                font-size: 15px;
                font-weight: 700;
                text-align: left;
            }
            QPushButton:hover {
                background: rgba(0,201,167,0.08);
                color: #C8E0D6;
            }
            QPushButton:checked {
                background: rgba(0,201,167,0.18);
                color: #00C9A7;
                border-left: 4px solid #00C9A7;
                padding-left: 10px;
            }
            """
        )
        self.setFixedSize(178, 50)


class Sidebar(QWidget):
    page_changed = pyqtSignal(int)
    about_requested = pyqtSignal()
    help_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setFixedWidth(192)
        self.setStyleSheet(
            """
            QWidget {
                background: #122030;
                border-right: 1px solid #1E3145;
            }
            """
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 0, 8, 8)
        lay.setSpacing(2)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        # ── Header: logo + tagline (v0.2 step 2: replaces the single
        #    plain wordmark + thin Divider() with a small, balanced
        #    masthead).
        header = QWidget()
        header.setStyleSheet("background:transparent;")
        header_lay = QVBoxLayout(header)
        header_lay.setContentsMargins(4, 20, 4, 18)
        header_lay.setSpacing(2)

        logo_label = QLabel("CellPolariS")
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_label.setStyleSheet(
            "color: #00C9A7;"
            "font-size: 18px;"
            "font-weight: 900;"
            "background: transparent;"
            "letter-spacing: 1.2px;"
        )
        header_lay.addWidget(logo_label)

        tagline = QLabel("Polarity at Scale")
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tagline.setStyleSheet(
            "color: #607890;"
            "font-size: 10px;"
            "font-weight: 600;"
            "background: transparent;"
            "letter-spacing: 1.8px;"
            "text-transform: uppercase;"
        )
        header_lay.addWidget(tagline)
        lay.addWidget(header)

        # Soft separator (much fainter than the v0.1 Divider).
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background:#1A2A3A;border:none;margin:0 12px;")
        lay.addWidget(sep)
        lay.addSpacing(8)

        self.buttons: List[NavButton] = []
        self.btn_group = QButtonGroup(self)
        self.btn_group.setExclusive(True)

        for i, page in enumerate(PAGE_DEFINITIONS):
            btn = NavButton(page.icon, page.nav_label, i)
            self.btn_group.addButton(btn, i)
            btn.clicked.connect(lambda _, idx=i: self.page_changed.emit(idx))
            lay.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)
            self.buttons.append(btn)

        lay.addStretch()

        # ── Footer: About / Help + version.  Single footer, replaces
        #    the standalone version label that floated below all the
        #    nav buttons in v0.1.
        sep2 = QFrame()
        sep2.setFixedHeight(1)
        sep2.setStyleSheet("background:#1A2A3A;border:none;margin:0 12px;")
        lay.addWidget(sep2)

        footer = QWidget()
        footer.setStyleSheet("background:transparent;")
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(8, 8, 8, 0)
        f_lay.setSpacing(4)
        for txt, signal in [
            ("About", self.about_requested),
            ("Help",  self.help_requested),
        ]:
            btn = QPushButton(txt)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFlat(True)
            btn.setStyleSheet(
                """
                QPushButton {
                    background: transparent;
                    color: #5E7489;
                    border: none;
                    padding: 3px 8px;
                    font-size: 11px;
                    font-weight: 700;
                    letter-spacing: 0.5px;
                }
                QPushButton:hover { color: #00C9A7; }
                """
            )
            btn.clicked.connect(signal.emit)
            f_lay.addWidget(btn)
        f_lay.addStretch()
        lay.addWidget(footer)

        ver = QLabel(f"v{APP_VERSION}")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ver.setStyleSheet(
            "color: #3A5060;"
            "font-size: 11px;"
            "font-weight:600;"
            "background: transparent;"
            "padding: 2px 0 4px 0;"
        )
        lay.addWidget(ver)

        if self.buttons:
            self.buttons[0].setChecked(True)

    def set_page(self, index: int):
        if 0 <= index < len(self.buttons):
            self.buttons[index].setChecked(True)


# ─────────────────────────────────────────────────────────
# Console
# ─────────────────────────────────────────────────────────

class ConsoleWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._status_text = "Idle"
        self.setStyleSheet("background: transparent;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.addWidget(SectionLabel("Session Console"))
        hdr.addStretch()
        self.status_badge = StatusBadge("Idle", "#607080")
        hdr.addWidget(self.status_badge)

        for text, handler in [
            ("Copy", self.copy_log),
            ("Save", self.save_log),
            ("Clear", self.clear_log),
        ]:
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                """
                QPushButton {
                    background: transparent;
                    color: #3A5060;
                    border: 1px solid #2A3A4A;
                    border-radius: 5px;
                    padding: 2px 8px;
                    font-size: 11px;
                }
                QPushButton:hover { color: #00C9A7; border-color: #00C9A7; }
                """
            )
            btn.clicked.connect(handler)
            hdr.addWidget(btn)

        self.txt = QTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setFixedHeight(138)
        self.txt.document().setMaximumBlockCount(600)

        self.progress = QProgressBar()
        self.progress.setValue(0)

        lay.addLayout(hdr)
        lay.addWidget(self.txt)
        lay.addWidget(self.progress)

    def log(self, text: str, color: str = "#7ECFA0"):
        ts = datetime.now().strftime("%H:%M:%S")
        safe = html.escape(text)
        self.txt.append(
            f'<span style="color:#3A5060;">[{ts}]</span> '
            f'<span style="color:{color};">{safe}</span>'
        )
        self.txt.ensureCursorVisible()

    def set_progress(self, value: int):
        self.progress.setValue(max(0, min(int(value), 100)))

    def set_status(self, text: str, color: str = "#00C9A7"):
        changed = text != self._status_text
        self._status_text = text
        self.status_badge.set_status(text, color)
        if changed:
            self.log(f"Status → {text}", color)

    def clear_log(self):
        self.txt.clear()

    def copy_log(self):
        QGuiApplication.clipboard().setText(self.txt.toPlainText())
        self.log("Console copied to clipboard.", "#607080")

    def save_log(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Console Log",
            str(_base_dir() / "cellpolaris_console_log.txt"),
            "Text Files (*.txt)",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.txt.toPlainText())
            self.log(f"Console log saved to: {path}", "#00C9A7")
        except Exception as exc:
            self.log(f"Could not save console log: {exc}", "#FF6B6B")


# ─────────────────────────────────────────────────────────
# Workflow flow strip — visual horizontal pipeline
# ─────────────────────────────────────────────────────────

class WorkflowFlowStrip(QWidget):
    """Compact horizontal flow showing the seven-stage pipeline.

    Each chip is clickable and emits ``stage_clicked(page_key: str)``.
    """

    stage_clicked = pyqtSignal(str)

    _STAGES: List[Tuple[str, str, str]] = [
        ("io",           "📂", "Input"),
        ("file_org",     "🗂", "File Org"),
        ("segmentation", "🔬", "Segment"),
        ("morphology",   "⬤", "Morph"),
        ("polarity",     "📐", "Polarity"),
        ("density",      "📊", "Visualize"),
        ("clustering",   "🧩", "Cluster"),
    ]

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        for idx, (key, icon, label) in enumerate(self._STAGES):
            chip = self._make_chip(icon, label, key)
            lay.addWidget(chip)
            if idx < len(self._STAGES) - 1:
                arrow = QLabel("➜")
                arrow.setStyleSheet(
                    "color: #00C9A7; font-size: 28px; font-weight: 900; "
                    "background: transparent; padding: 0 4px;"
                )
                arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lay.addWidget(arrow)

    def _make_chip(self, icon: str, label: str, key: str) -> QWidget:
        chip = QFrame()
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setStyleSheet(
            """
            QFrame {
                background: #0F1B27;
                border: 1px solid #1E3040;
                border-radius: 12px;
            }
            QFrame:hover {
                border-color: #00C9A7;
                background: #14222F;
            }
            """
        )
        chip.setFixedSize(108, 82)
        v = QVBoxLayout(chip)
        v.setContentsMargins(6, 10, 6, 10)
        v.setSpacing(4)
        ico = QLabel(icon)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setStyleSheet("font-size: 26px; background: transparent;")
        lbl = QLabel(label)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            "color: #C7D6E2; font-size: 12px; font-weight: 700; background: transparent;"
        )
        v.addWidget(ico)
        v.addWidget(lbl)
        chip.mousePressEvent = lambda _evt, k=key: self.stage_clicked.emit(k)
        return chip
# ─────────────────────────────────────────────────────────────────────
# Home — landing / hero page  (v0.2 Step-7 polish)
# ─────────────────────────────────────────────────────────────────────
#
# Replaces the prior HomePanel at lines ~1598–2313 of cellpolaris_gui.py.
#
# Changes vs Step-6:
#   • Hero banner restored to the v0.1 splash style: centered wordmark,
#     "CELL POLARITY AT SCALE" tracking subtitle, attribution line.
#   • "Continue Analysis" quick-start card removed — the user reported
#     it was redundant with "Continue your work" + Recent analyses.
#   • "End-to-end workflow" strip at the bottom removed — duplicates the
#     top-bar stepper and the left-sidebar navigation.
#   • Every QFrame stylesheet uses a QFrame#objectName selector so child
#     QLabels (which inherit QFrame) no longer pick up the parent's
#     border. This is what produced the visible "double box" around the
#     CTA title in v0.2-step6.
#   • Backward-compatible: keeps every signal, every public method
#     (update_snapshot, refresh_recent, _render_current_analysis) and
#     still exposes self.identity_mode_chip (hidden) so existing call
#     sites don't break.
# ─────────────────────────────────────────────────────────────────────


class HomePanel(QWidget):
    """v0.2 Step-7 Home dashboard.

    Sections, top → bottom:
        1. Hero banner          — title, subtitle, tagline, attribution.
        2. Continue your work   — current analysis card (3 cols wide).
        3. New Analysis         — single CTA card        (2 cols wide).
        4. Recent analyses      — persisted history list.
        5. Shortcut chips       — Manual / Setup / Workflow Control.
    """

    navigate_to = pyqtSignal(int)
    new_analysis_requested = pyqtSignal()
    continue_analysis_requested = pyqtSignal()
    manual_requested = pyqtSignal()
    open_recent_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background: transparent;")

        # Snapshot inputs cached so refresh_recent() and re-renders don't
        # need them threaded back in from MainWindow.
        self._snapshot_config: Optional[AppConfig] = None
        self._snapshot_state: Optional[object] = None

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
        )

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(44, 28, 44, 32)
        lay.setSpacing(22)

        # 1 — hero banner
        lay.addWidget(self._build_hero_banner())

        # 2+3 — current analysis (left) | new analysis (right)
        top_row = QHBoxLayout()
        top_row.setSpacing(20)
        self.current_card = self._build_current_analysis_card()
        top_row.addWidget(self.current_card, 3)
        self.new_card = self._build_new_analysis_card()
        top_row.addWidget(self.new_card, 2)
        lay.addLayout(top_row)

        # 4 — recent analyses
        lay.addWidget(self._build_recent_card())

        # 5 — secondary chip row
        lay.addLayout(self._build_secondary_row())

        lay.addStretch()

        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        # Initial render
        self.refresh_recent()
        self._render_current_analysis(None, None)

    # ─────────────────────────────────────────────────────────────────
    # 1 — Hero banner
    # ─────────────────────────────────────────────────────────────────

    def _build_hero_banner(self) -> QWidget:
        """Centered hero modeled on the v0.1 splash the user asked us
        to restore.  Background is a soft diagonal gradient with an
        emerald accent stripe along the top edge."""
        banner = QFrame()
        banner.setObjectName("heroBanner")
        banner.setStyleSheet(
            """
            QFrame#heroBanner {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0    #07131C,
                    stop:0.45 #0B1F2A,
                    stop:1    #07131C);
                border: 1px solid #1A3340;
                border-radius: 18px;
            }
            QFrame#heroAccent {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0   transparent,
                    stop:0.5 #00C9A7,
                    stop:1   transparent);
                border: none;
                border-radius: 0px;
            }
            """
        )
        v = QVBoxLayout(banner)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # Thin emerald accent stripe across the top edge.
        accent = QFrame()
        accent.setObjectName("heroAccent")
        accent.setFixedHeight(2)
        v.addWidget(accent)

        inner = QVBoxLayout()
        inner.setContentsMargins(40, 38, 40, 36)
        inner.setSpacing(6)

        # Big wordmark
        title = QLabel(APP_TITLE)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "color:#00C9A7; font-size:54px; font-weight:900;"
            "letter-spacing:1.5px; background:transparent;"
        )
        inner.addWidget(title)

        # Tracking subtitle
        subtitle = QLabel("CELL POLARITY AT SCALE")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet(
            "color:#8ED9C8; font-size:13px; font-weight:600;"
            "letter-spacing:7px; background:transparent;"
        )
        inner.addWidget(subtitle)

        inner.addSpacing(12)

        tagline = QLabel(
            "A user-friendly tool to quantify Cell Polarity at scale "
            "in fixed and living cells over time."
        )
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tagline.setWordWrap(True)
        tagline.setStyleSheet(
            "color:#B6CBD9; font-size:14px; font-weight:400;"
            "background:transparent;"
        )
        inner.addWidget(tagline)

        inner.addSpacing(14)

        attribution = QLabel(
            f"Loeffler Lab   ·   Fixed & Live Cell Imaging   ·   v{APP_VERSION}"
        )
        attribution.setAlignment(Qt.AlignmentFlag.AlignCenter)
        attribution.setStyleSheet(
            "color:#5E7A8C; font-size:11px; font-weight:700;"
            "letter-spacing:2.5px; background:transparent;"
        )
        inner.addWidget(attribution)

        v.addLayout(inner)

        # Hidden mode chip — kept so update_snapshot()/_render_current_analysis()
        # can still call .setText() without an AttributeError. The real
        # mode indicator lives in the top bar.
        self.identity_mode_chip = QLabel("FIXED-CELL MODE")
        self.identity_mode_chip.setVisible(False)

        return banner

    # ─────────────────────────────────────────────────────────────────
    # 2 — Continue your work
    # ─────────────────────────────────────────────────────────────────

    def _build_current_analysis_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("currentAnalysisCard")
        card.setStyleSheet(
            """
            QFrame#currentAnalysisCard {
                background: #0C151E;
                border: 1px solid #1A2A3A;
                border-radius: 14px;
            }
            QFrame#currentAnalysisCard:hover {
                border-color: #25455F;
            }
            """
        )
        v = QVBoxLayout(card)
        v.setContentsMargins(24, 20, 24, 22)
        v.setSpacing(10)

        head = QLabel("CONTINUE YOUR WORK")
        head.setStyleSheet(
            "color:#00C9A7; font-size:11px; font-weight:800;"
            "letter-spacing:1.6px; background:transparent;"
        )
        v.addWidget(head)

        # ── populated state ──────────────────────────────────────────
        self._current_populated = QWidget()
        self._current_populated.setStyleSheet("background:transparent;")
        pv = QVBoxLayout(self._current_populated)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(6)

        self._current_name = QLabel("—")
        self._current_name.setStyleSheet(
            "color:#E2EAF0; font-size:20px; font-weight:800;"
            "letter-spacing:0.3px; background:transparent;"
        )
        pv.addWidget(self._current_name)

        self._current_path = QLabel("—")
        self._current_path.setWordWrap(True)
        self._current_path.setStyleSheet(
            "color:#7090A8; font-size:12px; background:transparent;"
        )
        pv.addWidget(self._current_path)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(14)
        self._current_progress = QLabel("0 / 4 stages complete")
        self._current_progress.setStyleSheet(
            "color:#B6CBD9; font-size:13px; font-weight:600; background:transparent;"
        )
        self._current_mode = QLabel("Fixed-cell mode")
        self._current_mode.setStyleSheet(
            "color:#7090A8; font-size:12px; background:transparent;"
        )
        meta_row.addWidget(self._current_progress)
        meta_row.addWidget(self._current_mode)
        meta_row.addStretch()
        pv.addLayout(meta_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_resume = QPushButton("  Resume →")
        self.btn_resume.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_resume.setFixedHeight(38)
        self.btn_resume.setStyleSheet(
            """
            QPushButton {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00C9A7, stop:1 #2299FF);
                color: #051018;
                border: none;
                border-radius: 9px;
                padding: 0 18px;
                font-size: 13px;
                font-weight: 800;
                letter-spacing: 1px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #14DBB6, stop:1 #45ABFF);
            }
            """
        )
        self.btn_resume.clicked.connect(self.continue_analysis_requested.emit)
        btn_row.addWidget(self.btn_resume)

        self.btn_open_workspace = QPushButton("Open workspace")
        self.btn_open_workspace.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_workspace.setFixedHeight(38)
        self.btn_open_workspace.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                color: #8AAABF;
                border: 1px solid #1E3040;
                border-radius: 9px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover { color: #E2EAF0; border-color: #2A4360; }
            """
        )
        self.btn_open_workspace.clicked.connect(self._open_current_workspace)
        btn_row.addWidget(self.btn_open_workspace)
        btn_row.addStretch()
        pv.addSpacing(4)
        pv.addLayout(btn_row)
        v.addWidget(self._current_populated)

        # ── empty state ──────────────────────────────────────────────
        self._current_empty = QLabel(
            "No analysis loaded yet.  Start a new one from the card on the "
            "right, or click any folder in Recent analyses below."
        )
        self._current_empty.setWordWrap(True)
        self._current_empty.setStyleSheet(
            "color:#7090A8; font-size:13px; background:transparent;"
            "line-height:1.5em; padding:6px 0 14px 0;"
        )
        v.addWidget(self._current_empty)
        v.addStretch()

        return card

    def _open_current_workspace(self):
        """Reveal the current analysis_root in the OS file manager.

        v0.1.4: now routes through ``open_in_file_manager`` which
        falls back through os.startfile, explorer.exe, and a
        non-silent clipboard-copy + QMessageBox if all native
        methods fail.  Previously this used QDesktopServices alone
        and silently no-op'd on mapped network drives (Z:, UNC).
        """
        cfg = self._snapshot_config
        root = (getattr(cfg, "analysis_root", "") or "").strip() if cfg else ""
        if not root:
            return
        if _open_in_fm is not None:
            _open_in_fm(root, parent=self)
        else:
            # Fallback if the helper module failed to load (highly
            # unlikely in the packaged build): preserve the original
            # behaviour rather than crashing.
            try:
                QDesktopServices.openUrl(QUrl.fromLocalFile(root))
            except Exception:
                pass

    # ─────────────────────────────────────────────────────────────────
    # 3 — New Analysis CTA card  (the only CTA; "Continue Analysis"
    #     was removed per user feedback — it duplicated this card +
    #     "Continue your work" + Recent analyses.)
    # ─────────────────────────────────────────────────────────────────

    def _build_new_analysis_card(self) -> QFrame:
        """Single, non-nested CTA card.

        NOTE on the "double-box" bug: in PyQt's stylesheet system,
        QLabel inherits from QFrame, so a bare ``QFrame { border: ... }``
        rule on a parent widget cascades onto every child QLabel.  That
        is what produced the inner border around the subtitle text in
        the previous version.  We pin the rule to ``QFrame#newAnalysisCard``
        so only the card itself paints a border.
        """
        card = QFrame()
        card.setObjectName("newAnalysisCard")
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setStyleSheet(
            """
            QFrame#newAnalysisCard {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #11202E, stop:1 #0B1620);
                border: 1px solid #1F4A40;
                border-radius: 14px;
            }
            QFrame#newAnalysisCard:hover {
                border-color: #00C9A7;
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #15293A, stop:1 #0E1E2A);
            }
            """
        )
        card.mousePressEvent = lambda _evt: self.new_analysis_requested.emit()

        v = QVBoxLayout(card)
        v.setContentsMargins(24, 22, 24, 22)
        v.setSpacing(10)

        head = QLabel("START")
        head.setStyleSheet(
            "color:#00C9A7; font-size:11px; font-weight:800;"
            "letter-spacing:1.6px; background:transparent;"
        )
        v.addWidget(head)

        top = QHBoxLayout()
        top.setSpacing(12)
        ico = QLabel("▶")
        ico.setStyleSheet(
            "color:#00C9A7; font-size:26px; font-weight:900; background:transparent;"
        )
        ico.setFixedWidth(32)
        ttl = QLabel("New Analysis")
        ttl.setStyleSheet(
            "color:#E2EAF0; font-size:20px; font-weight:800;"
            "letter-spacing:0.3px; background:transparent;"
        )
        top.addWidget(ico, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(ttl, 1, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(top)

        sub = QLabel(
            "Pick a folder of microscopy images. "
            "CellPolariS creates a fresh Analysis_… workspace."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(
            "color:#8AAABF; font-size:12px; font-weight:400;"
            "background:transparent; line-height:1.5em;"
        )
        v.addWidget(sub)

        v.addStretch()

        hint = QLabel("CLICK ANYWHERE ON THIS CARD TO BEGIN  →")
        hint.setStyleSheet(
            "color:#5E7A8C; font-size:10px; font-weight:800;"
            "letter-spacing:1.6px; background:transparent;"
        )
        v.addWidget(hint)

        # Compatibility shim: code outside this panel might still poke
        # at .btn_new / .btn_continue.  Keep harmless references.
        self.btn_new = card
        self.btn_continue = card

        return card

    # ─────────────────────────────────────────────────────────────────
    # 4 — Recent analyses
    # ─────────────────────────────────────────────────────────────────

    def _build_recent_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("recentAnalysesCard")
        card.setStyleSheet(
            """
            QFrame#recentAnalysesCard {
                background: #0C151E;
                border: 1px solid #1A2A3A;
                border-radius: 14px;
            }
            """
        )
        v = QVBoxLayout(card)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(12)

        head_row = QHBoxLayout()
        head = QLabel("RECENT ANALYSES")
        head.setStyleSheet(
            "color:#00C9A7; font-size:11px; font-weight:800;"
            "letter-spacing:1.6px; background:transparent;"
        )
        head_row.addWidget(head)
        head_row.addStretch()
        self.btn_clear_recent = QPushButton("Clear history")
        self.btn_clear_recent.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_recent.setStyleSheet(
            "QPushButton{background:transparent; color:#5E7A8C; border:none;"
            " font-size:11px; font-weight:600; text-decoration:underline;}"
            "QPushButton:hover{ color:#F0A500; }"
        )
        self.btn_clear_recent.clicked.connect(self._on_clear_recent_clicked)
        head_row.addWidget(self.btn_clear_recent)
        v.addLayout(head_row)

        self._recent_container = QVBoxLayout()
        self._recent_container.setSpacing(6)
        v.addLayout(self._recent_container)

        return card

    def _render_recent(self, entries: List[Dict]) -> None:
        """(Re-)build the rows inside the recent-analyses card."""
        # Clear existing rows.  deleteLater() is deferred, so the old
        # widgets keep painting at their old geometry until the next
        # event-loop spin.  setParent(None) + hide() removes them now.
        while self._recent_container.count():
            item = self._recent_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not entries:
            empty = QLabel(
                "No analyses opened yet.  Anything you start or resume "
                "will appear here next time."
            )
            empty.setWordWrap(True)
            empty.setStyleSheet(
                "color:#5E7A8C; font-size:12px; background:transparent;"
                "line-height:1.5em; padding:8px 0 4px 0;"
            )
            self._recent_container.addWidget(empty)
            try:
                self.btn_clear_recent.setVisible(False)
            except Exception:
                pass
            return

        try:
            self.btn_clear_recent.setVisible(True)
        except Exception:
            pass

        for entry in entries:
            self._recent_container.addWidget(self._build_recent_row(entry))

    def _build_recent_row(self, entry: Dict) -> QWidget:
        row = QFrame()
        row.setObjectName("recentRow")  # ← pin the rule so child QLabels
                                         #   don't inherit the border.
        row.setCursor(Qt.CursorShape.PointingHandCursor)
        row.setFixedHeight(54)
        row.setStyleSheet(
            """
            QFrame#recentRow {
                background: #0F1B27;
                border: 1px solid #162335;
                border-radius: 10px;
            }
            QFrame#recentRow:hover {
                background: #122130;
                border-color: #2A4360;
            }
            """
        )
        h = QHBoxLayout(row)
        h.setContentsMargins(14, 10, 14, 10)
        h.setSpacing(14)

        # Left column: name + path
        left = QVBoxLayout()
        left.setSpacing(2)
        name_lbl = QLabel(entry.get("name", "—"))
        name_lbl.setStyleSheet(
            "color:#E2EAF0; font-size:14px; font-weight:700; background:transparent;"
        )
        path_lbl = QLabel(entry.get("parent_dir", ""))
        path_lbl.setStyleSheet(
            "color:#5E7A8C; font-size:11px; background:transparent;"
        )
        left.addWidget(name_lbl)
        left.addWidget(path_lbl)
        h.addLayout(left, 1)

        # Mid: progress + relative time
        stages_done = int(entry.get("stages_done", 0) or 0)
        stages_total = int(entry.get("stages_total", len(PIPELINE_CORE_STAGE_KEYS)) or 4)
        progress = QLabel(f"{stages_done}/{stages_total} complete")
        if stages_done >= stages_total > 0:
            color = "#7BC9A0"
        elif stages_done > 0:
            color = "#00C9A7"
        else:
            color = "#7090A8"
        progress.setStyleSheet(
            f"color:{color}; font-size:12px; font-weight:700; background:transparent;"
        )
        h.addWidget(progress)

        when = recent_analyses.format_relative(entry.get("last_opened_iso", ""))
        when_lbl = QLabel(when)
        when_lbl.setStyleSheet(
            "color:#7090A8; font-size:12px; background:transparent;"
        )
        when_lbl.setFixedWidth(120)
        when_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        h.addWidget(when_lbl)

        open_lbl = QLabel("Open  →")
        open_lbl.setStyleSheet(
            "color:#2299FF; font-size:11px; font-weight:800;"
            "letter-spacing:1px; background:transparent;"
        )
        open_lbl.setFixedWidth(64)
        open_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        h.addWidget(open_lbl)

        path = entry.get("path", "")
        row.mousePressEvent = lambda _evt, p=path: self.open_recent_requested.emit(p)
        return row

    def _on_clear_recent_clicked(self):
        # No modal confirmation: clearing only edits the cache file —
        # analysis folders themselves are untouched, so a modal would
        # be friction with no upside.
        recent_analyses.clear_recent()
        self.refresh_recent()

    def refresh_recent(self) -> None:
        """Read the recent-analyses JSON from disk and re-render."""
        try:
            entries = recent_analyses.load_recent()
        except Exception:
            entries = []
        self._render_recent(entries)

    # ─────────────────────────────────────────────────────────────────
    # 5 — Secondary chip row
    # ─────────────────────────────────────────────────────────────────

    def _build_secondary_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)

        self.btn_manual = self._build_chip_button(
            "📖", "User Manual",
            "Open the complete CellPolariS user guide.",
            self.manual_requested.emit,
        )
        self.btn_io_shortcut = self._build_chip_button(
            "⚙", "Analysis Setup",
            "Open the analysis setup page directly.",
            lambda: self.navigate_to.emit(PAGE_INDEX_BY_KEY["io"]),
        )
        self.btn_run_shortcut = self._build_chip_button(
            "▶", "Workflow Control",
            "Open the workflow audit / control center.",
            lambda: self.navigate_to.emit(PAGE_INDEX_BY_KEY["run"]),
        )

        row.addWidget(self.btn_manual)
        row.addWidget(self.btn_io_shortcut)
        row.addWidget(self.btn_run_shortcut)
        row.addStretch()
        return row

    def _build_chip_button(self, icon: str, title: str, tooltip: str,
                           handler) -> QWidget:
        chip = QPushButton(f"  {icon}   {title}")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setToolTip(tooltip)
        chip.setFixedHeight(40)
        chip.setMinimumWidth(180)
        chip.setStyleSheet(
            """
            QPushButton {
                background: #0F1B27;
                color: #B5C6D5;
                border: 1px solid #1E3040;
                border-radius: 10px;
                padding: 4px 18px;
                font-size: 12px;
                font-weight: 700;
                text-align: left;
            }
            QPushButton:hover {
                background: #14222F;
                color: #00C9A7;
                border-color: #00C9A7;
            }
            """
        )
        chip.clicked.connect(handler)
        return chip

    def _on_stage_clicked(self, key: str):
        """Kept for backward compatibility with code that wires the
        former flow_strip into this slot."""
        idx = PAGE_INDEX_BY_KEY.get(key)
        if idx is not None:
            self.navigate_to.emit(idx)

    # ─────────────────────────────────────────────────────────────────
    # Public API — unchanged signatures so MainWindow keeps working.
    # ─────────────────────────────────────────────────────────────────

    def update_snapshot(
        self,
        config: AppConfig,
        validation: ValidationState,
        loaded_panels: int,
        total_panels: int,
        pipeline_state: Optional[object] = None,
    ):
        """Refresh the dashboard with the current app state."""
        self._snapshot_config = config
        self._snapshot_state = pipeline_state
        self._render_current_analysis(config, pipeline_state)
        # Recent list is disk-backed, but re-pull so a just-applied
        # analysis shows up immediately.
        self.refresh_recent()

    def _render_current_analysis(
        self,
        config: Optional[AppConfig],
        state: Optional[object],
    ) -> None:
        """Populate (or empty) the 'Continue your work' card."""
        try:
            is_live = bool(config and config.is_live())
        except Exception:
            is_live = False

        # identity_mode_chip is hidden in this version, but we still
        # update its text so any code mirroring its state stays sane.
        try:
            self.identity_mode_chip.setText(
                "LIVE-CELL MODE" if is_live else "FIXED-CELL MODE"
            )
        except Exception:
            pass

        root = (getattr(config, "analysis_root", "") or "").strip() if config else ""
        has_analysis = bool(root) and Path(root).exists()

        if not has_analysis:
            self._current_populated.setVisible(False)
            self._current_empty.setVisible(True)
            return

        self._current_populated.setVisible(True)
        self._current_empty.setVisible(False)

        folder = Path(root)
        self._current_name.setText(folder.name)
        self._current_path.setText(str(folder.parent))

        if state is not None:
            try:
                summary = _state_completion_summary(state)
            except Exception:
                summary = "0 / 4 stages complete"
        else:
            summary = "0 / 4 stages complete"
        self._current_progress.setText(summary)

        self._current_mode.setText(
            "Live-cell mode" if is_live else "Fixed-cell mode"
        )

def _shorten_path(path: str, max_chars: int = 56) -> str:
    """
    Render a long absolute path as ``…/parent/leaf`` style for display.

    Keeps the right side intact (the part the user cares about most) and
    falls back to the unmodified string when it already fits. Returns an
    em-dash placeholder for empty input so the chip never looks broken.
    """
    if not path:
        return "—"
    if len(path) <= max_chars:
        return path
    # Try to break on a path separator to keep the tail readable.
    tail = path[-(max_chars - 1):]
    sep_idx = tail.find(os.sep)
    if sep_idx > 0 and sep_idx < max_chars - 4:
        tail = tail[sep_idx:]
    return "…" + tail


class ShortPathChip(QFrame):
    """
    Compact path row used in the Analysis Summary card.

    Layout: [label]  [shortened path]   [Open]  [Copy]

    * Tooltip on the path is the **full** absolute path so users can hover
      to verify exactly what they're working on.
    * Open uses ``QDesktopServices`` and is disabled when the path is empty
      or doesn't exist on disk.
    * Copy puts the full path on the system clipboard. Disabled when empty.
    * ``set_path()`` is the only public mutator — the card calls it on
      every refresh.
    """

    def __init__(self, label_text: str, accent: str = "#00C9A7"):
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

    # ---- public ----------------------------------------------------------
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
            "Open this folder in the system file browser"
            if on_disk
            else "Folder doesn't exist yet — will be created on Apply"
        )
        self.btn_copy.setEnabled(True)

    def full_path(self) -> str:
        return self._full_path

    # ---- internal --------------------------------------------------------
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


class AnalysisSummaryCard(Card):
    """
    Snapshot of the analysis being set up — analysis name, mode pill, the
    input + workspace paths (each with Open/Copy), and a single-line status.

    The card is driven by ``IOPanel.refresh_summary_card()``; it owns no
    state of its own and re-renders on every refresh.

    Step 8: when constructed with ``embedded=True`` the card drops its own
    framing/title because the outer ``CollapsibleCard`` already provides
    them. All public widgets (``mode_pill``, ``name_lbl``, ``name_hint``,
    ``input_chip``, ``output_chip``, ``status_lbl``) remain unchanged so
    existing tests and ``update_from()`` still work transparently.
    """

    def __init__(self, embedded: bool = False):
        super().__init__()
        self._embedded = embedded
        root = self.layout()
        assert root is not None

        # In embedded mode the parent CollapsibleCard supplies the frame
        # and padding — we shed our own to avoid double borders.
        if embedded:
            self.setStyleSheet(
                "QFrame { background: transparent; border: none; border-radius: 0; }"
            )
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(10)

        # Mode pill — created up-front because both layouts (standalone /
        # embedded) place it, just in different rows.
        self.mode_pill = QLabel("FIXED CELL")
        self.mode_pill.setStyleSheet(
            "color:#00C9A7;background:#00C9A722;"
            "border:1px solid #00C9A755;border-radius:10px;"
            "padding:3px 12px;font-size:11px;font-weight:800;"
            "letter-spacing:1px;"
        )

        # Analysis name (monospace, large) + sub-hint.
        self.name_lbl = QLabel("Analysis_YYMMDD_HHMM")
        self.name_lbl.setStyleSheet(
            "color:#00C9A7;font-size:18px;font-weight:800;"
            "background:transparent;"
            "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
        )
        self.name_hint = QLabel(
            "Folder name regenerates to the current minute when you click Apply."
        )
        self.name_hint.setStyleSheet(
            "color:#5E7A8C;font-size:11px;background:transparent;"
        )
        self.name_hint.setWordWrap(True)

        if not embedded:
            # Standalone header: ANALYSIS SUMMARY title + mode pill on the right.
            head_row = QHBoxLayout()
            head_row.setSpacing(10)
            head_title = QLabel("ANALYSIS SUMMARY")
            head_title.setStyleSheet(
                "color:#E2EAF0;font-size:13px;font-weight:800;"
                "letter-spacing:1px;background:transparent;"
            )
            head_row.addWidget(head_title)
            head_row.addStretch()
            head_row.addWidget(self.mode_pill)
            root.addLayout(head_row)
            root.addWidget(self.name_lbl)
        else:
            # Embedded: combine analysis name + mode pill on a single row;
            # the CollapsibleCard header above already announces the section.
            name_row = QHBoxLayout()
            name_row.setSpacing(10)
            name_row.addWidget(self.name_lbl)
            name_row.addStretch()
            name_row.addWidget(self.mode_pill)
            root.addLayout(name_row)

        root.addWidget(self.name_hint)

        # Thin separator.
        spacer = QFrame()
        spacer.setFrameShape(QFrame.Shape.HLine)
        spacer.setStyleSheet("background:#1A2A3A;max-height:1px;border:none;")
        root.addWidget(spacer)

        # Path chips.
        self.input_chip = ShortPathChip("INPUT")
        self.output_chip = ShortPathChip("WORKSPACE")
        root.addWidget(self.input_chip)
        root.addWidget(self.output_chip)

        # Footer status (mirrors the validation state).
        self.status_lbl = QLabel("Pick an input folder to begin.")
        self.status_lbl.setStyleSheet(
            "color:#8AAABF;font-size:12px;background:transparent;padding-top:4px;"
        )
        self.status_lbl.setWordWrap(True)
        root.addWidget(self.status_lbl)

    # ------------------------------------------------------------------
    def update_from(
        self,
        *,
        analysis_name: str,
        is_live: bool,
        input_path: str,
        workspace_path: str,
        workspace_exists: bool,
        status_text: str,
        status_color: str,
    ) -> None:
        """Single entry point — IOPanel calls this on every refresh."""
        self.name_lbl.setText(analysis_name or "Analysis_YYMMDD_HHMM")

        if is_live:
            self.mode_pill.setText("LIVE CELL")
            self.mode_pill.setStyleSheet(
                "color:#2299FF;background:#2299FF22;"
                "border:1px solid #2299FF55;border-radius:10px;"
                "padding:3px 12px;font-size:11px;font-weight:800;"
                "letter-spacing:1px;"
            )
            self.name_lbl.setStyleSheet(
                "color:#2299FF;font-size:18px;font-weight:800;"
                "background:transparent;"
                "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
            )
        else:
            self.mode_pill.setText("FIXED CELL")
            self.mode_pill.setStyleSheet(
                "color:#00C9A7;background:#00C9A722;"
                "border:1px solid #00C9A755;border-radius:10px;"
                "padding:3px 12px;font-size:11px;font-weight:800;"
                "letter-spacing:1px;"
            )
            self.name_lbl.setStyleSheet(
                "color:#00C9A7;font-size:18px;font-weight:800;"
                "background:transparent;"
                "font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
            )

        self.input_chip.set_path(input_path)
        self.output_chip.set_path(workspace_path, exists_hint=workspace_exists)

        self.status_lbl.setText(status_text)
        self.status_lbl.setStyleSheet(
            f"color:{status_color};font-size:12px;background:transparent;"
            "padding-top:4px;"
        )


# ─────────────────────────────────────────────────────────────────────────
# CollapsibleCard — animated accordion for optional / advanced sections
# ─────────────────────────────────────────────────────────────────────────


class _AccordionHeader(QFrame):
    """Clickable header row for ``CollapsibleCard`` — emits ``clicked`` on LMB."""

    clicked = pyqtSignal()

    def mousePressEvent(self, ev) -> None:  # type: ignore[override]
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)


class CollapsibleCard(QFrame):
    """
    A polished accordion card with a rotating chevron and a height-animated
    body. Use for optional / advanced disclosures so the page opens compact
    and grows on demand.

    Public surface:
      • ``set_expanded(bool)`` / ``toggle()`` / ``is_expanded()``
      • ``set_right_hint(text)`` — updates the muted hint on the right
    """

    def __init__(
        self,
        title: str,
        body: QWidget,
        *,
        right_hint: str = "",
        start_expanded: bool = False,
        accent: str = "#00C9A7",
    ):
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

        # ─── Clickable header ───
        self._header = _AccordionHeader()
        self._header.setObjectName("CollapsibleHeader")
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setStyleSheet(
            """
            QFrame#CollapsibleHeader {
                background: transparent;
                border: none;
                border-top-left-radius: 12px;
                border-top-right-radius: 12px;
            }
            QFrame#CollapsibleHeader:hover {
                background: rgba(0, 201, 167, 0.06);
            }
            """
        )
        hl = QHBoxLayout(self._header)
        hl.setContentsMargins(16, 12, 16, 12)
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

        # ─── Animated body wrapper ───
        self._body_wrap = QFrame()
        self._body_wrap.setStyleSheet("background: transparent; border: none;")
        bw = QVBoxLayout(self._body_wrap)
        bw.setContentsMargins(16, 4, 16, 14)
        bw.setSpacing(10)
        bw.addWidget(body)
        outer.addWidget(self._body_wrap)

        # Animation on the body's maxHeight — smooth disclosure.
        self._anim = QPropertyAnimation(self._body_wrap, b"maximumHeight", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        # Initial cap.
        self._body_wrap.setMaximumHeight(16777215 if start_expanded else 0)

    # ---- public ----------------------------------------------------------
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
            # Measure the true natural height by temporarily lifting the cap.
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
        # When fully open, release the cap so the body resizes naturally
        # (wrapped text, font scaling, child-driven growth, etc.).
        if self._expanded:
            self._body_wrap.setMaximumHeight(16777215)


# ─────────────────────────────────────────────────────────
# Analysis Setup panel (was: I / O Configuration)
# ─────────────────────────────────────────────────────────


class IOPanel(QWidget):
    """
    Analysis Setup page — step-8 redesign.

    Layout:
      • Sticky action bar (top): live status pill · Validate · Apply & Continue.
        Lives outside the scroll area so the primary path is never lost.
      • Scrollable form below:
          – Access Folder (optional)  — collapsible disclosure of the
            analysis name + input/workspace paths + status.
          – Step 1  · Analysis Mode    (Fixed / Live)
          – Step 2  · Input            (folder + filter + grayscale)
          – Step 3  · Output           (Auto / Custom)
          – Live Cell · Time Series    (only when Live is selected)
          – Output Summary · Standard Format (tree preview)
    """

    mode_changed = pyqtSignal(bool)
    config_changed = pyqtSignal(object)
    validation_changed = pyqtSignal(object)
    apply_requested = pyqtSignal(object)
    advance_requested = pyqtSignal()  # emitted after Apply succeeds

    def __init__(self, console: ConsoleWidget):
        super().__init__()
        self.console = console
        self._suspend_form_events = False
        self._last_validation = ValidationState()
        self._pending_analysis_name = make_analysis_folder_name()
        self.setStyleSheet("background: transparent;")

        # ─────────── Outer layout (sticky bar + scroll area) ───────────
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sticky action bar — creates self.status_pill, btn_validate, btn_apply.
        outer.addWidget(self._build_sticky_action_bar())

        # Hidden title widget — the visible page title is supplied by the app
        # shell breadcrumb; this preserves backwards compatibility with tests
        # that look for an "Analysis Setup" QLabel anywhere in the panel.
        self._hidden_title = QLabel("Analysis Setup")
        self._hidden_title.setVisible(False)
        outer.addWidget(self._hidden_title)

        # Scrollable content.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(34, 22, 34, 28)
        lay.setSpacing(16)

        # ─────────── Access Folder (optional) — collapsible ───────────
        # AnalysisSummaryCard is kept (tests rely on it) and rendered in
        # embedded mode so the outer CollapsibleCard owns the framing.
        self.summary_card = AnalysisSummaryCard(embedded=True)
        self.access_folder_section = CollapsibleCard(
            title="ACCESS FOLDER (optional)",
            body=self.summary_card,
            right_hint="Show / hide analysis name & resolved paths",
            start_expanded=False,
        )
        lay.addWidget(self.access_folder_section)

        # ─────────── Step 1 — Analysis Mode ───────────
        lay.addWidget(self._build_mode_card())

        # ─────────── Step 2 — Input ───────────
        lay.addWidget(self._build_input_card())

        # ─────────── Step 3 — Output ───────────
        lay.addWidget(self._build_output_card())

        # ─────────── Live time-series (inline, mode-gated) ───────────
        self.live_card = Card()
        self.live_card.layout().addWidget(self._step_section(
            "Live Cell — Time Series", "Required for live-cell mode"
        ))
        tp_row = QHBoxLayout()
        tp_row.addWidget(FieldLabel("Time Interval (min):"))
        self.spin_interval = QDoubleSpinBox()
        self.spin_interval.setRange(0.1, 9999.0)
        self.spin_interval.setValue(5.0)
        self.spin_interval.setFixedWidth(100)
        tp_row.addWidget(self.spin_interval)
        tp_row.addSpacing(20)
        tp_row.addWidget(FieldLabel("Total Timepoints:"))
        self.spin_timepoints = QSpinBox()
        self.spin_timepoints.setRange(1, 9999)
        self.spin_timepoints.setValue(20)
        self.spin_timepoints.setFixedWidth(100)
        tp_row.addWidget(self.spin_timepoints)
        tp_row.addStretch()
        self.live_card.layout().addLayout(tp_row)
        self.live_card.setVisible(False)
        lay.addWidget(self.live_card)

        # ─────────── Output Summary (Standard Format tree) ───────────
        lay.addWidget(self._build_summary_card())

        lay.addStretch()
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        self._connect_form_signals()
        self._on_mode_change(True, log_change=False)
        self._on_output_mode_change(emit=False)
        self._refresh_summary()
        self._refresh_row_badges(self.current_config())

    # ════════════════ builders ════════════════

    def _build_sticky_action_bar(self) -> QWidget:
        """
        Pinned at the top of the page — Validate + Apply & Continue stay
        visible regardless of scroll position. A live status pill on the
        left mirrors the same state as the bottom validation footer.
        """
        bar = QFrame()
        bar.setObjectName("StickyActionBar")
        bar.setStyleSheet(
            """
            QFrame#StickyActionBar {
                background: #0E1721;
                border: none;
                border-bottom: 1px solid #1A2A3A;
            }
            """
        )
        h = QHBoxLayout(bar)
        h.setContentsMargins(34, 14, 34, 14)
        h.setSpacing(12)

        self.status_pill = StatusBadge("Pick an input folder to begin", "#8AAABF")
        h.addWidget(self.status_pill)
        h.addStretch()

        self.btn_validate = SecondaryButton("Validate", "✓")
        self.btn_validate.setToolTip(
            "Quick pre-flight check. Apply & Continue runs the same checks "
            "automatically before creating the workspace."
        )
        self.btn_validate.clicked.connect(self.validate_current_config)
        h.addWidget(self.btn_validate)

        self.btn_apply = PrimaryButton("Apply & Continue", "→")
        self.btn_apply.setToolTip(
            "Create the standard Analysis_YYMMDD_HHMM workspace and "
            "advance to File Organization."
        )
        self.btn_apply.clicked.connect(self._request_apply)
        h.addWidget(self.btn_apply)
        return bar

    def _step_section(self, title: str, hint: str) -> QWidget:
        wrap = QWidget()
        wrap.setStyleSheet("background: transparent;")
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, 0, 0, 4)
        v.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet(
            "color:#E2EAF0;font-size:13px;font-weight:800;letter-spacing:1px;background:transparent;"
        )
        h = QLabel(hint)
        h.setStyleSheet("color:#5E7A8C;font-size:11px;background:transparent;")
        h.setWordWrap(True)
        v.addWidget(t)
        v.addWidget(h)
        return wrap

    def _build_mode_card(self) -> QWidget:
        card = Card()
        card.layout().addWidget(self._step_section(
            "Step 1 · Analysis Mode",
            "Controls every downstream tab. Switch any time — outputs stay consistent.",
        ))

        mode_row = QHBoxLayout()
        self.mode_toggle = ToggleButton("Fixed Cell", "Live Cell")
        self.mode_toggle.toggled_state.connect(self._on_mode_change)
        self.mode_info = QLabel("Mode: Fixed Cell  —  Single-timepoint fluorescence imaging")
        self.mode_info.setStyleSheet("color: #00C9A7; font-size: 12px; background: transparent;")
        mode_row.addWidget(self.mode_toggle)
        mode_row.addSpacing(20)
        mode_row.addWidget(self.mode_info)
        mode_row.addStretch()
        card.layout().addLayout(mode_row)

        # Fixed-cell callout
        self._fixed_info = QFrame()
        self._fixed_info.setStyleSheet(
            "QFrame{background:#0A1E10;border:1px solid #00C9A733;border-radius:8px;padding:4px;}"
        )
        fi_lay = QHBoxLayout(self._fixed_info)
        fi_lay.setContentsMargins(12, 8, 12, 8)
        fi_icon = QLabel("🔬")
        fi_icon.setStyleSheet("font-size:18px;background:transparent;")
        fi_text = QLabel(
            "<b style='color:#00C9A7;'>Fixed Cell workflow:</b> "
            "<span style='color:#8AAABF;'>File Organization → Segmentation → Morphology Correction "
            "(optional) → Polarity → Visualization → Clustering</span>"
        )
        fi_text.setWordWrap(True)
        fi_text.setStyleSheet("background:transparent;font-size:12px;")
        fi_lay.addWidget(fi_icon, 0, Qt.AlignmentFlag.AlignTop)
        fi_lay.addWidget(fi_text, 1)
        card.layout().addWidget(self._fixed_info)

        # Live-cell callout
        self._live_info = QFrame()
        self._live_info.setStyleSheet(
            "QFrame{background:#0A1530;border:1px solid #2299FF33;border-radius:8px;padding:4px;}"
        )
        li_lay = QHBoxLayout(self._live_info)
        li_lay.setContentsMargins(12, 8, 12, 8)
        li_icon = QLabel("🎥")
        li_icon.setStyleSheet("font-size:18px;background:transparent;")
        li_text = QLabel(
            "<b style='color:#2299FF;'>Live Cell workflow:</b> "
            "<span style='color:#8AAABF;'>File Organization → Segmentation (time-lapse) → "
            "Polarity (Step 1–3 + hemisphere) → Visualization → Clustering</span>"
        )
        li_text.setWordWrap(True)
        li_text.setStyleSheet("background:transparent;font-size:12px;")
        li_lay.addWidget(li_icon, 0, Qt.AlignmentFlag.AlignTop)
        li_lay.addWidget(li_text, 1)
        card.layout().addWidget(self._live_info)
        self._live_info.setVisible(False)
        return card

    def _build_input_card(self) -> QWidget:
        card = Card()
        card.layout().addWidget(self._step_section(
            "Step 2 · Input",
            "Single folder of raw or already-organized TIFF images. Filter is optional.",
        ))
        self.row_data = PathRow("Image Folder", "/path/to/images/")
        self.row_data.btn.clicked.connect(lambda: self._browse_dir(self.row_data.entry))
        card.layout().addWidget(self.row_data)

        filter_row = QHBoxLayout()
        filter_row.addWidget(FieldLabel("File Filter (optional):"))
        self.entry_filter = QLineEdit()
        self.entry_filter.setPlaceholderText("e.g. .tif, experiment1, C1")
        self.entry_filter.setFixedWidth(260)
        filter_row.addWidget(self.entry_filter)
        filter_row.addSpacing(20)
        self.chk_single = QCheckBox("Single-channel / grayscale image")
        filter_row.addWidget(self.chk_single)
        filter_row.addStretch()
        card.layout().addLayout(filter_row)
        return card

    def _build_output_card(self) -> QWidget:
        """
        Output is automatic by default. Advanced is collapsed and reveals a
        custom analysis-root field.
        """
        card = Card()
        card.layout().addWidget(self._step_section(
            "Step 3 · Output",
            "Standard format — auto-organized, fully reproducible. Advanced lets you override the location.",
        ))

        # Auto / Custom radio chooser
        chooser_row = QHBoxLayout()
        chooser_row.setSpacing(10)
        self._mode_btn_group = QButtonGroup(self)
        self.btn_auto = self._make_choice_chip(
            "🟢 Auto", "Inside input folder · Recommended", "#00C9A7", checked=True
        )
        self.btn_custom = self._make_choice_chip(
            "⚙ Custom", "Pick a different parent folder", "#8AAABF", checked=False
        )
        self._mode_btn_group.addButton(self.btn_auto, 0)
        self._mode_btn_group.addButton(self.btn_custom, 1)
        self._mode_btn_group.idClicked.connect(lambda _i: self._on_output_mode_change(emit=True))
        chooser_row.addWidget(self.btn_auto)
        chooser_row.addWidget(self.btn_custom)
        chooser_row.addStretch()
        card.layout().addLayout(chooser_row)

        # Auto explanation
        self._auto_blurb = QLabel(
            "A new <b>Analysis_YYMMDD_HHMM/</b> workspace will be created inside your input folder, "
            "with the standard 5-folder structure populated automatically as each tab runs."
        )
        self._auto_blurb.setWordWrap(True)
        self._auto_blurb.setStyleSheet(
            "color:#8AAABF;font-size:12px;background:transparent;padding:6px 2px;"
        )
        card.layout().addWidget(self._auto_blurb)

        # Advanced row — custom analysis root (hidden when Auto)
        self._advanced_box = QFrame()
        self._advanced_box.setStyleSheet(
            "QFrame{background:#0A1018;border:1px solid #1A2A3A;border-radius:8px;}"
        )
        adv_lay = QVBoxLayout(self._advanced_box)
        adv_lay.setContentsMargins(14, 12, 14, 12)
        adv_lay.setSpacing(8)

        adv_hint = QLabel(
            "<b>Custom analysis root</b> — CellPolariS will create the "
            "standard <code>Analysis_YYMMDD_HHMM/</code> workspace inside this folder instead."
        )
        adv_hint.setWordWrap(True)
        adv_hint.setStyleSheet("color:#B5C6D5;font-size:12px;background:transparent;")
        adv_lay.addWidget(adv_hint)

        self.row_custom_root = PathRow("Analysis Root", "/path/to/custom/output/")
        self.row_custom_root.btn.clicked.connect(
            lambda: self._browse_dir(self.row_custom_root.entry)
        )
        adv_lay.addWidget(self.row_custom_root)
        self._advanced_box.setVisible(False)
        card.layout().addWidget(self._advanced_box)

        return card

    def _make_choice_chip(self, title: str, subtitle: str, color: str, checked: bool) -> QPushButton:
        btn = QPushButton()
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(54)
        btn.setMinimumWidth(280)
        btn.setText(f"{title}\n{subtitle}")
        btn.setStyleSheet(
            f"""
            QPushButton {{
                background: #0F1B27;
                color: #B5C6D5;
                border: 1px solid #1E3040;
                border-radius: 10px;
                padding: 8px 16px;
                font-size: 12px;
                font-weight: 700;
                text-align: left;
            }}
            QPushButton:checked {{
                background: {color}22;
                color: {color};
                border-color: {color};
            }}
            QPushButton:hover {{
                border-color: {color};
            }}
            """
        )
        return btn

    def _build_summary_card(self) -> QWidget:
        card = Card()
        card.layout().addWidget(self._step_section(
            "Output Summary · Standard Format",
            "This is exactly what will be created on disk. Every tab reads/writes here.",
        ))

        # Summary "metadata" line
        self.summary_meta = QLabel()
        self.summary_meta.setWordWrap(True)
        self.summary_meta.setStyleSheet(
            "color:#D5E0EA;font-size:12px;background:transparent;"
        )
        card.layout().addWidget(self.summary_meta)

        # Tree-style preview
        self.tree_view = QTextEdit()
        self.tree_view.setReadOnly(True)
        self.tree_view.setMinimumHeight(200)
        self.tree_view.setStyleSheet(
            "QTextEdit{"
            "background:#080D14;border:1px solid #1A2A3A;border-radius:8px;"
            "color:#B6CBD9;font-family:'Cascadia Code','Consolas','SF Mono',monospace;"
            "font-size:12px;padding:10px;"
            "}"
        )
        card.layout().addWidget(self.tree_view)

        # Validation footer
        self.summary_validation = QLabel()
        self.summary_validation.setWordWrap(True)
        self.summary_validation.setStyleSheet(
            "color:#D5E0EA;font-size:12px;background:transparent;margin-top:6px;"
        )
        card.layout().addWidget(self.summary_validation)
        return card

    # ════════════════ wiring ════════════════

    def _connect_form_signals(self):
        for widget in [
            self.row_data.entry,
            self.entry_filter,
            self.row_custom_root.entry,
        ]:
            widget.textChanged.connect(self._on_form_changed)
        self.chk_single.stateChanged.connect(self._on_form_changed)
        self.spin_interval.valueChanged.connect(self._on_form_changed)
        self.spin_timepoints.valueChanged.connect(self._on_form_changed)

        # Theme v2: red/green field state for path entries (#11).
        # The validator decorates the QLineEdit border based on whether the
        # path exists — no other behaviour change.
        try:
            import field_validator as _fv
            _fv.attach_path_validator(
                self.row_data.entry, kind="dir", required=True,
            )
            _fv.attach_path_validator(
                self.row_custom_root.entry, kind="dir", required=False,
            )
        except ImportError:
            pass

    def _browse_dir(self, entry: QLineEdit):
        path = QFileDialog.getExistingDirectory(self, "Select Directory")
        if path:
            entry.setText(path)

    def _on_mode_change(self, is_fixed: bool, log_change: bool = True):
        if is_fixed:
            self.mode_info.setText("Mode: Fixed Cell  —  Single-timepoint fluorescence imaging")
            self.mode_info.setStyleSheet("color: #00C9A7; font-size: 12px; background: transparent;")
            self.live_card.setVisible(False)
            if hasattr(self, "_fixed_info"):
                self._fixed_info.setVisible(True)
            if hasattr(self, "_live_info"):
                self._live_info.setVisible(False)
        else:
            self.mode_info.setText("Mode: Live Cell  —  Time-lapse / multi-frame imaging")
            self.mode_info.setStyleSheet("color: #2299FF; font-size: 12px; background: transparent;")
            self.live_card.setVisible(True)
            if hasattr(self, "_fixed_info"):
                self._fixed_info.setVisible(False)
            if hasattr(self, "_live_info"):
                self._live_info.setVisible(True)
        if not self._suspend_form_events:
            self._refresh_summary()
            self._refresh_row_badges(self.current_config())
            self.mode_changed.emit(is_fixed)
            self.config_changed.emit(self.current_config())
            if log_change:
                self.console.log(
                    f"Analysis mode set to {'Fixed Cell' if is_fixed else 'Live Cell'}. "
                    f"This change propagates automatically to all downstream tabs.",
                    "#00C9A7" if is_fixed else "#2299FF",
                )

    def _on_output_mode_change(self, emit: bool = True):
        is_custom = self.btn_custom.isChecked()
        self._advanced_box.setVisible(is_custom)
        if is_custom:
            self._auto_blurb.setText(
                "Custom mode — the standard <b>Analysis_YYMMDD_HHMM/</b> workspace "
                "will be created inside the folder you choose below."
            )
        else:
            self._auto_blurb.setText(
                "A new <b>Analysis_YYMMDD_HHMM/</b> workspace will be created inside your input folder, "
                "with the standard 5-folder structure populated automatically as each tab runs."
            )
        if emit and not self._suspend_form_events:
            self._refresh_summary()
            self._refresh_row_badges(self.current_config())
            self.config_changed.emit(self.current_config())

    def _on_form_changed(self, *_args):
        if self._suspend_form_events:
            return
        cfg = self.current_config()
        self._refresh_summary()
        self._refresh_row_badges(cfg)
        self.config_changed.emit(cfg)

    # ════════════════ config get/set ════════════════

    def current_config(self) -> AppConfig:
        is_custom = self.btn_custom.isChecked()
        custom_root = self.row_custom_root.entry.text().strip() if is_custom else ""
        layout = self._compute_planned_layout(
            data_folder=self.row_data.entry.text().strip(),
            output_mode="custom" if is_custom else "auto",
            custom_root=custom_root,
        )
        return AppConfig(
            analysis_mode="fixed" if self.mode_toggle.is_fixed() else "live",
            data_folder=self.row_data.entry.text().strip(),
            file_filter=self.entry_filter.text().strip(),
            single_channel=self.chk_single.isChecked(),
            save_images_to=layout.get("renamed", ""),
            save_data_to=layout.get("measurements", ""),
            save_segmentation_to=layout.get("segmentation", ""),
            save_morphology_to=layout.get("circular", ""),
            time_interval_min=float(self.spin_interval.value()),
            total_timepoints=int(self.spin_timepoints.value()),
            output_mode="custom" if is_custom else "auto",
            custom_analysis_root=custom_root,
            analysis_root=layout.get("analysis_root", ""),
        )

    def set_config(self, config: AppConfig):
        self._suspend_form_events = True
        try:
            self.mode_toggle.set_fixed_state(config.is_fixed())
            self.row_data.entry.setText(config.data_folder)
            self.entry_filter.setText(config.file_filter)
            self.chk_single.setChecked(config.single_channel)
            is_custom = (config.output_mode or "auto").lower() == "custom"
            self.btn_auto.setChecked(not is_custom)
            self.btn_custom.setChecked(is_custom)
            self.row_custom_root.entry.setText(config.custom_analysis_root)
            self.spin_interval.setValue(float(config.time_interval_min or 5.0))
            self.spin_timepoints.setValue(max(1, int(config.total_timepoints or 20)))
            if config.analysis_root:
                # Extract the analysis name to keep summary stable.
                name = Path(config.analysis_root).name
                if ANALYSIS_FOLDER_PATTERN.match(name):
                    self._pending_analysis_name = name
        finally:
            self._suspend_form_events = False
        self._on_mode_change(config.is_fixed(), log_change=False)
        self._on_output_mode_change(emit=False)
        self._refresh_summary()
        self._refresh_row_badges(config)
        self.config_changed.emit(config)

    # ════════════════ standard-format helpers ════════════════

    def _resolved_analysis_parent(
        self,
        data_folder: str,
        output_mode: str,
        custom_root: str,
    ) -> str:
        """Return the parent folder that will hold the Analysis_YYMMDD_HHMM workspace."""
        if (output_mode or "auto").lower() == "custom":
            return custom_root or ""
        return data_folder or ""

    def _compute_planned_layout(
        self,
        data_folder: str,
        output_mode: str,
        custom_root: str,
    ) -> Dict[str, str]:
        parent = self._resolved_analysis_parent(data_folder, output_mode, custom_root)
        if not parent:
            return {key: "" for key, *_ in STANDARD_LAYOUT_ENTRIES} | {
                "analysis_root": "",
                "masks": "", "cells": "", "verification": "",
            }
        analysis_root = str(Path(parent) / self._pending_analysis_name)
        return compute_standard_layout(analysis_root)

    def refresh_pending_name(self) -> None:
        """Reset the pending Analysis_YYMMDD_HHMM name to right now (used on Apply)."""
        self._pending_analysis_name = make_analysis_folder_name()
        self._refresh_summary()

    def _refresh_row_badges(self, config: AppConfig):
        self._set_row_state(self.row_data, config.data_folder, must_exist=True)
        if (config.output_mode or "auto").lower() == "custom":
            self._set_row_state(self.row_custom_root, config.custom_analysis_root, must_exist=False)

    def _set_row_state(self, row: PathRow, path: str, must_exist: bool):
        path = (path or "").strip()
        if not path:
            row.set_state("Pending", "#607080")
            return
        if os.path.isdir(path):
            row.set_state("Exists", "#00C9A7")
            return
        if must_exist:
            row.set_state("Missing", "#FF6B6B")
        else:
            row.set_state("Creatable", "#2299FF")

    # ════════════════ summary rendering ════════════════

    def _refresh_summary(self):
        cfg = self.current_config()
        parent = self._resolved_analysis_parent(
            cfg.data_folder, cfg.output_mode, cfg.custom_analysis_root
        )
        analysis_root = cfg.analysis_root
        is_live = cfg.is_live()

        # Metadata line.
        meta_parts = [
            f"<b>Mode:</b> <span style='color:{'#2299FF' if is_live else '#00C9A7'}'>"
            f"{'Live Cell' if is_live else 'Fixed Cell'}</span>",
            f"<b>Input:</b> <code>{html.escape(_display_path(cfg.data_folder) or '— not set —')}</code>",
            f"<b>Output mode:</b> {'Auto' if cfg.is_auto_output() else 'Custom'}",
        ]
        if cfg.file_filter:
            meta_parts.append(f"<b>Filter:</b> {html.escape(cfg.file_filter)}")
        self.summary_meta.setText("  ·  ".join(meta_parts))

        # Tree preview.
        if not parent:
            tree = (
                "  ⨯  Pick an input folder above to preview the standard layout.\n\n"
                "     Standard format (created automatically once Apply is clicked):\n"
                "     └── Analysis_YYMMDD_HHMM/\n"
                "          ├── 01_Renamed_Images/\n"
                "          ├── 02_Segmentation/\n"
                "          │     ├── masks/\n"
                "          │     ├── cells/\n"
                "          │     └── verification_cells/\n"
                "          ├── 03_Circular_Transform/\n"
                "          ├── 04_Measurements/\n"
                "          └── 05_Visualization/"
            )
        else:
            tree = self._render_layout_tree(
                parent_folder=parent,
                analysis_name=Path(analysis_root).name if analysis_root else self._pending_analysis_name,
            )
        self.tree_view.setPlainText(tree)

        # Validation footer.
        if self._last_validation.summary and self._last_validation.summary != "Setup not validated":
            color = self._last_validation.color
            self.summary_validation.setText(
                f"<b>Status:</b> <span style='color:{color}'>{html.escape(self._last_validation.summary)}</span>"
            )
        else:
            self.summary_validation.setText("<b>Status:</b> Click Validate or Apply & Continue when ready.")

        # Keep the embedded summary card + the sticky status pill in sync.
        self._refresh_summary_card(cfg, parent, analysis_root, is_live)

    def _refresh_summary_card(
        self,
        cfg: "AppConfig",
        parent: str,
        analysis_root: str,
        is_live: bool,
    ) -> None:
        """
        Drive both the embedded Analysis Summary card AND the sticky-bar
        status pill from a single source of truth (the same config snapshot
        used by ``_refresh_summary``).
        """
        if not hasattr(self, "summary_card"):
            return  # defensive — should never happen post-init

        # Resolve the analysis name to display.
        if analysis_root:
            name = Path(analysis_root).name
        elif parent:
            name = self._pending_analysis_name
        else:
            name = self._pending_analysis_name

        # Resolve the workspace path.
        if parent:
            workspace = analysis_root or str(Path(parent) / self._pending_analysis_name)
        else:
            workspace = ""
        workspace_exists = bool(workspace) and os.path.isdir(workspace)

        # Status text — friendly, mirrors validation when run.
        if not cfg.data_folder:
            status_text = "Pick an input folder to begin."
            status_color = "#8AAABF"
            pill_text, pill_color = "Pick an input folder to begin", "#8AAABF"
        elif (
            self._last_validation.summary
            and self._last_validation.summary != "Setup not validated"
        ):
            status_text = self._last_validation.summary
            status_color = self._last_validation.color
            pill_text, pill_color = self._last_validation.summary, self._last_validation.color
        elif not os.path.isdir(cfg.data_folder):
            status_text = "Input folder doesn't exist yet — fix the path above."
            status_color = "#FF6B6B"
            pill_text, pill_color = "Input folder missing", "#FF6B6B"
        else:
            status_text = (
                "Looks good. Click Apply & Continue to create the workspace "
                "and move to File Organization."
            )
            status_color = "#00C9A7"
            pill_text, pill_color = "Ready · click Apply to continue", "#00C9A7"

        self.summary_card.update_from(
            analysis_name=name,
            is_live=is_live,
            input_path=cfg.data_folder,
            workspace_path=workspace,
            workspace_exists=workspace_exists,
            status_text=status_text,
            status_color=status_color,
        )

        if hasattr(self, "status_pill"):
            self.status_pill.set_status(pill_text, pill_color)

    @staticmethod
    def _render_layout_tree(parent_folder: str, analysis_name: str) -> str:
        parent_disp = parent_folder if len(parent_folder) <= 70 else "…" + parent_folder[-69:]
        lines = [
            f"{parent_disp}/",
            f"└── {analysis_name}/",
            f"     ├── 01_Renamed_Images/         ← File Organization output",
            f"     ├── 02_Segmentation/           ← Segmentation pipeline",
            f"     │     ├── masks/                 (segmentation masks)",
            f"     │     ├── cells/                 (cropped single cells)",
            f"     │     └── verification_cells/    (QC overlays)",
            f"     ├── 03_Circular_Transform/     ← Morphology Correction",
            f"     ├── 04_Measurements/           ← Polarity CSV exports",
            f"     └── 05_Visualization/          ← Density / cluster figures",
        ]
        return "\n".join(lines)

    # ════════════════ validation ════════════════

    def _validate_config(self, config: AppConfig) -> ValidationState:
        errors: List[str] = []
        warnings: List[str] = []

        if not config.data_folder:
            errors.append("Image Folder is empty — pick a folder of microscopy images first.")
        elif not os.path.isdir(config.data_folder):
            errors.append("Image Folder does not exist.")

        if (config.output_mode or "auto").lower() == "custom":
            if not config.custom_analysis_root:
                errors.append("Custom mode is selected but no analysis root is set.")
            elif not os.path.isdir(config.custom_analysis_root):
                warnings.append("Custom analysis root does not exist yet — it will be created.")

        if config.is_live() and config.total_timepoints < 2:
            warnings.append("Live-cell mode is enabled with fewer than 2 timepoints.")

        if errors:
            return ValidationState(
                ok=False, summary="Validation failed", color="#FF6B6B",
                errors=errors, warnings=warnings,
            )
        if warnings:
            return ValidationState(
                ok=True, summary="Validated with warnings", color="#F0A500",
                warnings=warnings,
            )
        return ValidationState(ok=True, summary="Validated — ready to apply", color="#00C9A7")

    def validate_current_config(self, quiet: bool = False) -> ValidationState:
        cfg = self.current_config()
        state = self._validate_config(cfg)
        self._last_validation = state
        self._refresh_summary()
        self.validation_changed.emit(state)

        if quiet:
            return state

        for msg in state.errors:
            self.console.log(f"⚠ {msg}", "#FF6B6B")
        for msg in state.warnings:
            self.console.log(f"• {msg}", "#F0A500")

        if state.ok and not state.warnings:
            self.console.log("✓ Analysis setup validated — ready to apply.", "#00C9A7")
        elif state.ok:
            self.console.log("Analysis setup validated with warnings.", "#F0A500")

        self.console.set_status(state.summary, state.color)
        return state

    def _request_apply(self):
        # Refresh the analysis name to "now" right before applying so the
        # user sees the actual folder that will be created.
        self.refresh_pending_name()
        cfg = self.current_config()
        state = self._validate_config(cfg)
        self._last_validation = state
        self.validation_changed.emit(state)
        if not state.ok:
            for msg in state.errors:
                self.console.log(f"⚠ {msg}", "#FF6B6B")
            self.console.set_status("Cannot apply — fix the errors above.", "#FF6B6B")
            self._refresh_summary()
            return
        self.apply_requested.emit(cfg)
        self.advance_requested.emit()
        self.console.log(
            f"Applied analysis setup. Standard workspace: {cfg.analysis_root}",
            "#00C9A7",
        )



# ─────────────────────────────────────────────────────────
# Fallback / unavailable panel
# ─────────────────────────────────────────────────────────

class UnavailablePanel(QWidget):
    def __init__(self, title: str, error_title: str, details: str, file_hint: str = ""):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 30, 30, 30)
        lay.setSpacing(20)

        lay.addWidget(TitleLabel(title, 20))
        lay.addWidget(
            SubtitleLabel(
                "This page could not be loaded. The main application shell stays available so the rest of the workflow can still open."
            )
        )

        err_card = Card()
        err_card.layout().addWidget(SectionLabel("Load Error"))
        err = QLabel(error_title)
        err.setWordWrap(True)
        err.setStyleSheet("color:#FF8E8E;font-size:13px;font-weight:700;background:transparent;")
        err_card.layout().addWidget(err)
        if file_hint:
            hint = QLabel(f"Resolved file: {file_hint}")
            hint.setWordWrap(True)
            hint.setStyleSheet("color:#8AAABF;font-size:11px;background:transparent;")
            err_card.layout().addWidget(hint)
        trace = QTextEdit()
        trace.setReadOnly(True)
        trace.setPlainText(details)
        trace.setMinimumHeight(240)
        err_card.layout().addWidget(trace)
        lay.addWidget(err_card)
        lay.addStretch()


# ─────────────────────────────────────────────────────────
# Workflow control center
# ─────────────────────────────────────────────────────────

class StageRow(Card):
    open_requested = pyqtSignal(int)
    run_requested = pyqtSignal(str)

    def __init__(self, page_index: int, page: PageDefinition):
        super().__init__()
        self.page_index = page_index
        self.page = page
        row = QHBoxLayout()
        row.setSpacing(12)

        icon = QLabel(page.icon)
        icon.setFixedWidth(28)
        icon.setStyleSheet("font-size:20px;background:transparent;")
        row.addWidget(icon)

        text_col = QVBoxLayout()
        title = QLabel(page.title)
        title.setStyleSheet("color:#E2EAF0;font-size:14px;font-weight:700;background:transparent;")
        desc = QLabel(page.hint)
        desc.setWordWrap(True)
        desc.setStyleSheet("color:#6D8399;font-size:11px;background:transparent;")
        text_col.addWidget(title)
        text_col.addWidget(desc)
        row.addLayout(text_col, 1)

        self.badge = StatusBadge("Pending", "#607080")
        row.addWidget(self.badge)

        self.btn_open = SecondaryButton("Open")
        self.btn_open.setMinimumWidth(92)
        self.btn_open.clicked.connect(lambda: self.open_requested.emit(self.page_index))
        row.addWidget(self.btn_open)

        self.btn_run = PrimaryButton("Run Stage")
        self.btn_run.setMinimumWidth(118)
        self.btn_run.clicked.connect(lambda: self.run_requested.emit(self.page.key))
        if page.run_method is None:
            self.btn_run.hide()
        row.addWidget(self.btn_run)

        self.layout().addLayout(row)

    def set_stage_state(self, text: str, color: str, available: bool, runnable: bool):
        self.badge.set_status(text, color)
        self.btn_open.setEnabled(available)
        if self.page.run_method is not None:
            self.btn_run.setEnabled(available and runnable)


class RunPanel(QWidget):
    open_page_requested = pyqtSignal(int)
    run_stage_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        self._stage_rows: Dict[str, StageRow] = {}

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(30, 30, 30, 30)
        lay.setSpacing(20)

        lay.addWidget(TitleLabel("Workflow Control Center", 20))
        lay.addWidget(
            SubtitleLabel(
                "Use this page to validate readiness, jump to the right stage, and trigger stage-level "
                "actions through each panel's own validation logic."
            )
        )

        summary = Card()
        summary.layout().addWidget(SectionLabel("Session Readiness"))
        self.lbl_mode = QLabel()
        self.lbl_mode.setWordWrap(True)
        self.lbl_io = QLabel()
        self.lbl_io.setWordWrap(True)
        self.lbl_panels = QLabel()
        self.lbl_panels.setWordWrap(True)
        self.lbl_note = QLabel()
        self.lbl_note.setWordWrap(True)
        for lbl in [self.lbl_mode, self.lbl_io, self.lbl_panels, self.lbl_note]:
            lbl.setStyleSheet("color:#D5E0EA;font-size:12px;background:transparent;")
            summary.layout().addWidget(lbl)
        lay.addWidget(summary)

        self._stage_tabs = QTabWidget()
        self._stage_tabs.setStyleSheet(
            "QTabWidget::pane { border: 1px solid #1E3040; border-radius: 10px; background: #131E2A; }"
            "QTabBar::tab { background: #101824; color: #607080; padding: 8px 16px; border-top-left-radius: 7px; border-top-right-radius: 7px; font-size: 11px; font-weight: 700; margin-right: 2px; }"
            "QTabBar::tab:selected { background: #131E2A; color: #00C9A7; border-bottom: 2px solid #00C9A7; }"
            "QTabBar::tab:hover { color: #7ECFA0; }"
        )

        stages_tab = QWidget()
        stages_lay = QVBoxLayout(stages_tab)
        stages_lay.setContentsMargins(14, 14, 14, 14)
        stages_lay.setSpacing(10)
        for idx, page in enumerate(PAGE_DEFINITIONS):
            if page.key in {"home", "io", "run"}:
                continue
            row = StageRow(idx, page)
            row.open_requested.connect(self.open_page_requested.emit)
            row.run_requested.connect(self.run_stage_requested.emit)
            self._stage_rows[page.key] = row
            stages_lay.addWidget(row)
        stages_lay.addStretch()
        self._stage_tabs.addTab(stages_tab, "Stage Actions")

        audit_tab = QWidget()
        audit_lay = QVBoxLayout(audit_tab)
        audit_lay.setContentsMargins(14, 14, 14, 14)
        audit_lay.setSpacing(10)
        audit_hint = QLabel(
            "Read-only workflow audit. These are the exact input and output folders currently held in PipelineContext.state for each stage."
        )
        audit_hint.setWordWrap(True)
        audit_hint.setStyleSheet("color:#7A91A6;font-size:12px;background:transparent;")
        self.audit_text = QTextEdit()
        self.audit_text.setReadOnly(True)
        self.audit_text.setStyleSheet(
            "background:#0A1018;border:1px solid #1E3040;border-radius:8px;padding:10px;"
            "color:#DDE7EF;font-family:'Cascadia Code','Consolas',monospace;font-size:11px;"
        )
        audit_lay.addWidget(audit_hint)
        audit_lay.addWidget(self.audit_text)
        self._stage_tabs.addTab(audit_tab, "Workflow Audit")

        lay.addWidget(self._stage_tabs)
        lay.addStretch()

        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _compute_row_status(
        self,
        stage_key: str,
        validation: ValidationState,
        pipeline_state: Optional[object],
    ) -> Tuple[str, str, bool]:
        if pipeline_state is None:
            if validation.ok:
                return ("Ready", validation.color, True)
            return ("Needs I/O", "#F0A500", False)

        if stage_key in PIPELINE_CORE_STAGE_KEYS and _state_stage_done(pipeline_state, stage_key):
            return ("Complete", "#00C9A7", True)

        if stage_key == "file_org":
            if validation.ok:
                return ("Ready", validation.color, True)
            return ("Needs I/O", "#F0A500", False)

        if stage_key == "segmentation":
            seg_input = _state_value(pipeline_state, "organized_folder", "save_images_to", "data_folder")
            if seg_input:
                return ("Ready", validation.color if validation.ok else "#00C9A7", True)
            return ("Needs input folder", "#F0A500", False)

        if stage_key == "morphology":
            if not _state_stage_done(pipeline_state, "segmentation"):
                return ("Awaiting segmentation", "#607080", False)
            return ("Ready", "#00C9A7", True)

        if stage_key == "polarity":
            if not _state_stage_done(pipeline_state, "segmentation"):
                return ("Awaiting segmentation", "#607080", False)
            if _state_stage_done(pipeline_state, "morphology"):
                return ("Ready", "#00C9A7", True)
            return ("Ready (morph optional)", "#F0A500", True)

        if stage_key in {"density", "clustering"}:
            leaf_input = _state_leaf_input(pipeline_state)
            if leaf_input or _state_stage_done(pipeline_state, "polarity"):
                return ("Ready", "#00C9A7", True)
            return ("Awaiting polarity", "#607080", False)

        if validation.ok:
            return ("Ready", validation.color, True)
        return ("Needs I/O", "#F0A500", False)

    @staticmethod
    def _audit_line(label: str, value: str) -> str:
        value = (value or '').strip() or '—'
        return f"{label:<12} {value}"

    def _build_workflow_audit(
        self,
        config: AppConfig,
        validation: ValidationState,
        pipeline_state: Optional[object],
    ) -> str:
        state = pipeline_state
        mode = 'Live Cell' if (_state_is_live(state) if state is not None else config.is_live()) else 'Fixed Cell'
        file_org_out = _state_value(state, 'organized_folder') if state is not None else ''
        seg_input = _state_value(state, 'organized_folder', 'save_images_to', 'data_folder') if state is not None else (config.save_images_to or config.data_folder)
        seg_masks = _state_value(state, 'masks_folder') if state is not None else ''
        seg_cells = _state_value(state, 'cells_folder') if state is not None else ''
        seg_csv = _state_value(state, 'cells_csv') if state is not None else ''
        morph_input = ''
        if state is not None:
            morph_input = _state_value(state, 'cells_folder')
            if not morph_input:
                masks = _state_value(state, 'masks_folder')
                if masks:
                    mf = Path(masks)
                    morph_input = str(mf.parent / 'cells') if mf.name.lower() == 'masks' else str(mf / 'cells')
        morph_output = _state_value(state, 'circular_folder', 'save_morphology_to') if state is not None else ''
        polarity_input = _state_value(state, 'circular_folder', 'masks_folder') if state is not None else ''
        polarity_output = _state_value(state, 'polarity_csv', 'polarity_csv_folder', 'save_data_to') if state is not None else (config.save_data_to or '')
        if state is not None:
            if bool(getattr(state, 'morphology_skipped', False)):
                morph_status = 'skipped'
            elif _state_stage_done(state, 'morphology'):
                morph_status = 'complete'
            else:
                morph_status = 'pending'
        else:
            morph_status = 'pending'
        polarity_leaf = polarity_output or (config.save_data_to or '')

        lines = [
            f"MODE         {mode}",
            f"VALIDATION   {validation.summary}",
            "",
            "FILE ORGANIZATION",
            self._audit_line('input', config.data_folder),
            self._audit_line('output', file_org_out or config.save_images_to),
            "",
            "SEGMENTATION",
            self._audit_line('input', seg_input),
            self._audit_line('masks', seg_masks or (os.path.join(config.save_segmentation_to, 'masks') if config.save_segmentation_to else '')),
            self._audit_line('cells', seg_cells or (os.path.join(config.save_segmentation_to, 'cells') if config.save_segmentation_to else '')),
            self._audit_line('csv', seg_csv),
            "",
            "MORPHOLOGY",
            self._audit_line('status', morph_status),
            self._audit_line('input', morph_input),
            self._audit_line('output', morph_output),
            "",
            "POLARITY",
            self._audit_line('input', polarity_input),
            self._audit_line('output', polarity_output),
            "",
            "VISUALIZATION",
            self._audit_line('input', polarity_leaf),
            self._audit_line('output', 'Interactive view / panel exports'),
            "",
            "CLUSTERING",
            self._audit_line('input', polarity_leaf),
            self._audit_line('output', 'Panel save/export location'),
        ]
        return "\n".join(lines)

    def update_context(
        self,
        config: AppConfig,
        validation: ValidationState,
        availability: Dict[str, bool],
        availability_errors: Dict[str, str],
        pipeline_state: Optional[object] = None,
    ):
        is_live = _state_is_live(pipeline_state) if pipeline_state is not None else config.is_live()
        self.lbl_mode.setText(f"<b>Mode:</b> {'Live Cell' if is_live else 'Fixed Cell'}")

        results_path = _state_leaf_input(pipeline_state) if pipeline_state is not None else ""
        self.lbl_io.setText(
            f"<b>I/O:</b> {html.escape(validation.summary)}  ·  input → {html.escape(_display_path(config.data_folder))}  ·  results → {html.escape(_display_path(results_path or config.save_data_to))}"
        )
        loaded = sum(1 for ok in availability.values() if ok)
        total = len(availability)
        self.lbl_panels.setText(f"<b>Panels:</b> {loaded}/{total} analysis panels loaded successfully.")

        note_parts = [
            "Run Stage buttons call the target panel's own validation and execution entry point.",
            "They do not fake a full pipeline run.",
        ]
        if pipeline_state is not None:
            note_parts.append(f"Pipeline context: {_state_completion_summary(pipeline_state)}.")
            note_parts.append("Upstream outputs are forwarded automatically to downstream pages.")
        self.lbl_note.setText("<b>Note:</b> " + " ".join(note_parts))

        if hasattr(self, "audit_text"):
            self.audit_text.setPlainText(self._build_workflow_audit(config, validation, pipeline_state))

        for key, row in self._stage_rows.items():
            ok = availability.get(key, False)
            if not ok:
                reason = availability_errors.get(key, "Unavailable")
                row.set_stage_state("Unavailable", "#FF6B6B", available=False, runnable=False)
                row.setToolTip(reason)
                continue

            text, color, runnable = self._compute_row_status(key, validation, pipeline_state)
            row.set_stage_state(text, color, available=True, runnable=runnable)
            row.setToolTip("")


# ─────────────────────────────────────────────────────────
# Main window
# ─────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE} — Cell Polarity at Scale  |  {ORG_NAME}")
        self.setMinimumSize(1180, 760)
        self.resize(1360, 860)

        self.settings_store = QSettings(ORG_NAME, APP_TITLE)
        self.app_config = AppConfig()
        self.validation_state = ValidationState()
        self.panel_availability: Dict[str, bool] = {}
        self.panel_errors: Dict[str, str] = {}
        self.panel_resolved_files: Dict[str, str] = {}
        self.panels_by_key: Dict[str, QWidget] = {}
        self.page_widgets_by_key: Dict[str, QWidget] = {}

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = Sidebar()
        root.addWidget(self.sidebar)

        right = QWidget()
        right.setStyleSheet("background: #0F1923;")
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

        self.top_bar = self._build_topbar()
        right_lay.addWidget(self.top_bar)
        right_lay.addWidget(Divider())

        self.content_splitter = QSplitter(Qt.Orientation.Vertical)
        self.content_splitter.setStyleSheet("QSplitter::handle { background: #1A2A3A; height: 3px; }")

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")
        self.content_splitter.addWidget(self.stack)

        console_wrapper = QWidget()
        console_wrapper.setStyleSheet("background: #0A1018; border-top: 1px solid #1A2A3A;")
        cw_lay = QVBoxLayout(console_wrapper)
        cw_lay.setContentsMargins(20, 12, 20, 12)
        self.console = ConsoleWidget()
        cw_lay.addWidget(self.console)
        self.content_splitter.addWidget(console_wrapper)
        self.content_splitter.setSizes([620, 220])

        right_lay.addWidget(self.content_splitter, 1)
        root.addWidget(right, 1)

        self.ctx = PipelineContext(self)
        if hasattr(self.ctx, "attach_console"):
            try:
                self.ctx.attach_console(self.console)
            except Exception:
                pass
        self.ctx.state_changed.connect(self._on_pipeline_state_changed)

        self._build_pages()
        self._wire_signals()
        self._restore_session()

        self.console.log(
            f"{APP_TITLE} v{APP_VERSION} ready. Context-driven workflow is active.",
            "#00C9A7",
        )
        self._refresh_context_views()
        self._switch_page(self.stack.currentIndex())
        # Broadcast initial mode to all panels so they start in the correct state
        initial_is_live = _state_is_live(self.ctx.state)
        self._broadcast_mode_to_all_panels(initial_is_live)

    def _build_topbar(self) -> QWidget:
        """
        Two-row top bar (v0.2 step 2):

            ┌────────────────────────────────────────────────────────────┐
            │  Page Title           ·         [Mode chip]   ⚙   ?        │  ← row 1
            │  Breadcrumb · short hint                                   │
            │  ── thin divider ──                                        │
            │  ●─Files─●─Segment─●─Morph─●─Polarity─●─Visualize─●─Cluster│  ← row 2
            └────────────────────────────────────────────────────────────┘

        Row 1 owns identity and global controls.  Row 2 is the
        dedicated workflow stepper — never truncated, always full
        width, purely informational (clickable but de-emphasized).
        The pre-v0.2 ``WorkflowProgressWidget`` is preserved as an
        off-screen object so existing ``update_state`` calls don't fail.

        v0.2 Step-7: row 2 has been folded into row 1 — the stepper now
        renders inline between the page title (left) and the global mode
        chip (right) using its `compact` mode.  This frees a strip of
        vertical real-estate on every panel and keeps the title, stepper
        and mode chip on a single visual horizon.
        """
        # Import the new stepper here so the cellpolaris_design import
        # stays optional during early bootstrap.
        try:
            from cellpolaris_design import StepperBar
        except Exception:
            StepperBar = None  # graceful fallback

        bar = QWidget()
        bar.setStyleSheet("background: #090E14; border-bottom: 1px solid #1A2A3A;")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Single combined row: identity · stepper · mode · actions ──
        row1 = QWidget()
        row1.setStyleSheet("background: transparent;")
        # Slightly taller than the old 64 px so the compact stepper has
        # room to breathe without crowding the page title.
        row1.setFixedHeight(72)
        r1 = QHBoxLayout(row1)
        r1.setContentsMargins(22, 0, 22, 0)
        r1.setSpacing(14)

        # ── Left: page title + breadcrumb ─────────────────────────────
        left = QVBoxLayout()
        left.setSpacing(2)
        self.page_title = QLabel("Home")
        self.page_title.setStyleSheet(
            "color: #E2EAF0; font-size: 22px; font-weight: 800;"
            "background: transparent; letter-spacing:0.3px;"
        )
        self.page_meta = QLabel(f"{APP_TITLE}  /  Home")
        self.page_meta.setStyleSheet(
            "color: #7090A8; font-size: 12px; background: transparent;"
        )
        left.addWidget(self.page_title)
        left.addWidget(self.page_meta)

        # Wrap the left column in a widget with a sane min-width so the
        # stepper never bullies the title into eliding.
        left_wrap = QWidget()
        left_wrap.setStyleSheet("background:transparent;")
        left_wrap.setLayout(left)
        left_wrap.setMinimumWidth(180)
        r1.addWidget(left_wrap, 0)

        # ── Middle: compact stepper, capped so it stays in its lane ───
        stepper_holder = QWidget()
        stepper_holder.setStyleSheet("background: transparent;")
        # Cap the stepper at ~half a typical 1400-px window. The min
        # keeps it from collapsing into nothing on narrower windows.
        stepper_holder.setMinimumWidth(420)
        stepper_holder.setMaximumWidth(760)
        sh = QHBoxLayout(stepper_holder)
        sh.setContentsMargins(0, 4, 0, 4)
        sh.setSpacing(0)
        if StepperBar is not None:
            self.stepper = StepperBar(
                [
                    ("io",           "Input"),
                    ("file_org",     "Files"),
                    ("segmentation", "Segment"),
                    ("morphology",   "Morphology"),
                    ("polarity",     "Polarity"),
                    ("density",      "Visualize"),
                    ("clustering",   "Cluster"),
                ],
                compact=True,
            )
            self.stepper.stage_clicked.connect(self._jump_to_stage)
            sh.addWidget(self.stepper, 1)
        else:
            self.stepper = None

        # Centre the stepper between the title and the right cluster
        # with elastic spacers on both sides.
        r1.addStretch(1)
        r1.addWidget(stepper_holder, 0, Qt.AlignmentFlag.AlignVCenter)
        r1.addStretch(1)

        # ── Right: mode chip + settings/help buttons ──────────────────
        self.global_mode_indicator = GlobalModeIndicator()
        r1.addWidget(self.global_mode_indicator, 0, Qt.AlignmentFlag.AlignVCenter)

        # Two hidden badges preserved for backward compatibility with
        # legacy `set_status` call sites.
        self.io_badge = StatusBadge("Setup pending", "#607080")
        self.io_badge.setVisible(False)
        self.mode_badge = StatusBadge("Fixed Cell Mode", "#00C9A7")
        self.mode_badge.setVisible(False)

        self.btn_settings = QPushButton("⚙")
        self.btn_settings.setToolTip("Open Analysis Setup")
        self.btn_help = QPushButton("?")
        self.btn_help.setToolTip("Workflow Help")
        for btn in [self.btn_settings, self.btn_help]:
            btn.setFixedSize(34, 34)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                """
                QPushButton {
                    background: #162030;
                    color: #8FA8BC;
                    border: 1px solid #1E3040;
                    border-radius: 9px;
                    font-size: 15px;
                    font-weight: 700;
                }
                QPushButton:hover { color: #00C9A7; border-color: #00C9A7; }
                """
            )
            r1.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(row1)

        # Legacy progress widget — kept alive (off-screen) so any code
        # that references ``self.progress_widget`` continues to work.
        self.progress_widget = WorkflowProgressWidget()
        self.progress_widget.setVisible(False)
        self.progress_widget.navigate_to.connect(self._switch_page)

        return bar

    def _jump_to_stage(self, key: str) -> None:
        """Stepper stage click → switch to that workflow page."""
        idx = PAGE_INDEX_BY_KEY.get(key)
        if idx is not None:
            self._switch_page(idx)

    def _sync_stage_indicators(self, pipeline_state, current_page_key: str) -> None:
        """
        Push the same pipeline state into the v0.2 stepper *and* the
        legacy progress widget.  Centralized so the two stay in lock-step.
        """
        # Legacy widget (off-screen but still updated for compat).
        if hasattr(self, "progress_widget"):
            try:
                self.progress_widget.update_state(pipeline_state, current_page_key)
            except Exception:
                pass

        # New v0.2 stepper.
        stepper = getattr(self, "stepper", None)
        if stepper is None:
            return

        done_map = {}
        if pipeline_state is not None:
            done_map = getattr(pipeline_state, "stage_done", {}) or {}

        # Build the {key: state} dict in one pass.  "current" wins over
        # "completed" if the same key satisfies both (shouldn't happen in
        # practice, but guard against it).
        states: Dict[str, str] = {}
        for page in PAGE_DEFINITIONS:
            if page.key in ("home", "run"):
                continue  # not a workflow stage
            if page.key == current_page_key:
                states[page.key] = "current"
            elif done_map.get(page.key):
                states[page.key] = "completed"
            else:
                states[page.key] = "not_started"
        try:
            stepper.set_states(states)
        except Exception:
            pass

    def _build_pages(self):
        for page in PAGE_DEFINITIONS:
            if page.key == "home":
                panel = HomePanel()
                page_widget = panel
            elif page.key == "io":
                panel = IOPanel(self.console)
                page_widget = panel
            elif page.key == "run":
                panel = RunPanel()
                page_widget = panel
            else:
                panel = self._load_panel(page)
                page_widget = self._wrap_external_page(page, panel)
            self.stack.addWidget(page_widget)
            self.panels_by_key[page.key] = panel
            self.page_widgets_by_key[page.key] = page_widget
            # ── Upgrade v3: auto-install run-lock + ETA progress ─────
            # `_attach_runtime` is imported from cellpolaris_runtime; if
            # the module isn't present the call is skipped.  The runtime
            # is a no-op for panels that don't expose a Run button
            # (Home, I/O configuration, Run summary).
            if _attach_runtime is not None and panel is not None:
                try:
                    _attach_runtime(panel)
                except Exception:
                    pass     # never let the upgrade break boot
        self.stack.setCurrentIndex(0)

    def _load_panel(self, page: PageDefinition) -> QWidget:
        assert page.module_stem and page.class_name
        resolved = _resolve_local_module_path(page.module_stem)
        self.panel_resolved_files[page.key] = str(resolved) if resolved else ""
        try:
            cls = _load_local_class(page.module_stem, page.class_name)
            try:
                panel = cls(console=self.console, ctx=self.ctx)
            except TypeError:
                try:
                    panel = cls(console=self.console)
                except TypeError:
                    panel = cls()
            self.panel_availability[page.key] = True
            self.panel_errors[page.key] = ""
            return panel
        except Exception as exc:
            self.panel_availability[page.key] = False
            details = traceback.format_exc()
            self.panel_errors[page.key] = f"{exc}"
            return UnavailablePanel(
                page.title,
                f"{type(exc).__name__}: {exc}",
                details,
                self.panel_resolved_files.get(page.key, ""),
            )

    def _wrap_external_page(self, page: PageDefinition, panel: QWidget) -> QWidget:
        if not self.panel_availability.get(page.key, False):
            return panel
        shell = WorkflowPageShell(page, panel, self.ctx)
        # Wire Back / Next: the shell emits +1 / -1.
        shell.nav_requested.connect(self._on_nav_requested)
        # Track shells so _switch_page can update their step indicators.
        if not hasattr(self, "_shells_by_key"):
            self._shells_by_key: Dict[str, "WorkflowPageShell"] = {}
        self._shells_by_key[page.key] = shell
        return shell

    def _on_nav_requested(self, delta: int) -> None:
        """Handle Back / Next clicks from any WorkflowPageShell."""
        try:
            current = self.stack.currentIndex()
        except Exception:
            return
        target = current + int(delta)
        if 0 <= target < len(PAGE_DEFINITIONS):
            self._switch_page(target)

    def _wire_signals(self):
        self.sidebar.page_changed.connect(self._switch_page)
        home = self.panels_by_key["home"]
        if isinstance(home, HomePanel):
            home.navigate_to.connect(self._switch_page)
            home.new_analysis_requested.connect(self._on_new_analysis_clicked)
            home.continue_analysis_requested.connect(self._on_continue_analysis_clicked)
            home.manual_requested.connect(self._show_user_manual)
            home.open_recent_requested.connect(self._on_open_recent)

        io_panel = self.panels_by_key["io"]
        if isinstance(io_panel, IOPanel):
            io_panel.mode_changed.connect(self._on_mode_changed)
            io_panel.config_changed.connect(self._on_config_changed)
            io_panel.validation_changed.connect(self._on_validation_changed)
            io_panel.apply_requested.connect(self._apply_io_to_workflow)
            # After Apply, jump straight to File Organization to feel automated.
            io_panel.advance_requested.connect(
                lambda: self._switch_page(PAGE_INDEX_BY_KEY["file_org"])
            )

        run_panel = self.panels_by_key["run"]
        if isinstance(run_panel, RunPanel):
            run_panel.open_page_requested.connect(self._switch_page)
            run_panel.run_stage_requested.connect(self._run_stage_from_control_center)

        self._wire_panel_output_bridges()

        self.btn_settings.clicked.connect(lambda: self._switch_page(PAGE_INDEX_BY_KEY["io"]))
        self.btn_help.clicked.connect(self._show_user_manual)

        # v0.2 step 6: themed About / Help wiring.  The placeholder
        # QMessageBox from step 2 has been replaced with a real
        # AboutDialog (about_dialog.py); the user manual link still
        # opens the bundled markdown viewer.
        if hasattr(self.sidebar, "about_requested"):
            self.sidebar.about_requested.connect(self._show_about_dialog)
        if hasattr(self.sidebar, "help_requested"):
            self.sidebar.help_requested.connect(self._show_user_manual)

    def _show_about_dialog(self) -> None:
        """Open the themed About / Citation / System dialog (Step 6)."""
        # If the new module is available, use it.  Otherwise fall back to
        # the original QMessageBox so the link still works.
        if _AboutDialog is not None:
            try:
                dlg = _AboutDialog(
                    app_title=APP_TITLE,
                    app_version=APP_VERSION,
                    org_name=ORG_NAME,
                    parent=self,
                )
                dlg.exec()
                return
            except Exception as exc:                  # pragma: no cover
                # If the themed dialog blows up for any reason we still
                # want the user to see *something* — degrade gracefully.
                self.console.log(
                    f"About dialog could not be opened: {exc}", "#F0A500"
                )

        msg = QMessageBox(self)
        msg.setWindowTitle(f"About {APP_TITLE}")
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setText(
            f"<b>{APP_TITLE}</b> v{APP_VERSION}<br>"
            f"Cell Polarity at Scale<br><br>"
            f"{ORG_NAME}<br>"
            f"<i>A user-friendly tool to quantify Cell Polarity at scale "
            f"in fixed and living cells over time.</i>"
        )
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.exec()

    # ── v0.2 Step 6: themed message dispatchers ───────────────────────────
    # These thin wrappers prefer the themed dialogs from ``error_dialog``
    # but fall back to ``QMessageBox`` if the module is missing.  Callers
    # use them just like ``QMessageBox.<kind>(self, title, body)``.

    def _msg_warning(self, title: str, body: str, *, detail: Optional[str] = None) -> None:
        """Show a warning to the user (themed when available)."""
        if _themed_show_warning is not None:
            try:
                _themed_show_warning(self, title, body, detail=detail)
                return
            except Exception:                         # pragma: no cover
                pass
        QMessageBox.warning(self, title, body)

    def _msg_info(self, title: str, body: str, *, detail: Optional[str] = None) -> None:
        """Show an informational message (themed when available)."""
        if _themed_show_info is not None:
            try:
                _themed_show_info(self, title, body, detail=detail)
                return
            except Exception:                         # pragma: no cover
                pass
        QMessageBox.information(self, title, body)

    def _msg_error(self, title: str, body: str, *, detail: Optional[str] = None) -> None:
        """Show an error (themed when available)."""
        if _themed_show_error is not None:
            try:
                _themed_show_error(self, title, body, detail=detail)
                return
            except Exception:                         # pragma: no cover
                pass
        QMessageBox.critical(self, title, body)

    def _wire_panel_output_bridges(self):
        self._connect_signal_if_present(self.panels_by_key.get("file_org"), "stage_completed", self._on_file_org_completed)
        self._connect_signal_if_present(self.panels_by_key.get("segmentation"), "stage_completed", self._on_segmentation_completed)
        self._connect_signal_if_present(self.panels_by_key.get("morphology"), "stage_completed", self._on_morphology_completed)
        if not self._connect_signal_if_present(self.panels_by_key.get("morphology"), "stage_skipped", self._on_morphology_skipped):
            self._connect_signal_if_present(self.panels_by_key.get("morphology"), "step_skipped", self._on_morphology_skipped)
        self._connect_signal_if_present(self.panels_by_key.get("polarity"), "stage_completed", self._on_polarity_completed)

    def _connect_signal_if_present(self, panel: Optional[QWidget], signal_name: str, slot) -> bool:
        if panel is None:
            return False
        signal = getattr(panel, signal_name, None)
        if signal is None or not hasattr(signal, "connect"):
            return False
        try:
            signal.connect(slot)
            return True
        except Exception as exc:
            self.console.log(f"Could not connect '{signal_name}' for a panel: {exc}", "#F0A500")
            return False

    def _restore_session(self):
        geometry = self.settings_store.value("main/geometry")
        if isinstance(geometry, QByteArray) and not geometry.isEmpty():
            self.restoreGeometry(geometry)

        sizes_json = self.settings_store.value("main/splitter_sizes", "")
        if isinstance(sizes_json, str) and sizes_json:
            try:
                sizes = json.loads(sizes_json)
                if isinstance(sizes, list) and sizes:
                    self.content_splitter.setSizes([int(x) for x in sizes])
            except Exception:
                pass

        config_json = self.settings_store.value("session/config", "")
        if isinstance(config_json, str) and config_json:
            try:
                payload = json.loads(config_json)
                cfg = AppConfig.from_dict(payload)
                io_panel = self.panels_by_key.get("io")
                if isinstance(io_panel, IOPanel):
                    io_panel.set_config(cfg)
                    self.app_config = cfg
                    self.validation_state = io_panel.validate_current_config(quiet=True)
            except Exception:
                self.console.log("Previous session settings could not be restored cleanly.", "#F0A500")

        pipeline_json = self.settings_store.value("session/pipeline_state", "")
        restored_pipeline = False
        if isinstance(pipeline_json, str) and pipeline_json:
            try:
                payload = json.loads(pipeline_json)
                if hasattr(self.ctx, "restore_from_dict"):
                    self.ctx.restore_from_dict(payload)
                    restored_pipeline = True
            except Exception:
                self.console.log("Previous pipeline state could not be restored cleanly.", "#F0A500")

        if not restored_pipeline:
            self._apply_io_to_workflow(self.app_config, announce=False)

        last_page = self.settings_store.value("session/last_page", 0)
        try:
            index = int(last_page)
        except Exception:
            index = 0
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            self.sidebar.set_page(index)

    def _save_session(self):
        self.settings_store.setValue("main/geometry", self.saveGeometry())
        self.settings_store.setValue("main/splitter_sizes", json.dumps(self.content_splitter.sizes()))
        self.settings_store.setValue("session/last_page", self.stack.currentIndex())
        self.settings_store.setValue("session/config", json.dumps(asdict(self.app_config)))
        if hasattr(self.ctx, "to_dict"):
            self.settings_store.setValue("session/pipeline_state", json.dumps(self.ctx.to_dict()))
        # Persist the last analysis root so "Continue Analysis" can auto-resume
        # without having to ask the user where the workspace is.
        try:
            root = (self.app_config.analysis_root or "").strip()
            if root:
                self.settings_store.setValue("session/last_analysis_root", root)
        except Exception:
            pass

    def closeEvent(self, event: QCloseEvent):
        self._save_session()
        super().closeEvent(event)

    def _switch_page(self, index: int):
        if not (0 <= index < len(PAGE_DEFINITIONS)):
            return
        self.stack.setCurrentIndex(index)
        self.sidebar.set_page(index)
        page = PAGE_DEFINITIONS[index]
        self.page_title.setText(page.title)
        self.page_meta.setText(f"{APP_TITLE}  /  {page.title}  ·  {page.hint}")

        # Update the step indicator on the active page's shell, if any.
        shell = getattr(self, "_shells_by_key", {}).get(page.key)
        if shell is not None and hasattr(shell, "set_step_indicator"):
            shell.set_step_indicator(index, len(PAGE_DEFINITIONS))
        # Keep both stage indicators (new stepper + legacy widget) in sync.
        state = self.ctx.state if hasattr(self, "ctx") else None
        self._sync_stage_indicators(state, page.key)

    def _on_mode_changed(self, is_fixed: bool):
        self.app_config.analysis_mode = "fixed" if is_fixed else "live"
        is_live = not is_fixed

        # Update topbar mode indicators
        color = "#00C9A7" if is_fixed else "#2299FF"
        label = "Fixed Cell Mode" if is_fixed else "Live Cell Mode"
        self.mode_badge.set_status(label, color)
        if hasattr(self, "global_mode_indicator"):
            self.global_mode_indicator.set_mode(is_live)

        # Update ctx if mode actually changed
        current_live = _state_is_live(self.ctx.state) if hasattr(self, "ctx") else is_live
        if current_live != is_live:
            had_progress = any(_state_stage_done(self.ctx.state, key) for key in PIPELINE_CORE_STAGE_KEYS)
            if had_progress:
                self._invalidate_pipeline_outputs()
                self.console.log(
                    "Analysis mode changed. Existing stage outputs were cleared so all tabs stay consistent with the new Fixed/Live workflow.",
                    "#F0A500",
                )
            self.ctx.update(is_live=is_live)
            self._refresh_context_views()

        # Broadcast mode to all loaded panels explicitly
        self._broadcast_mode_to_all_panels(is_live)

    def _broadcast_mode_to_all_panels(self, is_live: bool) -> None:
        """
        Push the current Fixed/Live mode into every loaded analysis panel.

        This is the critical link that ensures changing the I/O toggle
        immediately and visibly affects Segmentation, Morphology, Polarity,
        Visualization, and Clustering panels—both their mode indicator labels
        and their mode-specific option groups.
        """
        for key, panel in self.panels_by_key.items():
            if key in ("home", "io", "run"):
                continue
            if not self.panel_availability.get(key, False):
                continue

            # 1. Call panel's own mode setter if it has one
            for method_name, arg in [
                ("_set_mode", is_live),
                ("_apply_mode_flag", is_live),
            ]:
                fn = getattr(panel, method_name, None)
                if callable(fn):
                    try:
                        fn(is_live)
                    except Exception:
                        pass
                    break

            # Clustering uses string-based mode
            apply_ui = getattr(panel, "_apply_mode_ui", None)
            if callable(apply_ui):
                try:
                    apply_ui("live" if is_live else "fixed")
                except Exception:
                    pass

            # 2. Lock panel-local mode toggles via mode_bridge
            if _mode_bridge is not None:
                try:
                    _mode_bridge.apply_ctx_mode(panel, is_live)
                except Exception:
                    pass

    def _on_config_changed(self, config: AppConfig):
        self.app_config = config
        self._refresh_context_views()

    def _on_validation_changed(self, state: ValidationState):
        self.validation_state = state
        self.io_badge.set_status(state.summary, state.color)
        self._refresh_context_views()

    def _refresh_context_views(self):
        state = self.ctx.state if hasattr(self, "ctx") else None

        home = self.panels_by_key.get("home")
        external_availability = {k: v for k, v in self.panel_availability.items()}
        loaded = sum(1 for v in external_availability.values() if v)
        total = len(external_availability)
        if isinstance(home, HomePanel):
            home.update_snapshot(self.app_config, self.validation_state, loaded, total, state)

        run_panel = self.panels_by_key.get("run")
        if isinstance(run_panel, RunPanel):
            run_panel.update_context(
                self.app_config,
                self.validation_state,
                external_availability,
                self.panel_errors,
                pipeline_state=state,
            )

        is_live = _state_is_live(state) if state is not None else self.app_config.is_live()
        color = "#2299FF" if is_live else "#00C9A7"
        self.mode_badge.set_status(
            "Live Cell Mode" if is_live else "Fixed Cell Mode", color
        )
        self.io_badge.set_status(self.validation_state.summary, self.validation_state.color)

        # Update global mode indicator
        if hasattr(self, "global_mode_indicator"):
            self.global_mode_indicator.set_mode(is_live)

        # Update both stage indicators (new stepper + legacy widget).
        current_page = (
            PAGE_DEFINITIONS[self.stack.currentIndex()].key
            if self.stack.count() > 0 else ""
        )
        self._sync_stage_indicators(state, current_page)

    def _on_pipeline_state_changed(self, state):
        self._refresh_context_views()
        is_live = _state_is_live(state)
        mode = "Live Cell Mode" if is_live else "Fixed Cell Mode"
        color = "#2299FF" if is_live else "#00C9A7"
        self.mode_badge.set_status(mode, color)
        if hasattr(self, "global_mode_indicator"):
            self.global_mode_indicator.set_mode(is_live)
        # Propagate mode lock to panels whenever state changes
        self._broadcast_mode_to_all_panels(is_live)

    def _material_io_change(self, config: AppConfig) -> bool:
        state = self.ctx.state
        return any(
            [
                _state_value(state, "data_folder") != (config.data_folder or ""),
                _state_value(state, "file_filter") != (config.file_filter or ""),
                _state_is_live(state) != config.is_live(),
                _state_value(state, "save_images_to") != (config.save_images_to or ""),
                _state_value(state, "save_segmentation_to") != (config.save_segmentation_to or ""),
                _state_value(state, "save_data_to") != (config.save_data_to or ""),
            ]
        )

    def _invalidate_pipeline_outputs(self):
        existing_done = getattr(self.ctx.state, "stage_done", {}) or {}
        stage_done = {key: False for key in (existing_done.keys() or PIPELINE_CORE_STAGE_KEYS)}
        payload = {
            "organized_folder": "",
            "masks_folder": "",
            "cells_csv": "",
            "circular_folder": "",
            "polarity_csv": "",
            "polarity_csv_folder": "",
            "channel_map": {},
            "channel_order": [],
            "stage_done": stage_done,
        }
        if hasattr(self.ctx.state, "morphology_skipped"):
            payload["morphology_skipped"] = False
        self.ctx.update(**payload)

    def _apply_io_to_workflow(self, config: AppConfig, announce: bool = True):
        """
        Push I/O configuration into the shared PipelineContext and materialize
        the standard output layout on disk.

        For Auto / Custom output mode this:
          1. Resolves the analysis-root parent (input folder or custom root).
          2. Creates Analysis_YYMMDD_HHMM/ inside that parent if it does not yet exist.
          3. Pre-creates the standard subfolders so panels never have to think
             about where to write.
          4. Stamps every relevant ctx field so all downstream tabs auto-fill.
        """
        self.app_config = config

        had_progress = any(_state_stage_done(self.ctx.state, key) for key in PIPELINE_CORE_STAGE_KEYS)
        if had_progress and self._material_io_change(config):
            self._invalidate_pipeline_outputs()
            if announce:
                self.console.log(
                    "Analysis setup changed. Existing stage outputs were cleared to prevent stale cross-tab paths.",
                    "#F0A500",
                )

        # Materialize the standard layout on disk (idempotent).
        layout = self._materialize_standard_layout(config, announce=announce)

        try:
            if hasattr(self.ctx, "sync_from_app_config"):
                self.ctx.sync_from_app_config(config)
            else:
                self.ctx.update(
                    data_folder=config.data_folder,
                    file_filter=config.file_filter,
                    is_live=config.is_live(),
                    save_images_to=config.save_images_to,
                    save_segmentation_to=config.save_segmentation_to,
                    save_data_to=config.save_data_to,
                )
            # Always stamp the standard-layout folders into ctx so every panel
            # reads consistent paths even on first launch.
            if layout.get("analysis_root"):
                self.ctx.update(
                    save_images_to=layout["renamed"],
                    save_segmentation_to=layout["segmentation"],
                    save_morphology_to=layout["circular"],
                    save_data_to=layout["measurements"],
                )
        except Exception as exc:
            self.console.log(f"Could not update the shared pipeline context: {exc}", "#FF6B6B")
            return

        if announce:
            if layout.get("analysis_root"):
                self.console.log(
                    f"Standard workspace ready  →  {layout['analysis_root']}",
                    "#00C9A7",
                )
            self.console.log(
                "Pipeline context updated from I/O configuration. "
                "Downstream tabs will auto-fill from shared state.",
                "#00C9A7",
            )

        # v0.2 Step 3: this analysis is now "current" — record it on the
        # Home dashboard's recent list so the user can jump back to it
        # later, including across launches.
        self._record_recent_for_current_analysis()

    def _materialize_standard_layout(
        self,
        config: AppConfig,
        announce: bool = True,
    ) -> Dict[str, str]:
        """Resolve and create the Analysis_YYMMDD_HHMM/ workspace on disk."""
        analysis_root = (config.analysis_root or "").strip()
        if not analysis_root:
            return compute_standard_layout("")

        try:
            layout = ensure_standard_layout(analysis_root)
        except Exception as exc:
            self.console.log(f"Could not create standard workspace: {exc}", "#FF6B6B")
            return compute_standard_layout("")

        if announce:
            existing = detect_existing_stages(analysis_root)
            done_stages = [k for k, v in existing.items() if v]
            if done_stages:
                self.console.log(
                    "Detected existing outputs in this workspace: " + ", ".join(done_stages),
                    "#F0A500",
                )

        return layout

    def _on_file_org_completed(self, organized_folder: str):
        organized_folder = (organized_folder or "").strip()
        if not organized_folder:
            return

        state = self.ctx.state
        current_folder = _state_value(state, "organized_folder")
        if current_folder == organized_folder and _state_stage_done(state, "file_org"):
            return

        downstream_had_progress = any(_state_stage_done(state, key) for key in ("segmentation", "morphology", "polarity"))
        self.ctx.update(organized_folder=organized_folder)
        if not _state_stage_done(self.ctx.state, "file_org"):
            self.ctx.mark_done("file_org")
        if current_folder and current_folder != organized_folder and downstream_had_progress:
            self.ctx.reset_downstream("segmentation")

        self.console.log(
            "File Organization published its output folder to the shared pipeline context.",
            "#00C9A7",
        )

    def _on_segmentation_completed(self, *args):
        masks_folder = (args[0] if len(args) > 0 else "") or ""
        cells_csv = (args[1] if len(args) > 1 else "") or ""
        masks_folder = masks_folder.strip()
        cells_csv = cells_csv.strip()
        if not masks_folder and not cells_csv:
            return

        state = self.ctx.state
        current_masks = _state_value(state, "masks_folder")
        current_cells = _state_value(state, "cells_csv")
        already_done = _state_stage_done(state, "segmentation")
        if current_masks == masks_folder and current_cells == cells_csv and already_done:
            return

        downstream_had_progress = any(_state_stage_done(state, key) for key in ("morphology", "polarity")) or bool(
            _state_value(state, "circular_folder", "polarity_csv", "polarity_csv_folder")
        )

        payload = {}
        if masks_folder:
            payload["masks_folder"] = masks_folder
        if cells_csv:
            payload["cells_csv"] = cells_csv
        if payload:
            self.ctx.update(**payload)
        if downstream_had_progress:
            self.ctx.reset_downstream("morphology")
        if not _state_stage_done(self.ctx.state, "segmentation"):
            self.ctx.mark_done("segmentation")

        self.console.log(
            "Segmentation published masks to the shared pipeline context. Morphology and Polarity can now auto-fill their input folder.",
            "#00C9A7",
        )

    def _on_morphology_completed(self, circular_folder: str):
        circular_folder = (circular_folder or "").strip()
        if not circular_folder:
            return

        state = self.ctx.state
        current_folder = _state_value(state, "circular_folder")
        if current_folder == circular_folder and _state_stage_done(state, "morphology"):
            return

        polarity_had_progress = _state_stage_done(state, "polarity") or bool(
            _state_value(state, "polarity_csv", "polarity_csv_folder")
        )
        self.ctx.update(circular_folder=circular_folder)
        if polarity_had_progress and current_folder and current_folder != circular_folder:
            self.ctx.reset_downstream("polarity")
        if not _state_stage_done(self.ctx.state, "morphology"):
            self.ctx.mark_done("morphology")

        self.console.log(
            "Morphology Correction published its output folder to the shared pipeline context.",
            "#00C9A7",
        )

    def _on_morphology_skipped(self, input_folder: str):
        input_folder = (input_folder or "").strip()
        if not input_folder:
            return

        state = self.ctx.state
        current_folder = _state_value(state, "circular_folder")
        if current_folder == input_folder and _state_stage_done(state, "morphology"):
            return

        payload = {"circular_folder": input_folder}
        if not _state_value(state, "masks_folder"):
            payload["masks_folder"] = input_folder
        self.ctx.update(**payload)
        if hasattr(self.ctx, "mark_skipped"):
            self.ctx.mark_skipped("morphology", "Masks forwarded directly to Polarity")
        elif not _state_stage_done(self.ctx.state, "morphology"):
            self.ctx.mark_done("morphology")

        self.console.log(
            "Morphology was skipped. The masks folder was forwarded to Polarity through the shared pipeline context.",
            "#607080",
        )

    def _on_polarity_completed(self, output_folder: str):
        output_folder = (output_folder or "").strip()
        if not output_folder:
            return

        state = self.ctx.state
        current_folder = _state_value(state, "polarity_csv", "polarity_csv_folder", "save_data_to")
        if current_folder == output_folder and _state_stage_done(state, "polarity"):
            return

        self.ctx.update(
            polarity_csv=output_folder,
            polarity_csv_folder=output_folder,
            save_data_to=output_folder,
        )
        if not _state_stage_done(self.ctx.state, "polarity"):
            self.ctx.mark_done("polarity")

        self.console.log(
            "Polarity output was published to the shared pipeline context. Visualization and Clustering can now auto-fill their input folder.",
            "#00C9A7",
        )

    def _run_stage_from_control_center(self, stage_key: str):
        page = next((p for p in PAGE_DEFINITIONS if p.key == stage_key), None)
        panel = self.panels_by_key.get(stage_key)
        if page is None or panel is None:
            self.console.log(f"Stage '{stage_key}' is not available.", "#FF6B6B")
            return
        if not self.panel_availability.get(stage_key, False):
            self.console.log(
                f"{page.title} is unavailable: {self.panel_errors.get(stage_key, 'Unknown load error')}",
                "#FF6B6B",
            )
            return
        if not page.run_method:
            self.console.log(f"{page.title} does not expose a stage-level run action here.", "#F0A500")
            return
        runner = getattr(panel, page.run_method, None)
        if runner is None:
            self.console.log(f"{page.title} does not implement '{page.run_method}'.", "#FF6B6B")
            return

        self._switch_page(PAGE_INDEX_BY_KEY[stage_key])
        try:
            runner()
            self.console.log(f"Triggered {page.title} from the control center.", "#00C9A7")
        except Exception as exc:
            self.console.log(f"Could not trigger {page.title}: {exc}", "#FF6B6B")

    def _on_new_analysis_clicked(self):
        """
        Start a fresh analysis.

        v3.1.4 fix
        ----------
        Previously this only cleared ``AppConfig`` and the ``PipelineContext``
        and tried to refresh ``self.io_panel`` (an attribute that was never
        assigned — so nothing actually happened).  Every other panel
        (File Organization, Segmentation, Morphology, Polarity, Visualization,
        Clustering) still held its old line-edit text, file lists, plots,
        and internal state.  The user correctly reported that after clicking
        "Start New Analysis" the panels still showed the previous analysis.

        The clean, future-proof fix is to **rebuild the pipeline panels from
        scratch** in place — exactly the same construction path used at boot
        (`_load_panel` + `_wrap_external_page` + `_attach_runtime`).  This
        guarantees a fresh, empty state for every workflow panel without
        having to author per-panel ``reset()`` methods that would have to be
        kept in sync as the panels evolve.

        Home / I/O / Run panels are *not* rebuilt:
            * Home is stateless w.r.t. analysis data.
            * I/O is updated in place via ``set_config`` + ``refresh_pending_name``
              so the user's analysis-mode preference is preserved.
            * Run is a control-center summary that re-renders from context.
        """
        self.console.log("─── New Analysis ───", "#00C9A7")

        # Preserve only the user's analysis_mode preference; reset everything else.
        prior_mode = self.app_config.analysis_mode
        self.app_config = AppConfig()
        self.app_config.analysis_mode = prior_mode

        # Reset the pipeline context so all stage flags clear.
        try:
            if hasattr(self.ctx, "clear"):
                self.ctx.clear()
            elif hasattr(self.ctx, "reset"):
                self.ctx.reset()
            else:
                # Fallback: clear stage_done and key paths
                self.ctx.update(
                    data_folder="",
                    organized_folder="",
                    masks_folder="",
                    cells_folder="",
                    circular_folder="",
                    polarity_csv="",
                    save_segmentation_to="",
                    stage_done={k: False for k in PIPELINE_CORE_STAGE_KEYS},
                )
        except Exception as exc:
            self.console.log(f"Could not fully reset pipeline state: {exc}", "#F0A500")

        # Re-stamp the (fresh) analysis-mode preference into the context so the
        # rebuilt panels pick up Fixed / Live correctly on first paint.
        try:
            self.ctx.update(analysis_mode=self.app_config.analysis_mode)
        except Exception:
            pass

        # ── Rebuild every pipeline panel from scratch so no stale widgets,
        #    line edits, file lists, or plots survive into the new analysis. ──
        self._rebuild_pipeline_panels()

        # Refresh the Analysis Setup panel with the cleared config and a fresh Analysis_ name.
        io_panel = self.panels_by_key.get("io")
        if isinstance(io_panel, IOPanel):
            try:
                io_panel.set_config(self.app_config)
                io_panel.refresh_pending_name()
            except Exception as exc:
                self.console.log(f"Analysis Setup refresh issue: {exc}", "#F0A500")

        # Reset the previously-validated state so the badge clears too.
        try:
            self.validation_state = io_panel.validate_current_config(quiet=True)
        except Exception:
            pass

        # Update home snapshot via the canonical panel registry.
        home = self.panels_by_key.get("home")
        if isinstance(home, HomePanel):
            try:
                loaded = sum(1 for v in self.panel_availability.values() if v)
                total = len(self.panel_availability)
                home.update_snapshot(
                    self.app_config, self.validation_state, loaded, total, self.ctx.state
                )
            except Exception:
                pass

        # Wipe the persisted session so a future restart truly starts blank
        # (the "Continue Analysis" shortcut also won't auto-resume into a
        # workspace the user just decided to abandon).
        try:
            self.settings_store.remove("session/config")
            self.settings_store.remove("session/pipeline_state")
            self.settings_store.remove("session/last_page")
            self.settings_store.remove("session/last_analysis_root")
        except Exception:
            pass

        # Jump to I/O page so the user can pick the new dataset.
        io_index = PAGE_INDEX_BY_KEY.get("io", 1)
        self._switch_page(io_index)

    def _rebuild_pipeline_panels(self) -> None:
        """
        Swap out every pipeline panel (file_org, segmentation, morphology,
        polarity, density, clustering) for a freshly-constructed instance.

        Implementation notes:
          * Page indices in ``self.stack`` are the same as ``PAGE_INDEX_BY_KEY``
            because ``_build_pages`` adds widgets in ``PAGE_DEFINITIONS`` order.
          * We rebuild in place by ``insertWidget`` at the same index after
            removing the old shell; this preserves keyboard focus order and
            keeps every other panel (home, I/O, run) untouched.
          * After rebuilding we re-wire the panel→main signal bridges
            (``stage_completed`` etc.) so the new panels stay integrated with
            the workflow.
        """
        keys_to_rebuild = [
            page.key
            for page in PAGE_DEFINITIONS
            if page.key not in ("home", "io", "run")
            and page.module_stem is not None
        ]

        for key in keys_to_rebuild:
            page = next((p for p in PAGE_DEFINITIONS if p.key == key), None)
            if page is None:
                continue
            index = PAGE_INDEX_BY_KEY.get(key)
            if index is None:
                continue

            old_widget = self.page_widgets_by_key.get(key)

            # Build a fresh panel instance using the same loader path as boot.
            try:
                new_panel = self._load_panel(page)
            except Exception as exc:
                self.console.log(
                    f"Could not rebuild '{page.title}' panel: {exc}", "#F0A500"
                )
                continue

            new_widget = self._wrap_external_page(page, new_panel)

            # Insert the new widget first, then remove the old one, so the
            # stack is never empty at this index (avoids transient UI glitches).
            try:
                self.stack.insertWidget(index, new_widget)
            except Exception as exc:
                self.console.log(
                    f"Could not install rebuilt '{page.title}' panel: {exc}",
                    "#F0A500",
                )
                continue

            if old_widget is not None:
                try:
                    self.stack.removeWidget(old_widget)
                    old_widget.setParent(None)
                    old_widget.deleteLater()
                except Exception:
                    pass

            self.panels_by_key[key] = new_panel
            self.page_widgets_by_key[key] = new_widget

            # Re-attach the v3 runtime (run-lock + ETA progress) just like boot.
            if _attach_runtime is not None and new_panel is not None:
                try:
                    _attach_runtime(new_panel)
                except Exception:
                    pass

        # Re-establish the stage_completed / stage_skipped bridges so the
        # rebuilt panels feed back into the main window's progression logic.
        try:
            self._wire_panel_output_bridges()
        except Exception as exc:
            self.console.log(
                f"Could not re-wire panel signal bridges: {exc}", "#F0A500"
            )

    def _on_continue_analysis_clicked(self):
        """
        Resume an existing Analysis_YYMMDD_HHMM workspace.

        v3.1.4 fix
        ----------
        Previously this *always* opened a file dialog, even when the user
        had a completely valid analysis loaded from the previous session.
        The user correctly pointed out that "Continue Analysis" should
        *remember* the in-progress workspace, not interrogate them about
        it every time.

        New behaviour:
          1. If the in-memory ``app_config`` already points at a valid
             ``Analysis_YYMMDD_HHMM`` folder (the session restored at boot,
             or the user worked on something earlier in this run), jump
             straight to the first incomplete stage.  No dialog.
          2. Otherwise, check ``QSettings`` for the persisted
             ``session/last_analysis_root`` from the previous run.
             If that folder still exists on disk, silently resume it.
          3. Only if neither of those work do we fall back to the old
             file-picker behaviour.
        """
        # ── Path 1: an analysis is already active in memory ────────────────
        in_memory_root = (self.app_config.analysis_root or "").strip()
        if in_memory_root:
            in_memory_path = Path(in_memory_root)
            if (
                in_memory_path.exists()
                and ANALYSIS_FOLDER_PATTERN.match(in_memory_path.name)
            ):
                self._resume_analysis_workspace(in_memory_path, source="memory")
                return

        # ── Path 2: persisted from a previous run via QSettings ────────────
        try:
            cached_root = self.settings_store.value("session/last_analysis_root", "")
        except Exception:
            cached_root = ""
        if isinstance(cached_root, str) and cached_root.strip():
            cached_path = Path(cached_root.strip())
            if (
                cached_path.exists()
                and ANALYSIS_FOLDER_PATTERN.match(cached_path.name)
            ):
                self._resume_analysis_workspace(cached_path, source="settings")
                return

        # ── Path 3: ask the user (legacy behaviour) ────────────────────────
        start_dir = self.app_config.data_folder or str(Path.home())
        picked = QFileDialog.getExistingDirectory(
            self,
            "Select an existing Analysis_YYMMDD_HHMM folder",
            start_dir,
        )
        if not picked:
            return

        picked_path = Path(picked)
        if not ANALYSIS_FOLDER_PATTERN.match(picked_path.name):
            self._msg_warning(
                "Not a CellPolariS analysis folder",
                f"The folder you selected is not a standard analysis workspace.\n\n"
                f"Expected name pattern: Analysis_YYMMDD_HHMM\n"
                f"Got: {picked_path.name}\n\n"
                f"Please pick a folder that was created by CellPolariS.",
            )
            return

        self._resume_analysis_workspace(picked_path, source="dialog")

    def _resume_analysis_workspace(self, picked_path: Path, source: str = "dialog") -> None:
        """
        Shared implementation of "Continue Analysis": loads the workspace
        at ``picked_path`` into the app state and jumps to the right page.

        ``source`` is just a tag for the console log so the user can see
        whether the workspace was auto-resumed or picked manually.
        """
        tag = {
            "memory":   "resumed (in-memory)",
            "settings": "resumed (last session)",
            "recent":   "opened (from recent)",
            "dialog":   "continuing analysis",
        }.get(source, "continuing analysis")
        self.console.log(f"─── {tag}: {picked_path.name} ───", "#2299FF")

        # Build a config that points at this analysis root.
        layout = compute_standard_layout(str(picked_path))
        cfg = AppConfig()
        cfg.analysis_mode = self.app_config.analysis_mode  # preserve mode toggle
        cfg.data_folder = str(picked_path.parent)
        cfg.output_mode = "auto"
        cfg.custom_analysis_root = ""
        cfg.analysis_root = layout["analysis_root"]
        cfg.save_images_to = layout["renamed"]
        cfg.save_segmentation_to = layout["segmentation"]
        cfg.save_morphology_to = layout["circular"]
        cfg.save_data_to = layout["measurements"]
        self.app_config = cfg

        # Push paths into pipeline context.
        try:
            self.ctx.update(
                data_folder=cfg.data_folder,
                organized_folder=layout["renamed"],
                masks_folder=layout["masks"],
                cells_folder=layout["cells"],
                circular_folder=layout["circular"],
            )
        except Exception as exc:
            self.console.log(f"Could not stamp paths into context: {exc}", "#F0A500")

        # Detect which stages already have outputs and mark them done.
        stages = detect_existing_stages(str(picked_path))
        recovered = []
        for stage_key, is_done in stages.items():
            if is_done:
                try:
                    self.ctx.mark_done(stage_key)
                    recovered.append(stage_key)
                except Exception:
                    pass

        if recovered:
            self.console.log(
                f"Recovered completed stages: {', '.join(recovered)}",
                "#00C9A7",
            )
        else:
            self.console.log("No completed stages detected in this workspace.", "#F0A500")

        # Refresh the Analysis Setup panel summary (use the panel registry, not the
        # never-assigned ``self.io_panel`` attribute that was here before).
        io_panel = self.panels_by_key.get("io")
        if isinstance(io_panel, IOPanel):
            try:
                io_panel.set_config(cfg)
            except Exception as exc:
                self.console.log(f"Analysis Setup sync issue: {exc}", "#F0A500")

        # Persist this analysis root so a future "Continue Analysis" click
        # (even after a fresh app launch) can auto-resume it without a dialog.
        try:
            self.settings_store.setValue(
                "session/last_analysis_root", str(picked_path)
            )
        except Exception:
            pass

        # Decide where to land: first incomplete stage, or I/O page if everything is done.
        next_key = "io"
        for stage_key in PIPELINE_CORE_STAGE_KEYS:
            if not stages.get(stage_key, False):
                next_key = stage_key
                break
        else:
            # All core stages done → land on visualization
            next_key = "density"

        target_index = PAGE_INDEX_BY_KEY.get(next_key, PAGE_INDEX_BY_KEY.get("io", 1))
        self._switch_page(target_index)

        # v0.2 Step 3: bump this analysis to the top of the recent list.
        # `add_recent` is dedup'd by absolute path, so re-resuming the same
        # workspace just refreshes its position and timestamp.
        self._record_recent_for_current_analysis()

    # ──────────────────────────────────────────────────────────────────
    # v0.2 Step 3 — recent-analyses list maintenance
    # ──────────────────────────────────────────────────────────────────

    def _record_recent_for_current_analysis(self) -> None:
        """Push the currently-loaded analysis onto the recent list.

        Idempotent — safe to call multiple times; ``add_recent`` deduplicates
        by absolute path.  Called from ``_apply_io_to_workflow`` and
        ``_resume_analysis_workspace`` so any path through which a user
        "lands on" an analysis ends up represented.
        """
        try:
            cfg = self.app_config
            root = (getattr(cfg, "analysis_root", "") or "").strip()
            if not root:
                return
            mode = "live" if cfg.is_live() else "fixed"
            stages = detect_existing_stages(root)
            done = sum(1 for v in stages.values() if v)
            recent_analyses.add_recent(
                path=root,
                mode=mode,
                stages_done=done,
                stages_total=len(PIPELINE_CORE_STAGE_KEYS),
            )
            home = self.panels_by_key.get("home")
            if isinstance(home, HomePanel):
                home.refresh_recent()
        except Exception as exc:
            # Persistence is best-effort. Never let a failure here block
            # the actual pipeline action that triggered it.
            try:
                self.console.log(
                    f"Could not update recent-analyses list: {exc}", "#F0A500"
                )
            except Exception:
                pass

    def _on_open_recent(self, path: str) -> None:
        """Handle a click on a 'Recent analyses' row from Home."""
        if not path:
            return
        p = Path(path)
        if not p.exists():
            self._msg_info(
                "Folder no longer exists",
                f"The folder for this entry could not be found:\n\n{path}\n\n"
                "It has been removed from your recent list.",
            )
            try:
                recent_analyses.remove_recent(path)
                home = self.panels_by_key.get("home")
                if isinstance(home, HomePanel):
                    home.refresh_recent()
            except Exception:
                pass
            return
        if not ANALYSIS_FOLDER_PATTERN.match(p.name):
            self._msg_warning(
                "Not a CellPolariS analysis folder",
                f"The folder for this entry is not a standard analysis workspace.\n\n"
                f"Expected name pattern: Analysis_YYMMDD_HHMM\n"
                f"Got: {p.name}",
            )
            return
        self._resume_analysis_workspace(p, source="recent")

    def _show_user_manual(self):
        """Display the bundled CellPolariS user guide in a dialog."""
        guide_path = _base_dir() / "CELLPOLARIS_USER_GUIDE.md"
        try:
            text = guide_path.read_text(encoding="utf-8")
        except Exception as exc:
            self._msg_warning(
                f"{APP_TITLE} Manual",
                "The user guide could not be loaded.\n\n"
                f"Expected location:\n{guide_path}",
                detail=f"Error: {exc}",
            )
            return

        dlg = QDialog(self)
        dlg.setWindowTitle(f"{APP_TITLE} — User Manual")
        dlg.resize(900, 720)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(22, 22, 22, 18)
        lay.setSpacing(14)

        lay.addWidget(TitleLabel(f"{APP_TITLE} User Manual", 22))
        lay.addWidget(
            SubtitleLabel(
                "A user-friendly tool to quantify Cell Polarity at scale in fixed and living cells over time."
            )
        )

        viewer = QTextEdit()
        viewer.setReadOnly(True)
        viewer.setStyleSheet(
            "QTextEdit { background:#0E1B2C; color:#E2EAF0; "
            "border:1px solid #1E2F45; border-radius:8px; padding:14px; "
            "font-family: 'Segoe UI', 'SF Pro Text', sans-serif; font-size: 13px; }"
        )
        # Prefer markdown rendering when available
        if hasattr(viewer, "setMarkdown"):
            try:
                viewer.setMarkdown(text)
            except Exception:
                viewer.setPlainText(text)
        else:
            viewer.setPlainText(text)
        lay.addWidget(viewer, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_close = PrimaryButton("Close")
        btn_close.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_close)
        lay.addLayout(btn_row)

        dlg.exec()


# ─────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────

class WheelGuard(QObject):
    """Block mouse-wheel events on numeric/dropdown widgets unless they
    are explicitly focused.

    Rationale (v0.1.4): three coauthors independently reported that
    scrolling the page with the mouse wheel silently changed values in
    spinboxes, double-spinboxes, comboboxes and sliders that the cursor
    happened to be over.  The danger is not annoyance — it is silent
    parameter corruption: an analysis can be run with the wrong
    segmentation threshold, the wrong file-name semantic, or even the
    wrong output mode (which could erase original images), with no
    indication to the user that anything has changed.

    Installing a single event filter at the QApplication level
    intercepts QEvent.Wheel on every QSpinBox / QDoubleSpinBox /
    QComboBox / QSlider in the app at once.  The widget must be
    explicitly clicked (focused) before scroll wheel events take effect
    — the normal click-then-scroll interaction still works.  Page-level
    scrolling through scroll areas behaves naturally.
    """
    _GUARDED = (QSpinBox, QDoubleSpinBox, QComboBox, QSlider)

    def eventFilter(self, obj, event):
        try:
            if (event.type() == QEvent.Type.Wheel
                    and isinstance(obj, self._GUARDED)
                    and not obj.hasFocus()):
                event.ignore()
                return True   # consume — do not let the widget handle it
        except Exception:
            # Filters must never raise; fall through to default handling.
            pass
        return False          # pass through


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName(ORG_NAME)
    app.setStyle("Fusion")

    # v0.1.4: global mouse-wheel guard for numeric/dropdown widgets.
    # See WheelGuard docstring for rationale.  Kept as a module-level
    # reference on the QApplication so it isn't garbage-collected.
    app._wheel_guard = WheelGuard()
    app.installEventFilter(app._wheel_guard)

    # Apply the unified master stylesheet from cellpolaris_theme.py when
    # available — this gives every panel the same baseline colors, fonts,
    # and widget sizes.  If the theme module is missing we silently fall
    # back to the legacy APP_STYLESHEET so the app still launches.
    app.setStyleSheet(_UNIFIED_STYLESHEET or APP_STYLESHEET)

    if sys.platform == "darwin":
        QApplication.setFont(QFont("SF Pro Display", 13))
    else:
        QApplication.setFont(QFont("Segoe UI", 10))

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
