"""
cell_deletion.py
================
Professional, **soft-delete** removal of individual cells from a completed
segmentation run.

Why this module exists
----------------------
After segmentation, the *Single-cell Verification* panel lets the user spot
mis-segmented cells (debris, dust, edge artefacts, fragmented cells, …).
Until now the only way to remove them was to re-run segmentation with
different parameters — wasteful when 99 % of the cells are perfect.

This module provides the *correct* way to drop a small number of cells:

1.  Every artefact that belongs to a cell is **moved** (not deleted) into a
    timestamped *recycle bin* directory  `<out>/.deleted/<YYYYMMDD-HHMMSS>/`
    so the operation is reversible.
2.  The full-image label mask is updated:  the dropped label is zeroed,
    **other labels keep their original IDs** (preserving the
    `_C{cid:04d}_` filename contract used by every downstream tool).
3.  `cell_features.csv` and `segmentation_summary.csv` are updated atomically
    (write-to-temp + rename) so a crash mid-update never leaves a half-written
    table on disk.
4.  A `manifest.json` is dropped inside the recycle-bin folder describing
    exactly what was moved and which CSV rows were removed — both for
    forensics and as the basis for a future "Restore" feature.

The original *raw* input images are never touched.  Only segmentation
*outputs* — masks, cell crops, verification PNGs, CSV rows — are modified.

Public API
----------
- ``CellIdentity(base, cid)``                 lightweight (base, cell_id) pair
- ``parse_cell_identity(filepath) -> Optional[CellIdentity]``
- ``DeletionPlan``                            what a deletion would do
- ``DeletionResult``                          what a deletion did do
- ``build_deletion_plan(identities, folders) -> DeletionPlan``
- ``execute_deletion(plan, folders) -> DeletionResult``
- ``CellDeletionConfirmDialog``               PyQt6 confirmation dialog
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

# Numpy/tifffile are imported lazily inside the functions that need them so
# this module remains importable in headless / test contexts.


# ─────────────────────────────────────────────────────────────────────────────
#  Identity parsing
# ─────────────────────────────────────────────────────────────────────────────

_CELL_ID_RE = re.compile(r"^(.+)_C(\d+)_.+$")


@dataclass(frozen=True)
class CellIdentity:
    """A (base_image_name, cell_id) pair — uniquely identifies one cell."""
    base: str
    cid:  int

    def __str__(self) -> str:
        return f"{self.base} · C{self.cid:04d}"


def parse_cell_identity(filepath: str) -> Optional[CellIdentity]:
    """
    Extract `(base, cid)` from a verification-PNG / cell-crop filename.

    Recognises both naming conventions in the codebase:
      • `<base>_C<NNNN>_verification.png`   (single-cell verification crops)
      • `<base>_C<NNNN>_<ch>.tiff`          (per-channel cell crops)
      • `<base>_C<NNNN>_mask.tiff`          (per-cell mask crops)

    The regex is greedy on ``<base>`` so even if the base itself contains
    a `_C<NNNN>_` substring (rare but possible) the **last** match wins —
    which is the cell-ID the worker actually wrote.

    Returns ``None`` for files that do not encode a cell id (e.g. the
    full-image `<base>_verification.png` overview that the fallback path
    sometimes shows in the grid).
    """
    if not filepath:
        return None
    name = os.path.basename(filepath)
    stem, _ = os.path.splitext(name)
    m = _CELL_ID_RE.match(stem)
    if not m:
        return None
    try:
        return CellIdentity(base=m.group(1), cid=int(m.group(2)))
    except (TypeError, ValueError):
        return None


# ─────────────────────────────────────────────────────────────────────────────
#  Folder contract
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class OutputFolders:
    """
    Resolved paths the deletion engine works with.  Built from the segmentation
    ``result`` dict so the verification widget can pass it in unchanged.

    Any field can be empty / missing — the engine tolerates incomplete trees
    gracefully and simply skips the artefacts it cannot find.
    """
    out_folder:          str = ""   # parent of masks/cells/verification_cells
    masks_folder:        str = ""   # <out>/masks            (full-image label TIFFs)
    cells_folder:        str = ""   # <out>/cells            (per-channel + masks/)
    verification_folder: str = ""   # <out>/verification_cells (per-cell PNGs)
    cells_csv:           str = ""   # <out>/cell_features.csv
    summary_csv:         str = ""   # <out>/segmentation_summary.csv

    @classmethod
    def from_result(cls, result: dict) -> "OutputFolders":
        """Build from the segmentation worker's ``result`` payload."""
        masks_folder = (result or {}).get("masks_folder", "") or ""
        cells_folder = (result or {}).get("cells_folder", "") or ""
        out_folder   = ""
        if masks_folder:
            out_folder = os.path.dirname(masks_folder)
        elif cells_folder:
            out_folder = os.path.dirname(cells_folder)
        ver = (result or {}).get("cell_verification_folder", "") or ""
        if not ver and out_folder:
            cand = os.path.join(out_folder, "verification_cells")
            if os.path.isdir(cand):
                ver = cand
        cells_csv = (result or {}).get("cells_csv", "") or ""
        if not cells_csv and out_folder:
            cand = os.path.join(out_folder, "cell_features.csv")
            if os.path.isfile(cand):
                cells_csv = cand
        summary_csv = ""
        if out_folder:
            cand = os.path.join(out_folder, "segmentation_summary.csv")
            if os.path.isfile(cand):
                summary_csv = cand
        return cls(
            out_folder          = out_folder,
            masks_folder        = masks_folder,
            cells_folder        = cells_folder,
            verification_folder = ver,
            cells_csv           = cells_csv,
            summary_csv         = summary_csv,
        )


