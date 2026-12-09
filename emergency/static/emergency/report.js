// Report flow on the home page, in steps:
//   1. photo  – take/upload a photo or video (or skip)
//   1b. analyzing – the AI looks at it (/api/analyze/)
//   2. type   – confirm the AI's suggestion, or say it's wrong and pick the right type + one-line note
//   3. details – location on the map, optional details, then "Send report"
// The Django form (ReportForm) still checks everything on the server.

const form = document.getElementById('report-form');
const aiEnabled = form.dataset.aiEnabled === '1';
const csrfToken = form.querySelector('[name=csrfmiddlewaretoken]').value;

const verdictInput = document.getElementById('id_ai_verdict');    // '', 'agree' or 'disagree'
const previewInput = document.getElementById('id_photo_preview'); // small JPEG for the Control Room
const noteInput = document.getElementById('id_citizen_note');
const categoryRadios = form.querySelectorAll('input[name=category]');

const AI_IMAGE_SIDE = 1024;     // longest side of each picture sent to the AI (keeps it fast and cheap)
const PREVIEW_SIDE = 640;       // longest side of the saved preview
const VIDEO_POINTS = [0.1, 0.4, 0.7, 0.95];  // take frames at 10%, 40%, 70% and 95% of the video

let aiCategory = null;  // the AI's suggestion, if any
let analysisId = 0;     // goes up each time, so an old (skipped) AI answer is ignored

// ---------- Showing one step at a time ----------
const STEPPER_FOR = { photo: 'photo', analyzing: 'type', type: 'type', details: 'details' };
const STEPPER_ORDER = ['photo', 'type', 'details'];

function showStep(name) {
  form.querySelectorAll('[data-step]').forEach((section) => {
    section.hidden = section.dataset.step !== name;
  });
  // Step indicator: earlier steps "done", this one "current"
  const current = STEPPER_ORDER.indexOf(STEPPER_FOR[name]);
  document.querySelectorAll('[data-stepper]').forEach((item) => {
    const index = STEPPER_ORDER.indexOf(item.dataset.stepper);
    item.dataset.state = index < current ? 'done' : index === current ? 'current' : '';
  });
  if (name === 'details') showDetails();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function chosenRadio() {
  return form.querySelector('input[name=category]:checked');
}

function chooseCategory(value) {
  categoryRadios.forEach((radio) => { radio.checked = radio.value === value; });
}

// ---------- Turning a photo or video into small JPEG pictures ----------

// Draw an image or video frame onto a canvas, shrunk so its longest side is at most maxSide
function shrink(source, width, height, maxSide) {
  const scale = Math.min(1, maxSide / Math.max(width, height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  canvas.getContext('2d').drawImage(source, 0, 0, canvas.width, canvas.height);
  return canvas;
}

// Wait for an event on an element; fail on 'error' or after a time limit
function waitFor(element, eventName, seconds = 10) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('timeout')), seconds * 1000);
    element.addEventListener(eventName, () => { clearTimeout(timer); resolve(); }, { once: true });
    element.addEventListener('error', () => { clearTimeout(timer); reject(new Error('error')); }, { once: true });
  });
}

async function photoToCanvases(file) {
  const image = new Image();
  image.src = URL.createObjectURL(file);
  await waitFor(image, 'load');
  return [shrink(image, image.naturalWidth, image.naturalHeight, AI_IMAGE_SIDE)];
}

// The AI can't watch a video, so we take 4 still frames from it (in the browser, nothing is uploaded)
async function videoToCanvases(file) {
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.preload = 'auto';
  video.src = URL.createObjectURL(file);
  await waitFor(video, 'loadeddata');

  if (!Number.isFinite(video.duration) || video.duration === 0) {
    return [shrink(video, video.videoWidth, video.videoHeight, AI_IMAGE_SIDE)];  // only the first frame
  }
  const canvases = [];
  for (const point of VIDEO_POINTS) {
    video.currentTime = video.duration * point;
    await waitFor(video, 'seeked');
    canvases.push(shrink(video, video.videoWidth, video.videoHeight, AI_IMAGE_SIDE));
  }
  return canvases;
}

function canvasToBlob(canvas) {
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.8));
}

