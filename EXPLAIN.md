# WEBVERSE – How It Works (Team Guide)

Read this before the demo. Each of us should be able to explain any part of the app.

---

## 1. The overall flow

WEBVERSE has **3 kinds of users**:

| Who | Login? | What they do |
|---|---|---|
| **Citizen** | No | Reports an emergency, tracks it, finds shelters and safety tips |
| **Control Room** | Yes (`control`) | Checks reports, sets priority, sends vehicles |
| **Responder** | Yes (`responder1`) | The vehicle crew: presses En route → Arrived → Completed |

**The story of one emergency:**

```
1. Citizen sends a photo/video → the AI suggests the hazard → citizen confirms or corrects it,
   sets the location and sends               → Incident saved as "Reported", gets a code (INC-0012)
2. Control Room dashboard checks every 5 s  → sees the new incident → beep + voice alert
3. Control Room clicks "Verify"              → status "Verified"
4. Control Room clicks "Assign" on the
   nearest suitable vehicle                  → status "Resource Assigned", vehicle "Assigned"
5. Responder presses "En route"              → status "En route", vehicle "En route"
6. Responder presses "Arrived"               → status "Arrived", vehicle "Busy"
7. Responder presses "Completed"             → status "Resolved", vehicle "Available" again
```

At **every step** a new row is added to the incident's **timeline**. The citizen's track page
reloads every 10 seconds, so they watch these steps appear live. The track page also shows
**the 3 nearest open shelters** and **safety tips** for that type of emergency. That is how all
3 compulsory features connect.

**The 3 compulsory features, and where they live:**

| Feature | Pages |
|---|---|
| 1. Reporting & tracking | `/` (report steps + AI photo check), `/track/`, `/control/` dashboard + incident page |
| 2. Resource allocation | Suggested resources + Assign button, `/control/resources/`, `/responder/` |
| 3. Evacuation & safety | `/shelters/`, `/safety/`, `/alerts/`, and the bottom of the track page |

**Where the code is:**

| File | What's in it |
|---|---|
| `emergency/models.py` | The database tables |
| `emergency/forms.py` | Checks what people type |
| `emergency/views.py` | One function per page/button |
| `emergency/utils.py` | All the "thinking": distances, ETA, severity, duplicates, suggestions |
| `emergency/hazard_ai.py` | The AI Hazard Analyzer: one Claude call that names the hazard in a photo |
| `emergency/templates/emergency/` | The HTML pages |
| `emergency/static/emergency/app.js` | Dashboard JavaScript (live map, beep, voice) |
| `emergency/static/emergency/report.js` | Home page JavaScript: report steps, shrinking photos, video frames, map pin |
| `emergency/management/commands/seed_demo.py` | Loads the fake Pune demo data |

---

## 2. Each model (database table)

Think of each model as **one sheet in Excel**. Each field is a **column**.

### Incident – one emergency report
- `code` – like `INC-0007`. Made automatically: after the first save the database gives an id (7), and we turn it into `INC-0007`.
- `category` – Fire, Flood, Medical… (fixed list, so no typos)
- `description`, `severity` (Low / Medium / High / Critical)
- `latitude`, `longitude` – the map pin. `location_text` – what the citizen typed, e.g. "Near Kothrud Depot".
- `people_affected` – optional (`photo` is an old field from before the AI check; new reports use `photo_preview`)
- `photo_preview` – a small copy of the citizen's photo, stored as text (`data:image/jpeg;base64,...`), because the live site can't keep files
- `ai_category`, `ai_confidence`, `ai_summary` – what the AI said about the photo (empty if there was no AI check)
- `citizen_disagreed`, `citizen_note` – the citizen pressed "No, wrong hazard", plus their one-line explanation
- `reporter_name`, `reporter_phone` – optional and **private** (only the Control Room sees them)
- `status` – Reported → Verified → Resource Assigned → En route → Arrived → Resolved (or False alarm)
- `is_verified` – has the Control Room checked it?
- `duplicate_of` – if it looks like a repeat of another report, this points to that report. We **flag**, never delete.

