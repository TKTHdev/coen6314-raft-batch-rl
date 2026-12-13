"""Reinforcement learning for runtime batch-size control: offline analysis.

  rl.py train RESULTS_DIR [OUT_DIR]   runs from `t34_run.sh train` (rl_* and fixed_*)
      -> transitions, offline (batch) Q-learning over every training transition, the Q table
         used at test time (qtable.json), Baseline 1, learning curve, coverage, policy map
  rl.py test RESULTS_DIR [OUT_DIR]    runs from `t34_run.sh test` (test_*)
      -> violations, throughput and reward per policy on the held-out load pattern

MDP (same definitions as ctl.py):
  step      1 s
  state     (queue bin, log2 B, leader p99 bin), observed at the leader
  actions   halve, keep, double B  (B in 1..1024)
  reward    replies/5000 - min(2, max(0, p99 - 50 ms)/50 ms), from the leader's window that
            follows the action
Transition t: (state at tick t-1, action at tick t-1, reward at tick t, state at tick t),
kept only if both ticks belong to the same leader, are 1 s apart, and workers were active.

Evaluation uses the client's view: a second violates the target if the client-side p99 of
the requests completing in it exceeds 50 ms, or if no request completes (a stall).
"""
import json
import os
import random
import sys

import numpy as np
import pandas as pd

TARGET_MS = 50.0
WARMUP_S = 10
ALPHA, GAMMA, SWEEPS, SEED = 0.1, 0.9, 200, 0
ACTIONS = (-1, 0, 1)


def load_run(d):
    sec = pd.read_csv(os.path.join(d, "sec.csv"))
    ctl = pd.read_csv(os.path.join(d, "ctl.csv"), dtype={"state": str})
    m = ctl.merge(sec, on="unix_s", how="left")
    t0 = sec.unix_s.min()
    m["t"] = m.unix_s - t0
    m["run"] = os.path.basename(d.rstrip("/"))
    m["active"] = m.active.fillna(0)
    m["completed"] = m.completed.fillna(0)
    return m


PEN_CAP = float(os.environ.get("PEN_CAP", "2"))   # v1: 2 (as run online); v2: inf (proposal)


def reward(replies_ps, lead_p99_ms, cap=None):
    """Reward recomputed from the logged leader observations (same formula as ctl.py)."""
    cap = PEN_CAP if cap is None else cap
    pen = np.minimum(cap, np.maximum(0.0, lead_p99_ms - TARGET_MS) / TARGET_MS)
    return replies_ps / 5000.0 - pen


def transitions(m):
    m = m.sort_values("unix_s").reset_index(drop=True)
    p, c = m.iloc[:-1].reset_index(drop=True), m.iloc[1:].reset_index(drop=True)
    ok = ((c.unix_s - p.unix_s) == 1) & (c.leader == p.leader) & p.action.notna() & \
         (p.action.astype(str) != "") & (c.active > 0) & (p.active > 0)
    r = reward(c.replies_ps.astype(float), c.lead_p99_ms.astype(float))
    return pd.DataFrame({"run": p.run[ok], "s": p.state[ok].astype(str),
                         "a": p.action[ok].astype(float).astype(int), "r": r[ok],
                         "r_logged": c.reward[ok].astype(float),
                         "s2": c.state[ok].astype(str)}).reset_index(drop=True)


def eval_seconds(m):
    """Seconds used for evaluation: after warm-up, workers active, no leader change nearby."""
    e = m[(m.t >= WARMUP_S) & (m.active > 0)].copy()
    change = e.leader.ne(e.leader.shift()) & e.leader.shift().notna()
    bad = set()
    for t in e.t[change]:
        bad.update(range(int(t), int(t) + 4))
    e = e[~e.t.isin(bad)].copy()
    e["stall"] = e.completed == 0
    e["viol"] = e.stall | (e.p99_ms > TARGET_MS)
    e["leader_changes"] = int(change.sum())
    return e


def runs(root, prefix):
    return sorted(x for x in os.listdir(root) if x.startswith(prefix) and os.path.isdir(os.path.join(root, x)))


def batch_q(tr):
    """Tabular Q-learning replayed over a fixed set of transitions (experience replay)."""
    q, rng = {}, random.Random(SEED)
    rows = list(zip(tr.s, tr.a, tr.r, tr.s2))
    for _ in range(SWEEPS):
        rng.shuffle(rows)
        for s, a, r, s2 in rows:
            v = q.setdefault(s, [0.0, 0.0, 0.0])
            nxt = max(q.get(s2, [0.0, 0.0, 0.0]))
            i = ACTIONS.index(a)
            v[i] += ALPHA * (r + GAMMA * nxt - v[i])
    return q


