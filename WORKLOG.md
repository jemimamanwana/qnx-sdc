# WORKLOG

All commands run in WSL2 Ubuntu 24.04 unless noted. SDP environment: `source ~/qnx800/qnxsdp-env.sh`.

---

## 2026-12-11: Step zero, collision check, Phase 0 spike

### Host environment (verified)
| Item | Value |
|---|---|
| Host | Windows 11, WSL2 Ubuntu 24.04.3, 12 cores, 7 GB RAM |
| QNX SDP | 8.0 at `~/qnx800`; `QNX_TARGET=~/qnx800/target/qnx` |
| Toolchain | qcc, gcc 12.2.0 (`gcc_ntox86_64`, `gcc_ntoaarch64le`) |
| Target libs in SDP | OpenSSL 3.0.22, `sys/slog2.h`, libsocket, libiconv + `iconv.h`, libxml2 2.x (`.so.16`, no headers), Python 3.13 (+ `Python.h`, `_ctypes`, `_ssl`, `_asyncio`) |
| KVM | `/dev/kvm` usable (user in `kvm` group) |

> **QNX note (for Jemima):** `qnxsdp-env.sh` must be *sourced* (not run) in each new shell. It sets `QNX_HOST` (host tools such as `qcc`, `mkqnximage`) and `QNX_TARGET` (headers and libs for the target). `qcc -V gcc_ntox86_64` selects the target CPU.
>
> Pitfall hit today: `wsl.exe -- bash -lc '... $QNX_TARGET'` printed an empty value because `wsl.exe` hands the command to a second shell that expands `$VAR` before bash sources the env script. Fix: put commands in a script file and run `wsl.exe -d Ubuntu --exec bash script.sh` (from Git Bash also set `MSYS_NO_PATHCONV=1`).

### Collision check
- GitHub repo search `qnx sdclib`, `qnx 11073`, `qnx sdc medical`, `xerces qnx`, `sdclib qnx`: **no results**.
- `qnx-ports/build-files/ports`: no xerces-c. Has `icu`, `libiconv`, `libxml2`, `pugixml`, `tinyxml2`.
- `gh search code xerces --owner qnx-ports`: only incidental mentions (ogre, vlc, eigen), no port.
- Devpost gallery (qnx.devpost.com/project-gallery): **HTTP 403 to automated fetch; Jemima to check manually.**
- Only "QNX" hits inside sdclib are its bundled Poco's QNX build config (`Dependencies/Poco/build/config/QNX`, `FPEnvironment_QNX.cpp`), which helps a port.

### QEMU target image
```bash
ssh-keygen -q -t ed25519 -N '' -C qnx-sdc -f ~/.ssh/qnxsdc_ed25519   # project key, separate from other projects
mkdir -p ~/qnx-sdc/target/qemu-x86_64 && cd ~/qnx-sdc/target/qemu-x86_64
mkqnximage --noprompt --type=qemu --arch=x86_64 --hostname=qnxsdc --ip=192.168.77.2 \
  --ssh-ident=$HOME/.ssh/qnxsdc_ed25519.pub --python=yes --data-size=512
```
Built. Output: `output/ifs.bin`, `output/disk-qemu.vmdk`. Not yet booted (needs the bridge, below).

> **QNX note:** `mkqnximage` assembles a bootable image: `ifs.bin` is the *image filesystem* (kernel `procnto` + startup + boot-time binaries), the disk holds system and data partitions. Networking for QEMU is **not** a `mkqnximage` flag: `qemu/runimage` reads env var `OPT_NETWORK` (`nat` → virbr0/br0 with dnsmasq; `bridge:<name>` → an existing bridge) and always uses `-netdev bridge` via `qemu-bridge-helper`.

### Networking plan (multicast between WSL and QNX guest)
- Bridge `br-qnx` 192.168.77.1/24 in WSL, guest 192.168.77.2 static. IGMP snooping off; route `224.0.0.0/4` via `br-qnx`.
- Needs root once per WSL boot: `scripts/host-setup.sh` (apt packages, setuid `qemu-bridge-helper`, `/etc/qemu/bridge.conf`) and `scripts/net-up.sh`.
- **BLOCKED: sudo needs Jemima's password.** Then: `OPT_NETWORK=bridge:br-qnx mkqnximage --run=-h`, ssh in, multicast test both directions.

### Phase 0: SDCLib/C spike
Pinned: `surgitaix/sdclib` @ `8c1a81539a61b6a268530250770f54627a784516` (2026-10-27), `apache/xerces-c` @ `v3.3.0` (`31b4b3a0…`).

**Finding 1: upstream is closed.** README commit `8c1a8153` (2026-10-27) says:
> No longer maintained: … Issues and pull requests will not be processed.
> Not interoperable with other SDC implementations: Core features such as the Eventing Service are not compatible with other IEEE 11073 SDC implementations.

