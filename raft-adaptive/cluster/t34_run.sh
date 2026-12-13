#!/usr/bin/env bash
# Runtime batch-size experiments for raft-adaptive on the trireme-harunari2-* cluster
# (t34). Run ON THE BASTION (harunari-formal), from the directory holding raftad,
# ctl.py and this script.
#
#   ./t34_run.sh train               online tabular Q-learning (10 runs, epsilon 1.0 -> 0.1,
#                                    one Q table carried across runs) + fixed-B runs
#   ./t34_run.sh test QTABLE.json BBEST
#                                    held-out load pattern: q (greedy, frozen table),
#                                    fixed:BBEST, aimd, fixed:1, fixed:1024; 3 repetitions each
#
# Safety: takes the t34 cluster lock (flock, non-blocking) and exits without touching
# anything if another t34 job holds it. Uses only 4 hosts (3 replicas, 1 client). Before
# clearing their netem it saves `tc qdisc/filter show` for each; on exit (any exit) it
# re-applies the geo topology to those 4 hosts and compares tc with the saved state.
set -uo pipefail
STAGE=${1:?usage: t34_run.sh train | test QTABLE.json BBEST}
HERE=$(cd "$(dirname "$0")" && pwd)
DEPLOY=$HOME/Trireme/deploy
export HOSTS_ENV=hosts_trireme34.env GEO_TOPO=geo_topology_aws34.json NETEM_LIMIT=100000
source "$DEPLOY/$HOSTS_ENV"
source "$DEPLOY/netem_lib.sh"
source "$DEPLOY/netem_geo_lib.sh"

REPLICAS=(trireme-harunari2-1 trireme-harunari2-2 trireme-harunari2-3)
CLIENT=trireme-harunari2-12
USED=("${REPLICAS[@]}" "$CLIENT")
RDIR=/mnt/raftad
TS=$(date -u +%Y%m%d-%H%M%S)
OUT=$HOME/raftad-results/$STAGE-$TS
mkdir -p "$OUT/tc-backup"
LOG=$OUT/driver.log
say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a "$LOG"; }
rsh() { local h=$1; shift; set_ssh_opts "$h"; ssh -n "${SSH_O[@]}" "$SSH_TARGET" "$@"; }
rcp() { local h=$1 src=$2 dst=$3; set_ssh_opts "$h"; scp -q "${SSH_O[@]}" "$src" "$SSH_TARGET:$dst"; }
rget() { local h=$1 src=$2 dst=$3; set_ssh_opts "$h"; scp -q "${SSH_O[@]}" "$SSH_TARGET:$src" "$dst"; }

# ---- lock: never run alongside another t34 job ---------------------------------
mkdir -p "$HOME/fantoch-results"
exec 9> "$HOME/fantoch-results/.trireme34.lock"
flock -n 9 || { say "FATAL: t34 lock is held by another job; nothing changed"; exit 1; }
if [ -d /mnt/work/t34/results ]; then
  exec 8> /mnt/work/t34/results/.trireme34.lock
  flock -n 8 || { say "FATAL: /mnt/work t34 lock is held; nothing changed"; exit 1; }
fi
say "t34 lock held; output in $OUT"

# ---- tc backup, then netem off on the 4 hosts, restored on any exit ------------
# same state dump as tc_state() in n19_lib.sh
TCCMD="tc qdisc show dev $NETEM_IFACE; echo ==; tc class show dev $NETEM_IFACE; echo ==; tc filter show dev $NETEM_IFACE"
for h in "${USED[@]}"; do
  rsh "$h" "$TCCMD" > "$OUT/tc-backup/$h.txt" \
    || { say "FATAL: tc backup failed on $h; nothing changed"; exit 1; }
done
say "tc state saved for ${USED[*]} ($(grep -c 'qdisc netem' "$OUT"/tc-backup/*.txt | awk -F: '{s+=$2} END{print s}') netem leaves)"

