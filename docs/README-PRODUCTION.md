# Abroad — the production entrypoint

Abroad has two entrypoints that build the **same Flask application**:

| Entrypoint | Command | Port | Settings |
|---|---|---|---|
| Development | `python app.py` | 5000 | defaults in `app.py`, debug on |
| Production | `python app_production.py` or `start-production.cmd` | 5001 | `config.py` + `.env` |

Nothing is duplicated: `views.py`, `auth.py`, `db.py`, `escrow.py`, `matching.py` and the
templates are shared. `app_production.py` only changes how the app is configured and
observed.

---

## What `app_production.py` adds

- **Configuration from `.env`** — `python-dotenv` loads the file and `config.py` selects
  `ProductionConfig` when `FLASK_ENV=production`. It refuses to start without `SECRET_KEY`.
- **Structured JSON logging** — `middleware/logging_config.py` writes rotating
  `logs/abroad.log` and `logs/abroad-errors.log` and logs one line per request.
- **Security headers** — `middleware/security.py` installs Flask-Talisman (HSTS, CSP,
  frame and referrer policies) when the environment is `production`.
- **Rate limiting** — `rate_limiting.py` applies Flask-Limiter defaults
  (`100 per hour`, `20 per minute`) and exposes per-route decorators.
- **Health blueprint** — `health.py` provides `/health`, `/health/ready`, `/health/live`.
- **Payment webhooks** — `webhooks.py` is registered only when `STRIPE_SECRET_KEY` is set.
- **CLI commands** — `flask --app app_production set-password <email>` and
  `create-admin <email>`.
- **Optional Sentry** — initialised only when `SENTRY_DSN` is present.

Run it locally:

```bash
.venv/Scripts/python.exe -m pip install -r requirements-production.txt
copy .env.example .env         # then set SECRET_KEY
start-production.cmd
```

- App: <http://127.0.0.1:5001>
- Health: <http://127.0.0.1:5001/health>
- Log: `instance/production.log` (the launcher's copy of the output) plus `logs/`

`requirements-production.txt` is optional in the sense that the demo runs on
`requirements.txt` alone; install it when you want the production entrypoint, which imports
`sentry-sdk`, `python-dotenv`, `flask-limiter`, `flask-talisman` and `python-json-logger`.

---

## Optional integrations

Each lives in its own module and is disabled until it is configured:

| Module | Service | Switched on by |
|---|---|---|
| `services/email_service.py` | SendGrid | `ENABLE_EMAIL_NOTIFICATIONS=1` + `SENDGRID_API_KEY` |
| `services/sms_service.py` | Twilio | `ENABLE_SMS_NOTIFICATIONS=1` + `TWILIO_*` |
| `services/payment_service.py` | Stripe | `STRIPE_SECRET_KEY` (also registers the webhook blueprint) |
| `services/storage_service.py` | S3 or Cloudinary | `USE_S3=1` / `USE_CLOUDINARY=1` + keys |

The default `.env.example` keeps all of them off, so the app boots with no third-party
account at all. Enable one at a time and test it before moving to the next.

---

## What is not wired

These names exist in `config.py` because the code checks them, but the project does not
ship the machinery behind them — they are listed here so nobody goes looking for a file
that is not there:

- **Redis sessions / cache** — `SESSION_TYPE = "redis"` is set, but sessions are Flask's
  signed cookies; `ENABLE_REDIS=0` keeps every Redis path skipped.
- **Celery workers** — `health.py` pings Celery only when `ENABLE_REDIS=1`, and it imports
  a `tasks` module that this project does not have. Leave `ENABLE_REDIS=0`.
- **PostgreSQL** — `SQLALCHEMY_DATABASE_URI` is read from `DATABASE_URL`, but data access
  goes through `sqlite3` in `db.py`, so the SQLite file is the real database.
- **Containers and reverse proxies** — none are included; see
  [DEPLOYMENT.md](DEPLOYMENT.md) for what is.

---

## Verification

```bash
python check_setup.py          # dependencies + modules + app creation
python -m pytest -q            # the 23 tests, on temporary databases
```

`check_setup.py` reports missing optional packages (SendGrid, Twilio, Stripe, boto3...) as
warnings. Only errors in the core section mean something is actually broken.
