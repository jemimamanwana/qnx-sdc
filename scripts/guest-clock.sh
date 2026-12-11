#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Keep the QNX guest clock right (run in WSL after each boot of the Quick Start image).
#
# The guest boots with its clock minutes off, and under QEMU/KVM its clock rate error is more than
# ntpd can slew. chrony (in the 8.0.5 repo) can slew much faster and step when needed, so we install
# it and run it against pool.ntp.org through the br-qnx NAT.
#
# Don't use the WSL clock as a reference: on this machine it runs ~2% fast and Hyper-V steps it
# back ~0.5 s every ~30 s (see WORKLOG, "Clocks").
set -e
QNX_IP=${QNX_IP:-192.168.77.114}
SSH="ssh -o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -i $HOME/.ssh/qnxsdc_ed25519 -o BatchMode=yes qnxuser@$QNX_IP"

$SSH 'set -e
P() { echo qnxuser | sudo -S -p "" "$@"; }   # Quick Start default password (documented demo image only)
command -v chronyd >/dev/null || P /usr/bin/apk add -q chrony
# /run is not writable on this image, so keep chrony state in /tmp; no command socket needed.
printf "%s\n" "pool pool.ntp.org iburst maxpoll 6" "makestep 0.05 -1" "maxslewrate 83000" \
    "maxdrift 100000" "driftfile /tmp/chrony.drift" "pidfile /tmp/chronyd.pid" "cmdport 0" > /tmp/chrony.conf
if P sh -c "test -f /tmp/chronyd.pid && kill -0 \$(cat /tmp/chronyd.pid)" 2>/dev/null; then
    echo "chronyd already running"
else
    P sh -c "/usr/bin/chronyd -f /tmp/chrony.conf -l /tmp/chronyd.log >/dev/null 2>&1 &"
    echo "chronyd started"
fi'
echo "waiting 20 s for the first NTP step..."
sleep 20
$SSH 'echo qnxuser | sudo -S -p "" grep -E "Selected source|stepped" /tmp/chronyd.log | tail -3'
