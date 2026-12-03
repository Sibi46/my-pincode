(() => {
  const root = document.querySelector('[data-hunt-scanner]');
  if (!root) return;
  const video = root.querySelector('video'), canvas = root.querySelector('canvas');
  const context = canvas.getContext('2d', {willReadFrequently: true});
  const startButton = root.querySelector('[data-start-scanner]');
  const stopButton = root.querySelector('[data-stop-scanner]');
  const status = root.querySelector('[data-scanner-status]');
  let stream = null, timer = null, generation = 0, submitted = false;
  function stop() {
    generation++;
    clearTimeout(timer);
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null; video.srcObject = null; video.hidden = true;
    startButton.hidden = false; startButton.disabled = false; stopButton.hidden = true;
  }
  function found(value) {
    if (submitted) return;
    submitted = true;
    stop();
    status.textContent = 'QR found. Checking your current shop…';
    const form = document.getElementById('th-qr-form');
    form.elements.qr_value.value = value;
    form.requestSubmit();
  }
  function decode(source, width, height) {
    const scale = Math.min(1, 1000 / Math.max(width, height));
    canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale);
    context.drawImage(source, 0, 0, canvas.width, canvas.height);
    const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
    return window.jsQR(pixels.data, pixels.width, pixels.height, {inversionAttempts:'attemptBoth'});
  }
  function tick() {
    if (!stream) return;
    if (video.readyState >= 2 && video.videoWidth) {
      const result = decode(video, video.videoWidth, video.videoHeight);
      if (result) { found(result.data); return; }
    }
    timer = setTimeout(tick, 250);
  }
  startButton.addEventListener('click', async () => {
    if (!navigator.mediaDevices?.getUserMedia || !window.jsQR) {
      status.textContent = 'Camera scanning is unavailable. Use your phone camera app, choose a QR photo, or paste the printed link.';
      return;
    }
    const attempt = ++generation;
    startButton.disabled = true;
    status.textContent = 'Allow camera access to scan the QR displayed at the shop.';
    try {
      const camera = await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1280}},audio:false});
      if (generation !== attempt || document.hidden) { camera.getTracks().forEach(track => track.stop()); return; }
      stream = camera; video.srcObject = stream; video.hidden = false;
      await video.play();
      startButton.hidden = true; stopButton.hidden = false;
      status.textContent = 'Keep the shop QR inside the camera view.';
      tick();
    } catch (_) {
      stop(); status.textContent = 'The camera could not open. Check camera permissions or choose a QR photo instead.';
    } finally { startButton.disabled = false; }
  });
  stopButton.addEventListener('click', () => { stop(); status.textContent = 'Camera stopped.'; });
  root.querySelector('[data-qr-photo]').addEventListener('change', async event => {
    const file = event.target.files[0];
    if (!file) return;
    stop();
    if (file.size > 15 * 1024 * 1024) { status.textContent = 'Choose a QR photo no larger than 15 MB.'; return; }
    const url = URL.createObjectURL(file), image = new Image();
    try {
      image.src = url;
      await image.decode();
      const result = decode(image, image.naturalWidth, image.naturalHeight);
      if (result) found(result.data);
      else status.textContent = 'No readable QR was found. Try a clear, close-up photo of the full shop QR.';
    } catch (_) { status.textContent = 'This image could not be read. Choose a clear QR photo or paste the printed link.'; }
    finally { URL.revokeObjectURL(url); }
  });
  window.addEventListener('pagehide', stop);
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
})();
