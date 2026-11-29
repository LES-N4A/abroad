# Abroad

Abroad is a Flask marketplace prototype for cross-border shopping in Tunisia. Buyers can shop local listings or ask a traveler to bring an item from another store. The app includes buyer, seller, traveler, pro-seller, and administrator areas, with order tracking, an internal wallet ledger, escrow workflows, and admin review tools.

This is a coursework/demo project. The default payment mode is simulated; it does not charge a bank card or e-DINAR account.

## Try the demo

The project seeds five core accounts in a new database. Each uses the password `demo1234`. You can also use the demo sign-in buttons on the login page.

| Role | Email | Try these features |
| --- | --- | --- |
| Buyer | `sarra@abroad.tn` | Browse products, create a store request, check out, track orders, and review delivered products |
| Seller | `store@abroad.tn` | Create listings, manage stock, process orders, and review seller tools |
| Traveler | `ahmed@abroad.tn` | Add a trip, upload flight proof, accept a request, and manage delivery |
| Pro seller | `pro@abroad.tn` | Try bulk upload, analytics, team tools, promotions, and API access |
| Administrator | `admin@abroad.tn` | Review accounts, flight proof, receipts, refunds, payouts, disputes, and support |

Newly registered accounts require administrator approval. A new database contains the core accounts only; products, trips, orders, and other activity are created through the app.

## Run locally

Requirements: Python 3.10 or newer for the development app. Use Python 3.11 or newer when installing all production integrations.

```powershell
py -3.10 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

Open <http://127.0.0.1:5000>. On Windows, `start-abroad.cmd` (also available as `abroad.cmd`) sets up the environment and starts the development app. The first run needs internet access to install packages and download Cloudflare Tunnel. The tunnel is optional; use `tunnel-abroad.cmd` only when you need to open the local app from another device. A tunnel link is public while active. Stop it with `stop-abroad.cmd`.

The SQLite database and uploaded files live under `instance/`. To reset a local demo, stop the server and remove `instance/abroad.sqlite`; the next start creates a fresh database and seeds the five accounts. Back up the database before deleting it if it contains work you want to keep.

## Main workflows

### Local product orders

1. A buyer selects a local listing and checks out.
2. The payment is recorded as held in Abroad's ledger, and the seller has three days to accept.
3. If the seller does not accept in time, the order is cancelled, stock is restored, and demo payments are returned to the buyer's demo balance. A real Konnect refund is queued for administrator processing; it is not shown as returned until confirmed.
4. The seller processes and ships the order. The buyer confirms delivery with the delivery code. Reviews are available for delivered purchases.

### Traveler-assisted requests

1. A buyer posts a product request and a traveler accepts it.
2. The buyer checks out to fund the request's escrow record.
3. The traveler uploads the purchase receipt, which an administrator reviews.
4. The traveler marks the parcel delivered. The buyer inspects it and releases the escrow using the delivery code.

Overdue purchase receipts can trigger an automatic demo refund. The refund worker runs inside the Flask process. A deployment with multiple workers should run the sweeper in only one process.

## Payments and escrow limits

- **Demo mode** is the default. Card and e-DINAR checkout simulate success and collect no card or bank details. Wallet top-ups are also demo-only.
- **Konnect mode** can start hosted checkout when valid merchant credentials and a public HTTPS callback URL are configured. Use sandbox credentials for development.
- A successful provider checkout is recorded in Abroad's own ledger. That ledger is application bookkeeping; it is not a separate safeguarded bank escrow account.
- Konnect refunds and seller/traveler payouts are not automatically sent by this app. Real refunds require an administrator to process the refund with the provider and then record the result in Abroad. Do not use this prototype to handle real customer funds.
- Flight and purchase receipts are reviewed by an administrator. Uploads are stored on the server's local disk by default.

### Configure Konnect sandbox (optional)

Install the production dependencies, create a local `.env`, and configure the sandbox merchant values. Do not commit `.env` or put secrets in source control.

```dotenv
SECRET_KEY=replace-with-a-long-random-secret
PAYMENT_MODE=konnect
KONNECT_ENV=sandbox
KONNECT_API_KEY=your-sandbox-api-key
KONNECT_RECEIVER_WALLET_ID=your-sandbox-wallet-id
PAYMENT_PUBLIC_URL=https://your-public-https-host
```

Then start `start-production.cmd`. The app uses Konnect's hosted checkout and verifies payment status server-side. Production payments require provider onboarding and production credentials. Never use real credentials in a classroom demo.

## Production entrypoint

`app_production.py` loads `.env` and enables the production configuration, security headers, rate limiting, health endpoints, structured logs, and optional Sentry reporting. Install its optional integrations with:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-production.txt
```

On Windows, `start-production.cmd` runs the Flask production entrypoint on port 5001 by default and writes logs to `instance/production.log`. For a Linux VPS deployment, the repository includes a Gunicorn WSGI entrypoint (`wsgi:app`) and deployment notes under `deploy/` and `docs/`.

Health endpoints are `/health`, `/health/ready`, and `/health/live`.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest -q
```

The test suite uses temporary databases rather than the local showcase database.

## API

Seller and pro-seller accounts can create a bearer token from **Account menu -> API access**. The key is displayed only once and stored as a hash.

```bash
curl -H "Authorization: Bearer abr_your_token" \
  http://127.0.0.1:5000/api/v1/products
```

The endpoint returns the authenticated seller's products. Requests without a valid token are rejected.

## Project map

| Path | Purpose |
| --- | --- |
| `app.py` | Development app and routes |
| `app_production.py` | Production-configured app factory |
| `payments.py`, `services/konnect.py` | Checkout, payment verification, and Konnect client |
| `views.py`, `auth.py` | Marketplace pages, account flows, and role checks |
| `db.py`, `schema.sql`, `seed.py` | SQLite setup, schema, migrations, and core demo accounts |
| `escrow.py`, `refunds.py`, `otp.py` | Escrow workflow, deadline refunds, and delivery codes |
| `templates/`, `assets/` | Flask-rendered pages and shared frontend assets |
| `requirements*.txt` | Development and optional production dependencies |
| `docs/`, `deploy/` | Setup, deployment, and production notes |
| `android/` | Android wrapper source and rebuild instructions |

## Security and demo data

The seeded accounts use the shared demonstration password `demo1234`; replace or disable them before any public deployment. Use a unique `SECRET_KEY`, keep `.env` private, serve production traffic over HTTPS, and restrict access to uploaded files and the SQLite database. Abroad is intended for demonstration and coursework, not real financial transactions.
