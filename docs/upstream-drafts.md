# Upstream drafts (for Jemima to skim before anything is posted)

Status: **all posted on 2026-12-11** as approved (the `[optional]` disclosure lines were kept, minus the marker): 1 → qnx-ports/aports#979, 2 → ifaddr/ifaddr#116, 3 → python/cpython#163474, 4 → qnx-ports/aports#981 (after its four checks passed; also removes the stray `.swp`), 5 → comments on #953, #957, #954. Texts below are the drafts as reviewed; the posted versions add the final test results.

## Contribution rules checked

| Repo | CONTRIBUTING / templates | AI policy |
|---|---|---|
| qnx-ports/aports | None in the repo or the org `.github`. Convention from merged PRs: title `extra/<pkg>: new` (or `new aport`); body says what it's needed by, what it depends on, and "Tested on <arch> (QNX 8.0.5) with `abuild -r`: N passed". | None published |
| pydron/ifaddr | None (no CONTRIBUTING, no PR template) | None published |
| python/cpython | Issue form `bug.yml` (bug report, CPython versions tested, OS tested). PRs: title `gh-NNNNNN: …`, need an issue and a signed CLA. QNX is **not** a PEP 11 platform: fixes for unsupported platforms must be low-burden and benefit more than the contributor. So the issue is framed as generic POSIX behaviour. | [devguide/ai-tools](https://devguide.python.org/getting-started/ai-tools/): the submitter is responsible and must be able to explain the change in their own words; disclosure "appreciated, while not required"; no AI help on issues labelled `easy` |

Disclosure: CPython "appreciates" it, so the CPython issue includes a line. aports and ifaddr don't ask; I added the same one-line disclosure as optional (marked `[optional]`). Delete it or keep it, your call.

---

## 1. PR → qnx-ports/aports: `extra/python3-lxml: new`

Branch on your fork: `extra/python3-lxml`. File: `extra/python3-lxml/APKBUILD` (= `ports/aports/extra/python3-lxml/APKBUILD`).

**Title:** `extra/python3-lxml: new`

**Body:**

```markdown
New aport: lxml 6.2.1, the libxml2/libxslt binding for Python. Based on Alpine's py3-lxml.

- Needed by
  - checkdepends of extra/python3-elementpath and extra/python3-pygments (both list python3-lxml)
  - Dräger sdc11073 (IEEE 11073 SDC medical-device interoperability), which I run on QNX
- Depends on (all already in 8.0.5): cython, libxml2-dev (2.15.3), libxslt-dev, python3-dev, gpep517, setuptools, wheel

Two QNX-specific changes from Alpine's recipe:
- `CPPFLAGS="$CPPFLAGS -D_QNX_SOURCE -fPIC"`, like extra/cython. Without -fPIC, linking
  etree.so fails ("relocation R_X86_64_PC32 ... recompile with -fPIC"), because python3's
  sysconfig CCSHARED is empty on QNX (#977).
- Alpine pins `libxml2-dev~2.13`. This builds and tests fine against the current libxml2 2.15.3,
  so no pin.

**One test module is excluded, on purpose:** `check()` runs lxml's suite with
`TESTOPTS="'!test_schematron'"`. That module tests the *deprecated* non-ISO Schematron API
(`etree.Schematron`), and `test_schematron_invalid_schema_empty` segfaults with libxml2 2.15.3
(the whole run dies at test 1796/2036). Minimal repro on QNX 8.0.5:

    python3 -c "from lxml import etree; etree.Schematron(etree.XML('<schema xmlns=\"http://purl.ascc.net/xml/schematron\"/>'))"
    # -> segmentation violation (core dumped)

lxml's wheel on Linux (libxml2 2.14.6) raises a clean SchematronParseError instead. I haven't
pinned down whether this is a libxml2 2.15 regression or QNX-specific: a default Linux
libxml2 2.15 build leaves Schematron out, while core/libxml2 here enables it via
--with-legacy. The supported `lxml.isoschematron` module is not excluded and passes.
Happy to switch to a narrower `--deselect`-style exclusion if you prefer.

Tested on x86_64 (QNX 8.0.5 Quick Start image) with `abuild -r`: Ran 2030 tests, OK (a few
skipped for optional packages such as html5lib/cssselect). Not tested on aarch64 (no hardware).

[optional] Prepared with help from an AI coding assistant; I built, ran and checked everything above myself.
```

---

## 2. PR → pydron/ifaddr: `Support QNX: use the BSD sockaddr layout and IFF_MULTICAST value`

Branch: `qnx-sockaddr`. Commit = `ports/ifaddr/patches/0001-Support-QNX-use-the-BSD-sockaddr-layout-and-IFF_MULT.patch` (3 lines in `_shared.py`/`_posix.py`).

**Body:**

```markdown
On QNX, `ifaddr.get_adapters()` lists the interfaces but none of their IP addresses.

QNX's network stack (io-sock) is derived from FreeBSD. Its `struct sockaddr` starts with an
`sa_len` byte (`/usr/include/sys/socket.h`), and `IFF_MULTICAST` is `0x8000`
(`/usr/include/net/if.h`). ifaddr only picks the BSD layout for darwin/freebsd/openbsd, so on
QNX it reads the family from the wrong byte and skips every address.

This treats QNX like the BSDs: `sys.platform.startswith('qnx')` in `_shared.py` and
`platform.system() == 'QNX'` in `_posix.py`. No change on other platforms.

Tested on QNX 8.0.5 x86_64 (`sys.platform == 'qnx8'`, Python 3.14):

    before: lo0 [] / vtnet0 []
    after:  lo0 ['127.0.0.1', '::1', 'fe80::1'], vtnet0 ['192.168.77.114', 'fe80::…'], multicast True
    pytest ifaddr/test_ifaddr.py: 2 passed, 1 skipped

Context: Dräger's sdc11073 uses ifaddr to choose the network adapter for WS-Discovery, so
without this it can't run on QNX.

[optional] Prepared with help from an AI coding assistant; I tested it on QNX myself.
```

---

## 3. Issue → python/cpython (bug report form)

**Title:** `asyncio: SelectorSocketTransport breaks when sysconf('SC_IOV_MAX') returns -1`

**Bug report:**

```markdown
# Bug report

### Bug description:

`Lib/asyncio/selector_events.py` reads the iovec limit once:

    if _HAS_SENDMSG:
        try:
            SC_IOV_MAX = os.sysconf('SC_IOV_MAX')
        except OSError:
            _HAS_SENDMSG = False

and later uses it as a slice bound in `_get_sendmsg_buffer()`:

    return itertools.islice(self._buffer, SC_IOV_MAX)

POSIX allows `sysconf()` to return -1 without setting errno when a limit is indeterminate. On
QNX 8.0, `os.sysconf('SC_IOV_MAX')` returns -1 (`<limits.h>` leaves `IOV_MAX` undefined;
`_XOPEN_IOV_MAX` is 16). As soon as a transport has more than one buffer queued, every write
fails with:

    ValueError: Stop argument for islice() must be None or an integer: 0 <= x <= sys.maxsize.

In practice this breaks aiohttp clients and servers under load (I hit it with Dräger's
sdc11073, where every WS-Eventing notification failed).

Reproducer, on any platform:

    import asyncio, asyncio.selector_events as se
    se.SC_IOV_MAX = -1          # what os.sysconf returns on QNX

    async def main():
        async def handle(r, w):
            await r.read(1)
        srv = await asyncio.start_server(handle, '127.0.0.1', 0)
        r, w = await asyncio.open_connection(*srv.sockets[0].getsockname()[:2])
        for _ in range(10000):
            w.write(b'x' * 65536)   # fill the buffer so writes queue up
        await w.drain()

    asyncio.run(main())   # -> ValueError from _get_sendmsg_buffer

Suggested fix: treat a non-positive result as "no determinate limit" and fall back to the
POSIX minimum:

    else:
        if SC_IOV_MAX <= 0:
            SC_IOV_MAX = 16   # _XOPEN_IOV_MAX

(Falling back to `send()` by setting `_HAS_SENDMSG = False` would also work.) I'm aware QNX
isn't a PEP 11 platform; the fix is generic POSIX handling and doesn't add any QNX-specific
code. I can open a PR with a test if this approach is acceptable.

I used an AI coding assistant while investigating this; I reproduced and verified it myself.

### CPython versions tested on:
3.14

### Operating systems tested on:
Other (QNX 8.0.5)
```

*Verified:* the reproducer raises the same `ValueError` on Linux (Ubuntu 24.04, Python 3.12.3) with the monkeypatch, and the real failure happened on QNX 8.0.5 with Python 3.14.0. If we file, the "versions tested" field becomes `3.12, 3.14`.

---

## 4. PR → qnx-ports/aports: `core/python3: fix asyncio with SC_IOV_MAX = -1, set CCSHARED`

Changes (prepared, **not built yet**):
- new `core/python3/fix-asyncio-sc-iov-max.patch` (= `ports/python3/fix-asyncio-sc-iov-max.patch`, 5 lines)
- `source=` gains the patch; `sha512sums` updated
- `./configure … CCSHARED="-fPIC"` (CPython's configure only fills CCSHARED for platforms it knows, and has no QNX case: `configure.ac` 3547–3580)
- `pkgrel=6`

**Before opening:** build python3 with `abuild -r` on 8.0.5 (long build), then check that (a) `sysconfig.get_config_var('CCSHARED') == '-fPIC'`, (b) the asyncio reproducer passes, (c) python3-lxml builds **without** its own `-fPIC`, (d) the sdc11073 end-to-end test passes **without** `demo/qnx_compat.py`. Only then post.

**Body:**

```markdown
Two fixes for core/python3 on QNX 8.0.5.

1. asyncio: `os.sysconf('SC_IOV_MAX')` returns -1 on QNX (POSIX "indeterminate"), and
   `asyncio/selector_events.py` uses it as an `islice()` bound. Any socket transport with more
   than one queued buffer then fails with
   `ValueError: Stop argument for islice() must be None or an integer`. This broke aiohttp for me
   (every WS-Eventing notification from Dräger's sdc11073 failed). The patch falls back to the
   POSIX minimum `_XOPEN_IOV_MAX` (16). Reported upstream as python/cpython#163474.
2. `CCSHARED="-fPIC"` passed to configure. CPython's configure only sets CCSHARED for platforms it
   recognises, and QNX isn't one, so `sysconfig.get_config_var('CCSHARED')` is `''` and setuptools
   builds C extensions without -fPIC. Fixes #977. After this, C-extension aports like cython and
   python3-lxml no longer need their own `-fPIC` (left in place; harmless).

Tested on x86_64 (QNX 8.0.5) with `abuild -r`: <python3 result>; CCSHARED is now '-fPIC';
asyncio reproducer passes; python3-lxml builds without extra -fPIC; sdc11073 provider on QNX
delivers notifications without any workaround.

[optional] Prepared with help from an AI coding assistant; I built and tested it myself.
```

Small extra you might want in the same PR, or as a one-liner: `core/python3/.fix-qnx-python.patch.swp` is a stray vim swap file committed in the repo.

---

## 5. Comments on @angterence's PRs (friendly)

### On #953 `extra/python3-aiohttp: new`

```markdown
Thanks for packaging the aiohttp stack! I'm using it (via #949/#954/#956/#962/#963/#966/#957)
to run Dräger's sdc11073 on QNX 8.0.5 and it works well.

One thing I needed to build it on a clean 8.0.5 Quick Start image: `depends` lists
`python3-async-timeout` and `python3-idna-ssl`, and I couldn't find either in the 8.0.5 repo
or in an open PR, so `abuild -r` stopped there. aiohttp 3.14 on Python 3.14 doesn't import
either of them (async-timeout is only needed on Python < 3.11, and idna-ssl was dropped a long
time ago), so I removed those two lines locally and everything worked:

    sed -i '/^[[:space:]]*python3-async-timeout$/d; /^[[:space:]]*python3-idna-ssl$/d' APKBUILD

Hope that's useful. Happy to test again on x86_64 if you update it.
```

### On #957 `extra/python3-expandvars: new`

```markdown
Thanks for this one! Small thing I ran into when building it on QNX 8.0.5 x86_64:
`sha512sums` has an entry for `pytest9.patch`, but the patch isn't in `source=` (or in the PR),
so abuild stops with

    >>> ERROR: python3-expandvars: Number of checksums(4 / 2) does not correspond to number of sources(1)

Dropping that checksum line (or adding the patch file) fixes it, and the package then builds
fine for me.
```

### On #954 `extra/python3-yarl: new`

```markdown
Thanks for packaging yarl! When I built it on QNX 8.0.5 x86_64, abuild stopped with

    >>> ERROR: python3-yarl: 001-test_url_py.patch is missing in checksums

`001-test_url_py.patch` and `002-tox_ini.patch` are in the PR but don't have entries in
`sha512sums` yet. Running `abuild checksum` adds them, and then it builds fine for me.
```

---

## For reference: already filed (public)

- qnx-ports/aports#977: *python3: sysconfig CCSHARED is empty on QNX 8.0.5, so C extensions build without -fPIC*. Reproduction, the lxml link error, the workaround, and a suggested fix. Item 4 above would fix it.
- qnx-ports/aports#978: *Quick Start 8.0.5: abuild-keygen/abuild-sign/abuild need getopt and date, which the image lacks*. The failing lines (`abuild-keygen:157`, `abuild-sign:76`, `abuild:1941`), the busybox-symlink workaround, and suggested fixes.

---

## 6. CPython: `CCSHARED` for QNX (posted 2026-12-11: issue python/cpython#163493, PR python/cpython#163494; `make regen-configure` run in CPython's autoconf container, `configure` diff unchanged, one line)

The suggestion came from the qnx-ports maintainers' review of #981 (an AI-assisted comment on their behalf): "CPython's `configure.ac` lists QNX for `LDSHARED` but not for `CCSHARED`. If you'd like to send that one-line change (`Linux*|GNU*|QNX*)`), we'd welcome it." No CPython maintainer has commented yet. CPython's devguide wants an issue for a non-trivial change, so this is an issue plus a PR.

Prepared locally: `_src/cpython-main`, branch `qnx-ccshared`, commit `078c5df` on main `a6245a8`. Exported as `ports/cpython/0001-gh-NNNNNN-Set-CCSHARED-to-fPIC-on-QNX.patch`. It changes:
- `configure.ac` line 4024: `Linux*|GNU*) CCSHARED="-fPIC";;` → `Linux*|GNU*|QNX*) CCSHARED="-fPIC";;`
- `configure` line 14920: the same line. This was edited by hand, because Docker isn't available in WSL here, so `make regen-configure` couldn't run. For this change the generated line is identical plain shell.
- `Misc/NEWS.d/next/Build/2026-12-11-17-15-55.gh-issue-NNNNNN.Xb6Rcu.rst`: the NEWS entry. The filename format is the one `blurb` uses.

**Tested:** the same one-line change applied to Python 3.14.0's `configure`, run on QNX 8.0.5 with the qnx-ports recipe's arguments but *without* `CCSHARED=`, gives `checking CCSHARED... -fPIC` and `CCSHARED= -fPIC` in the Makefile. Stock 3.14.0 gives `''`.

**Before posting (in this order):**
1. Jemima signs the PSF CLA (https://www.python.org/psf/contrib/contrib-form/; the CLA bot links it on the first PR).
2. File the issue below and note its number.
3. Replace `NNNNNN` in the commit message and the NEWS filename. Run `make regen-configure`; this needs Docker or Podman, e.g. Docker Desktop's WSL integration switched on. Confirm the `configure` diff is still exactly the one line.
4. Fork python/cpython, push the branch, and open the PR below.

### 6a. Issue → python/cpython (bug report form)

**Title:** `configure: CCSHARED is empty on QNX, so C extensions are built without -fPIC`

```markdown
# Bug report

### Bug description:

`configure.ac` already treats QNX like Linux when it sets `LDSHARED` (`Linux*|GNU*|QNX*|VxWorks*|Haiku*)`),
but the `CCSHARED` case a few lines later has no QNX entry, so `CCSHARED` stays empty on QNX:

    $ python3 -c "import sysconfig; print(repr(sysconfig.get_config_var('CCSHARED')))"
    ''

Extensions built through sysconfig (setuptools' `customize_compiler`) then compile without `-fPIC`, and
linking the shared object fails, e.g. for lxml on QNX 8.0.5 x86_64:

    relocation R_X86_64_PC32 against symbol ... can not be used when making a shared object; recompile with -fPIC

`-fPIC` in `CFLAGS` at build time doesn't help reliably: setuptools replaces the sysconfig `CFLAGS` when the
environment sets `CFLAGS` (as distribution build tools do), and only `CCSHARED` is always appended.

Suggested fix, one line in `configure.ac` (and the regenerated `configure`):

    -	Linux*|GNU*) CCSHARED="-fPIC";;
    +	Linux*|GNU*|QNX*) CCSHARED="-fPIC";;

I tested this on QNX 8.0.5 with 3.14.0: `configure` then reports `checking CCSHARED... -fPIC`. The QNX
package repository currently works around it by passing `CCSHARED="-fPIC"` to configure
(https://github.com/qnx-ports/aports/pull/981). I know QNX isn't a PEP 11 platform; this only adds QNX
to an existing case next to the `LDSHARED` handling it already has. Happy to open the PR.

I used an AI coding assistant while preparing this; I reproduced and tested it myself.

### CPython versions tested on:
3.14

### Operating systems tested on:
Other (QNX 8.0.5)
```

### 6b. PR → python/cpython

**Title:** `gh-NNNNNN: Set CCSHARED to -fPIC on QNX`

```markdown
Add QNX to the `CCSHARED="-fPIC"` case in `configure.ac`, next to Linux/GNU, matching the existing
QNX entry in the `LDSHARED` case. Without it `CCSHARED` is empty on QNX and C extensions built via
sysconfig are compiled without `-fPIC` (see the issue for the link error).

`configure` regenerated with `make regen-configure`; NEWS entry under Build.

Tested on QNX 8.0.5 x86_64 with 3.14.0: `checking CCSHARED... -fPIC`, `CCSHARED= -fPIC` in the Makefile.

I used an AI coding assistant while preparing this; I reviewed and tested the change myself.
```
