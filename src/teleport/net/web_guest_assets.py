# ruff: noqa: E501
"""Tài nguyên giao diện Web chế độ khách (Web Guest Mode) cho ZCL Teleport (v1.8.1+).

Toàn bộ trang web được đóng gói trong chuỗi HTML nhúng (< 50 KiB),
đồng bộ hệ thiết kế của ứng dụng desktop (chế độ sáng kem ấm, chế độ tối đen-xám dịu mắt,
6 bộ màu nhấn, nút chính kiểu nhấn nhạt viền đậm, tab phân đoạn, bong bóng chat và lớp phủ kéo thả),
không phụ thuộc bất kỳ thư viện hay CDN bên ngoài nào.
"""

from __future__ import annotations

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

WEB_GUEST_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,interactive-widget=resizes-content">
<meta name="theme-color" content="#141416">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="ZCL Teleport">
<link rel="icon" type="image/svg+xml" href="/logo.svg">
<link rel="apple-touch-icon" href="/icon-192.png">
<link rel="manifest" href="/manifest.webmanifest">
<title>ZCL Teleport</title>
<style>
:root{--surface:#FAF7F2;--raised:#FFFFFF;--sidebar:#F4EFEA;--selected:#E8E0D5;--border:#E6DFD5;--border-strong:#786958;--text:#241E1A;--muted:#665B4E;--track:#E8E0D5;--success:#1B6E4E;--success-bg:#E5F8F0;--warning:#8A5A00;--warning-bg:#FBEFD5;--danger:#B5384D;--danger-bg:#FDECEE;--accent:#BFEBD9;--accent-hover:#AEE3CD;--accent-pressed:#9DDBC1;--accent-text:#0B5E47;--accent-strong:#1E7F61;--accent-subtle:#D9F2E6;}
:root[data-accent="ocean"]{--accent:#C7DFF7;--accent-hover:#B5D3F2;--accent-pressed:#A3C7ED;--accent-text:#0B4F86;--accent-strong:#1F6FB2;--accent-subtle:#DDEBF9;}
:root[data-accent="violet"]{--accent:#DCD3F5;--accent-hover:#CFC3F0;--accent-pressed:#C2B3EB;--accent-text:#4B2E91;--accent-strong:#6A4BC4;--accent-subtle:#EAE4F9;}
:root[data-accent="rose"]{--accent:#F6CFD8;--accent-hover:#F1BDCA;--accent-pressed:#ECABBC;--accent-text:#8A1F43;--accent-strong:#B23A62;--accent-subtle:#FAE1E7;}
:root[data-accent="amber"]{--accent:#F6DFB0;--accent-hover:#F1D398;--accent-pressed:#ECC780;--accent-text:#6B4300;--accent-strong:#9A6200;--accent-subtle:#FAEBCB;}
:root[data-accent="graphite"]{--accent:#DED8CE;--accent-hover:#D3CCC0;--accent-pressed:#C8C0B2;--accent-text:#3A342C;--accent-strong:#5E564B;--accent-subtle:#ECE7DF;}
@media (prefers-color-scheme:dark){
:root:not([data-theme="light"]){--surface:#141416;--raised:#1D1D20;--sidebar:#0F0F11;--selected:#2B2B2F;--border:#2D2D32;--border-strong:#7A7A82;--text:#F0F0F2;--muted:#B0B0B8;--track:#2B2B2F;--success:#85EDCA;--success-bg:#172E25;--warning:#F3C77C;--warning-bg:#332815;--danger:#FDAAB3;--danger-bg:#381E23;--accent:#2B5A4A;--accent-hover:#25503F;--accent-pressed:#204636;--accent-text:#A3E6CB;--accent-strong:#5CC9A0;--accent-subtle:#21443A;}
:root:not([data-theme="light"])[data-accent="ocean"]{--accent:#24476A;--accent-hover:#1F3E5D;--accent-pressed:#1A3550;--accent-text:#A9CFF5;--accent-strong:#6AAEEB;--accent-subtle:#1F3A55;}
:root:not([data-theme="light"])[data-accent="violet"]{--accent:#43356E;--accent-hover:#3B2F61;--accent-pressed:#332854;--accent-text:#CFC0F7;--accent-strong:#A68CF0;--accent-subtle:#352A55;}
:root:not([data-theme="light"])[data-accent="rose"]{--accent:#6A2A3D;--accent-hover:#5E2536;--accent-pressed:#52202F;--accent-text:#F7B9CA;--accent-strong:#EE7D9E;--accent-subtle:#4F2330;}
:root:not([data-theme="light"])[data-accent="amber"]{--accent:#5C4417;--accent-hover:#503B14;--accent-pressed:#443211;--accent-text:#F5D08A;--accent-strong:#E0A845;--accent-subtle:#45361A;}
:root:not([data-theme="light"])[data-accent="graphite"]{--accent:#4A433A;--accent-hover:#413B33;--accent-pressed:#38332C;--accent-text:#E6DED1;--accent-strong:#B5AA98;--accent-subtle:#3A342D;}
}
:root[data-theme="dark"]{--surface:#141416;--raised:#1D1D20;--sidebar:#0F0F11;--selected:#2B2B2F;--border:#2D2D32;--border-strong:#7A7A82;--text:#F0F0F2;--muted:#B0B0B8;--track:#2B2B2F;--success:#85EDCA;--success-bg:#172E25;--warning:#F3C77C;--warning-bg:#332815;--danger:#FDAAB3;--danger-bg:#381E23;--accent:#2B5A4A;--accent-hover:#25503F;--accent-pressed:#204636;--accent-text:#A3E6CB;--accent-strong:#5CC9A0;--accent-subtle:#21443A;}
:root[data-theme="dark"][data-accent="ocean"]{--accent:#24476A;--accent-hover:#1F3E5D;--accent-pressed:#1A3550;--accent-text:#A9CFF5;--accent-strong:#6AAEEB;--accent-subtle:#1F3A55;}
:root[data-theme="dark"][data-accent="violet"]{--accent:#43356E;--accent-hover:#3B2F61;--accent-pressed:#332854;--accent-text:#CFC0F7;--accent-strong:#A68CF0;--accent-subtle:#352A55;}
:root[data-theme="dark"][data-accent="rose"]{--accent:#6A2A3D;--accent-hover:#5E2536;--accent-pressed:#52202F;--accent-text:#F7B9CA;--accent-strong:#EE7D9E;--accent-subtle:#4F2330;}
:root[data-theme="dark"][data-accent="amber"]{--accent:#5C4417;--accent-hover:#503B14;--accent-pressed:#443211;--accent-text:#F5D08A;--accent-strong:#E0A845;--accent-subtle:#45361A;}
:root[data-theme="dark"][data-accent="graphite"]{--accent:#4A433A;--accent-hover:#413B33;--accent-pressed:#38332C;--accent-text:#E6DED1;--accent-strong:#B5AA98;--accent-subtle:#3A342D;}
*{box-sizing:border-box;margin:0;padding:0;}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;background:var(--surface);color:var(--text);line-height:1.5;padding:16px;display:flex;flex-direction:column;align-items:center;min-height:100vh;}
:focus-visible{outline:2px solid var(--text);outline-offset:2px;}
.container{width:100%;max-width:540px;display:flex;flex-direction:column;gap:14px;}
header{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;background:var(--raised);border:1px solid var(--border);border-radius:12px;gap:12px;}
.brand{display:flex;align-items:center;gap:10px;min-width:0;}
.brand-logo{width:32px;height:32px;border-radius:8px;flex-shrink:0;display:block;}
.brand h1{font-size:1.08rem;font-weight:700;letter-spacing:-0.015em;display:flex;align-items:center;gap:6px;flex-wrap:wrap;}
.peer-row{display:flex;align-items:center;gap:6px;font-size:0.8rem;color:var(--muted);}
.status-dot{width:8px;height:8px;border-radius:50%;background:var(--success);flex-shrink:0;}
.hdr-actions{display:flex;align-items:center;gap:6px;flex-shrink:0;}
.lang-btn{background:var(--sidebar);border:1px solid var(--border-strong);color:var(--text);padding:5px 10px;border-radius:6px;cursor:pointer;font-size:0.82rem;font-weight:600;height:32px;display:inline-flex;align-items:center;justify-content:center;}
.lang-btn:hover{background:var(--selected);}
.icon-btn{width:32px;padding:0;}
.tabs{display:flex;background:var(--raised);border:1px solid var(--border-strong);border-radius:6px;padding:3px;gap:4px;}
.tab-btn{flex:1;padding:8px 10px;text-align:center;border:2px solid transparent;background:transparent;color:var(--text);font-weight:600;font-size:0.9rem;border-radius:5px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:7px;transition:background-color 0.15s,border-color 0.15s,color 0.15s;}
.tab-btn:hover:not(.active){background:var(--selected);}
.tab-btn.active{background:var(--accent);color:var(--accent-text);border-color:var(--accent-strong);}
.tab-btn svg{width:17px;height:17px;flex-shrink:0;}
.card{background:var(--raised);border:1px solid var(--border);border-radius:12px;padding:18px;}
.dropzone{border:1px dashed var(--border-strong);background:var(--surface);border-radius:12px;padding:28px 18px;text-align:center;cursor:pointer;display:flex;flex-direction:column;align-items:center;gap:12px;transition:border-color 0.15s,background-color 0.15s;}
.dropzone:hover,.dropzone.dragover{border-color:var(--accent-strong);background:var(--accent-subtle);}
.drop-badge{width:68px;height:68px;border-radius:20px;background:var(--accent-subtle);display:flex;align-items:center;justify-content:center;}
.drop-badge svg{width:32px;height:32px;stroke:var(--accent-text);}
.drop-sub{font-size:0.82rem;color:var(--muted);margin-top:4px;}
.btn-row{display:flex;gap:8px;flex-wrap:wrap;justify-content:center;}
.btn-select,.btn-action{background:var(--accent);color:var(--accent-text);border:2px solid var(--accent-strong);padding:8px 16px;border-radius:6px;font-weight:600;font-size:0.88rem;cursor:pointer;text-decoration:none;white-space:nowrap;display:inline-flex;align-items:center;justify-content:center;gap:6px;transition:background-color 0.12s;}
.btn-select:hover,.btn-action:hover{background:var(--accent-hover);}
.btn-select:active,.btn-action:active{background:var(--accent-pressed);}
.btn-select-secondary{background:var(--sidebar);color:var(--text);border:1px solid var(--border-strong);padding:8px 14px;border-radius:6px;font-weight:600;font-size:0.88rem;cursor:pointer;transition:background-color 0.12s;}
.btn-select-secondary:hover{background:var(--selected);}
.download-toolbar{display:flex;justify-content:flex-end;margin-bottom:12px;}
.file-list{margin-top:16px;display:flex;flex-direction:column;gap:8px;}
#downloadSection .file-list{margin-top:0;}
.file-item{display:flex;align-items:center;justify-content:space-between;padding:11px 13px;border:1px solid var(--border);border-radius:8px;background:var(--surface);}
.file-details{display:flex;flex-direction:column;gap:4px;overflow:hidden;flex:1;margin-right:12px;}
.file-name{font-weight:600;font-size:0.9rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.file-meta{font-size:0.76rem;color:var(--muted);}
.progress-bar-bg{width:100%;height:6px;background:var(--track);border-radius:3px;overflow:hidden;margin-top:4px;}
.progress-bar-fill{height:100%;background:var(--accent-strong);width:0%;transition:width 0.15s linear;}
.btn-action svg{width:16px;height:16px;}
.badge{display:inline-block;padding:2px 8px;border-radius:10px;font-size:0.74rem;font-weight:600;}
.badge-success{background:var(--success-bg);color:var(--success);}
.badge-danger{background:var(--danger-bg);color:var(--danger);}
.badge-scope{background:var(--accent-subtle);color:var(--accent-text);border:1px solid var(--border);}
.empty-state{text-align:center;color:var(--muted);padding:32px 16px;font-size:0.9rem;}
footer{text-align:center;font-size:0.75rem;color:var(--muted);margin-top:auto;padding:14px 0;}
.text-form{display:flex;flex-direction:column;gap:10px;margin-bottom:14px;}
.text-input{width:100%;padding:7px 12px;border:1px solid var(--border-strong);border-radius:8px;background:var(--surface);color:var(--text);font-family:inherit;font-size:0.92rem;min-height:36px;resize:vertical;}
.text-form-actions{display:flex;justify-content:flex-end;}
.text-item{border:1px solid var(--border);padding:10px 13px;display:flex;flex-direction:column;gap:5px;max-width:88%;}
.text-item.from-host{align-self:flex-start;background:var(--raised);border-radius:14px 14px 14px 4px;}
.text-item.from-guest{align-self:flex-end;background:var(--accent-subtle);border-radius:14px 14px 4px 14px;}
.text-item-head{display:flex;justify-content:space-between;align-items:center;font-size:0.76rem;color:var(--muted);gap:12px;}
.text-body{font-size:0.92rem;white-space:pre-wrap;word-break:break-word;}
.text-body a{color:var(--accent-text);text-decoration:underline;}
.btn-mini{background:var(--sidebar);border:1px solid var(--border-strong);color:var(--text);padding:3px 9px;border-radius:6px;font-size:0.74rem;font-weight:600;cursor:pointer;}
.btn-mini:hover{background:var(--selected);}
.banner-expired{background:var(--danger-bg);border-color:var(--danger);color:var(--danger);font-weight:600;text-align:center;font-size:0.9rem;}
.tab-badge{display:inline-flex;align-items:center;justify-content:center;min-width:18px;height:18px;padding:0 5px;border-radius:9px;background:var(--danger);color:#fff;font-size:0.72rem;font-weight:700;}
.tab-btn.active .tab-badge{background:var(--accent-strong);color:var(--raised);}
.batch-box{margin-top:14px;padding:10px 12px;border:1px solid var(--border);border-radius:8px;background:var(--surface);display:flex;flex-direction:column;gap:6px;}
.batch-head{display:flex;justify-content:space-between;align-items:center;font-size:0.82rem;color:var(--muted);gap:8px;}
.file-thumb{width:40px;height:40px;border-radius:6px;object-fit:cover;border:1px solid var(--border);margin-right:10px;flex-shrink:0;}
.file-actions{display:flex;align-items:center;gap:6px;flex-shrink:0;}
.win-drop{position:fixed;inset:12px;z-index:99;background:rgba(20,20,22,0.58);border:2px dashed var(--accent-strong);border-radius:12px;display:flex;align-items:center;justify-content:center;pointer-events:none;backdrop-filter:blur(2px);}
.win-drop-pill{background:var(--raised);color:var(--accent-text);border:2px solid var(--accent-strong);padding:14px 24px;border-radius:12px;font-weight:700;font-size:1rem;}
.hidden{display:none!important;}
@media (min-width: 860px){.container{max-width: 860px;}.dropzone{padding:36px 24px;}}
@media (hover:hover) and (pointer:fine){#btnCameraText{display:none;}}
</style>
<link rel="stylesheet" href="/hub.css">
<script src="/hub.js" defer></script>
</head>
<body>
<div class="win-drop hidden" id="windowDropOverlay"><div class="win-drop-pill" id="winDropLabel"></div></div>
<div class="app-shell">
<aside class="hub-sidebar" id="hubSidebar"></aside>
<div class="hub-backdrop hidden" id="hubBackdrop" onclick="window.ZclHub&&window.ZclHub.closeDrawer()"></div>
<main class="container">
<header>
<div class="brand">
<button type="button" class="lang-btn icon-btn mobile-only" id="drawerBtn" onclick="window.ZclHub&&window.ZclHub.toggleDrawer()" aria-label="Thiết bị"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M3 6h18M3 12h18M3 18h18"/></svg></button>
<img src="/logo.svg" alt="ZCL Teleport" class="brand-logo" id="hdrLogo" width="32" height="32">
<div class="hdr-avatar hidden" id="hdrAvatar"></div>
<div class="hdr-meta">
<h1><span id="hdrTitle">ZCL Teleport</span> <span class="badge badge-scope hidden" id="scopeBadge"></span></h1>
<div class="peer-row"><span class="status-dot"></span><span id="peerInfo"></span></div>
</div>
</div>
<div class="hdr-actions">
<button type="button" class="lang-btn hidden" id="hdrUnpairBtn" onclick="window.ZclHub&&window.ZclHub.unpairSelected()"></button>
<button type="button" class="lang-btn icon-btn" id="themeBtn" onclick="toggleTheme()" aria-label="Giao diện"></button>
<button type="button" class="lang-btn icon-btn" id="soundBtn" onclick="toggleSound()" aria-label="Âm thanh"></button>
<button type="button" class="lang-btn" id="langBtn" onclick="toggleLang()">EN</button>
</div>
</header>
<div class="work-body" id="workBody">
<div class="card banner-expired hidden" id="expiredBanner"></div>
<div class="tabs">
<button class="tab-btn active" id="tabUploadBtn" onclick="switchTab('upload')">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/></svg>
<span id="tabUploadText"></span>
</button>
<button class="tab-btn" id="tabDownloadBtn" onclick="switchTab('download')">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>
<span id="tabDownloadText"></span>
<span class="tab-badge hidden" id="badgeDownload">0</span>
</button>
<button class="tab-btn" id="tabTextBtn" onclick="switchTab('text')">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
<span id="tabTextLabel"></span>
<span class="tab-badge hidden" id="badgeText">0</span>
</button>
</div>
<div class="card" id="uploadSection">
<input type="file" id="filePicker" multiple class="hidden" onchange="handleFilesSelected(this.files);this.value=''">
<input type="file" id="folderPicker" webkitdirectory directory multiple class="hidden" onchange="handleFilesSelected(this.files);this.value=''">
<input type="file" id="cameraInput" accept="image/*" capture="environment" class="hidden" onchange="handleFilesSelected(this.files);this.value=''">
<div class="dropzone" id="dropZone" onclick="document.getElementById('filePicker').click()">
<div class="drop-badge">
<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4"></path><path d="m7 9 5-5 5 5"></path><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"></path></svg>
</div>
<div>
<strong id="dropzoneTitle"></strong>
<div class="drop-sub" id="dropzoneSub"></div>
</div>
<div class="btn-row">
<button type="button" class="btn-select" id="btnSelectText" onclick="event.stopPropagation(); document.getElementById('filePicker').click()"></button>
<button type="button" class="btn-select-secondary" id="btnSelectFolderText" onclick="event.stopPropagation(); document.getElementById('folderPicker').click()"></button>
<button type="button" class="btn-select-secondary" id="btnCameraText" onclick="event.stopPropagation(); document.getElementById('cameraInput').click()"></button>
</div>
</div>
<div class="batch-box hidden" id="batchBox">
<div class="batch-head"><span id="batchLabel"></span><span id="batchEta"></span></div>
<div class="progress-bar-bg"><div class="progress-bar-fill" id="batchFill"></div></div>
</div>
<div class="file-list" id="uploadList"></div>
</div>
<div class="card hidden" id="downloadSection">
<div class="download-toolbar hidden" id="downloadToolbar">
<a class="btn-action" id="downloadAllBtn" href="#">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
<span id="downloadAllText">Tải tất cả (.zip)</span>
</a>
</div>
<div class="file-list" id="downloadList"><div class="empty-state" id="downloadEmpty"></div></div>
</div>
<div class="card hidden" id="textSection">
<div class="text-form" id="textForm">
<textarea class="text-input" id="textInput" rows="1" placeholder=""></textarea>
<div class="text-form-actions"><button type="button" class="btn-action" id="sendTextBtn" onclick="sendText()"></button></div>
</div>
<div class="file-list" id="textList"><div class="empty-state" id="textEmpty"></div></div>
</div>
</div>
<section class="hub-peer-pane hidden" id="peerSection"></section>
<footer class="hub-hide-desktop">
<div>ZCL Teleport</div>
</footer>
</main>
</div>
<script>
const urlParams = new URLSearchParams(window.location.search);
const token = urlParams.get('token') || '';
let currentLang = (() => { try { const s = localStorage.getItem('zcl_lang'); if (s === 'vi' || s === 'en') return s; } catch (_) {} return (navigator.language || '').toLowerCase().startsWith('vi') ? 'vi' : 'en'; })();
let lastFiles = [];
let lastTexts = [];
let seenFileIds = null;
let seenTextIds = null;
let unreadFiles = 0;
let unreadTexts = 0;
let currentScope = 'both';
let currentOneShot = false;
let sessionExpired = false;
let activeTab = 'upload';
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

function updateThemeBtn() {
const btn = document.getElementById('themeBtn');
if (!btn) return;
const dk = isDarkNow();
btn.title = currentLang === 'vi'
? (dk ? 'Chuyển giao diện sáng' : 'Chuyển giao diện tối')
: (dk ? 'Switch to light theme' : 'Switch to dark theme');
btn.setAttribute('aria-label', btn.title);
btn.innerHTML = dk
? '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"></path></svg>'
: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>';
}

function toggleTheme() {
const next = isDarkNow() ? 'light' : 'dark';
themeOverride = next;
document.documentElement.dataset.theme = next;
try { localStorage.setItem('zcl_theme', next); } catch (_) {}
updateThemeBtn();
}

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
const btn = document.getElementById('soundBtn');
if (!btn) return;
btn.title = currentLang === 'vi' ? (soundEnabled ? 'Tắt âm thông báo' : 'Bật âm thông báo') : (soundEnabled ? 'Mute sound' : 'Unmute sound');
btn.setAttribute('aria-label', btn.title);
btn.style.opacity = soundEnabled ? '1' : '0.55';
btn.innerHTML = soundEnabled
? '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon><path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path></svg>'
: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon><line x1="23" y1="9" x2="17" y2="15"></line><line x1="17" y1="9" x2="23" y2="15"></line></svg>';
}

function toggleSound() {
soundEnabled = !soundEnabled;
try { localStorage.setItem('zcl_sound', soundEnabled ? '1' : '0'); } catch (_) {}
if (soundEnabled) unlockSfx();
updateSoundBtn();
}

document.addEventListener('pointerdown', unlockSfx, { once: true });
document.addEventListener('keydown', unlockSfx, { once: true });

const I18N = {
vi: {
peer: 'Trực tuyến',
tabUpload: 'Gửi tệp',
tabDownload: 'Nhận tệp',
tabText: 'Tin nhắn',
dropTitle: 'Kéo thả hoặc chọn tệp',
dropSub: '',
winDrop: 'Thả tệp hoặc thư mục để gửi ngay',
btnSelect: 'Chọn tệp',
btnSelectFolder: 'Chọn thư mục',
btnCamera: 'Chụp ảnh gửi ngay',
downloadAll: 'Tải tất cả (.zip)',
emptyDownload: 'Chưa có tệp nào đang chia sẻ từ máy kia.',
downloadBtn: 'Tải về',
folderTag: 'Thư mục',
uploading: 'Đang gửi... {percent}% ({speed})',
completed: 'Hoàn tất',
canceled: 'Đã hủy',
cancelBtn: 'Hủy',
retryBtn: 'Thử lại',
batchProgress: 'Tổng tiến độ: {percent}% ({done} / {total})',
etaLeft: 'Còn ~{eta}',
failed: 'Thất bại: {err}',
waiting: 'Đang chờ...',
textPlaceholder: 'Nhập văn bản hoặc dán liên kết để gửi...',
sendText: 'Gửi văn bản',
emptyText: 'Chưa có tin nhắn văn bản nào trong phiên này.',
fromHost: 'Từ máy chia sẻ',
fromGuest: 'Từ trình duyệt này',
copy: 'Sao chép',
copied: 'Đã chép',
scopeReceiveOnly: 'Chỉ gửi lên',
scopeSendOnly: 'Chỉ tải về',
oneShotBadge: '1 lần',
expiredOneShot: 'Phiên chỉ dùng 1 lượt đã hoàn tất và tự động đóng.',
},
en: {
peer: 'Online',
tabUpload: 'Send Files',
tabDownload: 'Receive Files',
tabText: 'Messages',
dropTitle: 'Drop or choose files',
dropSub: '',
winDrop: 'Drop files or folders to send now',
btnSelect: 'Choose Files',
btnSelectFolder: 'Choose Folder',
btnCamera: 'Take Photo & Send',
downloadAll: 'Download All (.zip)',
emptyDownload: 'No files shared from host yet.',
downloadBtn: 'Download',
folderTag: 'Folder',
uploading: 'Sending... {percent}% ({speed})',
completed: 'Finished',
canceled: 'Canceled',
cancelBtn: 'Cancel',
retryBtn: 'Retry',
batchProgress: 'Batch progress: {percent}% ({done} / {total})',
etaLeft: '~{eta} left',
failed: 'Failed: {err}',
waiting: 'Pending...',
textPlaceholder: 'Type text or paste link to send...',
sendText: 'Send Text',
emptyText: 'No text messages in this session yet.',
fromHost: 'From Host',
fromGuest: 'From Browser',
copy: 'Copy',
copied: 'Copied',
scopeReceiveOnly: 'Upload only',
scopeSendOnly: 'Download only',
oneShotBadge: 'One-shot',
expiredOneShot: 'This one-shot session has finished and closed.',
}
};

function toggleLang() {
currentLang = currentLang === 'vi' ? 'en' : 'vi';
try { localStorage.setItem('zcl_lang', currentLang); } catch (_) {}
updateTexts();
if (window.ZclHub && window.ZclHub.onLangChange) window.ZclHub.onLangChange(currentLang);
}

function updateTexts() {
const t = I18N[currentLang];
document.documentElement.lang = currentLang;
document.getElementById('langBtn').innerText = currentLang === 'vi' ? 'EN' : 'VI';
if (peerDeviceName) {
document.getElementById('hdrTitle').innerText = peerDeviceName;
if (!window.ZclHub || !window.ZclHub.isPeerSelected()) {
document.getElementById('peerInfo').innerText = t.peer;
}
}
document.getElementById('tabUploadText').innerText = t.tabUpload;
document.getElementById('tabDownloadText').innerText = t.tabDownload;
document.getElementById('tabTextLabel').innerText = t.tabText;
document.getElementById('dropzoneTitle').innerText = t.dropTitle;
document.getElementById('dropzoneSub').innerText = t.dropSub;
document.getElementById('winDropLabel').innerText = t.winDrop;
document.getElementById('btnSelectText').innerText = t.btnSelect;
document.getElementById('btnSelectFolderText').innerText = t.btnSelectFolder;
document.getElementById('btnCameraText').innerText = t.btnCamera;
document.getElementById('downloadAllText').innerText = t.downloadAll;
document.getElementById('textInput').placeholder = t.textPlaceholder;
document.getElementById('sendTextBtn').innerText = t.sendText;
updateScopeBadge();
if (sessionExpired) { document.getElementById('expiredBanner').innerText = t.expiredOneShot; }
renderDownloadList(lastFiles);
renderTextList(lastTexts);
refreshUploadTexts();
updateSoundBtn();
updateThemeBtn();
}

function updateUnreadBadges() {
const dlBadge = document.getElementById('badgeDownload');
const txtBadge = document.getElementById('badgeText');
if (unreadFiles > 0) {
dlBadge.innerText = unreadFiles > 99 ? '99+' : String(unreadFiles);
dlBadge.classList.remove('hidden');
} else { dlBadge.classList.add('hidden'); }
if (unreadTexts > 0) {
txtBadge.innerText = unreadTexts > 99 ? '99+' : String(unreadTexts);
txtBadge.classList.remove('hidden');
} else { txtBadge.classList.add('hidden'); }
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
if (activeTab !== 'download') { unreadFiles += added; updateUnreadBadges(); }
}
}
renderDownloadList(incoming);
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
if (activeTab !== 'text') { unreadTexts += added; updateUnreadBadges(); }
}
}
renderTextList(incoming);
}

function updateScopeBadge() {
const t = I18N[currentLang];
const badge = document.getElementById('scopeBadge');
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
const upBtn = document.getElementById('tabUploadBtn');
const dlBtn = document.getElementById('tabDownloadBtn');
const textForm = document.getElementById('textForm');
upBtn.classList.toggle('hidden', currentScope === 'send_only');
dlBtn.classList.toggle('hidden', currentScope === 'receive_only');
textForm.classList.toggle('hidden', currentScope === 'send_only');
if (currentScope === 'send_only' && activeTab === 'upload') switchTab('download');
else if (currentScope === 'receive_only' && activeTab === 'download') switchTab('upload');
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

function markExpired() {
sessionExpired = true;
const banner = document.getElementById('expiredBanner');
banner.innerText = I18N[currentLang].expiredOneShot;
banner.classList.remove('hidden');
document.getElementById('sendTextBtn').disabled = true;
hubNotify();
}

function switchTab(tab) {
activeTab = tab;
window._zclActiveTab = tab;
document.getElementById('uploadSection').classList.toggle('hidden', tab !== 'upload');
document.getElementById('downloadSection').classList.toggle('hidden', tab !== 'download');
document.getElementById('textSection').classList.toggle('hidden', tab !== 'text');
document.getElementById('tabUploadBtn').classList.toggle('active', tab === 'upload');
document.getElementById('tabDownloadBtn').classList.toggle('active', tab === 'download');
document.getElementById('tabTextBtn').classList.toggle('active', tab === 'text');
if (tab === 'download') { unreadFiles = 0; updateUnreadBadges(); }
else if (tab === 'text') { unreadTexts = 0; updateUnreadBadges(); }
if (tab !== 'upload') fetchInfo();
}

function formatBytes(bytes) {
if (bytes === 0) return '0 B';
const k = 1024;
const sizes = ['B', 'KB', 'MB', 'GB'];
const i = Math.floor(Math.log(bytes) / Math.log(k));
return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

async function fetchInfo() {
try {
const resp = await fetch('/api/info?token=' + encodeURIComponent(token));
if (resp.status === 410) { markExpired(); return; }
if (!resp.ok) return;
const data = await resp.json();
if (data.device_name) {
peerDeviceName = data.device_name;
const t = I18N[currentLang];
if (!window.ZclHub || !window.ZclHub.isPeerSelected()) {
document.getElementById('hdrTitle').innerText = data.device_name;
document.getElementById('peerInfo').innerText = t.peer;
}
}
applyHostAppearance(data.theme, data.accent);
applyScope(data.scope, data.one_shot);
syncFilesAndUnread(data.files || []);
if (Array.isArray(data.texts)) { syncTextsAndUnread(data.texts); }
window._zclLastInfo = data;
if (window.ZclHub && window.ZclHub.initFromInfo) { window.ZclHub.initFromInfo(data); }
} catch (e) { console.error('Lỗi lấy thông tin phiên:', e); }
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

function copyTextValue(val, btn) {
const done = () => {
btn.innerText = I18N[currentLang].copied;
setTimeout(() => { btn.innerText = I18N[currentLang].copy; }, 1200);
};
if (navigator.clipboard && navigator.clipboard.writeText) {
navigator.clipboard.writeText(val).then(done).catch(() => {});
return;
}
const ta = document.createElement('textarea');
ta.value = val;
ta.style.position = 'fixed';
ta.style.opacity = '0';
document.body.appendChild(ta);
ta.select();
try { document.execCommand('copy'); done(); } catch (_) {}
document.body.removeChild(ta);
}

function renderTextList(items) {
lastTexts = items || [];
const t = I18N[currentLang];
const box = document.getElementById('textList');
box.innerHTML = '';
if (lastTexts.length === 0) {
const empty = document.createElement('div');
empty.className = 'empty-state';
empty.id = 'textEmpty';
empty.innerText = t.emptyText;
box.appendChild(empty);
return;
}
[...lastTexts].reverse().forEach((item) => {
const card = document.createElement('div');
card.className = 'text-item ' + (item.sender === 'host' ? 'from-host' : 'from-guest');
const head = document.createElement('div');
head.className = 'text-item-head';
const who = document.createElement('span');
who.innerText = item.sender === 'host' ? t.fromHost : t.fromGuest;
const copyBtn = document.createElement('button');
copyBtn.type = 'button';
copyBtn.className = 'btn-mini';
copyBtn.innerText = t.copy;
copyBtn.onclick = () => copyTextValue(item.text || '', copyBtn);
head.appendChild(who);
head.appendChild(copyBtn);
const body = document.createElement('div');
body.className = 'text-body';
appendLinkSafeText(body, item.text || '');
card.appendChild(head);
card.appendChild(body);
box.appendChild(card);
});
hubNotify();
}

async function sendText() {
const inp = document.getElementById('textInput');
const val = (inp.value || '').trim();
if (!val || sessionExpired) return;
try {
const resp = await fetch('/api/text?token=' + encodeURIComponent(token), {
method: 'POST',
headers: { 'Content-Type': 'application/json' },
body: JSON.stringify({ text: val })
});
if (resp.status === 410) { markExpired(); return; }
if (resp.ok) {
inp.value = '';
const data = await resp.json();
if (data.item && !lastTexts.some((x) => x.id === data.item.id)) {
lastTexts.push(data.item);
renderTextList(lastTexts);
}
}
} catch (e) { console.error('Lỗi gửi văn bản:', e); }
}

function renderDownloadList(files) {
lastFiles = files || [];
const t = I18N[currentLang];
const toolbar = document.getElementById('downloadToolbar');
const dlAll = document.getElementById('downloadAllBtn');
if (lastFiles.length >= 2) {
toolbar.classList.remove('hidden');
dlAll.href = '/api/download-zip?token=' + encodeURIComponent(token);
dlAll.setAttribute('download', 'teleport-files.zip');
} else { toolbar.classList.add('hidden'); }
const container = document.getElementById('downloadList');
container.innerHTML = '';
if (lastFiles.length === 0) {
const emptyEl = document.createElement('div');
emptyEl.className = 'empty-state';
emptyEl.id = 'downloadEmpty';
emptyEl.innerText = t.emptyDownload;
container.appendChild(emptyEl);
return;
}
lastFiles.forEach(f => {
const item = document.createElement('div');
item.className = 'file-item';
if (f.is_image && !f.is_dir) {
const thumb = document.createElement('img');
thumb.className = 'file-thumb';
thumb.loading = 'lazy';
thumb.alt = '';
thumb.src = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(token) + '&inline=1';
thumb.onerror = () => thumb.classList.add('hidden');
item.appendChild(thumb);
} else if (window.ZclHub && window.ZclHub.fileIcon) {
const ico = document.createElement('div');
ico.className = 'file-thumb-ico';
ico.innerHTML = window.ZclHub.fileIcon(f.is_dir);
item.appendChild(ico);
}
const details = document.createElement('div');
details.className = 'file-details';
const nameEl = document.createElement('div');
nameEl.className = 'file-name';
nameEl.title = f.name;
nameEl.innerText = f.name;
const metaEl = document.createElement('div');
metaEl.className = 'file-meta';
metaEl.innerText = f.is_dir ? (t.folderTag + ' · ' + formatBytes(f.size)) : formatBytes(f.size);
details.appendChild(nameEl);
details.appendChild(metaEl);
const link = document.createElement('a');
link.className = 'btn-action';
link.href = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(token);
link.setAttribute('download', f.is_dir ? (f.name + '.zip') : f.name);
link.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>`;
const btnText = document.createElement('span');
btnText.innerText = f.is_dir ? (t.downloadBtn + ' (.zip)') : t.downloadBtn;
link.appendChild(btnText);
item.appendChild(details);
item.appendChild(link);
container.appendChild(item);
});
hubNotify();
}

const UPLOAD_CONCURRENCY = 4;
const uploadQueue = [];
let uploadSeq = 0;
let batchSeq = 0;
let activeUploads = 0;
let batchStartTime = 0;

function formatEta(sec) {
const s = Math.max(1, Math.round(sec));
if (s < 60) return s + 's';
const m = Math.floor(s / 60);
const r = s % 60;
return m + 'm ' + r + 's';
}

function updateBatchProgress() {
const box = document.getElementById('batchBox');
const active = uploadQueue.filter((e) => e.status !== 'canceled');
if (active.length <= 1 && !active.some((e) => e.status === 'uploading' || e.status === 'queued')) {
if (active.length === 0) box.classList.add('hidden');
return;
}
box.classList.remove('hidden');
let total = 0;
let done = 0;
for (const e of active) { total += e.total; done += e.status === 'done' ? e.total : e.loaded; }
const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 100;
document.getElementById('batchFill').style.width = pct + '%';
const t = I18N[currentLang];
document.getElementById('batchLabel').innerText = t.batchProgress
.replace('{percent}', pct)
.replace('{done}', formatBytes(done))
.replace('{total}', formatBytes(total));
const etaEl = document.getElementById('batchEta');
const elapsed = batchStartTime > 0 ? (Date.now() - batchStartTime) / 1000 : 0;
const speed = elapsed > 0.2 ? done / elapsed : 0;
const remain = total - done;
etaEl.innerText = (remain > 0 && speed > 0) ? t.etaLeft.replace('{eta}', formatEta(remain / speed)) : '';
}

function createUploadEntry(file, batchId) {
const relPath = file._relPath || file.webkitRelativePath || '';
const list = document.getElementById('uploadList'), item = document.createElement('div');
item.className = 'file-item';
const details = document.createElement('div'); details.className = 'file-details';
const nameEl = document.createElement('div'); nameEl.className = 'file-name'; nameEl.innerText = relPath || file.name;
const metaEl = document.createElement('div'); metaEl.className = 'file-meta';
const progressBg = document.createElement('div'); progressBg.className = 'progress-bar-bg';
const progressFill = document.createElement('div'); progressFill.className = 'progress-bar-fill';
progressBg.appendChild(progressFill);
details.append(nameEl, metaEl, progressBg);
const statusEl = document.createElement('div'); statusEl.className = 'file-actions';
item.append(details, statusEl);
list.prepend(item);
const entry = { uid: ++uploadSeq, batchId: batchId || '', file, relPath, status: 'queued', loaded: 0, total: file.size || 0, xhr: null, itemEl: item, metaEl, fillEl: progressFill, statusEl, lastErr: '' };
renderEntryState(entry);
return entry;
}

function renderEntryState(entry) {
const t = I18N[currentLang];
const sizeStr = formatBytes(entry.total);
entry.statusEl.innerHTML = '';
if (entry.status === 'queued') {
entry.fillEl.style.width = '0%';
entry.fillEl.style.background = 'var(--accent-strong)';
entry.metaEl.innerText = sizeStr + ' · ' + t.waiting;
const cancelBtn = document.createElement('button');
cancelBtn.type = 'button';
cancelBtn.className = 'btn-mini';
cancelBtn.innerText = t.cancelBtn;
cancelBtn.onclick = () => cancelUploadEntry(entry);
entry.statusEl.appendChild(cancelBtn);
} else if (entry.status === 'uploading') {
entry.fillEl.style.background = 'var(--accent-strong)';
const cancelBtn = document.createElement('button');
cancelBtn.type = 'button';
cancelBtn.className = 'btn-mini';
cancelBtn.innerText = t.cancelBtn;
cancelBtn.onclick = () => cancelUploadEntry(entry);
entry.statusEl.appendChild(cancelBtn);
} else if (entry.status === 'done') {
entry.fillEl.style.width = '100%';
entry.fillEl.style.background = 'var(--success)';
entry.metaEl.innerText = sizeStr + ' · ' + t.completed;
entry.statusEl.innerHTML = '<span class="badge badge-success">✓</span>';
} else if (entry.status === 'canceled' || entry.status === 'error') {
entry.fillEl.style.background = entry.status === 'canceled' ? 'var(--muted)' : 'var(--danger)';
const note = entry.status === 'canceled' ? t.canceled : t.failed.replace('{err}', entry.lastErr || '?');
entry.metaEl.innerText = sizeStr + ' · ' + note;
const retryBtn = document.createElement('button');
retryBtn.type = 'button';
retryBtn.className = 'btn-mini';
retryBtn.innerText = t.retryBtn;
retryBtn.onclick = () => retryUploadEntry(entry);
entry.statusEl.appendChild(retryBtn);
}
updateBatchProgress();
hubNotify();
}

function refreshUploadTexts() {
uploadQueue.forEach((entry) => { if (entry.status !== 'uploading') renderEntryState(entry); });
updateBatchProgress();
}

function cancelUploadEntry(entry) {
if (entry.status === 'uploading' && entry.xhr) {
entry.status = 'canceled';
entry.xhr.abort();
} else if (entry.status === 'queued') {
entry.status = 'canceled';
renderEntryState(entry);
}
}

function retryUploadEntry(entry) {
if (activeUploads === 0 && !uploadQueue.some((e) => e.status === 'uploading')) batchStartTime = Date.now();
entry.status = 'queued'; entry.loaded = 0; entry.lastErr = ''; renderEntryState(entry); processUploadQueue();
}
function handleFilesSelected(files) {
if (activeUploads === 0 && !uploadQueue.some((e) => e.status === 'queued' || e.status === 'uploading')) batchStartTime = Date.now();
const batchId = files && files.length >= 3 ? ('b-' + (++batchSeq)) : '';
for (let i = 0; i < files.length; i++) uploadQueue.push(createUploadEntry(files[i], batchId));
updateBatchProgress(); processUploadQueue();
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
if (dt.files && dt.files.length > 0) window.ZclHub.sendFiles(dt.files);
return;
}
if (currentScope === 'send_only') return;
if (activeTab !== 'upload') switchTab('upload');
const items = dt.items;
if (items && items.length > 0 && items[0].webkitGetAsEntry) {
const droppedFiles = [];
const entries = [];
for (let i = 0; i < items.length; i++) {
const entry = items[i].webkitGetAsEntry();
if (entry) entries.push(entry);
}
for (const entry of entries) {
const files = await readEntryFiles(entry, '');
droppedFiles.push(...files);
}
if (droppedFiles.length > 0) { handleFilesSelected(droppedFiles); return; }
}
if (dt.files && dt.files.length > 0) { handleFilesSelected(dt.files); }
}

const dropZone = document.getElementById('dropZone');
const winOverlay = document.getElementById('windowDropOverlay');
dropZone.addEventListener('dragover', (e) => {
e.preventDefault();
e.stopPropagation();
if (currentScope !== 'send_only') dropZone.classList.add('dragover');
});
dropZone.addEventListener('dragleave', () => { dropZone.classList.remove('dragover'); });
dropZone.addEventListener('drop', async (e) => {
e.preventDefault();
e.stopPropagation();
dropZone.classList.remove('dragover');
winOverlay.classList.add('hidden');
await handleDroppedDataTransfer(e.dataTransfer);
});

window.addEventListener('dragover', (e) => {
const canPeer = !(window.ZclHub && window.ZclHub.canSendFiles && !window.ZclHub.canSendFiles());
if (currentScope === 'send_only' || sessionExpired || !canPeer) return;
if (e.dataTransfer && e.dataTransfer.types && e.dataTransfer.types.includes('Files')) {
e.preventDefault();
dropZone.classList.add('dragover');
winOverlay.classList.remove('hidden');
}
});
window.addEventListener('dragleave', (e) => {
if (e.target === document.documentElement || e.clientX <= 0 || e.clientY <= 0) {
dropZone.classList.remove('dragover');
winOverlay.classList.add('hidden');
}
});
window.addEventListener('drop', async (e) => {
winOverlay.classList.add('hidden');
if (!e.dataTransfer || !e.dataTransfer.files || e.dataTransfer.files.length === 0) return;
e.preventDefault();
dropZone.classList.remove('dragover');
await handleDroppedDataTransfer(e.dataTransfer);
});

function pasteFilename(file) {
if (file.name && file.name !== 'image.png' && file.name !== 'blob') return file;
const d = new Date();
const pad = (n) => String(n).padStart(2, '0');
const stamp = d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '-' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds());
const ext = (file.type && file.type.includes('/')) ? file.type.split('/')[1].replace(/[^a-z0-9]/gi, '') : 'png';
return new File([file], 'clipboard-' + stamp + '.' + (ext || 'png'), { type: file.type || 'image/png' });
}

document.addEventListener('paste', (e) => {
if (currentScope === 'send_only' || sessionExpired) return;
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
if (window.ZclHub && window.ZclHub.isPeerSelected && window.ZclHub.isPeerSelected()) {
if (!window.ZclHub.canSendFiles || window.ZclHub.canSendFiles()) window.ZclHub.sendFiles(files);
return;
}
if (activeTab !== 'upload') switchTab('upload');
handleFilesSelected(files);
});

function processUploadQueue() {
while (activeUploads < UPLOAD_CONCURRENCY) {
const next = uploadQueue.find((e) => e.status === 'queued');
if (!next) break;
activeUploads++;
uploadFile(next).finally(() => { activeUploads--; processUploadQueue(); });
}
updateBatchProgress();
}
function uploadFile(entry) {
if (entry.status === 'canceled') return Promise.resolve();
entry.status = 'uploading'; renderEntryState(entry);
return new Promise((resolve) => {
const file = entry.file, relPath = entry.relPath, xhr = new XMLHttpRequest(), startTime = Date.now();
entry.xhr = xhr;
xhr.upload.onprogress = function(e) {
if (e.lengthComputable && entry.status === 'uploading') {
entry.loaded = e.loaded;
const percent = e.total > 0 ? Math.round((e.loaded / e.total) * 100) : 100;
entry.fillEl.style.width = percent + '%';
const elapsedSec = (Date.now() - startTime) / 1000;
const speed = elapsedSec > 0 ? formatBytes(e.loaded / elapsedSec) + '/s' : '';
entry.metaEl.innerText = formatBytes(entry.total) + ' · ' + I18N[currentLang].uploading.replace('{percent}', percent).replace('{speed}', speed);
updateBatchProgress(); hubNotify();
}
};
xhr.onload = function() {
entry.xhr = null;
if (xhr.status >= 200 && xhr.status < 300) {
entry.loaded = entry.total; entry.status = 'done';
if (!uploadQueue.some((e) => e.status === 'queued' || e.status === 'uploading')) playSfx('done');
} else { entry.status = 'error'; entry.lastErr = xhr.statusText || String(xhr.status); playSfx('err'); }
renderEntryState(entry); resolve();
};
xhr.onerror = function() {
entry.xhr = null;
if (entry.status !== 'canceled') { entry.status = 'error'; entry.lastErr = 'Network'; playSfx('err'); }
renderEntryState(entry);
resolve();
};
xhr.onabort = function() { entry.xhr = null; entry.status = 'canceled'; renderEntryState(entry); resolve(); };
let targetUrl = '/api/upload?name=' + encodeURIComponent(file.name) + '&token=' + encodeURIComponent(token);
if (relPath && relPath.includes('/')) { targetUrl += '&rel_path=' + encodeURIComponent(relPath); }
xhr.open('POST', targetUrl, true);
xhr.setRequestHeader('Content-Type', 'application/octet-stream');
xhr.send(file);
});
}

function connectEvents() {
if (!window.EventSource) return;
const es = new EventSource('/api/events?token=' + encodeURIComponent(token));
const onInit = (ev) => {
try {
const payload = JSON.parse(ev.data);
if (payload.scope || typeof payload.one_shot === 'boolean') applyScope(payload.scope, payload.one_shot);
if (payload.files) syncFilesAndUnread(payload.files);
if (Array.isArray(payload.texts)) syncTextsAndUnread(payload.texts);
} catch (_) {}
};
const onFiles = (ev) => {
try {
const payload = JSON.parse(ev.data);
if (payload.files) syncFilesAndUnread(payload.files);
} catch (_) {}
};
const onText = (ev) => {
try {
const payload = JSON.parse(ev.data);
if (payload.item && !lastTexts.some((x) => x.id === payload.item.id)) syncTextsAndUnread([...lastTexts, payload.item]);
} catch (_) {}
};
es.addEventListener('init', (ev) => { onInit(ev); try { if (window.ZclHub) window.ZclHub.onEvent('init', JSON.parse(ev.data)); } catch (_) {} });
es.addEventListener('files_updated', onFiles);
es.addEventListener('text_message', onText);
es.addEventListener('session_expired', () => markExpired());
['peers','pair_request','pair_updated','peer_text','relay_offer','relay_ready','relay_done','relay_error'].forEach((t) => {
es.addEventListener(t, (ev) => { try { if (window.ZclHub) window.ZclHub.onEvent(t, JSON.parse(ev.data)); } catch (_) {} });
});
}

window.ZclGuest = { getToken: () => token, getLang: () => currentLang, formatBytes, appendLinkSafeText, copyTextValue, playSfx, getHostState: () => ({ files: lastFiles, texts: lastTexts, uploads: uploadQueue, scope: currentScope, expired: sessionExpired }), sendHostText: (v) => { document.getElementById('textInput').value = v; return sendText(); }, cancelUpload: cancelUploadEntry, retryUpload: retryUploadEntry, i18n: () => I18N[currentLang] };
updateTexts();
fetchInfo();
connectEvents();
</script>
</body>
</html>
"""

WEB_GUEST_PIN_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="theme-color" content="#141416">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="ZCL Teleport">
  <link rel="icon" type="image/svg+xml" href="/logo.svg">
  <link rel="apple-touch-icon" href="/icon-192.png">
  <link rel="manifest" href="/manifest.webmanifest">
  <title>ZCL Teleport</title>
  <style>
    :root{--surface:#FAF7F2;--raised:#FFFFFF;--sidebar:#F4EFEA;--selected:#E8E0D5;--border:#E6DFD5;--border-strong:#786958;--text:#241E1A;--muted:#665B4E;--danger:#B5384D;--danger-bg:#FDECEE;--accent:#BFEBD9;--accent-hover:#AEE3CD;--accent-pressed:#9DDBC1;--accent-text:#0B5E47;--accent-strong:#1E7F61;}
    @media (prefers-color-scheme:dark){
      :root:not([data-theme="light"]){--surface:#141416;--raised:#1D1D20;--sidebar:#0F0F11;--selected:#2B2B2F;--border:#2D2D32;--border-strong:#7A7A82;--text:#F0F0F2;--muted:#B0B0B8;--danger:#FDAAB3;--danger-bg:#381E23;--accent:#2B5A4A;--accent-hover:#25503F;--accent-pressed:#204636;--accent-text:#A3E6CB;--accent-strong:#5CC9A0;}
    }
    :root[data-theme="dark"]{--surface:#141416;--raised:#1D1D20;--sidebar:#0F0F11;--selected:#2B2B2F;--border:#2D2D32;--border-strong:#7A7A82;--text:#F0F0F2;--muted:#B0B0B8;--danger:#FDAAB3;--danger-bg:#381E23;--accent:#2B5A4A;--accent-hover:#25503F;--accent-pressed:#204636;--accent-text:#A3E6CB;--accent-strong:#5CC9A0;}
    *{box-sizing:border-box;margin:0;padding:0;}
    body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:var(--surface);color:var(--text);min-height:100vh;display:flex;align-items:center;justify-content:center;padding:16px;}
    :focus-visible{outline:2px solid var(--text);outline-offset:2px;}
    .box{width:100%;max-width:390px;background:var(--raised);border:1px solid var(--border);border-radius:12px;padding:24px;}
    .top{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px;}
    .brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:1.05rem;}
    .brand img{width:28px;height:28px;border-radius:7px;}
    .lang{background:var(--sidebar);border:1px solid var(--border-strong);color:var(--text);padding:4px 10px;border-radius:6px;font-size:0.8rem;font-weight:600;cursor:pointer;}
    .lang:hover{background:var(--selected);}
    h2{font-size:1.12rem;margin-bottom:6px;}
    p{font-size:0.88rem;color:var(--muted);margin-bottom:16px;line-height:1.45;}
    input{width:100%;padding:12px;font-size:1.4rem;letter-spacing:0.22em;text-align:center;font-family:ui-monospace,Consolas,monospace;font-weight:700;border:1px solid var(--border-strong);border-radius:8px;background:var(--surface);color:var(--text);margin-bottom:12px;}
    input:focus{outline:2px solid var(--accent-strong);border-color:transparent;}
    .btn{width:100%;padding:10px;border:2px solid var(--accent-strong);border-radius:6px;background:var(--accent);color:var(--accent-text);font-weight:600;font-size:0.95rem;cursor:pointer;}
    .btn:hover:not(:disabled){background:var(--accent-hover);}
    .btn:active:not(:disabled){background:var(--accent-pressed);}
    .btn:disabled{opacity:0.6;cursor:default;}
    .err{color:var(--danger);background:var(--danger-bg);border:1px solid var(--danger);border-radius:8px;padding:8px 10px;font-size:0.84rem;margin-top:12px;text-align:center;}
    .err:empty{display:none;}
  </style>
</head>
<body>
  <div class="box">
    <div class="top">
      <div class="brand">
        <img src="/logo.svg" alt="ZCL Teleport" width="28" height="28">
        <span>ZCL Teleport</span>
      </div>
      <button type="button" class="lang" id="langBtn" onclick="toggleLang()">EN</button>
    </div>
    <h2 id="titleText">Nhập mã PIN 6 số</h2>
    <p id="subText">Xem mã PIN trên cửa sổ ZCL Teleport ở máy đang chia sẻ để kết nối an toàn trong mạng nội bộ.</p>
    <form onsubmit="return submitPin(event)">
      <input id="pinInput" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="000 000" autofocus>
      <button type="submit" class="btn" id="submitBtn">Kết nối</button>
    </form>
    <div class="err" id="errText"></div>
  </div>
  <script>
    try{const t=localStorage.getItem('zcl_theme');if(t==='light'||t==='dark')document.documentElement.dataset.theme=t;}catch(_){}
    let lang = (() => { try { const s = localStorage.getItem('zcl_lang'); if (s === 'vi' || s === 'en') return s; } catch (_) {} return (navigator.language || '').toLowerCase().startsWith('vi') ? 'vi' : 'en'; })();
    const T = {
      vi: { btn:'EN', title:'Nhập mã PIN 6 số', sub:'Xem mã PIN trên cửa sổ ZCL Teleport ở máy đang chia sẻ để kết nối an toàn trong mạng nội bộ.', go:'Kết nối', empty:'Vui lòng nhập đủ 6 chữ số PIN.', wrong:'Mã PIN không đúng.', locked:'Nhập sai quá nhiều lần. Vui lòng thử lại sau.', net:'Không kết nối được tới máy chia sẻ.' },
      en: { btn:'VI', title:'Enter 6-digit PIN', sub:'Check the PIN shown in ZCL Teleport on the sharing computer to connect over your local network.', go:'Connect', empty:'Please enter the 6-digit PIN.', wrong:'Incorrect PIN.', locked:'Too many failed attempts. Please try again later.', net:'Cannot reach the host computer.' }
    };
    const pinEl = document.getElementById('pinInput');
    pinEl.addEventListener('input', () => {
      const d = (pinEl.value || '').replace(/\\D/g, '').slice(0, 6);
      pinEl.value = d.length > 3 ? (d.slice(0, 3) + ' ' + d.slice(3)) : d;
    });
    function renderTexts() {
      const t = T[lang];
      document.documentElement.lang = lang;
      document.getElementById('langBtn').innerText = t.btn;
      document.getElementById('titleText').innerText = t.title;
      document.getElementById('subText').innerText = t.sub;
      document.getElementById('submitBtn').innerText = t.go;
    }
    function toggleLang() { lang = lang === 'vi' ? 'en' : 'vi'; try { localStorage.setItem('zcl_lang', lang); } catch (_) {} renderTexts(); }
    async function submitPin(ev) {
      ev.preventDefault();
      const btn = document.getElementById('submitBtn');
      if (btn.disabled) return false;
      const t = T[lang];
      const err = document.getElementById('errText');
      const raw = (pinEl.value || '').replace(/[\\s-]/g, '');
      if (raw.length < 6) { err.innerText = t.empty; return false; }
      err.innerText = '';
      btn.disabled = true;
      try {
        const resp = await fetch('/api/auth', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ pin: raw }) });
        if (resp.ok) { window.location.replace('/'); return false; }
        err.innerText = resp.status === 429 ? t.locked : t.wrong;
      } catch (_) {
        err.innerText = t.net;
      } finally {
        btn.disabled = false;
      }
      return false;
    }
    renderTexts();
  </script>
</body>
</html>
"""
