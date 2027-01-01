  function pad2(n){ return n < 10 ? ('0' + n) : String(n); }
  function sameLocalDay(a, b){
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  }
  function needsSeparator(prevMs, atMs){
    if (!atMs || atMs <= 0) return false;
    if (prevMs == null || prevMs <= 0) return true;
    const da = new Date(prevMs);
    const db = new Date(atMs);
    if (!sameLocalDay(da, db)) return true;
    return (atMs - prevMs) >= SEP_GAP_MS;
  }
  function messageGapPx(prevMs, prevMine, atMs, isMine){
    if (prevMs == null || prevMs <= 0 || !atMs || atMs <= 0) return 0;
    if (needsSeparator(prevMs, atMs)) return 16;
    const dt = atMs - prevMs;
    if (dt < 0 || dt >= WIDE_GAP_MS) return 20;
    if (prevMine !== null && prevMine === isMine && dt <= CLUSTER_GAP_MS) return 3;
    return 12;
  }
  function formatSeparatorText(atMs, t){
    if (!atMs || atMs <= 0) return '';
    const d = new Date(atMs);
    const now = new Date();
    const clock = pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    if (sameLocalDay(d, now)) return (t.todayAt || 'Hôm nay {time}').replace('{time}', clock);
    const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    if (sameLocalDay(d, yest)) return (t.yesterdayAt || 'Hôm qua {time}').replace('{time}', clock);
    const dd = pad2(d.getDate()) + '/' + pad2(d.getMonth() + 1) + (d.getFullYear() === now.getFullYear() ? '' : ('/' + d.getFullYear()));
    return dd + ' ' + clock;
  }
  function formatFullTimestamp(atMs, t){
    if (!atMs || atMs <= 0) return '';
    const d = new Date(atMs);
    const clock = pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    return (t.fullTimeFmt || '{time} · {d} Tháng {m}, {y}')
      .replace('{time}', clock)
      .replace('{d}', String(d.getDate()))
      .replace('{m}', String(d.getMonth() + 1))
      .replace('{y}', String(d.getFullYear()));
  }
  function buildTimeSeparator(atMs, t){
    const label = formatSeparatorText(atMs, t);
    if (!label) return null;
    const el = document.createElement('div');
    el.className = 'hub-time-sep';
    el.innerText = label;
    return el;
  }

  function buildTextBubble(text, isMine, t, tsMs, opts){
    const o = opts || {};
    const row = document.createElement('div');
    row.className = 'hub-text-row ' + (isMine ? 'mine' : 'theirs') + (o.animate ? ' hub-anim-in' : '') + (o.status === 'failed' ? ' hub-anim-fail' : '');
    const col = document.createElement('div');
    col.className = 'hub-text-col';
    const card = document.createElement('div');
    card.className = 'hub-text-bubble ' + (isMine ? 'mine' : 'theirs')
      + (o.status === 'sending' ? ' is-sending' : '')
      + (o.status === 'failed' ? ' is-failed' : '');
    const fullTs = (tsMs && tsMs > 0) ? formatFullTimestamp(tsMs, t) : '';
    if (fullTs) card.title = fullTs;
    const bd = document.createElement('div');
    bd.className = 'text-body';
    const g = window.ZclGuest;
    if (g && g.appendLinkSafeText) g.appendLinkSafeText(bd, text || '');
    else bd.innerText = text || '';
    card.appendChild(bd);
    col.appendChild(card);

    let metaRow = null;
    if (o.status === 'sending' || o.status === 'failed') {
      metaRow = document.createElement('div');
      metaRow.className = 'hub-msg-meta-row' + (o.status === 'failed' ? ' is-error' : '');
      const stTxt = document.createElement('span');
      stTxt.innerText = o.status === 'sending' ? t.sending : (o.errorText || t.sendFailed);
      metaRow.appendChild(stTxt);
      if (o.status === 'failed' && typeof o.onRetry === 'function') {
        const rb = document.createElement('button');
        rb.type = 'button';
        rb.className = 'hub-msg-retry';
        rb.innerText = t.retryBtn;
        rb.onclick = o.onRetry;
        metaRow.appendChild(rb);
      }
      col.appendChild(metaRow);
    } else if (fullTs) {
      metaRow = document.createElement('div');
      metaRow.className = 'hub-msg-meta-row hidden';
      metaRow.innerText = fullTs;
      col.appendChild(metaRow);
      card.addEventListener('click', (ev) => {
        if (ev.target && ev.target.closest && ev.target.closest('a')) return;
        if (isTouchLike()) metaRow.classList.toggle('hidden');
      });
    }

    const acts = document.createElement('div');
    acts.className = 'hub-side-actions';
    const cp = document.createElement('button');
    cp.type = 'button';
    cp.className = 'hub-copy-ico';
    cp.title = t.copy;
    cp.setAttribute('aria-label', t.copy);
    cp.innerHTML = ICO.copy;
    cp.onclick = () => copyIconValue(text || '', cp, t);
    acts.appendChild(cp);

    if (typeof o.onDelete === 'function') {
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'hub-copy-ico danger';
      del.title = t.deleteMsg;
      del.setAttribute('aria-label', t.deleteMsg);
      del.innerHTML = ICO.delete;
      del.onclick = o.onDelete;
      acts.appendChild(del);
    }

    row.append(col, acts);
    return row;
  }

  function syncShellAndDrawerDot(){
    const shell = document.getElementById('appShell');
    const drawerBtn = document.getElementById('drawerBtn');
    const hubOn = st.hubEnabled !== false;
    if (!hubOn && st.selected !== 'host') st.selected = 'host';
    if (drawerBtn) drawerBtn.classList.toggle('hidden', !hubOn);
    if (shell) {
      const single = !hubOn || st.peers.length === 0;
      shell.classList.toggle('single-host', single);
      if (!hubOn || !single) shell.classList.remove('show-sidebar');
    }
    const dot = document.getElementById('drawerUnreadDot');
    if (dot) {
      const g = window.ZclGuest;
      const hs = (g && g.getHostState) ? g.getHostState() : null;
      const hostUnc = (hubOn && st.selected !== 'host' && hs) ? (hs.hostUnread || 0) : 0;
      let peerUnc = 0;
      if (hubOn) {
        st.peers.forEach((p) => {
          if (st.selected !== p.id) peerUnc += (st.unread[p.id] || 0) + (p.pending_in ? 1 : 0);
        });
      }
      dot.classList.toggle('hidden', (hostUnc + peerUnc) <= 0);
    }
  }

  function syncHeader(){
    const t = tr();
    const g = window.ZclGuest;
    const hs = (g && g.getHostState) ? g.getHostState() : null;
    const logo = document.getElementById('hdrLogo');
    const av = document.getElementById('hdrAvatar');
    const title = document.getElementById('hdrTitle');
    const info = document.getElementById('peerInfo');
    const unp = document.getElementById('hdrUnpairBtn');
    const scope = document.getElementById('scopeBadge');
    const sBtn = document.getElementById('hdrSearchBtn');
    const mBtn = document.getElementById('hdrMediaBtn');
    syncShellAndDrawerDot();
    const peerObj = st.selected === 'host' ? null : st.peers.find((p) => p.id === st.selected);
    const chatActive = st.selected === 'host' || !!(peerObj && peerObj.paired);
    if (sBtn) {
      sBtn.innerHTML = ICO.search;
      sBtn.title = t.searchTip;
      sBtn.setAttribute('aria-label', t.searchTip);
      sBtn.setAttribute('aria-pressed', st.searchOpen ? 'true' : 'false');
      sBtn.classList.toggle('active', !!st.searchOpen);
      sBtn.classList.toggle('hidden', !chatActive);
    }
    if (mBtn) {
      mBtn.innerHTML = ICO.info;
      mBtn.title = t.sharedMediaTip;
      mBtn.setAttribute('aria-label', t.sharedMediaTip);
      mBtn.classList.toggle('hidden', !chatActive);
    }
    if (st.selected === 'host') {
      const offline = !!(hs && (hs.expired || hs.connLost));
      if (logo) logo.classList.add('hidden');
      if (av) {
        av.innerHTML = deviceIcon(st.hostName) + '<span class="hub-dot' + (offline ? ' offline' : '') + '"></span>';
        av.classList.remove('hidden');
      }
      if (title) title.innerText = st.hostName;
      if (info) {
        if (hs && hs.expired) info.innerText = t.statusOffline;
        else if (hs && hs.connLost) info.innerText = t.reconnecting;
        else info.innerText = t.statusOnline;
      }
      if (unp) unp.classList.add('hidden');
      if (typeof window.updateScopeBadge === 'function') window.updateScopeBadge();
      return;
    }
    const peer = st.peers.find((p) => p.id === st.selected);
    if (!peer) return;
    if (logo) logo.classList.add('hidden');
    if (av) { av.innerHTML = deviceIcon(peer.name) + '<span class="hub-dot"></span>'; av.classList.remove('hidden'); }
    if (title) title.innerText = peer.name;
    if (info) info.innerText = t.statusOnline;
    if (scope) scope.classList.add('hidden');
    if (unp) {
      unp.title = t.unpair;
      unp.setAttribute('aria-label', t.unpair);
      unp.innerHTML = ICO.link_dismiss;
      unp.classList.toggle('hidden', !peer.paired);
    }
  }

  function selectTarget(id){
    st.selected = id;
    st.confirmUnpairId = '';
    st.composerError = '';
    st.searchOpen = false;
    st.searchQuery = '';
    st._plusMenuOpen = false;
    st.unseenScroll[id] = 0;
    if (id === 'host') {
      if (window.ZclGuest && window.ZclGuest.clearHostUnread) window.ZclGuest.clearHostUnread();
    } else {
      st.unread[id] = 0;
      dismissPairToast(id, '');
    }
    delete st.flashUntil[id];
    closeDrawer();
    const ps = document.getElementById('peerSection');
    if (ps) ps.classList.remove('hidden');
    if (id === 'host') {
      st.renderedPeer = '';
      st.renderedPaired = null;
      renderHostSection(true);
    } else {
      st.renderedHostScope = null;
      renderPeerSection(true);
    }
    syncHeader();
    renderSidebar();
  }

  function toggleDrawer(){
    if (window.innerWidth >= 768) {
      const shell = document.getElementById('appShell');
      if (shell && shell.classList.contains('single-host')) shell.classList.toggle('show-sidebar');
      return;
    }
    const sb = document.getElementById('hubSidebar');
    const bd = document.getElementById('hubBackdrop');
    const open = sb ? sb.classList.toggle('open') : false;
    if (bd) bd.classList.toggle('hidden', !open);
  }

  function closeDrawer(){
    const sb = document.getElementById('hubSidebar');
    const bd = document.getElementById('hubBackdrop');
    if (sb) sb.classList.remove('open');
    if (bd) bd.classList.add('hidden');
  }

  function makeAvatar(name, offline){
    const wrap = document.createElement('div');
    wrap.className = 'hub-av-wrap';
    const av = document.createElement('div');
    av.className = 'hub-av';
    av.innerHTML = deviceIcon(name);
    wrap.appendChild(av);
    const dot = document.createElement('span');
    dot.className = 'hub-dot' + (offline ? ' offline' : '');
    wrap.appendChild(dot);
    return wrap;
  }

  function flashPeer(id){
    if (!id) return;
    st.flashUntil[id] = Date.now() + 1800;
    if (st._flashTimers[id]) clearTimeout(st._flashTimers[id]);
    st._flashTimers[id] = setTimeout(() => {
      delete st._flashTimers[id];
      if ((st.flashUntil[id] || 0) <= Date.now()) {
        delete st.flashUntil[id];
        renderSidebar();
      }
    }, 1850);
  }

  function renderPeerListEl(list, t){
    list.innerHTML = '';
    const g = window.ZclGuest;
    const hs = (g && g.getHostState) ? g.getHostState() : null;
    const hostOffline = !!(hs && (hs.expired || hs.connLost));
    const hostUnc = (st.selected !== 'host' && hs) ? (hs.hostUnread || 0) : 0;

    const sec = document.createElement('div');
    sec.className = 'hub-sec-label';
    sec.innerText = t.devicesSec.replace('{n}', String(1 + st.peers.length));
    list.appendChild(sec);

    const hostBtn = document.createElement('button');
    hostBtn.type = 'button';
    hostBtn.className = 'hub-peer-card' + (st.selected === 'host' ? ' active' : '') + ((st.flashUntil['host'] || 0) > Date.now() ? ' has-new' : '');
    hostBtn.onclick = () => selectTarget('host');
    hostBtn.appendChild(makeAvatar(st.hostName, hostOffline));
    const hInfo = document.createElement('div');
    hInfo.className = 'hub-peer-info';
    const hNm = document.createElement('div');
    hNm.className = 'hub-peer-name';
    hNm.innerText = st.hostName;
    const hSub = document.createElement('div');
    hSub.className = 'hub-peer-sub';
    hSub.innerText = hostOffline ? t.statusOffline : t.statusOnline;
    hInfo.appendChild(hNm);
    hInfo.appendChild(hSub);
    hostBtn.appendChild(hInfo);
    if (hostUnc > 0) {
      const b = document.createElement('span');
      b.className = 'hub-pill unread';
      b.innerText = hostUnc > 9 ? '9+' : String(hostUnc);
      hostBtn.appendChild(b);
    }
    list.appendChild(hostBtn);

    if (st.peers.length === 0) {
      const em = document.createElement('div');
      em.className = 'hub-empty';
      em.innerText = t.noPeers;
      list.appendChild(em);
    } else {
      st.peers.forEach((p) => {
        const card = document.createElement('button');
        card.type = 'button';
        const hasNew = (st.flashUntil[p.id] || 0) > Date.now();
        card.className = 'hub-peer-card' + (st.selected === p.id ? ' active' : '') + (hasNew ? ' has-new' : '');
        card.onclick = () => selectTarget(p.id);
        card.appendChild(makeAvatar(p.name, false));
        const info = document.createElement('div');
        info.className = 'hub-peer-info';
        const nm = document.createElement('div');
        nm.className = 'hub-peer-name';
        nm.innerText = p.name;
        const sub = document.createElement('div');
        sub.className = 'hub-peer-sub';
        sub.innerText = t.statusOnline;
        info.appendChild(nm);
        info.appendChild(sub);
        card.appendChild(info);
        const unc = st.unread[p.id] || 0;
        if (unc > 0) {
          const b = document.createElement('span');
          b.className = 'hub-pill unread';
          b.innerText = unc > 9 ? '9+' : String(unc);
          card.appendChild(b);
        } else if (p.pending_in || p.pending_out) {
          const b = document.createElement('span');
          b.className = 'hub-pill';
          b.innerText = t.pendingBadge;
          card.appendChild(b);
        }
        list.appendChild(card);
      });
    }
  }

  function renderMyBoxEl(myBox, t){
    myBox.innerHTML = '';
    if (st.editingName) {
      const row = document.createElement('div');
      row.className = 'hub-edit-row';
      const inp = document.createElement('input');
      inp.id = 'hubNameInput';
      inp.value = st.myName;
      inp.maxLength = 48;
      const doSave = async () => {
        const val = inp.value.trim();
        if (val) {
          const r = await apiPost('/api/peers/register', { name: val });
          if (r.ok) {
            const d = await r.json();
            st.myName = d.name || val;
            try { localStorage.setItem('zcl_peer_name', st.myName); } catch (_) {}
          }
        }
        st.editingName = false;
        renderSidebar(true);
      };
      const doCancel = () => { st.editingName = false; renderSidebar(true); };
      inp.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); doSave(); }
        else if (e.key === 'Escape') { e.preventDefault(); doCancel(); }
      });
      const sv = document.createElement('button');
      sv.type = 'button';
      sv.className = 'btn-mini';
      sv.innerText = t.save;
      sv.onclick = doSave;
      const cn = document.createElement('button');
      cn.type = 'button';
      cn.className = 'btn-mini';
      cn.innerText = t.cancel;
      cn.onclick = doCancel;
      row.append(inp, sv, cn);
      myBox.appendChild(row);
      requestAnimationFrame(() => { inp.focus(); inp.select(); });
    } else {
      const row = document.createElement('div');
      row.className = 'hub-my-row';
      const left = document.createElement('div');
      left.className = 'hub-my-left';
      const dot = document.createElement('span');
      dot.className = 'hub-dot-inline';
      const nm = document.createElement('span');
      nm.className = 'hub-my-name';
      nm.innerText = st.myName || '...';
      left.append(dot, nm);
      const ed = document.createElement('button');
      ed.type = 'button';
      ed.className = 'hub-icon-mini';
      ed.title = t.renameTip;
      ed.setAttribute('aria-label', t.renameTip);
      ed.innerHTML = ICO_EDIT;
      ed.onclick = () => { st.editingName = true; renderSidebar(true); };
      row.append(left, ed);
      myBox.appendChild(row);
    }
  }

  function renderSidebar(forceBox){
    const sb = document.getElementById('hubSidebar');
    if (!sb) return;
    const t = tr();
    let list = document.getElementById('hubPeerList');
    let myBox = document.getElementById('hubMyBox');
    if (!list || !myBox) {
      sb.innerHTML = '';
      const brand = document.createElement('div');
      brand.className = 'hub-brand-bar';
      brand.innerHTML = '<img src="/logo.svg" alt="" width="32" height="32"><span>ZCL Teleport</span>';
      sb.appendChild(brand);
      list = document.createElement('div');
      list.className = 'hub-peer-list';
      list.id = 'hubPeerList';
      sb.appendChild(list);
      myBox = document.createElement('div');
      myBox.className = 'hub-my-box';
      myBox.id = 'hubMyBox';
      sb.appendChild(myBox);
      forceBox = true;
    }
    renderPeerListEl(list, t);
    if (forceBox || (!st.editingName && !document.getElementById('hubNameInput'))) {
      renderMyBoxEl(myBox, t);
    }
    syncShellAndDrawerDot();
  }

