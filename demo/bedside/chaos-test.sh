#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Chaos test, run from WSL. Research and demo use only. Not for clinical use.
#
# N random faults on the SDC gateway while the tachycardia alarm is on, from a seeded plan:
#   kill9  kill -9                              SLM sees the death and starts a new gateway
#   segv   kill -SEGV                           the same, through a different signal
#   stop   SIGSTOP, held, then SIGCONT          a hang: SLM restarts on death, not on a hang, so the
#                                               same gateway must carry on after SIGCONT. While it is
#                                               held, the test checks with pidin that the gateway
#                                               really is stopped, and FAILS if not: at the start
#                                               and the end of the hold, threads STOPPED and none
#                                               RUNNING or READY (threads blocked in the kernel keep
#                                               that state until they unblock, then stop).
# rtcore is never touched: it only MsgReply()s, which never waits on the client, so a hung gateway
# can't hold it up either. Checks (chaos-report.py): every once-a-second ALARM tick present,
# /dev/bedside/alarm ACTIVE at every read, rtcore the same process throughout, each fault
# recovered, and the gateway publishing on SDC again at the end (the Linux consumer sees it).
# Then the same report runs on doctored copies of the logs, each of which must FAIL.
# Per the QNX licence, the saved evidence has no timestamps or durations.
#
#   bash demo/bedside/chaos-test.sh [N=30]          SEED=11073 by default
set -e
N=${1:-30}
SEED=${SEED:-11073}
QNX_IP=${QNX_IP:-192.168.77.114}
O="-o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -i $HOME/.ssh/qnxsdc_ed25519 -o BatchMode=yes"
SSH="ssh -n $O qnxuser@$QNX_IP"   # -n: never read the plan from stdin
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-$HERE/../../evidence/bedside}
PY=${PY:-$HERE/../../_src/venv-consumer/bin/python}
WORK=${WORK:-$HERE/../../_src/chaos-work}; rm -rf "$WORK"; mkdir -p "$WORK" "$OUT"
FC='/usr/bin/python3 ~/work/demo/bedside/faultctl.py'
PIDF=/tmp/qnxsdc/gateway.pid
GL='~/work/logs/gateway.log'; RL='~/work/logs/rtcore.log'
mono() { python3 -c 'import time; print(round(time.monotonic(), 3))'; }

$SSH 'mkdir -p ~/work/demo/bedside'
scp -q $O "$HERE/../qnx_compat.py" qnxuser@$QNX_IP:work/demo/
scp -q $O "$HERE"/{rtcore.cpp,vitals.h,gateway.py,supervise.py,qnxsdc.slm.xml,mdib.xml,run-qnx.sh,faultctl.py} qnxuser@$QNX_IP:work/demo/bedside/
# run-qnx.sh as is: SLM with -R 10/min. Each fault waits for full recovery, which keeps deaths under that.
$SSH 'cd ~/work/demo/bedside && /usr/bin/clang++ -O2 -std=c++17 -Wall -Wextra -o rtcore rtcore.cpp -lslog2 && sh run-qnx.sh start --cycle 3600 --tachy-at 20 --tachy-for 3000'

"$PY" "$HERE/consumer_ws.py" --ip 192.168.77.1 > "$WORK/consumer.jsonl" 2>"$WORK/consumer.err" &
CPID=$!
trap "kill $CPID 2>/dev/null || true; $SSH 'sh ~/work/demo/bedside/run-qnx.sh stop' >/dev/null 2>&1 || true" EXIT

$SSH "$FC wait-up 0 $PIDF 0 $GL 180 $RL" | grep -q '^UP '
$SSH "$FC wait-alarm $RL 120" | grep -q ALARM_ACTIVE
sleep 5
RTPID='pidin -F "%a %N" | awk '"'"'$2 == "rtcore" {print $1}'"'"
echo "before $($SSH "$RTPID")" > "$WORK/rtcore-pids.txt"

python3 -c "
import random; r = random.Random($SEED)
for i in range(1, $N + 1):
    print(i, r.choice(['kill9', 'segv', 'stop']), r.randint(2, 6))" > "$WORK/plan.txt"
: > "$WORK/faults.txt"
while read -r i kind hold; do
    old=$($SSH "cat $PIDF")
    echo "PLAN $i $kind" >> "$WORK/faults.txt"
    $SSH "$FC fault $i $kind $PIDF $hold" >> "$WORK/faults.txt" || true
    [ "$kind" = stop ] && want=0 || want=$old   # after a hang, the SAME gateway must carry on
    $SSH "$FC wait-up $i $PIDF $want $GL 120 $RL" >> "$WORK/faults.txt" || true
    echo "fault $i/$N $kind: $(tail -1 "$WORK/faults.txt" | cut -d' ' -f1)"
    sleep 2
done < "$WORK/plan.txt"
echo "ENDMARK $(mono)" >> "$WORK/faults.txt"
sleep 20   # let the consumer see the last gateway publish (checked in the report)
$SSH 'cat ~/work/logs/rtcore.log' > "$WORK/rtcore.log"
$SSH 'cat ~/work/logs/gateway.log' > "$WORK/gateway.log"
{ $SSH 'cat ~/work/logs/slm.log'; echo '--- slmctl listall -v, before stop:'; $SSH 'sh ~/work/demo/bedside/run-qnx.sh status'; } > "$WORK/slm.log"
echo "after $($SSH "$RTPID")" >> "$WORK/rtcore-pids.txt"
kill $CPID 2>/dev/null || true
$SSH 'sh ~/work/demo/bedside/run-qnx.sh stop' >/dev/null
trap - EXIT

set +e
python3 "$HERE/chaos-report.py" "$WORK" | tee "$OUT/qnx805-chaos.log"
RESULT=${PIPESTATUS[0]}
python3 "$HERE/chaos-report.py" --doctored "$WORK" | tee "$OUT/qnx805-chaos-doctored.log"
DOCTORED=${PIPESTATUS[0]}
set -e
# Saved: order of events only, no timestamps or hold durations.
sed -E "s/^[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3} //" "$WORK/rtcore.log" > "$OUT/qnx805-chaos-rtcore.log"
sed -E "s/$(hostname)/host/g; s/^[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3} //; s/^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:,]+ - //; s/ (startup|imports)=[0-9.]+s//g" \
    "$WORK/gateway.log" > "$OUT/qnx805-chaos-gateway.log"
sed "s/$(hostname)/host/g" "$WORK/slm.log" > "$OUT/qnx805-chaos-slm.log"
sed -E 's/ [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}$//; /^ENDMARK/d' "$WORK/faults.txt" > "$OUT/qnx805-chaos-faults.txt"
if [ "$RESULT" -eq 0 ] && [ "$DOCTORED" -eq 0 ]; then exit 0; else exit 1; fi
