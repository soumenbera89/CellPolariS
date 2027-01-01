# Contributing to CellPolariS

Bug reports, feature requests, documentation fixes and code are all welcome.

## Reporting bugs

Please open an issue with the **Bug report** template and include:

- the exact error message (a screenshot is fine);
- which tab you were on and what you clicked just before the error;
- the output of `cellpolaris check` (it lists your system and all versions).

## Requesting features

Open an issue with the **Feature request** template. Describe the scientific question
you want to answer, not only the change in the interface.

## Development setup

```bash
git clone https://github.com/soumenbera89/CellPolariS.git
cd CellPolariS
conda create -n cellpolaris-dev python=3.12 -y
conda activate cellpolaris-dev
pip install -e ".[dev]"
pytest                 # all tests, no display needed
ruff check .           # style of the new code
```

## Where things are

| Folder | Content |
|---|---|
| `src/cellpolaris/app/` | The desktop application. One `*_panel.py` per tab; panels talk to each other only through `pipeline_context.py`. |
| `src/cellpolaris/api.py` | The Python functions. They call the calculation of the application and contain no second copy of it. |
| `src/cellpolaris/_napari.py`, `napari.yaml` | The napari plugin. |
| `src/cellpolaris/synthetic.py` | Synthetic cells for demos and tests. |
| `tests/` | Tests. `tests/data/reference_v0_1_4.csv` holds reference values of the validated calculation. |
| `docs/`, `examples/` | Documentation and examples. |

## Rules for pull requests

1. One logical change per pull request, from a branch of `main`.
2. **The calculation must not change silently.** If a score changes for the same input,
   say so in the pull request and in `CHANGELOG.md`, and explain why.
3. Never rename a column of an output table; add a new one. Never drop cells from a
   table; add a column that marks them.
4. No real or unpublished images in the repository. Use `cellpolaris.synthetic_cells`.
5. Update the user guide and `CHANGELOG.md` when behaviour or outputs change.
6. All tests pass on Windows, macOS and Linux (the checks of the pull request show this).

## Code of conduct

Be respectful and constructive. CellPolariS should be a welcoming project for
biologists and developers alike.