### Resource – one vehicle or team
- `code` (e.g. `AMB-01`), `kind` (Ambulance, Fire Truck, Rescue Team, Police, Boat Team)
- `station_name`, `latitude`, `longitude` – where it is based
- `status` – Available / Assigned / En route / Busy / Offline
- `responder` – the user account that crews it (e.g. `responder1` crews AMB-01 and FT-02)

### Assignment – "this vehicle was sent to this incident"
- `incident`, `resource`, `assigned_by` (which Control Room user)
- `status` – Assigned → En route → Arrived → Completed
- One incident can have **several** assignments (e.g. a fire truck **and** an ambulance).

### IncidentUpdate – one row of the timeline
- `incident`, `status`, `note` (e.g. "Ambulance is on the way."), `by` (who did it; empty = citizen), `created_at`

### Shelter – a safe place to go
- `name`, `address`, map position, `capacity`, `current_occupancy`, `facilities`, `contact`, `is_open`
- `suitable_for` – a comma list like `"Flood,Fire,Medical"`
- Helpers: `suitable_categories()` turns that text into a list. `occupancy_percent()` gives a number for the capacity bar.

### SafetyGuide – tips for one disaster type
- `category`, and `before`, `during`, `after` (one tip per line)
- Helper: `sections()` splits the text into lists for the page.

### EmergencyContact – a phone number
- `name`, `number`, `description` (112, 101 Fire, 108 Ambulance, 100 Police)

---

## 3. Each view (page or button)

A **view** is a Python function. Django calls it when someone opens a web address, and it
sends back a page. Buttons that **change** data only accept form submissions (`@require_POST`),
then redirect back.

### Citizen pages (no login)
| View | Address | What it does |
|---|---|---|
| `home` | `/` | The report steps (photo → type → location). On submit: copies the AI result from the session, fills description/severity if empty, saves, checks for duplicates, adds the first timeline row, goes to the success page |
| `add_ai_result` | helper | Copies the AI answer and the citizen's verdict ("agree"/"disagree") onto the new incident |
| `report` | `/report/` | Old address: redirects to `/` (keeps `?category=Fire`) |
| `analyze_api` | `/api/analyze/` | Receives up to 4 small JPEGs, asks the AI, returns the suggestion as JSON, and remembers it in the session. Max 10 per visitor per hour |
| `report_done` | `/report/<code>/done/` | Shows the incident code in big letters |
| `track` | `/track/<code>/` | Timeline, help on the way + approx ETA, 3 nearest shelters, safety tips. Never shows names or phones |
| `severity_api` | `/api/severity/` | Gives the form's JavaScript a suggested severity while the citizen types |
| `shelters` | `/shelters/` | Map + list, filters by type and "open only" |
| `safety_index` | `/safety/` | Category buttons + emergency numbers |
| `safety_detail` | `/safety/fire/` | Before / During / After tips for one type |
| `alerts` | `/alerts/` | Verified active incidents, **area only** ("Fire near Kothrud"), no descriptions or names |

### Login and roles
| View / helper | What it does |
|---|---|
| `in_group` | True if the user is in a group (admin is always allowed) |
| `group_required` | A "guard" put on top of a view: not logged in → login page; wrong role → "Not allowed" |
| `after_login` | After login, Control Room goes to `/control/`, responders go to `/responder/` |
| Login / logout | Django's ready-made views with our own template (we write no password code) |

### Control Room (login: `control`)
| View | Address | What it does |
|---|---|---|
| `control_dashboard` | `/control/` | Stat cards, live map, incident list with filters |
| `api_live` | `/api/live/` | JSON the dashboard fetches every 5 s: stats, map markers, newest incident |
| `control_incident` | `/control/incident/<code>/` | Full details incl. private reporter info, duplicates, suggested resources, timeline |
| `control_verify` | button | Marks the report Verified |
| `control_false_alarm` | button | Marks False alarm (kept, not deleted), frees any vehicles |
| `control_update` | button | Changes severity and/or status, with an optional note |
| `control_assign` | button | Sends the chosen vehicle (must still be Available, and have no other active job) |
| `control_reallocate` | button | Moves a busy vehicle from a less serious incident to this one (asks to confirm first) |
| `control_command` | `/control/command/` | S.H.I.E.L.D. Command Centre: threat level, shortages, critical incidents (filled by `app.js` from `/api/live/`) |
| `control_resources` / `control_resource_status` | `/control/resources/` | Change any vehicle's status |
| `dashboard_stats` | helper | Counts for the 4 stat cards |

