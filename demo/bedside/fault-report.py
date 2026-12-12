# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarise a fault-test.sh run as pass/fail checks for each kill -9 of the gateway.

Research and demo use only. Not for clinical use.

The log timestamps are only used to put events in order. Per the QNX licence, the report prints
no OS timer or IPC timing: only what happened, as counts and pass/fail.

    python3 fault-report.py <dir with kills.txt rtcore.log gateway.log consumer.jsonl [slm.log rtcore-pids.txt]>

With slm.log in the directory, the gateway was restarted by QNX's System Launch and Monitor
(qnxsdc.slm.xml); without it, by the fallback supervise.py.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TS = re.compile(r'^(\d\d):(\d\d):(\d\d)\.(\d{3}) (\w+) (.*)$')
# The RT core prints ALARM ACTIVE once a second; a missed line would leave a gap of about 2 s.
MAX_ALARM_GAP_S = 1.5


def secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_log(path: Path) -> list[tuple[float, str, str]]:
    out = []
    for line in path.read_text().splitlines():
        m = TS.match(line)
        if m:
            out.append((secs(*m.groups()[:4]), m.group(5), m.group(6)))
    return out


def first(events, after, pred):
    return next((e for e in events if e[0] >= after and pred(e)), None)


def main() -> int:
    d = Path(sys.argv[1])
    rt = parse_log(d / 'rtcore.log')
    gw = parse_log(d / 'gateway.log')
    cons = [json.loads(line) for line in (d / 'consumer.jsonl').read_text().splitlines() if line.startswith('{')]
    cons = [e for e in cons if 'mono' in e]
    slm_log = d / 'slm.log'
    slm = slm_log.read_text() if slm_log.exists() else None
    dev = d / 'devalarm.txt'
    dev_reads: dict[int, list[tuple[str, str]]] = {}
    if dev.exists():  # "<round> <when> <text>"
        for line in dev.read_text().splitlines():
            r_, when, *text = line.split()
            dev_reads.setdefault(int(r_), []).append((when, ' '.join(text)))
    pids = d / 'rtcore-pids.txt'
    rt_pids = dict(line.split() for line in pids.read_text().splitlines() if line.strip()) if pids.exists() else {}
    kills = []
    for line in (d / 'kills.txt').read_text().splitlines():
        r, mono, rest = line.split(' ', 2)
        m = TS.match(rest)
        kills.append((int(r), float(mono), secs(*m.groups()[:4]), re.search(r'pid (\d+)', rest).group(1)))

    who = 'SLM' if slm is not None else 'supervisor'
    checks = [
        (f'{who} saw the gateway exit (SIGKILL)', 'exit'),
        (f'{who} started a new gateway', 'spawn'),
        ('new gateway publishing on SDC again', 'up'),
        ('RT core noticed the silent gateway, kept running', 'silent'),
        ('RT core served the new gateway', 'polling'),
        ('local ALARM ACTIVE line every second, none missed', 'alarm_steady'),
        ('local alarm never switched off', 'alarm_never_off'),
        ('consumer saw the link drop', 'lost'),
        ('consumer reconnected by itself', 'connected'),
        ('alarm still on after reconnect', 'alarm_after'),
    ]
    # Under supervise.py rtcore has no pathspace ability, so no /dev/bedside: say so, don't fail on it.
    dev_na = dev.exists() and slm is None and all(t == 'MISSING' for rs in dev_reads.values() for _, t in rs)
    if dev.exists() and not dev_na:
        checks.append(('cat /dev/bedside/alarm read ACTIVE before, during and after the kill', 'dev_alarm'))
    results = []
    print('Fault isolation: kill -9 of the SDC gateway while the tachycardia alarm is on')
    print('QNX 8.0.5 x86_64 (Quick Start image, QEMU/KVM) -> WSL2 Ubuntu consumer, same bridge')
    print('Gateway restarted by: ' + ('QNX System Launch and Monitor (slm, qnxsdc.slm.xml)' if slm is not None
                                       else 'supervise.py (fallback)'))
    print('Per the QNX licence, no OS timer or IPC timing is reported, only pass/fail.\n')
    for i, (r, mono, t_kill, pid) in enumerate(kills):
        t_next = kills[i + 1][2] if i + 1 < len(kills) else float('inf')
        if slm is not None:  # SLM's own messages carry no timestamp: match the killed pid instead
            exit_ = re.search(rf"Component 'gateway' \(pid {pid}\) terminated by uncaught signal 9\b", slm)
            spawn = first(gw, t_kill, lambda e: e[1] == 'gateway' and re.match(r'START pid=(?!%s\b)\d+' % pid, e[2]))
        else:
            exit_ = first(gw, t_kill, lambda e: e[1] == 'supervise' and f'EXIT pid={pid}' in e[2])
            spawn = first(gw, t_kill, lambda e: e[1] == 'supervise' and 'SPAWN' in e[2])
        up = first(gw, t_kill, lambda e: e[1] == 'gateway' and 'PROVIDER_UP' in e[2])
        silent = first(rt, t_kill, lambda e: 'GATEWAY SILENT' in e[2])
        polling = first(rt, t_kill, lambda e: 'GATEWAY POLLING again' in e[2])
        win_end = min(t_next, (polling[0] if polling else t_kill) + 5)
        active = [e[0] for e in rt if t_kill - 3 <= e[0] <= win_end and 'ALARM ACTIVE' in e[2]]
        gaps = [b - a for a, b in zip(active, active[1:])]
        alarm_off = [e for e in rt if t_kill <= e[0] <= win_end and 'ALARM OFF' in e[2]]

        ev = [e for e in cons if e['mono'] >= mono]
        lost = next((e for e in ev if e.get('type') == 'link' and e['state'] == 'lost'), None)
        conn = next((e for e in ev if lost and e['mono'] >= lost['mono'] and e.get('type') == 'link' and e['state'] == 'connected'), None)
        alarm = next((e for e in ev if conn and e['mono'] >= conn['mono'] - 0.01 and e.get('type') == 'alarm'), None)

        ok = {
            'exit': exit_ is not None, 'spawn': spawn is not None, 'up': up is not None,
            'silent': silent is not None, 'polling': polling is not None,
            'alarm_steady': len(active) >= 3 and all(g < MAX_ALARM_GAP_S for g in gaps),
            'alarm_never_off': not alarm_off,
            'lost': lost is not None, 'connected': conn is not None,
            'alarm_after': bool(alarm and alarm['state'] == 'on'),
        }
        if dev.exists() and not dev_na:
            reads = dev_reads.get(r, [])
            whens = {w for w, _ in reads}
            ok['dev_alarm'] = ({'before', 'during-kill', 'during-link-lost', 'after'} <= whens
                               and all(t == 'ACTIVE' for _, t in reads))
        results.append(ok)
        print(f'--- round {r}: kill -9 gateway')
        for label, key in checks:
            print(f'  {"PASS" if ok[key] else "FAIL"}  {label}')

    print(f'\n=== summary over {len(results)} kills')
    for label, key in checks:
        print(f'  {sum(x[key] for x in results)}/{len(results)}  {label}')
    if dev_na:
        print('  n/a   /dev/bedside not attached: rtcore has no pathspace ability under supervise.py')
    rt_same = bool(rt_pids) and rt_pids.get('before') == rt_pids.get('after')
    if rt_pids:
        print(f'  {"PASS" if rt_same else "FAIL"}  RT core: the same process before the first kill and after the last')
    passed = bool(results) and all(all(x.values()) for x in results) and (rt_same or not rt_pids)
    print('\nRESULT', 'PASS' if passed else 'FAIL',
          f'({len(results)}/{len(results)} kills recovered; the local alarm never stopped or skipped a beat)'
          if passed else '')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
