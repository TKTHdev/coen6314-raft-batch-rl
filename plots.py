"""Figures for the model-development report (static PNG, light background)."""
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

INK, INK2, GRID = "#191919", "#666666", "#d9d9d9"
SERIES = {"Linear": ("#257de0", "-o"), "Random forest": ("#f47230", "-s"),
          "Gaussian process": ("#00b894", "-^")}
REP = {1: ("#257de0", "o", "dev, rep 1"), 2: ("#f47230", "s", "dev, rep 2"),
       3: ("#00b894", "^", "test, rep 3")}
plt.rcParams.update({"font.size": 8.5, "axes.edgecolor": INK2, "axes.labelcolor": INK,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False,
                     "axes.spines.right": False, "legend.frameon": False})


def _style(ax):
    ax.grid(color=GRID, lw=0.6, which="major")
    ax.set_xscale("log", base=2)


def loso_curves(dev, pred, names, out):
    fig, axes = plt.subplots(2, 2, figsize=(7.0, 4.6), sharey="row")
    panels = [("W", dev.B == 1, "Workers $W$ ($B=1$)"), ("B", dev.W == 1024, "Batch size $B$ ($W=1024$)")]
    for r, (tkey, col, lab) in enumerate([("p99", "p99_ms", "p99 latency (ms)"),
                                          ("tput", "tput", "Throughput (writes/s)")]):
        for c, (var, mask, xl) in enumerate(panels):
            ax = axes[r, c]
            _style(ax)
            ax.set_yscale("log")
            d = dev[mask]
            ax.scatter(d[var], d[col], s=16, color="#9c9c9c", zorder=3,
                       label="measured (dev)" if (r, c) == (0, 0) else None)
            for name in names:
                p = pred[(pred.model == name) & (pred.target == tkey)]
                p = p[(p.B == 1) if var == "W" else (p.W == 1024)]
                p = p.groupby(var).pred.mean()
                color, fmt = SERIES[name]
                ax.plot(p.index, 10 ** p.values, fmt, color=color, lw=1.6, ms=4,
                        label=name if (r, c) == (0, 0) else None)
            if r == 1:
                ax.set_xlabel(xl)
            if c == 0:
                ax.set_ylabel(lab)
    fig.legend(loc="upper center", ncol=4, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out, dpi=220)
    plt.close(fig)


def surfaces(dev, WW, BB, surf, out):
    names = list(surf)
    fig, axes = plt.subplots(1, len(names) + 1, figsize=(7.4, 2.5), sharey=True,
                             layout="constrained")
    lo, hi = 1.0, 4.6  # log10 ms colour range shared by the three mean surfaces
    pts = dev.drop_duplicates("setting")
    for ax, name in zip(axes, names):
        z = np.clip(surf[name][0], lo, hi)
        im = ax.pcolormesh(WW, BB, z, cmap="Blues", vmin=lo, vmax=hi, shading="auto")
        cs = ax.contour(WW, BB, surf[name][0], levels=[3.0], colors=INK, linewidths=1.0)
        ax.clabel(cs, fmt={3.0: "1 s"}, fontsize=7)
        ax.scatter(np.log2(pts.W), np.log2(pts.B), s=9, color="#f47230", edgecolor="white",
                   linewidth=0.6, zorder=3)
        ax.set_title(name, fontsize=8.5, color=INK)
        ax.set_xlabel(r"$\log_2 W$")
    axes[0].set_ylabel(r"$\log_2 B$")
    cb = fig.colorbar(im, ax=axes[len(names) - 1], fraction=0.08, pad=0.03)
    cb.set_label("log$_{10}$ p99 (ms)")
    sd = surf["Gaussian process"][1]
    ax = axes[-1]
    im2 = ax.pcolormesh(WW, BB, sd, cmap="Greys", shading="auto", vmin=0)
    ax.scatter(np.log2(pts.W), np.log2(pts.B), s=9, color="#f47230", edgecolor="white",
               linewidth=0.6, zorder=3)
    ax.set_title("GP std (log$_{10}$)", fontsize=8.5, color=INK)
    ax.set_xlabel(r"$\log_2 W$")
    fig.colorbar(im2, ax=ax, fraction=0.08, pad=0.03)
    fig.savefig(out, dpi=220)
    plt.close(fig)


def bimodal(dev, test, out):
    fig, ax = plt.subplots(figsize=(4.4, 2.5))
    _style(ax)
    d = pd.concat([dev[dev.W == 1024], test[test.W == 1024]])
    for rep, (color, m, lab) in REP.items():
        s = d[d.rep == rep]
        jitter = {1: 0.93, 2: 1.0, 3: 1.07}[rep]
        ax.scatter(s.B * jitter, s.tput, s=22, marker=m, color=color, edgecolor="white",
                   linewidth=0.6, label=lab, zorder=3)
    ax.set_xlabel("Batch size $B$ ($W=1024$)")
    ax.set_ylabel("Throughput (writes/s)")
    ax.set_ylim(0, 1350)
    ax.legend(loc="lower right", fontsize=7.5)
    fig.tight_layout()
    fig.savefig(out, dpi=220)
    plt.close(fig)