# ─────────────────────────────────────────────────────────────────────────────
#  Planning
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class DeletionPlan:
    """
    A *preview* of what `execute_deletion` will do.
    Used by the confirmation dialog to show the user precisely what changes.
    """
    identities:    List[CellIdentity]            = field(default_factory=list)
    # Files that exist on disk and will be moved to the recycle bin.
    files_to_move: List[str]                     = field(default_factory=list)
    # Mask files that will be rewritten (label zeroed for affected IDs).
    masks_to_update: Dict[str, List[int]]         = field(default_factory=dict)
    # Rows that will be dropped from cell_features.csv  → (base, cid) keys.
    csv_rows_to_drop: List[Tuple[str, int]]       = field(default_factory=list)
    # Per-base counts for the summary CSV update.
    summary_decrements: Dict[str, int]            = field(default_factory=dict)
    # Cosmetic counts for the dialog.
    n_cells:           int                       = 0
    n_images:          int                       = 0
    n_files:           int                       = 0
    n_csv_rows:        int                       = 0


def _by_base(identities: Iterable[CellIdentity]) -> Dict[str, List[int]]:
    """Group `[CellIdentity]` by base image -> sorted unique cell IDs."""
    out: Dict[str, Set[int]] = {}
    for ci in identities:
        out.setdefault(ci.base, set()).add(int(ci.cid))
    return {b: sorted(ids) for b, ids in out.items()}


