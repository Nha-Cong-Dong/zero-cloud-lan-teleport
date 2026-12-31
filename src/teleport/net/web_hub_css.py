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
header{position:relative;display:flex;justify-content:space-between;align-items:center;padding:10px 18px;min-height:60px;background:var(--surface);border-bottom:none;gap:10px;min-width:0;max-width:100%;flex-shrink:0;}
header::after{content:'';position:absolute;left:16px;right:16px;bottom:0;height:1px;background:var(--border);opacity:0.65;pointer-events:none;}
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
.hdr-icon-btn.active,.hdr-icon-btn[aria-pressed="true"]{background:var(--selected);color:var(--accent-strong);}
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
.hub-peer-pane{position:relative;flex:1;min-height:0;display:flex;flex-direction:column;}
.hub-pair-wrap{flex:1;display:flex;align-items:center;justify-content:center;padding:20px;}
.hub-pair-box{width:100%;max-width:420px;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-block);padding:28px 22px;text-align:center;display:flex;flex-direction:column;align-items:center;gap:12px;}
.hub-pair-title{font-size:1.12rem;font-weight:700;}
.hub-pair-desc{font-size:0.9rem;color:var(--muted);line-height:1.45;}
.hub-code{font-family:ui-monospace,Consolas,monospace;font-size:1.85rem;font-weight:700;letter-spacing:0.18em;padding:10px 20px;border-radius:var(--radius-card);background:var(--surface);border:1px solid var(--border-strong);color:var(--accent-strong);}
.hub-feed{flex:1;min-height:0;overflow-y:auto;padding:18px 24px 28px;display:flex;flex-direction:column;gap:0;}
.hub-feed .empty-state{margin:auto;}
.hub-time-sep{align-self:center;text-align:center;font-size:0.78rem;color:var(--muted);padding:6px 8px 4px;line-height:1.3;user-select:none;}
.hub-text-row{display:flex;align-items:center;gap:6px;max-width:min(calc(62% + 68px),100%);}
.hub-text-row.mine{align-self:flex-end;flex-direction:row-reverse;}
.hub-text-row.theirs{align-self:flex-start;}
.hub-text-col{display:flex;flex-direction:column;min-width:0;max-width:100%;}
.hub-text-row.mine .hub-text-col{align-items:flex-end;}
.hub-text-row.theirs .hub-text-col{align-items:flex-start;}
.hub-text-bubble{max-width:62%;padding:9px 15px;border-radius:18px;border:1px solid var(--msg-in-border);word-break:break-word;overflow-wrap:anywhere;}
.hub-text-row .hub-text-bubble{flex:0 1 auto;min-width:0;max-width:none;}
.hub-text-bubble.mine{align-self:flex-end;background:var(--msg-out-bg);color:var(--msg-out-text);border-color:transparent;}
.hub-text-bubble.theirs{align-self:flex-start;background:var(--bubble-in);color:var(--text);border-color:var(--msg-in-border);}
.hub-text-bubble.is-sending{opacity:0.72;}
.hub-text-bubble.is-failed{background:var(--danger-bg);color:var(--text);border:2px solid var(--danger);}
.hub-text-bubble .text-body{line-height:1.42;font-size:0.95rem;white-space:pre-wrap;}
.hub-text-bubble .text-body a{color:var(--accent-text);text-decoration:underline;}
.hub-text-bubble.mine .text-body a{color:var(--msg-out-link);}
.hub-msg-meta-row{display:flex;align-items:center;gap:8px;margin-top:3px;padding:0 4px;font-size:0.75rem;color:var(--muted);}
.hub-msg-meta-row.is-error{color:var(--danger);}
.hub-msg-retry{background:transparent;border:none;padding:0;color:var(--accent-text);font-size:0.76rem;font-weight:600;cursor:pointer;text-decoration:underline;}
.hub-side-actions{display:flex;align-items:center;gap:4px;flex-shrink:0;opacity:0;pointer-events:none;transition:opacity 0.12s;}
.hub-text-row:hover .hub-side-actions,.hub-text-row:focus-within .hub-side-actions,.hub-side-actions.keep-visible{opacity:1;pointer-events:auto;}
.hub-copy-ico{width:28px;height:28px;padding:0;border-radius:14px;background:var(--raised);border:1px solid var(--border);color:var(--muted);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;opacity:0;pointer-events:none;transition:background-color 0.12s,border-color 0.12s,color 0.12s,opacity 0.12s;}
.hub-side-actions .hub-copy-ico{opacity:1;pointer-events:auto;}
.hub-copy-ico .zcl-ico{width:15px;height:15px;}
.hub-text-row:hover .hub-copy-ico,.hub-text-row:focus-within .hub-copy-ico,.hub-copy-ico:focus-visible,.hub-copy-ico.copied{opacity:1;pointer-events:auto;}
.hub-copy-ico:hover{background:var(--selected);border-color:var(--border-strong);color:var(--text);}
.hub-copy-ico.copied{color:var(--success);border-color:var(--success);}
.hub-copy-ico.danger:hover{color:var(--danger);border-color:var(--danger);background:var(--danger-bg);}
@media (hover: none){.hub-copy-ico,.hub-side-actions{opacity:0.84;pointer-events:auto;}}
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
.hub-photo-single{position:relative;padding:0;border:none;background:var(--raised);border-radius:12px;overflow:hidden;cursor:pointer;display:block;max-width:min(264px,72vw);max-height:220px;line-height:0;flex-shrink:0;}
.hub-photo-single img,.hub-photo-single video{display:block;width:auto;height:auto;max-width:min(264px,72vw);max-height:220px;min-width:96px;min-height:72px;object-fit:cover;background:#1f1e1c;}
.hub-photo-grid{display:flex;flex-direction:column;gap:4px;max-width:min(580px,74vw);}
.hub-photo-row{display:flex;gap:4px;width:100%;}
.hub-photo-tile{position:relative;padding:0;border:none;border-radius:12px;overflow:hidden;background:var(--raised);cursor:pointer;display:block;flex:1 1 0;min-width:0;}
.hub-photo-tile img,.hub-photo-tile video{width:100%;height:100%;object-fit:cover;display:block;background:#1f1e1c;}
.hub-file-card,.hub-photo-tile.is-file-tile{--fc-bg:var(--raised);--fc-bd:var(--border);--fc-badge-bg:var(--selected);--fc-badge-fg:var(--accent-strong);}
.hub-file-card[data-cat="pdf"],.hub-photo-tile.is-file-tile[data-cat="pdf"]{--fc-badge-bg:var(--danger-bg);--fc-badge-fg:var(--danger);}
.hub-file-card[data-cat="sheet"],.hub-photo-tile.is-file-tile[data-cat="sheet"]{--fc-badge-bg:var(--success-bg);--fc-badge-fg:var(--success);}
.hub-file-card[data-cat="archive"],.hub-photo-tile.is-file-tile[data-cat="archive"]{--fc-badge-bg:var(--warning-bg);--fc-badge-fg:var(--warning);}
.hub-file-card[data-cat="doc"],.hub-photo-tile.is-file-tile[data-cat="doc"],.hub-file-card[data-cat="slide"],.hub-photo-tile.is-file-tile[data-cat="slide"],.hub-file-card[data-cat="code"],.hub-photo-tile.is-file-tile[data-cat="code"],.hub-file-card[data-cat="audio"],.hub-photo-tile.is-file-tile[data-cat="audio"],.hub-file-card[data-cat="svg"],.hub-photo-tile.is-file-tile[data-cat="svg"]{--fc-badge-bg:var(--accent-subtle);--fc-badge-fg:var(--accent-text);}
.hub-file-card{position:relative;display:flex;flex-direction:row;align-items:center;gap:12px;width:300px;min-height:72px;max-width:min(300px,76vw);padding:12px 14px;border-radius:var(--radius-block);border:1px solid var(--fc-bd);background:var(--fc-bg);color:var(--text);cursor:pointer;text-align:left;flex-shrink:0;box-sizing:border-box;font-family:inherit;transition:background-color 0.12s,border-color 0.12s;}
.hub-file-card:hover,.hub-photo-tile.is-file-tile:hover{border-color:var(--border-strong);background:var(--selected);}
.hub-photo-tile.is-file-tile{border:1px solid var(--fc-bd);background:var(--fc-bg);color:var(--text);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;padding:18px 8px 8px;text-align:center;box-sizing:border-box;font-family:inherit;}
.hub-fc-badge{display:inline-flex;align-items:center;justify-content:center;padding:1px 6px;border-radius:6px;background:var(--fc-badge-bg);color:var(--fc-badge-fg);font-size:0.64rem;font-weight:700;letter-spacing:0.02em;line-height:1.35;text-transform:uppercase;pointer-events:none;flex-shrink:0;}
.hub-photo-tile.is-file-tile .hub-fc-badge{position:absolute;top:7px;right:7px;}
.hub-fc-ico{width:38px;height:38px;border-radius:var(--radius-control);background:var(--fc-badge-bg);display:flex;align-items:center;justify-content:center;color:var(--fc-badge-fg);flex-shrink:0;}
.hub-photo-tile.is-file-tile .hub-fc-ico{width:28px;height:28px;background:transparent;}
.hub-fc-ico .zcl-ico{width:20px;height:20px;}
.hub-fc-body{min-width:0;flex:1;display:flex;flex-direction:column;gap:2px;}
.hub-fc-head{display:flex;align-items:center;gap:6px;min-width:0;}
.hub-fc-name{flex:1;min-width:0;font-size:0.86rem;font-weight:600;line-height:1.25;color:var(--text);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;word-break:break-word;}
.hub-photo-tile.is-file-tile .hub-fc-name{width:100%;font-size:0.78rem;}
.hub-fc-sub{width:100%;font-size:0.76rem;line-height:1.25;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hub-video-play-badge{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:40px;height:40px;border-radius:50%;background:rgba(18,17,15,0.66);border:1.5px solid rgba(255,255,255,0.82);color:#fff;display:flex;align-items:center;justify-content:center;pointer-events:none;box-shadow:0 2px 8px rgba(0,0,0,0.28);}
.hub-video-play-badge.compact{width:30px;height:30px;}
.hub-video-play-badge svg{width:16px;height:16px;margin-left:2px;}
.hub-video-play-badge.compact svg{width:12px;height:12px;margin-left:1.5px;}
.hub-side-acts{display:flex;flex-direction:row;align-items:center;gap:4px;flex-shrink:0;}
.hub-photo-side-acts{display:flex;flex-direction:row;align-items:center;gap:4px;flex-shrink:0;opacity:0;pointer-events:none;transition:opacity 0.14s ease;}
.hub-photo-block:hover .hub-photo-side-acts,.hub-photo-block:focus-within .hub-photo-side-acts,.hub-photo-side-acts.keep-visible{opacity:1;pointer-events:auto;}
@media (hover: none){.hub-photo-side-acts{opacity:0.86;pointer-events:auto;}}
.hub-photo-circle-btn{width:28px;height:28px;padding:0;border-radius:14px;border:1px solid var(--border);background:var(--raised);color:var(--muted);cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;transition:background-color 0.12s,border-color 0.12s,color 0.12s;}
.hub-photo-circle-btn:hover{background:var(--selected);border-color:var(--border-strong);color:var(--accent-text);}
.hub-photo-circle-btn.danger:hover{color:var(--danger);border-color:var(--danger);background:var(--danger-bg);}
.hub-photo-circle-btn .zcl-ico{width:15px;height:15px;}
.hub-photo-dl-dot{font-size:0.72rem;font-weight:600;color:var(--accent-text);background:var(--accent-subtle);border-radius:8px;padding:1px 6px;white-space:nowrap;}
.hub-composer{min-height:56px;position:relative;border-top:none;background:var(--surface);padding:10px 20px 12px;display:flex;flex-direction:column;gap:6px;flex-shrink:0;}
.hub-composer::before{content:'';position:absolute;left:16px;right:16px;top:0;height:1px;background:var(--border);opacity:0.65;pointer-events:none;}
.hub-composer-row{display:flex;align-items:flex-end;gap:8px;width:100%;}
.hub-plus-wrap{position:relative;display:inline-flex;align-items:center;flex-shrink:0;}
.hub-plus-menu{position:absolute;left:0;bottom:calc(100% + 8px);min-width:216px;padding:6px;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-card);box-shadow:0 8px 24px rgba(0,0,0,0.18);display:flex;flex-direction:column;gap:2px;z-index:130;}
.hub-plus-item{width:100%;border:none;background:transparent;color:var(--text);padding:8px 10px;border-radius:8px;cursor:pointer;display:flex;align-items:center;gap:10px;font-size:0.88rem;font-weight:500;text-align:left;font-family:inherit;transition:background-color 0.12s;}
.hub-plus-item:hover{background:var(--selected);}
.hub-plus-item .zcl-ico{width:18px;height:18px;color:var(--muted);flex-shrink:0;}
.hub-byte-counter{font-size:0.74rem;font-weight:600;color:var(--muted);padding-bottom:9px;white-space:nowrap;flex-shrink:0;}
.hub-byte-counter.over{color:var(--danger);}
.hub-composer-hint{display:flex;align-items:center;gap:6px;font-size:0.78rem;color:var(--muted);padding:0 2px;}
.hub-composer-hint .zcl-ico{width:14px;height:14px;flex-shrink:0;}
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
.hub-composer textarea{flex:1;min-width:0;padding:8px 14px;border:1px solid var(--border);border-radius:17px;background:var(--raised);color:var(--text);font-family:inherit;font-size:0.95rem;line-height:1.35;resize:none;overflow-y:hidden;min-height:38px;height:38px;max-height:132px;box-sizing:border-box;transition:border-color 0.12s;}
.hub-composer textarea:focus{outline:none;border-color:var(--accent-strong);box-shadow:0 0 0 1px var(--accent-strong);}
.hub-composer .btn-action{border-radius:18px;padding:7px 18px;min-height:36px;transition:opacity 0.12s,background-color 0.12s;}
.hub-composer .btn-action:disabled{opacity:0.45;cursor:not-allowed;}
.hub-attach-btn{width:36px;height:36px;border-radius:var(--radius-control);background:transparent;border:1px solid transparent;color:var(--text);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;transition:background-color 0.12s;}
.hub-attach-btn:hover{background:var(--selected);}
.hub-host-bar{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px 10px;padding:8px 18px;border-bottom:1px solid var(--border);background:var(--surface);font-size:0.86rem;color:var(--muted);flex-shrink:0;}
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
  .hub-photo-single{max-width:min(220px,68vw);max-height:186px;}
  .hub-photo-single img,.hub-photo-single video{max-width:min(220px,68vw);max-height:186px;}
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
.hub-search-bar{display:flex;align-items:center;gap:8px;padding:8px 18px;background:var(--surface);border-bottom:1px solid var(--border);flex-shrink:0;}
.hub-search-input-wrap{position:relative;flex:1;min-width:0;display:flex;align-items:center;}
.hub-search-input-wrap .zcl-ico{position:absolute;left:10px;width:16px;height:16px;color:var(--muted);pointer-events:none;}
.hub-search-input{width:100%;padding:6px 30px 6px 32px;border:1px solid var(--border-strong);border-radius:var(--radius-control);background:var(--raised);color:var(--text);font-family:inherit;font-size:0.88rem;box-sizing:border-box;}
.hub-search-input:focus{outline:none;border-color:var(--accent-strong);}
.hub-search-clear{position:absolute;right:4px;width:24px;height:24px;border:none;border-radius:50%;background:transparent;color:var(--muted);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;padding:0;}
.hub-search-clear:hover{background:var(--selected);color:var(--text);}
.hub-search-count{font-size:0.8rem;color:var(--muted);white-space:nowrap;flex-shrink:0;}
.hub-scroll-fab-wrap{position:absolute;right:20px;bottom:76px;z-index:40;display:flex;align-items:center;gap:8px;pointer-events:none;}
.hub-scroll-fab{pointer-events:auto;border:1px solid var(--border);background:var(--raised);color:var(--text);height:36px;min-width:36px;padding:0 10px;border-radius:18px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:6px;font-size:0.82rem;font-weight:600;box-shadow:0 4px 14px rgba(0,0,0,0.14);transition:background-color 0.12s,transform 0.16s ease,opacity 0.16s ease;}
.hub-scroll-fab.icon-only{width:36px;padding:0;}
.hub-scroll-fab:hover{background:var(--selected);}
.hub-scroll-fab.has-new{background:var(--accent);color:var(--accent-text);border-color:transparent;}
.hub-scroll-fab.has-new:hover{background:var(--accent-hover);}
.hub-scroll-fab .zcl-ico{width:16px;height:16px;}
.hub-shared-modal{width:100%;max-width:620px;max-height:84vh;background:var(--raised);border:1px solid var(--border);border-radius:var(--radius-block);display:flex;flex-direction:column;overflow:hidden;}
.hub-shared-tabs{display:flex;align-items:center;gap:4px;padding:8px 14px 0;border-bottom:1px solid var(--border);background:var(--raised);}
.hub-shared-tab{border:none;background:transparent;color:var(--muted);padding:8px 12px;font-family:inherit;font-size:0.88rem;font-weight:600;cursor:pointer;border-bottom:2px solid transparent;transition:color 0.12s,border-color 0.12s;}
.hub-shared-tab:hover{color:var(--text);}
.hub-shared-tab.active{color:var(--accent-strong);border-bottom-color:var(--accent-strong);}
.hub-shared-filter{padding:10px 14px 6px;background:var(--surface);}
.hub-shared-filter input{width:100%;padding:7px 11px;border:1px solid var(--border-strong);border-radius:var(--radius-control);background:var(--raised);color:var(--text);font-family:inherit;font-size:0.86rem;box-sizing:border-box;}
.hub-shared-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:8px;}
.hub-shared-thumb{position:relative;aspect-ratio:1/1;border-radius:10px;overflow:hidden;border:1px solid var(--border);background:var(--raised);padding:0;cursor:pointer;display:block;}
.hub-shared-thumb img,.hub-shared-thumb video{width:100%;height:100%;object-fit:cover;display:block;}
.hub-link-row{display:flex;align-items:center;gap:10px;padding:9px 12px;border-radius:var(--radius-card);border:1px solid var(--border);background:var(--surface);}
.hub-link-url{flex:1;min-width:0;color:var(--accent-text);font-size:0.86rem;text-decoration:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.hub-link-url:hover{text-decoration:underline;}
@keyframes hubRevealIn{from{opacity:0;transform:translateY(8px);}to{opacity:1;transform:translateY(0);}}
@keyframes hubFailShake{0%,100%{transform:translateX(0);}25%{transform:translateX(-4px);}50%{transform:translateX(4px);}75%{transform:translateX(-3px);}}
.hub-anim-in{animation:hubRevealIn 0.2s cubic-bezier(0.22,1,0.36,1) both;}
.hub-anim-fail{animation:hubFailShake 0.28s ease-in-out both;}
"""
