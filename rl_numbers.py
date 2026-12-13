"""Numbers quoted in the paper's evaluation (prints LaTeX table rows and key statistics).

usage: rl_numbers.py TEST_RESULTS_DIR [RL_RESULTS_DIR]
"""
import os
import sys

import numpy as np
import pandas as pd

import rl

NAMES = [("qgreedy", "Q-learning (greedy)"), ("fixed256", "Baseline 1: fixed $B=256$"),
         ("aimd", "Baseline 2: AIMD"), ("fixed1", "$B=1$"), ("fixed1024", "$B=1024$")]

if __name__ == "__main__":
    root = sys.argv[1]
    res = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "rl")
    s = pd.read_csv(os.path.join(res, "test_summary.csv")).set_index("policy")
    pr = pd.read_csv(os.path.join(res, "test_per_run.csv"))
    print("% table rows: policy & viol (mean +- sd) & tput & reward & mean B")
    for k, name in NAMES:
        if k not in s.index:
            continue
        r = s.loc[k]; b = pr[pr.policy == k].mean_B.mean()
        sd = lambda v: f"{v:.1f}" if not np.isnan(v) else "--"
        print(f"{name} & {100*r.viol_mean:.1f} $\\pm$ {sd(100*r.viol_sd)} & {r.tput_mean:,.0f} $\\pm$ {sd(r.tput_sd)}"
              f" & ${r.reward_mean:+.3f}$ & {b:.0f} \\\\".replace(",", "{,}"))
    print(pr.pivot(index="rep", columns="policy", values="viol").round(3))
    print(pr.pivot(index="rep", columns="policy", values="tput").round(0))
    print("leader changes per run:", pr.leader_changes.tolist(), "evaluated seconds:", pr.n.unique().tolist())
    # leader-side vs client-side p99 on all test seconds with completions
    t = pd.read_csv(os.path.join(res, "test_seconds.csv"))
    t = t[(t.completed > 0) & t.lead_p99_ms.notna()]
    agree = ((t.lead_p99_ms > 50) == (t.p99_ms > 50)).mean()
    ratio = (t.p99_ms / t.lead_p99_ms).median()
    cc = np.corrcoef(np.log(t.p99_ms), np.log(t.lead_p99_ms.clip(lower=0.01)))[0, 1]
    print(f"leader-vs-client p99: violation agreement {agree:.3f}, median ratio client/leader {ratio:.2f}, log corr {cc:.3f}")
    # paired comparison per level: qgreedy vs fixed256
    lv = pd.read_csv(os.path.join(res, "test_by_level.csv"))
    for col in ["viol", "tput", "B"]:
        print(col); print(lv.pivot(index="active", columns="policy", values=col).round(2).to_string())
    lo = t[t.active <= 24].groupby("policy").completed.mean(); hi = t[t.active >= 96].groupby("policy").completed.mean()
    print("tput W<=24:", lo.round(0).to_dict()); print("tput W>=96:", hi.round(0).to_dict())
    v = pd.read_csv(os.path.join(res, "test_seconds.csv"))
    print("viol W<=24:", v[v.active <= 24].groupby("policy").viol.mean().round(3).to_dict())
    print("viol W>=96:", v[v.active >= 96].groupby("policy").viol.mean().round(3).to_dict())
    print("viol W=48:", v[v.active == 48].groupby("policy").viol.mean().round(3).to_dict())
