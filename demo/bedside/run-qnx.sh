#!/bin/sh
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Start the bedside monitor on QNX: RT core + SDC gateway, as separate processes.
# Research and demo use only. Not for clinical use.
#
# By default QNX's System Launch and Monitor (slm) starts the RT core, then the gateway, and restarts
# the gateway when it dies (qnxsdc.slm.xml). slm runs through sudo; both components run as qnxuser.
# Fallback: SUPERVISOR=python (or no slm / no sudo) uses supervise.py instead, all as qnxuser.
#
#   sh run-qnx.sh start [rtcore args...]   e.g.  sh run-qnx.sh start --tachy-at 20 --tachy-for 80
#   sh run-qnx.sh status                   # slmctl listall -v (SLM mode)
#   sh run-qnx.sh stop
#   sh run-qnx.sh kill-gateway             # kill -9 the gateway (fault-isolation test)
#
# Logs: $LOG/rtcore.log, $LOG/gateway.log (timestamped, UTC), $LOG/slm.log (SLM's own messages).
cd "$(dirname "$0")" || exit 1
PATH=/usr/local/bin:/usr/bin:/usr/sbin:$PATH   # non-login ssh starts with /proc/boot:/system/bin only
DIR=$(pwd)
LOG=${LOG:-$HOME/work/logs}
PY=${PY:-$HOME/work/venv-sdc/bin/python3}
ADAPTER=${ADAPTER:-vtnet0}
RUN=/tmp/qnxsdc
SLMDEV=/dev/slm-qnxsdc
mkdir -p "$LOG" "$RUN"

use_slm() {
    [ "${SUPERVISOR:-slm}" = slm ] || return 1
    command -v slm >/dev/null 2>&1 || { echo "slm not found; using supervise.py" >&2; return 1; }
    sudo -n true 2>/dev/null || { echo "sudo needs a password; using supervise.py" >&2; return 1; }
}

stop_all() {
    if [ -f "$RUN/slm.pid" ]; then   # SIGTERM to our slm stops both of its components
        sudo -n kill "$(cat "$RUN/slm.pid")" 2>/dev/null
        i=0; while [ -e "$SLMDEV" ] && [ $i -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
        sudo -n rm -f "$RUN/slm.pid"
    fi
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
    if use_slm; then
        sed -e "s|@DIR@|$DIR|g; s|@LOG@|$LOG|g; s|@PY@|$PY|g; s|@RUN@|$RUN|g; s|@HOME@|$HOME|g" \
            -e "s|@ADAPTER@|$ADAPTER|g; s|@RTARGS@|$*|g" qnxsdc.slm.xml > "$RUN/qnxsdc.slm.xml"
        : > "$LOG/rtcore.log"; : > "$LOG/gateway.log"   # SLM appends (a restart must not truncate)
        sudo -n sh -c "nohup slm -n $SLMDEV -R 10/min $RUN/qnxsdc.slm.xml > $LOG/slm.log 2>&1 & echo \$! > $RUN/slm.pid"
        i=0   # wait until SLM reports both components running, then note the RT core's pid
        until sudo -n slmctl -n $SLMDEV "active -v" 2>/dev/null | grep -q '^gateway .*INITIALIZED'; do
            i=$((i + 1)); [ $i -lt 200 ] || { echo "slm did not start the gateway; see $LOG/slm.log"; exit 1; }
            sleep 0.1
        done
        sudo -n slmctl -n $SLMDEV "active -v" | awk '$1 == "rtcore" {print $NF}' > "$RUN/rtcore.pid"
        echo "started by SLM ($SLMDEV): rtcore pid $(cat "$RUN/rtcore.pid"), then the gateway (restart on failure)"
    else
        nohup ./rtcore "$@" > "$LOG/rtcore.log" 2>&1 &
        echo $! > "$RUN/rtcore.pid"
        nohup "$PY" supervise.py -- "$PY" gateway.py --adapter "$ADAPTER" --pidfile "$RUN/gateway.pid" \
            > "$LOG/gateway.log" 2>&1 &
        echo $! > "$RUN/supervise.pid"
        echo "started rtcore pid $(cat "$RUN/rtcore.pid"), supervisor pid $(cat "$RUN/supervise.pid") (supervise.py)"
    fi
    ;;
status)
    if [ -f "$RUN/slm.pid" ]; then sudo -n slmctl -n $SLMDEV "listall -v"
    else echo "not running under SLM"; fi
    ;;
stop) stop_all; echo stopped ;;
kill-gateway)
    pid=$(cat "$RUN/gateway.pid") || exit 1
    # kill -9 from Python so we get a millisecond timestamp on the QNX clock
    python3 -c 'import os,sys,time; t=time.time(); os.kill(int(sys.argv[1]), 9)
print(time.strftime("%H:%M:%S", time.gmtime(t)) + ".%03d KILL -9 gateway pid %s" % (int(t*1000)%1000, sys.argv[1]))' "$pid"
    ;;
*) echo "usage: $0 start [rtcore args] | status | stop | kill-gateway"; exit 2 ;;
esac