**Finding 2: confirmed in source.** Namespace counts in `src/ include/ datamodel/`:
| Spec | SDCLib uses | IEEE 11073-20702 / sdc11073 uses | Match |
|---|---|---|---|
| WS-Discovery | `docs.oasis-open.org/ws-dd/ns/discovery/2009/01` | same | yes |
| WS-Addressing | `www.w3.org/2005/08/addressing` | same | yes |
| BICEPS | `11073-10207-2017/{participant,message,extension}` | same | yes |
| WS-Eventing | `schemas.xmlsoap.org/ws/2004/08/eventing` (member submission) | `www.w3.org/2011/03/ws-evt` (W3C rec) | **no** |

So a Dräger `sdc11073` consumer can probably *discover* an SDCLib provider and *GetMdib*, but **cannot subscribe** to metric/alert reports. The brief's acceptance demo ("unmodified Dräger consumer … subscribes, and receives live metrics and alarms") is not reachable with SDCLib without rewriting its eventing layer (namespace, actions, subscription-manager semantics). Estimate: well over the 1.5-day NO-GO threshold, and no upstream to accept it.

**Finding 3: alternatives.** The only other C++ SDC repo found is `manju89jay/sdc-monitor-mock` (personal learning project, 0★). The maintained open-source stack is Dräger `sdc11073` (Python, v3.0.0, pushed 2026-12-09). Its deps: `lxml>=6.0.2`, `ifaddr`, `aiohttp>=3.14.4`. QNX SDP 8.0 ships Python 3.13 (with ctypes/ssl/asyncio) and libxml2, but **not libxslt or lxml**.

Portability grep and native host build of SDCLib: **not run yet** (native build needs the apt packages → sudo).

### Verdict
**SDCLib/C path as written in the brief: NO-GO.** Not because it can't be compiled for QNX, but because the result can't do the cross-vendor demo and its upstream won't take PRs. Options sent to Jemima; waiting on her decision.

### Decision (Jemima, 2026-12-11): Option A
Run the Dräger `sdc11073` stack on QNX; C++ RT core feeds it over QNX message passing. Main upstream contribution: `python3-lxml` APKBUILD for qnx-ports/aports. Xerces-C dropped unless everything else is done. SDCcc conformance run is a stretch goal.

### Multicast test: PASS
`OPT_NETWORK=bridge:br-qnx mkqnximage --run=-h` boots QNX 8.0.0 under KVM; guest `vtnet0` 192.168.77.2.
`scripts/mcast-test.py` on 239.255.255.250:3702: **10/10 WSL→QNX, 10/10 QNX→WSL**. Log: `evidence/network/multicast-20261211.log`.
Note: the minimal guest has no default route; senders must set `IP_MULTICAST_IF` (sdc11073 binds to an adapter explicitly).

> **QNX note:** `mkqnximage --run=-h` starts QEMU in the background and leaves its pipe open, so a wrapper script that pipes it into `tail` never returns. Check boot with `ping`/`ssh` instead.

### qnx-ports/aports survey
- Alpine-style tree, branch `edge`, merges almost daily. PR title convention `extra/python3-<name>: new` / `new aport`. PR bodies state what it's needed by and "Tested on x86_64 and aarch64 (QNX 8.0.5) with `abuild -r`: N passed".
- **Packages build natively on QNX** with `abuild` (e.g. `cython` uses `CC=clang`, `CPPFLAGS=-D_QNX_SOURCE -fPIC`, `gpep517 build-wheel`). Not cross-compiled from Linux.
- Present: `core/libxml2` 2.15.3, `extra/libxslt` 1.1.45, `extra/cython` 3.2.4, `python3-attrs`, `python3-idna`, `python3-pytest`.
- **aiohttp chain already in open PRs by @angterence (QNX):** #953 aiohttp, #954 yarl, #949 multidict, #956 propcache, #966 frozenlist, #962 aiosignal, #963 aiohappyeyeballs. We reuse those branches; no duplicate work.
- **Missing, nobody working on it: `python3-lxml`** (needed by checkdepends of python3-elementpath and python3-pygments). That's our PR. `ifaddr` also missing (pure Python; small second PR if needed).
- build-files only has Python ports for numpy/numpy2/pytorch; aports is where `python3-*` live, so the lxml PR goes to aports.

### Native build host: QNX Quick Start image (already in the SDP)
`~/qnx800/images/qemu/qemu` (unpacked, 50 GB sparse disk) was built from `br-release-805r1` (QNX 8.0.5) and contains `abuild`, `apk`, `gcc`, `llvm22`/clang, `cmake`, `git`, `python3.14`, `pip`. That's the aports maintainers' environment. It uses DHCP and needs internet, so `net-up.sh` now adds NAT (MASQUERADE out the WSL uplink) and dnsmasq DHCP/DNS on br-qnx (.100–.150). **Needs `sudo bash scripts/net-up.sh` again.**

