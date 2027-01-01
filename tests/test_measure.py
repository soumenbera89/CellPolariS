"""The Python interface: does it measure what it should, and does it equal the validated code?"""
import numpy as np
import pandas as pd
import pytest
from conftest import DATA, angle_diff

import cellpolaris
from cellpolaris import measure_cell, measure_polarity, polarity_vectors, reference_values


def test_import_is_light():
    import subprocess
    import sys

    code = "import sys, cellpolaris; print(any(m.startswith('PyQt6') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "False"
    assert cellpolaris.__version__


def test_same_numbers_as_original_code(cells):
    """Scores equal those of the original v0.1.4 code, calculated in its pinned environment."""
    marker, labels, _, _ = cells
    ref = pd.read_csv(DATA / "reference_v0_1_4.csv")
    table = measure_polarity(marker, labels)
    assert list(table["label"]) == list(ref["label"])
    for col in ("R1_RAW", "R1_RAW_percent", "R1_NORMALISED_percent", "R2_RAW_percent", "R2_NORMALISED_percent", "total_intensity"):
        np.testing.assert_allclose(table[col], ref[col], rtol=1e-4, err_msg=col)
    assert angle_diff(table["T1_angle_deg"], ref["T1_angle_deg"]).max() < 0.05


def test_polarised_cells_are_found(cells):
    marker, labels, polarized, pole = cells
    table = measure_polarity(marker, labels)
    score = table["R1_NORMALISED_percent"].to_numpy()
    assert len(table) == len(polarized) and (table["status"] == "ok").all()
    assert score[polarized].min() > score[~polarized].max()
    assert angle_diff(table["direction_deg"].to_numpy()[polarized], pole[polarized]).max() < 15


def test_reference_cell_is_100_percent():
    from cellpolaris.app import polarity_panel as p

    half_bright, _ = p._ref_m1()
    res = measure_cell(half_bright)
    assert res["R1_RAW_percent"] == pytest.approx(100.0)
    assert res["R1_NORMALISED_percent"] == pytest.approx(100.0)
    assert reference_values()["V1_ref"] > 0


def test_direction_follows_the_image(cells):
    """Angles: 0 = right, 90 = down. Rotating the image by 90 degrees turns every direction by 90 degrees."""
    marker, labels, polarized, _ = cells
    a = measure_polarity(marker, labels).set_index("label")
    b = measure_polarity(np.rot90(marker), np.rot90(labels)).set_index("label").loc[a.index]
    lab = a.index[polarized]
    assert angle_diff(b.loc[lab, "direction_deg"], a.loc[lab, "direction_deg"] - 90.0).max() < 8
    yy, xx = np.indices((61, 61))
    cell = ((yy - 30) ** 2 + (xx - 30) ** 2 <= 25**2) * 100.0
    for shift, expected in (((0, 12), 0.0), ((12, 0), 90.0), ((0, -12), 180.0), ((-12, 0), 270.0)):
        spot = cell + 900.0 * ((yy - 30 - shift[0]) ** 2 + (xx - 30 - shift[1]) ** 2 <= 36)
        assert angle_diff(measure_cell(spot)["direction_deg"], expected) < 3


def test_normalised_score_ignores_brightness_raw_score_follows_it(cells):
    marker, labels, _, _ = cells
    a = measure_polarity(marker, labels)
    b = measure_polarity(marker.astype(np.float64) * 3.0, labels)
    np.testing.assert_allclose(b["R1_NORMALISED_percent"], a["R1_NORMALISED_percent"], rtol=1e-3)
    np.testing.assert_allclose(b["R1_RAW_percent"], 3.0 * a["R1_RAW_percent"], rtol=1e-3)


def test_no_cell_is_dropped(cells):
    marker, labels, _, _ = cells
    dark = marker.copy()
    dark[labels == 3] = 0
    table, profiles = measure_polarity(dark, labels, return_profiles=True)
    assert len(table) == labels.max()
    row = table[table["label"] == 3].iloc[0]
    assert row["status"] == "no signal" and np.isnan(row["R1_NORMALISED_percent"]) and row["area_px"] > 0
    assert profiles.shape == (labels.max() - 1, 60)
    assert len(polarity_vectors(table)) == labels.max() - 1


def test_shape_correction_keeps_every_pixel(cells):
    """The circular transform moves pixels, it does not create or lose signal."""
    from cellpolaris.app.morphology_panel import _Transform

    marker, labels, polarized, _ = cells
    lab = int(np.flatnonzero(polarized)[0]) + 1
    ys, xs = np.nonzero(labels == lab)
    crop = np.where(labels == lab, marker, 0)[ys.min() - 5 : ys.max() + 6, xs.min() - 5 : xs.max() + 6]
    circle, mapping = _Transform.transform(crop, (crop > 0).astype(np.uint8))
    assert mapping is not None and circle.shape[0] == circle.shape[1]
    assert int(circle.sum()) == int(crop.sum()) and int((circle > 0).sum()) == int((crop > 0).sum())
    plain, corrected = measure_cell(crop), measure_cell(crop, shape_correction=True)
    assert corrected["R1_NORMALISED_percent"] > 30 and plain["R1_NORMALISED_percent"] > 30
    assert corrected["direction_deg"] == plain["direction_deg"]


def test_wrong_input_gives_a_clear_error(cells):
    marker, labels, _, _ = cells
    with pytest.raises(ValueError, match="same shape"):
        measure_polarity(marker[:100], labels)
    with pytest.raises(ValueError, match="2-D"):
        measure_polarity(np.stack([marker, marker]), np.stack([labels, labels]))
    with pytest.raises(ValueError, match="integer"):
        measure_polarity(marker, labels.astype(float))
    with pytest.raises(ValueError, match="norm_method"):
        measure_polarity(marker, labels, norm_method="nonsense")
    assert measure_cell(np.zeros((20, 20))) is None
    assert len(measure_polarity(marker, np.zeros_like(labels))) == 0
