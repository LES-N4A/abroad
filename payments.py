"""Buyer checkout for local orders and traveler-assisted escrow."""
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlparse

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, url_for)

from auth import roles_required, login_required
from db import execute, query, transaction
from money import format_dt
from otp import issue as issue_delivery_code
from services import cart_totals, notify
from services.konnect import KonnectError, initiate_payment, payment_details

payments_bp = Blueprint("payments", __name__)
STAMP = "%Y-%m-%d %H:%M:%S"
METHODS = {
    "bank_card": "Bank card (Visa / Mastercard)",
    "e-DINAR": "e-DINAR",
}


def _now():
    return datetime.now()


def _now_text():
    return _now().strftime(STAMP)


def _base_url():
    configured = current_app.config.get("PAYMENT_PUBLIC_URL")
    return configured or request.url_root.rstrip("/")


def _record(kind, record_id):
    if kind == "order":
        row = query(
            """SELECT o.*, p.name AS item_name, p.image_url, u.store_name AS seller_store,
                      u.name AS seller_name
               FROM orders o JOIN products p ON p.id=o.product_id
               JOIN users u ON u.id=o.seller_id WHERE o.id=?""",
            (record_id,), one=True,
        )
        if not row or row["buyer_id"] != g.user["id"]:
            abort(404)
        return row, row["total"]
    if kind == "cart":
        row = query("SELECT * FROM carts WHERE id=? AND buyer_id=?",
                    (record_id, g.user["id"]), one=True)
        if not row:
            abort(404)
        total, _ = cart_totals(record_id)
        return row, total + (row["traveler_fee"] or 0)
    abort(404)


