"""Synthetic cells with a known polarity, for tests, demos and the napari sample.

Nothing here is real data. Every image is drawn from a seeded random generator, so the
same call always gives the same image.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

__all__ = ["synthetic_cells", "write_demo_dataset"]


def _draw_cell(shape, cy, cx, ry, rx, tilt):
    """Boolean mask of an ellipse and the angle of every pixel seen from its centre."""
    yy, xx = np.indices(shape, dtype=np.float64)
    dy, dx = yy - cy, xx - cx
    c, s = np.cos(tilt), np.sin(tilt)
    u, v = dx * c + dy * s, -dx * s + dy * c
    return (u / rx) ** 2 + (v / ry) ** 2 <= 1.0, np.arctan2(dy, dx)


def synthetic_cells(
    n_cells: int = 24,
    shape: tuple[int, int] = (512, 512),
    polarized_fraction: float = 0.5,
    radius: tuple[float, float] = (22.0, 30.0),
    strength: float = 3.0,
    noise: float = 0.05,
    seed: int = 0,
):
    """Draw a field of cells: some with a polarised marker, some without.

    Parameters
    ----------
    n_cells : number of cells that are tried (cells that would touch are left out).
    shape : image size (rows, columns).
    polarized_fraction : share of cells that get one bright pole.
    radius : smallest and largest cell radius in pixels.
    strength : brightness of the pole relative to the rest of the cell.
    noise : standard deviation of the pixel noise relative to the cell signal.
    seed : seed of the random generator.

    Returns
    -------
    marker : uint16 image of the polarity marker.
    nuclei : uint16 image of a nuclear stain.
    labels : int32 label image, 0 = background.
    truth : dict with one list per column: label, polarized (bool), pole_angle_deg
        (0 = right, 90 = down, in image coordinates; NaN for cells without a pole).
    """
    rng = np.random.default_rng(seed)
    h, w = shape
    marker = np.zeros(shape, np.float64)
    nuclei = np.zeros(shape, np.float64)
    labels = np.zeros(shape, np.int32)
    truth = {"label": [], "polarized": [], "pole_angle_deg": []}
    centres: list[tuple[float, float, float]] = []
    n_pol = int(round(n_cells * polarized_fraction))
    kinds = np.array([True] * n_pol + [False] * (n_cells - n_pol))
    rng.shuffle(kinds)
    for polarized in kinds:
        r = rng.uniform(*radius)
        for _ in range(200):  # find a free place
            cy, cx = rng.uniform(r + 6, h - r - 6), rng.uniform(r + 6, w - r - 6)
            if all((cy - a) ** 2 + (cx - b) ** 2 > (r + c + 8) ** 2 for a, b, c in centres):
                break
        else:
            continue
        centres.append((cy, cx, r))
        elong = rng.uniform(0.8, 1.0)
        mask, ang = _draw_cell(shape, cy, cx, r * elong, r, rng.uniform(0, np.pi))
        lab = len(truth["label"]) + 1
        labels[mask] = lab
        base = rng.uniform(600, 1400)
        signal = np.full(shape, base)
        pole = np.nan
        if polarized:
            pole = rng.uniform(0, 360)
            d = np.angle(np.exp(1j * (ang - np.deg2rad(pole))))  # angle to the pole, -pi..pi
            signal = base * (1.0 + strength * np.exp(-0.5 * (d / np.deg2rad(35.0)) ** 2))
        signal = signal * (1.0 + noise * rng.standard_normal(shape))
        marker[mask] = np.clip(signal[mask], 1, None)
        nmask, _ = _draw_cell(shape, cy, cx, r * 0.45, r * 0.5, rng.uniform(0, np.pi))
        nuclei[nmask & mask] = rng.uniform(1500, 2500)
        truth["label"].append(lab)
        truth["polarized"].append(bool(polarized))
        truth["pole_angle_deg"].append(float(pole))
    background = 40 + 6 * rng.standard_normal(shape)
    marker = np.where(labels > 0, marker, np.clip(background, 0, None))
    nuclei = nuclei + np.clip(30 + 5 * rng.standard_normal(shape), 0, None)
    return marker.astype(np.uint16), nuclei.astype(np.uint16), labels, truth


def write_demo_dataset(folder, n_fields: int = 2, seed: int = 0) -> list[Path]:
    """Write a small synthetic experiment that the desktop application can analyse.

    Two conditions, ``control`` (few polarised cells) and ``treated`` (many), with
    ``n_fields`` positions each and two channels per position:
    ``C1`` = nuclei, ``C2`` = polarity marker. File names follow the CellPolariS
    pattern ``Experiment_CellLine_Condition_Position_Z_Channel.tif``.
    """
    import tifffile

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for c, (condition, fraction) in enumerate((("control", 0.2), ("treated", 0.8))):
        for p in range(n_fields):
            marker, nuclei, _, _ = synthetic_cells(polarized_fraction=fraction, seed=seed + 100 * c + p)
            stem = f"DEMO01_1A_{condition}_P{p + 1:03d}_Z000"
            for channel, image in (("C1", nuclei), ("C2", marker)):
                path = folder / f"{stem}_{channel}.tif"
                tifffile.imwrite(path, image)
                written.append(path)
    return written
