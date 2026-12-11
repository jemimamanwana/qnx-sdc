# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-FileCopyrightText: 2026 Draeger
# SPDX-License-Identifier: GPL-3.0-or-later AND MIT
#
# The SdcProvider setup follows sdc11073's tutorial/provider/provider.py
# (MIT, Copyright (c) 2026 Draeger; see THIRD_PARTY_NOTICES.md).
"""qnx-sdc SDC gateway: publishes the RT core's vitals and alarm as an IEEE 11073 SDC provider.

Research and demo use only. Not for clinical use.

A separate process from the RT core. It reads snapshots over QNX message passing
(name_open + MsgSend, via ctypes; layout in vitals.h) and writes them into the MDIB of an
unmodified Draeger sdc11073 provider. If this process dies, the RT core and its local alarm keep
running; supervise.py restarts it, and because the EPR is fixed, consumers find the same device again.

    python3 gateway.py --adapter vtnet0 [--poll-hz 4] [--pidfile /tmp/qnxsdc-gateway.pid]
"""

from __future__ import annotations

import argparse
import ctypes
import logging
import os
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path

T_START = time.time()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import qnx_compat  # noqa: E402  (QNX CPython workarounds; must run before asyncio I/O)

from sdc11073.location import SdcLocation  # noqa: E402
from sdc11073.loghelper import basic_logging_setup  # noqa: E402
from sdc11073.mdib import ProviderMdib  # noqa: E402
from sdc11073.provider import SdcProvider  # noqa: E402
from sdc11073.wsdiscovery import WSDiscoverySingleAdapter  # noqa: E402
from sdc11073.xml_types import pm_types  # noqa: E402
from sdc11073.xml_types.dpws_types import ThisDeviceType, ThisModelType  # noqa: E402

EPR = uuid.uuid5(uuid.UUID('{4b1d0c2e-2f7a-4a8e-9a55-0c0ffee11073}'), 'qnx-sdc-bedside')
VITALS_NAME = b'qnxsdc-vitals'
VITALS_MSG_GET = 0x5D01
VITALS_VERSION = 1
METRICS = ('hr', 'spo2', 'nibp.sys', 'nibp.dia', 'nibp.map')


class VitalsSnapshot(ctypes.Structure):  # mirrors struct VitalsSnapshot in vitals.h
    _fields_ = [
        ('t_ms', ctypes.c_uint64), ('nibp_t_ms', ctypes.c_uint64), ('alarm_t_ms', ctypes.c_uint64),
        ('version', ctypes.c_uint32), ('seq', ctypes.c_uint32),
        ('hr', ctypes.c_float), ('spo2', ctypes.c_float),
        ('nibp_sys', ctypes.c_float), ('nibp_dia', ctypes.c_float), ('nibp_map', ctypes.c_float),
        ('alarm_on', ctypes.c_uint32), ('alarm_text', ctypes.c_char * 64),
    ]


class VitalsRequest(ctypes.Structure):
    _fields_ = [('type', ctypes.c_uint16), ('subtype', ctypes.c_uint16)]


assert ctypes.sizeof(VitalsSnapshot) == 120


def log(msg: str) -> None:
    t = time.time()
    print(f'{time.strftime("%H:%M:%S", time.gmtime(t))}.{int(t * 1000) % 1000:03d} gateway {msg}', flush=True)


