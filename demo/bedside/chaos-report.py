# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarise a chaos-test.sh run as pass/fail, and show that the checks can fail.

Research and demo use only. Not for clinical use.

    python3 chaos-report.py <work dir>              exit 0 = PASS
    python3 chaos-report.py --doctored <work dir>   runs the same checks on doctored copies of the
                                                    logs; exit 0 only if every doctored copy FAILS

Timestamps are only used to put events in order. Per the QNX licence, the report prints no OS timer
or IPC timing: counts and pass/fail only.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

TS = re.compile(r'^(\d\d):(\d\d):(\d\d)\.(\d{3}) (\w+) (.*)$')
HMS = re.compile(r'(\d\d):(\d\d):(\d\d)\.(\d{3})')
MAX_ALARM_GAP_S = 1.5  # ticks come once a second; one missed tick leaves a gap of about 2 s
SIGNAL = {'kill9': 9, 'segv': 11}
# A SIGSTOPped QNX process: threads that would run user code show STOPPED. A thread blocked in the
# kernel (REPLY, SEM, NANOSLEEP, ...) keeps that state, can't run user code, and turns STOPPED when it
# unblocks. A thread is only ever STOPPED in a process that was stopped and not yet continued. So
# "really stopped" = at least one thread STOPPED and none RUNNING or READY, at the start and the end
# of the hold. (rtcore's GATEWAY SILENT line confirms it independently: the polling thread stopped.)
RUNNABLE = {'RUNNING', 'READY'}


def secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def t_of(text: str) -> float:
    return secs(*HMS.search(text).groups())


def parse_log(path: Path):
    out = []
    for line in path.read_text(errors='replace').splitlines():
        m = TS.match(line)
        if m:
            out.append((secs(*m.groups()[:4]), m.group(6)))
    return out


def evaluate(d: Path):
    rt = parse_log(d / 'rtcore.log')
    slm = (d / 'slm.log').read_text(errors='replace')
    pids = dict(line.split() for line in (d / 'rtcore-pids.txt').read_text().splitlines() if line.strip())
    faults: dict[int, dict] = {}
    end_mono = None
    for line in (d / 'faults.txt').read_text().splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == 'PLAN':
            faults[int(p[1])] = {'kind': p[2], 'dev': [], 'states': []}
        elif p[0] == 'FAULT':
            faults[int(p[1])].update(pid=p[3], t=t_of(p[4]))
        elif p[0] == 'DEV':
            faults[int(p[1])]['dev'].append((p[2], ' '.join(p[3:])))
        elif p[0] == 'STATE':
            faults[int(p[1])]['states'].append((p[2], p[4]))
        elif p[0] == 'CONT':
            faults[int(p[1])]['t_cont'] = t_of(p[3])
        elif p[0] == 'UP':
            faults[int(p[1])].update(up_pid=p[2], t_up=t_of(p[3]))
        elif p[0] == 'ENDMARK':
            end_mono = float(p[1])

    per = []
    order = sorted(faults.items())
    for i, f in order:
        kind, pid = f['kind'], f.get('pid')
        ok: dict[str, bool] = {'injected': pid is not None, 'recovered': 'up_pid' in f}
        ok['dev'] = len(f['dev']) >= 2 and all(text == 'ACTIVE' for _, text in f['dev'])
        if kind == 'stop':
            whens = {w for w, _ in f['states']}
            st = dict(f['states'])
            start, end = st.get('stop-start', '-').split(','), st.get('stop-end', '-').split(',')
            ok['stopped'] = ({'stop-start', 'stop-end'} <= whens
                             and 'STOPPED' in start and not RUNNABLE & set(start)
                             and 'STOPPED' in end and not RUNNABLE & set(end))
            t0, t1 = f.get('t', 0), f.get('t_cont', 0)
            ok['silent_seen'] = any(t0 <= t <= t1 and 'GATEWAY SILENT' in x for t, x in rt)
            ok['same_gateway'] = f.get('up_pid') == pid  # SLM did not restart a hung (live) gateway
            # Any SLM death line for this pid must belong to a LATER kill9/segv fault on the same pid.
            deaths = sorted(int(s) for s in re.findall(
                rf"Component 'gateway' \(pid {pid}\) terminated by uncaught signal (\d+)", slm))
            later = sorted(SIGNAL[g['kind']] for j, g in order if j > i and g.get('pid') == pid and g['kind'] != 'stop')
            ok['no_restart'] = deaths == later
        else:
            ok['slm_saw_death'] = bool(re.search(
                rf"Component 'gateway' \(pid {pid}\) terminated by uncaught signal {SIGNAL[kind]}\b", slm))
            ok['new_gateway'] = 'up_pid' in f and f['up_pid'] != pid
        per.append((i, kind, ok))

    # The whole run, from just before the first fault to just after the last recovery.
    starts = [f['t'] for f in faults.values() if 't' in f]
    ends = [f.get('t_up', f.get('t', 0)) for f in faults.values()]
    t_a, t_b = (min(starts) - 3, max(ends) + 3) if starts else (0, 0)
    ticks = [t for t, x in rt if t_a <= t <= t_b and x.startswith('ALARM ACTIVE')]
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    expected = round(ticks[-1] - ticks[0]) + 1 if ticks else 0
    alarm_off = [x for t, x in rt if t_a <= t <= t_b and x.startswith('ALARM OFF')]

    cons = [json.loads(line) for line in (d / 'consumer.jsonl').read_text().splitlines() if line.startswith('{')]
    after = [e for e in cons if end_mono is not None and e.get('mono', 0) >= end_mono]
    links = [e['state'] for e in cons if e.get('type') == 'link']
    alarms = [e['state'] for e in cons if e.get('type') == 'alarm']
    metrics_after = [e for e in after if e.get('type') == 'metrics' and e.get('hr', 0) > 120]
    publishing = len(metrics_after) >= 4 and (not links or links[-1] == 'connected') and bool(alarms) and alarms[-1] == 'on'

    glob = {
        'ticks': bool(ticks) and len(ticks) == expected and all(g < MAX_ALARM_GAP_S for g in gaps),
        'never_off': not alarm_off,
        'rtcore_same': bool(pids.get('before')) and pids.get('before') == pids.get('after'),
        'publishing': publishing,
    }
    counts = {'ticks': (len(ticks), expected)}
    return per, glob, counts


