# Devpost submission: qnx-sdc

Every field, ready to paste. Status of upstream work checked on 13 December 2026.

---

## Project name

qnx-sdc: IEEE 11073 SDC on QNX 8.0

## Tagline

The operating room's device-interoperability standard on QNX 8.0, with a real-time alarm that keeps running when the network side is killed.

## Category

Open-Source Contribution & Ports

## Video

https://youtu.be/ankeIlB9QKM

## Repository

https://github.com/jemimamanwana/qnx-sdc

## Codelab

https://jemimamanwana.github.io/qnx-sdc/codelab/

## Project site

https://jemimamanwana.github.io/qnx-sdc/

---

## Description

> **Research and demo use only. Not for clinical use.**

Networked alarm paths fail: FDA recalls show central stations missing bedside alarms ([Philips IntelliVue 2012, Z-1134-2012](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=107347)), alarms not reaching remote monitoring ([Vital Sync 2026, Z-1557-2026](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=218630)), and central stations stuck rebooting ([GE Carescape 2025, Z-0213-2026](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=216227)). On QNX, the bedside alarm doesn't fail with them.

**Same crash, same restart rule: one process missed 11 of 30 alarm ticks; the QNX split missed 0.** We kill the process that runs the SDC provider while the alarm is on, 3 times on each side, with the same alarm logic and the same SLM restart ([baseline](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/baseline/qnx805-baseline.log)). With no supervisor, the one-process alarm stays silent until restarted by hand.

### The problem

