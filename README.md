# CLOUD9 KENYA — WhatsApp-first smoke shop

A Nairobi-inspired Django storefront with an editorial, interactive UI. It runs locally on your phone via OpenCode Mobile. It can be deployed free (no credit card) on Render + Neon + Cloudinary, or on an Oracle Cloud Always Free VM with Nginx and Let's Encrypt.

## Features

- **Look & feel**: original Calmes-inspired palette — deep teal, warm cream, gold accents, Jost + Playfair-style typography, clean editorial cards, light/dark modes, calm marquee and hero motifs
- **Interactive**: theme toggle, sliding cart drawer, quick-add, editable bag quantities, saved-items heart, live client-side search, product photo gallery with lightbox zoom, animated description panel, quantity stepper, copy-link and product-specific WhatsApp, recently viewed tray, toast notifications, scroll reveal, bottom mobile nav, back-to-top
- **Responsive**: fluid grids and readable tables from 320 px phones through wide desktops; theme toggle and logout stay reachable on small screens
- **Trust pages**: About, Contact, Delivery & pickup, FAQ, and plain-English Terms, Privacy, Returns and 21+ policies — linked from the header and footer and readable before the age gate
- **Order tracking**: customer order detail shows a confirmed progress timeline (placed → confirmed on WhatsApp → completed), with WhatsApp follow-up
- **Order alerts**: a new order sends the shop owner a WhatsApp message automatically (with an admin-dashboard warning if alerts are not configured)
- **Security**: staff-only sign-in with login lockout, branded Django admin login, CSRF meta tokens for AJAX, safe redirects, POST-only logout, upload checks, CSP and browser security headers, role-based session lifetimes, hardened cookie/HTTPS settings, and environment-driven production flags
- **Store**: 21+ age gate, catalog imported from the public Cloud9 site — 11 products, real KES prices, descriptions, badges and photos
- **Accounts**: sign-up, login/logout, order history, editable profile (name, email, phone, address, picture), password change, password reset by email, and account deletion requests reviewed by an admin before the account is removed
- **Checkout**: order saved in Django, then sent as a prefilled WhatsApp message to `+254 143 438 890` for confirmation (no online payments)
- **Admin**: staff-only login, editorial control room with sidebar, 7-day chart, status breakdown, inline order status changes, stock +/- controls, product visibility toggles, deletion approvals, alerts, CSV export, and full Django admin
- **Nairobi touches**: `CLOUD9 KENYA` branding, official Cloud9 logo as a compact header icon, KES prices, and a WhatsApp float button

## Preview

Open <http://127.0.0.1:8000> in your phone's browser.

Confirm 21+ at the gate, then try:
1. Toggle ☀️/🌙 in the top bar.
2. Tap ⚡ on a product — it opens the bag drawer.
3. Tap ♡ to save a product, then use the `♥ Saved` chip.
4. Type in the search bar to filter live.
5. Tap a product image or "View product" to open its detail page.
6. On the detail page: tap a thumbnail, tap the hero photo to zoom, collapse/expand the description panel, use the quantity stepper, copy the link, or ask about that exact product on WhatsApp.
7. Log in, open **Profile** to edit your name, email, phone, address and picture, change your password, then check out and send the prefilled order message on WhatsApp. Open **Orders → View** to see the progress timeline. Then open `/admin-panel/` as your staff account to change the order status inline, adjust stock, toggle visibility, or export orders to CSV.
8. Read the trust pages from the header or footer: `/about/`, `/contact/`, `/delivery/`, `/faq/`, `/terms/`, `/privacy/`, `/returns/`, `/age-policy/`.

## Accounts

- Store: <http://127.0.0.1:8000/>
- Customer login: <http://127.0.0.1:8000/login/>
- Staff login: <http://127.0.0.1:8000/admin-panel/login/>
- Django admin: <http://127.0.0.1:8000/admin/>
- Staff dashboard: <http://127.0.0.1:8000/admin-panel/>

The local `admin` and `customer` passwords were rotated to new random values. They are stored in `.local-credentials.txt` in the project root (readable only by the local user). Change them again with:

```sh
.venv/bin/python manage.py changepassword admin
.venv/bin/python manage.py changepassword customer
```

Staff sign in at `/admin-panel/login/`. Non-staff accounts are rejected there, and customer sessions still use `/login/`. Both login forms lock after repeated failures. If a legitimate admin is locked out, clear the throttle from the server:

```sh
.venv/bin/python manage.py unlock_logins --username admin
.venv/bin/python manage.py unlock_logins --all
```

To add a new staff account, run `createsuperuser` or set `is_staff` on an existing user.

## WhatsApp order alerts

