'use strict';

const byId = id => document.getElementById(id);
const text = (id, value) => {
  const node = byId(id);
  if (node.textContent !== String(value)) node.textContent = value;
};
const metric = (value, suffix = '') => value == null ? 'N/A' : value + suffix;
const preview = byId('preview');
const stream = byId('stream');
const slider = byId('sensitivity');
let latest;
let eventId;
let sending = false;
let commandVersion = 0;
let feedbackUntil = 0;
let retryAfter = 0;
let sliderEditing = false;
let queuedSensitivity = null;

stream.addEventListener('error', () => {
  stream.removeAttribute('src');
  stream.hidden = true;
  retryAfter = Date.now() + 1800;
  byId('no-video').hidden = false;
  text('feed-status', 'Preview interrupted');
  text('feed-error', 'Trying to reconnect…');
});

function showCamera(data) {
  const live = data.camera === 'connected';
  const names = {connected: 'Live', connecting: 'Connecting', reconnecting: 'Reconnecting', error: 'Pipeline error'};
  byId('camera-pill').dataset.state = data.camera;
  text('camera-status', names[data.camera] || 'Offline');
  if (!live) {
    if (stream.hasAttribute('src')) stream.removeAttribute('src');
    stream.hidden = true;
    byId('no-video').hidden = false;
    text('feed-status',
      data.camera === 'connecting' ? 'Connecting to camera' : 'Camera feed unavailable');
    text('feed-error', data.error || '');
  } else if (Date.now() >= retryAfter) {
    if (stream.getAttribute('src') !== '/stream') stream.src = '/stream';
    stream.hidden = false;
    byId('no-video').hidden = true;
  }
}

function render(data) {
  latest = data;
  showCamera(data);
  byId('service-dot').parentElement.dataset.online = 'true';
  text('service-label', 'Local server online');
  text('count', data.count);
  byId('count-state').dataset.running = data.running;
  text('count-state', data.running ? 'Counting' : 'Paused');
  text('toggle', data.running ? 'Pause counting' : 'Start counting');
  const time = [Math.floor(data.elapsed / 3600), Math.floor(data.elapsed / 60) % 60, data.elapsed % 60];
  text('session', time.map(part => String(part).padStart(2, '0')).join(':'));
  text('backend', data.backend ? data.backend + (data.mirrored ? ' · Mirrored' : '') : 'Camera backend · N/A');
  text('landmarks', data.landmarks + ' / 21 landmarks');
  text('hand', data.camera !== 'connected' ? 'N/A' : data.hand ? 'Detected' : 'Searching');
  const poseLabels = {middle_finger: 'Middle finger blurred', rabia: 'Rabia portrait'};
  text('hand-pose', poseLabels[data.hand_pose] || (data.palm ? 'Open palm' : 'N/A'));
  text('direction', data.direction || (data.running && data.palm ? 'Still' : 'N/A'));
  text('handedness', data.handedness || 'N/A');
  text('score', data.handedness_score == null ? 'N/A' : Math.round(data.handedness_score * 100) + '%');
  text('fps', metric(data.fps));
  text('resolution', data.resolution ? data.resolution.join(' × ') : 'N/A');
  text('cpu', metric(data.cpu, '%'));
  text('ram', metric(data.ram, '%'));
  text('temperature', metric(data.temperature, ' °C'));
  if (!sliderEditing && !sending && queuedSensitivity === null) {
    slider.value = data.sensitivity;
    text('sensitivity-value', data.sensitivity);
  }
  if (eventId !== undefined && data.wave_event > eventId && data.count > 0) {
    feedbackUntil = Date.now() + 1100;
    const tally = byId('tally');
    tally.classList.remove('pulse');
    requestAnimationFrame(() => requestAnimationFrame(() => tally.classList.add('pulse')));
  }
  eventId = data.wave_event;
  const states = {ready: 'Open palm ready', outbound: 'Tracking outward motion',
    returning: 'Return to complete the wave', settling: 'Ready for the next wave'};
  const gesture = !data.running ? 'Counting paused' : data.camera !== 'connected' ? 'Waiting for the camera' :
    Date.now() < feedbackUntil ? 'Wave counted' : !data.hand ? 'Show an open palm' :
    !data.palm ? 'Open your palm to wave' : states[data.phase];
  text('gesture', gesture);
  setControls();
}

function setControls() {
  for (const id of ['toggle', 'reset']) {
    byId(id).disabled = !latest;
    byId(id).setAttribute('aria-disabled', String(!latest || sending));
  }
  slider.disabled = !latest;
}

async function poll() {
  const version = commandVersion;
  try {
    const response = await fetch('/api/status', {cache: 'no-store', signal: AbortSignal.timeout(4000)});
    if (!response.ok) throw Error('Status unavailable');
    const snapshot = await response.json();
    if (version === commandVersion && !sending) render(snapshot);
  } catch {
    if (version === commandVersion && !sending) {
      latest = null;
      showCamera({camera: 'offline', error: 'The dashboard will reconnect automatically.'});
      byId('service-dot').parentElement.dataset.online = 'false';
      text('service-label', 'Server unreachable');
      text('count-state', 'Offline');
      byId('count-state').dataset.running = 'false';
      text('gesture', 'Waiting for the local server');
      text('backend', 'Camera backend · N/A');
      text('landmarks', 'Landmarks · N/A');
      for (const id of ['fps', 'resolution', 'cpu', 'ram', 'temperature', 'hand', 'hand-pose', 'direction', 'handedness', 'score']) text(id, 'N/A');
      setControls();
    }
  } finally {
    setTimeout(poll, 250);
  }
}

async function control(action, value) {
  if (!latest) return;
  if (sending) {
    if (action === 'sensitivity') queuedSensitivity = value;
    return;
  }
  sending = true;
  commandVersion += 1;
  setControls();
  text('notice', '');
  try {
    const response = await fetch('/api/control', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action, value}), signal: AbortSignal.timeout(4000),
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Command failed');
    if (action === 'reset') feedbackUntil = 0;
    sending = false;
    render(data);
  } catch (error) {
    text('notice', 'Control could not be applied. ' + error.message);
  } finally {
    sending = false;
    setControls();
    if (queuedSensitivity !== null) {
      const next = queuedSensitivity;
      queuedSensitivity = null;
      if (next !== latest?.sensitivity) control('sensitivity', next);
    }
  }
}

byId('toggle').addEventListener('click', () => control(latest.running ? 'pause' : 'start'));
byId('reset').addEventListener('click', () => control('reset'));
slider.addEventListener('input', () => {
  sliderEditing = true;
  text('sensitivity-value', slider.value);
});
slider.addEventListener('change', () => {
  sliderEditing = false;
  control('sensitivity', Number(slider.value));
});
slider.addEventListener('blur', () => { sliderEditing = false; });

function fullscreenLabel() {
  const active = document.fullscreenElement === preview || preview.classList.contains('expanded');
  byId('fullscreen').setAttribute('aria-label', active ? 'Exit camera fullscreen' : 'Enter camera fullscreen');
}
byId('fullscreen').addEventListener('click', async () => {
  if (document.fullscreenElement === preview) {
    await document.exitFullscreen();
  } else if (preview.classList.contains('expanded')) {
    preview.classList.remove('expanded');
  } else {
    try {
      if (!preview.requestFullscreen) throw Error('Fullscreen unavailable');
      await preview.requestFullscreen();
    } catch {
      preview.classList.add('expanded');
    }
  }
  fullscreenLabel();
});
document.addEventListener('fullscreenchange', fullscreenLabel);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    preview.classList.remove('expanded');
    fullscreenLabel();
  }
});

poll();
