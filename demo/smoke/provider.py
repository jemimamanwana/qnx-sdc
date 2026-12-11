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
"""Smoke-test SDC provider for QNX (end-to-end GO test).

Runs the unmodified Draeger sdc11073 stack on QNX: WS-Discovery on one adapter, an MDIB from
XML, and a counter written into every numeric metric each second so a consumer sees live reports.
Adapted from sdc11073's tutorial/provider/provider.py (MIT, Draegerwerk AG); mdib.xml is the
tutorial's file.

    python3 provider.py --adapter vtnet0 [--mdib mdib.xml] [--seconds 0]
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import qnx_compat  # noqa: E402  (QNX CPython workarounds; must run before asyncio I/O)

from sdc11073.location import SdcLocation  # noqa: E402
from sdc11073.loghelper import basic_logging_setup
from sdc11073.mdib import ProviderMdib
from sdc11073.provider import SdcProvider
from sdc11073.wsdiscovery import WSDiscoverySingleAdapter
from sdc11073.xml_types import pm_qnames as pm
from sdc11073.xml_types import pm_types
from sdc11073.xml_types.dpws_types import ThisDeviceType, ThisModelType

# Fixed EPR so the consumer can pick this device out of anything else on the network.
EPR = uuid.uuid5(uuid.UUID('{4b1d0c2e-2f7a-4a8e-9a55-0c0ffee11073}'), 'qnx-sdc-smoke')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--adapter', default='vtnet0')
    ap.add_argument('--mdib', default=str(Path(__file__).with_name('mdib.xml')))
    ap.add_argument('--seconds', type=float, default=0, help='stop after N seconds (0 = run until Ctrl-C)')
    args = ap.parse_args()

    basic_logging_setup(level=logging.WARNING)
    with WSDiscoverySingleAdapter(args.adapter) as discovery:
        mdib = ProviderMdib.from_mdib_file(args.mdib)
        provider = SdcProvider(
            ws_discovery=discovery,
            epr=EPR,
            this_model=ThisModelType(
                manufacturer='qnx-sdc (research demo, not for clinical use)',
                manufacturer_url='https://github.com/jemimamanwana/qnx-sdc',
                model_name='qnx-sdc smoke provider',
                model_number='0.1',
                model_url='https://github.com/jemimamanwana/qnx-sdc',
                presentation_url='https://github.com/jemimamanwana/qnx-sdc',
            ),
            this_device=ThisDeviceType(friendly_name='QNX SDC smoke provider', firmware_version='0.1', serial_number='0001'),
            device_mdib_container=mdib,
        )
        provider.start_all(start_rtsample_loop=False)  # no waveforms in this MDIB
        provider.set_location(SdcLocation(fac='HOSP', poc='OR1', bed='QNX'))
        metrics = [d for d in mdib.descriptions.objects if d.NODETYPE == pm.NumericMetricDescriptor]
        with mdib.metric_state_transaction() as tr:
            for d in metrics:
                st = tr.get_state(d.Handle)
                st.mk_metric_value()
                st.MetricValue.Value = Decimal(0)
                st.MetricValue.Validity = pm_types.MeasurementValidity.VALID
                st.ActivationState = pm_types.ComponentActivation.ON
        print(f'PROVIDER_UP epr={EPR.urn} adapter={args.adapter} metrics={len(metrics)} '
              f'qnx_compat={qnx_compat.applied}', flush=True)

        t0, n = time.monotonic(), 0
        try:
            while not args.seconds or time.monotonic() - t0 < args.seconds:
                n += 1
                with mdib.metric_state_transaction() as tr:
                    for d in metrics:
                        tr.get_state(d.Handle).MetricValue.Value = Decimal(n)
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            provider.stop_all()
    print(f'PROVIDER_DOWN updates={n}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
