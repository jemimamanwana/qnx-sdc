# Third-party notices

This repository's own code is GPL-3.0-or-later (`LICENSE`). It contains **no third-party source
or binaries** except the sdc11073 tutorial material listed under "Copied or adapted" below. Every
other component is installed separately at run or build time, from PyPI or from the QNX 8.0.5
package repo, or built on the QNX target from upstream sources that our recipes download and
check against pinned hashes.

Per-file licences are machine-readable: SPDX headers in the files, `REUSE.toml` for the rest,
and full licence texts in `LICENSES/`. `reuse lint` passes.

How we use each component:
- **copy**: a file of theirs is in this repo.
- **adapt**: our file is derived from theirs.
- **patch**: we wrote a patch to their code; the patch is in this repo, their code isn't.
- **recipe**: we wrote or derived a build recipe that downloads their source.
- **depend**: installed at run or build time; nothing of theirs is in this repo.

## Copied or adapted (third-party material in this repo)

| Component | Licence | What we use it for | How | Files |
|---|---|---|---|---|
| [sdc11073](https://github.com/Draegerwerk/sdc11073) tutorial, v3.0.0 (Drägerwerk AG & Co. KGaA) | MIT | Starting point for our SDC provider/consumer code; example MDIB | **copy**: `demo/smoke/mdib.xml` (verbatim). **adapt**: `demo/smoke/provider.py`, `demo/smoke/consumer.py`, `demo/bedside/mdib.xml` (these stay MIT). Our `demo/bedside/gateway.py`, `consumer_ws.py` and `demo/baseline/monolith.py` contain setup code that follows the tutorial (`GPL-3.0-or-later AND MIT`). | Notice and full MIT text at the top of each file; full text below |

## Patched (our patch in this repo, their code not)

| Component | Licence | What for | How | Files |
|---|---|---|---|---|
| [ifaddr](https://github.com/ifaddr/ifaddr) master `e1a1534` (Stefan C. Mueller) | MIT | sdc11073 uses it to find network adapters; on QNX it found no IP addresses | **patch**, MIT like ifaddr; merged upstream as [ifaddr/ifaddr#116](https://github.com/ifaddr/ifaddr/pull/116) (f85bc7f), not yet released | `ports/ifaddr/patches/` |
| [CPython](https://github.com/python/cpython) 3.14.0 (Python Software Foundation) | PSF-2.0 | asyncio fallback when `sysconf('SC_IOV_MAX')` returns -1 | **patch**, PSF-2.0 like CPython; reported as [python/cpython#163474](https://github.com/python/cpython/issues/163474) (fixed upstream by [python/cpython#163487](https://github.com/python/cpython/pull/163487)), packaged in [qnx-ports/aports#981](https://github.com/qnx-ports/aports/pull/981) | `ports/python3/` |
| [ifaddr](https://github.com/ifaddr/ifaddr) 0.2.0 release (Stefan C. Mueller) | MIT | the same fix for the 0.2.0 release, for an aports package (`sockaddr` layout only; 0.2.0 has no `IFF_MULTICAST` code) | **patch**, MIT like ifaddr | `ports/aports/extra/python3-ifaddr/qnx-sockaddr-layout.patch` |
| [sdc11073](https://github.com/Draegerwerk/sdc11073) 3.0.0 (Drägerwerk) | MIT | build with hatchling, since `uv_build` isn't packaged for QNX | **patch** to `pyproject.toml` only, MIT like sdc11073 | `ports/aports/extra/python3-sdc11073/hatchling-build.patch` |

## Build recipes

| Component | Licence | What for | How | Files |
|---|---|---|---|---|
| Alpine Linux `py3-lxml` APKBUILD (Francesco Colista, Jakub Jirutka) | not stated by alpinelinux/aports or qnx-ports/aports; see `LICENSES/LicenseRef-aports-recipe.txt` | Base for our QNX recipe for lxml | **recipe** derived from Alpine's, credited in its header; sent upstream as [qnx-ports/aports#979](https://github.com/qnx-ports/aports/pull/979) | `ports/aports/extra/python3-lxml/APKBUILD` |
| @angterence's open qnx-ports/aports PRs [#957](https://github.com/qnx-ports/aports/pull/957), [#956](https://github.com/qnx-ports/aports/pull/956), [#949](https://github.com/qnx-ports/aports/pull/949), [#966](https://github.com/qnx-ports/aports/pull/966), [#962](https://github.com/qnx-ports/aports/pull/962), [#963](https://github.com/qnx-ports/aports/pull/963), [#954](https://github.com/qnx-ports/aports/pull/954), [#953](https://github.com/qnx-ports/aports/pull/953) | as their recipes | Recipes for the aiohttp stack | **referenced and pinned by commit, not copied**: `ports/aports/build-chain.sh` fetches them at build time and applies two small documented `sed` fixes | `ports/aports/build-chain.sh` |
| Our recipes for `python3-ifaddr` and `python3-sdc11073` | GPL-3.0-or-later (ours) | QNX packages, so `apk add python3-sdc11073` gives a working SDC stack | **recipe**, written for this project in qnx-ports' conventions | `ports/aports/extra/python3-ifaddr/`, `ports/aports/extra/python3-sdc11073/` |

## Runtime and build dependencies (nothing of theirs in this repo)

On QNX 8.0.5: our own lxml recipe builds lxml, `build-chain.sh` builds the aiohttp stack from the PRs above, sdc11073 is installed from PyPI with `pip --no-deps`, and everything else comes from QNX's package repo (`repo.oss.qnx.com/8.0.5`). On WSL: everything comes from PyPI and Ubuntu.

| Component | Version (QNX) | Licence | What for | How |
|---|---|---|---|---|
| sdc11073 | 3.0.0 | MIT | The IEEE 11073 SDC stack, provider (QNX) and consumer (WSL) | depend |
| lxml | 6.2.1 | BSD-3-Clause AND ZPL-2.0 AND ElementTree | XML for sdc11073 | depend (built with our recipe) |
| libxml2 | 2.15.3 | MIT | used by lxml | depend (QNX repo) |
| libxslt | 1.1.45 | X11 | used by lxml | depend (QNX repo) |
| ifaddr | master `e1a1534` + our patch | MIT | adapter discovery for sdc11073 | depend + patch |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT | sdc11073's HTTP client/server | depend (built from #953) |
| yarl | 1.25.1 | Apache-2.0 | used by aiohttp | depend (built from #954) |
| multidict | 7.2.1 | Apache-2.0 | used by aiohttp | depend (built from #949) |
| frozenlist | 1.8.0 | Apache-2.0 | used by aiohttp | depend (built from #966) |
| aiosignal | 1.4.0 | Apache-2.0 | used by aiohttp | depend (built from #962) |
| aiohappyeyeballs | 2.7.1 | PSF-2.0 (upstream; the open recipe #963 declares Apache-2.0) | used by aiohttp | depend (built from #963) |
| propcache | 0.5.4 | Apache-2.0 | used by yarl | depend (built from #956) |
| expandvars | 1.1.2 | MIT | build dependency of the aiohttp stack | depend (built from #957) |
| Cython | (QNX repo) | Apache-2.0 | build tool for lxml | depend, build-time only |
| Python | 3.14.0 | PSF-2.0 | runtime on QNX (r6 = our patched build; the repo ships r5) and WSL | depend |
| chrony | 4.8 | GPL-2.0-or-later | keeps the QNX guest clock right | depend: installed on the guest from QNX's repo by `scripts/guest-clock.sh`; not distributed |
| BusyBox | 1.36.1 | GPL-2.0-only | `date` and `getopt` applets for abuild on the guest (#978) | depend: already on the image; we only symlink it on the guest; not distributed |
| QNX OS libraries (libc, libslog2) and QNX SDP 8.0 | 8.0.5 | QNX licence (non-commercial, QNX Everywhere) | runtime on the target; `rtcore` links libslog2 dynamically | depend; **no QNX SDP files, images or binaries are in this repo** |
| QEMU | Ubuntu 24.04 | GPL-2.0 | runs the QNX image in WSL | depend, host tool |

**GPL-3.0 compatibility.** MIT, BSD-3-Clause, X11, ZPL-2.0, the ElementTree licence, Apache-2.0
and PSF-2.0 are all compatible with GPL-3.0, so our code may be combined with every library it
imports. The GPL-2.0-only BusyBox and GPL-2.0 QEMU are separate programs we run, never linked
with or distributed by us. The QNX libraries are system libraries of the target OS.

## Full text: sdc11073 licence

From https://github.com/Draegerwerk/sdc11073/blob/v3.0.0/LICENSE (applies to `demo/smoke/*`, `demo/bedside/mdib.xml`, and the tutorial-derived parts of `demo/bedside/gateway.py`, `demo/bedside/consumer_ws.py` and `demo/baseline/monolith.py`):

```
MIT License

Copyright (c) 2026 Draeger

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Other full licence texts: `LICENSES/MIT.txt` (also covers ifaddr: "Copyright (c) 2014 Stefan C. Mueller"), `LICENSES/PSF-2.0.txt`, `LICENSES/GPL-3.0-or-later.txt`, `LICENSES/LicenseRef-aports-recipe.txt`.