def _finish_attempt(attempt_id):
    """Settle the local order/cart exactly once after a verified payment."""
    kind = None
    owner_id = None
    seller_id = None
    traveler_id = None
    order_id = None
    cart_id = None
    with transaction() as db:
        attempt = db.execute("SELECT * FROM payment_attempts WHERE id=?", (attempt_id,)).fetchone()
        if not attempt:
            return False
        if attempt["status"] == "succeeded":
            return True
        if attempt["status"] != "pending":
            return False
        if attempt["expires_at"] and attempt["expires_at"] <= _now_text():
            db.execute(
                "UPDATE payment_attempts SET status='expired',updated_at=? WHERE id=? AND status='pending'",
                (_now_text(), attempt_id),
            )
            return False

        if attempt["order_id"]:
            order = db.execute("SELECT * FROM orders WHERE id=?", (attempt["order_id"],)).fetchone()
            if not order or order["status"] == "cancelled":
                return False
            if order["payment_status"] == "paid":
                # A second attempt must never be charged after another one won.
                return False
            if order["payment_status"] != "pending":
                return False
            due = (_now() + timedelta(hours=int(current_app.config.get("SELLER_CONFIRM_DEADLINE_HOURS", 72)))).strftime(STAMP)
            changed = db.execute(
                """UPDATE orders SET payment_status='paid', payment_method=?,
                       seller_confirm_due_at=?, seller_confirmed_at=NULL,
                       refund_status='none', updated_at=?
                   WHERE id=? AND payment_status='pending' AND status='new'""",
                (attempt["method"], due, _now_text(), order["id"]),
            )
            if changed.rowcount != 1:
                return False
            db.execute(
                """INSERT OR IGNORE INTO wallet_transactions
                   (user_id,amount,kind,description,reference,created_at)
                   VALUES (?,?,'escrow',?,?,?)""",
                (order["buyer_id"], -attempt["amount"],
                 f"Order payment held in escrow · order #{order['id']}",
                 f"order-pay-{order['id']}", _now_text()),
            )
            kind, order_id = "order", order["id"]
            owner_id, seller_id = order["buyer_id"], order["seller_id"]
        else:
            cart = db.execute("SELECT * FROM carts WHERE id=?", (attempt["cart_id"],)).fetchone()
            if not cart or cart["status"] != "assigned":
                return False
            if cart["paid"]:
                return False
            stamp = _now_text()
            due = (_now() + timedelta(hours=int(current_app.config.get("RECEIPT_DEADLINE_HOURS", 48)))).strftime(STAMP)
            changed = db.execute(
                """UPDATE carts SET paid=1, paid_at=?, receipt_due_at=?, updated_at=?
                   WHERE id=? AND status='assigned' AND paid=0""",
                (stamp, due, stamp, cart["id"]),
            )
            if changed.rowcount != 1:
                return False
            db.execute(
                """INSERT OR IGNORE INTO wallet_transactions
                   (user_id,amount,kind,description,reference,created_at)
                   VALUES (?,?,'escrow',?,?,?)""",
                (cart["buyer_id"], -attempt["amount"],
                 f"Escrow payment · cart #{cart['id']}",
                 f"escrow-pay-{cart['id']}", stamp),
            )
            db.execute(
                """INSERT INTO escrow_events
                   (cart_id,from_state,to_state,actor_id,note,created_at)
                   VALUES (?, 'assigned','assigned',?,'Buyer paid through checkout',?)""",
                (cart["id"], cart["buyer_id"], stamp),
            )
            kind, cart_id = "cart", cart["id"]
            owner_id, traveler_id = cart["buyer_id"], cart["traveler_id"]

        db.execute(
            "UPDATE payment_attempts SET status='succeeded', settled_at=?, updated_at=? WHERE id=? AND status='pending'",
            (_now_text(), _now_text(), attempt_id),
        )

    if kind == "order":
        notify(owner_id, "Payment secured", f"Order #{order_id} is held in escrow. The seller has 3 days to accept it.",
               url_for("main.order_detail", order_id=order_id))
        notify(seller_id, f"Payment received for order #{order_id}",
               "The buyer paid by " + METHODS.get(attempt["method"], "online payment") + ". Accept the order within 3 days to avoid an automatic refund.",
               url_for("main.order_detail", order_id=order_id))
        execute(
            """INSERT INTO audit_log(actor_id,action,entity,entity_id,details,created_at)
               VALUES (?, 'payment.order_paid','orders',?,?,?)""",
            (owner_id, order_id, f"{attempt['provider']} · {attempt['method']} · {format_dt(attempt['amount'])}", _now_text()),
        )
    else:
        issue_delivery_code(cart_id)
        notify(owner_id, "Payment secured for your request",
               f"Request #{cart_id} is funded. Your delivery code is ready; share it only after receiving the parcel.",
               url_for("main.cart_detail", cart_id=cart_id))
        if traveler_id:
            notify(traveler_id, "Buyer funded escrow",
                   f"Request #{cart_id} is paid. Upload the purchase receipt within the stated deadline.",
                   url_for("main.traveler_dashboard"))
        execute(
            """INSERT INTO audit_log(actor_id,action,entity,entity_id,details,created_at)
               VALUES (?, 'payment.escrow_funded','carts',?,?,?)""",
            (owner_id, cart_id, f"{attempt['provider']} · {attempt['method']} · {format_dt(attempt['amount'])}", _now_text()),
        )
    return True


def _validated_provider_payment(attempt, response):
    payment = response.get("payment") or response.get("data", {}).get("payment") or response
    if not isinstance(payment, dict) or payment.get("status") != "completed":
        return False
    if str(payment.get("token", "")).upper() != "TND":
        return False
    try:
        if int(payment.get("amount")) != attempt["amount"]:
            return False
        if payment.get("reachedAmount") is not None and int(payment["reachedAmount"]) < attempt["amount"]:
            return False
        if payment.get("amountDue") is not None and int(payment["amountDue"]) > attempt["amount"]:
            return False
    except (TypeError, ValueError):
        return False
    if payment.get("orderId") and payment["orderId"] != attempt["merchant_ref"]:
        return False
    transactions = payment.get("transactions")
    if isinstance(transactions, list) and transactions:
        if not any(str(item.get("status", "")).lower() == "success" for item in transactions if isinstance(item, dict)):
            return False
    return True


