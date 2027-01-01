"""CellPolariS: Cell Polarity at Scale.

Quantify cell polarity from fluorescence microscopy images of fixed and living cells.

Three ways to use it
--------------------
* Desktop application:  ``cellpolaris``  (or ``python -m cellpolaris``)
* napari plugin:        ``Plugins > CellPolariS``
* Python:               ``cellpolaris.measure_polarity(image, labels)``

``import cellpolaris`` is light and does not load Qt. The measuring functions are
loaded on first use.
"""
from ._version import __version__

_API = ("measure_polarity", "measure_cell", "reference_values", "polarity_vectors", "angle_profile_columns")
_SYNTHETIC = ("synthetic_cells", "write_demo_dataset")
__all__ = ["__version__", "launch", *_API, *_SYNTHETIC]


def launch(argv=None):
    """Open the CellPolariS desktop application (blocks until the window is closed)."""
    from .app.cellpolaris_gui import main

    return main()


def __getattr__(name):
    if name in _API:
        from . import api

        return getattr(api, name)
    if name in _SYNTHETIC:
        from . import synthetic

        return getattr(synthetic, name)
    raise AttributeError(f"module 'cellpolaris' has no attribute {name!r}")


def __dir__():
    return sorted(__all__)
