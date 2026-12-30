// AIM, AMW and TCW: a tab left open on the latest edition reloads itself when the page has changed.
// It looks when the reader comes back to the tab, and every ten minutes while the tab is in view.
(() => {
  if (location.protocol === 'file:' || location.pathname.includes('/archives/')) return;
  const MINUTE = 60000;
  let lastLook = Date.now();

  // A search being typed or papers checked for download would be lost.
  const busy = () => [...document.querySelectorAll('input')].some(
    input => input.type === 'checkbox' ? input.checked : input.value);

  async function look() {
    if (document.hidden || busy() || Date.now() - lastLook < MINUTE) return;
    lastLook = Date.now();
    try {
      const answer = await fetch(location.pathname, {method: 'HEAD', cache: 'no-store'});
      const published = answer.ok && answer.headers.get('Last-Modified');
      if (!published || Date.parse(published) <= Date.parse(document.lastModified) || busy()) return;
      if (sessionStorage.getItem('reloaded for') === location.pathname + published) return;  // never in a loop
      sessionStorage.setItem('reloaded for', location.pathname + published);
      location.reload();
    } catch { /* no network: next time */ }
  }

  document.addEventListener('visibilitychange', look);
  setInterval(look, 10 * MINUTE);
})();
