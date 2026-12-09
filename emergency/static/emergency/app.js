// Control Room dashboard AND Command Centre: live map, stat cards, threat level, and sound + voice alerts.
// Every 5 seconds we ask the server (/api/live/) for fresh data and redraw.
// Both pages use this file; each part only runs if its element is on the page.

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
    const card = document.getElementById('stat-' + name);  // e.g. id="stat-critical"
    if (card) card.textContent = value;  // the Command Centre has no stat cards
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
let speechTimer = null;
let alarmMessage = '';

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
  if (!audioEnabled) return;
  alarmMessage = message;
  if (sirenTimer !== null) {
    announce(alarmMessage);
    return;
  }
  playSirenBurst();
  sirenTimer = window.setInterval(playSirenBurst, 900);
  announce(alarmMessage);
  speechTimer = window.setInterval(() => announce(alarmMessage), 10000);
  silenceButton.classList.remove('hidden');
  document.title = 'ALARM — Control Room';
}

function announce(message) {
  speechSynthesis.cancel();
  alarmMessage = '';
  const speech = new SpeechSynthesisUtterance(message);
  speech.rate = 0.9;
  speechSynthesis.speak(speech);
}

function stopAlarm() {
  if (sirenTimer !== null) {
    window.clearInterval(sirenTimer);
    sirenTimer = null;
  }
  if (speechTimer !== null) {
    window.clearInterval(speechTimer);
    speechTimer = null;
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
    const people = latest.people_affected ? `${latest.people_affected} people reported affected` : 'People affected not yet known';
    banner.innerHTML = `
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p class="text-sm font-black tracking-widest">EMERGENCY ALERT — ACTION REQUIRED</p>
          <h2 class="text-3xl font-black mt-1">${escapeHtml(latest.category)}</h2>
        </div>
        <span class="rounded-full bg-white px-3 py-1 text-sm font-black text-red-800">${escapeHtml(latest.severity)}</span>
      </div>
      <dl class="mt-4 grid gap-2 text-base sm:grid-cols-2">
        <div><dt class="font-bold">Incident</dt><dd>${escapeHtml(latest.code)}</dd></div>
        <div><dt class="font-bold">Status</dt><dd>${escapeHtml(latest.status)}</dd></div>
        <div><dt class="font-bold">Location</dt><dd>${escapeHtml(latest.location)}</dd></div>
        <div><dt class="font-bold">Reported</dt><dd>${escapeHtml(latest.reported_at)}</dd></div>
        <div class="sm:col-span-2"><dt class="font-bold">Details</dt><dd>${escapeHtml(latest.description || 'No description supplied.')}</dd></div>
        <div class="sm:col-span-2"><dt class="font-bold">Impact</dt><dd>${escapeHtml(people)}</dd></div>
      </dl>
      <p class="mt-4 inline-block rounded-lg bg-red-950 px-4 py-2 font-bold">Open incident and acknowledge the alarm →</p>`;
    banner.href = latest.url;
    banner.classList.remove('hidden');
    startAlarm(`Emergency alert. A ${latest.category} incident has been reported near ${place}.`);
  }
  lastSeenId = latest.id;  // the first poll only remembers the id, it does not alert
}

// ---------- Threat level (Command Centre banner, and the strip on the dashboard) ----------
const THREAT_LEVELS = ['NORMAL', 'ELEVATED', 'CRITICAL'];  // from calm to worst
const THREAT_COLOURS = { NORMAL: ['bg-green-600'], ELEVATED: ['bg-orange-500'], CRITICAL: ['bg-red-600', 'animate-pulse'] };
const ALL_THREAT_COLOURS = ['bg-slate-700', 'bg-green-600', 'bg-orange-500', 'bg-red-600', 'animate-pulse'];
let lastThreatLevel = null;  // the level at the previous poll

function updateThreat(threat) {
  const box = document.getElementById('threat-banner') || document.getElementById('threat-strip');
  box.classList.remove(...ALL_THREAT_COLOURS);
  box.classList.add(...THREAT_COLOURS[threat.level]);
  document.getElementById('threat-level').textContent = threat.level;

  // Command Centre: every reason as a list. Dashboard strip: the first two on one line.
  const list = document.getElementById('threat-reasons');
  if (list) {
    list.replaceChildren(...(threat.reasons.length ? threat.reasons : ['All incidents covered, enough resources free'])
      .map((reason) => makeElement('li', '', '▸ ' + reason)));
  }
  const short = document.getElementById('threat-reasons-short');
  if (short) {
    const extra = threat.reasons.length > 2 ? ` (+${threat.reasons.length - 2} more)` : '';
    short.textContent = threat.reasons.slice(0, 2).join(' · ') + extra;
  }

  // The level went UP since the last poll: sound the alarm
  if (lastThreatLevel !== null && THREAT_LEVELS.indexOf(threat.level) > THREAT_LEVELS.indexOf(lastThreatLevel)) {
    if (soundOn) {
      beep();
      const name = threat.level.charAt(0) + threat.level.slice(1).toLowerCase();  // CRITICAL -> Critical
      speak(`Threat level raised to ${name}.`);
    }
  }
  lastThreatLevel = threat.level;
}

