# ruff: noqa: E501
"""Tài nguyên giao diện Web chế độ khách (Web Guest Mode) cho ZCL Teleport.

Đồng bộ 100% bảng màu, 6 bộ màu nhấn, bo góc và font tiêu đề Bricolage Grotesque
từ bản máy tính qua `web_design_tokens.py` (sinh tự động bằng `tools/web_design_sync.py`),
không phụ thuộc bất kỳ thư viện hay CDN bên ngoài nào.
"""

from __future__ import annotations

from teleport.net.web_design_tokens import (
    WEB_SURFACE_DARK,
    WEB_SURFACE_LIGHT,
    WEB_SVG_ICONS,
)

WEB_GUEST_LOGO_SVG = (
    b'<?xml version="1.0" encoding="UTF-8"?><svg id="Layer_1" xmlns="http://www.w3.org/2000/svg" v'
    b'iewBox="0 0 1024 1024"><defs><style>.cls-1{fill:#fdaab3;}.cls-2{fill:#f5ece0;}.cls-3{fill:#c'
    b"ea3f3;}.cls-4{fill:#feaab5;}.cls-5{fill:#f6efdf;}.cls-6{fill:#85edca;}</style></defs><path d"
    b'="M167.23,0h688.6s168.18,9.14,168.18,182.24v670.43s-9.99,171.33-182.58,171.33H163.82S0,1001.'
    b'94,0,844.16V168.78S3.92,19.43,167.23,0Z"/><path class="cls-2" d="M503.47,446.44s-76.6-123.57'
    b"-188.6-103.83l-52.6-54.13s-28.05-28.3-41.56,8.35c-.19.52-.38,1.06-.57,1.6-13.28,39.06-39.06,"
    b"140.26-39.06,140.26,0,0-9.4,18.3-14.68,41.11,0,0-3.83,16-4.85,42.81,0,0,1.43,80.83,55.55,124"
    b".06,0,0,20.04,20.09,46.72,33.87,0,0,22.77,12.26,50.51,14.47,0,0,32.28,4.28,39.3,1.4,0,0,46.3"
    b".57,87.57-38.15,0,0,38.89-34.89,40.26-38.64l16.96-20.3,16-21.15,48.6-68.04,44.94-55.83s60.47"
    b"-78.98,148.81-12.6c0,0,64.77,69.02,11.66,141.53,0,0-61.79,77.11-135.57,21.19,0,0-38.04-26.6-"
    b"67.06-71.4l-44.81,59.7,30.21,35.96,20.87,21.57s7.49,8.26,40,27.83c0,0,35.91,25.7,90.72,18.55"
    b",0,0,94.04-5.06,136.26-90.17,0,0,34.47-56.43,20.68-112.6,0,0-6.55-45.15-16.43-53.66l-39.23-1"
    b"42.89s-10.89-41.87-45.96-5.79l-49.36,50.38s-59.74-10.3-114.38,30.55l-25.62,19.96-21.83,22.64"
    b"-107.96,142.51-27.02,29.66s-45.11,55.02-117.96,26.77c0,0-66.47-33.06-58.3-102.02,0,0-.68-72."
    b'19,81.36-95.68,0,0,46.98-9.53,80.68,20.43,0,0,67.74,68.09,60.94,70.47l44.81-60.77Z"/><path c'
    b'lass="cls-4" d="M824.09,206.5s59.32,30.26,56.77,97.4c0,0-8.85,13.36-15.4-4.26,0,0-.17-49.36-'
    b'41.36-73.87,0,0-17.53-14.64-57.7-16.68,0,0-11.91-7.83,0-16.17,0,0,35.06-1.28,57.7,13.57Z"/><'
    b'path class="cls-5" d="M824.68,247.09s26.38,24.68,24.51,53.79c0,0-7.83,18.72-15.83-1.53,0,0-2'
    b'.21-55.15-60.09-55.83,0,0-13.62-3.4-4.26-13.96,0,0,21.11-10.38,55.66,17.53Z"/><path class="c'
    b'ls-1" d="M426.55,407.81s-75.23-71.49-172.94-6.47c0,0-114.38,85.19-26.55,212.6,0,0,2.04,4.85,'
    b"11.06,5.7,0,0,5.45-2.55-2.04-11.74s-70.47-100.51,9.02-180.94c0,0,79.49-88.94,174.47-10.3,0,0"
    b',5.53,2.98,10.3,1.45,0,0,2.04-8.68-3.32-10.3Z"/><ellipse class="cls-6" cx="451.62" cy="438.7'
    b'9" rx="12.98" ry="12.68"/><ellipse class="cls-6" cx="267.92" cy="641.85" rx="12.98" ry="12.6'
    b'8"/><path class="cls-3" d="M506.6,520.45s-63.83,92.94-96.51,111.32c0,0-53.28,40-106.38,20.26'
    b",0,0-13.28,4.77,0,12.26,0,0,66.89,16.68,113.53-23.83,0,0,67.06-60.26,97.36-111.32l15.96,14.0"
    b'2,7.79-54.96-50.55,22.47,18.81,9.79Z"/><polygon class="cls-2" points="841.94 435.28 845.21 4'
    b'42.37 841.94 443.63 841.94 435.28"/></svg>'
)

_ICO_MORE = WEB_SVG_ICONS["more_horizontal"]
_FONT_FACE_CSS = (
    '@font-face{font-family:"Bricolage Grotesque";src:url("/bricolage.ttf") format("truetype");'
    "font-weight:400 700;font-display:swap;}"
)