LABELS = {
    'injected': 'fault injected (the gateway process existed)',
    'recovered': 'gateway serving the RT core again afterwards',
    'dev': 'cat /dev/bedside/alarm read ACTIVE at every read',
    'stopped': 'while held, pidin showed the gateway stopped (threads STOPPED, none RUNNING or READY)',
    'silent_seen': 'RT core noticed the silent gateway and kept running',
    'same_gateway': 'after SIGCONT the same gateway carried on (no restart for a hang)',
    'no_restart': 'SLM did not report the held gateway as dead (it saw no death, so it restarted nothing)',
    'slm_saw_death': 'SLM saw the gateway die by that signal',
    'new_gateway': 'SLM started a new gateway',
}
GLOBAL = {
    'ticks': 'every once-a-second local ALARM ACTIVE tick present, none missed',
    'never_off': 'local alarm never switched off',
    'rtcore_same': 'RT core: the same process before the first fault and after the last',
    'publishing': 'at the end, the gateway was publishing on SDC again (Linux consumer: link up, HR, alarm on)',
}


def report(d: Path) -> int:
    per, glob, counts = evaluate(d)
    kinds = {'kill9': 'kill -9', 'segv': 'kill -SEGV', 'stop': 'SIGSTOP, held, then SIGCONT'}
    print(f'Chaos test: {len(per)} random faults on the SDC gateway while the tachycardia alarm is on')
    print('QNX 8.0.5 x86_64 (Quick Start image, QEMU/KVM); gateway under QNX SLM (repair: restart)')
    print('Per the QNX licence, no OS timer or IPC timing is reported, only counts and pass/fail.')
    print('Note: SLM restarts a gateway that dies, not one that hangs. A held (SIGSTOPped) gateway stays')
    print('hung until SIGCONT, and its SDC output stops meanwhile; rtcore is unaffected, because it only')
    print('MsgReply()s, which never waits on the client.\n')
    for i, kind, ok in per:
        bad = [LABELS[k] for k, v in ok.items() if not v]
        print(f'  fault {i:2d} {kinds[kind]:28s} {"PASS" if not bad else "FAIL: " + "; ".join(bad)}')
    print('\n=== per kind')
    for kind in kinds:
        rows = [ok for _, k, ok in per if k == kind]
        if not rows:
            continue
        print(f'  {kinds[kind]}: {len(rows)} faults')
        for key in rows[0]:
            print(f'    {sum(r[key] for r in rows)}/{len(rows)}  {LABELS[key]}')
    print('\n=== whole run')
    for key, label in GLOBAL.items():
        extra = f' ({counts["ticks"][0]}/{counts["ticks"][1]})' if key == 'ticks' else ''
        print(f'  {"PASS" if glob[key] else "FAIL"}  {label}{extra}')
    passed = bool(per) and all(all(ok.values()) for _, _, ok in per) and all(glob.values())
    print('\nRESULT', 'PASS' if passed else 'FAIL')
    return 0 if passed else 1


