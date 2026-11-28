# Deploying Abroad

The application is a single Flask process with a SQLite file next to it. That means there
are only two sensible ways to put it online:

- **A temporary public link** from this computer, through a Cloudflare quick tunnel. Good
  for a demo or a phone.
- **A small VPS** running gunicorn behind Caddy, so the site stays up without this
  computer.

There is no Dockerfile, `docker-compose.yml` or nginx configuration in this project, and no
PostgreSQL, Redis or Celery server to start. SQLite is the database for both options.

---

## A. Temporary public link (Cloudflare quick tunnel)

```bash
tunnel-abroad.cmd            # tunnels the dev app on port 5000, starting it if needed
tunnel-abroad.cmd 5001       # tunnels the production app instead
```

The script starts `cloudflared`, waits for the `https://…trycloudflare.com` address, copies
it to the clipboard and checks that it answers. The address is different on every start and
is public: anyone with the link can open the site. `stop-abroad.cmd` closes both the app and
the tunnel.

This is how the Android app is demonstrated: the phone needs a public link because the
Flask server keeps running on the computer.

---

## B. Stable VPS deployment (gunicorn + Caddy)

The files for this are already in the repository:

| File | Purpose |
|---|---|
| `deploy/README.md` | Full step-by-step guide for Ubuntu 24.04 — follow this one. |
| `deploy/abroad.service` | systemd unit: `gunicorn --workers 1 --threads 4 --bind 127.0.0.1:8000 wsgi:app` |
| `deploy/Caddyfile` | HTTPS, gzip, security headers, reverse proxy to port 8000 |
| `deploy/.env.example` | Environment file for the server (SQLite path under `/srv/abroad/data`) |

The short version:

```bash
# on the VPS, after uploading the project to /srv/abroad
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt          # includes gunicorn
cp deploy/.env.example .env                        # then set SECRET_KEY
cp deploy/abroad.service /etc/systemd/system/abroad.service
systemctl enable --now abroad
cp deploy/Caddyfile /etc/caddy/Caddyfile           # with DOMAIN set
systemctl restart caddy
```

`deploy/README.md` covers the details: the `abroad` system user, the data directory, the
private admin password (`flask --app app set-password admin@abroad.tn`), the firewall rules
and how to update the site later without touching `/srv/abroad/data`.

---

## C. Environment variables

`.env.example` in the project root lists every name the code reads. Only a few matter in
practice:

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | — | Signs the session and CSRF tokens. **Required** by `app_production.py`. |
| `FLASK_ENV` | `development` | `production` selects `ProductionConfig` (secure cookies, demo admin off). |
| `FLASK_RUN_HOST` / `FLASK_RUN_PORT` | `127.0.0.1` / `5001` | Where `app_production.py` and `start-production.cmd` listen. |
| `DATABASE_PATH` | `instance/abroad.sqlite` | The SQLite file. |
| `UPLOAD_FOLDER` | `instance/uploads` | Uploaded receipts and product photos. |
| `ALLOW_DEMO_ADMIN` | `1` | Set to `0` on a public server to hide the one-click admin login. |
| `ENABLE_EMAIL_NOTIFICATIONS` | `1` in `config.py`, `0` in the template | `ProductionConfig` refuses to start with email enabled and no `SENDGRID_API_KEY`, so keep it `0` unless SendGrid is configured. |
| `ENABLE_SMS_NOTIFICATIONS` | `0` | Twilio delivery codes (optional). |
| `ENABLE_REDIS` | `0` | Leave at `0`; the health check then skips Redis and Celery entirely. |
| `RATE_LIMIT_ENABLED` | `1` | Flask-Limiter, in-memory storage. |
| `SENTRY_DSN` | empty | Optional error reporting. |
| `MAX_CONTENT_LENGTH` | `6291456` | Upload size limit (6 MB). |

Generate a secret with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

`.env` is already in `.gitignore`; never commit it.

---

## D. Database and backups

The database is `instance/abroad.sqlite` (or `DATABASE_PATH`). It is created from
`schema.sql` and seeded with the five core accounts on first start.

```bash
python scripts/backup.py      # writes backups/abroad_backup_<timestamp>.sqlite.gz
```

On a server, stop the service before copying the file, or use SQLite's own backup:

```bash
systemctl stop abroad
cp /srv/abroad/data/abroad.sqlite /root/abroad-$(date +%F).sqlite
systemctl start abroad
```

Restore by putting the file back in place while the service is stopped.

---

## E. Health checks

| Endpoint | Meaning |
|---|---|
| `/health` | Full check. Always checks SQLite; checks Redis and Celery only when `ENABLE_REDIS=1`. Returns `503` if a check fails. |
| `/health/ready` | Readiness probe for a load balancer. |
| `/health/live` | Liveness probe. |

```bash
curl -i http://127.0.0.1:8000/health
```

---

## F. Security checklist

- [ ] `SECRET_KEY` is a fresh random value, and `.env` is not in Git.
- [ ] `ALLOW_DEMO_ADMIN=0` on anything public.
- [ ] The five demo passwords are changed (`flask --app app set-password <email>`).
- [ ] HTTPS terminates at Caddy; gunicorn stays bound to `127.0.0.1:8000`.
- [ ] Only ports 22, 80 and 443 are open.
- [ ] Backups are taken and copied off the server.
- [ ] `ENABLE_EMAIL_NOTIFICATIONS`, `ENABLE_SMS_NOTIFICATIONS` and `USE_S3` are only turned
      on once the matching keys exist in `.env`.

---

## G. Troubleshooting

**The service will not start.** `journalctl -u abroad -n 100 --no-pager`. Usual causes: a
missing `SECRET_KEY`, a `DATABASE_PATH` the `abroad` user cannot write, or gunicorn missing
from `.venv`.

**HTTPS certificate fails.** The domain's A record must already point at the VPS and ports
80/443 must be open; then `journalctl -u caddy -n 100 --no-pager`.

**`/health` returns 503.** The database check failed — look at the `checks.database` value
in the JSON body.

**Nothing listens on port 8000.** Check the unit's `ExecStart` path and that
`/srv/abroad/.venv/bin/gunicorn` exists.

---

## Not part of this project

For the record, so nothing here is mistaken for a missing file: there is no container
setup, no nginx site, no PostgreSQL migration tooling and no worker queue. The Python code
is plain `flask` + `sqlite3`, served by Werkzeug on a laptop and by gunicorn on a server.
