# qnx-sdc: IEEE 11073 SDC on QNX 8.0

The operating room's interoperability standard, running on the OS inside the operating room's devices.

> **Research and demo use only. Not for clinical use.** (sdc11073 and lxml carry the same caveat.)

**Status (2026-12-11):** the bedside monitor runs end to end.
- A real-time core on QNX 8.0.5 (SCHED_FIFO, timer pulses, slog2) owns the vitals and the tachycardia alarm.
- A separate SDC gateway process publishes them with an unmodified Dräger `sdc11073` provider.
- A consumer on Linux feeds a web dashboard over WebSocket.
- If the gateway is `kill -9`ed, the local alarm doesn't miss a beat, the gateway is back in 1.3 s, and the consumer reconnects in 3.3 s (`evidence/bedside/`).

The benchmark and the codelab are in progress.

## Platform

| | |
|---|---|
| QNX | **8.0.5**: QNX SDP 8.0 Quick Start Target Image for QEMU (`qnx-base-8.0.5-r1`). `uname -r` prints `8.0.0` on every 8.0.x release; the package version identifies the point release. All evidence in this repo comes from this image. |
| Target | QEMU x86_64 (KVM) under WSL2 Ubuntu 24.04, bridged network `br-qnx` so WS-Discovery multicast works |
| Toolchain | Native build on the target: `abuild` 3.16, QNX clang 22.1.8, Python 3.14.0 (as qnx-ports/aports does). Host SDP: qcc / gcc 12.2.0 |

## Upstream contributions

