# Deploying WEBVERSE

There are two ways to put WEBVERSE online. **Do you need new reports to be kept?**

| | Option A: PythonAnywhere (free) | Option B: Vercel (current live site) |
|---|---|---|
| New reports and photos | ✅ **Kept for good** (SQLite file on a real disk) | ⚠️ **Temporary**: lost when Vercel restarts the app, unless you add Neon PostgreSQL |
| Address | `yourname.pythonanywhere.com` | `webversegotham.vercel.app` |
| Deploy a change | `git pull` + Reload button | Automatic on every push |
| AI photo check | ✅ Works (`api.anthropic.com` is on the free allowlist) | ✅ Works |
| Free-plan catch | Click "Run until 3 months from today" every 3 months | Data resets (see Option B) |

Photos are saved as a small preview **inside the database**, so they are kept exactly as long as the reports are.

---

# Option A – PythonAnywhere (free, data is kept)

Replace **`USERNAME`** everywhere below with your PythonAnywhere username.
Your site will be **https://USERNAME.pythonanywhere.com**.

### Step 1 – Code on GitHub
Push the latest code to GitHub (our repo `rpeyyety-luffy/Webverse_gotham` is public, so PythonAnywhere
can download it without a password).

### Step 2 – Create the account
1. Go to **pythonanywhere.com** → **Pricing & signup** → **Create a Beginner account** (free).
2. **Account** page → **System image** tab: it must offer **Python 3.12 or 3.13**
   (Django 6.1 needs 3.12+). New accounts have this already. If not, switch to the newest image there.