WEB_GUEST_HTML = (
    """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content">
<meta name="theme-color" id="themeColorMeta" content="__DARK_BG__">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="ZCL Teleport">
<link rel="icon" type="image/svg+xml" href="/logo.svg">
<link rel="apple-touch-icon" href="/icon-192.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="stylesheet" href="/theme.css">
<title>ZCL Teleport</title>
<style>
__FONT_FACE__
*{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent;}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;background:var(--surface);color:var(--text);line-height:1.45;min-height:100vh;}
:focus-visible{outline:2px solid var(--text);outline-offset:2px;}
.zcl-ico{width:18px;height:18px;display:block;flex-shrink:0;}
.brand-font,header h1,.hub-brand-bar span,.hub-pair-title{font-family:"Bricolage Grotesque",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}
.btn-action{background:var(--accent);color:var(--accent-text);border:var(--primary-border) solid var(--accent-strong);padding:8px 14px;border-radius:var(--radius-control);font-weight:600;font-size:0.9rem;cursor:pointer;text-decoration:none;white-space:nowrap;display:inline-flex;align-items:center;justify-content:center;gap:6px;transition:background-color 0.12s;}
.btn-action:hover:not(:disabled){background:var(--accent-hover);}
.btn-action:active:not(:disabled){background:var(--accent-pressed);}
.btn-action:disabled{opacity:0.55;cursor:default;}
.btn-select-secondary{background:var(--sidebar);color:var(--text);border:1px solid var(--border-strong);padding:8px 14px;border-radius:var(--radius-control);font-weight:600;font-size:0.9rem;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:6px;transition:background-color 0.12s;}
.btn-select-secondary:hover{background:var(--selected);}
.btn-mini{background:var(--raised);border:1px solid var(--border-strong);color:var(--text);padding:6px 11px;min-height:32px;border-radius:var(--radius-control);font-size:0.82rem;font-weight:600;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;gap:5px;transition:background-color 0.12s,border-color 0.12s,color 0.12s;}
.btn-mini:hover{background:var(--selected);}
.btn-danger{background:var(--danger-bg);border:1px solid var(--danger);color:var(--danger);}
.btn-danger:hover{background:var(--danger);color:var(--danger-bg);}
.badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:10px;font-size:0.76rem;font-weight:600;}
.badge-scope{background:var(--accent-subtle);color:var(--accent-text);border:1px solid var(--border);}
.awake-pill{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;font-size:0.74rem;font-weight:600;background:var(--accent-subtle);color:var(--accent-text);border:1px solid var(--border);white-space:nowrap;}
.awake-dot{width:7px;height:7px;border-radius:50%;background:var(--accent-strong);box-shadow:0 0 0 2px var(--accent-subtle);}
.file-details{display:flex;flex-direction:column;gap:3px;overflow:hidden;flex:1;min-width:0;}
.file-name{font-weight:600;font-size:0.92rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.file-meta{font-size:0.8rem;color:var(--muted);}
.progress-bar-bg{width:100%;height:4px;background:var(--track);border-radius:2px;overflow:hidden;margin-top:4px;}
.progress-bar-fill{height:100%;background:var(--accent-strong);width:0%;transition:width 0.15s linear;}
.file-thumb{width:48px;height:48px;border-radius:var(--radius-control);object-fit:cover;border:1px solid var(--border);flex-shrink:0;cursor:pointer;}
.file-actions{display:flex;align-items:center;gap:6px;flex-shrink:0;}
.empty-state{text-align:center;color:var(--muted);padding:32px 18px;font-size:0.94rem;display:flex;flex-direction:column;align-items:center;gap:12px;}
.btn-row{display:flex;gap:8px;flex-wrap:wrap;justify-content:center;}
.win-drop{position:fixed;inset:12px;z-index:99;background:rgba(20,20,22,0.58);border:2px dashed var(--accent-strong);border-radius:var(--radius-block);display:flex;align-items:center;justify-content:center;pointer-events:none;backdrop-filter:blur(2px);}
.win-drop-pill{background:var(--raised);color:var(--accent-text);border:2px solid var(--accent-strong);padding:14px 24px;border-radius:var(--radius-block);font-weight:700;font-size:1rem;}
.hidden{display:none!important;}
</style>
<link rel="stylesheet" href="/hub.css">
<script src="/hub.js" defer></script>
</head>
<body>
<div class="win-drop hidden" id="windowDropOverlay"><div class="win-drop-pill" id="winDropLabel"></div></div>
<input type="file" id="filePicker" multiple class="hidden" onchange="onHostFilesPicked(Array.from(this.files||[]));this.value=''">
<input type="file" id="folderPicker" webkitdirectory directory multiple class="hidden" onchange="onHostFilesPicked(Array.from(this.files||[]));this.value=''">
<input type="file" id="cameraInput" accept="image/*" capture="environment" class="hidden" onchange="onHostFilesPicked(Array.from(this.files||[]));this.value=''">
<div class="app-shell single-host" id="appShell">
<aside class="hub-sidebar" id="hubSidebar"></aside>
<div class="hub-backdrop hidden" id="hubBackdrop" onclick="window.ZclHub&&window.ZclHub.closeDrawer()"></div>
<main class="container">
<header>
<div class="brand">
<button type="button" class="hdr-icon-btn" id="drawerBtn" onclick="window.ZclHub&&window.ZclHub.toggleDrawer()" aria-label="Thiết bị"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg><span class="drawer-dot hidden" id="drawerUnreadDot"></span></button>
<img src="/logo.svg" alt="ZCL Teleport" class="brand-logo" id="hdrLogo" width="32" height="32">
<div class="hdr-avatar hidden" id="hdrAvatar"></div>
<div class="hdr-meta">
<h1><span id="hdrTitle">ZCL Teleport</span> <span class="badge badge-scope hidden" id="scopeBadge"></span></h1>
<div class="peer-row"><span id="peerInfo"></span></div>
</div>
</div>
<div class="hdr-actions">
<span class="awake-pill hidden" id="awakePill"><span class="awake-dot"></span><span id="awakePillLabel"></span></span>
<button type="button" class="hdr-icon-btn" id="hdrSearchBtn" onclick="window.ZclHub&&window.ZclHub.toggleSearch()" aria-label="Tìm kiếm" aria-pressed="false"></button>
<button type="button" class="hdr-icon-btn" id="hdrMediaBtn" onclick="window.ZclHub&&window.ZclHub.openSharedMedia()" aria-label="Phương tiện và tệp"></button>
<button type="button" class="hdr-icon-btn hidden" id="hdrUnpairBtn" onclick="window.ZclHub&&window.ZclHub.requestUnpair()"></button>
<div class="hdr-menu-wrap" id="hdrMenuWrap">
<button type="button" class="hdr-icon-btn hdr-more-btn" id="hdrMoreBtn" onclick="toggleHdrMenu(event)" aria-label="Tùy chọn" aria-haspopup="menu" aria-expanded="false">__ICO_MORE__</button>
<div class="hdr-menu-items" id="hdrMenuItems">
<button type="button" class="hdr-icon-btn" id="keepAwakeBtn" onclick="toggleKeepAwake()" aria-label="Giữ sáng màn hình"></button>
<button type="button" class="hdr-icon-btn" id="bgModeBtn" onclick="toggleBgMode()" aria-label="Chạy nền"></button>
<button type="button" class="hdr-icon-btn" id="themeBtn" onclick="toggleTheme()" aria-label="Giao diện"></button>
<button type="button" class="hdr-icon-btn" id="soundBtn" onclick="toggleSound()" aria-label="Âm thanh"></button>
<button type="button" class="hdr-text-btn" id="langBtn" onclick="toggleLang()">EN</button>
</div>
</div>
</div>
</header>
<section class="hub-peer-pane" id="peerSection"></section>
</main>
</div>
<script>
const $ = (id) => document.getElementById(id);
const enc = encodeURIComponent;
const LIGHT_BG = '__LIGHT_BG__';
const DARK_BG = '__DARK_BG__';
const urlParams = new URLSearchParams(window.location.search);
const token = urlParams.get('token') || '';
if (token && window.history && window.history.replaceState) {
  try { window.history.replaceState(null, '', window.location.pathname); } catch (_) {}
}
let currentLang = (() => { try { const s = localStorage.getItem('zcl_lang'); if (s === 'vi' || s === 'en') return s; } catch (_) {} return (navigator.language || '').toLowerCase().startsWith('vi') ? 'vi' : 'en'; })();
let lastFiles = [];
let lastTexts = [];
let serverUploads = [];
let seenFileIds = null;
let seenTextIds = null;
let hostUnread = 0;
let currentScope = 'both';
let currentOneShot = false;
let hostAutoAccept = true;
let sessionExpired = false;
let expiredReason = '';
let connLost = false;
let peerDeviceName = '';
let sessionId = '';
let hubEnabled = true;
let soundEnabled = true;
try { soundEnabled = localStorage.getItem('zcl_sound') !== '0'; } catch (_) {}
let resumableThreshold = 8 * 1024 * 1024;
let resumableChunkSize = 4 * 1024 * 1024;
let themeOverride = '';
try { themeOverride = localStorage.getItem('zcl_theme') || ''; } catch (_) {}
if (themeOverride === 'light' || themeOverride === 'dark') {
  document.documentElement.dataset.theme = themeOverride;
}
let audioCtx = null;
let activeEventSource = null;
let lastSseActivityAt = Date.now();

function isDarkNow() {
  const th = document.documentElement.dataset.theme;
  if (th === 'dark') return true;
  if (th === 'light') return false;
  return !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
}

function updateThemeMeta() {
  const m = $('themeColorMeta');
  if (m) m.setAttribute('content', isDarkNow() ? DARK_BG : LIGHT_BG);
}

function updateThemeBtn() {
  updateThemeMeta();
  const btn = $('themeBtn');
  if (!btn) return;
  const dk = isDarkNow();
  const lbl = currentLang === 'vi'
    ? (dk ? 'Giao diện sáng' : 'Giao diện tối')
    : (dk ? 'Light theme' : 'Dark theme');
  btn.title = lbl;
  btn.setAttribute('aria-label', lbl);
  const ico = dk
    ? '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"></path></svg>'
    : '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>';
  btn.innerHTML = ico + '<span class="hdr-menu-label">' + lbl + '</span>';
}

function toggleTheme() {
  const next = isDarkNow() ? 'light' : 'dark';
  themeOverride = next;
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('zcl_theme', next); } catch (_) {}
  updateThemeBtn();
  closeHdrMenu();
}

function toggleHdrMenu(ev) {
  if (ev) ev.stopPropagation();
  const w = $('hdrMenuWrap');
  const b = $('hdrMoreBtn');
  if (w) {
    const isOpen = w.classList.toggle('open');
    if (b) b.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
  }
}
function closeHdrMenu() {
  const w = $('hdrMenuWrap');
  const b = $('hdrMoreBtn');
  if (w) w.classList.remove('open');
  if (b) b.setAttribute('aria-expanded', 'false');
}
document.addEventListener('click', (e) => {
  const w = $('hdrMenuWrap');
  if (w && w.classList.contains('open') && !w.contains(e.target)) closeHdrMenu();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeHdrMenu();
});

if (window.matchMedia) {
  try { window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', updateThemeBtn); } catch (_) {}
}

const _sfxCooldowns = { done: 650, send: 500, err: 450, msg: 300 };
const _sfxLastAt = Object.create(null);

function unlockSfx() {
  if (!soundEnabled) return null;
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  if (!audioCtx) { try { audioCtx = new AC(); } catch (_) { return null; } }
  if (audioCtx.state === 'suspended') { audioCtx.resume().catch(() => {}); }
  return audioCtx;
}

function _scheduleSfx(ctx, kind) {
  const recipes = {
    done: [[659.25, 0.14, 0.08], [987.77, 0.20, 0.095]],
    send: [[783.99, 0.09, 0.065], [1174.66, 0.13, 0.075]],
    err: [[293.66, 0.10, 0.085], [220.00, 0.12, 0.08]],
    msg: [[880.00, 0.085, 0.065]],
  };
  const notes = recipes[kind] || recipes.msg;
  const filter = ctx.createBiquadFilter();
  filter.type = 'lowpass';
  filter.frequency.setValueAtTime(2600, ctx.currentTime);
  filter.connect(ctx.destination);
  let at = ctx.currentTime;
  for (const [freq, dur, amp] of notes) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(freq, at);
    gain.gain.setValueAtTime(0.0008, at);
    gain.gain.linearRampToValueAtTime(amp, at + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.0008, at + dur);
    osc.connect(gain);
    gain.connect(filter);
    osc.start(at);
    osc.stop(at + dur + 0.015);
    at += dur * 0.65;
  }
}

function playSfx(kind) {
  if (!soundEnabled) return;
  const key = kind || 'msg';
  const now = Date.now();
  const minGap = _sfxCooldowns[key] || 300;
  if (_sfxLastAt[key] && (now - _sfxLastAt[key]) < minGap) return;
  const ctx = unlockSfx();
  if (!ctx) return;
  _sfxLastAt[key] = now;
  if (ctx.state === 'running') {
    _scheduleSfx(ctx, key);
  } else if (ctx.state === 'suspended') {
    ctx.resume().then(() => {
      if (soundEnabled && ctx.state === 'running') _scheduleSfx(ctx, key);
    }).catch(() => {});
  }
}

function _maybeResumeSfx() {
  if (!soundEnabled) return;
  if (audioCtx && audioCtx.state === 'running') return;
  unlockSfx();
}

function updateSoundBtn() {
  const btn = $('soundBtn');
  if (!btn) return;
  const lbl = currentLang === 'vi' ? (soundEnabled ? 'Tắt âm báo' : 'Bật âm báo') : (soundEnabled ? 'Mute sound' : 'Unmute sound');
  btn.title = lbl;
  btn.setAttribute('aria-label', lbl);
  btn.style.opacity = soundEnabled ? '1' : '0.55';
  const ico = soundEnabled
    ? '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon><path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path></svg>'
    : '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon><line x1="23" y1="9" x2="17" y2="15"></line><line x1="17" y1="9" x2="23" y2="15"></line></svg>';
  btn.innerHTML = ico + '<span class="hdr-menu-label">' + lbl + '</span>';
}

function toggleSound() {
  soundEnabled = !soundEnabled;
  try { localStorage.setItem('zcl_sound', soundEnabled ? '1' : '0'); } catch (_) {}
  if (soundEnabled) unlockSfx();
  updateSoundBtn();
  closeHdrMenu();
}

document.addEventListener('pointerdown', _maybeResumeSfx, { passive: true });
document.addEventListener('keydown', _maybeResumeSfx, { passive: true });

const I18N = {
  vi: {
    peer: 'Trực tuyến',
    offline: 'Đã ngắt kết nối',
    devicesBtn: 'Danh sách máy',
    moreBtn: 'Tùy chọn',
    closeBtn: 'Đóng',
    winDrop: 'Thả file hoặc thư mục để gửi ngay',
    folderTag: 'Thư mục',
    uploading: 'Đang gửi {percent}% ({speed})',
    uploadingEta: 'Đang gửi {percent}% ({speed} · còn {eta})',
    paused: 'Đã tạm dừng ({percent}%)',
    pauseBtn: 'Tạm dừng',
    resumeBtn: 'Tiếp tục',
    reconnecting: 'Đang nối lại...',
    keepAwakeOn: 'Giữ sáng khi tải: Bật',
    keepAwakeOff: 'Giữ sáng khi tải: Tắt',
    keepAwakeActive: 'Đang giữ sáng',
    bgModeOn: 'Hỗ trợ chạy nền: Bật',
    bgModeOff: 'Hỗ trợ chạy nền: Tắt',
    leaveWarn: 'Đang có tệp truyền dở. Đóng trang lúc này sẽ dừng việc gửi.',
    waitingApproval: 'Đang chờ máy kia chấp nhận...',
    completed: 'Đã gửi',
    canceled: 'Đã hủy',
    cancelBtn: 'Hủy',
    retryBtn: 'Thử lại',
    failed: 'Chưa gửi được: {err}',
    waiting: 'Đang chờ...',
    netErr: 'Mất kết nối mạng',
    connLost: 'Mất kết nối tới máy chia sẻ. Đang thử nối lại...',
    scopeReceiveOnly: 'Chỉ gửi lên',
    scopeSendOnly: 'Chỉ tải về',
    scopeDropOnly: 'Phòng thu tệp',
    oneShotBadge: 'Chỉ dùng 1 lượt',
    expiredOneShot: 'Phiên chỉ dùng 1 lượt đã hoàn tất và đóng.',
    expiredClosed: 'Máy chia sẻ đã dừng phiên này.',
    expiredTimeout: 'Phiên đã tự đóng do hết thời gian chờ.',
    sendErr: 'Không gửi được tin nhắn. Hãy thử lại.',
  },
  en: {
    peer: 'Online',
    offline: 'Disconnected',
    devicesBtn: 'Devices',
    moreBtn: 'Options',
    closeBtn: 'Close',
    winDrop: 'Drop files or folders to send now',
    folderTag: 'Folder',
    uploading: 'Sending {percent}% ({speed})',
    uploadingEta: 'Sending {percent}% ({speed} · {eta} left)',
    paused: 'Paused ({percent}%)',
    pauseBtn: 'Pause',
    resumeBtn: 'Resume',
    reconnecting: 'Reconnecting...',
    keepAwakeOn: 'Keep screen awake: On',
    keepAwakeOff: 'Keep screen awake: Off',
    keepAwakeActive: 'Screen awake',
    bgModeOn: 'Background keep-alive: On',
    bgModeOff: 'Background keep-alive: Off',
    leaveWarn: 'Files are still transferring. Closing now will interrupt them.',
    waitingApproval: 'Waiting for host to accept...',
    completed: 'Sent',
    canceled: 'Canceled',
    cancelBtn: 'Cancel',
    retryBtn: 'Retry',
    failed: 'Failed: {err}',
    waiting: 'Waiting...',
    netErr: 'Network connection lost',
    connLost: 'Connection to host lost. Reconnecting...',
    scopeReceiveOnly: 'Upload only',
    scopeSendOnly: 'Download only',
    scopeDropOnly: 'Drop-only room',
    oneShotBadge: 'One-time session',
    expiredOneShot: 'This one-time session has finished and closed.',
    expiredClosed: 'The host has ended this session.',
    expiredTimeout: 'This session expired due to inactivity.',
    sendErr: 'Could not send message. Please try again.',
  }
};

function toggleLang() {
  currentLang = currentLang === 'vi' ? 'en' : 'vi';
  try { localStorage.setItem('zcl_lang', currentLang); } catch (_) {}
  updateTexts();
  closeHdrMenu();
  if (window.ZclHub && window.ZclHub.onLangChange) window.ZclHub.onLangChange(currentLang);
}

function updateTexts() {
  const t = I18N[currentLang];
  document.documentElement.lang = currentLang;
  const lb = $('langBtn');
  if (lb) lb.innerText = currentLang === 'vi' ? 'English' : 'Tiếng Việt';
  const db = $('drawerBtn');
  if (db) { db.title = t.devicesBtn; db.setAttribute('aria-label', t.devicesBtn); }
  const mb = $('hdrMoreBtn');
  if (mb) { mb.title = t.moreBtn; mb.setAttribute('aria-label', t.moreBtn); }
  const wd = $('winDropLabel');
  if (wd) wd.innerText = t.winDrop;
  updateScopeBadge();
  refreshUploadTexts();
  updateSoundBtn();
  if (window.ZclHub && window.ZclHub.updateBgButtons) window.ZclHub.updateBgButtons();
  updateThemeBtn();
  syncDocTitleAndMedia();
  hubNotify();
}

function toggleKeepAwake() { if (window.ZclHub && window.ZclHub.toggleKeepAwake) window.ZclHub.toggleKeepAwake(); closeHdrMenu(); }
function toggleBgMode() { if (window.ZclHub && window.ZclHub.toggleBgMode) window.ZclHub.toggleBgMode(); closeHdrMenu(); }
function syncKeepAwake() { if (window.ZclHub && window.ZclHub.syncKeepAwake) window.ZclHub.syncKeepAwake(); }
function primeKeepAwake() { if (window.ZclHub && window.ZclHub.primeKeepAwake) window.ZclHub.primeKeepAwake(); }

function syncFilesAndUnread(files) {
  const incoming = files || [];
  if (seenFileIds === null) {
    seenFileIds = new Set(incoming.map((f) => f.id));
  } else {
    let added = 0;
    for (const f of incoming) {
      if (!seenFileIds.has(f.id)) { seenFileIds.add(f.id); added += 1; }
    }
    if (added > 0) {
      playSfx('msg');
      if (window.ZclHub && window.ZclHub.isPeerSelected && window.ZclHub.isPeerSelected()) {
        hostUnread += added;
      }
    }
  }
  lastFiles = incoming;
  hubNotify();
}

function syncTextsAndUnread(items, { countUnread = true } = {}) {
  const incoming = items || [];
  if (seenTextIds === null) {
    seenTextIds = new Set(incoming.map((m) => m.id));
  } else {
    let added = 0;
    for (const m of incoming) {
      if (!seenTextIds.has(m.id)) {
        seenTextIds.add(m.id);
        if (countUnread && m.sender === 'host') added += 1;
      }
    }
    if (added > 0) {
      playSfx('msg');
      if (window.ZclHub && window.ZclHub.isPeerSelected && window.ZclHub.isPeerSelected()) {
        hostUnread += added;
      }
    }
  }
  lastTexts = incoming;
  hubNotify();
}

function updateScopeBadge() {
  const t = I18N[currentLang];
  const badge = $('scopeBadge');
  if (!badge) return;
  const labels = [];
  if (currentScope === 'receive_only') labels.push(t.scopeReceiveOnly);
  else if (currentScope === 'send_only') labels.push(t.scopeSendOnly);
  else if (currentScope === 'drop_only') labels.push(t.scopeDropOnly);
  if (currentOneShot) labels.push(t.oneShotBadge);
  if (labels.length > 0) {
    badge.innerText = labels.join(' · ');
    badge.classList.remove('hidden');
  } else { badge.classList.add('hidden'); }
}

function applyScope(scope, oneShot) {
  currentScope = scope || 'both';
  currentOneShot = !!oneShot;
  updateScopeBadge();
  hubNotify();
}

function applyHostAppearance(themeVal, accentVal) {
  if (accentVal) document.documentElement.dataset.accent = accentVal;
  if (!themeOverride) {
    if (themeVal === 'light' || themeVal === 'dark') {
      document.documentElement.dataset.theme = themeVal;
    } else {
      delete document.documentElement.dataset.theme;
    }
  }
  updateThemeBtn();
}

function hubNotify() { if (window.ZclHub && window.ZclHub.onHostUpdate) window.ZclHub.onHostUpdate(); }

function markExpired(reason) {
  sessionExpired = true;
  expiredReason = reason || expiredReason || 'one_shot';
  connLost = false;
  hubNotify();
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(sizes.length - 1, Math.floor(Math.log(bytes) / Math.log(k)));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

async function fetchInfo() {
  try {
    const resp = await fetch('/api/info?token=' + enc(token));
    if (resp.status === 410) { markExpired('one_shot'); return; }
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.session_id) sessionId = String(data.session_id);
    if (typeof data.hub_enabled === 'boolean') hubEnabled = data.hub_enabled;
    if (data.device_name) peerDeviceName = data.device_name;
    if (typeof data.auto_accept === 'boolean') hostAutoAccept = data.auto_accept;
    if (typeof data.resumable_threshold === 'number' && data.resumable_threshold > 0) resumableThreshold = data.resumable_threshold;
    if (typeof data.resumable_chunk_size === 'number' && data.resumable_chunk_size > 0) resumableChunkSize = data.resumable_chunk_size;
    applyHostAppearance(data.theme, data.accent);
    applyScope(data.scope, data.one_shot);
    syncFilesAndUnread(data.files || []);
    if (Array.isArray(data.texts)) syncTextsAndUnread(data.texts);
    if (Array.isArray(data.uploads)) serverUploads = data.uploads;
    window._zclLastInfo = data;
    if (window.ZclHub && window.ZclHub.initFromInfo) window.ZclHub.initFromInfo(data);
  } catch (_) {}
}

function appendLinkSafeText(parent, text) {
  const re = /https?:\\/\\/[^\\s<>"']+/g;
  let last = 0;
  let m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parent.appendChild(document.createTextNode(text.slice(last, m.index)));
    const a = document.createElement('a');
    a.href = m[0];
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    a.textContent = m[0];
    parent.appendChild(a);
    last = m.index + m[0].length;
  }
  if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
}

async function sendTextValue(val) {
  const clean = (val || '').trim();
  if (!clean || sessionExpired) return { ok: false, error: '' };
  try {
    const resp = await fetch('/api/text?token=' + enc(token), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: clean })
    });
    if (resp.status === 410) { markExpired('one_shot'); return { ok: false, error: I18N[currentLang].expiredOneShot }; }
    if (resp.ok) {
      const data = await resp.json();
      if (data.item && !lastTexts.some((x) => x.id === data.item.id)) {
        syncTextsAndUnread([...lastTexts, data.item], { countUnread: false });
      }
      return { ok: true };
    }
    let msg = I18N[currentLang].sendErr;
    try { const d = await resp.json(); if (d && d.error) msg = d.error; } catch (_) {}
    return { ok: false, error: msg };
  } catch (_) {
    return { ok: false, error: I18N[currentLang].netErr };
  }
}

const UPLOAD_CONCURRENCY = 4;
const uploadQueue = [];
let uploadSeq = 0, batchSeq = 0, activeUploads = 0;
let _progRaf = 0, _lastProgFlush = 0;

function formatEta(sec) {
  if (!isFinite(sec) || sec <= 0) return '';
  const s = Math.ceil(sec);
  if (s < 60) return s + 's';
  const m = Math.floor(s / 60), rs = s % 60;
  if (m < 60) return m + 'm ' + (rs < 10 ? '0' : '') + rs + 's';
  const h = Math.floor(m / 60), rm = m % 60;
  return h + 'h ' + rm + 'm';
}

function hasActiveTransfers() {
  const hostBusy = uploadQueue.some((e) => e.status === 'queued' || e.status === 'uploading' || e.status === 'waiting_approval');
  const relayBusy = !!(window.ZclHub && window.ZclHub.getActiveRelayCount && window.ZclHub.getActiveRelayCount() > 0);
  return hostBusy || relayBusy;
}

function getTransferSummary() {
  let activeCount = 0, pausedCount = 0, doneCount = 0, errCount = 0;
  let totalBytes = 0, loadedBytes = 0, speedBps = 0;
  for (const e of uploadQueue) {
    if (e.status === 'canceled') continue;
    if (e.status === 'queued' || e.status === 'uploading' || e.status === 'waiting_approval') {
      activeCount++;
      totalBytes += e.total || 0;
      loadedBytes += Math.min(e.total || 0, e.loaded || 0);
      if (e.status === 'uploading' && e._emaBps > 0) speedBps += e._emaBps;
    } else if (e.status === 'paused') {
      pausedCount++;
      totalBytes += e.total || 0;
      loadedBytes += Math.min(e.total || 0, e.loaded || 0);
    } else if (e.status === 'done') {
      doneCount++;
    } else if (e.status === 'error') {
      errCount++;
    }
  }
  const pct = totalBytes > 0 ? Math.min(100, Math.round((loadedBytes / totalBytes) * 100)) : 0;
  const remainBytes = Math.max(0, totalBytes - loadedBytes);
  const etaSec = speedBps > 1024 ? (remainBytes / speedBps) : 0;
  return {
    activeCount,
    pausedCount,
    doneCount,
    errCount,
    totalBytes,
    loadedBytes,
    pct,
    speedBps,
    speedText: speedBps > 0 ? (formatBytes(speedBps) + '/s') : '',
    etaText: formatEta(etaSec),
    keepAwakeActive: !!(window.ZclHub && window.ZclHub.isKeepAwakeActive && window.ZclHub.isKeepAwakeActive()),
  };
}

function syncDocTitleAndMedia() {
  const base = currentLang === 'vi' ? 'ZCL Teleport - Chuyển file nội bộ' : 'ZCL Teleport - Local File Transfer';
  const sum = getTransferSummary();
  if (sum.activeCount > 0) {
    document.title = sum.pct + '% · ' + (currentLang === 'vi' ? 'Đang gửi' : 'Sending') + ' · ZCL Teleport';
  } else if (document.hidden && hostUnread > 0) {
    document.title = '(' + hostUnread + ') ' + base;
  } else {
    document.title = base;
  }
  if (window.ZclHub && window.ZclHub.updateMediaSession) window.ZclHub.updateMediaSession();
}

function scheduleProgressNotify() {
  const now = Date.now();
  if (_progRaf) return;
  const delay = Math.max(0, 120 - (now - _lastProgFlush));
  const flush = () => {
    _progRaf = 0;
    _lastProgFlush = Date.now();
    syncDocTitleAndMedia();
    if (window.ZclHub && window.ZclHub.onUploadProgressTick) window.ZclHub.onUploadProgressTick();
    else hubNotify();
  };
  if (delay === 0) _progRaf = requestAnimationFrame(flush);
  else _progRaf = setTimeout(() => { _progRaf = requestAnimationFrame(flush); }, delay);
}

function updateEntrySpeed(entry, loaded) {
  const now = Date.now();
  entry.loaded = Math.min(entry.total || loaded, loaded);
  if (!entry._lastSpdT) {
    entry._lastSpdT = now;
    entry._lastSpdBytes = entry.loaded;
    return;
  }
  const dt = (now - entry._lastSpdT) / 1000;
  if (dt >= 0.25) {
    const inst = Math.max(0, (entry.loaded - entry._lastSpdBytes) / dt);
    entry._emaBps = entry._emaBps > 0 ? (entry._emaBps * 0.75 + inst * 0.25) : inst;
    entry._lastSpdT = now;
    entry._lastSpdBytes = entry.loaded;
    entry.speed = entry._emaBps > 0 ? (formatBytes(entry._emaBps) + '/s') : '';
    const rem = Math.max(0, (entry.total || 0) - entry.loaded);
    entry.eta = entry._emaBps > 1024 ? formatEta(rem / entry._emaBps) : '';
  }
}

async function readEntryBlob(entry) {
  if (entry._blob) return entry._blob;
  return entry.file;
}

function buildEntryMeta(entry) {
  const t = I18N[currentLang];
  const sz = formatBytes(entry.total);
  if (entry.status === 'queued') return sz + ' · ' + t.waiting;
  if (entry.status === 'waiting_approval') return sz + ' · ' + t.waitingApproval;
  if (entry.status === 'paused') {
    const pct = entry.total > 0 ? Math.min(100, Math.round((entry.loaded / entry.total) * 100)) : 0;
    return sz + ' · ' + t.paused.replace('{percent}', String(pct));
  }
  if (entry.status === 'uploading') {
    const pct = entry.total > 0 ? Math.min(100, Math.round((entry.loaded / entry.total) * 100)) : 0;
    if (entry.eta) {
      return sz + ' · ' + t.uploadingEta.replace('{percent}', String(pct)).replace('{speed}', entry.speed || '...').replace('{eta}', entry.eta);
    }
    return sz + ' · ' + t.uploading.replace('{percent}', String(pct)).replace('{speed}', entry.speed || '...');
  }
  if (entry.status === 'done') return sz;
  if (entry.status === 'canceled') return sz + ' · ' + t.canceled;
  return sz + ' · ' + t.failed.replace('{err}', entry.lastErr || t.netErr);
}

function createUploadEntry(file, batchId) {
  const relPath = file._relPath || file.webkitRelativePath || '';
  const sz = file.size || 0;
  const entry = {
    uid: ++uploadSeq, batchId: batchId || '', file, relPath, status: 'queued',
    loaded: 0, total: sz, speed: '', eta: '', metaText: '', xhr: null,
    lastErr: '', _blob: null, _blobPromise: null, _autoRetried: false,
    _emaBps: 0, _lastSpdT: 0, _lastSpdBytes: 0,
    resumable: sz > resumableThreshold,
    uploadId: '', offset: 0, chunkSize: resumableChunkSize,
  };
  entry.metaText = buildEntryMeta(entry);
  return entry;
}

function updateEntryState(entry, progressOnly) {
  entry.metaText = buildEntryMeta(entry);
  if (progressOnly) {
    scheduleProgressNotify();
    return;
  }
  syncKeepAwake();
  syncDocTitleAndMedia();
  hubNotify();
}

function refreshUploadTexts() {
  uploadQueue.forEach((e) => { e.metaText = buildEntryMeta(e); });
}

function cancelRemoteUpload(uploadId) {
  if (!uploadId) return;
  fetch('/api/upload/cancel?id=' + enc(uploadId) + '&token=' + enc(token), { method: 'POST' }).catch(() => {});
}

function pauseUploadEntry(entry) {
  if (!entry) return;
  if (entry.status === 'uploading' || entry.status === 'queued') {
    entry.status = 'paused';
    entry._emaBps = 0; entry._lastSpdT = 0; entry.speed = ''; entry.eta = '';
    if (entry._abortCtrl) {
      try { entry._abortCtrl.abort(); } catch (_) {}
      entry._abortCtrl = null;
    }
    if (entry.xhr) {
      try { entry.xhr.abort(); } catch (_) {}
      entry.xhr = null;
    }
    updateEntryState(entry, false);
  }
}

function resumeUploadEntry(entry) {
  if (!entry) return;
  if (entry.status === 'paused' || entry.status === 'error') {
    entry._autoRetried = false;
    entry.status = 'queued';
    entry.lastErr = '';
    entry._emaBps = 0; entry._lastSpdT = 0;
    if (!entry.resumable) entry.loaded = 0;
    updateEntryState(entry, false);
    primeKeepAwake();
    processUploadQueue();
  }
}

function cancelUploadEntry(entry) {
  if (!entry) return;
  const oldId = entry.uploadId;
  entry.uploadId = '';
  if (entry.status === 'uploading' || entry.status === 'waiting_approval') {
    entry.status = 'canceled';
    if (entry._abortCtrl) {
      try { entry._abortCtrl.abort(); } catch (_) {}
      entry._abortCtrl = null;
    }
    if (entry.xhr) {
      try { entry.xhr.abort(); } catch (_) {}
      entry.xhr = null;
    }
    if (oldId) cancelRemoteUpload(oldId);
    updateEntryState(entry, false);
  } else if (entry.status === 'queued' || entry.status === 'paused') {
    entry.status = 'canceled';
    if (oldId) cancelRemoteUpload(oldId);
    updateEntryState(entry, false);
  }
}

function retryUploadEntry(entry) {
  entry._autoRetried = false;
  entry.status = 'queued';
  if (!entry.resumable || !entry.uploadId) {
    entry.loaded = 0;
    entry.offset = 0;
  }
  entry.speed = ''; entry.eta = ''; entry.lastErr = '';
  entry._emaBps = 0; entry._lastSpdT = 0;
  updateEntryState(entry, false);
  primeKeepAwake();
  processUploadQueue();
}

function pauseAllUploads() {
  uploadQueue.forEach((e) => { if (e.status === 'uploading' || e.status === 'queued') pauseUploadEntry(e); });
}
function resumeAllUploads() {
  uploadQueue.forEach((e) => { if (e.status === 'paused') resumeUploadEntry(e); });
}
function cancelAllUploads() {
  uploadQueue.forEach((e) => {
    if (e.status === 'queued' || e.status === 'uploading' || e.status === 'waiting_approval' || e.status === 'paused') cancelUploadEntry(e);
  });
}
function retryAllFailedUploads() {
  uploadQueue.forEach((e) => { if (e.status === 'error' || e.status === 'canceled') retryUploadEntry(e); });
}

function onHostFilesPicked(files) {
  const list = Array.from(files || []);
  if (list.length === 0 || sessionExpired || currentScope === 'send_only') return;
  if (window.ZclHub && window.ZclHub.stageHostFiles) {
    window.ZclHub.stageHostFiles(list);
    return;
  }
  handleFilesSelected(list);
}

function handleFilesSelected(files) {
  const list = Array.from(files || []);
  if (list.length === 0 || sessionExpired || currentScope === 'send_only') return;
  const batchId = list.length >= 2 ? ('b-' + (++batchSeq)) : '';
  for (let i = 0; i < list.length; i++) {
    const entry = createUploadEntry(list[i], batchId);
    uploadQueue.push(entry);
  }
  primeKeepAwake();
  hubNotify();
  processUploadQueue();
}

async function readEntryFiles(entry, prefix) {
  if (entry.isFile) {
    return new Promise((resolve) => {
      entry.file((file) => {
        file._relPath = prefix ? (prefix + '/' + file.name) : file.name;
        resolve([file]);
      }, () => resolve([]));
    });
  }
  if (entry.isDirectory) {
    const reader = entry.createReader();
    const nextPrefix = prefix ? (prefix + '/' + entry.name) : entry.name;
    const collected = [];
    while (true) {
      const batch = await new Promise((resolve) => reader.readEntries(resolve, () => resolve([])));
      if (!batch || batch.length === 0) break;
      for (const child of batch) {
        const sub = await readEntryFiles(child, nextPrefix);
        collected.push(...sub);
      }
    }
    return collected;
  }
  return [];
}

async function handleDroppedDataTransfer(dt) {
  if (!dt || sessionExpired) return;
  if (window.ZclHub && window.ZclHub.isPeerSelected && window.ZclHub.isPeerSelected()) {
    if (dt.files && dt.files.length > 0) {
      if (window.ZclHub.stagePeerFiles) window.ZclHub.stagePeerFiles(dt.files);
      else window.ZclHub.sendFiles(dt.files);
    }
    return;
  }
  if (currentScope === 'send_only') return;
  const items = dt.items;
  if (items && items.length > 0 && items[0].webkitGetAsEntry) {
    const droppedFiles = [], entries = [];
    for (let i = 0; i < items.length; i++) {
      const entry = items[i].webkitGetAsEntry();
      if (entry) entries.push(entry);
    }
    for (const entry of entries) droppedFiles.push(...(await readEntryFiles(entry, '')));
    if (droppedFiles.length > 0) { onHostFilesPicked(droppedFiles); return; }
  }
  if (dt.files && dt.files.length > 0) onHostFilesPicked(dt.files);
}

const winOverlay = $('windowDropOverlay');
window.addEventListener('dragover', (e) => {
  const peerSel = !!(window.ZclHub && window.ZclHub.isPeerSelected && window.ZclHub.isPeerSelected());
  const canPeer = !(window.ZclHub && window.ZclHub.canSendFiles && !window.ZclHub.canSendFiles());
  if (sessionExpired || (!peerSel && currentScope === 'send_only') || (peerSel && !canPeer)) return;
  if (e.dataTransfer && e.dataTransfer.types && e.dataTransfer.types.includes('Files')) {
    e.preventDefault();
    winOverlay.classList.remove('hidden');
  }
});
window.addEventListener('dragleave', (e) => {
  if (e.target === document.documentElement || e.clientX <= 0 || e.clientY <= 0) winOverlay.classList.add('hidden');
});
window.addEventListener('drop', async (e) => {
  winOverlay.classList.add('hidden');
  if (!e.dataTransfer || !e.dataTransfer.files || e.dataTransfer.files.length === 0) return;
  e.preventDefault();
  await handleDroppedDataTransfer(e.dataTransfer);
});

function pasteFilename(file) {
  if (file.name && file.name !== 'image.png' && file.name !== 'blob') return file;
  const d = new Date(), pad = (n) => String(n).padStart(2, '0');
  const stamp = d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '-' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds());
  const ext = (file.type && file.type.includes('/')) ? file.type.split('/')[1].replace(/[^a-z0-9]/gi, '') : 'png';
  return new File([file], 'clipboard-' + stamp + '.' + (ext || 'png'), { type: file.type || 'image/png' });
}

document.addEventListener('paste', (e) => {
  const peerSel = !!(window.ZclHub && window.ZclHub.isPeerSelected && window.ZclHub.isPeerSelected());
  if (sessionExpired || (!peerSel && currentScope === 'send_only')) return;
  const cd = e.clipboardData;
  if (!cd) return;
  const files = [];
  if (cd.items) {
    for (let i = 0; i < cd.items.length; i++) {
      if (cd.items[i].kind === 'file') {
        const f = cd.items[i].getAsFile();
        if (f) files.push(pasteFilename(f));
      }
    }
  }
  if (files.length === 0 && cd.files && cd.files.length > 0) {
    for (let i = 0; i < cd.files.length; i++) files.push(pasteFilename(cd.files[i]));
  }
  if (files.length === 0) return;
  e.preventDefault();
  if (peerSel) {
    if (!window.ZclHub.canSendFiles || window.ZclHub.canSendFiles()) {
      if (window.ZclHub.stagePeerFiles) window.ZclHub.stagePeerFiles(files);
      else window.ZclHub.sendFiles(files);
    }
    return;
  }
  onHostFilesPicked(files);
});

function processUploadQueue() {
  while (activeUploads < UPLOAD_CONCURRENCY) {
    const next = uploadQueue.find((e) => e.status === 'queued');
    if (!next) break;
    activeUploads++;
    uploadFile(next).finally(() => { activeUploads--; processUploadQueue(); });
  }
}

function parseServerError(xhr) {
  try {
    const data = JSON.parse(xhr.responseText || '');
    if (data && data.error) return String(data.error);
  } catch (_) {}
  if (xhr.status === 410) return I18N[currentLang].expiredOneShot;
  if (xhr.status === 403) return currentLang === 'vi' ? 'Không được phép gửi file' : 'Upload not allowed';
  return I18N[currentLang].netErr;
}

function notifyTransferDone() {
  if (!document.hidden || !('Notification' in window) || Notification.permission !== 'granted') return;
  try {
    new Notification('ZCL Teleport', {
      body: currentLang === 'vi' ? 'Đã gửi xong toàn bộ tệp.' : 'All file transfers completed.',
      icon: '/icon-192.png',
    });
  } catch (_) {}
}

async function uploadFile(entry) {
  if (entry.status === 'canceled' || entry.status === 'paused') return;
  syncKeepAwake();
  if (entry.resumable && window.ZclHub && window.ZclHub.uploadFileResumable) {
    return window.ZclHub.uploadFileResumable(entry);
  }
  entry.status = hostAutoAccept ? 'uploading' : 'waiting_approval';
  updateEntryState(entry, false);
  const payload = await (entry._blobPromise || readEntryBlob(entry));
  if (entry.status === 'canceled' || entry.status === 'paused') return;
  return new Promise((resolve) => {
    const sendAttempt = () => {
      if (entry.status === 'canceled' || entry.status === 'paused') { resolve(); return; }
      const file = entry.file, relPath = entry.relPath, xhr = new XMLHttpRequest();
      entry.xhr = xhr;
      xhr.upload.onprogress = function(e) {
        if (e.lengthComputable && (entry.status === 'uploading' || entry.status === 'waiting_approval')) {
          updateEntrySpeed(entry, e.loaded);
          if (hostAutoAccept || e.loaded < e.total) {
            entry.status = hostAutoAccept ? 'uploading' : 'waiting_approval';
          }
          updateEntryState(entry, true);
        }
      };
      xhr.onload = function() {
        entry.xhr = null;
        if (xhr.status >= 200 && xhr.status < 300) {
          entry.loaded = entry.total; entry.status = 'done'; entry.eta = '';
          entry._blob = null; entry._blobPromise = null;
          try { const r = JSON.parse(xhr.responseText || ''); if (r && r.upload_id) entry.serverId = r.upload_id; } catch (_) {}
          if (!uploadQueue.some((e) => e.status === 'queued' || e.status === 'uploading' || e.status === 'waiting_approval')) {
            playSfx('done');
            notifyTransferDone();
          }
        } else {
          if (xhr.status === 410) markExpired('one_shot');
          entry.status = 'error'; entry.lastErr = parseServerError(xhr); playSfx('err');
        }
        updateEntryState(entry, false); resolve();
      };
      xhr.onerror = function() {
        entry.xhr = null;
        if (entry.status !== 'canceled' && entry.status !== 'paused' && !entry._autoRetried) {
          entry._autoRetried = true; entry.loaded = 0; setTimeout(sendAttempt, 350); return;
        }
        if (entry.status !== 'canceled' && entry.status !== 'paused') { entry.status = 'error'; entry.lastErr = I18N[currentLang].netErr; playSfx('err'); }
        updateEntryState(entry, false); resolve();
      };
      xhr.onabort = function() {
        entry.xhr = null;
        if (entry.status !== 'paused') entry.status = 'canceled';
        updateEntryState(entry, false); resolve();
      };
      let targetUrl = '/api/upload?name=' + enc(file.name) + '&token=' + enc(token);
      if (relPath && relPath.includes('/')) targetUrl += '&rel_path=' + enc(relPath);
      if (entry.batchId) targetUrl += '&batch_id=' + enc(entry.batchId);
      xhr.open('POST', targetUrl, true);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.send(payload);
    };
    sendAttempt();
  });
}

function reconnectEvents() {
  if (sessionExpired) return;
  if (activeEventSource) {
    try { activeEventSource.close(); } catch (_) {}
    activeEventSource = null;
  }
  connectEvents();
  fetchInfo();
}

function connectEvents() {
  if (!window.EventSource) return;
  if (activeEventSource) {
    try { activeEventSource.close(); } catch (_) {}
  }
  const es = new EventSource('/api/events?token=' + enc(token));
  activeEventSource = es;
  lastSseActivityAt = Date.now();
  es.onopen = () => {
    lastSseActivityAt = Date.now();
    if (connLost && !sessionExpired) { connLost = false; hubNotify(); fetchInfo(); }
  };
  es.onerror = () => {
    if (!sessionExpired && !connLost) { connLost = true; hubNotify(); }
  };
  const touchSse = () => { lastSseActivityAt = Date.now(); };
  const onInit = (ev) => {
    touchSse();
    try {
      const payload = JSON.parse(ev.data);
      connLost = false;
      if (payload.session_id) sessionId = String(payload.session_id);
      if (typeof payload.hub_enabled === 'boolean') hubEnabled = payload.hub_enabled;
      if (typeof payload.auto_accept === 'boolean') hostAutoAccept = payload.auto_accept;
      if (payload.theme || payload.accent) applyHostAppearance(payload.theme, payload.accent);
      if (payload.scope || typeof payload.one_shot === 'boolean') applyScope(payload.scope, payload.one_shot);
      if (payload.files) syncFilesAndUnread(payload.files);
      if (Array.isArray(payload.texts)) syncTextsAndUnread(payload.texts);
      if (Array.isArray(payload.uploads)) serverUploads = payload.uploads;
    } catch (_) {}
  };
  es.addEventListener('ping', touchSse);
  es.addEventListener('init', (ev) => { onInit(ev); try { if (window.ZclHub) window.ZclHub.onEvent('init', JSON.parse(ev.data)); } catch (_) {} });
  es.addEventListener('files_updated', (ev) => { touchSse(); try { const p = JSON.parse(ev.data); if (p.files) syncFilesAndUnread(p.files); } catch (_) {} });
  es.addEventListener('text_message', (ev) => { touchSse(); try { const p = JSON.parse(ev.data); if (p.item && !lastTexts.some((x) => x.id === p.item.id)) syncTextsAndUnread([...lastTexts, p.item]); } catch (_) {} });
  es.addEventListener('text_deleted', (ev) => { touchSse(); try { const p = JSON.parse(ev.data); if (p && p.id) { lastTexts = lastTexts.filter((x) => x.id !== p.id); hubNotify(); } } catch (_) {} });
  es.addEventListener('appearance', (ev) => { touchSse(); try { const p = JSON.parse(ev.data); applyHostAppearance(p.theme, p.accent); } catch (_) {} });
  es.addEventListener('auto_accept', (ev) => { touchSse(); try { const p = JSON.parse(ev.data); if (typeof p.auto_accept === 'boolean') hostAutoAccept = p.auto_accept; } catch (_) {} });
  es.addEventListener('session_expired', (ev) => {
    touchSse();
    let reason = 'one_shot';
    try { const p = JSON.parse(ev.data); if (p && p.reason) reason = p.reason; } catch (_) {}
    markExpired(reason);
    if (window.ZclHub && window.ZclHub.releaseKeepAwake) window.ZclHub.releaseKeepAwake();
    try { es.close(); } catch (_) {}
  });
  ['peers','pair_request','pair_updated','pair_cancelled','pair_expired','peer_text','relay_offer','relay_ready','relay_done','relay_error','relay_group_progress','relay_reoffer_request','session_warning','session_extended'].forEach((t) => {
    es.addEventListener(t, (ev) => { touchSse(); try { if (window.ZclHub) window.ZclHub.onEvent(t, JSON.parse(ev.data)); } catch (_) {} });
  });
}

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') {
    if (!sessionExpired && (!activeEventSource || activeEventSource.readyState === 2 || (Date.now() - lastSseActivityAt) > 35000)) {
      reconnectEvents();
    }
    syncKeepAwake();
    uploadQueue.forEach((e) => {
      if (e.status === 'error' && e.resumable && e.uploadId) resumeUploadEntry(e);
    });
    syncDocTitleAndMedia();
  } else {
    syncDocTitleAndMedia();
  }
});

window.addEventListener('online', () => {
  if (!sessionExpired) reconnectEvents();
  uploadQueue.forEach((e) => {
    if (e.status === 'error' && e.resumable && e.uploadId) resumeUploadEntry(e);
  });
});

window.addEventListener('beforeunload', (e) => {
  if (hasActiveTransfers()) {
    e.preventDefault();
    e.returnValue = I18N[currentLang].leaveWarn;
    return I18N[currentLang].leaveWarn;
  }
});

window.addEventListener('pagehide', () => { if (window.ZclHub && window.ZclHub.releaseKeepAwake) window.ZclHub.releaseKeepAwake(); });

window.ZclGuest = {
  getToken: () => token,
  getLang: () => currentLang,
  formatBytes,
  formatEta,
  appendLinkSafeText,
  playSfx,
  openFilePicker: () => { const p = $('filePicker'); if (p) p.click(); },
  openFolderPicker: () => { const p = $('folderPicker'); if (p) p.click(); },
  openCameraPicker: () => { const p = $('cameraInput'); if (p) p.click(); },
  clearHostUnread: () => { hostUnread = 0; syncDocTitleAndMedia(); },
  getHostState: () => ({
    files: lastFiles, texts: lastTexts, uploads: uploadQueue, serverUploads, scope: currentScope,
    oneShot: currentOneShot, autoAccept: hostAutoAccept, expired: sessionExpired,
    expiredReason, connLost, hostUnread, sessionId, hubEnabled,
    deviceName: peerDeviceName, resumableChunkSize, lastSseActivityAt,
  }),
  deleteHostText: async (id) => {
    lastTexts = lastTexts.filter((x) => x.id !== id);
    hubNotify();
    try {
      const r = await fetch('/api/text/' + enc(id) + '?token=' + enc(token), { method: 'DELETE' });
      return r.ok || r.status === 404 || r.status === 405;
    } catch (_) { return false; }
  },
  hasActiveTransfers,
  getTransferSummary,
  processUploadQueue,
  updateEntrySpeed,
  updateEntryState,
  parseServerError,
  markExpired,
  notifyTransferDone,
  syncDocTitleAndMedia,
  sendHostText: sendTextValue,
  uploadFiles: handleFilesSelected,
  pauseUpload: pauseUploadEntry,
  resumeUpload: resumeUploadEntry,
  cancelUpload: cancelUploadEntry,
  retryUpload: retryUploadEntry,
  pauseAllUploads,
  resumeAllUploads,
  cancelAllUploads,
  retryAllFailedUploads,
  reconnectEvents,
  syncKeepAwake,
  pasteFilename,
  i18n: () => I18N[currentLang],
};
updateTexts();
fetchInfo();
connectEvents();
</script>
</body>
</html>
""".replace("__FONT_FACE__", _FONT_FACE_CSS)
    .replace("__LIGHT_BG__", WEB_SURFACE_LIGHT)
    .replace("__DARK_BG__", WEB_SURFACE_DARK)
    .replace("__ICO_MORE__", _ICO_MORE)
)

