"""Figures for the reinforcement-learning part (static PNG, light background).

usage: plots_rl.py TRAIN_RESULTS_DIR TEST_RESULTS_DIR [OUT_FIG_DIR]
Reads results/rl/*.csv written by rl.py, plus the raw runs for the time series.
"""
import json
import os
import sys

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import rl  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results", "rl")
INK, INK2, GRID = "#191919", "#666666", "#d9d9d9"
# fixed colour per policy (categorical slots in fixed order)
POL = {"qv2": ("#9b59b6", "Q-learning v2 (smoothed)"), "qgreedy": ("#257de0", "Q-learning (greedy)"), "aimd": ("#f47230", "AIMD"),
       "fixedB": ("#00b894", "Best fixed $B$"), "fixed1": ("#9c9c9c", "$B=1$"),
       "fixed1024": ("#191919", "$B=1024$")}
plt.rcParams.update({"font.size": 8, "axes.edgecolor": INK2, "axes.labelcolor": INK,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False,
                     "axes.spines.right": False, "legend.frameon": False})


def pol_key(p):
    return "fixedB" if p.startswith("fixed") and p not in ("fixed1", "fixed1024") else p


def learning_curve(out):
    c = pd.read_csv(os.path.join(RES, "learning_curve.csv"))
    fig, ax = plt.subplots(1, 2, figsize=(3.5, 1.8))
    x = np.arange(1, len(c) + 1)
    ax[0].plot(x, c.reward, "-o", color="#257de0", ms=3.5, lw=1.4)
    ax[0].set_ylabel("mean reward"); ax[0].set_xlabel("training run")
    ax[1].plot(x, c.viol * 100, "-o", color="#f47230", ms=3.5, lw=1.4)
    ax[1].set_ylabel("seconds over 50 ms (%)"); ax[1].set_xlabel("training run")
    for a in ax:
        a.grid(color=GRID, lw=0.6); a.set_xticks(x)
    fig.tight_layout(); fig.savefig(out, dpi=250, bbox_inches="tight"); plt.close(fig)


def timeseries(test_root, rep, out, prefix="test_", pols=("qgreedy", "aimd", "fixedB", "fixed1024")):
    runs = {pol_key(r[len(prefix):].rsplit("_r", 1)[0]): r for r in rl.runs(test_root, prefix)
            if r.endswith(f"_r{rep}")}
    fig, ax = plt.subplots(3, 1, figsize=(7.0, 3.9), sharex=True)
    for p in pols:
        if p not in runs:
            continue
        m = rl.load_run(os.path.join(test_root, runs[p]))
        m = m[m.active > 0]
        color, lab = POL[p]
        if p == pols[0]:
            ax[0].step(m.t, m.active, where="post", color=INK2, lw=1.2)
        ax[1].step(m.t, m.next_batch, where="post", color=color, lw=1.3, label=lab)
        y = m.p99_ms.where(m.completed > 0)
        ax[2].plot(m.t, y, color=color, lw=1.1, label=lab)
    ax[0].set_yscale("log", base=2); ax[0].set_ylabel("workers $W$")
    ax[1].set_yscale("log", base=2); ax[1].set_ylabel("batch $B$")
    ax[2].set_yscale("log"); ax[2].set_ylabel("client p99 (ms)")
    ax[2].axhline(50, color="#ec4647", lw=0.9, ls="--"); ax[2].text(1, 55, "50 ms target", fontsize=6.5, color=INK2)
    ax[2].set_xlabel("time (s)")
    for a in ax:
        a.grid(color=GRID, lw=0.6)
    ax[1].legend(ncol=4, fontsize=7, loc="upper left", bbox_to_anchor=(0, 1.35))
    fig.tight_layout(); fig.savefig(out, dpi=250); plt.close(fig)


