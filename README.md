# qnx-sdc: IEEE 11073 SDC on QNX 8.0

The operating room's interoperability standard, running on the OS inside the operating room's devices.

> **Research and demo use only. Not for clinical use.** (sdc11073 and lxml carry the same caveat.)

**Status (2026-12-11):** the bedside monitor runs end to end.
- A real-time core on QNX 8.0.5 (SCHED_FIFO, timer pulses, slog2) owns the vitals and the tachycardia alarm.
- A separate SDC gateway process publishes them with an unmodified Dräger `sdc11073` provider.
- A consumer on Linux feeds a web dashboard over WebSocket.
- If the gateway is `kill -9`ed, the local alarm doesn't miss a beat, the gateway is back in 1.3 s, and the consumer reconnects in 3.3 s (`evidence/bedside/`).

Try it yourself: **[the codelab](docs/codelab.md)** goes from a fresh QNX SDP install to this demo in about 90 minutes. Benchmark results are under [Benchmark](#benchmark).

## Platform

| | |
|---|---|
| QNX | **8.0.5**: QNX SDP 8.0 Quick Start Target Image for QEMU (`qnx-base-8.0.5-r1`). `uname -r` prints `8.0.0` on every 8.0.x release; the package version identifies the point release. All evidence in this repo comes from this image. |
| Target | QEMU x86_64 (KVM) under WSL2 Ubuntu 24.04, bridged network `br-qnx` so WS-Discovery multicast works |
| Toolchain | Native build on the target: `abuild` 3.16, QNX clang 22.1.8, Python 3.14.0 (as qnx-ports/aports does). Host SDP: qcc / gcc 12.2.0 |

## Upstream contributions

| What | Where | Status |
|---|---|---|
| PR: `extra/python3-lxml` APKBUILD (lxml 6.2.1): builds on QNX 8.0.5, 2030 tests pass | qnx-ports/aports | [qnx-ports/aports#979](https://github.com/qnx-ports/aports/pull/979): under review. Both of @angterence's suggestions applied (`CYTHON_WITH_COVERAGE=`, no `-D_QNX_SOURCE`); rebuilt, 2030 tests OK |
| PR: `core/python3`: asyncio `SC_IOV_MAX` fallback + `CCSHARED="-fPIC"` (fixes #977) | qnx-ports/aports | [qnx-ports/aports#981](https://github.com/qnx-ports/aports/pull/981): under review. The maintainers' review agrees `CCSHARED` is the right fix for #977; the patch header now references python/cpython#163474 as they asked |
| PR: ifaddr: use the BSD `sockaddr` layout and `IFF_MULTICAST` on QNX (it found no IP addresses at all) | ifaddr | [ifaddr/ifaddr#116](https://github.com/ifaddr/ifaddr/pull/116): open, no review yet |
| Issue: asyncio breaks when `sysconf('SC_IOV_MAX')` returns -1 (QNX does), so every multi-buffer stream write fails | CPython | [python/cpython#163474](https://github.com/python/cpython/issues/163474): open, triaged (`type-bug`, `topic-asyncio`) |
| Issue + PR: `configure.ac`: set `CCSHARED=-fPIC` on QNX (`Linux*\|GNU*\|QNX*)`), as the qnx-ports maintainers suggested; tested with `configure` on QNX 8.0.5 | CPython | [python/cpython#163493](https://github.com/python/cpython/issues/163493), PR [python/cpython#163494](https://github.com/python/cpython/pull/163494): awaiting review |
| Issue: `python3` `sysconfig CCSHARED` is empty on QNX 8.0.5, so C extensions build without `-fPIC` | qnx-ports/aports | [qnx-ports/aports#977](https://github.com/qnx-ports/aports/issues/977): fix in #981 |
| Issue: Quick Start 8.0.5 lacks `getopt` and `date`, which `abuild-keygen`/`abuild-sign`/`abuild` need | qnx-ports/aports | [qnx-ports/aports#978](https://github.com/qnx-ports/aports/issues/978) |
| Build notes on @angterence's PRs (what we needed to build them) | qnx-ports/aports | comments on [#953](https://github.com/qnx-ports/aports/pull/953#issuecomment-7623788051), [#957](https://github.com/qnx-ports/aports/pull/957#issuecomment-7623788793), [#954](https://github.com/qnx-ports/aports/pull/954#issuecomment-7623789548). #954 fixed upstream by @angterence (24e523e, a078858); #953 and #957 not updated yet |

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

To build them here, we apply two small local fixes, both documented in `build-chain.sh`:
- **#953:** drop the `python3-async-timeout` and `python3-idna-ssl` dependencies. Neither package exists, and aiohttp 3.14 on Python 3.14 doesn't use them.
- **#957:** drop the checksum line for `pytest9.patch`, a file the PR doesn't include.

#954 needed a third fix (missing checksums) until @angterence fixed it upstream in 24e523e and a078858; we now pin its new head and build it unmodified.

We skip their `check()` steps, because their test dependencies are in further unmerged PRs. If these PRs change or merge, `build-chain.sh` warns when a pinned commit no longer matches.

## Benchmark

`bash bench/run-bench.sh` (about 7 minutes) writes `evidence/bench/`; the summary is in `qnx805-bench-summary.md`.

> **Read these as a VM measurement, not as QNX's real-time performance.** QNX runs in QEMU/KVM inside WSL2, which itself runs on Hyper-V (nested virtualization). The host can pause the guest's vCPUs at any time, and QNX can't see that. Even idle, the timer jitter has 2–15 ms spikes, at every period from 1 ms to 10 ms. What the numbers *do* show is the effect of priority within the guest.

**B1: 1 kHz timer pulse, |interval − 1000 µs|, 30 000 intervals per row**

| load | scheduling | p50 | p99 | intervals > 1 ms late or early |
|---|---|---|---|---|
| idle | SCHED_FIFO prio 30 | 80 µs | 932 µs | 207 (0.7%) |
| idle | normal prio 10 | 68 µs | 739 µs | 79 (0.3%) |
| 4 CPU hogs | **SCHED_FIFO prio 30** | **37 µs** | **845 µs** | **174 (0.6%)** |
| 4 CPU hogs | normal prio 10 | 985 µs | 3115 µs | 6016 (20%) |

With every CPU saturated by normal-priority work, the FIFO timer stays where it was when idle. The same loop at normal priority falls about a tick behind on every interval.

**B2: alarm path, from the RT core raising the alarm to an SDC consumer receiving it.** The consumer runs on the same QNX machine, so both timestamps use one clock.

| load | median | p95 | max |
|---|---|---|---|
| idle | 178 ms | 275 ms | 282 ms |
| 4 CPU hogs | 249 ms | 325 ms | 332 ms |

Up to 250 ms of this is the gateway's 4 Hz poll; the rest is the full SDC path. Under load, the RT core still raised every alarm on schedule: its alarm times have the same spacing as when idle. Only the non-real-time network side got slower, which is the point of separating the two.

**B3: footprint.** `rtcore` has 336 KB of data and a 16 KB binary, plus libc and libslog2. The Python SDC gateway has 47 MB of data.

## License compliance

- **Our code** is GPL-3.0-or-later (`LICENSE`). Every file carries an SPDX header, or is covered by `REUSE.toml`, and `reuse lint` passes (REUSE 3.3). Files adapted from sdc11073 stay MIT, with Dräger's notice at the top. Our patches keep their upstream's licence: MIT for ifaddr, PSF-2.0 for CPython. The full list, with what we copy, adapt, patch or only depend on, is in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
- **GPL-3.0 compatibility:** every library our code imports is under a GPL-3.0-compatible licence: MIT, BSD-3-Clause, X11, ZPL-2.0, ElementTree, Apache-2.0 or PSF-2.0.
- **chrony (GPL-2.0-or-later) and BusyBox (GPL-2.0-only)** are only installed or used on the QNX guest, from QNX's own package repo or image. We don't distribute them, and our code doesn't link them.
- **@angterence's pull requests** are referenced and pinned by commit in `ports/aports/build-chain.sh`, not copied into this repo.
- **QNX:** a non-commercial project, built under the QNX Everywhere licence (QNX SDP 8.0 and the 8.0.5 Quick Start image). **This repo contains no QNX SDP files, images or binaries.** We verified this on 2026-12-11 by scanning the tree and all 57 blobs in the git history: no ELF files, no `.ifs`, `.vmdk` or other image files, and no SDP headers or licence keys. Only paths are mentioned in docs and scripts.

**Trademarks.** QNX is a trademark of BlackBerry Limited. Dräger is a trademark of Drägerwerk AG & Co. KGaA. IEEE 11073 is a standard of the IEEE. This project is not affiliated with or endorsed by them.

## Credits and licences

- [Dräger sdc11073](https://github.com/Draegerwerk/sdc11073) (MIT): the SDC stack on both ends. `demo/smoke/` is adapted from its tutorial, and `mdib.xml` is the tutorial's file; `demo/bedside/mdib.xml` follows its structure.
- `demo/dashboard/index.html`: the web dashboard, by Jemima Manwana.
- [chrony](https://chrony-project.org/) (GPL-2.0), from the QNX 8.0.5 package repo, keeps the guest clock right.
- [lxml](https://lxml.de/) (BSD-3-Clause), [libxml2](https://gitlab.gnome.org/GNOME/libxml2) (MIT), [libxslt](https://gitlab.gnome.org/GNOME/libxslt) (X11), [ifaddr](https://github.com/ifaddr/ifaddr) (MIT), [aiohttp](https://github.com/aio-libs/aiohttp) (Apache-2.0).
- [qnx-ports/aports](https://github.com/qnx-ports/aports): APKBUILD conventions, and the packages above.
- This repository: GPL-3.0-or-later (`LICENSE`); third-party details in `THIRD_PARTY_NOTICES.md`.
