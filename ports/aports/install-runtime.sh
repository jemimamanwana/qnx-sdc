#!/bin/sh
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs ON the QNX 8.0.5 target after build-chain.sh. Installs the SDC runtime:
#  - python3-lxml (ours) + the aiohttp chain (@angterence's unmerged PRs) from ~/packages via apk
#  - ifaddr master + our QNX patch (ports/ifaddr), into a venv: no QNX package exists yet
#  - sdc11073 3.0.0 from PyPI with --no-deps, so every compiled dependency comes from apk
#
#   sh install-runtime.sh ~/work/ifaddr-master        (dir containing the patched ifaddr/ package)
. ~/work/build-env.sh
set -e
IFADDR_SRC=${1:-$HOME/work/ifaddr-master}
REPO=$HOME/packages/extra
PKGS="python3-lxml python3-multidict python3-propcache python3-frozenlist python3-aiosignal
      python3-aiohappyeyeballs python3-yarl python3-aiohttp"
echo qnxuser | sudo -S apk add --repository "$REPO" $PKGS 2>&1 | tail -3

V=$HOME/work/venv-sdc
python3 -m venv --system-site-packages "$V"
SP=$("$V/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
rm -rf "$SP/ifaddr" "$SP"/ifaddr-*.dist-info
cp -r "$IFADDR_SRC/ifaddr" "$SP/ifaddr"
"$V/bin/python" -m pip -q install --no-deps "sdc11073==3.0.0" 2>&1 | grep -v notice || true

"$V/bin/python" - <<'PY'
import importlib, sys
for m in ("lxml.etree", "aiohttp", "yarl", "multidict", "ifaddr", "sdc11073"):
    mod = importlib.import_module(m)
    print(f"{m:12s} {getattr(mod, '__version__', getattr(mod, 'LXML_VERSION', ''))}  {mod.__file__}")
import ifaddr
print("adapters:", [(a.nice_name, [i.ip for i in a.ips if isinstance(i.ip, str)]) for a in ifaddr.get_adapters()])
PY
