#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Boot the QNX 8.0.5 Quick Start image headless on br-qnx (DHCP from net-up.sh's dnsmasq).
#   scripts/run-quickstart.sh [image-dir]      default: ~/qnx-sdc/target/quickstart
# First time, make a sparse working copy so the SDP's own image stays untouched:
#   mkdir -p ~/qnx-sdc/target/quickstart && cp -a --sparse=always ~/qnx800/images/qemu/qemu/. ~/qnx-sdc/target/quickstart/
# We call QEMU directly rather than `mkqnximage --run`: this prebuilt image's options point at
# QNX's CI build paths, and its qemu_options ask for an SDL/GL display we don't have in WSL.
set -euo pipefail
D=${1:-$HOME/qnx-sdc/target/quickstart}
MAC=52:54:00:51:5d:c0
cd "$D"
lease() { awk -v m=$MAC '$2==m' /var/lib/misc/dnsmasq.leases 2>/dev/null | sort -n | tail -1 | awk '{print $3}'; }
if [ -f qemu.pid ] && kill -0 "$(cat qemu.pid)" 2>/dev/null; then echo "quickstart up at $(lease) (already running, pid $(cat qemu.pid))"; exit 0; fi
setsid nohup qemu-system-x86_64 -name quickstart -smp 4 --enable-kvm --cpu host -m 2G \
  -kernel output/ifs.bin -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
  -netdev bridge,br=br-qnx,id=net0 -device virtio-net-pci,netdev=net0,mac=$MAC \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
  -display none -serial file:"$PWD/serial.log" -pidfile "$PWD/qemu.pid" \
  </dev/null >qemu.out 2>&1 &
# The first boot of a fresh image takes longer (first-start checks), so wait up to ~5 min.
# A fresh image gets a new lease for the same MAC: take the newest (latest expiry), not the last line.
for i in $(seq 1 150); do
  IP=$(lease)
  [ -n "$IP" ] && ping -c1 -W1 "$IP" >/dev/null 2>&1 && { echo "quickstart up at $IP"; exit 0; }
  sleep 2
done
echo "no DHCP lease yet; see $D/serial.log"; exit 1
