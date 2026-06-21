<div align="center">

# CellPolariS

### Cell Polarity at Scale

**A user-friendly desktop application for quantifying cell polarity from fluorescence microscopy images — in fixed and living cells, over time.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![PyQt6](https://img.shields.io/badge/GUI-PyQt6-41cd52.svg)](https://pypi.org/project/PyQt6/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20HPC-lightgrey.svg)](#installation)
[![DOI](https://img.shields.io/badge/DOI-pending-orange.svg)](https://zenodo.org/)
[![Version](https://img.shields.io/badge/version-0.1.4-informational.svg)](RELEASE_NOTES.md)

[Overview](#overview) · [Installation](#installation) · [Quick Start](#quick-start) · [HPC](#running-on-an-hpc-cluster) · [Workflow](#the-cellpolaris-workflow) · [Documentation](#documentation) · [Citation](#citation)

</div>

---
## Overview

**CellPolariS** is an image-analysis tool for the quantitative analysis of cell
polarity in fixed and living cells at scale — with no programming required.

What makes CellPolariS distinctive:

- **More sensitive and reliable** than existing methods, validated by
  systematic head-to-head comparison.
- **Works across complex, varied morphologies**, including neurons and
  natural killer cells.
- **Massive throughput** — analysis of several hundred thousand cells, a
  ~1000× increase over existing tools.
- **A novel polarity approach** that, for the first time, quantitatively
  detects cells with one, two, or more poles.
- **Polarity dynamics over time** — the first tool able to quantify cell
  polarity dynamics in single cells across time-lapse data.

A single, unified workflow handles two experiment types:

| Experiment type | What it looks like | Mode |
| --- | --- | --- |
| **Fixed cell** | Cells fixed at a single time point; one image per cell | `Fixed Cell` |
| **Live cell / time-lapse** | The same cell imaged repeatedly over time (`_T001_`, `_T002_`, …) | `Live Cell` |

CellPolariS is developed by the **[Loeffler Lab](https://www.stjude.org/)** at St. Jude Children's Research Hospital. It pairs a guided, seven-stage graphical pipeline with a reproducible workspace layout, so every analysis is self-documenting and any stage can be re-run without breaking the stages downstream.

> [!NOTE]
> Every analysis writes into one standard `Analysis_YYMMDD_HHMM/` workspace. Re-running any stage automatically invalidates the downstream stages, so your results always stay internally consistent.

<div align="center">

```
 ┌──────────────────────────────────────────────────────────────────────────┐
 │                          CellPolariS Pipeline                              │
 │                                                                            │
 │   Setup → Files → Segment → Morphology → Polarity → Visualize → Cluster    │
 │                                                                            │
 │   one input folder  ────────►  one Analysis_YYMMDD_HHMM/ workspace         │
 └──────────────────────────────────────────────────────────────────────────┘
```

</div>

---

## Key features

- **Guided seven-stage pipeline** — Setup, File Organization, Segmentation, Morphology, Polarity, Visualization, and Clustering, each as its own tab. Results flow automatically from one stage to the next; you never copy file paths by hand.
- **Fixed and live-cell in one app** — set the mode once in Setup and it propagates everywhere, including time-resolved polarity tracking for time-lapse data.
- **Multiple segmentation backends** — CellposeSAM, Cellpose (cyto3 / cyto2 / nuclei), and StarDist for deep-learning segmentation, plus classical methods (Otsu, manual threshold, watershed) for users without a GPU. Externally generated masks (ImageJ, Cellpose CLI, etc.) load directly.
- **Test-then-run segmentation** — tune parameters on a 5-image preview in seconds, inspect the overlays, and commit a full run only when you are satisfied.
- **Quantitative polarity scoring** — multipole decomposition, wedge profiling, and hemisphere scoring, exported as tidy per-cell CSVs with both publication-friendly aliases (`Polarity_Score`) and verbatim source columns for scripted re-analysis.
- **Visualization & clustering** — density plots, per-condition figures, and unsupervised clustering of cells by polarity signature.
- **Reproducible workspace** — a single canonical `Analysis_YYMMDD_HHMM/` layout per run; outputs are written next to your data, never into the program folder.
- **Built-in help** — 35+ in-app help topics and a full [User Guide](CELLPOLARIS_USER_GUIDE.md).

---

## System requirements

| Item | Minimum | Recommended |
| --- | --- | --- |
| Operating system | Windows 10/11, macOS 12+, Ubuntu 20.04+ | same |
| Python | 3.10 | 3.11 |
| Memory | 8 GB | 16 GB+ for large datasets |
| GPU | none (classical segmentation) | CUDA-capable NVIDIA GPU (~10× faster Cellpose/StarDist) |

---

## Installation

CellPolariS runs anywhere Python and Qt run — your laptop, a lab workstation, or a shared HPC login/compute node. Choose **one** of the methods below.

### Option A — Conda (recommended)

Conda resolves the scientific stack (NumPy, SciPy, scikit-image, Qt) cleanly across platforms.

```bash
# 1. Clone the repository
git clone https://github.com/<soumenbera89>/CellPolariS.git
cd CellPolariS

# 2. Create and activate the environment (one-time)
conda env create -f environment.yml
conda activate cellpolaris

# 3. Launch
python cellpolaris_gui.py
```

### Option B — pip + virtual environment

```bash
git clone https://github.com/<soumenbera89>/CellPolariS.git
cd CellPolariS

python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows (PowerShell):
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
python cellpolaris_gui.py
```

### Optional — GPU / deep-learning segmentation backends

The core install runs classical segmentation and all downstream analysis. To enable **Cellpose** and **StarDist**, install the extras (a CUDA-capable GPU is recommended but not required):

```bash
pip install -r requirements-ml.txt
```

> [!TIP]
> Match your PyTorch build to your CUDA toolkit using the official selector at <https://pytorch.org/get-started/locally/>. CPU-only PyTorch works but is substantially slower for deep-learning segmentation.

### Verifying your install

1. Launch CellPolariS: `python cellpolaris_gui.py`.
2. In **Setup**, point the input directory at a folder of TIFFs (or the bundled sample data, if present).
3. Open each tab — Files, Segment, Morphology, Polarity, Visualize, Cluster. If every panel loads without error, your install is healthy.

---

## Quick Start

Your first analysis in about five minutes:

1. **Setup** — *Browse* to the folder with your raw TIFFs, choose *Fixed Cell* or *Live Cell*, click *Next*.
2. **Files** — usually just click *Run File Organization*, then *Next*.
3. **Segment** — pick a method (start with **CellposeSAM** if installed, otherwise **Auto Threshold**), fill in the channel names, and click **🔬 Test Segmentation** (≈5 s). Outlines look good? Click **▶ Run Segmentation**. Otherwise adjust a slider and test again.
4. **Morphology** — *Run Morphology Correction*, or *Skip* if you are in a hurry.
5. **Polarity** — *Run Polarity*. Your per-cell polarity CSVs land in the output folder.
6. **Visualize** *(optional)* — make density plots.
7. **Cluster** *(optional)* — group cells with similar polarity signatures.

> [!IMPORTANT]
> Always click **🔬 Test Segmentation** before **▶ Run Segmentation** — it segments five images in seconds so you can tune parameters without committing a full run.

The full [User Guide](CELLPOLARIS_USER_GUIDE.md) documents every option, the output-file schema, and a glossary.

---

## Running on an HPC cluster

CellPolariS is a Qt application, so on a remote cluster you need a way to forward its window. Two well-supported approaches:

### 1. Interactive session over X11 / VNC

Most clusters expose desktops through a portal such as **Open OnDemand**, **VNC**, or **X11 forwarding**. Once you have a forwarded display, the steps are identical to a local install:

```bash
# Load the cluster's conda/module system, then:
conda env create -f environment.yml      # one-time
conda activate cellpolaris

# Request an interactive node (Slurm example) and forward the display
salloc --partition=gpu --gres=gpu:1 --cpus-per-task=8 --mem=32G --time=04:00:00
# (with SSH X11 forwarding: connect using `ssh -X` / `ssh -Y`)

python cellpolaris_gui.py
```

### 2. Headless / offscreen rendering

To run the Qt stack on a node with no display (for verification, smoke tests, or scripted figure export), use Qt's offscreen platform plugin:

```bash
export QT_QPA_PLATFORM=offscreen
python cellpolaris_gui.py
```

A ready-made Slurm submission script is provided in [`scripts/slurm_cellpolaris.sh`](scripts/slurm_cellpolaris.sh) — adjust the partition, account, and resource lines for your site.

> [!NOTE]
> CellPolariS contains **no network code** and writes outputs only into the input/output directories you choose. It is safe to run on air-gapped or policy-restricted compute nodes.

---

## The CellPolariS workflow

| # | Tab | What it does |
| --- | --- | --- |
| 1 | **Setup** | Pick the input folder and analysis mode (Fixed vs Live). |
| 2 | **Files** | Rename / organize raw TIFFs into the standard layout. |
| 3 | **Segment** | Cellpose / StarDist / classical cell segmentation with QC overlays and single-click cell removal. |
| 4 | **Morphology** | Optional circular-transform correction. |
| 5 | **Polarity** | Quantify polarity per cell; export CSVs. |
| 6 | **Visualize** | Density plots and per-condition figures. |
| 7 | **Cluster** | Cluster cells by polarity signature. |

---

## Project layout

```
CellPolariS/
├── cellpolaris_gui.py           ← entry point + main window + Setup panel
├── cellpolaris_theme.py         ← unified palette, fonts, spacing tokens
├── cellpolaris_design.py        ← higher-level design primitives (chips, steppers)
├── cellpolaris_runtime.py       ← per-panel run-lock + ETA progress
│
├── pipeline_context.py          ← shared state across panels (mode, paths, validation)
├── mode_bridge.py               ← Fixed ⇄ Live mode propagation
├── layout_schema.py             ← canonical Analysis_YYMMDD_HHMM/ layout
├── recent_analyses.py           ← recent-runs menu on the home screen
├── field_validator.py           ← path-field validation decoration
│
├── panel_status_card.py         ← shared status-card widget used by every panel
├── about_dialog.py              ← About dialog (themed)
├── error_dialog.py              ← themed message boxes
├── help_system.py               ← inline help tooltips
├── eta_progress.py              ← ETA progress bar / dialog
├── path_open_helper.py          ← robust cross-platform "open folder" helper
│
├── file_organization_panel.py   ← Files tab
├── segmentation_panel.py        ← Segment tab
├── cell_deletion.py             ←   (helper used by the Segment tab)
├── morphology_panel.py          ← Morphology tab
├── morphological_pole_order.py  ←   (helper used by the Cluster tab)
├── polarity_panel.py            ← Polarity tab
├── density_panel.py             ← Visualize tab
├── clustering_panel.py          ← Cluster tab
│
├── environment.yml              ← conda environment
├── requirements.txt             ← pip core dependencies
├── requirements-ml.txt          ← optional GPU/deep-learning backends
└── CELLPOLARIS_USER_GUIDE.md    ← full user manual
```

---

## Documentation

- **[User Guide](CELLPOLARIS_USER_GUIDE.md)** — complete manual: every tab, the output-file schema, tips, and a glossary.
- **[Quick Start](QUICKSTART.md)** — fastest path to a first run, plus packaged-build notes.
- **[Release Notes](RELEASE_NOTES.md)** — full changelog.
- **In-app help** — hover or click any `?` icon for plain-language explanations.

---

## Citation

If you use CellPolariS in published research, please cite both the software and the accompanying manuscript. See [`CITATION.cff`](CITATION.cff) for machine-readable metadata.

> Bera, S., Pendse, S., Harrell, M., Nunes, J., & Loeffler, D. (2026).
> *Scalable quantification of dynamic subcellular spatial organization in single cells across tissues* Under Review.

```bibtex
@article{bera2026cellpolaris,
  author  = {Bera, Soumen and Pendse, Shalmali and Harrell, Marcus and Nunes, Jessica and Loeffler, Dirk},
  title   = {Scalable quantification of dynamic subcellular spatial organization in single cells across tissues},
  year    = {2026},
  note    = {Under Review}
}
```

**Affiliations**

1. Department of Hematology, St. Jude Children's Research Hospital, Memphis, TN 38105, USA
2. Comprehensive Cancer Center, St. Jude Children's Research Hospital, Memphis, TN, USA
3. Department of Pathology and Laboratory Medicine, The University of Tennessee, Memphis, TN 38163, USA

---

## Contributing

Contributions, bug reports, and feature requests are welcome. Please read [`CONTRIBUTING.md`](CONTRIBUTING.md) and open an issue using the provided templates.

## License

CellPolariS is released under the [MIT License](LICENSE).

---

<div align="center">
<sub>Developed by the Loeffler Lab · St. Jude Children's Research Hospital</sub>
</div>