def kernel_fqi(tr, iters=200, decay=0.5):
    """Fitted Q iteration with a kernel averager over neighbouring states (v2 controller).

    Each iteration computes targets y = r + gamma * max_a' Q(s', a') for every transition and sets
    Q(q, b, l, a) to the weighted mean of the targets of action a in the states (q', b', l) with
    |q - q'| <= 1 and |b - b'| <= 1, weight decay**(|q - q'| + |b - b'|). Neighbouring queue and
    batch-size bins thus share evidence, so a cell seen only a few times cannot contradict its
    neighbours on noise alone. An averager is a non-expansion, so the iteration converges
    (kernel-based RL, Ormoneit and Sen 2002). Actions with no data in the neighbourhood are set just
    below the worst estimated action of that state; states with no data at all are left out (keep).
    """
    NQ, NB, NL, NA = 10, 11, 3, 3
    def idx(st):
        q, b, l = (int(x) for x in st.split("|"))
        return q, b, l
    S = np.array([idx(x) for x in tr.s]); S2 = np.array([idx(x) for x in tr.s2])
    A = np.array([ACTIONS.index(int(a)) for a in tr.a]); R = tr.r.to_numpy(float)
    cnt = np.zeros((NQ, NB, NL, NA))
    np.add.at(cnt, (S[:, 0], S[:, 1], S[:, 2], A), 1.0)
    def smooth(x):
        out = np.zeros_like(x)
        for dq in (-1, 0, 1):
            for db in (-1, 0, 1):
                w = decay ** (abs(dq) + abs(db))
                src = np.roll(np.roll(x, dq, axis=0), db, axis=1)
                # zero out wrapped-around rows/cols
                if dq == 1: src[0] = 0
                if dq == -1: src[-1] = 0
                if db == 1: src[:, 0] = 0
                if db == -1: src[:, -1] = 0
                out += w * src
        return out
    wsum = smooth(cnt)
    Q = np.zeros((NQ, NB, NL, NA))
    for _ in range(iters):
        V = Q.max(axis=3)
        y = R + GAMMA * V[S2[:, 0], S2[:, 1], S2[:, 2]]
        tsum = np.zeros_like(cnt)
        np.add.at(tsum, (S[:, 0], S[:, 1], S[:, 2], A), y)
        with np.errstate(invalid="ignore", divide="ignore"):
            Qn = np.where(wsum > 0, smooth(tsum) / wsum, np.nan)
        # untried actions: just below the worst tried action of the state; empty states: 0
        lo = np.nanmin(np.where(np.isnan(Qn), np.inf, Qn), axis=3, keepdims=True)
        Qn = np.where(np.isnan(Qn), np.where(np.isfinite(lo), lo - 1e-3, 0.0), Qn)
        Q = Qn
    out = {}
    for q in range(NQ):
        for b in range(NB):
            for l in range(NL):
                if wsum[q, b, l].sum() > 0:
                    out[f"{q}|{b}|{l}"] = [float(v) for v in Q[q, b, l]]
    return out


