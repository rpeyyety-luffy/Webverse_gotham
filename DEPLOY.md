# Deploying WEBVERSE on Vercel

Live site: **https://webversegotham.vercel.app/**

## How it works, in one picture

```
Your laptop ──git push──▶ GitHub ──auto──▶ Vercel builds & runs Django ──▶ webversegotham.vercel.app
                                                     │
                                                     ▼
                                        Neon PostgreSQL database (data lives here)
```

- Vercel is connected to our GitHub repo. **Every push to `main` deploys automatically.** No command-line tool is needed.
- Vercel finds `manage.py`, so it knows this is Django. It installs `requirements.txt`, collects static files (like `app.js`) and serves them from its CDN.
- **On laptops nothing changes:** SQLite, DEBUG on, photo uploads on.

## Why the live site is different from our laptops

| | Laptop | Live site (Vercel) | Why |
|---|---|---|---|
| Database | SQLite file | **Neon PostgreSQL** | Vercel's disk is read-only and temporary, so a SQLite file would lose data |
| DEBUG | On | **Off** | Debug pages would show our code and settings to anyone |
| Secret key | Dev key in `settings.py` | `DJANGO_SECRET_KEY` setting in Vercel | The real key must not be in GitHub |
| Photo upload | On | **Off** ("turned off on the online demo") | No storage for uploaded files on Vercel |
| Admin password | `admin1234` | Secret `DEMO_ADMIN_PASSWORD` | `admin1234` is public in our README |

`webverse/settings.py` picks the right column automatically: Vercel sets `VERCEL=1` on the live site.

## What we changed in the code

- `webverse/settings.py`: reads `DATABASE_URL`, `DJANGO_SECRET_KEY` and `VERCEL`; allowed hosts and CSRF for `*.vercel.app`; secure cookies; `STATIC_ROOT`; `ALLOW_PHOTO_UPLOADS`; removed the unused email setting.
- `requirements.txt`: added `psycopg[binary]` so Django can talk to PostgreSQL.
- `.python-version`: `3.12` (Vercel's default; Django 6.1 needs 3.12 or newer).
- `emergency/forms.py` + `report.html`: hide the photo field when uploads are off.
- `seed_demo.py`: the admin password comes from `DEMO_ADMIN_PASSWORD` if it is set.
- `.gitignore`: ignores `staticfiles/`, `.env*` files and `.vercel/`.

---

## One-time setup (about 10 minutes)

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
- Photo upload is off online (works locally).
- Free database tier: fine for a demo, not for a real city.
- Everything is SIMULATED; the app never contacts real emergency services.
