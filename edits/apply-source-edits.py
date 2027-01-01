#!/usr/bin/env python3
"""Apply the safe, verifiable AAP321NK source edits to a MaxNet checkout.

Covers the high-value / low-risk edits (user asks + safety):
  - OTA guard: refuse sysupgrade OTA on nokia,aap321nk (handoff is unsafe).
  - rc.local readiness loop: drop smbd/dufs (storage removed), keep tailscaled.
  - sysupgrade.conf + keep.d/maxnet: drop preserved paths for removed features.
  - maxnet_pkg_registry.json: drop ttyd/usb/samba/dufs/adb package entries.
  - cgi-bin/network: drop the "USB WAN Uplink" interface tile (usb0 stripped here).
  - cgi-bin/status + device_info: port loops -> lan1/lan2(/wan) only (no lan3/lan4,
    no usb0) so the WebUI topology shows the two real LAN jacks, not four.
  - trafficd_loop.awk: conntrack poll 15s -> 30s (CPU).
  - operation_mode.sh: no 464XLAT/CLAT on lan6 in bridge roles (mesh node/AP).
  - wifi_reg_caps.sh: allow US ch 149-161 @ 160 MHz while the radio is still on
    another country (first mesh sync after a flash otherwise drops to 80 MHz).

NOT done here (fragile/cosmetic or need the toolchain -- see strip/source-edits.md):
  uci-defaults/99-maxnet-setup, pkg_discovery.sh, diagnostics, web_proxy.go (Go),
  and the frontend view changes + rebuild.

Idempotent: a missing anchor is reported as "already applied / not found", not an
error, so re-runs are safe. Preserves CRLF.

Usage: apply-source-edits.py <maxnet-checkout-dir>
"""
import sys, os, json

if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
    sys.exit("usage: apply-source-edits.py <maxnet-checkout-dir>")
ROOT = sys.argv[1]
if not os.path.isfile(os.path.join(ROOT, "build_firmware.sh")):
    sys.exit(f"error: {ROOT} is not a MaxNet checkout")

changes, warns = [], []

def read(path):
    with open(os.path.join(ROOT, path), "r", encoding="utf-8", newline="") as f:
        return f.read()

def write(path, text):
    with open(os.path.join(ROOT, path), "w", encoding="utf-8", newline="") as f:
        f.write(text)

def nl_of(text):
    return "\r\n" if "\r\n" in text else "\n"

def lines_of(text):
    # split keeping no endings; remember the newline style separately
    return text.split("\n")

def indent_of(line):
    s = line.rstrip("\r")
    return s[: len(s) - len(s.lstrip())]

# ---- 1. keep-list removals (line based) --------------------------------------
REMOVE_KEEP = {
    "/etc/dufs.json", "/etc/maxnet_shares.json", "/etc/maxnet_automount",
    "/etc/maxnet_storage.key", "/etc/samba/smbpasswd", "/etc/maxnet_smb.json",
    "/etc/maxnet_smb_custom", "/etc/maxnet_smb_manual_off", "/root/.android/",
}
for path in ("files/etc/sysupgrade.conf", "files/lib/upgrade/keep.d/maxnet"):
    t = read(path)
    out = [ln for ln in lines_of(t) if ln.strip() not in REMOVE_KEEP]
    removed = len(lines_of(t)) - len(out)
    if removed:
        write(path, "\n".join(out))
        changes.append(f"{path}: removed {removed} preserved-path line(s)")
    else:
        warns.append(f"{path}: no removed-feature paths found (already applied?)")

# ---- 2. rc.local readiness loop ----------------------------------------------
path = "files/etc/rc.local"
t = read(path)
old = "for p in smbd dufs wsdd2; do"
if old in t:
    write(path, t.replace(old, "for p in ; do"))
    changes.append("etc/rc.local: dropped smbd/dufs/wsdd2 readiness wait (storage stripped)")
elif "for p in tailscaled smbd dufs; do" in t:
    # older MaxNet layout (<= 2.2.x): tailscaled + smbd + dufs on one line
    write(path, t.replace("for p in tailscaled smbd dufs; do", "for p in tailscaled; do"))
    changes.append("etc/rc.local: readiness loop -> tailscaled only (legacy layout)")
else:
    warns.append("etc/rc.local: readiness loop anchor not found (already applied?)")

# ---- 3. OTA guard ------------------------------------------------------------
path = "files/usr/bin/maxnet_ota_worker.sh"
t = read(path)
if "aap321nk" in t:
    warns.append("ota worker: guard already present")
else:
    ls = lines_of(t)
    idx = next((i for i, ln in enumerate(ls) if ln.lstrip().startswith("BOARD_NAME=")), None)
    if idx is None:
        warns.append("ota worker: BOARD_NAME anchor not found -- OTA GUARD NOT APPLIED")
    else:
        guard = [
            'case "$BOARD_NAME" in',
            '    *aap321nk*)',
            '        set_status "error" 0 "OTA is disabled on the AAP321NK: this device boots via the handoff slot and must be updated through the handoff kit, not sysupgrade." 0 0',
            '        exit 0 ;;',
            'esac',
        ]
        ls[idx + 1 : idx + 1] = guard
        write(path, "\n".join(ls))
        changes.append("ota worker: added AAP321NK OTA refuse guard")

# ---- 4. (Telegram alerts were removed here once; kept since 2027-01-01: one curl per alert, no daemon)

