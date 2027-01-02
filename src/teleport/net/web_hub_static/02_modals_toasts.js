  function openGalleryLightbox(items, startIdx, opts){
    if (!Array.isArray(items) || !items.length) return;
    const options = opts || {};
    let idx = Math.max(0, Math.min(startIdx || 0, items.length - 1));
    let gridMode = !!(options.startInGrid && items.length >= 2);
    let zoomed = false;
    let lastTap = 0;
    let touchX = null;
    const t = tr();
    const old = document.getElementById('hubGalleryLightbox');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const wrap = document.createElement('div');
    wrap.id = 'hubGalleryLightbox';
    wrap.className = 'hub-gal-backdrop';
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-labelledby', 'hubGalTitle');
    const prevFocus = document.activeElement;

    const head = document.createElement('div');
    head.className = 'hub-gal-head';
    const headTitle = document.createElement('span');
    headTitle.id = 'hubGalTitle';
    headTitle.className = 'hub-gal-cap';
    const headActs = document.createElement('div');
    headActs.className = 'hub-gal-head-acts';
    const gridToggleBtn = document.createElement('button');
    gridToggleBtn.type = 'button';
    gridToggleBtn.className = 'btn-mini';
    gridToggleBtn.innerText = t.allPhotos;
    const zipA = document.createElement('a');
    zipA.className = 'btn-mini';
    zipA.innerText = t.dlAll;
    if (options.zipUrl) {
      zipA.href = options.zipUrl;
      zipA.setAttribute('download', options.zipName || 'teleport-photos.zip');
    }
    const closeB = document.createElement('button');
    closeB.type = 'button';
    closeB.className = 'btn-mini';
    closeB.innerText = t.closeBtn;
    headActs.append(gridToggleBtn, zipA, closeB);
    head.append(headTitle, headActs);

    const gridWrap = document.createElement('div');
    gridWrap.className = 'hub-gal-grid-wrap';
    const gridEl = document.createElement('div');
    gridEl.className = 'hub-gal-grid';
    items.forEach((it, i) => {
      const tile = document.createElement('button');
      tile.type = 'button';
      tile.className = 'hub-gal-tile';
      tile.title = it.name || '';
      tile.setAttribute('aria-label', it.name || t.previewAlt);
      if (it.isVideo || isVideoName(it.name)) {
        const v = document.createElement('video');
        v.src = it.url + '#t=0.1';
        v.muted = true;
        v.playsInline = true;
        v.preload = 'metadata';
        tile.appendChild(v);
        const playOv = document.createElement('span');
        playOv.className = 'hub-video-play-badge compact';
        playOv.innerHTML = PLAY_TRI_SVG;
        tile.appendChild(playOv);
      } else {
        const im = document.createElement('img');
        im.src = it.url;
        im.alt = it.name || t.previewAlt;
        im.loading = 'lazy';
        tile.appendChild(im);
      }
      tile.onclick = (e) => {
        e.stopPropagation();
        idx = i;
        gridMode = false;
        syncMode();
      };
      gridEl.appendChild(tile);
    });
    gridWrap.appendChild(gridEl);

    const stage = document.createElement('div');
    stage.className = 'hub-gal-stage';
    const prevBtn = document.createElement('button');
    prevBtn.type = 'button';
    prevBtn.className = 'hub-gal-nav prev';
    prevBtn.setAttribute('aria-label', '‹');
    prevBtn.innerText = '‹';
    const nextBtn = document.createElement('button');
    nextBtn.type = 'button';
    nextBtn.className = 'hub-gal-nav next';
    nextBtn.setAttribute('aria-label', '›');
    nextBtn.innerText = '›';
    const bar = document.createElement('div');
    bar.className = 'hub-gal-bar';
    const cap = document.createElement('span');
    cap.id = 'hubGalCap';
    cap.className = 'hub-gal-cap';
    const dlA = document.createElement('a');
    dlA.className = 'btn-mini';
    dlA.innerText = t.dlOriginal;
    const stopMedia = () => {
      stage.querySelectorAll('video,audio').forEach((m) => {
        try { m.pause(); m.removeAttribute('src'); m.load(); } catch (_) {}
      });
    };
    const close = () => {
      stopMedia();
      document.removeEventListener('keydown', onKey);
      wrap.remove();
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
    wrap._cleanup = close;
    closeB.onclick = close;
    wrap.onclick = (e) => { if (e.target === wrap || e.target === stage) close(); };
    const renderItem = () => {
      zoomed = false;
      stage.querySelectorAll('img,video,audio').forEach((n) => n.remove());
      const cur = items[idx];
      const mime = String(cur.mime || '').toLowerCase();
      if (cur.isVideo || mime.startsWith('video/') || isVideoName(cur.name) || /\.(mp4|webm|mov|mkv)(\?|$)/i.test(cur.url)) {
        const v = document.createElement('video');
        v.src = cur.url;
        v.controls = true;
        v.autoplay = true;
        v.playsInline = true;
        stage.insertBefore(v, prevBtn);
      } else if (mime.startsWith('audio/') || /\.(mp3|ogg|wav|m4a|aac)(\?|$)/i.test(cur.url)) {
        const a = document.createElement('audio');
        a.src = cur.url;
        a.controls = true;
        stage.insertBefore(a, prevBtn);
      } else {
        const img = document.createElement('img');
        img.src = cur.url;
        img.alt = cur.name || '';
        img.onclick = (e) => {
          e.stopPropagation();
          const now = Date.now();
          if (now - lastTap < 350) { zoomed = !zoomed; img.style.transform = zoomed ? 'scale(1.85)' : ''; }
          lastTap = now;
        };
        img.ondblclick = (e) => { e.stopPropagation(); zoomed = !zoomed; img.style.transform = zoomed ? 'scale(1.85)' : ''; };
        stage.insertBefore(img, prevBtn);
      }
      prevBtn.classList.toggle('hidden', items.length < 2);
      nextBtn.classList.toggle('hidden', items.length < 2);
      const posTxt = items.length > 1 ? ((idx + 1) + '/' + items.length + ' · ') : '';
      cap.innerText = posTxt + (cur.name || '');
      headTitle.innerText = items.length > 1 ? ((idx + 1) + ' / ' + items.length) : (cur.name || '');
      dlA.href = cur.dlUrl || cur.url.replace('&inline=1', '');
      dlA.setAttribute('download', cur.name || 'file');
    };
    const syncMode = () => {
      const canGrid = items.length >= 2;
      if (!canGrid) gridMode = false;
      gridWrap.classList.toggle('hidden', !gridMode);
      stage.classList.toggle('hidden', gridMode);
      bar.classList.toggle('hidden', gridMode);
      gridToggleBtn.classList.toggle('hidden', !canGrid || gridMode);
      zipA.classList.toggle('hidden', !gridMode || !options.zipUrl);
      if (gridMode) {
        stopMedia();
        stage.querySelectorAll('img,video,audio').forEach((n) => n.remove());
        headTitle.innerText = t.allPhotosCount.replace('{n}', String(items.length));
      } else {
        renderItem();
      }
    };
    gridToggleBtn.onclick = (e) => {
      e.stopPropagation();
      gridMode = true;
      syncMode();
    };
    const step = (d) => { idx = (idx + d + items.length) % items.length; renderItem(); };
    prevBtn.onclick = (e) => { e.stopPropagation(); step(-1); };
    nextBtn.onclick = (e) => { e.stopPropagation(); step(1); };
    stage.addEventListener('touchstart', (e) => { if (e.touches && e.touches.length === 1) touchX = e.touches[0].clientX; }, { passive: true });
    stage.addEventListener('touchend', (e) => {
      if (touchX === null || !e.changedTouches || !e.changedTouches.length) return;
      const dx = e.changedTouches[0].clientX - touchX;
      touchX = null;
      if (!gridMode && items.length > 1 && Math.abs(dx) > 45) step(dx < 0 ? 1 : -1);
    }, { passive: true });
    const onKey = (e) => {
      if (e.key === 'Escape') {
        if (!gridMode && options.startInGrid && items.length >= 2) {
          gridMode = true;
          syncMode();
        } else {
          close();
        }
      } else if (!gridMode && items.length > 1 && e.key === 'ArrowLeft') step(-1);
      else if (!gridMode && items.length > 1 && e.key === 'ArrowRight') step(1);
    };
    document.addEventListener('keydown', onKey);
    stage.append(prevBtn, nextBtn);
    bar.append(cap, dlA);
    wrap.append(head, gridWrap, stage, bar);
    document.body.appendChild(wrap);
    syncMode();
    closeB.focus();
  }

  function openBatchFilesModal(opts){
    const t = tr();
    const prevFocus = document.activeElement;
    const old = document.getElementById('hubBatchFilesModal');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const back = document.createElement('div');
    back.id = 'hubBatchFilesModal';
    back.className = 'hub-modal-backdrop';
    const box = document.createElement('div');
    box.className = 'hub-modal';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'hubBatchTitle');
    const head = document.createElement('div');
    head.className = 'hub-modal-head';
    const titleWrap = document.createElement('div');
    titleWrap.style.minWidth = '0';
    const title = document.createElement('div');
    title.id = 'hubBatchTitle';
    title.innerText = opts.title || t.fileListTitle.replace('{n}', String((opts.rows || []).length));
    titleWrap.appendChild(title);
    if (opts.subtitle) {
      const sub = document.createElement('div');
      sub.className = 'hub-modal-meta';
      sub.innerText = opts.subtitle;
      titleWrap.appendChild(sub);
    }
    const closeModal = () => {
      document.removeEventListener('keydown', onEsc);
      back.remove();
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
    back._cleanup = closeModal;
    const onEsc = (e) => { if (e.key === 'Escape') closeModal(); };
    document.addEventListener('keydown', onEsc);
    const cls = document.createElement('button');
    cls.type = 'button';
    cls.className = 'btn-mini';
    cls.innerText = t.closeBtn;
    cls.onclick = closeModal;
    head.append(titleWrap, cls);

    const body = document.createElement('div');
    body.className = 'hub-modal-body';
    (opts.rows || []).forEach((r) => {
      const row = document.createElement('div');
      row.className = 'hub-modal-row';
      const thumb = document.createElement(r.onPreview ? 'button' : 'div');
      if (r.onPreview) {
        thumb.type = 'button';
        thumb.onclick = () => { closeModal(); r.onPreview(); };
        thumb.title = t.previewBtn;
      }
      thumb.className = 'hub-modal-thumb';
      if (r.thumbUrl) {
        const im = document.createElement('img');
        im.src = r.thumbUrl;
        im.alt = r.name || '';
        im.loading = 'lazy';
        thumb.appendChild(im);
      } else {
        thumb.innerHTML = fileIcon(!!r.isDir, r.name || '');
      }
      const info = document.createElement('div');
      info.className = 'hub-modal-info';
      const nm = document.createElement('div');
      nm.className = 'hub-modal-name';
      nm.innerText = r.name || '';
      nm.title = r.name || '';
      const mt = document.createElement('div');
      mt.className = 'hub-modal-meta';
      mt.innerText = r.meta || '';
      info.append(nm, mt);
      const acts = document.createElement('div');
      acts.className = 'hub-modal-acts';
      (r.actions || []).forEach((a) => {
        acts.appendChild(buildSideCircleBtn({
          href: a.href,
          download: a.download,
          icon: a.icon,
          title: a.title,
          ariaLabel: a.ariaLabel || a.title,
          danger: !!a.danger,
          onClick: a.onClick ? () => { if (a.closeOnClick) closeModal(); a.onClick(); } : undefined,
        }));
      });
      row.append(thumb, info, acts);
      body.appendChild(row);
    });
    box.append(head, body);

    if (opts.zipUrl) {
      const foot = document.createElement('div');
      foot.className = 'hub-modal-foot';
      const dlAllA = document.createElement('a');
      dlAllA.className = 'btn-mini';
      dlAllA.href = opts.zipUrl;
      dlAllA.setAttribute('download', opts.zipName || 'teleport-files.zip');
      dlAllA.innerText = t.dlAll;
      if (opts.onDownloadAll) dlAllA.onclick = opts.onDownloadAll;
      foot.appendChild(dlAllA);
      box.appendChild(foot);
    }

    back.appendChild(box);
    back.onclick = (e) => { if (e.target === back) closeModal(); };
    document.body.appendChild(back);
    cls.focus();
  }

  async function openFolderModal(fileId, folderName){
    const t = tr();
    const prevFocus = document.activeElement;
    const old = document.getElementById('hubFolderModal');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const back = document.createElement('div');
    back.id = 'hubFolderModal';
    back.className = 'hub-modal-backdrop';
    const box = document.createElement('div');
    box.className = 'hub-modal';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'hubFolderTitle');
    const head = document.createElement('div');
    head.className = 'hub-modal-head';
    const title = document.createElement('span');
    title.id = 'hubFolderTitle';
    title.innerText = folderName;
    const closeModal = () => {
      if (ac) { try { ac.abort(); } catch (_) {} }
      document.removeEventListener('keydown', onEsc);
      back.remove();
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
    back._cleanup = closeModal;
    const onEsc = (e) => { if (e.key === 'Escape') closeModal(); };
    document.addEventListener('keydown', onEsc);
    const cls = document.createElement('button');
    cls.type = 'button';
    cls.className = 'btn-mini';
    cls.innerText = t.closeBtn;
    cls.onclick = closeModal;
    head.append(title, cls);
    const body = document.createElement('div');
    body.className = 'hub-modal-body';
    body.innerText = t.loading;
    box.append(head, body);
    back.appendChild(box);
    back.onclick = (e) => { if (e.target === back) closeModal(); };
    document.body.appendChild(back);
    cls.focus();
    try {
      const r = await fetch('/api/shared/' + encodeURIComponent(fileId) + '/tree?token=' + encodeURIComponent(tok()), ac ? { signal: ac.signal } : undefined);
      if (!back.isConnected) return;
      const d = r.ok ? await r.json() : null;
      if (!back.isConnected) return;
      body.innerHTML = '';
      if (d && d.truncated) {
        const warn = document.createElement('div');
        warn.className = 'hub-tree-warn';
        warn.setAttribute('role', 'status');
        warn.innerText = t.treeTruncated;
        body.appendChild(warn);
      }
      const files = (d && Array.isArray(d.files)) ? d.files : [];
      if (!files.length) { body.innerText = t.emptyFolder; return; }
      const gallery = files.filter((x) => x.is_image || x.is_media).map((x) => ({
        url: '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&subpath=' + encodeURIComponent(x.rel_path) + '&inline=1',
        dlUrl: '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&subpath=' + encodeURIComponent(x.rel_path),
        name: x.name,
        mime: x.mime || '',
      }));
      const listHost = document.createElement('div');
      listHost.style.display = 'flex';
      listHost.style.flexDirection = 'column';
      listHost.style.gap = '8px';
      const renderTreeRows = (q) => {
        listHost.innerHTML = '';
        const needle = (q || '').trim().toLowerCase();
        const shown = needle ? files.filter((x) => (x.rel_path || '').toLowerCase().includes(needle)) : files;
        shown.forEach((f) => {
          const row = document.createElement('div');
          row.className = 'hub-tree-row';
          const meta = document.createElement('div');
          meta.className = 'hub-tree-meta';
          const nm = document.createElement('div');
          nm.className = 'hub-tree-name';
          nm.title = f.rel_path;
          nm.innerText = f.rel_path;
          const sub = document.createElement('div');
          sub.className = 'hub-tree-sub';
          sub.innerText = fmtB(f.size || 0);
          meta.append(nm, sub);
          const acts = document.createElement('div');
          acts.className = 'file-actions';
          const dlUrl = '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&subpath=' + encodeURIComponent(f.rel_path);
          if (f.is_image || f.is_media) {
            const pv = document.createElement('button');
            pv.type = 'button';
            pv.className = 'btn-mini';
            pv.innerText = t.previewBtn;
            const gIdx = gallery.findIndex((g) => g.dlUrl === dlUrl);
            pv.onclick = () => openGalleryLightbox(gallery, gIdx >= 0 ? gIdx : 0);
            acts.appendChild(pv);
          }
          const dl = document.createElement('a');
          dl.className = 'btn-action';
          dl.href = dlUrl;
          dl.setAttribute('download', f.name);
          dl.innerText = t.dlBtn;
          acts.appendChild(dl);
          row.append(meta, acts);
          listHost.appendChild(row);
        });
      };
      if (files.length >= 8) {
        const inp = document.createElement('input');
        inp.type = 'search';
        inp.className = 'hub-filter-input';
        inp.style.maxWidth = 'none';
        inp.placeholder = t.filterPh;
        inp.oninput = () => renderTreeRows(inp.value);
        body.appendChild(inp);
      }
      body.appendChild(listHost);
      renderTreeRows('');
    } catch (_) {
      body.innerText = t.err;
    }
  }

  function dismissPairToast(peerId, requestId){
    const toast = document.getElementById('hubPairToast');
    if (!toast) return;
    if (!peerId && !requestId) { toast.remove(); return; }
    if (peerId && toast.dataset.fromId === peerId) { toast.remove(); return; }
    if (requestId && toast.dataset.requestId === requestId) { toast.remove(); }
  }

  function syncPairToastWithPeers(){
    const toast = document.getElementById('hubPairToast');
    if (!toast) return;
    const fromId = toast.dataset.fromId || '';
    const reqId = toast.dataset.requestId || '';
    const peer = st.peers.find((x) => x.id === fromId);
    if (!peer || peer.paired || !peer.pending_in || (reqId && peer.pending_in.request_id !== reqId)) {
      toast.remove();
    }
  }

  function showPairToast(p){
    if (!p || !p.from_id) return;
    const t = tr();
    const old = document.getElementById('hubPairToast');
    if (old) old.remove();
    const bar = document.createElement('div');
    bar.id = 'hubPairToast';
    bar.className = 'hub-toast-banner';
    bar.dataset.fromId = p.from_id || '';
    bar.dataset.requestId = p.request_id || '';
    bar.setAttribute('role', 'alert');
    bar.setAttribute('aria-live', 'assertive');
    const msg = document.createElement('span');
    msg.innerText = t.incomingPair.replace('{name}', p.from_name || '') + ' ' + fmtCode(p.code || '');
    const acts = document.createElement('div');
    acts.className = 'file-actions';
    const acc = document.createElement('button');
    acc.type = 'button';
    acc.className = 'btn-action';
    acc.innerText = t.accept;
    acc.onclick = () => { bar.remove(); apiPost('/api/peers/pair-respond', { request_id: p.request_id, accept: true }); };
    const rej = document.createElement('button');
    rej.type = 'button';
    rej.className = 'btn-mini';
    rej.innerText = t.reject;
    rej.onclick = () => { bar.remove(); apiPost('/api/peers/pair-respond', { request_id: p.request_id, accept: false }); };
    acts.append(acc, rej);
    bar.append(msg, acts);
    document.body.appendChild(bar);
    setTimeout(() => { if (bar.parentNode) bar.remove(); }, 30000);
  }

  function renderSessionWarnBar(){
    const old = document.getElementById('hubSessionWarnBar');
    if (!st.sessionWarnSec || st.sessionWarnSec <= 0) {
      if (old) old.remove();
      return;
    }
    const t = tr();
    let bar = old;
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'hubSessionWarnBar';
      bar.className = 'hub-session-bar';
      bar.setAttribute('role', 'status');
      bar.setAttribute('aria-live', 'polite');
      const sec = document.getElementById('peerSection');
      if (sec && sec.parentNode) sec.parentNode.insertBefore(bar, sec);
      else document.body.prepend(bar);
    }
    bar.innerHTML = '';
    const txt = document.createElement('span');
    txt.innerText = t.sessionWarn.replace('{sec}', String(Math.max(1, Math.round(st.sessionWarnSec))));
    const ext = document.createElement('button');
    ext.type = 'button';
    ext.className = 'btn-mini';
    ext.innerText = t.extendBtn;
    ext.onclick = async () => {
      const r = await apiPost('/api/session/extend', {});
      if (r.ok) { st.sessionWarnSec = 0; renderSessionWarnBar(); }
    };
    bar.append(txt, ext);
  }

  function guessDeviceName(){
    const ua = navigator.userAgent || '';
    let os = 'Web';
    if (/iPhone/i.test(ua)) os = 'iPhone';
    else if (/iPad/i.test(ua)) os = 'iPad';
    else if (/Android/i.test(ua)) os = 'Android';
    else if (/Windows/i.test(ua)) os = 'Windows';
    else if (/Mac OS X/i.test(ua)) os = 'macOS';
    else if (/Linux/i.test(ua)) os = 'Linux';
    let br = 'Browser';
    if (/Edg\//i.test(ua)) br = 'Edge';
    else if (/Chrome\//i.test(ua)) br = 'Chrome';
    else if (/Firefox\//i.test(ua)) br = 'Firefox';
    else if (/Safari\//i.test(ua)) br = 'Safari';
    return br + ' · ' + os;
  }

  function pushFeed(peerId, item){
    if (!st.feeds[peerId]) st.feeds[peerId] = [];
    if (item.uid && st.feeds[peerId].some((x) => x.uid === item.uid)) return;
    if (!item.ts) item.ts = Date.now();
    st.feeds[peerId].push(item);
  }

  async function apiPost(path, body){
    return fetch(path + '?token=' + encodeURIComponent(tok()), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
  }

  function showComposerError(msg){
    st.composerError = msg || '';
    const el = document.getElementById('hubComposerErr');
    const txt = document.getElementById('hubComposerErrText');
    if (el && txt) {
      txt.innerText = st.composerError;
      el.classList.toggle('hidden', !st.composerError);
    }
  }

  function copyIconValue(val, btn, t){
    const done = () => {
      btn.innerHTML = ICO.checkmark;
      btn.classList.add('copied');
      btn.title = t.copied;
      btn.setAttribute('aria-label', t.copied);
      clearTimeout(btn._cpTimer);
      btn._cpTimer = setTimeout(() => {
        btn.innerHTML = ICO.copy;
        btn.classList.remove('copied');
        btn.title = t.copy;
        btn.setAttribute('aria-label', t.copy);
      }, 1500);
    };
    const fallback = () => {
      const ta = document.createElement('textarea');
      ta.value = val;
      ta.readOnly = true;
      ta.style.position = 'fixed';
      ta.style.top = '0';
      ta.style.left = '-9999px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      try { ta.setSelectionRange(0, 99999); } catch (_) {}
      try { if (document.execCommand('copy')) done(); } catch (_) {}
      document.body.removeChild(ta);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).then(done).catch(fallback);
      return;
    }
    fallback();
  }

  const SEP_GAP_MS = 3600000;
  const CLUSTER_GAP_MS = 120000;
  const WIDE_GAP_MS = 900000;
