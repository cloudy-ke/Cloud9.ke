# Deploying CLOUD9 KENYA for free (no credit card)

This runbook uses the no-card path you chose:

```text
customer
   │  HTTPS
   ▼
Render free web service (Gunicorn + Django, sleeps when idle)
   ├── Neon free Postgres  ── orders, accounts, products (persistent)
   ├── Cloudinary free     ── uploaded profile pictures (persistent)
   └── Green API / Brevo   ── WhatsApp alerts / password-reset email
```

It keeps the real shop features (admin, orders, logins, WhatsApp checkout) and
your custom domain `cloud9ke.qd.je`.

## What this costs / the honest limits

| Piece | Plan | Limits that matter |
|---|---|---|
| Render web service | Free, no card | Sleeps after ~15 min idle; first visit after sleep takes 30–60 s. 750 free instance hours/month. |
| Neon Postgres | Free, no card | Persistent DB. Free projects have storage/compute limits; enough for a small shop. |
| Cloudinary | Free, no card | Stores uploaded profile pictures outside Render (Render's own disk is wiped on every deploy/restart). |
| Render custom domain + TLS | Free | Supported on free web services. |
| Brevo / Green API | Free tiers | Same as before. |

**Why Cloudinary is included:** on Render free, the filesystem is temporary.
Without Cloudinary, profile pictures uploaded by customers disappear on the next
deploy or sleep/restart. Product/catalog images that are imported into the repo
or stored by URL are fine; user uploads need Cloudinary.

## What you need (all no card)

- A GitHub account (to host the code; Render deploys from GitHub).
- A Render account: https://render.com
- A Neon account: https://neon.tech
- A Cloudinary account: https://cloudinary.com
- Your domain panel for `cloud9ke.qd.je` (DigitalPlat DNS).
- Green API instance/token and Brevo SMTP key (same as before).

Do not put secrets in GitHub. Put them in Render's Environment tab.

## 1. Put the code on GitHub

From this project directory (`/root/projects/smoke-shop`):

```sh
git init
git add .
git commit -m "CLOUD9 KENYA shop"
```

Create a **private** GitHub repository, then:

```sh
git remote add origin https://github.com/YOUR_USER/cloud9-kenya.git
git branch -M main
git push -u origin main
```

The repo already ignores `.env`, `.local-credentials.txt`, `db.sqlite3`,
`media/`, `staticfiles/` and `.venv/` via `.gitignore`.

## 2. Create the Neon database (no card)

1. Sign up at https://neon.tech and create a project (pick a nearby region;
   EU works well).
2. Copy the **connection string**. It looks like:
   `postgresql://USER:PASSWORD@ep-xxxx.eu-central-1.aws.neon.tech/neondb?sslmode=require`
3. Keep it private; you'll paste it as `DATABASE_URL` in Render.

Neon keeps the data even when Render sleeps.

## 3. Create Cloudinary (no card)

1. Sign up at https://cloudinary.com.
2. On the dashboard copy the **API environment variable** / `CLOUDINARY_URL`. It
   looks like: `cloudinary://API_KEY:API_SECRET@CLOUD_NAME`
3. Keep it private; you'll paste it as `CLOUDINARY_URL` in Render.

## 4. Create the Render web service

1. Sign up at https://render.com (no card).
2. **New +** → **Blueprint** and connect the GitHub repo. Render will read
   `render.yaml`.
   - If you prefer manual setup: New + → Web Service, connect the repo,
     Runtime **Python**, Build command `./build.sh`, Start command
     `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120`,
     Health check path `/health/`.
3. Set the environment variables (Render dashboard → Environment). The ones that
   must be filled in manually:

| Variable | Value |
|---|---|
| `DATABASE_URL` | the Neon connection string |
| `CLOUDINARY_URL` | the Cloudinary URL |
| `DJANGO_SECRET_KEY` | a long random secret (Render can generate it) |
| `GREENAPI_ID_INSTANCE` | your Green API instance id |
| `GREENAPI_API_TOKEN` | your Green API token |
| `WHATSAPP_ALERT_TO` | `254143438890` (or your number) |
| `EMAIL_HOST_USER` | Brevo SMTP login |
| `EMAIL_HOST_PASSWORD` | Brevo SMTP key |
| `DEFAULT_FROM_EMAIL` | `CLOUD9 KENYA <orders@cloud9ke.qd.je>` |

