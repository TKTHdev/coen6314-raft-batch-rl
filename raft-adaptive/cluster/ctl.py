#!/usr/bin/env python3
"""Batch-size controller for raft-adaptive. Standard library only.

Every second (aligned to wall-clock seconds) it reads GET /stats from every replica,
finds the leader, logs one CSV row of what the leader observed during the last second,
picks the write batch size for the next second, and sets it with GET /batch?b=N.

Policies
  fixed:B          keep B
  random:HOLD      every HOLD seconds a new B drawn uniformly from {1,2,4,...,1024}
                   (exploration for collecting training data)
  aimd             proposal Baseline 2: double B while the leader's p99 is under 80% of the
                   target and requests are waiting; halve it when p99 exceeds the target
  q:PATH:EPS:LEARN tabular Q-learning (proposal's learned policy). Actions: halve, keep,
                   double B. State: (queue bin, B, p99 bin). Reward for the action taken at
                   tick t-1, computed from the leader's window [t-1, t):
                   replies/TPUT_NORM - min(PEN_CAP, max(0, p99 - target)/target).
                   EPS = exploration rate (epsilon-greedy); LEARN = 1 updates Q online.
                   The table is read from PATH if it exists and written back to PATH.
  model:PATH       learned policy: predict next-second p99 and throughput for every
                   candidate B with the exported model, take the highest predicted
                   throughput whose predicted p99 meets the target; if none does, the
                   lowest predicted p99

usage: ctl.py --servers h1:p,h2:p,h3:p --policy POLICY --duration S --out ctl.csv
              [--target-ms 50] [--seed 0]
"""
import argparse
import json
import math
import random
import sys
import time
import urllib.request

CANDIDATES = [2 ** k for k in range(11)]
ACTIONS = (-1, 0, 1)          # halve, keep, double
TPUT_NORM = 5000.0            # writes/s; above the maximum measured on cluster B (about 4,700)
PEN_CAP = 2.0
ALPHA, GAMMA = 0.1, 0.9
FIELDS = ["unix_s", "leader", "batch", "arrivals_ps", "replies_ps", "queue_len", "reqch_len",
          "batcher_pending", "in_flight", "batches_ps", "mean_batch", "fsync_ms_per_batch",
          "lead_lat_n", "lead_p50_ms", "lead_p99_ms", "state", "reward", "action", "explore",
          "next_batch"]


# ---------------------------------------------------------------- reinforcement learning
def queue_bin(q):
    """0: q<=1, 1: 2-3, 2: 4-7, ..., 9: >=512 (log2 buckets)."""
    return min(9, max(0, int(math.log2(q)) if q >= 2 else 0))


def p99_bin(p99, target):
    return 0 if p99 < 0.5 * target else (1 if p99 <= target else 2)


def rl_state(obs, target):
    return "%d|%d|%d" % (queue_bin(obs["queue_len"]), int(math.log2(obs["batch"])),
                         p99_bin(obs["lead_p99_ms"], target))


def rl_reward(obs, target):
    pen = min(PEN_CAP, max(0.0, obs["lead_p99_ms"] - target) / target)
    return obs["replies_ps"] / TPUT_NORM - pen


def apply_action(b, a):
    return int(min(1024, max(1, b * 2 ** a)))


class QPolicy:
    def __init__(self, path, eps, learn, target, rng):
        self.path, self.eps, self.learn, self.target, self.rng = path, eps, learn, target, rng
        try:
            self.q = json.load(open(path))
        except (OSError, ValueError):
            self.q = {}
        self.prev = None  # (state, action) of the last decision

    def qv(self, s):
        return self.q.setdefault(s, [0.0, 0.0, 0.0])

    def greedy(self, s, b):
        v = self.q.get(s)
        if v is None:
            return 0  # unseen state: keep B
        best = max(v)
        cands = [i for i, x in enumerate(v) if x == best]
        a = ACTIONS[cands[0]] if len(cands) == 1 else (0 if 1 in cands else ACTIONS[cands[0]])
        return a

    def step(self, obs):
        s = rl_state(obs, self.target)
        r = rl_reward(obs, self.target)
        if self.learn and self.prev is not None:
            ps, pa = self.prev
            qv = self.qv(ps)
            qv[pa] += ALPHA * (r + GAMMA * max(self.qv(s)) - qv[pa])
        explore = self.rng.random() < self.eps
        a = self.rng.choice(ACTIONS) if explore else self.greedy(s, obs["batch"])
        self.prev = (s, ACTIONS.index(a))
        return s, r, a, explore

    def reset(self):
        self.prev = None

    def save(self):
        if self.learn:
            tmp = self.path + ".tmp"
            json.dump(self.q, open(tmp, "w"))
            import os
            os.replace(tmp, self.path)


