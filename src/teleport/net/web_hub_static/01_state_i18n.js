  const ICO = __WEB_SVG_ICONS_JSON__;
  const ICO_CAMERA = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>';
  const ICO_CLIP = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="2" width="8" height="4" rx="1" ry="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/></svg>';
  const ICO_ADD = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>';
  const ICO_EDIT = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"></path><path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z"></path></svg>';

  const L = {
    vi: {
      devicesSec: 'Thiết bị ({n})',
      noPeers: 'Chưa có thiết bị trình duyệt khác',
      save: 'Lưu',
      cancel: 'Hủy',
      renameTip: 'Đổi tên máy',
      pendingBadge: 'Chờ',
      statusOnline: 'Trực tuyến',
      statusOffline: 'Đã ngắt kết nối',
      reconnecting: 'Đang nối lại...',
      pairDesc: 'Ghép đôi để nhắn tin và gửi file trực tiếp.',
      pairBtn: 'Ghép đôi',
      waitingCode: 'Chờ {name} xác nhận mã ghép đôi:',
      incomingPair: '{name} muốn ghép đôi. Đối chiếu mã:',
      accept: 'Chấp nhận',
      reject: 'Từ chối',
      unpair: 'Hủy ghép đôi',
      confirmUnpair: 'Hủy ghép đôi với {name}?',
      attachTip: 'Chọn file để gửi',
      groupTip: 'Gửi file cho tất cả máy đã ghép đôi',
      folderTip: 'Chọn thư mục để gửi',
      cameraTip: 'Chụp ảnh gửi ngay',
      msgPh: 'Nhập tin nhắn...',
      sendMsg: 'Gửi',
      waitRecv: 'Đang chờ người nhận tải về',
      waitSender: 'Đang tải lên...',
      readyDl: 'Sẵn sàng tải về',
      dlBtn: 'Tải về',
      dlAll: 'Tải tất cả (.zip)',
      dlSelectedZip: 'Tải {n} mục (.zip)',
      filterPh: 'Lọc tệp...',
      downloadedTag: 'Đã tải',
      reconnectBtn: 'Thử nối lại ngay',
      pauseBtn: 'Tạm dừng',
      resumeBtn: 'Tiếp tục',
      pauseAll: 'Tạm dừng tất cả',
      resumeAll: 'Tiếp tục tất cả',
      globalSending: 'Đang gửi {n} tệp · {pct}%',
      globalPaused: 'Đã tạm dừng {n} tệp · {pct}%',
      sharedCount: '{n} file đang chia sẻ',
      sending: 'Đang gửi {p}%',
      sendingBatch: 'Đang gửi {done}/{total} file · {pct}%',
      sentBatch: 'Đã gửi {total} file · {size}',
      batchHasErrors: '{done}/{total} file hoàn tất · {err} chưa gửi được',
      showList: 'Xem danh sách ({n})',
      hideList: 'Thu gọn',
      cancelAll: 'Hủy tất cả',
      retryFailed: 'Thử lại ({n})',
      done: 'Đã gửi',
      doneRecv: 'Đã tải',
      err: 'Chưa gửi được',
      errDenied: 'Thiết bị chưa ghép đôi',
      errBusy: 'Máy chủ đang bận, hãy thử lại sau vài giây',
      errLimit: 'Máy chủ đang bận, hãy thử gửi lại sau vài giây',
      errMsg: 'Không gửi được tin nhắn. Hãy thử lại.',
      emptyFeed: 'Thả file hoặc nhập tin nhắn bên dưới',
      emptyHostFeed: 'Thả file hoặc nhập tin nhắn bên dưới',
      emptyMobile: 'Chọn ảnh, file hoặc nhập tin nhắn bên dưới',
      emptyDropOnly: 'Phòng thu tệp riêng tư: chọn hoặc thả file để nộp tới chủ phòng (mỗi thiết bị vào thư mục riêng, không thấy file của người khác).',
      msgPhDropOnly: 'Nhập ghi chú gửi riêng tới chủ phòng...',
      treeTruncated: 'Thư mục có hơn 1.000 mục — đang hiển thị 1.000 mục đầu tiên. Hãy tải gói (.zip) để lấy toàn bộ.',
      zipLargeWarn: 'Tệp từ 4 GB trở lên không gộp vào gói .zip, vui lòng tải riêng từng tệp.',
      selectFileAria: 'Chọn tệp {name}',
      downloadPhotoTip: 'Tải ảnh này',
      downloadVideoTip: 'Tải video này',
      downloadAlbumTip: 'Tải nhóm ảnh (.zip)',
      pickFilesCta: 'Chọn ảnh hoặc file',
      takePhotoCta: 'Chụp ảnh',
      copy: 'Sao chép',
      copied: 'Đã chép',
      previewAlt: 'Xem trước ảnh',
      sessionWarn: 'Phiên sắp hết hạn sau {sec}s',
      extendBtn: 'Gia hạn +10 phút',
      browseBtn: 'Mở thư mục',
      previewBtn: 'Xem trước',
      readFileBtn: 'Đọc tệp',
      playVideoBtn: 'Phát video',
      docEmpty: 'Tài liệu trống.',
      docUnsupported: 'Không xem trước trực tiếp được định dạng tệp này. Hãy tải về để mở.',
      docTruncated: 'Chỉ hiển thị phần đầu của tệp lớn. Tải về để xem đầy đủ.',
      slideLabel: 'Trang chiếu {n}',
      reofferBtn: 'Xin gửi lại',
      reofferSent: 'Đã gửi yêu cầu gửi lại tới máy gửi',
      reofferNotice: '{name} muốn nhận lại file {file}',
      cancelPairBtn: 'Hủy yêu cầu',
      pairRejected: '{name} đã từ chối yêu cầu ghép đôi',
      pairExpired: 'Yêu cầu ghép đôi đã hết hạn',
      slowConnErr: 'Kết nối tải quá chậm, bấm Xin gửi lại để thử lại',
      groupProgress: 'Đã nhận {done}/{total} máy',
      dlOriginal: 'Tải về',
      closeBtn: 'Đóng',
      allPhotos: 'Tất cả ảnh',
      allPhotosCount: 'Tất cả ảnh ({n})',
      sharedFilesTitle: 'Đã chia sẻ {n} file',
      fileListTitle: 'Danh sách tệp ({n})',
      fileDetailTitle: 'Chi tiết tệp',
      fileDetailTip: 'Xem chi tiết tệp',
      andMoreFiles: 'và {n} mục khác',
      emptyFolder: 'Thư mục này không có file nào',
      loading: 'Đang tải...',
      chooseRecipientsTitle: 'Chọn máy nhận file',
      sendSelectedBtn: 'Gửi tới máy đã chọn',
      addMoreFilesTip: 'Thêm ảnh hoặc file vào lượt gửi',
      removeStagedTip: 'Bỏ khỏi lượt gửi',
      pasteClipTip: 'Dán ảnh hoặc chữ từ clipboard',
      pasteClipHint: 'Nhấn Ctrl+V để dán ảnh hoặc file từ clipboard.',
      pasteClipEmpty: 'Bộ nhớ tạm hiện đang trống.',
      todayAt: 'Hôm nay {time}',
      yesterdayAt: 'Hôm qua {time}',
      fullTimeFmt: '{time} · {d} Tháng {m}, {y}',
      searchTip: 'Tìm kiếm trong cuộc trò chuyện (Ctrl+F)',
      searchPh: 'Tìm tin nhắn hoặc tên tệp...',
      searchResults: '{n} kết quả',
      sharedMediaTip: 'Phương tiện, tệp và liên kết đã chia sẻ',
      sharedMediaTitle: 'Phương tiện & tệp đã chia sẻ',
      tabMedia: 'Ảnh & Video',
      tabFiles: 'Tệp',
      tabLinks: 'Liên kết',
      noSharedMedia: 'Chưa có ảnh hoặc video nào.',
      noSharedFiles: 'Chưa có tệp nào.',
      noSharedLinks: 'Chưa có liên kết nào.',
      deleteMsg: 'Xóa tin nhắn',
      sending: 'Đang gửi...',
      sendFailed: 'Gửi thất bại',
      retryBtn: 'Thử lại',
      newMsgPill: 'Mới ({n})',
      scrollBottomTip: 'Cuộn xuống tin mới nhất',
      moreAttachTip: 'Thêm tùy chọn gửi',
      offlineHint: 'Mất kết nối tạm thời — đang chờ nối lại...',
      bytesOverLimit: 'Vượt giới hạn 64 KiB',
      openLink: 'Mở',
      selectFilesBtn: 'Chọn tệp',
      doneSelectBtn: 'Xong',
    },
    en: {
      devicesSec: 'Devices ({n})',
      noPeers: 'No other browser devices yet',
      save: 'Save',
      cancel: 'Cancel',
      renameTip: 'Rename device',
      pendingBadge: 'Pending',
      statusOnline: 'Online',
      statusOffline: 'Disconnected',
      reconnecting: 'Reconnecting...',
      pairDesc: 'Pair to exchange messages and files directly.',
      pairBtn: 'Pair',
      waitingCode: 'Waiting for {name} to confirm code:',
      incomingPair: '{name} wants to pair. Confirm matching code:',
      accept: 'Accept',
      reject: 'Decline',
      unpair: 'Unpair',
      confirmUnpair: 'Unpair {name}?',
      attachTip: 'Choose files to send',
      groupTip: 'Send files to all paired devices',
      folderTip: 'Choose folder to send',
      cameraTip: 'Take photo & send',
      msgPh: 'Type a message...',
      sendMsg: 'Send',
      waitRecv: 'Waiting for receiver to download',
      waitSender: 'Uploading...',
      readyDl: 'Ready to download',
      dlBtn: 'Download',
      dlAll: 'Download All (.zip)',
      dlSelectedZip: 'Download {n} (.zip)',
      filterPh: 'Filter files...',
      downloadedTag: 'Downloaded',
      reconnectBtn: 'Reconnect now',
      pauseBtn: 'Pause',
      resumeBtn: 'Resume',
      pauseAll: 'Pause all',
      resumeAll: 'Resume all',
      globalSending: 'Sending {n} files · {pct}%',
      globalPaused: 'Paused {n} files · {pct}%',
      sharedCount: '{n} shared files',
      sending: 'Sending {p}%',
      sendingBatch: 'Sending {done}/{total} files · {pct}%',
      sentBatch: 'Sent {total} files · {size}',
      batchHasErrors: '{done}/{total} files done · {err} failed',
      showList: 'Show list ({n})',
      hideList: 'Collapse',
      cancelAll: 'Cancel all',
      retryFailed: 'Retry ({n})',
      done: 'Sent',
      doneRecv: 'Downloaded',
      err: 'Failed',
      errDenied: 'Devices are not paired',
      errBusy: 'Host is busy, try again in a few seconds',
      errLimit: 'Host is busy, try again in a few seconds',
      errMsg: 'Could not send message. Please try again.',
      emptyFeed: 'Drop files or type a message below',
      emptyHostFeed: 'Drop files or type a message below',
      emptyMobile: 'Choose photos, files, or type a message below',
      emptyDropOnly: 'Private drop room: drop or pick files to submit to the host (saved in a folder named after your device; other guests stay hidden).',
      msgPhDropOnly: 'Send a private note to the host...',
      treeTruncated: 'This folder has more than 1,000 files — showing the first 1,000. Download (.zip) to get everything.',
      zipLargeWarn: 'Files 4 GB or larger are skipped in .zip — download them individually.',
      selectFileAria: 'Select file {name}',
      downloadPhotoTip: 'Download photo',
      downloadVideoTip: 'Download video',
      downloadAlbumTip: 'Download photos (.zip)',
      pickFilesCta: 'Choose photos or files',
      takePhotoCta: 'Take photo',
      copy: 'Copy',
      copied: 'Copied',
      previewAlt: 'Image preview',
      sessionWarn: 'Session expires in {sec}s',
      extendBtn: 'Extend +10 min',
      browseBtn: 'Browse',
      previewBtn: 'Preview',
      readFileBtn: 'Read file',
      playVideoBtn: 'Play video',
      docEmpty: 'Document is empty.',
      docUnsupported: 'Cannot preview this file type inline. Download it to open.',
      docTruncated: 'Showing the beginning of a large file. Download to view in full.',
      slideLabel: 'Slide {n}',
      reofferBtn: 'Request resend',
      reofferSent: 'Resend request sent to sender',
      reofferNotice: '{name} requested {file} again',
      cancelPairBtn: 'Cancel request',
      pairRejected: '{name} declined the pairing request',
      pairExpired: 'Pairing request expired',
      slowConnErr: 'Download was too slow — tap Request resend',
      groupProgress: '{done}/{total} devices received',
      dlOriginal: 'Download',
      closeBtn: 'Close',
      allPhotos: 'All photos',
      allPhotosCount: 'All photos ({n})',
      sharedFilesTitle: 'Shared {n} files',
      fileListTitle: 'File list ({n})',
      fileDetailTitle: 'File details',
      fileDetailTip: 'View file details',
      andMoreFiles: 'and {n} more',
      emptyFolder: 'This folder has no files',
      loading: 'Loading...',
      chooseRecipientsTitle: 'Choose recipients',
      sendSelectedBtn: 'Send to selected',
      addMoreFilesTip: 'Add more photos or files',
      removeStagedTip: 'Remove from batch',
      pasteClipTip: 'Paste photo or text from clipboard',
      pasteClipHint: 'Press Ctrl+V to paste photos or files from clipboard.',
      pasteClipEmpty: 'Clipboard is currently empty.',
      todayAt: 'Today {time}',
      yesterdayAt: 'Yesterday {time}',
      fullTimeFmt: '{time} · {d}/{m}/{y}',
      searchTip: 'Search in conversation (Ctrl+F)',
      searchPh: 'Search messages or file names...',
      searchResults: '{n} results',
      sharedMediaTip: 'Shared media, files and links',
      sharedMediaTitle: 'Shared media & files',
      tabMedia: 'Photos & Videos',
      tabFiles: 'Files',
      tabLinks: 'Links',
      noSharedMedia: 'No photos or videos yet.',
      noSharedFiles: 'No files yet.',
      noSharedLinks: 'No links yet.',
      deleteMsg: 'Delete message',
      sending: 'Sending...',
      sendFailed: 'Failed to send',
      retryBtn: 'Retry',
      newMsgPill: 'New ({n})',
      scrollBottomTip: 'Scroll to latest',
      moreAttachTip: 'More send options',
      offlineHint: 'Connection lost — reconnecting...',
      bytesOverLimit: 'Exceeds 64 KiB limit',
      openLink: 'Open',
      selectFilesBtn: 'Select files',
      doneSelectBtn: 'Done',
    }
  };

  function tr(){ const g = window.ZclGuest; return L[(g && g.getLang && g.getLang()) || 'vi'] || L.vi; }
  function tok(){ const g = window.ZclGuest; return (g && g.getToken && g.getToken()) || ''; }
  function fmtB(n){ const g = window.ZclGuest; return (g && g.formatBytes) ? g.formatBytes(n) : (n + ' B'); }
  function sfx(k){ const g = window.ZclGuest; if (g && g.playSfx) g.playSfx(k); }
  function fmtCode(c){ return (c && c.length === 6) ? (c.slice(0, 3) + ' ' + c.slice(3)) : (c || ''); }
  function isTouchLike(){ return !(window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches); }

  function deviceIcon(name){
    const s = String(name || '');
    if (/iPhone|iPad|Android|Phone|Mobile|Pixel|Galaxy/i.test(s)) return ICO.phone;
    if (/Laptop|MacBook|Surface|ThinkPad|ZenBook|IdeaPad|XPS/i.test(s)) return ICO.laptop;
    return ICO.desktop;
  }

  function _docBadgeSvg(tag){
    const fs = tag.length === 1 ? '8.5' : '5.2';
    return '<svg class="zcl-ico" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
      + '<path d="M5 2.5h6.5L15.5 6.5V16a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 16V4A1.5 1.5 0 0 1 5 2.5Z"/>'
      + '<path d="M11.5 2.5V6.5h4"/>'
      + '<text x="9.5" y="14.2" text-anchor="middle" fill="currentColor" stroke="none" font-size="' + fs + '" font-weight="700" font-family="system-ui,-apple-system,sans-serif">' + tag + '</text>'
      + '</svg>';
  }

  const PLAY_TRI_SVG = '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M4.2 2.8a.9.9 0 0 1 1.36-.77l8.2 5.2a.9.9 0 0 1 0 1.54l-8.2 5.2A.9.9 0 0 1 4.2 13.2V2.8Z"/></svg>';

  function isVideoName(name){
    return /\.(mp4|mov|mkv|webm|avi|m4v|wmv|flv|3gp|mpg|mpeg|ts)$/i.test(String(name || ''));
  }

  function fileIcon(isDir, name){
    if (isDir) return ICO.folder;
    const n = String(name || '').toLowerCase();
    if (/\.(png|jpe?g|webp|gif|bmp|svg|heic|ico|avif)$/.test(n)) return ICO.image;
    if (isVideoName(n)) return ICO.video;
    if (/\.(mp3|wav|flac|aac|ogg|m4a|opus|wma)$/.test(n)) return ICO.music_note_2;
    if (/\.pdf$/.test(n)) return _docBadgeSvg('PDF');
    if (/\.(docx?|rtf|odt)$/.test(n)) return _docBadgeSvg('W');
    if (/\.(xlsx?|xlsm|ods|csv|tsv)$/.test(n)) return _docBadgeSvg('X');
    if (/\.(pptx?|odp)$/.test(n)) return _docBadgeSvg('P');
    if (/\.(zip|rar|7z|tar|gz|tgz|xz)$/.test(n)) return ICO.folder_zip;
    if (/\.(txt|md|markdown|log)$/.test(n)) return _docBadgeSvg('TXT');
    if (/\.(json|xml|ya?ml|toml|ini|cfg|py|js|mjs|ts|tsx|jsx|java|kt|c|h|cpp|cs|go|rs|php|html?|css|scss|sql|sh|bat|ps1)$/.test(n)) return _docBadgeSvg('&lt;/&gt;');
    return ICO.document;
  }

  async function openDocPreviewModal(fileId, filename, dlUrl, isPdf){
    const t = tr();
    const prevFocus = document.activeElement;
    const old = document.getElementById('hubDocPreviewModal');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const back = document.createElement('div');
    back.id = 'hubDocPreviewModal';
    back.className = 'hub-modal-backdrop';
    const box = document.createElement('div');
    box.className = 'hub-doc-modal';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'hubDocTitle');

    const head = document.createElement('div');
    head.className = 'hub-modal-head';
    const title = document.createElement('span');
    title.id = 'hubDocTitle';
    title.style.overflow = 'hidden';
    title.style.textOverflow = 'ellipsis';
    title.style.whiteSpace = 'nowrap';
    title.innerText = filename || '';
    const headActs = document.createElement('div');
    headActs.style.display = 'flex';
    headActs.style.gap = '6px';
    headActs.style.flexShrink = '0';

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'btn-mini hidden';
    copyBtn.innerText = t.copy;

    const dlA = document.createElement('a');
    dlA.className = 'btn-mini';
    dlA.href = dlUrl;
    dlA.setAttribute('download', filename || 'file');
    dlA.innerText = t.dlOriginal;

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
    headActs.append(copyBtn, dlA, cls);
    head.append(title, headActs);

    const body = document.createElement('div');
    body.className = 'hub-doc-body';
    box.append(head, body);
    back.appendChild(box);
    back.onclick = (e) => { if (e.target === back) closeModal(); };
    document.body.appendChild(back);
    cls.focus();

    if (isPdf) {
      const iframe = document.createElement('iframe');
      iframe.className = 'hub-doc-frame';
      iframe.title = filename || 'PDF';
      iframe.src = '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
      body.appendChild(iframe);
      return;
    }

    body.innerText = t.loading;
    try {
      const r = await fetch('/api/preview/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()), ac ? { signal: ac.signal } : undefined);
      if (!back.isConnected) return;
      const d = r.ok ? await r.json() : null;
      if (!back.isConnected) return;
      body.innerHTML = '';
      if (!d || d.kind === 'unsupported') {
        body.innerText = t.docUnsupported;
        return;
      }
      let copyText = '';
      if (d.kind === 'text' || d.kind === 'code') {
        const pre = document.createElement('pre');
        pre.className = 'hub-doc-pre';
        pre.textContent = d.text || '';
        body.appendChild(pre);
        copyText = d.text || '';
      } else if (d.kind === 'document') {
        const prose = document.createElement('div');
        prose.className = 'hub-doc-prose';
        const blocks = Array.isArray(d.blocks) ? d.blocks : [];
        const chunks = [];
        if (!blocks.length) {
          prose.textContent = t.docEmpty;
        }
        blocks.forEach((b) => {
          if (b.kind === 'heading') {
            const h = document.createElement('h3');
            h.textContent = b.text || '';
            prose.appendChild(h);
            chunks.push(b.text || '');
          } else if (b.kind === 'paragraph') {
            const p = document.createElement('p');
            p.textContent = b.text || '';
            prose.appendChild(p);
            chunks.push(b.text || '');
          } else if (b.kind === 'table' && Array.isArray(b.rows)) {
            const tw = document.createElement('div');
            tw.className = 'hub-doc-table-wrap';
            const tb = document.createElement('table');
            tb.className = 'hub-doc-table';
            b.rows.forEach((row) => {
              const trEl = document.createElement('tr');
              (row || []).forEach((cell) => {
                const td = document.createElement('td');
                td.textContent = String(cell || '');
                trEl.appendChild(td);
              });
              tb.appendChild(trEl);
              chunks.push((row || []).join('\t'));
            });
            tw.appendChild(tb);
            prose.appendChild(tw);
          }
        });
        body.appendChild(prose);
        copyText = chunks.join('\n\n');
      } else if (d.kind === 'table') {
        const sheets = Array.isArray(d.sheets) ? d.sheets : [];
        if (!sheets.length) {
          body.textContent = t.docEmpty;
        } else {
          const tableHost = document.createElement('div');
          const renderSheet = (sh) => {
            tableHost.innerHTML = '';
            const tw = document.createElement('div');
            tw.className = 'hub-doc-table-wrap';
            const tb = document.createElement('table');
            tb.className = 'hub-doc-table';
            (sh.rows || []).forEach((row) => {
              const trEl = document.createElement('tr');
              (row || []).forEach((cell) => {
                const td = document.createElement('td');
                td.textContent = String(cell || '');
                trEl.appendChild(td);
              });
              tb.appendChild(trEl);
            });
            tw.appendChild(tb);
            tableHost.appendChild(tw);
          };
          if (sheets.length > 1) {
            const tabs = document.createElement('div');
            tabs.className = 'hub-doc-tabs';
            sheets.forEach((sh, i) => {
              const b = document.createElement('button');
              b.type = 'button';
              b.className = 'hub-doc-tab' + (i === 0 ? ' active' : '');
              b.textContent = sh.name || ('Sheet ' + (i + 1));
              b.onclick = () => {
                tabs.querySelectorAll('.hub-doc-tab').forEach((x) => x.classList.remove('active'));
                b.classList.add('active');
                renderSheet(sh);
              };
              tabs.appendChild(b);
            });
            body.appendChild(tabs);
          }
          body.appendChild(tableHost);
          renderSheet(sheets[0]);
        }
      } else if (d.kind === 'slides') {
        const slides = Array.isArray(d.slides) ? d.slides : [];
        const chunks = [];
        slides.forEach((sl) => {
          const card = document.createElement('div');
          card.className = 'hub-doc-slide';
          const num = document.createElement('div');
          num.className = 'hub-doc-slide-num';
          const hdr = t.slideLabel.replace('{n}', String(sl.index || ''));
          num.textContent = hdr;
          card.appendChild(num);
          const lines = Array.isArray(sl.lines) ? sl.lines : [];
          lines.forEach((ln) => {
            const p = document.createElement('p');
            p.style.margin = '4px 0';
            p.textContent = ln;
            card.appendChild(p);
          });
          body.appendChild(card);
          chunks.push([hdr, ...lines].join('\n'));
        });
        copyText = chunks.join('\n\n');
      }
      if (copyText) {
        copyBtn.classList.remove('hidden');
        copyBtn.onclick = () => {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(copyText).then(() => { copyBtn.innerText = t.copied; }).catch(() => {});
          }
        };
      }
      if (d.truncated) {
        const note = document.createElement('div');
        note.className = 'hub-doc-note';
        note.innerText = t.docTruncated;
        box.appendChild(note);
      }
    } catch (_) {
      body.innerText = t.err;
    }
  }

  const st = {
    sessionId: '',
    hubEnabled: true,
    myId: '',
    myName: '',
    hostName: 'ZCL Teleport',
    peers: [],
    selected: 'host',
    renderedPeer: '',
    renderedPaired: null,
    renderedHostScope: null,
    _hostFeedSig: '',
    _lastHostCountKey: '',
    _hostOrder: {},
    _hostTs: {},
    _hostSeq: 0,
    expandedBatches: {},
    thumbUrls: {},
    stagedFiles: {},
    stageSeq: 0,
    editingName: false,
    confirmUnpairId: '',
    composerError: '',
    feeds: {},
    _peerFeedSig: {},
    relays: {},
    unread: {},
    flashUntil: {},
    _flashTimers: {},
    expiresAt: null,
    sessionWarnSec: 0,
    _sessionTick: null,
    downloadedIds: (() => { try { return JSON.parse(sessionStorage.getItem('zcl_dl_ids') || '{}') || {}; } catch (_) { return {}; } })(),
    selectedFileIds: {},
    selectMode: false,
    fileFilter: '',
    searchOpen: false,
    searchQuery: '',
    drafts: {},
    pendingHostTexts: [],
    unseenScroll: {},
    sharedMediaTab: 'media',
    _plusMenuOpen: false,
  };

  function markFileDownloaded(fid){
    if (!fid) return;
    st.downloadedIds[fid] = 1;
    try { sessionStorage.setItem('zcl_dl_ids', JSON.stringify(st.downloadedIds)); } catch (_) {}
    st._hostFeedSig = '';
    const g = window.ZclGuest;
    if (g && g.getHostState && st.selected === 'host') renderHostFeed(g.getHostState());
  }

  function getActiveRelayCount(){
    return Object.values(st.relays).filter((r) => r && (r.status === 'uploading' || (r.mode === 'stream' && r.status === 'waiting'))).length;
  }

  function _feedStorageKey(){ return 'zcl_hub_feeds_' + (st.sessionId || tok() || 'default'); }
  function saveFeedsToSession(){
    try {
      const compact = {};
      Object.keys(st.feeds).forEach((pid) => {
        const list = (st.feeds[pid] || []).filter((x) => x.kind === 'text').slice(-100);
        if (list.length) compact[pid] = list;
      });
      sessionStorage.setItem(_feedStorageKey(), JSON.stringify(compact));
    } catch (_) {}
  }
  function loadFeedsFromSession(){
    try {
      const raw = sessionStorage.getItem(_feedStorageKey());
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        Object.keys(parsed).forEach((pid) => {
          if (Array.isArray(parsed[pid]) && !st.feeds[pid]) st.feeds[pid] = parsed[pid];
        });
      }
    } catch (_) {}
  }
  loadFeedsFromSession();

