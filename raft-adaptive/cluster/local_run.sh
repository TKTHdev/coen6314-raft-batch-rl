#!/usr/bin/env bash
# Local stand-in for t34_run.sh (same output layout), for testing the pipeline on one machine.
# usage: local_run.sh OUTDIR NAME POLICY SCHEDULE [MODEL.json]
set -u
OUT=$1 NAME=$2 POLICY=$3 SCHED=$4 MODEL=${5:-}
HERE=$(cd "$(dirname "$0")" && pwd)
W=$(mktemp -d)
cat > $W/cluster.conf <<C
[{"id":1,"ip":"127.0.0.1","port":15001},{"id":2,"ip":"127.0.0.1","port":15002},{"id":3,"ip":"127.0.0.1","port":15003}]
C
B0=1; [[ $POLICY == fixed:* ]] && B0=${POLICY#fixed:}
for i in 1 2 3; do mkdir -p $W/n$i; (cd $W/n$i && nohup $HERE/raftad start --id $i --conf ../cluster.conf --write-batch-size $B0 --http-port $((16000+i)) > srv.log 2>&1 &); done
sleep 5
DUR=$(python3 -c "print(sum(float(p.split(':')[0]) for p in '$SCHED'.split(','))+3)")
P=$POLICY; [ "$POLICY" = model ] && P=model:$MODEL
python3 $HERE/ctl.py --servers 127.0.0.1:16001,127.0.0.1:16002,127.0.0.1:16003 --policy $P --duration $DUR --out $W/ctl.csv --seed $RANDOM &
CP=$!
(cd $W && timeout 200 $HERE/raftad bench --conf cluster.conf --schedule "$SCHED" --out sec.csv > bench.log 2>&1)
kill $CP 2>/dev/null; wait $CP 2>/dev/null
for i in 1 2 3; do pkill -f "raftad start --id $i --conf ../cluster.conf" ; done
mkdir -p $OUT/$NAME && cp $W/sec.csv $W/ctl.csv $OUT/$NAME/
echo "$NAME seconds=$(($(wc -l < $OUT/$NAME/sec.csv)-1))"
rm -rf $W
