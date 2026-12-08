"""Chat-initiated owner Google consent, outside the reasoner/tool boundary."""
import re
from pathlib import Path

from .contracts import ProviderError
from .google import authorize_google, publish_google_connection

_GMAIL = r"(?:my )?gmail(?: account| inbox)?"
_CALENDAR = r"(?:my )?(?:google )?calendar"
_GOOGLE_TARGET = (
    rf"(?:{_GMAIL} (?:and|&) {_CALENDAR}|{_CALENDAR} (?:and|&) {_GMAIL}|"
    rf"{_GMAIL}|(?:my )?google(?: account| calendar)?)"
)
_INTENT = re.compile(
    r"(?:please\s+)?(?:(?:can|could|would) you\s+)?"
    r"(?:connect|link|reconnect|set up|sign in to)\s+"
    rf"(?:to\s+)?{_GOOGLE_TARGET}"
    r"(?:\s+(?:to|with) vance)?(?:\s+please)?[.!?]*",
    re.I,
)


def requested(text):
    return isinstance(text, str) and bool(_INTENT.fullmatch(" ".join(text.split())))


def consent_error_message(code):
    """Plain-language, evidence-specific setup errors; never raw provider text."""
    return {
        "google-authorization-denied": "Google didn't grant access. No new connection was saved. You can continue without Google or try again.",
        "google-authorization-timeout": "Google sign-in timed out. No new connection was saved. Try again whenever you're ready.",
        "google-account-mismatch": "That's a different Google account from the one previously connected. Try again with the same account.",
        "google-identity-unverified": "I couldn't verify the Google account's identity. Please try signing in again.",
        "google-scopes-unverified": "I couldn't verify the permissions Google granted. No new connection was saved.",
        "google-offline-access-missing": "Google didn't grant the access needed to keep your account connected. You can try again.",
        "connection-changed": "The connection changed while you were signing in. No new connection was saved.",
    }.get(code, "I couldn't save a new Google connection. You can try again or carry on without it.")


class GoogleChatConsent:
    """Collect a verified grant in transient memory; publish only on the live host."""
    def __init__(self, store, tokens, owner, client, *, consent=authorize_google):
        self.store, self.tokens, self.owner = store, tokens, owner
        self.client = Path(client)
        self.consent = consent
        account = store.account(owner)
        if not account["enabled"] or not account["provisioned"] or account["sms_provider"] == "local":
            raise ProviderError("studio-google-owner-unavailable")
        if not self.client.is_absolute() or not self.client.is_file():
            raise ProviderError("studio-google-consent-not-configured")
        if store.google_connection_change(owner) is not None:
            raise ProviderError("google-connection-changing")
        self.epoch = account["epoch"]
        self.revision = tokens.revision(owner)
        self.previous = tokens.status(owner)
        if not self.previous.get("connected") and self.revision != 0 and tokens.revoked_revision(owner) != self.revision:
            raise ProviderError("studio-google-existing-identity-unavailable")
        self._record = None

    def collect(self):
        def stage(record, revision):
            if revision != self.revision:
                raise ProviderError("connection-changed")
            if self.previous.get("connected") and (
                record.get("subject") != self.previous["subject"]
                or str(record.get("email", "")).casefold() != self.previous["email"].casefold()
            ):
                raise ProviderError("google-account-mismatch")
            self._record = dict(record)

        self.consent(
            self.owner, self.client, self.tokens,
            expected_email=self.previous.get("email"), publish=stage,
        )
        if self._record is None:
            raise ProviderError("google-authorization-failed")

    def publish(self):
        record, self._record = self._record, None
        account = self.store.account(self.owner)
        if (
            record is None or not account["enabled"] or not account["provisioned"]
            or account["epoch"] != self.epoch or self.tokens.revision(self.owner) != self.revision
            or self.store.google_connection_change(self.owner) is not None
        ):
            raise ProviderError("connection-changed")
        publish_google_connection(self.store, self.tokens, self.owner, record, self.revision)
        result = self.tokens.status(self.owner)
        if not result.get("connected") or result["revision"] <= self.revision:
            raise ProviderError("studio-google-connect-unverified")