WEB_GUEST_PIN_HTML = (
    """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" id="themeColorMeta" content="__DARK_BG__">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="ZCL Teleport">
<link rel="icon" type="image/svg+xml" href="/logo.svg">
<link rel="apple-touch-icon" href="/icon-192.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="stylesheet" href="/theme.css">
<title>ZCL Teleport</title>
<style>
__FONT_FACE__
*{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent;}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;font-size:15px;background:var(--surface);color:var(--text);min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:calc(16px + env(safe-area-inset-top,0px)) 16px calc(16px + env(safe-area-inset-bottom,0px));}
button,.brand,h2,p{-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;}
:focus-visible{outline:2px solid var(--text);outline-offset:2px;}
.box{width:100%;max-width:390px;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-block);padding:24px;}
.top{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px;}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:1.08rem;font-family:"Bricolage Grotesque",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}
.brand img{width:28px;height:28px;border-radius:7px;}
.lang{background:transparent;border:1px solid var(--border);color:var(--text);padding:6px 12px;min-height:36px;border-radius:var(--radius-control);font-size:0.84rem;font-weight:600;cursor:pointer;}
.lang:hover{background:var(--selected);}
h2{font-size:1.2rem;margin-bottom:6px;font-family:"Bricolage Grotesque",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}
p{font-size:0.9rem;color:var(--muted);margin-bottom:18px;line-height:1.45;}
input{width:100%;padding:12px;font-size:1.45rem;letter-spacing:0.22em;text-align:center;font-family:ui-monospace,Consolas,monospace;font-weight:700;border:1px solid var(--border-strong);border-radius:var(--radius-card);background:var(--surface);color:var(--text);margin-bottom:12px;}
input:focus{outline:2px solid var(--accent-strong);border-color:transparent;}
.btn{width:100%;padding:11px;min-height:44px;border:var(--primary-border) solid var(--accent-strong);border-radius:var(--radius-control);background:var(--accent);color:var(--accent-text);font-weight:600;font-size:0.96rem;cursor:pointer;}
.btn:hover:not(:disabled){background:var(--accent-hover);}
.btn:active:not(:disabled){background:var(--accent-pressed);}
.btn:disabled{opacity:0.6;cursor:default;}
.err{color:var(--danger);background:var(--danger-bg);border:1px solid var(--danger);border-radius:var(--radius-card);padding:8px 10px;font-size:0.86rem;margin-top:12px;text-align:center;}
.err:empty{display:none;}
</style>
</head>
<body>
<div class="box">
<div class="top">
<div class="brand"><img src="/logo.svg" alt="ZCL Teleport" width="28" height="28"><span>ZCL Teleport</span></div>
<button type="button" class="lang" id="langBtn" onclick="toggleLang()">EN</button>
</div>
<h2 id="titleText">Nhập mã PIN 6 số</h2>
<p id="subText">Xem mã PIN trên cửa sổ ZCL Teleport ở máy chia sẻ để kết nối trực tiếp trong mạng nội bộ.</p>
<form id="pinForm" onsubmit="return submitPin(event)">
<input id="pinInput" type="text" inputmode="numeric" autocomplete="one-time-code" placeholder="000 000" autofocus>
<button type="submit" class="btn" id="submitBtn">Kết nối</button>
</form>
<div class="err" id="errText"></div>
</div>
<script>
const LIGHT_BG='__LIGHT_BG__',DARK_BG='__DARK_BG__';
try{const t=localStorage.getItem('zcl_theme');if(t==='light'||t==='dark')document.documentElement.dataset.theme=t;}catch(_){}
function syncMeta(){const th=document.documentElement.dataset.theme,dk=th==='dark'||(th!=='light'&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches);const m=document.getElementById('themeColorMeta');if(m)m.setAttribute('content',dk?DARK_BG:LIGHT_BG);}
syncMeta();
if(window.matchMedia){try{window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change',syncMeta);}catch(_){}}
let lang=(()=>{try{const s=localStorage.getItem('zcl_lang');if(s==='vi'||s==='en')return s;}catch(_){}return (navigator.language||'').toLowerCase().startsWith('vi')?'vi':'en';})();
const T={
vi:{btn:'EN',title:'Nhập mã PIN 6 số',sub:'Xem mã PIN trên cửa sổ ZCL Teleport ở máy chia sẻ để kết nối trực tiếp trong mạng nội bộ.',go:'Kết nối',empty:'Vui lòng nhập đủ 6 chữ số PIN.',wrong:'Mã PIN không đúng.',gone:'Phiên chia sẻ đã kết thúc.',locked:'Nhập sai quá nhiều lần. Vui lòng thử lại sau.',net:'Không kết nối được tới máy chia sẻ.'},
en:{btn:'VI',title:'Enter 6-digit PIN',sub:'Check the PIN shown in ZCL Teleport on the sharing computer to connect over your local network.',go:'Connect',empty:'Please enter the 6-digit PIN.',wrong:'Incorrect PIN.',gone:'This sharing session has ended.',locked:'Too many failed attempts. Please try again later.',net:'Cannot reach the host computer.'}
};
const pinEl=document.getElementById('pinInput');
let autoSubmitting=false;
let lastFailedPin='';
pinEl.addEventListener('input',()=>{
const d=(pinEl.value||'').replace(/\\D/g,'').slice(0,6);
pinEl.value=d.length>3?(d.slice(0,3)+' '+d.slice(3)):d;
if(d!==lastFailedPin){
lastFailedPin='';
document.getElementById('errText').innerText='';
}
if(d.length===6&&!autoSubmitting&&d!==lastFailedPin){autoSubmitting=true;submitPin();}
});
function renderTexts(){
const t=T[lang];document.documentElement.lang=lang;
document.getElementById('langBtn').innerText=t.btn;
document.getElementById('titleText').innerText=t.title;
document.getElementById('subText').innerText=t.sub;
document.getElementById('submitBtn').innerText=t.go;
}
function toggleLang(){lang=lang==='vi'?'en':'vi';try{localStorage.setItem('zcl_lang',lang);}catch(_){}renderTexts();}
async function submitPin(ev){
if(ev)ev.preventDefault();
const btn=document.getElementById('submitBtn');
if(btn.disabled)return false;
const t=T[lang],err=document.getElementById('errText');
const raw=(pinEl.value||'').replace(/\\D/g,'');
if(raw.length<6){autoSubmitting=false;err.innerText=t.empty;return false;}
if(raw===lastFailedPin){autoSubmitting=false;pinEl.focus();pinEl.select();return false;}
err.innerText='';btn.disabled=true;
try{
const resp=await fetch('/api/auth',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:raw})});
if(resp.ok){window.location.replace('/');return false;}
let data=null;try{data=await resp.json();}catch(_){}
if(resp.status===429){err.innerText=t.locked;}
else if(resp.status===410){err.innerText=t.gone;}
else{
const rem=data&&typeof data.remaining_attempts==='number'?data.remaining_attempts:null;
err.innerText=rem!==null&&rem>0?(t.wrong+' ('+rem+')'):t.wrong;
}
lastFailedPin=raw;
pinEl.focus();pinEl.select();
}catch(_){err.innerText=t.net;}
finally{btn.disabled=false;autoSubmitting=false;}
return false;
}
renderTexts();
</script>
</body>
</html>
""".replace("__FONT_FACE__", _FONT_FACE_CSS)
    .replace("__LIGHT_BG__", WEB_SURFACE_LIGHT)
    .replace("__DARK_BG__", WEB_SURFACE_DARK)
)