### Native build host up (QNX 8.0.5 Quick Start)
- `scripts/run-quickstart.sh` boots a sparse copy (`~/qnx-sdc/target/quickstart`, 48 GB apparent / 4.9 GB real) on br-qnx; DHCP gave 192.168.77.114. `uname`: `QNX qnxqemu 8.0.0 2026/06/05`, Python 3.14.0, QNX clang 22.1.8, abuild 3.16.0_p2, apk repos `repo.oss.qnx.com/8.0.5/{core,extra}`.
- Login `qnxuser`/`qnxuser` (QNX docs), in groups `abuild` and `sudo`. `scripts/qnx-buildhost-setup.sh` installs our SSH key, abuild key, aports checkout.
- All lxml makedepends are in the 8.0.5 repo: cython 3.2.4, libxml2-dev 2.15.3 (libxml2.13-dev 2.13.9 also exists), libxslt-dev 1.1.45, python3-dev 3.14.0, gpep517, setuptools, wheel.

**Snags on the image (candidates to report to qnx-ports):**
1. No `getopt` command and no package providing it → `abuild-keygen` and `abuild-sign` fail (`getopt: cannot execute`). No `date` command either → `abuild` fails at `_starttime=$(date -u +%s)`. Workaround: busybox (installed) has both applets: `ln -s /usr/bin/busybox ~/bin/{date,getopt}`. busybox getopt output matches util-linux.
2. Non-login ssh PATH is `/proc/boot:/system/bin` (no `/usr/bin`); `~/work/build-env.sh` fixes PATH for builds.
3. **QNX Python 3.14 `sysconfig CCSHARED` is `''`** (Linux: `-fPIC`). setuptools therefore compiles C extensions without `-fPIC` and the link of `etree.cpython-314.so` fails: `relocation R_X86_64_PC32 against symbol ... can not be used when making a shared object; recompile with -fPIC`. This is why `extra/cython` adds `-fPIC` to CPPFLAGS. Fix in our APKBUILD: `CPPFLAGS="$CPPFLAGS -D_QNX_SOURCE -fPIC"`. Root-cause fix belongs in the python3 aport.

> **QNX note:** `abuild -r` = build the APKBUILD in the current dir, installing makedepends with `apk` first (via setuid `abuild-sudo`, allowed for the `abuild` group) and removing them afterwards. Built packages land in `~/packages/<repo>/<arch>/`, signed with the key from `~/.abuild/abuild.conf`.

### Version policy (Jemima, 2026-12-11): QNX 8.0.5 only
All demo, docs and evidence use the **QNX 8.0.5 Quick Start image** (`qnx-base-8.0.5-r1`). The earlier multicast run on the SDP's minimal `mkqnximage` guest (8.0.0) is superseded; its log was removed from history and that VM stopped.
> **QNX note:** `uname -r` reports `8.0.0` on every 8.0.x release; the point release shows in the installed `qnx-base` package (`apk info -v | grep ^qnx-base-`). Evidence logs record both.

Evidence logs never contain hostnames: `mcast-test.py` labels packets with the OS name, and log capture runs `sed "s/$(hostname)/host/g"`.

### Multicast test on QNX 8.0.5: PASS
192.168.77.1 (WSL) ↔ 192.168.77.114 (QNX 8.0.5), 239.255.255.250:3702: **10/10 each direction**. `evidence/network/multicast-qnx805.log`.

## 2026-12-11 (afternoon): Option A end-to-end: **GO**

### python3-lxml on QNX 8.0.5: built + tested with `abuild -r`
- `extra/python3-lxml` (lxml 6.2.1, libxml2 2.15.3, libxslt 1.1.45, cython 3.2.4, Python 3.14.0) builds and packages: `python3-lxml-6.2.1-r0.apk`.
- First check() run: 1795/2036 tests ok, then **segfault** in `test_schematron_invalid_schema_empty`. Reproduced standalone: `etree.Schematron(<empty schema>)` → SIGSEGV. lxml's *deprecated non-ISO* Schematron API.
  - Linux, official wheel (libxml2 2.14.6): clean `SchematronParseError`.
  - Linux, lxml built against libxml2 2.15.3 with defaults: libxml2 2.15 builds **without** Schematron unless `--with-legacy`/`--with-schematron`; QNX's libxml2 aport enables `--with-legacy`. So this code path is rarely exercised with 2.15; not yet shown to be QNX-specific. TODO: Linux build with Schematron enabled.
  - check() now excludes `lxml/tests/test_schematron.py` only (`TESTOPTS="'!test_schematron'"`); `lxml.isoschematron` still tested. Result: **Ran 2030 tests, OK** (`evidence/lxml/`).