def _sync_attempt(attempt):
    if attempt["provider"] != "konnect" or not attempt["provider_ref"]:
        return attempt["status"] == "succeeded"
    response = payment_details(attempt["provider_ref"])
    if _validated_provider_payment(attempt, response):
        _finish_attempt(attempt["id"])
    else:
        payment = response.get("payment") or response.get("data", {}).get("payment") or response
        if isinstance(payment, dict) and str(payment.get("status", "")).lower() in {"failed", "cancelled", "expired"}:
            execute("UPDATE payment_attempts SET status='failed',updated_at=? WHERE id=? AND status='pending'",
                    (_now_text(), attempt["id"]))
    return query("SELECT status FROM payment_attempts WHERE id=?", (attempt["id"],), one=True)["status"] == "succeeded"


@payments_bp.route("/checkout/<kind>/<int:record_id>", methods=["GET", "POST"])
@roles_required("buyer")
def checkout(kind, record_id):
    record, amount = _record(kind, record_id)
    if kind == "order":
        if record["status"] == "cancelled":
            flash("This order was cancelled.", "info")
            return redirect(url_for("main.orders"))
        if record["payment_status"] == "paid":
            flash("This order is already paid.", "info")
            return redirect(url_for("main.order_detail", order_id=record_id))
        label = record["item_name"]
        context_record = record
    else:
        if record["status"] != "assigned" or record["paid"]:
            flash("This request is not awaiting payment.", "info")
            return redirect(url_for("main.cart_detail", cart_id=record_id))
        label = record["store_name"]
        context_record = record

    mode = current_app.config.get("PAYMENT_MODE", "demo")
    ready = mode == "demo" or bool(
        current_app.config.get("KONNECT_API_KEY") and
        current_app.config.get("KONNECT_RECEIVER_WALLET_ID")
    )
    if request.method == "GET":
        return render_template("checkout.html", kind=kind, record=context_record,
                               amount=amount, label=label, mode=mode, ready=ready,
                               methods=METHODS)

    method = request.form.get("method", "")
    if method not in METHODS:
        flash("Choose bank card or e-DINAR to continue.", "error")
        return redirect(url_for("payments.checkout", kind=kind, record_id=record_id))
    if not ready:
        flash("Konnect sandbox is not configured yet. Add its API key and receiver wallet ID, or use demo mode.", "error")
        return redirect(url_for("payments.checkout", kind=kind, record_id=record_id))

    now = _now()
    owner_field = "order_id" if kind == "order" else "cart_id"
    existing = query(
        f"""SELECT * FROM payment_attempts WHERE {owner_field}=? AND user_id=?
            AND status='pending' AND expires_at>? ORDER BY id DESC LIMIT 1""",
        (record_id, g.user["id"], now.strftime(STAMP)), one=True,
    )
    if existing:
        if existing["provider"] == "konnect" and existing["checkout_url"]:
            return redirect(existing["checkout_url"])
        return redirect(url_for("payments.status", attempt_id=existing["id"]))

    merchant_ref = "ABR-" + secrets.token_hex(12)
    provider = "demo" if mode == "demo" else "konnect"
    attempt_id = execute(
        f"""INSERT INTO payment_attempts
            (user_id,{owner_field},provider,method,merchant_ref,amount,currency,status,created_at,updated_at,expires_at)
            VALUES (?,?,?,?,?,?, 'TND','pending',?,?,?)""",
        (g.user["id"], record_id, provider, method, merchant_ref, amount,
         now.strftime(STAMP), now.strftime(STAMP), (now + timedelta(minutes=30)).strftime(STAMP)),
    )

    if provider == "demo":
        _finish_attempt(attempt_id)
        flash("Demo payment completed. No card or e-DINAR account was charged.", "success")
        return redirect(url_for("payments.status", attempt_id=attempt_id))

    public_base = _base_url()
    parsed_base = urlparse(public_base)
    if parsed_base.scheme != "https":
        execute("UPDATE payment_attempts SET status='failed',updated_at=? WHERE id=?",
                (_now_text(), attempt_id))
        flash("Konnect checkout needs a public HTTPS URL. Open the site through its secure tunnel, or set PAYMENT_PUBLIC_URL.", "error")
        return redirect(url_for("payments.checkout", kind=kind, record_id=record_id))

    first_name, _, last_name = (g.user["name"] or "Buyer").partition(" ")
    webhook = public_base + url_for("payments.konnect_webhook")
    status_url = public_base + url_for("payments.status", attempt_id=attempt_id)
    payload = {
        "receiverWalletId": current_app.config["KONNECT_RECEIVER_WALLET_ID"],
        "token": "TND",
        "amount": amount,
        "type": "immediate",
        "description": (f"Abroad {kind} #{record_id} · {label}")[:120],
        "acceptedPaymentMethods": [method],
        "lifespan": 30,
        "checkoutForm": True,
        "addPaymentFeesToAmount": False,
        "firstName": first_name,
        "lastName": last_name or first_name,
        "phoneNumber": g.user["phone"] or "",
        "email": g.user["email"],
        "orderId": merchant_ref,
        "webhook": webhook,
        "successUrl": status_url,
        "failUrl": status_url,
        "theme": "light",
    }
    try:
        response = initiate_payment(payload)
        pay_url = response.get("payUrl")
        provider_ref = response.get("paymentRef")
        parsed_pay_url = urlparse(pay_url if isinstance(pay_url, str) else "")
        host = (parsed_pay_url.hostname or "").lower()
        if (not isinstance(pay_url, str) or not isinstance(provider_ref, str) or
                not provider_ref or parsed_pay_url.scheme != "https" or
                not (host == "konnect.network" or host.endswith(".konnect.network"))):
            raise KonnectError("Konnect returned an invalid checkout link.")
        execute(
            "UPDATE payment_attempts SET provider_ref=?,checkout_url=?,updated_at=? WHERE id=?",
            (provider_ref, pay_url, _now_text(), attempt_id),
        )
    except KonnectError as exc:
        execute("UPDATE payment_attempts SET status='failed',updated_at=? WHERE id=?",
                (_now_text(), attempt_id))
        current_app.logger.warning("Konnect checkout creation failed: %s", exc)
        flash("Could not start the Konnect checkout. Check sandbox credentials and try again.", "error")
        return redirect(url_for("payments.checkout", kind=kind, record_id=record_id))
    return redirect(pay_url)


