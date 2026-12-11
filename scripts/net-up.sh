#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Creates the isolated L2 bridge between WSL and the QNX QEMU guest. Needs sudo.
# Not persistent: rerun after every WSL restart (`wsl --shutdown` or reboot).
#   sudo bash scripts/net-up.sh
#
# WSL side : br-qnx 192.168.77.1/24
# QNX guest: 192.168.77.2/24 (static, set by mkqnximage --ip), attached through qemu-bridge-helper
#
# Why a bridge: QEMU user-mode (slirp) networking drops multicast, and WS-Discovery needs
# UDP multicast 239.255.255.250:3702. A Linux bridge passes it like a real switch.
set -euo pipefail
[ "$EUID" -eq 0 ] || { echo "Run with sudo: sudo bash $0"; exit 1; }

BR=br-qnx
ip link show "$BR" >/dev/null 2>&1 || ip link add "$BR" type bridge
# IGMP snooping can drop multicast when nobody sends IGMP queries on an isolated bridge.
echo 0 > /sys/class/net/$BR/bridge/multicast_snooping
ip addr replace 192.168.77.1/24 dev "$BR"
ip link set "$BR" up
# Send multicast from WSL out of the bridge by default, not out of eth0 (Windows NAT).
ip route replace 224.0.0.0/4 dev "$BR"

# Internet for guests (apk/abuild on the QNX Quick Start image fetch packages and sources):
# NAT br-qnx -> WSL uplink, and DHCP for guests that don't use a static IP.
# Static addresses .2-.99 stay free (minimal demo image uses 192.168.77.2); DHCP hands out .100-.150.
UPLINK=$(ip route show default | awk '{print $5; exit}')
sysctl -qw net.ipv4.ip_forward=1
iptables -t nat -C POSTROUTING -s 192.168.77.0/24 -o "$UPLINK" -j MASQUERADE 2>/dev/null \
  || iptables -t nat -A POSTROUTING -s 192.168.77.0/24 -o "$UPLINK" -j MASQUERADE
iptables -C FORWARD -i "$BR" -o "$UPLINK" -j ACCEPT 2>/dev/null || iptables -A FORWARD -i "$BR" -o "$UPLINK" -j ACCEPT
iptables -C FORWARD -i "$UPLINK" -o "$BR" -m state --state RELATED,ESTABLISHED -j ACCEPT 2>/dev/null \
  || iptables -A FORWARD -i "$UPLINK" -o "$BR" -m state --state RELATED,ESTABLISHED -j ACCEPT
if ! pgrep -f "dnsmasq.*interface=$BR" >/dev/null; then
  # dnsmasq also serves DNS on 192.168.77.1, forwarding to WSL's resolver.
  dnsmasq --interface="$BR" --bind-interfaces --except-interface=lo \
    --dhcp-range=192.168.77.100,192.168.77.150,12h \
    --dhcp-option=option:router,192.168.77.1 \
    --dhcp-option=option:dns-server,192.168.77.1 \
    --pid-file=/run/dnsmasq-$BR.pid
fi

ip -br addr show "$BR"
ip route show 224.0.0.0/4
echo "NAT via $UPLINK; DHCP on $BR: $(pgrep -f "dnsmasq.*interface=$BR" >/dev/null && echo running || echo NOT running)"
