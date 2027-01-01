#!/usr/bin/env python3
"""Apply the AAP321NK PoE-out toggle to the MaxNet 3.7.x modular frontend.

Idempotent, anchor-based (survives line drift). Target: <maxnet>/frontend/src.

Wires the WAN PoE-out (outdoor-unit power, cgi-bin/poe, gpio27) toggle into the
26-module feature frontend:
  1. features/20-edns-hardware-kernel.js  : fetchPoe/_applyPoeStatus/togglePoe
  2. core/maxnet-engine.js (barrel)       : re-export fetchPoe, togglePoe
  3. core/maxnet-bridge.js                : import + window.* + api obj + re-export
  4. features/02-settings-shell.js        : acc-poe open dispatch + page config
  5. templates/shell.html                 : settings-nav-card #card-poe
  6. templates/panels/44-poe.html         : the accordion panel (new file)
  7. templates/index.ts                   : import + concat the panel

Usage: apply_poe_frontend.py <maxnet-checkout-dir>
"""
import os, sys

if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
    sys.exit("usage: apply_poe_frontend.py <maxnet-checkout-dir>")
SRC = os.path.join(sys.argv[1], "frontend", "src")
if not os.path.isdir(SRC):
    sys.exit(f"error: {SRC} not found (not a MaxNet checkout with a modular frontend)")

changes, skips = [], []

def read(rel):
    with open(os.path.join(SRC, rel), "r", encoding="utf-8", newline="") as f:
        return f.read()

def write(rel, text):
    with open(os.path.join(SRC, rel), "w", encoding="utf-8", newline="") as f:
        f.write(text)

def splice(rel, anchor, new, *, after=True, token="fetchPoe"):
    """Insert `new` before/after `anchor`. Skip if `token` already present."""
    t = read(rel)
    if token in t:
        skips.append(f"{rel}: already applied ({token} present)")
        return
    if anchor not in t:
        sys.exit(f"ERROR {rel}: anchor not found -> {anchor!r:.80}")
    if t.count(anchor) != 1:
        sys.exit(f"ERROR {rel}: anchor not unique ({t.count(anchor)}x) -> {anchor!r:.80}")
    t = t.replace(anchor, (anchor + new) if after else (new + anchor))
    write(rel, t)
    changes.append(f"{rel}: inserted ({len(new)} bytes)")

# ---- 1. feature module: fetchPoe / _applyPoeStatus / togglePoe ---------------
POE_JS = """

// --- WAN PoE-out (outdoor unit power) : backend cgi-bin/poe (gpio27, active low) ---
export async function fetchPoe() {
  try {
    const res = await apiFetch('/cgi-bin/poe?action=status');
    const d = await res.json();
    _applyPoeStatus(d);
  } catch (e) { console.error('fetchPoe error', e); }
}

function _applyPoeStatus(d) {
  if (!d || d.ok !== true) return;
  const tgl = document.getElementById('poeMasterToggle');
  if (tgl) tgl.checked = !!d.enabled;
  const badge = document.getElementById('poeStatusBadge');
  if (badge) badge.textContent = d.state === 'on' ? 'ON' : d.state === 'off' ? 'OFF' : '\\u2014';
  const raw = document.getElementById('poeRawLine');
  if (raw) raw.textContent = d.raw || (d.state === 'on' ? 'WAN PoE: ON' : d.state === 'off' ? 'WAN PoE: OFF' : 'PoE state unknown');
}

export async function togglePoe(enabled) {
  if (!enabled) {
    const ok = (typeof confirm === 'function') ? confirm('Turn off PoE? This cuts power to the outdoor unit \\u2014 the uplink will drop until you turn it back on.') : true;
    if (!ok) { fetchPoe(); return; }
  }
  try {
    const res = await apiFetch('/cgi-bin/poe?action=set&enabled=' + (enabled ? 1 : 0), { method: 'POST' });
    const d = await res.json().catch(() => null);
    if (d && d.ok) {
      _applyPoeStatus(d);
      if (typeof showToast === 'function') showToast(enabled ? 'PoE enabled \\u2014 outdoor unit powering on' : 'PoE disabled \\u2014 outdoor unit power cut', enabled ? 'success' : 'warning');
    } else {
      if (typeof showToast === 'function') showToast((d && d.error) || 'PoE change failed', 'error');
      fetchPoe();
    }
  } catch (e) {
    console.error('togglePoe error', e);
    if (typeof showToast === 'function') showToast('PoE change failed', 'error');
    fetchPoe();
  }
}
"""
splice("features/20-edns-hardware-kernel.js",
       "import { escapeHtml } from './21-wifi-radar-webui.js';",
       POE_JS, after=True)