def build_deletion_plan(
    identities: Sequence[CellIdentity],
    folders:    OutputFolders,
) -> DeletionPlan:
    """
    Scan the output tree and figure out precisely what `execute_deletion`
    will move / rewrite / drop.  Does **not** modify anything on disk.
    """
    plan = DeletionPlan()
    if not identities:
        return plan

    # De-dupe by (base, cid).
    seen: Set[Tuple[str, int]] = set()
    uniq: List[CellIdentity]   = []
    for ci in identities:
        key = (ci.base, int(ci.cid))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(ci)
    plan.identities = uniq

    grouped = _by_base(uniq)
    plan.n_cells  = len(uniq)
    plan.n_images = len(grouped)

    # ── 1. Per-cell artefacts (verification PNG, cell mask, per-channel crops)
    files: List[str] = []

    if folders.verification_folder and os.path.isdir(folders.verification_folder):
        for base, ids in grouped.items():
            for cid in ids:
                fp = os.path.join(
                    folders.verification_folder,
                    f"{base}_C{cid:04d}_verification.png",
                )
                if os.path.isfile(fp):
                    files.append(fp)

    if folders.cells_folder and os.path.isdir(folders.cells_folder):
        # Per-cell mask crop.
        cmd = os.path.join(folders.cells_folder, "masks")
        if os.path.isdir(cmd):
            for base, ids in grouped.items():
                for cid in ids:
                    fp = os.path.join(cmd, f"{base}_C{cid:04d}_mask.tiff")
                    if os.path.isfile(fp):
                        files.append(fp)
        # Per-channel crops — one TIFF per channel sub-folder.
        try:
            channels = [
                name for name in os.listdir(folders.cells_folder)
                if os.path.isdir(os.path.join(folders.cells_folder, name))
                and name.lower() != "masks"
            ]
        except OSError:
            channels = []
        for ch in channels:
            ch_dir = os.path.join(folders.cells_folder, ch)
            for base, ids in grouped.items():
                for cid in ids:
                    # Worker writes `_C0001_<ch>.tiff` (matching `_extract_cells`).
                    for ext in ("tiff", "tif"):
                        fp = os.path.join(ch_dir, f"{base}_C{cid:04d}_{ch}.{ext}")
                        if os.path.isfile(fp):
                            files.append(fp)
                            break

    plan.files_to_move = files
    plan.n_files       = len(files)

    # ── 2. Full-image label masks
    if folders.masks_folder and os.path.isdir(folders.masks_folder):
        for base, ids in grouped.items():
            fp = os.path.join(folders.masks_folder, f"{base}_fullmask.tiff")
            if os.path.isfile(fp):
                plan.masks_to_update[fp] = ids

    # ── 3. cell_features.csv rows
    csv_drops: List[Tuple[str, int]] = []
    for base, ids in grouped.items():
        for cid in ids:
            csv_drops.append((base, cid))
    plan.csv_rows_to_drop = csv_drops
    plan.n_csv_rows = len(csv_drops)

    # ── 4. summary CSV decrements
    plan.summary_decrements = {b: len(ids) for b, ids in grouped.items()}

    return plan


# ─────────────────────────────────────────────────────────────────────────────
#  Execution
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class DeletionResult:
    ok:           bool         = True
    n_moved:      int          = 0
    n_failed:     int          = 0
    failures:     List[str]    = field(default_factory=list)
    recycle_bin:  str          = ""    # absolute path of the .deleted/<ts>/ folder
    cells_removed:int          = 0
    images_affected: int       = 0
    mask_updates: int          = 0
    csv_rows_removed: int      = 0
    manifest_path: str         = ""


def _make_recycle_bin(out_folder: str) -> str:
    ts  = datetime.now().strftime("%Y%m%d-%H%M%S")
    rb  = os.path.join(out_folder, ".deleted", ts)
    os.makedirs(rb, exist_ok=True)
    return rb


