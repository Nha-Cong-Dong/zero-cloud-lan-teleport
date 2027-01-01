  function relayStatusText(r){
    const t = tr();
    if (r.status === 'done') return fmtB(r.size);
    if (r.status === 'error') return fmtB(r.size) + ' · ' + (r.reason || t.err);
    if (r.status === 'uploading') return fmtB(r.size) + ' · ' + t.sending.replace('{p}', String(r.pct || 0));
    if (r.status === 'ready') return fmtB(r.size) + ' · ' + (r.from_id === st.myId ? t.waitRecv : t.readyDl);
    if (r.from_id === st.myId && r.mode === 'stream') return fmtB(r.size) + ' · ' + t.waitRecv;
    if (r.to_id === st.myId && r.mode === 'buffer' && r.status === 'waiting') return fmtB(r.size) + ' · ' + t.waitSender;
    return fmtB(r.size);
  }

  function isImageFile(f){
    if (!f) return false;
    const tp = String(f.type || '').toLowerCase();
    const nm = String(f.name || '').toLowerCase();
    if (tp === 'image/svg+xml' || /\.svg$/.test(nm)) return false;
    return tp.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp|ico)$/.test(nm);
  }

  function stageFilesFor(targetKey, fileList){
    const list = Array.from(fileList || []);
    if (!list.length) return;
    const bucket = st.stagedFiles[targetKey] || (st.stagedFiles[targetKey] = []);
    list.forEach((f) => {
      const dup = bucket.some((it) => it.file && it.file.name === f.name && it.file.size === f.size && it.file.lastModified === f.lastModified);
      if (dup) return;
      const img = isImageFile(f);
      let url = '';
      if (img) {
        try { url = URL.createObjectURL(f); } catch (_) { url = ''; }
      }
      bucket.push({ id: ++st.stageSeq, file: f, url, isImage: img });
    });
    refreshCurrentStagingTray();
  }

  async function pasteClipboardFor(targetKey, msgInp){
    const t = tr();
    const g = window.ZclGuest || {};
    const nameFn = g.pasteFilename || ((f) => f);
    showComposerError('');
    try {
      if (navigator.clipboard && typeof navigator.clipboard.read === 'function') {
        const items = await navigator.clipboard.read();
        const files = [];
        let pastedText = '';
        for (let i = 0; i < items.length; i++) {
          const types = items[i].types || [];
          const imgType = types.find((tp) => tp.startsWith('image/'));
          if (imgType) {
            const blob = await items[i].getType(imgType);
            const ext = imgType.split('/')[1] ? imgType.split('/')[1].replace(/[^a-z0-9]/gi, '') : 'png';
            const f = nameFn(new File([blob], 'image.' + (ext || 'png'), { type: imgType }));
            files.push(f);
          } else if (!pastedText && types.includes('text/plain')) {
            const tb = await items[i].getType('text/plain');
            pastedText = (await tb.text()) || '';
          }
        }
        if (files.length) {
          stageFilesFor(targetKey, files);
          return;
        }
        if (pastedText.trim() && msgInp) {
          const cur = msgInp.value;
          msgInp.value = cur ? (cur + (cur.endsWith('\n') ? '' : '\n') + pastedText) : pastedText;
          msgInp.dispatchEvent(new Event('input', { bubbles: true }));
          msgInp.focus();
          return;
        }
        showComposerError(t.pasteClipEmpty);
        return;
      }
      if (navigator.clipboard && typeof navigator.clipboard.readText === 'function') {
        const txt = await navigator.clipboard.readText();
        if (txt && txt.trim() && msgInp) {
          const cur = msgInp.value;
          msgInp.value = cur ? (cur + (cur.endsWith('\n') ? '' : '\n') + txt) : txt;
          msgInp.dispatchEvent(new Event('input', { bubbles: true }));
          msgInp.focus();
          return;
        }
      }
    } catch (_) {}
    if (msgInp) msgInp.focus();
    showComposerError(t.pasteClipHint);
  }

  function removeStagedItem(targetKey, itemId){
    const bucket = st.stagedFiles[targetKey];
    if (!bucket) return;
    const idx = bucket.findIndex((x) => x.id === itemId);
    if (idx < 0) return;
    const [rm] = bucket.splice(idx, 1);
    if (rm && rm.url) { try { URL.revokeObjectURL(rm.url); } catch (_) {} }
    if (bucket.length === 0) delete st.stagedFiles[targetKey];
    refreshCurrentStagingTray();
  }

  function takeStagedFiles(targetKey){
    const bucket = st.stagedFiles[targetKey];
    if (!bucket || !bucket.length) return [];
    const files = bucket.map((x) => x.file);
    bucket.forEach((x) => { if (x.url) { try { URL.revokeObjectURL(x.url); } catch (_) {} } });
    delete st.stagedFiles[targetKey];
    refreshCurrentStagingTray();
    return files;
  }

  function refreshCurrentStagingTray(){
    const tray = document.getElementById('hubStagingTray');
    if (!tray) return;
    const targetKey = st.selected || 'host';
    const items = st.stagedFiles[targetKey] || [];
    tray.innerHTML = '';
    tray.classList.toggle('hidden', items.length === 0);
    const compEl = document.querySelector('#peerSection .hub-composer');
    if (compEl && compEl._syncSendState) compEl._syncSendState();
    if (items.length === 0) return;
    const t = tr();
    const addBtn = document.createElement('button');
    addBtn.type = 'button';
    addBtn.className = 'hub-stage-add';
    addBtn.title = t.addMoreFilesTip;
    addBtn.setAttribute('aria-label', t.addMoreFilesTip);
    addBtn.innerHTML = ICO_ADD;
    addBtn.onclick = () => {
      if (targetKey === 'host') {
        const g = window.ZclGuest;
        if (g && g.openFilePicker) g.openFilePicker();
      } else {
        const p = document.getElementById('hubPeerFilePicker');
        if (p) p.click();
      }
    };
    tray.appendChild(addBtn);
    items.forEach((it) => {
      const wrap = document.createElement('div');
      wrap.className = 'hub-stage-item';
      const card = document.createElement('div');
      card.className = 'hub-stage-card' + (it.isImage ? '' : ' is-file');
      card.title = it.file.name || '';
      if (it.isImage && it.url) {
        const im = document.createElement('img');
        im.src = it.url;
        im.alt = it.file.name || t.previewAlt;
        card.appendChild(im);
      } else {
        const ic = document.createElement('span');
        ic.innerHTML = fileIcon(false, it.file.name);
        const nm = document.createElement('span');
        nm.className = 'hub-stage-name';
        nm.innerText = it.file.name || '';
        card.append(ic, nm);
      }
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'hub-stage-rm';
      rm.title = t.removeStagedTip;
      rm.setAttribute('aria-label', t.removeStagedTip);
      rm.innerHTML = ICO.dismiss;
      rm.onclick = () => removeStagedItem(targetKey, it.id);
      wrap.append(card, rm);
      tray.appendChild(wrap);
    });
  }

  function buildSideCircleBtn(opts){
    const isLink = !!opts.href;
    const el = document.createElement(isLink ? 'a' : 'button');
    if (!isLink) el.type = 'button';
    el.className = 'hub-photo-circle-btn' + (opts.danger ? ' danger' : '');
    if (opts.href) el.href = opts.href;
    if (opts.download) el.setAttribute('download', opts.download);
    if (opts.title) {
      el.title = opts.title;
      el.setAttribute('aria-label', opts.ariaLabel || opts.title);
    }
    el.innerHTML = opts.icon || '';
    if (opts.onClick) el.onclick = opts.onClick;
    return el;
  }

  function photoGridLayoutSpec(count, compact){
    if (compact) {
      if (count <= 2) return { rows: [count], width: 268, rowH: 120 };
      if (count === 3) return { rows: [3], width: 280, rowH: 94 };
      if (count === 4) return { rows: [2, 2], width: 276, rowH: 112 };
      if (count === 5) return { rows: [3, 2], width: 280, rowH: 96 };
      if (count === 6) return { rows: [3, 3], width: 280, rowH: 94 };
      if (count === 7) return { rows: [4, 3], width: 280, rowH: 82 };
      return { rows: [4, 4], width: 280, rowH: 80 };
    }
    if (count <= 2) return { rows: [2], width: 332, rowH: 136 };
    if (count === 3) return { rows: [3], width: 470, rowH: 126 };
    if (count === 4) return { rows: [4], width: 540, rowH: 118 };
    if (count === 5) return { rows: [5], width: 580, rowH: 108 };
    if (count === 6) return { rows: [3, 3], width: 470, rowH: 116 };
    if (count === 7) return { rows: [4, 3], width: 540, rowH: 114 };
    return { rows: [4, 4], width: 540, rowH: 114 };
  }

  function fileCardMeta(name, isDir){
    if (isDir) return { cat: 'other', badge: 'DIR' };
    const dot = String(name || '').lastIndexOf('.');
    const ext = dot > 0 ? String(name).slice(dot + 1).toLowerCase() : '';
    const badge = (ext ? ext.toUpperCase().slice(0, 5) : 'FILE');
    if (ext === 'pdf') return { cat: 'pdf', badge };
    if (ext === 'doc' || ext === 'docx' || ext === 'rtf' || ext === 'odt') return { cat: 'doc', badge };
    if (ext === 'xls' || ext === 'xlsx' || ext === 'csv' || ext === 'ods') return { cat: 'sheet', badge };
    if (ext === 'ppt' || ext === 'pptx' || ext === 'odp') return { cat: 'slide', badge };
    if (ext === 'zip' || ext === 'rar' || ext === '7z' || ext === 'tar' || ext === 'gz' || ext === 'bz2' || ext === 'xz') return { cat: 'archive', badge };
    if (ext === 'mp3' || ext === 'wav' || ext === 'flac' || ext === 'ogg' || ext === 'm4a' || ext === 'aac' || ext === 'opus') return { cat: 'audio', badge };
    if (ext === 'svg') return { cat: 'svg', badge };
    if (ext === 'txt' || ext === 'md' || ext === 'json' || ext === 'xml' || ext === 'yaml' || ext === 'yml' || ext === 'py' || ext === 'js' || ext === 'ts' || ext === 'html' || ext === 'css' || ext === 'kt' || ext === 'java' || ext === 'c' || ext === 'cpp' || ext === 'rs' || ext === 'go' || ext === 'sh' || ext === 'ps1' || ext === 'bat' || ext === 'log' || ext === 'ini' || ext === 'toml' || ext === 'sql') return { cat: 'code', badge };
    return { cat: 'other', badge };
  }

  function populateFileCardEl(el, name, isDir, subtitle){
    const info = fileCardMeta(name, isDir);
    el.dataset.cat = info.cat;
    const isTile = el.classList && el.classList.contains('is-file-tile');
    const badge = document.createElement('span');
    badge.className = 'hub-fc-badge';
    badge.innerText = info.badge;
    const ico = document.createElement('span');
    ico.className = 'hub-fc-ico';
    ico.innerHTML = fileIcon(!!isDir, name);
    const nm = document.createElement('span');
    nm.className = 'hub-fc-name';
    nm.innerText = name || '';
    if (isTile) {
      el.append(badge, ico, nm);
      if (subtitle) {
        const sub = document.createElement('span');
        sub.className = 'hub-fc-sub';
        sub.innerText = subtitle;
        el.appendChild(sub);
      }
      return;
    }
    const body = document.createElement('span');
    body.className = 'hub-fc-body';
    const head = document.createElement('span');
    head.className = 'hub-fc-head';
    head.append(nm, badge);
    body.appendChild(head);
    if (subtitle) {
      const sub = document.createElement('span');
      sub.className = 'hub-fc-sub';
      sub.innerText = subtitle;
      body.appendChild(sub);
    }
    el.append(ico, body);
  }

  function buildSingleFileCard(name, isDir, subtitle, onClick){
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'hub-file-card';
    btn.title = subtitle ? (name + ' · ' + subtitle) : (name || '');
    btn.setAttribute('aria-label', subtitle ? (name + ' (' + subtitle + ')') : (name || ''));
    populateFileCardEl(btn, name, isDir, subtitle);
    if (onClick) btn.onclick = onClick;
    else btn.style.cursor = 'default';
    return btn;
  }

  function buildBalancedPhotoGrid(items, onOpenIndex){
    const t = tr();
    const showMax = Math.min(8, items.length);
    const compact = window.innerWidth < 768;
    const spec = photoGridLayoutSpec(showMax, compact);
    const grid = document.createElement('div');
    grid.className = 'hub-photo-grid';
    grid.style.width = 'min(' + spec.width + 'px, 74vw)';
    let cursor = 0;
    spec.rows.forEach((rowLen) => {
      const row = document.createElement('div');
      row.className = 'hub-photo-row';
      for (let j = 0; j < rowLen && cursor < showMax; j++, cursor++) {
        const idx = cursor;
        const it = items[idx];
        const tile = document.createElement('button');
        tile.type = 'button';
        tile.className = 'hub-photo-tile';
        tile.style.height = spec.rowH + 'px';
        tile.setAttribute('aria-label', it.name || t.previewAlt);
        if (it.isFileCard || !it.url) {
          tile.classList.add('is-file-tile');
          tile.title = it.name || '';
          populateFileCardEl(tile, it.name, !!it.isDir, '');
        } else if (it.isVideo || isVideoName(it.name)) {
          const v = document.createElement('video');
          v.src = it.url + '#t=0.1';
          v.muted = true;
          v.playsInline = true;
          v.preload = 'metadata';
          tile.appendChild(v);
          if (!(idx === 7 && items.length > 8)) {
            const playOv = document.createElement('span');
            playOv.className = 'hub-video-play-badge compact';
            playOv.innerHTML = PLAY_TRI_SVG;
            tile.appendChild(playOv);
          }
        } else {
          const im = document.createElement('img');
          im.src = it.url;
          im.alt = it.name || t.previewAlt;
          im.loading = 'lazy';
          tile.appendChild(im);
        }
        tile.onclick = () => onOpenIndex(idx);
        if (idx === 7 && items.length > 8) {
          const ov = document.createElement('span');
          ov.className = 'hub-thumb-more';
          ov.innerText = '+' + (items.length - 8);
          tile.appendChild(ov);
        }
        row.appendChild(tile);
      }
      grid.appendChild(row);
    });
    return grid;
  }

  function putThumbUrl(key, file){
    if (!key || !file) return '';
    if (st.thumbUrls[key]) return st.thumbUrls[key];
    const keys = Object.keys(st.thumbUrls);
    while (keys.length >= 64) {
      const oldest = keys.shift();
      if (oldest) {
        try { URL.revokeObjectURL(st.thumbUrls[oldest]); } catch (_) {}
        delete st.thumbUrls[oldest];
      }
    }
    try { st.thumbUrls[key] = URL.createObjectURL(file); } catch (_) { return ''; }
    return st.thumbUrls[key] || '';
  }

  function buildRelayCard(r){
    const t = tr();
    const isMine = r.from_id === st.myId;
    let thumbUrl = '';
    if (r.file && isImageFile(r.file)) {
      thumbUrl = putThumbUrl('r:' + r.relay_id, r.file);
    }
    if (r.status === 'done') {
      const block = document.createElement('div');
      block.className = 'hub-photo-block ' + (isMine ? 'mine' : 'theirs');
      block.dataset.relayId = r.relay_id;
      if (thumbUrl) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'hub-photo-single';
        btn.setAttribute('aria-label', r.filename || t.previewAlt);
        const im = document.createElement('img');
        im.src = thumbUrl;
        im.alt = r.filename || t.previewAlt;
        im.loading = 'lazy';
        btn.onclick = () => openGalleryLightbox([{ url: thumbUrl, dlUrl: thumbUrl, name: r.filename }], 0);
        btn.appendChild(im);
        block.appendChild(btn);
      } else {
        block.appendChild(buildSingleFileCard(r.filename, false, fmtB(r.size || 0), null));
      }
      return block;
    }

    const wrap = document.createElement('div');
    wrap.className = 'hub-msg-row ' + (isMine ? 'mine' : 'theirs');
    wrap.dataset.relayId = r.relay_id;

    const row = document.createElement('div');
    row.className = 'hub-bubble-file ' + (isMine ? 'mine' : 'theirs');
    row.dataset.role = 'card';

    let thumbEl = null;
    if (thumbUrl) {
      const th = document.createElement('img');
      th.className = 'file-thumb';
      th.src = thumbUrl;
      th.alt = t.previewAlt;
      th.onclick = () => openGalleryLightbox([{ url: thumbUrl, dlUrl: thumbUrl, name: r.filename }], 0);
      thumbEl = th;
    } else {
      const ico = document.createElement('div');
      ico.className = 'hub-file-ico';
      ico.innerHTML = fileIcon(false, r.filename);
      thumbEl = ico;
    }

    const det = document.createElement('div');
    det.className = 'file-details';
    const fn = document.createElement('div');
    fn.className = 'file-name';
    fn.title = r.filename;
    fn.innerText = r.filename;
    const meta = document.createElement('div');
    meta.className = 'file-meta';
    meta.dataset.role = 'meta';
    meta.innerText = relayStatusText(r);
    const pbg = document.createElement('div');
    pbg.className = 'progress-bar-bg hidden';
    pbg.dataset.role = 'barwrap';
    const pf = document.createElement('div');
    pf.className = 'progress-bar-fill';
    pf.dataset.role = 'bar';
    pbg.appendChild(pf);
    det.append(fn, meta, pbg);
    row.append(thumbEl, det);

    const act = document.createElement('div');
    act.className = 'hub-side-acts';
    act.dataset.role = 'act';

    wrap.append(row, act);
    syncRelayCard(wrap, r, t);
    return wrap;
  }

  function syncRelayCard(wrap, r, t){
    const card = wrap.querySelector('[data-role="card"]') || wrap;
    card.classList.toggle('error', r.status === 'error');
    const meta = wrap.querySelector('[data-role="meta"]');
    const barWrap = wrap.querySelector('[data-role="barwrap"]');
    const bar = wrap.querySelector('[data-role="bar"]');
    const act = wrap.querySelector('[data-role="act"]');
    if (meta) meta.innerText = relayStatusText(r);
    if (barWrap && bar) {
      const showBar = r.status === 'uploading';
      barWrap.classList.toggle('hidden', !showBar);
      bar.style.width = (r.pct || 0) + '%';
      bar.style.background = 'var(--accent-strong)';
    }
    if (act) {
      act.innerHTML = '';
      if (r.to_id === st.myId && (r.mode === 'stream' || r.status === 'ready') && r.status !== 'done' && r.status !== 'error') {
        act.appendChild(buildSideCircleBtn({
          href: '/api/relay/download/' + encodeURIComponent(r.relay_id) + '?token=' + encodeURIComponent(tok()),
          download: r.filename,
          icon: ICO.arrow_download,
          title: t.dlBtn,
          ariaLabel: t.dlBtn + ': ' + r.filename,
        }));
      }
      if (r.status === 'error' && r.to_id === st.myId && r.reoffer_available && r.from_id) {
        const ro = buildSideCircleBtn({
          icon: ICO.arrow_clockwise,
          title: t.reofferBtn,
          onClick: async () => {
            ro.disabled = true;
            const res = await apiPost('/api/relay/reoffer', { from_id: r.from_id, filename: r.filename });
            if (res.ok) ro.title = t.reofferSent;
            else ro.disabled = false;
          },
        });
        act.appendChild(ro);
      }
      if (r.status !== 'done' && r.status !== 'error') {
        act.appendChild(buildSideCircleBtn({
          icon: ICO.dismiss,
          title: t.cancel,
          danger: true,
          onClick: () => {
            r.status = 'canceled';
            if (r.xhr) { try { r.xhr.abort(); } catch (_) {} r.xhr = null; }
            r._blob = null;
            r._blobPromise = null;
            apiPost('/api/relay/cancel/' + encodeURIComponent(r.relay_id), {});
          },
        }));
      }
      act.classList.toggle('hidden', act.childElementCount === 0);
    }
  }

  function updateRelayInDom(relayId){
    const r = st.relays[relayId];
    const row = document.querySelector('[data-relay-id="' + relayId + '"]');
    if (r && row) syncRelayCard(row, r, tr());
  }

