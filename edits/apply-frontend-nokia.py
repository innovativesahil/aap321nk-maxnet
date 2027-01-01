#!/usr/bin/env python3
"""Make the MaxNet web UI fit the Nokia AAP321NK. Run after apply-frontend-poe.py.

  - no USB, ADB phone or storage pages, cards, shortcuts, widgets and settings (the board has no USB);
  - no update page and no update checks (an OTA image would go to the wrong flash slot);
  - topology: picture of the real device, with live ports and the configured button actions.

Pictures: ui/photos/router-{rear,front}.webp if you have them, else our own drawings in ui/drawing/.
Idempotent and anchor-based. Exit code 1 if an anchor is missing.

Usage: apply-frontend-nokia.py <maxnet-checkout-dir>
"""
import os, re, shutil, sys

if len(sys.argv) != 2 or not os.path.isdir(os.path.join(sys.argv[1], "frontend", "src")):
    sys.exit("usage: apply-frontend-nokia.py <maxnet-checkout-dir>")
FE = os.path.join(sys.argv[1], "frontend"); SRC = os.path.join(FE, "src")
UI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui")
done, same, bad = 0, 0, []

def read(rel):
    with open(os.path.join(SRC, rel), encoding="utf-8", newline="") as f: return f.read()
def write(rel, t):
    global done
    with open(os.path.join(SRC, rel), "w", encoding="utf-8", newline="") as f: f.write(t)
    done += 1

def swap(rel, old, new, gone=None):
    """Replace one anchor. `gone`: text whose absence means "already done" (for removals)."""
    global same
    t = read(rel)
    if "\r\n" in t: old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
    if (new and new in t and not (new in old and old in t)) or (gone and gone not in t): same += 1
    elif t.count(old) == 1: write(rel, t.replace(old, new))
    else: bad.append(f"{rel}: {t.count(old)} x {old[:70]!r}")

def drop_lines(rel, *tokens):
    """Remove the single line that holds each token."""
    global same
    for tok in tokens:
        ls = read(rel).split("\n"); hit = [i for i, l in enumerate(ls) if tok in l]
        if not hit: same += 1
        elif len(hit) == 1: del ls[hit[0]]; write(rel, "\n".join(ls))
        else: bad.append(f"{rel}: {len(hit)} lines with {tok!r}")

def drop_div(rel, mark):
    """Remove the <div> that starts at/around `mark` up to its matching </div>."""
    global same
    t = read(rel); n = t.count(mark)
    if n == 0: same += 1; return
    if n > 1: bad.append(f"{rel}: {n} x {mark!r}"); return
    a = t.find("<div", t.find(mark))
    depth, end = 0, None
    for m in re.finditer(r"<div\b|</div>", t[a:]):
        depth += 1 if m.group(0) != "</div>" else -1
        if depth == 0: end = a + m.end(); break
    if end is None: bad.append(f"{rel}: no end for {mark!r}"); return
    if mark.startswith("<!--"): a = t.find(mark)
    a = t.rfind("\n", 0, a) + 1
    write(rel, t[:a] + t[end:].split("\n", 1)[1])

# ---- 1. pages and cards ---------------------------------------------------------------
t = read("templates/index.ts")
for part in ("tplPart06", "tplPart25", "tplPart26", "tplPart32"): # usb-wan, adb-device, smb-storage, firmware
    t2 = re.sub(r"import %s from [^\n]*\n" % part, "", t); t2 = t2.replace(part + ", ", "")
    if t2 == t: same += 1
    elif part in t2: bad.append(f"index.ts: {part} still used")
    t = t2
if t != read("templates/index.ts"): write("templates/index.ts", t)

SH = "templates/shell.html"
for c in ("card-usb-wan", "card-adb-device", "card-smb-storage", "card-firmware"):
    drop_div(SH, f'<div class="settings-nav-card" id="{c}"')
t = read(SH); u = t.replace("Storage &amp; Software", "Software").replace("Health, LEDs, USB, GPIO &amp; build", "Health, LEDs, buttons &amp; build").replace("button gpio usb vbus power", "button wps reset gpio power")
if u != t: write(SH, u)
else: same += 1

ST = "features/02-settings-shell.js"
swap(ST, "      if (id === 'acc-file-manager') id = 'acc-smb-storage';\n",
     "      // AAP321NK: no USB socket, and updates are flashed by hand. Old links and shortcuts end here.\n"
     "      if (['acc-file-manager', 'acc-smb-storage', 'acc-usb-wan', 'acc-adb-device', 'acc-firmware'].includes(id)) {\n"
     "        if (typeof showToast === 'function') showToast('Not available on this router', 'info');\n"
     "        return;\n      }\n")