# ---- 2. engine barrel re-export ----------------------------------------------
t = read("core/maxnet-engine.js")
if "fetchPoe" not in t:
    old = "fetchKernelTuning, installEdnsEngine,"
    t = t.replace(old, "fetchKernelTuning, fetchPoe, togglePoe, installEdnsEngine,", 1)
    write("core/maxnet-engine.js", t)
    changes.append("core/maxnet-engine.js: barrel re-exports fetchPoe, togglePoe")
else:
    skips.append("core/maxnet-engine.js: already applied")

# ---- 3. bridge : import / window / api-object / re-export --------------------
# Direct edits for full control over the 4 near-identical blocks.
b = read("core/maxnet-bridge.js")
if "fetchPoe" in b and "window.fetchPoe" in b:
    skips.append("core/maxnet-bridge.js: already applied")
else:
    reps = [
        # 3a: import block (ends with fetchWifiConfig -> unique)
        ("  copyV2rayShareUri,\n  fetchTailscale,\n  fetchAdbLiveTelemetry,\n  fetchWifiConfig,",
         "  copyV2rayShareUri,\n  fetchPoe,\n  togglePoe,\n  fetchTailscale,\n  fetchAdbLiveTelemetry,\n  fetchWifiConfig,"),
        # 3b: window bindings
        ("  window.fetchTailscale = fetchTailscale;\n",
         "  window.fetchPoe = fetchPoe;\n  window.togglePoe = togglePoe;\n  window.fetchTailscale = fetchTailscale;\n"),
        # 3c: exposed-api object (4-space indent, followed by filterAdbSms)
        ("    copyV2rayShareUri,\n    fetchTailscale,\n    fetchAdbLiveTelemetry,\n    filterAdbSms,",
         "    copyV2rayShareUri,\n    fetchPoe,\n    togglePoe,\n    fetchTailscale,\n    fetchAdbLiveTelemetry,\n    filterAdbSms,"),
        # 3d: re-export block (2-space indent, followed by filterAdbSms)
        ("  copyV2rayShareUri,\n  fetchTailscale,\n  fetchAdbLiveTelemetry,\n  filterAdbSms,",
         "  copyV2rayShareUri,\n  fetchPoe,\n  togglePoe,\n  fetchTailscale,\n  fetchAdbLiveTelemetry,\n  filterAdbSms,"),
    ]
    for old, new in reps:
        if b.count(old) != 1:
            sys.exit(f"ERROR bridge: anchor count {b.count(old)} for {old[:60]!r}")
        b = b.replace(old, new, 1)
    write("core/maxnet-bridge.js", b)
    changes.append("core/maxnet-bridge.js: import + window + api-object + re-export (4 blocks)")

# ---- 4. settings-shell : open dispatch + page config ------------------------
s = read("features/02-settings-shell.js")
if "acc-poe" in s:
    skips.append("features/02-settings-shell.js: already applied")