kill_all() {
  for h in "${REPLICAS[@]}"; do rsh "$h" "pkill -f '[r]aftad start'; true" & done
  rsh "$CLIENT" "pkill -f '[r]aftad bench'; pkill -f '[c]tl.py'; true" &
  wait
}
restore() {
  say "=== restore"
  kill_all
  for h in "${USED[@]}"; do
    bash "$DEPLOY/apply_geo_netem.sh" "$h" >> "$LOG" 2>&1 || say "  apply_geo_netem failed on $h"
  done
  for h in "${USED[@]}"; do
    rsh "$h" "$TCCMD" > "$OUT/tc-after-$h.txt"
    if cmp -s "$OUT/tc-backup/$h.txt" "$OUT/tc-after-$h.txt"; then
      say "  $h tc identical to backup"
    else
      say "  $h tc DIFFERS from backup (see $OUT/tc-after-$h.txt)"
    fi
  done
  say "restore done"
}
trap restore EXIT
trap 'exit 1' TERM INT

for h in "${USED[@]}"; do geo_netem_clear_host "$h" || say "WARN: clear failed on $h"; done
RIPS=(); for h in "${REPLICAS[@]}"; do RIPS+=("$(ip_for "$h")"); done
CIP=$(ip_for "$CLIENT")
for h in "${USED[@]}"; do
  r=$(rsh "$h" "for ip in ${RIPS[*]} $CIP; do ping -c 3 -q \$ip | awk -F/ '/rtt/{print \$5}'; done | sort -n | tail -1")
  say "$h max avg rtt: ${r} ms"
  awk -v r="$r" 'BEGIN{exit !(r!="" && r<5)}' || { say "FATAL: $h not at LAN latency"; exit 1; }
done

# ---- deploy and disk check -----------------------------------------------------
cat > "$OUT/cluster.conf" <<EOF
[
  { "id": 1, "ip": "${RIPS[0]}", "port": 15001},
  { "id": 2, "ip": "${RIPS[1]}", "port": 15002},
  { "id": 3, "ip": "${RIPS[2]}", "port": 15003}
]
EOF
SERVERS="${RIPS[0]}:16001,${RIPS[1]}:16002,${RIPS[2]}:16003"
for h in "${USED[@]}"; do
  rsh "$h" "sudo mkdir -p $RDIR && sudo chown ubuntu:ubuntu $RDIR" &&
  rcp "$h" "$HERE/raftad" "$RDIR/raftad" && rcp "$h" "$OUT/cluster.conf" "$RDIR/cluster.conf" ||
    { say "FATAL: deploy failed on $h"; exit 1; }
done
rcp "$CLIENT" "$HERE/ctl.py" "$RDIR/ctl.py"
rsh "$CLIENT" "rm -f $RDIR/q.json $RDIR/qtest.json $RDIR/qv2.json"
[ "$STAGE" = test ] && rcp "$CLIENT" "$2" "$RDIR/qtest.json"
if [ "$STAGE" = ramp ]; then rcp "$CLIENT" "$2" "$RDIR/qtest.json" && rcp "$CLIENT" "$3" "$RDIR/qv2.json" ||
  { say "FATAL: could not copy Q tables"; exit 1; }; fi
for h in "${REPLICAS[@]}"; do
  f=$(rsh "$h" "cd $RDIR && python3 -c \"
import os,time,statistics as s
fd=os.open('fsync.tmp',os.O_WRONLY|os.O_CREAT|os.O_TRUNC); t=[]
for i in range(200):
    a=time.perf_counter(); os.write(fd,b'x'*1600); os.fsync(fd); t.append((time.perf_counter()-a)*1e3)
os.close(fd); os.remove('fsync.tmp'); print('%.2f %.2f'%(s.median(t),sorted(t)[197]))\"")
  say "$h fsync median/p99 ms: $f"
done

