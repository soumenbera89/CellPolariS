# Changelog

All notable changes of CellPolariS. The newest version is on top.

## v0.2.0 (not yet released)

CellPolariS is now one installable package with three entry points: the desktop
application, a napari plugin and a Python library. **The calculation is unchanged.**

### Added

- Installation with one `pip` command on Windows, macOS and Linux (Python 3.10 to 3.13).
- Commands: `cellpolaris` (desktop application), `cellpolaris napari`, `cellpolaris check`
  (tests the installation), `cellpolaris demo` (synthetic experiment) and
  `cellpolaris measure` (tables without a window, for scripts and clusters).
- napari plugin: polarity arrows on the image, scores as layer features, a table that can be saved.
- Python functions `measure_polarity`, `measure_cell`, `polarity_vectors`, `reference_values`.
  The score columns are named `R1_NORMALISED_percent` and `R1_RAW_percent`, so it is always
  clear which score is meant.
- Synthetic cells with known poles (`synthetic_cells`) for demos and tests. No real data is shipped.
- Automatic tests on Windows, macOS and Linux, including a comparison with reference
  values of v0.1.4.
- The layout template of the Cluster tab (`templates/cellpolaris_layout_template.csv`) is
  now part of the installation; before, "Create from template" reported that it was missing.

### Changed

- All modules moved from the top folder of the repository into the package
  `cellpolaris.app`. Only the import lines, the loading of the panels and the version
  shown in the window were changed. The tables written by v0.2.0 and v0.1.4 for the same
  cells are byte-identical.
- The window shows the real version number (it showed 0.1.0).
- `opencv-python-headless` replaces `opencv-python`. CellPolariS does not use OpenCV
  windows, and the other package can break Qt on Linux.
- The requirement files are replaced by `pyproject.toml`; optional parts are installed with
  `cellpolaris[napari]`, `cellpolaris[cellpose]`, `cellpolaris[stardist]`.

### Fixed

- Shape correction (Morphology tab) stopped with an error with NumPy 2.4 or newer,
  because `numpy.linalg.eig` now returns complex numbers. One line was added; the result
  is the same as before.
- `environment.yml` asked for a combination of versions that cannot be installed.

### Known issues

- **Shape correction is not exactly repeatable.** The centre of the cell is found with
  `skimage.morphology.medial_axis`, which breaks ties at random. Measuring the same cell
  again can give a slightly different circular image. In 72 synthetic cells, 12 to 18
  changed between three repeats; the largest difference was 1.0 point of R1 NORMALISED
  and 8 degrees of the angle (in cells with a weak polarity). This was already so in
  v0.1.4. A fixed seed (`medial_axis(mask, rng=0)`) removes it; it is not applied yet,
  because it decides which of the possible results is reported.
- The files for building a stand-alone Windows program (`cellpolaris.spec`, `build.bat`,
  `rebuild.ps1`) were written for the old folder layout and are not part of this version.
- pandas 3 and OpenCV 5 are not allowed yet, because the application has not been
  validated with them.

## v0.1.4 — Pre-Zenodo polish (May 2026)

This release responds to coauthor testing feedback in preparation for
the Zenodo deposit accompanying the manuscript.  All four headline
issues are *targeted* fixes — no algorithm or pipeline behaviour has
changed, and every existing analysis script keyed on the original
column names continues to work.

### Output schema — `Polarity_Score` and other user-facing aliases

The per-cell polarity summary CSVs now include user-facing alias
columns alongside the original physics-jargon columns.  Specifically,
`Polarity_Summary_1st_Normalization.csv` (fixed-cell and live-cell)
and `Polarity_Summary_normalized.csv` (live-cell, with normalisation)
now contain:

| New alias column         | Identical to source column     |
| ------------------------ | ------------------------------ |
| `Polarity_Score`         | `R_1st_norm`                   |
| `R1`                     | `R_1st_norm`                   |
| `Polarity_Score_percent` | `R_1st_norm_percent` (or `R1_percent` in the 2nd-normalisation schema) |
| `R1_percent`             | `R_1st_norm_percent`           |
| `R2`                     | `R2_1st_norm`                  |
| `R2_percent`             | `R2_1st_norm_percent`          |
| `T1_angle`               | `T_angle`                      |

The source columns are kept verbatim so external analysis scripts and
notebooks continue to work unchanged.  The user guide has been updated
to reflect both naming conventions consistently.  Coauthors looking
for the manuscript's "polarity score" in CSV output will now find a
column with that exact name.

### Mouse-wheel parameter-corruption guard

Mouse-wheel events on numeric and dropdown widgets (`QSpinBox`,
`QDoubleSpinBox`, `QComboBox`, `QSlider`) are now ignored unless the
widget has explicit keyboard focus.  Previously, scrolling the page
with the cursor over any such widget would silently change its value
— a risk that includes the segmentation threshold, the file-naming
semantic dropdowns, and the "Output and Apply" mode selector.  The
fix is a single `QApplication`-level event filter (`WheelGuard`), so
it covers every panel automatically and requires no per-widget
changes.  Click-then-scroll still works exactly as before.

### Abort-button recovery for Segmentation

The Abort button on the Segmentation panel now installs a 5-second
watchdog timer.  If the worker thread fails to honour the abort flag
within that window (typical when the worker is blocked inside a
non-interruptible Cellpose, OpenCV, or scipy call), the watchdog
force-restores the Test Segmentation / Run Segmentation / Abort
button state so the user can recover without restarting CellPolariS.
A clear log message indicates that a background task may still be
running until it reaches a checkpoint.  Under normal abort
conditions (worker honours the flag promptly) the watchdog is
cancelled automatically and behaviour is unchanged.