@payments_bp.get("/payments/<int:attempt_id>")
@login_required
def status(attempt_id):
    attempt = query("SELECT * FROM payment_attempts WHERE id=?", (attempt_id,), one=True)
    if not attempt or (attempt["user_id"] != g.user["id"] and not g.user["is_admin"]):
        abort(404)
    if attempt["status"] == "pending" and attempt["provider"] == "konnect":
        try:
            _sync_attempt(attempt)
        except KonnectError:
            current_app.logger.info("Payment status check deferred for attempt %s", attempt_id)
        attempt = query("SELECT * FROM payment_attempts WHERE id=?", (attempt_id,), one=True)
    if attempt["order_id"]:
        follow_url = url_for("main.order_detail", order_id=attempt["order_id"])
        back_url = follow_url
    else:
        follow_url = url_for("main.cart_detail", cart_id=attempt["cart_id"])
        back_url = url_for("main.escrow")
    return render_template("payment_status.html", attempt=attempt, follow_url=follow_url,
                           back_url=back_url, method_label=METHODS.get(attempt["method"], attempt["method"]))


@payments_bp.get("/payments/konnect/webhook")
def konnect_webhook():
    provider_ref = (request.args.get("payment_ref") or "").strip()[:160]
    if not provider_ref:
        abort(400)
    attempt = query("SELECT * FROM payment_attempts WHERE provider='konnect' AND provider_ref=?",
                    (provider_ref,), one=True)
    if not attempt:
        abort(404)
    try:
        response = payment_details(provider_ref)
    except KonnectError:
        return "Payment status temporarily unavailable", 503
    if _validated_provider_payment(attempt, response):
        _finish_attempt(attempt["id"])
    else:
        payment = response.get("payment") or response.get("data", {}).get("payment") or response
        if isinstance(payment, dict) and str(payment.get("status", "")).lower() in {"failed", "cancelled", "expired"}:
            execute("UPDATE payment_attempts SET status='failed',updated_at=? WHERE id=? AND status='pending'",
                    (_now_text(), attempt["id"]))
    return "ok", 200