# ---- 5. pkg registry: prune removed-feature names from the native lists ------
# `native_managed` and `core_system_services` are flat lists of package/service
# names the WebUI uses to describe what MaxNet ships natively. Drop the names tied
# to stripped features so the UI does not advertise what the AAP321NK build omits.
REMOVE_REG = {
    "samba4-server", "samba4-libs", "samba4-utils", "samba4", "wsdd2",
    "dufs", "adb", "ttyd", "uqmi", "umbim",
    "smartmontools", "ntfs-3g", "blkid", "e2fsprogs", "dosfstools", "tune2fs",
    "multilinkd", "phone_telemetry", "maxnet_storage",
}
path = "files/etc/maxnet_pkg_registry.json"
try:
    raw = read(path)
    reg = json.loads(raw)
    total = 0
    for sec in ("native_managed", "core_system_services"):
        v = reg.get(sec)
        if isinstance(v, list):
            kept = [x for x in v if x not in REMOVE_REG]
            total += len(v) - len(kept)
            reg[sec] = kept
    if total:
        write(path, json.dumps(reg, indent=2) + ("\r\n" if "\r\n" in raw else "\n"))
        changes.append(f"pkg_registry: pruned {total} removed-feature name(s) from native lists")
    else:
        warns.append("pkg_registry: no removed-feature names present (already applied?)")
except Exception as e:
    warns.append(f"pkg_registry: skipped ({e})")

# ---- 6. cgi-bin/network: drop the "USB WAN Uplink" interface tile ------------
# USB is stripped on this board; the uplink tile references usb0/wan_usb which never
# exist here. Remove the whole interface object (with its trailing comma) from the
# "interfaces" JSON array in the status heredoc.
path = "files/www/cgi-bin/network"
try:
    t = read(path)
    if '"wan_usb"' not in t:
        warns.append("cgi network: usb-wan tile already removed")
    else:
        ls = lines_of(t)
        j = next((i for i, l in enumerate(ls) if '"id"' in l and "wan_usb" in l), None)
        if j is None:
            warns.append("cgi network: wan_usb id anchor not found")
        else:
            a = j
            while a > 0 and ls[a].strip() != "{":
                a -= 1
            b = j
            while b < len(ls) and ls[b].strip() not in ("}", "},"):
                b += 1
            if ls[a].strip() == "{" and b < len(ls):
                del ls[a : b + 1]
                write(path, "\n".join(ls))
                changes.append("cgi network: removed USB WAN Uplink interface tile")
            else:
                warns.append("cgi network: wan_usb object not bracketed as expected")
except Exception as e:
    warns.append(f"cgi network: skipped ({e})")

# ---- 7. cgi-bin/status: physical LAN ports are lan1/lan2 only ----------------
# Two LAN jacks (lan1, lan2) + wan; lan3/lan4 do not exist. The port loops emitted
# them unconditionally, so the WebUI topology drew four LAN ports.
path = "files/www/cgi-bin/status"
try:
    t = read(path)
    n = 0
    for old, new in (
        ("for p in lan1 lan2 lan3 lan4 wan;", "for p in lan1 lan2 wan;"),
        ("for p in wan lan1 lan2 lan3 lan4;", "for p in wan lan1 lan2;"),
    ):
        if old in t:
            t = t.replace(old, new)
            n += 1
    if n:
        write(path, t)
        changes.append(f"cgi status: trimmed {n} port loop(s) to lan1/lan2(/wan)")
    else:
        warns.append("cgi status: port-loop anchors not found (already applied?)")
except Exception as e:
    warns.append(f"cgi status: skipped ({e})")

# ---- 8. cgi-bin/device_info: port list is wan/lan1/lan2/br-lan ---------------
path = "files/www/cgi-bin/device_info"
try:
    t = read(path)
    n = 0
    for old, new in (
        # newer MaxNet (3.7.x) adds pppoe-wan to the iface loop
        ("for iface in wan pppoe-wan lan1 lan2 lan3 lan4 br-lan usb0; do", "for iface in wan pppoe-wan lan1 lan2 br-lan; do"),
        ("for iface in wan lan1 lan2 lan3 lan4 br-lan usb0; do", "for iface in wan lan1 lan2 br-lan; do"),
    ):
        if old in t:
            t = t.replace(old, new); n += 1
    if n:
        write(path, t)
        changes.append("cgi device_info: port list -> wan(/pppoe-wan)/lan1/lan2/br-lan")
    else:
        warns.append("cgi device_info: iface-loop anchor not found (already applied?)")
except Exception as e:
    warns.append(f"cgi device_info: skipped ({e})")

# ---- 9. trafficd: poll conntrack every 30s, not 15s --------------------------
# The awk loop walks the whole conntrack table each tick, a visible cost on the
# dual-A53 IPQ5018. Rates use systime(), so the interval is safe to lengthen.
# Tick-based work stretches with it: the flash flush goes from 7.5 to 15 minutes.
path = "files/usr/lib/maxnet/trafficd_loop.awk"
try:
    t = read(path)
    old, new = 'system("sleep 15")', 'system("sleep 30")'
    if t.count(old) == 1:
        write(path, t.replace(old, new))
        changes.append("trafficd: poll interval 15s -> 30s")
    elif new in t:
        warns.append("trafficd: poll interval already 30s")
    else:
        warns.append("trafficd: sleep anchor not found -- POLL INTERVAL NOT CHANGED")
except Exception as e:
    warns.append(f"trafficd: skipped ({e})")

# ---- 10. bridge roles: no 464XLAT (CLAT) on lan6 -----------------------------
# dhcpv6.script spawns a CLAT (lan6_4) whenever the upstream advertises a NAT64
# prefix; a bridged node has IPv4 on br-lan already and does not need it.
# This must live here, not in uci-defaults: every mode switch deletes and
# recreates network.lan6. Native IPv6 on lan6 is unaffected.
path = "files/usr/lib/maxnet/operation_mode.sh"
try:
    t = read(path)
    if "network.lan6.iface_464xlat" in t:
        warns.append("operation_mode: lan6 464xlat already disabled")
    else:
        ls = lines_of(t)
        hits = [i for i, l in enumerate(ls) if l.strip() == "uci -q set network.lan6.reqprefix='no'"]
        if len(hits) == 1:
            i = hits[0]
            cr = "\r" if ls[i].endswith("\r") else ""
            ls.insert(i + 1, f"{indent_of(ls[i])}uci -q set network.lan6.iface_464xlat='0'{cr}")
            write(path, "\n".join(ls))
            changes.append("operation_mode: disabled 464xlat on lan6 (bridge roles)")
        else:
            warns.append("operation_mode: lan6 anchor not found -- 464XLAT NOT DISABLED")
