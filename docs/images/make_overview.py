"""Draw the overview figure of the README (light and dark version).

    python docs/images/make_overview.py

A schematic of the CellPolariS approach. The two heat maps are not a drawing: they are
angle profiles of synthetic cells, measured with CellPolariS itself. No real data.
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle, Wedge

from cellpolaris import measure_polarity, synthetic_cells

OUT = Path(__file__).parent
BLUE, GREEN = "#5B5FE9", "#12A150"
THEMES = {
    "light": dict(bg="#FFFFFF", fg="#1F2328", soft="#59636E", line="#1F2328", cyto="#CDEBC5", nucleus="#D9DCE1", box="#FFF7DB", card="#F6F8FA", edge="#D1D9E0", zero="#FFFFFF", blue="#5B5FE9", green="#12A150"),
    "dark": dict(bg="#0D1117", fg="#F0F6FC", soft="#9198A1", line="#D1D7E0", cyto="#2E6B3A", nucleus="#6B7480", box="#2B2A1E", card="#151B23", edge="#3D444D", zero="#0D1117", blue="#8B8FFF", green="#3FCB7A"),
}


def profiles(polarized: bool, n_fields: int = 14):
    """Angle profiles of synthetic cells, each turned so that its pole is at 180 degrees, each scaled 0..1."""
    rows, scores = [], []
    for seed in range(n_fields):
        marker, _, labels, _ = synthetic_cells(n_cells=30, polarized_fraction=1.0 if polarized else 0.0, strength=3.0, noise=0.12, seed=100 + seed)
        table, prof = measure_polarity(marker, labels, return_profiles=True)
        for lab, p in prof.iterrows():
            t = table.set_index("label").loc[lab]
            p = np.roll(p.to_numpy(), 30 - int(round(t["T1_angle_deg"] / 6.0)) if polarized else 0)
            rows.append((p - p.min()) / (np.ptp(p) + 1e-9) if polarized else 0.5 + (p - p.mean()) / (4 * p.mean() + 1e-9) * 6)
            scores.append(t["R1_NORMALISED_percent"])
    rows = np.array(rows)[np.argsort(scores)[::-1]]
    return np.clip(rows, 0, 1)


def cell(ax, x, y, r, t, lw=1.6):
    ax.add_patch(Circle((x, y), r, fc=t["cyto"], ec=t["line"], lw=lw, zorder=3))
    ax.add_patch(Circle((x + 0.12 * r, y - 0.08 * r), 0.62 * r, fc=t["nucleus"], ec=t["line"], lw=lw * 0.8, zorder=4))


def arrow(ax, x0, x1, y, t):
    ax.add_patch(FancyArrowPatch((x0, y), (x1, y), arrowstyle="-|>", mutation_scale=16, lw=1.8, color=t["line"], zorder=5))


def laptop(ax, x, y, t):
    ax.add_patch(FancyBboxPatch((x - 17, y), 34, 22, boxstyle="round,pad=0,rounding_size=2.5", fc="none", ec=t["line"], lw=1.8, zorder=5))
    ax.add_patch(Polygon([(x - 26, y - 5), (x + 26, y - 5), (x + 21, y - 0.5), (x - 21, y - 0.5)], closed=True, fc=t["line"], ec=t["line"], lw=1, zorder=5))


def draw(theme: str):
    global BLUE, GREEN
    t = THEMES[theme]
    BLUE, GREEN = t["blue"], t["green"]
    plt.rcParams.update({"font.family": ["Arial", "Liberation Sans", "DejaVu Sans"], "font.size": 11, "text.color": t["fg"], "axes.edgecolor": t["line"], "axes.labelcolor": t["fg"], "xtick.color": t["fg"], "ytick.color": t["fg"]})
    W, H = 1600, 430
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=200, facecolor=t["bg"])
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")
    head = dict(ha="center", va="center", fontsize=12.5, fontweight="bold", color=t["fg"])
    sub = dict(ha="center", va="center", fontsize=10.5, color=t["soft"])

    # 1 cells ---------------------------------------------------------------------------------
    ax.text(150, 398, "Fixed or living cells", **head)
    ax.text(150, 376, "any cell type, any shape", **sub)
    for x, y, r in ((75, 290, 34), (160, 215, 36), (70, 165, 33), (150, 110, 33), (235, 135, 31)):
        cell(ax, x, y, r, t)
    cell(ax, 232, 282, 34, t)
    ax.add_patch(Rectangle((188, 238), 88, 88, fc="none", ec=t["line"], lw=1.6, ls=(0, (1.2, 1.6)), zorder=6))
    arrow(ax, 292, 366, 215, t)

    # 2 one cell, divided into angle sectors ------------------------------------------------------
    cx, cy, R = 530, 208, 108
    ax.text(cx, 398, "One cell, many angle sectors", **head)
    ax.text(cx - 100, 376, "polarised", ha="center", va="center", fontsize=10.5, color=BLUE, fontweight="bold")
    ax.text(cx - 52, 376, "and", **sub)
    ax.text(cx + 22, 376, "non-polarised", ha="center", va="center", fontsize=10.5, color=GREEN, fontweight="bold")
    ax.text(cx + 106, 376, "markers", **sub)
    ax.add_patch(FancyBboxPatch((cx - 150, cy - 140), 300, 280, boxstyle="round,pad=0,rounding_size=10", fc=t["box"], ec=t["line"], lw=1.6, ls=(0, (1.2, 1.6)), zorder=1))
    ax.add_patch(Circle((cx, cy), R, fc=t["cyto"], ec=t["line"], lw=2, zorder=3))
    ax.add_patch(Circle((cx, cy), R, fc="none", ec=GREEN, lw=5, alpha=0.9, zorder=3))
    for k in range(6):  # a fan of sectors, upper left
        ax.add_patch(Wedge((cx, cy), R - 4, 112 + 11 * k, 123 + 11 * k, fc="#34B6C6", ec=t["bg"], lw=0.8, alpha=0.35 + 0.1 * k, zorder=4))
    ax.add_patch(Circle((cx, cy), 0.6 * R, fc=t["nucleus"], ec=t["line"], lw=1.6, zorder=5))
    ax.plot([cx - R - 3, cx + R + 3], [cy, cy], color=t["line"], lw=1, zorder=6)
    ax.plot([cx, cx], [cy - R - 3, cy + R + 3], color=t["line"], lw=1, zorder=6)
    for dy in (-27, 0, 27):
        ax.add_patch(Circle((cx + 0.81 * R, cy + dy), 11, fc=BLUE, ec=t["line"], lw=1.2, zorder=7))
    lab = dict(fontsize=10.5, color=t["fg"], zorder=8)
    ax.text(cx - R - 8, cy, "0°", ha="right", va="center", **lab)
    ax.text(cx + R + 7, cy, "180°", ha="left", va="center", **lab)
    ax.text(cx, cy + R + 7, "90°", ha="center", va="bottom", **lab)
    ax.text(cx, cy - R - 8, "270°", ha="center", va="top", **lab)
    arrow(ax, 698, 772, 215, t)

    # 3 intensity against angle ---------------------------------------------------------------------
    ax.text(915, 398, "Intensity around the cell", **head)
    ax.text(915, 376, "polarity vector: direction, strength, width", **sub)
    a3 = fig.add_axes([810 / W, 100 / H, 215 / W, 215 / H], facecolor="none")
    ang = np.linspace(0, 360, 361)
    peak = 0.12 + 0.82 * np.exp(-0.5 * ((ang - 180) / 24) ** 2)
    flat = 0.2 + 0.018 * np.sin(np.deg2rad(ang * 3)) + 0.012 * np.sin(np.deg2rad(ang * 7 + 40))
    a3.fill_between(ang, 0, peak, color=BLUE, alpha=0.75, lw=0)
    a3.plot(ang, peak, color=BLUE, lw=1.5)
    a3.fill_between(ang, 0, flat, color=GREEN, alpha=0.25, lw=0)
    a3.plot(ang, flat, color=GREEN, lw=2.2)
    a3.set_xlim(0, 360)
    a3.set_ylim(0, 1.32)
    a3.set_xticks([0, 180, 360], ["0°", "180°", "360°"])
    a3.set_yticks([])
    a3.set_ylabel("Intensity")
    for s in ("top", "right"):
        a3.spines[s].set_visible(False)
    a3.scatter([146, 180, 214], [1.17] * 3, s=150, color=BLUE, edgecolors=t["line"], linewidths=1, zorder=5, clip_on=False)
    a3.text(240, 0.74, "polarised\nmarker", color=BLUE, fontsize=10.5, fontweight="bold", ha="left", va="center", linespacing=1.15)
    a3.text(240, 0.40, "non-polarised", color=GREEN, fontsize=10.5, fontweight="bold", ha="left", va="center")
    arrow(ax, 1060, 1150, 215, t)
    laptop(ax, 1105, 236, t)
    ax.text(1105, 190, "automated", **sub)

    # 4 thousands of cells ----------------------------------------------------------------------------
    ax.text(1375, 398, "Polarity in thousands of cells", **head)
    ax.text(1375, 376, "synthetic cells, measured with CellPolariS", **sub)
    for k, (name, colour, data) in enumerate((("Polarised marker", BLUE, profiles(True)), ("Non-polarised", GREEN, profiles(False)))):
        a4 = fig.add_axes([(1215 + 172 * k) / W, 100 / H, 148 / W, 215 / H])
        a4.imshow(data, aspect="auto", cmap=LinearSegmentedColormap.from_list("c", [t["zero"], colour]), vmin=0, vmax=1, extent=(0, 360, len(data), 0), interpolation="nearest")
        a4.set_xticks([0, 180, 360], ["0°", "180°", "360°"])
        a4.get_xticklabels()[0].set_ha("left")
        a4.get_xticklabels()[2].set_ha("right")
        a4.set_yticks([])
        a4.set_title(name, fontsize=10.5, color=colour, fontweight="bold", pad=5)
        if k == 0:
            a4.set_ylabel(f"{len(data)} cells")
        for s in a4.spines.values():
            s.set_linewidth(1)
    grad = fig.add_axes([1560 / W, 130 / H, 10 / W, 155 / H])
    grad.imshow(np.linspace(1, 0, 64)[:, None], aspect="auto", cmap=LinearSegmentedColormap.from_list("g", [t["zero"], t["soft"]]))
    grad.set_xticks([])
    grad.set_yticks([])
    ax.text(1565, 297, "high", ha="center", va="bottom", fontsize=9.5, color=t["soft"])
    ax.text(1565, 122, "low", ha="center", va="top", fontsize=9.5, color=t["soft"])
    ax.text(W / 2, 30, "Angles as in the figure of the paper. In the software, angles follow image coordinates: 0° = right, 90° = down.", ha="center", va="center", fontsize=9, color=t["soft"])
    fig.savefig(OUT / f"overview_{theme}.png", dpi=200, facecolor=t["bg"])
    plt.close(fig)


if __name__ == "__main__":
    for name in THEMES:
        draw(name)
    print("written:", *(f"overview_{name}.png" for name in THEMES))