| What | Where | Status |
|---|---|---|
| PR: `extra/python3-lxml` APKBUILD (lxml 6.2.1): builds on QNX 8.0.5, 2030 tests pass | qnx-ports/aports | [qnx-ports/aports#979](https://github.com/qnx-ports/aports/pull/979) |
| PR: `core/python3`: asyncio `SC_IOV_MAX` fallback + `CCSHARED="-fPIC"` (fixes #977) | qnx-ports/aports | [qnx-ports/aports#981](https://github.com/qnx-ports/aports/pull/981) |
| PR: ifaddr: use the BSD `sockaddr` layout and `IFF_MULTICAST` on QNX (it found no IP addresses at all) | ifaddr | [ifaddr/ifaddr#116](https://github.com/ifaddr/ifaddr/pull/116) |
| Issue: asyncio breaks when `sysconf('SC_IOV_MAX')` returns -1 (QNX does), so every multi-buffer stream write fails | CPython | [python/cpython#163474](https://github.com/python/cpython/issues/163474) |
| Issue: `python3` `sysconfig CCSHARED` is empty on QNX 8.0.5, so C extensions build without `-fPIC` | qnx-ports/aports | [qnx-ports/aports#977](https://github.com/qnx-ports/aports/issues/977) |
| Issue: Quick Start 8.0.5 lacks `getopt` and `date`, which `abuild-keygen`/`abuild-sign`/`abuild` need | qnx-ports/aports | [qnx-ports/aports#978](https://github.com/qnx-ports/aports/issues/978) |
| Build notes on @angterence's PRs (what we needed to build them) | qnx-ports/aports | comments on [#953](https://github.com/qnx-ports/aports/pull/953#issuecomment-7623788051), [#957](https://github.com/qnx-ports/aports/pull/957#issuecomment-7623788793), [#954](https://github.com/qnx-ports/aports/pull/954#issuecomment-7623789548) |

Until #981 is merged, `demo/qnx_compat.py` applies the `SC_IOV_MAX` fallback at runtime. With the patched python3 it does nothing (`qnx_compat=[]` in the logs).

## Bedside monitor demo

```
QNX 8.0.5 (QEMU)                                                 WSL2 Ubuntu
┌──────────────────────────┐  MsgSend   ┌─────────────────────┐  SDC (WS-Discovery,   ┌──────────────────┐  JSON over   ┌───────────┐
│ rtcore (C++, SCHED_FIFO) │◄───────────│ gateway.py          │  GetMdib, WS-Eventing)│ consumer_ws.py   │  WebSocket   │ dashboard │
│ 100 ms timer pulses      │ MsgReply   │ sdc11073 provider   │──────────────────────►│ sdc11073 consumer│─────────────►│ index.html│
│ tachycardia alarm, slog2 │───────────►│ (restarted by       │                       │ :8765            │              │           │
└──────────────────────────┘            │  supervise.py)      │                       └──────────────────┘              └───────────┘
                                         └─────────────────────┘
```

- `demo/bedside/rtcore.cpp` owns the (simulated) vitals and the alarm: HR > 120/min for ≥ 2 s. It only ever replies to the gateway, so a hung or dead gateway can't block it.
- `demo/bedside/gateway.py` reads snapshots over QNX message passing (`name_open` + `MsgSend` via ctypes) and publishes HR, SpO2, NIBP and the alarm in an SDC MDIB (`mdib.xml`).
- `demo/bedside/consumer_ws.py` (WSL) discovers the device by EPR, reconnects by itself, and serves the feed and the dashboard on port 8765. The JSON contract is the comment at the top of `demo/dashboard/index.html`.

Run it:
```
bash scripts/guest-clock.sh                                  # once per boot: chrony on the guest
ssh qnxuser@192.168.77.114 'sh ~/work/demo/bedside/run-qnx.sh start'
_src/venv-consumer/bin/python demo/bedside/consumer_ws.py    # then open http://localhost:8765/?ws=ws://localhost:8765
bash demo/bedside/fault-test.sh 3                            # the kill -9 test, writes evidence/bedside/
```

**Fault isolation** (`evidence/bedside/qnx805-fault-isolation.log`, 3 × `kill -9` of the gateway while the alarm was on):

| | min | mean | max |
|---|---|---|---|
| supervisor sees the exit (QNX) | 0.03 s | 0.04 s | 0.05 s |
| new gateway is publishing again (QNX) | 1.29 s | 1.33 s | 1.36 s |
| longest gap between local `ALARM ACTIVE` lines (QNX, every 1 s) | 0.996 s | 0.997 s | 0.999 s |
| consumer marks the link lost (WSL) | 1.63 s | 1.68 s | 1.75 s |
| consumer reconnected, alarm still on (WSL) | 3.13 s | 3.34 s | 3.71 s |

The local alarm never switched off and never missed a second. The QNX times are on the QNX clock. The WSL times use WSL's monotonic clock, start just before the ssh that sends the kill, and so include the ssh setup time.

## We depend on unmerged work by @angterence

The aiohttp stack that `sdc11073` needs is not in the QNX 8.0.5 package repo yet. We build it from **@angterence's open, unmerged pull requests** to qnx-ports/aports, pinned to their head commits (`ports/aports/build-chain.sh`). Thank you!

| PR | Package |
|---|---|
| [#957](https://github.com/qnx-ports/aports/pull/957) | python3-expandvars |
| [#956](https://github.com/qnx-ports/aports/pull/956) | python3-propcache |
| [#949](https://github.com/qnx-ports/aports/pull/949) | python3-multidict |
| [#966](https://github.com/qnx-ports/aports/pull/966) | python3-frozenlist |
| [#962](https://github.com/qnx-ports/aports/pull/962) | python3-aiosignal |
| [#963](https://github.com/qnx-ports/aports/pull/963) | python3-aiohappyeyeballs |
| [#954](https://github.com/qnx-ports/aports/pull/954) | python3-yarl |
| [#953](https://github.com/qnx-ports/aports/pull/953) | python3-aiohttp |

To build them here, we apply three small local fixes, all documented in `build-chain.sh`:
- **#953:** drop the `python3-async-timeout` and `python3-idna-ssl` dependencies. Neither package exists, and aiohttp 3.14 on Python 3.14 doesn't use them.
- **#957:** drop the checksum line for `pytest9.patch`, a file the PR doesn't include.
- **#954:** generate checksums for its two patch files.

We skip their `check()` steps, because their test dependencies are in further unmerged PRs. If these PRs change or merge, `build-chain.sh` warns when a pinned commit no longer matches.

## Credits and licences

- [Dräger sdc11073](https://github.com/Draegerwerk/sdc11073) (MIT): the SDC stack on both ends. `demo/smoke/` is adapted from its tutorial, and `mdib.xml` is the tutorial's file; `demo/bedside/mdib.xml` follows its structure.
- `demo/dashboard/index.html`: the web dashboard, by Jemima Manwana.
- [chrony](https://chrony-project.org/) (GPL-2.0), from the QNX 8.0.5 package repo, keeps the guest clock right.
- [lxml](https://lxml.de/) (BSD-3-Clause), [libxml2](https://gitlab.gnome.org/GNOME/libxml2) (MIT), [libxslt](https://gitlab.gnome.org/GNOME/libxslt) (X11), [ifaddr](https://github.com/ifaddr/ifaddr) (MIT), [aiohttp](https://github.com/aio-libs/aiohttp) (Apache-2.0).
- [qnx-ports/aports](https://github.com/qnx-ports/aports): APKBUILD conventions, and the packages above.
- This repository: GPL-3.0 (`LICENSE`).
