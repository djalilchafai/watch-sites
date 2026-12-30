(() => {
  const box = document.querySelector('.site-search');
  const fold = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  box.hidden = false;
  box.querySelector('input').addEventListener('input', event => {
    const terms = fold(event.target.value).split(/\s+/).filter(Boolean);
    for (const item of document.querySelectorAll('main article.roadmap-row, main .recent-list > li, main .archive-list > li'))
      item.hidden = !terms.every(term => fold(item.textContent).includes(term));
    for (const group of document.querySelectorAll('main details.recent-group'))
      if (terms.length) group.open = Boolean(group.querySelector('.recent-list > li:not([hidden])'));
  });
  // A click anywhere on a roadmap opens or closes it, except on a link, in the details
  // themselves, or at the end of a selection of text.
  document.addEventListener('click', event => {
    const details = event.target.closest('article.roadmap-row')?.querySelector('.rm-details');
    if (details && !event.target.closest('a, .rm-details') && !String(getSelection())) details.open = !details.open;
  });
  // Expand all, Collapse all: the cards of their section.
  document.addEventListener('click', event => {
    const button = event.target.closest('.controls button');
    if (!button) return;
    for (const card of button.closest('section').querySelectorAll('.rm-details, .recent-group'))
      card.open = button.dataset.open === 'true';
  });
  document.addEventListener('DOMContentLoaded', () => {
    for (const controls of document.querySelectorAll('.controls')) controls.hidden = false;
  });
})();