except Exception as e:
    warns.append(f"operation_mode: skipped ({e})")

# ---- 11. wifi_reg_caps: US ch 149-161 @ 160 MHz during a country change --------
# The ath11k firmware's own US rules allow 5735-5895 @ 160, but regulatory.db (US)
# caps 5730-5850 @ 80. The probe only uses the firmware rules once the radio is
# already on US, so a sync that sets country=US + ch 149 together (first pairing
# after a flash, radio still on IN) was judged by regulatory.db and cut to HE80.
# Scoped to this board and US; no apostrophes allowed (single-quoted awk program).
path = "files/usr/lib/maxnet/wifi_reg_caps.sh"
try:
    t = read(path)
    if "AAP321NK-US160" in t:
        warns.append("wifi_reg_caps: US 149 @ 160 preview fix already present")
    else:
        ls = lines_of(t)
        hits = [i for i, l in enumerate(ls)
                if l.strip() == 'b3 = eval_block("149 153 157 161 165 169 173 177", 5735, 5895, "149-177")']
        if len(hits) == 1:
            i = hits[0]
            cr = "\r" if ls[i].endswith("\r") else ""
            ind = indent_of(ls[i])
            body = [
                "# AAP321NK-US160: firmware US rules permit 5735-5895 @ 160; regulatory.db does not.",
                'if (!b3 && self_managed && reg_src == "regdb_preview" && target_cc == "US" && board ~ /aap321nk/) {',
                '\tn3 = split("149 153 157 161 165 169 173 177", c3, " "); ok3 = 1',
                "\tfor (k = 1; k <= n3; k++) if (!phy_has[c3[k] + 0]) ok3 = 0",
                "\tfor (k = 1; k <= 4; k++) if (!chan_usable[c3[k] + 0]) ok3 = 0",
                "\tif (ok3) {",
                '\t\tb3 = 1; blk_ok["149-177"] = 1; blk_dfs["149-177"] = 0; blk_why["149-177"] = "OK"',
                "\t\tfor (k = 1; k <= 4; k++) ch160_map[c3[k] + 0] = 1",
                "\t}",
                "}",
            ]
            ls[i + 1 : i + 1] = [f"{ind}{l}{cr}" for l in body]
            write(path, "\n".join(ls))
            changes.append("wifi_reg_caps: US ch 149-161 @ 160 allowed during a country change")
        else:
            warns.append("wifi_reg_caps: b3 anchor not found -- US 149 @ 160 FIX NOT APPLIED")
except Exception as e:
    warns.append(f"wifi_reg_caps: skipped ({e})")

# ---- 12. mode switch: stop the LAN DHCP server before the WAN port joins br-lan ----
# mesh_node/ap/bridge bridge the wan port first and restart dnsmasq afterwards, so for
# a moment our DHCP server answers on the upstream network. The script restarts both later.
path = "files/usr/lib/maxnet/operation_mode.sh"
try:
    t = read(path)
    if "AAP321NK-DHCPSTOP" in t:
        warns.append("operation_mode: DHCP stop before bridging already present")
    else:
        ls = lines_of(t)
        hits = [i for i, l in enumerate(ls) if l.strip() == "brctl addif br-lan wan 2>/dev/null || true"]
        if len(hits) == 3:
            for i in reversed(hits):
                cr = "\r" if ls[i].endswith("\r") else ""
                ls[i:i] = [f"{indent_of(ls[i])}{l}{cr}" for l in (
                    "# AAP321NK-DHCPSTOP: never serve DHCP on the upstream network",
                    "/etc/init.d/dnsmasq stop >/dev/null 2>&1 || true",
                    "/etc/init.d/odhcpd stop >/dev/null 2>&1 || true")]
            write(path, "\n".join(ls))
            changes.append("operation_mode: DHCP servers stopped before wan is bridged")
        else:
            warns.append(f"operation_mode: expected 3 bridge anchors, found {len(hits)} -- DHCP STOP NOT APPLIED")
except Exception as e:
    warns.append(f"operation_mode: DHCP stop skipped ({e})")

# ---- 13. maxnet_wsd: cached uci reads, no iwinfo when a radio simply has no clients ----
WSD = "tools/maxnet_wsd/"
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wsd")
def swap(path, old, new, label, count=1):
    t = read(path); crlf = "\r\n" in t
    if path.endswith("cgi-bin/status") and "AAP321NK port:" in t:
        warns.append(f"{label}: file is the port's own version"); return
    if crlf: old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
    if new in t:
        warns.append(f"{label}: already applied"); return
    if t.count(old) != count:
        warns.append(f"{label}: expected {count} anchor(s), found {t.count(old)} -- NOT APPLIED"); return
    write(path, t.replace(old, new)); changes.append(label)
try:
    for f in ("uci_cache.go", "uci_cache_test.go", "bridge_uplink.go", "bridge_uplink_test.go", "cpu_window_test.go"):
        with open(os.path.join(SRC, f), encoding="utf-8") as fh: write(WSD + f, fh.read())
    swap(WSD + "mesh.go", "= uciGetExec\n", "= uciGetCached\n", "wsd: uci get served from a per-file cache")
    swap(WSD + "mesh.go", "= uciShowWirelessExec\n", "= uciShowWirelessCached\n", "wsd: uci show wireless cached")
    swap(WSD + "mesh.go",
         'stOut, err := outputCmdTimeout(3*time.Second, "iw", "dev", ifc.name, "station", "dump"); err == nil {\n'
         '\t\t\tparsed = parseIwStationDumpOutput(ifc.name, ifc.band, ifc.ssid, string(stOut))\n\t\t}\n',
         'stOut, err := outputCmdTimeout(3*time.Second, "iw", "dev", ifc.name, "station", "dump"); err == nil {\n'
         '\t\t\tparsed = parseIwStationDumpOutput(ifc.name, ifc.band, ifc.ssid, string(stOut))\n'
         '\t\t\tif len(parsed) == 0 {\n\t\t\t\tcontinue // no clients on this radio\n\t\t\t}\n\t\t}\n',
         "wsd: no hostapd/iwinfo fallback for a radio without clients")
