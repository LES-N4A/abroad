import hashlib
import hmac
import re
from datetime import datetime, timedelta

from flask import current_app

from db import execute, query

CODE_LIFETIME_HOURS = 24
MAX_ATTEMPTS = 5
STAMP = "%Y-%m-%d %H:%M:%S"


def _digits(cart_id):
    """The six digits of a cart's code.

    They depend only on the cart and this app's secret, never on the clock, so
    renewing an expired code keeps the digits the buyer already has.
    """
    secret = current_app.config["SECRET_KEY"].encode("utf-8")
    message = f"abroad-delivery-{cart_id}".encode("utf-8")
    digest = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return f"{int(digest[:12], 16) % 1_000_000:06d}"


def issue(cart_id):
    """Start (or restart) the delivery code's validity window.

    The digits themselves are derived from the cart, so a code copied at
    payment keeps working after it is renewed.
    """
    now = datetime.now()
    expires = now + timedelta(hours=CODE_LIFETIME_HOURS)
    execute(
        """UPDATE carts
           SET code_issued_at = ?, code_expires_at = ?, code_attempts = 0
           WHERE id = ?""",
        (now.strftime(STAMP), expires.strftime(STAMP), cart_id),
    )
    return now.strftime(STAMP)


def code_display(cart):
    if not cart or not cart["code_issued_at"]:
        return None
    digits = _digits(cart["id"])
    return f"{digits[:3]}-{digits[3:]}"


def is_expired(cart):
    if not cart or not cart["code_expires_at"]:
        return True
    return datetime.strptime(cart["code_expires_at"], STAMP) < datetime.now()


def verify(cart, entered):
    """Return (ok, reason) without leaking which detail failed to the user."""
    if not cart or not cart["code_issued_at"]:
        return False, "missing"
    if cart["code_attempts"] >= MAX_ATTEMPTS:
        return False, "locked"
    if is_expired(cart):
        return False, "expired"

    cleaned = re.sub(r"\D", "", entered or "")
    expected = _digits(cart["id"])
    if not hmac.compare_digest(cleaned, expected):
        execute(
            "UPDATE carts SET code_attempts = code_attempts + 1 WHERE id = ?",
            (cart["id"],),
        )
        return False, "invalid"

    return True, "ok"


CODE_STATES = ("assigned", "purchased", "in_transit", "delivered")


def ensure_delivery_code(cart):
    """Guarantee that a funded cart has the code its buyer needs.

    The code is issued when escrow is funded.  It can still be missing (an
    older cart paid before that rule) or expired (issued more than 24 hours
    ago); either way the buyer's page would show no code and no release form,
    so issue a fresh one and return the updated cart.
    """
    if not cart or not cart["paid"] or cart["status"] not in CODE_STATES:
        return cart
    if cart["code_issued_at"] and not is_expired(cart):
        return cart
    issue(cart["id"])
    refreshed = query("SELECT * FROM carts WHERE id = ?", (cart["id"],), one=True)
    if isinstance(cart, dict):
        # Keep the totals and line items the caller already hydrated.
        for key in ("code_issued_at", "code_expires_at", "code_attempts"):
            cart[key] = refreshed[key]
        return cart
    return refreshed