### Step 3 – Download the code and install (Bash console)
**Consoles** tab → **Bash**. Type these one by one:
```bash
git clone https://github.com/rpeyyety-luffy/Webverse_gotham.git
cd Webverse_gotham
mkvirtualenv --python=python3.13 webverse-venv
pip install -r requirements.txt
```
- `mkvirtualenv` makes the virtualenv and switches it on (you'll see `(webverse-venv)` in the prompt).
- Later, in a new console, switch it on again with `workon webverse-venv`.

### Step 4 – Database, demo data and static files (same console)
```bash
python manage.py migrate
DEMO_ADMIN_PASSWORD='choose-a-secret-admin-password' python manage.py seed_demo
python manage.py collectstatic --noinput
```
- `migrate` creates `db.sqlite3` (the tables). It stays on PythonAnywhere's disk, so data is kept.
- `seed_demo` loads the SIMULATED demo data. The `admin` password is the one you typed
  (never `admin1234` online, because that password is public in our README). `control` and
  `responder1` keep `demo1234`.
- `collectstatic` copies `app.js`, `report.js` and the admin's CSS into the `staticfiles/` folder.

Now make a secret key and copy it somewhere safe for Step 6:
```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

### Step 5 – Create the web app (Web tab)
1. **Web** tab → **Add a new web app** → **Next**.
2. Choose **Manual configuration** (⚠️ *not* "Django"; that option would make a new empty project) → **Python 3.13** → **Next**.
3. On the Web tab, fill in:
   - **Source code:** `/home/USERNAME/Webverse_gotham`
   - **Working directory:** `/home/USERNAME/Webverse_gotham`
   - **Virtualenv:** `/home/USERNAME/.virtualenvs/webverse-venv`

### Step 6 – The WSGI file (Web tab)
Click the **WSGI configuration file** link (`/var/www/USERNAME_pythonanywhere_com_wsgi.py`),
**delete everything in it**, paste this, put in your username and secret key, then **Save**:
```python
import os
import sys

# Where our project is
path = '/home/USERNAME/Webverse_gotham'
if path not in sys.path:
    sys.path.insert(0, path)

os.environ['DJANGO_SETTINGS_MODULE'] = 'webverse.settings'
os.environ['DJANGO_DEBUG'] = '0'                          # never show debug pages online
os.environ['DJANGO_SECRET_KEY'] = 'paste-the-key-from-step-4'
# Optional: turn on the AI photo check (remove the # at the start)
# os.environ['ANTHROPIC_API_KEY'] = 'sk-ant-...'

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```
This file lives only on PythonAnywhere (not on GitHub), so the keys stay private.
Don't paste the keys into chat or any file in the repo.

### Step 7 – Static and media files (Web tab → "Static files")
Add two rows:

| URL | Directory |
|---|---|
| `/static/` | `/home/USERNAME/Webverse_gotham/staticfiles` |
| `/media/` | `/home/USERNAME/Webverse_gotham/media` |

With DEBUG off, Django doesn't serve these files itself; PythonAnywhere does, using these rows.

### Step 8 – HTTPS and start
1. Web tab → **Security** → **Force HTTPS: Enabled**. (Login cookies are HTTPS-only when DEBUG is off,
   so logging in over plain `http://` would fail.)
2. Click the big green **Reload** button.

### Step 9 – Check it
- https://USERNAME.pythonanywhere.com/ shows the report page.
- `/shelters/` shows the map with green/grey dots and 6 shelters with addresses.
- `/login/` → `control` / `demo1234` → dashboard.
- Send a report from your phone → it appears on the dashboard within 5 seconds.
- **Reload** the web app and check the report is still there (that's the point of PythonAnywhere).

### Updating the site later
```bash
cd ~/Webverse_gotham
git pull
workon webverse-venv
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
```
Then Web tab → **Reload**. (`git pull` never touches `db.sqlite3`, so reports are kept.
Don't run `seed_demo` again unless you want to **delete all reports** and reload the demo data.)

### Free-plan limits and problems
| What you see | Cause | Fix |
|---|---|---|
| Site shows "disabled" / "expired" | Free web apps stop after 3 months | Web tab → **Run until 3 months from today** |
| "Something went wrong" page | Error in the WSGI file or a missing package | Web tab → **Error log** (bottom of the log shows the latest error) |
| Page has no styling for the admin / buttons don't work | Static mapping missing, or `collectstatic` not run | Step 4 `collectstatic` + Step 7, then Reload |
| "CSRF verification failed" / can't log in | Opened with `http://` | Step 8 Force HTTPS |
| `DisallowedHost` in the error log | Using a custom domain | Add it to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` in `settings.py` |
| AI check says "We couldn't check the photo" | No key, or a typo in it | Step 6 key, Reload; error log shows `Hazard AI: ...` |
| Changes don't show | Forgot to Reload | Web tab → **Reload** |
| Disk full | Free plan has 512 MB | `pip cache purge` in the Bash console |

Backup: **Files** tab → `Webverse_gotham/db.sqlite3` → download.

---

# Option B – Vercel (the current live site)

Live site: **https://webversegotham.vercel.app/**

## Current mode: "demo database" (no setup needed)

Right now the live site needs **no Vercel settings at all**:

- It uses a ready-made demo database, `demo_data/demo.sqlite3`, that is part of the code.
  When Vercel starts the app, it copies this file to `/tmp` (the only writable folder) and uses it.
- **Everything works**: reporting, Control Room, assigning, responders, tracking.
- **Limit:** changes are temporary. When Vercel restarts the app (after some idle time, or on a
  new deploy), the data goes back to the 8 demo incidents (INC-0001 … INC-0008). If Vercel ever runs
  two copies at once, each copy has its own data. For a hackathon demo this is fine. For data that
  must be kept, do the "Upgrade" steps below.
- **Logins:** `control` / `demo1234`, `responder1` / `demo1234`. The `admin` password on the live
  site is **random and secret**. It's in the `.env.live` file on the laptop that built the demo
  database (that file is never pushed to GitHub).
- **Secret key:** if `DJANGO_SECRET_KEY` isn't set in Vercel, the app makes a random one each time it
  starts (the key in `settings.py` is public on GitHub, so it is never used online).

**Turning on the AI photo check (one-time, 2 minutes):**
1. Get an API key at **console.anthropic.com** → API Keys → Create Key (it starts with `sk-ant-`).
   Each photo check costs roughly 1–3 US cents, so set a monthly spend limit in the Console.
2. Vercel → the **webversegotham** project → **Settings** → **Environment Variables** →
   add `ANTHROPIC_API_KEY` with the key, for **Production** (and Preview if you like).
3. **Deployments** → the latest one → **⋯** → **Redeploy** (settings only apply to new deployments).
Without the key the site still works: the photo is saved and the citizen picks the type.

**Changing the demo data:** delete `db.sqlite3` (back it up first if needed), run `migrate`, run
`DEMO_ADMIN_PASSWORD=some-secret python manage.py seed_demo`, then move `db.sqlite3` to
`demo_data/demo.sqlite3`, then commit and push.

---

## Upgrade (optional): permanent data with Neon PostgreSQL

Do the "One-time setup" steps below. As soon as `DATABASE_URL` exists in Vercel, the app uses
PostgreSQL instead of the demo database, with no code change needed.

## How deploying works, in one picture

```
Your laptop ──git push──▶ GitHub ──auto──▶ Vercel builds & runs Django ──▶ webversegotham.vercel.app
                                                     │
                                                     ▼
                       demo_data/demo.sqlite3 copied to /tmp   (or Neon PostgreSQL after the upgrade)
```

- Vercel is connected to our GitHub repo. **Every push to `main` deploys automatically.** No command-line tool is needed.
- `vercel.json` tells Vercel this is a **Django** project (`"framework": "django"`). Without it, Vercel kept the old
  "Other" (static website) setting from when this repo was a plain HTML site, and showed 404.
- Vercel finds `manage.py`, so it knows where the Django app is. It installs `requirements.txt`, collects static files (like `app.js`) and serves them from its CDN.
- **On laptops nothing changes:** SQLite and DEBUG on.

## Why the live site is different from our laptops

| | Laptop | Live site (Vercel) | Why |
|---|---|---|---|
| Database | SQLite file | Demo copy in `/tmp` now; **Neon PostgreSQL** after the upgrade | Vercel's disk is read-only and temporary |
| DEBUG | On | **Off** | Debug pages would show our code and settings to anyone |
| Secret key | Dev key in `settings.py` | `DJANGO_SECRET_KEY` in Vercel, or random at start-up | The dev key is public on GitHub |
| Photos | Small preview saved in the database | Same | Vercel can't keep uploaded files, so we store a ~50 KB copy as text |
| AI photo check | On if `ANTHROPIC_API_KEY` is set in your terminal | On if `ANTHROPIC_API_KEY` is set in Vercel | The key is a secret, so it is never in the code |
| Admin password | `admin1234` | Random secret (see `.env.live`) | `admin1234` is public in our README |

`webverse/settings.py` picks the right column automatically: Vercel sets `VERCEL=1` on the live site.

## What we changed in the code

- `webverse/settings.py`: reads `DATABASE_URL`, `DJANGO_SECRET_KEY` and `VERCEL`; allowed hosts and CSRF for `*.vercel.app`; secure cookies; `STATIC_ROOT`; removed the unused email setting.
- `requirements.txt`: added `psycopg[binary]` so Django can talk to PostgreSQL.
- `.python-version`: `3.12` (Vercel's default; Django 6.1 needs 3.12 or newer).
- Later, for the AI photo check: `anthropic` in `requirements.txt`, and photos saved as a small preview in the database (works on Vercel).
- `seed_demo.py`: the admin password comes from `DEMO_ADMIN_PASSWORD` if it is set.
- `.gitignore`: ignores `staticfiles/`, `.env*` files and `.vercel/`.

---

## One-time setup for the upgrade (about 10 minutes)

### Step 1 – Create the database (Vercel dashboard)
1. Open the **webversegotham** project on vercel.com.
2. **Storage** tab → **Create Database** → **Neon** (Serverless Postgres) → free plan.
3. Connect it to the project for **Production** and **Preview**.
   This automatically adds a `DATABASE_URL` setting to the project.

### Step 2 – Add the secret key (Vercel dashboard)
1. On your laptop, make a random key:
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(50))"
   ```
2. Vercel project → **Settings → Environment Variables** → add:
   - Name `DJANGO_SECRET_KEY`, value = the key you just made, for Production and Preview.
3. Don't paste this key into chat, GitHub or any file.

### Step 3 – Push the code
Commit and push as usual. Vercel builds and deploys in 1–2 minutes.
(Settings only reach a deployment that starts **after** they were added. If you added them later, open **Deployments → ⋯ → Redeploy**.)

### Step 4 – Create the tables and load the demo data (from your laptop)
The live database starts empty. We fill it from a laptop:

1. Copy the database address: Vercel project → **Settings → Environment Variables** → `DATABASE_URL` → reveal → copy.
2. Pick a secret admin password for the live site and share it only with the team.
3. Run (macOS / Linux):
   ```bash
   source venv/bin/activate
   pip install -r requirements.txt
   export DATABASE_URL='paste-the-address-here'
   export DEMO_ADMIN_PASSWORD='your-secret-admin-password'
   python manage.py migrate
   python manage.py seed_demo
   unset DATABASE_URL DEMO_ADMIN_PASSWORD
   ```
   Windows (PowerShell):
   ```powershell
   venv\Scripts\activate
   pip install -r requirements.txt
   $env:DATABASE_URL="paste-the-address-here"
   $env:DEMO_ADMIN_PASSWORD="your-secret-admin-password"
   python manage.py migrate
   python manage.py seed_demo
   Remove-Item Env:DATABASE_URL, Env:DEMO_ADMIN_PASSWORD
   ```
4. **Always run the `unset` / `Remove-Item` line.** While `DATABASE_URL` is set, every command in that terminal talks to the **live** database.

### Step 5 – Check it
- https://webversegotham.vercel.app/ shows the home page.
- `/alerts/` lists the simulated incidents (so the database works).
- Log in at `/login/` as `control` / `demo1234` → dashboard with map.
- Submit a report in a private window → it appears on the dashboard within 5 seconds.

---

## Everyday use

- **Deploy a change:** commit and push to `main`. That's it.
- **Database changed (new migration)?** After pushing, repeat Step 4 with only `python manage.py migrate` (skip `seed_demo`).
- **Reset the live demo data before judging:** repeat Step 4. ⚠️ `seed_demo` **deletes all live incidents** and reloads the demo set.
- **Something broke?** Vercel project → **Deployments** → click the latest → **Logs**.

## Common problems

| What you see | Likely cause | Fix |
|---|---|---|
| 404 NOT_FOUND from Vercel | Old deployment / build failed | Check the latest deployment's build log |
| "Server Error (500)" on every page | `DATABASE_URL` or `DJANGO_SECRET_KEY` missing, or tables not created | Steps 1–2, redeploy, then Step 4 |
| Error mentioning `relation "emergency_incident" does not exist` | Tables not created yet | Step 4 (`migrate`) |
| "CSRF verification failed" when logging in | Opening the site on a custom domain | Add that domain to `CSRF_TRUSTED_ORIGINS` in `settings.py` |
| First page load is slow (a few seconds) | Free database and function "wake up" after being idle | Open the site a minute before the demo |
| Demo data looks messy | Testers added reports | Reset with Step 4 |

## Limits of the online demo (say this to judges if asked)
- On the demo database (no Neon), new reports and photos disappear when Vercel restarts the app.
- Free database tier: fine for a demo, not for a real city.
- Everything is SIMULATED; the app never contacts real emergency services.
