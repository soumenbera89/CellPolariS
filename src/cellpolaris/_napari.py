"""CellPolariS inside napari: measure the polarity of labelled cells.

``Plugins > CellPolariS > Polarity`` adds a panel. Choose the image layer of your
marker and a Labels layer (from any segmentation plugin, or painted by hand), press
*Measure polarity*, and you get

* a Vectors layer with one arrow per cell (direction and strength of the polarity),
* the scores as ``features`` of the Labels layer (shown in the status bar on hover),
* a table that can be saved as CSV.

The calculation is the one of the CellPolariS desktop application.
"""
from __future__ import annotations

import numpy as np
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

__all__ = ["PolarityWidget", "sample_cells"]

_TABLE = (("label", "Cell", "{:d}"), ("R1_NORMALISED_percent", "R1 NORMALISED\n(%)", "{:.1f}"),
          ("R1_RAW_percent", "R1 RAW\n(%)", "{:.2f}"), ("direction_deg", "Direction\n(°)", "{:.0f}"))


def sample_cells():
    """Synthetic field of cells, half of them with one bright pole (no real data)."""
    from .synthetic import synthetic_cells

    marker, nuclei, labels, _ = synthetic_cells(seed=7)
    return [
        (nuclei, {"name": "nuclei", "colormap": "bop blue", "blending": "additive"}, "image"),
        (marker, {"name": "marker", "colormap": "magenta", "blending": "additive"}, "image"),
        (labels, {"name": "cells", "opacity": 0.35}, "labels"),
    ]


def _qt_is_pyqt6() -> bool:
    import qtpy

    return qtpy.API_NAME == "PyQt6"