except Exception as e:
    warns.append(f"wsd CPU edits: skipped ({e})")

# ---- 13b. health score: a mesh node / AP has its uplink on br-lan ----------------------
try:
    swap(WSD + "health_history.go", "\twanUp := len(wantWAN) > 0\n", "\twanUp := len(wantWAN) > 0 || hasBridgeUplink()\n",
         "wsd: health score counts the bridge uplink in mesh/AP mode")
except Exception as e:
    warns.append(f"wsd health score: skipped ({e})")

# ---- 14. shell: iwinfo (~100 ms CPU per call) only where iw is missing ----------------
for path, old, new in (
    ("files/usr/bin/topology_auto_detect.sh", "if which iwinfo >/dev/null 2>&1; then",
     "if ! command -v iw >/dev/null 2>&1 && which iwinfo >/dev/null 2>&1; then"),
    ("files/www/cgi-bin/status", 'if [ ! -s "$WIFI_STATIONS_STAGE" ] && command -v iwinfo >/dev/null 2>&1; then',
     'if [ ! -s "$WIFI_STATIONS_STAGE" ] && ! command -v iw >/dev/null 2>&1 && command -v iwinfo >/dev/null 2>&1; then'),
    ("files/www/cgi-bin/wifi", 'if [ ! -s "$sta_tmp" ] && command -v iwinfo >/dev/null 2>&1; then',
     'if [ ! -s "$sta_tmp" ] && ! command -v iw >/dev/null 2>&1 && command -v iwinfo >/dev/null 2>&1; then'),
):
    try: swap(path, old, new, f"{path}: iwinfo only without iw")
    except Exception as e: warns.append(f"{path}: skipped ({e})")

# ---- 15. device daemon: a USB/ADB phone poller, pointless on a board without USB -------
try:
    swap("files/usr/bin/maxnet_device_daemon.sh", "\n    sleep 10\ndone",
         "\n    # no USB controller and no adb: nothing can ever appear, so only refresh the state files now and then\n"
         "    if [ -n \"$(ls /sys/bus/usb/devices 2>/dev/null)\" ] || command -v adb >/dev/null 2>&1; then sleep 10; else sleep 300; fi\ndone",
         "device daemon: 300 s poll when the board has no USB")
except Exception as e:
    warns.append(f"device daemon: skipped ({e})")

# ---- 16. CPU %: never computed over a window of a few ticks ---------------------------
# All callers share one "previous" sample. Two calls 10 ms apart on 2 cores can only give
# 0/50/100 %, which is what a page load shows. Below ~1 s keep the last value instead.
try:
    swap(WSD + "main.go", "\tprevTotal        uint64\n", "\tprevTotal        uint64\n\tprevCPUAt        time.Time\n\tlastCPUPct       float64\n",
         "wsd: CPU sampler remembers its last value")
    swap(WSD + "main.go", "\tdefer s.cpuMu.Unlock()\n\tf, err := os.Open(\"/proc/stat\")\n",
         "\tdefer s.cpuMu.Unlock()\n\tif !s.prevCPUAt.IsZero() && time.Since(s.prevCPUAt) < 900*time.Millisecond {\n\t\treturn s.lastCPUPct\n\t}\n\tf, err := os.Open(\"/proc/stat\")\n",
         "wsd: CPU % needs a 0.9 s window")
    swap(WSD + "main.go", "\t\t\t\treturn math.Round(pct*10) / 10\n\t\t\t}\n\t\t\ts.prevWork = work\n\t\t\ts.prevTotal = total\n",
         "\t\t\t\ts.prevCPUAt = time.Now()\n\t\t\t\ts.lastCPUPct = math.Round(pct*10) / 10\n\t\t\t\treturn s.lastCPUPct\n\t\t\t}\n\t\t\ts.prevWork = work\n\t\t\ts.prevTotal = total\n\t\t\ts.prevCPUAt = time.Now()\n",
         "wsd: CPU % stored with its time")
    P = "files/www/cgi-bin/status"
    swap(P, 'read -r P_WORK P_IDLE _ < "$PREV_STAT"', 'read -r P_WORK P_IDLE P_PCT _ < "$PREV_STAT"', "status: read last CPU %")
    swap(P, '        if [ "$TOTAL" -gt 0 ]; then\n            CPU_PCT=$(awk -v w=',
         '        if [ "$TOTAL" -ge 0 ] && [ "$TOTAL" -lt 180 ] && [ -n "$P_PCT" ]; then\n'
         '            CPU_PCT=$P_PCT; WORK=$P_WORK; IDLE=$P_IDLE # window too short: keep the last value\n'
         '        elif [ "$TOTAL" -gt 0 ]; then\n            CPU_PCT=$(awk -v w=', "status: CPU % needs a ~0.9 s window")
    swap(P, "printf '%s %s\\n' \"$WORK\" \"$IDLE\" > \"${PREV_STAT}.tmp.$$\"", "printf '%s %s %s\\n' \"$WORK\" \"$IDLE\" \"$CPU_PCT\" > \"${PREV_STAT}.tmp.$$\"", "status: save last CPU %")
    P = "files/www/cgi-bin/device_info"
    swap(P, 'read -r U1 T1 _ < "$PREV_FILE"', 'read -r U1 T1 P_PCT _ < "$PREV_FILE"', "device_info: read last CPU %")
    swap(P, '        if [ "$DIFF_T" -gt 0 ]; then\n            CPU_PCT=',
         '        if [ "$DIFF_T" -ge 0 ] && [ "$DIFF_T" -lt 180 ] && [ -n "$P_PCT" ]; then\n'
         '            CPU_PCT=$P_PCT; U2=$U1; T2=$T1 # window too short: keep the last value\n'
         '        elif [ "$DIFF_T" -gt 0 ]; then\n            CPU_PCT=', "device_info: CPU % needs a ~0.9 s window")
    swap(P, "printf '%s %s\\n' \"$U2\" \"$T2\" >", "printf '%s %s %s\\n' \"$U2\" \"$T2\" \"$CPU_PCT\" >", "device_info: save last CPU %")