# ---- 2. widgets -------------------------------------------------------------------------
W = "core/custom-widgets.js"
drop_lines(W, "['sc_usb_wan',", "['sc_adb',", "['sc_storage',", "['sc_firmware',", "{ uid: 'w_d_s2',",
           "{ id: 'usb_tether',", "{ id: 'adb_phone',", "{ id: 'cell_signal',", "{ id: 'phone_batt',", "{ id: 'battery_bar',", "{ id: 'cell_compact',")
swap(W, "'Wi-Fi', 'USB & ADB', 'Open API'", "'Wi-Fi', 'Open API'")

# ---- 3. Device & Hardware page ------------------------------------------------------------
P = "templates/panels/17-sys-info.html"
drop_div(P, "<!-- ATTACHED USB HARDWARE & BUSES -->")
drop_div(P, "<!-- USB POWER & VBUS CONTROL -->")
t = read(P)
if "hwGpioVbusInput" in t:
    a = t.find('<div class="mn-gpio-row">'); b = t.find('<div class="mn-gpio-row">', a + 5)
    if 0 < a < t.find("hwGpioVbusInput") < b: write(P, t[:a] + t[b:])
    else: bad.append("17-sys-info.html: VBUS pin row")
else: same += 1
swap(P, "GPIO Pin Mapping (VBUS &amp; LEDs)", "GPIO Pin Mapping (LEDs)")
# The "current" graph and tile only ever showed the USB power budget: there is no current sensor
t = read(P)
if 'id="hwCurrChartTitle"' in t:
    a = t.rfind('<div class="di-charts-grid"', 0, t.find('id="hwCurrChartTitle"'))
    write(P, t[:a] + '<div data-cut="curr"' + t[a + 4:]); drop_div(P, '<div data-cut="curr"')
else: same += 1
drop_lines(P, 'id="hwKpiUsbDraw"')
swap("features/22-device-info-health.js", "Detected Button / VBUS GPIOs", "Detected Button GPIOs")

# ---- 4. other pages -------------------------------------------------------------------------
drop_div("templates/panels/28-firewall.html", '<div class="setting-row-item" id="rowFwStorageWanV6"')
swap("templates/panels/13-topo-layers.html", "Tailscale, IPv6, Storage &amp; tunnels", "Tailscale, IPv6 &amp; tunnels")
drop_lines("templates/panels/18-device-info.html", '<option value="USB Tethering">', '<option value="Storage / USB">')
swap("templates/panels/18-device-info.html", "Router rebooted during USB tethering", "Router rebooted during a video call")
swap("templates/panels/44-about.html", "dufs, Samba, Tailscale, relayd, ttyd, dropbear, uhttpd, dnsmasq, firewall4, adb", "Tailscale, relayd, dropbear, uhttpd, dnsmasq, firewall4")
N = "features/14-notifications-webhooks.js"
drop_lines(N, "{ key: 'usb_plugged', label:", "{ key: 'system_update', label:")
swap(N, "Rail out of range or USB over-current", "Rail out of range")
swap("features/23-opmode-mesh.js", "Connect your ISP modem or USB tether to WAN.", "Connect your ISP modem to WAN.")
swap("features/09-settings-modals.js", "used by physical or USB WAN.", "used by the WAN port.")

L = "features/07-topology-layers.js"; t = read(L); mark = "            <!-- USB ARCHITECTURE & HUB PORTS EXPANSION -->"
if mark in t:
    a = t.find(mark); endtok = "${renderUsbPortsSettingList(node, layerColor)}"; b = t.find(endtok, a)
    if b > 0: write(L, t[:a] + t[b + len(endtok):].split("\n", 1)[1])
    else: bad.append("07-topology-layers.js: USB hub block")
else: same += 1

# ---- 5. no update checks ---------------------------------------------------------------------
F = "features/18-firmware-backup.js"; NO = "      return; // AAP321NK: no OTA updates on this board\n"
for rel, head in ((F, "export async function checkLatestFirmwareUpdate(force = false) {\n"), (F, "export function openFirmwareFlashModal(data) {\n"),
                  (N, "export async function checkForSystemFirmwareUpdates() {\n")):
    swap(rel, head, head + NO)

# ---- 6. topology --------------------------------------------------------------------------------
T = "features/05-topology.js"
swap(T, "if (!s) return 'USB 3.0 Tether';", "if (!s) return 'WAN';")
swap(T, "openSettingPage('acc-usb-wan')\">USB Tethering</button>", "openSettingPage('acc-network')\">Network Settings</button>")
swap(T, "page: 'acc-firewall' },\n          { label: 'Storage',    sub: stSub, active: stOn, color: '#0ea5e9', page: 'acc-smb-storage' }\n", "page: 'acc-firewall' }\n", gone="page: 'acc-smb-storage' }")
swap(T, "import { formatBackhaulLabel } from './23-opmode-mesh.js';\n", "import { formatBackhaulLabel } from './23-opmode-mesh.js';\nimport { ROUTER_IMG_FRONT, mountRouterPhoto } from './46-router-photo.js';\n")
swap(T, "        bodyEl.innerHTML = `<div class=\"mn-surface-group topo-info-list\">${rows}</div>`;\n",
     "        bodyEl.innerHTML = `<div class=\"mn-surface-group topo-info-list\">${rows}</div>`;\n        if (target.id === 'root' && !isPort) mountRouterPhoto(bodyEl, target);\n")
