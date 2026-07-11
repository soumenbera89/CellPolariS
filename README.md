<div align="center">

# CellPolariS

### Cell Polarity at Scale

A desktop application for quantifying cell polarity from fluorescence microscopy images, in fixed and living cells, over time.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![PyQt6](https://img.shields.io/badge/GUI-PyQt6-41cd52.svg)](https://pypi.org/project/PyQt6/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20HPC-lightgrey.svg)](#installation)
[![DOI](https://img.shields.io/badge/DOI-pending-orange.svg)](https://zenodo.org/)
[![Version](https://img.shields.io/badge/version-0.1-informational.svg)](RELEASE_NOTES.md)

[Overview](#overview) · [Installation](#installation) · [Quick Start](#quick-start) · [HPC](#running-on-an-hpc-cluster) · [Workflow](#the-cellpolaris-workflow) · [Documentation](#documentation) · [Citation](#citation)

</div>

---

## Overview

CellPolariS is an image-analysis tool for quantifying cell polarity in fixed and living cells at scale. It requires no programming.

What makes CellPolariS distinctive:

- It is more sensitive and more reliable than existing methods, which we show through systematic head-to-head comparison.
- It works across complex, varied morphologies, including neurons and natural killer cells.
- It scales to several hundred thousand cells, roughly a 1000× increase in throughput over existing tools.
- It introduces a new polarity analysis approach that, for the first time, quantitatively detects cells with one, two, or more poles.
- It is the first tool able to quantify cell polarity dynamics in single cells over time.

A single workflow handles two kinds of experiments:

| Experiment type | What it looks like | Mode |
| --- | --- | --- |
| **Fixed cell** | Cells fixed at a single time point; one image per cell | `Fixed Cell` |
| **Live cell / time-lapse** | The same cell imaged repeatedly over time (`_T001_`, `_T002_`, …) | `Live Cell` |

CellPolariS is developed by the [Loeffler Lab](https://www.stjude.org/) at St. Jude Children's Research Hospital. The application guides you through a seven-stage pipeline, and every run is written into one standard workspace folder so that any stage can be re-run later without breaking the stages that follow it.

> [!NOTE]
> Every analysis writes into one standard `Analysis_YYMMDD_HHMM/` workspace. When you re-run a stage, the downstream stages are invalidated automatically, so your results stay internally consistent.

<div align="center">

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                                                     CellPolariS Pipeline                                                                     │
│                                                                                                                                                              │
│   Setup → Files → Segment → Morphology → Polarity quantification → Visualization (Polarity Vectors) → Visualization Uni- multipolar cells using Clustering   │
│                                                                                                                                                              │
│   one input folder  ────────►  one Analysis_YYMMDD_HHMM/ workspace                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

</div>

---

## Key features

- A guided seven-stage pipeline (Setup, File Organization, Segmentation, Morphology, Polarity, Visualization, Clustering), each with its own tab. Results pass automatically from one stage to the next, so you never have to copy file paths by hand.
- Fixed and live-cell analysis in one application. You set the mode once in Setup and it propagates everywhere, including time-resolved polarity tracking for time-lapse data.
- Multiple segmentation backends: CellposeSAM, Cellpose (cyto3, cyto2, nuclei), and StarDist for deep learning, plus classical methods (Otsu, manual threshold, watershed) for users without a GPU. You can also load masks generated elsewhere (ImageJ, Cellpose CLI, and so on).
- A test-then-run segmentation mode. Tune parameters on a five-image preview in a few seconds, check the overlays, and commit to a full run only once you are satisfied.
- Quantitative polarity scoring using multipole decomposition, wedge profiling, and hemisphere scoring. Results are exported as per-cell CSVs that include both publication-friendly aliases (such as `Polarity_Score`) and the verbatim source columns, so existing analysis scripts keep working.
- Visualization of polarity vectors and of uni- and multipolar cells using clustering: intensity distribution vs. angle, density plot of one vs. two poles, and special quantification and visualization of uni- and multipolar cells using unsupervised clustering.
- A reproducible workspace. Each run lives in a single `Analysis_YYMMDD_HHMM/` folder, and outputs are written next to your data rather than into the program folder.
- Built-in help, with more than 35 in-app topics and a full [User Guide](CELLPOLARIS_USER_GUIDE.md).

---

## System requirements

| Item | Minimum | Recommended |
| --- | --- | --- |
| Operating system | Windows 10/11, macOS 12+, Ubuntu 20.04+ | same |
| Python | 3.10 | 3.11 |
| Memory | 4 GB | 16 GB or more for large datasets |
| GPU | none (classical segmentation) | CUDA-capable NVIDIA GPU (about 10× faster Cellpose/StarDist) |

---

## Installation

CellPolariS runs anywhere Python and Qt run: your laptop, a lab workstation, or a shared HPC node. Pick one of the methods below.

### Option A — Conda (recommended)

Conda resolves the scientific stack (NumPy, SciPy, scikit-image, Qt) cleanly across platforms.

```bash
# 1. Clone the repository
git clone https://github.com/soumenbera89/CellPolariS.git
cd CellPolariS

# 2. Create and activate the environment (one-time)
conda env create -f environment.yml
conda activate cellpolaris

# 3. Launch
python cellpolaris_gui.py
```

### Option B — pip + virtual environment

```bash
git clone https://github.com/soumenbera89/CellPolariS.git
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

The core install covers classical segmentation and all of the downstream analysis. If you want to generate masks with Cellpose or StarDist, install the extras. A CUDA-capable GPU helps but is not required.

```bash
pip install -r requirements-ml.txt
```

> [!TIP]
> Match your PyTorch build to your CUDA toolkit using the official selector at <https://pytorch.org/get-started/locally/>. A CPU-only build works, but it is much slower for deep-learning segmentation.

### Verifying your install

1. Launch CellPolariS with `python cellpolaris_gui.py`.
2. In **Setup**, point the input directory at a folder of TIFFs.
3. Open each tab in turn (Files, Segment, Morphology, Polarity, Visualize, Cluster). If every panel loads without an error, your install is healthy.

---

## Quick Start

You can run your first analysis in about five minutes.

1. **Setup** — browse to the folder with your raw TIFFs, choose *Fixed Cell* or *Live Cell*, and click *Next*.
2. **Files organization** — in most cases you can just click *Run File Organization*, which renames your files into the standard format, then click *Next*.
3. **Segment** — pick a method (start with **CellposeSAM** if it is installed, otherwise **Auto Threshold**), fill in the channel names, and click **🔬 Test Segmentation** (about five seconds). If the outlines look good, click **▶ Run Segmentation**. If not, adjust a slider and test again.
4. **Morphology correction** — click *Run Morphology Correction* to transform each cell into a circular form, or click *Skip* if you do not need correction.
5. **Polarity quantification** — click *Run Polarity* to quantify all polarity metrics. Your output CSVs are written to the output folder.
6. **Visualize** — view the per-cell polarity vector (angle vs. intensity) around the full 360-degree range.
7. **Special Visualize** — visualize and classify uni- and multipolar cells using clustering.

> [!IMPORTANT]
> Always click **🔬 Test Segmentation** before **▶ Run Segmentation**. It segments five images in seconds, which lets you tune parameters without committing to a full run.

The full [User Guide](CELLPOLARIS_USER_GUIDE.md) documents every option, the output-file schema, and a glossary.

---

## Running on an HPC cluster

CellPolariS is a Qt application, so on a remote cluster you need a way to display its window. Two approaches work well.

### 1. Interactive session over X11 / VNC

Most clusters offer remote desktops through a portal such as Open OnDemand, VNC, or X11 forwarding. Once you have a forwarded display, the steps match a local install:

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

To run the Qt stack on a node that has no display (for verification, smoke tests, or scripted figure export), use Qt's offscreen platform plugin:

```bash
export QT_QPA_PLATFORM=offscreen
python cellpolaris_gui.py
```

There is a ready-made Slurm submission script in [`scripts/slurm_cellpolaris.sh`](scripts/slurm_cellpolaris.sh). Adjust the partition, account, and resource lines for your site.

> [!NOTE]
> CellPolariS contains no network code, and it writes outputs only into the input and output directories you choose. It is safe to run on air-gapped or policy-restricted compute nodes.

---

## The CellPolariS workflow

| # | Tab | What it does |
| --- | --- | --- |
| 1 | **Setup** | Pick the input folder and analysis mode (Fixed vs. Live). |
| 2 | **Files** | Rename and organize raw TIFFs into the standard layout. |
| 3 | **Segment** | Cellpose, StarDist, or classical segmentation, with QC overlays and single-click cell removal. |
| 4 | **Morphology** | Optional (recommended) circular-transform correction. |
| 5 | **Polarity** | Quantify polarity per cell and export CSVs. |
| 6 | **Visualize** | Per-cell polarity vector (angle vs. intensity) around the full 360-degree range. |
| 7 | **Cluster** | Visualize and classify uni- and multipolar cells using clustering. |

---

## Documentation

- [User Guide](CELLPOLARIS_USER_GUIDE.md) — the complete manual: every tab, the output-file schema, tips, and a glossary.
- [Quick Start](QUICKSTART.md) — the fastest path to a first run, plus notes on the packaged build.
- [Release Notes](RELEASE_NOTES.md) — the full changelog.
- In-app help — hover over or click any `?` icon for a plain-language explanation.

---

## Citation

If you use CellPolariS in published research, please cite both the software and the accompanying manuscript. Machine-readable metadata is in [`CITATION.cff`](CITATION.cff).

> Bera, S., Pendse, S., Harrell, M., Nunes, J., & Loeffler, D. (2026).
> *Scalable quantification of dynamic subcellular spatial organization in single cells across tissues.* Under review.

```bibtex
@article{bera2026cellpolaris,
  author  = {Bera, Soumen and Pendse, Shalmali and Harrell, Marcus and Nunes, Jessica and Loeffler, Dirk},
  title   = {Scalable quantification of dynamic subcellular spatial organization in single cells across tissues},
  year    = {2026},
  note    = {Under review, preprint: Research Square (https://www.researchsquare.com/article/rs-9916651/v1)}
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
