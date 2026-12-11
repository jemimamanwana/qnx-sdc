# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runtime workarounds for CPython on QNX 8.0.5. Import before starting any asyncio I/O.

asyncio SC_IOV_MAX (CPython bug on QNX):
    Lib/asyncio/selector_events.py does ``SC_IOV_MAX = os.sysconf('SC_IOV_MAX')`` and later
    ``itertools.islice(self._buffer, SC_IOV_MAX)`` when it writes queued buffers with sendmsg().
    On QNX, sysconf(_SC_IOV_MAX) returns -1 (POSIX: "no determinate limit"; QNX's <limits.h>
    leaves IOV_MAX undefined), so every stream write with more than one queued buffer raises
    ``ValueError: Stop argument for islice() must be None or an integer``. In sdc11073 this kills
    every WS-Eventing notification the provider sends. Fall back to the POSIX minimum
    _XOPEN_IOV_MAX = 16, which every conforming system accepts.

This file goes away once the fix is in CPython / QNX's python3 package (see ports/cpython/).
"""

from __future__ import annotations

import sys

XOPEN_IOV_MAX = 16  # POSIX minimum for IOV_MAX

applied: list[str] = []

if sys.platform.startswith('qnx'):
    import asyncio.selector_events as _se

    if getattr(_se, '_HAS_SENDMSG', False) and getattr(_se, 'SC_IOV_MAX', 1) <= 0:
        _se.SC_IOV_MAX = XOPEN_IOV_MAX
        applied.append(f'asyncio SC_IOV_MAX -1 -> {XOPEN_IOV_MAX}')
