# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarise bench/run-bench.sh output (evidence/bench/) as Markdown.

B2 pairs each rtcore "ALARM ON/OFF" with the next consumer "ALARM ... received" of the same kind
(both on the QNX clock, ms). The gateway's "published" line is written after the SDC transaction
has already sent the notification, so it is not a usable intermediate timestamp.
"""

from __future__ import annotations

import re
import statistics
import sys
from pathlib import Path

TS = re.compile(r'^(\d\d):(\d\d):(\d\d)\.(\d{3}) (\w+) (.*)$')


def events(path: Path, pattern: str) -> list[tuple[float, str]]:
    out = []
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        m = TS.match(line)
        if m and re.search(pattern, m.group(6)):
            h, mi, s, ms = map(int, m.groups()[:4])
            kind = 'ON' if re.search(r'ALARM ON', m.group(6)) else 'OFF'
            out.append((h * 3600 + mi * 60 + s + ms / 1000, kind))
    return out


def pair(src, dst):
    """For each src event, the delay to the first later dst event of the same kind."""
    d, j = [], 0
    for t, k in src:
        while j < len(dst) and dst[j][0] < t - 0.0005:
            j += 1
        nxt = next((x for x in dst[j:] if x[1] == k), None)
        if nxt is not None and nxt[0] - t < 5:
            d.append((nxt[0] - t) * 1000)
    return d


def stats(v):
    if not v:
        return '-', '-', '-', 0
    v = sorted(v)
    return f'{statistics.median(v):.0f}', f'{v[int(0.95 * (len(v) - 1))]:.0f}', f'{v[-1]:.0f}', len(v)


def main() -> int:
    d = Path(sys.argv[1])
    raw = (d / 'qnx805-bench-raw.log').read_text()
    print('# Benchmark summary (QNX 8.0.5 on QEMU/KVM in WSL2, nested virtualization: not real hardware)\n')
    print(raw.splitlines()[0].lstrip('# ') + '\n')
    print('## B1: timer jitter, 1 kHz periodic timer pulse (|interval - 1000 us|, microseconds)\n')
    print('| load | scheduling | mean | p50 | p99 | p99.9 | max | >100 us | >1 ms | n |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for m in re.finditer(r'B1 load=(\w+) BENCH policy=(\w+) prio=(\d+) period_us=\d+ n=(\d+) abs_dev_us: mean=([\d.]+) '
                         r'p50=([\d.]+) p99=([\d.]+) p99.9=([\d.]+) max=([\d.]+) >100us=(\d+) >1ms=(\d+)', raw):
        load, pol, prio, n, mean, p50, p99, p999, mx, o100, o1 = m.groups()
        print(f'| {load} | {pol} prio {prio} | {mean} | {p50} | {p99} | {p999} | {mx} | {o100} | {o1} | {n} |')
    print('\n## B2: alarm path latency (milliseconds; median / p95 / max; all on the QNX clock)\n')
    print('| load | rtcore alarm → SDC consumer received: median | p95 | max | alarm changes |')
    print('|---|---|---|---|---|')
    for load in ('idle', 'loaded'):
        rt = events(d / f'qnx805-b2-{load}-rtcore.log', r'^ALARM (ON |OFF)')
        co = events(d / f'qnx805-b2-{load}-consumer.log', r'^ALARM (ON |OFF) received')
        c = stats(pair(rt, co))
        print(f'| {load} | {c[0]} | {c[1]} | {c[2]} | {c[3]} |')
    print('\nThe gateway polls the RT core at 4 Hz, so up to 250 ms of this is waiting for the next poll; '
          'the rest is the gateway plus the full SDC path (MDIB transaction, WS-Eventing notification over HTTP, '
          'consumer parsing). Event-driven delivery (the core pulsing the gateway) would remove the poll wait.')
    print('\n## B3: footprint (idle; `pidin mem`: code / data / stack of the main thread)\n')
    print('| process | code | data | stack (used/max) |')
    print('|---|---|---|---|')
    for line in raw.splitlines():
        m = re.match(r'B3 (\w+) .*mem=\d+ \d+ \S+ \S+ \S+ (\S+) (\S+) (\S+)', line)
        if m:
            print(f'| {m.group(1)} | {m.group(2)} | {m.group(3)} | {m.group(4)} |')
    print('\n"code" includes shared libraries mapped into the process (libc etc.).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