// ---------- Step 1: a photo or video was chosen ----------
async function handleFile(file) {
  if (!file) return;
  startLocating();  // find the GPS position while the photo is being checked
  const myId = ++analysisId;
  const isVideo = file.type.startsWith('video/');
  document.getElementById('analyzing-title').textContent = isVideo ? 'Checking your video…' : 'Checking your photo…';
  document.getElementById('analyzing-thumbs').replaceChildren();
  showStep('analyzing');

  let canvases;
  try {
    canvases = isVideo ? await videoToCanvases(file) : await photoToCanvases(file);
  } catch {
    previewInput.value = '';
    showChooser({ message: "We couldn't open that file. Please choose the type yourself, or try another photo." });
    return;
  }

  // Small preview for the Control Room (stored with the report)
  const first = canvases[0];
  previewInput.value = shrink(first, first.width, first.height, PREVIEW_SIDE).toDataURL('image/jpeg', 0.7);
  showThumbnails(canvases);

  if (!aiEnabled) {
    showChooser({ message: 'Photo saved. Photo check is switched off right now, so please choose the type yourself.' });
    return;
  }

  // Send the pictures to the server, which asks the AI
  const body = new FormData();
  for (const [i, canvas] of canvases.entries()) {
    body.append('frames', await canvasToBlob(canvas), `frame${i + 1}.jpg`);
  }
  let data;
  try {
    const response = await fetch(form.dataset.analyzeUrl, {
      method: 'POST', body, headers: { 'X-CSRFToken': csrfToken },  // Django needs the CSRF token
    });
    data = await response.json();
  } catch {
    data = { ok: false, message: "We couldn't check the photo. Please choose the type yourself." };
  }
  if (myId !== analysisId) return;  // the citizen skipped or picked another photo meanwhile

  if (data.ok) {
    showAiResult(data);
  } else {
    showChooser({ message: data.message });
  }
}

function showThumbnails(canvases) {
  const holder = document.getElementById('analyzing-thumbs');
  holder.replaceChildren(...canvases.map((canvas) => {
    const img = document.createElement('img');
    img.src = canvas.toDataURL('image/jpeg', 0.5);
    img.alt = '';
    img.className = 'w-16 h-16 rounded-xl object-cover bg-slate-100';
    return img;
  }));
}

// ---------- Step 2: AI result / choose the type ----------
const aiResult = document.getElementById('ai-result');
const aiMessage = document.getElementById('ai-message');
const chooser = document.getElementById('type-chooser');
const wrongNote = document.getElementById('wrong-note');
const typeTitle = document.getElementById('type-title');

function confidenceLabel(percent) {
  if (percent >= 80) return ['High confidence', 'bg-green-100 text-green-800'];
  if (percent >= 50) return ['Medium confidence', 'bg-yellow-100 text-yellow-900'];
  return ['Low confidence', 'bg-slate-100 text-slate-700'];
}

function showAiResult(data) {
  aiCategory = data.category;
  verdictInput.value = '';
  document.getElementById('ai-thumb').src = previewInput.value;
  document.getElementById('ai-icon').textContent = data.icon;
  document.getElementById('ai-category').textContent = data.category;
  const [label, colours] = confidenceLabel(data.confidence);
  const badge = document.getElementById('ai-confidence');
  badge.textContent = `${label} · ${data.confidence}%`;
  badge.className = `inline-block mt-1 px-2 py-0.5 rounded-full text-xs font-bold ${colours}`;
  document.getElementById('ai-description').textContent = data.description;  // textContent = safe, never HTML

  document.getElementById('ai-buttons').hidden = false;
  document.getElementById('ai-rejected').hidden = true;
  aiResult.hidden = false;
  aiMessage.hidden = true;
  chooser.hidden = true;
  showStep('type');
}

// Show the list of types. message = optional yellow note (e.g. "We couldn't check the photo")
function showChooser({ message = '', wrong = false } = {}) {
  aiMessage.textContent = message;
  aiMessage.hidden = !message;
  aiResult.hidden = !wrong;  // keep the AI card visible while correcting it
  wrongNote.hidden = !wrong;
  typeTitle.textContent = wrong ? 'What is it actually?' : 'What kind of emergency is it?';
  if (!wrong) {
    aiCategory = null;
    verdictInput.value = '';
  }
  chooser.hidden = false;
  showStep('type');
}

document.getElementById('ai-agree').addEventListener('click', () => {
  verdictInput.value = 'agree';
  noteInput.value = '';
  chooseCategory(aiCategory);
  showStep('details');
});

document.getElementById('ai-disagree').addEventListener('click', () => {
  verdictInput.value = 'disagree';
  document.getElementById('ai-buttons').hidden = true;
  document.getElementById('ai-rejected').hidden = false;
  chooseCategory(null);  // make the citizen pick the right one
  showChooser({ wrong: true });
  noteInput.focus();
});

document.getElementById('type-continue').addEventListener('click', () => {
  const error = document.getElementById('type-error');
  error.hidden = chosenRadio() !== null;
  if (chosenRadio()) showStep('details');
});