def by_level(out):
    lvl = pd.read_csv(os.path.join(RES, "test_by_level.csv"))
    lvl["key"] = lvl.policy.map(pol_key)
    order = ["qgreedy", "aimd", "fixedB", "fixed1", "fixed1024"]
    levels = sorted(lvl.active.unique())
    fig, ax = plt.subplots(1, 2, figsize=(7.0, 2.1))
    w = 0.8 / len(order)
    for i, p in enumerate(order):
        d = lvl[lvl.key == p].set_index("active").reindex(levels)
        if d.viol.isna().all():
            continue
        color, lab = POL[p]
        xs = np.arange(len(levels)) + (i - len(order) / 2 + 0.5) * w
        ax[0].bar(xs, d.viol * 100, w * 0.92, color=color, label=lab)
        ax[1].bar(xs, d.tput, w * 0.92, color=color)
    for a in ax:
        a.set_xticks(np.arange(len(levels))); a.set_xticklabels([int(v) for v in levels], fontsize=6.5)
        a.set_xlabel("workers $W$ (held-out pattern)"); a.grid(axis="y", color=GRID, lw=0.6)
    ax[0].set_ylabel("seconds over 50 ms (%)"); ax[1].set_ylabel("throughput (writes/s)")
    h, l = ax[0].get_legend_handles_labels()
    fig.legend(h, l, ncol=5, fontsize=6.8, loc="upper center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.9)); fig.savefig(out, dpi=250); plt.close(fig)


def policy_map(out):
    q = json.load(open(os.path.join(RES, "qtable.json")))
    tr = pd.read_csv(os.path.join(RES, "transitions.csv"), dtype={"s": str})
    visits = tr.groupby("s").size()
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.2), sharey=True)
    cmap = matplotlib.colors.ListedColormap(["#ec4647", "#d9d9d9", "#257de0"])
    for pb, (ax, name) in enumerate(zip(axes, ["leader p99 < 25 ms", "25-50 ms", "> 50 ms"])):
        z = np.full((10, 11), np.nan)
        for qb in range(10):
            for lb in range(11):
                s = f"{qb}|{lb}|{pb}"
                if s in q:
                    z[qb, lb] = rl.greedy(q, s)
                    ax.text(lb, qb, str(int(visits.get(s, 0))), ha="center", va="center", fontsize=4.5,
                            color="white" if z[qb, lb] != 0 else INK)
        ax.imshow(z, cmap=cmap, vmin=-1, vmax=1, origin="lower", aspect="auto")
        ax.set_title(name, fontsize=8)
        ax.set_xlabel(r"$\log_2 B$")
    axes[0].set_ylabel("queue bin ($\\log_2$ length)")
    handles = [matplotlib.patches.Patch(color=c, label=l) for c, l in
               zip(["#ec4647", "#d9d9d9", "#257de0"], ["halve", "keep", "double"])]
    fig.legend(handles=handles, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.08), fontsize=7)
    fig.tight_layout(); fig.savefig(out, dpi=250, bbox_inches="tight"); plt.close(fig)


def headroom(out):
    """Training fixed-B runs: violation share and throughput per (load level, B)."""
    lvl = pd.read_csv(os.path.join(RES, "headroom_by_level.csv"))
    fig, ax = plt.subplots(1, 2, figsize=(7.0, 2.3))
    for a, col, title, fmt, cmap, vmax in [
            (ax[0], "viol", "seconds over 50 ms (%)", "{:.0f}", "Reds", 100),
            (ax[1], "tput", "throughput (writes/s)", "{:.0f}", "Blues", None)]:
        z = lvl.pivot(index="B", columns="active", values=col)
        v = z.values * (100 if col == "viol" else 1)
        a.imshow(v, cmap=cmap, aspect="auto", origin="lower", vmin=0, vmax=vmax)
        for i in range(v.shape[0]):
            for j in range(v.shape[1]):
                a.text(j, i, fmt.format(v[i, j]), ha="center", va="center", fontsize=5.2,
                       color="white" if v[i, j] > 0.6 * (vmax or np.nanmax(v)) else INK)
        a.set_xticks(range(len(z.columns))); a.set_xticklabels([int(c) for c in z.columns])
        a.set_yticks(range(len(z.index))); a.set_yticklabels([int(i) for i in z.index])
        a.set_xlabel("workers $W$"); a.set_ylabel("fixed batch size $B$"); a.set_title(title, fontsize=8)
        a.spines[:].set_visible(False); a.tick_params(axis="x", labelsize=5.8)
    fig.tight_layout(); fig.savefig(out, dpi=250, bbox_inches="tight"); plt.close(fig)


if __name__ == "__main__":
    train_root, test_root = sys.argv[1], sys.argv[2]
    figs = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "figs")
    os.makedirs(figs, exist_ok=True)
    learning_curve(os.path.join(figs, "rl_learning_curve.png"))
    policy_map(os.path.join(figs, "rl_policy_map.png"))
    if os.path.exists(os.path.join(RES, "headroom_by_level.csv")):
        headroom(os.path.join(figs, "rl_headroom.png"))
    if test_root != "-":
        by_level(os.path.join(figs, "rl_by_level.png"))
        timeseries(test_root, 1, os.path.join(figs, "rl_timeseries.png"))
    if len(sys.argv) > 4:
        timeseries(sys.argv[4], 1, os.path.join(figs, "rl_ramp_timeseries.png"), prefix="ramp_",
                   pols=("qv2", "qgreedy", "fixedB", "aimd"))