These are already set by `render.yaml` but confirm them:
`DJANGO_DEBUG=0`, `DJANGO_SECURE=1`, `DJANGO_ALLOWED_HOSTS=cloud9ke.qd.je,www.cloud9ke.qd.je`,
`CSRF_TRUSTED_ORIGINS=https://cloud9ke.qd.je,https://www.cloud9ke.qd.je`,
`SITE_URL=https://cloud9ke.qd.je`, `DB_SSL_REQUIRE=1`.

4. Deploy. The build runs `./build.sh` (install, collectstatic, migrate).

## 5. Create the admin user

Render free web services do not give SSH, but you can use the **Shell** tab for
the service (or a one-off job) after the first deploy:

```sh
python manage.py createsuperuser
```

If the Shell tab is unavailable on your plan, run it once as a Render one-off
job with the same env vars and image, or temporarily add a protected setup
command — ask me and I’ll give the safest option for your Render UI.

## 6. Point the domain at Render

In Render: your service → **Settings** → **Custom Domains** → add
`cloud9ke.qd.je` and `www.cloud9ke.qd.je`. Render will show the DNS records to
add.

In DigitalPlat DNS (the domain panel for `cloud9ke.qd.je`) add the records
Render shows. Typical shape (use the exact values Render displays):

| Type | Name | Value |
|---|---|---|
| `CNAME` | `www` | `cloud9-kenya.onrender.com` (or the name Render shows) |
| `A` or `ALIAS`/`CNAME` | `@` | the value Render shows for the apex domain |

Important:
- Use the **exact** records Render shows; apex domains sometimes need an A
  record rather than CNAME depending on the provider.
- Do not add `AAAA` unless Render gives you one.
- Leave CAA empty (or allow `letsencrypt.org`).
- DNS can take a few minutes to hours. Render will issue TLS after it verifies.

Check:

```sh
curl -I https://cloud9ke.qd.je/
curl https://cloud9ke.qd.je/health/
```

## 7. WhatsApp + email

- Green API: set `GREENAPI_ID_INSTANCE`, `GREENAPI_API_TOKEN`,
  `WHATSAPP_ALERT_TO`. Then in the Render shell run:
  `python manage.py send_test_whatsapp_alert`
- Brevo: verify `cloud9ke.qd.je` and add the DKIM/SPF TXT records in DigitalPlat
  DNS, then test `/password-reset/`.

## 8. Keep it awake (optional)

Free Render services sleep after ~15 minutes idle. To reduce cold starts, use a
free uptime monitor to ping `https://cloud9ke.qd.je/health/` every 5 minutes
(UptimeRobot is free, no card). This keeps it warm most of the time but does
not turn a free service into an always-on paid one.

## 9. Backups

Neon keeps the database, but you still want your own copy. From any machine with
the `DATABASE_URL`:

```sh
pg_dump "$DATABASE_URL" -Fc -f cloud9.dump
```

Also keep a copy of your Render env vars and the Cloudinary credentials in a
password manager.

## Updating the shop

Push to `main` (or the branch Render watches). Render rebuilds and redeploys
automatically. Migrations run during build (`build.sh`).

## If something breaks

| Symptom | Likely cause |
|---|---|
| First load very slow | Free service waking from sleep (30–60 s) |
| `DisallowedHost` / 400 | domain missing from `DJANGO_ALLOWED_HOSTS` |
| CSRF 403 | domain missing from `CSRF_TRUSTED_ORIGINS` or not HTTPS |
| Static files missing | build didn't run `collectstatic` |
| Uploaded pictures disappear | `CLOUDINARY_URL` missing |
| DB errors on boot | bad `DATABASE_URL` or Neon DB paused/branch issue |
| WhatsApp alerts not sent | Green API vars missing / instance not authorized |

## Oracle VM path (later, when you have a card)

The Oracle/Let's Encrypt runbook is still in `deploy/ORACLE_DEPLOY.md`. The same
codebase supports both: Render uses `DATABASE_URL` + Cloudinary; Oracle VM uses
`POSTGRES_*` + local disk + Nginx. Nothing about the no-card setup blocks moving
to Oracle later.
