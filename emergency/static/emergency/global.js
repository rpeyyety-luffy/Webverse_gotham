// Command Centre: REAL critical emergencies around the world (not our simulated Pune data).
// The browser reads two free public feeds (no API key) every 10 minutes:
//   GDACS (UN/EU Global Disaster Alert System): Orange and Red alerts for floods, cyclones, droughts, volcanoes...
//   USGS (US Geological Survey): big earthquakes (magnitude 6+, or an Orange/Red impact alert)
// If a feed can't be reached, the panel says so; the rest of the Command Centre keeps working.

const DAYS_BACK = 30;
const GLOBAL_REFRESH_MS = 10 * 60 * 1000;  // 10 minutes
const EVENT_TYPES = {
  EQ: ['🌍', 'Earthquake'], TC: ['🌀', 'Tropical cyclone'], FL: ['🌊', 'Flood'], VO: ['🌋', 'Volcano'],
  DR: ['🏜️', 'Drought'], WF: ['🔥', 'Wildfire'], TS: ['🌊', 'Tsunami'],
};
const LEVEL_COLOURS = { Red: '#dc2626', Orange: '#f97316' };

const globalList = document.getElementById('global-list');
const globalStatus = document.getElementById('global-status');
const globalMap = L.map('global-map', { worldCopyJump: true }).setView([20, 10], 2);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
}).addTo(globalMap);
const globalMarkers = L.layerGroup().addTo(globalMap);

function isoDate(date) {
  return date.toISOString().slice(0, 10);  // e.g. "2026-12-09"
}

// GDACS alerts (earthquakes are left out here: USGS gives us those)
async function loadGdacs() {
  const to = new Date();
  const from = new Date(to.getTime() - DAYS_BACK * 24 * 60 * 60 * 1000);
  const url = 'https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH'
    + `?alertlevel=Orange;Red&fromDate=${isoDate(from)}&toDate=${isoDate(to)}`;
  const data = await (await fetch(url)).json();
  return (data.features || [])
    .filter((f) => f.properties.eventtype !== 'EQ')
    .map((f) => ({
      type: f.properties.eventtype,
      // GDACS names can contain empty parts ("Aruba, , Brazil"): drop them
      title: f.properties.name.split(',').map((part) => part.trim()).filter(Boolean).join(', '),
      level: f.properties.alertlevel,                      // 'Orange' or 'Red'
      date: new Date(f.properties.todate || f.properties.fromdate),
      lat: f.geometry.coordinates[1],
      lon: f.geometry.coordinates[0],
      link: f.properties.url && f.properties.url.report,
      source: 'GDACS',
    }));
}

// USGS "significant" earthquakes of the last 30 days, keeping only the dangerous ones
async function loadUsgs() {
  const url = 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_month.geojson';
  const data = await (await fetch(url)).json();
  return data.features
    .filter((f) => f.properties.mag >= 6 || ['orange', 'red'].includes(f.properties.alert))
    .map((f) => ({
      type: 'EQ',
      title: f.properties.title,                           // e.g. "M 6.4 - Fiji region"
      level: f.properties.mag >= 7 || f.properties.alert === 'red' ? 'Red' : 'Orange',
      date: new Date(f.properties.time),
      lat: f.geometry.coordinates[1],
      lon: f.geometry.coordinates[0],
      link: f.properties.url,
      source: 'USGS',
    }));
}

// Only follow links to the two official sites
function safeLink(link) {
  return /^https:\/\/(www\.gdacs\.org|earthquake\.usgs\.gov)\//.test(link || '') ? link : null;
}

function showGlobalEvents(events) {
  // Red first, then newest first
  events.sort((a, b) => (a.level === b.level ? b.date - a.date : a.level === 'Red' ? -1 : 1));
  globalMarkers.clearLayers();
  globalList.replaceChildren();
  if (events.length === 0) {
    globalList.append(makeElement('li', 'text-green-400 text-sm', 'No Orange or Red alerts worldwide in the last 30 days.'));
    return;
  }
  events.forEach((event) => {
    const [icon, typeName] = EVENT_TYPES[event.type] || ['⚠', event.type];
    const when = event.date.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
    const link = safeLink(event.link);

    // List row
    const row = makeElement('li', 'flex flex-wrap items-center gap-2 rounded-xl bg-slate-800 px-3 py-2 text-sm');
    row.append(
      makeElement('span', '', icon),
      makeElement('span', 'px-2 py-0.5 rounded-full text-xs font-black text-white', event.level.toUpperCase()),
      makeElement('span', 'font-semibold flex-1 min-w-[12rem]', event.title),
      makeElement('span', 'text-slate-400', `${typeName} · ${when} · ${event.source}`),
    );
    row.children[1].style.background = LEVEL_COLOURS[event.level];
    if (link) {
      const a = makeElement('a', 'text-cyan-400 hover:underline', 'Report ↗');
      a.href = link;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      row.append(a);
    }
    globalList.append(row);

    // Map dot with a popup (built from text nodes, never HTML)
    const popup = document.createElement('div');
    popup.append(makeElement('b', '', `${icon} ${event.title}`), document.createElement('br'),
                 `${event.level} alert · ${typeName} · ${when} · ${event.source}`);
    L.circleMarker([event.lat, event.lon], {
      radius: event.level === 'Red' ? 9 : 7, color: '#ffffff', weight: 1.5,
      fillColor: LEVEL_COLOURS[event.level], fillOpacity: 0.9,
    }).bindPopup(popup).addTo(globalMarkers);
  });
}

async function loadGlobalEvents() {
  // allSettled: if one feed fails, we still show the other one
  const [gdacs, usgs] = await Promise.allSettled([loadGdacs(), loadUsgs()]);
  const events = [gdacs, usgs].flatMap((result) => (result.status === 'fulfilled' ? result.value : []));
  const failed = [gdacs.status === 'rejected' && 'GDACS', usgs.status === 'rejected' && 'USGS'].filter(Boolean);
  if (failed.length === 2) {
    globalStatus.textContent = '⚠ Global feed unavailable right now (no connection to GDACS or USGS). Retrying in 10 min.';
    globalStatus.className = 'text-xs text-orange-400 mt-2';
    return;
  }
  showGlobalEvents(events);
  globalStatus.textContent = `REAL data from GDACS and USGS · ${events.length} alerts · updated `
    + new Date().toLocaleTimeString() + (failed.length ? ` · ⚠ ${failed[0]} unavailable` : '');
  globalStatus.className = `text-xs mt-2 ${failed.length ? 'text-orange-400' : 'text-slate-400'}`;
}

loadGlobalEvents();
setInterval(loadGlobalEvents, GLOBAL_REFRESH_MS);
