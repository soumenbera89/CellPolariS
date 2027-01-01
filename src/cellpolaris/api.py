"""Measure cell polarity from Python: one function for an image and its label image.

The numbers come from the same code as the desktop application
(``cellpolaris.app.polarity_panel`` and ``cellpolaris.app.morphology_panel``).

Two scores are reported for every cell, and they answer different questions:

``R1_NORMALISED_percent``
    Is the signal one-sided? The polarity vector is divided by the intensity range of
    the cell, so it does not depend on how bright the cell is.
``R1_RAW_percent``
    How strong is the one-sided signal? Not divided by the cell's own range, so it
    follows the brightness of the cell.

Both are given in per cent of a synthetic reference cell in which one half is bright
and the other half is dark (= 100 %). Always say which of the two you report.

Angles are in image coordinates: 0 = right, 90 = down, 180 = left, 270 = up.
"""
from __future__ import annotations

import functools

import numpy as np

__all__ = ["measure_polarity", "measure_cell", "reference_values", "polarity_vectors"]

NORM_METHODS = ("intensity_range", "percentile", "z_score")


def _core():
    """The calculation module of the desktop application."""
    try:
        from .app import polarity_panel
    except ImportError as exc:  # pragma: no cover - depends on the system
        raise ImportError(
            "CellPolariS could not load its calculation module because Qt (PyQt6) "
            "could not be imported. On Linux install the system libraries listed in "
            "docs/installation.md (libegl1, libgl1, libxkbcommon0)."
        ) from exc
    return polarity_panel


@functools.cache
def _reference(angle_bin: float, norm_method: str) -> tuple:
    p = _core()
    m1 = p._analyse_one_fixed(p._ref_m1()[0], angle_bin, norm_method)
    m2 = p._analyse_one_fixed(p._ref_m_lobes(2)[0], angle_bin, norm_method)
    return m1["V1"], m2["V2"], m1["R1"], m2["R2"]


def reference_values(angle_bin: float = 6.0, norm_method: str = "intensity_range") -> dict:
    """Values of the two synthetic reference cells that define 100 %.

    ``V1_ref`` and ``R1_ref`` come from a cell with one bright half (one pole),
    ``V2_ref`` and ``R2_ref`` from a cell with two opposite bright quarters (two poles).
    """
    v1, v2, r1, r2 = _reference(float(angle_bin), _check_method(norm_method))
    return {"V1_ref": v1, "V2_ref": v2, "R1_ref": r1, "R2_ref": r2}


def _check_method(norm_method: str) -> str:
    if norm_method not in NORM_METHODS:
        raise ValueError(f"norm_method must be one of {NORM_METHODS}, not {norm_method!r}")
    return norm_method


def _pct(value: float, ref: float) -> float:
    return value / ref * 100.0 if (ref and np.isfinite(ref)) else float("nan")


def measure_cell(
    image,
    mask=None,
    *,
    angle_bin: float = 6.0,
    norm_method: str = "intensity_range",
    shape_correction: bool = False,
):
    """Polarity of one cell.

    Parameters
    ----------
    image : 2-D array that shows ONE cell. Pixels outside the cell must be 0
        (or give ``mask``). The centre of the array is used as the centre of the
        cell, as in the desktop application.
    mask : optional 2-D array, same shape; pixels > 0 belong to the cell.
    angle_bin : width of one angle sector in degrees (6 gives 60 sectors).
    norm_method : ``"intensity_range"`` (default), ``"percentile"`` or ``"z_score"``;
        how R1 NORMALISED is divided by the spread of the cell's own profile.
    shape_correction : if True, the cell is first mapped onto a circle (the
        morphology step of the desktop application), which removes the effect of
        the cell shape. Slower.

    Returns
    -------
    dict, or None if the cell has no pixel above 0. Keys: ``R1_RAW``,
    ``R1_RAW_percent``, ``R1_NORMALISED_percent``, ``R2_RAW``, ``R2_RAW_percent``,
    ``R2_NORMALISED_percent``, ``T1_angle_deg``, ``T2_angle_deg``, ``direction_deg``,
    ``total_intensity``, ``angles_deg`` and ``profile`` (mean intensity per sector).

    ``direction_deg`` is always measured in the original, uncorrected cell, so it can
    be drawn on the image. ``T1_angle_deg`` belongs to the analysed image; with
    ``shape_correction`` this is the circular image, whose orientation differs.
    """
    p = _core()
    _check_method(norm_method)
    img = np.asarray(image)
    if img.ndim != 2:
        raise ValueError(f"image must be 2-D, got {img.ndim} dimensions")
    if mask is not None:
        mask = np.asarray(mask)
        if mask.shape != img.shape:
            raise ValueError("mask and image must have the same shape")
        img = np.where(mask > 0, img, 0)
    plain = p._analyse_one_fixed(img.astype(np.float32), float(angle_bin), norm_method)
    if plain is None:
        return None
    res = plain
    if shape_correction:
        from .app.morphology_panel import _Transform

        circle, mapping = _Transform.transform(img, (img > 0).astype(np.uint8))
        if mapping is not None:
            corrected = p._analyse_one_fixed(np.asarray(circle, np.float32), float(angle_bin), norm_method)
            res = corrected if corrected is not None else plain
    v1_ref, v2_ref, r1_ref, r2_ref = _reference(float(angle_bin), norm_method)
    return {
        "R1_RAW": res["V1"],
        "R1_RAW_percent": _pct(res["V1"], v1_ref),
        "R1_NORMALISED_percent": _pct(res["R1"], r1_ref),
        "R2_RAW": res["V2"],
        "R2_RAW_percent": _pct(res["V2"], v2_ref),
        "R2_NORMALISED_percent": _pct(res["R2"], r2_ref),
        "T1_angle_deg": res["T1"],
        "T2_angle_deg": res["T2"],
        "direction_deg": plain["T1"],
        "total_intensity": res["total_intensity"],
        "angles_deg": res["angles"],
        "profile": res["avgs"],
    }


