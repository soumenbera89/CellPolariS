# Installation

CellPolariS runs on Windows 10/11, macOS 12 or newer (Intel and Apple Silicon) and Linux,
with Python 3.10 to 3.13. 8 GB of memory are enough for most experiments; 16 GB are more
comfortable for large ones. A graphics card is optional.

## 1. Install Python (once)

If you do not have Python, install **Miniforge**: <https://conda-forge.org/download/>.
It is free and needs no administrator rights.

| System | How to open a terminal afterwards |
|---|---|
| Windows | Start menu > **Miniforge Prompt** |
| macOS | **Terminal** (in Applications > Utilities) |
| Linux | any terminal |

## 2. Install CellPolariS

```bash
conda create -n cellpolaris python=3.12 -y
conda activate cellpolaris
pip install "cellpolaris[napari] @ https://github.com/soumenbera89/CellPolariS/archive/refs/heads/main.zip"
```

The first line makes a separate environment, so CellPolariS cannot disturb other programs.
Leave out `[napari]` if you only want the desktop application.

## 3. Check

```bash
cellpolaris check
```

The last line must be `CellPolariS is ready`. No window is opened. If the check fails,
please open an issue and paste the output.

## 4. Start

```bash
conda activate cellpolaris      # in every new terminal
cellpolaris                     # desktop application
cellpolaris napari              # napari with the CellPolariS panel
```

On Windows, `cellpolaris-gui` starts the application without a terminal window. You can
make a desktop shortcut to it: it is in the `Scripts` folder of the environment
(`where cellpolaris-gui` shows the path).

## Optional: deep-learning segmentation

```bash
pip install "cellpolaris[cellpose]"        # Cellpose and PyTorch
pip install "cellpolaris[stardist]"        # StarDist and TensorFlow
```

Classical segmentation (Otsu, threshold, watershed) and masks made by other programs work
without these. For a graphics card, install the PyTorch build for your card first:
<https://pytorch.org/get-started/locally/>.

## Update or remove

```bash
pip install --upgrade --force-reinstall --no-deps "cellpolaris @ https://github.com/soumenbera89/CellPolariS/archive/refs/heads/main.zip"
conda env remove -n cellpolaris         # removes everything
```

## For developers

```bash
git clone https://github.com/soumenbera89/CellPolariS.git
cd CellPolariS
pip install -e ".[dev]"
pytest
```

## Common problems

| Problem | Solution |
|---|---|
| Linux: `Could not load the Qt platform plugin "xcb"` | `sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libegl1 libgl1` (Ubuntu, Debian). On Fedora: `sudo dnf install xcb-util-cursor libxkbcommon-x11 mesa-libEGL`. |
| The napari panel says that napari runs on PyQt5 or PySide | CellPolariS uses PyQt6. Use a fresh environment as above (it installs napari with PyQt6), or set the environment variable `QT_API=pyqt6` before starting napari. |
| `cellpolaris` is not found | The environment is not active: `conda activate cellpolaris`. |
| Windows: a security warning at the first start | Normal for new research software. CellPolariS does not use the network and sends no data anywhere. |
| No display (cluster, remote login) | See [hpc.md](hpc.md). `cellpolaris check` and `cellpolaris measure` need no display. |
| Cellpose or StarDist is not offered in the Segment tab | Install the optional packages above, then start CellPolariS again. |
| A computer without internet | On a computer with internet: `pip download "cellpolaris[napari] @ https://github.com/soumenbera89/CellPolariS/archive/refs/heads/main.zip" -d packages`. Copy the folder `packages`, then: `pip install --no-index --find-links packages "cellpolaris[napari]"`. Both computers need the same system and Python version. |

Tested library versions are fixed in [`pyproject.toml`](../pyproject.toml). pandas 3 and
OpenCV 5 are not used yet, because the application has not been validated with them.
