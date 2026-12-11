# ifaddr on QNX

Upstream: https://github.com/pydron/ifaddr (MIT). Used by Dräger `sdc11073` to enumerate network adapters.

**Bug:** on QNX, `ifaddr.get_adapters()` returns adapters with no IP addresses. QNX's io-sock stack is FreeBSD-derived: `struct sockaddr` starts with an `sa_len` byte and `IFF_MULTICAST` is `0x8000` (`/usr/include/net/if.h`), but ifaddr only uses the BSD layout for Darwin/FreeBSD/OpenBSD.

**Fix:** `patches/0001-Support-QNX-use-the-BSD-sockaddr-layout-and-IFF_MULT.patch`: treat `sys.platform.startswith('qnx')` / `platform.system() == 'QNX'` like the BSDs. 3 lines, no change on other platforms.

**Evidence:** `evidence/ifaddr/qnx805-ifaddr-patched.log`, QNX 8.0.5 x86_64: `vtnet0` and `lo0` report IPv4/IPv6 and `multicast True`; upstream `test_ifaddr.py`: 2 passed, 1 skipped.
