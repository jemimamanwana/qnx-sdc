#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Run the QNX benchmarks from WSL: deploy, build, run bench/qnx-bench.sh on the target, collect
# the logs into evidence/bench/ and summarise them (bench/report.py).
#
#   bash bench/run-bench.sh          (N=30000 B2_SECS=90 by default; ~7 minutes)
set -e
QNX_IP=${QNX_IP:-192.168.77.114}
O="-o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -i $HOME/.ssh/qnxsdc_ed25519 -o BatchMode=yes"
SSH="ssh $O qnxuser@$QNX_IP"
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$HERE/../evidence/bench
mkdir -p "$OUT"

$SSH 'mkdir -p ~/work/demo/bedside ~/work/bench && rm -rf ~/work/logs/bench'
scp -q $O "$HERE/../demo/qnx_compat.py" qnxuser@$QNX_IP:work/demo/
scp -q $O "$HERE"/../demo/bedside/{rtcore.cpp,vitals.h,gateway.py,supervise.py,mdib.xml,run-qnx.sh} qnxuser@$QNX_IP:work/demo/bedside/
scp -q $O "$HERE"/{qnx-bench.sh,alarm_consumer.py} qnxuser@$QNX_IP:work/bench/
$SSH 'cd ~/work/demo/bedside && /usr/bin/clang++ -O2 -std=c++17 -Wall -Wextra -o rtcore rtcore.cpp -lslog2'
$SSH "N=${N:-30000} B2_SECS=${B2_SECS:-90} sh ~/work/bench/qnx-bench.sh" | sed "s/$(hostname)/host/g" > "$OUT/qnx805-bench-raw.log"
for f in $($SSH 'cd ~/work/logs/bench && ls'); do
    $SSH "cat ~/work/logs/bench/$f" | sed "s/$(hostname)/host/g" > "$OUT/qnx805-$f"
done
python3 "$HERE/report.py" "$OUT" | tee "$OUT/qnx805-bench-summary.md"
