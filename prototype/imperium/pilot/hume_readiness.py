"""Check access to Hume's metadata endpoints without transmitting media."""

import json
import os

import requests


_PRODUCTS = {
    "expression_measurement": ("VANCE_HUME_EXPRESSION_API_KEY", "/v1/expression/run"),
    "audio_decisions": ("VANCE_HUME_AUDIO_DECISIONS_API_KEY", "/v0/decisions/run"),
}
_STATUS = {
    401: "unauthorized",
    402: "payment-required",
    403: "forbidden",
    429: "rate-limited",
}
_MAX_RESPONSE_BYTES = 65536


def _run_list_valid(response):
    if response.headers.get("Content-Type", "").split(";", 1)[0].lower() != "application/json":
        return False
    raw = bytearray()
    for chunk in response.iter_content(4096):
        if len(raw) + len(chunk) > _MAX_RESPONSE_BYTES:
            return False
        raw.extend(chunk)
    try:
        page = json.loads(raw)
    except (ValueError, RecursionError):
        return False
    if not isinstance(page, dict):
        return False
    runs = page.get("runs")
    return isinstance(runs, list) and len(runs) <= 1 and all(isinstance(run, dict) for run in runs)


def _read_access(session, path, key):
    try:
        with session.get(
            "https://api.cloud.hume.ai" + path,
            headers={"X-Hume-Api-Key": key, "Accept": "application/json"},
            params={"page_size": 1},
            timeout=(3, 5),
            allow_redirects=False,
            stream=True,
        ) as response:
            status = response.status_code
            access = _STATUS.get(status, "service-unavailable" if status >= 500 else "unexpected-response")
            if status == 200:
                access = "run-list-verified" if _run_list_valid(response) else "unexpected-response"
            return {"access": access, "http_status": status}
    except requests.RequestException:
        return {"access": "transport-unavailable"}


def inspect_access(*, check_provider=False):
    """Expose only access categories and status codes, leaving live media gated."""
    products = {}
    pending = []
    for name, (key_name, path) in _PRODUCTS.items():
        key = os.environ.get(key_name, "")
        product = {"key_env": key_name, "access": "not-configured", "media_access": "unverified"}
        products[name] = product
        if not key:
            continue
        if len(key) > 4096 or any(not 33 <= ord(character) <= 126 for character in key):
            product["access"] = "invalid-key-format"
            continue
        product["access"] = "configured-unchecked"
        if check_provider:
            pending.append((product, path, key))
    if pending:
        with requests.Session() as session:
            session.trust_env = False
            for product, path, key in pending:
                product.update(_read_access(session, path, key))
    return {"products": products, "audio_transmitted": False, "free_media_verified": False}
