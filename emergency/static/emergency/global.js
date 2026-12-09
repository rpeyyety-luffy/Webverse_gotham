// Command Centre: REAL emergencies around the world (not our simulated Pune data).
// The browser reads three free public feeds (no API key) every 10 minutes:
//   GDACS (UN/EU Global Disaster Alert System): Red, Orange and Green alerts (floods, cyclones, wildfires...)
//   USGS (US Geological Survey): earthquakes of magnitude 5+ (or with an Orange/Red impact alert)
//   NASA EONET (Earth Observatory): wildfires, storms, volcanoes, floods, landslides... seen by satellite
// If a feed can't be reached, the panel says so; the rest of the Command Centre keeps working.

const DAYS_BACK = 30;
const GLOBAL_REFRESH_MS = 10 * 60 * 1000;  // 10 minutes

// Our short type codes -> [icon, name]. GDACS uses the same codes for its types.
const EVENT_TYPES = {
  EQ: ['🌍', 'Earthquake'], WF: ['🔥', 'Wildfire'], TC: ['🌀', 'Tropical cyclone'], FL: ['🌊', 'Flood'],
  VO: ['🌋', 'Volcano'], ST: ['⛈️', 'Severe storm'], LS: ['⛰️', 'Landslide'], DR: ['🏜️', 'Drought'],
  TS: ['🌊', 'Tsunami'], HT: ['🌡️', 'Extreme heat/cold'], DH: ['🌫️', 'Dust & haze'],
};
// NASA EONET category -> our type code (categories not listed here, like sea ice, are left out)
const EONET_TYPES = {
  wildfires: 'WF', severeStorms: 'ST', volcanoes: 'VO', floods: 'FL', landslides: 'LS',
  drought: 'DR', earthquakes: 'EQ', tempExtremes: 'HT', dustHaze: 'DH',
};
// Alert levels, worst first. Watch = tracked by NASA, which gives no alert level.
const LEVELS = ['Red', 'Orange', 'Green', 'Watch'];
const LEVEL_COLOURS = { Red: '#dc2626', Orange: '#f97316', Green: '#16a34a', Watch: '#2563eb' };

const globalList = document.getElementById('global-list');
const globalStatus = document.getElementById('global-status');
const globalFilters = document.getElementById('global-filters');
const globalMap = L.map('global-map', { worldCopyJump: true }).setView([20, 10], 2);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
}).addTo(globalMap);
const globalMarkers = L.layerGroup().addTo(globalMap);

let allEvents = [];       // everything from the last load
let chosenType = 'ALL';   // the filter button that is pressed

function isoDate(date) {
  return date.toISOString().slice(0, 10);  // e.g. "2026-12-09"
}

// GDACS alerts, all levels (earthquakes are left out here: USGS gives us those)
async function loadGdacs() {
  const to = new Date();
  const from = new Date(to.getTime() - DAYS_BACK * 24 * 60 * 60 * 1000);
  const url = 'https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH'
    + `?alertlevel=Green;Orange;Red&fromDate=${isoDate(from)}&toDate=${isoDate(to)}`;
  const data = await (await fetch(url)).json();
  return (data.features || [])
    .filter((f) => f.properties.eventtype !== 'EQ')
    .map((f) => ({
      type: f.properties.eventtype,
      // GDACS names can contain empty parts ("Aruba, , Brazil"): drop them
      title: f.properties.name.split(',').map((part) => part.trim()).filter(Boolean).join(', '),
      level: f.properties.alertlevel,                      // 'Green', 'Orange' or 'Red'
      date: new Date(f.properties.todate || f.properties.fromdate),
      lat: f.geometry.coordinates[1],
      lon: f.geometry.coordinates[0],
      link: f.properties.url && f.properties.url.report,
      source: 'GDACS',
    }));
}

// USGS earthquakes: the big ones of the month + magnitude 4.5+ of the week (we keep 5+)
async function loadUsgs() {
  const base = 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/';
  const feeds = await Promise.all(['significant_month', '4.5_week'].map(
    async (name) => (await fetch(`${base}${name}.geojson`)).json()));
  const quakes = new Map();  // keyed by id, so a quake in both feeds is shown once
  feeds.flatMap((data) => data.features).forEach((f) => quakes.set(f.id, f));
  return [...quakes.values()]
    .filter((f) => f.properties.mag >= 5 || ['orange', 'red'].includes(f.properties.alert))
    .map((f) => {
      const p = f.properties;
      let level = 'Green';
      if (p.mag >= 7 || p.alert === 'red') level = 'Red';
      else if (p.mag >= 6 || p.alert === 'orange') level = 'Orange';
      return {
        type: 'EQ',
        title: p.title,                                    // e.g. "M 6.4 - Fiji region"
        level,
        date: new Date(p.time),
        lat: f.geometry.coordinates[1],
        lon: f.geometry.coordinates[0],
        link: p.url,
        source: 'USGS',
      };
    });
}

// NASA EONET: natural events still going on, seen in the last 30 days
async function loadEonet() {
  const data = await (await fetch(`https://eonet.gsfc.nasa.gov/api/v3/events?status=open&days=${DAYS_BACK}`)).json();
  return data.events
    .filter((e) => EONET_TYPES[e.categories[0].id])
    .map((e) => {
      const latest = e.geometry[e.geometry.length - 1];  // the newest position
      // A Point is [lon, lat]; a Polygon is a list of rings of points, so take its first point
      const [lon, lat] = latest.type === 'Point' ? latest.coordinates : latest.coordinates[0][0];
      let type = EONET_TYPES[e.categories[0].id];
      if (type === 'ST' && /cyclone|typhoon|hurricane/i.test(e.title)) type = 'TC';
      return { type, title: e.title, level: 'Watch', date: new Date(latest.date), lat, lon, link: null, source: 'NASA' };
    });
}

