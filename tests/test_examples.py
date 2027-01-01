"""The examples of the repository run as they are."""
import runpy
from pathlib import Path

EXAMPLES = Path(__file__).parent.parent / "examples"


def test_measure_polarity_example(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(EXAMPLES / "measure_polarity.py"), run_name="__main__")
    assert (tmp_path / "polarity.csv").exists() and (tmp_path / "polarity.png").stat().st_size > 10_000
    assert "R1_NORMALISED_percent" in capsys.readouterr().out
