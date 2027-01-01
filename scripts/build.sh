#!/usr/bin/env bash
# Build the MaxNet image with NSS offload for the Nokia AAP321NK, from public sources.
#   scripts/build.sh            fetch + stage + compile + check
#   scripts/build.sh stage      fetch + stage only (no compile)
# Linux (x86_64 or arm64), normal user, ~40 GB free, first run takes hours. WORK= sets the build folder.
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd); W=${WORK:-$R/work}; X=$W/maxnet; T=$W/openwrt; WHAT=${1:-all}

MAXNET_URL=https://github.com/ohhmax/maxnet.git
MAXNET_PIN=149a1b6e523d26fee9dae4e43cb8a90d57fe3375      # v3.7.75-b79
MAXNET_VERSION=v3.7.75; MAXNET_BUILD=79
NSS_URL=https://github.com/kuncy7/openwrt-nss-edma.git
NSS_PIN=5c3d450023b891fd8e07a4dfbca03d9c1e27f865         # OpenWrt with the NSS offload stack

[ "$(id -u)" != 0 ] || { echo "run as a normal user, OpenWrt refuses root" >&2; exit 1; }
for c in git python3 npm go make patch; do command -v $c >/dev/null || { echo "missing: $c (see scripts/prereqs-ubuntu.sh)" >&2; exit 1; }; done
if [ ! -s "$R/wifi/board.bin" ] && [ "${ALLOW_NO_WIFI:-0}" != 1 ]; then
	echo "wifi/board.bin is missing: without it both radios stay off. See wifi/README.md." >&2; exit 1
fi
umask 022; mkdir -p "$W"

fetch() { # url pin dir
	if [ ! -d "$3/.git" ]; then git init -q "$3"; git -C "$3" remote add origin "$1"; fi
	if [ "$(git -C "$3" rev-parse -q --verify HEAD 2>/dev/null)" != "$2" ]; then
		git -C "$3" fetch -q --depth 1 origin "$2"; git -C "$3" checkout -q -f "$2"
	fi
}
echo "== fetch"
fetch $MAXNET_URL $MAXNET_PIN "$X"; fetch $NSS_URL $NSS_PIN "$T"

