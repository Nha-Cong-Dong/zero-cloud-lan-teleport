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
_ICO_DISMISS = WEB_SVG_ICONS["dismiss"]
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
<div class="zcl-lightbox hidden" id="imgLightbox" onclick="if(event.target===this)closeLightbox()">
<button type="button" class="zcl-lightbox-close" id="lightboxCloseBtn" onclick="closeLightbox()" aria-label="Đóng">__ICO_DISMISS__</button>
<img id="imgLightboxPic" src="" alt="">
<div class="zcl-lightbox-cap" id="imgLightboxCap"></div>
</div>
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
<button type="button" class="hdr-icon-btn hidden" id="hdrUnpairBtn" onclick="window.ZclHub&&window.ZclHub.requestUnpair()"></button>
<div class="hdr-menu-wrap" id="hdrMenuWrap">
<button type="button" class="hdr-icon-btn hdr-more-btn" id="hdrMoreBtn" onclick="toggleHdrMenu(event)" aria-label="Tùy chọn">__ICO_MORE__</button>
<div class="hdr-menu-items" id="hdrMenuItems">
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
let soundEnabled = true;
try { soundEnabled = localStorage.getItem('zcl_sound') !== '0'; } catch (_) {}
let themeOverride = '';
try { themeOverride = localStorage.getItem('zcl_theme') || ''; } catch (_) {}
if (themeOverride === 'light' || themeOverride === 'dark') {
  document.documentElement.dataset.theme = themeOverride;
}
let audioCtx = null;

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
  if (w) w.classList.toggle('open');
}
function closeHdrMenu() {
  const w = $('hdrMenuWrap');
  if (w) w.classList.remove('open');
}
document.addEventListener('click', (e) => {
  const w = $('hdrMenuWrap');
  if (w && w.classList.contains('open') && !w.contains(e.target)) w.classList.remove('open');
});

function openLightbox(url, caption) {
  const box = $('imgLightbox');
  const pic = $('imgLightboxPic');
  const cap = $('imgLightboxCap');
  if (!box || !pic || !url) return;
  pic.src = url;
  if (cap) cap.innerText = caption || '';
  box.classList.remove('hidden');
}
function closeLightbox() {
  const box = $('imgLightbox');
  const pic = $('imgLightboxPic');
  if (box) box.classList.add('hidden');
  if (pic) pic.src = '';
}
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { closeLightbox(); closeHdrMenu(); }
});

if (window.matchMedia) {
  try { window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', updateThemeBtn); } catch (_) {}
}

function unlockSfx() {
  if (!soundEnabled) return null;
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  if (!audioCtx) { try { audioCtx = new AC(); } catch (_) { return null; } }
  if (audioCtx.state === 'suspended') { audioCtx.resume().catch(() => {}); }
  return audioCtx;
}

function playSfx(kind) {
  if (!soundEnabled) return;
  const ctx = unlockSfx();
  if (!ctx || ctx.state !== 'running') return;
  const notes = kind === 'done' ? [[523, 0.08], [659, 0.12]] : kind === 'err' ? [[311, 0.14]] : [[587, 0.07]];
  let at = ctx.currentTime;
  for (const [freq, dur] of notes) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(freq, at);
    gain.gain.setValueAtTime(0.001, at);
    gain.gain.linearRampToValueAtTime(0.08, at + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.001, at + dur);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(at);
    osc.stop(at + dur + 0.01);
    at += dur * 0.72;
  }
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

document.addEventListener('pointerdown', unlockSfx, { once: true });
document.addEventListener('keydown', unlockSfx, { once: true });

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
    oneShotBadge: 'Chỉ dùng 1 lượt',
    expiredOneShot: 'Phiên chỉ dùng 1 lượt đã hoàn tất và đóng.',
    expiredClosed: 'Máy chia sẻ đã dừng phiên này.',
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
    oneShotBadge: 'One-time session',
    expiredOneShot: 'This one-time session has finished and closed.',
    expiredClosed: 'The host has ended this session.',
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
  const cb = $('lightboxCloseBtn');
  if (cb) cb.setAttribute('aria-label', t.closeBtn);
  const wd = $('winDropLabel');
  if (wd) wd.innerText = t.winDrop;
  updateScopeBadge();
  refreshUploadTexts();
  updateSoundBtn();
  updateThemeBtn();
  hubNotify();
}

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
    if (data.device_name) peerDeviceName = data.device_name;
    if (typeof data.auto_accept === 'boolean') hostAutoAccept = data.auto_accept;
    applyHostAppearance(data.theme, data.accent);
    applyScope(data.scope, data.one_shot);
    syncFilesAndUnread(data.files || []);
    if (Array.isArray(data.texts)) syncTextsAndUnread(data.texts);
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

const UPLOAD_CONCURRENCY = 4, MEM_LIM = 32 * 1024 * 1024, MEM_BATCH = 64 * 1024 * 1024;
const uploadQueue = [];
let uploadSeq = 0, batchSeq = 0, activeUploads = 0;