except Exception as e:
    warns.append(f"CPU % window: skipped ({e})")

# ---- 17. LED colours: this board's DTS names do not match the physical colours ----------
# green:lan = RED, green:power = GREEN, green:wan = BLUE. Searching by colour name finds
# nothing for red/blue ("Target LED/GPIO path not found") and the red LED for green.
try:
    for P, ind in (("files/www/cgi-bin/hardware_gestures", "    "), ("files/etc/rc.button/reset", "\t")):
        a = ind + 'for p in "/sys/class/leds/${color}:status" /sys/class/leds/*"${color}"* "/sys/class/leds/led-${color}"; do\n'
        m = "".join(ind + l + "\n" for l in (
            'if [ -d /sys/class/leds/green:lan ] && [ -d /sys/class/leds/green:wan ]; then # AAP321NK: names are not the colours',
            '    case "$color" in', '        red) p=green:lan ;;', '        green) p=green:power ;;', '        blue) p=green:wan ;;', '        *) return 1 ;;', '    esac',
            "    printf '/sys/class/leds/%s\\n' \"$p\"; return 0", 'fi'))
        swap(P, a, m + a, P.rsplit("/", 1)[1] + ": real LED colours of this board")
    swap("files/lib/preinit/25_boot_recovery.sh", "for p in /sys/class/leds/*red*/brightness; do",
         "for p in /sys/class/leds/*red*/brightness /sys/class/leds/green:lan/brightness; do", "boot recovery: red LED of this board")
except Exception as e:
    warns.append(f"LED colours: skipped ({e})")

# ---- 18. White power LED switch (backend; the page part is in apply-frontend-poe.py) ----
try:
    P = "files/www/cgi-bin/hardware_gestures"
    swap(P, '      --arg lr "${LED_RED:-}" ', '      --arg lw "$([ -d /sys/class/leds/white:power ] && echo /sys/class/leds/white:power)" \\\n      --arg lr "${LED_RED:-}" ', "white LED: path for the page")
    swap(P, "led_blue_path: $lb, gpio_chips", "led_blue_path: $lb, led_white_path: $lw, gpio_chips", "white LED: path in the answer")
    swap(P, '    Q_HAS=$(echo "$POST_DATA"', '    WHT=$(echo "$POST_DATA" | jq -r 'r"""'if (.led_white | type) == "boolean" then (.led_white | tostring) else "" end'"""' 2>/dev/null)\n    Q_HAS=$(echo "$POST_DATA"', "white LED: read the switch")
    swap(P, '        --arg qhas "$Q_HAS" \\\n', '        --arg wht "$WHT" \\\n        --arg qhas "$Q_HAS" \\\n', "white LED: pass it on")
    swap(P, '        | (if $qhas == "1" then\n', '        | (if $wht != "" then (.led_white = ($wht == "true")) else . end)\n        | (if $qhas == "1" then\n', "white LED: save it")
    swap(P, '        mv -f "${CONF_FILE}.tmp.$$" "$CONF_FILE"\n    else\n        rm -f "${CONF_FILE}.tmp.$$" 2>/dev/null || true\n        echo \'{"status":"error","message":"Failed to update LED hardware configuration."}\'',
         '        mv -f "${CONF_FILE}.tmp.$$" "$CONF_FILE"\n'
         '        # Show it at once; led_internet_monitor keeps it that way (and dark in stealth / quiet hours)\n'
         '        case "$WHT" in\n            false) set_led_path_state /sys/class/leds/white:power off ;;\n'
         '            true) [ "$(jq -r .led_profile "$CONF_FILE" 2>/dev/null)" = "stealth" ] || set_led_path_state /sys/class/leds/white:power on ;;\n        esac\n'
         '        if [ -n "$WHT" ] && [ -z "$AUTO_MODE$PROFILE$RED_M$GRN_M$BLU_M" ] && [ "$Q_HAS" != "1" ]; then\n'
         '            echo \'{"status":"ok","message":"White LED updated."}\' # nothing else changed: no monitor restart (it would flash the RGB LED)\n'
         '            exit 0\n        fi\n'
         '    else\n        rm -f "${CONF_FILE}.tmp.$$" 2>/dev/null || true\n        echo \'{"status":"error","message":"Failed to update LED hardware configuration."}\'', "white LED: switch it at once")
except Exception as e:
    warns.append(f"white LED: skipped ({e})")

