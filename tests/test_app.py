"""The desktop application: every module loads, the window opens, and the polarity worker writes its tables."""
import importlib

import numpy as np
import pandas as pd
import pytest
import tifffile

PANELS = ("file_organization_panel", "segmentation_panel", "morphology_panel", "polarity_panel", "density_panel", "clustering_panel")
MODULES = PANELS + ("about_dialog", "cell_deletion", "cellpolaris_design", "cellpolaris_gui", "cellpolaris_runtime", "cellpolaris_theme",
                    "error_dialog", "eta_progress", "field_validator", "help_system", "layout_schema", "mode_bridge",
                    "morphological_pole_order", "panel_status_card", "path_open_helper", "pipeline_context", "recent_analyses")


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name):
    importlib.import_module(f"cellpolaris.app.{name}")


def test_window_opens_with_all_pages(qtbot):
    from cellpolaris import __version__
    from cellpolaris.app import cellpolaris_gui as gui

    window = gui.MainWindow()
    qtbot.addWidget(window)
    window.show()
    assert gui.APP_VERSION == __version__
    assert window.stack.count() == len(gui.PAGE_DEFINITIONS)
    for index, page in enumerate(gui.PAGE_DEFINITIONS):
        window._switch_page(index)
        qtbot.wait(10)
        assert window.stack.currentIndex() == index
        if page.module_stem:  # a page that failed to load is replaced by an error page
            assert window.panel_availability[page.key], f"{page.title}: {window.panel_errors[page.key]}"


def test_user_guide_and_template_are_installed():
    from pathlib import Path

    from cellpolaris.app import cellpolaris_gui as gui
    from cellpolaris.app import layout_schema

    base = Path(gui.__file__).parent
    assert (base / "CELLPOLARIS_USER_GUIDE.md").read_text(encoding="utf-8").startswith("# CellPolariS")
    assert layout_schema.validate_layout_csv(base / "templates" / "cellpolaris_layout_template.csv").ok


def test_fixed_cell_worker_writes_tables(tmp_path, cells, qapp):
    """One TIFF per cell in, three CSV tables out; they agree with cellpolaris.measure_polarity."""
    from scipy import ndimage as ndi

    from cellpolaris import measure_polarity
    from cellpolaris.app.polarity_panel import FixedCellWorker

    marker, labels, _, _ = cells
    src, out = tmp_path / "cells", tmp_path / "out"
    src.mkdir()
    for lab, sl in enumerate(ndi.find_objects(labels), 1):
        r0, r1 = max(0, sl[0].start - 15), min(labels.shape[0], sl[0].stop + 15)
        c0, c1 = max(0, sl[1].start - 15), min(labels.shape[1], sl[1].stop + 15)
        tifffile.imwrite(src / f"field_C{lab:04d}.tif", np.where(labels[r0:r1, c0:c1] == lab, marker[r0:r1, c0:c1], 0))
    done = []
    worker = FixedCellWorker({"in_folder": str(src), "out_folder": str(out), "angle_bin": 6.0, "norm_mode": "with", "norm_method": "intensity_range", "channels": []})
    worker.finished.connect(lambda ok, message: done.append((ok, message)))
    worker.run()
    assert done and done[-1][0], done
    first = pd.read_csv(out / "Polarity_Summary_1st_Normalization.csv")
    norm = pd.read_csv(out / "Polarity_Summary_normalized.csv")
    assert (out / "Angle_vs_Avg_Intensity.csv").exists()
    for col in ("R_1st_norm", "R_1st_norm_percent", "T_angle", "Polarity_Score", "Polarity_Score_percent", "Is_Reference"):
        assert col in first.columns
    refs = first[first["Is_Reference"]]
    assert set(refs["File_Name"]) == {"REFERENCE_m1", "REFERENCE_m2"}
    assert refs.set_index("File_Name").loc["REFERENCE_m1", "R_1st_norm_percent"] == pytest.approx(100.0)
    table = measure_polarity(marker, labels)
    cells_first = first[~first["Is_Reference"]].sort_values("File_Name")
    cells_norm = norm[~norm["File_Name"].str.startswith("REFERENCE")].sort_values("File_Name")
    np.testing.assert_allclose(cells_first["R_1st_norm_percent"], table["R1_RAW_percent"], atol=1e-4)
    np.testing.assert_allclose(cells_norm["R1_percent"], table["R1_NORMALISED_percent"], atol=1e-4)
    np.testing.assert_allclose(cells_first["T_angle"], table["T1_angle_deg"], atol=1e-3)


def test_layout_schema_self_test():
    import runpy

    runpy.run_module("cellpolaris.app.layout_schema", run_name="__main__")
