"""The command line: check, demo and measure work without a window."""
import numpy as np
import pandas as pd
import tifffile

from cellpolaris.__main__ import main


def test_check_passes(capsys):
    assert main(["check"]) == 0
    out = capsys.readouterr().out
    assert "self-test" in out and "CellPolariS is ready" in out


def test_demo_dataset(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "demo")]) == 0
    files = sorted(p.name for p in (tmp_path / "demo").glob("*.tif"))
    assert len(files) == 8 and files[0] == "DEMO01_1A_control_P001_Z000_C1.tif"
    assert tifffile.imread(tmp_path / "demo" / files[1]).shape == (512, 512)


def test_measure_command(tmp_path, cells, capsys):
    marker, labels, _, _ = cells
    tifffile.imwrite(tmp_path / "marker.tif", marker)
    tifffile.imwrite(tmp_path / "labels.tif", labels.astype(np.uint16))
    args = ["measure", str(tmp_path / "marker.tif"), str(tmp_path / "labels.tif"), "-o", str(tmp_path / "t.csv"), "--profiles", str(tmp_path / "p.csv")]
    assert main(args) == 0
    table = pd.read_csv(tmp_path / "t.csv")
    assert len(table) == labels.max() and {"R1_NORMALISED_percent", "R1_RAW_percent", "direction_deg", "status"} <= set(table.columns)
    assert pd.read_csv(tmp_path / "p.csv", index_col=0).shape == (labels.max(), 60)