class VitalsLink:
    """Client side of the RT core's channel: name_open + MsgSend from libc."""

    def __init__(self) -> None:
        # Not CDLL('libc.so'): on the 8.0.5 Quick Start image the process runs on the boot image's
        # /proc/boot/libc.so.6, while libc.so resolves to a different /usr/lib/libc.so.6; loading
        # that second libc segfaults. CDLL(None) looks symbols up in the libc already loaded.
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.libc.name_open.argtypes = [ctypes.c_char_p, ctypes.c_int]
        self.libc.name_open.restype = ctypes.c_int
        self.libc.name_close.argtypes = [ctypes.c_int]
        self.libc.MsgSend.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        self.libc.MsgSend.restype = ctypes.c_long
        self.coid = -1
        self.req = VitalsRequest(VITALS_MSG_GET, 0)

    def get(self) -> VitalsSnapshot | None:
        if self.coid == -1:
            self.coid = self.libc.name_open(VITALS_NAME, 0)
            if self.coid == -1:
                return None
        snap = VitalsSnapshot()
        rc = self.libc.MsgSend(self.coid, ctypes.byref(self.req), ctypes.sizeof(self.req),
                               ctypes.byref(snap), ctypes.sizeof(snap))
        if rc == -1:
            log(f'MsgSend failed: {os.strerror(ctypes.get_errno())}; reconnecting to RT core')
            self.libc.name_close(self.coid)
            self.coid = -1
            return None
        return snap if snap.version == VITALS_VERSION else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--adapter', default='vtnet0')
    ap.add_argument('--mdib', default=str(Path(__file__).with_name('mdib.xml')))
    ap.add_argument('--poll-hz', type=float, default=4.0)
    ap.add_argument('--pidfile', default='/tmp/qnxsdc-gateway.pid')
    args = ap.parse_args()
    Path(args.pidfile).write_text(str(os.getpid()))
    log(f'START pid={os.getpid()} imports={time.time() - T_START:.2f}s')

    basic_logging_setup(level=logging.WARNING)
    link = VitalsLink()
    with WSDiscoverySingleAdapter(args.adapter) as discovery:
        mdib = ProviderMdib.from_mdib_file(args.mdib)
        provider = SdcProvider(
            ws_discovery=discovery,
            epr=EPR,
            this_model=ThisModelType(
                manufacturer='qnx-sdc (research demo, not for clinical use)',
                manufacturer_url='https://github.com/jemimamanwana/qnx-sdc',
                model_name='QNX bedside monitor',
                model_number='0.2',
                model_url='https://github.com/jemimamanwana/qnx-sdc',
                presentation_url='https://github.com/jemimamanwana/qnx-sdc',
            ),
            this_device=ThisDeviceType(friendly_name='QNX bedside monitor', firmware_version='0.2', serial_number='0001'),
            device_mdib_container=mdib,
        )
        provider.start_all(start_rtsample_loop=False)
        provider.set_location(SdcLocation(fac='HOSP', poc='OR1', bed='BED01'))
        with mdib.metric_state_transaction() as tr:
            for h in METRICS:
                st = tr.get_state(h)
                st.mk_metric_value()
                st.ActivationState = pm_types.ComponentActivation.ON
                st.MetricValue.Validity = pm_types.MeasurementValidity.VALID
        with mdib.alert_state_transaction() as tr:
            for h in ('asy.mds0', 'ac.tachy', 'as.tachy.aud'):
                tr.get_state(h).ActivationState = pm_types.AlertActivation.ON
        log(f'PROVIDER_UP epr={EPR.urn} adapter={args.adapter} startup={time.time() - T_START:.2f}s '
            f'qnx_compat={qnx_compat.applied}')

        period = 1.0 / args.poll_hz
        last_nibp, last_alarm, published, waiting_logged = 0, None, 0, False
        try:
            while True:
                t_next = time.monotonic() + period
                snap = link.get()
                if snap is None:
                    if not waiting_logged:
                        log('RT core not reachable; waiting')
                        waiting_logged = True
                else:
                    if waiting_logged:
                        log('RT core reachable')
                        waiting_logged = False
                    with mdib.metric_state_transaction() as tr:
                        tr.get_state('hr').MetricValue.Value = Decimal(round(snap.hr))
                        tr.get_state('spo2').MetricValue.Value = Decimal(round(snap.spo2))
                        if snap.nibp_t_ms and snap.nibp_t_ms != last_nibp:
                            for h, v in (('nibp.sys', snap.nibp_sys), ('nibp.dia', snap.nibp_dia), ('nibp.map', snap.nibp_map)):
                                tr.get_state(h).MetricValue.Value = Decimal(round(v))
                            last_nibp = snap.nibp_t_ms
                    published += 1
                    alarm = bool(snap.alarm_on)
                    if alarm != last_alarm:
                        with mdib.alert_state_transaction() as tr:
                            tr.get_state('ac.tachy').Presence = alarm
                            tr.get_state('as.tachy.aud').Presence = (
                                pm_types.AlertSignalPresence.ON if alarm else pm_types.AlertSignalPresence.OFF)
                        log(f'ALARM {"ON " if alarm else "OFF"} published ({snap.alarm_text.decode() or "-"})')
                        last_alarm = alarm
                time.sleep(max(0.0, t_next - time.monotonic()))
        except KeyboardInterrupt:
            pass
        finally:
            provider.stop_all()
    log(f'DOWN published={published}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
