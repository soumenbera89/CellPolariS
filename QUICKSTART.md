# CellPolariS — Quick Start

This guide gets you from a fresh copy of CellPolariS to your first analysis. There are two ways to run the application: from source (the version in this repository) or from a packaged Windows bundle. Use whichever fits your setup.

---

## Option 1 — Run from source (this repository)

This is the recommended path and works on Windows, macOS, and Linux.

```bash
# Clone and enter the repository
git clone https://github.com/soumenbera89/CellPolariS.git
cd CellPolariS

# Create the environment (one-time) and activate it
conda env create -f environment.yml
conda activate cellpolaris

# Launch
python cellpolaris_gui.py
```

If you prefer pip, see the Installation section of the [README](README.md) for the virtual-environment instructions.

---

## Option 2 — Run the packaged Windows bundle

If you received a self-contained Windows build, no Python, conda, or pip installation is required.

1. **Unzip** the folder somewhere convenient, for example `C:\Users\<you>\Desktop\CellPolariS_v0.1_win64\`. Extract it fully; do not run the `.exe` from inside a zip viewer.
2. Open the `CellPolariS\` subfolder.
3. Double-click `CellPolariS.exe`.

The first launch may take 15 to 30 seconds while Windows verifies the bundle. Later launches are near-instant.

A packaged bundle looks like this:

```
CellPolariS_v0.1_win64/
├── CellPolariS/          ← the application (do not move files inside this folder)
│   ├── CellPolariS.exe   ← launch this
│   └── _internal/        ← Qt, numpy, scipy, etc.
├── sample_data/          ← example TIFFs to verify the install
├── QUICKSTART.md         ← this file
└── KNOWN_ISSUES.md
```

> [!NOTE]
> Some packaged builds are "lite" builds. A lite build includes everything needed for polarity, morphology, clustering, and density analysis, and it can run classical or threshold-based segmentation and load externally generated masks (from ImageJ, the Cellpose CLI, and so on). It does not include the deep-learning segmentation backends (Cellpose, StarDist, PyTorch). To generate masks from raw images with those models, either run from source with `requirements-ml.txt` installed, or ask the maintainer for the full bundle.

---

## Verifying your install

1. Launch CellPolariS.
2. In the **File Organization** panel, point the input directory at a folder of TIFFs (or at `sample_data\` if you have the packaged bundle).
3. Open each panel tab in turn: Segmentation, Morphology, Polarity, Visualize, and Clustering. They should all load without an error.

If every panel opens, your install is healthy.

---

## ⚠️ Check your segmentation before running anything downstream

This is the single most important habit in CellPolariS. **Every later stage (Morphology, Polarity, Visualization, Clustering) is built on the segmentation masks.** If the masks are wrong, the polarity scores and clusters will be wrong too, no matter how good the rest of your settings are. Bad segmentation is the most common cause of confusing or incorrect results.

Always verify segmentation first:

1. On the **Segmentation** panel, choose your method and fill in the channel names.
2. Click **🔬 Test Segmentation**. This segments about five images in a few seconds without touching your output folder or the rest of the pipeline.
3. Look closely at the overlays on the right:
   - Does each outline follow the true edge of one cell?
   - Is every cell you care about detected, with no real cells missed?
   - Are there false detections (debris, background, or noise picked up as cells)?
   - Are neighbouring cells separated, rather than merged into one blob?
   - Are single cells split into several pieces?
4. If anything looks wrong, adjust a parameter (for example the threshold, diameter, or model) and click **Test Segmentation** again. Repeat until the outlines are clean.
5. Only when you are satisfied with the test result should you click **▶ Run Segmentation** to process the full dataset.
6. After the full run, use the cell-verification grid to inspect the result and remove any remaining bad cells with a single click before you continue.

> [!IMPORTANT]
> Do not move on to Morphology or Polarity until the segmentation looks correct. A few minutes of checking here saves you from re-running the whole pipeline later. If your downstream numbers ever look strange, the first thing to re-check is always the segmentation.

Once the masks look right, continue through Morphology, Polarity, Visualization, and Clustering in order.

---

## If something goes wrong

1. Close the application completely.
2. Re-launch it.
3. If one panel keeps failing, capture:
   - the exact error message (a screenshot is fine),
   - which panel you were on,
   - what you clicked just before the error.
4. Open an issue on GitHub with those details, or contact the maintainer. If you are on Windows, include your version (Settings → System → About).

---

## Antivirus warnings (packaged Windows build)

Windows Defender or SmartScreen may flag the executable on first run because the bundle is unsigned. This is normal for research builds. Click **More info → Run anyway**. The bundle contains no network code, and no data leaves your machine.

---

## Installing from a network drive (Z:, mapped drives, OneDrive)

On Windows, real-time virus scanning of zipped files stored on a network share (a mapped Z: drive, a OneDrive folder, or a lab fileserver) can take several minutes. Sometimes it takes long enough that the unzip appears to hang. This is Windows/Defender behaviour, not a CellPolariS problem.

The workaround: copy the zip file to your local Desktop or Documents folder first, then extract it there. Extraction finishes in seconds instead of minutes. You can move the extracted folder back to the network share afterwards if you need to share it with collaborators, since only the zipped file triggers the slow scan.

---

## Where your results go

CellPolariS writes its outputs and session files into the input directory you select, not into the program folder. If you used a packaged build, you can delete the `CellPolariS_v0.1_win64\` folder and your analysis results will remain wherever you pointed the input and output paths.

---

Questions or bugs? Open an issue on GitHub or contact the maintainer.
