#!/bin/bash
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Prepare the QNX 8.0.5 Quick Start (QSTI) QEMU image as a native aports build host.
# Run from WSL after `sudo bash scripts/net-up.sh` (the guest needs DHCP + NAT).
#   scripts/qnx-buildhost-setup.sh [guest-ip]
#
# What it does on the guest (user qnxuser, default password qnxuser per QNX docs):
#  1. creates the project SSH key (~/.ssh/qnxsdc_ed25519) if needed and installs it for qnxuser
#  2. links busybox `date` and `getopt` into ~/bin: abuild calls `date`, abuild-sign and
#     abuild-keygen call util-linux-style `getopt`; the image ships neither as a command
#  3. creates an abuild signing key with openssl (abuild-keygen needs getopt) and trusts it in apk
#  4. apk update, shallow-clones qnx-ports/aports (edge) into ~/work/aports
#  5. writes ~/work/build-env.sh with a PATH that includes /usr/bin (non-login ssh only has
#     /proc/boot:/system/bin)
set -euo pipefail
IP=${1:-$(awk '$2=="52:54:00:51:5d:c0"' /var/lib/misc/dnsmasq.leases | sort -n | tail -1 | awk '{print $3}')}
[ -n "$IP" ] || { echo "guest IP unknown; pass it as \$1"; exit 1; }
H=qnxuser@$IP
O=(-o UserKnownHostsFile=$HOME/.ssh/qnxsdc_known_hosts -o StrictHostKeyChecking=accept-new)
KEY=$HOME/.ssh/qnxsdc_ed25519
[ -f "$KEY" ] || { mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh" && ssh-keygen -q -t ed25519 -N "" -C qnx-sdc -f "$KEY"; }

if ! ssh "${O[@]}" -i "$KEY" -o BatchMode=yes "$H" true 2>/dev/null; then
  AP=$(mktemp); printf '#!/bin/sh\necho qnxuser\n' > "$AP"; chmod 700 "$AP"
  SSH_ASKPASS=$AP SSH_ASKPASS_REQUIRE=force DISPLAY=x setsid ssh "${O[@]}" -o PubkeyAuthentication=no "$H" \
    'mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys' < "$KEY.pub"
  rm -f "$AP"
fi

ssh "${O[@]}" -i "$KEY" -o BatchMode=yes "$H" '
set -e
export PATH=/usr/local/bin:/usr/bin:$PATH
mkdir -p ~/bin ~/work ~/.abuild
for a in date getopt; do ln -sf /usr/bin/busybox ~/bin/$a; done
K=~/.abuild/qnxsdc.rsa
if ! grep -qs PACKAGER_PRIVKEY ~/.abuild/abuild.conf; then
  openssl genrsa -out $K 2048 2>/dev/null
  openssl rsa -in $K -pubout -out $K.pub 2>/dev/null
  printf "PACKAGER_PRIVKEY=\"%s\"\nPACKAGER=\"Jemima Manwana <172027668+jemimamanwana@users.noreply.github.com>\"\n" $K > ~/.abuild/abuild.conf
fi
echo qnxuser | sudo -S cp $K.pub /etc/apk/keys/ 2>/dev/null
echo qnxuser | sudo -S apk update 2>/dev/null | tail -1
cd ~/work
[ -d aports ] || git clone -q --depth 1 -b edge https://github.com/qnx-ports/aports.git
git -C aports log -1 --format="aports %h %ci"
echo "export PATH=\$HOME/bin:/usr/local/bin:/usr/bin:/proc/boot:/system/bin" > ~/work/build-env.sh
echo "build host ready"
'