### "Open Folder" reliability on mapped network drives

Every place in the application that opens a folder in the OS file
manager (the home page workspace card, the path-display cards across
all panels, the segmentation recycle-bin button, the polarity
"Open Output Folder" button, the clustering "Open in default app"
helper) now routes through a single robust helper
(`path_open_helper.open_in_file_manager`).  The helper tries four
methods in order:

  1. ``QDesktopServices.openUrl(QUrl.fromLocalFile(path))`` — Qt's
     cross-platform method.
  2. ``os.startfile(path)`` — Windows file-association launch.
  3. ``subprocess.Popen(["explorer.exe", path])`` — runs in the
     user's interactive session and is the most reliable on
     mapped drives.
  4. Clipboard fallback with a visible ``QMessageBox`` —
     **never silent**.

This fixes the v0.1.3 behaviour reported by SP where clicking
"Open Output Folder" on a Z:-drive path silently did nothing,
forcing the user to manually browse to the location in Explorer.
The four call sites that previously used ``QDesktopServices`` with
a silent ``except: pass`` clause now provide actionable feedback to
the user when all native methods fail.

### Accessibility — text contrast

Two foreground colours in the unified theme have been brightened to
clear WCAG AA contrast (≥ 4.5:1) against every panel background:

| Token         | Old      | New      | Min. ratio on any bg |
| ------------- | -------- | -------- | -------------------- |
| `fg_tertiary` | `#7090A8`| `#86A4BB`| 4.95:1 (was 3.85:1)  |
| `fg_muted`    | `#506882`| `#869CB6`| 4.59:1 (was 2.24:1)  |

Affected elements are placeholder text, subtitles, and disabled
labels.  No layout or font-size changes.

### Documentation

- `QUICKSTART.md` now documents the slow-extraction workaround for
  installs from mapped Z: drives, OneDrive folders, and other
  network shares (a Windows / Defender behaviour on zipped files).
- `CELLPOLARIS_USER_GUIDE.md` has been corrected: the "Polarity
  outputs (Fixed Cell)" file list no longer references a
  `Polarity_Summary_raw.csv` that the code does not produce, and now
  documents the conditional emission of `Polarity_Summary_normalized.csv`.

### Not changed in v0.1.4

- The polarity calculation itself (multipole decomposition, wedge
  profiling, hemisphere scoring) is bit-for-bit identical to v0.1.3.
- Segmentation, morphology correction, clustering, and density
  modules are unchanged.
- The CLI entry point and file-organisation logic are unchanged.

---

## v0.1.0 — First public release

CellPolariS is a PyQt6 desktop application for quantifying cell polarity
from fluorescence microscopy images. It supports both fixed-cell
single-timepoint imaging and live-cell time-lapse data through a single
unified workflow.

### Pipeline

Each stage writes into one standard `Analysis_YYMMDD_HHMM/` workspace,
so any tab can be re-run without breaking downstream stages.

1. **Setup** — pick an input folder and analysis mode (Fixed Cell vs Live Cell).
2. **Files** — rename / organise raw TIFFs into the standard layout.
3. **Segment** — Cellpose / SAM / StarDist / classical segmentation with QC overlays.
4. **Morphology** — optional circular-transform correction.
5. **Polarity** — quantify polarity per cell and export CSVs.
6. **Visualize** — density plots and per-condition figures.
7. **Cluster** — cluster cells by polarity signatures.

### Highlights of v0.1

- **Test Segmentation** — a fast iterative tuning mode on the Segment tab.
  Click the amber **🔬 Test Segmentation** button to segment 5 images in
  ~5 seconds, inspect the result, tune parameters, and repeat — all
  without touching your output folder or pipeline state. Click the teal
  **▶ Run Segmentation** button only when you're happy with the settings.

- **Comprehensive in-app help** — hover or click the `?` icons next to
  any control for friendly, plain-language explanations. The help
  registry covers 35+ topics across Getting Started, every pipeline
  stage, and a dedicated Troubleshooting section.

- **Unified workspace layout** — every analysis lives in a single
  `Analysis_YYMMDD_HHMM/` directory. Re-runs of any stage automatically
  invalidate the downstream stages so results stay consistent.

- **Fixed and Live Cell modes in one app** — mode is set once in Setup
  and propagates through every panel.

- **Cell verification grid** — visual confirmation of segmentation
  quality with single-click cell removal for cleanup.

- **Multiple segmentation backends** — CellposeSAM, Cellpose cyto3 /
  cyto2 / nuclei, StarDist, and several classical methods (Otsu,
  manual threshold, watershed) for users without GPU access.

### System requirements

- Windows 10/11, macOS 12+, or Ubuntu 20.04+
- Python 3.10 or newer
- 8 GB RAM (16 GB recommended for large datasets)
- Optional: CUDA-capable NVIDIA GPU for ~10× Cellpose / StarDist speedup

### Citation

If you use CellPolariS in published research, please cite:

> Bera, S., Pendse, S., Harrell, M., Nunes, J., & Loeffler, D. (2026).
> *CellPolariS: a user-friendly tool to quantify cell polarity at scale in
> fixed and living cells over time.* Manuscript in preparation.

**Affiliations**

1. Department of Hematology, St. Jude Children's Research Hospital,
   Memphis, TN 38105, USA
2. Comprehensive Cancer Center, St. Jude Children's Research Hospital,
   Memphis, TN, USA
3. Department of Pathology and Laboratory Medicine, The University of
   Tennessee, Memphis, TN 38163, USA