### Responder (login: `responder1`)
| View | Address | What it does |
|---|---|---|
| `responder_jobs` | `/responder/` | My active jobs, each with **only the next** button |
| `responder_step` | button | Checks the step is allowed and the job is really mine, then calls `responder_update` |

---

## 4. Each utils function, with an example

All the "thinking" is in `emergency/utils.py` as plain functions, so we can test each one
(`python manage.py test emergency` runs 62 tests).

| Function | What it does | Example |
|---|---|---|
| `haversine_km(lat1, lon1, lat2, lon2)` | Straight-line distance between two map points on a round Earth | Kothrud → Shivajinagar = **4.9 km** |
| `approx_eta_minutes(distance_km)` | distance ÷ 30 km/h × 60, never less than 1 min | 4.9 km → **10 min**; 0.2 km → **1 min** |
| `auto_severity(category, description)` | Looks for keywords, most serious first | "Family **trapped** on roof" → **Critical**; Fire "small fire in dustbin" → **High** (fire is always at least High); Medical "feeling dizzy" → **Medium**; Other "tree branch on road" → **Low** |
| `find_possible_duplicates(incident)` | Same category + within 0.5 km + within 60 min of this report | Two "Medical" reports 30 m apart, 5 min apart → second one is flagged as a duplicate of the first |
| `resource_kinds_for(category)` | Which kinds of vehicle help | Flood → **Boat Team, Rescue Team**; Fire → **Fire Truck, Ambulance** |
| `suggest_resources(incident)` | Available + right kind, nearest first, with distance and ETA (top 5) | Flood at Sinhagad Road → **BOAT-01 0.5 km approx. 1 min**, RES-02 6.6 km approx. 13 min |
| `change_incident_status(incident, status, user, note)` | The one place status changes happen: saves, adds a timeline row, and moves the vehicles to match | Set to **Resolved** → its vehicles' jobs become Completed and the vehicles become **Available** |
| `assign_resource(incident, resource, user)` | Creates the Assignment, vehicle → Assigned, incident → Resource Assigned, timeline row | "AMB-01 (Ambulance) assigned." |
| `nearest_area(lat, lon)` | Closest Pune locality name, to hide the exact spot | A point near Paud Phata → **"Kothrud"** |
| `nearest_shelters(lat, lon, category)` | Open + suitable for this type, nearest first (top 3) | Fire near Paud Phata → **Kothrud School 0.5 km**, Shivajinagar Hall 4.4 km, Swargate Stadium 5.5 km |
| `responder_update(assignment, new_status, user)` | Moves **one** vehicle's job forward; the incident only moves forward, never back; **Resolved only when the last vehicle completes** | Fire truck + ambulance on one fire: ambulance completes → "1 unit(s) still on site"; truck completes → **Resolved** |

### Phase 2: resource shortage and the Command Centre
| Function | What it does | Example |
|---|---|---|
| `is_lower_priority(a, b)` | Compares severities: Low < Medium < High < Critical | ("High", "Critical") → **True**; ("Critical", "Critical") → **False** |
| `busy_resources_for(incident)` | Busy vehicles of the right kind, their current incident, distance + ETA, and whether they may be moved | AMB-03 already **Arrived** at a gas leak → "Cannot reallocate (already working on site)" |
| `reallocate_resource(resource, from, to, user)` | Moves a vehicle to a more serious incident. All steps in `transaction.atomic()`: if one fails, none happen | AMB-02 from a High road accident to a Critical medical call → old job "Reallocated", old incident "Verified – awaiting resource", a timeline row on both |
| `uncovered_incidents()` | Active incidents with no active job | The road accident after its ambulance was moved |
| `threat_level()` | NORMAL / ELEVATED / CRITICAL plus the reasons (rules below) | 2 Critical incidents active → **CRITICAL** |
| `command_centre_data()` | Everything the Command Centre shows, in one dictionary | Sent to the browser by `/api/live/` every 5 s |

