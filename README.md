# WEBVERSE – Pune Emergency Help

A web app for emergencies in Pune (WebVerse26 hackathon, Track 1: Crisis Management & Public Safety).

- **Citizens** report an emergency and track it with a code like `INC-0001`.
- **The Control Room** verifies reports, sets priority and assigns the nearest suitable vehicle.
- **Responders** update their job: En route → Arrived → Completed.
- **Everyone** can find the nearest open shelter and safety tips for each disaster type.

Built with Python + Django, SQLite, Tailwind CSS (CDN) and Leaflet + OpenStreetMap. No API keys needed.

> ⚠️ All demo data is **SIMULATED**. This app does not contact real emergency services. In a real emergency, call **112**.

**Live demo:** https://webversegotham.vercel.app/ (how it's deployed: **[DEPLOY.md](DEPLOY.md)**)

For how the code works, judge Q&A and the demo script, see **[EXPLAIN.md](EXPLAIN.md)**.

---

## Setup (first time)

You need **Python 3.12 or newer** (check with `python3 --version`, or `python --version` on Windows).

```bash
# 1. Get the code
git clone https://github.com/rpeyyety-luffy/Webverse_gotham.git
cd Webverse_gotham

# 2. Create and turn on a virtual environment
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 3. Install Django and Pillow (for photo uploads), at the exact versions we tested
pip install -r requirements.txt

# 4. Create the database and load the demo data
python manage.py migrate
python manage.py seed_demo

# 5. Start the website
python manage.py runserver
```

Open **http://127.0.0.1:8000/** in your browser.

## Every time after that

```bash
source venv/bin/activate          # Windows: venv\Scripts\activate
python manage.py runserver
```

After pulling new code from GitHub, also run `python manage.py migrate` in case the database changed.

---

## Demo logins (SIMULATED)

| Role | Username | Password | Start page |
|---|---|---|---|
| Control Room | `control` | `demo1234` | `/control/` |
| Responder (crews AMB-01 and FT-02) | `responder1` | `demo1234` | `/responder/` |
| Admin (everything) | `admin` | `admin1234` (laptop only; the live site uses a secret password) | `/admin/` |

Citizens don't need to log in. Staff log in at **/login/**, or use the "Staff login" link in the menu.

## Main pages

| Page | Address |
|---|---|
| Home (report by category) | `/` |
| Report an emergency | `/report/` |
| Track a report | `/track/` |
| Shelters (map + list) | `/shelters/` |
| Safety tips | `/safety/` |
| Public alerts (area level only) | `/alerts/` |
| Control Room dashboard | `/control/` |
| Responder jobs | `/responder/` |
| Django admin | `/admin/` |

---

## Useful commands

| Command | What it does |
|---|---|
| `python manage.py seed_demo` | Deletes old demo data and loads fresh SIMULATED Pune data |
| `python manage.py test emergency` | Runs the tests for `emergency/utils.py` |
| `python manage.py runserver 8001` | Starts on another port if 8000 is busy |

**Want incident codes to start again at INC-0001?** Delete the `db.sqlite3` file, then run `python manage.py migrate` and `python manage.py seed_demo`.

## Common problems

- **`No module named django`**: the virtual environment isn't on. Run the `activate` command above.
- **`That port is already in use`**: another server is running. Press `Ctrl + C` in its terminal, or use port 8001.
- **No alert sound on the dashboard**: click the **🔇 Sound off** button once. Browsers block sound until you click.
- **"Use my location" doesn't work**: allow location access in the browser, or just tap the map to place the pin.
