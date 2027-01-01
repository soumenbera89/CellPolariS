"""
CellPolariS — Clustering Panel  (v4.2)
══════════════════════════════════════════════════════════════════════════════

Changes vs v4.1
───────────────
• Removed the in-panel Fixed / Live toggle pill.  The active mode is already
  shown by the global tab indicator at the top of the application, so the
  duplicate switch wasted vertical space.  A small read-only mode chip
  (amber for Fixed, teal for Live) now sits at the top-right of the header,
  matching the Polarity / Morphology panels.

• Inputs are no longer manually loaded.  Both Fixed Cell (Angle_vs_Avg_Intensity)
  and Live Cell (4 hemisphere / polarity CSVs) inputs are auto-detected from
  the Polarity panel's output folder via the shared ``PipelineContext``.  The
  user just runs the Polarity step — the clustering panel takes care of the
  rest.  A clean status card per mode shows what was detected.

• Manual override is still available via "⚙  Manage…" / "⚙  Override…"
  buttons (open a dialog with the legacy table / browse fields).

• Font sizes harmonised with the Segmentation / Morphology / Polarity panels
  (base 13 px, group title 11 px, field labels 13 px, hints 12 px).

• Connection banner restyled (8 px padding, 1.5 px border, 12 px font) for
  consistency with the rest of the suite.

SECTION INDEX
─────────────────────────────────────────────────────────────────────────────
§1   Module imports & optional dependency flags
§2   Constants & default configuration
§3   Data models (InputFileSpec, ClusteringResult)
§4   CellPolariS standard filename parser  ← robust parsing patterns
§5   CSV input loading  (3 supported formats, auto-detected)
§6   Clustering pipeline functions
     §6.1  6-degree binning
     §6.2  Per-cell percentile normalisation  (x-mean)/(P98-P2)
     §6.3  FFT cross-correlation alignment to reference
     §6.4  Ward hierarchical clustering
     §6.5  Cluster extraction & relabelling
     §6.6  Per-cluster statistics  (mean, SD, SEM)
§7   Display analysis helpers
     §7.1  Cluster filtering (min-cells, noise floor)
     §7.2  Sequential cross-correlation path
§8   Visualization drawing functions
     §8.1  Cluster heatmap
     §8.2  Publication grid (sequential or manual order)
     §8.3  Per-cluster mean ± SD panel
     §8.4  Legend helpers
§9   Output filename builder  (CellPolariS standard naming)
§10  Background worker thread
§11  Qt styling & widget helpers
§12  Main ClusteringPanel widget
     §12.0-A  Mode chip (read-only, mirrors PipelineContext)
     §12.0-B  Pipeline context integration  ← auto-fills inputs
     §12.1  Input files section  (auto-detected, no manual table)
     §12.2  Clustering settings section
     §12.3  Advanced annotation options
     §12.4  Visualization controls
     §12.5  Save / export section
     §12.6  Live Cell Imaging section  (auto-detected, no browse rows)
§13  Live Cell visualization functions
     §13.1  Hemisphere angle heatmap (timepoint × angle)
     §13.2  Hemisphere split line plot  (R2_L_percent vs R2_R_percent)
     §13.3  Polarity score line plot  (R_1st_norm_percent vs timepoint)
§14  Standalone entry point

Integration
───────────
    from clustering_panel import ClusteringPanel
    panel = ClusteringPanel(console=self.console, ctx=pipeline_ctx)

Pipeline auto-connection  (v4.1+)
─────────────────────────────────
    ClusteringPanel accepts an optional ``ctx`` (PipelineContext) argument.
    When PolarityPanel finishes it calls::

        ctx.update(polarity_csv=out_folder, save_data_to=out_folder)
        ctx.mark_done("polarity")

    ``ClusteringPanel._on_state_changed`` intercepts this signal and calls
    ``connect_from_polarity_output(folder)`` which automatically:

    Fixed Cell outputs
    ^^^^^^^^^^^^^^^^^^
    • Finds ``Angle_vs_Avg_Intensity.csv`` (and variants) → adds to input table
    • Sets the output folder in the Save section

    Live Cell outputs  (per channel, glob-matched)
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    • ``Step3_Hemisphere_Left_Angle_vs_Avg_Intensity*.csv``  → Left hemi entry
    • ``Step3_Hemisphere_Right_Angle_vs_Avg_Intensity*.csv`` → Right hemi entry
    • ``Polarity_Hemisphere_Summary*.csv``                   → Hemi summary entry
    • ``Polarity_Summary_1st_Normalization*.csv``            → Polarity norm entry

    Rules:  only fills fields that are still empty; never overwrites user input;
    shows a colour-coded banner confirming what was auto-filled or warning when
    no matching files were found.

    Direct wiring (without a context object)::

        polarity_panel.stage_completed.connect(
            clustering_panel.connect_from_polarity_output)

Requirements
────────────
    pandas, scipy, matplotlib, PyQt6
    Optional: fastcluster (5-10× faster for large datasets), openpyxl (Excel export)

Live Cell Imaging (§12.6 / §13)
────────────────────────────────
    Requires per-timepoint CSV files following CellPolariS naming conventions.
    Timepoint is extracted from the filename token matching T\\d+ (e.g. T001, T24).

    Input files
    ───────────
    • Hemisphere_Left_Angle_vs_Avg_Intensity_*.csv   (one per timepoint)
      Rows = angle bins (0–180°, 6° steps); columns = cell intensity values.
    • Hemisphere_Right_Angle_vs_Avg_Intensity_*.csv  (one per timepoint)
      Same structure, right hemisphere.
    • Polarity_Hemisphere_Summary_*.csv
      Columns required: Timepoint, File_Name, R2_L_percent, R2_R_percent.
    • Polarity_Summary_1st_Normalization_*.csv
      Columns required: Timepoint, File_Name, R_1st_norm_percent.
"""

from __future__ import annotations

# ══════════════════════════════════════════════════════════════════════════════
# §1  Module imports & optional dependency flags
# ══════════════════════════════════════════════════════════════════════════════
import gc
import math
import os
import re
import traceback
import warnings
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .morphological_pole_order import morphological_pole_order

import numpy as np

warnings.filterwarnings("ignore")


def _has(pkg: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(pkg) is not None


HAS_MPL        = _has("matplotlib")
HAS_PANDAS     = _has("pandas")
HAS_SCIPY      = _has("scipy")
HAS_OPENPYXL   = _has("openpyxl")
HAS_FASTCLUSTER = _has("fastcluster")
_CORE_OK = all([HAS_MPL, HAS_PANDAS, HAS_SCIPY])

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox,
    QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget,
    QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
    QTextEdit, QVBoxLayout, QFormLayout, QWidget,
)

# === CellPolariS v0.2 Step 5 — shared panel-status card =====================
from .panel_status_card import PanelStatusCard, PanelState, derive_state_from_context

# v0.1.4: robust file/folder opener — handles mapped Z: drives etc.
try:
    from .path_open_helper import open_file_in_default_app as _open_file_in_app
except Exception:                                                    # pragma: no cover
    _open_file_in_app = None

if HAS_PANDAS:
    import pandas as pd

# === CellPolariS layout-integration patch v1 ===
# Layout CSV validator — single source of truth for plate / channel
# metadata.  Falls back gracefully when the module isn't on the path.
try:
    from . import layout_schema as _layout_schema
    HAS_LAYOUT_SCHEMA = True
except ImportError:
    _layout_schema = None
    HAS_LAYOUT_SCHEMA = False

if HAS_SCIPY:
    from scipy.cluster.hierarchy import fcluster, leaves_list, linkage
    from scipy.signal import correlate, fftconvolve
    from scipy.spatial.distance import pdist

if HAS_FASTCLUSTER:
    import fastcluster

if HAS_OPENPYXL:
    from openpyxl import Workbook
    from openpyxl.styles import Font as XlFont, PatternFill, Alignment

if HAS_MPL:
    import matplotlib
    matplotlib.use("QtAgg")
    import matplotlib.pyplot as plt
    from matplotlib import cm
    from matplotlib import colors as mcolors
    from matplotlib import patches as mpatches
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigCanvas
    from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavToolbar
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D


# ══════════════════════════════════════════════════════════════════════════════
# §2  Constants & default configuration
# ══════════════════════════════════════════════════════════════════════════════

# ── Clustering constraints ────────────────────────────────────────────────────
MIN_CELLS_FOR_CLUSTERING  = 100    # Button is disabled below this threshold
MIN_CELLS_CLUSTER_DEFAULT = 10     # Minimum per-cluster to show in display
MIN_CELLS_PER_ANGLE       = 10     # Sparse angle bin removal threshold
GLOBAL_ROTATION_DEG       = 0      # Post-alignment global rotation offset

# ── Display defaults ──────────────────────────────────────────────────────────
NOISE_FLOOR_THRESHOLD_DEFAULT = -0.75
HEATMAP_DEFAULT_CMAP  = "viridis"
HEATMAP_DEFAULT_VMIN  = -0.5
HEATMAP_DEFAULT_VMAX  =  0.5

# ── CellPolariS standard filename fields (in parse order) ────────────────────
#  CURRENT standard name pattern (v0.2.2+):
#    {ExperimentID}_p{Position}_t{Timepoint}_z{ZSlice}_w{Channel}
#    e.g.  251210JN03_p0191_t00001_z001_w00.tif
#  After segmentation, cell crop names append `_C{NNNN}`:
#    251210JN03_p0191_t00001_z001_w00_C0001.tiff
#
#  LEGACY positional pattern (still supported for backward compatibility):
#    {ExperimentalID}_{CellLine}_{Condition}_{Position}_{Timepoint}_{ZSlice}_{Channel}
PARSER_FIELDS = [
    "ExperimentID",     # e.g. 251210JN03  — alphanumeric experiment id
    "Position",         # p<digits>        — well / field position
    "Timepoint",        # t<digits>        — time index
    "ZSlice",           # z<digits>        — z-slice index
    "Channel",          # w<digits>        — channel index
]

# ── CellPolariS 60-bin reference profile (Ward-aligned) ───────────────────────
REFERENCE_NORMALISED_60 = np.array([
    -0.156382, -0.175053, -0.194300, -0.211576, -0.224352, -0.230309,
    -0.228812, -0.226439, -0.228099, -0.231484, -0.234476, -0.236555,
    -0.241512, -0.249079, -0.247093, -0.233518, -0.216724, -0.199034,
    -0.182125, -0.172450, -0.160567, -0.123137, -0.075163, -0.025288,
     0.094730,  0.295888,  0.498465,  0.650188,  0.729099,  0.754353,
     0.750068,  0.729844,  0.661049,  0.501343,  0.297203,  0.113715,
     0.001738, -0.050250, -0.090827, -0.117162, -0.124455, -0.137572,
    -0.160222, -0.176191, -0.183366, -0.185171, -0.184863, -0.189559,
    -0.207973, -0.230813, -0.244348, -0.245548, -0.237704, -0.228698,
    -0.219880, -0.207892, -0.185775, -0.153468, -0.121673, -0.101900,
], dtype=np.float64)

# ── Palette helpers ───────────────────────────────────────────────────────────
_BASE_COLORS = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b",
    "#e377c2", "#7f7f7f", "#bcbd22", "#17becf", "#aec7e8", "#ffbb78",
    "#98df8a", "#ff9896", "#c5b0d5", "#c49c94", "#f7b6d2", "#c7c7c7",
    "#dbdb8d", "#9edae5",
]
_CLUSTER_PALETTE_XL = [
    "FFE6E6", "E6F3FF", "E6FFE6", "FFFFE6", "F0E6FF", "E6FFF0",
    "FFE6F0", "F0FFE6", "FFE0CC", "CCE0FF", "E0FFCC", "FFCCFF",
    "CCFFFF", "FFFFCC", "FFD9D9", "D9FFD9", "D9D9FF", "FFD9FF",
    "D9FFFF", "F5DEB3",
]


# ══════════════════════════════════════════════════════════════════════════════
# §3  Data models
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class InputFileSpec:
    """One angle-vs-intensity CSV file = one condition."""
    path: str
    condition_name: str


@dataclass
class ClusteringResult:
    """All outputs produced by the clustering worker thread."""
    angles: np.ndarray                      # sorted angle bin values (float)
    pivot: "pd.DataFrame"                   # cells × angle bins
    meta_df: "pd.DataFrame"                 # one row per cell, parsed metadata
    offsets: Dict[str, int]                 # cell_id → alignment offset (bins)
    linkage_matrix: np.ndarray
    leaf_order: np.ndarray                  # dendrogram leaf order indices
    cutoff: float
    target_clusters: int
    cluster_df: "pd.DataFrame"              # CellID, Cluster, HeatmapOrder
    cluster_info: Dict[int, Dict]           # cluster_id → {count, start, end, cells}
    cluster_labels: np.ndarray              # per-cell labels aligned to pivot.index
    cluster_counts: Dict[int, int]
    cluster_stats: Dict[int, Dict]          # mean_curve, std_curve, sem_curve, …
    parser_coverage: Dict[str, int]         # field → n_cells with that field parsed
    used_annotation_columns: List[str]      # extra columns merged from layout CSV
    sparse_angle_bins_removed: List[int]


# ══════════════════════════════════════════════════════════════════════════════
# §4  CellPolariS standard filename parser
#
#  Current standard format (v0.2.2+) — prefix-based tokens:
#    {ExperimentID}_p{Position}_t{Timepoint}_z{ZSlice}_w{Channel}
#    e.g.  251210JN03_p0191_t00001_z001_w00.tif
#  After segmentation, a cell-id suffix `_C{NNNN}` is appended.
#
#  Legacy positional format (still supported for backward compatibility):
#    {ExperimentalID}_{CellLine}_{Condition}_{Position}_{...optional...}
#
#  Parsing strategy:
#    Pass 1 — Detect prefix-based tokens (p…, t…, z…, w…) anywhere in the
#             filename.  Tokens that match these patterns are routed to
#             their dedicated slots and stripped from the positional pool.
#    Pass 2 — Whatever non-prefix tokens remain are filled positionally
#             into the legacy slots (ExperimentalID → CellLine → Condition).
#             The very first remaining token always populates `ExperimentID`
#             (mirrored to `ExperimentalID` for legacy users).
#    Pass 3 — Old-style optional fields (T\d+, Z\d+, C\d+) are scanned for
#             fallback if their prefix-based equivalents were absent.
#    Unknown leftover tokens are concatenated into `Suffix`.
# ══════════════════════════════════════════════════════════════════════════════

# Compiled regex patterns
# Current (prefix-based) tokens — case-insensitive
_RE_POS_NEW    = re.compile(r"^p(\d+)$",        re.IGNORECASE)
_RE_TP_NEW     = re.compile(r"^t(\d+)$",        re.IGNORECASE)
_RE_Z_NEW      = re.compile(r"^z(\d+)$",        re.IGNORECASE)
_RE_CH_NEW     = re.compile(r"^w(\d+)$",        re.IGNORECASE)
_RE_CELLID_NEW = re.compile(r"^C(\d+)$",        re.IGNORECASE)

# Legacy (old) optional-field patterns
_RE_TIMEPOINT = re.compile(r"^T\d{1,6}$",            re.IGNORECASE)
_RE_ZSLICE    = re.compile(r"^Z\d+$",                 re.IGNORECASE)
_RE_CHANNEL   = re.compile(r"^(?:C\d+|CH\d+)$",      re.IGNORECASE)
_RE_POSITION  = re.compile(r"^\d+[A-Za-z]$")          # e.g. 1A, 2B, 12C


def _parse_standard_cell_name(cell_name: str) -> Dict[str, str]:
    """
    Parse a CellPolariS-standard filename into its metadata fields.

    Returns a dict containing both the CURRENT field names (ExperimentID,
    Position, Timepoint, ZSlice, Channel) and the LEGACY ones (CellLine,
    Condition, ExperimentalID) for backward compatibility with downstream
    code that may still read either set.

    All values are strings; empty string means the field was not found.
    """
    base = os.path.basename(str(cell_name))
    stem = os.path.splitext(base)[0]

    # Tokenise on one or more underscores; ignore empty tokens
    tokens = [t for t in re.split(r"_+", stem) if t]

    out: Dict[str, str] = {
        "OriginalCellName": str(cell_name),
        "FileStem":         stem,
        # Current standard fields
        "ExperimentID":     "",
        "Position":         "",
        "Timepoint":        "",
        "ZSlice":           "",
        "Channel":          "",
        "CellID":           "",     # appended by segmentation (e.g. C0001)
        # Legacy aliases / fields kept for backward compatibility
        "ExperimentalID":   "",
        "CellLine":         "",
        "Condition":        "",
        "Suffix":           "",
    }

    if not tokens:
        return out

    # ── Pass 1: pick up prefix-based tokens anywhere in the name ─────────
    remaining: List[str] = []
    for tok in tokens:
        m = _RE_POS_NEW.match(tok)
        if m and not out["Position"]:
            out["Position"] = m.group(1)
            continue
        m = _RE_TP_NEW.match(tok)
        if m and not out["Timepoint"]:
            out["Timepoint"] = m.group(1)
            continue
        m = _RE_Z_NEW.match(tok)
        if m and not out["ZSlice"]:
            out["ZSlice"] = m.group(1)
            continue
        m = _RE_CH_NEW.match(tok)
        if m and not out["Channel"]:
            out["Channel"] = m.group(1)
            continue
        m = _RE_CELLID_NEW.match(tok)
        if m and not out["CellID"]:
            out["CellID"] = m.group(1)
            continue
        remaining.append(tok)

    # ── Pass 2: fill positional slots from the leftover tokens ───────────
    # First remaining token = ExperimentID (mirrored to ExperimentalID).
    # Subsequent tokens fill legacy CellLine and Condition slots if no
    # prefixed equivalents have already consumed them.
    positional_slots = ["ExperimentID", "CellLine", "Condition", "_LegacyPos"]
    suffix_parts: List[str] = []
    slot_idx = 0
    for tok in remaining:
        if slot_idx < len(positional_slots):
            slot = positional_slots[slot_idx]
            if slot == "_LegacyPos":
                # Only assign Position from a positional slot if no
                # prefix-style p<digits> was found.
                if not out["Position"]:
                    out["Position"] = tok
                else:
                    suffix_parts.append(tok)
            else:
                out[slot] = tok
            slot_idx += 1
        else:
            suffix_parts.append(tok)

    # Mirror ExperimentID → ExperimentalID for backward compatibility
    if out["ExperimentID"]:
        out["ExperimentalID"] = out["ExperimentID"]
    elif out["ExperimentalID"]:
        # Legacy callers may still set ExperimentalID elsewhere; mirror it.
        out["ExperimentID"] = out["ExperimentalID"]

    # ── Pass 3: legacy optional-field fallback (T001, Z3, C0001, …) ──────
    if not out["Timepoint"] or not out["ZSlice"] or not out["Channel"]:
        for tok in tokens:
            if not out["Timepoint"] and _RE_TIMEPOINT.match(tok):
                out["Timepoint"] = tok.upper()
            if not out["ZSlice"] and _RE_ZSLICE.match(tok):
                out["ZSlice"] = tok.upper()
            if not out["Channel"] and _RE_CHANNEL.match(tok):
                out["Channel"] = tok.upper()

    out["Suffix"] = "_".join(suffix_parts)
    return out


def _clean_text(val: object) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and np.isnan(val):
        return ""
    return str(val).strip()


def _derive_condition_name(csv_path: str) -> str:
    """
    Auto-generate a condition name from the CSV file path.
    If the stem is a generic CellPolariS output name, use the parent folder name.
    """
    p = Path(csv_path)
    stem = p.stem
    generic_stems = {
        "angle_vs_avg_intensity",
        "angle_vs_avg_intensity_1st_norm",
        "angle_vs_avg_intensity_1st_normalization",
        "angle_vs_intensity",
        "intensities",
        "output",
    }
    if stem.lower() in generic_stems:
        return p.parent.name or stem
    return stem


def _make_unique_cell_ids(base_ids: Sequence[str]) -> List[str]:
    """Deduplicate cell IDs by appending a counter suffix if needed."""
    seen: Dict[str, int] = {}
    out: List[str] = []
    for base in base_ids:
        k = _clean_text(base) or "Cell"
        seen[k] = seen.get(k, 0) + 1
        out.append(k if seen[k] == 1 else f"{k}__dup{seen[k]:03d}")
    return out


# ══════════════════════════════════════════════════════════════════════════════
# §5  CSV input loading  (multi-format, robust auto-detection)
#
#  Supported formats
#  ─────────────────
#  Format A — Standard CellPolariS wide table (angle rows):
#      Column 0 = angle values, remaining columns = cell IDs (intensities)
#      First column ≥85% numeric → identified as angle rows.
#
#  Format B — Cell-row wide table:
#      One row per cell, column headers are angle values (0-359).
#      ≥8 columns with numeric angle headers → identified as cell-row.
#
#  Format C — Long table (CellID / Angle / Intensity columns):
#      Column name matching for CellID, Angle, and Intensity fields.
# ══════════════════════════════════════════════════════════════════════════════

def _is_angle_header(val: object) -> bool:
    try:
        x = float(str(val).strip())
        return 0.0 <= x <= 359.9
    except Exception:
        return False


def _match_column(columns: Sequence, names: Sequence[str]) -> Optional[object]:
    target = {n.strip().lower() for n in names}
    for col in columns:
        if str(col).strip().lower() in target:
            return col
    return None


def _load_profile_csv_robust(path: str) -> Tuple[str, "pd.DataFrame"]:
    """
    Load one angle-vs-intensity CSV.

    Returns (format_label, long_df) where long_df has columns:
        OrigID  — cell identifier string
        Angle   — angle in degrees (float)
        Intensity — raw intensity value (float)
    """
    if not HAS_PANDAS:
        raise RuntimeError("pandas is required to read clustering input CSV files.")

    df = pd.read_csv(path)
    df = df.dropna(axis=0, how="all").dropna(axis=1, how="all")
    if df.empty:
        raise ValueError(f"Empty CSV file: {os.path.basename(path)}")

    # ── Format A: angle-row wide table ───────────────────────────────────────
    first_col = df.columns[0]
    first_vals = pd.to_numeric(df[first_col], errors="coerce")
    if df.shape[1] >= 2 and first_vals.notna().mean() >= 0.85:
        long_df = df.melt(id_vars=[first_col], var_name="OrigID", value_name="Intensity")
        long_df.rename(columns={first_col: "Angle"}, inplace=True)
        long_df["Angle"]     = pd.to_numeric(long_df["Angle"],     errors="coerce")
        long_df["Intensity"] = pd.to_numeric(long_df["Intensity"], errors="coerce")
        long_df.dropna(subset=["OrigID", "Angle", "Intensity"], inplace=True)
        if not long_df.empty:
            return "angle_rows", long_df[["OrigID", "Angle", "Intensity"]].copy()

    # ── Format B: cell-row wide table ────────────────────────────────────────
    angle_cols = [col for col in df.columns if _is_angle_header(col)]
    if len(angle_cols) >= 8:
        non_angle = [col for col in df.columns if col not in angle_cols]
        preferred = _match_column(non_angle, [
            "CellID", "Cell_ID", "Cell", "ID", "OrigID", "OriginalCellID",
            "Original_CellID", "Filename", "File", "Name",
        ])
        id_col = preferred if preferred is not None else (non_angle[0] if non_angle else None)
        if id_col is None:
            df = df.copy()
            df["OrigID"] = [f"Cell_{i+1:05d}" for i in range(len(df))]
            id_col = "OrigID"

        long_df = df.melt(id_vars=[id_col], value_vars=angle_cols,
                          var_name="Angle", value_name="Intensity")
        long_df.rename(columns={id_col: "OrigID"}, inplace=True)
        long_df["Angle"]     = pd.to_numeric(long_df["Angle"],     errors="coerce")
        long_df["Intensity"] = pd.to_numeric(long_df["Intensity"], errors="coerce")
        long_df.dropna(subset=["OrigID", "Angle", "Intensity"], inplace=True)
        if not long_df.empty:
            return "cell_rows", long_df[["OrigID", "Angle", "Intensity"]].copy()

    # ── Format C: long table ─────────────────────────────────────────────────
    cols = list(df.columns)
    cell_col = _match_column(cols, [
        "CellID", "Cell_ID", "Cell", "ID", "OrigID", "OriginalCellID", "Original_CellID",
    ])
    angle_col = _match_column(cols, [
        "Angle", "Angle_deg", "Angle (degrees)", "Degrees", "Theta",
    ])
    intensity_col = _match_column(cols, [
        "Intensity", "AvgIntensity", "AverageIntensity", "Avg_Intensity",
        "MeanIntensity", "Value", "Signal", "Sum Intensity", "SumIntensity",
    ])
    if cell_col is not None and angle_col is not None and intensity_col is not None:
        long_df = df[[cell_col, angle_col, intensity_col]].copy()
        long_df.columns = ["OrigID", "Angle", "Intensity"]
        long_df["Angle"]     = pd.to_numeric(long_df["Angle"],     errors="coerce")
        long_df["Intensity"] = pd.to_numeric(long_df["Intensity"], errors="coerce")
        long_df.dropna(subset=["OrigID", "Angle", "Intensity"], inplace=True)
        if not long_df.empty:
            return "long", long_df[["OrigID", "Angle", "Intensity"]].copy()

    raise ValueError(
        f"Unsupported CSV format: {os.path.basename(path)}\n"
        "Expected one of:\n"
        "  A) CellPolariS angle-row wide table (angles in first column)\n"
        "  B) Cell-row wide table (cells in rows, angle headers as columns)\n"
        "  C) Long table with CellID / Angle / Intensity columns"
    )


def _preview_input_csv(path: str) -> Tuple[int, str, List[str]]:
    """Quick preview: return (n_cells, format, sample_ids[:3])."""
    fmt, df_long = _load_profile_csv_robust(path)
    df_long = df_long.copy()
    df_long["OrigID"] = df_long["OrigID"].astype(str).str.strip()
    df_long = df_long[~df_long["OrigID"].str.upper().str.startswith("REFERENCE_")]
    cells = list(dict.fromkeys(df_long["OrigID"].tolist()))
    return len(cells), fmt, cells[:3]


def _prepare_combined_long_dataset(
    file_specs: Sequence[InputFileSpec],
) -> Tuple["pd.DataFrame", "pd.DataFrame", Dict[str, int], List[Tuple[str, str]]]:
    """
    Load all input files into one combined long DataFrame.

    Returns
    -------
    df_long   : CellID / OrigID / Angle / Intensity / InputCondition / InputFile
    meta_df   : one row per unique CellID with all parsed metadata fields
    coverage  : {field: n_cells_with_that_field_non_empty}
    fmt_info  : [(filename, format_label), …]
    """
    loaded_frames: List[Tuple[InputFileSpec, str, "pd.DataFrame"]] = []
    meta_rows: List[Dict[str, str]] = []
    meta_keys: List[Tuple[str, str]] = []   # (path, orig_id)
    base_ids: List[str] = []
    fmt_info: List[Tuple[str, str]] = []

    for spec in file_specs:
        fmt, df_long = _load_profile_csv_robust(spec.path)
        fmt_info.append((os.path.basename(spec.path), fmt))

        df_long = df_long.copy()
        df_long["OrigID"] = df_long["OrigID"].astype(str).str.strip()
        # Drop CellPolariS reference cells
        df_long = df_long[~df_long["OrigID"].str.upper().str.startswith("REFERENCE_")]
        if df_long.empty:
            raise ValueError(f"No non-reference cells found in {os.path.basename(spec.path)}")

        loaded_frames.append((spec, fmt, df_long))

        for orig_id in list(dict.fromkeys(df_long["OrigID"].tolist())):
            parsed = _parse_standard_cell_name(str(orig_id))
            meta_rows.append({
                "InputPath":      spec.path,
                "InputFile":      os.path.basename(spec.path),
                "InputCondition": spec.condition_name,
                **parsed,
            })
            meta_keys.append((spec.path, str(orig_id)))
            base_ids.append(
                f"{spec.condition_name}::{parsed['FileStem'] or str(orig_id)}"
            )

    # Ensure unique CellIDs across all files/conditions
    unique_ids = _make_unique_cell_ids(base_ids)
    key_to_cellid: Dict[Tuple[str, str], str] = {}
    for key, row, uid in zip(meta_keys, meta_rows, unique_ids):
        row["CellID"] = uid
        key_to_cellid[key] = uid

    all_long: List["pd.DataFrame"] = []
    for spec, _fmt, df_long in loaded_frames:
        df_long = df_long.copy()
        df_long["CellID"]         = [key_to_cellid[(spec.path, str(x))] for x in df_long["OrigID"]]
        df_long["InputCondition"] = spec.condition_name
        df_long["InputFile"]      = os.path.basename(spec.path)
        df_long["Angle"]          = pd.to_numeric(df_long["Angle"],     errors="coerce")
        df_long["Intensity"]      = pd.to_numeric(df_long["Intensity"], errors="coerce")
        df_long.dropna(subset=["CellID", "Angle", "Intensity"], inplace=True)
        all_long.append(df_long[["CellID", "OrigID", "Angle", "Intensity",
                                  "InputCondition", "InputFile"]])

    df_all = pd.concat(all_long, ignore_index=True)
    meta_df = pd.DataFrame(meta_rows)

    # Parser coverage: how many cells have each field non-empty
    coverage: Dict[str, int] = {}
    for field in PARSER_FIELDS:
        if field in meta_df.columns:
            coverage[field] = int(
                meta_df[field].fillna("").astype(str).str.strip().ne("").sum()
            )
        else:
            coverage[field] = 0

    return df_all, meta_df, coverage, fmt_info


def _merge_layout_annotations(
    meta_df: "pd.DataFrame",
    layout_df: Optional["pd.DataFrame"],
    join_keys: Sequence[str],
) -> Tuple["pd.DataFrame", List[str]]:
    """Merge extra annotation columns from a layout CSV into meta_df."""
    if layout_df is None or layout_df.empty:
        return meta_df.copy(), []

    join_keys = [k for k in join_keys if k in meta_df.columns and k in layout_df.columns]
    if not join_keys:
        raise ValueError(
            "Layout CSV is loaded but none of the selected join keys exist in both tables."
        )

    left  = meta_df.copy()
    right = layout_df.copy()
    for k in join_keys:
        left[k]  = left[k].fillna("").astype(str).str.strip()
        right[k] = right[k].fillna("").astype(str).str.strip()

    if right.duplicated(subset=join_keys, keep=False).any():
        raise ValueError(
            f"Layout CSV has duplicated rows for the join keys "
            f"({right.duplicated(subset=join_keys).sum()} duplicates)."
        )

    extra_cols = [c for c in right.columns if c not in join_keys]
    if not extra_cols:
        raise ValueError(
            "Layout CSV has no extra annotation columns beyond the selected join keys."
        )

    merged = left.merge(right, how="left", on=join_keys, suffixes=("", "_layout"))
    return merged, extra_cols


# ══════════════════════════════════════════════════════════════════════════════
# §6  Clustering pipeline functions
# ══════════════════════════════════════════════════════════════════════════════