swap(T, "        const rtrIconBoxH = 30;\n        S.mk(\"rect\", {\n", "        const rtrIconBoxH = 30;\n        if (isRoot) {\n          // The real device instead of a router symbol\n"
     "          S.mk(\"image\", { class: 'rtr-card-img', href: ROUTER_IMG_FRONT, x: rtrIconBoxX, y: rtrIconBoxY - 3, width: rtrIconBoxW, height: 38 }, chassisG);\n        } else S.mk(\"rect\", {\n")
swap(T, "        if (isMeshNode) {\n          drawMeshNodeIcon(rtrIconBoxX + 15,", "        if (isRoot) {\n          // picture drawn above\n        } else if (isMeshNode) {\n          drawMeshNodeIcon(rtrIconBoxX + 15,")
swap(T, "        } else if (isRoot) {\n          drawRouterBoxIcon(rtrIconBoxX + 15, rtrIconBoxY + 15, _gwStatusCol, chassisG);\n", "", gone="drawRouterBoxIcon(rtrIconBoxX + 15, rtrIconBoxY + 15, _gwStatusCol")

# ---- 7. light colour: this board's LED names are not the colours (green:lan is RED, green:wan is BLUE) ----
H = "features/22-device-info-health.js"
swap(H, "let rOn = false, gOn = false, bOn = false, anyBlink = false;\n", "let rOn = false, gOn = false, bOn = false, wOn = false, anyBlink = false;\n")
swap(H, "        const nm = String(l.name || '');\n        const trig", "        const nm = ({ 'green:lan': 'red', 'green:power': 'green', 'green:wan': 'blue' })[l.name] || String(l.name || '');\n        const trig")
swap(H, "        if (/red/i.test(nm)) rOn = true;\n", "        if (/white/i.test(nm)) wOn = true; // a separate LED behind the same lens\n        else if (/red/i.test(nm)) rOn = true;\n")
swap(H, "      if (rOn && gOn && bOn) { col", "      if ((rOn && gOn && bOn) || (wOn && !rOn && !gOn && !bOn)) { col")

photos = all(os.path.isfile(os.path.join(UI, "photos", f"router-{x}.webp")) for x in ("rear", "front"))
ext, frm = ("webp", "photos") if photos else ("svg", "drawing")
# They go through the UI build: the router's web server only hands out /assets/
pub = os.path.join(SRC, "assets"); os.makedirs(pub, exist_ok=True); shutil.rmtree(os.path.join(FE, "public", "device"), ignore_errors=True)
for x in ("rear", "front"):
    for e in ("webp", "svg"):
        if e != ext and os.path.exists(os.path.join(pub, f"router-{x}.{e}")): os.remove(os.path.join(pub, f"router-{x}.{e}"))
    shutil.copyfile(os.path.join(UI, frm, f"router-{x}.{ext}"), os.path.join(pub, f"router-{x}.{ext}"))
with open(os.path.join(UI, "router-photo.js"), encoding="utf-8") as f: write("features/46-router-photo.js", f.read().replace("@EXT@", ext))
CSS = "styles/07-overlays-hud-vpn-obs.css"; t = read(CSS)
with open(os.path.join(UI, "router-photo.css"), encoding="utf-8") as f: css = f.read()
t2 = t.split("\n/* AAP321NK: router picture")[0].rstrip("\n") + "\n" + css
if t2 != t: write(CSS, t2)
else: same += 1

for d, _, fs in os.walk(os.path.join(SRC, "templates")): # a wrong cut would show up here
    for f in fs:
        rel = os.path.relpath(os.path.join(d, f), SRC)
        if f.endswith(".html") and f not in ("shell.html", "shell-footer.html"):
            t = read(rel); n = len(re.findall(r"<div\b", t)) - t.count("</div>")
            if n: bad.append(f"{rel}: {n} unclosed <div>")
t = read(SH) + read("templates/shell-footer.html")
if len(re.findall(r"<div\b", t)) != t.count("</div>"): bad.append("shell.html: unbalanced <div>")
print(f"apply-frontend-nokia: {done} change(s), {same} already in place, pictures: {frm}")
if bad: print("NOT APPLIED:\n  " + "\n  ".join(bad)); sys.exit(1)