def _relmove(src: str, src_root: str, recycle_bin: str) -> str:
    """
    Move `src` into `recycle_bin` preserving its path relative to `src_root`.
    Falls back to a flat basename copy if a relative path cannot be computed
    (e.g. on Windows when paths are on different drives).
    Returns the absolute destination path.
    """
    try:
        rel = os.path.relpath(src, src_root)
        if rel.startswith(".."):
            raise ValueError("path outside out_folder")
    except ValueError:
        rel = os.path.basename(src)
    dst = os.path.join(recycle_bin, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.move(src, dst)
    return dst


def _update_mask_file(fp: str, drop_ids: Sequence[int], recycle_bin: str,
                      src_root: str) -> None:
    """
    Rewrite a full-image label mask, zeroing the `drop_ids` labels.
    Keeps a copy of the original under  `<recycle_bin>/masks_before/`.
    Also updates the side-car `<base>_metadata.json` if present.
    """
    import numpy as np
    try:
        import tifffile  # type: ignore
        _has_tf = True
    except Exception:
        _has_tf = False

    # 1. backup original
    try:
        rel  = os.path.relpath(fp, src_root)
        if rel.startswith(".."):
            rel = os.path.basename(fp)
    except ValueError:
        rel = os.path.basename(fp)
    backup_root = os.path.join(recycle_bin, "masks_before")
    bak         = os.path.join(backup_root, rel)
    os.makedirs(os.path.dirname(bak), exist_ok=True)
    shutil.copy2(fp, bak)

    # 2. read + zero labels + write
    if _has_tf:
        arr = tifffile.imread(fp)
    else:
        from skimage.io import imread  # type: ignore
        arr = imread(fp)

    arr = np.asarray(arr)
    for cid in drop_ids:
        arr[arr == cid] = 0

    if _has_tf:
        tifffile.imwrite(fp, arr)
    else:
        from skimage.io import imsave   # type: ignore
        imsave(fp, arr)

    # 3. metadata json
    base_stem = os.path.basename(fp).replace("_fullmask.tiff", "") \
                                    .replace("_fullmask.tif",  "")
    meta_fp = os.path.join(os.path.dirname(fp), f"{base_stem}_metadata.json")
    if os.path.isfile(meta_fp):
        try:
            with open(meta_fp, "r") as f:
                meta = json.load(f)
            ids = [i for i in meta.get("cell_ids", []) if int(i) not in set(drop_ids)]
            meta["cell_ids"]   = ids
            meta["cell_count"] = len(ids)
            # atomic write
            tmp = meta_fp + ".tmp"
            with open(tmp, "w") as f:
                json.dump(meta, f, indent=2)
            os.replace(tmp, meta_fp)
        except Exception:
            pass


def _update_features_csv(csv_path: str, drop_keys: Sequence[Tuple[str, int]],
                         recycle_bin: str) -> int:
    """
    Drop rows whose (image_name, cell_id) matches `drop_keys`.
    Returns the number of rows removed.  Writes a `.csv_before/` backup
    of the original CSV into the recycle bin first.
    """
    if not csv_path or not os.path.isfile(csv_path):
        return 0
    # backup
    bak_root = os.path.join(recycle_bin, "csv_before")
    os.makedirs(bak_root, exist_ok=True)
    shutil.copy2(csv_path, os.path.join(bak_root, os.path.basename(csv_path)))

    drop_set = {(str(b), int(c)) for b, c in drop_keys}
    kept: List[dict] = []
    removed = 0
    fieldnames: List[str] = []
    with open(csv_path, "r", newline="") as f:
        rdr = csv.DictReader(f)
        fieldnames = list(rdr.fieldnames or [])
        for row in rdr:
            try:
                cid_val = int(float(row.get("cell_id", "")))
            except (TypeError, ValueError):
                kept.append(row)
                continue
            base_val = str(row.get("image_name", ""))
            if (base_val, cid_val) in drop_set:
                removed += 1
                continue
            kept.append(row)

    tmp = csv_path + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(kept)
    os.replace(tmp, csv_path)
    return removed


def _update_summary_csv(csv_path: str, decrements: Dict[str, int],
                        recycle_bin: str) -> int:
    """
    Decrement the `cell_count` column for each affected base name.
    Returns the number of summary rows updated.
    """
    if not csv_path or not os.path.isfile(csv_path) or not decrements:
        return 0
    bak_root = os.path.join(recycle_bin, "csv_before")
    os.makedirs(bak_root, exist_ok=True)
    shutil.copy2(csv_path, os.path.join(bak_root, os.path.basename(csv_path)))

    rows: List[dict] = []
    fieldnames: List[str] = []
    updated = 0
    with open(csv_path, "r", newline="") as f:
        rdr = csv.DictReader(f)
        fieldnames = list(rdr.fieldnames or [])
        for row in rdr:
            base = str(row.get("base_name", ""))
            if base in decrements:
                try:
                    cur = int(float(row.get("cell_count", "0")))
                except (TypeError, ValueError):
                    cur = 0
                row["cell_count"] = str(max(0, cur - decrements[base]))
                updated += 1
            rows.append(row)
    tmp = csv_path + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, csv_path)
    return updated


