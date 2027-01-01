"""Shared test set-up: no display needed, and the user's own settings are never touched."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_API", "pyqt6")
os.environ.setdefault("MPLBACKEND", "Agg")

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="session", autouse=True)
def _private_settings(tmp_path_factory):
    """Qt settings of the application go to a temporary folder, not to the registry or the home folder."""
    from PyQt6.QtCore import QSettings

    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path_factory.mktemp("settings")))


@pytest.fixture(scope="session")
def cells():
    """One synthetic field: marker image, label image and the true pole of every cell."""
    z = np.load(DATA / "synthetic_seed0.npz")
    return z["marker"], z["labels"].astype(np.int32), z["polarized"], z["pole_angle_deg"]


def angle_diff(a, b):
    return np.abs((np.asarray(a, float) - np.asarray(b, float) + 180.0) % 360.0 - 180.0)