else:
    disp_old = ("      } else if (id === 'acc-tailscale') {\n"
                "        document.body.classList.remove('terminal-active');\n"
                "        if (typeof fetchTailscale === 'function') fetchTailscale();\n"
                "      } else if (id === 'acc-cloudflare') {")
    disp_new = ("      } else if (id === 'acc-tailscale') {\n"
                "        document.body.classList.remove('terminal-active');\n"
                "        if (typeof fetchTailscale === 'function') fetchTailscale();\n"
                "      } else if (id === 'acc-poe') {\n"
                "        document.body.classList.remove('terminal-active');\n"
                "        if (typeof fetchPoe === 'function') fetchPoe();\n"
                "      } else if (id === 'acc-cloudflare') {")
    if s.count(disp_old) != 1:
        sys.exit(f"ERROR settings-shell dispatch anchor count {s.count(disp_old)}")
    s = s.replace(disp_old, disp_new, 1)
    cfg_old = "        'acc-tailscale': {\n          title: 'Tailscale',"
    cfg_new = ("        'acc-poe': {\n"
               "          title: 'Outdoor Unit Power',\n"
               "          badge: 'WAN PoE-OUT',\n"
               "          badgeColor: '#22c55e'\n"
               "        },\n"
               "        'acc-tailscale': {\n          title: 'Tailscale',")
    if s.count(cfg_old) != 1:
        sys.exit(f"ERROR settings-shell config anchor count {s.count(cfg_old)}")
    s = s.replace(cfg_old, cfg_new, 1)
    write("features/02-settings-shell.js", s)
    changes.append("features/02-settings-shell.js: acc-poe dispatch + page config")

# ---- 5. shell.html : settings-nav-card ---------------------------------------
NAV = ('              <div class="settings-nav-card" id="card-poe" onclick="openSettingPage(\'acc-poe\')" data-search="poe power over ethernet outdoor unit odu wan port pse gpio uplink antenna radio psu voltage 48v feed">\n'
       '            <div class="snc-left">\n'
       '              <div class="snc-icon-box" style="color:#22c55e;">\n'
       '                <svg viewBox="0 0 24 24"><path d="M13 2L3 14h7l-1 8 10-12h-7l1-8z"/></svg>\n'
       '              </div>\n'
       '              <div class="snc-info">\n'
       '                <span class="snc-title">Outdoor Unit Power (PoE)</span>\n'
       '                <span class="snc-desc">PoE on the WAN port that feeds the outdoor radio</span>\n'
       '              </div>\n'
       '            </div>\n'
       '            <div class="snc-right">\n'
       '              <svg class="snc-arrow" viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"/></svg>\n'
       '            </div>\n'
       '          </div>\n')
splice("templates/shell.html",
       '              <div class="settings-nav-card" id="card-firmware"',
       NAV, after=False, token='id="card-poe"')

# ---- 6. panel file -----------------------------------------------------------
PANEL = '''<!-- MAXNET Router OS \u2014 Panel: acc-poe | AAP321NK outdoor-unit PoE-out (WAN PSE, gpio27) -->
        <div class="settings-card settings-detail-panel accordion-item" id="acc-poe">
          <div class="settings-card-header accordion-header" onclick="toggleAccordion('acc-poe')">
            <div class="acc-title-left">
              <div class="acc-icon-box" style="color:#22c55e;">
                <svg class="svg-icon" viewBox="0 0 24 24"><path d="M13 2L3 14h7l-1 8 10-12h-7l1-8z"/></svg>
              </div>
              <span class="acc-main-title">Outdoor Unit Power (PoE)</span>
            </div>
            <div class="acc-right-action">
              <span class="card-badge" id="poeStatusBadge">&mdash;</span>
              <svg class="svg-icon acc-chevron" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>
            </div>
          </div>
          <div class="accordion-content">
            <div class="settings-card-body">
              <div class="mn-grp-block">
                <div class="setting-section-header">WAN PoE-out (PSE)</div>
                <div class="mn-surface-group">
                  <div class="setting-row-item">
                    <div class="setting-label-col">
                      <span class="setting-label-bold">Outdoor Unit Power</span>
                      <span class="setting-label-sub" id="poeServiceSub">Supplies PoE on the WAN port to power the outdoor radio unit. Turning this off cuts the uplink until re-enabled.</span>
                    </div>
                    <div class="toggle-wrap-cell">
                      <label class="toggle-switch">
                        <input type="checkbox" id="poeMasterToggle" checked onchange="togglePoe(this.checked)">
                        <span class="toggle-slider"></span>
                      </label>
                    </div>
                  </div>
                  <div class="setting-row-item">
                    <div class="setting-label-col">
                      <span class="setting-label-bold">Current State</span>
                      <span class="setting-label-sub" id="poeRawLine">Checking PoE status&hellip;</span>
                    </div>
                  </div>
                </div>
              </div>
              <div style="font-size:10.5px; line-height:1.45; color:var(--text-dim); opacity:0.6; padding:10px 2px 2px;">
                This router feeds the outdoor radio unit over Power-over-Ethernet on the WAN port (PSE, GPIO-controlled). Disabling it cuts power to the outdoor unit and drops the internet uplink until re-enabled.
              </div>
            </div>
          </div>
        </div>
'''
panel_path = os.path.join(SRC, "templates", "panels", "44-poe.html")
if os.path.exists(panel_path):
    skips.append("templates/panels/44-poe.html: already exists")
