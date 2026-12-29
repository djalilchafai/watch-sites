// Progressive enhancement only: the native disclosure panels work without it.
// No research text is ever inserted into this script.
(() => {
  const stories = Array.from(document.querySelectorAll('details.notice'));
  const controls = document.querySelector('[data-panel-controls]');
  if (controls && stories.length) {
    controls.hidden = false;
    controls.addEventListener('click', (event) => {
      const button = event.target.closest('button[data-open]');
      if (button) stories.forEach((panel) => { panel.open = button.dataset.open === 'true'; });
    });
  }
  const revealHash = () => {
    const id = window.location.hash.slice(1);
    if (!/^item-[a-f0-9]{12}$/.test(id) && id !== 'coverage') return;
    const panel = document.getElementById(id);
    if (panel && panel.matches('details')) {
      panel.hidden = false;
      panel.open = true;
      panel.scrollIntoView({block: 'start'});
    }
  };
  window.addEventListener('hashchange', revealHash);
  document.querySelectorAll('a[href="#coverage"]').forEach((link) => {
    link.addEventListener('click', () => setTimeout(revealHash));
  });
  revealHash();
  let printState = null;
  window.addEventListener('beforeprint', () => {
    if (printState !== null) return;
    printState = Array.from(document.querySelectorAll('details')).map((panel) => [panel, panel.open]);
    printState.forEach(([panel]) => { panel.open = true; });
  });
  window.addEventListener('afterprint', () => {
    if (printState !== null) printState.forEach(([panel, open]) => { panel.open = open; });
    printState = null;
  });
})();

(() => {
  const normalize = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const allTerms = (text, terms) => terms.every(term => text.includes(term));
  const daily = document.querySelector('[data-daily-search]');
  if (daily) {
    daily.hidden = false;
    const input = daily.querySelector('input');
    const panels = Array.from(document.querySelectorAll('details.notice'));
    const values = panels.map(panel => normalize(panel.textContent));
    const filter = () => {
      const terms = normalize(input.value).trim().split(/\s+/).filter(Boolean);
      panels.forEach((panel, i) => { panel.hidden = !allTerms(values[i], terms); });
    };
    input.addEventListener('input', filter);
    // A permalink always reveals its target, even if a previous search hid it.
    const clearForHash = () => {
      if (/^#item-[a-f0-9]{12}$/.test(location.hash)) { input.value = ''; filter(); }
    };
    window.addEventListener('hashchange', clearForHash);
    filter();
  }
  const tools = document.querySelector('[data-archive-tools]');
  if (!tools) return;
  tools.hidden = false;
  document.querySelector('[data-archive-search]').hidden = false;
  const query = document.getElementById('archive-search');
  const month = document.getElementById('archive-month');
  const kind = document.getElementById('archive-kind');
  const sections = Array.from(document.querySelectorAll('.archive-month'));
  const entries = Array.from(document.querySelectorAll('.archive-edition'));
  const values = entries.map(entry => normalize(entry.dataset.search));
  const status = document.getElementById('archive-count');
  const empty = document.getElementById('archive-no-results');
  const filter = () => {
    const terms = normalize(query.value).trim().split(/\s+/).filter(Boolean);
    let count = 0;
    entries.forEach((entry, i) => {
      const group = entry.closest('.archive-month');
      entry.hidden = (month.value && group.dataset.month !== month.value)
        || (kind.value && entry.dataset.kind !== kind.value) || !allTerms(values[i], terms);
      if (!entry.hidden) count++;
    });
    sections.forEach(section => {
      section.hidden = !Array.from(section.querySelectorAll('.archive-edition')).some(entry => !entry.hidden);
    });
    status.textContent = count + ' of ' + entries.length + ' editions';
    empty.hidden = count !== 0;
  };
  query.addEventListener('input', filter);
  month.addEventListener('change', filter);
  kind.addEventListener('change', filter);
  document.getElementById('archive-reset').addEventListener('click', () => {
    query.value = ''; month.value = ''; kind.value = ''; filter(); query.focus();
  });
  const showMonth = () => {
    const match = /^#month-(\d{4}-\d{2})$/.exec(location.hash);
    if (!match || !Array.from(month.options).some(option => option.value === match[1])) return;
    query.value = ''; kind.value = ''; month.value = match[1]; filter();
    document.getElementById('month-' + match[1]).scrollIntoView({block:'start'});
  };
  // Clicking the same month twice must also clear any intervening filters.
  document.querySelectorAll('.month-jumps a').forEach(link => link.addEventListener('click', () => {
    query.value = ''; kind.value = ''; month.value = link.hash.slice(7); filter();
    document.querySelector(link.hash).scrollIntoView({block:'start'});
  }));
  window.addEventListener('hashchange', showMonth);
  filter(); showMonth();
})();
