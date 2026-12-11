#!/bin/sh
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Start the bedside monitor on QNX: RT core + supervised SDC gateway, as separate processes.
# Research and demo use only. Not for clinical use.
#
#   sh run-qnx.sh start [rtcore args...]   e.g.  sh run-qnx.sh start --tachy-at 20 --tachy-for 80
#   sh run-qnx.sh stop
#   sh run-qnx.sh kill-gateway             # kill -9 the gateway (fault-isolation test)
#
# Logs: $LOG/rtcore.log, $LOG/gateway.log (supervisor + gateway, both timestamped, UTC).
cd "$(dirname "$0")" || exit 1
PATH=/usr/local/bin:/usr/bin:/usr/sbin:$PATH   # non-login ssh starts with /proc/boot:/system/bin only
LOG=${LOG:-$HOME/work/logs}
PY=${PY:-$HOME/work/venv-sdc/bin/python3}
ADAPTER=${ADAPTER:-vtnet0}
RUN=/tmp/qnxsdc
mkdir -p "$LOG" "$RUN"

stop_all() {
    for f in supervise rtcore; do
        [ -f "$RUN/$f.pid" ] && kill "$(cat "$RUN/$f.pid")" 2>/dev/null
        rm -f "$RUN/$f.pid"
    done
    [ -f "$RUN/gateway.pid" ] && kill "$(cat "$RUN/gateway.pid")" 2>/dev/null
    rm -f "$RUN/gateway.pid"
}

case "$1" in
start)
    shift
    stop_all
    nohup ./rtcore "$@" > "$LOG/rtcore.log" 2>&1 &
    echo $! > "$RUN/rtcore.pid"
    nohup "$PY" supervise.py -- "$PY" gateway.py --adapter "$ADAPTER" --pidfile "$RUN/gateway.pid" \
        > "$LOG/gateway.log" 2>&1 &
    echo $! > "$RUN/supervise.pid"
    echo "started rtcore pid $(cat "$RUN/rtcore.pid"), supervisor pid $(cat "$RUN/supervise.pid")"
    ;;
stop) stop_all; echo stopped ;;
kill-gateway)
    pid=$(cat "$RUN/gateway.pid") || exit 1
    # kill -9 from Python so we get a millisecond timestamp on the QNX clock
    python3 -c 'import os,sys,time; t=time.time(); os.kill(int(sys.argv[1]), 9)
print(time.strftime("%H:%M:%S", time.gmtime(t)) + ".%03d KILL -9 gateway pid %s" % (int(t*1000)%1000, sys.argv[1]))' "$pid"
    ;;
*) echo "usage: $0 start [rtcore args] | stop | kill-gateway"; exit 2 ;;
esac