else:
    with open(panel_path, "w", encoding="utf-8", newline="") as f:
        f.write(PANEL)
    changes.append("templates/panels/44-poe.html: created")

# ---- 7. templates/index.ts : import + concat ---------------------------------
idx = read("templates/index.ts")
if "44-poe.html" in idx:
    skips.append("templates/index.ts: already applied")
else:
    imp_old = "import tplPart43 from './panels/43-perf-monitor.html?raw';"
    imp_new = imp_old + "\nimport tplPartPoe from './panels/44-poe.html?raw';"
    if idx.count(imp_old) != 1:
        sys.exit(f"ERROR index.ts import anchor count {idx.count(imp_old)}")
    idx = idx.replace(imp_old, imp_new, 1)
    join_old = "tplPart43, tplPart44,"
    join_new = "tplPart43, tplPartPoe, tplPart44,"
    if idx.count(join_old) != 1:
        sys.exit(f"ERROR index.ts join anchor count {idx.count(join_old)}")
    idx = idx.replace(join_old, join_new, 1)
    write("templates/index.ts", idx)
    changes.append("templates/index.ts: import + concat 44-poe.html")

# ---- 8. White power LED switch (Device & Hardware -> LED section) ------------
F = "features/20-edns-hardware-kernel.js"
splice(F, "export async function toggleMultiModeSwitch(checked) {", """export async function toggleHwWhiteLed(checked) {
      try {
        const res = await apiFetch('/cgi-bin/hardware_gestures', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: 'set_led', led_white: !!checked })
        });
        const data = await res.json();
        if (!data || data.status !== 'ok') throw new Error((data && data.message) || 'not saved');
        showToast(checked ? 'White LED on' : 'White LED off', 'success');
      } catch (e) {
        showToast('White LED error: ' + e.message, 'error');
      }
      fetchHwGesturesConfig();
    }
if (typeof window !== 'undefined') window.toggleHwWhiteLed = toggleHwWhiteLed;

""", after=False, token="toggleHwWhiteLed")
splice(F, "        const dispProf = document.getElementById('disp_led_profile');\n", """        const whiteRow = document.getElementById('rowHwLedWhite');
        if (whiteRow) whiteRow.style.display = data.detected_gpio?.led_white_path ? '' : 'none';
        const whiteToggle = document.getElementById('hwLedWhiteToggle');
        if (whiteToggle) whiteToggle.checked = (data.led_white !== false);

""", after=False, token="rowHwLedWhite")
splice("templates/panels/17-sys-info.html", """                    <div class="setting-row-item setting-clickable-row" onclick="openSettingModal('led_profile')">
""", """                    <div class="setting-row-item" id="rowHwLedWhite" style="display:none">
                      <div class="pkg-home-row-left">
                        <span class="pkg-color-ico is-amber is-sm" aria-hidden="true">
                          <svg viewBox="0 0 24 24"><path d="M12 3v9"/><path d="M6.4 6.4a8 8 0 1 0 11.2 0"/></svg>
                        </span>
                        <div class="setting-label-col">
                          <span class="setting-label-bold">White Power LED</span>
                          <span class="setting-label-sub">Lit while the device is on &bull; Always dark in Stealth and Quiet Hours</span>
                        </div>
                      </div>
                      <div class="toggle-wrap-cell">
                        <label class="toggle-switch">
                          <input type="checkbox" id="hwLedWhiteToggle" checked onchange="toggleHwWhiteLed(this.checked)">
                          <span class="toggle-slider"></span>
                        </label>
                      </div>
                    </div>
""", after=False, token="rowHwLedWhite")

