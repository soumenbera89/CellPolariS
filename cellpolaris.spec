# cellpolaris.spec — FULL build  (v3: + stdio guard runtime hook)
# Includes Cellpose, StarDist, PyTorch, TensorFlow so coauthors get the
# complete experience without installing a Python environment.
# Build with: pyinstaller --clean --noconfirm cellpolaris.spec
# Or just run: build.bat / rebuild.ps1
#
# Changelog:
#   v1  initial spec (Cellpose / StarDist / Torch / TF bundled)
#   v2  imagecodecs LZW codec fix (Live-cell compressed TIFFs)
#   v3  stdio guard runtime hook — fixes
#         'NoneType' object has no attribute 'write'
#       that hit Cellpose / StarDist on coauthors' machines when the .exe
#       is launched from File Explorer (no attached console -> sys.stdout
#       defaults to None in windowed builds).

from PyInstaller.utils.hooks import (
    collect_submodules,
    collect_data_files,
    collect_dynamic_libs,
)
from pathlib import Path

ROOT = Path(SPECPATH)

# ---------------------------------------------------------------------------
# Panel modules that cellpolaris_gui.py loads dynamically.
# Copied into _internal/panels/ inside the frozen build so the patched
# _base_dir() in cellpolaris_gui.py can find them at runtime.
# ---------------------------------------------------------------------------
panels = [
    "segmentation_panel.py",
    "polarity_panel.py",
    "morphology_panel.py",
    "clustering_panel.py",
    "density_panel.py",
    "file_organization_panel.py",
    "cell_deletion.py",
    "morphological_pole_order.py",
    "pipeline_context.py",
    "panel_status_card.py",
    "eta_progress.py",
    "layout_schema.py",
    "field_validator.py",
    "error_dialog.py",
    "about_dialog.py",
    "mode_bridge.py",
    "recent_analyses.py",
    "help_system.py",
    "cellpolaris_theme.py",
    "cellpolaris_runtime.py",
    "cellpolaris_design.py",
]
panel_datas = [(str(ROOT / p), "panels") for p in panels if (ROOT / p).exists()]

# Documentation shipped alongside the .exe
doc_files = ["CELLPOLARIS_USER_GUIDE.md", "README.md", "RELEASE_NOTES.md"]
doc_datas = [(str(ROOT / f), ".") for f in doc_files if (ROOT / f).exists()]

# ---------------------------------------------------------------------------
# Runtime hooks — these run BEFORE the user script and before any
# third-party package is imported.  Order matters; stdio guard must be
# first so that subsequent imports (TF, Torch, Cellpose, StarDist, csbdeep)
# can safely call print() during their init.
# ---------------------------------------------------------------------------
runtime_hook_files = [
    str(ROOT / "pyi_rth_stdio_guard.py"),
]
# Sanity-check that the hook is actually present at build time — otherwise
# silently producing a no-op build defeats the whole point of v3.
for _h in runtime_hook_files:
    if not Path(_h).exists():
        raise FileNotFoundError(
            f"Runtime hook missing: {_h}\n"
            f"Make sure pyi_rth_stdio_guard.py is in the project root "
            f"(same folder as this .spec file)."
        )

# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------
# v2 NOTE on imagecodecs:
#   tifffile uses imagecodecs lazily — e.g. `imagecodecs.lzw_decode` is only
#   looked up the moment a LZW-compressed TIFF is opened.  PyInstaller's
#   static analysis can't see that, so imagecodecs and its many compiled
#   codec extensions (_imcd.pyd, _jpeg.pyd, _zlib.pyd, etc.) must be
#   collected explicitly here — otherwise Live-cell circular_transform
#   TIFFs (which are LZW-compressed) fail at read time with
#   "could not import name 'lzw_decode' from 'imagecodecs'".
hiddenimports = (
      collect_submodules("scipy")
    + collect_submodules("skimage")
    + collect_submodules("matplotlib.backends")
    + collect_submodules("openpyxl")             # fixes the Clustering panel
    + collect_submodules("cellpose")             # ML backend 1
    + collect_submodules("stardist")             # ML backend 2
    + collect_submodules("csbdeep")              # stardist hard dep
    + collect_submodules("imagecodecs")          # v2: TIFF compression codecs
    + collect_submodules("tifffile")             # v2: belt-and-suspenders
    + [
        "matplotlib.backends.backend_qtagg",
        "tifffile",
        "cv2",
        "PIL",
        "PIL.Image",
        "PIL.ImageQt",
        # torch / tensorflow have official hooks; just naming the top-level
        # package is enough to pull them in cleanly.
        "torch",
        "torchvision",
        "tensorflow",
        "keras",
    ]
)

# ---------------------------------------------------------------------------
# Binary (compiled) extensions that ship as separate .pyd / .dll files
# alongside their Python wrappers.  imagecodecs ships one .pyd per codec.
# ---------------------------------------------------------------------------
binaries = (
      collect_dynamic_libs("imagecodecs")        # v2: _imcd.pyd, _jpeg.pyd, …
)

# ---------------------------------------------------------------------------
# Data files — ML packages ship model templates, JSON configs, etc. that
# only get found at runtime via __file__-relative paths.
# ---------------------------------------------------------------------------
extra_datas = (
      collect_data_files("skimage")
    + collect_data_files("cellpose")
    + collect_data_files("stardist")
    + collect_data_files("csbdeep")
    + collect_data_files("imagecodecs")          # v2: codec lookup tables
)

# ---------------------------------------------------------------------------
# Excludes — only the things genuinely never used at runtime.
# ---------------------------------------------------------------------------
excludes = [
    "PyQt5", "PySide2", "PySide6",
    "tkinter",
    "IPython", "jupyter", "notebook",
    "pytest", "sphinx",
]

block_cipher = None

a = Analysis(
    ["cellpolaris_gui.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=panel_datas + doc_datas + extra_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=runtime_hook_files,            # v3: stdio guard wired here
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CellPolariS",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,           # set True when debugging missing imports
    disable_windowed_traceback=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CellPolariS",
)
