# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""A client that is not the gateway: name_open + MsgSend to the RT core, as whatever user runs it.

Research and demo use only. Not for clinical use. Used by rogue-test.sh, run ON QNX.

    python3 rogue-client.py [COUNT=20]
Prints one line: ROGUE pid=<pid> uid=<uid> name_open=<ok|errno> sent=<n> accepted=<n> refused_eperm=<n> other=<n>
"""

from __future__ import annotations

import ctypes
import os
import sys


class VitalsRequest(ctypes.Structure):  # vitals.h
    _fields_ = [('type', ctypes.c_uint16), ('subtype', ctypes.c_uint16)]


def main() -> int:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    libc = ctypes.CDLL(None, use_errno=True)  # as gateway.py: the libc already loaded
    libc.name_open.argtypes = [ctypes.c_char_p, ctypes.c_int]
    libc.MsgSend.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    libc.MsgSend.restype = ctypes.c_long
    head = f'ROGUE pid={os.getpid()} uid={os.geteuid()}'
    coid = libc.name_open(b'qnxsdc-vitals', 0)
    if coid == -1:
        print(f'{head} name_open={os.strerror(ctypes.get_errno()).replace(" ", "_")} sent=0 accepted=0 refused_eperm=0 other=0')
        return 0
    req, reply = VitalsRequest(0x5D01, 0), ctypes.create_string_buffer(120)
    acc = eperm = other = 0
    for _ in range(count):
        if libc.MsgSend(coid, ctypes.byref(req), ctypes.sizeof(req), reply, 120) == -1:
            if ctypes.get_errno() == 1:  # EPERM
                eperm += 1
            else:
                other += 1
        else:
            acc += 1
    print(f'{head} name_open=ok sent={count} accepted={acc} refused_eperm={eperm} other={other}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