# ---- 9. WPS button gestures ---------------------------------------------------
splice("templates/panels/17-sys-info.html", "                <!-- GPIO PIN MAPPING (USB VBUS & STATUS LEDS) -->\n", """                <!-- WPS BUTTON GESTURES -->
                <div class="mn-grp-block" id="grpHwWps" style="display:none">
                  <div class="setting-section-header">WPS Button Gestures</div>
                  <div class="mn-surface-group">
                    <div class="setting-row-item setting-clickable-row" onclick="openSettingModal('wps_hold')">
                      <div class="pkg-home-row-left">
                        <span class="pkg-color-ico is-rose is-sm" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.8 0"/></svg></span>
                        <div class="setting-label-col">
                          <span class="setting-label-bold">Hold (3 Seconds or More)</span>
                          <span class="setting-label-sub" id="disp_wps_hold">Toggle PoE Power (WAN Port On/Off)</span>
                        </div>
                      </div>
                      <div class="setting-control-col"><svg class="snc-arrow" viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"/></svg></div>
                    </div>
                    <div class="setting-row-item setting-clickable-row" onclick="openSettingModal('wps_single_click')">
                      <div class="pkg-home-row-left">
                        <span class="pkg-color-ico is-sky is-sm" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="5"/></svg></span>
                        <div class="setting-label-col">
                          <span class="setting-label-bold">Single Click</span>
                          <span class="setting-label-sub" id="disp_wps_single_click">Disabled</span>
                        </div>
                      </div>
                      <div class="setting-control-col"><svg class="snc-arrow" viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"/></svg></div>
                    </div>
                    <div class="setting-row-item setting-clickable-row" onclick="openSettingModal('wps_double_click')">
                      <div class="pkg-home-row-left">
                        <span class="pkg-color-ico is-emerald is-sm" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="8" cy="12" r="4"/><circle cx="16" cy="12" r="4"/></svg></span>
                        <div class="setting-label-col">
                          <span class="setting-label-bold">Double Click</span>
                          <span class="setting-label-sub" id="disp_wps_double_click">Toggle Wi-Fi Radios (On/Off)</span>
                        </div>
                      </div>
                      <div class="setting-control-col"><svg class="snc-arrow" viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"/></svg></div>
                    </div>
                    <div class="setting-row-item setting-clickable-row" onclick="openSettingModal('wps_triple_click')">
                      <div class="pkg-home-row-left">
                        <span class="pkg-color-ico is-violet is-sm" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="2.5"/><circle cx="12" cy="12" r="2.5"/><circle cx="19" cy="12" r="2.5"/></svg></span>
                        <div class="setting-label-col">
                          <span class="setting-label-bold">Triple Click</span>
                          <span class="setting-label-sub" id="disp_wps_triple_click">WPS Pairing (Start/Cancel)</span>
                        </div>
                      </div>
                      <div class="setting-control-col"><svg class="snc-arrow" viewBox="0 0 24 24"><polyline points="9 18 15 12 9 6"/></svg></div>
                    </div>
                  </div>
                </div>

""", after=False, token="grpHwWps")
splice(F, "export function formatResetGestureLabel(act) {\n", """      if (act === 'wps_pair') return 'WPS Pairing (Start/Cancel)';
      if (act === 'poe_toggle') return 'Toggle PoE Power (WAN Port On/Off)';
""", token="act === 'wps_pair'")
splice(F, "        ['led_stealth', 'Toggle LED Stealth Mode (Lights ON/OFF)'],\n", """        ['wps_pair', 'WPS Pairing (2 minutes, again = cancel)'],
        ['poe_toggle', 'Toggle PoE Power (WAN Port ON/OFF)'],
""", token="['wps_pair',")
splice(F, "export function buildResetGestureOptionsHtml(selectedAct) {", """// WPS button: field -> [dialog title, description, default]; defaults match /etc/rc.button/wps
export const WPS_GESTURES = {
      hold: ['WPS Button: Hold', 'Action when the WPS button is held for 3 seconds or more and then released.', 'poe_toggle'],
      single_click: ['WPS Button: Single Click', 'Action when the WPS button is pushed once.', 'disabled'],
      double_click: ['WPS Button: Double Click', 'Action when the WPS button is pushed twice, less than 2 seconds apart.', 'wifi_toggle'],
      triple_click: ['WPS Button: Triple Click', 'Action when the WPS button is pushed three times, less than 2 seconds apart.', 'wps_pair']
    };

""", after=False, token="WPS_GESTURES")
splice(F, "        const mmToggle = document.getElementById('hwMultiModeToggle');\n", """        const wpsGrp = document.getElementById('grpHwWps');
        if (wpsGrp) wpsGrp.style.display = data.detected_gpio?.wps_button ? '' : 'none';
        S._cachedHwGestures.wps = data.wps_gestures || {};
        for (const [f, meta] of Object.entries(WPS_GESTURES)) {
          const el = document.getElementById('disp_wps_' + f);
          if (el) el.textContent = formatResetGestureLabel(S._cachedHwGestures.wps[f] || meta[2]).replace(' (Default)', '');
        }

""", after=False, token="grpHwWps")
MOD = "features/09-settings-modals.js"
splice(MOD, "import { buildResetGestureOptionsHtml,", " WPS_GESTURES,", token="buildResetGestureOptionsHtml, WPS_GESTURES")
splice(MOD, "      } else if (key === 'auto_reboot_time') {\n", """      } else if (key.startsWith('wps_') && WPS_GESTURES[key.slice(4)]) {
        const [t, d, defVal] = WPS_GESTURES[key.slice(4)];
        titleEl.textContent = t;
        descEl.textContent = d;
        bodyEl.innerHTML = `
          <div>
            <label style="font-size:11px; font-weight:700; color:var(--text-dim); margin-bottom:5px; display:block; font-family:var(--font-mono);">Trigger Action</label>
            <select id="modalSelect_${key}" class="mh-input" style="width:100%; padding:9px 12px; font-size:13px; font-family:var(--font-mono);">
              ${buildResetGestureOptionsHtml(S._cachedHwGestures?.wps?.[key.slice(4)] || defVal).replace(' (Default)', '')}
            </select>
          </div>
        `;
""", after=False, token="key.startsWith('wps_') && WPS")
splice(MOD, "      } else if (S.currentModalKey === 'dhcp_retention_days') {\n", """      } else if (S.currentModalKey?.startsWith('wps_') && WPS_GESTURES[S.currentModalKey.slice(4)]) {
        const field = S.currentModalKey.slice(4);
        const val = document.getElementById(`modalSelect_${S.currentModalKey}`)?.value || WPS_GESTURES[field][2];
        try {
          const res = await fetch('/cgi-bin/hardware_gestures', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'set_wps_gestures', wps_gestures: { [field]: val } })
          });
          const out = await res.json();
          if (!out || out.status !== 'ok') throw new Error((out && out.message) || 'not saved');
          showToast('WPS button gesture updated', 'success');
        } catch (e) {
          showToast('WPS button error: ' + e.message, 'error');
        }
        fetchHwGesturesConfig();
""", after=False, token="S.currentModalKey?.startsWith('wps_')")