### aiohttp chain from @angterence's open qnx-ports/aports PRs: all built
#957 expandvars, #956 propcache, #949 multidict, #966 frozenlist, #962 aiosignal, #963 aiohappyeyeballs, #954 yarl, #953 aiohttp, pinned to PR head commits in `ports/aports/build-chain.sh`, built with `ABUILD_BOOTSTRAP=1` (skips check(); their checkdepends are in further unmerged PRs). Three local fixes needed, all documented in the script, all feedback for those PRs:
1. #953 aiohttp `depends` lists `python3-async-timeout` and `python3-idna-ssl`: not in the 8.0.5 repo or any PR, and unused by aiohttp 3.14 on Python 3.14 → removed locally.
2. #957 expandvars has a sha512sums entry for `pytest9.patch`, which isn't in `source=` → "Number of checksums(4 / 2) does not correspond to number of sources(1)". Line dropped.
3. #954 yarl ships `001-test_url_py.patch`, `002-tox_ini.patch` without checksums → `abuild checksum`.

### ifaddr: no IPs on QNX → patch
`ifaddr.get_adapters()` returned adapters without addresses on QNX: io-sock's `struct sockaddr` has BSD layout (`sa_len` first) and `IFF_MULTICAST 0x8000`, but ifaddr only picks that for darwin/freebsd/openbsd. sdc11073's `WSDiscoverySingleAdapter` uses ifaddr, so SDC can't bind without it. 3-line patch on master (`ports/ifaddr/patches/0001-…`); upstream tests 2 passed / 1 skipped on QNX (`evidence/ifaddr/`).

