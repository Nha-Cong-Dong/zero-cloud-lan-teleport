  async function materializeRelayBlob(r){
    if (r._blob) return r._blob;
    const f = r.file;
    if (!f || typeof f.arrayBuffer !== 'function' || (f.size || 0) > RELAY_IN_MEMORY_LIMIT) return f;
    try {
      const buf = await f.arrayBuffer();
      const blob = new Blob([buf], { type: f.type || 'application/octet-stream' });
      r._blob = blob;
      return blob;
    } catch (_) { return f; }
  }

  async function startRelayUpload(relayId){
    const r = st.relays[relayId];
    if (!r || !r.file || r.startedUpload) return;
    r.startedUpload = true;
    r.status = 'uploading';
    r.pct = 0;
    updateRelayInDom(relayId);
    if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
    const payload = await (r._blobPromise || materializeRelayBlob(r));
    if (r.status === 'canceled' || r.status === 'error') {
      r._blob = null; r._blobPromise = null;
      return;
    }
    let retried = false;
    const clearRelayMem = () => { r.xhr = null; r._blob = null; r._blobPromise = null; };
    const sendAttempt = () => {
      if (r.status === 'canceled') { clearRelayMem(); return; }
      const xhr = new XMLHttpRequest();
      r.xhr = xhr;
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
      xhr.upload.onprogress = (ev) => {
        resetIdleTimer();
        if (ev.lengthComputable && r.status === 'uploading') {
          r.pct = ev.total > 0 ? Math.round((ev.loaded / ev.total) * 100) : 100;
          updateRelayInDom(relayId);
        }
      };
      xhr.onprogress = () => { resetIdleTimer(); };
      xhr.onload = () => {
        clearIdleTimer();
        clearRelayMem();
        if (xhr.status >= 200 && xhr.status < 300) {
          r.pct = 100;
          if (r.mode === 'buffer' && r.status === 'uploading') r.status = 'ready';
          sfx('done');
        } else if (r.status !== 'error' && r.status !== 'canceled') {
          r.status = 'error';
          try { const d = JSON.parse(xhr.responseText || ''); if (d && d.error) r.reason = d.error; } catch (_) {}
          sfx('err');
        }
        updateRelayInDom(relayId);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      };
      const onFail = () => {
        clearIdleTimer();
        r.xhr = null;
        if (r.status !== 'canceled' && !retried && r.mode !== 'stream') {
          retried = true;
          r.pct = 0;
          setTimeout(sendAttempt, 350);
          return;
        }
        clearRelayMem();
        if (r.status !== 'error' && r.status !== 'canceled') { r.status = 'error'; sfx('err'); }
        updateRelayInDom(relayId);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      };
      xhr.onerror = onFail;
      xhr.ontimeout = onFail;
      xhr.onabort = () => {
        clearIdleTimer();
        if (idleTimedOut) {
          idleTimedOut = false;
          onFail();
          return;
        }
        clearRelayMem();
        updateRelayInDom(relayId);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      };
      xhr.open('POST', '/api/relay/upload/' + encodeURIComponent(relayId) + '?token=' + encodeURIComponent(tok()), true);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      resetIdleTimer();
      xhr.send(payload);
    };
    sendAttempt();
  }

  function canSendFiles(){
    if (st.selected === 'host') return true;
    return !!st.peers.find((p) => p.id === st.selected && p.paired);
  }

  function prepareRelayBlobs(list){
    let bufSum = 0;
    return list.map((f) => {
      const sz = f.size || 0;
      if (sz <= RELAY_IN_MEMORY_LIMIT && bufSum + sz <= 64 * 1024 * 1024) {
        bufSum += sz;
        return materializeRelayBlob({ file: f });
      }
      return null;
    });
  }

  async function sendFiles(files){
    const list = Array.from(files || []);
    if (!list.length || st.selected === 'host') return;
    const targetId = st.selected;
    const peer = st.peers.find((p) => p.id === targetId);
    if (!peer || !peer.paired) return;
    const preBlobs = prepareRelayBlobs(list);
    const t = tr();
    for (let i = 0; i < list.length; i++) {
      const f = list[i];
      let resp;
      try { resp = await apiPost('/api/relay/offer', { target_id: targetId, filename: f.name, size: f.size || 0 }); }
      catch (_) { resp = null; }
      if (!resp || !resp.ok) {
        let reason = t.err;
        if (resp) {
          if (resp.status === 403) reason = t.errDenied;
          else if (resp.status === 507) reason = t.errLimit;
          else if (resp.status === 429 || resp.status === 503) reason = t.errBusy;
        }
        const errId = 'err-' + Date.now() + '-' + i;
        const errRec = {
          uid: 'relay:' + errId, kind: 'relay', relay_id: errId, from_id: st.myId, to_id: targetId,
          filename: f.name, size: f.size || 0, mode: 'buffer', status: 'error', reason, pct: 0,
        };
        st.relays[errId] = errRec;
        pushFeed(targetId, errRec);
        sfx('err');
        renderPeerSection(false);
        continue;
      }
      const d = await resp.json();
      const rec = {
        uid: 'relay:' + d.relay_id, kind: 'relay', relay_id: d.relay_id, from_id: st.myId, to_id: targetId,
        filename: f.name, size: f.size || 0, mode: d.mode, status: d.mode === 'buffer' ? 'uploading' : 'waiting',
        pct: 0, file: f, _blobPromise: preBlobs[i],
      };
      st.relays[d.relay_id] = rec;
      pushFeed(targetId, rec);
      renderPeerSection(false);
      if (d.mode === 'buffer') startRelayUpload(d.relay_id);
    }
  }

  function pickGroupTargets(peers){
    return new Promise((resolve) => {
      const t = tr();
      const prevFocus = document.activeElement;
      const old = document.getElementById('hubGroupPickerModal');
      if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
      const bg = document.createElement('div');
      bg.id = 'hubGroupPickerModal';
      bg.className = 'hub-modal-backdrop';
      const box = document.createElement('div');
      box.className = 'hub-modal';
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-modal', 'true');
      box.setAttribute('aria-labelledby', 'hubGroupPickerTitle');
      const finish = (val) => {
        document.removeEventListener('keydown', onEsc);
        bg.remove();
        if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
        resolve(val);
      };
      bg._cleanup = () => finish(null);
      const onEsc = (e) => { if (e.key === 'Escape') finish(null); };
      document.addEventListener('keydown', onEsc);
      const hd = document.createElement('div');
      hd.className = 'hub-modal-head';
      const title = document.createElement('span');
      title.id = 'hubGroupPickerTitle';
      title.innerText = t.chooseRecipientsTitle;
      const closeBtn = document.createElement('button');
      closeBtn.type = 'button';
      closeBtn.className = 'btn-mini';
      closeBtn.innerText = t.cancel;
      closeBtn.onclick = () => finish(null);
      hd.append(title, closeBtn);
      const body = document.createElement('div');
      body.className = 'hub-modal-body';
      const checks = [];
      peers.forEach((p) => {
        const row = document.createElement('label');
        row.className = 'hub-tree-row';
        row.style.cursor = 'pointer';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'hub-file-chk';
        cb.checked = true;
        cb.value = p.id;
        checks.push(cb);
        const nm = document.createElement('span');
        nm.className = 'hub-tree-name';
        nm.innerText = p.name || p.id.slice(0, 8);
        row.append(cb, nm);
        body.appendChild(row);
      });
      const foot = document.createElement('div');
      foot.className = 'hub-modal-head';
      foot.style.borderTop = '1px solid var(--border)';
      foot.style.borderBottom = 'none';
      foot.style.justifyContent = 'flex-end';
      const sendBtn = document.createElement('button');
      sendBtn.type = 'button';
      sendBtn.className = 'btn-action';
      sendBtn.innerText = t.sendSelectedBtn;
      sendBtn.onclick = () => {
        const chosen = checks.filter((c) => c.checked).map((c) => c.value);
        finish(chosen);
      };
      foot.appendChild(sendBtn);
      box.append(hd, body, foot);
      bg.appendChild(box);
      bg.onclick = (e) => { if (e.target === bg) finish(null); };
      document.body.appendChild(bg);
      sendBtn.focus();
    });
  }

  async function sendFilesToGroup(files){
    const list = Array.from(files || []);
    if (!list.length) return;
    const onlinePaired = st.peers.filter((p) => p.paired && p.online !== false);
    if (onlinePaired.length < 2) { await sendFiles(list); return; }
    const targets = await pickGroupTargets(onlinePaired);
    if (!targets || targets.length === 0) return;
    if (targets.length === 1) {
      const prevSel = st.selected;
      st.selected = targets[0];
      try { await sendFiles(list); } finally { st.selected = prevSel; }
      return;
    }
    const preBlobs = prepareRelayBlobs(list);
    const t = tr();
    for (let i = 0; i < list.length; i++) {
      const f = list[i];
      let resp;
      try { resp = await apiPost('/api/relay/offer-group', { target_ids: targets, filename: f.name, size: f.size || 0 }); }
      catch (_) { resp = null; }
      if (!resp || !resp.ok) { showComposerError(t.errBusy); continue; }
      const d = await resp.json();
      const rec = {
        uid: 'relay:' + d.relay_id, kind: 'relay', relay_id: d.relay_id, group_id: d.group_id,
        from_id: st.myId, to_id: targets[0], to_ids: targets, filename: f.name, size: f.size || 0,
        mode: d.mode, status: d.mode === 'buffer' ? 'uploading' : 'waiting', pct: 0, file: f, _blobPromise: preBlobs[i],
      };
      st.relays[d.relay_id] = rec;
      targets.forEach((tid) => pushFeed(tid, rec));
      renderPeerSection(false);
      if (d.mode === 'buffer') startRelayUpload(d.relay_id);
    }
  }

