# Packaging a standalone build (optional)

For collaborators who cannot install Python, CellPolariS can be frozen into a
self-contained application with [PyInstaller](https://pyinstaller.org/). This
is **optional** — the recommended path for most users is the conda or pip
install in the main [README](../README.md).

## Windows

A spec file and helper scripts are included:

```powershell
conda activate cellpolaris
pip install pyinstaller
.\build.bat        # or: .\rebuild.ps1
```

The build appears in `dist\CellPolariS\CellPolariS.exe`. A fresh build that
bundles the deep-learning backends can take 20–40 minutes. See
[`QUICKSTART.md`](../QUICKSTART.md) for end-user run notes (antivirus prompts,
network-drive extraction, etc.).

## macOS / Linux

The bundled `cellpolaris.spec` targets Windows. To build on macOS or Linux,
run PyInstaller directly against the entry point:

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name CellPolariS cellpolaris_gui.py
```

You will need to add the same hidden imports and data files the Windows spec
collects (scipy, skimage, matplotlib backends, openpyxl, imagecodecs, and any
ML backends). Adapt `cellpolaris.spec` as a reference.

## Notes

- The packaged build contains no network code; no data leaves the machine.
- Outputs are written to the input/output directories the user selects, never
  into the program folder — the build directory can be deleted without losing
  results.
