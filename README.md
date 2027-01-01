<h1 align="center">CellPolariS</h1>
<p align="center"><b>Cell Polarity at Scale</b><br>
Quantify cell polarity in fixed and living cells, from one cell to hundreds of thousands.</p>

<p align="center">
  <a href="https://github.com/soumenbera89/CellPolariS/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/soumenbera89/CellPolariS/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="Python 3.10 to 3.13" src="https://img.shields.io/badge/python-3.10%20to%203.13-3776AB?logo=python&logoColor=white">
  <img alt="Windows, macOS, Linux" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-555555">
  <img alt="napari plugin" src="https://img.shields.io/badge/napari-plugin-80D1FF">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-2EA44F"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-the-numbers-mean">The numbers</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="#citation">Citation</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview_dark.png">
    <img alt="CellPolariS: each cell is divided into angle sectors, the marker intensity around the cell gives a polarity vector, and this is done automatically for thousands of cells" src="docs/images/overview_light.png" width="100%">
  </picture>
</p>

CellPolariS measures **where** a fluorescent marker sits in a cell, **how strongly** it is
concentrated on one side, and **how many poles** a cell has. It needs no programming, works
for cells of any size and shape, and runs on a laptop, a workstation or a cluster.

- **Reads the whole spatial distribution.** Each cell gets a polarity vector (direction,
  strength and width), not just one number.
- **Works for any shape.** An optional shape correction maps every cell onto a circle, so
  round, elongated and irregular cells can be compared.
- **One, two or more poles.** Unipolar, bipolar and multipolar cells are detected and
  grouped by clustering.
- **Fixed and living cells.** Snapshots and time-lapse movies use the same workflow.
- **Built for scale.** Tested with several hundred thousand cells per experiment.

## Three ways to use it