# ---- one run ---------------------------------------------------------------------
# run NAME POLICY SCHEDULE   (B0 = first batch size: fixed value, else 1)
run() {
  local name=$1 policy=$2 sched=$3 b0=1 dur
  [[ $policy == fixed:* ]] && b0=${policy#fixed:}
  [[ $policy == q:* ]] && b0=16   # every Q-learning run starts from the same B
  dur=$(python3 -c "print(sum(float(p.split(':')[0]) for p in '$sched'.split(',')))") ||
    { say "FATAL: bad schedule '$sched'"; exit 1; }
  say "run $name policy=$policy dur=${dur}s"
  kill_all
  for i in 1 2 3; do
    rsh "${REPLICAS[$((i-1))]}" "cd $RDIR; rm -f raft_log_*.bin raft_state_*.bin; nohup ./raftad start --id $i --conf cluster.conf --write-batch-size $b0 --read-batch-size 1 --http-port $((16000+i)) > srv_$i.log 2>&1 < /dev/null &" &
  done; wait
  sleep 6
  rsh "$CLIENT" "cd $RDIR && rm -f ctl.csv sec.csv && (nohup python3 ctl.py --servers $SERVERS --policy $policy --duration $(python3 -c "print($dur+3)") --out ctl.csv --target-ms 50 --seed $RANDOM > ctl.log 2>&1 < /dev/null &) && timeout $(python3 -c "print(int($dur+120))") ./raftad bench --conf cluster.conf --schedule '$sched' --out sec.csv" > "$OUT/$name.bench.log" 2>&1
  local rc=$?
  sleep 4
  mkdir -p "$OUT/$name"
  rget "$CLIENT" "$RDIR/sec.csv" "$OUT/$name/sec.csv"; rget "$CLIENT" "$RDIR/ctl.csv" "$OUT/$name/ctl.csv"
  for i in 1 2 3; do rget "${REPLICAS[$((i-1))]}" "$RDIR/srv_$i.log" "$OUT/$name/srv_$i.log"; done
  [[ $policy == q:*:1 ]] && rget "$CLIENT" "$RDIR/q.json" "$OUT/$name/q_after.json"
  say "  rc=$rc  seconds=$(($(wc -l < "$OUT/$name/sec.csv") - 1))  leaders=$(cut -d, -f2 "$OUT/$name/ctl.csv" | tail -n +2 | sort -u | tr '\n' ' ')"
}

LEVELS=(1 2 4 8 16 32 64 128 256 512 1024)
train_sched() {  # warm-up, then every level for 12 s in a seeded random order
  python3 -c "
import random; r=random.Random($1); L=[$(IFS=,; echo "${LEVELS[*]}")]; r.shuffle(L)
print(','.join(['10:16']+['12:%d'%w for w in L]))"
}
# Held-out pattern: levels never used in training, in a ramp-up/ramp-down order.
TEST_SCHED="10:16,15:3,15:12,15:48,15:192,15:768,15:96,15:24,15:6,15:384"

case "$STAGE" in
  train)
    EPS=(1.0 1.0 0.7 0.5 0.4 0.3 0.2 0.2 0.1 0.1)
    for k in "${!EPS[@]}"; do
      run "rl_$(printf %02d $((k+1)))_eps${EPS[$k]}" "q:$RDIR/q.json:${EPS[$k]}:1" "$(train_sched $((k+1)))"
    done
    for b in 1 4 16 64 256 1024; do run "fixed_B$b" "fixed:$b" "$(train_sched 0)"; done
    ;;
  test)
    BBEST=${3:?BBEST}
    for rep in 1 2 3; do
      for pol in "q:$RDIR/qtest.json:0:0" "fixed:$BBEST" aimd "fixed:1" "fixed:1024"; do
        tag=${pol//:/}; [[ $pol == q:* ]] && tag=qgreedy
        run "test_${tag}_r$rep" "$pol" "$TEST_SCHED"
      done
    done
    ;;
  ramp)
    # Second held-out scenario (added after the first test): a gradual log-spaced ramp up and
    # down through levels used neither in training nor in the first test.
    BBEST=${4:?BBEST}
    RAMP_SCHED="10:16,10:5,10:10,10:20,10:40,10:80,10:160,10:320,10:640,10:320,10:160,10:80,10:40,10:20,10:10,10:5"
    for rep in 1 2 3; do
      for pol in "q:$RDIR/qv2.json:0:0" "q:$RDIR/qtest.json:0:0" "fixed:$BBEST" aimd; do
        tag=${pol//:/}; [[ $pol == *qv2* ]] && tag=qv2; [[ $pol == *qtest* ]] && tag=qgreedy
        run "ramp_${tag}_r$rep" "$pol" "$RAMP_SCHED"
      done
    done
    ;;
  *) say "unknown stage $STAGE"; exit 1 ;;
esac
say "stage $STAGE done"
