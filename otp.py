import hashlib
import hmac
import re
from datetime import datetime, timedelta

from flask import current_app

from db import execute, query

CODE_LIFETIME_HOURS = 24
MAX_ATTEMPTS = 5
STAMP = "%Y-%m-%d %H:%M:%S"


def _digits(kind, record_id):
    """Six digits derived from the record and this app's secret.

    They never depend on the clock, so renewing a code keeps the digits the
    buyer already copied.
    """
    secret = current_app.config["SECRET_KEY"].encode("utf-8")
    message = f"abroad-delivery-{kind}-{record_id}".encode("utf-8")
    digest = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return f"{int(digest[:12], 16) % 1_000_000:06d}"


def _issue(table, record_id):
    """Start (or restart) a record's code window; the digits stay the same."""
    now = datetime.now()
    expires = now + timedelta(hours=CODE_LIFETIME_HOURS)
    execute(
        f"""UPDATE {table}
           SET code_issued_at = ?, code_expires_at = ?, code_attempts = 0
           WHERE id = ?""",
        (now.strftime(STAMP), expires.strftime(STAMP), record_id),
    )
    return now.strftime(STAMP)


def _display(row, kind):
    if not row or not row["code_issued_at"]:
        return None
    digits = _digits(kind, row["id"])
    return f"{digits[:3]}-{digits[3:]}"


def is_expired(row):
    if not row or not row["code_expires_at"]:
        return True
    return datetime.strptime(row["code_expires_at"], STAMP) < datetime.now()


def _verify(row, entered, kind, table):
    """Return (ok, reason) without leaking which detail failed to the user."""
    if not row or not row["code_issued_at"]:
        return False, "missing"
    if row["code_attempts"] >= MAX_ATTEMPTS:
        return False, "locked"
    if is_expired(row):
        return False, "expired"

    cleaned = re.sub(r"\D", "", entered or "")
    expected = _digits(kind, row["id"])
    if not hmac.compare_digest(cleaned, expected):
        execute(
            f"UPDATE {table} SET code_attempts = code_attempts + 1 WHERE id = ?",
            (row["id"],),
        )
        return False, "invalid"

    return True, "ok"


def _ensure(row, table):
    """Keep the code fields the caller hydrated while refreshing the window."""
    refreshed = query(f"SELECT * FROM {table} WHERE id = ?", (row["id"],), one=True)
    if isinstance(row, dict):
        for key in ("code_issued_at", "code_expires_at", "code_attempts"):
            row[key] = refreshed[key]
        return row
    return refreshed


# --------------------------------------------------------------------------
# Escrow carts: the code is issued when the buyer funds escrow.
# --------------------------------------------------------------------------

CODE_STATES = ("assigned", "purchased", "in_transit", "delivered")


def issue(cart_id):
    return _issue("carts", cart_id)


def code_display(cart):
    return _display(cart, "cart")


def verify(cart, entered):
    return _verify(cart, entered, "cart", "carts")


def ensure_delivery_code(cart):
    """Guarantee that a funded cart has the code its buyer needs.

    The code can be missing (an older cart paid before that rule) or expired;
    either way the buyer's page would show no code and no release form, so
    issue a fresh one and return the updated cart.
    """
    if not cart or not cart["paid"] or cart["status"] not in CODE_STATES:
        return cart
    if cart["code_issued_at"] and not is_expired(cart):
        return cart
    issue(cart["id"])
    return _ensure(cart, "carts")


# --------------------------------------------------------------------------
# Local marketplace orders: the code is issued when the seller ships.
# --------------------------------------------------------------------------

ORDER_CODE_STATES = ("shipped", "delivered")


def issue_order(order_id):
    return _issue("orders", order_id)


def order_code(order):
    return _display(order, "order")


def verify_order(order, entered):
    return _verify(order, entered, "order", "orders")


def ensure_order_code(order):
    """Guarantee that a shipped order has the code its buyer needs."""
    if not order or order["status"] not in ORDER_CODE_STATES:
        return order
    if order["code_issued_at"] and not is_expired(order):
        return order
    issue_order(order["id"])
    return _ensure(order, "orders")
