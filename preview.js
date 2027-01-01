// AIM, AMW and TCW: the mouse resting on a closed card shows its text, or the whole
// panel of a roadmap, on a sheet over the page.
// The page does not move, and a click still opens the card.
(() => {
  const CARDS = 'details.notice, main > article, article.roadmap-row, details.recent-group';
  const TITLE = 'h3, .notice-title, .recent-group > summary';
  const TEXT = '.abstract, .story-abstract';
  const OPENED = '[aria-expanded="true"], .rm-details[open]';
  const DELAY = 400;       // milliseconds
  const LINES_SHOWN = 4;   // of each list of a category of TCW

  const sheet = document.createElement('div');
  sheet.setAttribute('aria-hidden', 'true');  // screen readers have the card itself

  // The first lines of a list, then how many are left.
  function shortened(list) {
    const copy = list.cloneNode(true);
    const rest = [...copy.children].slice(LINES_SHOWN);
    if (rest.length > 1) {
      rest.forEach(item => item.remove());
      copy.insertAdjacentHTML('beforeend',
        `<li><span></span><span class="muted">… and ${rest.length} more</span></li>`);
    }
    return copy;
  }

  // What the sheet shows of a card.
  function content(card) {
    if (card.matches('.recent-group'))
      return [...card.querySelectorAll(':scope > h3, :scope > ul')]
        .map(part => part.nodeName === 'UL' ? shortened(part) : part.cloneNode(true));
    if (card.matches('.roadmap-row'))
      return [...card.querySelectorAll('.rm-details > :not(summary)')].map(part => part.cloneNode(true));
    return [...card.querySelector(TEXT)?.cloneNode(true).childNodes ?? []];
  }

  // Under the card, or above it when there is more room; its text starts under the title.
  function place(card) {
    const box = card.getBoundingClientRect();
    const title = card.querySelector(TITLE).getBoundingClientRect();
    const bar = document.querySelector('body > header').offsetHeight;
    const roomAbove = box.top - bar;
    const roomBelow = innerHeight - box.bottom;
    sheet.style.left = box.left + 'px';
    sheet.style.width = box.width + 'px';
    sheet.style.paddingLeft = title.left - box.left + 'px';
    sheet.style.maxHeight = Math.max(roomAbove, roomBelow) - 8 + 'px';
    const height = sheet.offsetHeight;
    const below = height + 8 <= roomBelow || roomBelow >= roomAbove;
    sheet.style.top = (below ? box.bottom + 2 : box.top - 2 - height) + 'px';
  }

  function show(card) {
    if (card.open || card.querySelector(OPENED)) return;
    const nodes = content(card);
    if (!nodes.length) return;
    sheet.className = 'preview' + (card.matches('.recent-group') ? ' recent-group' : '')
      + (card.matches('.roadmap-row') ? ' rm-details' : '');
    sheet.replaceChildren(...nodes);
    document.body.append(sheet);
    place(card);
  }

  let current = null;
  let timer = 0;

  function hide() {
    clearTimeout(timer);
    sheet.remove();
  }

  function moveTo(card) {
    if (card === current) return;
    current = card;
    hide();
    if (card) timer = setTimeout(show, DELAY, card);
  }

  document.addEventListener('pointerover', event => {
    const reading = event.pointerType === 'mouse' && !event.target.closest('input');
    moveTo(reading ? event.target.closest(CARDS) : null);
  });
  document.documentElement.addEventListener('pointerleave', () => moveTo(null));
  for (const type of ['click', 'keydown', 'scroll'])
    document.addEventListener(type, hide, {capture: true, passive: true});
})();
