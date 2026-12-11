# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-FileCopyrightText: 2026 Draeger
# SPDX-License-Identifier: GPL-3.0-or-later AND MIT
#
# The discovery/SdcConsumer setup follows sdc11073's tutorial/consumer/consumer.py
# (MIT, Copyright (c) 2026 Draeger; see THIRD_PARTY_NOTICES.md).
"""WSL-side SDC consumer for the QNX bedside monitor, with a JSON/WebSocket feed for the dashboard.

Research and demo use only. Not for clinical use.

- Finds the QNX provider by EPR with WS-Discovery, connects, subscribes, and turns metric and alert
  reports into JSON messages (contract: comment at the top of demo/dashboard/index.html).
- Watches the link: if no report arrives for --stale seconds, it reports "lost", drops the
  connection, and keeps rediscovering until the provider is back ("reconnecting" -> "connected").
- Serves the feed on ws://<host>:8765 (any path) and the dashboard itself on http://<host>:8765/,
  so http://localhost:8765/?ws=ws://localhost:8765 is the whole demo.
- Every message sent to the dashboard is also printed as one JSON line (stdout) with a wall-clock
  "ts" and a CLOCK_MONOTONIC "mono"; the fault-isolation test measures intervals with "mono",
  because the WSL wall clock gets stepped by Hyper-V.

    python consumer_ws.py --ip 192.168.77.1 [--port 8765] [--stale 1.5]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import threading
import time
import uuid
from pathlib import Path

from aiohttp import WSMsgType, web
from sdc11073 import observableproperties
from sdc11073.consumer.consumerimpl import SdcConsumer
from sdc11073.definitions_sdc import SdcV1Definitions
from sdc11073.loghelper import basic_logging_setup
from sdc11073.mdib import ConsumerMdib
from sdc11073.wsdiscovery import WSDiscovery
from sdc11073.xml_types.actions import periodic_actions

EPR = uuid.uuid5(uuid.UUID('{4b1d0c2e-2f7a-4a8e-9a55-0c0ffee11073}'), 'qnx-sdc-bedside')
DASHBOARD = Path(__file__).resolve().parent.parent / 'dashboard' / 'index.html'
FIELD = {'hr': 'hr', 'spo2': 'spo2', 'nibp.sys': 'nibp_sys', 'nibp.dia': 'nibp_dia', 'nibp.map': 'nibp_map'}
HR_LIMIT = 120


def now_ms() -> int:
    return int(time.time() * 1000)


class Hub:
    """Fan-out to WebSocket clients. Remembers the latest message of each kind for late joiners."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[web.WebSocketResponse] = set()
        self.latest: dict[str, dict] = {}

    def publish(self, msg: dict) -> None:
        """Thread-safe: called from sdc11073's threads."""
        print(json.dumps({'ts': now_ms(), 'mono': round(time.monotonic(), 3), **msg}), flush=True)
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._send, msg)

    def _send(self, msg: dict) -> None:
        key = msg['type'] if msg['type'] != 'metrics' else 'metrics'
        if key == 'metrics':  # merge, so a late joiner gets every field at least once
            self.latest['metrics'] = {**self.latest.get('metrics', {}), **msg}
        else:
            self.latest[key] = msg
        data = json.dumps(msg)
        for ws in list(self.clients):
            if not ws.closed:
                asyncio.ensure_future(ws.send_str(data))

    async def ws_or_page(self, request: web.Request) -> web.StreamResponse:
        if request.headers.get('Upgrade', '').lower() != 'websocket':
            if DASHBOARD.exists():
                return web.FileResponse(DASHBOARD)
            return web.Response(text='dashboard not found; WebSocket feed is on this port', status=404)
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        self.clients.add(ws)
        for kind in ('device', 'link', 'metrics', 'alarm'):
            if kind in self.latest:
                await ws.send_str(json.dumps(self.latest[kind]))
        try:
            async for m in ws:
                if m.type == WSMsgType.ERROR:
                    break
        finally:
            self.clients.discard(ws)
        return ws