def smooth_stage(root, out):
    """v2 table: kernel fitted Q iteration over the same training transitions as v1."""
    os.makedirs(out, exist_ok=True)
    allm = [load_run(os.path.join(root, r)) for r in runs(root, "rl_") + runs(root, "fixed_")]
    tr = pd.concat([transitions(m) for m in allm], ignore_index=True)
    q = kernel_fqi(tr)
    json.dump(q, open(os.path.join(out, "qtable_v2.json"), "w"))
    v1 = json.load(open(os.path.join(out, "qtable.json"))) if os.path.exists(os.path.join(out, "qtable.json")) else {}
    st = sorted(set(q) & set(v1))
    print(f"v2 states: {len(q)} (v1: {len(v1)}); greedy agreement with v1 on shared states: "
          f"{np.mean([greedy(q, s) == greedy(v1, s) for s in st]):.3f}")
    lines = []
    for pb, name in enumerate(["p99 < 25 ms", "25-50 ms", "> 50 ms"]):
        lines.append(f"[{name}]  rows: queue bin 0..9, cols: log2 B 0..10")
        for qb in range(10):
            lines.append(f"  q{qb} " + "".join({-1: "-", 0: "=", 1: "+"}[greedy(q, f"{qb}|{lb}|{pb}")]
                                              if f"{qb}|{lb}|{pb}" in q else "." for lb in range(11)))
    open(os.path.join(out, "policy_map_v2.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def greedy(q, s):
    v = q.get(s)
    if v is None:
        return 0
    best = max(v)
    c = [i for i, x in enumerate(v) if x == best]
    return 0 if (len(c) > 1 and 1 in c) else ACTIONS[c[0]]


def train(root, out):
    os.makedirs(out, exist_ok=True)
    rl_runs, fx_runs = runs(root, "rl_"), runs(root, "fixed_")
    allm = {r: load_run(os.path.join(root, r)) for r in rl_runs + fx_runs}
    tr = pd.concat([transitions(m) for m in allm.values()], ignore_index=True)
    if PEN_CAP == 2.0:  # recomputed reward must equal what the controller computed online
        assert np.allclose(tr.r, tr.r_logged, atol=1e-3), (tr.r - tr.r_logged).abs().max()
    tr.to_csv(os.path.join(out, "transitions.csv"), index=False)
    print(f"reward penalty cap: {PEN_CAP}")

    # Learning curve over the online Q-learning runs
    curve = []
    for r in rl_runs:
        m, e = allm[r], eval_seconds(allm[r])
        curve.append({"run": r, "eps": float(r.split("eps")[1]), "viol": e.viol.mean(),
                      "tput": e.completed.mean(), "reward": m.reward.astype(float).mean(),
                      "explore_share": m.explore.astype(float).mean(),
                      "leader_changes": int(e.leader_changes.iloc[0]) if len(e) else 0})
    curve = pd.DataFrame(curve)
    curve.to_csv(os.path.join(out, "learning_curve.csv"), index=False)
    print(curve.round(3).to_string(index=False))

    # Baseline 1: best fixed B on the training runs (fewest violating seconds, then throughput)
    b1 = []
    for r in fx_runs:
        e = eval_seconds(allm[r])
        b1.append({"B": int(r.split("_B")[1]), "viol": e.viol.mean(), "tput": e.completed.mean(),
                   "reward": allm[r].reward.astype(float).mean(), "n": len(e)})
    b1 = pd.DataFrame(b1).sort_values(["viol", "tput"], ascending=[True, False])
    b1.to_csv(os.path.join(out, "baseline1_fixed.csv"), index=False)
    bbest = int(b1.B.iloc[0])
    print(b1.round(3).to_string(index=False)); print("BBEST", bbest)

    # Offline Q-learning over every training transition -> the table used at test time
    q = batch_q(tr)
    json.dump(q, open(os.path.join(out, "qtable.json"), "w"))
    visits = tr.groupby(["s", "a"]).size()
    cov = {"transitions": int(len(tr)), "states_seen": int(tr.s.nunique()),
           "state_action_pairs_seen": int(len(visits)),
           "pairs_seen_ge5": int((visits >= 5).sum()),
           "state_space": 10 * 11 * 3, "pairs_space": 10 * 11 * 3 * 3}
    # Online table after the last learning run, for comparison
    last = os.path.join(root, rl_runs[-1], "q_after.json") if rl_runs else None
    if last and os.path.exists(last):
        qo = json.load(open(last))
        st = sorted(set(q) & set(qo))
        cov["online_vs_offline_greedy_agreement"] = float(np.mean([greedy(q, s) == greedy(qo, s) for s in st])) if st else None
    json.dump({"bbest": bbest, **cov}, open(os.path.join(out, "train_summary.json"), "w"), indent=2)
    print(json.dumps(cov, indent=1))

    # Greedy policy map: action per (queue bin, B) for each p99 bin, '.' = state never seen
    lines = []
    for pb, name in enumerate(["p99 < 25 ms", "25-50 ms", "> 50 ms"]):
        lines.append(f"[{name}]  rows: queue bin 0..9, cols: log2 B 0..10")
        for qb in range(10):
            row = ""
            for lb in range(11):
                s = f"{qb}|{lb}|{pb}"
                row += {-1: "-", 0: "=", 1: "+"}[greedy(q, s)] if s in q else "."
            lines.append(f"  q{qb} {row}")
    open(os.path.join(out, "policy_map.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def test(root, out, prefix="test_"):
    """Per-policy evaluation of the runs named PREFIX<policy>_r<rep>; files are named PREFIX*.csv."""
    os.makedirs(out, exist_ok=True)
    rows = []
    for r in runs(root, prefix):
        m = load_run(os.path.join(root, r))
        e = eval_seconds(m)
        e["policy"] = r[len(prefix):].rsplit("_r", 1)[0]
        e["rep"] = int(r.rsplit("_r", 1)[1])
        rows.append(e)
    t = pd.concat(rows, ignore_index=True)
    t.to_csv(os.path.join(out, prefix + "seconds.csv"), index=False)
    per_run = (t.groupby(["policy", "rep"])
               .agg(viol=("viol", "mean"), tput=("completed", "mean"), stalls=("stall", "sum"),
                    reward=("reward", "mean"), mean_B=("next_batch", "mean"),
                    leader_changes=("leader_changes", "first"), n=("viol", "size")).reset_index())
    per_run.to_csv(os.path.join(out, prefix + "per_run.csv"), index=False)
    summ = per_run.groupby("policy").agg(viol_mean=("viol", "mean"), viol_sd=("viol", "std"),
                                         tput_mean=("tput", "mean"), tput_sd=("tput", "std"),
                                         reward_mean=("reward", "mean"), stalls=("stalls", "sum"),
                                         reps=("rep", "nunique")).reset_index()
    summ.to_csv(os.path.join(out, prefix + "summary.csv"), index=False)
    lvl = (t.groupby(["policy", "active"]).agg(viol=("viol", "mean"), tput=("completed", "mean"),
                                               p99=("p99_ms", "median"), B=("next_batch", "median"))
           .reset_index())
    lvl.to_csv(os.path.join(out, prefix + "by_level.csv"), index=False)
    print(summ.round(3).to_string(index=False))
    for col in ["viol", "tput", "B"]:
        print(col); print(lvl.pivot(index="active", columns="policy", values=col).round(2).to_string())


if __name__ == "__main__":
    stage, root = sys.argv[1], sys.argv[2]
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                            "results", "rl")
    {"train": train, "test": test, "smooth": smooth_stage,
     "ramp": lambda r, o: test(r, o, prefix="ramp_")}[stage](root, out)