echo "== MaxNet: remove features this box has no hardware for, apply our changes"
git -C "$X" reset -q --hard; git -C "$X" clean -qfd
sh "$R/strip/apply-strip.sh" "$X" | grep "overlay strip"
python3 "$R/edits/apply-source-edits.py" "$X" > "$W/source-edits.log"
if grep -E "NOT APPLIED|skipped \(" "$W/source-edits.log"; then echo "a source edit no longer fits this MaxNet version" >&2; exit 1; fi
python3 "$R/edits/apply-frontend-poe.py" "$X" > "$W/frontend-edits.log"
python3 "$R/edits/apply-frontend-nokia.py" "$X" >> "$W/frontend-edits.log"
# these two are complete patches against the pinned version
git -C "$X" checkout -q -- files/www/cgi-bin/status files/usr/bin/led_internet_monitor.sh
for p in "$R"/patches/maxnet/*.patch; do patch -s -d "$X" -p1 --no-backup-if-mismatch < "$p"; done
cp -r "$R/overlay/." "$X/files/"

echo "== MaxNet: web UI and daemon"
( cd "$X/frontend" && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build ) > "$W/frontend.log" 2>&1 || { tail -20 "$W/frontend.log"; exit 1; }
[ -s "$X/files/www/dist/index.html" ] && [ -d "$X/files/www/dist/assets" ]
rm -rf "$X/files/www/assets"; cp -a "$X/files/www/dist/." "$X/files/www/"
( cd "$X/tools/maxnet_wsd" && go vet ./... && go test ./... >/dev/null && CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o "$X/files/usr/bin/maxnet_wsd" . )

echo "== OpenWrt: board, driver and package changes"
git -C "$T" reset -q --hard
if [ ! -f "$T/.feeds-ready" ]; then
	cat > "$T/feeds.conf" <<F
src-git packages https://git.openwrt.org/feed/packages.git^fd96727ede82637deb2ea6438559a6f6411ba4cf
src-git luci https://git.openwrt.org/project/luci.git^fa9571fee5de9fdaaafbd95f2d7d316e152ae366
src-git routing https://git.openwrt.org/feed/routing.git^519acc39b13a55272937b13dee6c837c9dba1a8d
src-git telephony https://git.openwrt.org/feed/telephony.git^bbaeee9aa6d420e2767ceae73c2bdc0772a8d549
src-git video https://github.com/openwrt/video.git^4089200dfcc0f7a0448a9b7e3900a250f0c020e2
src-git nss https://github.com/kuncy7/nss-packages.git^3e0f15825fd1e1cae821352925f4195bbd1a55c7
F
	( cd "$T" && ./scripts/feeds update -a && ./scripts/feeds install -a ) > "$W/feeds.log" 2>&1 || { tail -20 "$W/feeds.log"; exit 1; }
	touch "$T/.feeds-ready"
fi
python3 "$R/edits/add-board.py" "$T" "$R/board" "$R"/board/target/linux/qualcommax/patches-6.18/0974-*.patch
cp "$R"/patches/nss-drv/0999-*.patch "$T/feeds/nss/qca-nss-drv/patches/"
cp "$R"/patches/package/network/utils/iw/patches/*.patch "$T/package/network/utils/iw/patches/"
python3 "$R/patches/package/network/config/wifi-scripts/patch-wifi-wps.py" "$T/package/network/config/wifi-scripts/files-ucode/usr/share/ucode/wifi/ap.uc"
python3 "$R/patches/package/network/services/dropbear/patch-dropbear-fallback.py" "$T/package/network/services/dropbear/files/dropbear.init"

echo "== root filesystem"
F=$T/files; rm -rf "$F"; cp -a "$X/files" "$F"; rm -rf "$F/www/dist"
python3 "$R/edits/nss-edits.py" "$F"
sed -i "s/option flow_offloading '1'/option flow_offloading '0'/" "$F/etc/config/firewall"
echo '{"governor":"performance"}' > "$F/etc/maxnet_kernel_tuning.json"   # 1200 MHz always
if [ -s "$R/wifi/board.bin" ]; then for r in IPQ5018 QCN6122; do install -D -m644 "$R/wifi/board.bin" "$F/lib/firmware/ath11k/$r/hw1.0/board.bin"; done; fi
chmod -R 0755 "$F/www/cgi-bin"
chmod 0755 "$F"/etc/init.d/* "$F"/etc/uci-defaults/* "$F"/etc/hotplug.d/*/* "$F"/etc/rc.button/* "$F"/usr/bin/* "$F"/usr/libexec/maxnet-modprobe "$F"/usr/lib/maxnet/*.sh
chmod 0755 "$F"/usr/sbin/* 2>/dev/null || true
chmod -R go-w "$F"   # dropbear refuses keys below a group-writable directory
NOW=$(date -u '+%Y-%m-%d %H:%M UTC'); sed -i "s/BUILD_TIMESTAMP_PLACEHOLDER/$NOW/g; s/VERSION_PLACEHOLDER/$MAXNET_VERSION/; s/BUILD_NUM_PLACEHOLDER/$MAXNET_BUILD/" "$F/etc/banner" 2>/dev/null || true
printf 'VERSION=%s\nBUILD=%s\nTAG=%s-b%s-nss\nCHANNEL=stable\nBUILD_TIMESTAMP=%s\n' $MAXNET_VERSION $MAXNET_BUILD $MAXNET_VERSION $MAXNET_BUILD "$NOW" > "$F/etc/maxnet_version"

echo "== package selection"
cd "$T"
{ grep -vE "BUILD_USER|BUILD_DOMAIN|MULTI_PROFILE|PER_DEVICE" .github/ci/ipq50xx/common.config
  cat <<'C'
CONFIG_TARGET_qualcommax_ipq50xx_DEVICE_nokia_aap321nk=y
CONFIG_NSS_MEM_PROFILE_MEDIUM=y
CONFIG_NSS_FIRMWARE_VERSION_12_5=y
CONFIG_TARGET_ROOTFS_INITRAMFS=y
CONFIG_TARGET_INITRAMFS_COMPRESSION_XZ=y
# CONFIG_TARGET_ROOTFS_INITRAMFS_SEPARATE is not set
C
} > .config
make defconfig > "$W/defconfig.log" 2>&1; cp .config "$W/config.nss"
python3 "$X/.github/scripts/write_config.py" "$W/config.maxnet" --target qualcommax >/dev/null
# tc-full replaces tc-tiny: the NSS queueing disciplines need it
{ grep -vE "wpad-basic-mbedtls|PACKAGE_wpad-mbedtls|PACKAGE_tc-tiny|PACKAGE_tailscale|GOLANG" "$W/config.nss"
  grep -E "PACKAGE_|GOLANG|KERNEL_(ZRAM|SLUB|DYNAMIC|DEBUG)" "$W/config.maxnet" | grep -v "tc-tiny"; } > .config
make defconfig >> "$W/defconfig.log" 2>&1
for k in TARGET_qualcommax_ipq50xx_DEVICE_nokia_aap321nk PACKAGE_kmod-qca-nss-ecm ATH11K_NSS_SUPPORT PACKAGE_MAC80211_NSS_SUPPORT PACKAGE_wpad-mbedtls PACKAGE_firewall4 PACKAGE_uhttpd PACKAGE_libwebsockets-full PACKAGE_jq PACKAGE_tc-full PACKAGE_kmod-nat46 PACKAGE_zram-swap PACKAGE_tailscale; do
	grep -q "^CONFIG_$k=y" .config || { echo "package selection lost $k" >&2; exit 1; }
done
echo "STAGED in $W"; [ "$WHAT" = stage ] && exit 0

echo "== compile (log: $W/make.log)"
make download -j8 > "$W/download.log" 2>&1 || true
nice make -j"${JOBS:-$(nproc)}" > "$W/make.log" 2>&1 || nice make -j1 V=s > "$W/make1.log" 2>&1 || { echo "BUILD FAILED, see $W/make1.log" >&2; exit 1; }
WORK=$W exec bash "$R/scripts/check-image.sh"
