# Contributing to CellPolariS

Thank you for your interest in improving CellPolariS. Bug reports, feature
requests, documentation fixes, and code contributions are all welcome.

## Reporting bugs

Please open an issue using the **Bug report** template and include:

- The exact error message (a screenshot is fine).
- Which panel/tab you were on and what you clicked just before the error.
- Your operating system and version.
- Whether you installed via conda or pip, and your Python version
  (`python --version`).

## Requesting features

Open an issue using the **Feature request** template. Describe the scientific
use case — what question you're trying to answer — not only the proposed UI
change. That context helps us design the right solution.

## Development setup

```bash
git clone https://github.com/<your-org>/CellPolariS.git
cd CellPolariS
conda env create -f environment.yml
conda activate cellpolaris
python cellpolaris_gui.py
```

For headless verification (e.g. on CI or an HPC node without a display):

```bash
export QT_QPA_PLATFORM=offscreen
python -c "import cellpolaris_gui"
```

## Pull requests

1. Fork the repository and create a feature branch from `main`.
2. Keep changes focused; one logical change per pull request.
3. Preserve backward compatibility of output CSV column names — external
   analysis scripts depend on them. Add new columns rather than renaming
   existing ones (see `RELEASE_NOTES.md` for the aliasing convention).
4. Update `CELLPOLARIS_USER_GUIDE.md` and `RELEASE_NOTES.md` when behavior or
   outputs change.
5. Describe what you changed and why in the PR description.

## Coding conventions

- Target Python 3.10+.
- The GUI is PyQt6; reuse the shared theme (`cellpolaris_theme.py`) and design
  primitives (`cellpolaris_design.py`) rather than hard-coding colors or fonts.
- Each pipeline stage lives in its own `*_panel.py` and communicates only
  through `pipeline_context.py`. Avoid cross-panel imports.

## Code of conduct

Be respectful and constructive. We want CellPolariS to be a welcoming project
for biologists and developers alike.
