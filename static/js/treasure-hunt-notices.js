(() => {
  const popup = document.querySelector('[data-hunt-approval]');
  if (!popup) return;
  const endpoint = popup.dataset.noticeUrl;
  let notice = null, busy = false, stopped = false;
  const error = popup.querySelector('.opc-hunt-approval-error');
  async function check() {
    if (busy || stopped || document.hidden || document.querySelector('dialog[open]')) return;
    busy = true;
    try {
      const response = await fetch(endpoint, {credentials: 'same-origin', headers: {'Accept': 'application/json'}, cache: 'no-store'});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) return;
      notice = (await response.json()).notification;
      if (!notice || stopped) return;
      popup.querySelector('[data-approval-message]').textContent = notice.message;
      error.hidden = true;
      popup.hidden = false;
      if (typeof popup.showModal === 'function') popup.showModal();
      else popup.setAttribute('open', '');
    } catch (_) { /* Retry on the next check; gameplay is unaffected. */ }
    finally { busy = false; }
  }
  async function dismiss(viewQR) {
    if (!notice || busy) return;
    busy = true;
    try {
      const data = new FormData();
      data.set('notification', notice.id);
      const response = await fetch(endpoint, {method: 'POST', credentials: 'same-origin',
        headers: {'X-CSRFToken': popup.querySelector('[name=csrfmiddlewaretoken]').value}, body: data});
      if (!response.ok) throw new Error('dismiss failed');
      if (typeof popup.close === 'function') popup.close();
      else popup.removeAttribute('open');
      popup.hidden = true;
      if (viewQR) location.assign(notice.link);
      notice = null;
    } catch (_) { error.hidden = false; }
    finally { busy = false; }
  }
  popup.querySelector('[data-approval-dismiss]').addEventListener('click', () => dismiss(false));
  popup.querySelector('[data-approval-view]').addEventListener('click', () => dismiss(true));
  popup.addEventListener('cancel', event => { event.preventDefault(); dismiss(false); });
  let timer = setInterval(check, 30000);
  window.addEventListener('pagehide', () => { stopped = true; clearInterval(timer); });
  window.addEventListener('pageshow', () => { if (stopped) { stopped = false; timer = setInterval(check, 30000); check(); } });
  check();
})();
