# CellPolariS in napari

The plugin measures the polarity of every labelled cell of an image and shows it on the image.

## Start

```bash
cellpolaris napari
```

opens napari with the panel and a synthetic sample. Or, in a napari that is already open:

1. `File > Open Sample > CellPolariS > Polarised cells (synthetic)` (or open your own image).
2. `Plugins > CellPolariS > Polarity`.

## Measure

1. **Image (marker):** the layer with the fluorescent marker.
2. **Cells (labels):** a Labels layer in which every cell has its own number. It can come
   from any segmentation plugin (for example Cellpose or StarDist for napari), from a label
   image that you open, or from painting with napari's brush.
3. Press **Measure polarity**.

You get:

- a Vectors layer `polarity of <image>`: one arrow per cell. The arrow points to where the
  signal is. Its length and colour show R1 NORMALISED;
- the scores as features of the Labels layer: move the mouse over a cell and read them in
  the status bar;
- a table. A click on a row moves the view to this cell. **Save table** writes all columns as CSV.

![CellPolariS in napari](images/napari_plugin.png)

## Options

| Option | Meaning |
|---|---|
| Angle sector | Width of one sector around the cell. 6° (60 sectors) is the value of the desktop application. |
| Correct cell shape | Maps every cell onto a circle before measuring, as the Morphology tab of the desktop application does. It removes the effect of the cell shape on the score and is slower. The arrows are always drawn with the direction measured in the original cell. |
| Open desktop application | Opens the full CellPolariS window for the complete workflow. |

## Good to know

- Cells are measured in 2-D. For a stack or a movie, the plane that is shown is measured.
- No cell is dropped. A cell without signal keeps its row in the table with the note `no signal`.
- The shape correction is not exactly repeatable: measuring the same cell twice can give a
  slightly different score (see the changelog).
- The plugin needs napari with PyQt6. The installation in [installation.md](installation.md) takes care of this.
- The columns of the table are explained in [python_api.md](python_api.md).
