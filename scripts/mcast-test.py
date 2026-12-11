#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""WS-Discovery-style multicast smoke test (UDP 239.255.255.250:3702).

Run the same file on both ends:
  recv: python3 mcast-test.py recv <local-ip> [seconds]
  send: python3 mcast-test.py send <local-ip> [count]

<local-ip> picks the interface (br-qnx side 192.168.77.1, QNX guest 192.168.77.2).
Exit code 0 means at least one datagram was received (recv) or all were sent (send).
"""
import platform
import socket
import struct
import sys
import time

GROUP, PORT = "239.255.255.250", 3702


def recv(local_ip: str, seconds: float) -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    s.bind(("", PORT))
    mreq = struct.pack("4s4s", socket.inet_aton(GROUP), socket.inet_aton(local_ip))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    s.settimeout(0.5)
    got = 0
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            data, addr = s.recvfrom(4096)
        except socket.timeout:
            continue
        if data.startswith(b"qnx-sdc-mcast"):
            got += 1
            print(f"RECV from {addr[0]}:{addr[1]} {data.decode(errors='replace')}", flush=True)
    print(f"RECV_TOTAL {got}", flush=True)
    return 0 if got else 1


def send(local_ip: str, count: int) -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local_ip))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
    # OS name, not hostname: logs from this script are published as evidence.
    osname = platform.system()
    for i in range(count):
        s.sendto(f"qnx-sdc-mcast {osname} {local_ip} #{i}".encode(), (GROUP, PORT))
        time.sleep(0.2)
    print(f"SENT {count} from {local_ip}", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("send", "recv"):
        print(__doc__)
        sys.exit(2)
    arg = float(sys.argv[3]) if len(sys.argv) > 3 else 0
    if sys.argv[1] == "recv":
        sys.exit(recv(sys.argv[2], arg or 10))
    sys.exit(send(sys.argv[2], int(arg or 10)))
