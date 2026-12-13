"""Supplementary analyses for the RL evaluation (headroom, reward-cap sensitivity, signal-to-noise).

usage: rl_extra.py TRAIN_RESULTS_DIR TEST_RESULTS_DIR OUT_DIR
Writes OUT_DIR/{headroom_by_level.csv, extra_summary.json}.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

import rl


def headroom(train_root):
    """Violation share and throughput per (load level, fixed B) on the training fixed-B runs."""
    rows = []
    for r in rl.runs(train_root, "fixed_"):
        e = rl.eval_seconds(rl.load_run(os.path.join(train_root, r)))
        e["B"] = int(r.split("_B")[1])
        rows.append(e)
    t = pd.concat(rows, ignore_index=True)
    lvl = t.groupby(["active", "B"]).agg(viol=("viol", "mean"), tput=("completed", "mean"),
                                         p99=("p99_ms", "median"), n=("viol", "size")).reset_index()
    best_fixed = t.groupby("B").viol.mean()
    # per-level oracle: the fixed B with the fewest violations at each level (ties: throughput)
    orc = (lvl.sort_values(["viol", "tput"], ascending=[True, False]).groupby("active").head(1))
    w = t.groupby("active").size()
    oracle_viol = float((orc.set_index("active").viol * w).sum() / w.sum())
    return lvl, {"best_fixed_viol": float(best_fixed.min()), "best_fixed_B": int(best_fixed.idxmin()),
                 "oracle_viol": oracle_viol,
                 "oracle_B_by_level": {int(a): int(b) for a, b in zip(orc.active, orc.B)}}


def cap_sensitivity(train_root, test_root):
    """How many greedy decisions change when the penalty cap of the reward is removed."""
    def table(cap):
        rl.PEN_CAP = cap
        allm = [rl.load_run(os.path.join(train_root, r))
                for r in rl.runs(train_root, "rl_") + rl.runs(train_root, "fixed_")]
        tr = pd.concat([rl.transitions(m) for m in allm], ignore_index=True)
        return rl.batch_q(tr), tr
    q1, _ = table(2.0)
    q2, tr2 = table(float("inf"))
    states = sorted(set(q1) & set(q2))
    out = {"states_differing": float(np.mean([rl.greedy(q1, s) != rl.greedy(q2, s) for s in states]))}
    if test_root != "-":
        t = pd.concat([rl.load_run(os.path.join(test_root, r)) for r in rl.runs(test_root, "test_qgreedy")])
        out["test_decisions_differing"] = float(np.mean([rl.greedy(q1, s) != rl.greedy(q2, s)
                                                         for s in t.state.dropna().astype(str)]))
    # signal-to-noise of the action in the high-load region (leader p99 > 50 ms, queue >= 64)
    p = tr2.s.str.split("|", expand=True).astype(int)
    h = tr2[(p[2] == 2) & (p[0] >= 6)]
    g = h.groupby("a").r.agg(["mean", "std", "size"])
    out["highload_reward_by_action_uncapped"] = {int(a): {k: float(v) for k, v in row.items()}
                                                 for a, row in g.iterrows()}
    rl.PEN_CAP = 2.0
    return out


def coverage(train_root):
    tr = pd.read_csv(os.path.join(os.path.dirname(rl.__file__), "results", "rl", "transitions.csv"),
                     dtype={"s": str})
    per_state = tr.groupby("s").size()
    return {"median_visits_per_seen_state": float(per_state.median()),
            "states_seen_lt5": int((per_state < 5).sum())}


if __name__ == "__main__":
    train_root, test_root, out = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    lvl, hr = headroom(train_root)
    lvl.to_csv(os.path.join(out, "headroom_by_level.csv"), index=False)
    summ = {"headroom": hr, "cap_sensitivity": cap_sensitivity(train_root, test_root),
            "coverage": coverage(train_root)}
    json.dump(summ, open(os.path.join(out, "extra_summary.json"), "w"), indent=2)
    print(json.dumps(summ, indent=1))
    print(lvl.pivot(index="active", columns="B", values="viol").round(2).to_string())
    print(lvl.pivot(index="active", columns="B", values="tput").round(0).to_string())
