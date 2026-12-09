# ⚠️ MANAGER RULES — HIGHEST PRIORITY

These rules govern how all work on this project is done. They come before every other section
of this file. If anything below conflicts with them, these rules win.

Source: https://github.com/multica-ai/andrej-karpathy-skills (MIT) — Karpathy-inspired guidelines,
plus this team's workflow rules (section 0).

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 0. Team workflow (non-negotiable)
- Explain the plan first (what, which files, why). Write code only after the user says so.
- Never commit or push to GitHub without the user's explicit instruction.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For this project, "verify" means running the page or function and checking it works;
formal tests only for `emergency/utils.py`.

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

# CLAUDE.md — ResQ (Track 1: Crisis Management & Public Safety)

## What this project is
ResQ is a web app for emergencies in Pune. Citizens report an emergency (type, description,
location, optional photo) and track it with an incident ID. The Control Room verifies the report,
sets priority, and assigns the nearest suitable resource (ambulance, fire truck, rescue team).
Citizens can then find the nearest shelter and safety steps for that disaster type.

Built for a 7-hour hackathon (WebVerse26) by a first-year student team.
**The team must be able to understand and explain every Python file.** Simple, readable code beats clever code.

## Compulsory features (from the hackathon brief) — never break these
1. **Emergency Reporting & Incident Tracking** — report form (type, description, location, optional image);
   dashboard where authorized users review reports, set priority and update status.
2. **Emergency Resource & Team Allocation** — list of resources (ambulances, fire trucks, rescue teams);
   authorized users assign resources to incidents and update availability and assignment status.
3. **Evacuation & Public Safety Information** — shelters (address, capacity, facilities, contact) on a map
   and list; disaster-specific evacuation instructions, safety guidelines and emergency contacts.

Flow that must work end to end:
Citizen reports → Control Room verifies and assigns resource → resource status changes →
citizen's tracking page updates → citizen sees nearest shelter + safety tips for that type.

## Tech stack (keep it exactly this)
- Python 3 + **Django** (backend, auth, admin)
- **SQLite** (default Django DB)
  - Exception (team decision): the live Vercel site uses hosted PostgreSQL (Neon) via `DATABASE_URL`,
    because SQLite can't keep data on Vercel. Laptops still use SQLite. See DEPLOY.md.
  - PythonAnywhere (free) is the other option: plain SQLite on a real disk, so data is kept.
    Settings come from `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `ANTHROPIC_API_KEY` in its WSGI file. See DEPLOY.md.
- Django templates + **Tailwind CSS via CDN** (no npm, no build step)
- **Leaflet.js + OpenStreetMap** via CDN for maps (no API keys)
- Small vanilla JavaScript only for: map, "use my location", polling, alarm sound, text-to-speech,
  shrinking photos / taking still frames from videos before the AI check
- Pillow for images (demo placeholder photos)
- **Anthropic Python SDK** (`anthropic`) for the AI Hazard Analyzer, model `claude-opus-5-5`
  - Exception (team decision): this is the only paid API. It needs `ANTHROPIC_API_KEY`;
    without it the app still works and citizens choose the type themselves.

Do NOT add: React, Supabase, PostGIS, Celery, Redis, Django Channels/WebSockets, Docker,
other paid APIs, Google Maps, SMS/email/push providers.

## Coding rules
- Use **function-based views** (easier to read than class-based views).
- Short functions; clear names; a one-line docstring on every view and utility function.
- Comment any line that is not obvious to a first-year student.
- All business logic (distance, duplicates, suggestions, priority) lives in `emergency/utils.py`
  as plain Python functions, so it can be explained and tested separately.
- Use Django forms for all input validation.
- Use `@login_required` and a simple group check for Control Room / Responder pages.
- Keep templates simple; extend one `base.html`.
- After finishing each phase, give a **plain-English summary** of every Python file changed:
  what it does and the 2–3 most important lines. Keep it short.

## Honesty and safety rules (important — judges will ask)
- All demo data is **SIMULATED** and labelled as such in the UI footer and seed data.
- ETA is **approximate** (straight-line distance ÷ average speed). Always label it "approx."
- The app never claims to contact real emergency services. Show a visible "Call 112" link instead.
- Never block a report because a photo or optional field is missing. If the AI fails, the citizen
  simply picks the type.
- AI results are always labelled "AI suggestion · may be wrong". The citizen can say "Wrong hazard"
  and add a one-line note; the Control Room sees both and always verifies.
- The AI result is kept on the server (session), never trusted from the browser.
- Never show reporter name/phone on public pages; only Control Room sees them.
- Public pages show only verified incidents, at area level, with no personal info.
- Suspicious/duplicate reports are **flagged**, never auto-deleted.

## Project structure
```
webverse/            # Django project (settings, urls)
emergency/           # the single main app
  models.py          # database tables
  forms.py           # report form, assign form, status form
  views.py           # page logic
  urls.py
  utils.py           # haversine, eta, duplicates, suggestions, auto-priority
  hazard_ai.py       # AI Hazard Analyzer: one Claude call that names the hazard in a photo
  admin.py
  management/commands/seed_demo.py   # loads simulated Pune demo data
  templates/emergency/...
  static/emergency/  # app.js (Control Room dashboard), report.js (home page report steps)
