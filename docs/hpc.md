# Clusters and computers without a display

## Measuring without a window

`cellpolaris check` and `cellpolaris measure` need no display:

```bash
cellpolaris measure marker.tif labels.tif -o polarity.csv
```

In a batch job, set `QT_QPA_PLATFORM=offscreen` so that Qt does not look for a screen.
A Slurm example is in [`examples/slurm_cellpolaris.sh`](../examples/slurm_cellpolaris.sh).

## The desktop application on a cluster

The application is a window, so it needs a display that is forwarded to you:

- a remote desktop of the cluster (Open OnDemand, VNC, NoMachine), or
- X11 forwarding: connect with `ssh -X` (or `ssh -Y`), then start an interactive job.

```bash
salloc --cpus-per-task=8 --mem=32G --time=04:00:00      # add --gres=gpu:1 for Cellpose
conda activate cellpolaris
cellpolaris
```

CellPolariS does not use the network and writes only into the folders that you choose, so it
can run on nodes without internet access.
