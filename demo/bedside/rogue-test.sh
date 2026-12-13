#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Sender check: a client running as a DIFFERENT user (user1, uid 1001, on the Quick Start image) tries
# MsgSend to the RT core while the alarm is on. rtcore must refuse it (EPERM, ConnectClientInfo) and
# carry on: no missed ALARM tick, /dev/bedside/alarm ACTIVE, same rtcore process, gateway still served.
# Control: the same client run as qnxuser IS served. rtcore and the gateway both run as qnxuser, so the
# uid check keeps out other users only; it can't tell two qnxuser processes apart.
# Run from WSL. Research and demo use only. Per the QNX licence, the evidence has no timestamps.
#
#   bash demo/bedside/rogue-test.sh
set -e
QNX_IP=${QNX_IP:-192.168.77.114}
O="-o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -i $HOME/.ssh/qnxsdc_ed25519 -o BatchMode=yes"
SSH="ssh $O qnxuser@$QNX_IP"
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-$HERE/../../evidence/bedside}
WORK=${WORK:-$HERE/../../_src/rogue-work}; rm -rf "$WORK"; mkdir -p "$WORK" "$OUT"
FC='/usr/bin/python3 ~/work/demo/bedside/faultctl.py'
ROGUE_USER=${ROGUE_USER:-user1}

$SSH 'mkdir -p ~/work/demo/bedside'
scp -q $O "$HERE/../qnx_compat.py" qnxuser@$QNX_IP:work/demo/
scp -q $O "$HERE"/{rtcore.cpp,vitals.h,gateway.py,supervise.py,qnxsdc.slm.xml,mdib.xml,run-qnx.sh,faultctl.py,rogue-client.py} qnxuser@$QNX_IP:work/demo/bedside/
$SSH 'cd ~/work/demo/bedside && /usr/bin/clang++ -O2 -std=c++17 -Wall -Wextra -o rtcore rtcore.cpp -lslog2 && sh run-qnx.sh start --cycle 600 --tachy-at 20 --tachy-for 300'
$SSH "$FC wait-up 0 /tmp/qnxsdc/gateway.pid 0 ~/work/logs/gateway.log 180 ~/work/logs/rtcore.log" | grep -q '^UP '
$SSH "$FC wait-alarm ~/work/logs/rtcore.log 120" | grep -q ALARM_ACTIVE
sleep 3
RTPID='pidin -F "%a %N" | awk '"'"'$2 == "rtcore" {print $1}'"'"
$SSH "sh -s" > "$WORK/run.txt" <<EOF
export PATH=/usr/local/bin:/usr/bin:/usr/sbin:\$PATH
echo "RTPID before \$($RTPID)"
echo "DEV before \$(cat /dev/bedside/alarm)"
echo "MARK start \$(/usr/bin/python3 -c 'import time;t=time.time();print(time.strftime("%H:%M:%S",time.gmtime(t))+".%03d"%(int(t*1000)%1000))')"
cp ~/work/demo/bedside/rogue-client.py /tmp/qnxsdc-rogue-client.py && chmod 644 /tmp/qnxsdc-rogue-client.py
echo "OTHER \$(sudo -n -u $ROGUE_USER /usr/bin/python3 /tmp/qnxsdc-rogue-client.py 200)"
echo "DEV during \$(cat /dev/bedside/alarm)"
echo "SAME \$(/usr/bin/python3 /tmp/qnxsdc-rogue-client.py 5)"
sleep 5
echo "MARK end \$(/usr/bin/python3 -c 'import time;t=time.time();print(time.strftime("%H:%M:%S",time.gmtime(t))+".%03d"%(int(t*1000)%1000))')"
echo "DEV after \$(cat /dev/bedside/alarm)"
echo "RTPID after \$($RTPID)"
EOF
$SSH 'cat ~/work/logs/rtcore.log' > "$WORK/rtcore.log"
$SSH 'sh ~/work/demo/bedside/run-qnx.sh stop' >/dev/null
cat "$WORK/run.txt"