# ---- 10. Two LAN ports and no USB on this board --------------------------------
def replace(rel, old, new, count=1):
    t = read(rel)
    if old not in t and (not new or new in t):
        skips.append(f"{rel}: already applied ({old[:40].strip()!r})"); return
    if t.count(old) != count:
        sys.exit(f"ERROR {rel}: expected {count}x, found {t.count(old)}x -> {old!r:.80}")
    write(rel, t.replace(old, new)); changes.append(f"{rel}: replaced {old[:40].strip()!r}")

TL = "features/07-topology-layers.js"
replace(TL, "        uplinkPort: null,\n        numPorts: 4,\n        wan_mode: 'standard',", "        uplinkPort: null,\n        numPorts: 2,\n        wan_mode: 'standard',")
replace(TL, """          { id: 'root-lan2', label: 'LAN 2', role: 'empty', child: null },
          { id: 'root-lan3', label: 'LAN 3', role: 'empty', child: null },
          { id: 'root-lan4', label: 'LAN 4', role: 'empty', child: null }
""", """          { id: 'root-lan2', label: 'LAN 2', role: 'empty', child: null }
""")
replace(TL, """                  <option value="lan_as_wan_4" ${node.wan_mode === 'lan_as_wan_4' ? 'selected' : ''}>LAN as WAN (Remap LAN 4 as Secondary WAN Failover)</option>
""", "")
replace(TL, "Remap WAN Port to 5th LAN Switch Port", "Remap WAN Port to 3rd LAN Switch Port")
replace(TL, "WAN as LAN (5th LAN port)", "WAN as LAN (3rd LAN port)")
# devices behind the bridged WAN port are the main router's, not Wi-Fi devices of this one
replace(TL, "(!c.port?.startsWith('LAN ') && c.port !== 'LOCAL (Router)');", "(!c.port?.startsWith('LAN ') && c.port !== 'LOCAL (Router)' && c.port !== 'WAN Port');")
replace("features/05-topology.js", "        const uLabel = hasUsbHub ? 'HUB' : 'USB';\n        slots.push({", "        const uLabel = hasUsbHub ? 'HUB' : 'USB';\n        if (isUsbActive) slots.push({ // no USB socket on this board")
replace(MOD, """          { name: 'lan3', label: 'LAN 3', link_up: false },
          { name: 'lan4', label: 'LAN 4', link_up: false }
""", "", 2)
replace(MOD, ", { port: 'lan3', up: false, speed_mbps: 0 }, { port: 'lan4', up: false, speed_mbps: 0 }", "")
replace(MOD, "(e.g. LAN 4)", "(e.g. LAN 2)")
replace(MOD, "'lan1 lan2 lan3 lan4 wan'", "'lan1 lan2 wan'", 2)
replace("features/23-opmode-mesh.js", "'wan lan1 lan2 lan3 lan4'", "'wan lan1 lan2'", 3)

