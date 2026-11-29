"""Small server-side client for Konnect's hosted payment API."""
import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import current_app


class KonnectError(RuntimeError):
    pass


def _request(method, path, body=None):
    api_key = current_app.config.get("KONNECT_API_KEY")
    if not api_key:
        raise KonnectError("Konnect API key is not configured.")
    base = current_app.config.get("KONNECT_API_BASE", "").rstrip("/")
    if not base.startswith("https://"):
        raise KonnectError("Konnect API must use HTTPS.")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = Request(
        f"{base}{path}",
        data=data,
        method=method,
        headers={
            "x-api-key": api_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read(1024).decode("utf-8", "replace")
        raise KonnectError(f"Konnect returned HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        raise KonnectError(f"Could not reach Konnect: {exc}") from exc
    if not isinstance(payload, dict):
        raise KonnectError("Konnect returned an unexpected response.")
    return payload


def initiate_payment(payload):
    return _request("POST", "/payments/init-payment", payload)


def payment_details(payment_ref):
    return _request("GET", f"/payments/{quote(payment_ref, safe='')}")