### CPython asyncio on QNX: `SC_IOV_MAX = -1`
First e2e run: discovery, GetMdib and Subscribe worked, but every notification failed on the QNX side: `ValueError: Stop argument for islice() must be None or an integer` in `asyncio/selector_events.py _get_sendmsg_buffer`. Cause: `os.sysconf('SC_IOV_MAX')` returns **-1** on QNX (POSIX "indeterminate"; `IOV_MAX` undefined in `<limits.h>`), and asyncio uses it as a slice bound whenever `socket.sendmsg` exists. Any asyncio stream write with >1 queued buffer breaks. Workaround: `demo/qnx_compat.py` sets it to `_XOPEN_IOV_MAX` (16). Real fix belongs in CPython (and QNX's python3 aport until then).

### End-to-end result
`demo/smoke/provider.py` on QNX 8.0.5 (unmodified sdc11073 3.0.0) ↔ `demo/smoke/consumer.py` on WSL: discovered, connected, subscribed, **10/10 EpisodicMetricReports received at 1 Hz**. `evidence/sdc/qnx805-smoke-e2e.log`.
Known: QNX guest clock several minutes behind the host (no NTP in the image) → consumer warns "age of states outside limit". Fix before demo.

> **QNX note:** POSIX lets `sysconf()` return -1 *without* setting errno for limits that have no fixed value. QNX does that for `_SC_IOV_MAX`; Linux returns 1024. Code that treats the return as a number without checking for -1 breaks on QNX.

## 2026-12-11 (evening): upstream posted, python3 fixed, bedside monitor + fault isolation

### Upstream (texts approved by Jemima; see `docs/upstream-drafts.md`)
- Opened qnx-ports/aports#979 (python3-lxml) and ifaddr/ifaddr#116 (pydron/ifaddr now redirects to ifaddr/ifaddr); filed python/cpython#163474. Before filing, I checked that the CPython reproducer raises the same `ValueError` on Linux (Python 3.12) once `SC_IOV_MAX` is forced to -1.
- Comments on @angterence's #953, #957, #954 with what we needed to build them.
- core/python3 pkgrel 6 (asyncio patch + `CCSHARED="-fPIC"` + removes the stray `.swp`): built with `abuild -r` on 8.0.5, then all four checks passed before the PR went up as qnx-ports/aports#981:
  - CCSHARED `''` → `'-fPIC'`;
  - the reproducer goes from `ValueError` to passing;
  - python3-lxml builds without its own -fPIC;
  - the sdc11073 e2e test passes (10/10) with `qnx_compat=[]`.
  Evidence: `evidence/python3/`.

### Bedside monitor: RT core + gateway as separate processes
- `rtcore` builds natively on 8.0.5 (`clang++ … -lslog2`; needs `apk add qnx-libslog2-dev`). `qnxuser` may use SCHED_FIFO at priority 30, no root needed.
- The gateway polls the core at 4 Hz (`MsgSend`), and the core only `MsgReply`s.

> **QNX note: message passing.** A server makes a *channel* and gives it a name (`name_attach`). A client finds it (`name_open`) and sends with `MsgSend`, which blocks until the server answers with `MsgReply`. The server never waits on the client: if the client dies mid-call, the kernel cleans up and the server's reply just fails. That's why a crashing gateway can't stall the alarm.

- Snags found on the way:
  - `ctypes.CDLL('libc.so')` **segfaults** in Python on the Quick Start image. Processes run on the boot image's `/proc/boot/libc.so.6`, but `libc.so` → `/usr/lib/libc.so.6` is a *different* file, and loading a second libc crashes. `CDLL(None)` (the already-loaded libc) works.
  - On QNX 8, `name_open` to a local name sends no `_IO_CONNECT` to the server, so the core can't count connections. It tracks gateway liveness from the requests instead ("GATEWAY SILENT / POLLING again").
  - QNX `sh` is a ksh with a built-in alias `stop='kill -STOP'`, so a shell function named `stop()` is a syntax error. Renamed it to `stop_all`.
  - **Reconnect bug:** after the gateway restarts, sdc11073's WS-Discovery cache keeps the *old* XAddrs. The new provider listens on a new port, but its MetadataVersion is still 1, and updates that don't raise the MetadataVersion are ignored. So the consumer got ECONNREFUSED forever. Fix: `clear_remote_services()` before each rediscovery. A possible upstream note for sdc11073 (a restarted provider should bump its MetadataVersion).

### Fault isolation: PASS (`evidence/bedside/`)
`demo/bedside/fault-test.sh 3` kills the gateway with `kill -9` three times while the alarm is on:
- 3/3: the supervisor saw the exit and started a new gateway, which published on SDC again;
- 3/3: the RT core kept printing `ALARM ACTIVE` every second, none missed, and no ALARM OFF;
- 3/3: the consumer saw the link drop and reconnected by itself, alarm still on.
Per the QNX licence, no recovery times are published; the report is pass/fail.

### Clocks
- **Guest:** chrony from the 8.0.5 repo (`scripts/guest-clock.sh`); it locks to NTP shortly after start. `ntpd` can't do it: the guest's clock rate error under QEMU/KVM is larger than ntpd can slew. `/run` isn't writable on the image, so chrony keeps its state in `/tmp`.
- `ClockAdjust()` works on QNX 8. But a fixed correction was the wrong tool, because the measured drift kept changing:
- **WSL's own clock is the unstable one here.** Against NTP it runs ~1.9% fast, and Hyper-V steps it back ~0.5 s every ~30 s, so the guest's drift relative to WSL looked erratic. Rules that follow: never use WSL wall time as a reference; the fault test measures WSL intervals with `CLOCK_MONOTONIC`, which still runs ~2% fast but has no steps. Optional, needs sudo: running chrony in WSL too would fix the host side.

## 2026-12-11 (night): licence compliance

- REUSE 3.3 compliant (`reuse lint`): SPDX headers, `REUSE.toml`, `LICENSES/`, `THIRD_PARTY_NOTICES.md`. Scanned the tree and the whole git history for QNX SDP material: none.

> **QNX note: priority inheritance in message passing.** `pidin` sometimes shows `rtcore` at `10f` instead of `30f`. When a server thread receives a message, QNX runs it at the *sender's* priority (here the gateway's 10) while it handles that message. The timer pulses are sent at priority 30, so each tick raises it back. That's why a low-priority client can't make a high-priority server do low-priority work at high priority, and a high-priority client isn't held up behind it.

## 2026-12-11 (late): review round 1

- #979 (lxml): applied both of @angterence's suggestions exactly (`CYTHON_WITH_COVERAGE=` in check(), no `-D_QNX_SOURCE`). `abuild -r` on 8.0.5: 2030 tests OK (`evidence/lxml/qnx805-abuild-r-after-review.log`); pushed as db08875, replied. Open for Jemima: the maintainers' review asks whether she contributes as an individual or for an organisation, and suggests reporting the Schematron segfault to libxml2/lxml if it reproduces on Linux.
- #981 (python3): the asyncio patch header now references python/cpython#163474 (comment only). `abuild verify` + `prepare` on 8.0.5: the checksum matches and the patch applies. Pushed as 6dde40a, replied.
- #954 (yarl): @angterence added the missing checksums (24e523e, a078858). Re-pinned `build-chain.sh` to a0788585 and removed our local checksum fix. The whole chain rebuilt cleanly (8/8 OK, no pin warnings). #953 and #957 unchanged, so their local fixes stay.
- CPython `CCSHARED` one-liner prepared (`ports/cpython/`, drafts §6). On QNX, the patched 3.14.0 `configure` alone gives `CCSHARED=-fPIC`. Not posted: the PSF CLA comes first. `make regen-configure` needs Docker, which isn't enabled in WSL here, so `configure` was edited by hand (one identical line); regenerate before posting.

