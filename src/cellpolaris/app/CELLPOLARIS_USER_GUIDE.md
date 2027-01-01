# CellPolariS — User Guide

> **Version 0.1.4**
> Quantitative cell polarity analysis from fluorescence microscopy images.
> Built for biologists. No programming knowledge required.

---

## Table of Contents

Click any heading below to jump straight to that section.

- [1. What CellPolariS does](#1-what-cellpolaris-does)
- [2. Getting started](#2-getting-started)
- [3. The CellPolariS workflow](#3-the-cellpolaris-workflow)
- [4. Tab 1 — Setup](#4-tab-1--setup)
- [5. Tab 2 — Files (File Organization)](#5-tab-2--files-file-organization)
- [6. Tab 3 — Segment (Segmentation)](#6-tab-3--segment-segmentation)
- [7. Tab 4 — Morph (Morphology)](#7-tab-4--morph-morphology)
- [8. Tab 5 — Polarity](#8-tab-5--polarity)
- [9. Tab 6 — Visualize](#9-tab-6--visualize)
- [10. Tab 7 — Cluster (Clustering)](#10-tab-7--cluster-clustering)
- [11. Optional Layout CSV](#11-optional-layout-csv)
- [12. Fixed Cell vs Live Cell](#12-fixed-cell-vs-live-cell)
- [13. Output files reference](#13-output-files-reference)
- [14. Tips & answers](#14-tips--answers)
- [15. Glossary](#15-glossary)
- [16. Citation](#16-citation)
- [17. Getting help](#17-getting-help)

---

## 1. What CellPolariS does

CellPolariS measures **cell polarity** — how unevenly a protein or fluorescence signal is distributed inside a cell. For example, it can tell you whether CDC42 accumulates at the leading edge of a migrating cell, or whether tubulin sits more on one side of a dividing cell.

The same pipeline works for two kinds of experiments:

| Experiment type            | What it looks like                                                | Mode to use   |
| -------------------------- | ----------------------------------------------------------------- | ------------- |
| **Fixed cell**             | Cells fixed at a single time point; one image per cell            | Fixed Cell    |
| **Live cell / timelapse**  | The same cell imaged repeatedly over time (`_T001_`, `_T002_` …)  | Live Cell     |

### Questions you can answer

- Is my protein of interest polarised, or evenly distributed?
- How strong is the polarity signal, in absolute terms?
- Does polarity change over time?
- Do my cells fall into distinct polarity sub-populations?
- Which hemisphere of the cell carries more signal?

---

## 2. Getting started

### What you need on your computer

| Item              | Recommended                                       |
| ----------------- | ------------------------------------------------- |
| Operating system  | Windows 10/11, macOS 12+, or Ubuntu 20.04+        |
| Memory            | 8 GB (16 GB is more comfortable for large runs)   |
| Graphics card     | Optional — speeds up Cellpose segmentation only   |

### Installation

Open a terminal (on Windows: *Miniforge Prompt*) and install CellPolariS:

```bash
conda create -n cellpolaris python=3.12 -y
conda activate cellpolaris
pip install "cellpolaris[napari] @ https://github.com/soumenbera89/CellPolariS/archive/refs/heads/main.zip"
cellpolaris check
```

Details for Windows, macOS and Linux: `docs/installation.md` in the repository.

### Starting CellPolariS

```bash
conda activate cellpolaris
cellpolaris
```

The main window opens with seven tabs across the top. You will work through them in order.

### 🚀 Quick start — your first run in 5 minutes

If you just want to try CellPolariS on some data, here's the fastest path:

1. **Setup** — click *Browse* and pick the folder with your raw TIFFs. Choose *Fixed Cell* or *Live Cell*. Click *Next*.
2. **Files** — usually you can just click *Run File Organization* and proceed. Click *Next*.
3. **Segment** — pick a method (start with **CellposeSAM** if installed, otherwise **Auto Threshold**). Fill in the channel names. **Click 🔬 Test Segmentation.** This takes 5 seconds. Look at the cells on the right.
   - Outlines look good? Click **▶ Run Segmentation**.
   - Outlines look bad? Adjust a slider and click Test again. Repeat until happy.
4. **Morphology** — click *Skip Morphology* if you're in a hurry; otherwise click *Run Morphology Correction*.
5. **Polarity** — click *Run Polarity*. Wait. Done. Your polarity CSVs are in the output folder.
6. **Visualize** (optional) — make density plots.
7. **Cluster** (optional) — group cells with similar polarity.

The rest of this guide explains every option in detail. **The most important thing to remember: always click 🔬 Test Segmentation before ▶ Run Segmentation.** It saves time.

### Getting help inside the app

- Hover any `?` icon to see a short hint.
- Click the `?` icon for a detailed explanation in a popup.
- Click **Help** in the bottom-left of the sidebar to open this user guide.

---

## 3. The CellPolariS workflow

CellPolariS processes your images as a pipeline. Each tab feeds its results directly to the next — you never need to copy file paths between steps.

```
┌─────────────────────────────────────────────────────────────────────┐
│                       CellPolariS Pipeline                          │
│                                                                     │
│   [1] I/O Config  →  [2] File Org  →  [3] Segmentation              │
│                                              ↓                      │
│                                     [4] Morphology                  │
│                                              ↓                      │
│   [7] Clustering  ←  [6] Visualize  ←  [5] Polarity                 │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

Each tab shows a green status indicator once that step is complete. The next tab unlocks automatically.

> 💡 **Already have single-cell crops?** You can skip Tabs 1–2 and start directly at Tab 3 (Segmentation) or Tab 4 (Morphology), depending on what you've already prepared.

---

## 4. Tab 1 — Setup

### What this tab is for

This is where you tell CellPolariS:

1. Where your raw images live.
2. Whether you're analysing fixed or live cells.
3. Where to save all your results.

### Step-by-step

**1. Choose your analysis mode**

- **Fixed Cell** — standard microscopy snapshots. No time dimension.
- **Live Cell / Timelapse** — images include a time component (`_T001_`, `_T002_`).

The mode you choose here automatically applies to every following tab.

**2. Set your raw image folder**

Click **Browse** next to *Raw image folder* and choose the folder that contains your `.tif` / `.tiff` files.

**3. Set your output folder**

Click **Browse** next to *Save all results to* and choose an empty folder. Every step of the pipeline organises its outputs inside this folder automatically.

**4. (Optional) Review the channel map**

If your filenames contain channel tags like `_C1`, `_C2`, confirm which channel belongs to which protein (e.g. `C1 = DAPI`, `C2 = Tubulin`).

**5. Click Apply / Save**

This locks in your settings and unlocks the next tab.

### Quick tips

| Tip                                                    | Why                                                                                  |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------ |
| Choose Fixed or Live Cell before clicking Apply         | The mode propagates to every later tab — switching later means re-applying           |
| Keep the output folder outside the raw image folder     | Keeps results tidy and avoids name collisions                                        |
| Convert vendor formats to TIFF first                    | `.tif` / `.tiff` work everywhere. For `.nd2`, `.czi`, etc. use Fiji/ImageJ to convert |

---

## 5. Tab 2 — Files (File Organization)

### What this tab is for

Microscope filenames often vary across experiments. This tab reads each filename, identifies its components (Experiment ID, condition, position, channel, timepoint), and lets you rename or copy them into a clean structure that the rest of the pipeline understands.

### How filename parsing works

CellPolariS reads filenames like this:

```
260109SP04_1A_casin_P001_Z000_C2.tif
│          │   │      │    │   └─ Channel
│          │   │      │    └──── Z-slice
│          │   │      └───────── Position
│          │   └──────────────── Condition
│          └──────────────────── Cell line / replicate
└─────────────────────────────── Experiment ID
```

A colour-coded table shows you how each part was interpreted. Click any cell to reassign a field if you want to adjust the parsing.

### Step-by-step

**1. Click Scan folder**

The folder is auto-filled from Tab 1. A table appears with one row per file.

**2. Review the parsed fields**

Each column has a colour:

| Colour     | Field          |
| ---------- | -------------- |
| 🟢 Teal    | Experiment ID  |
| 🟠 Orange  | CellLine       |
| 🟣 Purple  | Condition      |
| 🔵 Blue    | Position       |
| 🩷 Pink    | Timepoint      |
| 🟡 Yellow  | Channel        |

If a column is marked `UNKNOWN`, click its header and assign it from the dropdown.

**3. Choose a naming template**

- **Fixed cell template:** `{ExperimentID}_{CellLine}_{Condition}_{Position}_{ZSlice}_{Channel}`
- **Live cell template:** `{ExperimentID}_{CellLine}_{Condition}_{Position}_{Timepoint}_{ZSlice}_{Channel}`

You can edit the template by hand if needed.

**4. Choose an operation**

| Option            | What it does                                                       |
| ----------------- | ------------------------------------------------------------------ |
| Copy ✅            | Copies files with new names. Originals stay untouched. Recommended. |
| Move              | Moves files with new names. Originals are deleted.                 |
| Rename in place   | Renames files in their current folder.                             |

**5. Click Organise Files**

The log at the bottom confirms each rename. When it finishes, the organised folder is automatically sent to the Segmentation tab.

### If your files are already organised

You can **skip this tab** entirely. Just make sure your images sit in a folder where filenames are consistent and end with `_C1.tif`, `_C2.tif`, and so on:

```
my_experiment/
    experiment_condition_position_C1.tif
    experiment_condition_position_C2.tif
    …
```

---

## 6. Tab 3 — Segment (Segmentation)

### What this tab is for

Segmentation finds the outline of each cell in your images and saves a **mask** — a black-and-white image where white means "inside the cell". Every later step is built on these masks.

### Choosing a segmentation method

| Method                            | Best for                                                  | Needs                       |
| --------------------------------- | --------------------------------------------------------- | --------------------------- |
| **CellposeSAM**                   | Most cell types, irregular shapes, best overall accuracy  | `cellpose ≥ 4` installed    |
| **Cellpose cyto3**                | General cytoplasm; reliable fallback                      | `cellpose` installed        |
| **StarDist**                      | Round/oval cells — nuclei, yeast, bacteria                | `stardist` installed        |
| **Auto Threshold (Otsu)**         | High-contrast images, no extra packages needed            | `scikit-image`              |
| **Manual Threshold**              | When you want full control over the cutoff                | `scikit-image`              |
| **Watershed**                     | Touching/overlapping cells                                | `scikit-image`              |
| **Live Cell – Fixed Threshold**   | Single-cell live imaging, one cell per frame              | `scikit-image`              |
| **Live Cell – Auto Otsu**         | Single-cell live imaging with brightness variation        | `scikit-image`              |

> 💡 **Where to start:** Try **CellposeSAM** if installed, or **Auto Threshold (Otsu)** otherwise. You can compare a few methods and pick whichever gives you the cleanest outlines.

### Panel sections

#### Installed Packages

Coloured badges show which optional packages are available. Green ✓ = ready to go. Orange ✗ = the package isn't installed yet (the install command is shown next to it).

#### Image Mode

This is locked to whatever you picked in Tab 1. Fixed Cell processes each image independently. Live Cell groups images by timepoint and processes them in sequence.

#### Directories

| Field                       | What it expects                                                                                   |
| --------------------------- | ------------------------------------------------------------------------------------------------- |
| Segmentation Folder         | The folder containing your organised multi-channel TIFFs                                          |
| Extraction Folder (MaxIP)   | Optional — only needed if you want to crop cells from a different file than you segmented from    |
| Output Folder               | Where masks, verification images, and cell crops will be saved                                    |

All three are auto-filled from earlier tabs.

#### Channel Configuration

Map each file identifier (`C1`, `C2`, …) to a protein name:

```
C1 → DAPI
C2 → Tubulin
C3 → CDC42P
C4 → Actin
C5 → CDC42
```

Then enter the channels in order, separated by commas:

```
DAPI, Tubulin, CDC42P, Actin, CDC42
```

- **Channel for segmentation** — which channel to use for finding outlines. Tubulin or Actin (bright cytoplasmic markers) work well. Use DAPI only when segmenting nuclei.
- **Nucleus channel** — for Cellpose 2-channel mode. Set to DAPI to improve cytoplasm segmentation. Set to None for single-channel mode.

#### Method tabs

**Cellpose / SAM**

| Setting                       | What it does                                                | Typical value     |
| ----------------------------- | ----------------------------------------------------------- | ----------------- |
| Diameter                      | Expected cell diameter in pixels. 0 = auto-detect           | 0 (auto)          |
| Cell probability threshold    | Lower = detect more cells (including dim ones)              | −0.5              |
| Flow threshold                | Lower = avoid over-splitting one cell into pieces           | 0.4               |
| Min cell size (px)            | Ignore objects smaller than this                            | 50                |
| Use GPU                       | Faster if a CUDA GPU is available                           | On when available |

**Classical (Threshold / Watershed)**

| Setting              | What it does                                                                              |
| -------------------- | ----------------------------------------------------------------------------------------- |
| Gaussian smooth σ    | Blurs the image before thresholding to remove noise. 0 to disable                          |
| Opening radius       | Removes small bright debris. 0 to disable                                                 |
| Closing radius       | Fills small gaps inside cell bodies                                                       |
| Fill holes           | Closes dark holes inside the cell (e.g. nucleus appearing dark in the tubulin channel)    |

#### Cell filters

| Filter                          | Recommended                                                |
| ------------------------------- | ---------------------------------------------------------- |
| Remove border-touching cells    | On — edge cells are incomplete                             |
| Remove saturated cells          | On — saturated pixels make intensity readings unreliable   |
| Area filter min                 | 50 px² — removes tiny debris                               |
| Area filter max                 | Leave at "no limit" unless you specifically want to clip   |

#### Output options

| Option                  | What it saves                                                                  |
| ----------------------- | ------------------------------------------------------------------------------ |
| Verification PNG        | Outline overlay — keep on so you can check segmentation quality                |
| Individual cell crops   | Cropped image of each cell — required for the Morphology step                  |
| Cell features CSV       | Per-cell area, perimeter, and intensity statistics                             |

#### Single Cell Verification (right panel)

Once segmentation finishes, this grid shows colourised thumbnails of every segmented cell. Use it to:

- Confirm cells are bounded correctly.
- Spot any cells that got split into pieces (over-segmentation) or merged together (under-segmentation).
- Click **Next ▶** to page through more cells.

### Running it — the recommended way

Segmentation gives you **two buttons** at the bottom of the panel:

| Button                            | What it does                                                                                                                   | When to use                                                       |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------- |
| 🔬 **Test Segmentation** (amber)  | Runs on the **first 5 images only**, writes to a **temporary folder**, takes about 5 seconds. Nothing is saved to your output. | First. Always. Use this to dial in your settings.                 |
| ▶ **Run Segmentation** (teal)     | Runs on **all images**, writes to your output folder, forwards results to Morphology.                                          | After Test Segmentation looks good. This is the real commit run.  |

#### The iterative workflow (strongly recommended)

1. Configure your channel map and segmentation method.
2. Click **🔬 Test Segmentation**.
3. Look at the **Single Cell Verification** grid on the right. Are the outlines clean?
4. **Not happy?** Adjust a parameter (try lowering the cell probability threshold, or change the method). Click **Test Segmentation** again. Repeat freely — nothing is saved yet.
5. **Happy?** Click **▶ Run Segmentation** to process the full dataset.

> 💡 **Why two buttons?** A full run can take several minutes. Test Segmentation lets you check a handful of images in seconds, so you don't waste time discovering bad settings after the full run finishes. You can test as many times as you like — temp folders are cleaned up automatically.

#### What Test Segmentation does NOT do

- It does **not** save anything to your output folder.
- It does **not** forward results to Morphology Correction or any downstream stage.
- It does **not** mark the segmentation step as complete.
- It does **not** delete any of your original images.

It is a 100% safe sandbox for tuning parameters.

### Output folder structure

```
output_folder/
├── masks/
│   ├── image_name_fullmask.tiff       ← labelled mask (each cell = unique number)
│   └── image_name_metadata.json       ← cell count
├── verification/
│   └── image_name_verification.png    ← outline overlay
├── cells/
│   ├── Tubulin/
│   │   └── image_name_C0001_Tubulin.tiff   ← one file per cell
│   ├── CDC42/
│   └── masks/                          ← per-cell binary masks
└── cell_features.csv                  ← area, intensity per cell
```

---

## 7. Tab 4 — Morph (Morphology)

### What this tab is for

Before measuring polarity, every cell must be in a **standardised shape**. Raw cell images vary in size, orientation, and aspect ratio, which makes direct comparison difficult. The Morphology Correction step transforms every cell, whatever its original shape, into a circular image of equal size. Intensity values are preserved exactly — only the geometry is standardised.

```
   Original cell (irregular)        →        Circular frame (standardised)
            ████                                       ●●●●
         ████████                                   ●●●●●●●●
        ██████████   →  Transform  →             ●●●●●●●●●●●●
         ████████                                   ●●●●●●●●
            ████                                       ●●●●
```

> ✅ **This step does not change intensity values used for polarity.** The picture looks different, but the mathematical content is preserved.

### When you can skip this step

Click **⏭ Skip Morphology Correction** if:

- Your cells are already nearly circular (yeast, rounded cells).
- You have already applied a circular transform elsewhere.
- You want to run polarity directly on the segmented crops.

Skipping passes the segmentation output straight to the Polarity tab.

### Panel sections

#### Mask Source

| Mode                                  | Best for                                                                |
| ------------------------------------- | ----------------------------------------------------------------------- |
| Mode A — Cells only (background = 0)  | Standard. Use when Segmentation already masked the background to zero.  |
| Mode B — Separate per-cell masks      | Best for confocal images, where some cell interior pixels can be zero.  |

**Quick guide:**
- **Brightfield / phase / wide-field imaging** → Mode A works fine.
- **Confocal images** → Use Mode B for the highest accuracy.

#### Channels to Transform

Leave blank to auto-detect every channel, or list a subset:

```
Tubulin, CDC42, Actin
```

#### Layer selection

The transform peels the cell shell by shell, from outside to inside, like an onion.

| Option                              | What it includes                     | When to use                |
| ----------------------------------- | ------------------------------------ | -------------------------- |
| All (recommended)                   | Every shell from outside to centre   | Default — use for polarity |
| Boundary (outermost N shells)       | Only cortex / membrane signal        | Membrane proteins          |
| Center (innermost N shells)         | Only cell core / nucleus signal      | Nuclear proteins           |

#### Optional — Smooth Visualization

This section is **for figures only**. It does not affect any polarity calculation.

| Control                  | What it does                                                       |
| ------------------------ | ------------------------------------------------------------------ |
| Smoothing                | Fills small gaps and applies smoothing                             |
| Adaptive (recommended)   | Edge-preserving; keeps sharp boundaries                            |
| Bilateral                | Standard bilateral filter                                          |
| Multi-pass inpaint       | Multiple gap-filling passes for cleaner results                    |
| Display colormap         | Colour scale for the preview                                       |
| Low % / High %           | Which percentile range maps to the colour scale                    |

- **Preview** — shows the original cell next to the smoothed circular image, both at the same visual size and intensity scale.
- **Run Smooth Visualization** — saves colourised PNGs for every cell. Use these for figures and presentations.

### Running it

1. Input folder is auto-filled from Segmentation.
2. Output folder is suggested for you.
3. Click **▶ Run Morphology Correction**.
4. Optionally click **Preview** to inspect the first cell.

---

## 8. Tab 5 — Polarity

### What this tab is for

This is the heart of the analysis. CellPolariS divides each circular cell image into angular wedges (default: 6° each = 60 wedges per cell) and measures the average intensity in each wedge. It then computes **multipole polarity scores** — a physics-inspired decomposition that quantifies asymmetry.

### Key outputs

The per-cell summary CSV contains both the *original* physics-jargon
column names (kept for backward compatibility with downstream scripts)
and the new *user-facing* alias columns added in v0.1.4.  The pairs
below are identical values under different names — use whichever one
fits your analysis pipeline.

| User-facing column         | Original column         | What it means                                                       |
| -------------------------- | ----------------------- | ------------------------------------------------------------------- |
| **Polarity_Score** / **R1**         | `R_1st_norm`           | Dipole polarity (m=1) — signal concentrated on **one side**          |
| **R2**                              | `R2_1st_norm`          | Quadrupole polarity (m=2) — signal on **two opposite sides**          |
| **T1_angle**                        | `T_angle`              | Direction of the polarity axis in degrees (0–360°)                   |
| **Polarity_Score_percent** / **R1_percent** | `R_1st_norm_percent`   | Polarity score as % of a synthetic half-moon reference cell          |
| **R2_percent**                      | `R2_1st_norm_percent`  | Quadrupole as % of a synthetic quadrupole reference cell             |

> 💡 **Intuition:** `Polarity_Score` / `R1` = 0.5 means the cell is half as polarised as
> a perfect half-moon reference; the `*_percent` form expresses the same
> quantity relative to the synthetic `REFERENCE_m1` row (which is 100%
> by construction).

### Mode selector

Use the **🔬 Fixed Cell** / **🎥 Live Cell** pill buttons at the top of the left panel.

#### Fixed Cell mode

Computes R1, R2, T1 for every cell independently and produces summary CSVs.

**Normalization Mode** — how to handle cell-to-cell variation in total brightness:

| Option                | Best for                                          |
| --------------------- | ------------------------------------------------- |
| Without normalisation | Direct comparison within the same experiment       |
| With normalisation    | Comparing across experiments or conditions         |
| Both                  | Publication — gives reviewers both versions        |

#### Live Cell mode

Tracks polarity through time. Requires filenames with `_T###_` timepoint tokens.

- **Channel / Layer name** — type the channel name from your Morphology output (e.g. `Tubulin`). It must match the subfolder name exactly.

**Background per channel:**

| Option        | What it does                                                                 |
| ------------- | ---------------------------------------------------------------------------- |
| Remove Min    | Subtracts an estimated background from each wedge                            |
| auto_mirror   | Estimates background from the image histogram automatically — recommended    |
| Fixed value   | Subtracts a fixed number — use when you know your background level           |

#### Core parameters (both modes)

| Setting           | What it does                                          | Typical value     |
| ----------------- | ----------------------------------------------------- | ----------------- |
| Angular bin (°)   | Width of each wedge. Smaller = finer but noisier      | 6°                |
| Normalisation     | How per-cell intensity is rescaled                    | intensity_range   |

#### Hemisphere axis (Live Cell)

How the dividing line for left/right hemispheres is chosen:

| Mode                | How the line is set                                              |
| ------------------- | ---------------------------------------------------------------- |
| Polarity T1         | Automatically uses (T1 polarity direction) − 90°                 |
| Fixed angle         | You specify a fixed angle for every cell                         |
| Reference channel   | Uses T1 from a reference channel (e.g. DAPI)                     |

### Running it

1. Input folder is auto-filled from your circular transform output.
2. Output folder is suggested for you.
3. Pick Fixed or Live Cell.
4. Click **▶ Calculate Polarity**.
5. Results land in the output folder as CSV files.

---

## 9. Tab 6 — Visualize

### What this tab is for

Produces **publication-quality plots** of your polarity results. It reads the CSV files from the Polarity tab and creates:

- Angular intensity profiles (how signal varies around the cell).
- R1 vs R2 density plots (population distribution).
- Hemisphere analysis plots (live cell only).

### Fixed Cell plots

#### Tab 1 — Angle Profile

Plots intensity as a function of angle (0–360°) across all cells. Flat line = no polarity. Wave-like = polarised; the peak tells you which way.

| Control             | What it does                                                   |
| ------------------- | -------------------------------------------------------------- |
| Input CSV           | Select `Angle_vs_Avg_Intensity.csv` from Polarity output       |
| Select cells        | Pick individual cells or **All cells** for a population mean   |
| Show mean ± SD      | Adds the average profile with an error band                    |
| Colour              | Choose the plot line colour                                    |

#### Tab 2 — R1 vs R2 Density

Scatter / density (KDE) plot. X-axis = R1 (dipole), Y-axis = R2 (quadrupole).

- Cells clustered near (0, 0) → mostly unpolarised.
- High R1, low R2 → strongly one-sided.
- Low R1, high R2 → two-sided (front-back and left-right).
- Coloured reference points mark synthetic half-moon and two-lobe reference cells.

### Live Cell plots

- **Tab 1 — Angle Profile (per timepoint)** — pick a timepoint to see its angular profile.
- **Tab 2 — Hemisphere Left / Right** — left and right hemisphere intensities at each angle over time.

### Saving figures

Click **💾 Save Figure**. Supported formats: PNG, PDF, SVG (vector — editable in Illustrator/Inkscape).

---

## 10. Tab 7 — Cluster (Clustering)

### What this tab is for

When you have many cells, this tab groups them into clusters of similar polarity patterns. It reveals whether your population is uniform or made of distinct sub-populations.

### Step-by-step

**1. Add input files**

Click **+ Add file** and choose one or more `Angle_vs_Avg_Intensity.csv` (Fixed Cell) or hemisphere CSVs (Live Cell). Inputs are auto-filled from the Polarity step.

**2. Clustering settings**

| Setting                          | What it does                                            | Recommended starting value |
| -------------------------------- | ------------------------------------------------------- | -------------------------- |
| Target ≤ N clusters              | Maximum number of clusters to find                      | 25                         |
| Min cells per display cluster    | Clusters with fewer cells are hidden                    | 10                         |
| Sequential starting cluster      | Which cluster appears first in the sequential grid      | 1                          |
| Noise floor (min mean)           | Filters out cells with very low overall signal           | −0.75                      |

> 💡 **How many clusters?** Start with 3–5 and increase from there. If two clusters look identical, reduce. If one cluster contains visibly different cells, increase.

**3. (Optional) Layout CSV**

If you want to colour the heatmap by CellType, Gene, or any custom metadata, attach a Layout CSV. See [Section 11](#11-optional-layout-csv) for the format.

**4. Visualisation controls**

| Option                | What it shows                                                                |
| --------------------- | ---------------------------------------------------------------------------- |
| Heatmap colour scale  | Colormap and range for the cluster heatmap                                   |
| Sequential grid order | How clusters are ordered in the publication grid                             |
| Cluster order         | Drag clusters up or down to choose the heatmap row order                     |
| Per-cluster detail    | Toggle SD/SEM bands and individual cell traces in the per-cluster panel      |

**5. (Live Cell) Extra plots**

- **Hemisphere angle heatmap** — timepoint × angle for L and R hemispheres.
- **R2_L vs R2_R split line plot** — left vs right hemisphere polarity over time.
- **Polarity score line plot** — R1 (normalised) vs timepoint.

**6. Export**

Click **▶ Run Clustering**, then **💾 Save All Outputs** to export:

- Cluster heatmap (PNG + PDF)
- Per-cluster statistics CSV
- Cell → cluster assignment CSV
- Publication panel figures

---

## 11. Optional Layout CSV

Some experimental information can't be parsed from a filename — which well contains which cell type, which marker each channel represents, drug dose, replicate, donor. CellPolariS reads this from one optional CSV file you provide once.

**You don't need to provide this file.** Without it, the pipeline still runs and produces angle profiles, polarity scores, and clusters — they just won't be coloured by `CellType` or `Marker`.

### How to build it

1. Open Excel or a text editor.
2. The first row is the header. The first column(s) must be one or more *join keys* from this list: `ExperimentalID`, `CellLine`, `Condition`, `Position`, `Timepoint`, `ZSlice`, `Channel`. These are the same names CellPolariS extracts from your filenames.
3. Add as many extra columns as you like. Common ones: `CellType`, `Gene`, `Marker`, `Drug`, `Dose_nM`, `Replicate`, `Donor`.
4. One row per unique combination of join keys.
5. Save as `.csv` (UTF-8). A starter template ships with the app at `templates/cellpolaris_layout_template.csv`.

### Three common patterns

| Goal           | Join keys                              | Use case                                                  |
| -------------- | -------------------------------------- | --------------------------------------------------------- |
| **Plate/well** | `ExperimentalID` + `Position`          | Each well holds a different cell type or genotype         |
| **Channel**    | `ExperimentalID` + `Channel`           | Each fluorescence channel corresponds to a marker         |
| **Combined**   | Any subset of the parser fields        | Drug screens across wells × conditions × channels         |

#### Example — Plate / well

```csv
ExperimentalID,Position,CellType,Lineage,Replicate
260219SP04,1A,HSC,Stem,R1
260219SP04,1B,MkP,Megakaryocyte,R1
260219SP04,1C,ProEry,Erythroid,R1
260219SP04,2A,MPP1,Multipotent,R1
260219SP04,2B,GMP,Myeloid,R1
260219SP04,2C,CFU-E,Erythroid,R1
```

#### Example — Channel-based

```csv
ExperimentalID,Channel,Marker,Wavelength_nm,Role
260219SP04,C0001,DAPI,405,nuclear
260219SP04,C0002,alpha-Tubulin,488,reference
260219SP04,C0003,phospho-CDC42,561,polarity
260219SP04,C0004,F-Actin,594,morphology
260219SP04,C0005,Total-CDC42,640,reference
```

### File rules

- UTF-8 comma-separated, header in the first row.
- At least one join-key column from the list above.
- At least one annotation column beyond the join keys.
- The combination of join-key columns is unique per row.
- Empty cells are allowed in *annotation* columns (treated as "unknown") but not in join-key columns.
- These reserved names cannot appear as columns in your layout file: `CellID`, `Cluster`, `HeatmapOrder`, `Angle`, `Intensity`, `Angle_Bin`, `InputCondition`.

> 💡 **Naming convention:** use the canonical names exactly — `Position` (not `Well`), `CellLine` (not `cell line`). The validator catches near-misses and gives a friendly auto-rename suggestion.

### Loading

In the **Clustering** tab, click **Browse…** next to *Optional Layout CSV*. The file is validated immediately:

- ✓ Green tick → accepted, *N* annotation columns detected.
- ⚠ Yellow triangle → accepted with a small note (e.g. column `well` was renamed to `Position`).
- ✗ Red cross → not accepted; the log explains exactly which row or column needs adjustment.

Once loaded, annotation columns appear automatically as colour-bar options on the Clustering heatmap.

---

## 12. Fixed Cell vs Live Cell

The choice you make in Tab 1 affects the whole pipeline. Here's a side-by-side summary:

| Feature                  | Fixed Cell                  | Live Cell                                  |
| ------------------------ | --------------------------- | ------------------------------------------ |
| Images per cell           | 1                           | Many (one per timepoint)                   |
| Timepoint in filename     | Not required                | Required (`_T001_`, `_T002_` …)            |
| Segmentation              | Each image independently    | Each timepoint independently               |
| Polarity output           | Per-cell R1/R2/T1           | Per-cell-per-timepoint                     |
| Hemisphere analysis       | —                           | Available                                  |
| Clustering input          | `Angle_vs_Avg_Intensity.csv` | Hemisphere L/R CSVs                       |
| Background subtraction    | Optional                    | `auto_mirror` recommended                  |

---

## 13. Output files reference

### Segmentation outputs

| File                                            | Contents                                                                       |
| ----------------------------------------------- | ------------------------------------------------------------------------------ |
| `masks/{name}_fullmask.tiff`                    | Labelled mask: each cell has a unique integer ID                               |
| `masks/{name}_metadata.json`                    | Cell count and IDs                                                             |
| `verification/{name}_verification.png`          | Red outline overlay                                                            |
| `cells/{channel}/{name}_C####_{channel}.tiff`   | Cropped single-cell image                                                      |
| `cells/masks/{name}_C####_mask.tiff`            | Binary mask for each cropped cell                                              |
| `cell_features.csv`                             | Area, perimeter, circularity, mean/total/max intensity per channel per cell   |
| `segmentation_summary.csv`                      | Per-image cell count and status                                                |

### Morphology outputs

| File                                            | Contents                                          |
| ----------------------------------------------- | ------------------------------------------------- |
| `{channel}/{name}_circular.tif`                 | Circular-transformed cell image                   |
| `visualization/{name}_smooth_colormap.png`      | Colourised smooth preview (for figures)           |
| `visualization/{name}_compare_colormap.png`     | Before/after comparison (same scale)              |
| `circular_manifest.csv`                         | Maps each circular file back to its source        |

### Polarity outputs (Fixed Cell)

| File                                            | Produced when                                  | Contents                                                                                       |
| ----------------------------------------------- | ---------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `Polarity_Summary_1st_Normalization.csv`        | Always                                         | One row per cell: `Polarity_Score` / `R1` (= `R_1st_norm`), `R2`, `T1_angle`, intensity stats   |
| `Angle_vs_Avg_Intensity.csv`                    | Always                                         | 60 rows (one per 6° angle) × N cells of normalised per-wedge averages                          |
| `Polarity_Summary_normalized.csv`               | Normalization mode = *With* or *Both* only     | One row per cell with `R1_percent` / `R2_percent` / `T1_angle` / `Area` (2nd-normalisation)    |

> **Note (v0.1.4):** `Polarity_Score` (and its aliases `R1`,
> `Polarity_Score_percent`, `R1_percent`, etc.) are appended to every
> per-cell summary CSV alongside the original physics-jargon columns
> (`R_1st_norm`, `R_1st_norm_percent`, ...).  Both forms contain
> identical values; choose whichever your analysis pipeline expects.

### Polarity outputs (Live Cell, per channel)

| File                                                | Contents                                                |
| --------------------------------------------------- | ------------------------------------------------------- |
| `Polarity_Summary_1st_Normalization.csv`            | R1 normalised, per cell, per timepoint                  |
| `Polarity_Hemisphere_Summary.csv`                   | L/R hemisphere scores, per cell, per timepoint          |
| `Step1_Angle_vs_Sum_Intensity_Original.csv`         | Raw per-angle sums                                      |
| `Step1_Angle_vs_Avg_Intensity_1st_Norm.csv`         | Normalised per-angle averages                           |
| `Step3_Hemisphere_Left_Angle_vs_Avg_Intensity.csv`  | Left hemisphere profile                                 |
| `Step3_Hemisphere_Right_Angle_vs_Avg_Intensity.csv` | Right hemisphere profile                                |

---

## 14. Tips & answers

Helpful pointers when things look different than you expected.

### 🔬 Always Test Segmentation first

This is the single most important tip in the manual. Before clicking **▶ Run Segmentation** on a large dataset, click **🔬 Test Segmentation** to process just 5 images in about 5 seconds. Look at the verification grid on the right. If the outlines look bad, tweak a slider and Test again. Repeat until you're happy — *then* commit to the full run. You can save yourself hours.

### Segmentation finds too many or too few cells

**If one cell is being split into pieces:**
- Lower the *Flow threshold* (try 0.2)
- Enable a *Nucleus channel* (DAPI) — two-channel mode anchors each cell to one nucleus
- Increase *Min cell size*
- Try *Binary closing radius* = 4–5 (fills small gaps)
- Try *Fill holes* = On

**If multiple cells are being merged:**
- Raise the *Flow threshold* (try 0.6 or 0.8)
- Set *Cell probability threshold* less negative (e.g. 0.0)
- Try the Watershed method
- Reduce *Gaussian smooth σ*

**If cells are being missed entirely:**
- Lower the *Cell probability threshold* (try −0.8 or −1.0)
- Check the *segmentation channel* — is it a bright cytoplasmic marker?
- Lower the *Min cell size* filter
- Switch from cyto3 to **CellposeSAM** — it's more permissive on dim cells

### Tuning Cellpose / SAM segmentation

The two parameters that matter most are *Diameter* and *Cell probability threshold*. Start with Diameter = 0 (auto-detect). If results aren't ideal, set Diameter close to your cells' typical pixel diameter, then adjust threshold. Use **🔬 Test Segmentation** between every change so each iteration costs you 5 seconds, not 5 minutes.

### Large datasets

The circular transform is compute-intensive. Typical speeds:

- Small cells (< 100 px diameter): ~2–5 cells/second
- Large cells (> 300 px diameter): ~0.5–1 cell/second

For datasets above a few thousand cells, you can let it run overnight or split it by channel.

**Speed up segmentation:**
- Enable *Use GPU* if you have a CUDA NVIDIA card (~10× faster).
- Raise *Batch size* (8 → 16 → 32) if you have enough GPU memory.
- For Classical methods, raise *workers* to use more CPU cores.

### Choosing the mask source in Morphology

- **Brightfield, phase, wide-field** → Mask Mode A (auto-from-image) works well.
- **Confocal** → Use Mask Mode B (separate per-cell masks) for the cleanest result. Confocal images can contain occasional zero-valued pixels inside a cell, and Mode B handles these robustly.

### Understanding low polarity scores

If R1 values are close to zero across the board:

1. Check the channel — make sure you've selected a marker that you expect to be polarised. A uniformly distributed marker like DAPI will naturally give R1 ≈ 0.
2. Live Cell: enable *auto_mirror* background subtraction.
3. Check that the cell mask isn't including too much background.
4. The cells may genuinely be unpolarised — this is a real biological result.

### Tuning the number of clusters

If clustering produces only one cluster:

- Reduce *Min cells per display cluster* (try 5 or 3).
- Increase *Target ≤ N clusters*.
- Verify the input CSV contains more than one cell column.

### File name pattern not matched

The default pattern `_(C\d+)\.(tif|tiff)$` matches filenames ending in `_C1.tif`, `_C2.tiff`, etc. If your files use a different convention (e.g. `_ch01_`, `_w1_`), update the *Channel regex pattern* field in the Segmentation panel's Channel Configuration section.

### Where to get help inside the app

- Hover any `?` icon to see a short hint.
- Click the `?` icon for a longer explanation in a small popup.
- Click **Help** in the bottom-left of the sidebar to open this user guide.
- Click **About** to see the version and credits.

---

## 15. Glossary

| Term                            | Definition                                                                                                                                                          |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Angular bin**                 | A wedge-shaped region of the circular cell. Default width = 6°, giving 60 bins around 360°.                                                                          |
| **Cell mask**                   | A binary image where white (255) = cell interior and black (0) = background.                                                                                         |
| **Cellpose**                    | A deep-learning segmentation model that generalises across many cell types.                                                                                          |
| **Circular Transform**          | The geometry-standardising step that maps every cell, whatever its original shape, into a circular image of equal size while preserving all intensity values.        |
| **CLAHE**                       | Contrast Limited Adaptive Histogram Equalisation — a way to enhance visibility in low-contrast images without amplifying noise.                                      |
| **Dipole (m = 1)**              | The first harmonic of the multipole decomposition. Measures signal concentrated on **one side** of the cell. Quantified as **R1**.                                   |
| **Fixed cell**                  | Cells chemically preserved at one point in time — a standard snapshot experiment.                                                                                    |
| **Hemisphere**                  | Half of the circular cell, defined by a dividing line at a chosen angle.                                                                                             |
| **KDE**                         | Kernel Density Estimation — a smoothed way to visualise the distribution of scattered points.                                                                        |
| **Live cell / timelapse**       | Cells imaged while alive, at multiple time points.                                                                                                                   |
| **MaxIP**                       | Maximum Intensity Projection — collapsing a 3-D z-stack into a 2-D image by taking the maximum value at each pixel position.                                         |
| **Multipole decomposition**     | A mathematical analysis (analogous to Fourier) that separates a circular profile into components of different symmetry (dipole, quadrupole, …).                       |
| **Otsu threshold**              | An automatic method to choose the optimal intensity cutoff between foreground and background.                                                                        |
| **Quadrupole (m = 2)**          | The second harmonic. Measures signal concentrated on **two opposite sides**. Quantified as **R2**.                                                                   |
| **R1 / R2**                     | Polarity scores for the 1st and 2nd harmonics.  In CSV outputs available as `Polarity_Score` / `R1` / `R_1st_norm` (all identical) for the raw dipole magnitude, and as `Polarity_Score_percent` / `R1_percent` / `R_1st_norm_percent` for the value expressed as a percentage of a synthetic reference cell. |
| **StarDist**                    | A deep-learning segmentation model optimised for star-convex shapes like nuclei.                                                                                     |
| **T1 angle**                    | The direction of maximum polarity (R1), in degrees, measured from 0° (right) going counter-clockwise.                                                                |
| **Watershed**                   | A segmentation algorithm that separates touching objects by finding the "ridges" between them — like water filling a landscape.                                       |

---

## 16. Citation

If you use CellPolariS in your research, please cite:

> Bera, S., Pendse, S., Harrell, M., Nunes, J., & Loeffler, D. (2026). *CellPolariS: a user-friendly tool to quantify cell polarity at scale in fixed and living cells over time.* Manuscript in preparation.

**Affiliations**

1. Department of Hematology, St. Jude Children's Research Hospital, Memphis, TN 38105, USA
2. Comprehensive Cancer Center, St. Jude Children's Research Hospital, Memphis, TN, USA
3. Department of Pathology and Laboratory Medicine, The University of Tennessee, Memphis, TN 38163, USA

---

## 17. Getting help

We'd love to hear how you're using CellPolariS.

- **Questions or feature ideas** — open a discussion on the project repository.
- **Sharing your work** — let us know about publications using the tool.
- **Contributions** — pull requests welcome. Please include a short test case and update this guide if you change the interface.

---

*CellPolariS v0.1.4*
