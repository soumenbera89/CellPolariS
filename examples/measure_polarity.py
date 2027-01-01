"""Measure polarity from Python and draw the result. Uses synthetic cells; put your own image and labels in their place.

    python examples/measure_polarity.py
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import cellpolaris

# your data instead:  marker = tifffile.imread("marker.tif"); labels = tifffile.imread("labels.tif")
marker, nuclei, labels, truth = cellpolaris.synthetic_cells(seed=3)

table, profiles = cellpolaris.measure_polarity(marker, labels, return_profiles=True)
print(table[["label", "R1_NORMALISED_percent", "R1_RAW_percent", "direction_deg"]].round(1).to_string(index=False))
table.to_csv("polarity.csv", index=False)

fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4.6))
left.imshow(marker, cmap="magma")
arrows = cellpolaris.polarity_vectors(table)  # (cells, 2, 2): [[y, x], [dy, dx]]
left.quiver(arrows[:, 0, 1], arrows[:, 0, 0], arrows[:, 1, 1], arrows[:, 1, 0], color="white", angles="xy", scale_units="xy", scale=1, width=0.006)
left.set_title("Marker and polarity arrows")
left.axis("off")
order = np.argsort(table.set_index("label").loc[profiles.index, "R1_NORMALISED_percent"].to_numpy())[::-1]
right.imshow(profiles.to_numpy()[order], aspect="auto", cmap="viridis", extent=(0, 360, len(profiles), 0))
right.set_xlabel("Angle (°)")
right.set_ylabel("Cells, sorted by R1 NORMALISED")
right.set_title("Intensity around each cell")
fig.tight_layout()
fig.savefig("polarity.png", dpi=150)
print("written: polarity.csv, polarity.png")
