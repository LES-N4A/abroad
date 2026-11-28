# Abroad — Quick start

Abroad is a Flask application with a SQLite database and Jinja templates. There is no
build step, no container and no database server: the Python code in the project root is
the application, and the data lives in one file.

Requirements: **Python 3.10 or newer**. Nothing else.

---

## 1. Fastest way on Windows (from the release)

1. Download `abroad-v1.0.0.zip` from the release and use **Extract All** — the launcher
   cannot run from inside the zip.
2. Double-click `start-abroad.cmd` (or `abroad.cmd`, which calls it).

The first run finds Python, creates `.venv`, installs `requirements.txt`, downloads
`cloudflared.exe` into `instance/`, starts the site on <http://127.0.0.1:5000>, opens the
browser and prints the public Cloudflare link used by the phone app. That first run needs
an internet connection; later runs start in about a second. `stop-abroad.cmd` stops the
site and the tunnel.

---

## 2. From source (any OS)

```bash
python -m venv .venv

# Windows
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe app.py

# macOS / Linux
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000>. The first start creates `instance/abroad.sqlite` from
`schema.sql` and seeds the five core accounts. To start over, stop the server, delete
`instance/abroad.sqlite` and run `app.py` again.

`requirements.txt` is deliberately small: Flask, pytest and gunicorn. Everything else is
optional and only needed by the modules that use an external service (see
[README-PRODUCTION.md](README-PRODUCTION.md)).

---

## 3. Sign in

All demo accounts use the password **`demo1234`**; the buttons on the login page sign in
instantly.

| Role | Email |
|---|---|
| Buyer | `sarra@abroad.tn` |
| Seller | `store@abroad.tn` |
| Traveler | `ahmed@abroad.tn` |
| Pro seller | `pro@abroad.tn` |
| Administrator | `admin@abroad.tn` |

New registrations stay **pending** until the administrator approves them.

---

## 4. What each Python file does

| File | Role |
|---|---|
| `app.py` | Development entrypoint. Creates the Flask app, registers the blueprints and Jinja filters, CSRF protection, error pages and the `/uploads/<file>` route. |
| `app_production.py` | The same app built with `config.py` settings, JSON logging, rate limiting and health/webhook blueprints. Reads `.env`. |
| `wsgi.py` | Two-line gunicorn entrypoint: `gunicorn wsgi:app` (used by `deploy/abroad.service`). |
| `config.py` | `Config` / `DevelopmentConfig` / `ProductionConfig` / `TestingConfig`, chosen with `FLASK_ENV`. |
| `auth.py` | Registration, email OTP, demo sign-in, logout, session checks. |
| `views.py` | Every marketplace route: shop, requests, escrow, orders, wallet, payouts, admin, API. |
| `db.py` | `sqlite3` connection with `row_factory`, `schema.sql` initialisation, the millime migration and small query helpers. |
| `schema.sql` | Tables, foreign keys, constraints and indexes. |
| `seed.py` | Creates the five core accounts and nothing else. |
| `escrow.py` | Escrow state machine: accept → pay → receipt → verify → deliver → release, with audit events. |
| `matching.py` | Scores trips for a request (destination, dates, free weight, fee) out of 100. |
| `otp.py` | HMAC-derived 6-digit delivery code with expiry, attempt limit and constant-time compare. |
| `money.py` | Dinar ↔ millime conversion and formatting (`to_millimes`, `format_dt`). |
| `refunds.py` | Background sweeper that refunds requests whose receipt deadline passed. |
| `security.py` | PBKDF2 password hashing and the CSRF token helpers. |
| `rate_limiting.py` | Flask-Limiter instance and the per-endpoint limits. |
| `webhooks.py` | Stripe webhook blueprint (registered only when a Stripe key is set). |
| `health.py` | `/health`, `/health/ready`, `/health/live`. |
| `constants.py` | Roles, navigation, order and cart workflow constants. |
| `services/core.py` | Shared queries: cart totals, wallet balance, notifications. |
| `services/*_service.py` | Optional SendGrid / Twilio / Stripe / S3-Cloudinary helpers. |
| `middleware/` | Security headers and JSON logging used by `app_production.py`. |
| `scripts/backup.py` | Copies (and gzips) the SQLite file into `backups/`. |
| `check_setup.py` | Prints which of the above modules and optional packages are installed. |
| `tests/test_core.py` | The pytest suite. |

---

## 5. Tests

```bash
.venv/Scripts/python.exe -m pytest -q
```

The 23 tests build temporary databases, so they never touch `instance/abroad.sqlite`.

---

## 6. Check the installation

```bash
python check_setup.py
```

It lists the core dependencies, the application modules and the optional service packages.
Warnings about `sendgrid`, `twilio`, `stripe` and similar packages are expected and
harmless — those integrations are off by default.

---

## 7. Troubleshooting

**`python` is not recognised (Windows).** Install Python from <https://www.python.org/downloads/>
and tick *Add python.exe to PATH*; `start-abroad.cmd` also opens that page for you.

**Port 5000 already in use.** Something is still running from a previous start:
`stop-abroad.cmd`, then start again. The launcher reuses an already-listening server, so
two copies are never started by accident.

**Database locked or in a strange state.** Stop the server, delete
`instance/abroad.sqlite`, start again. All data is demo data.

**Where are the logs?** `start-abroad.cmd` writes `instance/flask.log`, the tunnel writes
`instance/tunnel.log`, and `app_production.py` writes `logs/abroad.log` and
`logs/abroad-errors.log`.

---

## 8. Next

- [DEPLOYMENT.md](DEPLOYMENT.md) — public tunnel and VPS deployment.
- [README-PRODUCTION.md](README-PRODUCTION.md) — what `app_production.py` adds.
- [PRODUCTION_ROADMAP.md](PRODUCTION_ROADMAP.md) — what is intentionally not built.
- [`deploy/README.md`](../deploy/README.md) — the step-by-step Ubuntu VPS guide.
