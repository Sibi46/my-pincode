(() => {
  const cluePopup = document.querySelector('[data-next-clue-popup]');
  if (cluePopup) {
    if (typeof cluePopup.showModal === 'function') cluePopup.showModal();
    else cluePopup.setAttribute('open', '');
    cluePopup.querySelector('[data-clue-popup-close]').addEventListener('click', () => {
      if (typeof cluePopup.close === 'function') cluePopup.close();
      else cluePopup.removeAttribute('open');
    });
  }

  document.querySelectorAll('.th-game-nav a').forEach(link => {
    if (link.pathname === location.pathname && !link.hash) link.setAttribute('aria-current', 'page');
  });
  const input = document.querySelector('#th-selfie-upload input[type=file]');
  const preview = document.querySelector('[data-selfie-preview]');
  const status = document.querySelector('[data-preview-status]');
  if (!input || !preview) return;
  let objectUrl = null;
  input.addEventListener('change', async () => {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    preview.hidden = true;
    status.textContent = '';
    const file = input.files[0];
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { status.textContent = 'Choose an image no larger than 8 MB.'; return; }
    objectUrl = URL.createObjectURL(file);
    const image = preview.querySelector('img');
    image.src = objectUrl;
    try { await image.decode(); preview.hidden = false; }
    catch (_) { status.textContent = 'This photo could not be previewed. Choose a JPEG, PNG or WebP image.'; }
  });
  window.addEventListener('pagehide', () => { if (objectUrl) URL.revokeObjectURL(objectUrl); });
})();