// Only follow links to the official sites
function safeLink(link) {
  return /^https:\/\/(www\.gdacs\.org|earthquake\.usgs\.gov)\//.test(link || '') ? link : null;
}

// Filter buttons: "All" and one per type that has events, each with its count
function showFilters() {
  const counts = {};
  allEvents.forEach((event) => { counts[event.type] = (counts[event.type] || 0) + 1; });
  if (chosenType !== 'ALL' && !counts[chosenType]) chosenType = 'ALL';  // that type has gone
  const buttons = [['ALL', `All ${allEvents.length}`]];
  Object.keys(EVENT_TYPES).filter((type) => counts[type]).forEach((type) => {
    const [icon, name] = EVENT_TYPES[type];
    buttons.push([type, `${icon} ${name} ${counts[type]}`]);
  });
  globalFilters.replaceChildren();
  buttons.forEach(([type, text]) => {
    const pressed = type === chosenType;
    const button = makeElement('button', `px-3 py-1 rounded-full text-xs font-semibold border ${
      pressed ? 'bg-cyan-400 text-slate-950 border-cyan-400' : 'border-slate-700 text-slate-300 hover:border-cyan-400'}`, text);
    button.type = 'button';
    button.setAttribute('aria-pressed', pressed);
    button.addEventListener('click', () => { chosenType = type; showGlobalEvents(); });
    globalFilters.append(button);
  });
}

function showGlobalEvents() {
  showFilters();
  const events = allEvents.filter((event) => chosenType === 'ALL' || event.type === chosenType);
  // Worst level first, then newest first
  events.sort((a, b) => (a.level === b.level ? b.date - a.date : LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level)));
  globalMarkers.clearLayers();
  globalList.replaceChildren();
  if (events.length === 0) {
    globalList.append(makeElement('li', 'text-green-400 text-sm', 'No alerts worldwide in the last 30 days.'));
    return;
  }
  // Draw the less serious dots first, so Red dots end up on top
  [...events].reverse().forEach((event) => {
    const [icon, typeName] = EVENT_TYPES[event.type] || ['⚠', event.type];
    const when = event.date.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
    const popup = document.createElement('div');  // built from text nodes, never HTML
    popup.append(makeElement('b', '', `${icon} ${event.title}`), document.createElement('br'),
                 `${event.level} · ${typeName} · ${when} · ${event.source}`);
    L.circleMarker([event.lat, event.lon], {
      radius: { Red: 9, Orange: 7 }[event.level] || 5, color: '#ffffff', weight: 1.5,
      fillColor: LEVEL_COLOURS[event.level], fillOpacity: 0.9,
    }).bindPopup(popup).addTo(globalMarkers);
  });
  events.forEach((event) => {
    const [icon, typeName] = EVENT_TYPES[event.type] || ['⚠', event.type];
    const when = event.date.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
    const link = safeLink(event.link);
    const row = makeElement('li', 'flex flex-wrap items-center gap-2 rounded-xl bg-slate-800 px-3 py-2 text-sm');
    const level = makeElement('span', 'px-2 py-0.5 rounded-full text-xs font-black text-white', event.level.toUpperCase());
    level.style.background = LEVEL_COLOURS[event.level];
    row.append(
      makeElement('span', '', icon),
      level,
      makeElement('span', 'font-semibold flex-1 min-w-[12rem]', event.title),
      makeElement('span', 'text-slate-400', `${typeName} · ${when} · ${event.source}`),
    );
    if (link) {
      const a = makeElement('a', 'text-cyan-400 hover:underline', 'Report ↗');
      a.href = link;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      row.append(a);
    }
    globalList.append(row);
  });
}

const FEEDS = { GDACS: loadGdacs, USGS: loadUsgs, NASA: loadEonet };
const feedEvents = {};  // feed name -> its events, or null if it failed

// Show whatever has arrived so far (feeds are slow by different amounts; NASA can take a few seconds)
function showFeeds() {
  const names = Object.keys(FEEDS);
  const failed = names.filter((name) => feedEvents[name] === null);
  const waiting = names.filter((name) => !(name in feedEvents));
  if (failed.length === names.length) {
    globalStatus.textContent = '⚠ Global feed unavailable right now (no connection to GDACS, USGS or NASA). Retrying in 10 min.';
    globalStatus.className = 'text-xs text-orange-400 mt-2';
    return;
  }
  allEvents = names.flatMap((name) => feedEvents[name] || []);
  if (allEvents.length || waiting.length === 0) showGlobalEvents();  // don't say "no alerts" while still loading
  globalStatus.textContent = `REAL data from GDACS, USGS and NASA EONET · ${allEvents.length} events · updated `
    + new Date().toLocaleTimeString()
    + (waiting.length ? ` · loading ${waiting.join(', ')}…` : '')
    + (failed.length ? ` · ⚠ ${failed.join(', ')} unavailable` : '');
  globalStatus.className = `text-xs mt-2 ${failed.length ? 'text-orange-400' : 'text-slate-400'}`;
}

function loadGlobalEvents() {
  Object.keys(feedEvents).forEach((name) => delete feedEvents[name]);  // start a fresh load
  // Each feed is shown as soon as it arrives; if one fails, the others still show
  Object.entries(FEEDS).forEach(([name, load]) => {
    load()
      .then((events) => { feedEvents[name] = events; })
      .catch(() => { feedEvents[name] = null; })
      .then(showFeeds);
  });
}

loadGlobalEvents();
setInterval(loadGlobalEvents, GLOBAL_REFRESH_MS);
