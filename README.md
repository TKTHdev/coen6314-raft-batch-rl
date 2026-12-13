# Learning to set Raft's batch size at runtime (COEN 6314 project)

A tabular Q-learning controller sets the write-batch size B of a Raft leader every second. It is
compared with the best fixed B and with AIMD on a real 3-replica cluster. The final report is
`final/paper.pdf`; the slides and the video script are in `video/`.

## Contents

| Path | What it is |
|---|---|
| `raft-adaptive/` | The Raft implementation (Go) with runtime B, per-second statistics and a scheduled closed-loop client |
| `raft-adaptive/cluster/ctl.py` | The per-second controller: Q-learning, fixed B and AIMD policies |
| `raft-adaptive/cluster/t34_run.sh` | Driver used for the cluster runs (training, held-out test, ramp) |
| `raft-adaptive/cluster/local_run.sh` | One-machine stand-in for the driver, for trying the pipeline locally |
| `data/t34/` | Training runs: 10 online Q-learning runs and 6 fixed-B runs (per-second logs) |
| `data/t34-test/` | Held-out test: 5 policies x 3 repetitions |
| `data/t34-ramp/` | Ramp scenario: 4 policies x 3 repetitions |
| `data/runs.csv` | Dataset of the earlier regression milestone |
| `rl.py`, `rl_extra.py`, `rl_numbers.py` | Training, Q-table replay, smoothed v2 table, evaluation, headroom analysis |
| `plots_rl.py`, `slides_figs.py` | Figures for the report and for the slides |
| `results/rl/` | Q tables, per-second and per-run results, summaries |
| `final/`, `report/`, `video/` | Report sources (LaTeX), progress reports, slides |

## Setup

Python 3.12 and the pinned versions in `requirements.txt`:

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

## Reproduce the analysis from the logged runs (about 30 s)

    P=.venv/bin/python
    $P test_qlearning.py                              # unit tests of the Q-learning code (6 tests)
    $P rl.py train  data/t34                          # transitions, online learning curve, replayed Q table
    $P rl.py test   data/t34-test                     # held-out test: test_summary.csv, test_by_level.csv
    $P rl.py smooth data/t34                          # v2: kernel-smoothed Q table (qtable_v2.json)
    $P rl.py ramp   data/t34-ramp                     # ramp scenario: ramp_summary.csv
    $P rl_extra.py  data/t34 data/t34-test results/rl # headroom (oracle) and reward-cap sensitivity
    $P rl_numbers.py data/t34-test                    # numbers and table rows used in the report
    $P plots_rl.py  data/t34 data/t34-test figs data/t34-ramp
    $P slides_figs.py figs/slides
    (cd final && latexmk -pdf paper.tex)

Outputs go to `results/rl/` and `figs/`. Every stage is deterministic (fixed seeds). A rerun
reproduces every file in `results/rl/` byte for byte except `qtable.json`: the stored file is the
copy that was deployed on the cluster, and a rerun differs from it by at most 0.003 in any Q value,
with the same greedy action in every state (`policy_map.txt` is identical).

## Rerun the experiments on a cluster

Build the server and client:

    cd raft-adaptive && go build -o cluster/raftad ./cmd     # Go 1.24

To try the whole loop on one machine (3 replicas on localhost):

    cd raft-adaptive/cluster
    ./local_run.sh /tmp/out try-aimd aimd "10:16,12:64,12:4"
    ./local_run.sh /tmp/out try-q q:../../results/rl/qtable.json:0:0 "10:16,12:64,12:4"

The policy is `fixed:B`, `aimd`, or `q:QTABLE:EPSILON:LEARN` (`LEARN` = 1 updates the table online).
The schedule is a list of `seconds:clients` phases.

`t34_run.sh` is the driver that produced `data/t34*`. It expects four Linux VMs (3 replicas and
1 client) with password-less SSH, and it sources host lists and network-emulation helpers from the
lab's own deployment scripts, which are not included. To use it elsewhere, replace the `REPLICAS`
and `CLIENT` host names and the three `source` lines at the top with your own.

## Earlier milestone: predicting the best batch size offline

    .venv/bin/python build_dataset.py [rawdir]   # -> data/runs.csv (71 runs; rep 3 = test)
    .venv/bin/python experiments.py              # nested LOSO, test, decision -> results/, figs/
    .venv/bin/python make_figs.py                # figures and off-grid probe only
    cd report && latexmk -pdf report.tex         # -> report/report.pdf

The raw client logs for `build_dataset.py` are not included; `data/runs.csv` is.
