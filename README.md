# qnx-sdc: IEEE 11073 SDC on QNX 8.0

The operating room's interoperability standard, running on the OS inside the operating room's devices.

> **Research and demo use only. Not for clinical use.** (sdc11073 and lxml carry the same caveat.)

**Status (2026-12-11):** end-to-end works. An unmodified Dräger `sdc11073` consumer on Linux discovers an SDC provider running on QNX 8.0.5, subscribes, and receives live metric reports (`evidence/sdc/qnx805-smoke-e2e.log`). The real-time bedside-monitor demo, benchmark and codelab are in progress.

## Platform

| | |
|---|---|
| QNX | **8.0.5**: QNX SDP 8.0 Quick Start Target Image for QEMU (`qnx-base-8.0.5-r1`). `uname -r` prints `8.0.0` on every 8.0.x release; the package version identifies the point release. All evidence in this repo comes from this image. |
| Target | QEMU x86_64 (KVM) under WSL2 Ubuntu 24.04, bridged network `br-qnx` so WS-Discovery multicast works |
| Toolchain | Native build on the target: `abuild` 3.16, QNX clang 22.1.8, Python 3.14.0 (as qnx-ports/aports does). Host SDP: qcc / gcc 12.2.0 |

## Upstream contributions

| What | Where | Status |
|---|---|---|
| `extra/python3-lxml` APKBUILD (lxml 6.2.1): builds on QNX 8.0.5, 2030 tests pass | qnx-ports/aports | recipe in `ports/aports/extra/python3-lxml/`; PR not opened yet |
| ifaddr: use the BSD `sockaddr` layout and `IFF_MULTICAST` on QNX (it found no IP addresses at all) | pydron/ifaddr | patch in `ports/ifaddr/patches/`; PR not opened yet |
| Issue: `python3` `sysconfig CCSHARED` is empty on QNX 8.0.5, so C extensions build without `-fPIC` | qnx-ports/aports | [qnx-ports/aports#977](https://github.com/qnx-ports/aports/issues/977) |
| Issue: Quick Start 8.0.5 lacks `getopt` and `date`, which `abuild-keygen`/`abuild-sign`/`abuild` need | qnx-ports/aports | [qnx-ports/aports#978](https://github.com/qnx-ports/aports/issues/978) |
| CPython asyncio uses `sysconf(SC_IOV_MAX)` as a slice bound; QNX returns -1, so every multi-buffer stream write fails | CPython / QNX python3 aport | workaround in `demo/qnx_compat.py`; issue not filed yet |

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

- [Dräger sdc11073](https://github.com/Draegerwerk/sdc11073) (MIT): the SDC stack on both ends. `demo/smoke/` is adapted from its tutorial, and `mdib.xml` is the tutorial's file.
- [lxml](https://lxml.de/) (BSD-3-Clause), [libxml2](https://gitlab.gnome.org/GNOME/libxml2) (MIT), [libxslt](https://gitlab.gnome.org/GNOME/libxslt) (X11), [ifaddr](https://github.com/pydron/ifaddr) (MIT), [aiohttp](https://github.com/aio-libs/aiohttp) (Apache-2.0).
- [qnx-ports/aports](https://github.com/qnx-ports/aports): APKBUILD conventions, and the packages above.
- This repository: GPL-3.0 (`LICENSE`).
