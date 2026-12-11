# SPDX-FileCopyrightText: 2026 Draeger
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: MIT
#
# Copyright (c) 2026 Draeger
# Modifications Copyright (c) 2026 Jemima Manwana
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""Smoke-test SDC consumer for the WSL side (end-to-end GO test).

Unmodified Draeger sdc11073: probe with WS-Discovery on br-qnx, find the QNX provider by EPR,
connect, subscribe (WS-Eventing) and count metric reports. Exit 0 once --min-reports arrive.
Adapted from sdc11073's tutorial/consumer/consumer.py (MIT, Draegerwerk AG).

    python3 consumer.py --ip 192.168.77.1 [--timeout 60] [--min-reports 5]
"""

from __future__ import annotations

import argparse
import logging
import threading
import time
import uuid

from sdc11073 import observableproperties
from sdc11073.consumer.consumerimpl import SdcConsumer
from sdc11073.definitions_sdc import SdcV1Definitions
from sdc11073.loghelper import basic_logging_setup
from sdc11073.mdib import ConsumerMdib
from sdc11073.wsdiscovery import WSDiscovery
from sdc11073.xml_types.actions import periodic_actions

EPR = uuid.uuid5(uuid.UUID('{4b1d0c2e-2f7a-4a8e-9a55-0c0ffee11073}'), 'qnx-sdc-smoke')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--ip', default='192.168.77.1', help='local IP of the interface facing the QNX device')
    ap.add_argument('--timeout', type=float, default=60)
    ap.add_argument('--min-reports', type=int, default=5)
    args = ap.parse_args()
    basic_logging_setup(level=logging.WARNING)

    reports = 0
    got_enough = threading.Event()

    def on_metrics(metrics_by_handle: dict) -> None:
        nonlocal reports
        reports += 1
        vals = {h: (s.MetricValue.Value if s.MetricValue else None) for h, s in metrics_by_handle.items()}
        print(f'REPORT #{reports} t={time.monotonic() - t0:.1f}s {vals}', flush=True)
        if reports >= args.min_reports:
            got_enough.set()

    t0 = time.monotonic()
    with WSDiscovery(args.ip) as discovery:
        service = None
        while service is None and time.monotonic() - t0 < args.timeout:
            for s in discovery.search_services(types=SdcV1Definitions.MedicalDeviceTypesFilter, timeout=3):
                print(f'DISCOVERED epr={s.epr} xaddrs={s.x_addrs}', flush=True)
                if s.epr == EPR.urn:
                    service = s
        if service is None:
            print('NO_PROVIDER_FOUND', flush=True)
            return 2
        print(f'MATCH t={time.monotonic() - t0:.1f}s', flush=True)
        consumer = SdcConsumer.from_wsd_service(service, ssl_context_container=None)
        consumer.start_all(not_subscribed_actions=periodic_actions)
        mdib = ConsumerMdib(consumer)
        mdib.init_mdib()
        this_device = getattr(consumer.host_description, 'this_device', None)
        print(f'CONNECTED mdib_version={mdib.mdib_version} device={this_device}', flush=True)
        observableproperties.bind(mdib, metrics_by_handle=on_metrics)
        ok = got_enough.wait(max(1.0, args.timeout - (time.monotonic() - t0)))
        consumer.stop_all()
    print(f'RESULT {"PASS" if ok else "FAIL"} reports={reports}', flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
