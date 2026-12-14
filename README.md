# qnx-sdc: IEEE 11073 SDC on QNX 8.0

The operating room's interoperability standard, running on the OS inside the operating room's devices.

Upstream: ifaddr fix **merged** ([ifaddr#116](https://github.com/ifaddr/ifaddr/pull/116)) · CPython bug **fixed from our report**, backported to 3.14 and 3.15 ([cpython#163474](https://github.com/python/cpython/issues/163474)) · CPython PR **merged** ([cpython#163494](https://github.com/python/cpython/pull/163494)) · [4 more PRs (2 approved) and 3 issues open](#upstream-contributions)

**[▶ Film (3 min)](https://youtu.be/ankeIlB9QKM)** &nbsp;·&nbsp; **[Project site](https://jemimamanwana.github.io/qnx-sdc/)** &nbsp;·&nbsp; **[Codelab](https://jemimamanwana.github.io/qnx-sdc/codelab/)** &nbsp;·&nbsp; **[For judges](#for-judges)**

> **Research and demo use only. Not for clinical use.** (sdc11073 and lxml carry the same caveat.)

Networked alarm paths fail: FDA recalls show central stations missing bedside alarms ([Philips IntelliVue 2012, Z-1134-2012](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=107347)), alarms not reaching remote monitoring ([Vital Sync 2026, Z-1557-2026](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=218630)), and central stations stuck rebooting ([GE Carescape 2025, Z-0213-2026](https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=216227)). On QNX, the bedside alarm doesn't fail with them.

**Same crash, same restart rule: one process missed 11 of 30 alarm ticks; the QNX split missed 0.** We kill the process that runs the SDC provider while the alarm is on, 3 times on each side, with the same alarm logic and the same SLM restart ([baseline](evidence/baseline/qnx805-baseline.log)). With no supervisor at all, the one-process alarm stays silent until someone restarts it by hand (missed 30 of 30).

**Status (2026-12-13):** the bedside monitor runs end to end.
- A real-time core on QNX 8.0.5 (SCHED_FIFO, timer pulses, slog2) owns the vitals and the tachycardia alarm.
- The core also serves its state as read-only files, `/dev/bedside/vitals` and `/dev/bedside/alarm` (a QNX resource manager), so anyone on the device can `cat` it without the network.
- A separate SDC gateway process publishes the vitals and the alarm with an unmodified Dräger `sdc11073` provider.
- A consumer on Linux feeds a web dashboard over WebSocket.
- QNX's System Launch and Monitor (SLM) starts the real-time core, then the gateway, and restarts the gateway if it dies. If the gateway is `kill -9`ed, the local alarm doesn't miss a beat, SLM restarts the gateway, and the consumer reconnects by itself: 3/3 kills recovered (`evidence/bedside/`).
- Beyond `kill -9`: a seeded chaos test throws 30 faults at the gateway (`kill -9`, `SIGSEGV`, `SIGSTOP` then `SIGCONT`) and the alarm misses no tick. The core refuses messages from any user but the gateway's (`ConnectClientInfo`): a client running as another user gets `EPERM`.

Try it yourself: **[the codelab](https://jemimamanwana.github.io/qnx-sdc/codelab/)** ([Markdown](docs/codelab.md)) goes from a fresh QNX SDP install to this demo in about 90 minutes.

**Per the QNX licence, this repo publishes no QNX timer or IPC timing.** Results are counts and pass/fail.

## For judges

Everything below links straight to the file. Nothing needs installing to read it.

**Look, no install**
- **[The film](https://youtu.be/ankeIlB9QKM)** (3 min). It shows the same six scenes as `demo/demo.sh`.
- **[The project site](https://jemimamanwana.github.io/qnx-sdc/):** what it is, the architecture, and the results.
- **[`evidence/`](evidence/):** the logs from QNX 8.0.5 behind every claim. Start with [`evidence/bedside/qnx805-fault-isolation.log`](evidence/bedside/qnx805-fault-isolation.log).
- **[The codelab](https://jemimamanwana.github.io/qnx-sdc/codelab/):** every step we took, with the output you should see at each checkpoint.

**The judging criteria, mapped to files**

| Criterion | Where to look | What it shows |
|---|---|---|
| Technological implementation | [`demo/bedside/rtcore.cpp`](demo/bedside/rtcore.cpp), [`demo/bedside/qnxsdc.slm.xml`](demo/bedside/qnxsdc.slm.xml), [`ports/aports/`](ports/aports/), [QNX evidence](#qnx-evidence) | A C++ real-time core that uses QNX itself: message passing, timer pulses, `SCHED_FIFO`, slog2, a resource manager (`/dev/bedside`), a per-message sender check (`ConnectClientInfo`) and SLM. lxml, ifaddr and sdc11073 are packaged with qnx-ports' `abuild`, natively on QNX 8.0.5: 2030 lxml tests pass. The fault test passes 33/33; the 30-fault chaos test passes, and the checks catch 7/7 doctored logs |
| Design | [`demo/demo.sh`](demo/demo.sh), [`demo/dashboard/index.html`](demo/dashboard/index.html), [`demo/bedside/run-qnx.sh`](demo/bedside/run-qnx.sh), [the codelab](https://jemimamanwana.github.io/qnx-sdc/codelab/) | A complete product path: one command starts the device (`run-qnx.sh start`), a live dashboard runs on another machine, a six-scene demo ends with `DEMO PASS`, and a 90-minute codelab goes from a fresh install to this demo |
| Potential impact | [Why QNX for this](#why-qnx-for-this), [upstream contributions](#upstream-contributions) | Networked alarm paths fail in the field (the three FDA recalls at the top). IEEE 11073 SDC is the open standard for connecting devices in the operating room and at the bedside. QNX runs inside such devices. Here, the alarm keeps working while the network side is killed. Everything QNX was missing went upstream, so others can `apk add` it |
| Innovation & AI creativity | [Why QNX for this](#why-qnx-for-this), [`demo/bedside/rtcore.cpp`](demo/bedside/rtcore.cpp) | The first run of Dräger's SDC stack on QNX that we know of. Mixed criticality enforced by the OS: the safety path (`rtcore`) and the network stack (gateway) are separate processes, so the alarm survives the network side being killed (33/33). After the same crash under the same restart rule, one process missed 11 of 30 alarm ticks; the QNX split missed 0. The alarm is a file a nurse can `cat` (`/dev/bedside/alarm`). Built with an AI coding assistant, disclosed in every upstream PR; every result was built and tested on the QNX guest |

**Rerun everything.** With the setup from the [codelab](https://jemimamanwana.github.io/qnx-sdc/codelab/) (steps 1–8) in place and the guest booted, these commands from WSL repeat the QNX results:
```
bash scripts/guest-clock.sh              # once per guest boot
bash demo/demo.sh --auto                 # the six scenes; ends with DEMO PASS
bash demo/bedside/fault-test.sh 3        # 3 × kill -9 under SLM; ends with RESULT PASS, writes evidence/bedside/
bash demo/bedside/chaos-test.sh 30       # 30 seeded faults: kill -9, SEGV, SIGSTOP/SIGCONT; then the doctored-log check
bash demo/bedside/rogue-test.sh          # a client as another user is refused; the alarm carries on
bash demo/baseline/baseline-test.sh 3    # the same crash with the alarm in one process; writes evidence/baseline/
```
From nothing, these are the codelab's commands in order (each step's checkpoint is in the codelab):
```
sudo bash scripts/host-setup.sh                         # WSL: packages, bridge br-qnx (multicast)
mkdir -p target/quickstart && cp -a --sparse=always ~/qnx800/images/qemu/qemu/. target/quickstart/
bash scripts/run-quickstart.sh                          # boots QNX 8.0.5; prints the guest's address
export QNX_IP=192.168.77.114
bash scripts/qnx-buildhost-setup.sh $QNX_IP             # SSH key, abuild on the guest
Q() { ssh -o UserKnownHostsFile=~/.ssh/qnxsdc_known_hosts -i ~/.ssh/qnxsdc_ed25519 qnxuser@$QNX_IP ". ~/work/build-env.sh; $*"; }
scp -r -o UserKnownHostsFile=~/.ssh/qnxsdc_known_hosts -i ~/.ssh/qnxsdc_ed25519 ports/aports/extra/python3-lxml qnxuser@$QNX_IP:work/aports/extra/
scp -o UserKnownHostsFile=~/.ssh/qnxsdc_known_hosts -i ~/.ssh/qnxsdc_ed25519 ports/aports/build-chain.sh ports/aports/install-runtime.sh qnxuser@$QNX_IP:work/
Q 'sh ~/work/build-chain.sh all'                        # lxml + the aiohttp chain, natively (about 30 min)
scp -o UserKnownHostsFile=~/.ssh/qnxsdc_known_hosts -i ~/.ssh/qnxsdc_ed25519 ports/ifaddr/patches/*.patch qnxuser@$QNX_IP:work/ifaddr.patch
Q 'cd ~/work && git clone -q https://github.com/ifaddr/ifaddr.git ifaddr-master && cd ifaddr-master && git checkout -q e1a1534 && git apply ~/work/ifaddr.patch && sh ~/work/install-runtime.sh ~/work/ifaddr-master'
bash scripts/guest-clock.sh
python3 -m venv _src/venv-consumer && _src/venv-consumer/bin/pip install -q sdc11073==3.0.0
Q 'sudo apk add -q qnx-libslog2-dev'
bash demo/demo.sh --auto && bash demo/bedside/fault-test.sh 3
```

## Verify in 10 minutes

1. **[Watch the demo](https://youtu.be/ankeIlB9QKM)** (3 min). `bash demo/demo.sh` runs the same six scenes on your machine.
2. **Read the fault test** (2 min): [`evidence/bedside/qnx805-fault-isolation.log`](evidence/bedside/qnx805-fault-isolation.log). It records 3 × `kill -9` of the SDC gateway while the alarm is on: 33/33 checks `PASS`, including `cat /dev/bedside/alarm` reading `ACTIVE` before, during and after every kill, and the RT core still the same process at the end. The individual reads are in [`qnx805-fault-isolation-dev-bedside-alarm.txt`](evidence/bedside/qnx805-fault-isolation-dev-bedside-alarm.txt), and SLM's own record of the 3 kills is in [`qnx805-fault-isolation-slm.log`](evidence/bedside/qnx805-fault-isolation-slm.log). Then the [baseline](evidence/baseline/qnx805-baseline.log) (same crash, same restart rule: one process missed 11 of 30 alarm ticks, the split 0; with no supervisor, 30 of 30), the [chaos test](evidence/bedside/qnx805-chaos.log) (30 faults) with its [doctored-log check](evidence/bedside/qnx805-chaos-doctored.log), and the [sender check](evidence/bedside/qnx805-rogue-client.log).
3. **Read the key lines** (3 min) of [`demo/bedside/rtcore.cpp`](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp):
   - [L273–278](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L273-L278): `SCHED_FIFO`, priority 30, no root needed
   - [L289](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L289): `name_attach("qnxsdc-vitals")`, the channel the gateway connects to
   - [L296–300](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L296-L300): a kernel timer that sends a pulse every 100 ms
   - [L329](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L329): one `MsgReceive()` loop for both timer pulses and gateway requests
   - [L362–365](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L362-L365): `GATEWAY SILENT`, where the core notices a dead gateway and carries on
   - [L368](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L368): `ALARM ACTIVE`, the local alarm, once a second
   - [L393](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L393): `MsgReply`, which never blocks on the client
   - [L375–387](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L375-L387): the sender check. `ConnectClientInfo()` on every message; a sender that isn't the gateway's user gets `EPERM`
   - [L221–249](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L221-L249): the resource manager. `resmgr_attach` creates `/dev/bedside/vitals` and `/dev/bedside/alarm`, mode `0444`, served on their own priority-10 thread
   - [L159–160](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L159-L160) and [L359](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L359): the RT loop publishes to those files with one lock-free atomic store, so a reader can never make it wait
   - [L292](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/rtcore.cpp#L292): the pathspace ability is dropped once everything is attached

   Then [`qnxsdc.slm.xml`](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml):
   - [L42](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L42) restarts the gateway.
   - [L30](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L30) deliberately doesn't restart the core.
   - [L25](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L25) gives the core the pathspace ability.
   - [L29](https://github.com/jemimamanwana/qnx-sdc/blob/main/demo/bedside/qnxsdc.slm.xml#L29) makes the gateway wait for the core's name, which the core attaches after `/dev/bedside`.
4. **Check upstream** (2 min): the [upstream contributions](#upstream-contributions) table, with the status of every PR and issue.

## Platform

| | |
|---|---|
| QNX | **8.0.5**: QNX SDP 8.0 Quick Start Target Image for QEMU (`qnx-base-8.0.5-r1`). `uname -r` prints `8.0.0` on every 8.0.x release; the package version identifies the point release. All evidence in this repo comes from this image. |
| Target | QEMU x86_64 (KVM) under WSL2 Ubuntu 24.04, bridged network `br-qnx` so WS-Discovery multicast works |
| Toolchain | Native build on the target: `abuild` 3.16, QNX clang 22.1.8, Python 3.14.0 (as qnx-ports/aports does). Host SDP: qcc / gcc 12.2.0 |

## Upstream contributions

Status checked on 14 December 2026.

| What | Where | Status |
|---|---|---|
| PR: `extra/python3-lxml` APKBUILD (lxml 6.2.1): builds on QNX 8.0.5, 2030 tests pass | qnx-ports/aports | [qnx-ports/aports#979](https://github.com/qnx-ports/aports/pull/979): **approved** by @angterence ("LGTM", 14 Dec), not merged yet. Both requested changes are applied (`CYTHON_WITH_COVERAGE=`, no `-D_QNX_SOURCE`). A follow-up that drops `-fPIC` (branch `extra/python3-lxml-drop-fpic`, 2030 tests OK) waits until qnx-ports' python3 sets `CCSHARED` (#977) |
| PR: `core/python3`: asyncio `SC_IOV_MAX` fallback + `CCSHARED="-fPIC"` (fixes #977) | qnx-ports/aports | [qnx-ports/aports#981](https://github.com/qnx-ports/aports/pull/981): **closed, not merged** (14 Dec). The maintainers took the asyncio fix another way: their python3 3.14.11 bump ([#993](https://github.com/qnx-ports/aports/pull/993), merged 14 Dec) carries the cherry-picked upstream patch from python/cpython#163487. The `CCSHARED` part is not in qnx-ports' python3 yet (#977 stays open); upstream CPython has it via #163494 |
| PR: ifaddr: use the BSD `sockaddr` layout and `IFF_MULTICAST` on QNX (it found no IP addresses at all) | ifaddr | [ifaddr/ifaddr#116](https://github.com/ifaddr/ifaddr/pull/116): **merged** by maintainer @jstasiak (f85bc7f). Not in a release yet: the latest is 0.2.0 |
| Issue: asyncio breaks when `sysconf('SC_IOV_MAX')` returns -1 (QNX does), so every multi-buffer stream write fails | CPython | [python/cpython#163474](https://github.com/python/cpython/issues/163474): reported and diagnosed by us; **fixed upstream** in [python/cpython#163487](https://github.com/python/cpython/pull/163487) (written by @ThanhNguyxn07, merged by asyncio maintainer @asvetlov), backported to 3.14 ([#163544](https://github.com/python/cpython/pull/163544)) and 3.15 ([#163543](https://github.com/python/cpython/pull/163543)). Closed as completed |
| Issue + PR: `configure.ac`: set `CCSHARED=-fPIC` on QNX (`Linux*\|GNU*\|QNX*)`), as the qnx-ports maintainers suggested; tested with `configure` on QNX 8.0.5 | CPython | PR [python/cpython#163494](https://github.com/python/cpython/pull/163494): **merged** by core developer @itamaro (6a95314), after approval by @picnixz. Issue [python/cpython#163493](https://github.com/python/cpython/issues/163493) closed as completed |
| Issue: `python3` `sysconfig CCSHARED` is empty on QNX 8.0.5, so C extensions build without `-fPIC` | qnx-ports/aports | [qnx-ports/aports#977](https://github.com/qnx-ports/aports/issues/977): open. #981 was closed without merging; fixed upstream in CPython by #163494 |
| Issue: Quick Start 8.0.5 lacks `getopt` and `date`, which `abuild-keygen`/`abuild-sign`/`abuild` need | qnx-ports/aports | [qnx-ports/aports#978](https://github.com/qnx-ports/aports/issues/978): open, no reply yet |
| PR: `extra/python3-ifaddr` (ifaddr 0.2.0 + a one-line QNX patch, until a release includes ifaddr#116) | qnx-ports/aports | [qnx-ports/aports#988](https://github.com/qnx-ports/aports/pull/988): **approved** by @angterence (14 Dec), who verified it on a Raspberry Pi 5 as well as qemu/x86_64. Not merged yet. `abuild -r` OK, 1 passed, 1 skipped |
| PR: `extra/python3-sdc11073` (sdc11073 3.0.0, built with hatchling) | qnx-ports/aports | [qnx-ports/aports#989](https://github.com/qnx-ports/aports/pull/989): open. Needs #988, #979 and @angterence's aiohttp PRs first. `abuild -r` OK; `check()` only imports, as the sdist has no tests. From apk alone, the smoke test passes 10/10 |
| Issue: Schematron passes a NULL `ctxt->URL` to `%s` in two error messages. glibc prints `(null)`; QNX's libc crashes. This is the lxml test excluded in #979 | libxml2 | [GNOME/libxml2#1247](https://gitlab.gnome.org/GNOME/libxml2/-/work_items/1247): reported, with root cause + suggested patch |
| PR: this codelab on the QNX codelabs site | qnx/codelabs | [qnx/codelabs#138](https://github.com/qnx/codelabs/pull/138): open, no review yet |
| Build notes on @angterence's PRs (what we needed to build them) | qnx-ports/aports | comments on [#953](https://github.com/qnx-ports/aports/pull/953#issuecomment-7623788051), [#957](https://github.com/qnx-ports/aports/pull/957#issuecomment-7623788793), [#954](https://github.com/qnx-ports/aports/pull/954#issuecomment-7623789548). #954 fixed upstream by @angterence (24e523e, a078858); #953 and #957 not updated yet |

On a python3 without the `SC_IOV_MAX` fix (qnx-ports' python3 before 3.14.11, #993), `demo/qnx_compat.py` applies the fallback at runtime. With a fixed python3 it does nothing (`qnx_compat=[]` in the logs).

## QNX evidence

Every result below was produced on QNX 8.0.5 (Quick Start image, QEMU x86_64) and logged in `evidence/`. Per the QNX licence, results are counts and pass/fail only.

| What we show | Evidence | Result |
|---|---|---|
| WS-Discovery multicast (239.255.255.250:3702) works both ways between QNX and Linux | `evidence/network/multicast-qnx805.log` | 10/10 received each way |
| `python3-lxml` 6.2.1 builds natively with qnx-ports' `abuild` and passes its test suite | `evidence/lxml/qnx805-abuild-r-after-review.log` | build OK; 2030 tests, OK |
| The one lxml test that crashes on QNX: deprecated non-ISO Schematron with an empty schema | `evidence/lxml/qnx805-abuild-r-first-run-segv.log` | SIGSEGV at test 1796/2036; excluded in `check()`, `lxml.isoschematron` still tested. Root cause is in libxml2, not QNX: [libxml2#1247](https://gitlab.gnome.org/GNOME/libxml2/-/work_items/1247) |
| lxml tests run directly, outside `abuild` | `evidence/lxml/qnx805-lxml-tests-noschematron.log` | 2030 tests, OK |
| `ifaddr` with our QNX patch finds the guest's addresses (unpatched: none) | `evidence/ifaddr/qnx805-ifaddr-patched.log` | `vtnet0` 192.168.77.114 found; upstream tests 2 passed, 1 skipped |
| `python3` r6 (#981) builds; lxml then builds without its own `-fPIC`; the SDC provider needs no runtime workaround | `evidence/python3/qnx805-python3-r6-build-and-checks.log` | `abuild` rc=0; `qnx_compat=[]` |
| Dräger `sdc11073` provider on QNX, consumer on Linux: discovery, GetMdib, WS-Eventing subscription | `evidence/sdc/qnx805-smoke-e2e.log` | 10/10 reports, `RESULT PASS` |
| Bedside monitor: `kill -9` of the SDC gateway while the alarm is on; QNX SLM restarts it | `evidence/bedside/qnx805-fault-isolation.log`, `…-slm.log` | 3/3 kills recovered, 33/33 checks, RT core never restarted, `RESULT PASS` |
| rtcore's resource manager: `cat /dev/bedside/alarm` before, during and after each `kill -9` | `evidence/bedside/qnx805-fault-isolation-dev-bedside-alarm.txt` | 12/12 reads `ACTIVE` |
| The same test with the fallback supervisor, `supervise.py` (no SLM, so no `/dev/bedside`: that check is reported n/a) | `evidence/bedside/supervise-fallback/qnx805-fault-isolation.log` | 3/3 kills recovered, 30/30 checks, `RESULT PASS` |
| Baseline: the same `kill -9` with the alarm and the SDC provider in one process (`demo/baseline/monolith.py`: the same alarm logic, the same SLM restart) vs the QNX split | `evidence/baseline/qnx805-baseline.log` | alarm ticks logged in the 10 after each kill: one process 6, 7, 6; QNX split 10, 10, 10. Missed: 11 of 30 vs 0 |
| No supervisor: the same one-process monolith started by hand, nothing restarts it (alarm silent until restarted by hand) | `evidence/baseline/qnx805-baseline.log` | alarm ticks logged in the 10 after each kill: 0, 0, 0. Missed: 30 of 30 |
| Chaos: 30 seeded faults on the gateway (7 × `kill -9`, 13 × `SIGSEGV`, 10 × `SIGSTOP` held, then `SIGCONT`) | `evidence/bedside/qnx805-chaos.log` | 30/30 recovered; every alarm tick present; `/dev/bedside/alarm` `ACTIVE` at every read; every hold really stopped (`pidin`); RT core never restarted; gateway publishing again at the end; `RESULT PASS` |
| The chaos checks can fail: the same report on doctored copies of the logs | `evidence/bedside/qnx805-chaos-doctored.log` | 7/7 doctored copies caught (`FAIL`) |
| Sender check: a client running as another user (`user1`) sends to the RT core while the alarm is on | `evidence/bedside/qnx805-rogue-client.log` | 200/200 refused (`EPERM`), no tick missed, `RESULT PASS`; the same client as `qnxuser` is served (the limitation) |

## Bedside monitor demo

```
QNX 8.0.5 (QEMU)                                                 WSL2 Ubuntu
┌──────────────────────────┐  MsgSend   ┌─────────────────────┐  SDC (WS-Discovery,   ┌──────────────────┐  JSON over   ┌───────────┐
│ rtcore (C++, SCHED_FIFO) │◄───────────│ gateway.py          │  GetMdib, WS-Eventing)│ consumer_ws.py   │  WebSocket   │ dashboard │
│ 100 ms timer pulses      │ MsgReply   │ sdc11073 provider   │──────────────────────►│ sdc11073 consumer│─────────────►│ index.html│
│ tachycardia alarm, slog2 │───────────►│ (restarted by       │                       │ :8765            │              │           │
└──────────────────────────┘            │  QNX SLM)           │                       └──────────────────┘              └───────────┘
                                         └─────────────────────┘
```

- `demo/bedside/rtcore.cpp` owns the (simulated) vitals and the alarm: HR > 120/min for ≥ 2 s. It only ever replies to the gateway, so a hung or dead gateway can't block it. It serves only the gateway's user: each message's sender is checked with `ConnectClientInfo()`, and anyone else gets `EPERM`.
- rtcore is also a small **resource manager**: `/dev/bedside/vitals` (`HR=137 SpO2=96 NIBP=120/79`) and `/dev/bedside/alarm` (`ACTIVE` or `OK`), read-only, mode `0444`. They are served by their own thread at normal priority. The RT loop publishes to them with one lock-free atomic store, so a slow reader can't hold it up. Attaching a pathname needs the `pathspace` ability, which SLM gives this non-root process (`<SLM:ability>`). rtcore drops it as soon as it has attached. Started without it, as under `supervise.py`, rtcore logs a warning and runs on without the files.
- `demo/bedside/gateway.py` reads snapshots over QNX message passing (`name_open` + `MsgSend` via ctypes) and publishes HR, SpO2, NIBP and the alarm in an SDC MDIB (`mdib.xml`).
- `demo/bedside/qnxsdc.slm.xml` is the QNX System Launch and Monitor config. SLM starts `rtcore`, waits for its channel `/dev/name/local/qnxsdc-vitals`, then starts the gateway, and restarts the gateway whenever it dies (`<SLM:repair>restart</SLM:repair>`). `run-qnx.sh` runs our own `slm` instance through sudo, with `-n /dev/slm-qnxsdc -R 10/min`; both components run as `qnxuser`. `-R 10/min` raises SLM's default of 2 restarts a minute, because the fault test kills the gateway 3 times. **Fallback:** `SUPERVISOR=python sh run-qnx.sh start` uses `demo/bedside/supervise.py` instead, all as `qnxuser`. `run-qnx.sh` also falls back by itself, and says so, if `slm` is missing or sudo asks for a password.
- `demo/bedside/consumer_ws.py` (WSL) discovers the device by EPR, reconnects by itself, and serves the feed and the dashboard on port 8765. The JSON contract is the comment at the top of `demo/dashboard/index.html`.

Run it:
```
bash scripts/guest-clock.sh                                  # once per boot: chrony on the guest
ssh qnxuser@192.168.77.114 'sh ~/work/demo/bedside/run-qnx.sh start'   # SLM: rtcore, then the gateway; `status` lists both
_src/venv-consumer/bin/python demo/bedside/consumer_ws.py    # then open http://localhost:8765/?ws=ws://localhost:8765
bash demo/bedside/fault-test.sh 3                            # the kill -9 test, writes evidence/bedside/
bash demo/demo.sh                                            # or all of it, scene by scene (--auto: no pauses)
```

**Fault isolation** (`evidence/bedside/qnx805-fault-isolation.log`): 3 × `kill -9` of the gateway while the alarm was on, run on the guest with 2 GB RAM.

| check, per kill | result |
|---|---|
| SLM saw the gateway exit (SIGKILL) and started a new one | 3/3 |
| new gateway publishing on SDC again | 3/3 |
| RT core noticed the silent gateway, kept running, then served the new one | 3/3 |
| local `ALARM ACTIVE` line every second, none missed | 3/3 |
| local alarm never switched off | 3/3 |
| consumer saw the link drop and reconnected by itself | 3/3 |
| alarm still on after reconnect | 3/3 |
| `cat /dev/bedside/alarm` read `ACTIVE` before, during and after the kill | 3/3 |
| RT core: the same process before the first kill and after the last | yes |

`RESULT PASS`. Under the fallback `supervise.py`, every check passes too, except the `/dev/bedside` one, which is reported n/a: nothing gives rtcore the pathspace ability there (`evidence/bedside/supervise-fallback/`). The saved logs keep the order of events but no timestamps: per the QNX licence, we publish no QNX timer or IPC timing.

**Chaos test** (`evidence/bedside/qnx805-chaos.log`): 30 faults on the gateway from a seeded plan: `kill -9`, `SIGSEGV`, and `SIGSTOP` held, then `SIGCONT`. Checks: every once-a-second alarm tick present, `/dev/bedside/alarm` `ACTIVE` at every read, rtcore the same process throughout, each fault recovered, and the gateway publishing on SDC again at the end. During each hold, `pidin` must show the gateway really stopped (threads `STOPPED`, none `RUNNING` or `READY`; threads blocked in the kernel keep that state until they unblock). SLM restarts on death, not on a hang: a held gateway stays hung until `SIGCONT`, and its SDC output stops meanwhile. rtcore is unaffected, because `MsgReply()` never waits on the client. To show the checks can fail, the same report runs on 7 doctored copies of the logs (a tick deleted, a read changed to `OK`, a held thread shown `READY`, and so on): all 7 `FAIL` (`qnx805-chaos-doctored.log`).

**Sender check** (`evidence/bedside/qnx805-rogue-client.log`): a client running as `user1` (uid 1001) opens the core's channel and sends 200 requests while the alarm is on: all 200 get `EPERM`, rtcore logs one `REFUSED` line, and the alarm, `/dev/bedside/alarm` and the gateway carry on. The same client run as `qnxuser` is served: rtcore and the gateway share that uid, so the check keeps other users out but can't tell two `qnxuser` processes apart.

**Baseline** (`evidence/baseline/qnx805-baseline.log`): `demo/baseline/monolith.py` runs rtcore's alarm logic (copied line for line, with the rtcore line numbers in its comments) and the same `sdc11073` provider in one Python process, under SLM with the same restart. We kill it, and in a second run the split gateway, 3 times each, only while the alarm is on, at the same fixed point. Of the 10 alarm ticks that should follow each kill, one process logged 6, 7 and 6 (missed 11 of 30), the QNX split 10, 10 and 10 (missed 0). On a restart the simulated patient carries on where it was, which is the fair choice for the monolith: it raises the alarm again as soon as it has seen 2 s of high heart rate. With no supervisor (`PHASES=nosup`, the monolith started by hand and restarted by hand only between rounds), the alarm stays silent until that restart: 0, 0 and 0 ticks (missed 30 of 30).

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

## Why QNX for this

A bedside monitor has one job that must never stop (alarm on a dangerous heart rate) and one that is allowed to fail (talk to the network). QNX lets us keep those apart with the OS itself, not with care in one big program:

- **Process isolation.** The alarm (`rtcore`, C++) and the SDC gateway (Python, `sdc11073`, lxml, aiohttp) are separate processes with separate address spaces. A crash anywhere in the large network stack can't corrupt the alarm's memory. Evidence: 3/3 `kill -9`s of the gateway, and the local alarm never stopped or skipped a beat. The baseline puts the same alarm logic in the same process as the SDC provider: after the same `kill -9` under the same restart rule, it missed 11 of 30 alarm ticks; the split missed 0.
- **Sender identity from the kernel.** On every message, `ConnectClientInfo()` tells the core who sent it, with credentials the kernel vouches for; anyone but the gateway's user gets `EPERM`. **Limitation:** rtcore and the gateway both run as `qnxuser`, so this keeps other users out but can't tell two `qnxuser` processes apart. Evidence: a client running as `user1` sent 200 messages, all refused, and the alarm missed no tick; the same client as `qnxuser` was served.
- **Message passing that can't stall the server.** The gateway asks for data with `MsgSend`; the core answers with `MsgReply`, which never waits on the client. If the client dies mid-call, the kernel cleans up and the reply just fails. Evidence: the core logged `GATEWAY SILENT` on every kill and kept running.
- **Priorities.** The core runs `SCHED_FIFO` at priority 30, above every normal process (10), with no root needed. With message-passing priority inheritance, the core handles a low-priority gateway's request at the gateway's priority, so the network side can't borrow the alarm's priority.
- **System Launch and Monitor.** QNX's own SLM starts the components in order and restarts the gateway when it dies (`demo/bedside/qnxsdc.slm.xml`). The core is set to `<SLM:repair>none</SLM:repair>` on purpose: if it ever died, that should be visible, not hidden by a quiet restart. Evidence: SLM logged each `kill -9` (`terminated by uncaught signal 9`) and restarted the gateway 3/3 times; each new gateway published on SDC again, the Linux consumer reconnected by itself with the alarm still on, and the core's process never changed. `supervise.py` stays as a documented fallback. SLM restarts on death, not on a hang: in the chaos test, a `SIGSTOP`ped gateway stayed hung until `SIGCONT` and SLM restarted nothing, while the core, which only `MsgReply()`s, carried on (10/10 holds, no tick missed).
- **Resource managers.** In QNX, a file is just a server that answers messages. A few dozen lines of `iofunc` code make the core's alarm state a file that any process, or a nurse at a shell, can `cat`, with Unix permissions (`0444`). Evidence: 12/12 reads said `ACTIVE`, before, during and after every `kill -9` of the gateway.
- **POSIX and a native toolchain.** Dräger's `sdc11073` runs unmodified on QNX 8.0; what it needed we built natively with qnx-ports' `abuild` and reported or sent upstream: lxml, ifaddr and sdc11073 packages, the ifaddr fix (merged), and two CPython issues. One is fixed upstream by others; the other is our PR, merged into CPython.

## License compliance

- **QNX licence (4.6(i)):** per the QNX licence and the organisers' guidance, this repo publishes no QNX timer or IPC timing: only counts, pass/fail and settings (such as the 100 ms timer period and priority 30). In the logs, timing values are replaced by `[redacted]` or removed.
- **Our code** is GPL-3.0-or-later (`LICENSE`). Every file carries an SPDX header, or is covered by `REUSE.toml`, and `reuse lint` passes (REUSE 3.3). Files adapted from sdc11073 stay MIT, with Dräger's notice at the top. Our patches keep their upstream's licence: MIT for ifaddr, PSF-2.0 for CPython. The full list, with what we copy, adapt, patch or only depend on, is in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
- **GPL-3.0 compatibility:** every library our code imports is under a GPL-3.0-compatible licence: MIT, BSD-3-Clause, X11, ZPL-2.0, ElementTree, Apache-2.0 or PSF-2.0.
- **chrony (GPL-2.0-or-later) and BusyBox (GPL-2.0-only)** are only installed or used on the QNX guest, from QNX's own package repo or image. We don't distribute them, and our code doesn't link them.
- **@angterence's pull requests** are referenced and pinned by commit in `ports/aports/build-chain.sh`, not copied into this repo.
- **QNX:** a non-commercial project, built under the QNX Everywhere licence (QNX SDP 8.0 and the 8.0.5 Quick Start image). **This repo contains no QNX SDP files, images or binaries.** We verified this on 2026-12-13 by scanning the tree and all 196 blobs in the git history: no ELF files, no `.ifs`, `.vmdk` or other image files, and no SDP headers or licence keys. Only paths are mentioned in docs and scripts.

**Trademarks.** QNX is a trademark of BlackBerry Limited. Dräger is a trademark of Drägerwerk AG & Co. KGaA. IEEE 11073 is a standard of the IEEE. Philips, GE and Vital Sync are trademarks of their owners, named only to cite public FDA recall records. This project is not affiliated with or endorsed by them.

## Credits and licences

- [Dräger sdc11073](https://github.com/Draegerwerk/sdc11073) (MIT): the SDC stack on both ends. `demo/smoke/` is adapted from its tutorial, and `mdib.xml` is the tutorial's file; `demo/bedside/mdib.xml` follows its structure.
- `demo/dashboard/index.html`: the web dashboard, by Jemima Manwana.
- [chrony](https://chrony-project.org/) (GPL-2.0-or-later), from the QNX 8.0.5 package repo, keeps the guest clock right.
- [lxml](https://lxml.de/) (BSD-3-Clause), [libxml2](https://gitlab.gnome.org/GNOME/libxml2) (MIT), [libxslt](https://gitlab.gnome.org/GNOME/libxslt) (X11), [ifaddr](https://github.com/ifaddr/ifaddr) (MIT), [aiohttp](https://github.com/aio-libs/aiohttp) (Apache-2.0).
- [qnx-ports/aports](https://github.com/qnx-ports/aports): APKBUILD conventions, and the packages above.
- This repository: GPL-3.0-or-later (`LICENSE`); third-party details in `THIRD_PARTY_NOTICES.md`.
