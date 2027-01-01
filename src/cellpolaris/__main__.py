"""Command line of CellPolariS.

    cellpolaris                     open the desktop application
    cellpolaris napari              open napari with the CellPolariS panel and sample cells
    cellpolaris check               test the installation (no window is opened)
    cellpolaris demo FOLDER         write a small synthetic experiment to try the application
    cellpolaris measure IMAGE LABELS -o TABLE.csv
                                    measure polarity without a window (scripts, clusters)
"""
from __future__ import annotations

import argparse
import sys


def _parser() -> argparse.ArgumentParser:
    from . import __version__

    p = argparse.ArgumentParser(prog="cellpolaris", description="CellPolariS: Cell Polarity at Scale.")
    p.add_argument("--version", action="version", version=f"CellPolariS {__version__}")
    sub = p.add_subparsers(dest="command", metavar="command")
    sub.add_parser("app", help="open the desktop application (default)")
    sub.add_parser("napari", help="open napari with the CellPolariS panel and sample cells")
    sub.add_parser("check", help="test the installation; no window is opened")
    d = sub.add_parser("demo", help="write a small synthetic experiment")
    d.add_argument("folder", help="folder for the demo images (is created)")
    m = sub.add_parser("measure", help="measure polarity of all labelled cells, without a window")
    m.add_argument("image", help="2-D TIFF of the fluorescence channel")
    m.add_argument("labels", help="2-D TIFF label image, 0 = background")
    m.add_argument("-o", "--output", required=True, help="CSV file for the table")
    m.add_argument("--profiles", help="optional CSV file for the angle profiles")
    m.add_argument("--angle-bin", type=float, default=6.0, help="sector width in degrees (default 6)")
    m.add_argument("--norm-method", default="intensity_range", choices=["intensity_range", "percentile", "z_score"])
    m.add_argument("--shape-correction", action="store_true", help="map every cell onto a circle first (slower)")
    m.add_argument("--pad", type=int, default=15, help="margin around each cell in pixels (default 15)")
    return p


def _app() -> int:
    from . import _stdio_guard  # noqa: F401  (windowed start on Windows has no console)
    from .app.cellpolaris_gui import main as gui_main

    gui_main()
    return 0


def _napari() -> int:
    try:
        import napari
    except ImportError:
        print('napari is not installed. Install it with:  pip install "cellpolaris[napari]"', file=sys.stderr)
        return 1
    viewer = napari.Viewer(title="CellPolariS in napari")
    viewer.open_sample("cellpolaris", "polarized_cells")
    viewer.window.add_plugin_dock_widget("cellpolaris", "Polarity")
    napari.run()
    return 0


def _check() -> int:
    """Versions, the numeric self-test and the application modules. Returns 0 if all is well."""
    import importlib
    import platform

    from . import __version__

    print(f"CellPolariS {__version__}  |  Python {platform.python_version()}  |  {platform.system()} {platform.machine()}")
    failed = 0
    for name in ("numpy", "scipy", "pandas", "skimage", "tifffile", "cv2", "matplotlib", "PyQt6.QtCore", "napari", "cellpose", "stardist", "torch"):
        optional = name in ("napari", "cellpose", "stardist", "torch")
        try:
            mod = importlib.import_module(name)
            version = getattr(mod, "__version__", None) or getattr(mod, "PYQT_VERSION_STR", "")
            print(f"  ok        {name:<14} {version}")
        except Exception as exc:  # noqa: BLE001
            print(f"  {'optional ' if optional else 'MISSING  '} {name:<14} {'not installed' if optional else exc}")
            failed += not optional
    if failed:
        print("\nSome required packages are missing. Install CellPolariS again:  pip install --upgrade cellpolaris")
        return 1
    try:
        import numpy as np

        from .api import measure_polarity, reference_values
        from .synthetic import synthetic_cells

        marker, _, labels, truth = synthetic_cells(seed=1)
        table = measure_polarity(marker, labels)
        pol = np.array(truth["polarized"])
        score = table["R1_NORMALISED_percent"].to_numpy()
        diff = np.abs((table["direction_deg"].to_numpy()[pol] - np.array(truth["pole_angle_deg"])[pol] + 180) % 360 - 180)
        ref = reference_values()
        ok = len(table) == len(pol) and score[pol].min() > score[~pol].max() and diff.max() < 15 and ref["V1_ref"] > 0
        print(f"  {'ok       ' if ok else 'FAILED   '} self-test: {len(table)} synthetic cells, polarised {score[pol].mean():.1f} %, "
              f"not polarised {score[~pol].mean():.1f} % (R1 NORMALISED), largest direction error {diff.max():.1f} degrees")
        failed += not ok
        for stem in ("cellpolaris_gui", "file_organization_panel", "segmentation_panel", "morphology_panel", "polarity_panel", "density_panel", "clustering_panel"):
            importlib.import_module(f"cellpolaris.app.{stem}")
        print("  ok        all application panels can be loaded")
    except Exception as exc:  # noqa: BLE001
        print(f"  FAILED    {type(exc).__name__}: {exc}")
        failed += 1
    print("\nCellPolariS is ready. Start it with:  cellpolaris" if not failed else "\nThe check failed. Please open an issue and paste this output.")
    return 1 if failed else 0


def _measure(a) -> int:
    import tifffile

    from .api import measure_polarity

    image, labels = tifffile.imread(a.image), tifffile.imread(a.labels)
    out = measure_polarity(image, labels, angle_bin=a.angle_bin, norm_method=a.norm_method,
                           shape_correction=a.shape_correction, pad=a.pad, return_profiles=bool(a.profiles))
    table = out[0] if a.profiles else out
    table.to_csv(a.output, index=False)
    if a.profiles:
        out[1].to_csv(a.profiles)
    print(f"{len(table)} cells written to {a.output}")
    return 0


def main(argv=None) -> int:
    a = _parser().parse_args(argv)
    if a.command in (None, "app"):
        return _app()
    if a.command == "napari":
        return _napari()
    if a.command == "check":
        return _check()
    if a.command == "demo":
        from .synthetic import write_demo_dataset

        files = write_demo_dataset(a.folder)
        print(f"{len(files)} synthetic images written to {a.folder}\nOpen CellPolariS, choose this folder in Setup, and follow the tabs.")
        return 0
    return _measure(a)


if __name__ == "__main__":
    sys.exit(main())
