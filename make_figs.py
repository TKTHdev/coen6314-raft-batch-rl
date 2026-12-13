"""Figures and the off-grid probe, from data/runs.csv and results/loso_predictions.csv.

Run after experiments.py (which calls main() at the end). Re-running this alone is cheap.
"""
import os

import numpy as np
import pandas as pd

import plots
from experiments import FIG, RES, features, fit_tuned, load, surfaces

SHOWN = ["Linear", "Random forest", "Gaussian process"]
# Settings never measured: light load with large batches, and moderate load with batching.
PROBE = [(1, 1), (1, 16), (1, 1024), (16, 16), (16, 1024), (256, 64)]


def offgrid(dev):
    rows = []
    X, g = features(dev), dev.setting.values
    for name in ["Linear", "Poly ridge", "kNN", "Random forest", "Gaussian process"]:
        m, _ = fit_tuned(name, X, np.log10(dev.p99_ms.values), g)
        Xp = np.column_stack([np.log2([w for w, _ in PROBE]), np.log2([b for _, b in PROBE])])
        pr = m.predict(Xp)
        sd = m.predict(Xp, return_std=True)[1] if name == "Gaussian process" else [np.nan] * len(PROBE)
        for (w, b), p, s in zip(PROBE, pr, sd):
            rows.append({"model": name, "W": w, "B": b, "p99_ms": 10 ** p, "gp_std_log": s})
    return pd.DataFrame(rows)


def main():
    dev, test = load()
    pred = pd.read_csv(os.path.join(RES, "loso_predictions.csv"))
    plots.loso_curves(dev, pred, SHOWN, os.path.join(FIG, "loso_curves.png"))
    WW, BB, surf = surfaces(dev, SHOWN)
    plots.surfaces(dev, WW, BB, surf, os.path.join(FIG, "surfaces.png"))
    plots.bimodal(dev, test, os.path.join(FIG, "bimodal.png"))
    og = offgrid(dev)
    og.to_csv(os.path.join(RES, "offgrid_probe.csv"), index=False)
    print(og.pivot_table(index=["W", "B"], columns="model", values="p99_ms").round(1).to_string())
    print(og[og.model == "Gaussian process"][["W", "B", "gp_std_log"]].round(3).to_string())


if __name__ == "__main__":
    main()
