#!/bin/sh
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs ON the QNX 8.0.5 build host (after scripts/qnx-buildhost-setup.sh).
# Builds, in dependency order: our python3-lxml (with check), then the aiohttp chain from
# @angterence's OPEN, UNMERGED qnx-ports/aports PRs, pinned to the PR head commits below.
#
#   sh build-chain.sh [lxml|chain|all]      logs: ~/work/logs/<pkg>.log, packages: ~/packages/extra/
#
# The chain is built with ABUILD_BOOTSTRAP=1, which makes abuild skip check(): several of the
# PRs' checkdepends (pytest-codspeed #950, pytest-covdefaults #958, pytest-asyncio #819) are
# themselves unmerged. python3-lxml is built WITH its test suite.
. ~/work/build-env.sh
set -e
A=~/work/aports
LOGS=~/work/logs; mkdir -p "$LOGS"
FORK=https://github.com/angterence/aports.git

# pr  package               head commit (PR head at time of pinning)
CHAIN="
957 python3-expandvars       7f0b249c
956 python3-propcache        c2ad9dff
949 python3-multidict        dc83fb0c
966 python3-frozenlist       4cea7060
962 python3-aiosignal        f5a1875a
963 python3-aiohappyeyeballs b495fe02
954 python3-yarl             e8bd43d8
953 python3-aiohttp          e3863ed7
"

build() { # $1 = package dir under extra/, rest = env
	pkg=$1; shift
	echo ">>> $pkg"
	( cd "$A/extra/$pkg" && env "$@" abuild -r ) > "$LOGS/$pkg.log" 2>&1 \
		&& echo "    OK" || { echo "    FAILED, see $LOGS/$pkg.log"; tail -5 "$LOGS/$pkg.log"; return 1; }
}

fetch_chain() {
	cd "$A"
	echo "$CHAIN" | while read -r pr pkg sha; do
		[ -n "$pr" ] || continue
		git fetch -q --depth 1 "$FORK" "extra/$pkg"
		full=$(git rev-parse FETCH_HEAD)
		case $full in $sha*) ;; *) echo "WARN $pkg: PR #$pr head is now $(echo $full | cut -c1-8), pinned $sha";; esac
		git checkout -q FETCH_HEAD -- "extra/$pkg"
		echo "fetched #$pr $pkg @ $(echo $full | cut -c1-8)"
	done
	# Local patch (not upstream): python3-aiohttp lists python3-async-timeout and python3-idna-ssl,
	# which exist neither in the 8.0.5 repo nor in an open PR. aiohttp 3.14 on Python 3.14 imports
	# neither (async-timeout is for Python < 3.11; idna-ssl was dropped years ago).
	sed -i '/^[[:space:]]*python3-async-timeout$/d; /^[[:space:]]*python3-idna-ssl$/d' "$A/extra/python3-aiohttp/APKBUILD"
	grep -qE 'async-timeout|idna-ssl' "$A/extra/python3-aiohttp/APKBUILD" && { echo "aiohttp depends patch did not apply"; return 1; } || true
	# Local patch (not upstream): PR #957 python3-expandvars has a sha512sums entry for
	# pytest9.patch, which is not in source= nor in the PR, so abuild stops with
	# "Number of checksums(4 / 2) does not correspond to number of sources(1)".
	sed -i '/  pytest9\.patch$/d' "$A/extra/python3-expandvars/APKBUILD"
	# Local patch (not upstream): PR #954 python3-yarl adds 001-test_url_py.patch and
	# 002-tox_ini.patch but its sha512sums has no entries for them ("is missing in checksums").
	# Regenerate the checksums from the PR's own files.
	( cd "$A/extra/python3-yarl" && abuild checksum >/dev/null 2>&1 )
}

case ${1:-all} in
lxml)  build python3-lxml ;;
chain) fetch_chain; echo "$CHAIN" | while read -r pr pkg sha; do if [ -n "$pr" ]; then build "$pkg" ABUILD_BOOTSTRAP=1; fi; done ;;
all)   build python3-lxml; fetch_chain; echo "$CHAIN" | while read -r pr pkg sha; do if [ -n "$pr" ]; then build "$pkg" ABUILD_BOOTSTRAP=1; fi; done ;;
esac
ls ~/packages/extra/*/ 2>/dev/null
