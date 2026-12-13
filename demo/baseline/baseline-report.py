# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Count the alarm ticks that follow each kill -9: one process (monolith) vs the QNX split.

Research and demo use only. Not for clinical use.

For each kill, T0 is the last "ALARM ACTIVE" line logged before the kill by the process that owns
the alarm (rtcore for the split, the monolith itself for one process). Ticks come once a second, so
10 should follow. The 10 one-second slots after T0 are [T0+k-0.5, T0+k+0.5), k = 1..10; a slot
counts if an "ALARM ACTIVE" line falls in it. Timestamps are only used to place lines in slots: per
the QNX licence, the report prints counts only.

    python3 baseline-report.py <dir with rtcore.log monolith.log kills-split.txt kills-mono.txt>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

TS = re.compile(r'^(\d\d):(\d\d):(\d\d)\.(\d{3}) (\w+) (.*)$')
SLOTS = 10


def secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def ticks(path: Path) -> list[float]:
    out = []
    for line in path.read_text(errors='replace').splitlines():
        m = TS.match(line)
        if m and m.group(6).startswith('ALARM ACTIVE'):
            out.append(secs(*m.groups()[:4]))
    return out


def kills(path: Path) -> list[tuple[int, int, float]]:
    out = []
    for line in path.read_text().splitlines():  # FAULT <i> kill9 <pid> <HH:MM:SS.mmm>
        p = line.split()
        if p and p[0] == 'FAULT':
            out.append((int(p[1]), int(p[3]), secs(*re.match(r'(\d\d):(\d\d):(\d\d)\.(\d{3})', p[4]).groups())))
    return out


def count(tk: list[float], t_kill: float) -> tuple[int, bool]:
    before = [t for t in tk if t <= t_kill]
    if not before:
        return 0, False
    t0 = before[-1]
    valid = t_kill - t0 < 1.5  # the alarm really was ticking when the kill came
    n = sum(any(t0 + k - 0.5 <= t < t0 + k + 0.5 for t in tk) for k in range(1, SLOTS + 1))
    return n, valid


def main() -> int:
    d = Path(sys.argv[1])
    sides = [
        ('mono', 'One process (alarm + SDC provider in one Python process, restarted by SLM)', 'monolith.log',
         'kill -9 of that process'),
        ('split', 'QNX split (rtcore + SDC gateway, gateway restarted by SLM)', 'rtcore.log',
         'kill -9 of the gateway process'),
        ('nosup', 'One process, no supervisor: alarm silent until restarted by hand', 'monolith-nosup.log',
         'kill -9 of that process, nothing restarts it'),
    ]
    sides = [x for x in sides if x[0] != 'nosup' or (d / 'kills-nosup.txt').exists()]
    print('Baseline: the same crash, one process vs the QNX split')
    print('QNX 8.0.5 x86_64 (Quick Start image, QEMU/KVM). Both run the same alarm logic (HR > 120/min')
    print('for 2 s, one ALARM ACTIVE tick a second) and the same unmodified sdc11073 provider.')
    print('Each kill: only while the alarm is on, at the same fixed point in every run.')
    print(f'Counted: of the {SLOTS} once-a-second ALARM ticks that should follow the kill, how many were logged.')
    print('Per the QNX licence, no OS timer or IPC timing is reported, only counts.\n')
    totals, ok = {}, True
    for tag, title, log, what in sides:
        tk = ticks(d / log)
        ks = kills(d / f'kills-{tag}.txt') if (d / f'kills-{tag}.txt').exists() else []
        print(f'--- {title}: {what}')
        got = 0
        for r, pid, t_kill in ks:
            n, valid = count(tk, t_kill)
            got += n
            ok &= valid
            print(f'  kill {r}: {n}/{SLOTS} ticks' + ('' if valid else '  (INVALID: the alarm was not ticking at the kill)'))
        per = [count(tk, t)[0] for _, _, t in ks]
        totals[tag] = (got, SLOTS * len(ks), len(ks), per)
        print(f'  total: {got}/{SLOTS * len(ks)}\n')
    m, s = totals['mono'], totals['split']
    print(f'=== Same crash, same restart rule: one process missed {m[1] - m[0]} of {m[1]} alarm ticks; '
          f'the QNX split missed {s[1] - s[0]}.')
    print(f'    per kill, ticks logged: one process {", ".join(map(str, m[3]))} · '
          f'QNX split {", ".join(map(str, s[3]))} (of {SLOTS} each)')
    if 'nosup' in totals:
        n = totals['nosup']
        print(f'    no supervisor (alarm silent until restarted by hand): missed {n[1] - n[0]} of {n[1]}; '
              f'per kill {", ".join(map(str, n[3]))}')
    passed = ok and s[2] > 0 and m[2] > 0 and s[0] == s[1]
    print('\nRESULT', 'PASS' if passed else 'FAIL',
          '(the split never missed a tick; the one-process count is reported as measured)' if passed else '')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