# ---- 19. WPS button gestures; WPS pairing and PoE as button actions ---------------------
RESET_ACTIONS = """		poe_toggle)
			local poe_new=1 poe_led=green
			[ "$(uci -q get poe.wan.enabled)" = "1" ] && { poe_new=0; poe_led=red; }
			uci set poe.wan.enabled="$poe_new" && uci commit poe
			/etc/init.d/poe-wan reload >/dev/null 2>&1
			logger -t maxnet_button "${label}: WAN PoE -> $([ "$poe_new" = 1 ] && echo ON || echo OFF)"
			renew_led_lease 10
			fast_blink_led 2 "$(find_led_path $poe_led || true)"
			clear_led_lease
			;;
		wps_pair)
			wps_pair "$label"
			;;
"""
WPS_FUNC = """# WPS push-button pairing on all access points for up to 2 minutes; again = cancel
wps_state_of() { ubus call "$1" wps_status 2>/dev/null | jsonfilter -e "@.$2" 2>/dev/null; }
wps_pair() {
	local label="$1" i r e active="" changed=0 started="" t=0 done_if="" token="$$-$(now_ms)"
	for i in $(ubus list 'hostapd.*' 2>/dev/null); do
		[ "$(wps_state_of "$i" pbc_status)" = "Active" ] && active="$active $i"
	done
	if [ -n "$active" ] || [ -s /tmp/wps_pair ]; then
		rm -f /tmp/wps_pair
		for i in $active; do ubus call "$i" wps_cancel >/dev/null 2>&1; done
		logger -t maxnet_button "${label}: WPS pairing cancelled"
		clear_led_lease
		return 0
	fi
	echo "$token" > /tmp/wps_pair
	renew_led_lease 215
	leds_all_off
	led_blink_trigger "$(find_led_path blue || find_any_led || true)" 200 200
	for r in $(uci -q show wireless | sed -n 's/^wireless\\.\\([^.=]*\\)=wifi-iface$/\\1/p'); do
		[ "$(uci -q get "wireless.$r.mode")" = "ap" ] || continue
		[ "$(uci -q get "wireless.$r.disabled")" = "1" ] && continue
		e=$(uci -q get "wireless.$r.encryption")
		case "$e" in psk*|sae-mixed*) ;; *) continue ;; esac
		[ "$(uci -q get "wireless.$r.wps_pushbutton")" = "1" ] && continue
		uci -q set "wireless.$r.wps_pushbutton=1"; changed=1
	done
	if [ "$changed" = 1 ]; then
		logger -t maxnet_button "${label}: turning WPS on in the Wi-Fi settings (Wi-Fi restarts once)"
		uci commit wireless
		wifi reload >/dev/null 2>&1
		sleep 5
	fi
	# A 160 MHz 5 GHz network needs a minute of radar check after a restart: keep trying it meanwhile
	while [ "$t" -lt 200 ]; do
		[ "$(cat /tmp/wps_pair 2>/dev/null)" = "$token" ] || return 0
		for i in $(ubus list 'hostapd.*' 2>/dev/null); do
			case " $started " in
				*" $i "*) [ "$(wps_state_of "$i" pbc_status)" = "Active" ] || done_if="$i" ;;
				*) [ "$t" -lt 80 ] && ubus call "$i" wps_start >/dev/null 2>&1 && [ "$(wps_state_of "$i" pbc_status)" = "Active" ] && {
					started="$started $i"; logger -t maxnet_button "${label}: WPS pairing open on ${i#hostapd.}"; } ;;
			esac
		done
		[ -n "$done_if" ] && break
		[ -z "$started" ] && [ "$t" -ge 80 ] && break
		sleep 2; t=$((t + 2))
	done
	rm -f /tmp/wps_pair
	for i in $started; do ubus call "$i" wps_cancel >/dev/null 2>&1; done
	if [ -n "$done_if" ] && [ "$(wps_state_of "$done_if" pbc_status)" != "Timed-out" ] && [ "$(wps_state_of "$done_if" last_wps_result)" = "Success" ]; then
		logger -t maxnet_button "${label}: WPS pairing succeeded"
		fast_blink_led 3 "$(find_led_path green || true)"
	else
		logger -t maxnet_button "${label}: WPS pairing ended without a new device$([ -z "$started" ] && echo ' (WPS not available)')"
		fast_blink_led 2 "$(find_led_path red || true)"
	fi
	clear_led_lease
}

"""
WPS_CGI = """if [ "$ACTION" = "set_wps_gestures" ]; then
    require_post_method
    WG=$(printf '%s' "$POST_DATA" | jq -c '.wps_gestures | select(type == "object" and length > 0) | select(to_entries | all(
        (.key | IN("hold","single_click","double_click","triple_click")) and
        (.value | IN("disabled","toggle_ap_mode","wifi_toggle","led_stealth","wps_pair","poe_toggle","reboot"))))' 2>/dev/null)
    [ -n "$WG" ] || { echo '{"status":"error","message":"Invalid button gesture action."}'; exit 0; }
    if jq --argjson w "$WG" '.wps_gestures = ((.wps_gestures // {}) + $w)' "$CONF_FILE" > "${CONF_FILE}.tmp.$$" 2>/dev/null && [ -s "${CONF_FILE}.tmp.$$" ]; then
        mv -f "${CONF_FILE}.tmp.$$" "$CONF_FILE"
        echo '{"status":"ok","message":"WPS button gestures updated."}'
    else
        rm -f "${CONF_FILE}.tmp.$$"
        echo '{"status":"error","message":"Failed to save the button gestures."}'
    fi
    exit 0
fi

"""
try:
    P = "files/etc/rc.button/reset"
    a = 'run_click_gesture() {\n'; t = read(P)
    if t.count("\nwps_pair() {\n") > 1 and WPS_FUNC in t: # an earlier rerun put it in again after step 21 had changed the first copy
        write(P, t.replace(WPS_FUNC, "", 1)); changes.append("buttons: removed the second WPS pairing function")
    elif "\nwps_pair() {\n" in t: warns.append("buttons: WPS pairing: already applied")
    else: swap(P, a, WPS_FUNC + a, "buttons: WPS pairing")
    a = '\t\treboot)\n\t\t\tlogger -t maxnet_button "${label}: rebooting system"\n'; swap(P, a, RESET_ACTIONS + a, "buttons: PoE and WPS actions")
    a = 'case "$ACTION" in\npressed)\n'
    swap(P, a, '[ "${BUTTON_LIB:-0}" = 1 ] && return 0 # /etc/rc.button/wps only wants the functions above\n\n' + a, "buttons: reset script usable as a library")
    P = "files/www/cgi-bin/hardware_gestures"
    a = 'if [ "$ACTION" = "set_gestures" ]; then\n'; swap(P, a, WPS_CGI + a, "gestures: save the WPS button")
    swap(P, '""|disabled|toggle_ap_mode|wifi_toggle|led_stealth|reboot)', '""|disabled|toggle_ap_mode|wifi_toggle|led_stealth|wps_pair|poe_toggle|reboot)', "gestures: new actions")
    swap(P, "|set_gestures|set_dhcp_retention|", "|set_gestures|set_wps_gestures|set_dhcp_retention|", "gestures: WPS save is POST only")
    a = '      --arg lw "$('
    swap(P, a, '      --argjson wb "$([ -x /etc/rc.button/wps ] && [ -d /proc/device-tree/keys/wps-button ] && echo true || echo false)" \\\n' + a, "gestures: WPS button present?")
    swap(P, "led_red_path: $lr,", "wps_button: $wb, led_red_path: $lr,", "gestures: WPS button in the answer")