class Link(threading.Thread):
    """Discover -> connect -> watch -> (lost) -> rediscover, forever."""

    def __init__(self, hub: Hub, ip: str, stale: float) -> None:
        super().__init__(daemon=True)
        self.hub, self.ip, self.stale = hub, ip, stale
        self.last_report = 0.0
        self.hr: float | None = None
        self.alarm_on: bool | None = None

    def log(self, event: str, **kw) -> None:
        print(json.dumps({'ts': now_ms(), 'mono': round(time.monotonic(), 3), 'event': event, **kw}), flush=True)

    def on_metrics(self, states: dict) -> None:
        self.last_report = time.monotonic()
        out = {'type': 'metrics', 't': now_ms()}
        for h, st in states.items():
            if h in FIELD and st.MetricValue is not None and st.MetricValue.Value is not None:
                out[FIELD[h]] = float(st.MetricValue.Value)
        if 'hr' in out:
            self.hr = out['hr']
        if len(out) > 2:
            self.hub.publish(out)

    def on_alerts(self, states: dict) -> None:
        self.last_report = time.monotonic()
        st = states.get('ac.tachy')
        if st is not None:
            self.publish_alarm(bool(st.Presence))

    def publish_alarm(self, on: bool) -> None:
        if on == self.alarm_on:
            return
        self.alarm_on = on
        text = f'HR {round(self.hr)} > {HR_LIMIT} for 2 s' if on and self.hr is not None else ''
        self.hub.publish({'type': 'alarm', 'id': 'tachy', 'state': 'on' if on else 'off', 'text': text})

    def run(self) -> None:
        with WSDiscovery(self.ip) as discovery:
            first = True
            while True:
                if not first:
                    self.hub.publish({'type': 'link', 'state': 'reconnecting'})
                first = False
                t_search = time.monotonic()
                service = None
                while service is None:
                    # A restarted provider listens on a new port but keeps MetadataVersion 1, and
                    # sdc11073 ignores updates that don't raise the MetadataVersion, so the cache
                    # would keep handing us the dead address. Forget it and probe fresh.
                    discovery.clear_remote_services()
                    for s in discovery.search_services(types=SdcV1Definitions.MedicalDeviceTypesFilter, timeout=1):
                        if s.epr == EPR.urn:
                            service = s
                self.log('discovered', after_s=round(time.monotonic() - t_search, 2), xaddrs=list(service.x_addrs))
                try:
                    consumer = SdcConsumer.from_wsd_service(service, ssl_context_container=None)
                    consumer.start_all(not_subscribed_actions=periodic_actions)
                    mdib = ConsumerMdib(consumer)
                    mdib.init_mdib()
                except Exception as e:  # provider still starting, stale x_addrs, ...
                    self.log('connect_failed', error=repr(e)[:200])
                    time.sleep(0.5)
                    continue
                dev = consumer.host_description.this_device
                name = getattr(dev, 'FriendlyName', None)
                name = str(name[0].text if isinstance(name, list) and name else name or 'QNX bedside monitor')
                self.hub.publish({'type': 'device', 'name': name, 'epr': EPR.urn, 'os': 'QNX 8.0.5'})
                self.last_report = time.monotonic()
                self.alarm_on = None
                # initial values straight from the MDIB, then live reports
                self.on_metrics({h: mdib.states.descriptor_handle.get_one(h, allow_none=True) for h in FIELD
                                 if mdib.states.descriptor_handle.get_one(h, allow_none=True) is not None})
                ac = mdib.states.descriptor_handle.get_one('ac.tachy', allow_none=True)
                if ac is not None:
                    self.publish_alarm(bool(ac.Presence))
                observableproperties.bind(mdib, metrics_by_handle=self.on_metrics, alert_by_handle=self.on_alerts)
                self.hub.publish({'type': 'link', 'state': 'connected'})
                while time.monotonic() - self.last_report < self.stale:
                    time.sleep(0.05)
                silent = time.monotonic() - self.last_report
                self.hub.publish({'type': 'link', 'state': 'lost'})
                self.log('link_lost', silent_s=round(silent, 2))
                observableproperties.unbind(mdib, metrics_by_handle=self.on_metrics, alert_by_handle=self.on_alerts)
                try:
                    consumer.stop_all(unsubscribe=False)
                except Exception as e:
                    self.log('stop_failed', error=repr(e)[:200])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--ip', default='192.168.77.1', help='local IP of the interface facing the QNX device')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--stale', type=float, default=1.5, help='seconds without reports before the link counts as lost')
    args = ap.parse_args()
    basic_logging_setup(level=logging.ERROR)

    hub = Hub()
    Link(hub, args.ip, args.stale).start()

    async def on_startup(app: web.Application) -> None:
        hub.loop = asyncio.get_running_loop()

    app = web.Application()
    app.on_startup.append(on_startup)
    app.router.add_get('/{tail:.*}', hub.ws_or_page)
    print(json.dumps({'ts': now_ms(), 'event': 'feed_up', 'url': f'ws://0.0.0.0:{args.port}'}), flush=True)
    web.run_app(app, host='0.0.0.0', port=args.port, print=None)


if __name__ == '__main__':
    main()
