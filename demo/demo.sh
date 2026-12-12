#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# The bedside monitor demo, scene by scene, for recording. Run from WSL with the guest up
# (scripts/run-quickstart.sh, then scripts/guest-clock.sh). Research and demo use only.
#
#   bash demo/demo.sh          # waits for Enter between scenes
#   bash demo/demo.sh --auto   # runs straight through (rehearsal / CI-style check)
#
# Scenes: 1 build + start on QNX, 2 Linux consumer + dashboard, 3 tachycardia alarm,
# 4 kill -9 the SDC gateway, 5 recovery, 6 the alarm in QNX's system log (slog2).
# Per the QNX licence, it prints no timer or IPC timing: only what happens.
set -euo pipefail
AUTO=0; [ "${1:-}" = "--auto" ] && AUTO=1
QNX_IP=${QNX_IP:-192.168.77.114}
O="-o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -i $HOME/.ssh/qnxsdc_ed25519 -o BatchMode=yes -o ConnectTimeout=10"
SSH="ssh $O qnxuser@$QNX_IP"
HERE=$(cd "$(dirname "$0")" && pwd)
PY=${PY:-$HERE/../_src/venv-consumer/bin/python}
WORK=$(mktemp -d)
FEED=$WORK/consumer.jsonl
CPID=

cleanup() {
    [ -n "$CPID" ] && kill "$CPID" 2>/dev/null || true
    $SSH 'sh ~/work/demo/bedside/run-qnx.sh stop' >/dev/null 2>&1 || true
    rm -rf "$WORK"
}
trap cleanup EXIT

scene() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
pause() { [ "$AUTO" = 1 ] || read -r -p "   [Enter] to continue " _ </dev/tty; }
fail() { printf '\033[31mFAIL: %s\033[0m\n' "$*"; exit 1; }
# wait_feed <python condition over the list ev of consumer events after line N> <N> <timeout s>
wait_feed() {
    local deadline=$((SECONDS + $3))
    while [ $SECONDS -lt $deadline ]; do
        python3 - "$FEED" "$2" "$1" <<'PY' && return 0
import json, sys
ev = [json.loads(l) for l in open(sys.argv[1]).read().splitlines()[int(sys.argv[2]):] if l.startswith('{')]
sys.exit(0 if eval(sys.argv[3]) else 1)
PY
        sleep 0.5
    done
    return 1
}
qnx_log() { $SSH "tail -n $2 ~/work/logs/$1.log" | sed -E 's/^[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3} //'; }

scene "1. QNX 8.0.5: build the real-time core; QNX's System Launch and Monitor starts it, then the SDC gateway"
$SSH 'uname -a' || fail "can't reach the guest at $QNX_IP (scripts/run-quickstart.sh?)"
$SSH 'mkdir -p ~/work/demo/bedside'
scp -q $O "$HERE/qnx_compat.py" qnxuser@$QNX_IP:work/demo/
scp -q $O "$HERE"/bedside/{rtcore.cpp,vitals.h,gateway.py,supervise.py,qnxsdc.slm.xml,mdib.xml,run-qnx.sh} qnxuser@$QNX_IP:work/demo/bedside/
$SSH 'cd ~/work/demo/bedside && /usr/bin/clang++ -O2 -std=c++17 -Wall -Wextra -o rtcore rtcore.cpp -lslog2 && sh run-qnx.sh start --tachy-at 25 --tachy-for 300'
sleep 3
$SSH 'sh ~/work/demo/bedside/run-qnx.sh status'
qnx_log rtcore 2
pause

scene "2. Linux: SDC consumer + dashboard (open http://localhost:8765/?ws=ws://localhost:8765)"
"$PY" "$HERE/bedside/consumer_ws.py" --ip 192.168.77.1 > "$FEED" 2>"$WORK/consumer.err" &
CPID=$!
wait_feed 'any(e.get("type")=="link" and e.get("state")=="connected" for e in ev)' 0 60 || fail "consumer did not connect"
echo "   consumer connected to the QNX bedside monitor over SDC"
pause

scene "3. Heart rate climbs above 120/min: tachycardia alarm, raised on QNX"
wait_feed 'any(e.get("type")=="alarm" and e.get("state")=="on" for e in ev)' 0 90 || fail "no alarm"
qnx_log rtcore 3
echo "   dashboard: alarm on"
pause

scene "4. kill -9 the SDC gateway (the network side) while the alarm is on"
n=$(wc -l < "$FEED")
echo "   rtcore's own read-only files on QNX, before the kill:"
$SSH 'for f in vitals alarm; do echo "\$ cat /dev/bedside/$f"; cat /dev/bedside/$f; done' | sed 's/^/   /'
# same QNX shell: kill -9 the gateway, then read the alarm file straight away
$SSH 'sh ~/work/demo/bedside/run-qnx.sh kill-gateway | sed -E "s/^[0-9:.]+ //"; echo "   \$ cat /dev/bedside/alarm"; printf "   "; cat /dev/bedside/alarm'
wait_feed 'any(e.get("type")=="link" and e.get("state")=="lost" for e in ev)' "$n" 30 || fail "consumer never saw the link drop"
echo "   dashboard: SDC LINK LOST; on QNX the local alarm carries on:"
qnx_log rtcore 4

scene "5. SLM restarts the gateway (repair: restart); the consumer reconnects by itself"
wait_feed 'any(e.get("type")=="link" and e.get("state")=="connected" for e in ev) and any(e.get("type")=="alarm" and e.get("state")=="on" for e in ev)' "$n" 60 \
    || fail "no reconnect with the alarm on"
$SSH '[ -f /tmp/qnxsdc/slm.pid ] && tail -n 1 ~/work/logs/slm.log && sh ~/work/demo/bedside/run-qnx.sh status' || true
qnx_log gateway 40 | grep -E 'supervise|START|PROVIDER_UP' | tail -2 | cut -c1-110
qnx_log rtcore 40 | grep -E 'GATEWAY' | tail -2
echo "   dashboard: connected again, alarm still on"
pause

scene "6. The alarm in QNX's system log (slog2)"
# this run's rtcore only; the timestamp column is cut (no QNX timing on screen)
$SSH 'P=$(cat /tmp/qnxsdc/rtcore.pid); slog2info 2>/dev/null | grep "qnxsdc_rtcore.$P " | grep -E "ALARM (ON|OFF)" | tail -2 | sed -E "s/^.*(qnxsdc_rtcore)/\\1/"' \
    || echo "   (slog2info not readable as this user)"
printf '\n\033[32mDEMO PASS\033[0m: the alarm never stopped while the network side was killed and recovered.\n'
