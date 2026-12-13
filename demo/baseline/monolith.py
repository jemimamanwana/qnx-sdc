# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-FileCopyrightText: 2026 Draeger
# SPDX-License-Identifier: GPL-3.0-or-later AND MIT
#
# The SdcProvider setup follows sdc11073's tutorial/provider/provider.py, as gateway.py does
# (MIT, Copyright (c) 2026 Draeger; see THIRD_PARTY_NOTICES.md).
"""Baseline for comparison only: the bedside alarm and the SDC provider in ONE process.

Research and demo use only. Not for clinical use.

This is the design the bedside monitor avoids. The tachycardia alarm and an unmodified Draeger
sdc11073 provider share one Python process, so anything that kills the network side kills the
alarm too. baseline-test.sh kills it the same way the fault test kills the split gateway.

The alarm logic is copied from demo/bedside/rtcore.cpp, so both sides raise the same alarm:
  - thresholds:     rtcore.cpp L55-56   (HR > 120/min, for >= 2 s)
  - patient model:  rtcore.cpp L111-132 (same deterministic simulated patient)
  - alarm latch:    rtcore.cpp L134-155 (ON after 2 s above 120, OFF after 2 s at or below)
  - output:         rtcore.cpp L366-369 (one "ALARM ACTIVE" line a second while the alarm is on)
It runs at normal priority with a sleep-based period (Python has no QNX timer pulses).

On a restart (SLM restarts it, like the gateway) the simulated patient carries on where it was,
from --t0-file: a real patient's heart rate doesn't reset when the software does. That is the
fair choice for the monolith: it can raise the alarm again as soon as it has watched 2 s of HR.

    python3 monolith.py --adapter vtnet0 --pidfile /tmp/qnxsdc/monolith.pid \
        --t0-file /tmp/qnxsdc/monolith.t0 [--cycle 600 --tachy-at 20 --tachy-for 300]
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import sys
import threading
import time
import uuid
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import qnx_compat  # noqa: E402  (QNX CPython workarounds; must run before asyncio I/O)

from sdc11073.location import SdcLocation  # noqa: E402
from sdc11073.loghelper import basic_logging_setup  # noqa: E402
from sdc11073.mdib import ProviderMdib  # noqa: E402
from sdc11073.provider import SdcProvider  # noqa: E402
from sdc11073.wsdiscovery import WSDiscoverySingleAdapter  # noqa: E402
from sdc11073.xml_types import pm_types  # noqa: E402
from sdc11073.xml_types.dpws_types import ThisDeviceType, ThisModelType  # noqa: E402

EPR = uuid.uuid5(uuid.UUID('{4b1d0c2e-2f7a-4a8e-9a55-0c0ffee11073}'), 'qnx-sdc-monolith-baseline')
METRICS = ('hr', 'spo2', 'nibp.sys', 'nibp.dia', 'nibp.map')

K_HR_LIMIT = 120.0      # rtcore.cpp L55
K_ALARM_DELAY_S = 2.0   # rtcore.cpp L56


def log(msg: str) -> None:  # same line format as rtcore.cpp L78
    t = time.time()
    print(f'{time.strftime("%H:%M:%S", time.gmtime(t))}.{int(t * 1000) % 1000:03d} monolith {msg}', flush=True)


class Patient:  # rtcore.cpp L111-132, line for line
    def __init__(self, a, t: float) -> None:
        self.hr, self.spo2 = 72.0, 98.0
        self.nibp_sys = self.nibp_dia = self.nibp_map = 0.0
        self.nibp_t = 0
        self.next_nibp_s = 2.0
        if t > 0:  # resuming after a restart: the patient is where the curve says, not back at 72
            tachy = self.tachy(t, a)
            self.hr = (138 if tachy else 72) + 2.0 * math.sin(2 * math.pi * t / 7.0)
            self.spo2 = (95.0 if tachy else 97.6) + 0.7 * math.sin(2 * math.pi * t / 23.0)
            self.next_nibp_s = t

    @staticmethod
    def tachy(t: float, a) -> bool:
        phase = math.fmod(t, a.cycle)
        return a.tachy_at <= phase < a.tachy_at + a.tachy_for

    def step(self, t: float, dt: float, a) -> None:
        tachy = self.tachy(t, a)
        hr_target = (138 if tachy else 72) + 2.0 * math.sin(2 * math.pi * t / 7.0)
        self.hr += (hr_target - self.hr) * (1 - math.exp(-dt / 1.5))
        spo2_target = (95.0 if tachy else 97.6) + 0.7 * math.sin(2 * math.pi * t / 23.0)
        self.spo2 += (spo2_target - self.spo2) * (1 - math.exp(-dt / 3.0))
        if t >= self.next_nibp_s:
            self.nibp_sys = round((134 if tachy else 120) + 4 * math.sin(t / 31.0))
            self.nibp_dia = round((86 if tachy else 79) + 3 * math.sin(t / 17.0))
            self.nibp_map = round((self.nibp_sys + 2 * self.nibp_dia) / 3)
            self.nibp_t = int(time.time() * 1000)
            self.next_nibp_s += 30


class Alarm:  # rtcore.cpp L134-155, line for line
    def __init__(self) -> None:
        self.on, self.above_s, self.below_s, self.text = False, 0.0, 0.0, ''

    def step(self, hr: float, dt: float) -> int:
        if hr > K_HR_LIMIT:
            self.above_s += dt
            self.below_s = 0
        else:
            self.below_s += dt
            self.above_s = 0
        if not self.on and self.above_s >= K_ALARM_DELAY_S - 1e-6:
            self.on = True
            self.text = f'HR {round(hr)} > {int(K_HR_LIMIT)} for {K_ALARM_DELAY_S:g} s'
            return +1
        if self.on and self.below_s >= K_ALARM_DELAY_S - 1e-6:
            self.on, self.text = False, ''
            return -1
        if self.on:
            self.text = f'HR {round(hr)} > {int(K_HR_LIMIT)} for {K_ALARM_DELAY_S:g} s'
        return 0


def alarm_loop(a, pt: Patient, alarm: Alarm, t_start: float, state: dict) -> None:
    dt = a.period_us / 1e6
    per_sec = max(1, round(1.0 / dt))
    seq = 0
    deadline = time.monotonic()
    while True:
        deadline += dt
        time.sleep(max(0.0, deadline - time.monotonic()))
        seq += 1
        t = t_start + seq * dt
        pt.step(t, dt, a)
        change = alarm.step(pt.hr, dt)
        if change > 0:
            log(f'ALARM ON  tachycardia: {alarm.text}')
        if change < 0:
            log(f'ALARM OFF hr={round(pt.hr)}')
        state.update(hr=pt.hr, spo2=pt.spo2, nibp=(pt.nibp_sys, pt.nibp_dia, pt.nibp_map), nibp_t=pt.nibp_t,
                     alarm=alarm.on, text=alarm.text)
        if seq % per_sec == 0:  # once a second, as rtcore.cpp L366-369
            if alarm.on:
                log(f'ALARM ACTIVE {alarm.text} (same process as the SDC provider)')
            else:
                log(f'tick hr={round(pt.hr)} spo2={round(pt.spo2)}')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--adapter', default='vtnet0')
    ap.add_argument('--mdib', default=str(Path(__file__).resolve().parent.parent / 'bedside' / 'mdib.xml'))
    ap.add_argument('--pidfile', default='/tmp/qnxsdc/monolith.pid')
    ap.add_argument('--t0-file', default='/tmp/qnxsdc/monolith.t0')
    ap.add_argument('--cycle', type=float, default=120)
    ap.add_argument('--tachy-at', type=float, default=30)
    ap.add_argument('--tachy-for', type=float, default=40)
    ap.add_argument('--period-us', type=int, default=100000)
    ap.add_argument('--poll-hz', type=float, default=4.0)
    a = ap.parse_args()
    Path(a.pidfile).write_text(str(os.getpid()))
    t0f = Path(a.t0_file)
    if not t0f.exists():
        t0f.write_text(repr(time.time()))
    t_start = max(0.0, time.time() - float(t0f.read_text()))
    log(f'START pid={os.getpid()} resume={"yes" if t_start > 0.5 else "no"}')

    pt, alarm, state = Patient(a, t_start), Alarm(), {}
    # The alarm starts before the provider: as generous to the monolith as it can be.
    threading.Thread(target=alarm_loop, args=(a, pt, alarm, t_start, state), daemon=True).start()

    basic_logging_setup(level=logging.WARNING)
    with WSDiscoverySingleAdapter(a.adapter) as discovery:
        mdib = ProviderMdib.from_mdib_file(a.mdib)
        provider = SdcProvider(
            ws_discovery=discovery,
            epr=EPR,
            this_model=ThisModelType(
                manufacturer='qnx-sdc (research demo, not for clinical use)',
                manufacturer_url='https://github.com/jemimamanwana/qnx-sdc',
                model_name='Monolith baseline (alarm + SDC in one process)',
                model_number='0.2',
                model_url='https://github.com/jemimamanwana/qnx-sdc',
                presentation_url='https://github.com/jemimamanwana/qnx-sdc',
            ),
            this_device=ThisDeviceType(friendly_name='Monolith baseline', firmware_version='0.2', serial_number='0002'),
            device_mdib_container=mdib,
        )
        provider.start_all(start_rtsample_loop=False)
        provider.set_location(SdcLocation(fac='HOSP', poc='OR1', bed='BED02'))
        with mdib.metric_state_transaction() as tr:
            for h in METRICS:
                st = tr.get_state(h)
                st.mk_metric_value()
                st.ActivationState = pm_types.ComponentActivation.ON
                st.MetricValue.Validity = pm_types.MeasurementValidity.VALID
        with mdib.alert_state_transaction() as tr:
            for h in ('asy.mds0', 'ac.tachy', 'as.tachy.aud'):
                tr.get_state(h).ActivationState = pm_types.AlertActivation.ON
        log(f'PROVIDER_UP epr={EPR.urn} adapter={a.adapter} qnx_compat={qnx_compat.applied}')

        period, last_nibp, last_alarm = 1.0 / a.poll_hz, 0, None
        try:
            while True:
                t_next = time.monotonic() + period
                s = dict(state)
                if s:
                    with mdib.metric_state_transaction() as tr:
                        tr.get_state('hr').MetricValue.Value = Decimal(round(s['hr']))
                        tr.get_state('spo2').MetricValue.Value = Decimal(round(s['spo2']))
                        if s['nibp_t'] and s['nibp_t'] != last_nibp:
                            for h, v in zip(('nibp.sys', 'nibp.dia', 'nibp.map'), s['nibp']):
                                tr.get_state(h).MetricValue.Value = Decimal(round(v))
                            last_nibp = s['nibp_t']
                    if s['alarm'] != last_alarm:
                        with mdib.alert_state_transaction() as tr:
                            tr.get_state('ac.tachy').Presence = s['alarm']
                            tr.get_state('as.tachy.aud').Presence = (
                                pm_types.AlertSignalPresence.ON if s['alarm'] else pm_types.AlertSignalPresence.OFF)
                        log(f'ALARM {"ON " if s["alarm"] else "OFF"} published ({s["text"] or "-"})')
                        last_alarm = s['alarm']
                time.sleep(max(0.0, t_next - time.monotonic()))
        except KeyboardInterrupt:
            pass
        finally:
            provider.stop_all()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
