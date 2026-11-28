# Abroad — status and future ideas

**Updated:** 28 November 2026

This page is a status list, not a to-do list that was already done. Everything under
"Working today" exists in the repository and can be demonstrated; everything under
"Ideas for later" does **not** exist yet and is only recorded as a possible next step.

---

## Working today

**Application**

- Flask app factory (dev and production), blueprints for auth and the marketplace.
- SQLite schema (`schema.sql`) with foreign keys, constraints and indexes; initialised and
  migrated in `db.py`, seeded with five accounts in `seed.py`.
- Amounts stored as integer millimes, with conversion and formatting in `money.py`.
- Escrow state machine with audit events and wallet payouts (`escrow.py`).
- Traveler matching score (`matching.py`), HMAC delivery codes (`otp.py`), overdue-receipt
  refund sweeper (`refunds.py`).
- Local catalogue orders: stock handling, cancellation, delivery confirmation, gated reviews.
- Wallet ledger, demo top-ups, payout requests and the admin payout queue.
- Admin screens for accounts, trips, receipts, requests, orders, payouts, disputes and support.
- Persistent messaging, notification inbox, team management, promotions, CSV bulk upload.
- Hashed API tokens with a real `/api/v1/products` endpoint.
- CSRF protection on every POST, PBKDF2 password hashes, server-side role checks.

**Operations**

- `app_production.py` with settings from `.env`, JSON logs, rate limiting, security headers
  and health endpoints — see [README-PRODUCTION.md](README-PRODUCTION.md).
- `deploy/` with a systemd unit, a Caddyfile and an environment template for a small VPS.
- `scripts/backup.py` for timestamped SQLite copies.
- 23 pytest tests on temporary databases.

---

## Ideas for later

None of these are implemented. They are the honest answer to "what would a real marketplace
need next?", and they are what the current code deliberately avoids so the project stays
readable and runs offline.

**Payments** — replace the internal wallet ledger with a real gateway (Stripe is the
integration sketched in `services/payment_service.py`, disabled by default), including
webhook reconciliation and provider-side refunds.

**Notifications** — send the OTP by real email and the delivery code by SMS instead of
showing them on screen. The SendGrid and Twilio wrappers already exist; they need keys.

**File storage** — move receipts and product photos off the local disk to S3 or Cloudinary,
with signed URLs for private receipts. `services/storage_service.py` is the starting point.

**Database** — SQLite is fine for a classroom demo but serialises writes. A real deployment
would move to PostgreSQL and manage the schema with migrations instead of `schema.sql`.

**Background work** — the refund sweeper currently runs inside the process. A worker queue
would take it out of the request path.

**Monitoring** — Sentry is wired behind `SENTRY_DSN`; a real deployment would add uptime
checks and alerting on error rate and response time.

**Product work** — receipt OCR to pre-fill the admin verification form, shipping/courier
tracking, dispute mediation with evidence upload, Arabic (RTL) support, a PWA install for
the phone instead of the current WebView APK.

---

## Why the coursework stops where it does

The graded part of Abroad is the Python: the schema, the escrow state machine, the matching
score, the delivery-code logic, the refund rules and the tests that prove them. Adding a
payment provider or a worker queue would add configuration and secrets without adding any
new logic to explain, so those stay as documented options rather than pretend-complete
features.