def get(url, timeout=0.5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- learned model
def tree_predict(t, x):
    """t: dict with arrays left, right, feature, threshold, value (sklearn tree_)."""
    i = 0
    left, right, feat, thr, val = t["left"], t["right"], t["feature"], t["threshold"], t["value"]
    while left[i] != -1:
        i = left[i] if x[feat[i]] <= thr[i] else right[i]
    return val[i]


def ensemble_predict(m, x):
    if m["kind"] == "gbr":
        return m["init"] + m["lr"] * sum(tree_predict(t, x) for t in m["trees"])
    if m["kind"] == "linear":
        return m["intercept"] + sum(c * v for c, v in zip(m["coef"], x))
    if m["kind"] == "rf":
        return sum(tree_predict(t, x) for t in m["trees"]) / len(m["trees"])
    raise ValueError(m["kind"])


class ModelPolicy:
    def __init__(self, path, target_ms):
        spec = json.load(open(path))
        self.features = spec["features"]
        self.p99 = spec["p99"]      # predicts log10 p99 (ms) of the next second
        self.tput = spec["tput"]    # predicts log10 (completions + 1) of the next second
        self.target = math.log10(target_ms)

    def x(self, obs, b):
        f = {"log2_queue": math.log2(obs["queue_len"] + 1),
             "log2_rate": math.log2(obs["replies_ps"] + 1),
             "log2_B": math.log2(b),
             "log2_B_prev": math.log2(obs["batch"])}
        return [f[k] for k in self.features]

    def choose(self, obs):
        preds = [(b, ensemble_predict(self.p99, self.x(obs, b)),
                  ensemble_predict(self.tput, self.x(obs, b))) for b in CANDIDATES]
        ok = [p for p in preds if p[1] <= self.target]
        if ok:
            return max(ok, key=lambda p: (p[2], -p[0]))[0]
        return min(preds, key=lambda p: p[1])[0]


# ---------------------------------------------------------------- main loop
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--servers", required=True)
    ap.add_argument("--policy", required=True)
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--target-ms", type=float, default=50.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    servers = a.servers.split(",")
    rng = random.Random(a.seed)
    kind, _, arg = a.policy.partition(":")
    model = ModelPolicy(arg, a.target_ms) if kind == "model" else None
    qpol = None
    if kind == "q":
        qpath, qeps, qlearn = arg.split(":")
        qpol = QPolicy(qpath, float(qeps), qlearn == "1", a.target_ms, rng)
    hold_left, cur = 0, None
    prev = None  # previous leader snapshot
    out = open(a.out, "w")
    out.write(",".join(FIELDS) + "\n")
    t_end = time.time() + a.duration
    next_tick = int(time.time()) + 1
    while time.time() < t_end:
        # One tick per wall-clock second: never two in the same second, and skip ahead
        # (rather than catch up) if a tick ran late.
        delay = next_tick + 0.002 - time.time()
        if delay > 0:
            time.sleep(delay)
        now = int(time.time())
        next_tick = now + 1
        snaps = []
        for s in servers:
            try:
                snaps.append((s, json.loads(get(f"http://{s}/stats"))))
            except Exception:
                pass
        lead = [(s, j) for s, j in snaps if j["is_leader"]]
        if not lead:
            prev = None
            if qpol:
                qpol.reset()
            continue
        srv, j = lead[0]
        if prev is None or prev[0] != srv:
            prev = (srv, j)
            if qpol:
                qpol.reset()  # no transition across a leader change
            continue
        p = prev[1]
        dt = (j["unix_ms"] - p["unix_ms"]) / 1000.0
        if not 0.5 <= dt <= 1.5:
            # A window of the wrong length (late tick, stalled HTTP call) is not a valid
            # one-second observation: start over from this snapshot.
            prev = (srv, j)
            if qpol:
                qpol.reset()
            continue
        nb = j["batches"] - p["batches"]
        obs = {"unix_s": now, "leader": j["id"], "batch": j["batch"],
               "arrivals_ps": (j["arrivals"] - p["arrivals"]) / dt,
               "replies_ps": (j["replies"] - p["replies"]) / dt,
               "queue_len": j["queue_len"], "reqch_len": j["reqch_len"],
               "batcher_pending": j["batcher_pending"], "in_flight": j["in_flight"],
               "batches_ps": nb / dt,
               "mean_batch": (j["batched_entries"] - p["batched_entries"]) / nb if nb else 0.0,
               "fsync_ms_per_batch": (j["fsync_ns"] - p["fsync_ns"]) / 1e6 / nb if nb else 0.0,
               "lead_lat_n": j["lat_n"], "lead_p50_ms": j["lat_p50_ms"],
               "lead_p99_ms": j["lat_p99_ms"]}
        prev = (srv, j)

        b = j["batch"]
        obs.update({"state": "", "reward": "", "action": "", "explore": ""})
        if kind == "q":
            st, rw, act, ex = qpol.step(obs)
            obs.update({"state": st, "reward": round(rw, 4), "action": act, "explore": int(ex)})
            nxt = apply_action(b, act)
        elif kind == "fixed":
            nxt = int(arg)
        elif kind == "random":
            if hold_left <= 0 or cur is None:
                cur, hold_left = rng.choice(CANDIDATES), int(arg)
            hold_left -= 1
            nxt = cur
        elif kind == "aimd":
            waiting = obs["queue_len"] > b
            if obs["lead_lat_n"] and obs["lead_p99_ms"] > a.target_ms:
                nxt = max(1, b // 2)
            elif waiting and obs["lead_p99_ms"] < 0.8 * a.target_ms:
                nxt = min(1024, b * 2)
            else:
                nxt = b
        elif kind == "model":
            nxt = model.choose(obs)
        else:
            sys.exit(f"unknown policy {a.policy}")
        if kind != "q":
            # Log the same transition fields for every policy, so that fixed-B and AIMD
            # runs can also be replayed by offline Q-learning (Q-learning is off-policy).
            act = 0 if nxt == b else (1 if nxt > b else -1)
            obs.update({"state": rl_state(obs, a.target_ms),
                        "reward": round(rl_reward(obs, a.target_ms), 4),
                        "action": act if nxt == apply_action(b, act) else "", "explore": 0})
        if nxt != b:
            try:
                get(f"http://{srv}/batch?b={nxt}")
            except Exception:
                pass
        obs["next_batch"] = nxt
        out.write(",".join(str(round(obs[k], 3)) if isinstance(obs[k], float) else str(obs[k])
                           for k in FIELDS) + "\n")
        out.flush()
        if qpol and now % 10 == 0:
            qpol.save()
    if qpol:
        qpol.save()


if __name__ == "__main__":
    main()
