"""
CellPolariS — Morphological pole-based cluster ordering  (v2, stricter)
═══════════════════════════════════════════════════════════════════════════════

v2 changes vs v1
────────────────
• peak_prominence_frac       0.20  →  0.30
    Tighter prominence so baseline ripples are NOT counted as peaks.

• secondary_min_height_frac  (new, default 0.50)
    After the main pole is identified, secondary peaks shorter than
    50 % of the main peak's height are discarded.  Key fix that stops
    "looks-mono-but-has-tiny-bump" clusters from being misclassified
    as bi-polar.

Reorders clusters by polarity morphology:

    Group 0  MONO      one peak near 90°                          (top)
    Group 1  BI        main near 90° + 1 secondary; ordered by
                       counter-clockwise distance of secondary
                       from main  (100° → 180° → 270° → 350°)     (middle)
    Group 2  MULTI     main near 90° + 2+ secondaries; ordered by
                       mean secondary distance, then spread        (bottom)
    Group 3  FLAT      no detectable peak                          (end)
───────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations
from typing import Dict, List, Tuple

import numpy as np


def morphological_pole_order(
    cluster_stats:             Dict[int, Dict],
    valid_clusters:            List[int],
    *,
    angle_bins:                int   = 60,
    main_pole_angle:           float = 90.0,
    main_pole_tol:             float = 60.0,
    peak_prominence_frac:      float = 0.30,
    secondary_min_height_frac: float = 0.50,
    smooth_window:             int   = 5,
) -> Tuple[List[int], List[Dict]]:
    """
    Order clusters by polarity morphology (mono → bi → multi).

    Parameters
    ----------
    cluster_stats : dict {cid: {..., 'mean_curve': np.ndarray, ...}}
    valid_clusters : list of int
    angle_bins : int, default 60
    main_pole_angle : float, default 90.0
    main_pole_tol : float, default 60.0
        Half-window (deg) for choosing the main pole.
    peak_prominence_frac : float, default 0.30
        Absolute prominence threshold = frac × (max − min) of curve.
    secondary_min_height_frac : float, default 0.50
        Secondary peaks must reach this fraction of main peak height.
    smooth_window : int, default 5
        Cyclic moving-average window (bins) before peak detection.

    Returns
    -------
    ordered : list of int    cluster IDs in morphological order
    info    : list of dict   per-cluster feature record
    """
    try:
        from scipy.signal import find_peaks
    except ImportError:
        return list(valid_clusters), []

    if not valid_clusters:
        return [], []

    bin_width = 360.0 / float(angle_bins)

    def circ_dist(a: float, b: float) -> float:
        d = abs(a - b) % 360.0
        return min(d, 360.0 - d)

    def forward_dist(sec: float, main: float) -> float:
        return (sec - main) % 360.0

    def smooth_cyclic(y: np.ndarray, w: int) -> np.ndarray:
        if w <= 1:
            return y
        ext  = np.concatenate([y[-w:], y, y[:w]])
        kern = np.ones(w, dtype=float) / float(w)
        sm   = np.convolve(ext, kern, mode="same")
        return sm[w:w + y.size]

    def degenerate_record(cid: int) -> Dict:
        return {
            "cid":               int(cid),
            "group":             3,
            "n_peaks":           0,
            "main_peak_angle":   float("nan"),
            "secondary_angles":  [],
            "forward_distances": [],
            "sort_key":          (3, 0.0, 0.0, int(cid)),
        }

    features: List[Dict] = []
    for cid in valid_clusters:
        rec   = cluster_stats.get(cid, {})
        curve = np.asarray(rec.get("mean_curve", []), dtype=float)

        if curve.size != angle_bins or not np.isfinite(curve).all():
            features.append(degenerate_record(cid))
            continue

        y   = smooth_cyclic(curve, smooth_window)
        rng = float(y.max() - y.min())
        if rng <= 0.0:
            features.append(degenerate_record(cid))
            continue

        prom = peak_prominence_frac * rng

        # Cyclic peak detection
        y3 = np.concatenate([y, y, y])
        all_peaks, _ = find_peaks(y3, prominence=prom)
        mid    = (all_peaks >= angle_bins) & (all_peaks < 2 * angle_bins)
        peaks  = all_peaks[mid] - angle_bins
        peak_a = peaks.astype(float) * bin_width
        peak_h = y[peaks] if peaks.size else np.array([])

        if peak_a.size == 0:
            features.append(degenerate_record(cid))
            continue

        # ── pick the main pole (tallest peak in window around 90°) ──────
        d_to_main = np.array([circ_dist(a, main_pole_angle) for a in peak_a])
        in_window = d_to_main <= main_pole_tol
        if np.any(in_window):
            cand     = np.where(in_window)[0]
            main_idx = int(cand[np.argmax(peak_h[cand])])
        else:
            main_idx = int(np.argmax(peak_h))

        main_h = float(peak_h[main_idx])
        main_a = float(peak_a[main_idx])

        # ── relative-height filter on secondaries ───────────────────────
        height_floor = secondary_min_height_frac * main_h
        kept_sec_idx = [
            i for i in range(peak_a.size)
            if i != main_idx and peak_h[i] >= height_floor
        ]
        sec_a = [float(peak_a[i]) for i in kept_sec_idx]
        fwd   = [forward_dist(a, main_a) for a in sec_a]
        n_kept = 1 + len(sec_a)

        if n_kept == 1:
            group    = 0
            sort_key = (0, -main_h, 0.0, int(cid))
        elif n_kept == 2:
            group    = 1
            sort_key = (1, float(fwd[0]), 0.0, int(cid))
        else:
            group    = 2
            mean_fd  = float(np.mean(fwd))
            spread   = float(np.std(fwd))
            sort_key = (2, mean_fd, spread, int(cid))

        features.append({
            "cid":               int(cid),
            "group":             group,
            "n_peaks":           n_kept,
            "main_peak_angle":   main_a,
            "secondary_angles":  sec_a,
            "forward_distances": fwd,
            "sort_key":          sort_key,
        })

    features.sort(key=lambda f: f["sort_key"])
    return [f["cid"] for f in features], features


# ──────────────────────────────────────────────────────────────────────────
# Self-test
# ──────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    rng  = np.random.default_rng(0)
    BINS = 60
    deg  = np.arange(BINS) * (360.0 / BINS)

    def g(mu, sig=15.0, amp=1.0):
        d = np.minimum(np.abs(deg - mu), 360.0 - np.abs(deg - mu))
        return amp * np.exp(-(d ** 2) / (2.0 * sig ** 2))

    fake = {
        # Pure mono — top
        1:  {"mean_curve": g(90, sig=10)                                       + 0.03 * rng.standard_normal(BINS)},
        2:  {"mean_curve": g(90, sig=18)                                       + 0.03 * rng.standard_normal(BINS)},
        # Mono with tiny bump — should STAY mono (the C18/C20 case)
        9:  {"mean_curve": g(90, sig=12) + g(240, amp=0.15)                    + 0.03 * rng.standard_normal(BINS)},
        # Real bipolar — secondary sweeps
        3:  {"mean_curve": g(90) + g(150, amp=0.7)                             + 0.03 * rng.standard_normal(BINS)},
        4:  {"mean_curve": g(90) + g(200, amp=0.7)                             + 0.03 * rng.standard_normal(BINS)},
        5:  {"mean_curve": g(90) + g(270, amp=0.7)                             + 0.03 * rng.standard_normal(BINS)},
        6:  {"mean_curve": g(90) + g(330, amp=0.7)                             + 0.03 * rng.standard_normal(BINS)},
        # Tripolar
        7:  {"mean_curve": g(90) + g(180, amp=0.6) + g(270, amp=0.6)           + 0.03 * rng.standard_normal(BINS)},
        8:  {"mean_curve": g(90) + g(150, amp=0.6) + g(240, amp=0.6)           + 0.03 * rng.standard_normal(BINS)},
    }

    ordered, info = morphological_pole_order(fake, list(fake.keys()))
    print(f"{'cid':>4} {'group':>6} {'npks':>5} {'main°':>7}  secondaries°")
    print("─" * 56)
    for cid in ordered:
        r   = next(x for x in info if x["cid"] == cid)
        sec = ", ".join(f"{a:6.1f}" for a in r["secondary_angles"]) or "—"
        print(f"{cid:>4} {r['group']:>6} {r['n_peaks']:>5} "
              f"{r['main_peak_angle']:>7.1f}  [{sec}]")