def execute_deletion(plan: DeletionPlan, folders: OutputFolders) -> DeletionResult:
    """
    Carry out a plan returned by :func:`build_deletion_plan`.

    Semantics
    ---------
    *Soft-delete*: per-cell artefacts are *moved* into
    ``<out_folder>/.deleted/<timestamp>/`` so the user can recover them
    by hand if they realise a mistake.  CSVs and masks are rewritten
    atomically (write-temp + rename); originals are copied into
    ``<recycle_bin>/csv_before/`` and ``<recycle_bin>/masks_before/``.

    The function never raises for missing files — those are reported in
    `result.failures` but do not abort the operation.
    """
    res = DeletionResult()
    if not plan.identities:
        return res
    if not folders.out_folder:
        res.ok = False
        res.failures.append("Output folder is not set — refusing to delete.")
        return res

    rb = _make_recycle_bin(folders.out_folder)
    res.recycle_bin = rb

    # 1. Move per-cell artefacts
    for fp in plan.files_to_move:
        try:
            _relmove(fp, folders.out_folder, rb)
            res.n_moved += 1
        except Exception as exc:
            res.n_failed += 1
            res.failures.append(f"{fp}: {exc}")

    # 2. Rewrite full-image masks (and side-car metadata)
    for mask_fp, drop_ids in plan.masks_to_update.items():
        try:
            _update_mask_file(mask_fp, drop_ids, rb, folders.out_folder)
            res.mask_updates += 1
        except Exception as exc:
            res.n_failed += 1
            res.failures.append(f"{mask_fp}: {exc}")

    # 3. Drop CSV rows
    try:
        res.csv_rows_removed = _update_features_csv(
            folders.cells_csv, plan.csv_rows_to_drop, rb)
    except Exception as exc:
        res.n_failed += 1
        res.failures.append(f"{folders.cells_csv}: {exc}")

    # 4. Update summary CSV
    try:
        _update_summary_csv(folders.summary_csv, plan.summary_decrements, rb)
    except Exception as exc:
        res.n_failed += 1
        res.failures.append(f"{folders.summary_csv}: {exc}")

    res.cells_removed   = plan.n_cells
    res.images_affected = plan.n_images

    # 5. Manifest — forensic + future-restore handle
    manifest = {
        "timestamp":         datetime.now().isoformat(timespec="seconds"),
        "out_folder":        folders.out_folder,
        "cells_removed":     plan.n_cells,
        "images_affected":   plan.n_images,
        "files_moved":       res.n_moved,
        "csv_rows_removed":  res.csv_rows_removed,
        "mask_updates":      res.mask_updates,
        "removed_by_image":  {b: list(map(int, ids))
                              for b, ids in _by_base(plan.identities).items()},
        "failures":          list(res.failures),
    }
    mf = os.path.join(rb, "manifest.json")
    try:
        with open(mf, "w") as f:
            json.dump(manifest, f, indent=2)
        res.manifest_path = mf
    except Exception:
        pass

    if res.n_failed > 0 and res.n_moved == 0 and res.mask_updates == 0:
        res.ok = False

    return res


