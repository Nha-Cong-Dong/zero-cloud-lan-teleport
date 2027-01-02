  function renderPeerFeed(peer){
    const feed = document.getElementById('hubPeerFeed');
    if (!feed) return;
    const t = tr();
    const rawItems = st.feeds[peer.id] || [];
    const q = (st.searchQuery || '').trim().toLowerCase();
    const items = q ? rawItems.filter((it) => {
      if (it.kind === 'text') return String(it.text || '').toLowerCase().includes(q);
      if (it.kind === 'relay') {
        const r = st.relays[it.relay_id] || it;
        return String(r.filename || '').toLowerCase().includes(q);
      }
      return false;
    }) : rawItems;
    updateSearchCount(items.length);

    const sig = q + '||' + items.map((it) => {
      if (it.kind === 'relay') {
        const r = st.relays[it.relay_id] || it;
        return it.uid + ':' + (r.status || '') + ':' + (r.done_count || 0);
      }
      return it.uid + ':' + (it.status || '');
    }).join('|');
    if (st._peerFeedSig[peer.id] === sig && feed.childElementCount > 0) return;
    const wasPinned = (feed.scrollHeight - feed.scrollTop - feed.clientHeight) <= 48 || feed.childElementCount === 0;
    const prevTop = feed.scrollTop;
    const prevCount = Array.isArray(feed._renderedUids) ? feed._renderedUids.length : 0;
    st._peerFeedSig[peer.id] = sig;
    if (items.length === 0) {
      feed.innerHTML = '';
      feed._renderedPeerId = peer.id;
      feed._renderedUids = [];
      feed._prevTs = null;
      feed._prevMine = null;
      const em = document.createElement('div');
      em.className = 'empty-state';
      const txt = document.createElement('div');
      txt.innerText = q ? t.searchResults.replace('{n}', '0') : (isTouchLike() ? t.emptyMobile : t.emptyFeed);
      em.appendChild(txt);
      if (!q && isTouchLike()) {
        const cta = document.createElement('button');
        cta.type = 'button';
        cta.className = 'btn-action';
        cta.innerText = t.pickFilesCta;
        cta.onclick = () => { const p = document.getElementById('hubPeerFilePicker'); if (p) p.click(); };
        em.appendChild(cta);
      }
      feed.appendChild(em);
      syncScrollFab('hubPeerFeed', peer.id);
      return;
    }

    // Gom nhóm ảnh relay hoàn tất liên tiếp (cùng phía trong 5 giây) giống Host-Web và App-App
    const grouped = [];
    for (let i = 0; i < items.length; i++) {
      const it = items[i];
      if (it.kind === 'relay') {
        const r = st.relays[it.relay_id] || it;
        const isImgDone = r.status === 'done' && r.file && isImageFile(r.file);
        if (isImgDone) {
          const run = [{ it, r, url: putThumbUrl('r:' + r.relay_id, r.file) }];
          let j = i + 1;
          while (j < items.length && items[j].kind === 'relay') {
            const nr = st.relays[items[j].relay_id] || items[j];
            const dt = Math.abs(Number(items[j].ts || 0) - Number(items[j - 1].ts || 0));
            if (nr.status === 'done' && nr.from_id === r.from_id && nr.file && isImageFile(nr.file) && dt <= PHOTO_GROUP_WINDOW_MS) {
              run.push({ it: items[j], r: nr, url: putThumbUrl('r:' + nr.relay_id, nr.file) });
              j++;
            } else break;
          }
          if (run.length >= 2) {
            grouped.push({ kind: 'relay_photo_group', runs: run, from_id: r.from_id, ts: Number(it.ts || 0), uid: run.map((x) => x.it.uid).join(',') });
            i = j - 1;
            continue;
          }
        }
      }
      grouped.push(it);
    }

    feed.innerHTML = '';
    let prevTs = null;
    let prevMine = null;
    const isAppendNew = !q && feed._renderedPeerId === peer.id && items.length > prevCount;
    for (let idx = 0; idx < grouped.length; idx++) {
      const it = grouped[idx];
      const itemTs = Number(it.ts || 0);
      const isMine = it.kind === 'text'
        ? (it.from_id === st.myId)
        : (it.kind === 'relay_photo_group' ? (it.from_id === st.myId) : ((st.relays[it.relay_id] || it).from_id === st.myId));
      const hasSep = itemTs > 0 && needsSeparator(prevTs, itemTs);
      const gapPx = messageGapPx(prevTs, prevMine, itemTs, isMine);
      if (hasSep) {
        const sep = buildTimeSeparator(itemTs, t);
        if (sep) {
          if (gapPx > 0) sep.style.marginTop = gapPx + 'px';
          feed.appendChild(sep);
        }
      }
      let node = null;
      if (it.kind === 'text') {
        node = buildTextBubble(it.text || '', isMine, t, itemTs, {
          status: it.status || '',
          errorText: it.errorText || '',
          onRetry: it.onRetry || null,
          animate: isAppendNew && idx === grouped.length - 1,
          onDelete: () => {
            st.feeds[peer.id] = (st.feeds[peer.id] || []).filter((x) => x.uid !== it.uid);
            saveFeedsToSession();
            st._peerFeedSig[peer.id] = '';
            renderPeerFeed(peer);
          },
        });
      } else if (it.kind === 'relay_photo_group') {
        const block = document.createElement('div');
        block.className = 'hub-photo-block ' + (isMine ? 'mine' : 'theirs');
        const gal = it.runs.map((x) => ({ url: x.url, dlUrl: x.url, name: x.r.filename || '' }));
        block.appendChild(buildBalancedPhotoGrid(gal, (openIdx) => openGalleryLightbox(gal, openIdx)));
        node = block;
      } else if (it.kind === 'relay') {
        node = buildRelayCard(st.relays[it.relay_id] || it);
      }
      if (node) {
        if (!hasSep && gapPx > 0) node.style.marginTop = gapPx + 'px';
        else if (hasSep) node.style.marginTop = '6px';
        feed.appendChild(node);
      }
      if (itemTs > 0) {
        prevTs = itemTs;
        prevMine = isMine;
      }
    }
    feed._renderedPeerId = peer.id;
    feed._renderedUids = items.map((it) => it.uid);
    feed._prevTs = prevTs;
    feed._prevMine = prevMine;
    if (wasPinned) {
      feed.scrollTop = feed.scrollHeight;
      st.unseenScroll[peer.id] = 0;
    } else {
      feed.scrollTop = prevTop;
      if (isAppendNew) st.unseenScroll[peer.id] = (st.unseenScroll[peer.id] || 0) + (items.length - prevCount);
    }
    syncScrollFab('hubPeerFeed', peer.id);
  }

  function syncHostUploadRow(row, u){
    const pct = u.status === 'done' ? 100 : (u.total > 0 ? Math.min(100, Math.round((u.loaded / u.total) * 100)) : 0);
    const card = row.querySelector('[data-role="card"]') || row;
    const meta = row.querySelector('[data-role="meta"]');
    const barWrap = row.querySelector('[data-role="barwrap"]');
    const bar = row.querySelector('[data-role="bar"]');
    if (meta) meta.innerText = u.metaText || '';
    if (barWrap && bar) {
      const showBar = u.status === 'uploading' || u.status === 'queued' || u.status === 'waiting_approval' || u.status === 'paused';
      barWrap.classList.toggle('hidden', !showBar);
      bar.style.width = (u.status === 'waiting_approval' ? 35 : pct) + '%';
      bar.style.background = (u.status === 'waiting_approval' || u.status === 'paused') ? 'var(--warning)' : 'var(--accent-strong)';
    }
    card.classList.toggle('error', u.status === 'error');
  }

  function syncGlobalTransferBar(){
    const bar = document.getElementById('hubGlobalTransferBar');
    const g = window.ZclGuest;
    if (!bar || !g || !g.getTransferSummary) return;
    const sum = g.getTransferSummary();
    const show = sum.activeCount > 0 || sum.pausedCount > 0;
    bar.classList.toggle('hidden', !show);
    if (!show) return;
    const t = tr();
    const meta = document.getElementById('hubGlobalXferMeta');
    const fill = document.getElementById('hubGlobalXferFill');
    const acts = document.getElementById('hubGlobalXferActs');
    if (meta) {
      const parts = [];
      if (sum.activeCount > 0) parts.push(t.globalSending.replace('{n}', String(sum.activeCount)).replace('{pct}', String(sum.pct)));
      else parts.push(t.globalPaused.replace('{n}', String(sum.pausedCount)).replace('{pct}', String(sum.pct)));
      parts.push(fmtB(sum.loadedBytes) + ' / ' + fmtB(sum.totalBytes));
      if (sum.speedText) parts.push(sum.speedText);
      if (sum.etaText) parts.push(sum.etaText);
      meta.innerText = parts.join(' · ');
    }
    if (fill) {
      fill.style.width = sum.pct + '%';
      fill.style.background = sum.activeCount > 0 ? 'var(--accent-strong)' : 'var(--warning)';
    }
    if (acts) {
      const sig = (sum.activeCount > 0 ? '1' : '0') + ':' + (sum.pausedCount > 0 ? '1' : '0') + ':' + (sum.errCount > 0 ? '1' : '0') + ':' + ((g.getLang && g.getLang()) || 'vi');
      if (acts.dataset.sig !== sig) {
        acts.dataset.sig = sig;
        acts.innerHTML = '';
        if (sum.activeCount > 0) {
          const pb = document.createElement('button');
          pb.type = 'button'; pb.className = 'btn-mini'; pb.innerText = t.pauseAll;
          pb.onclick = () => g.pauseAllUploads && g.pauseAllUploads();
          acts.appendChild(pb);
        }
        if (sum.pausedCount > 0) {
          const rb = document.createElement('button');
          rb.type = 'button'; rb.className = 'btn-action'; rb.innerText = t.resumeAll;
          rb.onclick = () => g.resumeAllUploads && g.resumeAllUploads();
          acts.appendChild(rb);
        }
        const cb = document.createElement('button');
        cb.type = 'button'; cb.className = 'btn-mini btn-danger'; cb.innerText = t.cancelAll;
        cb.onclick = () => g.cancelAllUploads && g.cancelAllUploads();
        acts.appendChild(cb);
      }
    }
  }

  function onUploadProgressTick(){
    if (st.selected !== 'host') return;
    const g = window.ZclGuest;
    const feed = document.getElementById('hubHostFeed');
    if (!g || !g.getHostState || !feed) return;
    const hs = g.getHostState();
    const uploads = hs.uploads || [];
    const t = tr();
    const batchGroups = {};
    uploads.forEach((u) => {
      if (u.batchId) {
        if (!batchGroups[u.batchId]) batchGroups[u.batchId] = [];
        batchGroups[u.batchId].push(u);
      }
    });
    uploads.forEach((u) => {
      if (u.batchId && batchGroups[u.batchId] && batchGroups[u.batchId].length >= 2) return;
      const row = feed.querySelector('[data-upload-uid="' + u.uid + '"]');
      if (row) syncHostUploadRow(row, u);
    });
    Object.keys(batchGroups).forEach((bid) => {
      const items = batchGroups[bid];
      if (items.length < 2) return;
      const bRow = feed.querySelector('[data-upload-batch="' + bid + '"]');
      if (bRow) syncHostUploadBatchRow(bRow, items, t);
    });
    syncGlobalTransferBar();
  }

  function isVideoUpload(u){
    if (!u || !u.file) return false;
    const f = u.file;
    return !!(f.type && f.type.startsWith('video/')) || isVideoName(f.name || u.relPath || '');
  }

  function getUploadThumbUrl(u){
    if (!u || !u.file) return '';
    const f = u.file;
    const isImg = (f.type && f.type.startsWith('image/')) || /\.(png|jpe?g|webp|gif|bmp|ico)$/i.test(f.name || '');
    const isVid = isVideoUpload(u);
    if (!isImg && !isVid) return '';
    return putThumbUrl(u.uid, f);
  }

  function syncHostUploadBatchRow(row, items, t){
    const totalCount = items.length;
    const doneCount = items.filter((u) => u.status === 'done').length;
    const errCount = items.filter((u) => u.status === 'error' || u.status === 'canceled').length;
    const activeCount = items.filter((u) => u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval').length;
    const activeItems = items.filter((u) => u.status !== 'canceled');
    const totalBytes = activeItems.reduce((a, u) => a + (u.total || 0), 0);
    const doneBytes = activeItems.reduce((a, u) => a + (u.status === 'done' ? (u.total || 0) : (u.loaded || 0)), 0);
    const allBytes = items.reduce((a, u) => a + (u.total || 0), 0);
    const pct = totalBytes > 0 ? Math.min(100, Math.round((doneBytes / totalBytes) * 100)) : (activeCount === 0 ? 100 : 0);

    const meta = row.querySelector('[data-role="batch-meta"]');
    const barWrap = row.querySelector('[data-role="batch-barwrap"]');
    const bar = row.querySelector('[data-role="batch-bar"]');
    if (meta) {
      if (activeCount > 0) meta.innerText = t.sendingBatch.replace('{done}', String(doneCount)).replace('{total}', String(totalCount)).replace('{pct}', String(pct));
      else if (errCount > 0) meta.innerText = t.batchHasErrors.replace('{done}', String(doneCount)).replace('{total}', String(totalCount)).replace('{err}', String(errCount));
      else meta.innerText = t.sentBatch.replace('{total}', String(totalCount)).replace('{size}', fmtB(allBytes));
    }
    if (barWrap && bar) {
      barWrap.classList.toggle('hidden', activeCount === 0);
      bar.style.width = pct + '%';
      bar.style.background = 'var(--accent-strong)';
    }
    const card = row.querySelector('[data-role="card"]') || row;
    card.classList.toggle('error', activeCount === 0 && errCount > 0);
    items.forEach((u) => {
      const subRow = row.querySelector('[data-upload-uid="' + u.uid + '"]');
      if (subRow) syncHostUploadRow(subRow, u);
    });
  }

  function renderHostFeed(hs){
    const feed = document.getElementById('hubHostFeed');
    if (!feed || !hs) return;
    const t = tr();
    const g = window.ZclGuest || {};
    const gt = g.i18n ? g.i18n() : {};
    const files = hs.files || [];
    const texts = [...(hs.texts || []), ...(st.pendingHostTexts || [])];
    const memUploads = hs.uploads || [];
    const memServerIds = new Set(memUploads.map((u) => u.serverId).filter(Boolean));
    const restoredUploads = (hs.serverUploads || []).filter((su) => {
      if (memServerIds.has(su.id)) return false;
      return !memUploads.some((mu) => mu.status === 'done' && (mu.relPath === su.rel_path || (mu.file && mu.file.name === su.name)) && Number(mu.total || 0) === Number(su.size || 0));
    }).map((su) => ({
      uid: 'srv_' + su.id,
      serverId: su.id,
      file: { name: su.name, size: Number(su.size || 0), type: '' },
      relPath: su.rel_path || su.name,
      total: Number(su.size || 0),
      loaded: Number(su.size || 0),
      status: 'done',
      batchId: su.batch_id || null,
      createdAt: Number(su.created_at || 0) * 1000,
    }));
    const uploads = [...restoredUploads, ...memUploads];

    const zipBar = document.getElementById('hubHostZipBar');
    const zipBtn = document.getElementById('hubHostZipBtn');
    const zipSelBtn = document.getElementById('hubHostZipSelBtn');
    const zipModeBtn = document.getElementById('hubHostSelectModeBtn');
    const zipCnt = document.getElementById('hubHostZipCnt');
    const validFileIds = new Set(files.map((f) => f.id));
    Object.keys(st.selectedFileIds).forEach((fid) => { if (!validFileIds.has(fid)) delete st.selectedFileIds[fid]; });
    const pickedIds = Object.keys(st.selectedFileIds).filter((fid) => st.selectedFileIds[fid]);
    if (zipBar && zipBtn && zipCnt) {
      if (files.length >= 2) {
        zipBar.classList.remove('hidden');
        zipCnt.innerText = t.sharedCount.replace('{n}', String(files.length));
        zipBtn.href = '/api/download-zip?token=' + encodeURIComponent(tok());
        zipBtn.setAttribute('download', 'teleport-files.zip');
        zipBtn.innerText = t.dlAll;
        if (zipModeBtn) {
          zipModeBtn.innerText = st.selectMode ? t.doneSelectBtn : t.selectFilesBtn;
        }
        if (zipSelBtn) {
          if (pickedIds.length > 0) {
            zipSelBtn.classList.remove('hidden');
            zipSelBtn.href = '/api/download-zip?ids=' + encodeURIComponent(pickedIds.join(',')) + '&token=' + encodeURIComponent(tok());
            zipSelBtn.setAttribute('download', 'teleport-selected.zip');
            zipSelBtn.innerText = t.dlSelectedZip.replace('{n}', String(pickedIds.length));
          } else {
            zipSelBtn.classList.add('hidden');
          }
        }
        const hasLarge = files.some((f) => !f.is_dir && Number(f.size || 0) >= 4294967295);
        let noteEl = document.getElementById('hubZipLargeNote');
        if (hasLarge) {
          if (!noteEl) {
            noteEl = document.createElement('span');
            noteEl.id = 'hubZipLargeNote';
            noteEl.className = 'hub-zip-note';
            zipBar.appendChild(noteEl);
          }
          noteEl.innerText = t.zipLargeWarn;
        } else if (noteEl) {
          noteEl.remove();
        }
      } else {
        zipBar.classList.add('hidden');
        st.selectMode = false;
        st.fileFilter = '';
      }
    }

    syncGlobalTransferBar();

    const expBar = document.getElementById('hubHostBanner');
    if (expBar) {
      expBar.setAttribute('role', 'alert');
      expBar.setAttribute('aria-live', 'polite');
      if (hs.expired) {
        expBar.className = 'hub-host-bar expired';
        if (hs.expiredReason === 'closed') expBar.innerText = gt.expiredClosed || '';
        else if (hs.expiredReason === 'timeout') expBar.innerText = gt.expiredTimeout || gt.expiredClosed || '';
        else expBar.innerText = gt.expiredOneShot || '';
      } else if (hs.connLost) {
        expBar.className = 'hub-host-bar warn';
        expBar.innerHTML = '';
        const msg = document.createElement('span');
        msg.innerText = gt.connLost || '';
        const recBtn = document.createElement('button');
        recBtn.type = 'button';
        recBtn.className = 'btn-mini';
        recBtn.innerText = t.reconnectBtn;
        recBtn.onclick = () => g.reconnectEvents && g.reconnectEvents();
        expBar.append(msg, recBtn);
      } else {
        expBar.className = 'hub-host-bar hidden';
      }
    }

    const batchGroups = {};
    uploads.forEach((u) => {
      if (u.batchId) {
        if (!batchGroups[u.batchId]) batchGroups[u.batchId] = [];
        batchGroups[u.batchId].push(u);
      }
    });

    const lng = (g.getLang && g.getLang()) || 'vi';
    const expSig = Object.keys(st.expandedBatches).filter((k) => st.expandedBatches[k]).sort().join(',');
    const selSig = pickedIds.sort().join(',');
    const isMobLayout = window.innerWidth < 768 ? 'm' : 'd';
    const sig = [
      lng,
      isMobLayout,
      hs.expired ? '1' : '0',
      hs.connLost ? '1' : '0',
      st.searchQuery || '',
      st.selectMode ? '1' : '0',
      selSig,
      files.map((f) => f.id + (st.downloadedIds[f.id] ? 'd' : '')).join(','),
      texts.map((m) => m.id + ':' + (m.status || '')).join(','),
      uploads.map((u) => u.uid + ':' + u.status).join(','),
      expSig
    ].join('|');

    if (sig === st._hostFeedSig) {
      uploads.forEach((u) => {
        if (u.batchId && batchGroups[u.batchId] && batchGroups[u.batchId].length >= 2) return;
        const row = feed.querySelector('[data-upload-uid="' + u.uid + '"]');
        if (row) syncHostUploadRow(row, u);
      });
      Object.keys(batchGroups).forEach((bid) => {
        const items = batchGroups[bid];
        if (items.length < 2) return;
        const bRow = feed.querySelector('[data-upload-batch="' + bid + '"]');
        if (bRow) syncHostUploadBatchRow(bRow, items, t);
      });
      return;
    }
    const wasNearBottom = (feed.scrollHeight - feed.scrollTop - feed.clientHeight) < 120 || !st._lastHostCountKey;
    const prevTop = feed.scrollTop;
    st._hostFeedSig = sig;
    const countKey = files.length + ':' + texts.length + ':' + uploads.length;
    const shouldScroll = !!st._forceHostScroll || (st._lastHostCountKey !== countKey && wasNearBottom);
    st._forceHostScroll = false;
    st._lastHostCountKey = countKey;
    const envSig = [lng, isMobLayout, hs.expired ? '1' : '0', hs.connLost ? '1' : '0', st.searchQuery || '', st.selectMode ? '1' : '0', selSig, expSig].join('|');

    if (files.length === 0 && texts.length === 0 && uploads.length === 0) {
      feed.innerHTML = '';
      feed._renderedEnvSig = envSig;
      feed._renderedKeys = [];
      feed._prevHostTs = null;
      feed._prevHostMine = null;
      const em = document.createElement('div');
      em.className = 'empty-state';
      const txt = document.createElement('div');
      txt.innerText = hs.scope === 'drop_only'
        ? t.emptyDropOnly
        : (isTouchLike() ? t.emptyMobile : t.emptyHostFeed);
      em.appendChild(txt);
      if (hs.scope !== 'send_only' && !hs.expired && isTouchLike()) {
        const brow = document.createElement('div');
        brow.className = 'btn-row';
        const pick = document.createElement('button');
        pick.type = 'button';
        pick.className = 'btn-action';
        pick.innerText = t.pickFilesCta;
        pick.onclick = () => g.openFilePicker && g.openFilePicker();
        const cam = document.createElement('button');
        cam.type = 'button';
        cam.className = 'btn-select-secondary';
        cam.innerText = t.takePhotoCta;
        cam.onclick = () => g.openCameraPicker && g.openCameraPicker();
        brow.append(pick, cam);
        em.appendChild(brow);
      }
      feed.appendChild(em);
      return;
    }

    function hostOrderOf(key){
      if (!st._hostOrder[key]) st._hostOrder[key] = ++st._hostSeq;
      return st._hostOrder[key];
    }
    function hostTsOf(key, explicitMs){
      if (explicitMs && explicitMs > 0) {
        st._hostTs[key] = explicitMs;
        return explicitMs;
      }
      if (!st._hostTs[key]) st._hostTs[key] = Date.now();
      return st._hostTs[key];
    }
    const timeline = [];
    const searchQ = (st.searchQuery || '').trim().toLowerCase();
    files.forEach((f) => {
      if (searchQ && !(f.name || '').toLowerCase().includes(searchQ)) return;
      const k = 'f:' + f.id;
      const explicit = f.created_at ? (Number(f.created_at) * 1000) : 0;
      timeline.push({ kind: 'file', item: f, seq: hostOrderOf(k), ts: hostTsOf(k, explicit) });
    });
    texts.forEach((m) => {
      if (searchQ && !String(m.text || '').toLowerCase().includes(searchQ)) return;
      const k = 't:' + m.id;
      const explicit = m.created_at ? (Number(m.created_at) * 1000) : 0;
      timeline.push({ kind: 'text', item: m, seq: hostOrderOf(k), ts: hostTsOf(k, explicit) });
    });
    const seenBatches = {};
    uploads.forEach((u) => {
      const uName = String(u.relPath || (u.file && u.file.name) || '').toLowerCase();
      if (searchQ && !uName.includes(searchQ)) return;
      const grp = u.batchId ? batchGroups[u.batchId] : null;
      if (grp && grp.length >= 2 && !searchQ) {
        if (seenBatches[u.batchId]) return;
        seenBatches[u.batchId] = true;
        const minSeq = Math.min(...grp.map((x) => hostOrderOf('u:' + x.uid)));
        const minTs = Math.min(...grp.map((x) => hostTsOf('u:' + x.uid, Number(x.createdAt || 0))));
        timeline.push({ kind: 'upload_batch', batchId: u.batchId, items: grp, seq: minSeq, ts: minTs });
      } else {
        const k = 'u:' + u.uid;
        timeline.push({ kind: 'upload', item: u, seq: hostOrderOf(k), ts: hostTsOf(k, Number(u.createdAt || 0)) });
      }
    });
    timeline.sort((a, b) => (a.ts !== b.ts ? (a.ts - b.ts) : (a.seq - b.seq)));
    updateSearchCount(timeline.length);

    function buildUploadSubRow(u){
      const row = document.createElement('div');
      row.className = 'hub-group-item';
      row.dataset.uploadUid = String(u.uid);
      const det = document.createElement('div');
      det.className = 'file-details';
      const fn = document.createElement('div');
      fn.className = 'file-name';
      fn.innerText = u.relPath || (u.file && u.file.name) || '';
      const meta = document.createElement('div');
      meta.className = 'file-meta';
      meta.dataset.role = 'meta';
      const pbg = document.createElement('div');
      pbg.className = 'progress-bar-bg hidden';
      pbg.dataset.role = 'barwrap';
      const pf = document.createElement('div');
      pf.className = 'progress-bar-fill';
      pf.dataset.role = 'bar';
      pbg.appendChild(pf);
      det.append(fn, meta, pbg);
      const act = document.createElement('div');
      act.className = 'hub-side-acts';
      if (u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval') {
        if (u.status === 'uploading' || u.status === 'queued') {
          act.appendChild(buildSideCircleBtn({
            icon: ICO.pause,
            title: t.pauseBtn,
            onClick: () => g.pauseUpload && g.pauseUpload(u),
          }));
        }
        act.appendChild(buildSideCircleBtn({
          icon: ICO.dismiss,
          title: t.cancel,
          danger: true,
          onClick: () => g.cancelUpload && g.cancelUpload(u),
        }));
      } else if (u.status === 'paused') {
        act.appendChild(buildSideCircleBtn({
          icon: ICO.play,
          title: t.resumeBtn,
          onClick: () => g.resumeUpload && g.resumeUpload(u),
        }));
        act.appendChild(buildSideCircleBtn({
          icon: ICO.dismiss,
          title: t.cancel,
          danger: true,
          onClick: () => g.cancelUpload && g.cancelUpload(u),
        }));
      } else if (u.status === 'canceled' || u.status === 'error') {
        act.appendChild(buildSideCircleBtn({
          icon: ICO.arrow_clockwise,
          title: gt.retryBtn || 'Retry',
          onClick: () => g.retryUpload && g.retryUpload(u),
        }));
      }
      row.append(det, act);
      syncHostUploadRow(row, u);
      return row;
    }

    const isVisualHostFile = (f) => !!(f && !f.is_dir && !hs.oneShot && (f.is_image || f.is_video || isVideoName(f.name)));
    const sharedImgGallery = files
      .filter(isVisualHostFile)
      .map((f) => ({
        id: f.id,
        url: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1',
        dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
        name: f.name,
        isVideo: !!(f.is_video || isVideoName(f.name)),
      }));
    const uploadImgGallery = uploads
      .map((u) => ({ u, url: getUploadThumbUrl(u) }))
      .filter((x) => !!x.url)
      .map((x) => ({
        uid: x.u.uid,
        url: x.url,
        dlUrl: x.url,
        name: x.u.relPath || (x.u.file && x.u.file.name) || '',
        isVideo: isVideoUpload(x.u),
      }));

    const PHOTO_GROUP_WINDOW_MS = 5000;
    const renderTimeline = [];
    for (let ti = 0; ti < timeline.length; ti++) {
      const cur = timeline[ti];
      if (cur.kind === 'file' && cur.item) {
        const curBatch = String(cur.item.batch_id || '');
        if (curBatch) {
          const group = [cur.item];
          while (
            ti + 1 < timeline.length &&
            timeline[ti + 1].kind === 'file' &&
            timeline[ti + 1].item &&
            String(timeline[ti + 1].item.batch_id || '') === curBatch
          ) {
            ti += 1;
            group.push(timeline[ti].item);
          }
          const allImgs = group.every(isVisualHostFile);
          if (allImgs) {
            renderTimeline.push({ kind: 'photo_group', items: group, seq: cur.seq, ts: cur.ts });
          } else if (group.length >= 2) {
            renderTimeline.push({ kind: 'file_group', items: group, seq: cur.seq, ts: cur.ts });
          } else {
            renderTimeline.push(cur);
          }
        } else if (isVisualHostFile(cur.item)) {
          const imgs = [cur.item];
          let prevCreated = Number(cur.item.created_at || 0) * 1000;
          while (
            ti + 1 < timeline.length &&
            timeline[ti + 1].kind === 'file' &&
            timeline[ti + 1].item &&
            !timeline[ti + 1].item.batch_id &&
            isVisualHostFile(timeline[ti + 1].item)
          ) {
            const nextItem = timeline[ti + 1].item;
            const nextCreated = Number(nextItem.created_at || 0) * 1000;
            if (prevCreated > 0 && nextCreated > 0 && Math.abs(nextCreated - prevCreated) > PHOTO_GROUP_WINDOW_MS) {
              break;
            }
            ti += 1;
            imgs.push(nextItem);
            if (nextCreated > 0) prevCreated = nextCreated;
          }
          renderTimeline.push({ kind: 'photo_group', items: imgs, seq: cur.seq, ts: cur.ts });
        } else {
          renderTimeline.push(cur);
        }
      } else {
        renderTimeline.push(cur);
      }
    }

    function openHostFilesModal(items, zipUrl, zipName){
      const totalSz = items.reduce((acc, f) => acc + Number(f.size || 0), 0);
      const groupGal = items
        .filter(isVisualHostFile)
        .map((f) => ({
          id: f.id,
          name: f.name,
          isVideo: !!(f.is_video || isVideoName(f.name)),
          url: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1',
          dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
        }));
      const modalRows = items.map((f) => {
        const inlineUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
        const dlUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok());
        const acts = [];
        let onPreview = null;
        if (f.is_image && !f.is_dir) {
          const gi = groupGal.findIndex((x) => x.id === f.id);
          onPreview = () => openGalleryLightbox(groupGal, gi >= 0 ? gi : 0, { startInGrid: false });
          acts.push({ icon: ICO.image, title: t.previewBtn, closeOnClick: true, onClick: onPreview });
        } else if (f.is_dir) {
          acts.push({ icon: ICO.folder_open, title: t.browseBtn, closeOnClick: true, onClick: () => openFolderModal(f.id, f.name) });
        } else if (f.is_video || isVideoName(f.name) || f.is_media) {
          const gi = groupGal.findIndex((x) => x.id === f.id);
          onPreview = () => openGalleryLightbox(gi >= 0 ? groupGal : [{ url: inlineUrl, dlUrl, name: f.name, isVideo: !!(f.is_video || isVideoName(f.name)) }], gi >= 0 ? gi : 0, { startInGrid: false });
          acts.push({ icon: ICO.play, title: t.playVideoBtn, closeOnClick: true, onClick: onPreview });
        } else if (f.is_pdf || f.is_doc_preview) {
          onPreview = () => openDocPreviewModal(f.id, f.name, dlUrl, !!f.is_pdf);
          acts.push({ icon: ICO.document, title: t.readFileBtn, closeOnClick: true, onClick: onPreview });
        }
        acts.push({
          href: dlUrl,
          download: f.is_dir ? (f.name + '.zip') : f.name,
          icon: ICO.arrow_download,
          title: f.is_dir ? (t.dlBtn + ' (.zip)') : t.dlBtn,
          onClick: () => markFileDownloaded(f.id),
        });
        return {
          name: f.name,
          isDir: !!f.is_dir,
          thumbUrl: (f.is_image && !f.is_dir) ? inlineUrl : '',
          meta: (f.is_dir ? (gt.folderWord + ' · ') : '') + fmtB(f.size || 0),
          onPreview,
          actions: acts,
        };
      });
      openBatchFilesModal({
        title: items.length === 1 ? t.fileDetailTitle : t.fileListTitle.replace('{n}', String(items.length)),
        subtitle: fmtB(totalSz),
        rows: modalRows,
        zipUrl: items.length > 1 ? zipUrl : '',
        zipName,
        onDownloadAll: () => items.forEach((f) => markFileDownloaded(f.id)),
      });
    }

    const entryKeys = renderTimeline.map((entry) => {
      if (entry.kind === 'file') return 'f:' + entry.item.id + (st.downloadedIds[entry.item.id] ? 'd' : '');
      if (entry.kind === 'text') return 't:' + entry.item.id;
      if (entry.kind === 'upload') return 'u:' + entry.item.uid + ':' + entry.item.status;
      if (entry.kind === 'upload_batch') return 'ub:' + entry.batchId + ':' + entry.items.map((x) => x.uid + ':' + x.status).join(',');
      if (entry.kind === 'photo_group') return 'pg:' + entry.items.map((x) => x.id + (st.downloadedIds[x.id] ? 'd' : '')).join(',');
      if (entry.kind === 'file_group') return 'fg:' + entry.items.map((x) => x.id + (st.downloadedIds[x.id] ? 'd' : '')).join(',');
      return entry.kind + ':' + entry.seq;
    });
    const prevKeys = Array.isArray(feed._renderedKeys) ? feed._renderedKeys : [];
    const canAppendHost = feed._renderedEnvSig === envSig
      && prevKeys.length > 0
      && entryKeys.length >= prevKeys.length
      && prevKeys.every((k, idx) => entryKeys[idx] === k);
    let prevHostTs = null;
    let prevHostMine = null;
    let renderEntries = renderTimeline;
    if (canAppendHost) {
      prevHostTs = feed._prevHostTs;
      prevHostMine = feed._prevHostMine;
      renderEntries = renderTimeline.slice(prevKeys.length);
      uploads.forEach((u) => {
        if (u.batchId && batchGroups[u.batchId] && batchGroups[u.batchId].length >= 2) return;
        const row = feed.querySelector('[data-upload-uid="' + u.uid + '"]');
        if (row) syncHostUploadRow(row, u);
      });
      Object.keys(batchGroups).forEach((bid) => {
        const bItems = batchGroups[bid];
        if (bItems.length < 2) return;
        const bRow = feed.querySelector('[data-upload-batch="' + bid + '"]');
        if (bRow) syncHostUploadBatchRow(bRow, bItems, t);
      });
    } else {
      feed.innerHTML = '';
    }
    renderEntries.forEach((entry) => {
      const entryTs = Number(entry.ts || 0);
      const isMine = entry.kind === 'upload_batch' || entry.kind === 'upload'
        || (entry.kind === 'text' && entry.item && entry.item.sender !== 'host');
      const hasSep = entryTs > 0 && needsSeparator(prevHostTs, entryTs);
      const gapPx = messageGapPx(prevHostTs, prevHostMine, entryTs, isMine);
      const beforeCount = feed.children.length;
      if (hasSep) {
        const sep = buildTimeSeparator(entryTs, t);
        if (sep) {
          if (gapPx > 0) sep.style.marginTop = gapPx + 'px';
          feed.appendChild(sep);
        }
      }
      const afterSepCount = feed.children.length;
      if (entryTs > 0) {
        prevHostTs = entryTs;
        prevHostMine = isMine;
      }
      const _applyRowGap = () => {
        if (feed.children.length > afterSepCount) {
          const added = feed.children[afterSepCount];
          if (added) {
            if (!hasSep && gapPx > 0) added.style.marginTop = gapPx + 'px';
            else if (hasSep && afterSepCount > beforeCount) added.style.marginTop = '6px';
          }
        }
      };
      if (entry.kind === 'photo_group') {
        const imgs = entry.items;
        const block = document.createElement('div');
        block.className = 'hub-photo-block theirs';
        const sideActs = document.createElement('div');
        sideActs.className = 'hub-photo-side-acts';

        if (imgs.length === 1) {
          const f = imgs[0];
          const inlineUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
          const dlUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok());
          const isVid = !!(f.is_video || isVideoName(f.name));
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'hub-photo-single';
          btn.title = f.name + ' · ' + fmtB(f.size);
          btn.setAttribute('aria-label', f.name || t.previewAlt);
          if (isVid) {
            const v = document.createElement('video');
            v.src = inlineUrl + '#t=0.1';
            v.muted = true;
            v.playsInline = true;
            v.preload = 'metadata';
            btn.appendChild(v);
            const playOv = document.createElement('span');
            playOv.className = 'hub-video-play-badge';
            playOv.innerHTML = PLAY_TRI_SVG;
            btn.appendChild(playOv);
          } else {
            const im = document.createElement('img');
            im.src = inlineUrl;
            im.alt = f.name || t.previewAlt;
            im.loading = 'lazy';
            btn.appendChild(im);
          }
          const sIdx = sharedImgGallery.findIndex((x) => x.id === f.id);
          btn.onclick = () => openGalleryLightbox(sharedImgGallery, sIdx >= 0 ? sIdx : 0);
          block.appendChild(btn);

          const dlMediaTip = isVid ? t.downloadVideoTip : t.downloadPhotoTip;
          sideActs.appendChild(buildSideCircleBtn({
            href: dlUrl,
            download: f.name,
            icon: ICO.arrow_download,
            title: dlMediaTip,
            ariaLabel: dlMediaTip + ': ' + f.name,
            onClick: () => markFileDownloaded(f.id),
          }));
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.fileDetailTip,
            ariaLabel: t.fileDetailTip + ': ' + f.name,
            onClick: () => openHostFilesModal([f], '', f.name),
          }));
          if (st.selectMode && files.length >= 2) {
            sideActs.classList.add('keep-visible');
            const chk = document.createElement('input');
            chk.type = 'checkbox';
            chk.className = 'hub-file-chk';
            chk.setAttribute('aria-label', t.selectFileAria.replace('{name}', f.name || ''));
            chk.checked = !!st.selectedFileIds[f.id];
            chk.onchange = () => {
              if (chk.checked) st.selectedFileIds[f.id] = true;
              else delete st.selectedFileIds[f.id];
              renderHostFeed(hs);
            };
            sideActs.appendChild(chk);
          }
          if (st.downloadedIds[f.id]) {
            const tag = document.createElement('span');
            tag.className = 'hub-photo-dl-dot';
            tag.innerText = t.downloadedTag;
            sideActs.appendChild(tag);
          }
        } else {
          const groupIds = imgs.map((x) => x.id);
          const zipUrl = '/api/download-zip?ids=' + encodeURIComponent(groupIds.join(',')) + '&token=' + encodeURIComponent(tok());
          const groupGal = imgs.map((f) => ({
            id: f.id,
            name: f.name,
            isVideo: !!(f.is_video || isVideoName(f.name)),
            url: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1',
            dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
          }));
          const grid = buildBalancedPhotoGrid(groupGal, (idx) => {
            openGalleryLightbox(groupGal, idx, { startInGrid: true, zipUrl, zipName: 'teleport-photos.zip' });
          });
          block.appendChild(grid);

          sideActs.appendChild(buildSideCircleBtn({
            href: zipUrl,
            download: 'teleport-photos.zip',
            icon: ICO.arrow_download,
            title: t.downloadAlbumTip,
            ariaLabel: t.downloadAlbumTip,
            onClick: () => groupIds.forEach((fid) => markFileDownloaded(fid)),
          }));
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.showList.replace('{n}', String(imgs.length)),
            ariaLabel: t.showList.replace('{n}', String(imgs.length)),
            onClick: () => openHostFilesModal(imgs, zipUrl, 'teleport-photos.zip'),
          }));
        }
        block.appendChild(sideActs);
        feed.appendChild(block);
      } else if (entry.kind === 'file_group') {
        const grp = entry.items;
        const groupIds = grp.map((x) => x.id);
        const zipUrl = '/api/download-zip?ids=' + encodeURIComponent(groupIds.join(',')) + '&token=' + encodeURIComponent(tok());
        const block = document.createElement('div');
        block.className = 'hub-photo-block theirs';
        const groupItems = grp.map((f) => {
          const visual = isVisualHostFile(f);
          return {
            id: f.id,
            name: f.name,
            isDir: !!f.is_dir,
            isFileCard: !visual,
            isVideo: !!(f.is_video || isVideoName(f.name)),
            url: visual ? ('/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1') : '',
            dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
          };
        });
        const visualGal = groupItems.filter((x) => !x.isFileCard);
        const grid = buildBalancedPhotoGrid(groupItems, (idx) => {
          const picked = groupItems[idx];
          if (picked && !picked.isFileCard && visualGal.length > 0) {
            const gi = visualGal.findIndex((x) => x.id === picked.id);
            openGalleryLightbox(visualGal, gi >= 0 ? gi : 0, { startInGrid: visualGal.length >= 2, zipUrl, zipName: 'teleport-files.zip' });
          } else {
            openHostFilesModal(grp, zipUrl, 'teleport-files.zip');
          }
        });
        block.appendChild(grid);

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-photo-side-acts';
        sideActs.appendChild(buildSideCircleBtn({
          href: zipUrl,
          download: 'teleport-files.zip',
          icon: ICO.arrow_download,
          title: t.dlAll,
          ariaLabel: t.dlAll,
          onClick: () => groupIds.forEach((fid) => markFileDownloaded(fid)),
        }));
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.showList.replace('{n}', String(grp.length)),
          ariaLabel: t.showList.replace('{n}', String(grp.length)),
          onClick: () => openHostFilesModal(grp, zipUrl, 'teleport-files.zip'),
        }));
        block.appendChild(sideActs);
        feed.appendChild(block);
      } else if (entry.kind === 'file') {
        const f = entry.item;
        const block = document.createElement('div');
        block.className = 'hub-photo-block theirs';
        const inlineUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
        const dlUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok());
        const metaText = f.is_dir ? ((gt.folderTag || 'Folder') + ' · ' + fmtB(f.size)) : fmtB(f.size);
        let onCardClick = () => openHostFilesModal([f], '', f.name);
        if (f.is_dir) {
          onCardClick = () => openFolderModal(f.id, f.name);
        } else if (f.is_media) {
          onCardClick = () => openGalleryLightbox([{ url: inlineUrl, dlUrl, name: f.name, isVideo: !!(f.is_video || isVideoName(f.name)) }], 0);
        } else if (f.is_pdf || f.is_doc_preview) {
          onCardClick = () => openDocPreviewModal(f.id, f.name, dlUrl, !!f.is_pdf);
        }
        block.appendChild(buildSingleFileCard(f.name, !!f.is_dir, metaText, onCardClick));

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-photo-side-acts';
        sideActs.appendChild(buildSideCircleBtn({
          href: dlUrl,
          download: f.is_dir ? (f.name + '.zip') : f.name,
          icon: ICO.arrow_download,
          title: f.is_dir ? (t.dlBtn + ' (.zip)') : t.dlBtn,
          ariaLabel: (f.is_dir ? (t.dlBtn + ' (.zip)') : t.dlBtn) + ': ' + f.name,
          onClick: () => markFileDownloaded(f.id),
        }));
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.fileDetailTip,
          ariaLabel: t.fileDetailTip + ': ' + f.name,
          onClick: () => openHostFilesModal([f], '', f.name),
        }));
        if (st.selectMode && files.length >= 2) {
          sideActs.classList.add('keep-visible');
          const chk = document.createElement('input');
          chk.type = 'checkbox';
          chk.className = 'hub-file-chk';
          chk.setAttribute('aria-label', t.selectFileAria.replace('{name}', f.name || ''));
          chk.checked = !!st.selectedFileIds[f.id];
          chk.onchange = () => {
            if (chk.checked) st.selectedFileIds[f.id] = true;
            else delete st.selectedFileIds[f.id];
            renderHostFeed(hs);
          };
          sideActs.appendChild(chk);
        }
        if (st.downloadedIds[f.id]) {
          const tag = document.createElement('span');
          tag.className = 'hub-photo-dl-dot';
          tag.innerText = t.downloadedTag;
          sideActs.appendChild(tag);
        }
        block.appendChild(sideActs);
        feed.appendChild(block);
      } else if (entry.kind === 'text') {
        const m = entry.item;
        const isPending = m.status === 'sending' || m.status === 'failed';
        feed.appendChild(buildTextBubble(m.text || '', m.sender !== 'host', t, entryTs, {
          status: m.status || '',
          errorText: m.errorText || '',
          onRetry: m.onRetry || null,
          animate: canAppendHost,
          onDelete: () => {
            if (isPending) {
              st.pendingHostTexts = st.pendingHostTexts.filter((x) => x.id !== m.id);
              st._hostFeedSig = '';
              renderHostFeed(g.getHostState());
            } else if (g.deleteHostText) {
              g.deleteHostText(m.id);
            }
          },
        }));
      } else if (entry.kind === 'upload_batch') {
        const bid = entry.batchId;
        const items = entry.items;
        const imgItems = [];
        items.forEach((u) => {
          const url = getUploadThumbUrl(u);
          if (url) imgItems.push({ u, url });
        });
        const openUploadBatchModal = () => {
          const totalSz = items.reduce((acc, u) => acc + Number((u.file && u.file.size) || 0), 0);
          const batchGal = imgItems.map((x) => ({
            url: x.url,
            dlUrl: x.url,
            name: (x.u.file && x.u.file.name) || '',
            isVideo: isVideoUpload(x.u),
          }));
          const modalRows = items.map((u) => {
            const url = getUploadThumbUrl(u);
            const nm = u.relPath || (u.file && u.file.name) || '';
            const sz = fmtB((u.file && u.file.size) || 0);
            let stTxt = sz;
            if (u.status === 'done') stTxt = sz + ' · ' + t.done;
            else if (u.status === 'uploading') stTxt = sz + ' · ' + t.sending.replace('{p}', String(u.pct || 0));
            else if (u.status === 'paused') stTxt = sz + ' · ' + t.pauseBtn;
            else if (u.status === 'error' || u.status === 'canceled') stTxt = sz + ' · ' + t.err;
            const acts = [];
            let onPreview = null;
            if (url) {
              const gi = batchGal.findIndex((x) => x.url === url);
              onPreview = () => openGalleryLightbox(batchGal, gi >= 0 ? gi : 0, { startInGrid: false });
              acts.push({ icon: ICO.image, title: t.previewBtn, closeOnClick: true, onClick: onPreview });
            }
            if (u.status === 'uploading' || u.status === 'queued') {
              acts.push({ icon: ICO.pause, title: t.pauseBtn, closeOnClick: true, onClick: () => g.pauseUpload && g.pauseUpload(u) });
              acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
            } else if (u.status === 'paused') {
              acts.push({ icon: ICO.play, title: t.resumeBtn, closeOnClick: true, onClick: () => g.resumeUpload && g.resumeUpload(u) });
              acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
            } else if (u.status === 'canceled' || u.status === 'error') {
              acts.push({ icon: ICO.arrow_clockwise, title: gt.retryBtn || 'Retry', closeOnClick: true, onClick: () => g.retryUpload && g.retryUpload(u) });
            }
            return { name: nm, thumbUrl: url || '', meta: stTxt, onPreview, actions: acts };
          });
          openBatchFilesModal({
            title: t.fileListTitle.replace('{n}', String(items.length)),
            subtitle: fmtB(totalSz),
            rows: modalRows,
          });
        };
        const allDoneBatch = items.every((u) => u.status === 'done');
        if (allDoneBatch) {
          const block = document.createElement('div');
          block.className = 'hub-photo-block mine';
          block.dataset.uploadBatch = bid;
          const batchItems = items.map((u) => {
            const url = getUploadThumbUrl(u);
            const nm = u.relPath || (u.file && u.file.name) || '';
            return {
              uid: u.uid,
              url: url || '',
              dlUrl: url || '',
              name: nm,
              isFileCard: !url,
              isVideo: isVideoUpload(u),
            };
          });
          const batchGal = batchItems.filter((x) => !x.isFileCard);
          const grid = buildBalancedPhotoGrid(batchItems, (idx) => {
            const picked = batchItems[idx];
            if (picked && !picked.isFileCard && batchGal.length > 0) {
              const gi = batchGal.findIndex((x) => x.uid === picked.uid);
              openGalleryLightbox(batchGal, gi >= 0 ? gi : 0, { startInGrid: batchGal.length >= 2 });
            } else {
              openUploadBatchModal();
            }
          });
          const sideActs = document.createElement('div');
          sideActs.className = 'hub-photo-side-acts';
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.showList.replace('{n}', String(items.length)),
            ariaLabel: t.showList.replace('{n}', String(items.length)),
            onClick: openUploadBatchModal,
          }));
          block.append(grid, sideActs);
          feed.appendChild(block);
          return;
        }
        const wrap = document.createElement('div');
        wrap.className = 'hub-msg-row mine';
        wrap.dataset.uploadBatch = bid;

        const row = document.createElement('div');
        row.className = 'hub-bubble-group mine';
        row.dataset.role = 'card';

        const head = document.createElement('div');
        head.className = 'hub-group-head';
        const ico = document.createElement('div');
        ico.className = 'hub-file-ico';
        ico.innerHTML = ICO.document;
        const det = document.createElement('div');
        det.className = 'file-details';
        const meta = document.createElement('div');
        meta.className = 'file-meta';
        meta.dataset.role = 'batch-meta';
        const pbg = document.createElement('div');
        pbg.className = 'progress-bar-bg hidden';
        pbg.dataset.role = 'batch-barwrap';
        const pf = document.createElement('div');
        pf.className = 'progress-bar-fill';
        pf.dataset.role = 'batch-bar';
        pbg.appendChild(pf);
        det.append(meta, pbg);
        head.append(ico, det);
        row.appendChild(head);

        if (imgItems.length > 0) {
          const batchGal = imgItems.map((x) => ({
            url: x.url,
            dlUrl: x.url,
            name: (x.u.file && x.u.file.name) || '',
            isVideo: isVideoUpload(x.u),
          }));
          row.appendChild(buildBalancedPhotoGrid(batchGal, (idx) => openGalleryLightbox(batchGal, idx, { startInGrid: batchGal.length >= 2 })));
        }

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-side-acts';
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.showList.replace('{n}', String(items.length)),
          ariaLabel: t.showList.replace('{n}', String(items.length)),
          onClick: openUploadBatchModal,
        }));
        const activeCount = items.filter((u) => u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval').length;
        const errCount = items.filter((u) => u.status === 'error' || u.status === 'canceled').length;
        if (activeCount > 0) {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.dismiss,
            title: t.cancelAll,
            danger: true,
            onClick: () => {
              if (!g.cancelUpload) return;
              items.forEach((u) => {
                if (u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval') g.cancelUpload(u);
              });
            },
          }));
        } else if (errCount > 0) {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.arrow_clockwise,
            title: t.retryFailed.replace('{n}', String(errCount)),
            onClick: () => {
              if (!g.retryUpload) return;
              items.forEach((u) => {
                if (u.status === 'canceled' || u.status === 'error') g.retryUpload(u);
              });
            },
          }));
        }
        wrap.append(row, sideActs);
        syncHostUploadBatchRow(wrap, items, t);
        feed.appendChild(wrap);
      } else {
        const u = entry.item;
        const fname = u.relPath || (u.file && u.file.name) || '';
        const thumbUrl = getUploadThumbUrl(u);
        const isVidUp = isVideoUpload(u);
        const openSingleUploadModal = () => {
          const sz = fmtB((u.file && u.file.size) || 0);
          let stTxt = sz;
          if (u.status === 'done') stTxt = sz + ' · ' + t.done;
          else if (u.status === 'uploading') stTxt = sz + ' · ' + t.sending.replace('{p}', String(u.pct || 0));
          else if (u.status === 'paused') stTxt = sz + ' · ' + t.pauseBtn;
          else if (u.status === 'error' || u.status === 'canceled') stTxt = sz + ' · ' + t.err;
          const acts = [];
          let onPreview = null;
          if (thumbUrl) {
            const uIdx = uploadImgGallery.findIndex((x) => x.uid === u.uid);
            onPreview = () => openGalleryLightbox(uploadImgGallery, uIdx >= 0 ? uIdx : 0, { startInGrid: false });
            acts.push({ icon: isVidUp ? ICO.play : ICO.image, title: t.previewBtn, closeOnClick: true, onClick: onPreview });
          }
          if (u.status === 'uploading' || u.status === 'queued') {
            acts.push({ icon: ICO.pause, title: t.pauseBtn, closeOnClick: true, onClick: () => g.pauseUpload && g.pauseUpload(u) });
            acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
          } else if (u.status === 'paused') {
            acts.push({ icon: ICO.play, title: t.resumeBtn, closeOnClick: true, onClick: () => g.resumeUpload && g.resumeUpload(u) });
            acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
          } else if (u.status === 'canceled' || u.status === 'error') {
            acts.push({ icon: ICO.arrow_clockwise, title: gt.retryBtn || 'Retry', closeOnClick: true, onClick: () => g.retryUpload && g.retryUpload(u) });
          }
          openBatchFilesModal({
            title: t.fileDetailTitle,
            subtitle: sz,
            rows: [{ name: fname, thumbUrl: isVidUp ? '' : (thumbUrl || ''), meta: stTxt, onPreview, actions: acts }],
          });
        };
        if (u.status === 'done') {
          const block = document.createElement('div');
          block.className = 'hub-photo-block mine';
          block.dataset.uploadUid = String(u.uid);
          if (thumbUrl) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'hub-photo-single';
            btn.setAttribute('aria-label', fname || t.previewAlt);
            if (isVidUp) {
              const v = document.createElement('video');
              v.src = thumbUrl + '#t=0.1';
              v.muted = true;
              v.playsInline = true;
              v.preload = 'metadata';
              btn.appendChild(v);
              const playOv = document.createElement('span');
              playOv.className = 'hub-video-play-badge';
              playOv.innerHTML = PLAY_TRI_SVG;
              btn.appendChild(playOv);
            } else {
              const im = document.createElement('img');
              im.src = thumbUrl;
              im.alt = fname || t.previewAlt;
              im.loading = 'lazy';
              btn.appendChild(im);
            }
            const uIdx = uploadImgGallery.findIndex((x) => x.uid === u.uid);
            btn.onclick = () => openGalleryLightbox(uploadImgGallery, uIdx >= 0 ? uIdx : 0);
            block.appendChild(btn);
          } else {
            const sz = fmtB((u.file && u.file.size) || 0);
            block.appendChild(buildSingleFileCard(fname, false, sz, openSingleUploadModal));
          }
          const sideActs = document.createElement('div');
          sideActs.className = 'hub-photo-side-acts';
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.fileDetailTip,
            ariaLabel: t.fileDetailTip + ': ' + fname,
            onClick: openSingleUploadModal,
          }));
          block.appendChild(sideActs);
          feed.appendChild(block);
          return;
        }
        const wrap = document.createElement('div');
        wrap.className = 'hub-msg-row mine';
        wrap.dataset.uploadUid = String(u.uid);

        const row = document.createElement('div');
        row.className = 'hub-bubble-file mine';
        row.dataset.role = 'card';
        if (thumbUrl && !isVidUp) {
          const tb = document.createElement('button');
          tb.type = 'button';
          tb.className = 'hub-thumb-btn';
          tb.setAttribute('aria-label', fname || t.previewAlt);
          const thumb = document.createElement('img');
          thumb.className = 'file-thumb';
          thumb.src = thumbUrl;
          thumb.alt = t.previewAlt;
          const uIdx = uploadImgGallery.findIndex((x) => x.uid === u.uid);
          tb.onclick = () => openGalleryLightbox(uploadImgGallery, uIdx >= 0 ? uIdx : 0);
          tb.appendChild(thumb);
          row.appendChild(tb);
        } else {
          const ico = document.createElement('div');
          ico.className = 'hub-file-ico';
          ico.innerHTML = fileIcon(false, fname);
          row.appendChild(ico);
          row.style.cursor = 'pointer';
          row.onclick = openSingleUploadModal;
        }
        const det = document.createElement('div');
        det.className = 'file-details';
        const fn = document.createElement('div');
        fn.className = 'file-name';
        fn.innerText = fname;
        const meta = document.createElement('div');
        meta.className = 'file-meta';
        meta.dataset.role = 'meta';
        const pbg = document.createElement('div');
        pbg.className = 'progress-bar-bg hidden';
        pbg.dataset.role = 'barwrap';
        const pf = document.createElement('div');
        pf.className = 'progress-bar-fill';
        pf.dataset.role = 'bar';
        pbg.appendChild(pf);
        det.append(fn, meta, pbg);
        row.appendChild(det);

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-side-acts';
        if (u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval') {
          if (u.status === 'uploading' || u.status === 'queued') {
            sideActs.appendChild(buildSideCircleBtn({
              icon: ICO.pause,
              title: t.pauseBtn,
              onClick: () => g.pauseUpload && g.pauseUpload(u),
            }));
          }
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.dismiss,
            title: t.cancel,
            danger: true,
            onClick: () => g.cancelUpload && g.cancelUpload(u),
          }));
        } else if (u.status === 'paused') {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.play,
            title: t.resumeBtn,
            onClick: () => g.resumeUpload && g.resumeUpload(u),
          }));
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.dismiss,
            title: t.cancel,
            danger: true,
            onClick: () => g.cancelUpload && g.cancelUpload(u),
          }));
        } else if (u.status === 'canceled' || u.status === 'error') {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.arrow_clockwise,
            title: gt.retryBtn || 'Retry',
            onClick: () => g.retryUpload && g.retryUpload(u),
          }));
        }
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.fileDetailTip,
          ariaLabel: t.fileDetailTip + ': ' + fname,
          onClick: openSingleUploadModal,
        }));
        if (sideActs.childElementCount > 0) wrap.append(row, sideActs);
        else wrap.appendChild(row);
        syncHostUploadRow(wrap, u);
        feed.appendChild(wrap);
      }
      _applyRowGap();
    });
    const addedCount = canAppendHost ? (entryKeys.length - prevKeys.length) : 0;
    feed._renderedEnvSig = envSig;
    feed._renderedKeys = entryKeys;
    feed._prevHostTs = prevHostTs;
    feed._prevHostMine = prevHostMine;
    if (shouldScroll) {
      feed.scrollTop = feed.scrollHeight;
      st.unseenScroll.host = 0;
    } else {
      feed.scrollTop = prevTop;
      if (addedCount > 0) st.unseenScroll.host = (st.unseenScroll.host || 0) + addedCount;
    }
    syncScrollFab('hubHostFeed', 'host');
  }