**Threat rules:** CRITICAL = 2+ active Critical incidents, OR a High/Critical incident has no resource.
ELEVATED = 1 active Critical incident, OR any incident has no resource, OR fewer than 2 resources Available.
Otherwise NORMAL.

**Rule:** a vehicle can never have two active jobs. `assign_resource` and `reallocate_resource` both check
this and stop with "AMB-02 is already on INC-0009. A resource can never have two active jobs."

**Shortage demo:** `python manage.py seed_demo` (threat ELEVATED), open `/control/command/` and click
Sound on, then run `python manage.py demo_shortage` → within 5 s: CRITICAL, beep, "Threat level raised to Critical".

### The AI Hazard Analyzer (`hazard_ai.py`)

| Function | What it does | Example |
|---|---|---|
| `ai_is_enabled()` | True if `ANTHROPIC_API_KEY` is set | No key → the page says "Photo check is switched off" |
| `analyze_hazard(images)` | Sends the pictures + instructions to Claude (`claude-opus-5-5`) and asks for `{category, confidence, description}`. Returns `None` if anything fails | Photo of a burning shop → `{'category': 'Fire', 'confidence': 93, 'description': 'Flames from the upper floor of a shop.'}` |
| `check_ai_answer(data)` | Makes the answer safe: unknown category → Other, confidence kept 0–100, description cut to 200 characters | `{'category': 'Volcano', 'confidence': 250}` → `{'category': 'Other', 'confidence': 100, ...}` |

How a photo travels:
```
Phone: photo (or 4 frames from a video) shrunk to max 1024 px  ── report.js
   → POST /api/analyze/                                       ── views.analyze_api
   → one Claude call, answer forced into a fixed JSON shape    ── hazard_ai.analyze_hazard
   → answer saved in the session + shown to the citizen
   → "Yes, that's right" / "No, wrong hazard" + one-line note
   → Send report: the server copies the AI answer from the session (the browser can't fake it)
```

---

## 5. Twelve likely judge questions

1. **"Does this actually call an ambulance?"**
   No. It's a coordination tool for a control room. It never claims to contact real services, and every page has a **Call 112** button. All data is labelled SIMULATED.

2. **"How do you pick the nearest vehicle?"**
   We keep only **available** vehicles of the **right kind** for that emergency, measure the straight-line distance with the haversine formula, and sort nearest first.

3. **"How accurate is the ETA?"**
   It's **approximate**: straight-line distance at an average 30 km/h city speed. We label it "approx." everywhere. Real traffic-based ETA is future scope.

4. **"What about fake or duplicate reports?"**
   Reports of the same type within 0.5 km and 60 minutes are **flagged** as possible duplicates. The Control Room can mark false alarms. We never auto-delete anything, so nothing real is lost.

5. **"How do you protect the reporter's privacy?"**
   Name and phone are optional and only shown on the Control Room page. Public alerts show only **verified** incidents at **area level** ("Fire near Kothrud"), with no description. The alerts code copies only safe fields, so the page can't leak data by mistake.

6. **"Who can see what? How is it secured?"**
   Django login, plus groups: `control_room` and `responder`. Every staff page has a guard. A responder can only update **their own** vehicle's jobs. Buttons that change data only accept POST forms with Django's CSRF protection.

7. **"How does the dashboard update live without WebSockets?"**
   The page asks `/api/live/` every 5 seconds (polling). When the newest incident id goes up, it beeps and reads the alert aloud using the browser's built-in speech. Simple, and good enough for a control room.

8. **"How is severity decided?"**
   Keyword rules: words like "trapped" or "not breathing" mean Critical, "injured" or "smoke" mean High. The citizen sees the suggestion while typing and can change it, and the Control Room can override it.

9. **"What if two vehicles go to one incident?"**
   Each vehicle has its own Assignment. The incident is only marked Resolved when the **last** one completes, and each vehicle becomes Available again when its own job is done.

10. **"Why Django, SQLite and no React? Does it scale?"**
    It let a first-year team build all 3 features in 7 hours, with code we can explain line by line. Maps use free OpenStreetMap (no API keys). For a real city we would move to PostgreSQL/PostGIS, real GPS tracking, SMS alerts and WebSockets (our future scope).

