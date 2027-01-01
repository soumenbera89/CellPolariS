"""
layout_schema.py
================
CellPolariS Standard Layout CSV — schema, validator and loader.

This module is the single source of truth for the optional plate / channel
metadata file used across the Clustering, Density, Visualisation and File
Organization panels. See `01_LAYOUT_CSV_SPEC.md` for the human-readable
specification.

Public API
----------
- ``LayoutReport``                 dataclass returned by the validator
- ``validate_layout_csv(path)``    full validation; returns ``LayoutReport``
- ``load_layout_csv(path)``        validate + return cleaned ``DataFrame``
- ``dict_to_layout_csv(...)``      one-shot migration from Python dicts
- ``JOIN_KEY_COLUMNS``             canonical join-key names
- ``RESERVED_COLUMNS``             names the pipeline writes itself

The module has **no PyQt dependencies** so it can be unit-tested
headlessly and reused by the CLI / notebooks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import pandas as pd


# ─────────────────────────────────────────────────────────────────────────────
# Canonical column names (mirrors PARSER_FIELDS in clustering_panel.py)
# ─────────────────────────────────────────────────────────────────────────────

JOIN_KEY_COLUMNS: Tuple[str, ...] = (
    "ExperimentalID",
    "CellLine",
    "Condition",
    "Position",
    "Timepoint",
    "ZSlice",
    "Channel",
)

# Pipeline-written columns — must NOT appear in a Layout CSV.
RESERVED_COLUMNS: Tuple[str, ...] = (
    "CellID",
    "Cluster",
    "HeatmapOrder",
    "Angle",
    "Intensity",
    "Angle_Bin",
    "InputCondition",
)

# Common near-miss → canonical-name map (case-insensitive lookup).
_NEAR_MISS_RENAMES: Dict[str, str] = {
    "well":           "Position",
    "wellid":         "Position",
    "well_id":        "Position",
    "position_id":    "Position",
    "experiment":     "ExperimentalID",
    "experimentid":   "ExperimentalID",
    "exp_id":         "ExperimentalID",
    "exp":            "ExperimentalID",
    "cell_line":      "CellLine",
    "cellline":       "CellLine",
    "treatment":      "Condition",
    "condition_id":   "Condition",
    "time":           "Timepoint",
    "timepoint_id":   "Timepoint",
    "t":              "Timepoint",
    "z":              "ZSlice",
    "zslice":         "ZSlice",
    "z_slice":        "ZSlice",
    "channel_id":     "Channel",
    "ch":             "Channel",
    "wavelength":     "Channel",  # warn but rename
}


# ─────────────────────────────────────────────────────────────────────────────
# Validation report
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class LayoutReport:
    """Result of validating a Layout CSV."""
    ok:                bool
    path:              str
    n_rows:            int                = 0
    join_keys_found:   List[str]          = field(default_factory=list)
    annotation_cols:   List[str]          = field(default_factory=list)
    warnings:          List[str]          = field(default_factory=list)
    errors:            List[str]          = field(default_factory=list)
    layout_kind:       str                = "unknown"   # plate / channel / combined / unknown
    df:                Optional[pd.DataFrame] = None    # cleaned frame, when ok

    def short_summary(self) -> str:
        if not self.ok:
            return f"✗ Layout CSV rejected — {len(self.errors)} error(s)"
        kind = self.layout_kind
        return (f"✓ Layout CSV accepted  "
                f"[{kind}]  "
                f"{self.n_rows} rows  "
                f"keys=[{', '.join(self.join_keys_found)}]  "
                f"annotations=[{', '.join(self.annotation_cols)}]")


# ─────────────────────────────────────────────────────────────────────────────
# Validator
# ─────────────────────────────────────────────────────────────────────────────

def validate_layout_csv(path: str | Path) -> LayoutReport:
    """
    Validate a Layout CSV against the CellPolariS standard.

    Parameters
    ----------
    path : str or Path
        Path to a UTF-8, header-row, comma-separated CSV file.

    Returns
    -------
    LayoutReport
        Inspect ``report.ok``. When ``True``, ``report.df`` holds the
        cleaned frame (whitespace-stripped, near-miss columns renamed).
    """
    p = Path(path)
    rep = LayoutReport(ok=False, path=str(p))

    if not p.is_file():
        rep.errors.append(f"File not found: {p}")
        return rep

    try:
        df = pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8")
    except UnicodeDecodeError as e:
        rep.errors.append(f"File is not UTF-8 encoded: {e}")
        return rep
    except Exception as e:
        rep.errors.append(f"Could not parse CSV: {e}")
        return rep

    if df.empty:
        rep.errors.append("CSV has a header but no data rows.")
        return rep

    # 1. Strip whitespace from header + cells
    df.columns = [str(c).strip() for c in df.columns]
    for c in df.columns:
        df[c] = df[c].astype(str).str.strip()

    # 2. Apply near-miss column renames (case-insensitive)
    rename_map: Dict[str, str] = {}
    for c in df.columns:
        target = _NEAR_MISS_RENAMES.get(c.lower())
        if target and target != c and target not in df.columns:
            rename_map[c] = target
            rep.warnings.append(f"Column '{c}' looks like '{target}' — renamed.")
    if rename_map:
        df = df.rename(columns=rename_map)

    # 3. Check for reserved column collisions
    bad_reserved = [c for c in df.columns if c in RESERVED_COLUMNS]
    if bad_reserved:
        rep.errors.append(
            "Layout CSV uses reserved column name(s) that the pipeline writes "
            f"itself: {bad_reserved}.  Rename them."
        )

    # 4. Identify join keys
    join_keys_found = [c for c in JOIN_KEY_COLUMNS if c in df.columns]
    if not join_keys_found:
        rep.errors.append(
            "No join-key columns detected.  At least one of "
            f"{list(JOIN_KEY_COLUMNS)} must appear as a column header."
        )
        return rep
    rep.join_keys_found = join_keys_found

    # 5. Annotation columns = everything else
    annotation_cols = [c for c in df.columns if c not in join_keys_found and c not in RESERVED_COLUMNS]
    if not annotation_cols:
        rep.errors.append(
            "Layout CSV must contain at least one annotation column "
            "beyond the join keys."
        )
        return rep
    rep.annotation_cols = annotation_cols

    # 6. Empty cells in join keys are forbidden
    for k in join_keys_found:
        empty_rows = df.index[df[k] == ""].tolist()
        if empty_rows:
            rep.errors.append(
                f"Join-key column '{k}' has empty cells in rows "
                f"{[r + 2 for r in empty_rows[:6]]}"
                f"{' …' if len(empty_rows) > 6 else ''}.  "
                f"(Row numbers are 1-based and include the header row.)"
            )

    # 7. Uniqueness of (join_keys) tuple
    dup_mask = df.duplicated(subset=join_keys_found, keep=False)
    if dup_mask.any():
        dup_rows = df.index[dup_mask].tolist()
        rep.errors.append(
            f"Duplicate join-key combinations detected in {dup_mask.sum()} row(s) "
            f"(rows {[r + 2 for r in dup_rows[:6]]}"
            f"{' …' if len(dup_rows) > 6 else ''}).  "
            "Each combination of join keys must appear at most once."
        )

    if rep.errors:
        return rep

    # 8. Classify layout kind for the UI
    if "Position" in join_keys_found and "Channel" in join_keys_found:
        rep.layout_kind = "combined"
    elif "Channel" in join_keys_found:
        rep.layout_kind = "channel"
    elif "Position" in join_keys_found:
        rep.layout_kind = "plate"
    else:
        rep.layout_kind = "combined"

    rep.n_rows = int(len(df))
    rep.df     = df.reset_index(drop=True)
    rep.ok     = True
    return rep


# ─────────────────────────────────────────────────────────────────────────────
# Convenience loader
# ─────────────────────────────────────────────────────────────────────────────

def load_layout_csv(path: str | Path) -> pd.DataFrame:
    """
    Validate and return the cleaned Layout DataFrame in one call.
    Raises ``ValueError`` with a multiline message if validation fails.
    """
    rep = validate_layout_csv(path)
    if not rep.ok:
        raise ValueError("Layout CSV rejected:\n  - " + "\n  - ".join(rep.errors))
    return rep.df  # type: ignore[return-value]


# ─────────────────────────────────────────────────────────────────────────────
# Migration helper — turn a {position: cell_type} dict into a Layout CSV
# ─────────────────────────────────────────────────────────────────────────────

def dict_to_layout_csv(
    mapping:        Mapping[str, str],
    experiment_id:  str,
    key_field:      str   = "Position",
    value_field:    str   = "CellType",
    out_path:       Optional[str | Path] = None,
    extra_columns:  Optional[Mapping[str, Sequence[str]]] = None,
) -> pd.DataFrame:
    """
    Convert a Python dict (e.g. ``_LAYOUT_115_plus``) into a Layout CSV.

    Parameters
    ----------
    mapping : dict
        ``{join_value: annotation_value}``, e.g. ``{"1A": "HSC", "1B": "MkP"}``.
    experiment_id : str
        Value written into the ``ExperimentalID`` column for every row.
    key_field : str
        Column the mapping keys belong to.  Default ``"Position"``.
    value_field : str
        Column the mapping values belong to.  Default ``"CellType"``.
    out_path : path-like, optional
        If given, the CSV is also written to disk.
    extra_columns : dict, optional
        Extra annotation columns, length must match ``len(mapping)``.

    Returns
    -------
    pandas.DataFrame
        The constructed (and validated) Layout DataFrame.
    """
    if key_field not in JOIN_KEY_COLUMNS:
        raise ValueError(f"key_field must be one of {JOIN_KEY_COLUMNS}, got {key_field!r}")

    rows = []
    for k, v in mapping.items():
        rows.append({
            "ExperimentalID": str(experiment_id),
            key_field:        str(k).strip(),
            value_field:      str(v).strip(),
        })
    df = pd.DataFrame(rows)

    if extra_columns:
        for col, values in extra_columns.items():
            if len(values) != len(df):
                raise ValueError(
                    f"extra_columns['{col}'] has {len(values)} entries, "
                    f"expected {len(df)}."
                )
            df[col] = list(values)

    if out_path is not None:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_path, index=False, encoding="utf-8")

    # Round-trip validation: makes sure the dict produced a legal CSV.
    if out_path is not None:
        rep = validate_layout_csv(out_path)
        if not rep.ok:
            raise ValueError("Generated layout failed validation:\n  - "
                             + "\n  - ".join(rep.errors))
    return df


# ─────────────────────────────────────────────────────────────────────────────
# Self-test
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import tempfile, os

    # 1. Build a plate-layout CSV from a dict
    LAYOUT_115_plus = {
        "1A": "HSC",        "1B": "MkP",        "1C": "ProEry",
        "2A": "MPP1",       "2B": "GMP",        "2C": "CFU-E",
        "3A": "MPP2",       "3B": "PreGM",
        "4A": "MPP3",       "4B": "PreCFU-E",
        "5A": "MPP4",       "5B": "PreMegE",
        "6A": "CD150-HSC",  "6B": "CFU-E",
    }
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "test_layout.csv")
        df = dict_to_layout_csv(
            LAYOUT_115_plus,
            experiment_id="260219SP04",
            out_path=p,
            extra_columns={
                "Lineage": ["Stem", "Mk", "Ery", "Multipotent", "Myeloid", "Ery",
                            "Multipotent", "Myeloid", "Multipotent", "Ery",
                            "Multipotent", "MegE", "Stem", "Ery"],
            },
        )
        rep = validate_layout_csv(p)
        print(rep.short_summary())
        print("Warnings:", rep.warnings)
        print("Errors  :", rep.errors)
        assert rep.ok
        assert rep.layout_kind == "plate"
        assert rep.n_rows == len(LAYOUT_115_plus)

    # 2. Reject duplicate join keys
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "bad.csv")
        pd.DataFrame([
            {"ExperimentalID": "X", "Position": "1A", "CellType": "HSC"},
            {"ExperimentalID": "X", "Position": "1A", "CellType": "MkP"},  # dup
        ]).to_csv(p, index=False)
        rep = validate_layout_csv(p)
        assert not rep.ok
        assert any("Duplicate" in e for e in rep.errors)
        print("Duplicate-row rejection OK:", rep.errors[0])

    # 3. Channel-keyed layout
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "channel.csv")
        pd.DataFrame([
            {"ExperimentalID": "260219SP04", "Channel": "C0001", "Marker": "DAPI"},
            {"ExperimentalID": "260219SP04", "Channel": "C0002", "Marker": "Tubulin"},
            {"ExperimentalID": "260219SP04", "Channel": "C0003", "Marker": "pCDC42"},
        ]).to_csv(p, index=False)
        rep = validate_layout_csv(p)
        assert rep.ok and rep.layout_kind == "channel"
        print("Channel-layout OK:", rep.short_summary())

    # 4. Near-miss rename
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "nearmiss.csv")
        pd.DataFrame([
            {"experimentid": "X", "well": "1A", "CellType": "HSC"},
            {"experimentid": "X", "well": "1B", "CellType": "MkP"},
        ]).to_csv(p, index=False)
        rep = validate_layout_csv(p)
        assert rep.ok
        assert any("renamed" in w for w in rep.warnings)
        print("Near-miss rename OK:", rep.warnings)

    print("\nAll self-tests passed.")