# ─────────────────────────────────────────────────────────────────────────────
#  Confirmation dialog (PyQt6, optional)
# ─────────────────────────────────────────────────────────────────────────────

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import (
        QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QTextEdit,
        QVBoxLayout, QWidget,
    )
    _HAS_QT = True
except Exception:  # pragma: no cover
    _HAS_QT = False


def _human_count(n: int, singular: str, plural: Optional[str] = None) -> str:
    if n == 1:
        return f"1 {singular}"
    return f"{n} {plural or singular + 's'}"


class CellDeletionConfirmDialog(QDialog if _HAS_QT else object):       # type: ignore[misc]
    """
    Professional confirmation dialog for cell deletion.

    Renders a clear summary of what will change on disk and reassures the
    user that:
      • original raw images are **not** touched
      • removed artefacts are **moved** (not destroyed) to a recycle bin
      • the operation can be recovered by hand if needed
    """

    def __init__(self, plan: "DeletionPlan", folders: "OutputFolders",
                 parent=None):
        if not _HAS_QT:
            raise RuntimeError("PyQt6 is not available.")
        super().__init__(parent)
        self._plan    = plan
        self._folders = folders
        self.setWindowTitle("Remove selected cells")
        self.setModal(True)
        self.resize(620, 540)
        self.setStyleSheet(
            "QDialog{background:#1B2A3D;}"
            "QLabel{color:#E8EFF5;background:transparent;}"
            "QTextEdit{background:#152332;border:1px solid #2A3F58;"
            "border-radius:8px;padding:10px;color:#C8D6E5;"
            "font-family:'Cascadia Code','Fira Code','Consolas',monospace;"
            "font-size:12px;}"
        )

        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(14)

        # ── Header
        title = QLabel("Confirm cell removal")
        title.setStyleSheet(
            "color:#E8EFF5;font-size:18px;font-weight:700;background:transparent;")
        v.addWidget(title)

        subtitle = QLabel(
            f"You are about to remove "
            f"<span style='color:#FF9090;font-weight:700;'>"
            f"{_human_count(plan.n_cells, 'cell')}"
            f"</span> across "
            f"<span style='color:#E8EFF5;font-weight:700;'>"
            f"{_human_count(plan.n_images, 'image')}"
            f"</span> from the segmentation outputs.")
        subtitle.setStyleSheet(
            "color:#A8BACB;font-size:13px;background:transparent;")
        subtitle.setWordWrap(True)
        v.addWidget(subtitle)

        # ── What changes / what stays  panel
        info = QFrame()
        info.setStyleSheet(
            "QFrame{background:#152332;border:1px solid #2A3F58;border-radius:10px;}")
        ig = QVBoxLayout(info)
        ig.setContentsMargins(16, 14, 16, 14)
        ig.setSpacing(8)

        ig.addWidget(_dlg_section_title("What changes on disk"))
        ig.addWidget(_dlg_bullet(
            f"{_human_count(plan.n_files, 'file')} moved to the recycle bin",
            "▸"))
        ig.addWidget(_dlg_bullet(
            f"{_human_count(len(plan.masks_to_update), 'mask')} rewritten "
            "(only the dropped labels are zeroed)",
            "▸"))
        ig.addWidget(_dlg_bullet(
            f"{_human_count(plan.n_csv_rows, 'row')} dropped from "
            "<code>cell_features.csv</code>",
            "▸"))

        ig.addWidget(_dlg_section_title("What is NOT touched"))
        ig.addWidget(_dlg_bullet(
            "Your raw input images stay exactly as they are.", "✓",
            color="#7ECFA0"))
        ig.addWidget(_dlg_bullet(
            "Removed artefacts are <b>moved</b>, not deleted — "
            "they live in <code>.deleted/&lt;timestamp&gt;/</code> under "
            "your output folder.", "✓", color="#7ECFA0"))
        ig.addWidget(_dlg_bullet(
            "Other cells keep their original IDs — downstream stages "
            "(Morphology, Polarity, Cluster) continue to find them.",
            "✓", color="#7ECFA0"))

        v.addWidget(info)

        # ── Detail list (collapsible-feel via small heading + scrollable text)
        det_title = QLabel("Cells to remove")
        det_title.setStyleSheet(
            "color:#00C9A7;font-size:11px;font-weight:700;letter-spacing:1.6px;"
            "background:transparent;")
        v.addWidget(det_title)

        details = QTextEdit()
        details.setReadOnly(True)
        details.setMaximumHeight(140)
        details.setPlainText(self._details_text())
        v.addWidget(details)

        # ── Buttons
        bb = QHBoxLayout()
        bb.setSpacing(10)
        bb.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(
            "QPushButton{background:transparent;color:#A8BACB;"
            "border:1.5px solid #3A4D68;border-radius:8px;"
            "padding:8px 22px;font-size:13px;font-weight:600;}"
            "QPushButton:hover{color:#E8EFF5;border-color:#5C7392;}")
        cancel.clicked.connect(self.reject)

        confirm = QPushButton(
            f"Remove {plan.n_cells} cell{'s' if plan.n_cells != 1 else ''}")
        confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm.setStyleSheet(
            "QPushButton{background:#C84855;color:#FFFFFF;"
            "border:none;border-radius:8px;"
            "padding:9px 22px;font-size:13px;font-weight:700;}"
            "QPushButton:hover{background:#D85565;}"
            "QPushButton:pressed{background:#A03844;}")
        confirm.clicked.connect(self.accept)
        # Confirm button gets focus so Enter accepts; users can still press
        # Esc to cancel.
        confirm.setDefault(True)

        bb.addWidget(cancel)
        bb.addWidget(confirm)
        v.addLayout(bb)

    def _details_text(self) -> str:
        """Group identities by base image for a clean two-column view."""
        grouped = _by_base(self._plan.identities)
        if not grouped:
            return "(none)"
        lines: List[str] = []
        for base in sorted(grouped):
            ids = grouped[base]
            # Compact run-length-style list: 3 5 7-12 14
            ids_s = _compact_id_list(ids)
            lines.append(f"{base}    →   {ids_s}    ({len(ids)})")
        return "\n".join(lines)