// Live "23/140" counter under the one-line note
noteInput.addEventListener('input', () => {
  document.getElementById('note-count').textContent = noteInput.value.length;
});

// ---------- Step 1 buttons ----------
['take-photo', 'upload-media'].forEach((id) => {
  const input = document.getElementById(id);
  input.addEventListener('change', () => {
    handleFile(input.files[0]);
    input.value = '';  // so choosing the same file again still works
  });
});

document.getElementById('no-photo').addEventListener('click', () => {
  startLocating();
  previewInput.value = '';
  showChooser();
});

document.getElementById('back-to-photo').addEventListener('click', () => {
  analysisId++;
  showStep('photo');
});

document.getElementById('skip-analysis').addEventListener('click', () => {
  analysisId++;  // ignore the AI answer when it arrives
  showChooser();
});

// ---------- Step 3: details ----------
function showDetails() {
  const radio = chosenRadio();
  if (radio === null) { showChooser(); return; }
  document.getElementById('summary-icon').textContent = radio.dataset.icon;
  document.getElementById('summary-category').textContent = radio.value;
  const thumb = document.getElementById('summary-thumb');
  thumb.hidden = !previewInput.value;
  thumb.src = previewInput.value;
  setUpMap();
}

document.getElementById('change-type').addEventListener('click', () => {
  if (aiCategory !== null) {
    showStep('type');  // the AI card and choices are still there
  } else {
    showChooser();
  }
});

// Map with a draggable pin. It is created only when step 3 is first shown
// (Leaflet can't measure a map that is hidden).
const latInput = document.getElementById('id_latitude');
const lonInput = document.getElementById('id_longitude');
const areaInput = document.getElementById('id_location_text');
const areaHint = document.getElementById('area-hint');
const locationStatus = document.getElementById('location-status');
let map = null;
let marker = null;

// The phone's GPS position. We start looking for it early (when a photo is chosen),
// so the pin is usually ready by the time the citizen reaches step 3.
let gpsState = 'idle';   // 'idle', 'finding', 'found' or 'failed'
let gps = null;          // { lat, lon, accuracy } once found
let gpsError = '';
let pinFromUser = false; // the citizen placed the pin themselves, so GPS must not move it

function setStatus(text, kind = '') {
  locationStatus.textContent = text;
  const colours = { ok: 'text-green-700 font-semibold', error: 'text-red-700 font-semibold' };
  locationStatus.className = `text-sm ${colours[kind] || 'muted'}`;
}

function startLocating() {
  if (gpsState === 'finding') return;  // already looking
  if (!window.isSecureContext || !navigator.geolocation) {
    gpsState = 'failed';
    gpsError = 'This browser cannot share your location here. Please tap the map to place the pin.';
    showGps();
    return;
  }
  gpsState = 'finding';
  showGps();
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      gpsState = 'found';
      gps = { lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy: Math.round(pos.coords.accuracy) };
      showGps();
    },
    (error) => {
      gpsState = 'failed';
      gpsError = error.code === error.PERMISSION_DENIED
        ? 'Location is blocked. Allow location for this site in your browser settings, or tap the map.'
        : "Couldn't find you (no GPS signal). Tap the map to place the pin.";
      showGps();
    },
    // enableHighAccuracy = use real GPS on phones; give up after 15 s; a fix up to 1 min old is fine
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 }
  );
}

// Show the GPS result on the map (runs when GPS answers, and again when the map is created)
function showGps() {
  if (map === null || pinFromUser) return;  // no map yet, or the citizen already chose a spot
  if (gpsState === 'finding') {
    setStatus('📡 Finding your location…');
  } else if (gpsState === 'failed') {
    setStatus(gpsError, 'error');
  } else if (gpsState === 'found') {
    setPin(gps.lat, gps.lon);
    map.setView([gps.lat, gps.lon], 16);
    setStatus(`📍 Your location (±${gps.accuracy} m). Drag the pin if it's not exact.`, 'ok');
  }
}

function setUpMap() {
  if (map !== null) return;
  map = L.map('map').setView([18.5204, 73.8567], 12);  // centre of Pune
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);
  map.on('click', (e) => {
    pinFromUser = true;
    setPin(e.latlng.lat, e.latlng.lng);
  });
  if (latInput.value && lonInput.value) {
    // The form came back with errors: show the pin where it was, don't ask GPS again
    const lat = parseFloat(latInput.value);
    const lon = parseFloat(lonInput.value);
    pinFromUser = true;
    setPin(lat, lon);
    map.setView([lat, lon], 15);
  } else if (gpsState === 'idle') {
    startLocating();  // e.g. came from a safety page link, so no photo step
  } else {
    showGps();        // GPS may have answered while the citizen was on steps 1–2
  }
}