// ---------- Command Centre lists ----------
const SEVERITY_BADGES = { Critical: 'bg-red-600 text-white', High: 'bg-orange-500 text-white',
                          Medium: 'bg-yellow-300 text-yellow-950', Low: 'bg-green-600 text-white' };

// Make an element with optional classes and text. textContent = always plain text, never HTML.
function makeElement(tag, className, text = '') {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

// One incident row: "INC-0009 · Medical [Critical] · Katraj · waiting 3 min", linking to its page
function incidentRow(incident, extraText, extraClass) {
  const row = makeElement('li', '');
  const link = makeElement('a', 'flex flex-wrap items-center gap-2 rounded-xl bg-slate-800 hover:bg-slate-700 px-3 py-2 text-sm');
  link.href = incident.url;
  link.append(
    makeElement('span', 'font-black tracking-wide', incident.code),
    makeElement('span', '', incident.category),
    makeElement('span', `px-2 py-0.5 rounded-full text-xs font-bold ${SEVERITY_BADGES[incident.severity]}`, incident.severity),
    makeElement('span', 'text-slate-400', `${incident.area} · ${incident.minutes_waiting} min`),
    makeElement('span', `ml-auto font-bold ${extraClass}`, extraText),
  );
  row.append(link);
  return row;
}

function updateCommand(command) {
  if (!document.getElementById('cc-active')) return;  // not on the Command Centre page
  document.getElementById('cc-active').textContent = command.counts.active;
  document.getElementById('cc-critical').textContent = command.counts.critical;
  document.getElementById('cc-uncovered').textContent = command.counts.uncovered;

  // Resources table: "Ambulance 0 / 4 · 4 deployed · SHORTAGE"
  document.getElementById('cc-resources').replaceChildren(...command.resources.map((r) => {
    const row = makeElement('tr', 'border-t border-slate-800');
    const tag = makeElement('td', 'py-2 text-right');
    if (r.shortage) tag.append(makeElement('span', 'px-2 py-0.5 rounded bg-red-600 text-white text-xs font-black tracking-wider', 'SHORTAGE'));
    row.append(
      makeElement('td', 'py-2 pr-3 font-semibold', r.kind),
      makeElement('td', `py-2 pr-3 font-bold whitespace-nowrap ${r.shortage ? 'text-red-400' : 'text-green-400'}`, `${r.available} / ${r.total}`),
      makeElement('td', 'py-2 pr-3 text-slate-300', r.deployed),
      tag,
    );
    return row;
  }));

  // Shortage warnings: incidents with no resource
  const uncovered = document.getElementById('cc-uncovered-list');
  if (command.uncovered.length === 0) {
    uncovered.replaceChildren(makeElement('li', 'text-green-400 text-sm', '✅ Every active incident has a resource.'));
  } else {
    uncovered.replaceChildren(...command.uncovered.map((i) => incidentRow(i, 'NO RESOURCE', 'text-orange-400')));
  }

  // Critical incidents and their resources
  const critical = document.getElementById('cc-critical-list');
  if (command.critical.length === 0) {
    critical.replaceChildren(makeElement('li', 'text-green-400 text-sm', 'No critical incidents right now.'));
  } else {
    critical.replaceChildren(...command.critical.map((i) => i.resources.length
      ? incidentRow(i, i.resources.join(', '), 'text-green-400')
      : incidentRow(i, 'NO RESOURCE', 'text-red-400')));
  }
}

// ---------- Poll the server every 5 seconds ----------
function poll() {
  fetch(liveUrl)
    .then((response) => response.json())
    .then((data) => {
      updateStats(data.stats);
      checkForNewIncident(data.latest);  // first say which incident arrived...
      updateThreat(data.command.threat); // ...then whether the threat level went up
      updateCommand(data.command);
      drawMap(data);
      liveStatus.textContent = 'Live · updated ' + new Date().toLocaleTimeString();
    })
    .catch(() => { liveStatus.textContent = '⚠ Connection lost, retrying…'; });
}

poll();                       // once straight away
setInterval(poll, 5000);      // then every 5 seconds
