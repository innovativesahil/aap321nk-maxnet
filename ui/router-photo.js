// AAP321NK: the real device on the topology page. Ports show their live link, buttons the action set for them.
import ROUTER_IMG_FRONT from '../assets/router-front.@EXT@?no-inline';
import ROUTER_IMG_REAR from '../assets/router-rear.@EXT@?no-inline';
import { S } from '../app/store.js';
import { apiFetch } from './01-core-auth.js';
import { openSettingPage } from './02-settings-shell.js';
import { closeTopoNodeDetail, computeNodeInterfaceSlots, showTopoNodeDetail } from './05-topology.js';
import { WPS_GESTURES, fetchHwGesturesConfig } from './20-edns-hardware-kernel.js';
import { escapeHtml } from './21-wifi-radar-webui.js';
import { computeRgbLedState } from './22-device-info-health.js';

export { ROUTER_IMG_FRONT };

// A photo shows the whole device; the drawing is the body only, its rim, grille and base are added here
const PHOTO = '@EXT@' === 'webp';
// Centres and sizes of the clickable spots, in pixels of the rear picture
const [W, H] = PHOTO ? [432, 845] : [216, 408];
const at = (photo, drawing) => { const [x, y, w, h] = PHOTO ? photo : drawing; return { x, y, w, h }; };
const SPOTS = [
  { id: 'wps', label: 'WPS', round: true, ...at([216, 213, 58, 58], [107, 43, 32, 32]) },
  { id: 'reset', label: 'Reset', round: true, ...at([216, 279, 36, 36], [107, 83, 20, 20]) },
  { id: 'lan1', label: 'LAN 1', ...at([216, 364, 86, 97], [107, 137, 50, 57]) },
  { id: 'lan2', label: 'LAN 2', ...at([216, 487, 86, 97], [107, 214, 50, 57]) },
  { id: 'wan', label: 'WAN', ...at([216, 610, 86, 97], [107, 292, 50, 57]) }
];

// Grille (same height all around) and the white ring it stands on, below the picture of the body
const RIBS = [-75, -60, -45, -30, -15, 0, 15, 30, 45, 60, 75].map(a => {
  const c = Math.cos(a * Math.PI / 180), x = 71 + 68 * Math.sin(a * Math.PI / 180), w = 1 + 4 * c;
  return `<path d="M${(x - w / 2).toFixed(1)} ${(9 + 13 * c).toFixed(1)}h${w.toFixed(1)}v14.4h-${w.toFixed(1)}z"/>`;
}).join('');
const BASE = `<svg class="rtr-base" viewBox="0 0 142 43" aria-hidden="true"><defs>
  <linearGradient id="rtrRing"><stop offset="0" stop-color="#c3c8cf"/><stop offset=".25" stop-color="#fdfdfd"/><stop offset=".6" stop-color="#f3f4f6"/><stop offset="1" stop-color="#a4abb5"/></linearGradient>
  <linearGradient id="rtrDark"><stop offset="0" stop-color="#050608"/><stop offset=".4" stop-color="#181b1f"/><stop offset="1" stop-color="#030405"/></linearGradient></defs>
  <path fill="url(#rtrRing)" d="M0 24A71 13.5 0 0 1 142 24V28A71 13.5 0 0 1 0 28Z"/>
  <path fill="url(#rtrDark)" d="M3 0V24A68 13 0 0 0 139 24V0Z"/><g fill="#33383f">${RIBS}</g></svg>`;

// Name below the power jack, drawn like the one on the front
const NAME = '<svg class="rtr-name" viewBox="0 0 52 12" aria-label="Nokia"><path d="M1.5 11V1.5L10 10.5M17.5 1.2a4.8 4.8 0 1 0 .01 0M33 1.2L26.5 6L33 10.8M37 1V11M41 11L45.8 1.5L50.5 11M43.2 7.6H48.8"/></svg>';

const ACTIONS = {
  toggle_ap_mode: 'Router / AP mode', wifi_toggle: 'Wi-Fi on/off', led_stealth: 'Lights on/off',
  wps_pair: 'WPS pairing', poe_toggle: 'PoE on/off', reboot: 'Reboot', factory_reset: 'Factory reset'
};

function buttonLines(list) {
  const on = list.filter(([, act]) => act && act !== 'disabled' && act !== 'none');
  return on.length ? on.map(([how, act]) => `${how}: ${ACTIONS[act] || act}`) : ['No action set'];
}

function portInfo(slot, isWan) {
  const p = slot?.port || {};
  const up = String(p.status || '').toLowerCase() === 'up' || p.link_up === true;
  const spd = Number(p.speed_mbps || 0);
  const speed = spd >= 1000 ? `${Number((spd / 1000).toFixed(1))} Gbps` : (spd > 0 ? `${spd} Mbps` : '');
  const lines = [up ? ['Connected', speed].filter(Boolean).join(' · ') : 'No cable'];
  const child = slot?.child || p.child;
  if (up && child && (child.name || child.ip)) lines.push(child.name || child.ip);
  if (isWan && S._poePortState) lines.push(`PoE power ${S._poePortState === 'on' ? 'on' : 'off'}`);
  return { on: up, lines };
}

