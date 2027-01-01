#!/bin/bash
#SBATCH --job-name=cellpolaris
#SBATCH --partition=gpu          # <-- change to your site's partition
#SBATCH --gres=gpu:1             # request 1 GPU (drop for classical segmentation)
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --output=cellpolaris_%j.log

# ---------------------------------------------------------------------------
# CellPolariS — example Slurm submission script
#
# CellPolariS is a Qt GUI application. There are two ways to run it on a
# cluster:
#
#   1. Interactively, with a forwarded display (X11/VNC/Open OnDemand). Prefer
#      `salloc` + `ssh -X` for that — see the README.
#
#   2. Headless, for verification or scripted/offscreen rendering, using Qt's
#      "offscreen" platform plugin. That is what this batch script does.
#
# Adjust the partition, account, module, and conda lines for your site.
# ---------------------------------------------------------------------------

set -euo pipefail

# --- Load your site's module system / conda --------------------------------
# module load anaconda3          # uncomment / adjust for your cluster
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate cellpolaris

# --- Headless rendering ----------------------------------------------------
export QT_QPA_PLATFORM=offscreen

cd "$SLURM_SUBMIT_DIR"

echo "Node:        $(hostname)"
echo "Python:      $(python --version)"
echo "Working dir: $(pwd)"

# Test the installation on this node (no display needed).
cellpolaris check

# Measure all labelled cells of one image:
#   cellpolaris measure marker.tif labels.tif -o polarity.csv

# To launch the full app, replace the line above with:
#   cellpolaris
echo "Done."