except Exception as e:
    warns.append(f"WPS button: skipped ({e})")

# ---- 20. Topology: this board has LAN 1, LAN 2 and WAN, not four LAN ports ----------------
# The script always listed LAN 1-4 and took bridge port 3 (the WAN port, bridged in mesh/AP
# mode) for "LAN 3", so the main router showed up a second time below this device.
try:
    P = "files/usr/bin/topology_auto_detect.sh"
    swap(P, 'for lp in lan1 lan2 lan3 lan4 wan; do\n  if [ "$lp" = "wan" ]; then\n    hkey="WAN"\n',
         'WAN_PORT_NUM=""\nfor lp in lan1 lan2 lan3 lan4 wan; do\n  [ -d "/sys/class/net/$lp" ] || continue\n  if [ "$lp" = "wan" ]; then\n    hkey="WAN"\n'
         '    [ -r /sys/class/net/wan/brport/port_no ] && WAN_PORT_NUM=$(printf \'%d\' "$(cat /sys/class/net/wan/brport/port_no)" 2>/dev/null)\n',
         "topology: only ports that exist")
    swap(P, "".join(f'    elif [ "$port_num" = "{n}" ]; then port_label="LAN {n}"\n' for n in (1, 2, 3, 4)),
         '    elif [ "$port_num" = "$WAN_PORT_NUM" ] && { [ "$OP_MODE" = "mesh_node" ] || [ "$OP_MODE" = "ap" ] || [ "$OP_MODE" = "bridge" ]; }; then\n'
         '      port_label="WAN" # behind the uplink: belongs to the main router, not to a port of this device\n',
         "topology: bridged WAN is not LAN 3")
    swap(P, "  [\n" + ",\n".join(f'    make_port_object("LAN {n}"; "root-lan{n}")' for n in (1, 2, 3, 4)) + "\n  ] as $wired_root_ports |\n",
         '  [ range(1; 5) | select($hw_ports["LAN \\(.)"] != null) | make_port_object("LAN \\(.)"; "root-lan\\(.)") ] as $wired_root_ports |\n',
         "topology: tree lists the real LAN ports")
    P = "files/www/cgi-bin/topology_layers"
    swap(P, "      numPorts: 4,\n", "      numPorts: 2,\n", "topology default: 2 LAN ports")
    swap(P, '        { id: "root-lan2", label: "LAN 2", role: "empty", child: null },\n        { id: "root-lan3", label: "LAN 3", role: "empty", child: null },\n        { id: "root-lan4", label: "LAN 4", role: "empty", child: null }\n',
         '        { id: "root-lan2", label: "LAN 2", role: "empty", child: null }\n', "topology default: no LAN 3/4")
except Exception as e:
    warns.append(f"topology ports: skipped ({e})")

# ---- 21. Button signals on the white LED; the RGB light is left to the status colours ------
try:
    P = "files/etc/rc.button/reset"
    swap(P, "leds_all_off() {\n", """# LED for button signals: the separate white one where the board has it, else the given colour
sig_led() {
	[ -d /sys/class/leds/white:power ] && { echo /sys/class/leds/white:power; return 0; }
	find_led_path "$1" || find_any_led
}

leds_all_off() {
""", "button signals: white LED helper")
    swap(P, '''	for p in "$(find_led_path red || true)" "$(find_led_path green || true)" "$(find_led_path blue || true)" "$(find_any_led || true)"; do
''', '''	for p in "$(find_led_path red || true)" "$(find_led_path green || true)" "$(find_led_path blue || true)" "$(find_any_led || true)" "$(sig_led blue || true)"; do
''', "button signals: white goes off with the others")
    swap(P, "led_set_purple() {\n	local pr pb pg\n", """led_set_purple() {
	local pr pb pg
	[ -d /sys/class/leds/white:power ] && { leds_all_off; led_set_on "$(sig_led)"; return 0; }
""", "button signals: mode menu is steady white")
    swap(P, "target_led=$(find_led_path green || find_any_led || true)", "target_led=$(sig_led green || true)", "button signals: chosen mode counted in white")
    swap(P, '	pulse_led_count "$count" "$target_led"\n', '	pulse_led_count "$count" "$target_led"\n	led_blink_trigger "$target_led" 150 150\n', "button signals: fast white blink while the mode changes")
    swap(P, '		led_set_on "$(find_led_path green || find_any_led || true)"\n		sleep 2\n', '		led_set_on "$(sig_led green || true)"\n		sleep 2\n', "button signals: mode changed")
    swap(P, "_led=$(find_led_path blue || find_any_led || true)", "_led=$(sig_led blue || true)", "button signals: taps counted in white")
    swap(P, '			renew_led_lease 30\n			if [ "$cur_mode" =', '			renew_led_lease 30\n			leds_all_off\n			led_blink_trigger "$(sig_led blue || true)" 150 150\n			if [ "$cur_mode" =', "button signals: router/mesh switch")
    swap(P, 'led_blink_trigger "$(find_led_path blue || find_any_led || true)" 200 200', 'led_blink_trigger "$(sig_led blue || true)" 200 200', "button signals: WPS pairing")
    swap(P, "(PURPLE LED ON; tap", "(menu light ON; tap", "button signals: log text")