async function readEntryBlob(entry) {
  if (entry._blob) return entry._blob;
  const f = entry.file;
  if (!f || typeof f.arrayBuffer !== 'function' || (f.size || 0) > MEM_LIM) return f;
  try {
    const blob = new Blob([await f.arrayBuffer()], { type: f.type || 'application/octet-stream' });
    entry._blob = blob; entry.total = blob.size;
    return blob;
  } catch (_) { return f; }
}

function buildEntryMeta(entry) {
  const t = I18N[currentLang];
  const sz = formatBytes(entry.total);
  if (entry.status === 'queued') return sz + ' · ' + t.waiting;
  if (entry.status === 'waiting_approval') return sz + ' · ' + t.waitingApproval;
  if (entry.status === 'uploading') {
    const pct = entry.total > 0 ? Math.min(100, Math.round((entry.loaded / entry.total) * 100)) : 0;
    return sz + ' · ' + t.uploading.replace('{percent}', String(pct)).replace('{speed}', entry.speed || '...');
  }
  if (entry.status === 'done') return sz;
  if (entry.status === 'canceled') return sz + ' · ' + t.canceled;
  return sz + ' · ' + t.failed.replace('{err}', entry.lastErr || t.netErr);
}

function createUploadEntry(file, batchId) {
  const relPath = file._relPath || file.webkitRelativePath || '';
  const entry = {
    uid: ++uploadSeq, batchId: batchId || '', file, relPath, status: 'queued',
    loaded: 0, total: file.size || 0, speed: '', metaText: '', xhr: null,
    lastErr: '', _blob: null, _blobPromise: null, _autoRetried: false,
  };
  entry.metaText = buildEntryMeta(entry);
  return entry;
}

function updateEntryState(entry) {
  entry.metaText = buildEntryMeta(entry);
  hubNotify();
}

function refreshUploadTexts() {
  uploadQueue.forEach((e) => { e.metaText = buildEntryMeta(e); });
}

function cancelUploadEntry(entry) {
  if (entry.status === 'uploading' || entry.status === 'waiting_approval') {
    entry.status = 'canceled';
    if (entry.xhr) entry.xhr.abort();
    else updateEntryState(entry);
  } else if (entry.status === 'queued') {
    entry.status = 'canceled';
    updateEntryState(entry);
  }
}

