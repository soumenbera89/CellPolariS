# CellPolariS — Quick Start

This guide gets you from a fresh installation of CellPolariS to your first analysis.

---

## Install and start

Install CellPolariS as described in [installation.md](installation.md) (three commands, for
Windows, macOS and Linux). Then:

```bash
conda activate cellpolaris
cellpolaris check             # tests the installation, no window
cellpolaris demo my_demo      # optional: a small synthetic experiment to practise with
cellpolaris                   # opens the application
```

---

## Verifying your install

1. Launch CellPolariS.
2. In **Setup**, choose a folder of TIFFs as input (for example the folder written by `cellpolaris demo my_demo`).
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

## Where your results go

CellPolariS writes its outputs and session files into the folders you select, never into the program folder. Removing or updating CellPolariS does not touch your results.

---

Questions or bugs? Open an issue on GitHub or contact the maintainer.
