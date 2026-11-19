"""Bounded signed webhook intake; no public management or model endpoint."""

from urllib.parse import urlsplit
import json

from ..text_channel import TwilioWebhook


class _Channel:
    def __init__(self, pilot, account_id):
        self.pilot, self.account_id = pilot, account_id

    def receive(self, request):
        return self.pilot.ingest(self.account_id, request)

    def reconcile_delivery(self, request):
        return self.pilot.delivery(self.account_id, request)


class PilotWebhook(TwilioWebhook):
    """Reuse the existing bounded form parser, fixed URL and signature dispatch."""

    def __init__(self, adapter, pilot, account_id):
        self._channel = _Channel(pilot, account_id)
        self._inbound_url, self._delivery_url = adapter._inbound_url, adapter._delivery_url
        self._inbound_path, self._delivery_path = (
            urlsplit(self._inbound_url).path,
            urlsplit(self._delivery_url).path,
        )


class Application:
    def __init__(self, pilot, *, voice=None, runtime_instance=None, include_sms=True):
        self.routes = {}
        self.store = pilot.store
        self.voice = voice
        self.runtime_instance = runtime_instance
        for channel in getattr(pilot, "messages", {}).values():
            webhook = getattr(channel, "webhook", None)
            if webhook is not None:
                if webhook.path in self.routes:
                    raise ValueError("duplicate-webhook-route")
                self.routes[webhook.path] = webhook
        for account in pilot.store.accounts() if include_sms else ():
            if account.get("sms_provider") == "local":
                continue
            adapter = pilot.sms_adapter(account["id"])
            if account.get("sms_provider", "twilio") == "bandwidth":
                from .bandwidth import BandwidthWebhook

                webhook = BandwidthWebhook(adapter, pilot, account["id"])
                if webhook.path in self.routes:
                    raise ValueError("duplicate-webhook-route")
                self.routes[webhook.path] = webhook
                continue
            webhook = PilotWebhook(adapter, pilot, account["id"])
            for path in (webhook._inbound_path, webhook._delivery_path):
                if path in self.routes:
                    raise ValueError("duplicate-webhook-route")
                self.routes[path] = webhook

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path == "/health" and environ.get("REQUEST_METHOD") == "GET":
            body = json.dumps(
                {
                    "service": "vance-pilot",
                    "webhook": "ready",
                    "worker": self.store.worker_status(),
                    "live_acceptance": "unverified",
                    **({"runtime_instance": self.runtime_instance} if self.runtime_instance else {}),
                }
            ).encode()
            start_response(
                "200 OK",
                [
                    ("Content-Type", "application/json"),
                    ("Cache-Control", "no-store"),
                    ("Content-Length", str(len(body))),
                ],
            )
            return [body]
        if path in self.routes:
            return self.routes[path](environ, start_response)
        if path.startswith("/voice/") and self.voice is not None:
            return self.voice.application(environ, start_response)
        start_response("404 Not Found", [("Content-Length", "0")])
        return []


class WebhookIngress:
    """Dedicated tunnel target: exact registered webhook POST routes only."""

    def __init__(self, application):
        self.routes = dict(application.routes)

    def __call__(self, environ, start_response):
        route = self.routes.get(environ.get("PATH_INFO", ""))
        if (
            route is None
            or environ.get("REQUEST_METHOD") != "POST"
            or environ.get("QUERY_STRING", "")
            or environ.get("SCRIPT_NAME", "")
        ):
            start_response("404 Not Found", [("Content-Length", "0"), ("Cache-Control", "no-store")])
            return []
        return route(environ, start_response)