> **QNX note: time.** `CLOCK_REALTIME` is wall time and can be stepped (by chrony, `date`, `clock_settime`). `CLOCK_MONOTONIC` only moves forward. The RT core's 100 ms timer uses `CLOCK_MONOTONIC`, so clock steps never disturb the alarm timing; only the log timestamps use wall time.

## 2026-12-12: CPython fixed the asyncio bug upstream

- python/cpython#163474 was closed as completed: fixed by python/cpython#163487 (written by @ThanhNguyxn07, merged by @asvetlov), backported to 3.15 (#163543) and 3.14 (#163544, 5108bec). We reported and diagnosed it; we did not write the upstream fix.
- #981: patch header now cites the upstream fix and the 3.14 backport (comment only, checksum updated, pushed as 06ae522); commented on the PR that the patch can go once `python3` moves to a 3.14.x release with the fix. `ports/python3/` copy updated to match. Not re-run with `abuild verify` on 8.0.5 (WSL was unreachable); the patch body is unchanged.

## 2026-12-12 (evening): QNX licence scrub

Per the QNX licence (4.6(i)), the organisers' answer, and Jemima's decision, this repo publishes no QNX timer or IPC timing: only counts and pass/fail.
- Removed the benchmark (`bench/`, `evidence/bench/`, README section, codelab step) and `rtcore`'s jitter log and `--bench` mode; the gateway no longer prints its startup time.
- `fault-report.py` prints pass/fail checks only; `fault-test.sh` saves logs without timestamps or durations. Re-ran the fault test on the guest (2 GB RAM): see `evidence/bedside/`.
- Test-suite run times and the smoke test's `t=` values in raw logs are replaced by `[redacted]`.
- Removed the same figures from the git history (git-filter-repo).

## 2026-12-12 (night): clean-slate run of the codelab

Ran `docs/codelab.md` steps 1–10 on a fresh copy of the Quick Start image (2 GB guest) with a fresh `HOME` (no SSH keys, no venvs, no known_hosts; QNX SDP install reused). Every checkpoint matched after these fixes:
- `qnx-buildhost-setup.sh` now creates `~/.ssh/qnxsdc_ed25519`; nothing created it before, so step 4 failed on a new machine.
- A fresh image gets a new DHCP lease for the same MAC; the scripts took the last lease line (a stale address). They now take the newest lease.
- `run-quickstart.sh` waits up to ~5 min (the first boot is slower) and prints the address when the guest is already running.
- Step 6's checkpoint text now matches what `install-runtime.sh` prints.
Results: multicast 10/10 each way; build chain rc=0, 9 packages, lxml 2030 tests OK; smoke test `RESULT PASS reports=10`; fault test 3/3, `RESULT PASS`; `demo.sh --auto` `DEMO PASS`.

## 2026-12-12 (night): aports follow-ups prepared (not opened)