// Put the pin at (lat, lon) and copy the numbers into the hidden form fields
function setPin(lat, lon) {
  if (marker === null) {
    marker = L.marker([lat, lon], { draggable: true }).addTo(map);
    marker.on('dragend', () => {
      const pos = marker.getLatLng();
      pinFromUser = true;
      setPin(pos.lat, pos.lng);
    });
  } else {
    marker.setLatLng([lat, lon]);
  }
  latInput.value = lat.toFixed(6);
  lonInput.value = lon.toFixed(6);
  setStatus('Location set ✔ Drag the pin to adjust.', 'ok');
  fillAreaName(lat, lon);
}

// Fill "Area or landmark" with the street and area name (free OpenStreetMap lookup, no API key).
// Only if the box is empty or still holds our own earlier guess - never overwrite what the citizen typed.
let autoAreaText = '';
let areaLookupId = 0;  // so a slow, older answer can't overwrite a newer one

async function fillAreaName(lat, lon) {
  if (areaInput.value.trim() !== '' && areaInput.value !== autoAreaText) return;
  const myId = ++areaLookupId;
  const params = new URLSearchParams({ format: 'jsonv2', lat, lon, zoom: 17, 'accept-language': 'en' });
  try {
    const response = await fetch(`https://nominatim.openstreetmap.org/reverse?${params}`, {
      referrerPolicy: 'strict-origin-when-cross-origin',  // OpenStreetMap asks apps to say who they are
    });
    const address = (await response.json()).address || {};
    const parts = [
      address.road,
      address.neighbourhood || address.residential || address.suburb || address.quarter,
      address.city || address.town || address.village,
    ].filter(Boolean);
    const text = [...new Set(parts)].join(', ');  // Set removes repeated names
    if (!text || myId !== areaLookupId) return;
    if (areaInput.value.trim() !== '' && areaInput.value !== autoAreaText) return;  // citizen typed meanwhile
    areaInput.value = text;
    autoAreaText = text;
    areaHint.hidden = false;
  } catch {
    // Only a helper: if the lookup fails, the citizen types the area as before
  }
}

areaInput.addEventListener('input', () => { areaHint.hidden = true; });

document.getElementById('use-location').addEventListener('click', () => {
  pinFromUser = false;  // the citizen asked for GPS, so let it move the pin
  if (gpsState !== 'finding') gpsState = 'idle';
  startLocating();
});

// Suggest a severity while the citizen types (server rule: utils.auto_severity)
const descriptionInput = document.getElementById('id_description');
const severityInput = document.getElementById('id_severity');
let userChoseSeverity = severityInput.value !== '';
let typingTimer = null;

severityInput.addEventListener('change', () => { userChoseSeverity = true; });

function suggestSeverity() {
  const radio = chosenRadio();
  const text = `${descriptionInput.value} ${noteInput.value}`.trim();
  if (userChoseSeverity || !text || radio === null) return;
  const params = new URLSearchParams({ category: radio.value, description: text });
  fetch(form.dataset.severityUrl + '?' + params)
    .then((response) => response.json())
    .then((data) => { if (!userChoseSeverity) severityInput.value = data.severity; })
    .catch(() => {});  // only a suggestion: ignore errors
}

// Wait until the citizen stops typing for 0.5 s, so we don't ask on every key press
descriptionInput.addEventListener('input', () => {
  clearTimeout(typingTimer);
  typingTimer = setTimeout(suggestSeverity, 500);
});

// ---------- Sending ----------
form.addEventListener('submit', (event) => {
  if (chosenRadio() === null) {
    event.preventDefault();
    showChooser();
    document.getElementById('type-error').hidden = false;
    return;
  }
  if (!latInput.value) {
    event.preventDefault();
    locationStatus.textContent = 'Please set the location first: tap "Use my location" or tap the map.';
    locationStatus.className = 'text-sm text-red-700 font-semibold';
    document.getElementById('map').scrollIntoView({ behavior: 'smooth', block: 'center' });
    return;
  }
  // Stop double reports from a double tap
  const button = document.getElementById('send-report');
  button.disabled = true;
  button.textContent = 'Sending…';
});

// ---------- Start ----------
if (verdictInput.value === 'disagree') {
  wrongNote.hidden = false;  // form came back with errors: keep the note box
}
noteInput.dispatchEvent(new Event('input'));  // fill the counter
showStep(form.dataset.startStep);
