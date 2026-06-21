# CellPolariS — Quick Start

Thank you for testing **CellPolariS v0.1.4**. This bundle is fully self-contained — no Python, conda, or pip installation is required.

## How to run it (Windows)

1. **Unzip** this folder somewhere convenient, e.g. `C:\Users\<you>\Desktop\CellPolariS_v0.1_win64\`.
   Make sure you fully extract it — do **not** run the `.exe` directly from inside a zip viewer.
2. Open the `CellPolariS\` subfolder.
3. **Double-click `CellPolariS.exe`.**

The first launch may take 15–30 seconds while Windows verifies the bundle. Subsequent launches are near-instant.

## What's included

```
CellPolariS_v0.1_win64/
├── CellPolariS/          ← the application (do not move files inside this folder)
│   ├── CellPolariS.exe   ← launch this
│   └── _internal/        ← Qt, numpy, scipy, etc.
├── sample_data/          ← example TIFFs to verify the install
├── QUICKSTART.md         ← this file
└── KNOWN_ISSUES.md
```

## Verifying your install

1. Launch `CellPolariS.exe`.
2. In the **File Organization** panel, point the input directory at `sample_data\`.
3. Open each panel tab (Segmentation, Polarity, Morphology, Clustering, Density). All should load without errors.

If every panel opens, your install is healthy.

## What this build can and cannot do

This is the **lite build** — it includes everything needed for polarity, morphology, clustering, and density analysis on pre-segmented masks.

It does **not** include the deep-learning segmentation backends (Cellpose, StarDist, PyTorch). If you need to generate masks from raw images using those models, ask the maintainer for the **conda-pack full bundle** instead.

You can still use the Segmentation panel with classical/threshold-based methods, and you can load externally-generated masks (from ImageJ, Cellpose CLI, etc.) directly.

## If something goes wrong

1. Close the app completely.
2. Re-launch `CellPolariS.exe`.
3. If a specific panel keeps failing, please capture:
   - The exact error message (screenshot is fine)
   - Which panel you were on
   - What you clicked just before the error
4. Send those to the maintainer along with your Windows version (Settings → System → About).

## Antivirus warnings

Windows Defender or SmartScreen may flag the executable on first run because the bundle is unsigned. This is normal for internal research builds. Click **More info → Run anyway**. The bundle contains no network code and no data leaves your machine.

## Installing from a network drive (Z:, mapped drives, OneDrive)

On Windows, real-time virus scanning of zipped files that live on a
network share (mapped Z:, OneDrive folder, lab fileserver) can take
many minutes — sometimes long enough that the unzip appears to hang.
This is a Windows / Defender behaviour, not a CellPolariS issue.

**Workaround:** copy `CellPolaris_v0.1.4.zip` to your local Desktop
or Documents folder first, then extract it there.  Extraction will
complete in seconds instead of minutes.  You can move the extracted
folder back to the network share afterwards if you need to share it
with collaborators — only the *zipped* file triggers the slow scan.

## Files your runs will create

CellPolariS writes outputs and session files into the input directory you select — **not** into the program folder. You can safely delete the `CellPolariS_v0.1_win64\` folder and your analysis results will remain wherever you pointed the input/output paths.

---

Questions or bugs → contact the maintainer.