python3 - "$WORK" <<'PY' | tee "$OUT/qnx805-rogue-client.log"
import re, sys
from pathlib import Path
d = Path(sys.argv[1])
run = d.joinpath('run.txt').read_text().splitlines()
kv = {}
for line in run:
    p = line.split(' ', 2)
    kv[(p[0], p[1])] = p[2] if len(p) > 2 else ''
TS = re.compile(r'^(\d\d):(\d\d):(\d\d)\.(\d{3}) rtcore (.*)$')
s = lambda h, m, x, ms: int(h) * 3600 + int(m) * 60 + int(x) + int(ms) / 1000
t_start = s(*re.match(r'(\d\d):(\d\d):(\d\d)\.(\d{3})', kv[('MARK', 'start')]).groups())
t_end = s(*re.match(r'(\d\d):(\d\d):(\d\d)\.(\d{3})', kv[('MARK', 'end')]).groups())
rt = [(s(*m.groups()[:4]), m.group(5)) for m in map(TS.match, d.joinpath('rtcore.log').read_text().splitlines()) if m]
win = [(t, x) for t, x in rt if t_start - 3 <= t <= t_end]
ticks = [t for t, x in win if x.startswith('ALARM ACTIVE')]
gaps = [b - a for a, b in zip(ticks, ticks[1:])]
other = dict(f.split('=', 1) for f in kv.get(('OTHER', 'ROGUE'), '').split())
same = dict(f.split('=', 1) for f in kv.get(('SAME', 'ROGUE'), '').split())
refused_lines = [x for t, x in rt if x.startswith('REFUSED') and f"pid={other.get('pid')}" in x]
checks = [
    (f"a client as uid {other.get('uid')} (not qnxuser) reached the core's channel (name_open ok)", other.get('name_open') == 'ok'),
    (f"all {other.get('sent')} of its MsgSends refused with EPERM, none served", other.get('sent', '0') != '0'
     and other.get('refused_eperm') == other.get('sent') and other.get('accepted') == '0'),
    (f"rtcore logged REFUSED for it, once (uid {other.get('uid')})", len(refused_lines) == 1
     and f"uid={other.get('uid')}" in refused_lines[0]),
    ('local ALARM ACTIVE line every second, none missed', len(ticks) >= 3 and all(g < 1.5 for g in gaps)),
    ('local alarm never switched off', not any(x.startswith('ALARM OFF') for t, x in win)),
    ('the gateway was still served (no GATEWAY SILENT)', not any('GATEWAY SILENT' in x for t, x in win)),
    ('cat /dev/bedside/alarm read ACTIVE before, during and after',
     all(kv.get(('DEV', w)) == 'ACTIVE' for w in ('before', 'during', 'after'))),
    ('RT core: the same process before and after', kv.get(('RTPID', 'before')) and kv.get(('RTPID', 'before')) == kv.get(('RTPID', 'after'))),
]
print('Sender check: a client as a different user sends to the RT core while the alarm is on')
print('QNX 8.0.5 x86_64 (Quick Start image, QEMU/KVM); rtcore and the gateway run as qnxuser (uid 1000) under SLM')
print('Per the QNX licence, no OS timer or IPC timing is reported, only pass/fail.\n')
for label, ok in checks:
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
limit = same.get('accepted') == same.get('sent') and same.get('sent', '0') != '0'
print(f"\n  Limitation, shown on purpose: the same client run as qnxuser was served "
      f"({same.get('accepted')}/{same.get('sent')} accepted). rtcore and the gateway share a uid, so the check keeps")
print('  out other users only; it can\'t tell two qnxuser processes apart.'
      + ('' if limit else '  (UNEXPECTED: the same-uid control was not served)'))
passed = all(ok for _, ok in checks) and limit
print('\nRESULT', 'PASS' if passed else 'FAIL')
sys.exit(0 if passed else 1)
PY
exit "${PIPESTATUS[0]}"