In an operating room or an ICU, monitors, ventilators and infusion pumps from different makers need to talk to each other. IEEE 11073 SDC is the open standard for that, and Dräger publishes an open-source implementation of it, [`sdc11073`](https://github.com/Draegerwerk/sdc11073). Many of those devices run QNX. But the SDC stack had never run on QNX as far as we know: its dependencies (lxml, ifaddr, an aiohttp chain) had no QNX packages, and two of them broke on QNX in ways nobody had reported.

A bedside monitor also has two jobs with very different stakes. Raising the alarm on a dangerous heart rate must never stop. Talking to the network is allowed to fail. In one big program, a bug in the network code can take the alarm down with it.

### What we built

- **Ported the SDC stack to QNX 8.0.5.** We packaged lxml, ifaddr and sdc11073 with qnx-ports' `abuild`, natively on the QNX guest, fixed what broke, and sent every fix upstream. Dräger's `sdc11073` runs unmodified.
- **A bedside monitor that splits the two jobs into two processes.**
  - `rtcore` (C++) owns the simulated vitals and the tachycardia alarm. It runs `SCHED_FIFO`, logs to slog2, and serves its state as read-only files: `/dev/bedside/vitals` and `/dev/bedside/alarm`.
  - The gateway (Python) gets snapshots from `rtcore` over QNX message passing and publishes them as an SDC device.
  - A consumer on Linux discovers the device over WS-Discovery, subscribes, and drives a live web dashboard.
  - QNX's System Launch and Monitor (SLM) starts `rtcore`, then the gateway, and restarts the gateway if it dies.
- **A codelab** that goes from a fresh QNX SDP install to this demo, with a checkpoint after every step. We ran it start to finish on a clean copy of the Quick Start image. It is also open as a PR to the QNX codelabs site (qnx/codelabs#138).

### Why QNX

The alarm and the network are kept apart by the OS, not by care inside one program. Each point below links to the code.

- **Process isolation (mixed criticality).** The safety path (`rtcore`) and the network stack (gateway: sdc11073, lxml, aiohttp) are separate processes with separate address spaces. A crash anywhere in the network stack can't touch the alarm's memory. Put the same alarm logic in the same process as the SDC provider, and the same crash, under the same restart rule, costs it 11 of 30 alarm ticks; the split misses none.
- **Sender identity from the kernel.** On every message, `ConnectClientInfo()` tells the core who sent it; anyone but the gateway's user gets `EPERM` ([L375–387](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L375-L387)). Both run as `qnxuser`, so this keeps other users out but can't tell two `qnxuser` processes apart.
- **Message passing that can't stall the server.** `rtcore` publishes a named channel with `name_attach` ([rtcore.cpp L289](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L289)). One `MsgReceive()` loop handles both timer pulses and gateway requests ([L329](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L329)). It answers with `MsgReply`, which never waits on the client ([L393](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L393)). When the gateway goes quiet, the core logs `GATEWAY SILENT` and carries on ([L362–365](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L362-L365)). The local alarm keeps firing ([L368](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L368)).
- **Kernel timer pulses.** `timer_create` with `SIGEV_PULSE` makes the kernel send the core a pulse on a fixed period ([L296–300](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L296-L300)).
- **Priorities.** `SCHED_FIFO` at priority 30, above every normal process, with no root needed ([L273–278](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L273-L278)). With message-passing priority inheritance, the core handles a gateway request at the gateway's priority, so the network side can't borrow the alarm's.
- **A resource manager.** `resmgr_attach` creates `/dev/bedside/vitals` and `/dev/bedside/alarm`, mode `0444`, served on their own thread at normal priority ([L221–249](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L221-L249)). The RT loop publishes to them with one lock-free atomic store, so a reader can never make it wait ([L159–160](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L159-L160), [L359](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L359)). The alarm is a file a nurse can `cat`.
- **Process manager abilities.** SLM gives the non-root core the `pathspace` ability ([qnxsdc.slm.xml L25](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L25)), and the core drops it as soon as its files are attached ([rtcore.cpp L292](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L292)).
- **System Launch and Monitor.** SLM restarts the gateway ([qnxsdc.slm.xml L42](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L42)) and deliberately doesn't restart the core, so a core failure would be visible, not hidden ([L30](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L30)). The gateway waits for the core's channel before it starts ([L29](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L29)). SLM restarts on death, not on a hang; a hung gateway can't hold up the core either, because `MsgReply` never waits on the client.
- **slog2.** Alarms also go to QNX's system log, readable with `slog2info`.
- **POSIX and a native toolchain.** Everything QNX was missing was built on the QNX guest itself with qnx-ports' `abuild` and `apk`.

### Evidence

Every result was produced on QNX 8.0.5 and is logged in [`evidence/`](https://github.com/jemimamanwana/qnx-sdc/tree/main/evidence).

- **Fault isolation:** 3 × `kill -9` of the SDC gateway while the alarm is on. 33/33 checks pass. SLM restarted the gateway 3/3 times, the Linux consumer reconnected by itself, and the core stayed the same process throughout ([`qnx805-fault-isolation.log`](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/bedside/qnx805-fault-isolation.log), [SLM's record](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/bedside/qnx805-fault-isolation-slm.log)).
- **Baseline, the same crash:** alarm and SDC provider in one process (the same alarm logic, the same SLM restart): alarm ticks logged after each of 3 kills: 6, 7, 6 of 10 (missed 11 of 30); the QNX split: 10, 10, 10 (missed 0). With no supervisor: 0, 0, 0 (missed 30 of 30), the alarm silent until restarted by hand ([report](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/baseline/qnx805-baseline.log)).
- **Chaos:** 30 seeded faults on the gateway (7 × `kill -9`, 13 × `SIGSEGV`, 10 × `SIGSTOP` held, then `SIGCONT`). All 30 recovered, every alarm tick present, `/dev/bedside/alarm` `ACTIVE` at every read, the core the same process throughout, and the gateway publishing again at the end. During each hold, `pidin` confirmed the gateway was really stopped ([report](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/bedside/qnx805-chaos.log)).
- **The checks can fail:** the same chaos report on 7 doctored copies of the logs (a tick deleted, a read changed to `OK`, a held thread shown `READY`, …): 7/7 caught ([report](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/bedside/qnx805-chaos-doctored.log)).
- **Sender check:** a client running as another user sent 200 requests to the core while the alarm was on: 200/200 refused with `EPERM`, no alarm tick missed ([report](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/bedside/qnx805-rogue-client.log)).
- **The alarm as a file:** `cat /dev/bedside/alarm` read `ACTIVE` 12/12 times, before, during and after every kill ([reads](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/bedside/qnx805-fault-isolation-dev-bedside-alarm.txt)).
- **SDC end to end:** Dräger `sdc11073` provider on QNX, consumer on Linux: discovery, GetMdib, WS-Eventing subscription, 10/10 reports ([log](https://github.com/jemimamanwana/qnx-sdc/blob/main/evidence/sdc/qnx805-smoke-e2e.log)).
- **WS-Discovery multicast** both ways between QNX and Linux: 10/10 each way.
- **lxml 6.2.1** builds natively with `abuild` and passes 2030 tests.
- **ifaddr** with our patch finds the guest's addresses (unpatched, it found none).

### Upstream contributions

- **ifaddr:** our QNX fix is **merged** ([ifaddr#116](https://github.com/ifaddr/ifaddr/pull/116)).
- **CPython:** asyncio broke on QNX because `sysconf('SC_IOV_MAX')` returns -1. We reported and diagnosed it; it was **fixed from our report** and backported to 3.14 and 3.15 ([cpython#163474](https://github.com/python/cpython/issues/163474)).
- **CPython:** our PR setting `CCSHARED=-fPIC` on QNX is **merged into CPython** ([cpython#163494](https://github.com/python/cpython/pull/163494), issue [cpython#163493](https://github.com/python/cpython/issues/163493)).
- **qnx-ports/aports:** packages for lxml (#979, **approved**), ifaddr (#988, **approved**, tested by the maintainer on a Raspberry Pi 5) and sdc11073 (#989, open), plus two issues (#977, #978). Our python3 fix (#981) was closed: the maintainers took the asyncio fix through their python3 3.14.11 bump (#993) instead.
- **libxml2:** the root cause of the one lxml test that crashes on QNX, with a suggested patch ([libxml2#1247](https://gitlab.gnome.org/GNOME/libxml2/-/work_items/1247)).
- **qnx/codelabs:** this codelab ([qnx/codelabs#138](https://github.com/qnx/codelabs/pull/138), open).

We built this with an AI coding assistant. Every upstream PR says so, and every result was built and tested on the QNX guest.

### Limits

- **QEMU, not hardware.** Everything ran on the QNX 8.0.5 Quick Start image under QEMU/KVM in WSL2. We haven't run it on a physical board.
- **Not clinical.** The vitals are simulated. This is research and demo work, not a medical device (sdc11073 and lxml carry the same caveat).
- **No timing results.** Per the QNX licence, we publish no QNX timer or IPC timing: results are counts and pass/fail only. We make no latency or jitter claims.
- **The sender check is per user, not per process.** rtcore and the gateway both run as `qnxuser`, so another `qnxuser` process would be served.
- **The baseline is a model.** `monolith.py` copies rtcore's alarm logic into Python and runs it in the provider's process; it shows what sharing a process costs, not how any real product is built.
- **Not yet one `apk add`.** Until the open qnx-ports PRs (and the aiohttp chain they depend on) merge, the codelab builds the packages itself. ifaddr's fix is merged but not in a release yet. One lxml test is excluded on QNX because of the libxml2 bug above.

---

## Built with

`qnx` · `qnx-sdp-8.0` · `c++` · `python` · `javascript` · `html` · `ieee-11073-sdc` · `sdc11073` · `lxml` · `libxml2` · `aiohttp` · `ifaddr` · `websocket` · `abuild` · `apk` · `qemu` · `kvm` · `wsl2` · `ubuntu`

## QNX version, target and toolchain

- **QNX:** 8.0.5, QNX SDP 8.0 Quick Start Target Image for QEMU (`qnx-base-8.0.5-r1`). `uname -r` prints `8.0.0` on every 8.0.x release.
- **Target:** QEMU x86_64 (KVM) under WSL2 Ubuntu 24.04, bridged network so WS-Discovery multicast works.
- **Toolchain:** native build on the target: `abuild` 3.16, QNX clang 22.1.8, Python 3.14.0. Host SDP: qcc / gcc 12.2.0.

## Upstream projects

- sdc11073 (Dräger): https://github.com/Draegerwerk/sdc11073
- qnx-ports/aports: https://github.com/qnx-ports/aports
- CPython: https://github.com/python/cpython
- ifaddr: https://github.com/ifaddr/ifaddr
- libxml2: https://gitlab.gnome.org/GNOME/libxml2

## Pull requests and issues

- https://github.com/ifaddr/ifaddr/pull/116 (merged)
- https://github.com/python/cpython/issues/163474 (fixed upstream in https://github.com/python/cpython/pull/163487, backports https://github.com/python/cpython/pull/163544 and https://github.com/python/cpython/pull/163543)
- https://github.com/python/cpython/pull/163494 (merged)
- https://github.com/python/cpython/issues/163493
- https://github.com/qnx-ports/aports/pull/979 (approved)
- https://github.com/qnx-ports/aports/pull/981 (closed; asyncio fix landed via https://github.com/qnx-ports/aports/pull/993)
- https://github.com/qnx-ports/aports/pull/988 (approved)
- https://github.com/qnx-ports/aports/pull/989
- https://github.com/qnx-ports/aports/issues/977
- https://github.com/qnx-ports/aports/issues/978
- https://gitlab.gnome.org/GNOME/libxml2/-/work_items/1247
- https://github.com/qnx/codelabs/pull/138
- Build notes on qnx-ports PRs by @angterence: https://github.com/qnx-ports/aports/pull/953#issuecomment-7623788051, https://github.com/qnx-ports/aports/pull/957#issuecomment-7623788793, https://github.com/qnx-ports/aports/pull/954#issuecomment-7623789548

## Licence and trademarks

Our code is GPL-3.0-or-later. The repo contains no QNX SDP files, images or binaries.

QNX is a trademark of BlackBerry Limited. Dräger is a trademark of Drägerwerk AG & Co. KGaA. IEEE 11073 is a standard of the IEEE. Philips, GE and Vital Sync are trademarks of their owners, named only to cite public FDA recall records. This project is not affiliated with or endorsed by them.
