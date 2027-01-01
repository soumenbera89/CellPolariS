# Python and command line

## Python

```python
import cellpolaris

table = cellpolaris.measure_polarity(image, labels)
```

`image` is a 2-D array of one fluorescence channel. `labels` is an integer array of the
same shape: 0 is background, every cell has its own number.

```python
table, profiles = cellpolaris.measure_polarity(
    image, labels,
    angle_bin=6.0,                  # sector width in degrees
    norm_method="intensity_range",  # or "percentile", "z_score"
    shape_correction=False,         # True: map each cell onto a circle first (slower)
    pad=15,                         # margin around each cell in pixels
    return_profiles=True,           # also the intensity per sector for every cell
)
```

| Function | Purpose |
|---|---|
| `measure_polarity(image, labels, ...)` | Table with one row per cell |
| `measure_cell(image, mask=None, ...)` | One cell; the centre of the array is the cell centre |
| `reference_values(angle_bin, norm_method)` | The values that define 100 % |
| `polarity_vectors(table)` | Arrows for `napari.Viewer.add_vectors` |
| `synthetic_cells(...)` | Synthetic cells with a known pole, for tests and demos |
| `write_demo_dataset(folder)` | A small synthetic experiment for the desktop application |
| `launch()` | Opens the desktop application |

### Columns of the table

| Column | Meaning | Name in the tables of the desktop application |
|---|---|---|
| `label` | Number of the cell in the label image | |
| `centroid_y`, `centroid_x` | Centre of the cell in pixels | |
| `area_px` | Number of pixels of the cell | |
| `mean_intensity` | Mean intensity of the cell | (`Mean_Intensity` there divides by the area of the enclosing circle) |
| `R1_RAW` | Length of the polarity vector (one pole) | `R_1st_norm`, `Polarity_Score` |
| `R1_RAW_percent` | The same in % of the reference cell. Follows brightness. | `R_1st_norm_percent` |
| `R1_NORMALISED_percent` | Divided by the intensity range of the cell, in % of the reference. Independent of brightness. | `R1_percent` in `Polarity_Summary_normalized.csv` |
| `R2_RAW`, `R2_RAW_percent`, `R2_NORMALISED_percent` | The same for two opposite poles | `R2_1st_norm`, `R2_1st_norm_percent`, `R2_percent` |
| `T1_angle_deg`, `T2_angle_deg` | Angle of the vector in the analysed image | `T_angle`, `T2_angle` |
| `direction_deg` | Direction in the original cell: 0° = right, 90° = down | |
| `total_intensity` | Sum of the intensity of the cell | `Total_Intensity` |
| `status` | `ok` or `no signal` | |

With `shape_correction=True`, `T1_angle_deg` belongs to the circular image, whose orientation
differs from the cell. Use `direction_deg` to draw on the image.

The reference cell (100 %) has one bright half (65,535) and one dark half (1). A real cell
with intensities of a few thousand therefore has a small `R1_RAW_percent`; compare it
between cells and conditions, and report `R1_NORMALISED_percent` next to it.

The calculation is the one of the desktop application (`cellpolaris.app.polarity_panel`,
`cellpolaris.app.morphology_panel`). It loads PyQt6, so on Linux the Qt system libraries
must be installed (see [installation.md](installation.md)); no display is needed.

## Command line

```text
cellpolaris                     open the desktop application
cellpolaris napari              open napari with the CellPolariS panel and sample cells
cellpolaris check               test the installation (no window)
cellpolaris demo FOLDER         write a small synthetic experiment
cellpolaris measure IMAGE LABELS -o TABLE.csv [--profiles P.csv] [--angle-bin 6]
                                [--norm-method intensity_range] [--shape-correction] [--pad 15]
cellpolaris --version
```

Examples: [`examples/`](../examples).