function spotInfo(id, slots) {
  const g = S._cachedHwGestures || {};
  const wps = g.wps || {};
  if (id === 'wps') {
    const act = (f) => wps[f] || WPS_GESTURES[f][2];
    return { lines: buttonLines([['Hold 3 s', act('hold')], ['1 press', act('single_click')], ['2 presses', act('double_click')], ['3 presses', act('triple_click')]]) };
  }
  if (id === 'reset') {
    return { lines: buttonLines([['1 press', g.single_click], ['2 presses', g.double_click], ['3 presses', g.triple_click], ['Hold 25 s', g.press_10s || 'factory_reset']]) };
  }
  if (id === 'wan') return portInfo(slots.find(s => s.type === 'wan'), true);
  return portInfo(slots.find(s => s.type === 'lan' && String(s.port?.id || '') === 'root-' + id), false);
}

function paint(box, node) {
  const slots = computeNodeInterfaceSlots(node, false);
  SPOTS.forEach(({ id }) => {
    const info = spotInfo(id, slots);
    box.querySelectorAll(`[data-spot="${id}"]`).forEach(el => {
      if (info.on !== undefined) el.classList.toggle('is-up', info.on);
      if (el.classList.contains('rtr-spot')) el.title = `${SPOTS.find(s => s.id === id).label}: ${info.lines.join(', ')}`;
      const t = el.querySelector('.rtr-row-sub');
      if (t) t.innerHTML = info.lines.map(escapeHtml).join('<br>');
    });
  });
  const leds = window._lastHwLeds || window._lastHwSnap?.leds;
  const led = document.querySelector('#topoNodeDetailIconBox .rtr-led');
  if (led && Array.isArray(leds) && leds.length) {
    const st = computeRgbLedState(leds);
    led.style.background = st.col;
    led.style.boxShadow = st.label === 'Off' ? 'none' : `0 0 7px 2px ${st.glow}`;
    led.parentElement.title = `Light: ${st.label}`;
  }
}

function openSpot(id, node, e) {
  if (id === 'wps' || id === 'reset') {
    closeTopoNodeDetail();
    openSettingPage('acc-led-hardware');
    setTimeout(() => document.getElementById(id === 'wps' ? 'disp_wps_hold' : 'disp_reset_single_click')
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 450);
    return;
  }
  const slots = computeNodeInterfaceSlots(node, false);
  const slot = id === 'wan' ? slots.find(s => s.type === 'wan') : slots.find(s => s.type === 'lan' && String(s.port?.id || '') === 'root-' + id);
  if (slot) showTopoNodeDetail(slot.port || slot, true, e);
}

export function mountRouterPhoto(bodyEl, node) {
  const pc = (v, of) => `${(v / of * 100).toFixed(2)}%`;
  const box = document.createElement('div');
  box.className = 'rtr-photo';
  box.innerHTML = `
    <div class="rtr-pics"><div class="rtr-body${PHOTO ? ' is-photo' : ''}">${PHOTO ? '' : BASE}
      <div class="rtr-rear"><img src="${ROUTER_IMG_REAR}" alt="Router, back">
        ${PHOTO ? '' : NAME}
        ${SPOTS.map(s => `<button type="button" class="rtr-spot${s.round ? ' is-round' : ''}" data-spot="${s.id}" aria-label="${s.label}"
          style="left:${pc(s.x - s.w / 2, W)};top:${pc(s.y - s.h / 2, H)};width:${pc(s.w, W)};height:${pc(s.h, H)}"></button>`).join('')}
      </div>
      ${PHOTO ? '' : '<i class="rtr-top"></i>'}
    </div></div>
    <div class="rtr-rows">
      ${SPOTS.map(s => `<button type="button" class="rtr-row${s.round ? '' : ' is-port'}" data-spot="${s.id}"><b>${s.label}</b><span class="rtr-row-sub">--</span></button>`).join('')}
    </div>`;
  bodyEl.prepend(box);
  const icon = document.getElementById('topoNodeDetailIconBox');
  if (icon) icon.innerHTML = `<span class="rtr-front${PHOTO ? ' is-photo' : ''}"><img src="${ROUTER_IMG_FRONT}" alt="Router, front"><i class="rtr-led"></i></span>`;
  box.querySelectorAll('[data-spot]').forEach(el => {
    const mark = (on) => box.querySelectorAll(`[data-spot="${el.dataset.spot}"]`).forEach(x => x.classList.toggle('is-hot', on));
    el.addEventListener('click', e => openSpot(el.dataset.spot, node, e));
    ['mouseenter', 'focus'].forEach(ev => el.addEventListener(ev, () => mark(true)));
    ['mouseleave', 'blur'].forEach(ev => el.addEventListener(ev, () => mark(false)));
  });
  paint(box, node);
  const again = () => { if (box.isConnected) paint(box, node); };
  fetchHwGesturesConfig().then(again);
  apiFetch('/cgi-bin/poe?action=status').then(r => r.json())
    .then(d => { if (d && d.ok) { S._poePortState = d.enabled ? 'on' : 'off'; again(); } }).catch(() => {});
}
