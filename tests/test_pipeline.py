"""The desktop pipeline from raw images to polarity tables, without clicking: the workers of
the Segment, Morphology and Polarity tabs run one after the other on the synthetic demo experiment."""
import pandas as pd

from cellpolaris.synthetic import write_demo_dataset


def _run(worker):
    done, log = [], []
    worker.finished.connect(lambda *a: done.append(a))
    worker.log.connect(lambda message, *_: log.append(message))
    worker.run()
    assert done and done[-1][0], (done, log[-8:])
    return done[-1]


def test_segment_morphology_polarity(tmp_path, qapp):
    from cellpolaris.app import morphology_panel, polarity_panel, segmentation_panel

    raw, seg, morph, pol = (tmp_path / name for name in ("raw", "segmentation", "morphology", "polarity"))
    assert len(write_demo_dataset(raw)) == 8

    # Segment tab: the default settings of the panel, classical Otsu threshold, channel 2 = marker
    panel = segmentation_panel.SegmentationPanel()
    params = panel._build_params()
    params.update(method=panel._cmb_cl_method.itemText(0), seg_folder=str(raw), out_folder=str(seg), ch_pattern=r"_C(\d+)\.(tif|tiff)$",
                  channel_map={"1": "DAPI", "2": "Marker"}, channel_order=["DAPI", "Marker"], seg_channel="Marker", nuc_channel="DAPI")
    assert "4 succeeded, 0 failed" in _run(segmentation_panel.SegWorker(params))[1]
    features = pd.read_csv(seg / "cell_features.csv")
    cells = sorted((seg / "cells" / "Marker").glob("*.tiff"))
    assert len(cells) == len(features) > 60
    assert len(list((seg / "masks").glob("*_fullmask.tiff"))) == 4

    # Morphology tab: every cell onto a circle
    assert f"{len(cells)} transformed, 0 skipped, 0 failed" in _run(morphology_panel.MorphWorker({"in_folder": str(seg / "cells" / "Marker"), "out_folder": str(morph)}))[1]
    assert len(list(morph.glob("*_circular.tif"))) == len(cells)

    # Polarity tab
    _run(polarity_panel.FixedCellWorker({"in_folder": str(morph), "out_folder": str(pol), "angle_bin": 6.0, "norm_mode": "with", "norm_method": "intensity_range", "channels": []}))
    table = pd.read_csv(pol / "Polarity_Summary_normalized.csv")
    table = table[~table["File_Name"].str.startswith("REFERENCE")]
    assert len(table) == len(cells)
    treated = table[table["File_Name"].str.contains("treated")]["R1_percent"]
    control = table[table["File_Name"].str.contains("control")]["R1_percent"]
    assert treated.median() > 2 * control.median()  # 80 % against 20 % polarised cells in the demo
