#!/bin/sh
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Benchmarks, run ON the QNX target (bench/run-bench.sh deploys and calls this).
# Research and demo use only. Not for clinical use. Numbers come from a QEMU/KVM guest, not real hardware.
#
#   B1  timer jitter: rtcore at 1 kHz, SCHED_FIFO vs normal priority, idle vs 4 CPU hogs
#   B2  alarm path latency: rtcore alarm -> gateway publishes -> SDC notification received,
#       with the consumer on this same machine so every timestamp uses the QNX clock
#   B3  footprint of rtcore vs the gateway
PATH=/usr/local/bin:/usr/bin:/usr/sbin:$PATH
cd "$(dirname "$0")/../demo/bedside" || exit 1
B=$(cd ../../bench && pwd)
PY=${PY:-$HOME/work/venv-sdc/bin/python3}
N=${N:-30000}            # B1 samples per run (30 s at 1 kHz)
B2_SECS=${B2_SECS:-120}  # B2 duration per run
LOG=${LOG:-$HOME/work/logs/bench}
mkdir -p "$LOG"
HOGS=""

hogs_on() {
    for i in 1 2 3 4; do python3 -c 'while True: pass' & HOGS="$HOGS $!"; done
    sleep 1
}
hogs_off() { [ -n "$HOGS" ] && kill $HOGS 2>/dev/null; wait $HOGS 2>/dev/null; HOGS=""; }
trap 'hogs_off; sh run-qnx.sh stop >/dev/null 2>&1' EXIT INT TERM

sh run-qnx.sh stop >/dev/null 2>&1
echo "# qnx-bench $(date -u +%Y-%m-%dT%H:%M:%SZ) on $(uname -sr) $(apk info -v 2>/dev/null | grep ^qnx-base-) cpus=$(pidin info 2>/dev/null | grep -c '^Processor')"

echo "## B1 timer jitter (1 kHz, $N intervals per run; |interval - 1000 us|)"
for load in idle loaded; do
    [ $load = loaded ] && hogs_on
    for mode in fifo other; do
        flag=""; [ $mode = other ] && flag="--no-rt"
        r=$(./rtcore --period-us 1000 --bench "$N" $flag 2>&1 | grep '^BENCH')
        echo "B1 load=$load $r"
    done
    hogs_off
done

echo "## B2 alarm path latency (${B2_SECS}s per run, alarm toggles every ~6 s)"
for load in idle loaded; do
    : > "$LOG/b2-$load-consumer.log"
    sh run-qnx.sh start --cycle 12 --tachy-at 2 --tachy-for 5 >/dev/null
    sleep 4                                    # gateway up
    [ $load = loaded ] && hogs_on
    "$PY" "$B/alarm_consumer.py" --ip "$(ifconfig vtnet0 | awk '/inet /{print $2; exit}')" --seconds "$B2_SECS" \
        > "$LOG/b2-$load-consumer.log" 2>&1
    hogs_off
    if [ $load = idle ]; then                  # B3 while everything is running
        echo "## B3 footprint (idle, during B2)"
        for p in rtcore gateway supervise; do
            pid=$(cat /tmp/qnxsdc/$p.pid 2>/dev/null)
            [ -n "$pid" ] && echo "B3 $p pid=$pid $(pidin -p "$pid" -F '%N prio=%p threads=%n' 2>/dev/null | tail -1) $(pidin -p "$pid" mem 2>/dev/null | awk 'NR==2{print "mem="$0}' | tr -s ' ' | cut -c1-120)"
        done
        echo "B3 cpu: $(pidin -F '%a %N %t' 2>/dev/null | grep -E 'rtcore|python' | head -5 | tr '\n' ';')"
    fi
    cp ~/work/logs/rtcore.log "$LOG/b2-$load-rtcore.log"
    cp ~/work/logs/gateway.log "$LOG/b2-$load-gateway.log"
    sh run-qnx.sh stop >/dev/null
    echo "B2 load=$load logs in $LOG/b2-$load-*.log"
done
echo "# done"