function retryUploadEntry(entry) {
  entry._autoRetried = false;
  entry.status = 'queued'; entry.loaded = 0; entry.speed = ''; entry.lastErr = '';
  updateEntryState(entry);
  processUploadQueue();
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
  let bufferedBytes = uploadQueue.reduce((sum, e) => sum + (e._blob ? e._blob.size : 0), 0);
  for (let i = 0; i < list.length; i++) {
    const entry = createUploadEntry(list[i], batchId), sz = list[i].size || 0;
    if (sz <= MEM_LIM && bufferedBytes + sz <= MEM_BATCH) {
      bufferedBytes += sz; entry._blobPromise = readEntryBlob(entry);
    }
    uploadQueue.push(entry);
  }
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

async function uploadFile(entry) {
  if (entry.status === 'canceled') return;
  entry.status = hostAutoAccept ? 'uploading' : 'waiting_approval';
  updateEntryState(entry);
  const payload = await (entry._blobPromise || readEntryBlob(entry));
  if (entry.status === 'canceled') return;
  return new Promise((resolve) => {
    const sendAttempt = () => {
      if (entry.status === 'canceled') { resolve(); return; }
      const file = entry.file, relPath = entry.relPath, xhr = new XMLHttpRequest(), startTime = Date.now();
      entry.xhr = xhr;
      xhr.upload.onprogress = function(e) {
        if (e.lengthComputable && (entry.status === 'uploading' || entry.status === 'waiting_approval')) {
          entry.loaded = e.loaded;
          const elapsedSec = (Date.now() - startTime) / 1000;
          entry.speed = elapsedSec > 0 ? formatBytes(e.loaded / elapsedSec) + '/s' : '';
          if (hostAutoAccept || e.loaded < e.total) {
            entry.status = hostAutoAccept ? 'uploading' : 'waiting_approval';
          }
          updateEntryState(entry);
        }
      };
      xhr.onload = function() {
        entry.xhr = null;
        if (xhr.status >= 200 && xhr.status < 300) {
          entry.loaded = entry.total; entry.status = 'done';
          entry._blob = null; entry._blobPromise = null;
          if (!uploadQueue.some((e) => e.status === 'queued' || e.status === 'uploading' || e.status === 'waiting_approval')) playSfx('done');
        } else {
          if (xhr.status === 410) markExpired('one_shot');
          entry.status = 'error'; entry.lastErr = parseServerError(xhr); playSfx('err');
        }
        updateEntryState(entry); resolve();
      };
      xhr.onerror = function() {
        entry.xhr = null;
        if (entry.status !== 'canceled' && !entry._autoRetried) {
          entry._autoRetried = true; entry.loaded = 0; setTimeout(sendAttempt, 350); return;
        }
        if (entry.status !== 'canceled') { entry.status = 'error'; entry.lastErr = I18N[currentLang].netErr; playSfx('err'); }
        updateEntryState(entry); resolve();
      };
      xhr.onabort = function() { entry.xhr = null; entry.status = 'canceled'; updateEntryState(entry); resolve(); };
      let targetUrl = '/api/upload?name=' + enc(file.name) + '&token=' + enc(token);
      if (relPath && relPath.includes('/')) targetUrl += '&rel_path=' + enc(relPath);
      xhr.open('POST', targetUrl, true);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.send(payload);
    };
    sendAttempt();
  });
}

function connectEvents() {
  if (!window.EventSource) return;
  const es = new EventSource('/api/events?token=' + enc(token));
  es.onopen = () => {
    if (connLost && !sessionExpired) { connLost = false; hubNotify(); fetchInfo(); }
  };
  es.onerror = () => {
    if (!sessionExpired && !connLost) { connLost = true; hubNotify(); }
  };
  const onInit = (ev) => {
    try {
      const payload = JSON.parse(ev.data);
      connLost = false;
      if (typeof payload.auto_accept === 'boolean') hostAutoAccept = payload.auto_accept;
      if (payload.theme || payload.accent) applyHostAppearance(payload.theme, payload.accent);
      if (payload.scope || typeof payload.one_shot === 'boolean') applyScope(payload.scope, payload.one_shot);
      if (payload.files) syncFilesAndUnread(payload.files);
      if (Array.isArray(payload.texts)) syncTextsAndUnread(payload.texts);
    } catch (_) {}
  };
  es.addEventListener('init', (ev) => { onInit(ev); try { if (window.ZclHub) window.ZclHub.onEvent('init', JSON.parse(ev.data)); } catch (_) {} });
  es.addEventListener('files_updated', (ev) => { try { const p = JSON.parse(ev.data); if (p.files) syncFilesAndUnread(p.files); } catch (_) {} });
  es.addEventListener('text_message', (ev) => { try { const p = JSON.parse(ev.data); if (p.item && !lastTexts.some((x) => x.id === p.item.id)) syncTextsAndUnread([...lastTexts, p.item]); } catch (_) {} });
  es.addEventListener('appearance', (ev) => { try { const p = JSON.parse(ev.data); applyHostAppearance(p.theme, p.accent); } catch (_) {} });
  es.addEventListener('auto_accept', (ev) => { try { const p = JSON.parse(ev.data); if (typeof p.auto_accept === 'boolean') hostAutoAccept = p.auto_accept; } catch (_) {} });
  es.addEventListener('session_expired', (ev) => {
    let reason = 'one_shot';
    try { const p = JSON.parse(ev.data); if (p && p.reason) reason = p.reason; } catch (_) {}
    markExpired(reason);
    try { es.close(); } catch (_) {}
  });
  ['peers','pair_request','pair_updated','pair_cancelled','pair_expired','peer_text','relay_offer','relay_ready','relay_done','relay_error','relay_group_progress','relay_reoffer_request','session_warning','session_extended'].forEach((t) => {
    es.addEventListener(t, (ev) => { try { if (window.ZclHub) window.ZclHub.onEvent(t, JSON.parse(ev.data)); } catch (_) {} });
  });
}

window.ZclGuest = {
  getToken: () => token,
  getLang: () => currentLang,
  formatBytes,
  appendLinkSafeText,
  playSfx,
  openLightbox,
  openFilePicker: () => { const p = $('filePicker'); if (p) p.click(); },
  openFolderPicker: () => { const p = $('folderPicker'); if (p) p.click(); },
  openCameraPicker: () => { const p = $('cameraInput'); if (p) p.click(); },
  clearHostUnread: () => { hostUnread = 0; },
  getHostState: () => ({
    files: lastFiles, texts: lastTexts, uploads: uploadQueue, scope: currentScope,
    oneShot: currentOneShot, autoAccept: hostAutoAccept, expired: sessionExpired,
    expiredReason, connLost, hostUnread,
  }),
  sendHostText: sendTextValue,
  uploadFiles: handleFilesSelected,
  cancelUpload: cancelUploadEntry,
  retryUpload: retryUploadEntry,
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
    .replace("__ICO_DISMISS__", _ICO_DISMISS)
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
pinEl.addEventListener('input',()=>{
const d=(pinEl.value||'').replace(/\\D/g,'').slice(0,6);
pinEl.value=d.length>3?(d.slice(0,3)+' '+d.slice(3)):d;
if(d.length===6&&!autoSubmitting){autoSubmitting=true;submitPin();}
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
pinEl.value='';pinEl.focus();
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
