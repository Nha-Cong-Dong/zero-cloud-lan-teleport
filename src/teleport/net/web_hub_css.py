# ruff: noqa: E501
"""Stylesheet bố cục 2 cột (/hub.css) cho Web LAN Hub."""

from __future__ import annotations

WEB_HUB_CSS = """
*{-webkit-tap-highlight-color:transparent;}
button,a,header,.btn-action,.btn-select-secondary,.btn-mini,.hdr-icon-btn,.hdr-text-btn,.badge,.empty-state,.hub-sidebar,.hub-peer-card,.hub-host-bar,.hub-composer,.hub-attach-btn,.hub-copy-ico,.hub-icon-mini,.hub-pill,.hub-group-thumbs,.hub-group-actions,.file-meta{-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;}
input,textarea,.text-body,.hub-text-bubble .text-body,.hub-code,.file-name{-webkit-user-select:text;user-select:text;}
html{font-size:15px;}
html,body{overflow-x:clip;}
::-webkit-scrollbar{width:6px;height:6px;}
::-webkit-scrollbar-button{display:none;width:0;height:0;}
::-webkit-scrollbar-track,::-webkit-scrollbar-corner{background:transparent;}
::-webkit-scrollbar-thumb{background:transparent;border-radius:999px;border:1px solid transparent;background-clip:content-box;transition:background-color 0.2s ease;}
.is-scrolling::-webkit-scrollbar-thumb,::-webkit-scrollbar-thumb:active{background:var(--scroll-thumb);}
::-webkit-scrollbar-thumb:hover{background:var(--scroll-thumb-hover);}
@supports not selector(::-webkit-scrollbar){
  .hub-feed,.hub-sidebar,.hub-modal-body,.hub-composer textarea,html,body{scrollbar-width:thin;scrollbar-color:transparent transparent;}
  .is-scrolling{scrollbar-color:var(--scroll-thumb) transparent;}
}
@media (hover: none), (max-width: 767px){
  ::-webkit-scrollbar{width:0;height:0;display:none;}
  .hub-feed,.hub-sidebar,.hub-modal-body,.hub-composer textarea,html,body{scrollbar-width:none;}
}
.app-shell{width:100%;display:flex;flex-direction:column;}
.container{width:100%;display:flex;flex-direction:column;min-height:100vh;background:var(--surface);}
header{display:flex;justify-content:space-between;align-items:center;padding:10px 18px;min-height:60px;background:var(--surface);border-bottom:1px solid var(--border);gap:10px;min-width:0;max-width:100%;flex-shrink:0;}
header .brand{display:flex;align-items:center;gap:10px;flex:1;min-width:0;overflow:hidden;}
header .hdr-meta{flex:1;min-width:0;}
.brand-logo{width:32px;height:32px;border-radius:var(--radius-card);flex-shrink:0;display:block;}
header .brand h1{font-size:1.06rem;font-weight:700;letter-spacing:-0.015em;display:flex;align-items:center;gap:6px;flex-wrap:nowrap;min-width:0;}
#hdrTitle{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block;}
#scopeBadge{flex-shrink:0;}
.peer-row{display:flex;align-items:center;gap:6px;font-size:0.82rem;color:var(--muted);}
#peerInfo{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;}
.hdr-actions{display:flex;align-items:center;gap:4px;flex-shrink:0;}
.hdr-icon-btn,.hdr-text-btn{position:relative;background:transparent;border:1px solid transparent;color:var(--text);height:36px;border-radius:var(--radius-control);cursor:pointer;font-size:0.86rem;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:6px;transition:background-color 0.12s,color 0.12s;}
.hdr-icon-btn{width:36px;padding:0;}
.hdr-text-btn{padding:0 10px;}
.hdr-icon-btn:hover,.hdr-text-btn:hover{background:var(--selected);}
#hdrUnpairBtn:hover{color:var(--danger);background:var(--danger-bg);}
.drawer-dot{position:absolute;top:6px;right:6px;width:8px;height:8px;border-radius:50%;background:var(--danger);border:2px solid var(--surface);}
.hdr-menu-wrap{position:relative;display:flex;align-items:center;}
.hdr-more-btn{display:none;}
.hdr-menu-items{display:flex;align-items:center;gap:4px;}
.hdr-menu-label{display:none;}
.hub-sidebar{background:var(--sidebar);border-right:1px solid var(--border);padding:0;display:flex;flex-direction:column;gap:0;overflow:hidden;}
.hub-brand-bar{display:flex;align-items:center;gap:10px;padding:16px 16px 12px;font-weight:700;font-size:1.08rem;letter-spacing:-0.015em;}
.hub-brand-bar img{width:32px;height:32px;border-radius:var(--radius-card);display:block;flex-shrink:0;}
.hub-sec-label{font-size:0.8rem;font-weight:600;color:var(--muted);padding:6px 6px 4px;}
.hub-peer-list{display:flex;flex-direction:column;gap:4px;overflow-y:auto;flex:1;min-height:0;padding:0 12px 12px;}
.hub-peer-card{width:100%;text-align:left;background:transparent;border:1px solid transparent;border-radius:var(--radius-card);padding:10px 12px;cursor:pointer;display:flex;align-items:center;gap:12px;color:var(--text);transition:background-color 0.12s,border-color 0.12s;}
.hub-peer-card:hover,.hub-peer-card.active{background:var(--selected);}
.hub-av-wrap{position:relative;width:38px;height:38px;flex-shrink:0;}
.hub-av{width:38px;height:38px;border-radius:50%;background:var(--raised);color:var(--muted);display:flex;align-items:center;justify-content:center;font-weight:700;border:1px solid var(--border);}
.hub-av-lg{width:56px;height:56px;border-radius:50%;background:var(--raised);color:var(--muted);display:flex;align-items:center;justify-content:center;border:1px solid var(--border);}
.hub-av-lg .zcl-ico{width:26px;height:26px;}
.hdr-avatar{position:relative;width:36px;height:36px;border-radius:50%;background:var(--raised);color:var(--muted);display:flex;align-items:center;justify-content:center;border:1px solid var(--border);flex-shrink:0;}
.hub-dot{position:absolute;right:-1px;bottom:-1px;width:10px;height:10px;border-radius:50%;background:var(--success);border:2px solid var(--sidebar);}
.hub-dot.offline{background:var(--offline);}
.hub-peer-card.active .hub-dot{border-color:var(--selected);}
.hdr-avatar .hub-dot{border-color:var(--surface);}
.hub-dot-inline{width:8px;height:8px;border-radius:50%;background:var(--success);flex-shrink:0;}
.hub-peer-info{min-width:0;flex:1;}
.hub-peer-name{font-weight:600;font-size:0.95rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hub-peer-sub{font-size:0.82rem;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hub-pill{font-size:0.74rem;font-weight:700;padding:2px 8px;border-radius:10px;background:var(--raised);border:1px solid var(--border);color:var(--text);flex-shrink:0;}
.hub-pill.unread{background:var(--danger);color:var(--danger-bg);border-color:transparent;animation:hubNotifyPulse 0.9s ease-in-out 2;}
@keyframes hubNotifyPulse{0%{box-shadow:0 0 0 0 color-mix(in srgb, var(--accent-strong) 45%, transparent);}60%{box-shadow:0 0 0 6px transparent;}100%{box-shadow:0 0 0 0 transparent;}}
.hub-peer-card.has-new{border-color:var(--accent-strong);animation:hubNotifyPulse 0.9s ease-in-out 2;}
.hub-empty{font-size:0.84rem;color:var(--muted);padding:10px 8px;line-height:1.45;}
.hub-my-box{margin-top:auto;min-height:60px;padding:10px 16px;border-top:1px solid var(--border);display:flex;flex-direction:column;justify-content:center;gap:6px;}
.hub-my-row{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:0.9rem;}
.hub-my-left{display:flex;align-items:center;gap:8px;min-width:0;flex:1;}
.hub-my-name{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hub-icon-mini{width:32px;height:32px;padding:0;border-radius:var(--radius-control);background:transparent;border:1px solid transparent;color:var(--muted);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;}
.hub-icon-mini:hover{background:var(--selected);color:var(--text);}
.hub-edit-row{display:flex;gap:6px;align-items:center;}
.hub-edit-row input{flex:1;min-width:0;padding:6px 9px;border:1px solid var(--border-strong);border-radius:var(--radius-control);background:var(--surface);color:var(--text);font-size:0.88rem;}
.hub-backdrop{position:fixed;inset:0;background:rgba(0,0,0,0.48);z-index:110;}
.hub-peer-pane{flex:1;min-height:0;display:flex;flex-direction:column;}
.hub-pair-wrap{flex:1;display:flex;align-items:center;justify-content:center;padding:20px;}
.hub-pair-box{width:100%;max-width:420px;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-block);padding:28px 22px;text-align:center;display:flex;flex-direction:column;align-items:center;gap:12px;}
.hub-pair-title{font-size:1.12rem;font-weight:700;}
.hub-pair-desc{font-size:0.9rem;color:var(--muted);line-height:1.45;}
.hub-code{font-family:ui-monospace,Consolas,monospace;font-size:1.85rem;font-weight:700;letter-spacing:0.18em;padding:10px 20px;border-radius:var(--radius-card);background:var(--surface);border:1px solid var(--border-strong);color:var(--accent-strong);}
.hub-feed{flex:1;min-height:0;overflow-y:auto;padding:18px 24px 28px;display:flex;flex-direction:column;gap:0;}
.hub-feed .empty-state{margin:auto;}
.hub-time-sep{align-self:center;text-align:center;font-size:0.78rem;color:var(--muted);padding:6px 8px 4px;line-height:1.3;user-select:none;}
.hub-text-row{display:flex;align-items:center;gap:6px;max-width:min(calc(62% + 34px),100%);}
.hub-text-row.mine{align-self:flex-end;flex-direction:row-reverse;}
.hub-text-row.theirs{align-self:flex-start;}
.hub-text-bubble{max-width:62%;padding:9px 15px;border-radius:20px;border:1px solid var(--msg-in-border);word-break:break-word;overflow-wrap:anywhere;}
.hub-text-row .hub-text-bubble{flex:0 1 auto;min-width:0;max-width:none;}
.hub-text-bubble.mine{align-self:flex-end;background:var(--msg-out-bg);color:var(--msg-out-text);border-color:transparent;}
.hub-text-bubble.theirs{align-self:flex-start;background:var(--bubble-in);color:var(--text);border-color:var(--msg-in-border);}
.hub-text-bubble .text-body{line-height:1.42;font-size:0.95rem;white-space:pre-wrap;}
.hub-text-bubble .text-body a{color:var(--accent-text);text-decoration:underline;}
.hub-text-bubble.mine .text-body a{color:var(--msg-out-link);}
.hub-copy-ico{width:28px;height:28px;padding:0;border-radius:50%;background:var(--raised);border:1px solid var(--border);color:var(--muted);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;opacity:0;pointer-events:none;transition:background-color 0.12s,border-color 0.12s,color 0.12s,opacity 0.12s;}
.hub-copy-ico .zcl-ico{width:15px;height:15px;}
.hub-text-row:hover .hub-copy-ico,.hub-text-row:focus-within .hub-copy-ico,.hub-copy-ico:focus-visible,.hub-copy-ico.copied{opacity:1;pointer-events:auto;}
.hub-copy-ico:hover{background:var(--selected);border-color:var(--border-strong);color:var(--text);}
.hub-copy-ico.copied{color:var(--accent-strong);border-color:var(--accent-strong);}
@media (hover: none){.hub-copy-ico{opacity:0.78;pointer-events:auto;}}
.hub-msg-row{display:flex;align-items:center;gap:6px;max-width:min(calc(62% + 96px),100%);}
.hub-msg-row.mine{align-self:flex-end;flex-direction:row-reverse;}
.hub-msg-row.theirs{align-self:flex-start;}
.hub-bubble-file{min-width:216px;max-width:min(380px,72vw);width:fit-content;background:var(--bubble-in);border:1px solid var(--msg-in-border);border-radius:var(--radius-bubble);padding:9px 12px;display:flex;align-items:center;gap:10px;}
.hub-bubble-file.mine{align-self:flex-end;background:var(--msg-out-bg);color:var(--msg-out-text);border-color:transparent;border-bottom-right-radius:var(--radius-tail);}
.hub-bubble-file.mine .file-meta{color:color-mix(in srgb,var(--msg-out-text) 72%,transparent);}
.hub-bubble-file.mine .hub-file-ico{color:color-mix(in srgb,var(--msg-out-text) 78%,transparent);}
.hub-bubble-file.theirs{align-self:flex-start;border-bottom-left-radius:var(--radius-tail);}
.hub-bubble-file.error{border:2px solid var(--danger);background:var(--danger-bg);color:var(--text);}
.hub-bubble-file.error .file-meta{color:var(--danger);}
.hub-file-ico{width:20px;height:20px;display:flex;align-items:center;justify-content:center;flex-shrink:0;color:var(--muted);}
.hub-file-ico .zcl-ico{width:20px;height:20px;}
.hub-thumb-btn{padding:0;border:none;background:transparent;cursor:pointer;border-radius:var(--radius-control);flex-shrink:0;display:inline-flex;overflow:hidden;}
.hub-photo-block{display:flex;align-items:center;gap:6px;max-width:min(calc(62% + 96px),94%);}
.hub-photo-block.theirs{align-self:flex-start;}
.hub-photo-block.mine{align-self:flex-end;flex-direction:row-reverse;}
.hub-photo-single{position:relative;padding:0;border:none;background:var(--raised);border-radius:14px;overflow:hidden;cursor:pointer;display:block;width:264px;height:176px;max-width:min(264px,72vw);line-height:0;flex-shrink:0;}
.hub-photo-single img,.hub-photo-single video{display:block;width:100%;height:100%;object-fit:cover;background:#1f1e1c;}
.hub-photo-grid{display:flex;flex-direction:column;gap:4px;max-width:min(580px,74vw);}
.hub-photo-row{display:flex;gap:4px;width:100%;}
.hub-photo-tile{position:relative;padding:0;border:none;border-radius:12px;overflow:hidden;background:var(--raised);cursor:pointer;display:block;flex:1 1 0;min-width:0;}
.hub-photo-tile img,.hub-photo-tile video{width:100%;height:100%;object-fit:cover;display:block;background:#1f1e1c;}
.hub-file-card,.hub-photo-tile.is-file-tile{--fc-bg:#F4F3F0;--fc-bd:#DDDBD5;--fc-badge-bg:#E6E4DE;--fc-badge-fg:#5A574E;}
.hub-file-card[data-cat="pdf"],.hub-photo-tile.is-file-tile[data-cat="pdf"]{--fc-bg:#FDF0F0;--fc-bd:#F4C8C8;--fc-badge-bg:#F8D8D8;--fc-badge-fg:#A33030;}
.hub-file-card[data-cat="doc"],.hub-photo-tile.is-file-tile[data-cat="doc"]{--fc-bg:#EFF4FC;--fc-bd:#C8DAF4;--fc-badge-bg:#D6E5FA;--fc-badge-fg:#2658A8;}
.hub-file-card[data-cat="sheet"],.hub-photo-tile.is-file-tile[data-cat="sheet"]{--fc-bg:#EEF8F2;--fc-bd:#C2E5D0;--fc-badge-bg:#D2F0DE;--fc-badge-fg:#1F7244;}
.hub-file-card[data-cat="slide"],.hub-photo-tile.is-file-tile[data-cat="slide"]{--fc-bg:#FDF3EB;--fc-bd:#F5D4B8;--fc-badge-bg:#FCE4CE;--fc-badge-fg:#B25014;}
.hub-file-card[data-cat="archive"],.hub-photo-tile.is-file-tile[data-cat="archive"]{--fc-bg:#FBF6E9;--fc-bd:#ECDAA8;--fc-badge-bg:#F5E8C0;--fc-badge-fg:#8A6312;}
.hub-file-card[data-cat="audio"],.hub-photo-tile.is-file-tile[data-cat="audio"]{--fc-bg:#F6F0FA;--fc-bd:#DFC9EE;--fc-badge-bg:#EBDCF6;--fc-badge-fg:#7339A3;}
.hub-file-card[data-cat="code"],.hub-photo-tile.is-file-tile[data-cat="code"]{--fc-bg:#F1F4F8;--fc-bd:#D2DCE7;--fc-badge-bg:#E0E8F1;--fc-badge-fg:#3C5370;}
.hub-file-card[data-cat="svg"],.hub-photo-tile.is-file-tile[data-cat="svg"]{--fc-bg:#F3F2FC;--fc-bd:#D5D2F5;--fc-badge-bg:#E4E2FA;--fc-badge-fg:#4B43A8;}
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]) .hub-file-card,:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile{--fc-bg:#252421;--fc-bd:#3F3D37;--fc-badge-bg:#36342F;--fc-badge-fg:#C4C0B6;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="pdf"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="pdf"]{--fc-bg:#2E1E20;--fc-bd:#5A3438;--fc-badge-bg:#4A282C;--fc-badge-fg:#F29999;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="doc"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="doc"]{--fc-bg:#1D2534;--fc-bd:#324462;--fc-badge-bg:#283854;--fc-badge-fg:#8DB8F8;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="sheet"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="sheet"]{--fc-bg:#1B2B23;--fc-bd:#2E4F3D;--fc-badge-bg:#244232;--fc-badge-fg:#7ED6A4;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="slide"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="slide"]{--fc-bg:#2F231A;--fc-bd:#59402B;--fc-badge-bg:#4B3422;--fc-badge-fg:#F4AE7A;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="archive"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="archive"]{--fc-bg:#2C2619;--fc-bd:#544729;--fc-badge-bg:#453A21;--fc-badge-fg:#E8C468;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="audio"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="audio"]{--fc-bg:#271F30;--fc-bd:#4B3A5E;--fc-badge-bg:#3D2E4E;--fc-badge-fg:#CCA0F0;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="code"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="code"]{--fc-bg:#1F242C;--fc-bd:#384252;--fc-badge-bg:#2E3746;--fc-badge-fg:#A2B8D4;}
  :root:not([data-theme="light"]) .hub-file-card[data-cat="svg"],:root:not([data-theme="light"]) .hub-photo-tile.is-file-tile[data-cat="svg"]{--fc-bg:#222032;--fc-bd:#403C60;--fc-badge-bg:#332F50;--fc-badge-fg:#B1ABF5;}
}
:root[data-theme="dark"] .hub-file-card,:root[data-theme="dark"] .hub-photo-tile.is-file-tile{--fc-bg:#252421;--fc-bd:#3F3D37;--fc-badge-bg:#36342F;--fc-badge-fg:#C4C0B6;}
:root[data-theme="dark"] .hub-file-card[data-cat="pdf"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="pdf"]{--fc-bg:#2E1E20;--fc-bd:#5A3438;--fc-badge-bg:#4A282C;--fc-badge-fg:#F29999;}
:root[data-theme="dark"] .hub-file-card[data-cat="doc"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="doc"]{--fc-bg:#1D2534;--fc-bd:#324462;--fc-badge-bg:#283854;--fc-badge-fg:#8DB8F8;}
:root[data-theme="dark"] .hub-file-card[data-cat="sheet"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="sheet"]{--fc-bg:#1B2B23;--fc-bd:#2E4F3D;--fc-badge-bg:#244232;--fc-badge-fg:#7ED6A4;}
:root[data-theme="dark"] .hub-file-card[data-cat="slide"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="slide"]{--fc-bg:#2F231A;--fc-bd:#59402B;--fc-badge-bg:#4B3422;--fc-badge-fg:#F4AE7A;}
:root[data-theme="dark"] .hub-file-card[data-cat="archive"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="archive"]{--fc-bg:#2C2619;--fc-bd:#544729;--fc-badge-bg:#453A21;--fc-badge-fg:#E8C468;}
:root[data-theme="dark"] .hub-file-card[data-cat="audio"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="audio"]{--fc-bg:#271F30;--fc-bd:#4B3A5E;--fc-badge-bg:#3D2E4E;--fc-badge-fg:#CCA0F0;}
:root[data-theme="dark"] .hub-file-card[data-cat="code"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="code"]{--fc-bg:#1F242C;--fc-bd:#384252;--fc-badge-bg:#2E3746;--fc-badge-fg:#A2B8D4;}
:root[data-theme="dark"] .hub-file-card[data-cat="svg"],:root[data-theme="dark"] .hub-photo-tile.is-file-tile[data-cat="svg"]{--fc-bg:#222032;--fc-bd:#403C60;--fc-badge-bg:#332F50;--fc-badge-fg:#B1ABF5;}
.hub-file-card{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;width:168px;height:132px;max-width:min(168px,68vw);padding:22px 12px 10px;border-radius:14px;border:1px solid var(--fc-bd);background:var(--fc-bg);color:var(--text);cursor:pointer;text-align:center;flex-shrink:0;box-sizing:border-box;font-family:inherit;transition:filter 0.12s,border-color 0.12s;}
.hub-file-card:hover,.hub-photo-tile.is-file-tile:hover{filter:brightness(0.97);}
.hub-photo-tile.is-file-tile{border:1px solid var(--fc-bd);background:var(--fc-bg);color:var(--text);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;padding:18px 8px 8px;text-align:center;box-sizing:border-box;font-family:inherit;}
.hub-fc-badge{position:absolute;top:7px;right:7px;padding:1.5px 6px;border-radius:6px;background:var(--fc-badge-bg);color:var(--fc-badge-fg);font-size:0.64rem;font-weight:700;letter-spacing:0.02em;line-height:1.35;text-transform:uppercase;pointer-events:none;}
.hub-fc-ico{width:26px;height:26px;display:flex;align-items:center;justify-content:center;color:var(--fc-badge-fg);flex-shrink:0;}
.hub-fc-ico .zcl-ico{width:24px;height:24px;}
.hub-fc-name{width:100%;font-size:0.78rem;font-weight:600;line-height:1.25;color:var(--text);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;word-break:break-word;}
.hub-fc-sub{width:100%;font-size:0.72rem;line-height:1.25;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hub-video-play-badge{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:40px;height:40px;border-radius:50%;background:rgba(18,17,15,0.66);border:1.5px solid rgba(255,255,255,0.82);color:#fff;display:flex;align-items:center;justify-content:center;pointer-events:none;box-shadow:0 2px 8px rgba(0,0,0,0.28);}
.hub-video-play-badge.compact{width:30px;height:30px;}
.hub-video-play-badge svg{width:16px;height:16px;margin-left:2px;}
.hub-video-play-badge.compact svg{width:12px;height:12px;margin-left:1.5px;}
.hub-side-acts,.hub-photo-side-acts{display:flex;flex-direction:row;align-items:center;gap:6px;flex-shrink:0;}
.hub-photo-circle-btn{width:28px;height:28px;padding:0;border-radius:50%;border:1px solid var(--border);background:var(--raised);color:var(--muted);cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;transition:background-color 0.12s,border-color 0.12s,color 0.12s;}
.hub-photo-circle-btn:hover{background:var(--selected);border-color:var(--border-strong);color:var(--accent-text);}
.hub-photo-circle-btn.danger:hover{color:var(--danger);border-color:var(--danger);background:var(--danger-bg);}
.hub-photo-circle-btn .zcl-ico{width:15px;height:15px;}
.hub-photo-dl-dot{font-size:0.72rem;font-weight:600;color:var(--accent-text);background:var(--accent-subtle);border-radius:8px;padding:1px 6px;white-space:nowrap;}
.hub-composer{min-height:56px;border-top:1px solid var(--border);background:var(--surface);padding:9px 16px;display:flex;flex-direction:column;gap:6px;flex-shrink:0;}
.hub-composer-row{display:flex;align-items:flex-end;gap:8px;width:100%;}
.hub-staging-tray{display:flex;align-items:flex-end;gap:8px;overflow-x:auto;padding:4px 2px 2px;scrollbar-width:thin;}
.hub-stage-add{width:52px;height:52px;flex-shrink:0;border-radius:10px;border:1px solid var(--border);background:var(--raised);color:var(--text);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;transition:background-color 0.12s,border-color 0.12s;}
.hub-stage-add:hover{background:var(--selected);border-color:var(--border-strong);}
.hub-stage-item{position:relative;width:58px;height:58px;flex-shrink:0;display:flex;align-items:flex-end;}
.hub-stage-card{width:52px;height:52px;border-radius:10px;border:1px solid var(--border);background:var(--raised);overflow:hidden;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;padding:0;}
.hub-stage-card.is-file{padding:5px 4px;color:var(--muted);}
.hub-stage-card img{width:100%;height:100%;object-fit:cover;display:block;}
.hub-stage-name{width:100%;font-size:0.64rem;color:var(--text);text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hub-stage-rm{position:absolute;top:0;right:0;width:20px;height:20px;padding:0;border-radius:50%;border:1px solid var(--border-strong);background:var(--raised);color:var(--text);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;transition:background-color 0.12s,color 0.12s;}
.hub-stage-rm:hover{background:var(--danger);color:var(--danger-bg);border-color:var(--danger);}
.hub-stage-rm .zcl-ico{width:11px;height:11px;}
.hub-composer textarea{flex:1;min-width:0;padding:8px 14px;border:1px solid var(--border);border-radius:20px;background:var(--raised);color:var(--text);font-family:inherit;font-size:0.95rem;line-height:1.35;resize:none;overflow-y:hidden;min-height:38px;height:38px;max-height:148px;box-sizing:border-box;transition:border-color 0.12s;}
.hub-composer textarea:focus{outline:none;border-color:var(--accent-strong);box-shadow:0 0 0 1px var(--accent-strong);}
.hub-composer .btn-action{border-radius:20px;padding:8px 18px;}
.hub-attach-btn{width:38px;height:38px;border-radius:var(--radius-control);background:transparent;border:1px solid transparent;color:var(--text);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;transition:background-color 0.12s;}
.hub-attach-btn:hover{background:var(--selected);}
.hub-host-bar{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:9px 18px;border-bottom:1px solid var(--border);background:var(--surface);font-size:0.86rem;color:var(--muted);flex-shrink:0;}
.hub-host-bar.expired{background:var(--danger-bg);color:var(--danger);font-weight:600;justify-content:center;border-bottom-color:var(--danger);}
.hub-host-bar.warn{background:var(--warning-bg);color:var(--warning);font-weight:600;justify-content:center;}
.hub-host-bar.confirm{background:var(--danger-bg);color:var(--text);}
.hub-composer-err{padding:7px 16px;background:var(--danger-bg);color:var(--danger);border-top:1px solid var(--danger);font-size:0.86rem;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-shrink:0;}
.hub-bubble-group{min-width:240px;max-width:min(420px,74vw);width:fit-content;background:var(--bubble-in);border:1px solid var(--msg-in-border);border-radius:var(--radius-bubble);padding:10px 12px;display:flex;flex-direction:column;gap:8px;}
.hub-bubble-group.mine{align-self:flex-end;background:var(--msg-out-bg);color:var(--msg-out-text);border-color:transparent;border-bottom-right-radius:var(--radius-tail);}
.hub-bubble-group.mine .file-meta{color:color-mix(in srgb,var(--msg-out-text) 72%,transparent);}
.hub-bubble-group.mine .hub-file-ico{color:color-mix(in srgb,var(--msg-out-text) 78%,transparent);}
.hub-bubble-group.theirs{align-self:flex-start;border-bottom-left-radius:var(--radius-tail);}
.hub-bubble-group.error{border:2px solid var(--danger);background:var(--danger-bg);color:var(--text);}
.hub-bubble-group.error .file-meta{color:var(--danger);}
.hub-group-head{display:flex;align-items:center;gap:10px;}
.hub-group-thumbs{display:flex;flex-wrap:nowrap;gap:6px;}
.hub-group-thumb{position:relative;width:56px;height:56px;flex-shrink:0;border-radius:var(--radius-control);overflow:hidden;border:1px solid var(--border);background:var(--surface);cursor:pointer;}
.hub-group-thumb img{width:100%;height:100%;object-fit:cover;display:block;}
.hub-thumb-more{position:absolute;inset:0;background:rgba(15,15,17,0.62);color:#fff;font-weight:700;font-size:0.92rem;display:flex;align-items:center;justify-content:center;}
.hub-group-items{display:flex;flex-direction:column;gap:8px;max-height:220px;overflow-y:auto;padding-top:8px;border-top:1px solid var(--border);}
.hub-group-item{display:flex;align-items:center;gap:8px;font-size:0.86rem;}
.hub-group-item .file-details{min-width:0;flex:1;}
.hub-group-actions{display:flex;align-items:center;gap:6px;flex-wrap:wrap;}
.zcl-lightbox{position:fixed;inset:0;z-index:200;background:rgba(15,15,17,0.92);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:calc(52px + env(safe-area-inset-top,0px)) 16px calc(24px + env(safe-area-inset-bottom,0px));gap:12px;}
.zcl-lightbox img{max-width:94vw;max-height:80dvh;object-fit:contain;border-radius:var(--radius-card);}
.zcl-lightbox-cap{color:#F0F0F2;font-size:0.88rem;max-width:90vw;text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.zcl-lightbox-close{position:fixed;top:calc(12px + env(safe-area-inset-top,0px));right:14px;width:44px;height:44px;border-radius:50%;border:1px solid rgba(255,255,255,0.22);background:rgba(20,20,22,0.72);color:#F0F0F2;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;}
.zcl-lightbox-close:hover{background:rgba(45,45,50,0.92);}
@media (hover:hover) and (pointer:fine){#btnHostCamera{display:none!important;}}
@media (max-width: 559px){
  .hdr-more-btn{display:inline-flex;}
  .hdr-menu-items{display:none;position:absolute;top:calc(100% + 6px);right:0;min-width:190px;padding:6px;flex-direction:column;align-items:stretch;gap:2px;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-block);box-shadow:0 8px 24px rgba(0,0,0,0.22);z-index:130;}
  .hdr-menu-wrap.open .hdr-menu-items{display:flex;}
  .hdr-menu-items .hdr-icon-btn,.hdr-menu-items .hdr-text-btn{width:100%;height:42px;justify-content:flex-start;padding:0 12px;}
  .hdr-menu-label{display:inline;}
}
@media (max-width: 767px){
  body{padding:0!important;height:var(--app-h,100dvh);min-height:0;overflow:hidden;display:flex;flex-direction:column;}
  .app-shell{height:100%;min-height:0;flex:1;overflow:hidden;padding:0;width:100%;}
  .container{height:100%;min-height:0;flex:1;padding:0;gap:0;width:100%;overflow:hidden;}
  header{padding:calc(8px + env(safe-area-inset-top,0px)) 10px 8px;min-height:54px;gap:8px;}
  .hdr-icon-btn{width:40px;height:40px;}
  .brand-logo,.hdr-avatar{width:32px;height:32px;}
  header .brand h1{font-size:1rem;}
  .hub-sidebar{position:fixed;top:0;bottom:0;left:0;width:280px;z-index:120;padding-top:env(safe-area-inset-top,0px);border:none;border-right:1px solid var(--border);border-radius:0 var(--radius-bubble) var(--radius-bubble) 0;box-shadow:8px 0 28px rgba(0,0,0,0.24);transform:translateX(-108%);transition:transform 0.2s ease;}
  .hub-sidebar.open{transform:translateX(0);}
  .hub-feed{padding:12px 12px 24px;gap:0;-webkit-overflow-scrolling:touch;overscroll-behavior-y:contain;}
  .hub-text-bubble{max-width:78%;padding:9px 12px;font-size:0.94rem;line-height:1.4;}
  .hub-text-row{max-width:88%;}
  .hub-text-row .hub-text-bubble{max-width:none;}
  .hub-bubble-file,.hub-bubble-group{max-width:84%;padding:10px 12px;}
  .hub-msg-row,.hub-photo-block{max-width:100%;flex-wrap:wrap;}
  .hub-side-acts,.hub-photo-side-acts{flex-wrap:wrap;flex-shrink:1;min-width:0;}
  .hub-bubble-file .file-details{flex:1 1 120px;min-width:110px;}
  .hub-photo-single{width:216px;height:146px;max-width:min(216px,64vw);}
  .hub-photo-circle-btn{width:32px;height:32px;}
  .hub-copy-ico{width:32px;height:32px;opacity:0.78;pointer-events:auto;}
  .hub-icon-mini{width:36px;height:36px;}
  .btn-mini{min-height:36px;padding:6px 12px;}
  #btnHostFolder{display:none!important;}
  .hub-composer{padding:8px 10px calc(8px + env(safe-area-inset-bottom,0px));gap:6px;min-height:54px;background:var(--raised);}
  .hub-composer-row{gap:6px;}
  .hub-attach-btn{width:40px;height:40px;border-radius:var(--radius-card);}
  .hub-composer textarea{min-height:40px;height:40px;max-height:112px;border-radius:20px;padding:9px 14px;font-size:0.95rem;line-height:1.35;}
  .hub-composer .btn-action{padding:8px 16px;min-height:40px;border-radius:20px;}
}
@media (min-width: 768px){
  body{padding:0!important;overflow:hidden;}
  .app-shell{width:100%;height:100vh;display:grid;grid-template-columns:280px 1fr;gap:0;align-items:stretch;}
  .app-shell.single-host{grid-template-columns:1fr;}
  .app-shell.single-host .hub-sidebar{display:none;}
  .app-shell.single-host.show-sidebar{grid-template-columns:280px 1fr;}
  .app-shell.single-host.show-sidebar .hub-sidebar{display:flex;}
  .app-shell:not(.single-host) #drawerBtn{display:none;}
  .hub-sidebar{height:100vh;}
  .container{height:100vh;overflow:hidden;}
  header{padding:12px 20px;min-height:64px;}
  .hub-backdrop{display:none!important;}
}
@media (min-width: 960px){
  .app-shell:not(.single-host){grid-template-columns:340px 1fr;}
  .app-shell.single-host.show-sidebar{grid-template-columns:340px 1fr;}
}
.hub-session-bar{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 14px;background:var(--warning-bg,rgba(217,119,6,0.12));border-bottom:1px solid var(--border);font-size:0.86rem;color:var(--text);}
.hub-toast-banner{position:fixed;left:12px;right:12px;top:12px;z-index:120;background:var(--raised);border:1px solid var(--accent-strong);border-radius:var(--radius-card);padding:10px 12px;display:flex;align-items:center;justify-content:space-between;gap:10px;box-shadow:0 8px 24px rgba(0,0,0,0.18);}
.hub-modal-backdrop{position:fixed;inset:0;z-index:140;background:rgba(0,0,0,0.62);display:flex;align-items:center;justify-content:center;padding:16px;}
.hub-modal{width:100%;max-width:540px;max-height:82vh;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-card);display:flex;flex-direction:column;overflow:hidden;}
.hub-modal-head{display:flex;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid var(--border);font-weight:600;}
.hub-modal-body{overflow:auto;padding:10px 14px;display:flex;flex-direction:column;gap:8px;}
.hub-tree-row{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 10px;border:1px solid var(--border);border-radius:10px;background:var(--surface);}
.hub-tree-meta{min-width:0;flex:1;}
.hub-tree-name{font-size:0.9rem;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.hub-tree-sub{font-size:0.78rem;color:var(--muted);}
.hub-tree-warn{padding:8px 10px;border-radius:var(--radius-control);background:var(--warning-bg);color:var(--warning);font-size:0.82rem;line-height:1.4;}
.hub-zip-note{font-size:0.78rem;color:var(--warning);}
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation-duration:0.01ms!important;animation-iteration-count:1!important;transition-duration:0.01ms!important;scroll-behavior:auto!important;}
}
.hub-bubble-group .hub-photo-grid{max-width:100%;}
.hub-modal-row{display:flex;align-items:center;gap:10px;padding:8px 10px;border-radius:var(--radius-card);background:var(--surface);border:1px solid var(--border);}
.hub-modal-thumb{width:38px;height:38px;border-radius:8px;overflow:hidden;flex-shrink:0;background:var(--raised);display:flex;align-items:center;justify-content:center;color:var(--muted);padding:0;border:none;cursor:pointer;}
.hub-modal-thumb img{width:100%;height:100%;object-fit:cover;display:block;}
.hub-modal-info{min-width:0;flex:1;display:flex;flex-direction:column;gap:2px;}
.hub-modal-name{font-size:0.88rem;font-weight:600;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.hub-modal-meta{font-size:0.76rem;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.hub-modal-acts{display:flex;align-items:center;gap:6px;flex-shrink:0;}
.hub-modal-foot{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:10px 14px;border-top:1px solid var(--border);}
.hub-group-summary{font-size:0.78rem;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin-top:2px;}
.hub-gal-backdrop{position:fixed;inset:0;z-index:160;background:rgba(12,12,14,0.92);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:16px;color:#fff;}
.hub-gal-stage{flex:1;width:100%;display:flex;align-items:center;justify-content:center;position:relative;overflow:hidden;}
.hub-gal-stage img,.hub-gal-stage video{max-width:92vw;max-height:78vh;border-radius:8px;transition:transform 0.16s ease;}
.hub-gal-stage audio{width:min(420px,88vw);}
.hub-gal-nav{position:absolute;top:50%;transform:translateY(-50%);background:rgba(255,255,255,0.16);color:#fff;border:none;border-radius:999px;width:40px;height:40px;font-size:1.2rem;cursor:pointer;}
.hub-gal-nav.prev{left:8px;}
.hub-gal-nav.next{right:8px;}
.hub-gal-bar{width:100%;max-width:720px;display:flex;align-items:center;justify-content:space-between;gap:10px;padding-top:10px;font-size:0.9rem;}
.hub-gal-cap{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;}
.hub-gal-head{width:100%;max-width:1160px;display:flex;align-items:center;justify-content:space-between;gap:10px;padding-bottom:10px;font-size:0.95rem;font-weight:600;}
.hub-gal-head-acts{display:flex;align-items:center;gap:8px;flex-shrink:0;}
.hub-gal-grid-wrap{flex:1;width:100%;max-width:1160px;overflow-y:auto;padding:4px 2px 12px;}
.hub-gal-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px;width:100%;}
.hub-gal-tile{position:relative;aspect-ratio:1/1;border-radius:12px;overflow:hidden;border:1.5px solid rgba(255,255,255,0.14);background:rgba(255,255,255,0.06);padding:0;cursor:pointer;display:block;transition:border-color 0.14s ease,transform 0.14s ease;}
.hub-gal-tile:hover{border-color:rgba(255,255,255,0.78);transform:translateY(-1px);}
.hub-gal-tile img,.hub-gal-tile video{width:100%;height:100%;object-fit:cover;display:block;background:#1f1e1c;}
.hub-doc-modal{width:100%;max-width:860px;max-height:86vh;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-card);display:flex;flex-direction:column;overflow:hidden;}
.hub-doc-body{overflow:auto;padding:14px 16px;flex:1;background:var(--surface);color:var(--text);}
.hub-doc-pre{margin:0;white-space:pre-wrap;word-break:break-word;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:0.84rem;line-height:1.5;}
.hub-doc-prose{font-size:0.92rem;line-height:1.6;}
.hub-doc-prose h3{margin:14px 0 6px;font-size:1.02rem;font-weight:600;}
.hub-doc-prose p{margin:0 0 8px;white-space:pre-wrap;}
.hub-doc-table-wrap{overflow:auto;max-width:100%;border:1px solid var(--border);border-radius:8px;margin:6px 0;}
.hub-doc-table{border-collapse:collapse;width:100%;font-size:0.82rem;}
.hub-doc-table td,.hub-doc-table th{border:1px solid var(--border);padding:5px 8px;text-align:left;vertical-align:top;max-width:260px;word-break:break-word;}
.hub-doc-table tr:first-child td{background:var(--raised);font-weight:600;}
.hub-doc-tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;}
.hub-doc-tab{padding:4px 10px;border-radius:8px;border:1px solid var(--border);background:var(--raised);color:var(--text);font-size:0.8rem;cursor:pointer;}
.hub-doc-tab.active{background:var(--accent-strong);color:var(--surface);border-color:var(--accent-strong);}
.hub-doc-slide{border:1px solid var(--border);border-radius:10px;background:var(--raised);padding:12px 14px;margin-bottom:10px;}
.hub-doc-slide-num{font-size:0.75rem;color:var(--muted);font-weight:600;margin-bottom:6px;}
.hub-doc-frame{width:100%;height:70vh;border:none;border-radius:8px;background:var(--raised);}
.hub-doc-note{font-size:0.78rem;color:var(--muted);padding:8px 16px;border-top:1px solid var(--border);background:var(--raised);}
@media (max-width:767px){.hub-gal-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;}.hub-gal-tile{border-radius:10px;}}
.hub-global-xfer{display:flex;flex-direction:column;gap:6px;padding:8px 14px;background:var(--raised);border-bottom:1px solid var(--border);font-size:0.84rem;}
.hub-global-xfer-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;}
.hub-global-xfer-meta{color:var(--text);font-weight:600;min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.hub-filter-input{flex:1;min-width:120px;max-width:220px;background:var(--surface);color:var(--text);border:1px solid var(--border-strong);border-radius:var(--radius-control);padding:4px 9px;font-size:0.82rem;}
.hub-file-chk{appearance:none;-webkit-appearance:none;width:18px;height:18px;border-radius:5px;border:1.5px solid var(--border-strong);background:var(--surface);cursor:pointer;flex-shrink:0;display:inline-flex;align-items:center;justify-content:center;transition:background-color 0.12s,border-color 0.12s;}
.hub-file-chk:hover{border-color:var(--accent-strong);}
.hub-file-chk:checked{background:var(--accent-strong);border-color:var(--accent-strong);}
.hub-file-chk:checked::after{content:'';width:5px;height:9px;border:solid var(--surface);border-width:0 2px 2px 0;transform:rotate(45deg) translate(-1px,-1px);}
.hub-dl-tag{display:inline-flex;align-items:center;padding:1px 6px;border-radius:8px;font-size:0.72rem;font-weight:600;background:var(--accent-subtle);color:var(--accent-text);margin-left:6px;}
"""
