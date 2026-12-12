#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Fault-isolation test, run from WSL. Research and demo use only. Not for clinical use.
#
# 1. deploy + build on QNX, start the RT core (tachycardia from t=20 s) and the SDC gateway under
#    QNX's System Launch and Monitor (qnxsdc.slm.xml: restart the gateway on failure),
# 2. start the WSL consumer with its WebSocket feed,
# 3. once the consumer shows the alarm, kill -9 the gateway ROUNDS times, waiting for a full
#    recovery (link connected + alarm on again) each time,
#    and read rtcore's /dev/bedside/alarm before, during and after each kill (it must say ACTIVE),
# 4. collect the QNX and WSL logs and summarise them as pass/fail (fault-report.py).
# Per the QNX licence, the logs saved to evidence/ have their timestamps and timing fields removed.
#
#   bash demo/bedside/fault-test.sh [ROUNDS=3]
#   SUPERVISOR=python OUT=/tmp/x bash demo/bedside/fault-test.sh 3   # fallback: supervise.py, no SLM
set -e
ROUNDS=${1:-3}
QNX_IP=${QNX_IP:-192.168.77.114}
O="-o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -i $HOME/.ssh/qnxsdc_ed25519 -o BatchMode=yes"
SSH="ssh $O qnxuser@$QNX_IP"
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-$HERE/../../evidence/bedside}
PY=${PY:-$HERE/../../_src/venv-consumer/bin/python}
mkdir -p "$OUT"
WORK=${WORK:-$HERE/../../_src/fault-work}; rm -rf "$WORK"; mkdir -p "$WORK"

$SSH 'mkdir -p ~/work/demo/bedside'
scp -q $O "$HERE/../qnx_compat.py" qnxuser@$QNX_IP:work/demo/
scp -q $O "$HERE"/{rtcore.cpp,vitals.h,gateway.py,supervise.py,qnxsdc.slm.xml,mdib.xml,run-qnx.sh} qnxuser@$QNX_IP:work/demo/bedside/
$SSH 'cd ~/work/demo/bedside && /usr/bin/clang++ -O2 -std=c++17 -Wall -Wextra -o rtcore rtcore.cpp -lslog2 && SUPERVISOR='"${SUPERVISOR:-slm}"' sh run-qnx.sh start --cycle 600 --tachy-at 20 --tachy-for 300'

"$PY" "$HERE/consumer_ws.py" --ip 192.168.77.1 > "$WORK/consumer.jsonl" 2>"$WORK/consumer.err" &
CPID=$!
trap "kill $CPID 2>/dev/null || true" EXIT   # the consumer may already be gone

wait_for() {  # wait_for <python-expr over the list of consumer events after line N> <N> <timeout>
    local expr=$1 from=$2 deadline=$((SECONDS + $3))
    while [ $SECONDS -lt $deadline ]; do
        if python3 - "$WORK/consumer.jsonl" "$from" "$expr" <<'EOF'
import json, sys
ev = [json.loads(l) for l in open(sys.argv[1]).read().splitlines()[int(sys.argv[2]):] if l.startswith('{')]
sys.exit(0 if eval(sys.argv[3]) else 1)
EOF
        then return 0; fi
        sleep 0.2
    done
    echo "timeout waiting for: $expr" >&2; return 1
}
ALARM_ON='any(e.get("type")=="alarm" and e.get("state")=="on" for e in ev)'
RECOVERED='any(e.get("type")=="link" and e.get("state")=="lost" for e in ev) and any(e.get("type")=="link" and e.get("state")=="connected" for e in ev) and any(e.get("type")=="alarm" and e.get("state")=="on" for e in ev)'

echo "waiting for the consumer to see the tachycardia alarm..."
wait_for "$ALARM_ON" 0 90
sleep 5
RTPID='pidin -F "%a %N" | awk '"'"'$2 == "rtcore" {print $1}'"'"
echo "before $($SSH "$RTPID")" > "$WORK/rtcore-pids.txt"
: > "$WORK/kills.txt"
: > "$WORK/devalarm.txt"   # "<round> <when> <what cat /dev/bedside/alarm read>"
LOST='any(e.get("type")=="link" and e.get("state")=="lost" for e in ev)'
ALARMDEV='cat /dev/bedside/alarm 2>/dev/null || echo MISSING'
for r in $(seq 1 "$ROUNDS"); do
    n=$(wc -l < "$WORK/consumer.jsonl")
    mono=$(python3 -c 'import time; print(round(time.monotonic(), 3))')
    # one shell on QNX: read the alarm file, kill -9 the gateway, read the alarm file again at once
    out=$($SSH "$ALARMDEV; sh ~/work/demo/bedside/run-qnx.sh kill-gateway; $ALARMDEV")
    k=$(echo "$out" | sed -n 2p)
    echo "$r before $(echo "$out" | sed -n 1p)" >> "$WORK/devalarm.txt"
    echo "$r during-kill $(echo "$out" | sed -n 3p)" >> "$WORK/devalarm.txt"
    echo "round $r: $k (WSL mono $mono)"
    echo "$r $mono $k" >> "$WORK/kills.txt"
    wait_for "$LOST" "$n" 30 && echo "$r during-link-lost $($SSH "$ALARMDEV")" >> "$WORK/devalarm.txt"
    wait_for "$RECOVERED" "$n" 60
    echo "$r after $($SSH "$ALARMDEV")" >> "$WORK/devalarm.txt"
    sleep 6
done
cat "$WORK/devalarm.txt"
sleep 2
kill $CPID 2>/dev/null || true
$SSH 'cat ~/work/logs/rtcore.log' > "$WORK/rtcore.log"
$SSH 'cat ~/work/logs/gateway.log' > "$WORK/gateway.log"
echo "after $($SSH "$RTPID")" >> "$WORK/rtcore-pids.txt"
if $SSH 'test -f /tmp/qnxsdc/slm.pid'; then
    { $SSH 'cat ~/work/logs/slm.log'; echo '--- slmctl listall -v, before stop:'
      $SSH 'sh ~/work/demo/bedside/run-qnx.sh status'; } > "$WORK/slm.log"
fi
$SSH 'sh ~/work/demo/bedside/run-qnx.sh stop' >/dev/null
python3 "$HERE/fault-report.py" "$WORK" | sed "s/$(hostname)/host/g" | tee "$OUT/qnx805-fault-isolation.log"
RESULT=${PIPESTATUS[0]}   # fault-report.py: 0 = PASS, 1 = FAIL
# Saved logs keep the order of events only: no timestamps or durations.
for f in rtcore.log gateway.log; do
    sed -E "s/$(hostname)/host/g; s/^[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3} //; s/^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:,]+ - //; s/ (startup|imports)=[0-9.]+s//g" \
        "$WORK/$f" > "$OUT/qnx805-fault-isolation-$f"
done
python3 - "$WORK/consumer.jsonl" > "$OUT/qnx805-fault-isolation-consumer.jsonl" <<'EOF2'
import json, sys
for line in open(sys.argv[1]):
    if line.startswith('{'):
        e = json.loads(line)
        for k in ('ts', 'mono', 't', 'after_s', 'silent_s'):
            e.pop(k, None)
        print(json.dumps(e))
EOF2
[ -f "$WORK/slm.log" ] && sed "s/$(hostname)/host/g" "$WORK/slm.log" > "$OUT/qnx805-fault-isolation-slm.log"
cp "$WORK/devalarm.txt" "$OUT/qnx805-fault-isolation-dev-bedside-alarm.txt"
exit "$RESULT"
