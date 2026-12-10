# Equipment Inspection Manager

A Flask progressive web app for registering industrial equipment across client
sites, recording immutable inspections with photographic evidence, and producing
branded PDF reports and Excel registers.

The interface uses a black-and-green industrial theme, works on phones and
desktop, and can be installed to a home screen. All permissions are enforced on
the server; site scoping is applied to every query.

---

## Feature summary

- **Dashboard** — site and equipment counts, inspection status breakdown,
  overdue and due-soon assets, recent activity and recently viewed sites.
- **Sites** — client workspaces with contacts, notes, equipment, inspections,
  photographs and reports. Sites are archived (soft-deleted), never destroyed.
- **Equipment register** — searchable, filterable register scoped to the sites a
  user may access, with category, status, serial/asset number, manufacturer and
  model fields.
- **Immutable inspections** — each inspection is appended to history. Editing
  equipment does not alter past inspections. The equipment summary always
  reflects the newest inspection by inspection date.
- **Photographs** — multi-file upload, camera capture on mobile, server-side
  validation and re-encoding, generated thumbnails, protected media routes and
  evidence comparison between inspections.
- **Reports** — site and equipment PDF reports with logo, page numbers, header
  and footer; site Excel equipment register.
- **Administration** — users, roles, categories, branding/report settings,
  activity log and password management.
- **PWA** — web manifest, install prompt, offline shell and a static offline
  page. Offline inspection capture is **planned, not implemented** in this
  release.

### Roles

| Role | Scope |
| --- | --- |
| **Admin** | Everything: sites, equipment, users, categories, settings, reports, activity. |
| **Supervisor** | Sites explicitly assigned to them; can create sites, manage equipment, record inspections and generate reports. |
| **General User** | Assigned sites only; can register equipment, record inspections and upload photos. Cannot manage users, settings or other users' photos. |

`can_generate_reports` may also be granted per user. Report routes are checked on
the server in addition to the UI.

---

## Technology

- Python 3.13, Flask 3, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Flask-Migrate
- PostgreSQL 17 on Neon (SQLite fallback for local development)
- ReportLab (PDF), OpenPyXL (Excel), Pillow (image validation/thumbnails)
- Custom CSS and vanilla JavaScript — no front-end framework, CDN or build step
- Gunicorn on Render

---

## Local development

```powershell
# 1. Create and activate a virtual environment (Windows PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
Copy-Item .env.example .env
# Edit .env: SECRET_KEY, optional DATABASE_URL, ADMIN_* credentials

# 4. Create tables, roles, categories and the first administrator
flask --app wsgi init-db

# 5. Optional: demonstration sites, equipment, inspections and photos
flask --app wsgi seed-demo

# 6. Run the development server
python run.py
```

The demo seeder creates two extra users for evaluating role scoping:
`supervisor@example.com` and `inspector@example.com`, both with the password
`DemoPass123!`. Deactivate or remove them before using a database for real work.

Open <http://127.0.0.1:5000>. Without `DATABASE_URL` the app uses
`instance/equipment.db` (SQLite), which is convenient for a quick look but not
intended for production.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Flask session signing key. Required in production. |
| `DATABASE_URL` | PostgreSQL connection string. SQLite fallback when empty. |
| `FLASK_ENV` | `development` or `production`. |
| `SESSION_COOKIE_SECURE` | Set `true` behind HTTPS (Render). |
| `ADMIN_EMAIL`, `ADMIN_NAME`, `ADMIN_PASSWORD` | First administrator created by `flask init-db`. |
| `ORGANISATION_NAME`, `REPORT_FOOTER` | Branding defaults for the UI and reports. |
| `APP_TIMEZONE` | Timezone used to display stored UTC timestamps. |
| `STORAGE_BACKEND` | `local` (default) or `s3`. |
| `INSTANCE_DIR`, `UPLOAD_FOLDER`, `BRANDING_FOLDER` | Local storage paths. |
| `MAX_PHOTO_BYTES` | Maximum size of a single uploaded photo. |
| `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | S3-compatible storage credentials. |

Never commit `.env`; it is git-ignored. Commit `.env.example` instead.

### Database migrations

Alembic migrations live in `migrations/`. After changing a model:

```powershell
flask --app wsgi db migrate -m "Describe the change"
flask --app wsgi db upgrade
```

Production startup runs `flask db upgrade` before Gunicorn, followed by the
idempotent `flask init-db` (roles, categories and the first administrator).

### Tests

```powershell
python -m pytest -q
```

The suite uses a temporary SQLite database and exercises authentication, role
enforcement, site scoping, inspection history, archiving, photo upload/media,
search, reports and PWA endpoints.

---

## Neon PostgreSQL

This project is provisioned on Neon in `aws-eu-west-2` (London):

| Branch | Purpose |
| --- | --- |
| `production` | Live data used by Render. |
| `dev` | Local development. |

Use the **pooled** connection string for the web service. The app normalises
`postgres://` and `postgresql://` URLs to `postgresql+psycopg://`, so either
form works.