except Exception as e:
    warns.append(f"button signals: skipped ({e})")

# ---- 22. Welcome text of the SSH login: this model (version and date are filled in at staging) ----
try:
    swap("files/etc/banner", ">> MAXNET AX6000 |", ">> MAXNET AAP321NK |", "banner: model name")
except Exception as e:
    warns.append(f"banner: skipped ({e})")

# ---- 23. No updates from the web page or the timer -------------------------------------
# This board starts from the handoff slot. sysupgrade would write to the slot with the stock firmware.
try:
    swap("files/usr/bin/maxnet_ota_worker.sh", "    airtel,aap321nk|*aap321nk*)\n", "    *aap321nk*)\n", "ota worker: board name")
    swap("files/www/cgi-bin/update", "# Fast path: Status & Progress Queries (Instant return, zero network delay)\n", """# AAP321NK-NOOTA: updates are flashed by hand on this board, never from here (also not by file upload)
if grep -qs aap321nk /tmp/sysinfo/board_name || tr '\\\\0' '\\\\n' < /proc/device-tree/compatible 2>/dev/null | grep -q aap321nk; then
    case "$ACTION" in
        ''|status|progress|check) echo '{"status":"disabled","state":"idle","progress":0,"auto_update":false,"message":"Updates are turned off on this router"}' ;;
        *) echo '{"status":"error","state":"idle","progress":0,"message":"Updates are turned off on this router. Flash new images by hand."}' ;;
    esac
    exit 0
fi

# Fast path: Status & Progress Queries (Instant return, zero network delay)
""".replace("\\\\", "\\"), "update page: refuses everything on this board")
    swap("files/usr/bin/maxnet_auto_update.sh", "# 1. Check user Auto-Update preference (default OFF unless explicitly set to \"1\")\n",
         "grep -qs aap321nk /tmp/sysinfo/board_name && exit 0 # AAP321NK: no OTA\n\n# 1. Check user Auto-Update preference (default OFF unless explicitly set to \"1\")\n", "auto update: never on this board")
    P = "files/etc/crontabs/root"; t = read(P); u = "\n".join(l for l in t.split("\n") if "maxnet_auto_update" not in l)
    if u != t: write(P, u); changes.append("crontab: update check removed")
    P = "files/etc/uci-defaults/99-maxnet-setup"
    swap(P, "grep -q '/usr/bin/maxnet_auto_update.sh' /etc/crontabs/root 2>/dev/null || \\\n    echo '15 */6 * * * /usr/bin/maxnet_auto_update.sh >/dev/null 2>&1' >> /etc/crontabs/root\n",
         "sed -i '/maxnet_auto_update/d' /etc/crontabs/root 2>/dev/null # AAP321NK: no OTA\n", "first boot: no update timer")
except Exception as e:
    warns.append(f"no updates: skipped ({e})")

# ---- 24. Wi-Fi on/off button: show what happens. 5 GHz at 160 MHz needs a minute of radar check after
# "on"; without a sign of life people press again, which turned Wi-Fi off again. ----
try:
    P = "files/etc/rc.button/reset"
    swap(P, """				mkdir "$ldir" 2>/dev/null || exit 0
""", """				[ -n "$(find "$ldir" -maxdepth 0 -mmin +3 2>/dev/null)" ] && rm -rf "$ldir"
				mkdir "$ldir" 2>/dev/null || { logger -t maxnet_button "${label}: Wi-Fi is still starting, press ignored"; exit 0; }
				rm -f /tmp/wps_pair # ends a running WPS pairing
""", "wifi button: one change at a time")
    swap(P, """				uci commit wireless 2>/dev/null || true
				wifi reload >/dev/null 2>&1 || true
			) &
""", """				uci commit wireless 2>/dev/null || true
				renew_led_lease 110
				leds_all_off
				if [ "$any_enabled" = "1" ]; then
					logger -t maxnet_button "${label}: Wi-Fi OFF"
					led_blink_trigger "$(sig_led blue || true)" 700 300 # three slow flashes
					wifi reload >/dev/null 2>&1 || true
					sleep 3
				else
					logger -t maxnet_button "${label}: Wi-Fi ON, waiting for all networks"
					led_blink_trigger "$(sig_led blue || true)" 150 150 # fast until 2.4 and 5 GHz are on the air
					wifi reload >/dev/null 2>&1 || true
					local want=0 up=0 t=0 i
					for r in $target_ifaces; do
						[ "$(uci -q get "wireless.$(uci -q get "wireless.${r}.device").disabled")" = "1" ] || want=$((want + 1))
					done
					while [ "$t" -lt 90 ]; do
						sleep 2; t=$((t + 2)); up=0
						for i in $(ubus list 'hostapd.phy*' 2>/dev/null); do
							[ "$(ubus call "$i" get_status 2>/dev/null | jsonfilter -e '@.status' 2>/dev/null)" = "ENABLED" ] && up=$((up + 1))
						done
						[ "$up" -ge "$want" ] && break
					done
					logger -t maxnet_button "${label}: $up of $want networks on the air after ${t}s"
				fi
				leds_all_off
				clear_led_lease
			) &
""", "wifi button: white light shows off / starting")
except Exception as e:
    warns.append(f"wifi button: skipped ({e})")

# ---- summary -----------------------------------------------------------------
print("APPLIED:")
for c in changes: print(f"  + {c}")
print("NOTES:")
for w in warns: print(f"  . {w}")
print(f"\n{len(changes)} change(s). Remaining manual edits: strip/source-edits.md "
      "(uci-defaults, pkg_discovery, diagnostics, web_proxy.go, frontend).")
