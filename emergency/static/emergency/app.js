// Control Room dashboard: live map, stat cards, and sound + voice alerts.
// Every 5 seconds we ask the server (/api/live/) for fresh data and redraw.

const SEVERITY_COLOURS = { Critical: '#dc2626', High: '#f97316', Medium: '#eab308', Low: '#16a34a' };
const RESOURCE_ICONS = { 'Ambulance': '🚑', 'Fire Truck': '🚒', 'Rescue Team': '🛟', 'Police': '🚓', 'Boat Team': '🚤' };

const mapDiv = document.getElementById('control-map');
const liveUrl = mapDiv.dataset.liveUrl;  // comes from data-live-url="..." in the HTML
const liveStatus = document.getElementById('live-status');
const banner = document.getElementById('new-incident-banner');
const soundButton = document.getElementById('sound-toggle');
const silenceButton = document.getElementById('silence-alarm');
soundButton.textContent = 'Enable audio alerts';

// ---------- Map ----------
const map = L.map('control-map').setView([18.5204, 73.8567], 12);  // centre of Pune
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
}).addTo(map);
const markers = L.layerGroup().addTo(map);  // all markers live here, so we can clear them in one go
let lastMapData = '';  // used to skip redrawing when nothing changed (keeps popups open)

// Citizens type the location text, so escape it before putting it inside HTML (stops script injection)
function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

// A map marker that shows an emoji instead of the default blue pin
function emojiIcon(emoji, faded) {
  return L.divIcon({
    html: `<div style="font-size:22px;${faded ? 'opacity:0.45' : ''}">${emoji}</div>`,
    className: '', iconSize: [26, 26], iconAnchor: [13, 13],
  });
}

function drawMap(data) {
  const newMapData = JSON.stringify([data.incidents, data.resources, data.shelters]);
  if (newMapData === lastMapData) return;  // nothing changed
  lastMapData = newMapData;
  markers.clearLayers();

  data.shelters.forEach((s) => {
    L.marker([s.lat, s.lon], { icon: emojiIcon('🏫', !s.is_open) })
      .bindPopup(`<b>${escapeHtml(s.name)}</b><br>${s.occupancy}/${s.capacity} people${s.is_open ? '' : '<br><b>CLOSED</b>'}`)
      .addTo(markers);
  });

  data.resources.forEach((r) => {
    L.marker([r.lat, r.lon], { icon: emojiIcon(RESOURCE_ICONS[r.kind], r.status !== 'Available') })
      .bindPopup(`<b>${r.code}</b> · ${r.kind}<br>${r.status}`)
      .addTo(markers);
  });

  // Incidents last, so they are drawn on top
  data.incidents.forEach((i) => {
    L.circleMarker([i.lat, i.lon], {
      radius: 10, color: '#ffffff', weight: 2, fillColor: SEVERITY_COLOURS[i.severity], fillOpacity: 0.9,
    })
      .bindPopup(`<a href="${i.url}"><b>${i.code}</b></a> · ${i.category}<br>${i.severity} · ${i.status}<br>${escapeHtml(i.location)}`)
      .addTo(markers);
  });
}

// ---------- Stat cards ----------
function updateStats(stats) {
  for (const [name, value] of Object.entries(stats)) {
    document.getElementById('stat-' + name).textContent = value;  // e.g. id="stat-critical"
  }
}

// ---------- Sound and voice ----------
let soundOn = false;
let audioContext = null;

soundButton.addEventListener('click', () => {
  soundOn = !soundOn;
  if (soundOn && audioContext === null) {
    audioContext = new AudioContext();  // allowed now, because the user clicked
  }
  soundButton.textContent = soundOn ? '🔊 Sound on — click to mute' : '🔇 Sound off — click to enable';
  if (soundOn) beep();  // quick test so you know it works
});

// Play a short 880 Hz tone (no sound file needed)
function beep() {
  const oscillator = audioContext.createOscillator();
  oscillator.frequency.value = 880;
  oscillator.connect(audioContext.destination);
  oscillator.start();
  oscillator.stop(audioContext.currentTime + 0.4);  // 0.4 seconds long
}

function speak(text) {
  speechSynthesis.speak(new SpeechSynthesisUtterance(text));
}

// A new report keeps sounding until staff deliberately acknowledge it.
let audioEnabled = false;
let sirenTimer = null;

soundButton.addEventListener('click', () => {
  audioEnabled = true;
  audioContext.resume();
  soundButton.textContent = 'Audio alerts enabled';
  soundButton.disabled = true;
  soundButton.classList.add('opacity-60', 'cursor-not-allowed');
});

function playSirenBurst() {
  const oscillator = audioContext.createOscillator();
  const gain = audioContext.createGain();
  const now = audioContext.currentTime;
  oscillator.type = 'sawtooth';
  oscillator.frequency.setValueAtTime(680, now);
  oscillator.frequency.linearRampToValueAtTime(1180, now + 0.35);
  oscillator.frequency.linearRampToValueAtTime(680, now + 0.7);
  gain.gain.setValueAtTime(0.0001, now);
  gain.gain.exponentialRampToValueAtTime(0.18, now + 0.03);
  gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.72);
  oscillator.connect(gain);
  gain.connect(audioContext.destination);
  oscillator.start(now);
  oscillator.stop(now + 0.75);
}

function startAlarm(message) {
  if (!audioEnabled || sirenTimer !== null) return;
  playSirenBurst();
  sirenTimer = window.setInterval(playSirenBurst, 900);
  speechSynthesis.cancel();
  const speech = new SpeechSynthesisUtterance(message);
  speech.rate = 0.9;
  speechSynthesis.speak(speech);
  silenceButton.classList.remove('hidden');
  document.title = 'ALARM — Control Room';
}

function stopAlarm() {
  if (sirenTimer !== null) {
    window.clearInterval(sirenTimer);
    sirenTimer = null;
  }
  speechSynthesis.cancel();
  silenceButton.classList.add('hidden');
  document.title = 'Control Room — WEBVERSE';
}

silenceButton.addEventListener('click', stopAlarm);

// ---------- New incident alert ----------
let lastSeenId = null;  // id of the newest incident we already know about

function checkForNewIncident(latest) {
  if (latest === null) return;
  if (lastSeenId !== null && latest.id > lastSeenId) {
    // Citizens often type "Near ..." themselves, so drop it to avoid saying "near near"
    const place = latest.location.replace(/^near\s+/i, '');
    banner.textContent = `🚨 New incident ${latest.code}: ${latest.category} near ${place} — click to view`;
    banner.href = latest.url;
    banner.classList.remove('hidden');
    startAlarm(`Emergency alert. A ${latest.category} incident has been reported near ${place}.`);
  }
  lastSeenId = latest.id;  // the first poll only remembers the id, it does not alert
}

// ---------- Poll the server every 5 seconds ----------
function poll() {
  fetch(liveUrl)
    .then((response) => response.json())
    .then((data) => {
      updateStats(data.stats);
      drawMap(data);
      checkForNewIncident(data.latest);
      liveStatus.textContent = 'Live · updated ' + new Date().toLocaleTimeString();
    })
    .catch(() => { liveStatus.textContent = '⚠ Connection lost, retrying…'; });
}

poll();                       // once straight away
setInterval(poll, 5000);      // then every 5 seconds