class PolarityWidget(QWidget):
    """Dock widget: polarity of every labelled cell of the selected image."""

    def __init__(self, napari_viewer, parent=None):
        super().__init__(parent)
        self.viewer = napari_viewer
        self.table = None  # pandas.DataFrame of the last measurement
        self._app_window = None
        self._worker = None

        self.image_box, self.labels_box = QComboBox(), QComboBox()
        self.angle_bin = QDoubleSpinBox()
        self.angle_bin.setRange(1.0, 90.0)
        self.angle_bin.setValue(6.0)
        self.angle_bin.setSuffix(" °")
        self.angle_bin.setToolTip("Width of one angle sector. 6° gives 60 sectors around the cell.")
        self.shape_box = QCheckBox("Correct cell shape (map each cell onto a circle; slower)")
        self.shape_box.setToolTip("The morphology step of the desktop application. Removes the effect of the cell shape on the score.")
        self.run_button = QPushButton("Measure polarity")
        self.save_button = QPushButton("Save table…")
        self.save_button.setEnabled(False)
        self.app_button = QPushButton("Open desktop application")
        self.app_button.setToolTip("The full CellPolariS workflow: files, segmentation, shape correction, polarity, plots, clustering.")
        self.status = QLabel("Choose an image and a Labels layer.")
        self.status.setWordWrap(True)
        self.view = QTableWidget(0, len(_TABLE))
        self.view.setHorizontalHeaderLabels([t[1] for t in _TABLE])
        self.view.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.view.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.view.setSortingEnabled(True)
        self.view.verticalHeader().setVisible(False)
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.view.horizontalHeader().setStretchLastSection(True)
        self.setMinimumWidth(430)
        self.view.itemSelectionChanged.connect(self._go_to_selected_cell)

        form = QFormLayout()
        form.addRow("Image (marker)", self.image_box)
        form.addRow("Cells (labels)", self.labels_box)
        form.addRow("Angle sector", self.angle_bin)
        buttons = QHBoxLayout()
        buttons.addWidget(self.run_button)
        buttons.addWidget(self.save_button)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.shape_box)
        layout.addLayout(buttons)
        layout.addWidget(self.status)
        layout.addWidget(self.view, 1)
        note = QLabel("R1 NORMALISED: is the signal one-sided? R1 RAW: how strong is it? 100 % = one half of the cell bright, the other dark.")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(self.app_button)

        self.run_button.clicked.connect(lambda: self.measure())
        self.save_button.clicked.connect(lambda: self.save_table())
        self.app_button.clicked.connect(lambda: self.open_desktop_app())
        for event in (self.viewer.layers.events.inserted, self.viewer.layers.events.removed):
            event.connect(self._refresh_layers)
        self._refresh_layers()
        if not _qt_is_pyqt6():
            import qtpy

            self.run_button.setEnabled(False)
            self.app_button.setEnabled(False)
            self.status.setText(
                f"napari is running on {qtpy.API_NAME}, but CellPolariS needs PyQt6. Install napari with PyQt6 "
                '(pip install "napari[pyqt6]"), set the environment variable QT_API=pyqt6 and start napari again.'
            )

    # ------------------------------------------------------------------ layers
    def _refresh_layers(self, event=None):
        from napari.layers import Image, Labels

        for box, kind in ((self.image_box, Image), (self.labels_box, Labels)):
            current = box.currentText()
            box.blockSignals(True)
            box.clear()
            names = [layer.name for layer in self.viewer.layers if type(layer) is kind]
            box.addItems(names)
            if current in names:
                box.setCurrentText(current)
            elif kind is Image and "marker" in names:
                box.setCurrentText("marker")
            box.blockSignals(False)

    def _plane(self, layer) -> np.ndarray:
        """The 2-D plane of a layer that is shown now (CellPolariS measures 2-D cells)."""
        data = np.asarray(layer.data)
        if getattr(layer, "rgb", False):
            raise ValueError("RGB images cannot be measured. Use a single-channel image.")
        if data.ndim > 2:
            step = tuple(self.viewer.dims.current_step)[-data.ndim:][:-2]
            data = data[tuple(min(int(s), n - 1) for s, n in zip(step, data.shape, strict=False))]
        return data

    # ----------------------------------------------------------------- measure
    def measure(self, blocking: bool = False):
        """Measure all cells. ``blocking=True`` waits for the result (used by scripts and tests)."""
        try:
            if not self.image_box.currentText() or not self.labels_box.currentText():
                raise ValueError("An image layer and a Labels layer are needed. Try File > Open Sample > CellPolariS.")
            image_layer = self.viewer.layers[self.image_box.currentText()]
            labels_layer = self.viewer.layers[self.labels_box.currentText()]
            image, labels = self._plane(image_layer), self._plane(labels_layer)
            if image.shape != labels.shape:
                raise ValueError(f"Image {image.shape} and labels {labels.shape} have different sizes.")
            if int(labels.max()) == 0:
                raise ValueError("The Labels layer is empty. Segment or paint the cells first.")
        except (ValueError, KeyError) as exc:
            self.status.setText(str(exc))
            return None
        kwargs = {"angle_bin": self.angle_bin.value(), "shape_correction": self.shape_box.isChecked()}
        if blocking:
            from .api import measure_polarity

            self._show(measure_polarity(image, labels, **kwargs), image_layer, labels_layer)
            return self.table
        from napari.qt.threading import thread_worker

        @thread_worker
        def work():
            from .api import measure_polarity

            return measure_polarity(image, labels, **kwargs)

        self.run_button.setEnabled(False)
        self.status.setText("Measuring…")
        self._worker = work()
        self._worker.returned.connect(lambda table: self._show(table, image_layer, labels_layer))
        self._worker.errored.connect(lambda exc: self.status.setText(f"Could not measure: {exc}"))
        self._worker.finished.connect(lambda: self.run_button.setEnabled(True))
        self._worker.start()
        return None

    def _show(self, table, image_layer, labels_layer):
        from .api import polarity_vectors

        self.table = table
        ok = table[table["status"] == "ok"]
        # scores on the Labels layer: shown in the status bar when the mouse is over a cell
        features = table.drop(columns=["status"]).rename(columns={"label": "index"})
        try:
            labels_layer.features = features
        except Exception:  # noqa: BLE001  (older napari versions)
            pass
        name = f"polarity of {image_layer.name}"
        if name in self.viewer.layers:
            self.viewer.layers.remove(name)
        offset = np.zeros(image_layer.ndim)
        vectors = polarity_vectors(table)
        if image_layer.ndim > 2:  # put the arrows on the plane that was measured
            lead = np.array(tuple(self.viewer.dims.current_step)[-image_layer.ndim:][:-2], float)
            full = np.zeros((len(vectors), 2, image_layer.ndim))
            full[:, 0, :-2], full[:, :, -2:] = lead, vectors
            vectors = full
        if len(vectors):
            self.viewer.add_vectors(
                vectors, name=name, edge_width=2, length=1, vector_style="arrow",
                features={"R1_NORMALISED_percent": ok["R1_NORMALISED_percent"].to_numpy(), "label": ok["label"].to_numpy()},
                edge_color="R1_NORMALISED_percent", edge_colormap="viridis",
                scale=image_layer.scale, translate=image_layer.translate + offset,
            )
        self.view.setSortingEnabled(False)
        self.view.setRowCount(len(table))
        for r, (_, row) in enumerate(table.iterrows()):
            for c, (key, _, fmt) in enumerate(_TABLE):
                value = row[key]
                item = QTableWidgetItem()
                if key == "label":
                    item.setData(Qt.ItemDataRole.DisplayRole, int(value))
                elif np.isfinite(value):
                    item.setData(Qt.ItemDataRole.DisplayRole, float(fmt.format(value)))
                else:
                    item.setText("no signal")
                self.view.setItem(r, c, item)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.save_button.setEnabled(True)
        text = f"{len(table)} cells measured."
        if len(ok):
            text += f" Median R1 NORMALISED {ok['R1_NORMALISED_percent'].median():.1f} %, median R1 RAW {ok['R1_RAW_percent'].median():.1f} %."
        if len(ok) < len(table):
            text += f" {len(table) - len(ok)} without signal (kept in the table)."
        self.status.setText(text)

    def _go_to_selected_cell(self):
        rows = self.view.selectionModel().selectedRows()
        if not rows or self.table is None:
            return
        item = self.view.item(rows[0].row(), 0)
        hit = self.table[self.table["label"] == int(item.data(Qt.ItemDataRole.DisplayRole))]
        if len(hit) and self.labels_box.currentText() in self.viewer.layers:
            layer = self.viewer.layers[self.labels_box.currentText()]
            layer.selected_label = int(hit["label"].iloc[0])
            yx = np.array([hit["centroid_y"].iloc[0], hit["centroid_x"].iloc[0]]) * layer.scale[-2:] + layer.translate[-2:]
            centre = list(self.viewer.camera.center)
            centre[-2:] = yx
            self.viewer.camera.center = tuple(centre)

    # -------------------------------------------------------------------- save
    def save_table(self, path: str | None = None):
        """Save the table of the last measurement as CSV."""
        if self.table is None:
            return None
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save polarity table", "cellpolaris_polarity.csv", "CSV (*.csv)")
        if path:
            self.table.to_csv(path, index=False)
            self.status.setText(f"Table saved: {path}")
        return path or None

    # ------------------------------------------------------------- desktop app
    def open_desktop_app(self):
        """Open the full CellPolariS window next to napari."""
        from .app import cellpolaris_gui as gui

        if self._app_window is None:
            self._app_window = gui.MainWindow()
            self._app_window.setStyleSheet(gui._UNIFIED_STYLESHEET or gui.APP_STYLESHEET)
        self._app_window.show()
        self._app_window.raise_()
        return self._app_window