New orders send a WhatsApp message to the shop owner after the order is saved, using [Green API](https://green-api.com/) (a third-party WhatsApp linked-device service, not Meta’s official Cloud API).

1. Create a free Developer instance in the Green API console.
2. Link the WhatsApp number that should send the alerts by scanning the QR code.
3. Copy the instance’s `idInstance` and `apiTokenInstance`.
4. Set the environment variables:

```sh
GREENAPI_ID_INSTANCE=...
GREENAPI_API_TOKEN=...
WHATSAPP_ALERT_TO=254712345678   # owner's WhatsApp, country code, no +
SITE_URL=https://yourdomain
```

The alert is sent from the linked WhatsApp account to `WHATSAPP_ALERT_TO`. To send alerts to the same number that is linked, use that number as `WHATSAPP_ALERT_TO`.

Test it with:

```sh
.venv/bin/python manage.py send_test_whatsapp_alert
```

If the credentials are missing, checkout still works; the alert is skipped and logged, and the admin dashboard shows a warning. A failed alert never rolls back an order.

## WhatsApp number

The business number is set in `config/settings.py` as `WHATSAPP_NUMBER = '254143438890'` (`+254 143 438 890`). It is used for the floating chat button, product enquiries, and prefilled checkout messages. Change it there if the number changes.

## Run / stop locally

```sh
.venv/bin/python manage.py runserver 127.0.0.1:8000 --noreload
```

Stop it with Ctrl-C in the shell, or ask the agent. Android may stop the process to free memory; just run the command again if the link stops working.

## Deployment

There are two supported paths:

### Option A — Free, no credit card (recommended now): Render + Neon + Cloudinary

Best when you don't have a card for Oracle. The full runbook is **[deploy/RENDER_DEPLOY.md](deploy/RENDER_DEPLOY.md)**.

- **Cost**: free (no card). Render web service + Neon Postgres + Cloudinary + your free `cloud9ke.qd.je` domain.
- **Catch**: Render's free web service sleeps after ~15 min idle (first load after sleep takes 30–60 s). Render's disk is temporary, so profile-picture uploads go to Cloudinary.
- **Files**: `render.yaml`, `build.sh`, `.python-version`, `requirements.txt`, `.env.example`.

### Option B — Oracle Cloud Always Free VM (best long-term, needs card verification)

The production-grade target is an **Oracle Cloud Always Free VM** running Nginx, Gunicorn, PostgreSQL and Django, with a free **DigitalPlat** subdomain, **Let's Encrypt** for HTTPS, **Cloudflare R2** for off-box backups, and **Brevo** for password-reset email. Full runbook: **[deploy/ORACLE_DEPLOY.md](deploy/ORACLE_DEPLOY.md)**.

- **Cost**: free after signup, but Oracle requires a Visa/Mastercard for identity verification (a small temporary hold, not charged if you stay in free limits).
- **Benefit**: always on, your own Postgres, persistent disk, no sleep.
- **Files**: `deploy/nginx.conf`, `deploy/cloud9.service`, `deploy/oracle-setup.sh`, `deploy/tls-setup.sh`, `deploy/backup.sh`, `deploy/restore.sh`, `deploy/deploy.sh`, `deploy/server-update.sh`, `deploy/preflight.sh`.

The same codebase supports both. Render uses `DATABASE_URL` + `CLOUDINARY_URL`; the Oracle VM uses `POSTGRES_*` + local disk + Nginx. `manage.py check --deploy` and `.env.example` apply to both.

## Useful commands

```sh
SERVER=ubuntu@YOUR_SERVER_IP SSH_KEY=~/.ssh/cloud9 ./deploy/deploy.sh  # deploy an update
sudo /srv/cloud9/deploy/preflight.sh             # production sanity checks on the server
sudo /srv/cloud9/deploy/restore.sh --db FILE     # restore a database backup
.venv/bin/python manage.py test store           # run the test suite
.venv/bin/python manage.py unlock_logins --all  # clear login lockouts during testing
.venv/bin/python manage.py send_test_whatsapp_alert  # verify order alerts
.venv/bin/python manage.py import_cloud9        # refresh products/prices/photos from the live Cloud9 site
.venv/bin/python manage.py import_cloud9 --dry-run
.venv/bin/python manage.py import_cloud9 --keep-extra  # import without hiding other products
.venv/bin/python manage.py seed_shop            # old fallback catalog
.venv/bin/python manage.py createsuperuser      # add another admin
```

## Notes

- No online payment provider, shipping integration or automated ID check is included. Orders are confirmed on WhatsApp.
- Check local laws before selling, shipping, or listing regulated products, and have the policy pages reviewed for your jurisdiction.
- Local data lives in `db.sqlite3` at the project root. Production can use SQLite or PostgreSQL; PostgreSQL is recommended for concurrent checkout writes.
- Local development defaults to `DEBUG=1` with a development secret key. Production refuses to start without `DJANGO_SECRET_KEY`.
- For a production-like check, copy `.env.example`, fill it in, load it into the environment, then run `.venv/bin/python manage.py check --deploy`.
- Account deletion is request-based: a customer confirms their password, an admin approves or rejects the request in the control room, and only approval removes the login, profile, picture and order personal details. Pending requests can be cancelled by the customer.
- Login protection is database-backed: 5 failures for a username/IP pair or 20 for an IP lock sign-in for 15 minutes. Tune the `LOGIN_*` values in `.env.example`. Staff sessions expire after 8 hours; customer sessions after 14 days. Proxy headers are only trusted from a local/private peer, so keep Gunicorn behind the included Nginx config and never expose it directly. Nginx sits on the same host, sets `X-Real-IP` from the direct connection, and applies its own rate limits, so login throttling is per customer IP.
- The middleware adds `Content-Security-Policy`, `Permissions-Policy` and `X-Permitted-Cross-Domain-Policies` to every response, and marks `/admin/` and `/admin-panel/` as `noindex` with `Cache-Control: no-store`. Google Fonts is allowed by the CSP because `style.css` imports it; self-host the fonts if you want to remove that exception.
- UI files: `store/static/store/style.css`, `store/static/store/app.js`, and `templates/store/`.
- Imported photos live in `store/static/store/products/`; re-running `import_cloud9` refreshes them from the source site.