# ---- 11. LED profile: what the automatic profile really shows on this board ----
P = "templates/panels/17-sys-info.html"
replace("features/09-settings-modals.js", "['auto', 'Auto Gateway Intelligence', 'Red boot • blue blink wait • green online', 'linear-gradient(135deg,#ef4444,#38bdf8,#10b981)']",
        "['auto', 'Automatic (by operation mode)', 'Steady = online, blinking = no internet. Router green (blinks red) • Mesh/AP blue (blinks yellow) • Bridge purple • WISP/Repeater cyan', 'linear-gradient(135deg,#10b981,#38bdf8,#c026d3)']")
replace("features/20-edns-hardware-kernel.js", "auto: 'Auto Gateway Intelligence • Dynamic network & boot state',", "auto: 'Automatic • Color shows the operation mode, blinking = no internet',")
replace("features/20-edns-hardware-kernel.js", "whiteToggle.checked = (data.led_white !== false);", "whiteToggle.checked = (data.led_white === true);")
replace("features/20-edns-hardware-kernel.js", "checked ? 'White LED on' : 'White LED off'", "checked ? 'White LED always on' : 'White LED only for signals'")
replace(P, "Auto Gateway Intelligence &bull; Dynamic network &amp; boot state", "Automatic &bull; Color shows the operation mode, blinking = no internet")
replace(P, "Red on boot, blinking blue awaiting internet, green online, purple on 3s menu", "Color by operation mode, steady when online, blinking without internet")
replace(P, "3s hold = Purple LED menu", "3s hold = White LED menu")
replace(P, '<span class="setting-label-bold">White Power LED</span>', '<span class="setting-label-bold">White LED Always On</span>')
replace(P, "Lit while the device is on &bull; Always dark in Stealth and Quiet Hours", "Off = only for startup, WPS pairing and mode changes")
replace(P, 'id="hwLedWhiteToggle" checked onchange', 'id="hwLedWhiteToggle" onchange')

# ---- summary -----------------------------------------------------------------
print("APPLIED:")
for c in changes: print(f"  + {c}")
print("SKIPPED (idempotent):")
for s in skips: print(f"  . {s}")
print(f"\n{len(changes)} change(s), {len(skips)} skip(s).")