def doctored(d: Path) -> int:
    """Each doctoring breaks one thing; the checks must catch every one of them."""
    def sub1(path: Path, pattern: str, repl, flags=re.M):
        text, n = re.subn(pattern, repl, path.read_text(), count=1, flags=flags)
        if not n:
            raise LookupError
        path.write_text(text)

    def drop_mid_tick(w: Path):  # the first ALARM ACTIVE tick after the middle fault
        f = [t_of(x.split()[4]) for x in (w / 'faults.txt').read_text().splitlines() if x.startswith('FAULT ')]
        t_mid = f[len(f) // 2]
        lines = (w / 'rtcore.log').read_text().splitlines(keepends=True)
        k = next(k for k, x in enumerate(lines) if ' ALARM ACTIVE ' in x and TS.match(x)
                 and secs(*TS.match(x).groups()[:4]) > t_mid)
        del lines[k]
        (w / 'rtcore.log').write_text(''.join(lines))

    def dev_ok(w: Path):
        sub1(w / 'faults.txt', r'^(DEV \d+ during-fault) ACTIVE$', r'\1 OK')

    def not_stopped(w: Path):
        sub1(w / 'faults.txt', r'^(STATE \d+ stop-end \d+ )STOPPED', r'\1READY')

    def never_stopped(w: Path):  # no thread STOPPED at all: the process was never stopped
        sub1(w / 'faults.txt', r'^(STATE \d+ stop-end \d+ )(\S+)$',
             lambda m: m[1] + m[2].replace('STOPPED', 'NANOSLEEP'))

    def rtcore_restarted(w: Path):
        sub1(w / 'rtcore-pids.txt', r'^after (\d+)', lambda m: f'after {int(m[1]) + 1}')

    def slm_line_gone(w: Path):
        sub1(w / 'slm.log', r"^.*terminated by uncaught signal (9|11).*\n", '')

    def not_publishing(w: Path):
        lines = (w / 'faults.txt').read_text().splitlines()
        end = next(float(x.split()[1]) for x in lines if x.startswith('ENDMARK'))
        keep = [x for x in (w / 'consumer.jsonl').read_text().splitlines()
                if not (x.startswith('{') and json.loads(x).get('mono', 0) >= end)]
        (w / 'consumer.jsonl').write_text('\n'.join(keep) + '\n')

    cases = [
        ('one ALARM ACTIVE line deleted from the middle of rtcore.log', drop_mid_tick),
        ('one /dev/bedside/alarm read changed from ACTIVE to OK', dev_ok),
        ('one held gateway: a thread shown READY instead of STOPPED', not_stopped),
        ('one held gateway: no thread STOPPED at the end of the hold (never really stopped)', never_stopped),
        ("rtcore's pid after the run changed (as if it had restarted)", rtcore_restarted),
        ("SLM's line for one gateway death deleted", slm_line_gone),
        ("the consumer's events after the last fault deleted (not publishing)", not_publishing),
    ]
    print('Chaos test, doctored inputs: each copy of the real logs has one thing broken, and must FAIL.\n')
    caught = applicable = 0
    for label, fn in cases:
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp) / 'w'
            shutil.copytree(d, w)
            try:
                fn(w)
                per, glob, _ = evaluate(w)
                passed = bool(per) and all(all(ok.values()) for _, _, ok in per) and all(glob.values())
                verdict = 'FAIL (caught)' if not passed else 'PASS (NOT caught)'
            except (StopIteration, IndexError, LookupError):
                passed, verdict = None, 'n/a (nothing to doctor in this run)'
        caught += passed is False
        applicable += passed is not None
        print(f'  {verdict:22s} {label}')
    print(f'\n{caught}/{applicable} doctored copies caught')
    ok = applicable > 0 and caught == applicable
    print('RESULT', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    if sys.argv[1] == '--doctored':
        raise SystemExit(doctored(Path(sys.argv[2])))
    raise SystemExit(report(Path(sys.argv[1])))