# §6.1  6-degree binning ──────────────────────────────────────────────────────
def _bin_to_6deg(df_long: "pd.DataFrame") -> "pd.DataFrame":
    """Bin raw angles (any resolution) into 6-degree bins [0, 6, 12, …, 354]."""
    bins       = np.arange(0, 366, 6)
    bin_labels = np.arange(0, 360, 6)
    df = df_long.copy()
    df["Angle_Bin"] = pd.cut(df["Angle"], bins=bins, labels=bin_labels, include_lowest=True)
    df = df.dropna(subset=["Angle_Bin"]).copy()
    df["Angle_Bin"] = df["Angle_Bin"].astype(float).astype(int)
    out = (
        df.groupby(["CellID", "InputCondition", "Angle_Bin"], observed=True)["Intensity"]
        .mean()
        .reset_index()
    )
    return out


# §6.2  Per-cell percentile normalisation ─────────────────────────────────────
def _percentile_normalize_group(x: "pd.Series") -> "pd.Series":
    """(x − mean) / (P98 − P2)   per cell."""
    mean_val = x.mean()
    p98 = np.percentile(x, 98)
    p2  = np.percentile(x, 2)
    rng = p98 - p2
    if rng == 0 or np.isnan(rng):
        return pd.Series(np.zeros(len(x)), index=x.index)
    return (x - mean_val) / rng


def _normalise_binned(df_binned: "pd.DataFrame") -> "pd.DataFrame":
    df = df_binned.copy()
    df["Intensity"] = (
        df.groupby("CellID", observed=True)["Intensity"]
        .transform(_percentile_normalize_group)
    )
    return df


# §6.3  FFT cross-correlation alignment ───────────────────────────────────────
def _build_reference_6deg() -> np.ndarray:
    """Shift the CellPolariS 60-bin reference so its peak is at bin index 15 (90°)."""
    ref       = REFERENCE_NORMALISED_60.copy()
    target_bin = 90 // 6   # bin index 15
    peak_bin   = int(np.argmax(ref))
    shift      = target_bin - peak_bin
    return np.roll(ref, shift)


def _calculate_offsets(df_binned_norm: "pd.DataFrame",
                        ref_6deg: np.ndarray) -> Dict[str, int]:
    """Compute per-cell rotational offsets via FFT cross-correlation."""
    all_bins = np.arange(0, 360, 6)
    pivot = (
        df_binned_norm.pivot(index="CellID", columns="Angle_Bin", values="Intensity")
        .reindex(columns=all_bins, fill_value=0)
        .fillna(0)
    )
    cell_ids    = pivot.index.tolist()
    data_matrix = pivot.values.astype(np.float64)
    ref         = ref_6deg.astype(np.float64)
    offsets: Dict[str, int] = {}
    for i, series in enumerate(data_matrix):
        xcorr = fftconvolve(ref, series[::-1], mode="full")
        offsets[cell_ids[i]] = int(xcorr.argmax() - (len(ref) - 1))
    return offsets


def _apply_offsets(df_binned_norm: "pd.DataFrame",
                    offsets: Dict[str, int]) -> "pd.DataFrame":
    aligned = df_binned_norm.copy()
    offset_map = aligned["CellID"].map(offsets).fillna(0).astype(int)
    aligned["Angle_Bin"] = (aligned["Angle_Bin"] + offset_map * 6 + GLOBAL_ROTATION_DEG) % 360
    return aligned


# §6.4  Pivot matrix preparation ─────────────────────────────────────────────
def _prepare_pivot(df_aligned: "pd.DataFrame") -> Tuple["pd.DataFrame", List[int]]:
    """
    Build the cells × angle_bins pivot matrix.
    Removes angle bins covered by fewer than MIN_CELLS_PER_ANGLE cells.
    """
    df_grp = (
        df_aligned.groupby(["CellID", "InputCondition", "Angle_Bin"], observed=True)["Intensity"]
        .mean()
        .reset_index()
    )
    pivot = df_grp.pivot(index="CellID", columns="Angle_Bin", values="Intensity").fillna(0)
    all_bins = np.arange(0, 360, 6)
    for b in set(all_bins) - set(pivot.columns):
        pivot[b] = 0
    pivot = pivot.reindex(columns=sorted(pivot.columns))

    non_zero     = (pivot != 0).sum(axis=0)
    valid_bins   = list(non_zero[non_zero >= MIN_CELLS_PER_ANGLE].index)
    removed_bins = [int(b) for b in pivot.columns if b not in valid_bins]
    pivot        = pivot[valid_bins]
    return pivot, removed_bins


# §6.5  Ward hierarchical clustering ─────────────────────────────────────────
def _compute_linkage(pivot: "pd.DataFrame") -> np.ndarray:
    """Compute Ward linkage.  Uses fastcluster if available (5-10× faster)."""
    data = pivot.values.astype(np.float64)
    n = len(pivot)
    if n < MIN_CELLS_FOR_CLUSTERING:
        raise ValueError(
            f"Clustering requires at least {MIN_CELLS_FOR_CLUSTERING} cells. Found {n}."
        )
    if HAS_FASTCLUSTER:
        return fastcluster.linkage_vector(data, method="ward", metric="euclidean")
    return linkage(pdist(data, metric="euclidean"), method="ward")


def _find_cutoff(linkage_matrix: np.ndarray, n_desired: int) -> float:
    """Binary search for the smallest cutoff that yields ≤ n_desired clusters."""
    max_d = float(linkage_matrix[:, 2].max())
    for pct in range(1, 100):
        cutoff = max_d * pct / 100.0
        n = len(np.unique(fcluster(linkage_matrix, cutoff, criterion="distance")))
        if n <= int(n_desired):
            return float(cutoff)
    return max_d * 0.5


def _extract_clusters(
    linkage_matrix: np.ndarray,
    pivot: "pd.DataFrame",
    cutoff: float,
) -> Tuple["pd.DataFrame", Dict[int, Dict], np.ndarray, np.ndarray]:
    """
    Cut the dendrogram at cutoff and assign position-based cluster IDs.
    Clusters are numbered 1, 2, 3, … in dendrogram leaf order (left-to-right).
    """
    dendro_order   = leaves_list(linkage_matrix)
    ordered_cells  = pivot.index[dendro_order]
    raw_labels     = fcluster(linkage_matrix, cutoff, criterion="distance")
    ordered_labels = raw_labels[dendro_order]

    # Relabel so cluster IDs reflect left-to-right dendrogram order
    first_occ: Dict[int, int] = {}
    for lbl in ordered_labels:
        if int(lbl) not in first_occ:
            first_occ[int(lbl)] = len(first_occ)
    rename = {orig: pos + 1 for orig, pos in first_occ.items()}
    pos_labels      = np.array([rename[int(lbl)] for lbl in ordered_labels], dtype=int)
    labels_by_index = np.array([rename[int(lbl)] for lbl in raw_labels],    dtype=int)

    cluster_df = pd.DataFrame({
        "CellID":       ordered_cells,
        "Cluster":      pos_labels,
        "HeatmapOrder": np.arange(1, len(ordered_cells) + 1),
    })

    cluster_info: Dict[int, Dict] = {}
    for cid in sorted(cluster_df["Cluster"].unique()):
        block = cluster_df[cluster_df["Cluster"] == cid]
        cluster_info[int(cid)] = {
            "count": int(len(block)),
            "start": int(block["HeatmapOrder"].min()),
            "end":   int(block["HeatmapOrder"].max()),
            "cells": block["CellID"].tolist(),
        }

    return cluster_df, cluster_info, dendro_order.astype(int), labels_by_index


# §6.6  Per-cluster statistics ────────────────────────────────────────────────
def _compute_cluster_stats(
    pivot: "pd.DataFrame",
    cluster_df: "pd.DataFrame",
    cluster_info: Dict[int, Dict],
) -> Dict[int, Dict]:
    """
    Compute mean, SD, and SEM curves for each cluster.

    Returns dict: cluster_id → {n_cells, mean_curve, std_curve, sem_curve, angles, cells}
    """
    angles = np.array(sorted(pivot.columns), dtype=float)
    stats: Dict[int, Dict] = {}
    for cid in sorted(cluster_info.keys()):
        cells = [c for c in cluster_df[cluster_df["Cluster"] == cid]["CellID"].tolist()
                 if c in pivot.index]
        if not cells:
            continue
        mat = pivot.loc[cells, angles].values.astype(float)
        n          = int(len(cells))
        mean_curve = np.nanmean(mat, axis=0)
        std_curve  = np.nanstd(mat,  axis=0)
        sem_curve  = std_curve / math.sqrt(n) if n > 1 else np.zeros_like(std_curve)
        stats[int(cid)] = {
            "n_cells":    n,
            "mean_curve": mean_curve,
            "std_curve":  std_curve,
            "sem_curve":  sem_curve,
            "angles":     angles.copy(),
            "cells":      cells,
        }
    return stats


# ══════════════════════════════════════════════════════════════════════════════
# §7  Display analysis helpers
# ══════════════════════════════════════════════════════════════════════════════

# §7.1  Cluster filtering ─────────────────────────────────────────────────────
def _filter_display_clusters(
    cluster_stats: Dict[int, Dict],
    min_cells_per_cluster: int,
    noise_floor_threshold: float,
) -> Tuple[List[int], List[Tuple[int, int]], List[Tuple[int, float]]]:
    """
    Apply display filters:
        1) Remove clusters with fewer than min_cells_per_cluster cells.
        2) Remove clusters whose mean curve minimum is below noise_floor_threshold.

    Returns (valid_clusters, excluded_small, excluded_noise).
    """
    all_clusters = sorted(cluster_stats.keys())
    valid: List[int] = []
    excluded_small: List[Tuple[int, int]] = []
    for cid in all_clusters:
        n = int(cluster_stats[cid]["n_cells"])
        if n >= int(min_cells_per_cluster):
            valid.append(int(cid))
        else:
            excluded_small.append((int(cid), n))

    keep: List[int] = []
    excluded_noise: List[Tuple[int, float]] = []
    for cid in valid:
        curve_min = float(np.min(cluster_stats[cid]["mean_curve"]))
        if curve_min < float(noise_floor_threshold):
            excluded_noise.append((int(cid), curve_min))
        else:
            keep.append(int(cid))

    return keep, excluded_small, excluded_noise


# §7.2  Sequential cross-correlation path ─────────────────────────────────────
def _build_cross_correlation_matrix(
    cluster_stats: Dict[int, Dict],
    valid_clusters: List[int],
) -> np.ndarray:
    """Build n×n cross-correlation matrix for the valid clusters."""
    n = len(valid_clusters)
    mat = np.zeros((n, n), dtype=float)
    for i, ci in enumerate(valid_clusters):
        for j, cj in enumerate(valid_clusters):
            a = np.asarray(cluster_stats[ci]["mean_curve"], dtype=float)
            b = np.asarray(cluster_stats[cj]["mean_curve"], dtype=float)
            xc   = correlate(a, b, mode="full")
            norm = np.linalg.norm(a) * np.linalg.norm(b)
            mat[i, j] = float(xc.max() / norm) if norm > 0 else 0.0
    return mat


def _find_sequential_path(
    corr_mat: np.ndarray,
    unique_clusters: List[int],
    start: int,
) -> Tuple[List[int], List[float]]:
    """Greedy nearest-neighbour sequential path through the correlation matrix."""
    if not unique_clusters:
        return [], []
    idx_map = {c: i for i, c in enumerate(unique_clusters)}
    cur   = int(start)
    path  = [cur]
    corrs = [1.0]
    used  = {cur}
    while len(path) < len(unique_clusters):
        row      = corr_mat[idx_map[cur]]
        best_val = -np.inf
        best_c   = None
        for c in unique_clusters:
            if c in used:
                continue
            if row[idx_map[c]] > best_val:
                best_val = float(row[idx_map[c]])
                best_c   = int(c)
        if best_c is None:
            break
        path.append(best_c)
        corrs.append(float(best_val))
        used.add(best_c)
        cur = best_c
    return path, corrs


def _run_display_analysis(
    cluster_stats: Dict[int, Dict],
    min_cells_per_cluster: int,
    noise_floor_threshold: float,
    starting_cluster: int,
) -> Tuple[List[int], List[Tuple[int, int]], List[Tuple[int, float]],
           np.ndarray, List[int], List[float]]:
    """
    Full display analysis pipeline.

    Returns
    -------
    valid_clusters    : list of cluster IDs passing all filters
    excluded_small    : [(cid, n_cells), …]
    excluded_noise    : [(cid, min_mean_value), …]
    corr_matrix       : n_valid × n_valid cross-correlation array
    sequential_path   : ordered list of cluster IDs for sequential grid
    sequential_corrs  : correlation values along the path
    """
    valid, ex_small, ex_noise = _filter_display_clusters(
        cluster_stats, min_cells_per_cluster, noise_floor_threshold
    )

    if not valid:
        empty = np.zeros((0, 0), dtype=float)
        return valid, ex_small, ex_noise, empty, [], []

    corr_mat = _build_cross_correlation_matrix(cluster_stats, valid)

    start = int(starting_cluster) if int(starting_cluster) in valid else valid[0]
    seq_path, seq_corrs = _find_sequential_path(corr_mat, valid, start)

    return valid, ex_small, ex_noise, corr_mat, seq_path, seq_corrs


def _cluster_display_row_order(
    leaf_order: np.ndarray,
    cluster_labels: np.ndarray,
    display_order: Sequence[int],
) -> np.ndarray:
    """Re-order leaf indices so clusters appear in the requested display_order."""
    ordered_labels = cluster_labels[leaf_order]
    blocks: List[np.ndarray] = []
    for cid in display_order:
        mask = ordered_labels == int(cid)
        if np.any(mask):
            blocks.append(leaf_order[mask])
    if not blocks:
        return np.asarray(leaf_order, dtype=int)
    return np.concatenate(blocks).astype(int)


# ══════════════════════════════════════════════════════════════════════════════
# §8  Visualization drawing functions
# ══════════════════════════════════════════════════════════════════════════════

def _category_color_map(values: Iterable[object]) -> Dict[str, str]:
    """Assign a distinct colour to each unique non-empty category value."""
    cats = [v for v in pd.Series(list(values)).fillna("").astype(str).tolist() if v != ""]
    uniq = list(dict.fromkeys(cats))
    if not uniq:
        return {"": "#303F4F"}
    cmap = cm.get_cmap("tab20", max(3, len(uniq)))
    out: Dict[str, str] = {"": "#303F4F"}
    for i, cat in enumerate(uniq):
        out[cat] = mcolors.to_hex(cmap(i))
    return out


def _rgba_bar(series: "pd.Series", cmap_dict: Dict[str, str]) -> np.ndarray:
    vals = series.fillna("").astype(str).tolist()
    rgba = np.array([mcolors.to_rgba(cmap_dict.get(v, "#303F4F")) for v in vals], dtype=float)
    return rgba.reshape(len(vals), 1, 4)


# §8.1  Cluster heatmap ───────────────────────────────────────────────────────
def draw_cluster_heatmap(
    fig: "Figure",
    result: "ClusteringResult",
    display_order: List[int],
    cluster_colors: Dict[int, str],
    annotation_columns: List[str],
    colormap: str,
    vmin: float,
    vmax: float,
    show_legends: bool,
):
    """
    Draw the main cluster heatmap into *fig*.

    Layout: [cluster bar] [annotation bars] [heatmap] [colorbar] [legend]
    """
    row_order       = _cluster_display_row_order(result.leaf_order, result.cluster_labels, display_order)
    matrix          = result.pivot.values[row_order]
    ordered_meta    = result.meta_df.set_index("CellID").loc[result.pivot.index].iloc[row_order].reset_index()
    ordered_clusters = result.cluster_labels[row_order]

    fig.clear()

    anno_cols = [
        c for c in annotation_columns
        if c in ordered_meta.columns
        and ordered_meta[c].fillna("").astype(str).str.strip().nunique() > 1
    ]

    n_anno   = 1 + len(anno_cols)
    col_widths = [0.22] * n_anno + [9.0, 0.32, 2.8]
    gs = fig.add_gridspec(1, len(col_widths), width_ratios=col_widths, wspace=0.03)

    # ── Cluster colour bar ────────────────────────────────────────────────────
    ax_cluster = fig.add_subplot(gs[0, 0])
    cluster_rgba = np.array(
        [mcolors.to_rgba(cluster_colors.get(int(c), "#607080")) for c in ordered_clusters],
        dtype=float,
    ).reshape(len(ordered_clusters), 1, 4)
    ax_cluster.imshow(cluster_rgba, aspect="auto", interpolation="nearest")
    ax_cluster.set_xticks([]); ax_cluster.set_yticks([])
    ax_cluster.set_title("Cluster", fontsize=7)

    legend_maps: Dict[str, Dict[str, str]] = {
        "Cluster": {
            f"C{cid}  n={result.cluster_counts.get(int(cid), 0)}":
            cluster_colors.get(int(cid), "#607080")
            for cid in display_order
        }
    }

    # ── Annotation bars ───────────────────────────────────────────────────────
    for i, col in enumerate(anno_cols, start=1):
        ax_a = fig.add_subplot(gs[0, i])
        cmap_dict = _category_color_map(ordered_meta[col])
        legend_maps[col] = {k: v for k, v in cmap_dict.items() if k != ""}
        ax_a.imshow(_rgba_bar(ordered_meta[col], cmap_dict), aspect="auto", interpolation="nearest")
        ax_a.set_xticks([]); ax_a.set_yticks([])
        ax_a.set_title(col, fontsize=7)

    # ── Heatmap ───────────────────────────────────────────────────────────────
    ax_hm = fig.add_subplot(gs[0, n_anno])
    cax   = fig.add_subplot(gs[0, n_anno + 1])
    ax_lg = fig.add_subplot(gs[0, n_anno + 2])

    im = ax_hm.imshow(
        matrix, aspect="auto", interpolation="nearest",
        cmap=colormap, vmin=vmin, vmax=vmax,
    )

    # Angle x-tick labels
    angles  = np.array(sorted(result.pivot.columns), dtype=float)
    n_ticks = min(12, len(angles))
    step    = max(1, len(angles) // n_ticks)
    tick_idx = np.arange(0, len(angles), step, dtype=int)
    ax_hm.set_xticks(tick_idx)
    ax_hm.set_xticklabels(
        [f"{int(round(angles[i]))}" for i in tick_idx],
        rotation=45, ha="right", fontsize=6,
    )
    ax_hm.set_yticks([])
    ax_hm.set_xlabel("Angle (degrees)", fontsize=8)
    ax_hm.set_ylabel(f"Cells  (n = {matrix.shape[0]})", fontsize=8)
    ax_hm.set_title(
        f"CellPolariS Clustering  |  target ≤ {result.target_clusters}  "
        f"→  {len(result.cluster_info)} clusters  |  cutoff = {result.cutoff:.3f}",
        fontsize=9,
    )

    # Cluster boundary lines and labels
    start = 0
    mids: Dict[int, float] = {}
    boundaries: List[float] = []
    for cid in display_order:
        size = int(np.sum(ordered_clusters == int(cid)))
        if size == 0:
            continue
        end = start + size
        mids[int(cid)] = (start + end - 1) / 2.0
        boundaries.append(end - 0.5)
        start = end

    for y in boundaries[:-1]:
        ax_hm.axhline(y, color="white", lw=1.0, alpha=0.9)

    x_right = len(angles) - 0.5
    for cid, mid in mids.items():
        ax_hm.text(
            x_right, mid, f"C{cid}",
            ha="right", va="center", fontsize=6, color="white",
            bbox=dict(boxstyle="round,pad=0.15",
                      facecolor=cluster_colors.get(cid, "#607080"),
                      edgecolor="none", alpha=0.85),
        )

    # Colorbar
    cb = fig.colorbar(im, cax=cax)
    cb.ax.tick_params(labelsize=6)
    cax.set_title("Norm.\nIntensity", fontsize=7)

    # Legend
    ax_lg.axis("off")
    if show_legends:
        _draw_legend_axis(ax_lg, legend_maps)

    fig.tight_layout(pad=0.4)


# §8.2  Publication grid (sequential or manual order) ─────────────────────────
def draw_publication_grid(
    fig: "Figure",
    result: "ClusteringResult",
    cluster_order: List[int],
    cluster_colors: Dict[int, str],
    show_cluster_number: bool,
):
    """
    Draw the mean-curve publication grid.
    Each sub-panel shows the mean curve for one cluster (no SD — clean style).
    """
    n = len(cluster_order)
    if n == 0:
        return

    n_cols = min(5, n)
    n_rows = math.ceil(n / n_cols)

    fig.clear()
    fig.patch.set_facecolor("white")

    angles = np.array(sorted(result.pivot.columns), dtype=float)
    norm_a = angles / 360.0 * 2 * np.pi  # for polar if needed, but keep Cartesian

    axes = fig.subplots(n_rows, n_cols, squeeze=False)

    for idx, cid in enumerate(cluster_order):
        row = idx // n_cols
        col = idx %  n_cols
        ax  = axes[row][col]

        st = result.cluster_stats.get(int(cid))
        if st is None:
            ax.axis("off")
            continue

        color = cluster_colors.get(int(cid), "#1f77b4")
        ax.plot(angles, st["mean_curve"], color=color, lw=1.5)
        ax.set_ylim(-1.0, 1.0)
        ax.set_xlim(0, 354)
        ax.axhline(0, color="#AAAAAA", lw=0.5, ls="--")

        # Minimal spine style
        for spine in ["top", "right"]:
            ax.spines[spine].set_visible(False)
        ax.spines["bottom"].set_linewidth(0.5)
        ax.spines["left"].set_linewidth(0.5)
        ax.set_xticks([0, 90, 180, 270, 354])
        ax.set_xticklabels(["0", "", "180", "", "354"], fontsize=5)
        ax.set_yticks([-1, 0, 1])
        ax.set_yticklabels(["-1", "0", "1"], fontsize=5)

        if show_cluster_number:
            ax.text(0.04, 0.94, f"C{cid}  n={st['n_cells']}",
                    transform=ax.transAxes, fontsize=6,
                    va="top", ha="left", color=color, fontweight="bold")

    # Hide unused subplots
    for idx in range(n, n_rows * n_cols):
        axes[idx // n_cols][idx % n_cols].axis("off")

    fig.suptitle("Sequential Cluster Grid", fontsize=10, fontweight="bold", y=1.01)
    fig.tight_layout(pad=0.3, h_pad=0.4, w_pad=0.4)


# §8.3  Per-cluster mean ± SD panel ───────────────────────────────────────────
def draw_per_cluster_panel(
    fig: "Figure",
    result: "ClusteringResult",
    cluster_id: int,
    cluster_color: str,
    show_sd: bool,
    show_sem: bool,
    show_individual_traces: bool,
    y_min: float = -1.2,
    y_max: float =  1.2,
):
    """
    Draw the per-cluster detail panel:
        • Individual cell traces (light, optional)
        • Mean curve (bold)
        • ±SD shaded band (optional)
        • ±SEM shaded band (optional, narrower/different colour)

    Panel title includes cluster ID, cell count, and error band type shown.
    """
    fig.clear()
    fig.patch.set_facecolor("white")

    st = result.cluster_stats.get(int(cluster_id))
    if st is None:
        ax = fig.add_subplot(111)
        ax.text(0.5, 0.5, f"No data for Cluster {cluster_id}",
                ha="center", va="center", transform=ax.transAxes)
        return

    ax      = fig.add_subplot(111)
    angles  = st["angles"]
    mean    = st["mean_curve"]
    sd      = st["std_curve"]
    sem     = st["sem_curve"]
    n_cells = st["n_cells"]
    color   = cluster_color

    # ── Individual cell traces ────────────────────────────────────────────────
    if show_individual_traces and st["cells"]:
        cells = st["cells"]
        mat   = result.pivot.loc[
            [c for c in cells if c in result.pivot.index],
            angles
        ].values.astype(float)
        for row in mat:
            ax.plot(angles, row, color=color, alpha=0.08, lw=0.5, zorder=1)

    # ── ±SD band ─────────────────────────────────────────────────────────────
    if show_sd:
        ax.fill_between(
            angles, mean - sd, mean + sd,
            color=color, alpha=0.18, label="±SD", zorder=2,
        )

    # ── ±SEM band ────────────────────────────────────────────────────────────
    if show_sem and not show_sd:
        ax.fill_between(
            angles, mean - sem, mean + sem,
            color=color, alpha=0.30, label="±SEM", zorder=2,
        )
    elif show_sem and show_sd:
        ax.fill_between(
            angles, mean - sem, mean + sem,
            color="white", alpha=0.35, label="±SEM", zorder=3,
        )

    # ── Mean curve ───────────────────────────────────────────────────────────
    ax.plot(angles, mean, color=color, lw=2.0, label="Mean", zorder=4)
    ax.axhline(0, color="#888888", lw=0.6, ls="--", zorder=0)

    # ── Axis formatting ───────────────────────────────────────────────────────
    ax.set_xlim(float(angles[0]), float(angles[-1]))
    ax.set_ylim(y_min, y_max)
    ax.set_xlabel("Angle (degrees)", fontsize=10)
    ax.set_ylabel("Normalised Intensity", fontsize=10)

    error_labels = []
    if show_sd:  error_labels.append("±SD")
    if show_sem: error_labels.append("±SEM")
    error_str = "  ".join(error_labels) if error_labels else "mean only"

    ax.set_title(
        f"Cluster {cluster_id}  —  {n_cells} cells  |  {error_str}",
        fontsize=11, fontweight="bold",
    )

    ax.set_xticks(np.arange(0, 360, 60))
    ax.set_yticks(np.arange(-1.0, 1.5, 0.5))
    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_linewidth(0.8)
    ax.spines["left"].set_linewidth(0.8)

    if show_sd or show_sem:
        ax.legend(fontsize=8, loc="upper right", framealpha=0.5)

    fig.tight_layout(pad=0.8)


# §8.4  Legend helper ─────────────────────────────────────────────────────────
def _draw_legend_axis(ax, legend_maps: Dict[str, Dict[str, str]]):
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    y = 0.98
    for section, mapping in legend_maps.items():
        if not mapping:
            continue
        ax.text(0.02, y, section, fontsize=7, fontweight="bold", va="top", ha="left")
        y -= 0.04
        for label, color in list(mapping.items())[:18]:
            ax.add_patch(
                mpatches.Rectangle((0.02, y - 0.012), 0.035, 0.020,
                                   facecolor=color, edgecolor="none")
            )
            ax.text(0.07, y, str(label), fontsize=6, va="center", ha="left")
            y -= 0.028
            if y < 0.06:
                break
        y -= 0.02
        if y < 0.08:
            break


# ══════════════════════════════════════════════════════════════════════════════
# §9  Output filename builder  (CellPolariS standard naming)
#
#  Output filenames include the metadata fields that were successfully parsed
#  from the input file names.  This ensures outputs carry the same identifiers
#  as the CellPolariS standard:
#
#    CellPolariS_{ExperimentalID}_{CellLine}_{Condition}_{N}clusters_{timestamp}
#
#  Fields that were not found (empty) are omitted from the name.
# ══════════════════════════════════════════════════════════════════════════════

def _build_output_stem(result: "ClusteringResult", extra_tag: str = "") -> str:
    """
    Build a CellPolariS-standard output filename stem using the metadata
    that was parsed from the input file names.

    Example:
        CellPolariS_251009SP02_MCF7_CTRL_5clusters_20260428_142513
    """
    meta  = result.meta_df
    parts = ["CellPolariS"]

    def _most_common(col: str) -> str:
        if col not in meta.columns:
            return ""
        vals = meta[col].fillna("").astype(str).str.strip()
        vals = vals[vals != ""]
        return vals.mode()[0] if not vals.empty else ""

    # Prefer the current CellPolariS standard field (ExperimentID); fall
    # back to the legacy positional fields (ExperimentalID/CellLine/
    # Condition) so older datasets still get descriptive filenames.
    primary_order = ["ExperimentID", "ExperimentalID", "CellLine", "Condition"]
    seen: set = set()
    for field in primary_order:
        val = _most_common(field)
        if val and val not in seen:
            parts.append(val)
            seen.add(val)

    n_clusters = len(result.cluster_info)
    parts.append(f"{n_clusters}clusters")

    if extra_tag:
        parts.append(extra_tag)

    parts.append(datetime.now().strftime("%Y%m%d_%H%M%S"))
    return "_".join(parts)


# ══════════════════════════════════════════════════════════════════════════════
# §10  Background worker thread
# ══════════════════════════════════════════════════════════════════════════════

class ClusteringWorker(QThread):
    """Runs the full CellPolariS clustering pipeline on a background thread."""

    progress = pyqtSignal(int)
    log      = pyqtSignal(str, str)
    done     = pyqtSignal(object)
    error    = pyqtSignal(str)

    def __init__(
        self,
        file_specs: Sequence[InputFileSpec],
        target_clusters: int,
        layout_path: str,
        layout_join_keys: Sequence[str],
    ):
        super().__init__()
        self._file_specs       = list(file_specs)
        self._target_clusters  = int(target_clusters)
        self._layout_path      = layout_path.strip()
        self._layout_join_keys = list(layout_join_keys)

    def run(self):
        try:
            if not _CORE_OK:
                raise RuntimeError(
                    "Missing required packages. Please install: pandas, scipy, matplotlib"
                )

            # ── 1. Load & parse ───────────────────────────────────────────────
            self.progress.emit(5)
            self.log.emit("Loading angle-vs-intensity CSV files…", "#7ECFA0")
            df_long, meta_raw, coverage, fmt_info = _prepare_combined_long_dataset(
                self._file_specs
            )
            n_cells = int(df_long["CellID"].nunique())
            for fname, fmt in fmt_info:
                self.log.emit(f"  {fname}  →  format: {fmt}", "#5ABEFF")
            self.log.emit(
                f"Loaded {n_cells} non-reference cells  "
                f"({len(df_long)} angle measurements).",
                "#00C9A7",
            )

            if n_cells < MIN_CELLS_FOR_CLUSTERING:
                raise ValueError(
                    f"Clustering requires at least {MIN_CELLS_FOR_CLUSTERING} cells. "
                    f"Found {n_cells}."
                )

            # ── 2. 6-degree binning ───────────────────────────────────────────
            self.progress.emit(18)
            self.log.emit("Binning angles to 6-degree bins…", "#7ECFA0")
            df_binned = _bin_to_6deg(df_long)

            # ── 3. Per-cell percentile normalisation ──────────────────────────
            self.progress.emit(30)
            self.log.emit("Applying percentile normalisation  (x-mean)/(P98-P2)…", "#7ECFA0")
            df_norm = _normalise_binned(df_binned)

            # ── 4. FFT cross-correlation alignment ────────────────────────────
            self.progress.emit(44)
            self.log.emit(
                "Building CellPolariS 60-bin reference and computing FFT alignment…",
                "#7ECFA0",
            )
            ref_6deg = _build_reference_6deg()
            offsets  = _calculate_offsets(df_norm, ref_6deg)

            self.progress.emit(56)
            self.log.emit("Applying alignment offsets…", "#7ECFA0")
            df_aligned = _apply_offsets(df_norm, offsets)
            df_aligned.sort_values(["InputCondition", "CellID", "Angle_Bin"], inplace=True)

            # ── 5. Pivot matrix ───────────────────────────────────────────────
            self.progress.emit(66)
            self.log.emit("Preparing aligned pivot matrix…", "#7ECFA0")
            pivot, removed_bins = _prepare_pivot(df_aligned)
            self.log.emit(
                f"Pivot: {pivot.shape[0]} cells × {pivot.shape[1]} angle bins.  "
                f"Sparse bins removed: {len(removed_bins)}",
                "#00C9A7",
            )

            # ── 6. Optional layout annotation merge ───────────────────────────
            meta_df = meta_raw.set_index("CellID").loc[pivot.index].reset_index()
            used_layout_cols: List[str] = []

            if self._layout_path:
                self.progress.emit(72)
                self.log.emit("Loading optional layout annotation CSV…", "#7ECFA0")
                # === CellPolariS layout-integration patch v1 ===
                # Re-validate at runtime so the worker is independent of
                # the GUI.  Falls back to plain read_csv if layout_schema
                # is not on the path.
                try:
                    from . import layout_schema as _ls
                    layout_df = _ls.load_layout_csv(self._layout_path)
                except ImportError:
                    layout_df = pd.read_csv(self._layout_path)
                meta_df, used_layout_cols = _merge_layout_annotations(
                    meta_df, layout_df, self._layout_join_keys
                )
                meta_df = meta_df.set_index("CellID").loc[pivot.index].reset_index()
                self.log.emit(
                    f"Merged layout annotations via keys: "
                    f"{', '.join(self._layout_join_keys)}  "
                    f"Extra columns: {', '.join(used_layout_cols)}",
                    "#00C9A7",
                )

            # ── 7. Ward hierarchical clustering ───────────────────────────────
            self.progress.emit(78)
            approx_gb = pivot.shape[0] * (pivot.shape[0] - 1) / 2 * 8 / (1024 ** 3)
            algo = "fastcluster" if HAS_FASTCLUSTER else "scipy"
            self.log.emit(
                f"Running Ward clustering via {algo}  "
                f"(~{approx_gb:.2f} GB condensed distance matrix)…",
                "#7ECFA0",
            )
            linkage_matrix = _compute_linkage(pivot)

            # ── 8. Cut dendrogram ─────────────────────────────────────────────
            self.progress.emit(90)
            cutoff = _find_cutoff(linkage_matrix, self._target_clusters)
            cluster_df, cluster_info, leaf_order, cluster_labels = _extract_clusters(
                linkage_matrix, pivot, cutoff
            )
            cluster_stats  = _compute_cluster_stats(pivot, cluster_df, cluster_info)
            cluster_counts = {int(cid): int(info["count"]) for cid, info in cluster_info.items()}
            actual_n       = len(cluster_info)
            self.log.emit(
                f"Cutoff = {cutoff:.4f}  →  {actual_n} cluster(s)  "
                f"(target ≤ {self._target_clusters}).",
                "#00C9A7",
            )
            for cid in sorted(cluster_counts.keys()):
                self.log.emit(
                    f"  Cluster {cid:3d}:  {cluster_counts[cid]:6d} cells",
                    "#5ABEFF",
                )

            # ── 9. Package result ─────────────────────────────────────────────
            res = ClusteringResult(
                angles                   = np.array(sorted(pivot.columns), dtype=float),
                pivot                    = pivot,
                meta_df                  = meta_df,
                offsets                  = offsets,
                linkage_matrix           = linkage_matrix,
                leaf_order               = leaf_order,
                cutoff                   = float(cutoff),
                target_clusters          = int(self._target_clusters),
                cluster_df               = cluster_df,
                cluster_info             = cluster_info,
                cluster_labels           = cluster_labels,
                cluster_counts           = cluster_counts,
                cluster_stats            = cluster_stats,
                parser_coverage          = coverage,
                used_annotation_columns  = used_layout_cols,
                sparse_angle_bins_removed = [int(x) for x in removed_bins],
            )
            self.progress.emit(100)
            self.done.emit(res)

        except Exception:
            self.error.emit(traceback.format_exc())


# ══════════════════════════════════════════════════════════════════════════════
# §11  Qt styling & widget helpers
# ══════════════════════════════════════════════════════════════════════════════

PANEL_STYLE = """
QWidget {
    background: #0F1923;
    color: #E2EAF0;
    font-family: 'Segoe UI', 'SF Pro Display', 'Helvetica Neue', sans-serif;
    font-size: 13px;
}
QScrollArea { border: none; background: transparent; }
QLineEdit {
    background: #162030; border: 1.5px solid #2A3A4A;
    border-radius: 7px; padding: 6px 10px; color: #E2EAF0;
    font-size: 13px;
}
QLineEdit:focus { border-color: #00C9A7; }
QLineEdit::placeholder { color: #3A5060; }
QComboBox {
    background: #162030; border: 1.5px solid #2A3A4A;
    border-radius: 7px; padding: 5px 10px; color: #E2EAF0;
    font-size: 13px; min-height: 22px;
}
QComboBox:hover { border-color: #00C9A7; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow {
    border-left: 5px solid transparent; border-right: 5px solid transparent;
    border-top: 6px solid #00C9A7; width: 0; height: 0; margin-right: 6px;
}
QComboBox QAbstractItemView {
    background: #162030; border: 1.5px solid #00C9A7; color: #E2EAF0;
    selection-background-color: #00C9A7; selection-color: #0F1923;
    font-size: 13px; outline: 0; padding: 4px;
}
QComboBox QAbstractItemView::item {
    background: #162030; color: #E2EAF0;
    padding: 6px 10px; min-height: 22px; border: none;
}
QComboBox QAbstractItemView::item:hover {
    background: #1E3040; color: #00C9A7;
}
QComboBox QAbstractItemView::item:selected {
    background: #00C9A7; color: #0F1923;
}
QCheckBox { spacing: 8px; color: #B0C4D8; font-size: 13px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 4px;
    border: 2px solid #2A3A4A; background: #162030;
}
QCheckBox::indicator:checked { background: #00C9A7; border-color: #00C9A7; }
QSpinBox, QDoubleSpinBox {
    background: #162030; border: 1.5px solid #2A3A4A;
    border-radius: 7px; padding: 5px 8px; color: #E2EAF0;
    font-size: 13px;
}
QSpinBox:focus, QDoubleSpinBox:focus { border-color: #00C9A7; }
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    background: #2A3A4A; border: none; border-radius: 2px; width: 14px;
}
QGroupBox {
    border: 1.5px solid #1E3040; border-radius: 10px;
    margin-top: 14px; padding: 12px; font-size: 12px; font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin; subcontrol-position: top left;
    padding: 0 8px; left: 12px; top: -1px; color: #00C9A7;
    font-size: 11px; font-weight: 700; letter-spacing: 1.5px;
}
QTextEdit {
    background: #0A1018; border: 1.5px solid #1E2E3E; border-radius: 8px;
    padding: 8px; color: #7ECFA0;
    font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
    font-size: 12px;
}
QTableWidget {
    background: #0D1820; border: 1px solid #1A2A3A;
    border-radius: 8px; gridline-color: #1A2A3A;
    color: #E2EAF0; font-size: 12px;
}
QTableWidget::item { padding: 6px; }
QHeaderView::section {
    background: #131E2A; color: #00C9A7; font-size: 11px;
    font-weight: 700; letter-spacing: 1px; padding: 7px;
    border: none; border-right: 1px solid #1A2A3A;
}
QListWidget {
    background: #0D1820; border: 1px solid #1A2A3A; border-radius: 8px;
    font-size: 12px;
}
QListWidget::item { padding: 6px; border-bottom: 1px solid #1A2A3A; }
QListWidget::item:selected { background: #1A3A50; color: #00C9A7; }
QProgressBar {
    background: #1A2A3A; border: none; border-radius: 5px; height: 8px;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 #00C9A7, stop:1 #0088FF);
    border-radius: 5px;
}
QTabWidget::pane { border: 1px solid #1A2A3A; background: #0A1018; }
QTabBar::tab {
    background: #111A24; color: #6A8AAF; padding: 8px 20px;
    border: 1px solid #1A2A3A; border-bottom: none;
    border-top-left-radius: 6px; border-top-right-radius: 6px;
    font-size: 12px; font-weight: 600;
}
QTabBar::tab:selected { background: #0A1018; color: #00C9A7; }
QTabBar::tab:hover:!selected { background: #162030; color: #B0C4D8; }
QSplitter::handle { background: #1A2A3A; }
QSplitter::handle:hover { background: #00C9A7; }
QToolTip {
    background: #0A1520; color: #00C9A7; border: 1px solid #00C9A7;
    border-radius: 5px; padding: 4px 8px; font-size: 12px;
}
QScrollBar:vertical { background: #0F1923; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #2E4057; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #00C9A7; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


# ── Combo-box popup fix ─────────────────────────────────────────────────────
# On Windows, QComboBox paints each row of its drop-down popup with the
# native Vista/Win11 item delegate, which ignores most QSS properties — so
# the popup renders white-on-white and the items become invisible.  Swapping
# in QStyledItemDelegate forces Qt's own paint path, which respects the QSS
# rules above (the ``QComboBox QAbstractItemView::item …`` selectors).  We
# also pin a per-widget stylesheet copy of those rules so the fix survives
# when this panel is hosted inside an app whose global QSS lacks the
# item-level selectors.
_COMBO_POPUP_QSS = """
QComboBox QAbstractItemView{
    background:#162030; border:1.5px solid #00C9A7;
    color:#E2EAF0; selection-background-color:#00C9A7;
    selection-color:#0F1923; outline:0; padding:4px;
}
QComboBox QAbstractItemView::item{
    background:#162030; color:#E2EAF0;
    padding:6px 10px; min-height:22px; border:none;
}
QComboBox QAbstractItemView::item:hover{
    background:#1E3040; color:#00C9A7;
}
QComboBox QAbstractItemView::item:selected{
    background:#00C9A7; color:#0F1923;
}
"""


def _polish_combo(combo: QComboBox) -> None:
    """Make a QComboBox drop-down honour the dark theme on every platform.

    Call once, right after constructing a QComboBox.  Safe to call multiple
    times — each call simply re-installs the styled delegate and re-applies
    the popup QSS to the widget.
    """
    combo.setItemDelegate(QStyledItemDelegate(combo))
    existing = combo.styleSheet() or ""
    if _COMBO_POPUP_QSS.strip() not in existing:
        combo.setStyleSheet(existing + _COMBO_POPUP_QSS)


def _sec_label(text: str) -> QLabel:
    """Styled section label.

    v3.1.4 — Unified with every other panel: white, 13px, 800 weight,
    1px letter-spacing.  Was previously teal (#00C9A7) at 11px.
    """
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;padding-bottom:3px;"
    )
    return lbl


def _field_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet("color:#9AB4C8;font-size:13px;background:transparent;")
    return lbl


def _hint_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet("color:#5A7088;font-size:12px;background:transparent;font-style:italic;")
    lbl.setWordWrap(True)
    return lbl


def _divider() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.Shape.HLine)
    f.setStyleSheet("color:#1E3040;background:#1E3040;")
    f.setFixedHeight(1)
    return f


def _compact_form() -> "QFormLayout":
    """
    Compact, narrow-safe form layout.

    Uses WrapAllRows so the input field always lands directly below its
    label.  This makes every input visible regardless of how narrow the
    sidebar is dragged — the widget never gets clipped or hidden, which
    was a layout problem with the older QGridLayout-based field rows.
    """
    form = QFormLayout()
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    form.setHorizontalSpacing(8)
    form.setVerticalSpacing(4)
    form.setContentsMargins(0, 0, 0, 0)
    return form


def _side_form() -> "QFormLayout":
    """
    Side-by-side compact form layout — label LEFT, input RIGHT on the
    same row.  Used everywhere we want to save vertical space and keep
    settings tightly grouped.  The input column is allowed to grow; the
    label column stays compact.
    """
    form = QFormLayout()
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    form.setHorizontalSpacing(10)
    form.setVerticalSpacing(6)
    form.setContentsMargins(0, 0, 0, 0)
    return form


# ── Collapsible accordion card (matches polarity / morphology panels) ────────
class _AccordionHeader(QFrame):
    """Clickable header strip used by :class:`CollapsibleCard`."""
    clicked = pyqtSignal()

    def mousePressEvent(self, ev):  # type: ignore[override]
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)


class CollapsibleCard(QFrame):
    """
    Animated accordion card for optional / advanced disclosures.

    Mirrors the implementation in polarity_panel / morphology_panel so the
    Clustering tab looks visually identical to the rest of the pipeline.
    """

    def __init__(self, title: str, body: QWidget, *,
                 right_hint: str = "",
                 start_expanded: bool = False,
                 accent: str = "#00C9A7") -> None:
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

        self._header = _AccordionHeader()
        self._header.setObjectName("CollapsibleHeader")
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setStyleSheet(
            """
            QFrame#CollapsibleHeader {
                background: transparent; border: none;
                border-top-left-radius: 12px;
                border-top-right-radius: 12px;
            }
            QFrame#CollapsibleHeader:hover {
                background: rgba(0, 201, 167, 0.06);
            }
            """
        )
        hl = QHBoxLayout(self._header)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(10)

        self._arrow = QLabel("▾" if start_expanded else "▸")
        self._arrow.setFixedWidth(14)
        self._arrow.setStyleSheet(
            f"color:{accent};font-size:12px;font-weight:800;background:transparent;"
        )
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            "color:#E2EAF0;font-size:13px;font-weight:800;"
            "letter-spacing:1px;background:transparent;"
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

        self._body_wrap = QFrame()
        self._body_wrap.setStyleSheet("background: transparent; border: none;")
        bw = QVBoxLayout(self._body_wrap)
        bw.setContentsMargins(14, 4, 14, 12)
        bw.setSpacing(8)
        bw.addWidget(body)
        outer.addWidget(self._body_wrap)

        self._anim = QPropertyAnimation(self._body_wrap, b"maximumHeight", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.finished.connect(self._on_anim_finished)

        self._body_wrap.setMaximumHeight(16777215 if start_expanded else 0)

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
        if self._expanded:
            self._body_wrap.setMaximumHeight(16777215)


def _settings_section(title: str) -> QFrame:
    """
    Lightweight settings sub-section with a WHITE title (matches all the
    other panels in the suite).  Returns a QFrame with an inner vertical
    layout so widgets can be appended via ``.layout()``.  Used for the
    dynamic per-visualization control groups.
    """
    f = QFrame()
    f.setObjectName("SettingsSection")
    f.setStyleSheet(
        "QFrame#SettingsSection{background:#131E2A;border:1px solid #1E3040;"
        "border-radius:12px;}"
    )
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 12, 14, 12)
    v.setSpacing(8)
    head = QLabel(title.upper())
    head.setStyleSheet(
        "color:#E2EAF0;font-size:13px;font-weight:800;"
        "letter-spacing:1px;background:transparent;"
    )
    v.addWidget(head)
    return f


def _mode_chip(text: str, col: str = "#00C9A7") -> QLabel:
    """Read-only mode indicator chip — matches Polarity / Morphology panels."""
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"color:{col};background:{col}15;border:1.5px solid {col}55;"
        f"border-radius:14px;padding:5px 14px;font-size:12px;font-weight:600;"
        "letter-spacing:0.5px;"
    )
    return lbl


# Colour tokens — kept in sync with the rest of the suite
_COL_FIXED = "#F0A500"   # amber  — fixed cell
_COL_LIVE  = "#00C9A7"   # teal   — live cell
_COL_WARN  = "#FF6B6B"
_COL_INFO  = "#7ECFA0"
_COL_DIM   = "#3A5060"


class _PrimaryButton(QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(38)
        self.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #00C9A7, stop:1 #0088FF);
                color: #0A1520; border: none; border-radius: 8px;
                padding: 8px 22px; font-weight: 700; font-size: 13px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #19DFC0, stop:1 #2FA3FF);
            }
            QPushButton:disabled { background: #26384A; color: #6C8498; }
        """)