| | For | Start with |
|---|---|---|
| **Desktop application** | The complete workflow, no code: files, segmentation, shape correction, polarity, plots, clustering | `cellpolaris` |
| **napari plugin** | Measuring cells you already segmented in [napari](https://napari.org), with arrows on the image | `Plugins > CellPolariS > Polarity` |
| **Python and command line** | Scripts, notebooks and clusters | `cellpolaris.measure_polarity(image, labels)` |

All three use the same calculation.

## Installation

CellPolariS runs on **Windows, macOS and Linux** with Python 3.10 to 3.13.
If you do not have Python yet, install [Miniforge](https://conda-forge.org/download/) first
(free, no administrator rights needed). Then open a terminal (on Windows: *Miniforge Prompt*):

```bash
conda create -n cellpolaris python=3.12 -y
conda activate cellpolaris
pip install "cellpolaris[napari] @ https://github.com/soumenbera89/CellPolariS/archive/refs/heads/main.zip"
```

Check that everything works (no window is opened, it takes a few seconds):

```bash
cellpolaris check
```

<details>
<summary>Other ways to install, GPU segmentation, Linux libraries</summary>

- **Without napari:** leave out `[napari]`.
- **From a copy of this repository:** `git clone https://github.com/soumenbera89/CellPolariS.git`, then `pip install "./CellPolariS[napari]"`.
- **Deep-learning segmentation (optional):** `pip install "cellpolaris[cellpose]"` adds Cellpose and PyTorch. Classical segmentation and masks from other programs work without it. A graphics card makes Cellpose about 10 times faster but is not required.
- **Linux:** Qt needs a few system libraries. On Ubuntu or Debian: `sudo apt install libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0`.

More detail and solutions for common problems: [docs/installation.md](docs/installation.md).
</details>

## Quick start

### Desktop application

```bash
cellpolaris demo my_demo      # writes a small synthetic experiment into the folder my_demo
cellpolaris                   # opens the application
```

Choose the folder in **Setup**, then follow the tabs from left to right:

| # | Tab | What it does |
|---|---|---|
| 1 | Setup | Input folder, output folder, fixed or live cells |
| 2 | Files | Brings file names into one standard pattern |
| 3 | Segment | Finds the cells: Cellpose, StarDist, classical thresholds, or your own masks |
| 4 | Morphology | Optional shape correction: maps each cell onto a circle |
| 5 | Polarity | Polarity scores and direction for every cell, as CSV tables |
| 6 | Visualize | Intensity against angle for every cell, density of one against two poles |
| 7 | Cluster | Groups cells into unipolar, bipolar and multipolar |

> [!IMPORTANT]
> Always press **Test Segmentation** before **Run Segmentation**. Every later step depends on the masks.

Every run is written into one `Analysis_YYMMDD_HHMM` folder next to your results, so any
step can be repeated later. The application contains a full manual (**Help**), also here:
[User guide](src/cellpolaris/app/CELLPOLARIS_USER_GUIDE.md).

<p align="center"><img alt="The CellPolariS desktop application" src="docs/images/desktop_app.png" width="85%"></p>

### napari

```bash
cellpolaris napari            # opens napari with the CellPolariS panel and synthetic sample cells
```

Or inside napari: `File > Open Sample > CellPolariS`, then `Plugins > CellPolariS > Polarity`.
Choose the image of your marker and a Labels layer, and press **Measure polarity**.
Each cell gets an arrow that points to its pole; the scores appear in a table that can be
saved, and in the status bar when the mouse is over a cell.

<p align="center"><img alt="CellPolariS in napari: one arrow per cell and a table of scores" src="docs/images/napari_plugin.png" width="85%"></p>

### Python

```python
import cellpolaris

marker, nuclei, labels, truth = cellpolaris.synthetic_cells()   # or your own image and label image
table = cellpolaris.measure_polarity(marker, labels)
print(table[["label", "R1_NORMALISED_percent", "R1_RAW_percent", "direction_deg"]].head())
```

Without a window, for example on a cluster:

```bash
cellpolaris measure marker.tif labels.tif -o polarity.csv
```

## What the numbers mean

| Column | Question it answers |
|---|---|
| `R1_NORMALISED_percent` | **Is the signal one-sided?** Divided by the intensity range of the cell, so it does not depend on brightness. |
| `R1_RAW_percent` | **How strong is the one-sided signal?** Not divided, so it follows the brightness of the cell. |
| `R2_..._percent` | The same for two opposite poles. |
| `direction_deg` | Where the signal points: 0° = right, 90° = down, 180° = left, 270° = up (image coordinates). |

100 % is a reference cell in which one half is bright and the other half is dark.
The two R1 scores answer different questions. Always say which one you report.
In the tables of the desktop application they are called `R1_percent` in
`Polarity_Summary_normalized.csv` (R1 NORMALISED) and `R_1st_norm_percent` in
`Polarity_Summary_1st_Normalization.csv` (R1 RAW). See [docs/python_api.md](docs/python_api.md).

## Documentation

| | |
|---|---|
| [Installation](docs/installation.md) | Windows, macOS, Linux, GPU, common problems |
| [Quick start](docs/quickstart.md) | Your first analysis with the desktop application |
| [User guide](src/cellpolaris/app/CELLPOLARIS_USER_GUIDE.md) | Every tab, every output file, tips and glossary |
| [napari plugin](docs/napari.md) | Measuring labelled cells in napari |
| [Python and command line](docs/python_api.md) | Functions, columns, examples |
| [Clusters (HPC)](docs/hpc.md) | Running without a display, Slurm example |
| [Changelog](CHANGELOG.md) | What changed in each version |

## Tested

Every change is tested automatically on Windows, macOS and Linux with Python 3.10 to 3.13
([workflow](.github/workflows/tests.yml)). The tests check that the scores equal reference
values of the validated calculation, that the application opens with all its pages, that
segmentation, shape correction and polarity run one after the other on a synthetic
experiment, and that the napari plugin and the command line work. Run them yourself with `pip install "cellpolaris[test]"` and `pytest`.

## Citation

If you use CellPolariS, please cite the paper and the software ([CITATION.cff](CITATION.cff)):

> Bera, S., Pendse, S., Harrell, M., Nunes, J., & Loeffler, D. (2026). Scalable quantification of dynamic subcellular spatial organization in single cells across tissues. *Under review.* Preprint: [Research Square](https://www.researchsquare.com/article/rs-9916651/v1).

```bibtex
@article{bera2026cellpolaris,
  author = {Bera, Soumen and Pendse, Shalmali and Harrell, Marcus and Nunes, Jessica and Loeffler, Dirk},
  title  = {Scalable quantification of dynamic subcellular spatial organization in single cells across tissues},
  year   = {2026},
  note   = {Under review. Preprint: Research Square, https://www.researchsquare.com/article/rs-9916651/v1}
}
```

## Contributing and help

Questions, bug reports and ideas are welcome: please open an
[issue](https://github.com/soumenbera89/CellPolariS/issues). For code contributions see
[CONTRIBUTING](.github/CONTRIBUTING.md).

## License

[MIT](LICENSE). Developed by the Loeffler Lab, St. Jude Children's Research Hospital, Memphis, TN, USA.