- python3-lxml without `-fPIC` (follow-up to #979, for after #981 merges, as the maintainers suggested): `abuild -r` with python3-3.14.0-r6: rc=0, the extensions compile with `-fPIC` from `CCSHARED`, 2030 tests OK (`evidence/aports/`).
- New recipes `python3-ifaddr` 0.2.0 (one-line QNX `sockaddr` patch until ifaddr#116 is released) and `python3-sdc11073` 3.0.0 (built with hatchling; `uv_build` isn't packaged for QNX). `abuild -r`: rc=0 for both; ifaddr's tests 1 passed, 1 skipped; sdc11073's sdist has no tests, so `check()` imports the provider, consumer and discovery modules. sdc11073 depends on @angterence's unmerged aiohttp PRs.
- With only apk packages (no venv): `get_adapters()` finds `vtnet0`, and the SDC smoke test passes, `RESULT PASS reports=10`, `qnx_compat=[]` (`evidence/aports/qnx805-sdc11073-apk-smoke.log`).

## 2026-12-12 (late): Schematron root cause

- Linux, libxml2 2.15.3 built `--with-legacy` + lxml 6.2.1: no crash, valgrind clean, but the error reads `The XML document '(null)' ...`.
- QNX gdb: SIGSEGV in `strlen` under `vsnprintf`. `xmlSchematronParse()` passes a NULL `ctxt->URL` to `%s` (two places, still in master). glibc prints `(null)`; QNX's libc doesn't.
- Reported upstream with a two-line patch: https://gitlab.gnome.org/GNOME/libxml2/-/work_items/1247. Commented on qnx-ports/aports#979.

## 2026-12-13: QNX System Launch and Monitor (SLM) instead of supervise.py

- `slm` is in the Quick Start image (`/proc/boot/slm`; the system runs its own on `/dev/slm-init`). qnxuser's sudo needs no password here (the `abuild` group's rule).
- `demo/bedside/qnxsdc.slm.xml`: `rtcore` (waitfor `/dev/name/local/qnxsdc-vitals`, repair none), then `gateway` (depends on rtcore, repair restart). Both run as qnxuser (`SLM:user`). `run-qnx.sh` fills in paths and runs a second slm of our own: `sudo slm -n /dev/slm-qnxsdc -R 10/min`. SLM's default of 2 recoveries/min would refuse the third kill of the fault test.
- Gotchas: SLM reopens a component's stdout on every restart, so the logs use `iomode="a"` (with `w` each restart truncated gateway.log); `run-qnx.sh` empties them at start. SIGTERM to our slm stops both components. Its messages (`Component 'gateway' (pid N) terminated by uncaught signal 9`) carry no timestamp, so `fault-report.py` matches them by the killed pid.
- `fault-report.py` gained a whole-run check: the RT core's pid before the first kill equals its pid after the last.
- Results on the guest (2 GB RAM): `fault-test.sh 3` under SLM 30/30 + RT core unchanged, `RESULT PASS` (`evidence/bedside/`); the same with `SUPERVISOR=python` (`evidence/bedside/supervise-fallback/`); `demo.sh --auto` `DEMO PASS`.
- `.gitattributes`: evidence logs and the Pages HTML count as documentation for GitHub's language bar; scripts and sources are unchanged.

## 2026-12-13: /dev/bedside resource manager in rtcore

- rtcore now serves `/dev/bedside/vitals` (`HR=.. SpO2=.. NIBP=../..`, `--/--` before the first cuff reading) and `/dev/bedside/alarm` (`ACTIVE`/`OK`): `resmgr_attach` + `iofunc`, `S_IFREG | 0444`, owner qnxuser. Writes: `Permission denied` for qnxuser, `EROFS` even for root. The name_attach/MsgSend channel and gateway.py are unchanged.
- Its own `dispatch` loop on a SCHED_OTHER priority-10 thread. The RT loop publishes HR/SpO2/NIBP/alarm with one store to a lock-free `std::atomic<uint64_t>` (static_assert), so a reader can never block it. Each open takes a snapshot (custom OCB via `ocb_calloc`), so one `cat` reads one sample; reads of any size work (`dd bs=3`).
- QNX 8 headers: the `#define IOFUNC_OCB_T` trick didn't type-check (the resmgr/iofunc headers were already pulled in by `<sys/dispatch.h>`), so the handlers take `void *` and cast; simpler anyway.
- `resmgr_attach` of a pathname needs `PROCMGR_AID_PATHSPACE`; as plain qnxuser it fails with EPERM (rtcore logs `WARN no /dev/bedside` and runs on). SLM grants it with `<SLM:ability>pathspace,nonroot,allow</SLM:ability>` (the `on -A` syntax); rtcore drops it with `procmgr_ability(... DENY|LOCK|PATHSPACE ...)` after `name_attach`.
- Order: `/dev/bedside` first, then `name_attach`, so SLM's existing `waitfor` on `/dev/name/local/qnxsdc-vitals` still gates the gateway and implies both files exist.
- `fault-test.sh` reads `/dev/bedside/alarm` before each kill, straight after it (same QNX shell), when the consumer sees the link drop, and after recovery. Under SLM: 12/12 `ACTIVE`, 33/33 checks, `RESULT PASS` (`evidence/bedside/`). `demo.sh` scene 4 shows the files before the kill and the alarm file right after it; `--auto` passes.

## 2026-12-13: ifaddr#116 merged; README consistency pass

- Asked on ifaddr#116 for the first-time-contributor CI run to be approved; maintainer @jstasiak merged it (f85bc7f). Not in a release yet (latest 0.2.0), so the aports recipe keeps its one-line patch for now.
- README: a "For judges" section (film slot, no-install links, criteria-to-files table, exact rerun commands). Fixed: the stale upstream date and ifaddr status, the CPython wording (one fix is by others, not us), chrony's licence (GPL-2.0-or-later, as in THIRD_PARTY_NOTICES), the redaction wording, and the history scan (re-run: 196 blobs, no ELF, image, SDP or key files).

## 2026-12-13 (evening): evidence additions — baseline, sender check, chaos test, FDA recalls

Evidence only: the RT loop's behaviour and the gateway's SDC behaviour are unchanged. `mlockall` was considered and dropped.

- **Baseline** (`demo/baseline/`): `monolith.py` runs rtcore's alarm logic, copied line for line (thresholds, patient model, latch, once-a-second output; its comments cite the rtcore.cpp lines), and the same unmodified `sdc11073` provider in ONE Python process, under SLM with the same `repair restart` as the gateway (`monolith.slm.xml`, its own `slm -n /dev/slm-qnxsdc-mono`). On a restart the simulated patient resumes from a t0 file, the fair choice for the monolith. `baseline-test.sh 3` kills the provider process 3 times on each side, only while the alarm is on, 5 s after it is confirmed active. `baseline-report.py` counts, of the 10 one-second slots after the last tick before each kill, how many hold an `ALARM ACTIVE` line. Result: one process 6, 7, 6 of 10 (19/30); QNX split 10/10 each (30/30). We had expected 0/10 for one process. With SLM restarting it, the monolith comes back and re-raises the alarm after its own 2 s detection, so it loses 3–4 ticks, not all 10. (Without a restart it couldn't tick at all; we didn't run that case.)
- **FDA recalls**, checked on accessdata.fda.gov: Z-1134-2012 (Philips IntelliVue; central station may not alarm when the bedside monitor does; recall id 107347), Z-1557-2026 (HealthCast "Vital Sync", Covidien; bedside alarms not transmitted to remote monitoring; id 218630), Z-0213-2026 (GE Carescape Central Station V3.0.5; continuous reboot cycle, initiated 2025-09-05; id 216227). Cited at the top of the README, site and Devpost text; the trademark line names Philips, GE and Vital Sync only to cite those records.
- **Sender check** in rtcore: `ConnectClientInfo(info.scoid, &ci, 0)` on every message; `ci.cred.euid` must equal the gateway's uid (`--gateway-uid`, default rtcore's own), otherwise `MsgError(EPERM)` and one `REFUSED` line per offending pid. `rogue-test.sh`: a ctypes client as `user1` (uid 1001, via `sudo -u`) reaches the channel (`name_open` ok) and sends 200 requests: 200/200 `EPERM`, one `REFUSED` line, no tick missed, `/dev/bedside/alarm` `ACTIVE`, same rtcore pid, gateway never silent. The same client as `qnxuser` is served: rtcore and the gateway share that uid, so the check keeps other users out only. `fault-test.sh 3` re-run with the check: 33/33 + rtcore unchanged, `RESULT PASS`.
- **Chaos test** (`chaos-test.sh 30`, seed 11073; `faultctl.py` runs on QNX): 7 × `kill -9`, 13 × `SIGSEGV`, 10 × `SIGSTOP` held then `SIGCONT`, each followed by a wait for full recovery; `run-qnx.sh` unchanged (SLM `-R 10/min` was enough). `RESULT PASS`: 30/30 recovered, 164/164 ticks, `/dev/bedside/alarm` `ACTIVE` at every read, rtcore unchanged, gateway publishing to the Linux consumer at the end. SLM restarts on death, not on a hang: held gateways were the same pid after `SIGCONT`, and SLM logged no death for them.
- Chaos gotchas, found on the way: (1) `ssh` inside `while read` ate the plan from stdin, so only 1 fault ran; now `ssh -n`. (2) "Every thread `STOPPED`" is wrong on QNX: in a `SIGSTOP`ped process, threads blocked in the kernel keep their state (`REPLY`, `SEM`, `NANOSLEEP`) until they unblock, then stop. The check is now: at the start and the end of each hold, threads `STOPPED` and none `RUNNING` or `READY` (a thread is only ever `STOPPED` in a stopped process); rtcore's `GATEWAY SILENT` confirms it independently. (3) A gateway that survived a hold and was killed by a later fault had its SLM death line blamed on the hold; deaths are now matched to later faults on the same pid. The criteria were fixed on the first full run's logs, then the whole test was run again clean with the final code; that clean run is the evidence.
- **The checks can fail:** `chaos-report.py --doctored` re-runs the report on 7 doctored copies of the real logs (a tick deleted, a read changed to `OK`, a held thread shown `READY`, a hold with no `STOPPED` thread, rtcore's pid changed, an SLM death line deleted, the consumer's last events deleted): 7/7 `FAIL`.
- Docs: README (headline row, For judges, Status, evidence table, Verify line refs, Why QNX, bedside section), site, devpost.md, THIRD_PARTY_NOTICES (`monolith.py` follows the sdc11073 tutorial like `gateway.py`). The codelab's run steps didn't change, so the codelab is unchanged.

## 2026-12-13 (night): baseline headline; one process with no supervisor

- Headline now: "Same crash, same restart rule: one process missed 11 of 30 alarm ticks; the QNX split missed 0." Per kill, ticks logged: one process 6, 7, 6; split 10, 10, 10 (same data as before).
- New third baseline row, `PHASES=nosup bash demo/baseline/baseline-test.sh 3`: the monolith started by hand with `nohup`, nothing restarts it; we restart it by hand only after each counting window, for the next round. 0, 0, 0 ticks: missed 30 of 30, the alarm silent until restarted by hand. The other two phases were not re-run; `PHASES` keeps their data.
- Gotcha: over ssh, `cd dir && nohup cmd > log &` backgrounds the whole `&&` list as a subshell that keeps ssh's stdout open, so ssh never returns. `cd dir || exit 1; nohup cmd < /dev/null > log 2>&1 &` returns at once.
