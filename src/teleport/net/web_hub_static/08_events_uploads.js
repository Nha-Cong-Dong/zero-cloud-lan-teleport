  async function initFromInfo(data){
    if (!data) return;
    const prevSid = st.sessionId;
    if (data.session_id) st.sessionId = String(data.session_id);
    if (typeof data.hub_enabled === 'boolean') st.hubEnabled = data.hub_enabled;
    if (st.sessionId && st.sessionId !== prevSid) loadFeedsFromSession();
    if (data.device_name) st.hostName = data.device_name;
    if (data.peer_id) st.myId = data.peer_id;
    if (data.peer_name) st.myName = data.peer_name;
    if (Array.isArray(data.peers)) st.peers = st.hubEnabled === false ? [] : data.peers;
    let saved = '';
    try { saved = localStorage.getItem('zcl_peer_name') || ''; } catch (_) {}
    const targetName = saved || guessDeviceName();
    if (st.myId && targetName && st.myName !== targetName && !st._regSent) {
      st._regSent = true;
      const r = await apiPost('/api/peers/register', { name: targetName });
      if (r.ok) { const d = await r.json(); if (d.name) st.myName = d.name; }
    }
    syncHeader();
    renderSidebar();
    if (st.selected === 'host') renderHostSection(false);
    else renderPeerSection(false);
  }

  function onEvent(type, p){
    if (!p) return;
    if (type === 'init') {
      initFromInfo(p);
    } else if (type === 'peers') {
      st.peers = p.peers || [];
      syncPairToastWithPeers();
      syncHeader();
      renderSidebar();
      const gbtn = document.getElementById('hubGroupSendBtn');
      if (gbtn) gbtn.classList.toggle('hidden', st.peers.filter((x) => x.paired && x.online !== false).length < 2);
      if (st.selected !== 'host') renderPeerSection(false);
    } else if (type === 'pair_request') {
      sfx('msg');
      if (st.selected !== p.from_id) {
        st.unread[p.from_id] = (st.unread[p.from_id] || 0) + 1;
        showPairToast(p);
      }
      flashPeer(p.from_id);
      renderSidebar();
      if (st.selected === p.from_id) renderPeerSection(true);
    } else if (type === 'pair_updated') {
      dismissPairToast(p.peer_id || '', p.request_id || '');
      if (p.rejected) {
        const pObj = st.peers.find((x) => x.id === p.peer_id);
        showComposerError(tr().pairRejected.replace('{name}', (pObj && pObj.name) || ''));
      }
      if (st.selected === p.peer_id) renderPeerSection(true);
    } else if (type === 'pair_cancelled' || type === 'pair_expired') {
      dismissPairToast(p.peer_id || p.from_id || '', p.request_id || '');
      if (type === 'pair_expired') showComposerError(tr().pairExpired);
      renderSidebar();
      if (st.selected !== 'host') renderPeerSection(true);
    } else if (type === 'peer_text' && p.item) {
      const m = p.item;
      const other = m.from_id === st.myId ? m.to_id : m.from_id;
      pushFeed(other, { uid: 'txt:' + m.id, kind: 'text', from_id: m.from_id, text: m.text });
      saveFeedsToSession();
      if (m.from_id !== st.myId) {
        sfx('msg');
        if (st.selected !== other) st.unread[other] = (st.unread[other] || 0) + 1;
        flashPeer(other);
      }
      renderSidebar();
      if (st.selected === other) renderPeerSection(false);
    } else if (type === 'relay_group_progress') {
      const r = st.relays[p.relay_id || p.group_id];
      if (r) {
        r.done_count = p.done_count || 0;
        r.total_count = p.total_count || 0;
        r.reason = tr().groupProgress.replace('{done}', String(r.done_count)).replace('{total}', String(r.total_count));
        updateRelayInDom(r.relay_id);
      }
    } else if (type === 'relay_reoffer_request') {
      showComposerError(tr().reofferNotice.replace('{name}', p.from_name || '').replace('{file}', p.filename || ''));
    } else if (type === 'session_warning') {
      st.sessionWarnSec = Number(p.remaining || 120);
      renderSessionWarnBar();
      if (st._sessionTick) clearInterval(st._sessionTick);
      st._sessionTick = setInterval(() => {
        if (st.sessionWarnSec > 0) { st.sessionWarnSec -= 1; renderSessionWarnBar(); }
        else { clearInterval(st._sessionTick); st._sessionTick = null; }
      }, 1000);
    } else if (type === 'session_extended') {
      st.sessionWarnSec = 0;
      if (st._sessionTick) { clearInterval(st._sessionTick); st._sessionTick = null; }
      renderSessionWarnBar();
    } else if (type === 'relay_offer') {
      const other = p.from_id === st.myId ? p.to_id : p.from_id;
      if (!st.relays[p.relay_id]) {
        const rec = {
          uid: 'relay:' + p.relay_id, kind: 'relay', relay_id: p.relay_id, group_id: p.group_id || null,
          from_id: p.from_id, to_id: p.to_id, to_ids: p.to_ids || null, filename: p.filename, size: p.size,
          mode: p.mode, status: 'waiting', pct: 0,
        };
        st.relays[p.relay_id] = rec;
        pushFeed(other, rec);
        if (p.from_id === st.myId && Array.isArray(p.to_ids)) p.to_ids.forEach((tid) => pushFeed(tid, rec));
        if (p.from_id !== st.myId) {
          sfx('msg');
          if (st.selected !== other) st.unread[other] = (st.unread[other] || 0) + 1;
          flashPeer(other);
        }
        renderSidebar();
        if (st.selected === other) renderPeerSection(false);
      }
    } else if (type === 'relay_ready') {
      const r = st.relays[p.relay_id];
      if (r) {
        if (r.mode === 'stream' && r.from_id === st.myId) startRelayUpload(p.relay_id);
        if (r.mode === 'buffer') r.status = 'ready';
        updateRelayInDom(p.relay_id);
      }
    } else if (type === 'relay_done') {
      const r = st.relays[p.relay_id];
      if (r) { r.status = 'done'; r.pct = 100; sfx('done'); updateRelayInDom(p.relay_id); if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake(); }
    } else if (type === 'relay_error') {
      const r = st.relays[p.relay_id];
      if (r) {
        r.status = 'error';
        r.reoffer_available = !!p.reoffer_available;
        r.reason = p.error_code === 'slow_connection' ? tr().slowConnErr : (p.reason || '');
        sfx('err');
        updateRelayInDom(p.relay_id);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      }
    }
  }

  function syncDocTitle(){
    const g = window.ZclGuest;
    const lng = (g && g.getLang && g.getLang()) || 'vi';
    document.title = lng === 'vi' ? 'ZCL Teleport - Chuyển file nội bộ' : 'ZCL Teleport - Local File Transfer';
  }

  window.addEventListener('pagehide', () => {
    KeepAwake.release();
    Object.values(st.thumbUrls).forEach((url) => { try { URL.revokeObjectURL(url); } catch (_) {} });
    st.thumbUrls = {};
    Object.values(st.stagedFiles).forEach((list) => {
      (list || []).forEach((it) => { if (it.url) { try { URL.revokeObjectURL(it.url); } catch (_) {} } });
    });
    st.stagedFiles = {};
  });

  /* --- Giữ sáng màn hình đa tầng (Wake Lock API + Canvas Video cho HTTP LAN) & Chạy nền --- */
  let keepAwakeEnabled = true;
  try { keepAwakeEnabled = localStorage.getItem('zcl_keep_awake') !== '0'; } catch (_) {}
  let bgModeEnabled = true;
  try { bgModeEnabled = localStorage.getItem('zcl_bg_mode') !== '0'; } catch (_) {}

  const KeepAwake = (() => {
    let wakeLock = null, videoEl = null, videoStream = null, canvasTimer = null;
    let audioEl = null, audioUrl = '', active = false, bgAudioActive = false, bgWorker = null;

    function hasActive() {
      const g = window.ZclGuest;
      return !!(g && g.hasActiveTransfers && g.hasActiveTransfers());
    }
    function makeSilentWavUrl() {
      if (audioUrl) return audioUrl;
      const sr = 8000, n = 8000, buf = new ArrayBuffer(44 + n), v = new DataView(buf);
      const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
      ws(0, 'RIFF'); v.setUint32(4, 36 + n, true); ws(8, 'WAVE');
      ws(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
      v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr, true);
      v.setUint16(32, 1, true); v.setUint16(34, 8, true);
      ws(36, 'data'); v.setUint32(40, n, true);
      new Uint8Array(buf, 44).fill(128);
      audioUrl = URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
      return audioUrl;
    }
    function startVideoFallback() {
      if (videoEl && !videoEl.paused) return true;
      try {
        const c = document.createElement('canvas'); c.width = 16; c.height = 16;
        const ctx = c.getContext('2d');
        if (!ctx || typeof c.captureStream !== 'function') return false;
        let tick = 0;
        const draw = () => { ctx.fillStyle = (tick++ % 2 === 0) ? '#000000' : '#010101'; ctx.fillRect(0, 0, 16, 16); };
        draw();
        videoStream = c.captureStream(1);
        videoEl = document.createElement('video');
        videoEl.muted = true; videoEl.playsInline = true; videoEl.loop = true;
        videoEl.setAttribute('playsinline', ''); videoEl.setAttribute('muted', '');
        videoEl.style.cssText = 'position:fixed;width:1px;height:1px;opacity:0.001;pointer-events:none;bottom:0;right:0;z-index:-1;';
        videoEl.srcObject = videoStream;
        document.body.appendChild(videoEl);
        canvasTimer = setInterval(draw, 1000);
        const p = videoEl.play(); if (p && p.catch) p.catch(() => {});
        return true;
      } catch (_) { return false; }
    }
    function stopVideoFallback() {
      if (canvasTimer) { clearInterval(canvasTimer); canvasTimer = null; }
      if (videoEl) { try { videoEl.pause(); videoEl.srcObject = null; videoEl.remove(); } catch (_) {} videoEl = null; }
      if (videoStream) { try { videoStream.getTracks().forEach((tr) => tr.stop()); } catch (_) {} videoStream = null; }
    }
    function startBgAudio() {
      if (!bgModeEnabled || bgAudioActive) return;
      try {
        if (!audioEl) {
          audioEl = document.createElement('audio');
          audioEl.loop = true; audioEl.volume = 0.001;
          audioEl.setAttribute('playsinline', ''); audioEl.src = makeSilentWavUrl();
        }
        const p = audioEl.play();
        if (p && p.then) p.then(() => { bgAudioActive = true; updateMediaSession(); }).catch(() => {});
        else { bgAudioActive = true; updateMediaSession(); }
      } catch (_) {}
    }
    function stopBgAudio() {
      bgAudioActive = false;
      if (audioEl) {
        try { audioEl.pause(); audioEl.removeAttribute('src'); audioEl.load(); } catch (_) {}
        audioEl = null;
      }
      if (audioUrl) {
        try { URL.revokeObjectURL(audioUrl); } catch (_) {}
        audioUrl = '';
      }
      if ('mediaSession' in navigator) { try { navigator.mediaSession.playbackState = 'none'; } catch (_) {} }
    }
    function ensureWorker() {
      if (bgWorker || typeof Worker === 'undefined') return;
      try {
        const code = 'let t=setInterval(()=>postMessage("tick"),1000);onmessage=(e)=>{if(e.data==="stop"){clearInterval(t);close();}};';
        const u = URL.createObjectURL(new Blob([code], { type: 'application/javascript' }));
        bgWorker = new Worker(u); URL.revokeObjectURL(u);
        bgWorker.onmessage = () => {
          const g = window.ZclGuest;
          if (!g) return;
          if (hasActive()) {
            if (g.processUploadQueue) g.processUploadQueue();
            if (document.hidden && g.syncDocTitleAndMedia) g.syncDocTitleAndMedia();
          }
          const hs = g.getHostState ? g.getHostState() : null;
          if (hs && !hs.expired && hs.lastSseActivityAt && (Date.now() - hs.lastSseActivityAt) > 45000) {
            if (g.reconnectEvents) g.reconnectEvents();
          }
        };
      } catch (_) {}
    }
    function stopWorker() {
      if (!bgWorker) return;
      try { bgWorker.postMessage('stop'); bgWorker.terminate(); } catch (_) {}
      bgWorker = null;
    }
    function renderPill() {
      const pill = document.getElementById('awakePill');
      const lbl = document.getElementById('awakePillLabel');
      const g = window.ZclGuest;
      const gt = (g && g.i18n) ? g.i18n() : {};
      if (!pill) return;
      if (lbl) lbl.innerText = gt.keepAwakeActive || 'Awake';
      pill.classList.toggle('hidden', !active);
    }
    async function acquire() {
      if (!keepAwakeEnabled && !bgModeEnabled) { release(); return; }
      if (bgModeEnabled) { ensureWorker(); startBgAudio(); }
      if (!keepAwakeEnabled) { active = false; renderPill(); return; }
      let locked = false;
      if (navigator.wakeLock && typeof navigator.wakeLock.request === 'function') {
        try {
          if (!wakeLock || wakeLock.released) {
            wakeLock = await navigator.wakeLock.request('screen');
            wakeLock.addEventListener('release', () => {
              if (active && keepAwakeEnabled && hasActive() && document.visibilityState === 'visible') acquire();
            });
          }
          locked = true;
        } catch (_) { locked = false; }
      }
      if (!locked) locked = startVideoFallback();
      active = !!locked;
      renderPill();
    }
    function release() {
      active = false;
      if (wakeLock) { const wl = wakeLock; wakeLock = null; try { wl.release().catch(() => {}); } catch (_) {} }
      stopVideoFallback(); stopBgAudio(); stopWorker(); renderPill();
    }
    function updateMediaSession() {
      if (!('mediaSession' in navigator) || !bgAudioActive) return;
      const g = window.ZclGuest;
      if (!g || !g.getTransferSummary) return;
      try {
        const s = g.getTransferSummary();
        const lng = (g.getLang && g.getLang()) || 'vi';
        const hs = g.getHostState ? g.getHostState() : {};
        const title = s.activeCount > 0
          ? (lng === 'vi'
            ? ('Đang truyền ' + s.activeCount + ' tệp · ' + s.pct + '%' + (s.speedText ? (' · ' + s.speedText) : ''))
            : ('Transferring ' + s.activeCount + ' files · ' + s.pct + '%' + (s.speedText ? (' · ' + s.speedText) : '')))
          : 'ZCL Teleport';
        navigator.mediaSession.metadata = new MediaMetadata({
          title,
          artist: hs.deviceName || st.hostName || 'ZCL Teleport',
          album: 'LAN Transfer',
          artwork: [{ src: '/icon-192.png', sizes: '192x192', type: 'image/png' }],
        });
        navigator.mediaSession.playbackState = s.activeCount > 0 ? 'playing' : 'paused';
      } catch (_) {}
    }
    return {
      sync: () => { if (hasActive()) acquire(); else release(); },
      primeFromGesture: () => { if ((keepAwakeEnabled || bgModeEnabled) && hasActive()) acquire(); },
      updateMediaSession,
      isActive: () => active,
      renderPill,
      release,
    };
  })();

  function updateBgButtons() {
    const g = window.ZclGuest;
    const gt = (g && g.i18n) ? g.i18n() : {};
    const kb = document.getElementById('keepAwakeBtn');
    if (kb) {
      const lbl = keepAwakeEnabled ? (gt.keepAwakeOn || 'Keep awake: On') : (gt.keepAwakeOff || 'Keep awake: Off');
      kb.title = lbl; kb.setAttribute('aria-label', lbl); kb.style.opacity = keepAwakeEnabled ? '1' : '0.55';
      kb.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6"></path><path d="M10 22h4"></path><path d="M12 2a7 7 0 0 0-4 12.74V16h8v-1.26A7 7 0 0 0 12 2z"></path></svg><span class="hdr-menu-label">' + lbl + '</span>';
    }
    const bb = document.getElementById('bgModeBtn');
    if (bb) {
      const lbl = bgModeEnabled ? (gt.bgModeOn || 'Background: On') : (gt.bgModeOff || 'Background: Off');
      bb.title = lbl; bb.setAttribute('aria-label', lbl); bb.style.opacity = bgModeEnabled ? '1' : '0.55';
      bb.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a9 9 0 1 0 9 9"></path><polyline points="12 7 12 12 15 14"></polyline><path d="M17 3h4v4"></path></svg><span class="hdr-menu-label">' + lbl + '</span>';
    }
    KeepAwake.renderPill();
  }

  function sendXhrChunk(entry, url, blob, baseOffset) {
    const g = window.ZclGuest;
    return new Promise((resolve) => {
      if (entry.status === 'canceled' || entry.status === 'paused') { resolve({ aborted: true }); return; }
      const xhr = new XMLHttpRequest();
      entry.xhr = xhr;
      xhr.timeout = 0;
      let idleTimer = null;
      let idleTimedOut = false;
      const clearIdleTimer = () => {
        if (idleTimer !== null) { clearTimeout(idleTimer); idleTimer = null; }
      };
      const resetIdleTimer = () => {
        clearIdleTimer();
        idleTimer = setTimeout(() => {
          idleTimedOut = true;
          try { xhr.abort(); } catch (_) {}
        }, 60000);
      };
      xhr.upload.onprogress = (e) => {
        resetIdleTimer();
        if (e.lengthComputable && entry.status === 'uploading') {
          g.updateEntrySpeed(entry, baseOffset + e.loaded);
          g.updateEntryState(entry, true);
        }
      };
      xhr.onprogress = () => { resetIdleTimer(); };
      xhr.onload = () => {
        clearIdleTimer();
        entry.xhr = null;
        let data = null;
        try { data = JSON.parse(xhr.responseText || ''); } catch (_) {}
        resolve({ status: xhr.status, data, xhr });
      };
      xhr.onerror = () => { clearIdleTimer(); entry.xhr = null; resolve({ networkError: true }); };
      xhr.ontimeout = () => { clearIdleTimer(); entry.xhr = null; resolve({ networkError: true }); };
      xhr.onabort = () => {
        clearIdleTimer();
        entry.xhr = null;
        if (idleTimedOut) { idleTimedOut = false; resolve({ networkError: true }); return; }
        resolve({ aborted: true });
      };
      xhr.open('POST', url, true);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      resetIdleTimer();
      xhr.send(blob);
    });
  }

  async function uploadFileResumable(entry, _reinitCount = 0) {
    const g = window.ZclGuest;
    const gt = g.i18n();
    const hs = g.getHostState();
    const file = entry.file;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const ac = new AbortController();
    entry._abortCtrl = ac;
    try {
      if (!entry.uploadId) {
        entry.status = hs.autoAccept ? 'uploading' : 'waiting_approval';
        g.updateEntryState(entry, false);
        try {
          const resp = await fetch('/api/upload/init?token=' + encodeURIComponent(tok()), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            signal: ac.signal,
            body: JSON.stringify({
              name: file.name,
              rel_path: (entry.relPath && entry.relPath.includes('/')) ? entry.relPath : '',
              size: entry.total,
              batch_id: entry.batchId || '',
            }),
          });
          if (entry.status === 'canceled' || entry.status === 'paused') return;
          const data = await resp.json().catch(() => null);
          if (!resp.ok || !data || !data.ok) {
            if (resp.status === 410) g.markExpired('one_shot');
            entry.status = 'error';
            entry.lastErr = (data && data.error) || gt.netErr;
            sfx('err');
            g.updateEntryState(entry, false);
            return;
          }
          entry.uploadId = data.upload_id;
          entry.offset = Number(data.offset || 0);
          entry.chunkSize = Number(data.chunk_size || hs.resumableChunkSize || (4 * 1024 * 1024));
          entry.loaded = entry.offset;
          entry.status = 'uploading';
          g.updateEntryState(entry, false);
        } catch (_) {
          if (entry.status === 'canceled' || entry.status === 'paused') return;
          entry.status = 'error'; entry.lastErr = gt.netErr; sfx('err');
          g.updateEntryState(entry, false);
          return;
        }
      } else {
        entry.status = 'uploading';
        g.updateEntryState(entry, false);
        try {
          const sr = await fetch('/api/upload/status?id=' + encodeURIComponent(entry.uploadId) + '&token=' + encodeURIComponent(tok()), { signal: ac.signal });
          if (sr.ok) {
            const sd = await sr.json();
            if (sd && sd.ok) { entry.offset = Number(sd.offset || 0); entry.loaded = entry.offset; }
          } else if (sr.status === 404) {
            const sd = await sr.json().catch(() => null);
            if ((sd && sd.cancelled) || _reinitCount >= 1) {
              entry.uploadId = ''; entry.status = 'error';
              entry.lastErr = (sd && sd.error) || gt.netErr;
              sfx('err'); g.updateEntryState(entry, false);
              return;
            }
            entry.uploadId = ''; entry.offset = 0; entry.loaded = 0;
            return await uploadFileResumable(entry, _reinitCount + 1);
          }
        } catch (_) {}
      }

      let netRetries = 0;
      let conflictRetries = 0;
      while (entry.offset < entry.total) {
        if (entry.status === 'canceled' || entry.status === 'paused') return;
        const end = Math.min(entry.total, entry.offset + entry.chunkSize);
        const url = '/api/upload/chunk?id=' + encodeURIComponent(entry.uploadId) + '&offset=' + entry.offset + '&token=' + encodeURIComponent(tok());
        const res = await sendXhrChunk(entry, url, file.slice(entry.offset, end), entry.offset);
        if (entry.status === 'canceled' || entry.status === 'paused' || res.aborted) return;

        if (res.networkError || (res.status && res.status >= 500)) {
          netRetries++;
          if (netRetries <= 5) {
            await sleep(Math.min(4000, 450 * Math.pow(2, netRetries - 1)));
            if (entry.status === 'canceled' || entry.status === 'paused') return;
            try {
              const sr = await fetch('/api/upload/status?id=' + encodeURIComponent(entry.uploadId) + '&token=' + encodeURIComponent(tok()), { signal: ac.signal });
              if (sr.ok) {
                const sd = await sr.json();
                if (sd && sd.ok) { entry.offset = Number(sd.offset || 0); entry.loaded = entry.offset; }
              } else if (sr.status === 404) {
                const sd = await sr.json().catch(() => null);
                if ((sd && sd.cancelled) || _reinitCount >= 1) {
                  entry.uploadId = ''; entry.status = 'error';
                  entry.lastErr = (sd && sd.error) || gt.netErr;
                  sfx('err'); g.updateEntryState(entry, false);
                  return;
                }
                entry.uploadId = ''; entry.offset = 0; entry.loaded = 0;
                return await uploadFileResumable(entry, _reinitCount + 1);
              }
            } catch (_) {}
            continue;
          }
          entry.status = 'error'; entry.lastErr = gt.netErr; sfx('err');
          g.updateEntryState(entry, false);
          return;
        }
        if (res.status === 404) {
          if ((res.data && res.data.cancelled) || _reinitCount >= 1) {
            entry.uploadId = ''; entry.status = 'error';
            entry.lastErr = (res.data && res.data.error) || gt.netErr;
            sfx('err'); g.updateEntryState(entry, false);
            return;
          }
          entry.uploadId = ''; entry.offset = 0; entry.loaded = 0;
          return await uploadFileResumable(entry, _reinitCount + 1);
        }
        if (res.status === 409 && res.data && typeof res.data.offset === 'number') {
          conflictRetries++;
          if (conflictRetries > 5) {
            entry.status = 'error';
            entry.lastErr = (res.data && res.data.error) || gt.netErr;
            sfx('err');
            g.updateEntryState(entry, false);
            return;
          }
          entry.offset = res.data.offset; entry.loaded = entry.offset;
          continue;
        }
        if (res.status >= 200 && res.status < 300 && res.data && res.data.ok) {
          netRetries = 0;
          conflictRetries = 0;
          entry.offset = Number(res.data.offset);
          g.updateEntrySpeed(entry, entry.offset);
          g.updateEntryState(entry, true);
          continue;
        }
        if (res.status === 410) g.markExpired('one_shot');
        entry.status = 'error';
        entry.lastErr = (res.data && res.data.error) || g.parseServerError(res.xhr || { status: res.status || 0, responseText: '' });
        sfx('err');
        g.updateEntryState(entry, false);
        return;
      }

      try {
        const fin = await fetch('/api/upload/finish?id=' + encodeURIComponent(entry.uploadId) + '&token=' + encodeURIComponent(tok()), { method: 'POST', signal: ac.signal });
        if (entry.status === 'canceled' || entry.status === 'paused') return;
        const fd = await fin.json().catch(() => null);
        if (fin.ok && fd && fd.ok) {
          if (fd.upload_id) entry.serverId = fd.upload_id;
          entry.loaded = entry.total; entry.status = 'done'; entry.uploadId = ''; entry.eta = '';
          if (!g.hasActiveTransfers()) { sfx('done'); g.notifyTransferDone(); }
        } else {
          if (fin.status === 410) g.markExpired('one_shot');
          entry.status = 'error'; entry.lastErr = (fd && fd.error) || gt.netErr; sfx('err');
        }
      } catch (_) {
        if (entry.status === 'canceled' || entry.status === 'paused') return;
        entry.status = 'error'; entry.lastErr = gt.netErr; sfx('err');
      }
      g.updateEntryState(entry, false);
    } finally {
      if (entry._abortCtrl === ac) entry._abortCtrl = null;
    }
  }

  window.ZclHub = {
    isPeerSelected: () => st.selected !== 'host',
    canSendFiles,
    fileIcon,
    getActiveRelayCount,
    onUploadProgressTick,
    uploadFileResumable,
    syncKeepAwake: () => KeepAwake.sync(),
    primeKeepAwake: () => KeepAwake.primeFromGesture(),
    releaseKeepAwake: () => KeepAwake.release(),
    isKeepAwakeActive: () => KeepAwake.isActive(),
    updateMediaSession: () => KeepAwake.updateMediaSession(),
    updateBgButtons,
    toggleKeepAwake: () => {
      keepAwakeEnabled = !keepAwakeEnabled;
      try { localStorage.setItem('zcl_keep_awake', keepAwakeEnabled ? '1' : '0'); } catch (_) {}
      updateBgButtons(); KeepAwake.sync();
    },
    toggleBgMode: () => {
      bgModeEnabled = !bgModeEnabled;
      try { localStorage.setItem('zcl_bg_mode', bgModeEnabled ? '1' : '0'); } catch (_) {}
      updateBgButtons(); KeepAwake.sync();
    },
    toggleDrawer,
    closeDrawer,
    toggleSearch,
    openSharedMedia: openSharedMediaModal,
    sendFiles,
    stageHostFiles: (files) => stageFilesFor('host', files),
    stagePeerFiles: (files) => { if (st.selected && st.selected !== 'host') stageFilesFor(st.selected, files); },
    initFromInfo,
    onHostUpdate: () => {
      syncHeader();
      renderSidebar();
      if (st.selected === 'host') renderHostSection(false);
    },
    onEvent,
    requestUnpair: () => {
      if (st.selected === 'host') return;
      const peer = st.peers.find((p) => p.id === st.selected);
      if (!peer || !peer.paired) return;
      st.confirmUnpairId = st.confirmUnpairId === peer.id ? '' : peer.id;
      renderUnpairConfirmBar(peer, tr());
    },
    unpairSelected: () => { if (st.selected !== 'host') apiPost('/api/peers/unpair', { target_id: st.selected }); },
    onLangChange: () => { syncDocTitle(); updateBgButtons(); syncHeader(); renderSidebar(true); if (st.selected === 'host') renderHostSection(true); else renderPeerSection(true); }
  };
  updateBgButtons();
  syncDocTitle();
  selectTarget(st.selected || 'host');
  if (window._zclLastInfo) initFromInfo(window._zclLastInfo);
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', syncMobileViewport);
    window.visualViewport.addEventListener('scroll', syncMobileViewport);
  }
  let lastCompactVp = window.innerWidth < 768;
  window.addEventListener('resize', () => {
    syncMobileViewport();
    const nowCompact = window.innerWidth < 768;
    if (nowCompact !== lastCompactVp) {
      lastCompactVp = nowCompact;
      if (st.selected === 'host' && window.ZclGuest && window.ZclGuest.getHostState) {
        renderHostFeed(window.ZclGuest.getHostState());
      }
    }
  });
  syncMobileViewport();
  document.addEventListener('click', () => { if (st._plusMenuOpen) closePlusMenus(); });
  document.addEventListener('keydown', (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && (ev.key === 'f' || ev.key === 'F')) {
      const sBtn = document.getElementById('hdrSearchBtn');
      if (sBtn && !sBtn.classList.contains('hidden')) {
        ev.preventDefault();
        toggleSearch(true);
      }
    } else if (ev.key === 'Escape') {
      if (st._plusMenuOpen) closePlusMenus();
      else if (st.searchOpen) toggleSearch(false);
    }
  });
  let scrollArmed = false;
  setTimeout(() => { scrollArmed = true; }, 450);
  const scrollTimers = new WeakMap();
  document.addEventListener('scroll', (ev) => {
    if (!scrollArmed) return;
    const el = ev.target && ev.target.nodeType === 1 ? ev.target : document.documentElement;
    if (!el || !el.classList) return;
    el.classList.add('is-scrolling');
    const prev = scrollTimers.get(el);
    if (prev) clearTimeout(prev);
    scrollTimers.set(el, setTimeout(() => {
      el.classList.remove('is-scrolling');
      scrollTimers.delete(el);
    }, 900));
  }, { capture: true, passive: true });
