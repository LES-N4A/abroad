"""Automatic receipt-deadline refunds and the background sweeper.

The sweeper is intentionally dependency-free.  It runs inside the Flask
process while the app is up, so a refund does not depend on a user opening a
page.  Every write is guarded by a conditional update and a unique ledger
reference, which makes repeated sweeps harmless.
"""

import threading
import time
from datetime import datetime

from flask import has_request_context, url_for

from db import get_db, query
from services import cart_totals, notify

STAMP = "%Y-%m-%d %H:%M:%S"


def _link(endpoint, fallback):
    """Build a request-aware link, but keep working in the background worker."""
    return url_for(endpoint) if has_request_context() else fallback


def notify_admins(title, body, link=None):
    for admin in query("SELECT id FROM users WHERE is_admin = 1"):
        notify(admin["id"], title, body, link)


def expire_overdue_carts():
    """Refund paid carts that missed the receipt deadline, exactly once."""
    current = datetime.now().strftime(STAMP)
    rows = query(
        """SELECT * FROM carts
           WHERE status = 'assigned' AND paid = 1
             AND receipt_due_at IS NOT NULL AND receipt_due_at < ?
             AND receipt_status IN ('none', 'rejected')""",
        (current,),
    )
    for cart in rows:
        total, weight = cart_totals(cart["id"])
        refund = int(total) + int(cart["traveler_fee"] or 0)
        db = get_db()
        cursor = db.execute(
            """UPDATE carts
               SET status = 'completed', refunded_at = ?, cancelled_at = ?,
                   updated_at = ?
               WHERE id = ? AND status = 'assigned' AND paid = 1
                 AND refunded_at IS NULL""",
            (current, current, current, cart["id"]),
        )
        if cursor.rowcount != 1:
            db.rollback()
            continue

        db.execute(
            """INSERT OR IGNORE INTO wallet_transactions
               (user_id, amount, kind, description, reference, created_at)
               VALUES (?, ?, 'refund', ?, ?, ?)""",
            (
                cart["buyer_id"],
                refund,
                f"Automatic refund for cart #{cart['id']} — receipt not uploaded in 2 days",
                f"escrow-refund-{cart['id']}",
                current,
            ),
        )
        db.execute(
            """INSERT INTO escrow_events
               (cart_id, from_state, to_state, actor_id, note, created_at)
               VALUES (?, 'assigned', 'cancelled', NULL, ?, ?)""",
            (cart["id"], "Receipt deadline passed; buyer refunded automatically", current),
        )
        if cart["trip_id"]:
            db.execute(
                "UPDATE trips SET used_kg = MAX(0, used_kg - ?) WHERE id = ?",
                (weight, cart["trip_id"]),
            )
        db.commit()

        notify(
            cart["buyer_id"],
            "Escrow refunded",
            f"Cart #{cart['id']} was refunded because the receipt was not uploaded within 2 days.",
            _link("main.escrow", "/escrow"),
        )
        if cart["traveler_id"]:
            notify(
                cart["traveler_id"],
                "Receipt deadline passed",
                f"Cart #{cart['id']} was refunded to the buyer after the 2-day receipt window.",
                _link("main.traveler_dashboard", "/traveler"),
            )
        notify_admins(
            "Automatic refund issued",
            f"Cart #{cart['id']} missed the receipt deadline.",
            _link("main.admin_receipts", "/admin/receipts"),
        )


def expire_unconfirmed_orders():
    """Cancel paid orders the seller did not accept within three days.

    Demo payments are refunded to the buyer's demo ledger automatically.
    A Konnect charge is queued for a real provider refund; this app does not
    claim the money was returned until an administrator confirms that action.
    """
    current = datetime.now().strftime(STAMP)
    rows = query(
        """SELECT o.*, p.provider AS payment_provider
           FROM orders o
           LEFT JOIN payment_attempts p ON p.id=(
               SELECT pa.id FROM payment_attempts pa
               WHERE pa.order_id=o.id AND pa.status='succeeded'
               ORDER BY pa.id DESC LIMIT 1
           )
           WHERE o.status='new' AND o.payment_status='paid'
             AND o.refund_status='none'
             AND o.seller_confirm_due_at IS NOT NULL
             AND o.seller_confirm_due_at<=?""",
        (current,),
    )
    for order in rows:
        demo = order["payment_provider"] != "konnect"
        refund_state = "completed" if demo else "pending"
        db = get_db()
        cursor = db.execute(
            """UPDATE orders SET status='cancelled',cancelled_at=?,updated_at=?,
                      refund_status=?,payment_status=?,seller_confirm_due_at=NULL
               WHERE id=? AND status='new' AND payment_status='paid'
                 AND refund_status='none' AND seller_confirm_due_at<=?""",
            (current, current, refund_state, "refunded" if demo else "paid",
             order["id"], current),
        )
        if cursor.rowcount != 1:
            db.rollback()
            continue
        db.execute("UPDATE products SET stock=stock+? WHERE id=?",
                   (order["quantity"], order["product_id"]))
        if demo:
            db.execute(
                """INSERT OR IGNORE INTO wallet_transactions
                   (user_id,amount,kind,description,reference,created_at)
                   VALUES (?,?,'refund',?,?,?)""",
                (order["buyer_id"], order["total"],
                 f"Automatic demo refund for unconfirmed order #{order['id']}",
                 f"order-refund-{order['id']}", current),
            )
        db.execute(
            """INSERT INTO audit_log(actor_id,action,entity,entity_id,details,created_at)
               VALUES (NULL,?,'orders',?,?,?)""",
            ("payment.order_refund_queued" if not demo else "payment.order_refunded",
             order["id"], "Seller did not accept the paid order within 3 days", current),
        )
        db.commit()
        notify(
            order["buyer_id"],
            "Order cancelled after seller deadline",
            (f"Order #{order['id']} was not accepted within 3 days. The demo payment was returned to your Abroad balance."
             if demo else f"Order #{order['id']} was not accepted within 3 days. A refund is awaiting provider processing; it is not marked returned yet."),
            f"/orders/{order['id']}",
        )
        notify(
            order["seller_id"],
            f"Order #{order['id']} expired",
            "The buyer was refunded because the order was not accepted within 3 days. Reserved stock is back in your catalogue.",
            _link("main.orders", "/orders"),
        )
        if not demo:
            notify_admins(
                "Konnect order refund needs processing",
                f"Order #{order['id']} needs a provider refund. Process it in the Konnect dashboard, then record the result in the refund queue.",
                "/admin/order-refunds",
            )


def start_refund_sweeper(app):
    """Start one daemon thread for this Flask process."""
    existing = app.extensions.get("refund_sweeper")
    if existing and existing.is_alive():
        return existing

    interval = max(5, int(app.config.get("REFUND_SWEEP_SECONDS", 60)))

    def loop():
        while True:
            try:
                with app.app_context():
                    expire_overdue_carts()
                    expire_unconfirmed_orders()
            except Exception:  # keep the worker alive after a transient DB error
                app.logger.exception("Escrow refund sweep failed")
            time.sleep(interval)

    thread = threading.Thread(target=loop, name="abroad-refund-sweeper", daemon=True)
    thread.start()
    app.extensions["refund_sweeper"] = thread
    app.logger.info("Escrow refund sweeper started (every %s seconds)", interval)
    return thread
