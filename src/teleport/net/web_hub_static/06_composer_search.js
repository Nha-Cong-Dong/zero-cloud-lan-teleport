  function syncMobileViewport(){
    const root = document.documentElement;
    if (window.innerWidth > 767) {
      root.style.removeProperty('--app-h');
      return;
    }
    const vv = window.visualViewport;
    const h = vv ? vv.height : window.innerHeight;
    if (h > 0) root.style.setProperty('--app-h', Math.round(h) + 'px');
    if (vv && vv.offsetTop) window.scrollTo(0, 0);
  }

  function setupAutoGrowTextarea(ta, feedId, onSend){
    ta.rows = 1;
    const resize = () => {
      const feed = document.getElementById(feedId);
      const pinned = feed ? (feed.scrollHeight - feed.scrollTop - feed.clientHeight <= 28) : false;
      if (!ta.value) {
        ta.style.height = '';
        ta.style.overflowY = 'hidden';
      } else {
        ta.style.height = 'auto';
        const maxH = parseFloat(getComputedStyle(ta).maxHeight) || 148;
        const nextH = Math.min(ta.scrollHeight, maxH);
        ta.style.height = nextH + 'px';
        ta.style.overflowY = ta.scrollHeight > maxH ? 'auto' : 'hidden';
      }
      if (pinned && feed) feed.scrollTop = feed.scrollHeight;
    };
    ta.addEventListener('input', resize);
    ta.addEventListener('focus', () => {
      syncMobileViewport();
      setTimeout(() => {
        syncMobileViewport();
        const feed = document.getElementById(feedId);
        if (feed) feed.scrollTop = feed.scrollHeight;
      }, 120);
    });
    ta.addEventListener('keydown', (e) => {
      if (e.isComposing) return;
      if (e.key === 'Enter' && !e.shiftKey && !isTouchLike()) {
        e.preventDefault();
        onSend();
      }
    });
    resize();
    return () => { ta.value = ''; resize(); };
  }

  function buildComposerErrBar(){
    const bar = document.createElement('div');
    bar.id = 'hubComposerErr';
    bar.className = 'hub-composer-err hidden';
    bar.setAttribute('role', 'alert');
    bar.setAttribute('aria-live', 'assertive');
    const txt = document.createElement('span');
    txt.id = 'hubComposerErrText';
    const cls = document.createElement('button');
    cls.type = 'button';
    cls.className = 'hub-icon-mini';
    cls.innerHTML = ICO.dismiss;
    cls.onclick = () => showComposerError('');
    bar.append(txt, cls);
    return bar;
  }

  const MAX_TEXT_BYTES_CLIENT = 65536;
  function utf8ByteLen(s){
    try { return new TextEncoder().encode(String(s || '')).length; } catch (_) { return String(s || '').length; }
  }

  function refreshActiveFeed(){
    const g = window.ZclGuest;
    if (st.selected === 'host') {
      st._hostFeedSig = '';
      if (g && g.getHostState) renderHostFeed(g.getHostState());
    } else {
      const peer = st.peers.find((p) => p.id === st.selected);
      if (peer) {
        st._peerFeedSig[peer.id] = '';
        renderPeerFeed(peer);
      }
    }
  }

  function updateSearchCount(count){
    const el = document.getElementById('hubSearchCount');
    if (!el) return;
    const t = tr();
    if (!(st.searchQuery || '').trim()) {
      el.innerText = '';
      return;
    }
    el.innerText = t.searchResults.replace('{n}', String(count));
  }

  function toggleSearch(forceState){
    const next = typeof forceState === 'boolean' ? forceState : !st.searchOpen;
    st.searchOpen = next;
    if (!next) st.searchQuery = '';
    const bar = document.getElementById('hubSearchBar');
    const inp = document.getElementById('hubSearchInput');
    if (bar) bar.classList.toggle('hidden', !next);
    if (inp) {
      inp.value = st.searchQuery;
      if (next) setTimeout(() => { inp.focus(); inp.select(); }, 20);
    }
    syncHeader();
    refreshActiveFeed();
  }

  function buildSearchBar(){
    const t = tr();
    const bar = document.createElement('div');
    bar.id = 'hubSearchBar';
    bar.className = 'hub-search-bar' + (st.searchOpen ? '' : ' hidden');
    const wrap = document.createElement('div');
    wrap.className = 'hub-search-input-wrap';
    const ic = document.createElement('span');
    ic.innerHTML = ICO.search;
    const inp = document.createElement('input');
    inp.id = 'hubSearchInput';
    inp.type = 'search';
    inp.className = 'hub-search-input';
    inp.placeholder = t.searchPh;
    inp.value = st.searchQuery || '';
    const clr = document.createElement('button');
    clr.type = 'button';
    clr.className = 'hub-search-clear' + (inp.value ? '' : ' hidden');
    clr.setAttribute('aria-label', t.closeBtn);
    clr.innerHTML = ICO.dismiss;
    clr.onclick = () => {
      st.searchQuery = '';
      inp.value = '';
      clr.classList.add('hidden');
      refreshActiveFeed();
      inp.focus();
    };
    inp.oninput = () => {
      st.searchQuery = inp.value;
      clr.classList.toggle('hidden', !inp.value);
      refreshActiveFeed();
    };
    inp.onkeydown = (ev) => {
      if (ev.key === 'Escape') { ev.preventDefault(); toggleSearch(false); }
    };
    wrap.append(ic, inp, clr);
    const cnt = document.createElement('span');
    cnt.id = 'hubSearchCount';
    cnt.className = 'hub-search-count';
    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'hub-icon-mini';
    closeBtn.title = t.closeBtn;
    closeBtn.setAttribute('aria-label', t.closeBtn);
    closeBtn.innerHTML = ICO.dismiss;
    closeBtn.onclick = () => toggleSearch(false);
    bar.append(wrap, cnt, closeBtn);
    return bar;
  }

  function syncScrollFab(feedId, targetKey){
    const feed = document.getElementById(feedId);
    const wrap = document.getElementById('hubScrollFabWrap');
    const btn = document.getElementById('hubScrollFabBtn');
    if (!feed || !wrap || !btn) return;
    const dist = feed.scrollHeight - feed.scrollTop - feed.clientHeight;
    if (dist <= 24) st.unseenScroll[targetKey] = 0;
    const unseen = st.unseenScroll[targetKey] || 0;
    const show = unseen > 0 || dist > 200;
    wrap.classList.toggle('hidden', !show);
    if (!show) return;
    const t = tr();
    if (unseen > 0) {
      btn.className = 'hub-scroll-fab has-new';
      btn.innerHTML = ICO.arrow_down + '<span>' + t.newMsgPill.replace('{n}', String(unseen)) + '</span>';
    } else {
      btn.className = 'hub-scroll-fab icon-only';
      btn.innerHTML = ICO.arrow_down;
    }
    btn.title = t.scrollBottomTip;
    btn.setAttribute('aria-label', t.scrollBottomTip);
  }

  function buildScrollFab(feedId, targetKey){
    const wrap = document.createElement('div');
    wrap.id = 'hubScrollFabWrap';
    wrap.className = 'hub-scroll-fab-wrap hidden';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'hubScrollFabBtn';
    btn.className = 'hub-scroll-fab icon-only';
    btn.innerHTML = ICO.arrow_down;
    btn.onclick = () => {
      st.unseenScroll[targetKey] = 0;
      const feed = document.getElementById(feedId);
      if (feed) {
        try { feed.scrollTo({ top: feed.scrollHeight, behavior: 'smooth' }); }
        catch (_) { feed.scrollTop = feed.scrollHeight; }
      }
      syncScrollFab(feedId, targetKey);
    };
    wrap.appendChild(btn);
    return wrap;
  }

  function extractUrlsFromText(text){
    const re = /https?:\/\/[^\s<>"']+/g;
    const out = [];
    let m;
    while ((m = re.exec(String(text || ''))) !== null) {
      const cleaned = m[0].replace(/[),.;:!?]+$/, '');
      if (cleaned) out.push(cleaned);
    }
    return out;
  }

  function openSharedMediaModal(){
    const old = document.getElementById('hubSharedModal');
    if (old) old.remove();
    const t = tr();
    const g = window.ZclGuest || {};
    const isHost = st.selected === 'host';
    const mediaItems = [];
    const fileItems = [];
    const linkItems = [];
    const seenLinks = new Set();

    if (isHost) {
      const hs = g.getHostState ? g.getHostState() : { files: [], texts: [], uploads: [], serverUploads: [] };
      (hs.files || []).forEach((f) => {
        const dlUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok());
        const inlineUrl = dlUrl + '&inline=1';
        if (!f.is_dir && !hs.oneShot && (f.is_image || f.is_video || isVideoName(f.name))) {
          mediaItems.push({ name: f.name, url: inlineUrl, dlUrl, isVideo: !!(f.is_video || isVideoName(f.name)) });
        } else {
          fileItems.push({
            name: f.name,
            size: f.size || 0,
            isDir: !!f.is_dir,
            dlUrl,
            canPreview: !!(f.is_doc_preview || f.is_pdf),
            isPdf: !!f.is_pdf,
            id: f.id,
          });
        }
      });
      (hs.uploads || []).forEach((u) => {
        if (u.status !== 'done') return;
        const fname = u.relPath || (u.file && u.file.name) || '';
        const thumb = getUploadThumbUrl(u);
        if (thumb) {
          mediaItems.push({ name: fname, url: thumb, dlUrl: thumb, isVideo: isVideoName(fname) });
        } else {
          fileItems.push({ name: fname, size: (u.file && u.file.size) || u.total || 0, isDir: false, dlUrl: '' });
        }
      });
      (hs.texts || []).forEach((m) => {
        extractUrlsFromText(m.text).forEach((u) => {
          if (!seenLinks.has(u)) { seenLinks.add(u); linkItems.push({ url: u, ts: Number(m.created_at || 0) * 1000 }); }
        });
      });
    } else {
      const items = st.feeds[st.selected] || [];
      items.forEach((it) => {
        if (it.kind === 'text') {
          extractUrlsFromText(it.text).forEach((u) => {
            if (!seenLinks.has(u)) { seenLinks.add(u); linkItems.push({ url: u, ts: Number(it.ts || 0) }); }
          });
        } else if (it.kind === 'relay') {
          const r = st.relays[it.relay_id] || it;
          if (r.file && isImageFile(r.file)) {
            const u = putThumbUrl('r:' + r.relay_id, r.file);
            if (u) mediaItems.push({ name: r.filename || '', url: u, dlUrl: u, isVideo: false });
          } else if (r.filename) {
            fileItems.push({ name: r.filename, size: r.size || 0, isDir: false, dlUrl: '' });
          }
        }
      });
    }

    const back = document.createElement('div');
    back.id = 'hubSharedModal';
    back.className = 'hub-modal-backdrop';
    back.setAttribute('role', 'dialog');
    back.setAttribute('aria-modal', 'true');
    const box = document.createElement('div');
    box.className = 'hub-shared-modal';
    const closeModal = () => { document.removeEventListener('keydown', onKey); back.remove(); };
    const onKey = (ev) => { if (ev.key === 'Escape') closeModal(); };
    document.addEventListener('keydown', onKey);
    back.onclick = (ev) => { if (ev.target === back) closeModal(); };

    const head = document.createElement('div');
    head.className = 'hub-modal-head';
    const title = document.createElement('span');
    title.innerText = t.sharedMediaTitle;
    const xBtn = document.createElement('button');
    xBtn.type = 'button';
    xBtn.className = 'hub-icon-mini';
    xBtn.setAttribute('aria-label', t.closeBtn);
    xBtn.innerHTML = ICO.dismiss;
    xBtn.onclick = closeModal;
    head.append(title, xBtn);

    const tabs = document.createElement('div');
    tabs.className = 'hub-shared-tabs';
    const tabDefs = [
      { key: 'media', label: t.tabMedia + ' (' + mediaItems.length + ')' },
      { key: 'files', label: t.tabFiles + ' (' + fileItems.length + ')' },
      { key: 'links', label: t.tabLinks + ' (' + linkItems.length + ')' },
    ];
    let activeTab = st.sharedMediaTab || 'media';
    let filterText = '';

    const filterWrap = document.createElement('div');
    filterWrap.className = 'hub-shared-filter';
    const filterInp = document.createElement('input');
    filterInp.type = 'search';
    filterInp.placeholder = t.searchPh;
    filterInp.oninput = () => { filterText = filterInp.value.trim().toLowerCase(); renderBody(); };
    filterWrap.appendChild(filterInp);

    const body = document.createElement('div');
    body.className = 'hub-modal-body';

    function renderTabs(){
      tabs.innerHTML = '';
      tabDefs.forEach((td) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'hub-shared-tab' + (activeTab === td.key ? ' active' : '');
        b.innerText = td.label;
        b.onclick = () => { activeTab = td.key; st.sharedMediaTab = td.key; renderTabs(); renderBody(); };
        tabs.appendChild(b);
      });
    }

    function renderBody(){
      body.innerHTML = '';
      if (activeTab === 'media') {
        const list = filterText ? mediaItems.filter((x) => (x.name || '').toLowerCase().includes(filterText)) : mediaItems;
        if (!list.length) {
          const em = document.createElement('div');
          em.className = 'hub-empty';
          em.innerText = t.noSharedMedia;
          body.appendChild(em);
          return;
        }
        const grid = document.createElement('div');
        grid.className = 'hub-shared-grid';
        list.forEach((it, idx) => {
          const tile = document.createElement('button');
          tile.type = 'button';
          tile.className = 'hub-shared-thumb';
          tile.title = it.name || '';
          if (it.isVideo) {
            const v = document.createElement('video');
            v.src = it.url + '#t=0.1';
            v.muted = true;
            v.playsInline = true;
            v.preload = 'metadata';
            tile.appendChild(v);
            const po = document.createElement('span');
            po.className = 'hub-video-play-badge compact';
            po.innerHTML = PLAY_TRI_SVG;
            tile.appendChild(po);
          } else {
            const im = document.createElement('img');
            im.src = it.url;
            im.alt = it.name || t.previewAlt;
            im.loading = 'lazy';
            tile.appendChild(im);
          }
          tile.onclick = () => { closeModal(); openGalleryLightbox(list, idx); };
          grid.appendChild(tile);
        });
        body.appendChild(grid);
        return;
      }
      if (activeTab === 'files') {
        const list = filterText ? fileItems.filter((x) => (x.name || '').toLowerCase().includes(filterText)) : fileItems;
        if (!list.length) {
          const em = document.createElement('div');
          em.className = 'hub-empty';
          em.innerText = t.noSharedFiles;
          body.appendChild(em);
          return;
        }
        list.forEach((f) => {
          const row = document.createElement('div');
          row.className = 'hub-modal-row';
          const th = document.createElement('div');
          th.className = 'hub-modal-thumb';
          th.innerHTML = fileIcon(f.isDir, f.name);
          const info = document.createElement('div');
          info.className = 'hub-modal-info';
          const nm = document.createElement('div');
          nm.className = 'hub-modal-name';
          nm.innerText = f.name;
          const mt = document.createElement('div');
          mt.className = 'hub-modal-meta';
          mt.innerText = fmtB(f.size || 0);
          info.append(nm, mt);
          const acts = document.createElement('div');
          acts.className = 'hub-modal-acts';
          if (f.canPreview && f.id) {
            const pv = document.createElement('button');
            pv.type = 'button';
            pv.className = 'btn-mini';
            pv.innerText = t.readFileBtn;
            pv.onclick = () => { closeModal(); openDocPreviewModal(f.id, f.name, f.dlUrl, f.isPdf); };
            acts.appendChild(pv);
          } else if (f.isDir && f.id) {
            const br = document.createElement('button');
            br.type = 'button';
            br.className = 'btn-mini';
            br.innerText = t.browseBtn;
            br.onclick = () => { closeModal(); openFolderModal(f.id, f.name); };
            acts.appendChild(br);
          }
          if (f.dlUrl) {
            const dl = document.createElement('a');
            dl.className = 'btn-mini';
            dl.href = f.dlUrl;
            dl.setAttribute('download', f.isDir ? (f.name + '.zip') : f.name);
            dl.innerText = t.dlBtn;
            acts.appendChild(dl);
          }
          row.append(th, info, acts);
          body.appendChild(row);
        });
        return;
      }
      const list = filterText ? linkItems.filter((x) => x.url.toLowerCase().includes(filterText)) : linkItems;
      if (!list.length) {
        const em = document.createElement('div');
        em.className = 'hub-empty';
        em.innerText = t.noSharedLinks;
        body.appendChild(em);
        return;
      }
      list.forEach((lk) => {
        const row = document.createElement('div');
        row.className = 'hub-link-row';
        const a = document.createElement('a');
        a.className = 'hub-link-url';
        a.href = lk.url;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        a.innerText = lk.url;
        const cp = document.createElement('button');
        cp.type = 'button';
        cp.className = 'hub-icon-mini';
        cp.title = t.copy;
        cp.setAttribute('aria-label', t.copy);
        cp.innerHTML = ICO.copy;
        cp.onclick = () => copyIconValue(lk.url, cp, t);
        row.append(a, cp);
        body.appendChild(row);
      });
    }

    renderTabs();
    renderBody();
    box.append(head, tabs, filterWrap, body);
    back.appendChild(box);
    document.body.appendChild(back);
  }

  function closePlusMenus(){
    st._plusMenuOpen = false;
    document.querySelectorAll('.hub-plus-menu').forEach((m) => m.classList.add('hidden'));
  }

  function buildUnifiedComposer(opts){
    const t = tr();
    const targetKey = opts.targetKey;
    const comp = document.createElement('div');
    comp.className = 'hub-composer';

    const tray = document.createElement('div');
    tray.id = 'hubStagingTray';
    tray.className = 'hub-staging-tray hidden';

    const compRow = document.createElement('div');
    compRow.className = 'hub-composer-row';

    const attFile = document.createElement('button');
    attFile.type = 'button';
    attFile.className = 'hub-attach-btn';
    attFile.title = t.attachTip;
    attFile.setAttribute('aria-label', t.attachTip);
    attFile.innerHTML = ICO.attach;
    attFile.onclick = () => { closePlusMenus(); opts.onPickFiles(); };

    const plusWrap = document.createElement('div');
    plusWrap.className = 'hub-plus-wrap';
    const plusBtn = document.createElement('button');
    plusBtn.type = 'button';
    plusBtn.className = 'hub-attach-btn';
    plusBtn.title = t.moreAttachTip;
    plusBtn.setAttribute('aria-label', t.moreAttachTip);
    plusBtn.innerHTML = ICO_ADD;

    const plusMenu = document.createElement('div');
    plusMenu.className = 'hub-plus-menu hidden';
    plusMenu.setAttribute('role', 'menu');

    function addMenuItem(iconHtml, label, onClick){
      const it = document.createElement('button');
      it.type = 'button';
      it.className = 'hub-plus-item';
      it.setAttribute('role', 'menuitem');
      it.innerHTML = iconHtml + '<span></span>';
      it.querySelector('span').innerText = label;
      it.onclick = (ev) => { ev.stopPropagation(); closePlusMenus(); onClick(); };
      plusMenu.appendChild(it);
    }

    if (opts.onPickFolder) addMenuItem(ICO.folder, t.folderTip, opts.onPickFolder);
    if (opts.onPickCamera) addMenuItem(ICO_CAMERA, t.cameraTip, opts.onPickCamera);
    addMenuItem(ICO.clipboard_paste || ICO_CLIP, t.pasteClipTip, () => pasteClipboardFor(targetKey, msgInp));
    if (opts.onPickGroup) addMenuItem(ICO.share_android, t.groupTip, opts.onPickGroup);

    plusBtn.onclick = (ev) => {
      ev.stopPropagation();
      const willOpen = plusMenu.classList.contains('hidden');
      closePlusMenus();
      if (willOpen) {
        st._plusMenuOpen = true;
        plusMenu.classList.remove('hidden');
      }
    };
    plusWrap.append(plusBtn, plusMenu);

    const msgInp = document.createElement('textarea');
    msgInp.id = opts.inputId;
    msgInp.placeholder = opts.placeholder;
    msgInp.value = st.drafts[targetKey] || '';

    const byteCnt = document.createElement('span');
    byteCnt.className = 'hub-byte-counter hidden';

    const sendBtn = document.createElement('button');
    sendBtn.type = 'button';
    sendBtn.id = opts.sendBtnId;
    sendBtn.className = 'btn-action';
    sendBtn.innerText = t.sendMsg;

    const syncSendState = () => {
      const val = msgInp.value || '';
      st.drafts[targetKey] = val;
      const bytes = utf8ByteLen(val);
      const showCnt = bytes >= Math.floor(MAX_TEXT_BYTES_CLIENT * 0.8);
      byteCnt.classList.toggle('hidden', !showCnt);
      if (showCnt) {
        const kb = (bytes / 1024).toFixed(1);
        byteCnt.innerText = bytes > MAX_TEXT_BYTES_CLIENT ? t.bytesOverLimit : (kb + ' / 64 KiB');
        byteCnt.classList.toggle('over', bytes > MAX_TEXT_BYTES_CLIENT);
      }
      const hasStaged = (st.stagedFiles[targetKey] || []).length > 0;
      const disabled = !!opts.isDisabled() || bytes > MAX_TEXT_BYTES_CLIENT || (!val.trim() && !hasStaged);
      sendBtn.disabled = disabled;
    };
    comp._syncSendState = syncSendState;

    let resetInput = () => { msgInp.value = ''; st.drafts[targetKey] = ''; syncSendState(); };
    const handleSend = async () => {
      if (sendBtn.disabled) return;
      const val = msgInp.value.trim();
      const staged = takeStagedFiles(targetKey);
      if (!val && !staged.length) return;
      resetInput();
      await opts.onSend(val, staged);
      syncSendState();
    };
    const rawReset = setupAutoGrowTextarea(msgInp, opts.feedId, handleSend);
    resetInput = () => { rawReset(); st.drafts[targetKey] = ''; syncSendState(); };
    msgInp.addEventListener('input', syncSendState);
    sendBtn.onclick = handleSend;

    compRow.append(attFile, plusWrap, msgInp, byteCnt, sendBtn);
    comp.append(tray, compRow);

    if (opts.offlineHint) {
      const hint = document.createElement('div');
      hint.className = 'hub-composer-hint';
      hint.innerHTML = ICO.cloud_off + '<span></span>';
      hint.querySelector('span').innerText = opts.offlineHint;
      comp.appendChild(hint);
    }

    syncSendState();
    return comp;
  }

  function renderHostSection(forceShell){
    const sec = document.getElementById('peerSection');
    if (!sec || st.selected !== 'host') return;
    const g = window.ZclGuest;
    const hs = (g && g.getHostState) ? g.getHostState() : { files: [], texts: [], uploads: [], scope: 'both', expired: false, connLost: false };
    const scope = hs.scope || 'both';
    const t = tr();
    const needsShell = forceShell || st.renderedHostScope !== scope || !document.getElementById('hubHostFeed');
    if (needsShell) {
      st.renderedHostScope = scope;
      st._hostFeedSig = '';
      sec.innerHTML = '';

      sec.appendChild(buildSearchBar());

      const exp = document.createElement('div');
      exp.id = 'hubHostBanner';
      exp.className = 'hub-host-bar hidden';
      sec.appendChild(exp);

      const gx = document.createElement('div');
      gx.id = 'hubGlobalTransferBar';
      gx.className = 'hub-global-xfer hidden';
      const gxRow = document.createElement('div');
      gxRow.className = 'hub-global-xfer-row';
      const gxMeta = document.createElement('span');
      gxMeta.id = 'hubGlobalXferMeta';
      gxMeta.className = 'hub-global-xfer-meta';
      const gxActs = document.createElement('div');
      gxActs.id = 'hubGlobalXferActs';
      gxActs.className = 'file-actions';
      gxRow.append(gxMeta, gxActs);
      const gxPbg = document.createElement('div');
      gxPbg.className = 'progress-bar-bg';
      const gxFill = document.createElement('div');
      gxFill.id = 'hubGlobalXferFill';
      gxFill.className = 'progress-bar-fill';
      gxPbg.appendChild(gxFill);
      gx.append(gxRow, gxPbg);
      sec.appendChild(gx);

      const zipBar = document.createElement('div');
      zipBar.id = 'hubHostZipBar';
      zipBar.className = 'hub-host-bar hidden';
      const zipCnt = document.createElement('span');
      zipCnt.id = 'hubHostZipCnt';
      const zipActs = document.createElement('div');
      zipActs.className = 'file-actions';
      const zipSelBtn = document.createElement('a');
      zipSelBtn.id = 'hubHostZipSelBtn';
      zipSelBtn.className = 'btn-action hidden';
      const zipModeBtn = document.createElement('button');
      zipModeBtn.type = 'button';
      zipModeBtn.id = 'hubHostSelectModeBtn';
      zipModeBtn.className = 'btn-mini';
      zipModeBtn.innerText = st.selectMode ? t.doneSelectBtn : t.selectFilesBtn;
      zipModeBtn.onclick = () => {
        st.selectMode = !st.selectMode;
        if (!st.selectMode) st.selectedFileIds = {};
        if (g && g.getHostState) renderHostFeed(g.getHostState());
      };
      const zipBtn = document.createElement('a');
      zipBtn.id = 'hubHostZipBtn';
      zipBtn.className = 'btn-mini';
      zipActs.append(zipSelBtn, zipModeBtn, zipBtn);
      zipBar.append(zipCnt, zipActs);
      sec.appendChild(zipBar);

      const feed = document.createElement('div');
      feed.className = 'hub-feed';
      feed.id = 'hubHostFeed';
      feed.addEventListener('scroll', () => syncScrollFab('hubHostFeed', 'host'), { passive: true });
      sec.appendChild(feed);
      sec.appendChild(buildScrollFab('hubHostFeed', 'host'));

      if (scope !== 'send_only') {
        sec.appendChild(buildComposerErrBar());
        const sendHostPending = async (val, existingPending) => {
          if (!g || !g.sendHostText) return;
          const pItem = existingPending || {
            id: 'p_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6),
            sender: 'guest',
            text: val,
            created_at: Date.now() / 1000,
            status: 'sending',
            errorText: '',
          };
          pItem.status = 'sending';
          pItem.errorText = '';
          if (!existingPending) st.pendingHostTexts.push(pItem);
          showComposerError('');
          st._forceHostScroll = true;
          st._hostFeedSig = '';
          renderHostFeed(g.getHostState());
          const res = await g.sendHostText(val);
          if (res && res.ok) {
            st.pendingHostTexts = st.pendingHostTexts.filter((x) => x.id !== pItem.id);
            st._hostFeedSig = '';
            renderHostFeed(g.getHostState());
            requestAnimationFrame(() => {
              const f = document.getElementById('hubHostFeed');
              if (f) f.scrollTop = f.scrollHeight;
            });
          } else {
            pItem.status = 'failed';
            pItem.errorText = (res && res.error) || t.sendFailed;
            pItem.onRetry = () => sendHostPending(val, pItem);
            st._forceHostScroll = false;
            st._hostFeedSig = '';
            renderHostFeed(g.getHostState());
          }
        };
        const comp = buildUnifiedComposer({
          targetKey: 'host',
          feedId: 'hubHostFeed',
          inputId: 'hubHostMsgInput',
          sendBtnId: 'hubHostSendBtn',
          placeholder: scope === 'drop_only' ? t.msgPhDropOnly : t.msgPh,
          isDisabled: () => !!(g && g.getHostState && g.getHostState().expired),
          offlineHint: hs.connLost ? t.offlineHint : '',
          onPickFiles: () => g && g.openFilePicker && g.openFilePicker(),
          onPickFolder: !isTouchLike() ? () => g && g.openFolderPicker && g.openFolderPicker() : null,
          onPickCamera: () => g && g.openCameraPicker && g.openCameraPicker(),
          onPickGroup: null,
          onSend: async (val, staged) => {
            if (staged.length && g && g.uploadFiles) g.uploadFiles(staged);
            if (val) await sendHostPending(val, null);
          },
        });
        sec.appendChild(comp);
      }
    }
    const compEl = sec.querySelector('.hub-composer');
    if (compEl && compEl._syncSendState) compEl._syncSendState();
    refreshCurrentStagingTray();
    renderHostFeed(hs);
    syncScrollFab('hubHostFeed', 'host');
  }

  function renderUnpairConfirmBar(peer, t){
    const existing = document.getElementById('hubUnpairConfirmBar');
    if (existing) existing.remove();
    if (!peer || st.confirmUnpairId !== peer.id) return;
    const sec = document.getElementById('peerSection');
    if (!sec) return;
    const bar = document.createElement('div');
    bar.id = 'hubUnpairConfirmBar';
    bar.className = 'hub-host-bar confirm';
    const msg = document.createElement('span');
    msg.innerText = t.confirmUnpair.replace('{name}', peer.name);
    const acts = document.createElement('div');
    acts.className = 'file-actions';
    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = 'btn-mini btn-danger';
    ok.innerText = t.unpair;
    ok.onclick = () => {
      st.confirmUnpairId = '';
      apiPost('/api/peers/unpair', { target_id: peer.id });
    };
    const no = document.createElement('button');
    no.type = 'button';
    no.className = 'btn-mini';
    no.innerText = t.cancel;
    no.onclick = () => { st.confirmUnpairId = ''; renderUnpairConfirmBar(peer, tr()); };
    acts.append(no, ok);
    bar.append(msg, acts);
    sec.prepend(bar);
  }

  function renderPeerSection(forceShell){
    const sec = document.getElementById('peerSection');
    if (!sec || st.selected === 'host') return;
    const t = tr();
    const peer = st.peers.find((p) => p.id === st.selected);
    if (!peer) { selectTarget('host'); return; }
    syncHeader();

    if (!peer.paired) {
      st.renderedPeer = peer.id;
      st.renderedPaired = false;
      st.confirmUnpairId = '';
      sec.innerHTML = '';
      const wrap = document.createElement('div');
      wrap.className = 'hub-pair-wrap';
      const box = document.createElement('div');
      box.className = 'hub-pair-box';
      const av = document.createElement('div');
      av.className = 'hub-av-lg';
      av.innerHTML = deviceIcon(peer.name);
      box.appendChild(av);

      if (peer.pending_in) {
        const msg = document.createElement('div');
        msg.className = 'hub-pair-desc';
        msg.innerText = t.incomingPair.replace('{name}', peer.name);
        const code = document.createElement('div');
        code.className = 'hub-code';
        code.innerText = fmtCode(peer.pending_in.code);
        const row = document.createElement('div');
        row.className = 'btn-row';
        const acc = document.createElement('button');
        acc.type = 'button';
        acc.className = 'btn-action';
        acc.innerText = t.accept;
        acc.onclick = () => { dismissPairToast(peer.id, peer.pending_in.request_id); apiPost('/api/peers/pair-respond', { request_id: peer.pending_in.request_id, accept: true }); };
        const rej = document.createElement('button');
        rej.type = 'button';
        rej.className = 'btn-select-secondary';
        rej.innerText = t.reject;
        rej.onclick = () => { dismissPairToast(peer.id, peer.pending_in.request_id); apiPost('/api/peers/pair-respond', { request_id: peer.pending_in.request_id, accept: false }); };
        row.append(acc, rej);
        box.append(msg, code, row);
      } else if (peer.pending_out) {
        const msg = document.createElement('div');
        msg.className = 'hub-pair-desc';
        msg.innerText = t.waitingCode.replace('{name}', peer.name);
        const code = document.createElement('div');
        code.className = 'hub-code';
        code.innerText = fmtCode(peer.pending_out.code);
        const cancelPair = document.createElement('button');
        cancelPair.type = 'button';
        cancelPair.className = 'btn-select-secondary';
        cancelPair.innerText = t.cancelPairBtn;
        cancelPair.onclick = () => apiPost('/api/peers/pair-cancel', { request_id: peer.pending_out.request_id });
        box.append(msg, code, cancelPair);
      } else {
        const h = document.createElement('div');
        h.className = 'hub-pair-title';
        h.innerText = peer.name;
        const d = document.createElement('div');
        d.className = 'hub-pair-desc';
        d.innerText = t.pairDesc;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn-action';
        btn.innerText = t.pairBtn;
        btn.onclick = () => apiPost('/api/peers/pair-request', { target_id: peer.id });
        box.append(h, d, btn);
      }
      wrap.appendChild(box);
      sec.appendChild(wrap);
      return;
    }

    const needsShell = forceShell || st.renderedPeer !== peer.id || st.renderedPaired !== true || !document.getElementById('hubPeerFeed');
    if (needsShell) {
      st.renderedPeer = peer.id;
      st.renderedPaired = true;
      sec.innerHTML = '';

      sec.appendChild(buildSearchBar());

      const inpFile = document.createElement('input');
      inpFile.id = 'hubPeerFilePicker';
      inpFile.type = 'file';
      inpFile.multiple = true;
      inpFile.className = 'hidden';
      inpFile.onchange = () => { const files = Array.from(inpFile.files || []); inpFile.value = ''; if (files.length) stageFilesFor(peer.id, files); };

      const inpFolder = document.createElement('input');
      inpFolder.id = 'hubPeerFolderPicker';
      inpFolder.type = 'file';
      inpFolder.multiple = true;
      inpFolder.setAttribute('webkitdirectory', '');
      inpFolder.setAttribute('directory', '');
      inpFolder.className = 'hidden';
      inpFolder.onchange = () => { const files = Array.from(inpFolder.files || []); inpFolder.value = ''; if (files.length) stageFilesFor(peer.id, files); };

      const inpCam = document.createElement('input');
      inpCam.id = 'hubPeerCamPicker';
      inpCam.type = 'file';
      inpCam.accept = 'image/*';
      inpCam.setAttribute('capture', 'environment');
      inpCam.className = 'hidden';
      inpCam.onchange = () => { const files = Array.from(inpCam.files || []); inpCam.value = ''; if (files.length) stageFilesFor(peer.id, files); };

      const inpGroup = document.createElement('input');
      inpGroup.type = 'file';
      inpGroup.multiple = true;
      inpGroup.className = 'hidden';
      inpGroup.onchange = () => { const files = Array.from(inpGroup.files || []); inpGroup.value = ''; if (files.length) sendFilesToGroup(files); };

      const feed = document.createElement('div');
      feed.className = 'hub-feed';
      feed.id = 'hubPeerFeed';
      feed.addEventListener('scroll', () => syncScrollFab('hubPeerFeed', peer.id), { passive: true });

      const sendPeerPending = async (val, existingItem) => {
        if (!st.feeds[peer.id]) st.feeds[peer.id] = [];
        const pItem = existingItem || {
          uid: 'pt_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6),
          kind: 'text',
          from_id: st.myId,
          text: val,
          ts: Date.now(),
          status: 'sending',
          errorText: '',
        };
        pItem.status = 'sending';
        pItem.errorText = '';
        if (!existingItem) st.feeds[peer.id].push(pItem);
        showComposerError('');
        st._peerFeedSig[peer.id] = '';
        renderPeerFeed(peer);
        try {
          const r = await apiPost('/api/peers/message', { target_id: peer.id, text: val });
          if (r.ok) {
            st.feeds[peer.id] = (st.feeds[peer.id] || []).filter((x) => x.uid !== pItem.uid);
            st._peerFeedSig[peer.id] = '';
            renderPeerFeed(peer);
            return;
          }
          let msg = t.errMsg;
          try { const d = await r.json(); if (d && d.error) msg = d.error; } catch (_) {}
          pItem.status = 'failed';
          pItem.errorText = msg;
          pItem.onRetry = () => sendPeerPending(val, pItem);
        } catch (_) {
          pItem.status = 'failed';
          pItem.errorText = t.errMsg;
          pItem.onRetry = () => sendPeerPending(val, pItem);
        }
        st._peerFeedSig[peer.id] = '';
        renderPeerFeed(peer);
      };

      const hasGroupTargets = st.peers.filter((p) => p.paired && p.online !== false).length >= 2;
      const comp = buildUnifiedComposer({
        targetKey: peer.id,
        feedId: 'hubPeerFeed',
        inputId: 'hubMsgInput',
        sendBtnId: 'hubPeerSendBtn',
        placeholder: t.msgPh,
        isDisabled: () => false,
        offlineHint: peer.online === false ? t.offlineHint : '',
        onPickFiles: () => inpFile.click(),
        onPickFolder: !isTouchLike() ? () => inpFolder.click() : null,
        onPickCamera: () => inpCam.click(),
        onPickGroup: hasGroupTargets ? () => inpGroup.click() : null,
        onSend: async (val, staged) => {
          if (staged.length) sendFiles(staged);
          if (val) await sendPeerPending(val, null);
        },
      });
      sec.append(inpFile, inpFolder, inpCam, inpGroup, feed, buildScrollFab('hubPeerFeed', peer.id), buildComposerErrBar(), comp);
    }
    const compEl = sec.querySelector('.hub-composer');
    if (compEl && compEl._syncSendState) compEl._syncSendState();
    refreshCurrentStagingTray();
    renderUnpairConfirmBar(peer, t);
    renderPeerFeed(peer);
    syncScrollFab('hubPeerFeed', peer.id);
  }

  const RELAY_IN_MEMORY_LIMIT = 32 * 1024 * 1024;