def _compact_id_list(ids: Sequence[int]) -> str:
    """Render ``[1,2,3,5,7,8,9]`` as ``"1–3, 5, 7–9"``."""
    if not ids:
        return ""
    s = sorted(set(int(x) for x in ids))
    runs: List[Tuple[int, int]] = []
    start = prev = s[0]
    for x in s[1:]:
        if x == prev + 1:
            prev = x
            continue
        runs.append((start, prev))
        start = prev = x
    runs.append((start, prev))
    parts = [f"{a}" if a == b else f"{a}–{b}" for a, b in runs]
    return ", ".join(parts)


# ─── Small dialog primitives ────────────────────────────────────────────────

def _dlg_section_title(text: str):
    lbl = QLabel(text)
    lbl.setStyleSheet(
        "color:#00C9A7;font-size:11px;font-weight:700;letter-spacing:1.4px;"
        "background:transparent;padding-top:4px;")
    return lbl


def _dlg_bullet(html_text: str, marker: str = "▸", color: str = "#A8BACB"):
    row = QFrame()
    row.setStyleSheet("background:transparent;")
    h = QHBoxLayout(row)
    h.setContentsMargins(2, 0, 2, 0)
    h.setSpacing(8)
    dot = QLabel(marker)
    dot.setStyleSheet(
        f"color:{color};font-size:13px;font-weight:700;background:transparent;"
        "min-width:14px;")
    body = QLabel(html_text)
    body.setStyleSheet(
        f"color:{color};font-size:12.5px;background:transparent;")
    body.setTextFormat(Qt.TextFormat.RichText)
    body.setWordWrap(True)
    h.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
    h.addWidget(body, 1)
    return row
