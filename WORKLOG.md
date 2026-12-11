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
Built in ~5 s. Output: `output/ifs.bin`, `output/disk-qemu.vmdk`. Not yet booted (needs the bridge, below).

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