11. **"What if the AI gets the hazard wrong?"**
    The AI only **suggests**; the label says "may be wrong". The citizen can tap **No, wrong hazard**, pick the right type and write one line about it. The Control Room sees both ("AI said Flood 82%, citizen says: burst water pipe") and still verifies every report. If the AI is down, the citizen simply picks the type: a report is never blocked.

12. **"Does the AI see videos? What about privacy and cost?"**
    The AI can't watch videos, so the phone takes **4 still frames** and only those are sent (the video never leaves the phone). Pictures are shrunk to 1024 px first, which keeps each check to about one or two US cents. We allow 10 checks per visitor per hour. The AI is told not to describe faces or number plates, and the photo is never shown on public pages.

---

## 6. Three-minute demo script

### Before the demo (5 minutes earlier)
```bash
source venv/bin/activate          # Windows: venv\Scripts\activate
python manage.py seed_demo        # fresh demo data
python manage.py runserver
```
- To get codes starting at INC-0001, first delete `db.sqlite3`, then run `python manage.py migrate` and `seed_demo`.
- **Window A (normal browser):** log in as `control` / `demo1234`, open `/control/`, click **🔇 Sound off** once so it says **Sound on**.
- **Window B (incognito/private):** open `http://127.0.0.1:8000/`. This is the citizen. A phone on the same Wi‑Fi also works.

### The script

**0:00 – 0:20 · The problem** (Window A visible)
> "In an emergency, reports are scattered and nobody knows which ambulance is closest. WEBVERSE connects citizens, the control room and responders in one place. All data here is simulated."

**0:20 – 0:50 · Citizen reports** (Window B)
- Tap **Upload photo or video** and pick a photo of a fire (keep one ready on the laptop/phone).
- The AI suggests **🔥 Fire, high confidence**. Tap **✓ Yes, that's right**.
  (Show the other path too, if there's time: **✗ No, wrong hazard** → pick the right type → write one line.)
> "The AI suggests the type from the photo, but the citizen always has the final say."
- Tap **📍 Use my location** (or tap the map). Location: *"Near Paud Phata, Kothrud"*.
  Type *"people trapped"* in "Anything else": severity becomes **Critical** by itself. **Send report**.
> "The citizen gets a code to track the report. No login needed."

**0:50 – 1:20 · Control Room alert** (Window A)
- Within 5 seconds: **beep + voice alert**, yellow banner, the stat cards change.
> "The control room hears and sees it straight away. Red means critical."
- Click the banner. Point at the **possible duplicate** box (it may link to the seeded Kothrud fire), then click **✔ Verify**.

**1:20 – 1:50 · Assign the nearest vehicle**
- Point at **Suggested resources**: right kinds, nearest first, approx. ETA.
> "It suggests the nearest available fire truck and ambulance with an approximate arrival time."
- Click **Assign** on **AMB-01** (crewed by responder1). Then assign a fire truck too.

**1:50 – 2:20 · Responder** (Window B, new tab: `/login/`)
- Log in as `responder1` / `demo1234`. **My jobs** shows the new fire job.
- Tap **🚨 Start: En route**, then **📍 Arrived on site**.
> "The crew updates progress with one big button. They can only press the next correct step."

**2:20 – 2:50 · Citizen sees everything** (Window B, the track tab)
- Timeline: Verified → Assigned → "Ambulance is on the way" → "has arrived".
- Scroll: **nearest open shelters** with capacity bars, and **Fire safety tips**.
> "This one page connects all three features: tracking, resources, and where to go and what to do."

**2:50 – 3:00 · Close**
- Open `/alerts/` briefly: area-level only, no personal details.
> "Simple, private, and every step is logged. In future: real GPS, traffic-aware ETA and SMS alerts."

### If something goes wrong
- **No sound:** click the 🔇 button once (browsers block sound until you click). Keep talking: the banner still shows.
- **Location blocked:** just tap the map to place the pin.
- **AI photo check doesn't answer / says "switched off":** say "the AI is only a helper" and tap **Choose the type yourself**. The report works the same.
- **Want to show an AI correction without a live AI call:** open `INC-0004` (the seeded Medical report in Baner) in the Control Room: it shows "AI said Road Accident, citizen says: he fainted in the heat".
- **Lost track of the data:** run `python manage.py seed_demo` and refresh.