Create the schema on a fresh Neon branch:

```powershell
$env:DATABASE_URL = "postgresql://...@...neon.tech/equipment_checker?sslmode=require"
flask --app wsgi db upgrade
flask --app wsgi init-db
```

---

## Deploying to Render

1. Push this repository to GitHub.
2. In Render, create a **Blueprint** from the repository and apply
   `render.yaml`, or create a Web Service manually with:
   - Build command: `pip install -r requirements.txt`
   - Start command: `flask --app wsgi db upgrade && flask --app wsgi init-db && gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120`
   - Health check path: `/healthz`
3. Set the environment variables listed in `render.yaml`. Use the Neon
   **production** branch connection string for `DATABASE_URL` and a strong
   first-run `ADMIN_PASSWORD`.
4. Deploy. The first boot applies migrations and creates the administrator.

### Durable photo storage

Render's free instances have an ephemeral filesystem, so locally stored photos
disappear on redeploy. Choose one of:

- **Persistent disk (paid Render instance)** — mount a disk at `/var/data`,
  then set `UPLOAD_FOLDER=/var/data/uploads` and
  `BRANDING_FOLDER=/var/data/branding`.
- **S3-compatible storage (recommended)** — set `STORAGE_BACKEND=s3` and the
  `S3_*` variables. AWS S3, Cloudflare R2, Backblaze B2 and MinIO all work.
  Media is still streamed through protected application routes, so the bucket
  does **not** need to be public.

---

## Security notes

- Passwords are hashed with Werkzeug (PBKDF2), never stored in plain text.
- CSRF protection is enabled on all forms; sessions are HTTP-only and
  `SameSite=Lax`, with secure cookies in production.
- Login attempts are rate-limited per session.
- Every site, equipment, inspection, photo and report route re-checks the
  current user's role and site assignment on the server.
- Uploads are validated, re-encoded through Pillow and served through protected
  routes. Decompression bombs and unsupported formats are rejected.
- Inspection records are append-only through the application; archiving a site
  or asset never deletes inspection history.
- Security headers (`X-Content-Type-Options`, `Referrer-Policy`,
  `X-Frame-Options`, CSP) are applied globally.

---

## Project layout

```
app/
  admin/          users, categories, settings, activity log
  auth/           login, profile, password change
  equipment/      register, detail, archive/restore
  inspections/    create, detail, comparison
  main/           dashboard, search, PWA, health check
  photos/         upload, delete, protected media
  reports/        PDF and Excel builders and routes
  services/       RBAC, storage, photo pipeline, activity, settings
  static/         CSS, JavaScript, manifest, service worker, brand assets
  templates/      Jinja templates and shared macros
migrations/       Alembic migrations
scripts/          brand asset generator, Neon smoke test
tests/            pytest suite
```

Regenerate the logo, icons and favicon after changing the palette:

```powershell
python scripts/make_brand_assets.py
```

---

## Offline behaviour

The service worker caches the app shell, static assets and a static offline
page. Authenticated HTML pages and media are deliberately **not** cached, so
inspection data can never be shown to the wrong signed-in user. Offline
inspection capture and synchronisation are planned for a future release.
