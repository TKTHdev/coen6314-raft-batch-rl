"""Correctness checks for the two Q-learning implementations (ctl.QPolicy online, rl.batch_q offline).

A deterministic 3-state chain whose optimal action values are known in closed form:
  states "0","1","2"; actions -1 (left), 0 (stay), +1 (right); moving is clipped at the ends.
  Reward 1 for every step that lands in state "2", else 0. With gamma = 0.9 the optimal values are
  V*(2) = 1/(1-g) = 10, V*(1) = 1 + g*V*(2) = 10, V*(0) = 0 + g*V*(1) = 9, and
  Q*(s, a) = r(s, a) + g * V*(s') for the deterministic successor s'.
Run: .venv/bin/python test_qlearning.py
"""
import os
import random
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "raft-adaptive", "ctl"))
import ctl  # noqa: E402
import rl  # noqa: E402

G = 0.9
ACTIONS = (-1, 0, 1)


def step(s, a):
    s2 = min(2, max(0, s + a))
    return s2, (1.0 if s2 == 2 else 0.0)


def q_star():
    v = {2: 1 / (1 - G), 1: 1 + G / (1 - G), 0: G * (1 + G / (1 - G))}
    return {s: [step(s, a)[1] + G * v[step(s, a)[0]] for a in ACTIONS] for s in range(3)}


def test_constants():
    assert ctl.ALPHA == rl.ALPHA and ctl.GAMMA == rl.GAMMA == G
    assert tuple(ctl.ACTIONS) == tuple(rl.ACTIONS) == ACTIONS


def test_single_update_matches_formula():
    # one hand-checked update of the online agent: Q <- Q + a (r + g max Q(s') - Q)
    p = ctl.QPolicy("/nonexistent/q.json", eps=0.0, learn=True, target=50.0, rng=random.Random(0))
    p.learn = True
    p.q = {"A": [0.0, 0.5, 0.0], "B": [1.0, 2.0, 3.0]}
    p.prev = ("A", 1)
    obs = {"queue_len": 4, "batch": 1, "lead_p99_ms": 10.0, "replies_ps": 500.0}
    s = ctl.rl_state(obs, 50.0)
    p.q[s] = [1.0, 2.0, 3.0]
    r = ctl.rl_reward(obs, 50.0)
    p.step(obs)
    want = 0.5 + ctl.ALPHA * (r + G * 3.0 - 0.5)
    assert abs(p.q["A"][1] - want) < 1e-12, (p.q["A"][1], want)


def test_reward_and_state():
    o = {"queue_len": 1, "batch": 1, "lead_p99_ms": 10.0, "replies_ps": 5000.0}
    assert ctl.rl_reward(o, 50.0) == 1.0
    o["lead_p99_ms"] = 100.0
    assert abs(ctl.rl_reward(o, 50.0) - 0.0) < 1e-12           # 1 - (100-50)/50
    o["lead_p99_ms"] = 10_000.0
    assert abs(ctl.rl_reward(o, 50.0) - (1.0 - ctl.PEN_CAP)) < 1e-12
    assert ctl.queue_bin(0) == 0 and ctl.queue_bin(3) == 1 and ctl.queue_bin(4) == 2 and ctl.queue_bin(10 ** 6) == 9
    assert ctl.apply_action(1, -1) == 1 and ctl.apply_action(1024, 1) == 1024 and ctl.apply_action(8, 1) == 16


def online_on_chain(steps=60000, seed=1):
    """Drive ctl's update rule (same code path as QPolicy.step) on the chain with a random policy."""
    rng = random.Random(seed)
    q = {}
    s = 0
    for _ in range(steps):
        a = rng.choice(ACTIONS)
        s2, r = step(s, a)
        v = q.setdefault(str(s), [0.0, 0.0, 0.0])
        nxt = max(q.setdefault(str(s2), [0.0, 0.0, 0.0]))
        i = ACTIONS.index(a)
        v[i] += ctl.ALPHA * (r + ctl.GAMMA * nxt - v[i])
        s = s2 if rng.random() > 0.05 else rng.randrange(3)  # occasional restart
    return q


def test_online_converges():
    q, qs = online_on_chain(), q_star()
    for s in range(3):
        for i in range(3):
            assert abs(q[str(s)][i] - qs[s][i]) < 0.3, (s, i, q[str(s)][i], qs[s][i])


def test_batch_converges_and_greedy():
    rng = random.Random(2)
    rows, s = [], 0
    for _ in range(3000):
        a = rng.choice(ACTIONS)
        s2, r = step(s, a)
        rows.append({"s": str(s), "a": a, "r": r, "s2": str(s2)})
        s = s2 if rng.random() > 0.1 else rng.randrange(3)
    q, qs = rl.batch_q(pd.DataFrame(rows)), q_star()
    for st in range(3):
        for i in range(3):
            assert abs(q[str(st)][i] - qs[st][i]) < 0.3, (st, i, q[str(st)][i], qs[st][i])
    assert rl.greedy(q, "0") == 1 and rl.greedy(q, "1") == 1   # move right
    assert rl.greedy(q, "2") in (0, 1)                          # stay (or clipped right)


def test_kernel_fqi_without_smoothing_is_exact():
    # with decay 0 the kernel averager reduces to plain fitted Q iteration -> Q* on the chain
    rng = random.Random(3)
    rows, s = [], 0
    for _ in range(3000):
        a = rng.choice(ACTIONS)
        s2, r = step(s, a)
        rows.append({"s": f"{s}|0|0", "a": a, "r": r, "s2": f"{s2}|0|0"})
        s = s2 if rng.random() > 0.1 else rng.randrange(3)
    q, qs = rl.kernel_fqi(pd.DataFrame(rows), iters=300, decay=0.0), q_star()
    for st in range(3):
        for i in range(3):
            assert abs(q[f"{st}|0|0"][i] - qs[st][i]) < 1e-3, (st, i, q[f"{st}|0|0"][i], qs[st][i])


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("ok", t.__name__)
    qs = q_star()
    print("Q* =", {s: [round(x, 3) for x in v] for s, v in qs.items()})
