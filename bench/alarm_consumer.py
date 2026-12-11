# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-FileCopyrightText: 2026 Draeger
# SPDX-License-Identifier: GPL-3.0-or-later AND MIT
#
# The discovery/SdcConsumer setup follows sdc11073's tutorial/consumer/consumer.py
# (MIT, Copyright (c) 2026 Draeger; see THIRD_PARTY_NOTICES.md).
"""Benchmark helper: an SDC consumer that runs ON the QNX target and logs when alarm changes arrive.

Research and demo use only. Not for clinical use.

Running the consumer on the same machine as the RT core and the gateway puts every timestamp on
one clock (the QNX clock), so rtcore -> gateway -> SDC notification latencies can be compared
directly. It goes through the full SDC stack (WS-Eventing over HTTP on the vtnet0 address).

    python3 alarm_consumer.py --ip 192.168.77.114 --seconds 120
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'demo'))
import qnx_compat  # noqa: E402,F401  (no-op on the patched python3)

from sdc11073 import observableproperties  # noqa: E402
from sdc11073.consumer.consumerimpl import SdcConsumer  # noqa: E402
from sdc11073.definitions_sdc import SdcV1Definitions  # noqa: E402
from sdc11073.loghelper import basic_logging_setup  # noqa: E402
from sdc11073.mdib import ConsumerMdib  # noqa: E402
from sdc11073.wsdiscovery import WSDiscovery  # noqa: E402
from sdc11073.xml_types.actions import periodic_actions  # noqa: E402

EPR = uuid.uuid5(uuid.UUID('{4b1d0c2e-2f7a-4a8e-9a55-0c0ffee11073}'), 'qnx-sdc-bedside')


def log(msg: str) -> None:
    t = time.time()
    print(f'{time.strftime("%H:%M:%S", time.gmtime(t))}.{int(t * 1000) % 1000:03d} consumer {msg}', flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--ip', default='192.168.77.114')
    ap.add_argument('--seconds', type=float, default=120)
    args = ap.parse_args()
    basic_logging_setup(level=logging.ERROR)
    with WSDiscovery(args.ip) as discovery:
        service = None
        while service is None:
            discovery.clear_remote_services()
            service = next((s for s in discovery.search_services(
                types=SdcV1Definitions.MedicalDeviceTypesFilter, timeout=1) if s.epr == EPR.urn), None)
        consumer = SdcConsumer.from_wsd_service(service, ssl_context_container=None)
        consumer.start_all(not_subscribed_actions=periodic_actions)
        mdib = ConsumerMdib(consumer)
        mdib.init_mdib()
        last = {'v': None}

        def on_alerts(states: dict) -> None:
            st = states.get('ac.tachy')
            if st is not None and bool(st.Presence) != last['v']:
                last['v'] = bool(st.Presence)
                log(f'ALARM {"ON " if last["v"] else "OFF"} received')

        observableproperties.bind(mdib, alert_by_handle=on_alerts)
        log('CONNECTED')
        time.sleep(args.seconds)
        consumer.stop_all()
    log('DONE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
