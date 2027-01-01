"""Use CellPolariS in napari from a script.

    python examples/napari_script.py
"""
import napari

import cellpolaris

marker, nuclei, labels, _ = cellpolaris.synthetic_cells(seed=3)
table = cellpolaris.measure_polarity(marker, labels)

viewer = napari.Viewer()
viewer.add_image(marker, name="marker", colormap="magenta")
viewer.add_labels(labels, name="cells", opacity=0.3)
viewer.add_vectors(cellpolaris.polarity_vectors(table), name="polarity", edge_width=2, vector_style="arrow", edge_color="yellow")
viewer.window.add_plugin_dock_widget("cellpolaris", "Polarity")  # the interactive panel
napari.run()
