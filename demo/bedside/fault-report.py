# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarise a fault-test.sh run: what happened on QNX and on WSL after each kill -9 of the gateway.

Research and demo use only. Not for clinical use.

QNX intervals use the QNX clock (log timestamps, chrony-synced). WSL intervals use WSL's
CLOCK_MONOTONIC ("mono" in consumer.jsonl), measured from just before the ssh that sends the kill,
so they include ~0.1-0.3 s of ssh setup; WSL's clock also runs ~2% fast on this machine.
No interval mixes the two clocks.

    python3 fault-report.py <dir with kills.txt rtcore.log gateway.log consumer.jsonl>
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

TS = re.compile(r'^(\d\d):(\d\d):(\d\d)\.(\d{3}) (\w+) (.*)$')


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
    cons = [e for e in cons if "mono" in e]
    kills = []
    for line in (d / 'kills.txt').read_text().splitlines():
        r, mono, rest = line.split(' ', 2)
        m = TS.match(rest)
        kills.append((int(r), float(mono), secs(*m.groups()[:4]), re.search(r'pid (\d+)', rest).group(1)))

    rows = []
    print('Fault isolation: kill -9 of the SDC gateway while the tachycardia alarm is on')
    print('QNX 8.0.5 x86_64 (Quick Start image, QEMU/KVM) -> WSL2 Ubuntu consumer, same bridge\n')
    for i, (r, mono, t_kill, pid) in enumerate(kills):
        t_next = kills[i + 1][2] if i + 1 < len(kills) else float('inf')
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
        disc = next((e for e in ev if lost and e['mono'] >= lost['mono'] and e.get('event') == 'discovered'), None)
        conn = next((e for e in ev if lost and e['mono'] >= lost['mono'] and e.get('type') == 'link' and e['state'] == 'connected'), None)
        met = next((e for e in ev if conn and e['mono'] >= conn['mono'] and e.get('type') == 'metrics'), None)
        alarm = next((e for e in ev if conn and e['mono'] >= conn['mono'] - 0.01 and e.get('type') == 'alarm'), None)

        def dq(e):  # QNX interval from the kill
            return round(e[0] - t_kill, 2) if e else None

        def dw(e):  # WSL interval from just before the kill was sent
            return round(e['mono'] - mono, 2) if e else None

        row = {
            'round': r,
            'qnx_supervisor_saw_exit_s': dq(exit_), 'qnx_respawned_s': dq(spawn), 'qnx_provider_up_s': dq(up),
            'qnx_rtcore_saw_silence_s': dq(silent), 'qnx_rtcore_polled_again_s': dq(polling),
            'qnx_alarm_active_lines': len(active), 'qnx_alarm_max_gap_s': round(max(gaps), 3) if gaps else None,
            'qnx_alarm_off_during_outage': len(alarm_off),
            'wsl_link_lost_s': dw(lost), 'wsl_rediscovered_s': dw(disc), 'wsl_connected_s': dw(conn),
            'wsl_first_metrics_s': dw(met),
            'wsl_alarm_after_reconnect': alarm['state'] if alarm else None,
        }
        rows.append(row)
        print(f'--- round {r}: kill -9 gateway pid {pid}')
        for k, v in row.items():
            if k != 'round':
                print(f'  {k:32s} {v}')
        print(f'  exit line: {exit_[2] if exit_ else "-"}')
        print(f'  up line:   {up[2][:110] if up else "-"}')

    def stat(key):
        vals = [x[key] for x in rows if isinstance(x[key], (int, float))]
        return f'min {min(vals)}  mean {statistics.mean(vals):.2f}  max {max(vals)}' if vals else '-'

    print('\n=== summary over', len(rows), 'kills (seconds after the kill)')
    for key in ('qnx_supervisor_saw_exit_s', 'qnx_provider_up_s', 'qnx_rtcore_polled_again_s',
                'qnx_alarm_max_gap_s', 'wsl_link_lost_s', 'wsl_connected_s', 'wsl_first_metrics_s'):
        print(f'  {key:32s} {stat(key)}')
    ok = all(x['qnx_alarm_off_during_outage'] == 0 and x['qnx_alarm_max_gap_s'] is not None
             and x['qnx_alarm_max_gap_s'] < 1.2 and x['wsl_connected_s'] is not None
             and x['wsl_alarm_after_reconnect'] == 'on' for x in rows)
    print('\nRESULT', 'PASS' if ok else 'FAIL',
          '(local alarm never stopped or skipped a beat; gateway restarted; consumer reconnected with the alarm on)'
          if ok else '')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