class _SecondaryButton(QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(32)
        self.setStyleSheet("""
            QPushButton {
                background: transparent; color: #7ECFA0;
                border: 1.3px solid #00C9A7; border-radius: 7px;
                padding: 5px 14px; font-weight: 600; font-size: 12px;
            }
            QPushButton:hover { background: #0C2530; color: #00E6C0; border-color: #00E6C0; }
            QPushButton:disabled { color: #496170; border-color: #355162; }
        """)


class _MplCanvas(QWidget):
    """Matplotlib figure with toolbar and placeholder label."""

    def __init__(self, figsize: Tuple[float, float] = (7.0, 5.0),
                 placeholder: str = "Generate a plot"):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background:#0D1620;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.fig    = Figure(figsize=figsize, facecolor="white", dpi=100)
        self.canvas = FigCanvas(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.toolbar = NavToolbar(self.canvas, self)
        self.toolbar.setFixedHeight(30)
        self.toolbar.setStyleSheet(
            "QToolBar { background:#131E2A; border:none; border-bottom:1px solid #1A2A3A;"
            " padding:1px 4px; spacing:2px; }"
            "QToolButton { background:#1A2A3A; color:#7ECFA0; border-radius:3px;"
            " padding:2px 4px; margin:1px; font-size:10px; min-width:22px; }"
            "QToolButton:hover { background:#00C9A7; color:#0A1520; }"
        )

        self._placeholder = QLabel(placeholder)
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder.setStyleSheet(
            "color:#3A5870;font-size:14px;background:#0D1620;"
            "border-radius:6px;padding:24px;line-height:1.5;"
        )
        self._placeholder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        lay.addWidget(self.toolbar)
        lay.addWidget(self._placeholder, 1)
        lay.addWidget(self.canvas, 1)
        self.canvas.hide()
        self._has_content = False

    def show_plot(self):
        if not self._has_content:
            self._placeholder.hide()
            self.canvas.show()
            self._has_content = True

    def show_placeholder(self, text: str):
        self.fig.clear()
        self.canvas.hide()
        self._placeholder.setText(text)
        self._placeholder.show()
        self._has_content = False

    def clear(self):
        self.fig.clear()
        self.canvas.draw_idle()


class _SidebarScroll(QScrollArea):
    """Left-panel scroll area for controls.

    BUGFIX (v3.1.1):  the previous version capped the sidebar at
    ``setMaximumWidth(620)`` with ``ScrollBarAlwaysOff`` for horizontal.
    Result: dragging the splitter handle past ~620 px did nothing
    (the sidebar refused to grow), and any control whose intrinsic width
    exceeded that — spinbox up/down arrows, the colormap dropdown
    chevron, the tail of long labels — was simply clipped on the right
    edge with no way to reach it.  Now the sidebar honours the splitter
    drag freely, and a horizontal scrollbar appears on demand for the
    unusual case where content still exceeds the visible width.
    """

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        # Show horizontal scrollbar only when needed (was: AlwaysOff).
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # Keep a sensible minimum so the sidebar doesn't collapse to a
        # sliver, but DO NOT cap it — the user controls width via the
        # splitter handle.
        self.setMinimumWidth(420)
        self.setStyleSheet(
            "QScrollArea { border:none; background:#0D1620;"
            " border-right:1px solid #1A2A3A; }"
        )
        self._content = QWidget()
        self._content.setStyleSheet("background:#0D1620;")
        self._lay = QVBoxLayout(self._content)
        self._lay.setContentsMargins(16, 14, 16, 14)
        self._lay.setSpacing(8)
        self.setWidget(self._content)

    def add(self, widget: QWidget):
        self._lay.addWidget(widget)

    def stretch(self):
        self._lay.addStretch()


# ── Per-mode QTabWidget stylesheets ───────────────────────────────────────────
_TAB_STYLE_FIXED = """
QTabWidget::pane{border:1.5px solid #1E3040;border-radius:9px;background:#0A1018;}
QTabBar::tab{background:#0D1820;color:#3A5060;border:1px solid #1A2A3A;
    border-bottom:none;border-top-left-radius:8px;border-top-right-radius:8px;
    padding:8px 20px;font-size:13px;font-weight:600;margin-right:3px;}
QTabBar::tab:selected{background:#162030;color:#F0A500;
    border-color:#F0A50055;border-bottom:2px solid #F0A500;}
QTabBar::tab:hover:!selected{color:#F0C050;background:#131E2A;}
"""
_TAB_STYLE_LIVE = """
QTabWidget::pane{border:1.5px solid #1E3040;border-radius:9px;background:#0A1018;}
QTabBar::tab{background:#0D1820;color:#3A5060;border:1px solid #1A2A3A;
    border-bottom:none;border-top-left-radius:8px;border-top-right-radius:8px;
    padding:8px 20px;font-size:13px;font-weight:600;margin-right:3px;}
QTabBar::tab:selected{background:#162030;color:#00C9A7;
    border-color:#00C9A755;border-bottom:2px solid #00C9A7;}
QTabBar::tab:hover:!selected{color:#7ECFA0;background:#131E2A;}
"""


# ══════════════════════════════════════════════════════════════════════════════
# §12  Main ClusteringPanel widget
# ══════════════════════════════════════════════════════════════════════════════

class ClusteringPanel(QWidget):
    """
    Complete CellPolariS clustering GUI panel.

    Sections of the left sidebar (controls):
        §12.1  Input files
        §12.2  Clustering settings
        §12.3  Advanced annotation options
        §12.4  Visualization controls
        §12.5  Save / export

    Right panel tabs:
        🧩 Cluster Heatmap     — annotated heatmap with cluster order
        📚 Sequential Grid     — publication grid of mean curves
        📈 Per-Cluster  ± SD   — mean ± SD/SEM detail for a selected cluster
    """

    def __init__(self, console=None, ctx=None, parent=None):
        super().__init__(parent)
        self.setStyleSheet(PANEL_STYLE)

        self._console = console
        self._ctx     = ctx
        self._worker: Optional[ClusteringWorker] = None
        self._result:  Optional[ClusteringResult] = None

        # Connect to the pipeline context so polarity output auto-wires in
        if ctx is not None:
            try:
                ctx.state_changed.connect(self._on_state_changed)
            except Exception:
                pass  # ctx without state_changed signal — graceful no-op

        # Display state
        self._display_order: List[int] = []
        self._cluster_colors: Dict[int, str] = {}
        self._layout_extra_columns: List[str] = []
        self._input_preview_total_cells: int = 0

        # Post-clustering display analysis
        self._valid_display_clusters: List[int] = []
        self._excluded_small: List[Tuple[int, int]] = []
        self._excluded_noise: List[Tuple[int, float]] = []
        self._crosscorr_matrix: np.ndarray = np.zeros((0, 0), dtype=float)
        self._sequential_clusters: List[int] = []
        self._sequential_corrs: List[float] = []

        # ── Live cell imaging state (§12.6) ──────────────────────────────────
        # Each entry: (timepoint_label, csv_path) – sorted by timepoint at plot time
        self._live_left_files:  List[Tuple[str, str]] = []
        self._live_right_files: List[Tuple[str, str]] = []
        self._live_hemi_summary_path:  str = ""   # Polarity_Hemisphere_Summary CSV
        self._live_polarity_norm_path: str = ""   # Polarity_Summary_1st_Normalization CSV

        # Active analysis mode — "fixed" or "live"
        self._mode: str = "fixed"

        self._build_ui()
        self._fixed_only_widgets = [
            w for w in [
                getattr(self, '_grp_input', None),
                getattr(self, '_grp_clustering', None),
                getattr(self, '_grp_advanced', None),
                getattr(self, '_grp_viz', None),
            ] if w is not None
        ]
        self._live_only_widgets = [
            w for w in [getattr(self, '_grp_live_cell', None)] if w is not None
        ]
        self._common_widgets = [
            w for w in [getattr(self, '_grp_save', None)] if w is not None
        ]

    # ── §12.0  Top-level UI skeleton ─────────────────────────────────────────
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Header (intentionally minimal) ─────────────────────────────────
        # Per the v0.2.2 polish: the panel name lives in the host topbar,
        # the active mode is already shown by the global indicator there,
        # and the previous italic subtitle duplicated text that appears
        # elsewhere.  We keep an invisible header strip purely so the
        # vertical rhythm matches Polarity / Morphology pages.
        # === CellPolariS single-header patch v2 ===
        # Hidden placeholders kept for backwards compatibility with helper
        # methods that still poke at them.  They never render.
        self._subtitle_lbl = QLabel("")
        self._subtitle_lbl.setVisible(False)
        self._chip_mode = _mode_chip("● Fixed Cell", _COL_FIXED)
        self._chip_mode.setVisible(False)
        self._btn_mode_fixed = QPushButton()
        self._btn_mode_fixed.setVisible(False)
        self._btn_mode_live  = QPushButton()
        self._btn_mode_live.setVisible(False)
        self._mode_badge     = QLabel()
        self._mode_badge.setVisible(False)

        # ── Pipeline connection banner ─────────────────────────────────────
        # Shown automatically when PolarityPanel completes; hidden until then.
        self._conn_banner = QLabel()
        self._conn_banner.setVisible(False)
        self._conn_banner.setWordWrap(True)
        self._conn_banner.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._conn_banner.setContentsMargins(20, 0, 20, 0)
        outer.addWidget(self._conn_banner)

        # ── Step 5: shared status card wrapped in ACCESS FOLDER ────────────
        # Matches the Setup / Segmentation / Polarity / Morphology pattern:
        # the input/output path summary is tucked into a collapsed section
        # at the top of the page so the workflow controls dominate.
        self._panel_status_card = PanelStatusCard(
            stage_label="Clustering",
            subtitle="Group cells by angular polarity, layout metadata, and channel signal.",
            input_label="POLARITY CSV",
            output_label="CLUSTERS",
        )
        self._access_folder_section = CollapsibleCard(
            title="ACCESS FOLDER (optional)",
            body=self._panel_status_card,
            right_hint="Show / hide input & cluster output paths",
            start_expanded=False,
        )
        _csc_wrap = QFrame()
        _csc_wrap.setStyleSheet("background:transparent;")
        _csc_lay = QVBoxLayout(_csc_wrap)
        _csc_lay.setContentsMargins(20, 12, 20, 6)
        _csc_lay.setSpacing(0)
        _csc_lay.addWidget(self._access_folder_section)
        outer.addWidget(_csc_wrap)

        # Main splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        outer.addWidget(splitter, 1)

        sidebar = _SidebarScroll()
        self._build_controls(sidebar)
        splitter.addWidget(sidebar)

        right = self._build_right_panel()
        splitter.addWidget(right)
        # Default split: ~560 px sidebar so spinbox arrows and dropdown
        # chevrons are visible out of the box at typical desktop scales.
        # Stretch factor (0, 1) ensures all extra width on resize goes to
        # the visualisation pane, not the controls column.
        splitter.setSizes([560, 1000])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        # Log bar
        log_bar = QFrame()
        log_bar.setStyleSheet("QFrame{background:#090E14;border-top:1px solid #1A2A3A;}")
        log_bar.setFixedHeight(82)
        lb = QHBoxLayout(log_bar)
        lb.setContentsMargins(14, 7, 14, 7)
        lb.setSpacing(10)
        lbl_log = QLabel("LOG")
        lbl_log.setStyleSheet(
            "color:#00C9A7;font-size:10px;font-weight:700;"
            "letter-spacing:2.5px;background:transparent;"
        )
        lbl_log.setFixedWidth(38)
        self._log_txt = QTextEdit()
        self._log_txt.setReadOnly(True)
        self._log_txt.setStyleSheet(
            "QTextEdit{background:#080E16;border:none;border-radius:5px;"
            "padding:6px;color:#7ECFA0;font-family:'Cascadia Code','Consolas',monospace;"
            "font-size:11px;}"
        )
        btn_clear_log = QPushButton("✕")
        btn_clear_log.setFixedSize(24, 24)
        btn_clear_log.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear_log.setStyleSheet(
            "QPushButton{background:transparent;color:#3A5060;border:1px solid #2A3A4A;"
            "border-radius:5px;font-size:11px;}"
            "QPushButton:hover{color:#FF6B6B;border-color:#FF6B6B;}"
        )
        btn_clear_log.clicked.connect(self._log_txt.clear)
        lb.addWidget(lbl_log)
        lb.addWidget(self._log_txt, 1)
        lb.addWidget(btn_clear_log)
        outer.addWidget(log_bar)

        if not _CORE_OK:
            self._log("Missing required packages. Install: pandas scipy matplotlib", "#FF6B6B")

        # ── Apply initial mode AFTER both sidebar and right panel exist ───────
        self._apply_mode_ui("fixed")

    def _build_right_panel(self) -> QWidget:
        right = QWidget()
        right.setStyleSheet("background:#0A1018;")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 8, 8, 8)
        rl.setSpacing(8)

        self._tabs_stack = QStackedWidget()

        # ── PAGE 0 — Fixed Cell (3 tabs) ─────────────────────────────────────
        self._tabs_fixed = QTabWidget()
        self._tabs_fixed.setStyleSheet(_TAB_STYLE_FIXED)

        self._canvas_heatmap = _MplCanvas(
            figsize=(9.0, 6.8),
            placeholder=(
                "Run clustering to generate the heatmap.\n\n"
                "Requirements:\n"
                "  • One or more Angle_vs_Avg_Intensity CSV files\n"
                f"  • At least {MIN_CELLS_FOR_CLUSTERING} non-reference cells"
            ),
        )
        tab_hm = QWidget()
        QVBoxLayout(tab_hm).addWidget(self._canvas_heatmap)
        tab_hm.layout().setContentsMargins(0, 0, 0, 0)
        self._tabs_fixed.addTab(tab_hm, "🧩  Cluster Heatmap")

        self._canvas_grid = _MplCanvas(
            figsize=(8.5, 6.2),
            placeholder="Run clustering to generate the angle cluster profile grid.",
        )
        tab_grid = QWidget()
        QVBoxLayout(tab_grid).addWidget(self._canvas_grid)
        tab_grid.layout().setContentsMargins(0, 0, 0, 0)
        self._tabs_fixed.addTab(tab_grid, "📚  Angle Cluster Profile")

        self._canvas_cluster_detail = _MplCanvas(
            figsize=(5.5, 4.2),
            placeholder=(
                "Run clustering, then select a cluster\n"
                "to view its mean ± SD / SEM curve."
            ),
        )
        tab_detail = QWidget()
        QVBoxLayout(tab_detail).addWidget(self._canvas_cluster_detail)
        tab_detail.layout().setContentsMargins(0, 0, 0, 0)
        self._tabs_fixed.addTab(tab_detail, "📈  Per-Cluster Profile")

        # Wire the visualisation tab → sidebar section visibility router
        self._tabs_fixed.currentChanged.connect(self._on_fixed_tab_changed)

        self._tabs_stack.addWidget(self._tabs_fixed)      # index 0

        # ── PAGE 1 — Live Cell (3 tabs) ───────────────────────────────────────
        self._tabs_live = QTabWidget()
        self._tabs_live.setStyleSheet(_TAB_STYLE_LIVE)

        self._canvas_live_heatmap = _MplCanvas(
            figsize=(10.0, 5.5),
            placeholder=(
                "Load Left & Right hemisphere CSV files in\n"
                "“Load data for heatmap” on the left, then click Plot."
            ),
        )
        tab_live_hm = QWidget()
        QVBoxLayout(tab_live_hm).addWidget(self._canvas_live_heatmap)
        tab_live_hm.layout().setContentsMargins(0, 0, 0, 0)
        self._tabs_live.addTab(tab_live_hm, "🔬  Polarity Dynamics")

        self._canvas_live_split = _MplCanvas(
            figsize=(8.0, 4.5),
            placeholder=(
                "Load a Polarity_Hemisphere_Summary CSV\n"
                "via “Load data for heatmap”, then click Plot."
            ),
        )
        tab_live_split = QWidget()
        QVBoxLayout(tab_live_split).addWidget(self._canvas_live_split)
        tab_live_split.layout().setContentsMargins(0, 0, 0, 0)
        self._tabs_live.addTab(tab_live_split, "📊  Hemisphere Dynamics")

        self._canvas_live_polarity = _MplCanvas(
            figsize=(8.0, 4.5),
            placeholder=(
                "Load a Polarity_Summary_1st_Normalization CSV\n"
                "via “Load data for heatmap”, then click Plot."
            ),
        )
        tab_live_pol = QWidget()
        QVBoxLayout(tab_live_pol).addWidget(self._canvas_live_polarity)
        tab_live_pol.layout().setContentsMargins(0, 0, 0, 0)
        self._tabs_live.addTab(tab_live_pol, "📈  Polarity Score")

        # Wire the live tab → sidebar section visibility router
        self._tabs_live.currentChanged.connect(self._on_live_tab_changed)

        self._tabs_stack.addWidget(self._tabs_live)       # index 1

        rl.addWidget(self._tabs_stack, 1)

        # Cluster summary bar (shared by both modes)
        self._summary = QTextEdit()
        self._summary.setReadOnly(True)
        self._summary.setFixedHeight(95)
        self._summary.setStyleSheet(
            "QTextEdit{background:#080E16;border:1px solid #1A2A3A;border-radius:6px;"
            "padding:6px;color:#7ECFA0;"
            "font-family:'Cascadia Code','Consolas',monospace;font-size:10px;}"
        )
        self._summary.setPlaceholderText("Cluster summary will appear here after clustering.")
        rl.addWidget(self._summary)

        return right

    # ─────────────────────────────────────────────────────────────────────────
    # §12.1  Input files section
    # ─────────────────────────────────────────────────────────────────────────
    def _build_section_input(self, sidebar: _SidebarScroll):
        """
        Auto-detected angle profile inputs — now wrapped in a collapsible
        card so it stays out of the way until the user needs it.

        The input CSVs are produced by the Polarity panel and pushed here via
        ``ctx.state_changed`` → :py:meth:`connect_from_polarity_output`.  The
        user does not need to load anything manually; this card just shows
        what was detected.

        For advanced use (manual override, multi-condition merges) a
        "Manage…" button opens the legacy file table in a dialog.
        """
        # Body widget (collapsible card body) — holds the existing status
        # card, action row, and (hidden) table that the rest of the code
        # already drives.  We just re-house it inside a CollapsibleCard.
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        lay.addWidget(_hint_label(
            "Angle_vs_Avg_Intensity CSV files are loaded automatically from "
            "the Polarity panel output folder.  No manual file selection is "
            "required — just complete the Polarity step and the inputs will "
            "appear here."
        ))

        # ── Status card ───────────────────────────────────────────────────
        self._input_status_card = QFrame()
        self._input_status_card.setStyleSheet(
            "QFrame{background:#0A1520;border:1.5px solid #1E3040;"
            "border-radius:9px;padding:2px;}"
        )
        sc_lay = QVBoxLayout(self._input_status_card)
        sc_lay.setContentsMargins(12, 10, 12, 10)
        sc_lay.setSpacing(6)

        # Headline (icon + title + cell count)
        head_row = QHBoxLayout()
        head_row.setSpacing(10)

        self._lbl_input_icon = QLabel("◌")
        self._lbl_input_icon.setStyleSheet(
            "color:#3A5060;font-size:18px;font-weight:700;background:transparent;"
        )
        self._lbl_input_icon.setFixedWidth(22)

        self._lbl_input_headline = QLabel("Waiting for Polarity output…")
        self._lbl_input_headline.setStyleSheet(
            "color:#9AB4C8;font-size:13px;font-weight:600;background:transparent;"
        )
        self._lbl_input_headline.setWordWrap(True)

        head_row.addWidget(self._lbl_input_icon, 0, Qt.AlignmentFlag.AlignTop)
        head_row.addWidget(self._lbl_input_headline, 1)
        sc_lay.addLayout(head_row)

        # File list (compact, read-only)
        self._lst_input_files = QListWidget()
        self._lst_input_files.setMinimumHeight(80)
        self._lst_input_files.setMaximumHeight(150)
        self._lst_input_files.setStyleSheet(
            "QListWidget{background:#080E16;border:1px solid #1A2A3A;"
            "border-radius:6px;color:#7ECFA0;font-size:12px;"
            "font-family:'Cascadia Code','Consolas',monospace;}"
            "QListWidget::item{padding:4px 8px;border-bottom:1px solid #131E2A;}"
            "QListWidget::item:hover{background:#0F1A26;}"
        )
        self._lst_input_files.setVisible(False)
        sc_lay.addWidget(self._lst_input_files)

        # Per-condition cell count
        self._lbl_input_total = QLabel("")
        self._lbl_input_total.setStyleSheet(
            "color:#7ECFA0;font-size:11px;background:transparent;font-style:italic;"
        )
        self._lbl_input_total.setVisible(False)
        sc_lay.addWidget(self._lbl_input_total)

        lay.addWidget(self._input_status_card)

        # ── Action row: Refresh + Manage (advanced) ───────────────────────
        act_row = QHBoxLayout()
        act_row.setSpacing(8)

        btn_refresh = _SecondaryButton("⟳  Refresh from Polarity output")
        btn_refresh.clicked.connect(self._refresh_from_ctx)
        act_row.addWidget(btn_refresh, 1)

        btn_manage = _SecondaryButton("⚙  Manage…")
        btn_manage.setToolTip(
            "Open advanced file table  (manual add / remove / rename conditions)."
        )
        btn_manage.clicked.connect(self._open_manage_files_dialog)
        act_row.addWidget(btn_manage)

        lay.addLayout(act_row)

        # ── Hidden internal table — still used by all backend methods ────
        # The table is created but not added to the visible layout.  The
        # `_open_manage_files_dialog` re-parents it into a popup when needed.
        self._tbl_files = QTableWidget(0, 3)
        self._tbl_files.setHorizontalHeaderLabels(["Condition Name", "Cells", "CSV Path"])
        self._tbl_files.verticalHeader().setVisible(False)
        self._tbl_files.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._tbl_files.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._tbl_files.setEditTriggers(
            QTableWidget.EditTrigger.DoubleClicked
            | QTableWidget.EditTrigger.EditKeyPressed
            | QTableWidget.EditTrigger.SelectedClicked
        )
        hh = self._tbl_files.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._tbl_files.setMinimumHeight(180)
        self._tbl_files.itemChanged.connect(self._on_file_table_changed)

        # Legacy attribute — used by `_inspect_inputs` to display a status
        # string.  Hidden from view; updated invisibly.
        self._lbl_file_status = QLabel("No files loaded.")
        self._lbl_file_status.setVisible(False)

        # Wrap in CollapsibleCard with white title and "optional" wording.
        self._grp_input = CollapsibleCard(
            title="LOAD DATA FOR CLUSTER HEATMAP (optional)",
            body=body,
            right_hint="Auto-detected from Polarity output",
            start_expanded=False,
        )
        sidebar.add(self._grp_input)

    # ─────────────────────────────────────────────────────────────────────────
    def _refresh_input_status(self) -> None:
        """
        Update the auto-detected inputs card based on the current contents
        of the (hidden) ``_tbl_files`` table.
        """
        if not hasattr(self, "_lbl_input_headline"):
            return  # UI not yet built
        n = self._tbl_files.rowCount()

        if n == 0:
            self._lbl_input_icon.setText("◌")
            self._lbl_input_icon.setStyleSheet(
                "color:#3A5060;font-size:18px;font-weight:700;background:transparent;"
            )
            self._lbl_input_headline.setText("Waiting for Polarity output…")
            self._lbl_input_headline.setStyleSheet(
                "color:#9AB4C8;font-size:13px;font-weight:600;background:transparent;"
            )
            self._lst_input_files.setVisible(False)
            self._lbl_input_total.setVisible(False)
            self._input_status_card.setStyleSheet(
                "QFrame{background:#0A1520;border:1.5px solid #1E3040;"
                "border-radius:9px;padding:2px;}"
            )
            return

        # Files detected — show as a green success card
        self._lbl_input_icon.setText("✓")
        self._lbl_input_icon.setStyleSheet(
            "color:#00C9A7;font-size:18px;font-weight:700;background:transparent;"
        )
        cond_word = "condition" if n == 1 else "conditions"
        self._lbl_input_headline.setText(
            f"{n} {cond_word} auto-loaded from Polarity output"
        )
        self._lbl_input_headline.setStyleSheet(
            "color:#E2EAF0;font-size:13px;font-weight:600;background:transparent;"
        )
        self._input_status_card.setStyleSheet(
            "QFrame{background:#0A2018;border:1.5px solid #00C9A755;"
            "border-radius:9px;padding:2px;}"
        )

        # Repopulate the file list
        self._lst_input_files.clear()
        total_cells = 0
        for r in range(n):
            cond_item  = self._tbl_files.item(r, 0)
            cells_item = self._tbl_files.item(r, 1)
            path_item  = self._tbl_files.item(r, 2)
            cond  = cond_item.text()  if cond_item  else "?"
            cells = cells_item.text() if cells_item else "…"
            path  = path_item.text()  if path_item  else ""
            try:
                total_cells += int(cells)
            except (ValueError, TypeError):
                pass
            display = f"  {cond}   ·   {cells} cells   ·   {os.path.basename(path)}"
            item = QListWidgetItem(display)
            item.setToolTip(path)
            self._lst_input_files.addItem(item)
        self._lst_input_files.setVisible(True)

        if total_cells > 0:
            self._lbl_input_total.setText(
                f"  Total cells: {total_cells:,}"
            )
            self._lbl_input_total.setVisible(True)

    # ─────────────────────────────────────────────────────────────────────────
    def _refresh_from_ctx(self) -> None:
        """Re-run the auto-detection against the current pipeline context."""
        ctx = self._ctx
        folder = None
        if ctx is not None:
            state = getattr(ctx, "state", None) or ctx
            folder = (
                getattr(state, "polarity_csv",   None)
                or getattr(state, "save_data_to", None)
            )
        if not folder:
            folder = self._entry_out.text().strip() if hasattr(self, "_entry_out") else ""
        if not folder:
            self._set_connection_banner(
                "⚠  No Polarity output folder available yet — "
                "complete the Polarity step first.",
                "#F0A500",
            )
            self._log("Refresh requested but no polarity folder is available.", "#F0A500")
            return
        self._log(f"Refreshing from polarity output: {folder}", "#00C9A7")
        self.connect_from_polarity_output(str(folder))

    # ─────────────────────────────────────────────────────────────────────────
    def _open_manage_files_dialog(self) -> None:
        """
        Show the legacy file table in a modal dialog so power users can
        manually add / remove / rename condition CSVs without cluttering
        the main sidebar.
        """
        from PyQt6.QtWidgets import QDialog
        dlg = QDialog(self)
        dlg.setWindowTitle("Manage Input Files")
        dlg.setMinimumSize(820, 460)
        dlg.setStyleSheet(self.styleSheet())

        dl = QVBoxLayout(dlg)
        dl.setContentsMargins(16, 16, 16, 16)
        dl.setSpacing(10)

        dl.addWidget(_hint_label(
            "Inputs are normally auto-loaded from the Polarity output folder.  "
            "Use this dialog only when you need to manually add a CSV, remove "
            "an entry, or rename a condition.  Double-click the Condition Name "
            "column to rename."
        ))

        # Re-parent the persistent table into the dialog
        original_parent = self._tbl_files.parentWidget()
        dl.addWidget(self._tbl_files, 1)

        btn_row = QHBoxLayout()
        btn_add = _SecondaryButton("＋  Add CSV")
        btn_rm  = _SecondaryButton("－  Remove")
        btn_clr = _SecondaryButton("Clear all")
        btn_close = _PrimaryButton("Close")
        btn_add.clicked.connect(self._add_files)
        btn_rm.clicked.connect(self._remove_selected_file)
        btn_clr.clicked.connect(self._clear_files)
        btn_close.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_rm)
        btn_row.addWidget(btn_clr)
        btn_row.addStretch()
        btn_row.addWidget(btn_close)
        dl.addLayout(btn_row)

        dlg.exec()

        # Restore the table's original parent (so it stays alive in memory)
        self._tbl_files.setParent(original_parent)
        self._tbl_files.setVisible(False)
        self._refresh_input_status()
    # ─────────────────────────────────────────────────────────────────────────
    # ─────────────────────────────────────────────────────────────────────────
    # === CellPolariS channel-aware patch v1 ===
    def _prompt_channel_selection(
        self,
        detected:    List[str],
        preferred:   Optional[str],
        folder_name: str,
    ) -> Optional[List[str]]:
        """Modal that lets the user pick which channel(s) to load when
        the polarity output contains per-channel sub-folders.

        Returns the selected channel names (uppercase) or None if cancelled.
        Auto-confirms when only one channel is present.
        """
        if len(detected) == 1:
            return detected

        from PyQt6.QtWidgets import (
            QDialog, QDialogButtonBox, QListWidget, QListWidgetItem,
        )
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Select channel(s) — {folder_name}")
        dlg.setMinimumSize(420, 260)
        dlg.setStyleSheet(self.styleSheet())

        lay = QVBoxLayout(dlg)
        lay.addWidget(_hint_label(
            "The polarity output contains per-channel sub-folders.  "
            "Select one or more channels to load into the clustering panel."
        ))

        listw = QListWidget()
        for ch in detected:
            it = QListWidgetItem(ch)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(
                Qt.CheckState.Checked if ch == (preferred or "")
                else Qt.CheckState.Unchecked
            )
            listw.addItem(it)
        if not any(
            listw.item(i).checkState() == Qt.CheckState.Checked
            for i in range(listw.count())
        ):
            listw.item(0).setCheckState(Qt.CheckState.Checked)
        lay.addWidget(listw, 1)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        lay.addWidget(box)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return [
            listw.item(i).text() for i in range(listw.count())
            if listw.item(i).checkState() == Qt.CheckState.Checked
        ] or None

    def _build_section_clustering(self, sidebar: _SidebarScroll):
        grp = _settings_section("Clustering settings")
        outer = grp.layout()
        outer.setSpacing(8)

        # All four spinboxes use compact widths so labels and inputs sit
        # side-by-side without forcing the sidebar to widen.
        self._spin_target_clusters = QSpinBox()
        self._spin_target_clusters.setRange(2, 500)
        self._spin_target_clusters.setValue(25)
        self._spin_target_clusters.setFixedWidth(96)

        self._spin_min_display = QSpinBox()
        self._spin_min_display.setRange(1, 100_000)
        self._spin_min_display.setValue(MIN_CELLS_CLUSTER_DEFAULT)
        self._spin_min_display.setFixedWidth(96)
        self._spin_min_display.valueChanged.connect(self._refresh_display_analysis)

        self._spin_start_cluster = QSpinBox()
        self._spin_start_cluster.setRange(1, 999)
        self._spin_start_cluster.setValue(1)
        self._spin_start_cluster.setFixedWidth(96)
        self._spin_start_cluster.valueChanged.connect(self._refresh_display_analysis)

        self._spin_noise_floor = QDoubleSpinBox()
        self._spin_noise_floor.setDecimals(3)
        self._spin_noise_floor.setRange(-10.0, 10.0)
        self._spin_noise_floor.setSingleStep(0.05)
        self._spin_noise_floor.setValue(NOISE_FLOOR_THRESHOLD_DEFAULT)
        self._spin_noise_floor.setFixedWidth(96)
        self._spin_noise_floor.valueChanged.connect(self._refresh_display_analysis)

        # Side-by-side rows: label LEFT, input RIGHT — saves vertical space.
        form = _side_form()
        form.addRow(_field_label("Target ≤ N clusters:"),           self._spin_target_clusters)
        form.addRow(_field_label("Min cells per display cluster:"), self._spin_min_display)
        form.addRow(_field_label("Sequential starting cluster:"),   self._spin_start_cluster)
        form.addRow(_field_label("Noise floor (min mean):"),        self._spin_noise_floor)
        outer.addLayout(form)

        # Minimum cells status label
        self._lbl_min_cells_status = QLabel(
            f"⚠  Clustering requires ≥ {MIN_CELLS_FOR_CLUSTERING} cells."
        )
        self._lbl_min_cells_status.setWordWrap(True)
        self._lbl_min_cells_status.setStyleSheet(
            "color:#F0A500;font-size:11px;background:transparent;"
        )
        outer.addWidget(self._lbl_min_cells_status)

        from PyQt6.QtWidgets import QProgressBar
        self._prog = QProgressBar()
        self._prog.setRange(0, 100)
        self._prog.setValue(0)
        outer.addWidget(self._prog)

        self._btn_run = _PrimaryButton("🧩  Run Clustering")
        self._btn_run.setEnabled(False)
        self._btn_run.clicked.connect(self._run_clustering)
        outer.addWidget(self._btn_run)

        self._grp_clustering = grp
        sidebar.add(grp)
    # ─────────────────────────────────────────────────────────────────────────
    def _build_section_advanced(self, sidebar: _SidebarScroll):
        # Collapsible body — the heavy advanced controls live here, hidden
        # by default so the workflow controls dominate the sidebar.
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        # ── Filename-parsed annotations ───────────────────────────────────
        lay.addWidget(_sec_label("Filename annotations  (parsed from cell name)"))
        lay.addWidget(_hint_label(
            "CellPolariS standard format:  "
            "{ExperimentID}_p{Position}_t{Timepoint}_z{ZSlice}_w{Channel}"
        ))
        self._anno_checks: Dict[str, QCheckBox] = {}
        anno_grid = QGridLayout()
        anno_grid.setSpacing(5)
        # === CellPolariS standard-format patch v0.2.2 ===
        # Updated to match the current pipeline filename format from File
        # Organisation: ExperimentID + p/t/z/w prefix tokens.  Legacy
        # CellLine / Condition slots are no longer part of the standard
        # and have been removed.
        anno_defaults = {
            "InputCondition": True,    # condition name parsed from CSV filename
            "ExperimentID":   False,
            "Position":       False,
            "Timepoint":      False,
            "ZSlice":         False,
            "Channel":        False,
        }
        for i, (name, checked) in enumerate(anno_defaults.items()):
            chk = QCheckBox(name)
            chk.setChecked(checked)
            chk.toggled.connect(self._redraw_heatmap)
            self._anno_checks[name] = chk
            anno_grid.addWidget(chk, i // 2, i % 2)
        lay.addLayout(anno_grid)

        # Parser coverage preview
        lay.addWidget(_sec_label("Parser coverage  (loaded from filenames)"))
        self._txt_parser = QTextEdit()
        self._txt_parser.setReadOnly(True)
        self._txt_parser.setFixedHeight(105)
        self._txt_parser.setPlaceholderText(
            "Add CSV files to preview how CellPolariS-standard field names are parsed.\n"
            "Parsed fields: ExperimentID  Position  Timepoint  ZSlice  Channel  CellID"
        )
        lay.addWidget(self._txt_parser)

        lay.addWidget(_divider())

        # ── Optional layout CSV ───────────────────────────────────────────────
        lay.addWidget(_sec_label("Optional layout CSV  (CellType, Gene, custom metadata)"))

        # === CellPolariS layout-integration patch v1 ===
        layout_row = QHBoxLayout()
        self._entry_layout = QLineEdit()
        self._entry_layout.setPlaceholderText("Optional layout annotation CSV …")
        self._entry_layout.textChanged.connect(self._refresh_layout_header)
        btn_browse_layout = _SecondaryButton("Browse")
        btn_browse_layout.clicked.connect(self._browse_layout)
        btn_template = _SecondaryButton("Create from template…")
        btn_template.setToolTip(
            "Create a new Layout CSV from the shipped template.\n"
            "  1. Pick a save location (default: your Documents folder)\n"
            "  2. The file is created and opened automatically in your\n"
            "     default CSV editor (Excel, Numbers, LibreOffice…)\n"
            "  3. Edit it to match your experiment, save, and the\n"
            "     Clustering panel will pick it up automatically."
        )
        btn_template.clicked.connect(self._use_layout_template)
        layout_row.addWidget(self._entry_layout, 1)
        layout_row.addWidget(btn_browse_layout)
        layout_row.addWidget(btn_template)
        lay.addLayout(layout_row)

        # Validation banner shown under the row
        self._lbl_layout_validation = QLabel("")
        self._lbl_layout_validation.setWordWrap(True)
        self._lbl_layout_validation.setStyleSheet(
            "color:#7090A8;font-size:11px;background:transparent;"
        )
        self._lbl_layout_validation.setVisible(False)
        lay.addWidget(self._lbl_layout_validation)

        # Join key selection (populated dynamically)
        lay.addWidget(_field_label("Join keys  (common columns for merge):"))
        self._join_box  = QWidget()
        self._join_box.setStyleSheet("background:transparent;")
        self._join_grid = QGridLayout(self._join_box)
        self._join_grid.setContentsMargins(0, 0, 0, 0)
        self._join_grid.setSpacing(5)
        self._join_checks: Dict[str, QCheckBox] = {}
        self._rebuild_join_key_checks([])
        lay.addWidget(self._join_box)

        # Extra annotation columns from layout CSV (populated dynamically)
        lay.addWidget(_field_label("Layout CSV columns to show on heatmap:"))
        self._extra_box  = QWidget()
        self._extra_box.setStyleSheet("background:transparent;")
        self._extra_grid = QGridLayout(self._extra_box)
        self._extra_grid.setContentsMargins(0, 0, 0, 0)
        self._extra_grid.setSpacing(5)
        self._extra_checks: Dict[str, QCheckBox] = {}
        self._rebuild_extra_annotation_checks([])
        lay.addWidget(self._extra_box)

        # Wrap in CollapsibleCard (collapsed by default, white title).
        self._grp_advanced = CollapsibleCard(
            title="ADVANCED ANNOTATION OPTIONS",
            body=body,
            right_hint="Filename tags, layout CSV, parser coverage",
            start_expanded=False,
        )
        sidebar.add(self._grp_advanced)

    # ─────────────────────────────────────────────────────────────────────────
    # §12.4  Visualization controls — split into THREE dynamic sub-sections,
    #        one per Fixed-Cell tab.  Only the active tab's controls are
    #        visible at a time; switching tabs swaps the sidebar contents.
    #
    #        Sub-section attributes (used by `_on_fixed_tab_changed`):
    #          self._viz_heatmap       — Cluster Heatmap settings
    #          self._viz_grid          — Angle Cluster Profile settings
    #          self._viz_per_cluster   — Per-Cluster Profile settings
    # ─────────────────────────────────────────────────────────────────────────
    def _build_section_visualization(self, sidebar: _SidebarScroll):
        # A vertical container that hosts all three visualisation
        # sub-sections.  Only one child is visible at a time.  The container
        # itself is what `_apply_mode_ui` toggles for Fixed-vs-Live mode.
        grp = QFrame()
        grp.setStyleSheet("background:transparent;")
        wrap = QVBoxLayout(grp)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.setSpacing(8)

        # ╭────────────────────────────────────────────────────────────╮
        # │ Sub-section 0 — Cluster organization (shared) — visible on │
        # │   the Cluster Heatmap tab; the Angle Cluster Profile tab    │
        # │   has its own copy in _viz_grid (kept in sync below).        │
        # ╰────────────────────────────────────────────────────────────╯
        self._viz_cluster_org = _settings_section("Cluster organization")
        co_lay = self._viz_cluster_org.layout()

        self._cmb_grid_order_hm = QComboBox()
        _polish_combo(self._cmb_grid_order_hm)
        self._cmb_grid_order_hm.addItems([
            "Sequential cross-correlation order",
            "Morphological pole order  (mono → bi → multi)",
            "Manual heatmap order",
        ])

        co_form = _side_form()
        co_form.addRow(_field_label("Cluster organization:"), self._cmb_grid_order_hm)
        co_lay.addLayout(co_form)

        co_lay.addWidget(_hint_label(
            "Picks the row order of the heatmap.  Sequential cross-"
            "correlation orders clusters by profile similarity; "
            "morphological order groups by pole count; manual order "
            "follows the Cluster order list below."
        ))

        wrap.addWidget(self._viz_cluster_org)

        # ╭────────────────────────────────────────────────────────────╮
        # │ Sub-section 1 — Cluster Heatmap settings                   │
        # ╰────────────────────────────────────────────────────────────╯
        self._viz_heatmap = _settings_section("Cluster heatmap settings")
        hm_lay = self._viz_heatmap.layout()

        self._cmb_cmap = QComboBox()
        _polish_combo(self._cmb_cmap)
        self._cmb_cmap.addItems([
            "viridis", "plasma", "inferno", "magma", "cividis",
            "RdBu_r", "coolwarm", "bwr", "seismic",
        ])
        self._cmb_cmap.setCurrentText(HEATMAP_DEFAULT_CMAP)

        self._chk_auto_scale = QCheckBox("Auto scale from data percentiles (P1/P99)")
        self._chk_auto_scale.setChecked(True)

        self._vmin = QDoubleSpinBox()
        self._vmin.setRange(-1000.0, 1000.0)
        self._vmin.setValue(HEATMAP_DEFAULT_VMIN)
        self._vmin.setSingleStep(0.1)
        self._vmin.setFixedWidth(96)

        self._vmax = QDoubleSpinBox()
        self._vmax.setRange(-1000.0, 1000.0)
        self._vmax.setValue(HEATMAP_DEFAULT_VMAX)
        self._vmax.setSingleStep(0.1)
        self._vmax.setFixedWidth(96)

        self._chk_show_legends = QCheckBox("Show colour legends")
        self._chk_show_legends.setChecked(True)

        for sig in [
            self._cmb_cmap.currentTextChanged,
            self._chk_auto_scale.toggled,
            self._vmin.valueChanged,
            self._vmax.valueChanged,
            self._chk_show_legends.toggled,
        ]:
            sig.connect(self._redraw_heatmap)

        hm_form = _side_form()
        hm_form.addRow(_field_label("Colormap:"),     self._cmb_cmap)
        hm_form.addRow(_field_label("Manual vmin:"),  self._vmin)
        hm_form.addRow(_field_label("Manual vmax:"),  self._vmax)
        hm_lay.addLayout(hm_form)
        hm_lay.addWidget(self._chk_auto_scale)
        hm_lay.addWidget(self._chk_show_legends)

        hm_lay.addWidget(_divider())

        # Cluster order list (drag ↑ ↓) — only relevant for the heatmap tab
        hm_lay.addWidget(_sec_label("Cluster order  (↑ ↓ to organise rows)"))
        order_row = QHBoxLayout()
        self._list_cluster_order = QListWidget()
        self._list_cluster_order.setMinimumHeight(110)
        self._list_cluster_order.setMaximumHeight(180)
        self._list_cluster_order.itemSelectionChanged.connect(
            self._on_cluster_order_selection_changed
        )
        order_btns = QVBoxLayout()
        btn_up = _SecondaryButton("↑ Up")
        btn_dn = _SecondaryButton("↓ Down")
        btn_reset_order = _SecondaryButton("Reset")
        btn_up.clicked.connect(lambda: self._move_cluster_order(-1))
        btn_dn.clicked.connect(lambda: self._move_cluster_order(+1))
        btn_reset_order.clicked.connect(self._reset_cluster_order)
        order_btns.addWidget(btn_up)
        order_btns.addWidget(btn_dn)
        order_btns.addWidget(btn_reset_order)
        order_btns.addStretch()
        order_row.addWidget(self._list_cluster_order, 1)
        order_row.addLayout(order_btns)
        hm_lay.addLayout(order_row)

        wrap.addWidget(self._viz_heatmap)

        # ╭────────────────────────────────────────────────────────────╮
        # │ Sub-section 2 — Angle Cluster Profile (grid) settings       │
        # ╰────────────────────────────────────────────────────────────╯
        self._viz_grid = _settings_section("Cluster organization")
        gr_lay = self._viz_grid.layout()

        self._cmb_grid_order = QComboBox()
        _polish_combo(self._cmb_grid_order)
        self._cmb_grid_order.addItems([
            "Sequential cross-correlation order",
            "Morphological pole order  (mono → bi → multi)",
            "Manual heatmap order",
        ])

        # Both grid-order combos route through a single sync handler so the
        # Cluster Heatmap tab and the Cluster Organization (Angle Cluster
        # Profile) tab always reflect the same choice.
        self._cmb_grid_order.currentTextChanged.connect(self._on_grid_order_combo_changed)
        self._cmb_grid_order_hm.currentTextChanged.connect(self._on_grid_order_combo_changed)

        gr_form = _side_form()
        gr_form.addRow(_field_label("Cluster organization:"), self._cmb_grid_order)
        gr_lay.addLayout(gr_form)

        gr_lay.addWidget(_hint_label(
            "Sequential cross-correlation orders clusters by similarity of "
            "their mean profile; morphological order groups by pole count; "
            "manual order follows whatever you set on the Cluster-Heatmap tab."
        ))

        wrap.addWidget(self._viz_grid)

        # ╭────────────────────────────────────────────────────────────╮
        # │ Sub-section 3 — Per-Cluster Profile settings                │
        # ╰────────────────────────────────────────────────────────────╯
        self._viz_per_cluster = _settings_section("Per-cluster profile settings")
        pc_lay = self._viz_per_cluster.layout()

        self._cmb_selected_cluster = QComboBox()
        _polish_combo(self._cmb_selected_cluster)
        self._cmb_selected_cluster.currentIndexChanged.connect(
            self._on_selected_cluster_changed
        )

        self._chk_show_sd  = QCheckBox("Show ± SD band")
        self._chk_show_sd.setChecked(True)
        self._chk_show_sd.toggled.connect(self._redraw_cluster_detail)

        self._chk_show_sem = QCheckBox("Show ± SEM band")
        self._chk_show_sem.setChecked(False)
        self._chk_show_sem.toggled.connect(self._redraw_cluster_detail)

        self._chk_show_individual = QCheckBox("Show individual cell traces")
        self._chk_show_individual.setChecked(False)
        self._chk_show_individual.toggled.connect(self._redraw_cluster_detail)

        self._spin_ymin = QDoubleSpinBox()
        self._spin_ymin.setRange(-10.0, 0.0)
        self._spin_ymin.setValue(-1.2)
        self._spin_ymin.setSingleStep(0.1)
        self._spin_ymin.setFixedWidth(96)
        self._spin_ymin.valueChanged.connect(self._redraw_cluster_detail)

        self._spin_ymax = QDoubleSpinBox()
        self._spin_ymax.setRange(0.0, 10.0)
        self._spin_ymax.setValue(1.2)
        self._spin_ymax.setSingleStep(0.1)
        self._spin_ymax.setFixedWidth(96)
        self._spin_ymax.valueChanged.connect(self._redraw_cluster_detail)

        self._edit_color_hex = QLineEdit()
        self._edit_color_hex.setPlaceholderText("#1f77b4")
        self._edit_color_hex.setFixedWidth(120)
        self._edit_color_hex.editingFinished.connect(self._apply_cluster_color_from_text)

        self._btn_pick_color = _SecondaryButton("🎨 Pick color")
        self._btn_pick_color.clicked.connect(self._pick_cluster_color)

        pc_form = _side_form()
        pc_form.addRow(_field_label("Selected cluster:"), self._cmb_selected_cluster)
        pc_form.addRow(_field_label("Y-axis min:"),       self._spin_ymin)
        pc_form.addRow(_field_label("Y-axis max:"),       self._spin_ymax)
        pc_form.addRow(_field_label("Cluster colour:"),   self._edit_color_hex)
        pc_lay.addLayout(pc_form)

        pc_lay.addWidget(self._chk_show_sd)
        pc_lay.addWidget(self._chk_show_sem)
        pc_lay.addWidget(self._chk_show_individual)
        pc_lay.addWidget(self._btn_pick_color)

        wrap.addWidget(self._viz_per_cluster)

        # Default visibility: show the first sub-section (Cluster Heatmap)
        # together with the shared Cluster Organization control.
        # `_on_fixed_tab_changed` is wired from `_build_right_panel` and
        # will keep this in sync with the active tab.
        self._viz_cluster_org.setVisible(True)
        self._viz_heatmap.setVisible(True)
        self._viz_grid.setVisible(False)
        self._viz_per_cluster.setVisible(False)

        self._grp_viz = grp
        sidebar.add(grp)
    # ─────────────────────────────────────────────────────────────────────────
    def _build_section_save(self, sidebar: _SidebarScroll):
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        self._entry_out = QLineEdit()
        self._entry_out.setPlaceholderText("Output folder (default: first input file's folder)")
        btn_out = _SecondaryButton("Browse")
        btn_out.clicked.connect(self._browse_output)

        self._spin_dpi = QSpinBox()
        self._spin_dpi.setRange(72, 1200)
        self._spin_dpi.setValue(300)
        self._spin_dpi.setFixedWidth(96)

        self._btn_save = _PrimaryButton("💾  Save Heatmap + Excel + Grid + Cluster Figures")
        self._btn_save.setEnabled(False)
        self._btn_save.clicked.connect(self._save_outputs)

        # Output folder row (input + Browse button side-by-side)
        out_row = QHBoxLayout()
        out_row.addWidget(self._entry_out, 1)
        out_row.addWidget(btn_out)

        form = _side_form()
        form.addRow(_field_label("Output folder:"), self._wrap_layout_in_widget(out_row))
        form.addRow(_field_label("Figure DPI:"),    self._spin_dpi)
        outer.addLayout(form)

        outer.addWidget(self._btn_save)

        # Collapsible, white-titled card — saves vertical space in the sidebar.
        self._grp_save = CollapsibleCard(
            title="SAVE / EXPORT (optional)",
            body=body,
            right_hint="Output folder, DPI, batch save",
            start_expanded=False,
        )
        sidebar.add(self._grp_save)

    @staticmethod
    def _wrap_layout_in_widget(layout) -> QWidget:
        """Helper: wrap a QLayout in a transparent QWidget so it can be
        passed as a single widget to QFormLayout.addRow."""
        w = QWidget()
        w.setStyleSheet("background:transparent;")
        layout.setContentsMargins(0, 0, 0, 0)
        w.setLayout(layout)
        return w
    # ─────────────────────────────────────────────────────────────────────────
    # ─────────────────────────────────────────────────────────────────────────
    # §12.6  Live Cell Imaging section
    # ─────────────────────────────────────────────────────────────────────────
    def _build_section_live_cell(self, sidebar: "_SidebarScroll"):
        """
        Sidebar group for live-cell-specific analyses, redesigned for v0.2.2:

          • Data-load card → collapsed CollapsibleCard "LOAD DATA FOR HEATMAP".
          • Settings split into THREE per-tab sub-sections, only one of
            which is visible at a time (driven by `_on_live_tab_changed`):
              ◦ self._live_polarity_dynamics      — Polarity Dynamics (Tab 1)
              ◦ self._live_hemisphere_dynamics    — Hemisphere Dynamics (Tab 2)
              ◦ self._live_polarity_score         — Polarity Score (Tab 3)
          • Plot / Save buttons live in a small persistent footer below
            the dynamic settings, so the action is always one click away
            regardless of which tab is active.

        All four required CSVs are still auto-detected from the Polarity
        panel's output folder:
            ▸ Hemisphere_Left_Angle_vs_Avg_Intensity
            ▸ Hemisphere_Right_Angle_vs_Avg_Intensity
            ▸ Polarity_Hemisphere_Summary
            ▸ Polarity_Summary_1st_Normalization
        """
        # ── Top-level container for the live-cell sidebar (Fixed-mode/Live
        #    mode visibility is toggled at this level).  All sub-sections
        #    are appended to ``wrap``.
        grp = QFrame()
        grp.setStyleSheet("background:transparent;")
        wrap = QVBoxLayout(grp)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.setSpacing(8)

        # ── Hidden internal QLineEdits (still read by _plot_live_cell etc.) ─
        self._entry_live_left          = QLineEdit()
        self._entry_live_right         = QLineEdit()
        self._entry_live_hemi_summary  = QLineEdit()
        self._entry_live_polarity_norm = QLineEdit()
        for _e in (
            self._entry_live_left, self._entry_live_right,
            self._entry_live_hemi_summary, self._entry_live_polarity_norm,
        ):
            _e.setVisible(False)

        # ╭────────────────────────────────────────────────────────────╮
        # │  LOAD DATA FOR HEATMAP (optional)                          │
        # │  Collapsible — hidden by default to save vertical space.   │
        # ╰────────────────────────────────────────────────────────────╯
        load_body = QWidget()
        load_body.setStyleSheet("background:transparent;")
        load_lay = QVBoxLayout(load_body)
        load_lay.setContentsMargins(0, 0, 0, 0)
        load_lay.setSpacing(8)

        load_lay.addWidget(_hint_label(
            "All Live-Cell CSV files are loaded automatically from the "
            "Polarity panel output folder.  Click ⟳ Refresh after running "
            "Polarity, or ⚙ Override… to point at custom files."
        ))

        self._live_status_card = QFrame()
        self._live_status_card.setStyleSheet(
            "QFrame{background:#0A1520;border:1.5px solid #1E3040;"
            "border-radius:9px;padding:2px;}"
        )
        sc_lay = QVBoxLayout(self._live_status_card)
        sc_lay.setContentsMargins(12, 10, 12, 10)
        sc_lay.setSpacing(7)

        self._live_status_rows: Dict[str, Tuple[QLabel, QLabel]] = {}
        live_specs = [
            ("left",          "Left hemisphere",     "Hemisphere_Left_Angle_vs_Avg_Intensity"),
            ("right",         "Right hemisphere",    "Hemisphere_Right_Angle_vs_Avg_Intensity"),
            ("hemi_summary",  "Hemisphere summary",  "Polarity_Hemisphere_Summary"),
            ("polarity_norm", "Polarity score",      "Polarity_Summary_1st_Normalization"),
        ]
        for key, label_text, hint in live_specs:
            row = QHBoxLayout()
            row.setSpacing(10)

            icon = QLabel("◌")
            icon.setStyleSheet(
                "color:#3A5060;font-size:15px;font-weight:700;background:transparent;"
            )
            icon.setFixedWidth(20)
            row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)

            text_col = QVBoxLayout()
            text_col.setSpacing(1)
            name_lbl = QLabel(label_text)
            name_lbl.setStyleSheet(
                "color:#9AB4C8;font-size:13px;font-weight:600;background:transparent;"
            )
            text_col.addWidget(name_lbl)

            file_lbl = QLabel(f"  {hint}*.csv")
            file_lbl.setStyleSheet(
                "color:#3A5060;font-size:11px;background:transparent;font-style:italic;"
                "font-family:'Cascadia Code','Consolas',monospace;"
            )
            file_lbl.setWordWrap(False)
            file_lbl.setMaximumWidth(360)
            text_col.addWidget(file_lbl)
            row.addLayout(text_col, 1)

            sc_lay.addLayout(row)
            self._live_status_rows[key] = (icon, file_lbl)

        load_lay.addWidget(self._live_status_card)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        btn_refresh = _SecondaryButton("⟳  Refresh from Polarity output")
        btn_refresh.clicked.connect(self._refresh_from_ctx)
        act_row.addWidget(btn_refresh, 1)
        btn_manage = _SecondaryButton("⚙  Override…")
        btn_manage.setToolTip("Manually override one or more auto-detected paths.")
        btn_manage.clicked.connect(self._open_manage_live_dialog)
        act_row.addWidget(btn_manage)
        load_lay.addLayout(act_row)

        self._grp_live_load = CollapsibleCard(
            title="LOAD DATA FOR HEATMAP (optional)",
            body=load_body,
            right_hint="Auto-detected from Polarity output",
            start_expanded=False,
        )
        wrap.addWidget(self._grp_live_load)

        # ╭────────────────────────────────────────────────────────────╮
        # │  Sub-section 1 — Polarity Dynamics  (was “Angle Heatmap”)  │
        # │     Hemisphere angle heatmap colour & scale controls.       │
        # ╰────────────────────────────────────────────────────────────╯
        self._live_polarity_dynamics = _settings_section("Polarity dynamics settings")
        pd_lay = self._live_polarity_dynamics.layout()

        self._cmb_live_cmap = QComboBox()
        _polish_combo(self._cmb_live_cmap)
        self._cmb_live_cmap.addItems([
            "RdBu_r", "coolwarm", "bwr", "seismic",
            "viridis", "plasma", "inferno", "magma",
            "hot", "YlOrRd", "Blues", "Reds",
        ])
        self._cmb_live_cmap.setCurrentText("RdBu_r")
        self._cmb_live_cmap.setFixedWidth(140)

        self._chk_live_autoscale = QCheckBox("Auto colour scale (P2 – P98)")
        self._chk_live_autoscale.setChecked(True)

        self._spin_live_vmin = QDoubleSpinBox()
        self._spin_live_vmin.setRange(-1e7, 1e7)
        self._spin_live_vmin.setValue(0.0)
        self._spin_live_vmin.setSingleStep(100)
        self._spin_live_vmin.setDecimals(0)
        self._spin_live_vmin.setFixedWidth(110)
        self._spin_live_vmin.setEnabled(False)

        self._spin_live_vmax = QDoubleSpinBox()
        self._spin_live_vmax.setRange(-1e7, 1e7)
        self._spin_live_vmax.setValue(10000.0)
        self._spin_live_vmax.setSingleStep(100)
        self._spin_live_vmax.setDecimals(0)
        self._spin_live_vmax.setFixedWidth(110)
        self._spin_live_vmax.setEnabled(False)

        self._chk_live_autoscale.toggled.connect(
            lambda checked: (
                self._spin_live_vmin.setEnabled(not checked),
                self._spin_live_vmax.setEnabled(not checked),
            )
        )

        pd_form = _side_form()
        pd_form.addRow(_field_label("Colourmap:"),    self._cmb_live_cmap)
        pd_form.addRow(_field_label("Manual vmin:"),  self._spin_live_vmin)
        pd_form.addRow(_field_label("Manual vmax:"),  self._spin_live_vmax)
        pd_lay.addLayout(pd_form)
        pd_lay.addWidget(self._chk_live_autoscale)
        pd_lay.addWidget(_hint_label(
            "Hemisphere angle heatmap — left & right hemispheres stacked "
            "over time."
        ))

        wrap.addWidget(self._live_polarity_dynamics)

        # ╭────────────────────────────────────────────────────────────╮
        # │  Sub-section 2 — Hemisphere Dynamics  (was “Hemisphere Split”)│
        # │     Line-plot smoothing for the B-panel split traces.       │
        # ╰────────────────────────────────────────────────────────────╯
        self._live_hemisphere_dynamics = _settings_section("Hemisphere dynamics settings")
        hd_lay = self._live_hemisphere_dynamics.layout()

        self._cmb_live_smooth = QComboBox()
        _polish_combo(self._cmb_live_smooth)
        self._cmb_live_smooth.addItems(["None", "5-point", "10-point", "Both (5 & 10)"])
        self._cmb_live_smooth.setCurrentText("5-point")
        self._cmb_live_smooth.setFixedWidth(140)

        hd_form = _side_form()
        hd_form.addRow(_field_label("Rolling window:"), self._cmb_live_smooth)
        hd_lay.addLayout(hd_form)
        hd_lay.addWidget(_hint_label(
            "Smoothing is applied to the Hemisphere-Split line traces "
            "(left vs right intensity over time)."
        ))

        wrap.addWidget(self._live_hemisphere_dynamics)

        # ╭────────────────────────────────────────────────────────────╮
        # │  Sub-section 3 — Polarity Score                              │
        # │     Same smoothing combobox controls this panel too, so we   │
        # │     present it once here and reuse it across tabs.           │
        # ╰────────────────────────────────────────────────────────────╯
        self._live_polarity_score = _settings_section("Polarity score settings")
        ps_lay = self._live_polarity_score.layout()

        # Re-use the smoothing combo from sub-section 2 visually:
        # users only see one control regardless of tab, but its value
        # affects both Hemisphere Dynamics (B) and Polarity Score (C).
        ps_hint = _hint_label(
            "The rolling-window setting from Hemisphere Dynamics also "
            "applies to the Polarity Score line plot."
        )
        ps_form = _side_form()
        # A separate read-only mirror keeps the UI self-consistent
        # without duplicating the combo's state.
        self._cmb_live_smooth_mirror = QComboBox()
        _polish_combo(self._cmb_live_smooth_mirror)
        self._cmb_live_smooth_mirror.addItems(
            [self._cmb_live_smooth.itemText(i)
             for i in range(self._cmb_live_smooth.count())]
        )
        self._cmb_live_smooth_mirror.setCurrentIndex(
            self._cmb_live_smooth.currentIndex()
        )
        self._cmb_live_smooth_mirror.setFixedWidth(140)
        # Keep the two combos in sync — value of the mirror always
        # writes through to the master, and vice-versa.
        self._cmb_live_smooth.currentIndexChanged.connect(
            lambda i: self._cmb_live_smooth_mirror.setCurrentIndex(i)
        )
        self._cmb_live_smooth_mirror.currentIndexChanged.connect(
            lambda i: self._cmb_live_smooth.setCurrentIndex(i)
        )
        ps_form.addRow(_field_label("Rolling window:"), self._cmb_live_smooth_mirror)
        ps_lay.addLayout(ps_form)
        ps_lay.addWidget(ps_hint)

        wrap.addWidget(self._live_polarity_score)

        # ╭────────────────────────────────────────────────────────────╮
        # │  Persistent footer — Plot + Save buttons, status string.    │
        # │  Always visible regardless of the active sub-section so the │
        # │  user can trigger plotting from any tab.                    │
        # ╰────────────────────────────────────────────────────────────╯
        footer = _settings_section("Plot")
        ft_lay = footer.layout()

        self._btn_plot_live = _PrimaryButton("🔬  Plot Live Cell Figures")
        self._btn_plot_live.clicked.connect(self._plot_live_cell)
        ft_lay.addWidget(self._btn_plot_live)

        self._btn_save_live = _SecondaryButton("💾  Save Live Cell Figures")
        self._btn_save_live.clicked.connect(self._save_live_cell_figures)
        self._btn_save_live.setEnabled(False)
        ft_lay.addWidget(self._btn_save_live)

        self._lbl_live_status = QLabel("No live cell data plotted yet.")
        self._lbl_live_status.setStyleSheet(
            "color:#5A7088;font-size:12px;background:transparent;font-style:italic;"
        )
        self._lbl_live_status.setWordWrap(True)
        ft_lay.addWidget(self._lbl_live_status)

        wrap.addWidget(footer)

        # Default visibility — show sub-section 1 (Polarity Dynamics),
        # hide the rest.  `_on_live_tab_changed` keeps this in sync.
        self._live_polarity_dynamics.setVisible(True)
        self._live_hemisphere_dynamics.setVisible(False)
        self._live_polarity_score.setVisible(False)

        self._grp_live_cell = grp
        sidebar.add(grp)

    # ─────────────────────────────────────────────────────────────────────────
    # §12.0-C  Per-tab sidebar visibility routers
    # ─────────────────────────────────────────────────────────────────────────
    # The tabs on the right (Cluster Heatmap / Angle Cluster Profile /
    # Per-Cluster Profile for Fixed; Polarity Dynamics / Hemisphere
    # Dynamics / Polarity Score for Live) each have their own settings
    # group in the sidebar.  Only the active tab's group is shown, so the
    # user never sees controls that don't apply to what they're looking at.

    def _on_fixed_tab_changed(self, index: int) -> None:
        """Show only the sidebar settings for the active Fixed-Cell tab."""
        # Bail early if the sidebar groups haven't been built yet — this
        # signal can fire during construction before the controls exist.
        if not all(hasattr(self, n) for n in (
            "_viz_heatmap", "_viz_grid", "_viz_per_cluster",
            "_viz_cluster_org",
        )):
            return
        # Cluster organization is shown on the heatmap tab only — the
        # Angle Cluster Profile tab (_viz_grid) already exposes the same
        # control inline, and the Per-Cluster Profile tab doesn't use it.
        self._viz_cluster_org.setVisible(index == 0)
        self._viz_heatmap.setVisible(index == 0)
        self._viz_grid.setVisible(index == 1)
        self._viz_per_cluster.setVisible(index == 2)

    def _on_live_tab_changed(self, index: int) -> None:
        """Show only the sidebar settings for the active Live-Cell tab."""
        if not all(hasattr(self, n) for n in (
            "_live_polarity_dynamics",
            "_live_hemisphere_dynamics",
            "_live_polarity_score",
        )):
            return
        self._live_polarity_dynamics.setVisible(index == 0)
        self._live_hemisphere_dynamics.setVisible(index == 1)
        self._live_polarity_score.setVisible(index == 2)

    # ─────────────────────────────────────────────────────────────────────────
    def _refresh_live_input_status(self) -> None:
        """Update the four live-cell auto-detect rows based on hidden line edits."""
        if not hasattr(self, "_live_status_rows"):
            return
        sources = {
            "left":          self._entry_live_left,
            "right":         self._entry_live_right,
            "hemi_summary":  self._entry_live_hemi_summary,
            "polarity_norm": self._entry_live_polarity_norm,
        }
        any_loaded = False
        for key, entry in sources.items():
            icon, file_lbl = self._live_status_rows[key]
            path = entry.text().strip() if entry is not None else ""
            if path:
                icon.setText("✓")
                icon.setStyleSheet(
                    "color:#00C9A7;font-size:15px;font-weight:700;background:transparent;"
                )
                file_lbl.setText(f"  {os.path.basename(path)}")
                file_lbl.setStyleSheet(
                    "color:#7ECFA0;font-size:11px;background:transparent;"
                    "font-family:'Cascadia Code','Consolas',monospace;"
                )
                file_lbl.setToolTip(path)
                any_loaded = True
            else:
                icon.setText("◌")
                icon.setStyleSheet(
                    "color:#3A5060;font-size:15px;font-weight:700;background:transparent;"
                )
                # Restore default hint text
                hints = {
                    "left":          "Hemisphere_Left_Angle_vs_Avg_Intensity*.csv",
                    "right":         "Hemisphere_Right_Angle_vs_Avg_Intensity*.csv",
                    "hemi_summary":  "Polarity_Hemisphere_Summary*.csv",
                    "polarity_norm": "Polarity_Summary_1st_Normalization*.csv",
                }
                file_lbl.setText(f"  {hints[key]}")
                file_lbl.setStyleSheet(
                    "color:#3A5060;font-size:11px;background:transparent;font-style:italic;"
                    "font-family:'Cascadia Code','Consolas',monospace;"
                )
                file_lbl.setToolTip("")
        # Card border colour = green when at least one file is loaded
        if any_loaded:
            self._live_status_card.setStyleSheet(
                "QFrame{background:#0A2018;border:1.5px solid #00C9A755;"
                "border-radius:9px;padding:2px;}"
            )
        else:
            self._live_status_card.setStyleSheet(
                "QFrame{background:#0A1520;border:1.5px solid #1E3040;"
                "border-radius:9px;padding:2px;}"
            )

    # ─────────────────────────────────────────────────────────────────────────
    def _open_manage_live_dialog(self) -> None:
        """Manual override dialog for the four live-cell CSV paths."""
        from PyQt6.QtWidgets import QDialog
        dlg = QDialog(self)
        dlg.setWindowTitle("Override Live Cell Inputs")
        dlg.setMinimumWidth(720)
        dlg.setStyleSheet(self.styleSheet())

        dl = QVBoxLayout(dlg)
        dl.setContentsMargins(16, 16, 16, 16)
        dl.setSpacing(10)
        dl.addWidget(_hint_label(
            "Use this dialog only when you need to manually point at a "
            "specific CSV instead of the one auto-detected from Polarity output."
        ))

        specs = [
            ("Left hemisphere CSV",     self._entry_live_left,
             "Hemisphere_Left_Angle_vs_Avg_Intensity"),
            ("Right hemisphere CSV",    self._entry_live_right,
             "Hemisphere_Right_Angle_vs_Avg_Intensity"),
            ("Hemisphere summary CSV",  self._entry_live_hemi_summary,
             "Polarity_Hemisphere_Summary"),
            ("Polarity score CSV",      self._entry_live_polarity_norm,
             "Polarity_Summary_1st_Normalization"),
        ]
        for label, entry, ph in specs:
            dl.addWidget(_field_label(label))
            row = QHBoxLayout()
            row.setSpacing(8)
            # The entry needs to be temporarily visible for editing
            entry.setVisible(True)
            entry.setPlaceholderText(f"{ph}*.csv")
            row.addWidget(entry, 1)
            btn = _SecondaryButton("Browse")

            def _make_handler(e=entry, lab=label):
                def _h():
                    p, _ = QFileDialog.getOpenFileName(
                        dlg, f"Select {lab}", "",
                        "CSV files (*.csv);;All files (*.*)"
                    )
                    if p:
                        e.setText(p)
                return _h
            btn.clicked.connect(_make_handler())
            row.addWidget(btn)
            dl.addLayout(row)

        btn_row = QHBoxLayout()
        btn_close = _PrimaryButton("Apply & Close")
        btn_close.clicked.connect(dlg.accept)
        btn_row.addStretch()
        btn_row.addWidget(btn_close)
        dl.addLayout(btn_row)

        dlg.exec()

        # Hide entries again and refresh the status card
        for _, entry, _ in specs:
            entry.setVisible(False)
        self._refresh_live_input_status()
    # ─────────────────────────────────────────────────────────────────────────

    def _live_browse_hemi(self, side: str):
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Select {'Left' if side == 'left' else 'Right'} Hemisphere CSV",
            "",
            "CSV files (*.csv);;All files (*.*)",
        )
        if path:
            entry = self._entry_live_left if side == "left" else self._entry_live_right
            entry.setText(path)
            if not self._entry_out.text().strip():
                self._entry_out.setText(str(Path(path).parent))
            self._log(
                f"{'Left' if side == 'left' else 'Right'} hemisphere CSV: "
                f"{os.path.basename(path)}",
                "#00C9A7",
            )
            self._refresh_live_input_status()

    def _live_browse_hemi_summary(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Polarity_Hemisphere_Summary CSV", "",
            "CSV files (*.csv);;All files (*.*)"
        )
        if path:
            self._entry_live_hemi_summary.setText(path)

    def _live_browse_polarity_norm(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Polarity_Summary_1st_Normalization CSV", "",
            "CSV files (*.csv);;All files (*.*)"
        )
        if path:
            self._entry_live_polarity_norm.setText(path)

    # ── _smooth_window_from_ui ────────────────────────────────────────────────
    def _live_smooth_windows(self) -> List[Optional[int]]:
        """Return list of smoothing windows from the UI combo."""
        txt = self._cmb_live_smooth.currentText()
        if txt == "None":
            return [None]
        elif txt == "5-point":
            return [5]
        elif txt == "10-point":
            return [10]
        else:  # Both
            return [5, 10]

    # ── Main live-cell plot method ────────────────────────────────────────────

    def _plot_live_cell(self):
        """Render all three live-cell panels from the loaded CSV files."""
        if not HAS_MPL:
            self._log("matplotlib is required for live cell plots.", "#FF6B6B")
            return

        left_path          = self._entry_live_left.text().strip()
        right_path         = self._entry_live_right.text().strip()
        hemi_summary_path  = self._entry_live_hemi_summary.text().strip()
        polarity_norm_path = self._entry_live_polarity_norm.text().strip()
        smooth_windows     = self._live_smooth_windows()

        has_hm    = bool(left_path or right_path)
        has_split = bool(hemi_summary_path)
        has_pol   = bool(polarity_norm_path)

        if not (has_hm or has_split or has_pol):
            self._log(
                "No live cell data to plot. Load at least one CSV file.",
                "#F0A500",
            )
            return

        errors: List[str] = []

        # Colour scale
        use_auto  = self._chk_live_autoscale.isChecked()
        vmin_val  = None if use_auto else float(self._spin_live_vmin.value())
        vmax_val  = None if use_auto else float(self._spin_live_vmax.value())

        # ── Tab 4: Hemisphere Angle Heatmap ───────────────────────────────────
        if has_hm:
            try:
                fig = self._canvas_live_heatmap.fig
                _draw_live_angle_heatmap(
                    fig,
                    left_path  or None,
                    right_path or None,
                    cmap=self._cmb_live_cmap.currentText(),
                    vmin=vmin_val,
                    vmax=vmax_val,
                )
                self._canvas_live_heatmap.show_plot()
                self._canvas_live_heatmap.canvas.draw_idle()
                self._tabs_live.setCurrentIndex(0)   # Angle Heatmap tab
                self._log("Live cell angle heatmap rendered.", "#00C9A7")
            except Exception as e:
                errors.append(f"Angle heatmap: {e}")
                self._log(f"Angle heatmap error: {e}", "#FF6B6B")

        # ── Tab 5: Hemisphere Split Line Plot ─────────────────────────────────
        if has_split:
            try:
                fig = self._canvas_live_split.fig
                _draw_live_hemisphere_split(
                    fig, hemi_summary_path, smooth_windows=smooth_windows
                )
                self._canvas_live_split.show_plot()
                self._canvas_live_split.canvas.draw_idle()
                self._log("Hemisphere split plot rendered.", "#00C9A7")
            except Exception as e:
                errors.append(f"Hemisphere split: {e}")
                self._log(f"Hemisphere split error: {e}", "#FF6B6B")

        # ── Tab 6: Polarity Score Line Plot ───────────────────────────────────
        if has_pol:
            try:
                fig = self._canvas_live_polarity.fig
                _draw_live_polarity_score(
                    fig, polarity_norm_path, smooth_windows=smooth_windows
                )
                self._canvas_live_polarity.show_plot()
                self._canvas_live_polarity.canvas.draw_idle()
                self._log("Polarity score plot rendered.", "#00C9A7")
            except Exception as e:
                errors.append(f"Polarity score: {e}")
                self._log(f"Polarity score error: {e}", "#FF6B6B")

        # Status bar update
        if errors:
            self._lbl_live_status.setText(
                f"Completed with {len(errors)} error(s). See log."
            )
            self._lbl_live_status.setStyleSheet(
                "color:#F0A500;font-size:11px;background:transparent;"
            )
        else:
            n_ok = sum([has_hm, has_split, has_pol])
            self._lbl_live_status.setText(
                f"✓  {n_ok} live cell figure(s) plotted."
            )
            self._lbl_live_status.setStyleSheet(
                "color:#00C9A7;font-size:11px;background:transparent;"
            )
        self._btn_save_live.setEnabled(has_hm or has_split or has_pol)

    # ── Live cell save ────────────────────────────────────────────────────────

    def _save_live_cell_figures(self):
        """Save all rendered live-cell figures as PNG + PDF."""
        out_dir = self._entry_out.text().strip() or str(Path.home())
        Path(out_dir).mkdir(parents=True, exist_ok=True)

        dpi  = self._spin_dpi.value()
        base = f"LiveCell_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        saved: List[str] = []

        def _save_canvas(canvas: "_MplCanvas", suffix: str):
            for ext in ("png", "pdf"):
                p = str(Path(out_dir) / f"{base}_{suffix}.{ext}")
                canvas.fig.savefig(p, dpi=dpi, bbox_inches="tight",
                                   facecolor=canvas.fig.get_facecolor())
            saved.append(suffix)

        if self._entry_live_left.text().strip() or self._entry_live_right.text().strip():
            _save_canvas(self._canvas_live_heatmap, "AngleHeatmap")
        if self._entry_live_hemi_summary.text().strip():
            _save_canvas(self._canvas_live_split, "HemisphereSplit")
        if self._entry_live_polarity_norm.text().strip():
            _save_canvas(self._canvas_live_polarity, "PolarityScore")

        if saved:
            self._log(
                f"Saved {len(saved)} live-cell figure(s) (PNG+PDF) → {out_dir}",
                "#00C9A7",
            )

    # ── Master control builder ────────────────────────────────────────────────
    def _build_controls(self, sidebar: _SidebarScroll):
        self._build_section_input(sidebar)
        self._build_section_clustering(sidebar)
        self._build_section_advanced(sidebar)
        self._build_section_visualization(sidebar)
        self._build_section_save(sidebar)
        self._build_section_live_cell(sidebar)
        sidebar.stretch()
        # NOTE: _apply_mode_ui is called at the end of _build_ui, AFTER
        # _build_right_panel has created _tabs_stack.

    # ══════════════════════════════════════════════════════════════════════════
    # §12.0-A  Fixed / Live mode switching
    # ══════════════════════════════════════════════════════════════════════════

    # Sections visible per mode
    _FIXED_SECTIONS = ("_grp_input", "_grp_clustering", "_grp_advanced", "_grp_viz")
    _LIVE_SECTIONS  = ("_grp_live_cell",)
    _BOTH_SECTIONS  = ("_grp_save",)

    _FIXED_SUBTITLE = (
        "Cluster cells by their polarity profile. See the user guide for details."
    )
    _LIVE_SUBTITLE = (
        "Visualise hemisphere intensity, polarity over time, and clustering for live cells."
    )

    def _switch_mode(self, mode: str) -> None:
        """Switch the panel between 'fixed' and 'live' analysis modes."""
        if mode == self._mode:
            return   # already in requested mode — nothing to do
        self._mode = mode
        self._apply_mode_ui(mode)
        self._log(
            f"Switched to {'Fixed Cell' if mode == 'fixed' else 'Live Cell'} mode.",
            "#F0A500" if mode == "fixed" else "#00C9A7",
        )

    def _apply_mode_ui(self, mode: str) -> None:
        """
        Apply all visual changes for the given mode without emitting a log message.
        Called both from _switch_mode and during initial construction.
        """
        is_fixed = (mode == "fixed")

        # ── Mode chip ──────────────────────────────────────────────────────
        if is_fixed:
            self._chip_mode.setText("● Fixed Cell")
            col = _COL_FIXED
        else:
            self._chip_mode.setText("● Live Cell")
            col = _COL_LIVE
        self._chip_mode.setStyleSheet(
            f"color:{col};background:{col}15;border:1.5px solid {col}55;"
            f"border-radius:14px;padding:5px 14px;font-size:12px;font-weight:600;"
            "letter-spacing:0.5px;"
        )

        # ── Subtitle ───────────────────────────────────────────────────────
        self._subtitle_lbl.setText(
            self._FIXED_SUBTITLE if is_fixed else self._LIVE_SUBTITLE
        )

        # ── Right panel stacked widget ─────────────────────────────────────
        self._tabs_stack.setCurrentIndex(0 if is_fixed else 1)

        # ── Sidebar section visibility ─────────────────────────────────────
        for attr in self._FIXED_SECTIONS:
            grp = getattr(self, attr, None)
            if grp is not None:
                grp.setVisible(is_fixed)
        for attr in self._LIVE_SECTIONS:
            grp = getattr(self, attr, None)
            if grp is not None:
                grp.setVisible(not is_fixed)
        # Shared sections always visible
        for attr in self._BOTH_SECTIONS:
            grp = getattr(self, attr, None)
            if grp is not None:
                grp.setVisible(True)

        # Refresh auto-detect status displays (safe even if not yet built)
        try:
            self._refresh_input_status()
        except AttributeError:
            pass
        try:
            self._refresh_live_input_status()
        except AttributeError:
            pass

        # Re-apply per-tab sub-section visibility for whichever stack page
        # we just switched to.  This guarantees the sidebar shows only the
        # controls for the active visualisation tab in both modes — even
        # on first launch and after mode changes.
        try:
            if is_fixed and hasattr(self, "_tabs_fixed"):
                self._on_fixed_tab_changed(self._tabs_fixed.currentIndex())
            elif (not is_fixed) and hasattr(self, "_tabs_live"):
                self._on_live_tab_changed(self._tabs_live.currentIndex())
        except (AttributeError, RuntimeError):
            pass

    # ══════════════════════════════════════════════════════════════════════════
    # §12.0-B  Pipeline context integration
    # ══════════════════════════════════════════════════════════════════════════

    def _on_state_changed(self, state) -> None:
        """
        Slot connected to ``PipelineContext.state_changed``.
        Auto-wires polarity CSV outputs and locks mode buttons to the global I/O setting.
        """
        try:
            desired_mode = "live" if bool(getattr(state, "is_live", False)) else "fixed"
            if desired_mode != self._mode:
                self._mode = desired_mode
                self._apply_mode_ui(desired_mode)

            # Lock mode buttons — mode is owned by the I/O tab
            _TIP = "Analysis mode is set on the I/O Configuration tab and propagates here automatically."
            for btn in (self._btn_mode_fixed, self._btn_mode_live):
                btn.setEnabled(False)
                btn.setToolTip(_TIP)

            try:
                from . import mode_bridge as _mb
                _mb.apply_ctx_mode(self, desired_mode == "live")
            except Exception:
                pass
        except Exception:
            pass

        src = (
            getattr(state, "polarity_csv",   None)
            or getattr(state, "save_data_to", None)
        )
        if src:
            self.connect_from_polarity_output(str(src))

        # Step 5: keep status card in sync.
        self._refresh_status_card()

    # ── Step 5: status card driver ────────────────────────────────────────
    def _refresh_status_card(
        self,
        *,
        forced_state=None,
        status_text=None,
        status_color=None,
    ) -> None:
        """Re-derive Clustering's status card from worker + UI state.

        Clustering is not yet tracked in ctx.stage_done, so the panel's
        own attributes drive the state:
          * worker alive  → RUNNING
          * result present → DONE
          * output entry filled → READY
          * neither → NOT_STARTED
        """
        if not hasattr(self, "_panel_status_card"):
            return

        out_path = self._entry_out.text().strip() if hasattr(self, "_entry_out") else ""
        # Best-effort "input" preview: first input file path if any.
        in_path = ""
        try:
            if hasattr(self, "_entry_in_files") and self._entry_in_files.text().strip():
                in_path = self._entry_in_files.text().strip()
        except Exception:
            in_path = ""

        if forced_state is not None:
            new_state = forced_state
        elif self._worker is not None and self._worker.isRunning():
            new_state = PanelState.RUNNING
        elif self._result is not None:
            new_state = PanelState.DONE
        elif in_path or out_path:
            new_state = PanelState.READY
        else:
            new_state = PanelState.NOT_STARTED

        self._panel_status_card.update_from(
            state=new_state,
            input_path=in_path,
            output_path=out_path,
            status_text=status_text,
            status_color=status_color,
        )

    # ─────────────────────────────────────────────────────────────────────────

    def connect_from_polarity_output(self, folder: str) -> None:
        """
        Public API — programmatically wire all CSVs in *folder* that follow
        the CellPolariS output naming conventions into this panel.

        Can be called directly from a parent widget, e.g.::

            polarity_panel.stage_completed.connect(
                clustering_panel.connect_from_polarity_output)

        Parameters
        ----------
        folder : str
            Path to the polarity analysis output folder.  If *folder* points
            to a CSV file instead of a directory, the parent directory is used.
        """
        from pathlib import Path as _P  # local alias — avoids any shadowing

        folder = str(folder).strip()
        if not folder:
            return

        # Accept a file path — use its parent directory
        fp = _P(folder)
        if fp.is_file():
            fp = fp.parent
        if not fp.is_dir():
            self._set_connection_banner(
                f"⚠  Polarity folder not found: {folder}", "#F0A500"
            )
            return

        filled: List[str] = []

        # ── 1. Output folder (shared by fixed & live saves) ───────────────
        if not self._entry_out.text().strip():
            self._entry_out.setText(str(fp))
            filled.append("output folder")

        # ── 2. Fixed-cell clustering input ────────────────────────────────
        # === CellPolariS channel-aware patch v1 ===
        # Priority order: canonical fixed-cell file first, then live-cell
        # angle profiles (Step1 / Step2). Now with per-channel awareness:
        # the polarity panel writes <out>/C\d+/Angle_vs_Avg_Intensity.csv,
        # so we descend one level into channel-named sub-folders too.
        import re as _re_chan
        _CHANNEL_DIR_RE = _re_chan.compile(r"^(?:C|CH)\d+$", _re_chan.IGNORECASE)

        ANGLE_PATTERNS = (
            "Angle_vs_Avg_Intensity.csv",
            "Angle_vs_Avg_Intensity_*.csv",
            "Step1_Angle_vs_Avg_Intensity_1st_Norm*.csv",
            "Step1_Angle_vs_Sum_Intensity_Original*.csv",
            "Step2_Angle_vs_*_N_I*.csv",
        )

        angle_candidates: List[_P] = []
        # (a) top-level (flat polarity output)
        for pattern in ANGLE_PATTERNS:
            angle_candidates.extend(sorted(fp.glob(pattern)))

        # (b) per-channel sub-folders
        channels_found: List[Tuple[str, _P]] = []
        for sub in sorted(p for p in fp.iterdir() if p.is_dir()):
            if not _CHANNEL_DIR_RE.match(sub.name):
                continue
            for pattern in ANGLE_PATTERNS:
                for hit in sorted(sub.glob(pattern)):
                    channels_found.append((sub.name.upper(), hit))
                    angle_candidates.append(hit)

        # (b2) Fallback — any non-channel immediate subfolder (e.g. dataset
        # / condition name like ``Celegans/`` or ``Cohort_A/``).  This is the
        # common layout produced by the file-organization panel when the user
        # picks a project / cohort name as the output subdir.
        if not angle_candidates:
            for sub in sorted(p for p in fp.iterdir() if p.is_dir()):
                if _CHANNEL_DIR_RE.match(sub.name):
                    continue  # already handled above
                for pattern in ANGLE_PATTERNS:
                    angle_candidates.extend(sorted(sub.glob(pattern)))

        # (c) Channel-aware UI prompt
        if channels_found:
            detected = sorted({ch for ch, _ in channels_found})
            preferred = None
            if self._ctx is not None:
                preferred = getattr(getattr(self._ctx, 'state', None),
                                    'polarity_channel', None)
            selected = self._prompt_channel_selection(
                detected, preferred=preferred, folder_name=fp.name)
            if selected is None:
                return
            angle_candidates = [
                c for c in angle_candidates
                if c.parent == fp
                or c.parent.name.upper() in selected
            ]

        # De-duplicate while preserving order, tag with channel
        seen_paths: set = set()
        for csv_path in angle_candidates:
            key = str(csv_path.resolve())
            if key in seen_paths:
                continue
            seen_paths.add(key)
            if self._add_csv_to_table_programmatic(str(csv_path)):
                if _CHANNEL_DIR_RE.match(csv_path.parent.name):
                    filled.append(f"angle CSV → {csv_path.parent.name.upper()}/{csv_path.name}")
                else:
                    filled.append(f"angle CSV → {csv_path.name}")

        # ── 3. Live-cell hemisphere & polarity fields ─────────────────────

        # Robust scan helper.  CellPolariS sometimes writes its output CSVs
        # directly into the polarity folder, but more often into a dataset /
        # condition sub-folder (e.g. ``04_Measurements/Celegans/...``).  We
        # search in three increasingly broad passes:
        #   1) top level                  (legacy flat layout)
        #   2) one level of subfolders    (dataset / channel layout)
        #   3) recursive  (depth-limited) (safety net for nested experiments)
        def _scan(patterns, max_depth: int = 3) -> Optional[str]:
            """Return the first existing file matching any of *patterns*."""
            seen: set = set()

            def _take(hit: _P) -> Optional[str]:
                key = str(hit.resolve())
                if key in seen or not hit.is_file():
                    return None
                seen.add(key)
                return str(hit)

            # Pass 1 — top level
            for pat in patterns:
                for hit in sorted(fp.glob(pat)):
                    out = _take(hit)
                    if out:
                        return out
            # Pass 2 — one level deep (any immediate subfolder)
            try:
                subs = sorted(p for p in fp.iterdir() if p.is_dir())
            except OSError:
                subs = []
            for sub in subs:
                for pat in patterns:
                    for hit in sorted(sub.glob(pat)):
                        out = _take(hit)
                        if out:
                            return out
            # Pass 3 — depth-limited recursive (handles deeper nests)
            for pat in patterns:
                for hit in sorted(fp.rglob(pat)):
                    try:
                        rel = hit.relative_to(fp)
                    except ValueError:
                        continue
                    if len(rel.parts) > max_depth:
                        continue
                    out = _take(hit)
                    if out:
                        return out
            return None

        def _first_match(patterns) -> Optional[str]:
            """Backward-compatible alias — now subfolder-aware."""
            return _scan(patterns)

        # ── Drop stale entries from a previous analysis run.  An entry is
        # treated as stale if its path no longer exists *or* it doesn't live
        # underneath the newly-supplied polarity folder ``fp``.  This is
        # what the user is implicitly asking for when they click "Refresh
        # from Polarity output" after a new analysis: re-detect everything
        # against this folder, don't keep cached pointers to last week's run.
        def _under(p: str, root: _P) -> bool:
            try:
                _P(p).resolve().relative_to(root.resolve())
                return True
            except (ValueError, OSError):
                return False

        for _entry in (
            self._entry_live_left,
            self._entry_live_right,
            self._entry_live_hemi_summary,
            self._entry_live_polarity_norm,
        ):
            cur = _entry.text().strip()
            if not cur:
                continue
            if (not os.path.isfile(cur)) or (not _under(cur, fp)):
                _entry.clear()

        # Left hemisphere
        if not self._entry_live_left.text().strip():
            hit = _first_match([
                "Step3_Hemisphere_Left_Angle_vs_Avg_Intensity*.csv",
                "Hemisphere_Left_Angle_vs_Avg_Intensity*.csv",
            ])
            if hit:
                self._entry_live_left.setText(hit)
                filled.append(f"live left → {os.path.basename(hit)}")

        # Right hemisphere
        if not self._entry_live_right.text().strip():
            hit = _first_match([
                "Step3_Hemisphere_Right_Angle_vs_Avg_Intensity*.csv",
                "Hemisphere_Right_Angle_vs_Avg_Intensity*.csv",
            ])
            if hit:
                self._entry_live_right.setText(hit)
                filled.append(f"live right → {os.path.basename(hit)}")

        # Hemisphere summary  (R2_L_percent / R2_R_percent)
        if not self._entry_live_hemi_summary.text().strip():
            hit = _first_match(["Polarity_Hemisphere_Summary*.csv"])
            if hit:
                self._entry_live_hemi_summary.setText(hit)
                filled.append(f"hemi summary → {os.path.basename(hit)}")

        # 1st-normalisation polarity score  (R_1st_norm_percent)
        if not self._entry_live_polarity_norm.text().strip():
            hit = _first_match(["Polarity_Summary_1st_Normalization*.csv"])
            if hit:
                self._entry_live_polarity_norm.setText(hit)
                filled.append(f"polarity norm → {os.path.basename(hit)}")

        # ── 4. Banner & log ───────────────────────────────────────────────
        if filled:
            n = len(filled)
            # If live-cell fields were filled, suggest (or auto-switch to) Live mode
            live_filled = [f for f in filled if "live" in f or "hemi" in f or "polarity norm" in f]
            angle_filled = [f for f in filled if "angle CSV" in f]

            self._set_connection_banner(
                f"🔗  Pipeline connected — {n} field(s) auto-filled from Polarity output"
                f"  [{os.path.basename(str(fp))}]",
                "#00C9A7",
            )
            self._log(
                f"Auto-connected from polarity output folder: {fp}",
                "#00C9A7",
            )
            for item in filled:
                self._log(f"  ✓ {item}", "#7ECFA0")

            # Auto-switch to Live mode if live files were found but no angle CSV
            if live_filled and not angle_filled and self._mode == "fixed":
                self._switch_mode("live")
                self._log("Auto-switched to Live Cell mode (live files detected).", "#00C9A7")
        else:
            self._set_connection_banner(
                f"⚠  Polarity folder linked but no new CSV files detected "
                f"in:  {os.path.basename(str(fp))}",
                "#F0A500",
            )
            self._log(
                f"Polarity folder linked — no matching CSV files found: {fp}",
                "#F0A500",
            )

        # ── 5. Refresh auto-detect status cards ───────────────────────────
        try:
            self._refresh_input_status()
        except Exception:
            pass
        try:
            self._refresh_live_input_status()
        except Exception:
            pass

    # ─────────────────────────────────────────────────────────────────────────

    def _add_csv_to_table_programmatic(self, path: str) -> bool:
        """
        Add *path* to the input file table without opening a file dialog.

        Returns ``True`` if the file was inserted, ``False`` if it was already
        present, the path is invalid, or the file does not exist.
        """
        if not path or not os.path.isfile(path):
            return False
        existing = {
            self._tbl_files.item(r, 2).text()
            for r in range(self._tbl_files.rowCount())
            if self._tbl_files.item(r, 2)
        }
        if path in existing:
            return False   # already loaded — do not duplicate

        row = self._tbl_files.rowCount()
        self._tbl_files.blockSignals(True)
        self._tbl_files.insertRow(row)

        cond       = _derive_condition_name(path)
        item_cond  = QTableWidgetItem(cond)
        item_cells = QTableWidgetItem("…")
        item_cells.setFlags(item_cells.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item_path  = QTableWidgetItem(path)
        item_path.setToolTip(path)

        # Subtle visual marker so the user knows this row was auto-filled
        _AUTO_BG = QColor("#0D2030")
        for item in (item_cond, item_cells, item_path):
            item.setBackground(_AUTO_BG)

        self._tbl_files.setItem(row, 0, item_cond)
        self._tbl_files.setItem(row, 1, item_cells)
        self._tbl_files.setItem(row, 2, item_path)
        self._tbl_files.blockSignals(False)

        # Keep output folder in sync
        if not self._entry_out.text().strip():
            self._entry_out.setText(str(Path(path).parent))

        self._inspect_inputs()
        return True

    # ─────────────────────────────────────────────────────────────────────────

    def _set_connection_banner(self, msg: str, color: str = "#00C9A7") -> None:
        """
        Update the pipeline-connection status banner at the top of the panel.

        Parameters
        ----------
        msg   : Human-readable status message.
        color : Hex colour for text, border, and tinted background.
        """
        self._conn_banner.setText(f"  {msg}  ")
        bg = f"{color}18"   # 10% alpha tint
        bd = f"{color}55"   # 33% alpha border
        self._conn_banner.setStyleSheet(
            f"QLabel{{"
            f"  color:{color};"
            f"  background:{bg};"
            f"  border:1.5px solid {bd};"
            f"  border-radius:8px;"
            f"  padding:8px 14px;"
            f"  margin:8px 20px;"
            f"  font-size:12px;"
            f"  font-weight:600;"
            f"  letter-spacing:0.3px;"
            f"}}"
        )
        self._conn_banner.setVisible(True)

    # ══════════════════════════════════════════════════════════════════════════
    # Logging
    # ══════════════════════════════════════════════════════════════════════════
    def _log(self, msg: str, col: str = "#7ECFA0"):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_txt.append(
            f'<span style="color:#3A5060;">[{ts}]</span> '
            f'<span style="color:{col};">{msg}</span>'
        )
        self._log_txt.ensureCursorVisible()
        if self._console is not None and hasattr(self._console, "log"):
            try:
                self._console.log(msg, col)
            except Exception:
                pass

    # ══════════════════════════════════════════════════════════════════════════
    # Input file management
    # ══════════════════════════════════════════════════════════════════════════
    def _on_file_table_changed(self, _item):
        self._inspect_inputs()

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Select Angle_vs_Avg_Intensity CSV files", "",
            "CSV files (*.csv);;All files (*.*)",
        )
        if not paths:
            return
        existing = {
            self._tbl_files.item(r, 2).text()
            for r in range(self._tbl_files.rowCount())
            if self._tbl_files.item(r, 2)
        }
        added = 0
        self._tbl_files.blockSignals(True)
        for path in paths:
            if path in existing:
                continue
            row = self._tbl_files.rowCount()
            self._tbl_files.insertRow(row)
            cond = _derive_condition_name(path)
            item_cond  = QTableWidgetItem(cond)
            item_cells = QTableWidgetItem("…")
            item_cells.setFlags(item_cells.flags() & ~Qt.ItemFlag.ItemIsEditable)
            item_path  = QTableWidgetItem(path)
            self._tbl_files.setItem(row, 0, item_cond)
            self._tbl_files.setItem(row, 1, item_cells)
            self._tbl_files.setItem(row, 2, item_path)
            added += 1
        self._tbl_files.blockSignals(False)
        if added:
            if not self._entry_out.text().strip():
                self._entry_out.setText(str(Path(paths[0]).parent))
            self._inspect_inputs()
            self._log(f"Added {added} CSV file(s).", "#00C9A7")

    def _remove_selected_file(self):
        row = self._tbl_files.currentRow()
        if row >= 0:
            self._tbl_files.removeRow(row)
            self._inspect_inputs()
            self._refresh_input_status()

    def _clear_files(self):
        self._tbl_files.blockSignals(True)
        self._tbl_files.setRowCount(0)
        self._tbl_files.blockSignals(False)
        self._reset_result_state()
        self._lbl_file_status.setText("No files loaded.")
        self._txt_parser.clear()
        self._summary.clear()
        self._refresh_input_status()
        self._log("Cleared input file list.", "#607080")

    def _reset_result_state(self):
        self._result = None
        self._input_preview_total_cells = 0
        self._valid_display_clusters = []
        self._excluded_small = []
        self._excluded_noise = []
        self._sequential_clusters = []
        self._sequential_corrs = []
        self._display_order = []
        self._btn_save.setEnabled(False)
        self._update_run_button_state()
        self._list_cluster_order.clear()
        self._cmb_selected_cluster.clear()
        if HAS_MPL:
            self._canvas_heatmap.show_placeholder("Load files and run clustering.")
            self._canvas_grid.show_placeholder("Load files and run clustering.")
            self._canvas_cluster_detail.show_placeholder(
                "Run clustering, then select a cluster to view its ± SD curve."
            )

    def _collect_file_specs(self) -> List[InputFileSpec]:
        specs: List[InputFileSpec] = []
        used_names: Dict[str, int] = {}
        for r in range(self._tbl_files.rowCount()):
            path_item = self._tbl_files.item(r, 2)
            cond_item = self._tbl_files.item(r, 0)
            if path_item is None:
                continue
            path = path_item.text().strip()
            if not path:
                continue
            cond = cond_item.text().strip() if cond_item else ""
            if not cond:
                cond = _derive_condition_name(path)
                if cond_item:
                    cond_item.setText(cond)
            used_names[cond] = used_names.get(cond, 0) + 1
            if used_names[cond] > 1:
                cond = f"{cond}_{used_names[cond]}"
                if cond_item:
                    cond_item.setText(cond)
            specs.append(InputFileSpec(path=path, condition_name=cond))
        return specs

    def _inspect_inputs(self):
        """Preview loaded files: count cells, show parser coverage."""
        if not HAS_PANDAS:
            return
        specs = self._collect_file_specs()
        if not specs:
            self._input_preview_total_cells = 0
            self._update_run_button_state()
            return

        total = 0
        sample_rows: List[str] = []
        coverage_counts = {k: 0 for k in PARSER_FIELDS}
        n_samples = 0

        self._tbl_files.blockSignals(True)
        for r, spec in enumerate(specs):
            cells_text = "0"
            try:
                n_cells, fmt, sample_ids = _preview_input_csv(spec.path)
                total += n_cells
                cells_text = str(n_cells)
                for orig_id in sample_ids[: max(0, 3 - n_samples)]:
                    parsed = _parse_standard_cell_name(str(orig_id))
                    for k in PARSER_FIELDS:
                        if _clean_text(parsed.get(k, "")):
                            coverage_counts[k] += 1
                    sample_rows.append(
                        f"[{Path(spec.path).name}  |  {fmt}]  {orig_id}\n"
                        + "  " + "  ".join(
                            f"{k}={parsed[k]!r}" for k in PARSER_FIELDS if _clean_text(parsed.get(k, ""))
                        )
                    )
                    n_samples += 1
            except Exception as e:
                cells_text = f"ERR: {e}"
            item = self._tbl_files.item(r, 1)
            if item is None:
                item = QTableWidgetItem()
                self._tbl_files.setItem(r, 1, item)
            item.setText(cells_text)
        self._tbl_files.blockSignals(False)

        self._input_preview_total_cells = total
        self._update_run_button_state()

        n_files = len(specs)
        suffix = "" if total >= MIN_CELLS_FOR_CLUSTERING else f"  (need ≥{MIN_CELLS_FOR_CLUSTERING})"
        self._lbl_file_status.setText(
            f"{n_files} file(s) loaded  |  {total} cells total{suffix}"
        )

        # Parser coverage report
        cov_lines = ["CellPolariS filename parser coverage:"]
        cov_lines += [
            f"  {k:<18s}: {coverage_counts[k]:4d} / {n_samples} sample cells parsed"
            for k in PARSER_FIELDS
        ]
        if sample_rows:
            cov_lines += ["", "Sample filenames:"]
            cov_lines += sample_rows[:3]
        self._txt_parser.setPlainText("\n".join(cov_lines))

        # Update the auto-detected inputs status card
        self._refresh_input_status()

    def _update_run_button_state(self):
        ok = (
            _CORE_OK
            and self._input_preview_total_cells >= MIN_CELLS_FOR_CLUSTERING
        )
        self._btn_run.setEnabled(ok)
        if not _CORE_OK:
            status_text = "Missing packages (pandas/scipy/matplotlib)"
            color = "#FF6B6B"
        elif self._input_preview_total_cells < MIN_CELLS_FOR_CLUSTERING:
            status_text = (
                f"⚠  Clustering disabled — need ≥ {MIN_CELLS_FOR_CLUSTERING} cells, "
                f"have {self._input_preview_total_cells}."
            )
            color = "#F0A500"
        else:
            status_text = (
                f"✓  {self._input_preview_total_cells} cells loaded — "
                f"clustering is enabled."
            )
            color = "#00C9A7"
        self._lbl_min_cells_status.setText(status_text)
        self._lbl_min_cells_status.setStyleSheet(
            f"color:{color};font-size:10px;background:transparent;"
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Layout CSV handling
    # ══════════════════════════════════════════════════════════════════════════
    def _browse_layout(self):
        # Default to the shipped templates folder when present.
        start_dir = ""
        try:
            here = Path(__file__).resolve().parent
            tpl  = here / "templates"
            if tpl.is_dir():
                start_dir = str(tpl)
        except Exception:
            pass
        path, _ = QFileDialog.getOpenFileName(
            self, "Select layout annotation CSV", start_dir,
            "CSV files (*.csv);;All files (*.*)"
        )
        if path:
            self._entry_layout.setText(path)

    # === CellPolariS layout-integration patch v1 ===
    def _use_layout_template(self):
        """Create a new Layout CSV from the shipped template, open it for editing.

        UX flow:
          1. Brief explainer dialog so the user knows what's about to happen.
          2. Save-As dialog defaulted to ~/Documents/CellPolariS_layouts/
             with a generated filename like 'layout_YYYYMMDD.csv'.
          3. Copy the template to the chosen path.
          4. Open the new file in the OS default CSV editor (Excel / Numbers
             / LibreOffice).  The Clustering panel auto-loads it.
        """
        # 1. Locate the shipped template
        try:
            here = Path(__file__).resolve().parent
            src  = here / "templates" / "cellpolaris_layout_template.csv"
        except Exception:
            src = None
        if src is None or not src.is_file():
            QMessageBox.warning(
                self, "Template not found",
                "The shipped template was not found at\n"
                "  templates/cellpolaris_layout_template.csv\n\n"
                "You can still build a Layout CSV manually — see the user guide "
                "section 4.5 for the schema."
            )
            return

        # 2. Explain what's about to happen.  Skip the explainer on subsequent
        #    clicks within the same session via a one-shot flag.
        if not getattr(self, "_template_explainer_shown", False):
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle("Create from template")
            box.setText(
                "A new Layout CSV will be created from the shipped template "
                "and opened in your default CSV editor."
            )
            box.setInformativeText(
                "Steps:\n"
                "  1. Pick a save location and filename.\n"
                "  2. The new file opens automatically — edit the rows to "
                "match your experiment (positions, cell types, …) and save it.\n"
                "  3. The Clustering panel picks up your edits automatically.\n\n"
                "The shipped template itself is never modified."
            )
            box.setStandardButtons(
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel
            )
            if box.exec() != QMessageBox.StandardButton.Ok:
                return
            self._template_explainer_shown = True

        # 3. Pick a default save location: ~/Documents/CellPolariS_layouts/
        default_dir = Path.home() / "Documents" / "CellPolariS_layouts"
        try:
            default_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            default_dir = Path.home()
        default_name = f"layout_{datetime.now().strftime('%Y%m%d')}.csv"
        default_path = str(default_dir / default_name)

        dst, _ = QFileDialog.getSaveFileName(
            self, "Save new Layout CSV (from template)",
            default_path, "CSV files (*.csv)"
        )
        if not dst:
            return

        # 4. Copy the template
        try:
            import shutil as _sh
            _sh.copy2(str(src), dst)
        except Exception as exc:
            QMessageBox.warning(self, "Could not copy template", str(exc))
            return

        # 5. Load the new path into the Clustering panel (triggers validation)
        self._entry_layout.setText(dst)
        self._log(
            f"Template copied to {dst}.  Opening in default editor …",
            "#00C9A7",
        )

        # 6. Open the file in the OS default application so the user can edit
        opened, why = self._open_in_default_app(dst)
        if not opened:
            QMessageBox.information(
                self, "File created",
                f"Layout CSV created at:\n  {dst}\n\n"
                f"Could not open it automatically ({why}). "
                "Open the file manually in Excel / Numbers / LibreOffice, "
                "edit it, and save.  The Clustering panel will pick up "
                "your edits next time you click Browse or change focus."
            )

    def _open_in_default_app(self, path: str) -> Tuple[bool, str]:
        """Open ``path`` in the OS default application.  Returns (ok, reason)."""
        # v0.1.4: route through the robust opener which handles
        # mapped network drives and provides a clipboard fallback
        # with a user-visible message when all methods fail.
        if _open_file_in_app is not None:
            try:
                result = _open_file_in_app(path, parent=self)
                if result is True:
                    return True, ""
                if result is False:
                    # Clipboard fallback already shown to the user
                    return False, "could not open; path copied to clipboard"
                return False, "empty path"
            except Exception as exc:
                return False, str(exc)
        # Fallback if helper module didn't load — original behaviour.
        import sys, subprocess
        try:
            if sys.platform.startswith("win"):
                # os.startfile is Windows-only and uses the file association.
                os.startfile(path)                       # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
            return True, ""
        except Exception as exc:
            return False, str(exc)

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Select output folder")
        if folder:
            self._entry_out.setText(folder)

    # === CellPolariS layout-integration patch v1 ===
    def _refresh_layout_header(self):
        """Validate the layout CSV and populate join-key + annotation checkboxes.

        Uses layout_schema.validate_layout_csv() when available so the same
        rules apply here as in the Density / Workflow Control panels.  The
        validated DataFrame is cached on self._layout_df_cached and pushed
        into the pipeline context for downstream consumers.
        """
        self._layout_extra_columns = []
        self._layout_df_cached = None
        path = self._entry_layout.text().strip()
        if not path:
            self._rebuild_join_key_checks([])
            self._rebuild_extra_annotation_checks([])
            self._lbl_layout_validation.setVisible(False)
            self._lbl_layout_validation.setText("")
            if self._ctx is not None:
                try:
                    self._ctx.update(layout_csv="", layout_df=None,
                                     layout_kind="unknown",
                                     layout_join_keys=[], layout_extra_cols=[])
                except Exception:
                    pass
            return

        # Use the validator when available; fall back to a header-only read.
        if HAS_LAYOUT_SCHEMA:
            rep = _layout_schema.validate_layout_csv(path)
            if not rep.ok:
                self._rebuild_join_key_checks([])
                self._rebuild_extra_annotation_checks([])
                msg = "  ✗ Layout CSV rejected:  " + "  •  ".join(rep.errors)
                self._lbl_layout_validation.setStyleSheet(
                    "color:#F08080;font-size:11px;background:transparent;"
                    "border:1px solid #6A2020;border-radius:4px;"
                    "padding:4px 8px;"
                )
                self._lbl_layout_validation.setText(msg)
                self._lbl_layout_validation.setVisible(True)
                for e in rep.errors:
                    self._log(f"Layout CSV error: {e}", "#F08080")
                return

            cols = list(rep.df.columns)
            self._layout_df_cached = rep.df
            self._rebuild_join_key_checks(cols)
            self._layout_extra_columns = list(rep.annotation_cols)
            self._rebuild_extra_annotation_checks(self._layout_extra_columns)

            # Default-check the validator-detected join keys.
            for k in rep.join_keys_found:
                if k in self._join_checks:
                    self._join_checks[k].setChecked(True)

            ok_msg = (
                f"  ✓ Layout CSV accepted  [{rep.layout_kind}]  "
                f"{rep.n_rows} rows  "
                f"keys=[{', '.join(rep.join_keys_found)}]  "
                f"annotations=[{', '.join(rep.annotation_cols)}]"
            )
            color = "#7ECFA0" if not rep.warnings else "#E8C97A"
            border = "#1F5A3A" if not rep.warnings else "#6A4A18"
            full_msg = ok_msg
            if rep.warnings:
                full_msg += "  Warnings:  " + "  •  ".join(rep.warnings)
            self._lbl_layout_validation.setStyleSheet(
                f"color:{color};font-size:11px;background:transparent;"
                f"border:1px solid {border};border-radius:4px;"
                f"padding:4px 8px;"
            )
            self._lbl_layout_validation.setText(full_msg)
            self._lbl_layout_validation.setVisible(True)
            self._log(ok_msg, "#00C9A7")
            for w in rep.warnings:
                self._log(f"Layout CSV warning: {w}", "#E8C97A")

            # Push to pipeline context for downstream panels
            if self._ctx is not None:
                try:
                    self._ctx.update(
                        layout_csv=path,
                        layout_df=rep.df,
                        layout_kind=rep.layout_kind,
                        layout_join_keys=list(rep.join_keys_found),
                        layout_extra_cols=list(rep.annotation_cols),
                    )
                except Exception as exc:
                    self._log(f"Could not publish layout to context: {exc}", "#E8C97A")
        else:
            # Fallback path — same behaviour as before, no validation.
            try:
                hdr  = pd.read_csv(path, nrows=0)
                cols = [str(c) for c in hdr.columns]
                self._rebuild_join_key_checks(cols)
                self._layout_extra_columns = [
                    c for c in cols if c not in self._join_checks
                ]
                self._rebuild_extra_annotation_checks(self._layout_extra_columns)
                self._log(f"Layout CSV columns: {', '.join(cols)}", "#00C9A7")
            except Exception as e:
                self._rebuild_join_key_checks([])
                self._rebuild_extra_annotation_checks([])
                self._log(f"Cannot read layout CSV: {e}", "#F0A500")

    def _rebuild_join_key_checks(self, layout_columns: Sequence[str]):
        while self._join_grid.count():
            item = self._join_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._join_checks.clear()

        standard_keys = [
            "InputCondition", "ExperimentID", "ExperimentalID", "CellLine",
            "Condition", "Position", "Timepoint", "ZSlice", "Channel",
            "CellID", "FileStem",
        ]
        choices = [c for c in standard_keys if c in layout_columns]
        if not choices:
            self._join_grid.addWidget(
                _hint_label("Load a layout CSV to select join keys."), 0, 0, 1, 2
            )
            return
        defaults = {"InputCondition", "ExperimentID", "ExperimentalID", "Position"}
        for i, key in enumerate(choices):
            chk = QCheckBox(key)
            chk.setChecked(key in defaults)
            self._join_checks[key] = chk
            self._join_grid.addWidget(chk, i // 2, i % 2)

    def _rebuild_extra_annotation_checks(self, extra_cols: Sequence[str]):
        while self._extra_grid.count():
            item = self._extra_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._extra_checks.clear()

        if not extra_cols:
            self._extra_grid.addWidget(
                _hint_label("No extra annotation columns detected."), 0, 0, 1, 2
            )
            return
        # Default-check CellType / Gene-like column names
        preferred = {"CellType", "Cell_Type", "Celltype", "Gene", "GeneName", "Marker"}
        for i, col in enumerate(extra_cols):
            chk = QCheckBox(col)
            chk.setChecked(col in preferred)
            chk.toggled.connect(self._redraw_heatmap)
            self._extra_checks[col] = chk
            self._extra_grid.addWidget(chk, i // 2, i % 2)

    def _selected_join_keys(self) -> List[str]:
        return [k for k, chk in self._join_checks.items() if chk.isChecked()]

    def _selected_annotation_columns(self) -> List[str]:
        out: List[str] = []
        for name, chk in self._anno_checks.items():
            if chk.isChecked() and name not in out:
                out.append(name)
        for name, chk in self._extra_checks.items():
            if chk.isChecked() and name not in out:
                out.append(name)
        return out

    # ══════════════════════════════════════════════════════════════════════════
    # Clustering execution
    # ══════════════════════════════════════════════════════════════════════════
    def _run_clustering(self):
        specs = self._collect_file_specs()
        if not specs:
            QMessageBox.warning(self, "No input", "Please add at least one CSV file.")
            return
        if self._input_preview_total_cells < MIN_CELLS_FOR_CLUSTERING:
            QMessageBox.warning(
                self, "Too few cells",
                f"Clustering requires ≥ {MIN_CELLS_FOR_CLUSTERING} cells.  "
                f"Currently: {self._input_preview_total_cells}."
            )
            return

        # === CellPolariS layout-integration patch v1 ===
        layout_path = self._entry_layout.text().strip()
        if layout_path:
            if not os.path.isfile(layout_path):
                QMessageBox.warning(self, "Layout CSV not found",
                                    "The layout CSV path is invalid.")
                return
            if HAS_LAYOUT_SCHEMA:
                rep = _layout_schema.validate_layout_csv(layout_path)
                if not rep.ok:
                    QMessageBox.warning(
                        self, "Layout CSV rejected",
                        "The Layout CSV failed validation:\n\n"
                        + "\n".join(f"  • {e}" for e in rep.errors)
                        + "\n\nFix the file and try again, "
                        "or clear the field to run without it."
                    )
                    return

        self._btn_run.setEnabled(False)
        self._btn_run.setText("Running…")
        self._prog.setValue(0)
        self._summary.clear()
        self._result = None
        self._btn_save.setEnabled(False)
        self._canvas_heatmap.show_placeholder("Clustering is running…")
        self._canvas_grid.show_placeholder("Clustering is running…")
        self._canvas_cluster_detail.show_placeholder("Clustering is running…")

        self._worker = ClusteringWorker(
            file_specs       = specs,
            target_clusters  = self._spin_target_clusters.value(),
            layout_path      = layout_path,
            layout_join_keys = self._selected_join_keys(),
        )
        self._worker.progress.connect(self._prog.setValue)
        self._worker.log.connect(self._log)
        self._worker.done.connect(self._on_worker_done)
        self._worker.error.connect(self._on_worker_error)
        self._worker.start()

        # Step 5: status card → RUNNING
        self._refresh_status_card(
            forced_state=PanelState.RUNNING,
            status_text="Computing clusters …",
        )

    def _on_worker_done(self, result: object):
        assert isinstance(result, ClusteringResult)
        self._result = result
        self._btn_run.setEnabled(True)
        self._btn_run.setText("🧩  Run Clustering")
        self._prog.setValue(100)
        self._btn_save.setEnabled(True)

        cluster_ids = sorted(result.cluster_counts.keys())
        self._display_order   = cluster_ids.copy()
        self._cluster_colors  = self._build_cluster_color_map(cluster_ids)

        self._spin_start_cluster.setMaximum(max(cluster_ids) if cluster_ids else 999)
        if cluster_ids and self._spin_start_cluster.value() not in cluster_ids:
            self._spin_start_cluster.setValue(cluster_ids[0])

        self._populate_cluster_order_list()
        self._populate_cluster_combo()
        self._refresh_display_analysis()
        # The combo defaults to "Sequential cross-correlation order" but
        # setting that as index 0 in __init__ fired no signal, so
        # _display_order is still the sorted fallback at this point.
        # Run the order handler once so the heatmap, drag-list and grid
        # all start in the order the dropdown is actually showing.
        self._on_grid_order_changed()
        self._log(
            f"Clustering complete.  {result.pivot.shape[0]} cells  →  "
            f"{len(cluster_ids)} cluster(s).",
            "#00C9A7",
        )

        # Step 5: status card → DONE
        n_cells = int(result.pivot.shape[0]) if result.pivot is not None else 0
        n_clusters = len(cluster_ids)
        self._refresh_status_card(
            forced_state=PanelState.DONE,
            status_text=f"Clustering complete — {n_cells} cell(s) in "
                        f"{n_clusters} cluster(s).",
        )

    def _on_worker_error(self, msg: str):
        self._btn_run.setEnabled(True)
        self._btn_run.setText("🧩  Run Clustering")
        self._prog.setValue(0)
        self._log("Clustering failed — see error dialog.", "#FF6B6B")
        QMessageBox.critical(self, "Clustering Error", msg[:5000])

        # Step 5: status card → ERROR
        self._refresh_status_card(
            forced_state=PanelState.ERROR,
            status_text="Clustering failed — see error dialog and log.",
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Result helpers
    # ══════════════════════════════════════════════════════════════════════════
    def _build_cluster_color_map(self, cluster_ids: Sequence[int]) -> Dict[int, str]:
        cmap = cm.get_cmap("tab20", max(3, len(cluster_ids)))
        return {int(cid): mcolors.to_hex(cmap(i)) for i, cid in enumerate(cluster_ids)}

    def _populate_cluster_order_list(self):
        self._list_cluster_order.clear()
        if self._result is None:
            return
        for cid in self._display_order:
            n = self._result.cluster_counts.get(int(cid), 0)
            item = QListWidgetItem(f"Cluster {cid:3d}   (n = {n})")
            item.setData(Qt.ItemDataRole.UserRole, int(cid))
            color = QColor(self._cluster_colors.get(int(cid), "#607080"))
            item.setForeground(color)
            self._list_cluster_order.addItem(item)
        if self._list_cluster_order.count() > 0:
            self._list_cluster_order.setCurrentRow(0)

    def _populate_cluster_combo(self):
        self._cmb_selected_cluster.blockSignals(True)
        self._cmb_selected_cluster.clear()
        if self._result is not None:
            for cid in sorted(self._result.cluster_counts.keys()):
                n = self._result.cluster_counts.get(int(cid), 0)
                self._cmb_selected_cluster.addItem(f"Cluster {cid}  (n = {n})", int(cid))
        self._cmb_selected_cluster.blockSignals(False)
        if self._cmb_selected_cluster.count() > 0:
            self._cmb_selected_cluster.setCurrentIndex(0)
            self._sync_cluster_color_text()

    def _refresh_display_analysis(self):
        if self._result is None:
            return
        (
            self._valid_display_clusters,
            self._excluded_small,
            self._excluded_noise,
            self._crosscorr_matrix,
            self._sequential_clusters,
            self._sequential_corrs,
        ) = _run_display_analysis(
            cluster_stats        = self._result.cluster_stats,
            min_cells_per_cluster= self._spin_min_display.value(),
            noise_floor_threshold= self._spin_noise_floor.value(),
            starting_cluster     = self._spin_start_cluster.value(),
        )
        self._write_summary()
        self._redraw_all()

    def _write_summary(self):
        if self._result is None:
            self._summary.clear()
            return
        r = self._result
        lines = [
            f"cells_loaded           : {r.pivot.shape[0]}",
            f"angle_bins_used        : {len(r.angles)}",
            f"target_clusters        : {r.target_clusters}",
            f"actual_clusters        : {len(r.cluster_info)}",
            f"dendrogram_cutoff      : {r.cutoff:.4f}",
            f"display_min_cells      : {self._spin_min_display.value()}",
            f"noise_floor            : {self._spin_noise_floor.value():.3f}",
            f"valid_display_clusters : {len(self._valid_display_clusters)}",
        ]
        if r.sparse_angle_bins_removed:
            bins_str = ", ".join(str(b) for b in r.sparse_angle_bins_removed[:12])
            if len(r.sparse_angle_bins_removed) > 12:
                bins_str += " …"
            lines.append(f"removed_sparse_bins    : {bins_str}")
        if self._excluded_small:
            lines.append("excluded_small         : " + ", ".join(
                f"C{cid}(n={n})" for cid, n in self._excluded_small
            ))
        if self._excluded_noise:
            lines.append("excluded_noise         : " + ", ".join(
                f"C{cid}(min={v:.3f})" for cid, v in self._excluded_noise
            ))
        if self._sequential_clusters:
            lines.append("sequential_path        : " + " → ".join(
                f"C{c}" for c in self._sequential_clusters
            ))
        lines += ["", "cluster_counts:"]
        for cid in sorted(r.cluster_counts.keys()):
            n      = r.cluster_counts[cid]
            marker = "✓" if cid in self._valid_display_clusters else "–"
            lines.append(f"  {marker}  C{cid:<3d}  n = {n}")
        self._summary.setPlainText("\n".join(lines))

    # ══════════════════════════════════════════════════════════════════════════
    # Cluster order list interactions
    # ══════════════════════════════════════════════════════════════════════════
    def _on_cluster_order_selection_changed(self):
        self._redraw_heatmap()

    def _switch_to_manual_mode(self):
        """User just edited the order by hand — flip the dropdown to
        'Manual heatmap order' so the displayed mode matches reality.
        Done without triggering _on_grid_order_changed (we already have
        the order we want).

        Mirrors to BOTH grid-order combos (Cluster Heatmap tab's Cluster
        Organization, and Angle Cluster Profile tab's Cluster Organization)
        so the displayed mode is consistent on whichever tab the user
        switches to next."""
        for combo_attr in ("_cmb_grid_order", "_cmb_grid_order_hm"):
            combo = getattr(self, combo_attr, None)
            if combo is None:
                continue
            idx = combo.findText(
                "Manual heatmap order",
                Qt.MatchFlag.MatchStartsWith,
            )
            if idx >= 0 and combo.currentIndex() != idx:
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)

    def _move_cluster_order(self, direction: int):
        row = self._list_cluster_order.currentRow()
        if row < 0:
            return
        new_row = row + direction
        if not (0 <= new_row < len(self._display_order)):
            return
        self._display_order[row], self._display_order[new_row] = (
            self._display_order[new_row], self._display_order[row]
        )
        self._populate_cluster_order_list()
        self._list_cluster_order.setCurrentRow(new_row)
        self._switch_to_manual_mode()
        self._redraw_heatmap()
        self._redraw_grid()

    def _reset_cluster_order(self):
        if self._result is not None:
            self._display_order = sorted(self._result.cluster_counts.keys())
            self._populate_cluster_order_list()
            self._switch_to_manual_mode()
            self._redraw_heatmap()
            self._redraw_grid()

    # ══════════════════════════════════════════════════════════════════════════
    # Cluster colour management
    # ══════════════════════════════════════════════════════════════════════════
    def _current_selected_cluster(self) -> Optional[int]:
        data = self._cmb_selected_cluster.currentData()
        return int(data) if data is not None else None

    def _sync_cluster_color_text(self):
        cid = self._current_selected_cluster()
        self._edit_color_hex.setText(
            self._cluster_colors.get(int(cid), "#1f77b4") if cid is not None else ""
        )

    def _on_selected_cluster_changed(self):
        self._sync_cluster_color_text()
        self._redraw_cluster_detail()

    def _pick_cluster_color(self):
        cid = self._current_selected_cluster()
        if cid is None:
            return
        current = QColor(self._cluster_colors.get(int(cid), "#1f77b4"))
        color   = QColorDialog.getColor(current, self, f"Colour for Cluster {cid}")
        if color.isValid():
            self._cluster_colors[int(cid)] = color.name()
            self._sync_cluster_color_text()
            self._populate_cluster_order_list()
            self._redraw_all()

    def _apply_cluster_color_from_text(self):
        cid = self._current_selected_cluster()
        if cid is None:
            return
        text = self._edit_color_hex.text().strip()
        if not text:
            return
        q = QColor(text)
        if not q.isValid():
            QMessageBox.warning(self, "Invalid color", f"'{text}' is not a recognised colour.")
            self._sync_cluster_color_text()
            return
        self._cluster_colors[int(cid)] = q.name()
        self._sync_cluster_color_text()
        self._populate_cluster_order_list()
        self._redraw_all()

    # ══════════════════════════════════════════════════════════════════════════
    # Heatmap colour limits
    # ══════════════════════════════════════════════════════════════════════════
    def _heatmap_limits(self, matrix: np.ndarray) -> Tuple[float, float]:
        if self._chk_auto_scale.isChecked():
            if matrix.size == 0:
                return HEATMAP_DEFAULT_VMIN, HEATMAP_DEFAULT_VMAX
            vmin = float(np.nanpercentile(matrix, 1))
            vmax = float(np.nanpercentile(matrix, 99))
            if np.isclose(vmin, vmax):
                return HEATMAP_DEFAULT_VMIN, HEATMAP_DEFAULT_VMAX
            return vmin, vmax
        return float(self._vmin.value()), float(self._vmax.value())

    # ══════════════════════════════════════════════════════════════════════════
    # Redraw dispatchers
    # ══════════════════════════════════════════════════════════════════════════
    def _redraw_all(self):
        self._redraw_heatmap()
        self._redraw_grid()
        self._redraw_cluster_detail()

    def _redraw_heatmap(self, *_):
        if not HAS_MPL or self._result is None:
            return
        matrix_for_limits = self._result.pivot.values
        vmin, vmax = self._heatmap_limits(matrix_for_limits)
        draw_cluster_heatmap(
            fig                = self._canvas_heatmap.fig,
            result             = self._result,
            display_order      = self._display_order,
            cluster_colors     = self._cluster_colors,
            annotation_columns = self._selected_annotation_columns(),
            colormap           = self._cmb_cmap.currentText(),
            vmin               = vmin,
            vmax               = vmax,
            show_legends       = self._chk_show_legends.isChecked(),
        )
        self._canvas_heatmap.show_plot()
        self._canvas_heatmap.canvas.draw_idle()

    def _redraw_grid(self, *_):
        if not HAS_MPL or self._result is None:
            return
        order = self._grid_cluster_order()
        if not order:
            self._canvas_grid.show_placeholder(
                "No clusters pass the current display filters.\n"
                "Try reducing 'Min cells per displayed cluster' or relaxing the noise filter."
            )
            return
        draw_publication_grid(
            fig                = self._canvas_grid.fig,
            result             = self._result,
            cluster_order      = order,
            cluster_colors     = self._cluster_colors,
            show_cluster_number= True,
        )
        self._canvas_grid.show_plot()
        self._canvas_grid.canvas.draw_idle()

    def _redraw_cluster_detail(self, *_):
        if not HAS_MPL or self._result is None:
            return
        cid = self._current_selected_cluster()
        if cid is None:
            self._canvas_cluster_detail.show_placeholder("Select a cluster above.")
            return
        color = self._cluster_colors.get(int(cid), "#1f77b4")
        draw_per_cluster_panel(
            fig                   = self._canvas_cluster_detail.fig,
            result                = self._result,
            cluster_id            = int(cid),
            cluster_color         = color,
            show_sd               = self._chk_show_sd.isChecked(),
            show_sem              = self._chk_show_sem.isChecked(),
            show_individual_traces= self._chk_show_individual.isChecked(),
            y_min                 = float(self._spin_ymin.value()),
            y_max                 = float(self._spin_ymax.value()),
        )
        self._canvas_cluster_detail.show_plot()
        self._canvas_cluster_detail.canvas.draw_idle()

    def _grid_cluster_order(self) -> List[int]:
        """Return the ordered list of clusters to draw in the Angle Cluster
        Profile grid.  ALL three modes filter to *valid display clusters*
        (those passing min-cells + noise-floor) so the number of panels is
        identical across modes — only the ORDER differs.  Previously the
        Sequential branch filtered while Morphological/Manual didn't, which
        is why switching modes appeared to add or remove panels."""
        if self._result is None:
            return []
        valid_set = set(self._valid_display_clusters)
        if not valid_set:
            return []
        text = self._cmb_grid_order.currentText()
        if text.startswith("Sequential"):
            # _sequential_clusters is already restricted to valid clusters
            # by _run_display_analysis — the membership check is defensive.
            return [cid for cid in self._sequential_clusters if cid in valid_set]
        # Morphological or Manual: read order from _display_order (which now
        # holds the full per-mode order, see _on_grid_order_changed below)
        # and filter to valid-display clusters so the panel count matches
        # the Sequential mode.
        return [cid for cid in self._display_order if cid in valid_set]

    def _on_grid_order_combo_changed(self, text: str):
        """Sync handler for the two grid-order combos (Cluster Heatmap tab's
        Cluster Organization, and Angle Cluster Profile tab's Cluster
        Organization).  Mirrors the value to the other combo silently, then
        defers to :meth:`_on_grid_order_changed` for the real work.

        Without this, picking ``Manual`` on one tab and switching tabs would
        show stale state on the other combo, even though the underlying
        order is correct."""
        # Identify which combo the user just changed and mirror to its twin.
        src = self.sender()
        if src is self._cmb_grid_order:
            other = self._cmb_grid_order_hm
        elif src is self._cmb_grid_order_hm:
            other = self._cmb_grid_order
        else:
            other = None
        if other is not None and other.currentText() != text:
            other.blockSignals(True)
            try:
                idx = other.findText(text)
                if idx >= 0:
                    other.setCurrentIndex(idx)
            finally:
                other.blockSignals(False)
        # Delegate to the original logic — it reads from _cmb_grid_order
        # which is now in sync with _cmb_grid_order_hm.
        self._on_grid_order_changed(text)

    def _on_grid_order_changed(self, *_):
        """
        Single handler for the Cluster-Organization dropdown.

        For every non-Manual choice we rebuild ``self._display_order`` from
        scratch so the Heatmap rows (which read ``_display_order`` directly)
        actually reorganise.  Previously only the Morphological branch wrote
        to ``_display_order``; picking Sequential after Morphological left
        the heatmap stuck on the morphological order.

        The order placed into ``_display_order`` always covers ALL clusters
        — valid clusters first (in the requested order), then any small /
        noisy clusters appended as a tail — so the Heatmap can still show
        every cluster, while ``_grid_cluster_order`` filters to the valid
        set for the Angle Profile grid.
        """
        if self._result is None:
            return
        text = self._cmb_grid_order.currentText()
        all_cids = sorted(self._result.cluster_counts.keys())

        if text.startswith("Morphological"):
            base = list(self._display_order) or list(all_cids)
            ordered, _info = morphological_pole_order(
                self._result.cluster_stats, base
            )
            in_order = set(ordered)
            tail = [cid for cid in base if cid not in in_order]
            self._display_order = ordered + tail
            self._populate_cluster_order_list()

        elif text.startswith("Sequential"):
            # Build display_order = sequential path (valid clusters in
            # cross-correlation order) followed by any excluded clusters
            # so the heatmap still shows the full set.
            seq = list(self._sequential_clusters)
            in_seq = set(seq)
            tail = [cid for cid in all_cids if cid not in in_seq]
            new_order = seq + tail
            if new_order:
                self._display_order = new_order
                self._populate_cluster_order_list()

        # text.startswith("Manual") → leave _display_order untouched; user
        # is in charge via the drag list.

        # Refresh both views regardless of which option was picked
        self._redraw_heatmap()
        self._redraw_grid()

    # ══════════════════════════════════════════════════════════════════════════
    # Save / export
    # ══════════════════════════════════════════════════════════════════════════
    def _save_outputs(self):
        if self._result is None:
            return
        folder = self._entry_out.text().strip()
        if not folder:
            specs = self._collect_file_specs()
            folder = str(Path(specs[0].path).parent) if specs else str(Path.home())
        os.makedirs(folder, exist_ok=True)

        dpi  = self._spin_dpi.value()
        stem = _build_output_stem(self._result)

        try:
            # ── 1. Heatmap ────────────────────────────────────────────────────
            matrix_for_limits = self._result.pivot.values
            vmin, vmax = self._heatmap_limits(matrix_for_limits)
            fig_hm = Figure(figsize=(16, 10), facecolor="white", dpi=100)
            draw_cluster_heatmap(
                fig                = fig_hm,
                result             = self._result,
                display_order      = self._display_order,
                cluster_colors     = self._cluster_colors,
                annotation_columns = self._selected_annotation_columns(),
                colormap           = self._cmb_cmap.currentText(),
                vmin               = vmin,
                vmax               = vmax,
                show_legends       = True,
            )
            heat_png = os.path.join(folder, f"{stem}_heatmap.png")
            heat_pdf = os.path.join(folder, f"{stem}_heatmap.pdf")
            fig_hm.savefig(heat_png, dpi=dpi, bbox_inches="tight",
                           facecolor="white", edgecolor="none")
            fig_hm.savefig(heat_pdf, dpi=dpi, bbox_inches="tight",
                           facecolor="white", edgecolor="none")
            plt.close(fig_hm)
            self._log(f"Heatmap → {heat_png}", "#00C9A7")

            # ── 2. Sequential grid ────────────────────────────────────────────
            grid_order = self._grid_cluster_order()
            if grid_order:
                fig_grid = Figure(figsize=(14, 9), facecolor="white", dpi=100)
                draw_publication_grid(
                    fig                = fig_grid,
                    result             = self._result,
                    cluster_order      = grid_order,
                    cluster_colors     = self._cluster_colors,
                    show_cluster_number= True,
                )
                grid_png = os.path.join(folder, f"{stem}_sequential_grid.png")
                grid_pdf = os.path.join(folder, f"{stem}_sequential_grid.pdf")
                fig_grid.savefig(grid_png, dpi=dpi, bbox_inches="tight",
                                 facecolor="white", edgecolor="none")
                fig_grid.savefig(grid_pdf, dpi=dpi, bbox_inches="tight",
                                 facecolor="white", edgecolor="none")
                plt.close(fig_grid)
                self._log(f"Sequential grid → {grid_png}", "#00C9A7")

            # ── 3. Per-cluster individual figures (±SD) ────────────────────────
            ind_dir = os.path.join(folder, f"{stem}_Individual_Cluster_Figures")
            os.makedirs(ind_dir, exist_ok=True)
            for cid in sorted(self._result.cluster_stats.keys()):
                color = self._cluster_colors.get(int(cid), "#1f77b4")
                fig_c = Figure(figsize=(5.5, 4.2), facecolor="white", dpi=100)
                draw_per_cluster_panel(
                    fig                   = fig_c,
                    result                = self._result,
                    cluster_id            = int(cid),
                    cluster_color         = color,
                    show_sd               = True,
                    show_sem              = False,
                    show_individual_traces= False,
                )
                c_png  = os.path.join(ind_dir, f"Cluster_{int(cid):03d}_mean_SD.png")
                c_tiff = os.path.join(ind_dir, f"Cluster_{int(cid):03d}_mean_SD.tiff")
                fig_c.savefig(c_png,  dpi=dpi, bbox_inches="tight",
                              facecolor="white", edgecolor="none")
                fig_c.savefig(c_tiff, dpi=dpi, bbox_inches="tight",
                              facecolor="white", edgecolor="none", format="tiff")
                plt.close(fig_c)
            self._log(f"Individual cluster figures → {ind_dir}", "#00C9A7")

            # ── 4. Mean-curve CSV ─────────────────────────────────────────────
            csv_curves = os.path.join(folder, f"{stem}_mean_curves.csv")
            self._save_mean_curves_csv(csv_curves)
            self._log(f"Mean curves CSV → {csv_curves}", "#00C9A7")

            # ── 5. Cell assignments CSV ───────────────────────────────────────
            csv_assign = os.path.join(folder, f"{stem}_assignments.csv")
            self._save_assignments_csv(csv_assign)
            self._log(f"Cell assignments CSV → {csv_assign}", "#00C9A7")

            # ── 6. Excel workbook ─────────────────────────────────────────────
            if HAS_OPENPYXL:
                xlsx = os.path.join(folder, f"{stem}_clusters.xlsx")
                self._save_excel_workbook(xlsx)
                self._log(f"Excel workbook → {xlsx}", "#00C9A7")
            else:
                self._log("Excel export skipped — openpyxl not installed.", "#F0A500")

            QMessageBox.information(self, "Saved", f"All outputs saved to:\n{folder}")

        except Exception:
            tb = traceback.format_exc()
            self._log(f"Save failed:\n{tb}", "#FF6B6B")
            QMessageBox.critical(self, "Save Error", tb[:4000])

    def _build_export_df(self) -> "pd.DataFrame":
        """Build the full per-cell export DataFrame."""
        assert self._result is not None
        res  = self._result
        meta = res.meta_df.set_index("CellID").loc[res.pivot.index].copy()

        # Cluster column
        cluster_series = res.cluster_df.set_index("CellID")["Cluster"]
        meta["Cluster"]      = cluster_series.reindex(meta.index)
        meta["HeatmapOrder"] = res.cluster_df.set_index("CellID")["HeatmapOrder"].reindex(meta.index)
        meta["Offset_deg"]   = meta.index.map(lambda c: int(res.offsets.get(c, 0)) * 6)

        # Manual display order rank
        display_rank = {int(cid): i + 1 for i, cid in enumerate(self._display_order)}
        meta["Cluster_Display_Order"] = meta["Cluster"].map(display_rank).fillna(0).astype(int)

        out = meta.reset_index().rename(columns={"index": "CellID"})
        for ang in res.angles:
            out[int(ang)] = res.pivot.loc[meta.index, int(ang)].values
        return out

    def _save_assignments_csv(self, path: str):
        self._build_export_df().to_csv(path, index=False)

    def _save_mean_curves_csv(self, path: str):
        assert self._result is not None
        rows: List[Dict] = []
        for cid in sorted(self._result.cluster_stats.keys()):
            st = self._result.cluster_stats[cid]
            for ang, mean, sd, sem in zip(
                st["angles"], st["mean_curve"], st["std_curve"], st["sem_curve"]
            ):
                rows.append({
                    "Cluster":    int(cid),
                    "Cell_Count": int(st["n_cells"]),
                    "Angle_deg":  float(ang),
                    "Mean":       float(mean),
                    "SD":         float(sd),
                    "SEM":        float(sem),
                })
        pd.DataFrame(rows).to_csv(path, index=False)

    def _save_excel_workbook(self, path: str):
        assert HAS_OPENPYXL and self._result is not None
        res = self._result
        df  = self._build_export_df().copy()

        angle_cols = [c for c in df.columns
                      if isinstance(c, (int, np.integer))
                      or (isinstance(c, str) and str(c).isdigit())]
        meta_cols  = [
            "CellID", "Cluster", "InputCondition",
            "ExperimentID", "ExperimentalID",
            "CellLine", "Condition", "Position", "Timepoint", "ZSlice",
            "Channel", "Offset_deg", "HeatmapOrder", "Cluster_Display_Order",
        ]
        other_cols = [c for c in df.columns
                      if c not in meta_cols and c not in angle_cols]
        ordered_cols = (
            [c for c in meta_cols if c in df.columns]
            + other_cols
            + sorted(angle_cols, key=lambda x: float(x))
        )
        df = df[ordered_cols].sort_values("HeatmapOrder")

        wb = Workbook()
        wb.remove(wb.active)

        cluster_fill = {
            int(cid): PatternFill(
                start_color=_CLUSTER_PALETTE_XL[(int(cid) - 1) % len(_CLUSTER_PALETTE_XL)],
                end_color  =_CLUSTER_PALETTE_XL[(int(cid) - 1) % len(_CLUSTER_PALETTE_XL)],
                fill_type  ="solid",
            )
            for cid in res.cluster_info.keys()
        }

        # Sheet 1: Cell assignments
        ws = wb.create_sheet("Cell_Assignments")
        ws["A1"] = (
            f"CellPolariS Clustering — {len(res.cluster_info)} clusters  "
            f"| cutoff={res.cutoff:.4f}  | cells={res.pivot.shape[0]}"
        )
        ws["A1"].font = XlFont(bold=True, size=13)
        ws["A2"] = _build_output_stem(res)
        ws["A2"].font = XlFont(italic=True, size=10)

        for col, header in enumerate(ordered_cols, 1):
            cell = ws.cell(row=4, column=col, value=str(header))
            cell.font = XlFont(bold=True)
            cell.fill = PatternFill(start_color="D3D3D3", end_color="D3D3D3",
                                    fill_type="solid")

        for r_idx, row in enumerate(df.itertuples(index=False), 5):
            cid_val = getattr(row, "Cluster", None)
            for c_idx, val in enumerate(row, 1):
                cell = ws.cell(row=r_idx, column=c_idx)
                if isinstance(val, (np.integer,)):
                    cell.value = int(val)
                elif isinstance(val, (np.floating,)):
                    cell.value = float(val)
                else:
                    cell.value = val
                try:
                    cid_int = int(cid_val)
                    if cid_int in cluster_fill and c_idx <= min(14, len(ordered_cols)):
                        cell.fill = cluster_fill[cid_int]
                except (TypeError, ValueError):
                    pass

        # Sheet 2: Cluster summary
        ws2 = wb.create_sheet("Cluster_Summary")
        ws2["A1"] = "Cluster summary"
        ws2["A1"].font = XlFont(bold=True, size=13)
        headers2 = ["Cluster", "Cell_Count", "Start_Row", "End_Row",
                    "Valid_Display", "Excluded_Small", "Excluded_Noise"]
        for c, h in enumerate(headers2, 1):
            ws2.cell(row=3, column=c, value=h).font = XlFont(bold=True)
            ws2.cell(row=3, column=c).fill = PatternFill(
                start_color="D3D3D3", end_color="D3D3D3", fill_type="solid"
            )
        valid_set = set(self._valid_display_clusters)
        small_set = {cid for cid, _ in self._excluded_small}
        noise_set = {cid for cid, _ in self._excluded_noise}
        for row_n, cid in enumerate(sorted(res.cluster_info.keys()), 4):
            info = res.cluster_info[cid]
            vals = [
                int(cid),
                int(info["count"]),
                int(info["start"]),
                int(info["end"]),
                "Yes" if cid in valid_set else "No",
                "Yes" if cid in small_set else "No",
                "Yes" if cid in noise_set else "No",
            ]
            for c_idx, val in enumerate(vals, 1):
                ws2.cell(row=row_n, column=c_idx, value=val)
            if cid in cluster_fill:
                for c_idx in range(1, len(vals) + 1):
                    ws2.cell(row=row_n, column=c_idx).fill = cluster_fill[cid]

        # Sheet 3: Mean curves
        ws3 = wb.create_sheet("Mean_Curves")
        ws3["A1"] = "Per-cluster mean ± SD ± SEM curves"
        ws3["A1"].font = XlFont(bold=True, size=13)
        headers3 = ["Cluster", "Cell_Count", "Angle_deg", "Mean", "SD", "SEM"]
        for c, h in enumerate(headers3, 1):
            ws3.cell(row=3, column=c, value=h).font = XlFont(bold=True)
            ws3.cell(row=3, column=c).fill = PatternFill(
                start_color="D3D3D3", end_color="D3D3D3", fill_type="solid"
            )
        cur_row = 4
        for cid in sorted(res.cluster_stats.keys()):
            st = res.cluster_stats[cid]
            for ang, mean, sd, sem in zip(
                st["angles"], st["mean_curve"], st["std_curve"], st["sem_curve"]
            ):
                row_vals = [int(cid), int(st["n_cells"]), float(ang),
                            float(mean), float(sd), float(sem)]
                for c_idx, val in enumerate(row_vals, 1):
                    ws3.cell(row=cur_row, column=c_idx, value=val)
                cur_row += 1

        # Sheet 4: Sequential path
        ws4 = wb.create_sheet("Sequential_Path")
        ws4["A1"] = "Sequential cluster path (cross-correlation)"
        ws4["A1"].font = XlFont(bold=True, size=13)
        headers4 = ["Path_Position", "Cluster", "Correlation_With_Previous", "Cell_Count"]
        for c, h in enumerate(headers4, 1):
            ws4.cell(row=3, column=c, value=h).font = XlFont(bold=True)
            ws4.cell(row=3, column=c).fill = PatternFill(
                start_color="D3D3D3", end_color="D3D3D3", fill_type="solid"
            )
        for i, cid in enumerate(self._sequential_clusters, 4):
            corr = float(self._sequential_corrs[i - 4]) if i - 4 < len(self._sequential_corrs) else 1.0
            n_c  = int(res.cluster_stats[int(cid)]["n_cells"]) if int(cid) in res.cluster_stats else None
            ws4.cell(row=i, column=1, value=i - 3)
            ws4.cell(row=i, column=2, value=int(cid))
            ws4.cell(row=i, column=3, value=corr)
            ws4.cell(row=i, column=4, value=n_c)

        wb.save(path)




# ══════════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════════
# §13  Live Cell Visualization functions
# ══════════════════════════════════════════════════════════════════════════════
#
# §13.1  _load_hemi_matrix        — wide-format CSV loader
# §13.2  _draw_live_angle_heatmap — Left | Right hemisphere heatmap
# §13.3  _draw_live_hemisphere_split — R2_L_percent vs R2_R_percent line plot
# §13.4  _draw_live_polarity_score   — R_1st_norm_percent vs Timepoint
#
# CSV format expected for hemisphere CSVs (§13.1):
#   • First column (index) : angle values  (0, 6, 12, …, 174 degrees)
#   • Remaining columns    : one per cell/timepoint
#     column header = full filename containing "T001", "T002", … token
# ──────────────────────────────────────────────────────────────────────────────

_RE_TP_NUM = re.compile(r"T(\d+)", re.IGNORECASE)


def _load_hemi_matrix(
    path: str,
) -> "tuple[np.ndarray, list[int], list[str], np.ndarray]":
    """
    §13.1  Load a Hemisphere_*_Angle_vs_Avg_Intensity CSV into a 2-D matrix.

    CSV structure
    ─────────────
    • Row index  (col 0): angle values  0, 6, 12 … 174 (degrees)
    • Columns             : cell/file identifiers — filename strings that
                            contain a T\\d+ timepoint token.

    Returns
    ───────
    angles    : np.ndarray  shape (n_angles,)   — sorted angle values (degrees)
    tp_nums   : list[int]   length n_timepoints  — timepoint integers (sorted)
    tp_labels : list[str]   length n_timepoints  — e.g. ["T001", "T002", …]
    matrix    : np.ndarray  shape (n_angles, n_timepoints)  — intensity values
    """
    if not HAS_PANDAS:
        raise RuntimeError("pandas is required.")

    df = pd.read_csv(path, index_col=0)

    # ── Convert index to numeric angles ──────────────────────────────────────
    df.index = pd.to_numeric(df.index, errors="coerce")
    df = df[df.index.notna()]

    # ── Drop reference / control columns ─────────────────────────────────────
    # Polarity pipeline appends columns like ``REFERENCE_M1`` to each
    # hemisphere CSV.  These are pure reference traces, not live timepoints,
    # and they should never appear on the timepoint axis of the heatmap.
    df = df.loc[:, [c for c in df.columns
                    if not str(c).upper().startswith("REFERENCE_")]]

    # ── Extract timepoint number from each column header ─────────────────────
    tp_info: List[tuple] = []   # (tp_num, tp_label, original_col_name)
    for col in df.columns:
        m = _RE_TP_NUM.search(str(col))
        if m:
            num   = int(m.group(1))
            label = f"T{m.group(1).zfill(3)}"
        else:
            # Column has no T###### token — skip it rather than render it as
            # a fake timepoint with a truncated string label.
            continue
        tp_info.append((num, label, col))

    # Sort columns by timepoint number
    tp_info.sort(key=lambda x: x[0])
    sorted_cols = [t[2] for t in tp_info]
    tp_nums     = [t[0] for t in tp_info]
    tp_labels   = [t[1] for t in tp_info]

    # Build matrix: rows = angles, cols = timepoints
    matrix = df[sorted_cols].values.astype(float)   # (n_angles, n_timepoints)

    # Sort rows by angle
    angles = df.index.values.astype(float)
    order  = np.argsort(angles)
    angles = angles[order]
    matrix = matrix[order, :]

    # Restrict to 0–180° hemisphere
    mask   = (angles >= 0) & (angles <= 180)
    angles = angles[mask]
    matrix = matrix[mask, :]

    return angles, tp_nums, tp_labels, matrix


def _draw_live_angle_heatmap(
    fig:        "Figure",
    left_path:  Optional[str],
    right_path: Optional[str],
    cmap:       str = "RdBu_r",
    vmin:       Optional[float] = None,
    vmax:       Optional[float] = None,
    title:      str = "",
) -> None:
    """
    §13.2  Hemisphere angle heatmap — Left and/or Right side by side.

    X-axis  : Timepoint  (extracted from column headers of the CSV)
    Y-axis  : Angle (°)  (0° at bottom → 180° at top)
    Colour  : Average intensity (shared scale across both panels)

    The colour scale is set automatically from the combined P2–P98 range
    of both matrices, or from user-supplied vmin/vmax.
    """
    fig.clf()
    fig.patch.set_facecolor("#0A1018")

    # ── Load each hemisphere ──────────────────────────────────────────────────
    L_data: Optional[tuple] = None
    R_data: Optional[tuple] = None

    def _safe_load(path):
        try:
            return _load_hemi_matrix(path)
        except Exception as exc:
            raise RuntimeError(f"Cannot load {os.path.basename(path)}: {exc}") from exc

    if left_path:
        L_data = _safe_load(left_path)
    if right_path:
        R_data = _safe_load(right_path)

    if L_data is None and R_data is None:
        ax = fig.add_subplot(111)
        ax.set_facecolor("#0A1018")
        ax.text(0.5, 0.5, "No hemisphere CSV data loaded.",
                ha="center", va="center", transform=ax.transAxes,
                color="#FF6B6B", fontsize=12)
        return

    # ── Colour scale ─────────────────────────────────────────────────────────
    all_vals = np.concatenate([
        d[3][np.isfinite(d[3])].ravel()
        for d in [L_data, R_data] if d is not None
    ])
    if vmin is None:
        vmin = float(np.nanpercentile(all_vals, 2))
    if vmax is None:
        vmax = float(np.nanpercentile(all_vals, 98))

    norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    # ── Figure layout ─────────────────────────────────────────────────────────
    has_L  = L_data is not None
    has_R  = R_data is not None
    n_pan  = has_L + has_R

    # width_ratios: [panel…, colorbar]
    gs = fig.add_gridspec(
        1, n_pan + 1,
        width_ratios=([1.0] * n_pan) + [0.035],
        wspace=0.06,
        left=0.09, right=0.92, top=0.88, bottom=0.13,
    )

    def _draw_panel(ax, mat, angles, tp_nums, tp_labels, side_title, show_yaxis):
        """Draw one heatmap panel."""
        ax.set_facecolor("#0A1018")
        for sp in ax.spines.values():
            sp.set_edgecolor("#2A3A4A")
            sp.set_linewidth(0.8)

        n_ang, n_tp = mat.shape

        im = ax.imshow(
            mat,
            aspect="auto",
            origin="lower",
            cmap=cmap,
            norm=norm,
            interpolation="bilinear",
            extent=[0, n_tp, 0, n_ang],   # keep pixel coords, remap ticks below
        )

        # ── Y-axis: angle ticks ───────────────────────────────────────────────
        # Map from pixel index to degree
        deg_step = 30
        y_ticks_deg  = np.arange(0, 181, deg_step)
        # angle array is sorted 0→180; find pixel indices
        deg_to_pix = lambda d: float(np.argmin(np.abs(angles - d)))
        y_pix  = [deg_to_pix(d) + 0.5 for d in y_ticks_deg if d <= angles.max()]
        y_lbls = [f"{int(d)}°" for d in y_ticks_deg if d <= angles.max()]
        ax.set_yticks(y_pix)
        ax.set_yticklabels(y_lbls, fontsize=9, color="#C0D0DC")

        if show_yaxis:
            ax.set_ylabel("Angle (°)", fontsize=11, color="#C0D0DC", labelpad=6)
        else:
            ax.set_yticklabels([])

        # ── X-axis: timepoint ticks ───────────────────────────────────────────
        max_xticks = 12
        step = max(1, n_tp // max_xticks)
        x_idx  = list(range(0, n_tp, step))
        x_lbls = [tp_labels[i] for i in x_idx]
        ax.set_xticks([i + 0.5 for i in x_idx])
        ax.set_xticklabels(x_lbls, rotation=45, ha="right", fontsize=8, color="#C0D0DC")
        ax.set_xlabel("Timepoint", fontsize=11, color="#C0D0DC", labelpad=5)
        ax.tick_params(which="both", length=3, color="#2A3A4A")

        # Panel title
        ax.set_title(side_title, fontsize=12, color="#E2EAF0",
                     fontweight="bold", pad=6)

        return im

    panel_idx = 0
    im_last   = None
    first_ax  = None

    if has_L:
        angles_L, tp_nums_L, tp_labels_L, mat_L = L_data
        ax_L = fig.add_subplot(gs[0, panel_idx])
        im_last = _draw_panel(
            ax_L, mat_L, angles_L, tp_nums_L, tp_labels_L,
            "Left Hemisphere", show_yaxis=True
        )
        first_ax  = ax_L
        panel_idx += 1

    if has_R:
        angles_R, tp_nums_R, tp_labels_R, mat_R = R_data
        ax_R = fig.add_subplot(gs[0, panel_idx],
                               sharey=first_ax if first_ax else None)
        im_last = _draw_panel(
            ax_R, mat_R, angles_R, tp_nums_R, tp_labels_R,
            "Right Hemisphere", show_yaxis=(not has_L)
        )
        panel_idx += 1

    # ── Colourbar ─────────────────────────────────────────────────────────────
    ax_cb = fig.add_subplot(gs[0, -1])
    cb = fig.colorbar(
        plt.cm.ScalarMappable(norm=norm, cmap=cmap),
        cax=ax_cb,
    )
    cb.set_label("Avg Intensity", fontsize=9, color="#C0D0DC", labelpad=6)
    cb.ax.yaxis.set_tick_params(color="#C0D0DC", labelsize=8)
    cb.ax.tick_params(colors="#C0D0DC")
    for sp in cb.ax.spines.values():
        sp.set_edgecolor("#2A3A4A")

    # ── Super-title ───────────────────────────────────────────────────────────
    main_title = title or "Live Cell — Hemisphere Angle Heatmap"
    fig.suptitle(main_title, fontsize=13, color="#E2EAF0", y=0.97, fontweight="bold")


def _apply_smooth(series: "pd.Series", window: Optional[int]) -> "pd.Series":
    """Apply centred rolling mean; return unchanged if window is None."""
    if window is None or window <= 1:
        return series
    return series.rolling(window=window, center=True, min_periods=1).mean()


def _parse_timepoint_column(series: "pd.Series") -> "tuple[pd.Series, list[str]]":
    """
    Convert a Timepoint column to sortable integers, handling both pure
    numeric values ("0", "1") and CellPolariS string tokens ("T000000",
    "T001", "T24", etc.).

    Returns
    -------
    numeric_series : pd.Series of float  (NaN where unparseable)
    labels         : list[str]  — original string values in sorted numeric order,
                     used for x-axis tick labels so the plot shows "T000000" etc.
    """
    # Try direct numeric conversion first (handles "0", "1", "2.5" …)
    numeric = pd.to_numeric(series, errors="coerce")

    # If at least half the values converted, treat as numeric
    if numeric.notna().mean() >= 0.5:
        labels = [str(v) for v in numeric.dropna().sort_values().unique()]
        return numeric, labels

    # Otherwise try to strip a leading alpha prefix: "T000000" → 0
    def _extract(val):
        s = str(val).strip()
        # Remove any leading non-digit characters (T, TP, t, …)
        m = re.search(r"(\d+)", s)
        return int(m.group(1)) if m else None

    numeric2 = series.apply(_extract).astype("float")

    # Build display labels: original string sorted by numeric value
    tmp = pd.DataFrame({"orig": series, "num": numeric2}).dropna(subset=["num"])
    tmp = tmp.drop_duplicates("num").sort_values("num")
    labels = tmp["orig"].tolist()

    return numeric2, labels


# Regex matching a CellPolariS timepoint token inside a filename:
#   frame_p0000_t00036_z001_C0001_Celegans_circular.tif → t00036
# Width is flexible (1-7 digits) to match the rest of the suite.
_RE_TP_IN_FILENAME = re.compile(r"(?:^|[_\W])(t\d{1,7})(?=[_\W]|$)", re.IGNORECASE)


def _resolve_timepoint_series(
    df: "pd.DataFrame",
    tp_col: Optional[str],
) -> "tuple[pd.Series, str]":
    """
    Return a Timepoint Series suitable for ``_parse_timepoint_column``.

    Some upstream pipelines write the Polarity_*.csv files with an EMPTY
    Timepoint column even though the per-row File_Name still carries a
    ``t00036``-style token.  This helper recovers timepoints from File_Name
    in that situation, so the downstream plot never silently fails.

    Returns
    -------
    series : pd.Series  — values usable as timepoint identifiers
    source : str        — "Timepoint", "File_Name", or "(none)" — describes
                          which column the values came from.
    """
    if tp_col is not None and tp_col in df.columns:
        col = df[tp_col]
        # Robust "non-empty" check that handles NaN/None, blank strings, and
        # the string "nan" (which can appear when an originally-NaN float
        # column is cast to str).  We require at least *one* row to carry a
        # real timepoint value before trusting the column.
        as_str = col.astype(str).str.strip().str.lower()
        non_empty = col.notna() & (as_str != "") & (as_str != "nan")
        if non_empty.any():
            return col, tp_col

    # Fallback: parse from File_Name
    fn_col = None
    for c in df.columns:
        if str(c).strip().lower() in ("file_name", "filename", "file", "name"):
            fn_col = c
            break
    if fn_col is None:
        return pd.Series([None] * len(df), index=df.index), "(none)"

    def _extract(fn):
        s = str(fn)
        m = _RE_TP_IN_FILENAME.search(s)
        return m.group(1).upper() if m else None

    return df[fn_col].apply(_extract), "File_Name"


def _draw_live_hemisphere_split(
    fig:            "Figure",
    summary_path:   str,
    smooth_windows: "list[Optional[int]]" = None,
    title:          str = "",
) -> None:
    """
    §13.3  R2_L_percent vs R2_R_percent line plot (Hemisphere Split).

    Each column is plotted as a separate line.  Raw data is shown as a
    faint dashed trace; smoothed curve(s) are plotted over the top as
    bold solid lines — matching GraphPad Prism publication style.

    smooth_windows : list of ints (e.g. [5] or [5, 10]) or [None] for raw only.
    """
    if smooth_windows is None:
        smooth_windows = [5]

    fig.clf()
    fig.patch.set_facecolor("#0A1018")
    ax = fig.add_subplot(111)
    ax.set_facecolor("#0A1018")
    for sp in ax.spines.values():
        sp.set_edgecolor("#2A3A4A")
        sp.set_linewidth(0.8)

    if not HAS_PANDAS:
        ax.text(0.5, 0.5, "pandas required", ha="center", va="center",
                transform=ax.transAxes, color="#FF6B6B")
        return

    try:
        df = pd.read_csv(summary_path)
    except Exception as e:
        ax.text(0.5, 0.5, f"Cannot load:\n{e}", ha="center", va="center",
                transform=ax.transAxes, color="#FF6B6B", fontsize=9)
        return

    df.columns = [c.strip() for c in df.columns]
    col_map = {c.lower(): c for c in df.columns}
    tp_col  = col_map.get("timepoint")
    l_col   = col_map.get("r2_l_percent")
    r_col   = col_map.get("r2_r_percent")

    if l_col is None and r_col is None:
        ax.text(0.5, 0.5,
                "Required columns not found.\nExpected: Timepoint, R2_L_percent, R2_R_percent",
                ha="center", va="center", transform=ax.transAxes,
                color="#FF6B6B", fontsize=9)
        return

    # Drop reference rows so they don't pollute the per-timepoint average
    if "is_reference" in col_map:
        is_ref = df[col_map["is_reference"]].astype(str).str.upper()
        df = df[~is_ref.isin({"TRUE", "1", "YES"})].copy()

    # ── Robust timepoint parsing.  When the Timepoint column is empty
    # (a known upstream gap in older Polarity pipeline output), fall back
    # to extracting the t##### token from File_Name. ────────────────────
    tp_series, tp_source = _resolve_timepoint_series(df, tp_col)
    df["_tp_num"], tp_labels = _parse_timepoint_column(tp_series)
    df = df.dropna(subset=["_tp_num"]).sort_values("_tp_num")

    if df.empty:
        msg = (f"No valid Timepoint values found in column '{tp_col}'.\n"
               "Expected formats: T000000, T001, T24, or plain numbers.")
        if tp_source == "(none)":
            msg += "\n\nNo File_Name column was available as a fallback."
        ax.text(0.5, 0.5, msg,
                ha="center", va="center", transform=ax.transAxes,
                color="#FF6B6B", fontsize=9)
        return

    # Colour palette: L=green, R=red (original column identity preserved)
    series_spec = [
        (l_col, "#2ECC71", "R2_L_percent"),
        (r_col, "#E74C3C", "R2_R_percent"),
    ]

    smooth_styles = [
        (5,  "-",  2.2, "5-pt smooth"),
        (10, "--", 2.2, "10-pt smooth"),
    ]

    for col, color, label in series_spec:
        if col is None or col not in df.columns:
            continue
        df[col] = pd.to_numeric(df[col], errors="coerce")

        # Group by numeric timepoint → mean per timepoint
        grp = df.groupby("_tp_num")[col].mean().reset_index()
        xs  = grp["_tp_num"].values
        raw = grp[col]

        # Raw data — thin faint trace
        ax.plot(xs, raw.values, color=color, linewidth=0.7, alpha=0.35,
                linestyle="-", zorder=2)

        # Smoothed curve(s)
        drawn_any_smooth = False
        for w in smooth_windows:
            if w is None:
                continue
            sty_lw = 2.2
            sty_ls = "-"
            for ws, ls, lw, _ in smooth_styles:
                if ws == w:
                    sty_ls, sty_lw = ls, lw
                    break
            smoothed = _apply_smooth(raw, w).values
            suffix = f" ({w}-pt)" if len(smooth_windows) > 1 else ""
            ax.plot(xs, smoothed, color=color, linewidth=sty_lw,
                    linestyle=sty_ls, label=f"{label}{suffix}", zorder=4)
            drawn_any_smooth = True

        # If no smoothing requested, plot raw as main labelled line
        if not drawn_any_smooth:
            ax.plot(xs, raw.values, color=color, linewidth=2.0,
                    label=label, zorder=4)

    # ── X-axis tick labels: show original timepoint strings (T000000 …) ──
    unique_nums = sorted(df["_tp_num"].dropna().unique())
    num_to_label = {}
    tmp_df = df[["_tp_num", tp_col]].drop_duplicates("_tp_num")
    for _, row in tmp_df.iterrows():
        num_to_label[row["_tp_num"]] = str(row[tp_col]).strip()
    tick_labels = [num_to_label.get(n, str(int(n))) for n in unique_nums]
    step = max(1, len(unique_nums) // 20)          # cap at ~20 ticks
    ax.set_xticks(unique_nums[::step])
    ax.set_xticklabels(tick_labels[::step], rotation=45, ha="right", fontsize=7)

    # Style
    ax.set_xlabel("Timepoint", fontsize=12, color="#C0D0DC", labelpad=5)
    ax.set_ylabel("Percentage (%)", fontsize=12, color="#C0D0DC", labelpad=5)
    ax.tick_params(colors="#C0D0DC", labelsize=9, length=4)
    ax.legend(fontsize=9, facecolor="#131E2A", edgecolor="#2A3A4A",
              labelcolor="#E2EAF0", framealpha=0.9)
    ax.grid(True, color="#1E2E3E", linewidth=0.5, linestyle="--", alpha=0.7, zorder=1)

    main_title = title or "Live Cell — R2_L_percent vs R2_R_percent"
    ax.set_title(main_title, fontsize=12, color="#E2EAF0", pad=8, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])


def _draw_live_polarity_score(
    fig:            "Figure",
    norm_path:      str,
    smooth_windows: "list[Optional[int]]" = None,
    title:          str = "",
) -> None:
    """
    §13.4  Polarity score line plot — R_1st_norm_percent vs Timepoint.

    Raw data shown as faint thin trace; smoothed curve as bold solid line.
    Style matches GraphPad Prism: clean axes, square markers on smoothed line.
    """
    if smooth_windows is None:
        smooth_windows = [5]

    fig.clf()
    fig.patch.set_facecolor("#0A1018")
    ax = fig.add_subplot(111)
    ax.set_facecolor("#0A1018")
    for sp in ax.spines.values():
        sp.set_edgecolor("#2A3A4A")
        sp.set_linewidth(0.8)

    if not HAS_PANDAS:
        ax.text(0.5, 0.5, "pandas required", ha="center", va="center",
                transform=ax.transAxes, color="#FF6B6B")
        return

    try:
        df = pd.read_csv(norm_path)
    except Exception as e:
        ax.text(0.5, 0.5, f"Cannot load:\n{e}", ha="center", va="center",
                transform=ax.transAxes, color="#FF6B6B", fontsize=9)
        return

    df.columns = [c.strip() for c in df.columns]
    col_map   = {c.lower(): c for c in df.columns}
    tp_col    = col_map.get("timepoint")

    # Accept both "R1_1st_norm_percent" (pipeline output) and
    # "R_1st_norm_percent" (legacy/alternative naming)
    score_col = (col_map.get("r1_1st_norm_percent")
                 or col_map.get("r_1st_norm_percent"))

    if score_col is None:
        found = list(df.columns)
        ax.text(0.5, 0.5,
                "Required columns not found.\n"
                "Expected: Timepoint, R1_1st_norm_percent (or R_1st_norm_percent)\n\n"
                f"Found columns:\n{', '.join(found)}",
                ha="center", va="center", transform=ax.transAxes,
                color="#FF6B6B", fontsize=8, wrap=True)
        return

    # Drop reference rows
    if "is_reference" in col_map:
        is_ref = df[col_map["is_reference"]].astype(str).str.upper()
        df = df[~is_ref.isin({"TRUE", "1", "YES"})].copy()

    # ── Robust timepoint parsing.  Falls back to File_Name when the
    # Timepoint column is empty (older Polarity output).  ─────────────
    tp_series, tp_source = _resolve_timepoint_series(df, tp_col)
    df["_tp_num"], tp_labels = _parse_timepoint_column(tp_series)
    df[score_col] = pd.to_numeric(df[score_col], errors="coerce")
    df = df.dropna(subset=["_tp_num"]).sort_values("_tp_num")

    if df.empty:
        msg = (f"No valid Timepoint values found in column '{tp_col}'.\n"
               "Expected formats: T000000, T001, T24, or plain numbers.")
        if tp_source == "(none)":
            msg += "\n\nNo File_Name column was available as a fallback."
        ax.text(0.5, 0.5, msg,
                ha="center", va="center", transform=ax.transAxes,
                color="#FF6B6B", fontsize=9)
        return

    grp = df.groupby("_tp_num")[score_col].mean().reset_index()
    xs  = grp["_tp_num"].values
    raw = grp[score_col]

    COLOR = "#E2EAF0"

    # Raw — faint background trace
    ax.plot(xs, raw.values, color=COLOR, linewidth=0.7, alpha=0.3,
            linestyle="-", zorder=2)

    # Smoothed lines
    drawn_any = False
    for w in smooth_windows:
        if w is None:
            continue
        smoothed = _apply_smooth(raw, w).values
        label = f"{score_col} ({w}-pt)" if len(smooth_windows) > 1 else score_col
        ax.plot(xs, smoothed, color=COLOR, linewidth=2.2,
                linestyle="-", label=label, zorder=4)
        # Small circle markers every N points for Prism-like style
        step_m = max(1, len(xs) // 40)
        ax.scatter(xs[::step_m], smoothed[::step_m],
                   color=COLOR, s=20, zorder=5,
                   edgecolors="#0A1018", linewidths=0.6)
        drawn_any = True

    if not drawn_any:
        # No smoothing — plot raw as main line
        ax.plot(xs, raw.values, color=COLOR, linewidth=2.0,
                label=score_col, zorder=4)
        step_m = max(1, len(xs) // 40)
        ax.scatter(xs[::step_m], raw.values[::step_m],
                   color=COLOR, s=20, zorder=5,
                   edgecolors="#0A1018", linewidths=0.6)

    # ── X-axis tick labels: show original timepoint strings (T000000 …) ──
    unique_nums = sorted(df["_tp_num"].dropna().unique())
    num_to_label = {}
    tmp_df = df[["_tp_num", tp_col]].drop_duplicates("_tp_num")
    for _, row in tmp_df.iterrows():
        num_to_label[row["_tp_num"]] = str(row[tp_col]).strip()
    tick_labels = [num_to_label.get(n, str(int(n))) for n in unique_nums]
    step = max(1, len(unique_nums) // 20)          # cap at ~20 ticks
    ax.set_xticks(unique_nums[::step])
    ax.set_xticklabels(tick_labels[::step], rotation=45, ha="right", fontsize=7)

    ax.set_xlabel("Time [min]", fontsize=12, color="#C0D0DC", labelpad=5)
    ax.set_ylabel("Polarity Score [%]", fontsize=12, color="#C0D0DC", labelpad=5)
    ax.tick_params(colors="#C0D0DC", labelsize=9, length=4)
    ax.legend(fontsize=9, facecolor="#131E2A", edgecolor="#2A3A4A",
              labelcolor="#E2EAF0", framealpha=0.9)
    ax.grid(True, color="#1E2E3E", linewidth=0.5, linestyle="--", alpha=0.7, zorder=1)

    main_title = title or "Live Cell — Polarity Score"
    ax.set_title(main_title, fontsize=12, color="#E2EAF0", pad=8, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])

# §14  Standalone entry point
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    app = QApplication(sys.argv)

    # When running standalone (no pipeline context), ctx=None is fine —
    # the panel works identically to v4.0 and all fields must be filled manually.
    # In the main CellPolariS application pass the shared PipelineContext:
    #
    #   from pipeline_context import PipelineContext
    #   ctx = PipelineContext()
    #   polarity_panel  = PolarityPanel(ctx=ctx)
    #   clustering_panel = ClusteringPanel(ctx=ctx)
    #   # Now polarity_panel.stage_completed automatically wires into
    #   # clustering_panel via ctx.state_changed.
    #
    window = ClusteringPanel(ctx=None)
    window.setWindowTitle("CellPolariS — Clustering Panel (v4.1)")
    window.resize(1640, 980)
    window.show()
    sys.exit(app.exec())
