"""Slide-sized versions of the RL figures (large type for a 1920x1080 video deck).

usage: slides_figs.py OUT_DIR
Reads results/rl/*.csv, results/rl/qtable.json and the raw runs in data/t34-test and data/t34-ramp.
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
BG = os.environ.get("SLIDE_BG", "#FBFBF8")
INK, INK2, GRID = "#14213D", "#4A5568", "#D9DDE3"
POL = {"qv2": ("#7B4FD0", "Q-learning v2 (smoothed)"), "qgreedy": ("#257DE0", "Q-learning"),
       "aimd": ("#F47230", "AIMD"), "fixedB": ("#0F9D7A", "Best fixed B = 256"),
       "fixed1": ("#9AA3AE", "B = 1"), "fixed1024": ("#14213D", "B = 1024")}
plt.rcParams.update({"font.size": 13, "axes.titlesize": 13, "axes.labelsize": 13,
                     "xtick.labelsize": 12, "ytick.labelsize": 12, "legend.fontsize": 12,
                     "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
                     "legend.frameon": False, "figure.facecolor": BG, "axes.facecolor": BG,
                     "savefig.facecolor": BG, "font.family": "DejaVu Sans"})


def pol_key(p):
    return "fixedB" if p.startswith("fixed") and p not in ("fixed1", "fixed1024") else p


def by_level(out):
    lvl = pd.read_csv(os.path.join(RES, "test_by_level.csv"))
    lvl["key"] = lvl.policy.map(pol_key)
    order = ["qgreedy", "fixedB", "aimd", "fixed1"]
    levels = sorted(lvl.active.unique())
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.3))
    w = 0.8 / len(order)
    for i, p in enumerate(order):
        d = lvl[lvl.key == p].set_index("active").reindex(levels)
        color, lab = POL[p]
        xs = np.arange(len(levels)) + (i - len(order) / 2 + 0.5) * w
        ax[0].bar(xs, d.viol * 100, w * 0.92, color=color, label=lab)
        ax[1].bar(xs, d.tput, w * 0.92, color=color)
    for a in ax:
        a.set_xticks(np.arange(len(levels))); a.set_xticklabels([int(v) for v in levels])
        a.set_xlabel("clients W (held-out levels)"); a.grid(axis="y", color=GRID, lw=0.8)
        a.set_axisbelow(True)
    ax[0].set_ylabel("seconds over 50 ms (%)"); ax[1].set_ylabel("throughput (writes/s)")
    h, l = ax[0].get_legend_handles_labels()
    fig.legend(h, l, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.02))
    fig.tight_layout(rect=(0, 0, 1, 0.9)); fig.savefig(out, dpi=200); plt.close(fig)


def timeseries(root, prefix, rep, pols, out, notes=(), labels=None):
    runs = {pol_key(r[len(prefix):].rsplit("_r", 1)[0]): r for r in rl.runs(root, prefix)
            if r.endswith(f"_r{rep}")}
    fig, ax = plt.subplots(3, 1, figsize=(11, 5.3), sharex=True,
                           gridspec_kw={"height_ratios": [0.7, 1, 1.2]})
    for p in pols:
        m = rl.load_run(os.path.join(root, runs[p]))
        m = m[m.active > 0]
        color, lab = POL[p]
        lab = (labels or {}).get(p, lab)
        if p == pols[0]:
            ax[0].step(m.t, m.active, where="post", color=INK2, lw=1.8)
        ax[1].step(m.t, m.next_batch, where="post", color=color, lw=2.0, label=lab)
        ax[2].plot(m.t, m.p99_ms.where(m.completed > 0), color=color, lw=1.8)
    ax[0].set_yscale("log", base=2); ax[0].set_ylabel("clients W")
    ax[1].set_yscale("log", base=2); ax[1].set_ylabel("batch B")
    ax[2].set_yscale("log"); ax[2].set_ylabel("client p99 (ms)")
    ax[2].axhline(50, color="#D64545", lw=1.4, ls="--")
    ax[2].text(0.5, 56, "50 ms target", color="#D64545", fontsize=12)
    ax[2].set_xlabel("time (s)")
    for a in ax:
        a.grid(color=GRID, lw=0.8)
    for (i, x, y, s) in notes:
        ax[i].annotate(s, xy=(x, y), fontsize=12, color=INK, fontweight="bold",
                       bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=INK2, lw=0.8))
    ax[2].set_ylim(bottom=2)
    h, l = ax[1].get_legend_handles_labels()
    fig.legend(h, l, ncol=len(pols), loc="upper center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.93)); fig.subplots_adjust(hspace=0.25)
    fig.savefig(out, dpi=200); plt.close(fig)


def headroom(out):
    lvl = pd.read_csv(os.path.join(RES, "headroom_by_level.csv"))
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for a, col, title, cmap, vmax in [(ax[0], "viol", "seconds over 50 ms (%)", "Reds", 100),
                                      (ax[1], "tput", "throughput (writes/s)", "Blues", None)]:
        z = lvl.pivot(index="B", columns="active", values=col)
        v = z.values * (100 if col == "viol" else 1)
        vm = vmax or np.nanmax(v)
        a.imshow(v, cmap=cmap, aspect="auto", origin="lower", vmin=0, vmax=vm)
        for i in range(v.shape[0]):
            for j in range(v.shape[1]):
                txt = f"{v[i, j]:.0f}" if col == "viol" else f"{v[i, j] / 1000:.1f}k"
                a.text(j, i, txt, ha="center", va="center", fontsize=9.5,
                       color="white" if v[i, j] > 0.6 * vm else INK)
        a.set_xticks(range(len(z.columns))); a.set_xticklabels([int(c) for c in z.columns], fontsize=10.5)
        a.set_yticks(range(len(z.index))); a.set_yticklabels([int(i) for i in z.index])
        a.set_xlabel("clients W"); a.set_ylabel("fixed batch size B"); a.set_title(title)
        a.spines[:].set_visible(False)
    fig.tight_layout(); fig.savefig(out, dpi=200); plt.close(fig)


def policy_map(out):
    q = json.load(open(os.path.join(RES, "qtable.json")))
    tr = pd.read_csv(os.path.join(RES, "transitions.csv"), dtype={"s": str})
    visits = tr.groupby("s").size()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True)
    cmap = matplotlib.colors.ListedColormap(["#D64545", "#C9CED6", "#257DE0"])
    for ax, pb, name in [(axes[0], 0, "leader p99 < 25 ms (light load)"),
                         (axes[1], 2, "leader p99 > 50 ms (overload)")]:
        z = np.full((10, 11), np.nan)
        for qb in range(10):
            for lb in range(11):
                s = f"{qb}|{lb}|{pb}"
                if s in q:
                    z[qb, lb] = rl.greedy(q, s)
        ax.imshow(z, cmap=cmap, vmin=-1, vmax=1, origin="lower", aspect="auto")
        ax.set_title(name); ax.set_xlabel("log2 B")
        ax.set_xticks(range(0, 11, 2))
        if pb == 2:
            for (qb, lb) in [(9, 2), (9, 3)]:
                ax.add_patch(matplotlib.patches.Rectangle((lb - 0.5, qb - 0.5), 1, 1, fill=False,
                                                          ec=INK, lw=3))
                ax.text(lb, qb, str(int(visits.get(f"{qb}|{lb}|{pb}", 0))), ha="center",
                        va="center", color="white", fontsize=11, fontweight="bold")
            ax.annotate("trap: B=4 says double,\nB=8 says halve", xy=(3.5, 9), xytext=(5.2, 7.3),
                        fontsize=12, color=INK, fontweight="bold",
                        arrowprops=dict(arrowstyle="->", color=INK, lw=1.5),
                        bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=INK2, lw=0.8))
    axes[0].set_ylabel("queue length bin (log2)")
    handles = [matplotlib.patches.Patch(color=c, label=l) for c, l in
               zip(["#D64545", "#C9CED6", "#257DE0"], ["halve", "keep", "double"])]
    fig.legend(handles=handles, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.02))
    fig.tight_layout(rect=(0, 0, 1, 0.9)); fig.savefig(out, dpi=200); plt.close(fig)


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    by_level(os.path.join(out, "s_by_level.png"))
    timeseries(os.path.join(HERE, "data", "t34-test"), "test_", 1, ("qgreedy", "fixedB", "aimd"),
               os.path.join(out, "s_errors.png"),
               notes=[(2, 27, 2.6, "B=1 at light load: p99 5 ms"),
                      (1, 63, 40, "Q-learning: 4 <-> 8 every second"),
                      (1, 63, 1.25, "AIMD falls to B=1")])
    headroom(os.path.join(out, "s_headroom.png"))
    policy_map(os.path.join(out, "s_policy_map.png"))
    timeseries(os.path.join(HERE, "data", "t34-ramp"), "ramp_", 1, ("qv2", "qgreedy", "fixedB", "aimd"),
               os.path.join(out, "s_ramp.png"),
               notes=[(1, 86, 2.6, "v2: up to B=1024, then back down")],
               labels={"qgreedy": "Q-learning v1"})
