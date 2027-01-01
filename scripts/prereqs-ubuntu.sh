#!/usr/bin/env bash
# Prepare an Ubuntu host (x86_64 or arm64) to build this port.
# OpenWrt builds its own cross-toolchain, so an ARM64 host building an ARM64
# (ipq50xx) target is fully supported. Verified sizing target: 4 cores / 24 GB
# RAM is comfortable; you need ~40 GB free disk for one target.
#
# Run: sudo ./prereqs-ubuntu.sh
# Then (as a NON-root user -- OpenWrt refuses to build as root):
#   scripts/build.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
	echo "Run with sudo: sudo $0" >&2; exit 1
fi

echo "== Host =="
uname -m; . /etc/os-release 2>/dev/null && echo "$PRETTY_NAME"
AVAIL_GB=$(df -BG --output=avail . | tail -1 | tr -dc '0-9')
echo "Free disk here: ${AVAIL_GB} GB"
[ "${AVAIL_GB:-0}" -lt 40 ] && echo "[!] WARNING: <40 GB free. An OpenWrt build needs ~40 GB (toolchain+build_dir+dl+ccache)."

echo "== OpenWrt build dependencies =="
export DEBIAN_FRONTEND=noninteractive
apt-get update
# Note: gcc-multilib is x86-only and intentionally omitted on ARM64.
apt-get install -y \
	build-essential clang flex bison g++ gawk gcc git gettext \
	libncurses-dev libssl-dev python3 python3-setuptools python3-distutils-extra \
	rsync swig unzip zlib1g-dev file wget time ccache subversion \
	qemu-utils device-tree-compiler squashfs-tools patch

echo "== Node.js 20 (frontend) =="
if ! command -v node >/dev/null 2>&1 || [ "$(node -v | cut -c2 | tr -d .)" -lt 2 ] 2>/dev/null; then
	curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
	apt-get install -y nodejs
fi
node -v && npm -v

echo "== Go 1.22+ (maxnet_wsd) =="
GO_NEED="1.22"
have_go=$(command -v go >/dev/null 2>&1 && go version | grep -oE '[0-9]+\.[0-9]+' | head -1 || echo 0)
if ! printf '%s\n%s\n' "$GO_NEED" "$have_go" | sort -VC; then
	GO_VER="1.22.9"
	ARCH=$(dpkg --print-architecture)   # arm64 or amd64
	curl -fsSL "https://go.dev/dl/go${GO_VER}.linux-${ARCH}.tar.gz" -o /tmp/go.tgz
	rm -rf /usr/local/go && tar -C /usr/local -xzf /tmp/go.tgz && rm -f /tmp/go.tgz
	echo 'export PATH=$PATH:/usr/local/go/bin' > /etc/profile.d/go.sh
	export PATH=$PATH:/usr/local/go/bin
fi
/usr/local/go/bin/go version 2>/dev/null || go version

echo "== Go 1.24 external bootstrap (arm64 hosts only) =="
# OpenWrt's golang-bootstrap builds Go via the go1.4 C chain, which cannot run on
# arm64 ("go-bootstrap cannot be installed on linux/arm64"). On arm64 build hosts,
# write_config.py points CONFIG_GOLANG_EXTERNAL_BOOTSTRAP_ROOT at this toolchain so
# the feed's Go 1.27 bootstraps from it. Needs Go >= 1.24. (x86_64 hosts skip this.)
if [ "$(dpkg --print-architecture)" = "arm64" ]; then
	BOOT_VER=$(curl -fsSL "https://go.dev/dl/?mode=json&include=all" 2>/dev/null | grep -oE 'go1\.24\.[0-9]+' | sort -V | uniq | tail -1)
	[ -n "$BOOT_VER" ] || BOOT_VER=go1.24.13
	if [ ! -x /usr/local/go-bootstrap/bin/go ] || ! /usr/local/go-bootstrap/bin/go version 2>/dev/null | grep -q 'go1\.24'; then
		echo "[*] installing ${BOOT_VER} -> /usr/local/go-bootstrap"
		curl -fsSL "https://go.dev/dl/${BOOT_VER}.linux-arm64.tar.gz" -o /tmp/go-boot.tgz
		rm -rf /usr/local/go-bootstrap && mkdir -p /usr/local/go-bootstrap
		tar -C /usr/local/go-bootstrap --strip-components=1 -xzf /tmp/go-boot.tgz && rm -f /tmp/go-boot.tgz
	fi
	/usr/local/go-bootstrap/bin/go version
fi

cat <<'DONE'

[+] Prereqs installed.
    Next (as a NON-root user, in the repo):
      scripts/build.sh
    If 'go' is not found in a new shell: source /etc/profile.d/go.sh (or re-login).
    Build time on 4 arm64 cores: roughly 1.5-3 h the first time (toolchain included).
DONE