_COLUMNS = (
    "R1_RAW", "R1_RAW_percent", "R1_NORMALISED_percent", "R2_RAW", "R2_RAW_percent",
    "R2_NORMALISED_percent", "T1_angle_deg", "T2_angle_deg", "direction_deg", "total_intensity",
)


def measure_polarity(
    image,
    labels,
    *,
    angle_bin: float = 6.0,
    norm_method: str = "intensity_range",
    shape_correction: bool = False,
    pad: int = 15,
    return_profiles: bool = False,
    progress=None,
):
    """Polarity of every labelled cell in a 2-D image.

    Parameters
    ----------
    image : 2-D array, the fluorescence channel to measure.
    labels : 2-D integer array of the same shape; 0 = background, every cell has its
        own number (for example from Cellpose, StarDist or napari).
    angle_bin, norm_method, shape_correction : see :func:`measure_cell`.
    pad : margin in pixels around the bounding box of each cell (15 as in the
        desktop application).
    return_profiles : also return the angle profile of every cell.
    progress : optional function ``progress(done, total)``.

    Returns
    -------
    pandas.DataFrame with one row per label. No cell is dropped: a cell without
    signal keeps its row, with ``status`` = ``"no signal"`` and empty values.
    Columns: ``label``, ``centroid_y``, ``centroid_x``, ``area_px``, ``mean_intensity``,
    the columns of :func:`measure_cell`, and ``status``.
    With ``return_profiles`` a second DataFrame is returned (rows = labels,
    columns = sector angle in degrees, values = mean intensity in the sector).
    """
    import pandas as pd
    from scipy import ndimage as ndi

    image = np.asarray(image)
    labels = np.asarray(labels)
    if image.ndim != 2 or labels.ndim != 2:
        raise ValueError(f"image and labels must be 2-D, got {image.ndim} and {labels.ndim} dimensions")
    if image.shape != labels.shape:
        raise ValueError(f"image {image.shape} and labels {labels.shape} must have the same shape")
    if not np.issubdtype(labels.dtype, np.integer):
        raise ValueError("labels must be an integer array (0 = background)")
    _check_method(norm_method)
    pad = max(0, int(pad))
    height, width = labels.shape
    boxes = [(lab, sl) for lab, sl in enumerate(ndi.find_objects(labels), 1) if sl is not None]
    rows, profiles = [], {}
    for done, (lab, sl) in enumerate(boxes, 1):
        r0, r1 = max(0, sl[0].start - pad), min(height, sl[0].stop + pad)
        c0, c1 = max(0, sl[1].start - pad), min(width, sl[1].stop + pad)
        inside = labels[r0:r1, c0:c1] == lab
        crop = np.where(inside, image[r0:r1, c0:c1], 0)
        ys, xs = np.nonzero(inside)
        row = {"label": lab, "centroid_y": r0 + ys.mean(), "centroid_x": c0 + xs.mean(), "area_px": int(inside.sum())}
        res = measure_cell(crop, angle_bin=angle_bin, norm_method=norm_method, shape_correction=shape_correction)
        if res is None:
            row.update({"mean_intensity": float("nan"), **dict.fromkeys(_COLUMNS, float("nan")), "status": "no signal"})
        else:
            row["mean_intensity"] = res["total_intensity"] / row["area_px"]
            row.update({k: res[k] for k in _COLUMNS})
            row["status"] = "ok"
            profiles[lab] = res["profile"]
        rows.append(row)
        if progress is not None:
            progress(done, len(boxes))
    columns = ["label", "centroid_y", "centroid_x", "area_px", "mean_intensity", *_COLUMNS, "status"]
    table = pd.DataFrame(rows, columns=columns)
    if not return_profiles:
        return table
    angles = np.arange(0.0, 360.0, float(angle_bin))
    prof = pd.DataFrame.from_dict(profiles, orient="index", columns=[f"{a:g}" for a in angles])
    prof.index.name = "label"
    return table, prof


def polarity_vectors(table, length_px: float | None = None, score: str = "R1_NORMALISED_percent"):
    """Arrows for ``napari.Viewer.add_vectors`` from a table of :func:`measure_polarity`.

    Every arrow starts at the centre of its cell and points to where the signal is
    (``direction_deg``). Its length is ``length_px`` x score / 100; by default
    ``length_px`` is twice the typical cell radius, so a cell with a score of 50 %
    gets an arrow as long as its radius.

    Returns an array of shape (cells, 2, 2): ``[[y, x], [dy, dx]]``. Cells without
    signal are left out.
    """
    ok = table[table["status"] == "ok"]
    if length_px is None:
        length_px = 2.0 * float(np.sqrt(ok["area_px"].median() / np.pi)) if len(ok) else 1.0
    angle = np.deg2rad(ok["direction_deg"].to_numpy(float))
    length = length_px * np.clip(ok[score].to_numpy(float), 0, None) / 100.0
    out = np.zeros((len(ok), 2, 2))
    out[:, 0, 0], out[:, 0, 1] = ok["centroid_y"], ok["centroid_x"]
    out[:, 1, 0], out[:, 1, 1] = np.sin(angle) * length, np.cos(angle) * length
    return out
