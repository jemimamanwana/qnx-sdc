#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# One-time host setup for qnx-sdc on WSL2 Ubuntu 24.04. Needs sudo.
#   sudo bash scripts/host-setup.sh
#
# 1. Installs host build packages (native SDCLib build for the Phase 0 spike, multicast debugging).
# 2. Lets QEMU's bridge helper attach guests to our bridge (setuid + /etc/qemu/bridge.conf).
# 3. Runs net-up.sh to create the br-qnx bridge.
set -euo pipefail
[ "$EUID" -eq 0 ] || { echo "Run with sudo: sudo bash $0"; exit 1; }

apt-get update
apt-get install -y xsdcxx libxerces-c-dev libssl-dev tcpdump

HELPER=/usr/lib/qemu/qemu-bridge-helper
chown root "$HELPER"
chmod u+s "$HELPER"
mkdir -p /etc/qemu
grep -qs '^allow br-qnx$' /etc/qemu/bridge.conf || echo 'allow br-qnx' >> /etc/qemu/bridge.conf
chmod 0644 /etc/qemu/bridge.conf

bash "$(dirname "$0")/net-up.sh"
echo "host-setup: done"
