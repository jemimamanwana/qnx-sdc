# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep the SDC gateway running: restart it whenever it exits, and log the timings.

Research and demo use only. Not for clinical use.

Deliberately tiny and dependency-free (it doesn't import sdc11073), so it stays up when the
gateway crashes. The RT core is NOT supervised by this: it is started on its own and doesn't
depend on the gateway at all.

    python3 supervise.py [--delay 0.5] -- <gateway command...>
"""

from __future__ import annotations

import argparse
import signal
import subprocess
import sys
import time


def log(msg: str) -> None:
    t = time.time()
    print(f'{time.strftime("%H:%M:%S", time.gmtime(t))}.{int(t * 1000) % 1000:03d} supervise {msg}', flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--delay', type=float, default=0.5, help='seconds to wait before a restart')
    ap.add_argument('cmd', nargs=argparse.REMAINDER)
    args = ap.parse_args()
    cmd = args.cmd[1:] if args.cmd[:1] == ['--'] else args.cmd
    if not cmd:
        ap.error('no gateway command given')

    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    starts = 0
    while not stopping:
        starts += 1
        proc = subprocess.Popen(cmd)
        log(f'SPAWN #{starts} pid={proc.pid}')
        while proc.poll() is None:
            if stopping:
                proc.terminate()
                proc.wait(10)
                break
            time.sleep(0.05)
        rc = proc.returncode
        how = f'signal {-rc} ({signal.Signals(-rc).name})' if rc is not None and rc < 0 else f'code {rc}'
        log(f'EXIT pid={proc.pid} {how}')
        if not stopping:
            time.sleep(args.delay)
    return 0


if __name__ == '__main__':
    sys.exit(main())