media/               # uploaded photos
```

## Data models
- **Incident**: `code` (e.g. INC-0001, auto), `category` (choices below), `description`, `severity`
  (Low/Medium/High/Critical), `latitude`, `longitude`, `location_text`, `people_affected` (optional),
  `photo` (optional), `reporter_name`/`reporter_phone` (optional, private), `status`, `is_verified`,
  `duplicate_of` (optional FK to Incident), `created_at`, `updated_at`,
  AI check: `ai_category`, `ai_confidence` (0–100), `ai_summary`, `citizen_disagreed`, `citizen_note`
  (one line, max 140), `photo_preview` (small JPEG as a data URL, because Vercel can't keep files).
- **Resource**: `code` (e.g. AMB-01), `kind` (Ambulance/Fire Truck/Rescue Team/Police/Boat Team),
  `station_name`, `latitude`, `longitude`, `status` (Available/Assigned/En route/Busy/Offline), `phone`.
- **Assignment**: `incident` FK, `resource` FK, `assigned_by` FK User, `status`
  (Assigned/En route/Arrived/Completed/Reallocated), `assigned_at`, `completed_at`.
  A resource can never have two active jobs (active = not Completed / Reallocated).
- **IncidentUpdate** (timeline): `incident` FK, `status`, `note`, `by` FK User (nullable), `created_at`.
- **Shelter**: `name`, `address`, `latitude`, `longitude`, `capacity`, `current_occupancy`, `facilities`,
  `contact`, `is_open`, `suitable_for` (comma list of categories).
- **SafetyGuide**: `category`, `before`, `during`, `after` (text, one tip per line).
- **EmergencyContact**: `name`, `number`, `description` (e.g. 112, 101 Fire, 108 Ambulance, 100 Police).

Categories: Fire, Flood, Earthquake, Road Accident, Building Collapse, Landslide, Medical,
Gas Leak/Industrial, Other.

Incident status flow: Reported → Verified → Resource Assigned → En route → Arrived → Resolved
(or "False alarm"). If its only team is reallocated: "Verified – awaiting resource" until a new one
is assigned. Every status change creates an IncidentUpdate row (this is the timeline).

## Roles
- **Citizen** — no login needed. Reports and tracks with incident code.
- **Control Room** — login, Django group `control_room`. Dashboard, verify, priority, assign, resources.
- **Responder** (stretch) — login, group `responder`. Sees own assignments; updates En route/Arrived/Completed.
- **Admin** — Django admin at `/admin/` (manage everything; no custom pages needed).

## Pages
Public:
- `/` Home = the report flow, in steps: (1) take/upload a photo or video, or skip;
  (2) the AI suggests the hazard → "Yes, that's right" or "No, wrong hazard" (pick the right type +
  one-line note); without a photo, pick the type; (3) "Use my location" + Leaflet map pin, optional
  details → Send. "Call 112" always at the top. `/report/` redirects here (keeps `?category=`).
- `/api/analyze/` (POST) — up to 4 JPEG frames → AI suggestion as JSON. Max 10 checks per visitor per hour.
- `/report/<code>/done/` Success — shows incident code clearly.
- `/track/` and `/track/<code>/` — status timeline, assigned resource type + approx ETA,
  nearest open shelters for that category, safety guide for that category. Auto-refresh every 10 s.
- `/shelters/` — map + list, filter by open/category, capacity bar.
- `/safety/` and `/safety/<category>/` — before/during/after tips + emergency contacts.
- `/alerts/` — verified active incidents, area level only.

Control Room (login):
- `/control/` Dashboard — stat cards (active, critical, available ambulances, available fire trucks),
  live Leaflet map (incidents coloured by severity, resources as different markers, shelters),
  incident list with filters. Polls `/api/live/` every 5 s; on a new incident plays a beep and speaks
  "Emergency alert. A <category> incident has been reported near <location>." via browser speechSynthesis
  (with a mute toggle).
- `/control/incident/<code>/` — details, photo + AI check (what the AI said, and the citizen's correction), verify / mark false alarm, set severity, update status,
  possible duplicates, **suggested resources** (available, right kind, sorted by distance, approx ETA),
  one-click assign, timeline. **Shortage**: if no right-kind resource is Available, a red box and the busy
  ones, each with its current incident; "Reallocate here" (with confirm) only if that incident is less
  severe and the team hasn't Arrived yet.
- `/control/command/` — S.H.I.E.L.D. Emergency Command Centre (dark): threat level NORMAL/ELEVATED/CRITICAL
  with reasons, counts, resources by kind with SHORTAGE tags, uncovered incidents, critical incidents, live map.
  Filled from `/api/live/` every 5 s; beep + voice when the threat level goes up. A threat strip is on `/control/`.
  Also a "Global emergencies" panel (`static/emergency/global.js`): REAL events from the free GDACS (Red/Orange/
  Green), USGS (earthquakes M5+) and NASA EONET (wildfires, storms, volcanoes, floods, landslides...; "Watch")
  public feeds (no key, read by the browser every 10 min, each shown as soon as it arrives), with filter buttons
  per disaster type. Labelled as real data and kept separate from the SIMULATED Pune demo; if the feeds are down
  it says "Global feed unavailable".
- `/control/resources/` — all resources, change status.

Responder (stretch): `/responder/` — my assignments with buttons En route / Arrived / Completed.

## utils.py functions
- `haversine_km(lat1, lon1, lat2, lon2)` — straight-line distance in km.
- `approx_eta_minutes(distance_km, speed_kmh=30)` — rounded minutes; label as approx in UI.
- `resource_kinds_for(category)` — e.g. Fire → Fire Truck (+ Ambulance); Medical → Ambulance;
  Flood → Boat Team/Rescue Team; Building Collapse/Landslide → Rescue Team (+ Ambulance).
- `suggest_resources(incident, limit=5)` — available resources of matching kinds, nearest first, with distance + ETA.
- `find_possible_duplicates(incident)` — same category, within 0.5 km, within last 60 minutes.
- `auto_severity(category, description)` — keyword rules ("trapped", "unconscious", "fire spreading" → Critical, etc.);
  Control Room can override.
- `nearest_shelters(lat, lon, category, limit=3)` — open shelters suitable for the category, nearest first.
- Phase 2: `is_lower_priority`, `active_job_of`, `busy_resources_for`, `reallocate_resource` (in
  `transaction.atomic()`), `uncovered_incidents`, `threat_level`, `resources_by_kind`, `command_centre_data`.

When an assignment is made: resource → Assigned, incident → Resource Assigned, timeline row added.
When assignment Completed: resource → Available again.

## Demo data (`python manage.py seed_demo`)
All marked SIMULATED. Pune localities (Kothrud, Shivajinagar, Swargate, Hadapsar, Baner, Bibwewadi,
Sinhagad Road, Katraj). About 12 resources across them, 6 shelters (schools/halls/stadium),
8 sample incidents in different statuses (2 with a simulated AI check: one confirmed, one corrected),
safety guides for every category, emergency contacts.
Users: `admin/admin1234` (superuser), `control/demo1234` (control_room), `responder1/demo1234` (responder).
Fresh demo = threat level ELEVATED. `python manage.py demo_shortage` (after seed_demo) puts every free
ambulance on a High/Medium incident and adds an uncovered Critical Medical incident in Katraj → CRITICAL.

## Commands
```
python -m venv venv
venv\Scripts\activate            # Windows  (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt   # Django, Pillow, psycopg, anthropic, pinned (needs Python 3.12+)
export ANTHROPIC_API_KEY=...      # optional: turns on the AI photo check (Windows: set ANTHROPIC_API_KEY=...)
python manage.py makemigrations
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

## Design
Clean light design: white cards on a light grey background, dark text, red only for danger and
"Call 112". Mobile-first, large buttons on citizen pages. Shared styles (`card`, `btn`, `btn-primary`,
`btn-danger`, `input`, `label`, ...) are defined once in `base.html`; use them instead of long class lists.
Colours: Red = Critical, Orange = High, Yellow = Medium/warning, Green = Available, Blue = info.
Every list has loading/empty states ("No active incidents").

## Out of scope (mention as "Future Scope" in the presentation only)
Real GPS vehicle tracking, traffic-based ETA, push/SMS/email notifications, PostGIS,
WebSockets, PWA, analytics exports, multi-city admin, integration with real 112 dispatch.
