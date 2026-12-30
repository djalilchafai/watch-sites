(() => {
  // Typing filters this page (papers, or editions in the listing, whose data-search
  // holds their titles and authors); Enter opens the listing filtered the same way;
  // ?q= in the address applies a search on arrival, and the listing passes it on.
  const box = document.querySelector('.site-search'), input = box.querySelector('input');
  const fold = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  let citedOnly = false;
  const filter = () => {
    const terms = fold(input.value).split(/\s+/).filter(Boolean);
    const query = input.value.trim() ? '?q=' + encodeURIComponent(input.value.trim()) : '';
    for (const item of document.querySelectorAll('main > article, main li')) {
      const text = fold((item.dataset.search || '') + ' ' + item.textContent);
      item.hidden = !terms.every(term => text.includes(term))
        || (citedOnly && item.matches('article') && !item.querySelector('.citation'));
      const link = item.dataset.search !== undefined && item.querySelector('a');
      if (link) link.search = query;
    }
  };
  box.hidden = false;
  input.addEventListener('input', filter);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && box.dataset.all && input.value.trim())
      location.href = box.dataset.all + '?q=' + encodeURIComponent(input.value.trim());
  });
  // "n with a citation" keeps only those papers; a second click shows them all.
  document.addEventListener('click', event => {
    const button = event.target.closest('.cited-only');
    if (!button) return;
    citedOnly = !citedOnly;
    button.setAttribute('aria-pressed', String(citedOnly));
    filter();
  });
  // A click anywhere on a paper presses its chevron, except on a link or a control, in the
  // abstract itself, or at the end of a selection of text.
  document.addEventListener('click', event => {
    const paper = event.target.closest('main > article');
    if (paper && !event.target.closest('a, button, input, .abstract') && !String(getSelection()))
      paper.querySelector('button.summary-toggle')?.click();
  });
  // Expand all / Collapse all: every abstract of the page.
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-panel-controls] button[data-open]');
    if (!button) return;
    for (const toggle of document.querySelectorAll('button.summary-toggle')) {
      const abstract = document.getElementById(toggle.getAttribute('aria-controls'));
      if (!abstract) continue;
      abstract.hidden = button.dataset.open !== 'true';
      toggle.setAttribute('aria-expanded', String(!abstract.hidden));
    }
  });
  document.addEventListener('DOMContentLoaded', () => {
    const controls = document.querySelector('[data-panel-controls]');
    if (controls) controls.hidden = false;
    for (const article of document.querySelectorAll('main > article')) {
      const title = article.querySelector('.paper-title');
      if (!article.querySelector('a[data-filename]') || !title) continue;
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.className = 'pick';
      box.setAttribute('aria-label', 'Select for download: ' + title.firstChild.textContent);
      article.prepend(box);
    }
  });
  // Download: the PDFs of the checked papers, named as by the PDF link, in
  // one ZIP file (stored, not compressed: PDFs already are), in every browser.
  const button = () => document.querySelector('[data-download]');
  const checked = () => [...document.querySelectorAll('input.pick:checked')];
  const count = () => {
    const n = checked().length;
    button().disabled = !n;
    document.querySelector('.download-count').textContent = n || '';
  };
  document.addEventListener('change', event => { if (event.target.matches('input.pick')) count(); });
  const table = Array.from({length: 256}, (_, n) => {
    for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1;
    return n >>> 0;
  });
  const crc32 = bytes => {
    let c = 0xFFFFFFFF;
    for (const b of bytes) c = table[(c ^ b) & 255] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  };
  const zip = files => {
    const now = new Date(), parts = [], central = [];
    const time = now.getHours() << 11 | now.getMinutes() << 5 | now.getSeconds() >> 1;
    const day = (now.getFullYear() - 1980) << 9 | (now.getMonth() + 1) << 5 | now.getDate();
    let offset = 0;
    for (const {name, bytes} of files) {
      const path = new TextEncoder().encode(name), crc = crc32(bytes);
      const local = new DataView(new ArrayBuffer(30)), entry = new DataView(new ArrayBuffer(46));
      local.setUint32(0, 0x04034b50, true);
      entry.setUint32(0, 0x02014b50, true);
      // Made on Unix, as a plain file: otherwise unzip takes the accents of the names for those of DOS.
      entry.setUint16(4, 3 << 8 | 20, true);
      entry.setUint32(38, 0o100644 * 65536, true);
      for (const [view, at] of [[local, 4], [entry, 6]]) {
        view.setUint16(at, 20, true);           // version needed
        view.setUint16(at + 2, 0x0800, true);   // names in UTF-8
        view.setUint16(at + 6, time, true);
        view.setUint16(at + 8, day, true);
        view.setUint32(at + 10, crc, true);
        view.setUint32(at + 14, bytes.length, true);
        view.setUint32(at + 18, bytes.length, true);
        view.setUint16(at + 22, path.length, true);
      }
      entry.setUint32(42, offset, true);
      parts.push(local, path, bytes);
      central.push(entry, path);
      offset += 30 + path.length + bytes.length;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, files.length, true);
    end.setUint16(10, files.length, true);
    end.setUint32(12, central.reduce((n, part) => n + part.byteLength, 0), true);
    end.setUint32(16, offset, true);
    return new Blob([...parts, ...central, end], {type: 'application/zip'});
  };
  document.addEventListener('click', async event => {
    if (!event.target.closest('[data-download]') || button().disabled) return;
    const status = document.querySelector('.download-status'), boxes = checked(), files = [];
    const date = document.querySelector('.edition-date')?.getAttribute('datetime') || 'papers';
    const name = 'AMW-' + date + '.zip';
    let failed = 0;
    button().disabled = true;
    for (const box of boxes) {
      const link = box.closest('article').querySelector('a[data-filename]');
      status.textContent = 'Downloading ' + (files.length + failed + 1) + ' of ' + boxes.length + '…';
      try {
        const response = await fetch(link.href, {credentials: 'omit'});
        if (!response.ok || !response.headers.get('content-type')?.startsWith('application/pdf')) throw 0;
        files.push({name: link.dataset.filename, bytes: new Uint8Array(await response.arrayBuffer())});
        box.checked = false;
      } catch {
        failed++;
      }
    }
    if (files.length) {
      const url = URL.createObjectURL(zip(files)), save = document.createElement('a');
      save.href = url;
      save.download = name;
      document.body.append(save);
      save.click();
      save.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    }
    status.textContent = (files.length ? files.length + ' in ' + name : 'Nothing saved')
      + (failed ? ', ' + failed + ' unavailable' : '') + '.';
    setTimeout(() => { status.textContent = ''; }, 10000);
    count();
  });
  const query = new URLSearchParams(location.search).get('q');
  if (query) document.addEventListener('DOMContentLoaded', () => { input.value = query; filter(); });
})();
