"""Build data/runs.csv: one row per valid benchmark run.

Source: raw client logs of the final measurement setup (write-only, log synced to disk),
  <raw>/clients/wo_W<W>_r<rep>.log   W sweep at B=1
  <raw>/batch/wo_B<B>_r<rep>.log     B sweep at W=1024
A run is valid if its log has a LAT: line. Runs without one (the client lost its ssh
connection) are skipped and listed on stderr.

Split (by whole run, fixed before any modelling):
  rep 3 -> test (held out, not read by experiments.py)
  rep 1, 2 -> dev (training and validation, via grouped cross-validation)

usage: build_dataset.py [rawdir]
"""
import csv
import glob
import os
import re
import sys

RAW = sys.argv[1] if len(sys.argv) > 1 else "/home/tkt/proj/Trireme/results/raft_wo_lat"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "runs.csv")
FIXED = {"clients": ("B", 1), "batch": ("W", 1024)}

rows, skipped = [], []
for sweep, (fixed_name, fixed_val) in FIXED.items():
    var = "W" if fixed_name == "B" else "B"
    for path in sorted(glob.glob(f"{RAW}/{sweep}/wo_{var}*_r*.log")):
        m = re.search(rf"wo_{var}(\d+)_r(\d+)\.log$", path)
        val, rep = int(m[1]), int(m[2])
        txt = open(path).read()
        res = re.findall(r"RESULT:[^,]+,(\d+),\d+,([\d.]+),", txt)
        lat = re.findall(r"LAT:(\S+)", txt)
        if not res or not lat:
            skipped.append(path)
            continue
        d = dict(kv.split("=") for kv in lat[-1].split(","))
        workers, tput = int(res[-1][0]), float(res[-1][1])
        W = val if var == "W" else fixed_val
        B = val if var == "B" else fixed_val
        assert workers == W, (path, workers, W)
        rows.append({
            "sweep": sweep, "W": W, "B": B, "rep": rep,
            "split": "test" if rep == 3 else "dev",
            "tput": tput, "n": int(d["n"]), "fail": int(d["fail"]),
            "mean_ms": float(d["mean"]), "p50_ms": float(d["p50"]),
            "p90_ms": float(d["p90"]), "p99_ms": float(d["p99"]),
            "max_ms": float(d["max"]), "drain_s": float(d["drain_s"]),
            "log": os.path.relpath(path, RAW),
        })

rows.sort(key=lambda r: (r["sweep"], r["W"], r["B"], r["rep"]))
with open(OUT, "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

n_dev = sum(r["split"] == "dev" for r in rows)
print(f"{len(rows)} runs -> {OUT}  (dev {n_dev}, test {len(rows) - n_dev})")
for p in skipped:
    print("skipped (no LAT line):", p, file=sys.stderr)
