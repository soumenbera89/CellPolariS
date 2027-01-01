"""The napari plugin. Uses napari's viewer model, so no OpenGL window is needed."""
import numpy as np
import pytest

napari = pytest.importorskip("napari")


@pytest.fixture
def viewer():
    from napari.components import ViewerModel

    return ViewerModel()


@pytest.fixture
def widget(viewer, qtbot):
    from cellpolaris._napari import PolarityWidget, sample_cells

    for data, kwargs, kind in sample_cells():
        getattr(viewer, f"add_{kind}")(data, **kwargs)
    w = PolarityWidget(viewer)
    qtbot.addWidget(w)
    return w


def test_manifest_is_valid_and_found():
    import npe2

    from cellpolaris import __file__ as init

    manifest = npe2.PluginManifest.from_file(init.replace("__init__.py", "napari.yaml"))
    assert manifest.name == "cellpolaris"
    assert [w.display_name for w in manifest.contributions.widgets] == ["Polarity"]
    assert [s.key for s in manifest.contributions.sample_data] == ["polarized_cells"]
    for command in manifest.contributions.commands:  # every python_name can be imported
        module, _, attr = command.python_name.partition(":")
        assert hasattr(__import__(module, fromlist=[attr]), attr)


def test_measure_adds_arrows_features_and_table(widget, viewer, tmp_path):
    assert widget.image_box.currentText() == "marker" and widget.labels_box.currentText() == "cells"
    table = widget.measure(blocking=True)
    n = int(viewer.layers["cells"].data.max())
    assert len(table) == n and widget.view.rowCount() == n
    arrows = viewer.layers["polarity of marker"]
    assert arrows.data.shape == (n, 2, 2)
    assert "R1_NORMALISED_percent" in viewer.layers["cells"].features.columns
    assert "cells measured" in widget.status.text() and "R1 NORMALISED" in widget.status.text()
    path = widget.save_table(str(tmp_path / "polarity.csv"))
    assert path and (tmp_path / "polarity.csv").read_text().startswith("label,")
    widget.measure(blocking=True)  # a second run replaces the arrows, it does not add a second layer
    assert [layer.name for layer in viewer.layers].count("polarity of marker") == 1


def test_arrows_point_to_the_pole(widget, viewer):
    from cellpolaris.synthetic import synthetic_cells

    _, _, _, truth = synthetic_cells(seed=7)
    table = widget.measure(blocking=True).set_index("label")
    arrows = viewer.layers["polarity of marker"].data
    for lab, polarized, pole in zip(truth["label"], truth["polarized"], truth["pole_angle_deg"], strict=True):
        if polarized:
            i = list(table.index).index(lab)
            dy, dx = arrows[i, 1]
            angle = np.degrees(np.arctan2(dy, dx)) % 360
            assert abs((angle - pole + 180) % 360 - 180) < 15
            np.testing.assert_allclose(arrows[i, 0], [table.loc[lab, "centroid_y"], table.loc[lab, "centroid_x"]])


def test_stack_uses_the_plane_that_is_shown(viewer, qtbot):
    from cellpolaris._napari import PolarityWidget
    from cellpolaris.synthetic import synthetic_cells

    a, _, la, _ = synthetic_cells(n_cells=6, shape=(200, 200), seed=1)
    b, _, lb, _ = synthetic_cells(n_cells=10, shape=(200, 200), seed=2)
    viewer.add_image(np.stack([a, b]), name="marker")
    viewer.add_labels(np.stack([la, lb]), name="cells")
    w = PolarityWidget(viewer)
    qtbot.addWidget(w)
    viewer.dims.set_current_step(0, 1)
    table = w.measure(blocking=True)
    assert len(table) == lb.max()
    assert viewer.layers["polarity of marker"].data.shape == (lb.max(), 2, 3)
    assert set(viewer.layers["polarity of marker"].data[:, 0, 0]) == {1.0}


def test_clear_messages_instead_of_errors(viewer, qtbot):
    from cellpolaris._napari import PolarityWidget

    w = PolarityWidget(viewer)
    qtbot.addWidget(w)
    assert w.measure(blocking=True) is None and "needed" in w.status.text()
    viewer.add_image(np.ones((50, 50)), name="marker")
    viewer.add_labels(np.zeros((50, 50), int), name="cells")
    assert w.measure(blocking=True) is None and "empty" in w.status.text()
    viewer.add_labels(np.ones((40, 40), int), name="small")
    w.labels_box.setCurrentText("small")
    assert w.measure(blocking=True) is None and "different sizes" in w.status.text()


def test_desktop_application_opens_from_napari(widget, qtbot):
    window = widget.open_desktop_app()
    qtbot.addWidget(window)
    assert window.isVisible() and "CellPolariS" in window.windowTitle()
