#!/bin/bash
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
ip -br addr show "$BR"
ip route show 224.0.0.0/4
