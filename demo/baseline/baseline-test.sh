#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Baseline: the same crash, one process vs the QNX split. Run from WSL. Research and demo use only.
#
# A. QNX split: rtcore + gateway under SLM (run-qnx.sh). kill -9 the GATEWAY (the process that runs
#    the SDC provider) ROUNDS times.
# B. One process: monolith.py (the same alarm logic + the same SDC provider) under SLM with the same
#    repair "restart". kill -9 the MONOLITH (the process that runs the SDC provider) ROUNDS times.
# Each kill happens only while the alarm is on, at a fixed point: 5 s after the alarm is confirmed
# active in the process that owns it, and after the SDC side is up. Then we count, of the 10
# once-a-second ALARM ticks that should follow, how many were logged (baseline-report.py).
# Counts only: per the QNX licence, saved logs have their timestamps removed.
#
#   bash demo/baseline/baseline-test.sh [ROUNDS=3]
set -e
ROUNDS=${1:-3}
QNX_IP=${QNX_IP:-192.168.77.114}
O="-o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -i $HOME/.ssh/qnxsdc_ed25519 -o BatchMode=yes"
SSH="ssh $O qnxuser@$QNX_IP"
HERE=$(cd "$(dirname "$0")" && pwd)
B=$HERE/../bedside
OUT=${OUT:-$HERE/../../evidence/baseline}
WORK=${WORK:-$HERE/../../_src/baseline-work}; rm -rf "$WORK"; mkdir -p "$WORK" "$OUT"
ARGS="--cycle 600 --tachy-at 20 --tachy-for 300"
FC='/usr/bin/python3 ~/work/demo/bedside/faultctl.py'
L='~/work/logs'; RUN=/tmp/qnxsdc

$SSH 'mkdir -p ~/work/demo/bedside ~/work/demo/baseline ~/work/logs'
scp -q $O "$HERE/../qnx_compat.py" qnxuser@$QNX_IP:work/demo/
scp -q $O "$B"/{rtcore.cpp,vitals.h,gateway.py,supervise.py,qnxsdc.slm.xml,mdib.xml,run-qnx.sh,faultctl.py} qnxuser@$QNX_IP:work/demo/bedside/
scp -q $O "$HERE"/{monolith.py,monolith.slm.xml} qnxuser@$QNX_IP:work/demo/baseline/
$SSH 'cd ~/work/demo/bedside && /usr/bin/clang++ -O2 -std=c++17 -Wall -Wextra -o rtcore rtcore.cpp -lslog2'

kill_rounds() {  # kill_rounds <tag> <pidfile> <alarm log> <provider log> [rtcore log]
    local tag=$1 pidfile=$2 alog=$3 plog=$4 rtlog=$5 old=0
    : > "$WORK/kills-$tag.txt"
    for r in $(seq 1 "$ROUNDS"); do
        $SSH "$FC wait-up $r $pidfile $old $plog 180 $rtlog" | tee -a "$WORK/kills-$tag.txt" | grep -q '^UP ' \
            || { echo "$tag: SDC side not up before round $r"; return 1; }
        $SSH "$FC wait-alarm $alog 180" | grep -q '^ALARM_ACTIVE' || { echo "$tag: no alarm before round $r"; return 1; }
        sleep 5
        $SSH "$FC fault $r kill9 $pidfile" | tee -a "$WORK/kills-$tag.txt"
        old=$(awk -v r=$r '$1 == "FAULT" && $2 == r {print $4}' "$WORK/kills-$tag.txt")
        sleep 12   # the counting window (10 s after the last tick before the kill) has passed
    done
}

echo "== A. QNX split: rtcore + gateway under SLM; kill -9 the gateway"
$SSH "sh ~/work/demo/bedside/run-qnx.sh start $ARGS"
kill_rounds split $RUN/gateway.pid "$L/rtcore.log" "$L/gateway.log" "$L/rtcore.log"
$SSH "cat $L/rtcore.log" > "$WORK/rtcore.log"
$SSH "cat $L/gateway.log" > "$WORK/gateway.log"
$SSH "cat $L/slm.log" > "$WORK/slm-split.log"
$SSH 'sh ~/work/demo/bedside/run-qnx.sh stop' >/dev/null

echo "== B. One process: monolith.py under SLM; kill -9 the monolith"
$SSH "sh -s" <<EOF
export PATH=/usr/local/bin:/usr/bin:/usr/sbin:\$PATH
cd ~/work/demo/baseline
rm -f $RUN/monolith.t0 $RUN/monolith.pid; mkdir -p $RUN; : > $L/monolith.log
sed -e "s|@DIR@|\$(pwd)|g; s|@LOG@|\$HOME/work/logs|g; s|@PY@|\$HOME/work/venv-sdc/bin/python3|g; s|@RUN@|$RUN|g" \
    -e "s|@HOME@|\$HOME|g; s|@ADAPTER@|vtnet0|g; s|@ARGS@|$ARGS|g" monolith.slm.xml > $RUN/monolith.slm.xml
sudo sh -c "nohup slm -n /dev/slm-qnxsdc-mono -R 10/min $RUN/monolith.slm.xml > \$HOME/work/logs/slm-monolith.log 2>&1 & echo \\\$! > $RUN/slm-mono.pid"
EOF
set +e
kill_rounds mono $RUN/monolith.pid "$L/monolith.log" "$L/monolith.log"
RC_MONO=$?
set -e
$SSH "cat $L/monolith.log" > "$WORK/monolith.log"
$SSH "cat $L/slm-monolith.log" > "$WORK/slm-monolith.log"
$SSH "sudo kill \$(cat $RUN/slm-mono.pid); sleep 1; sudo rm -f $RUN/slm-mono.pid"
[ $RC_MONO -eq 0 ] || echo "(monolith rounds stopped early; the report counts what happened)"

python3 "$HERE/baseline-report.py" "$WORK" | tee "$OUT/qnx805-baseline.log"
RESULT=${PIPESTATUS[0]}
for f in rtcore.log gateway.log monolith.log; do
    sed -E "s/$(hostname)/host/g; s/^[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3} //; s/^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:,]+ - //; s/ (startup|imports)=[0-9.]+s//g" \
        "$WORK/$f" > "$OUT/qnx805-baseline-$f"
done
cat "$WORK/slm-split.log" > "$OUT/qnx805-baseline-slm-split.log"
cat "$WORK/slm-monolith.log" > "$OUT/qnx805-baseline-slm-monolith.log"
exit "$RESULT"
