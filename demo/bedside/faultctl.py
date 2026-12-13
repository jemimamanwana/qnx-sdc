# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fault injection and waiting, run ON QNX by baseline-test.sh and chaos-test.sh.

Research and demo use only. Not for clinical use.

Every line it prints starts with a tag; times are wall-clock HH:MM:SS.mmm on the QNX clock, the
same clock rtcore and the gateway log with. They are only used to put events in order and are
removed before anything is saved to evidence/.

    faultctl.py fault <i> <kill9|segv|stop> <pidfile> [hold_s]
        FAULT <i> <kind> <pid> <time>         signal sent (stop: SIGSTOP)
        DEV <i> before|during-fault|during-stop|after-cont <text>   cat /dev/bedside/alarm
        STATE <i> stop-start|stop-end <pid> <STATES>   pidin thread states while held (stop only)
        CONT <i> <pid> <time>                  SIGCONT sent (stop only)
    faultctl.py wait-alarm <log> <timeout_s>
        ALARM_ACTIVE <time> | NO_ALARM         the newest incarnation in <log> has the alarm on
    faultctl.py wait-up <i> <pidfile> <oldpid> <log> <timeout_s> [rtcore_log]
        UP <i> <pid> <time> | NOT_UP <i>       a live process (pid != oldpid, unless oldpid is 0) that
                                               logged START then PROVIDER_UP; with rtcore_log, the core's
                                               newest GATEWAY line is POLLING for that pid
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time

KINDS = {'kill9': signal.SIGKILL, 'segv': signal.SIGSEGV, 'stop': signal.SIGSTOP}


def now() -> str:
    t = time.time()
    return time.strftime('%H:%M:%S', time.gmtime(t)) + '.%03d' % (int(t * 1000) % 1000)


def dev_alarm() -> str:
    try:
        with open('/dev/bedside/alarm') as f:
            return f.read().strip() or 'EMPTY'
    except OSError:
        return 'MISSING'


def states(pid: int) -> str:
    """Thread states of pid from pidin, e.g. 'STOPPED,STOPPED'; '-' if pidin shows none."""
    out = subprocess.run(['pidin', '-p', str(pid), '-F', '%a %J'], capture_output=True, text=True).stdout
    st = [ln.split()[1] for ln in out.splitlines()[1:] if len(ln.split()) >= 2 and ln.split()[0] == str(pid)]
    return ','.join(st) or '-'


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_pid(pidfile: str) -> int:
    try:
        return int(open(pidfile).read().strip())
    except (OSError, ValueError):
        return 0


def fault(i: str, kind: str, pidfile: str, hold: float) -> int:
    pid = read_pid(pidfile)
    if not pid or not alive(pid):
        print(f'NOPROC {i} {pid}')
        return 1
    print(f'DEV {i} before {dev_alarm()}')
    os.kill(pid, KINDS[kind])
    print(f'FAULT {i} {kind} {pid} {now()}')
    print(f'DEV {i} during-fault {dev_alarm()}')
    if kind == 'stop':
        time.sleep(0.5)
        print(f'STATE {i} stop-start {pid} {states(pid)}')
        time.sleep(max(0.0, hold - 1.0))
        print(f'DEV {i} during-stop {dev_alarm()}')
        print(f'STATE {i} stop-end {pid} {states(pid)}')
        time.sleep(0.5)
        os.kill(pid, signal.SIGCONT)
        print(f'CONT {i} {pid} {now()}')
        print(f'DEV {i} after-cont {dev_alarm()}')
    return 0


INCARNATION = re.compile(r' (START pid=|UP name=)')


def wait_alarm(log: str, timeout: float) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        on = False
        try:
            for line in open(log, errors='replace'):
                if INCARNATION.search(line) or 'ALARM OFF' in line and 'published' not in line:
                    on = False
                elif 'ALARM ON ' in line and 'published' not in line:
                    on = 'pending'
                elif 'ALARM ACTIVE' in line and on:
                    on = True
        except OSError:
            pass
        if on is True:
            print(f'ALARM_ACTIVE {now()}')
            return 0
        time.sleep(0.25)
    print('NO_ALARM')
    return 1


def wait_up(i: str, pidfile: str, oldpid: int, log: str, timeout: float, rtlog: str | None) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pid = read_pid(pidfile)
        if pid and (oldpid == 0 or pid != oldpid) and alive(pid):
            text = open(log, errors='replace').read()
            k = text.rfind(f'START pid={pid}')
            ok = k != -1 and 'PROVIDER_UP' in text[k:]
            if ok and rtlog:
                gw = re.findall(r'GATEWAY (SILENT|POLLING)(?: again)?(?: pid=(\d+))?', open(rtlog, errors='replace').read())
                ok = bool(gw) and gw[-1][0] == 'POLLING' and gw[-1][1] == str(pid)
            if ok:
                print(f'UP {i} {pid} {now()}')
                return 0
        time.sleep(0.25)
    print(f'NOT_UP {i}')
    return 1


def main(a: list[str]) -> int:
    if a[0] == 'fault':
        return fault(a[1], a[2], a[3], float(a[4]) if len(a) > 4 else 0)
    if a[0] == 'wait-alarm':
        return wait_alarm(a[1], float(a[2]))
    if a[0] == 'wait-up':
        return wait_up(a[1], a[2], int(a[3]), a[4], float(a[5]), a[6] if len(a) > 6 else None)
    print(__doc__)
    return 2


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
