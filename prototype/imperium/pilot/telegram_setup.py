"""Explicit owner-local pairing for a dedicated free Telegram bot.

No bot creation, webhook change, public listener, message send or charge.
The operator opens a one-time private bot link on the authorized phone/app;
only the authenticated provider's exact challenge reply can be reviewed and
CAS-published. Existing owner phone provisioning is still required.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken

from .contracts import ProviderError
from .telegram_transport import TelegramAPI, TOKEN, OwnerRoute, positive_id


PAIR_SECONDS = 300
MAX_GRANT_DAYS = 30
USERNAME = re.compile(r"[A-Za-z0-9_]{5,32}\Z")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def token_digest(token):
    return sha256(token.encode("ascii")).hexdigest()


def owner(store, account_id):
    account = store.account(account_id)
    if not account["enabled"] or not account["provisioned"] or account["sms_provider"] == "local":
        raise ProviderError("telegram-owner-route-unavailable")
    return account


class TelegramGrantStore:
    """Current-user-protected metadata; the bot token itself remains outside SQLite."""

    def __init__(self, store, key):
        self.store = store
        try:
            self.fernet = Fernet(key.encode("ascii") if isinstance(key, str) else key)
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError("telegram-grant-key-invalid") from None
        with store.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS telegram_grants(account_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,account_epoch INTEGER NOT NULL,payload BLOB)"
            )

    def revision(self, account_id):
        with self.store.read_db() as db:
            row = db.execute(
                "SELECT revision FROM telegram_grants WHERE account_id=?", (account_id,)
            ).fetchone()
        return row[0] if row else 0

    def load(self, account_id, token):
        if type(token) is not str or not TOKEN.fullmatch(token):
            return None
        with self.store.read_db() as db:
            row = db.execute(
                "SELECT g.*,a.epoch,a.enabled,a.provisioned FROM telegram_grants g JOIN accounts a ON a.id=g.account_id WHERE g.account_id=?",
                (account_id,),
            ).fetchone()
        if (
            row is None
            or row["payload"] is None
            or not row["enabled"]
            or not row["provisioned"]
            or row["account_epoch"] != row["epoch"]
        ):
            return None
        try:
            fields = json.loads(self.fernet.decrypt(row["payload"]))
            if set(fields) != {
                "bot_id",
                "user_id",
                "chat_id",
                "input_since",
                "expires_at",
                "token_sha256",
                "account_id",
                "account_epoch",
                "revision",
            }:
                return None
            if (
                fields["token_sha256"] != token_digest(token)
                or fields["account_id"] != account_id
                or fields["account_epoch"] != row["account_epoch"]
                or fields["revision"] != row["revision"]
                or int(token.split(":", 1)[0]) != fields["bot_id"]
            ):
                return None
            route = OwnerRoute(
                fields["bot_id"],
                fields["user_id"],
                fields["chat_id"],
                row["revision"],
                fields["input_since"],
                fields["expires_at"],
            )
            return route if route.active(self.store.clock()) else None
        except (InvalidToken, ValueError, TypeError, KeyError, UnicodeError):
            return None

    def publish(self, account_id, expected_revision, expected_epoch, candidate, token, expires_at):
        now = self.store.clock()
        if (
            type(expected_revision) is not int
            or expected_revision < 0
            or type(expires_at) not in (int, float)
            or not math.isfinite(expires_at)
            or not now < expires_at <= now + MAX_GRANT_DAYS * 86400
        ):
            raise ProviderError("telegram-grant-expiry-invalid")
        route = OwnerRoute(
            candidate.bot_id,
            candidate.user_id,
            candidate.chat_id,
            expected_revision + 1,
            max(now, candidate.sent_at),
            expires_at,
        )
        if not TOKEN.fullmatch(token) or int(token.split(":", 1)[0]) != route.bot_id:
            raise ProviderError("telegram-bot-credential-invalid")
        encrypted = self.fernet.encrypt(
            canonical(
                {
                    "bot_id": route.bot_id,
                    "user_id": route.user_id,
                    "chat_id": route.chat_id,
                    "input_since": route.input_since,
                    "expires_at": route.expires_at,
                    "token_sha256": token_digest(token),
                    "account_id": account_id,
                    "account_epoch": expected_epoch,
                    "revision": route.revision,
                }
            )
        )
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT epoch,enabled,provisioned,sms_provider FROM accounts WHERE id=?", (account_id,)
            ).fetchone()
            old = db.execute(
                "SELECT revision FROM telegram_grants WHERE account_id=?", (account_id,)
            ).fetchone()
            if (
                row is None
                or row["sms_provider"] == "local"
                or not row["enabled"]
                or not row["provisioned"]
                or row["epoch"] != expected_epoch
                or (old[0] if old else 0) != expected_revision
            ):
                raise ProviderError("telegram-grant-review-stale")
            db.execute(
                "INSERT INTO telegram_grants(account_id,revision,account_epoch,payload) VALUES(?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET revision=excluded.revision,account_epoch=excluded.account_epoch,payload=excluded.payload",
                (account_id, route.revision, expected_epoch, encrypted),
            )
        return route

    def revoke(self, account_id, expected_revision):
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE telegram_grants SET revision=revision+1,payload=NULL WHERE account_id=? AND revision=? AND payload IS NOT NULL",
                (account_id, expected_revision),
            ).rowcount
        return bool(changed)


@dataclass(frozen=True)
class PairCandidate:
    bot_id: int
    user_id: int
    chat_id: int
    message_id: int
    sent_at: int


class Pairing:
    """One expiring challenge, no offset acknowledgement or unrelated text retention."""

    def __init__(self, bot_id, token, *, current, clock=time.time, session=None):
        self.clock, self.current = clock, current
        self.started, self.expires = clock(), clock() + PAIR_SECONDS
        self.nonce = secrets.token_urlsafe(24)
        self.api = TelegramAPI(bot_id, token, session=session, clock=clock, active=self.active)
        self.bot_id, self._token = bot_id, token
        self.username = None
        self.candidate = None
        self.closed = False

    def active(self):
        return not self.closed and self.clock() < self.expires and self.current()

    def start(self):
        if not self.active() or self.username is not None:
            raise ProviderError("telegram-pairing-unavailable")
        response = self.api.verify_polling()
        username = response.get("username")
        if type(username) is not str or not USERNAME.fullmatch(username):
            raise ProviderError("telegram-bot-username-unverified")
        self.username = username
        return f"https://t.me/{username}?start={self.nonce}"

    def poll(self, *, wait=10):
        if not self.active() or self.username is None or type(wait) is not int or not 0 <= wait <= 15:
            raise ProviderError("telegram-pairing-unavailable")
        result = self.api._call(
            "getUpdates", {"timeout": wait, "limit": 30, "allowed_updates": ["message"]}, wait=wait
        )
        if type(result) is not list or len(result) > 30:
            raise ProviderError("telegram-pairing-input-invalid")
        matches = []
        for update in result:
            if type(update) is not dict or not positive_id(update.get("update_id")):
                raise ProviderError("telegram-pairing-input-invalid")
            message = update.get("message")
            if type(message) is not dict or message.get("text") != "/start " + self.nonce:
                continue
            chat, sender = message.get("chat"), message.get("from")
            if (
                type(chat) is not dict
                or type(sender) is not dict
                or chat.get("type") != "private"
                or sender.get("is_bot") is not False
                or not positive_id(chat.get("id"))
                or not positive_id(sender.get("id"))
                or sender.get("id") != chat["id"]
                or chat["id"] == self.bot_id
                or not positive_id(message.get("message_id"))
                or type(message.get("date")) is not int
                or not self.started < message["date"] <= self.clock() + 30
                or any(
                    key in message
                    for key in (
                        "forward_origin",
                        "forward_date",
                        "via_bot",
                        "sender_chat",
                        "business_connection_id",
                    )
                )
            ):
                continue
            matches.append(
                PairCandidate(self.bot_id, chat["id"], chat["id"], message["message_id"], message["date"])
            )
        if not self.active():
            raise ProviderError("telegram-pairing-unavailable")
        identities = {match.user_id for match in matches}
        if self.candidate is not None:
            identities.add(self.candidate.user_id)
        if len(identities) > 1:
            self.close()
            raise ProviderError("telegram-pairing-ambiguous")
        if matches and self.candidate is None:
            self.candidate = min(matches, key=lambda item: item.message_id)
        return self.candidate

    def review(self, account_id, revision, epoch, expires_at):
        if not self.active() or self.candidate is None:
            raise ProviderError("telegram-pairing-not-verified")
        return sha256(
            canonical(
                {
                    "account": account_id,
                    "revision": revision,
                    "epoch": epoch,
                    "expires_at": expires_at,
                    "bot": self.bot_id,
                    "chat": self.candidate.chat_id,
                    "message": self.candidate.message_id,
                    "challenge": self.nonce,
                    "token": token_digest(self._token),
                }
            )
        ).hexdigest()

    def confirm(self, manager, account_id, revision, epoch, expires_at, phrase):
        expected = self.review(account_id, revision, epoch, expires_at)
        if type(phrase) is not str or not secrets.compare_digest(phrase, "LINK " + expected):
            raise ProviderError("telegram-pairing-confirmation-mismatch")
        self.api.verify_polling()
        self.poll(wait=0)  # Recheck for a conflicting candidate before the CAS.
        if not self.active() or self.review(account_id, revision, epoch, expires_at) != expected:
            raise ProviderError("telegram-pairing-review-stale")
        assert self.candidate is not None
        try:
            return manager.publish(account_id, revision, epoch, self.candidate, self._token, expires_at)
        finally:
            self.close()

    def close(self):
        self.closed = True
        self.api.close()


def _local_token_and_key():
    token = os.environ.get("VANCE_TELEGRAM_BOT_TOKEN")
    key = os.environ.get("VANCE_TELEGRAM_ENCRYPTION_KEY")
    if not token or not TOKEN.fullmatch(token) or not key:
        raise ProviderError("telegram-protected-configuration-required")
    return token, key


def pair_owner(
    store, manager, account_id, token, bot_id, *, days=7, replace=False, read=input, write=print, session=None
):
    account = owner(store, account_id)
    revision = manager.revision(account_id)
    epoch = account["epoch"]
    if revision and not replace:
        raise ProviderError("telegram-explicit-replacement-required")
    if type(days) is not int or not 1 <= days <= MAX_GRANT_DAYS:
        raise ProviderError("telegram-grant-expiry-invalid")

    def current():
        try:
            return owner(store, account_id)["epoch"] == epoch and manager.revision(account_id) == revision
        except (ProviderError, ValueError, OSError):
            return False

    pairing = Pairing(bot_id, token, current=current, clock=store.clock, session=session)
    try:
        link = pairing.start()
        write("Open this private one-time link on the owner device using the dedicated bot:")
        write(link)
        write("Tap Start. No message is sent by VANCE during pairing. The challenge expires in five minutes.")
        candidate = None
        while pairing.active() and candidate is None:
            candidate = pairing.poll(wait=10)
            if candidate is None:
                time.sleep(0.5)
        if candidate is None:
            raise ProviderError("telegram-pairing-timeout")
        expires_at = store.clock() + days * 86400
        proof = pairing.review(account_id, revision, epoch, expires_at)
        write(
            f"Review only this private owner route: bot {candidate.bot_id}, owner chat {candidate.chat_id}, local admission {days} day(s)."
        )
        write("Type LINK " + proof + " to save; anything else cancels.")
        return pairing.confirm(manager, account_id, revision, epoch, expires_at, read())
    finally:
        pairing.close()


def run_owner(
    config,
    store,
    manager,
    account_id,
    token,
    *,
    minutes=15,
    build_pilot=None,
    session=None,
    clock=time.monotonic,
):
    from urllib.parse import urlsplit
    from .config import build
    from .telegram_channel import TelegramChannel
    from .telegram_transport import TelegramBotTransport

    if type(minutes) is not int or not 1 <= minutes <= 30:
        raise ProviderError("telegram-run-duration-invalid")
    route = manager.load(account_id, token)
    if route is None:
        raise ProviderError("telegram-route-not-admitted")
    account = owner(store, account_id)
    endpoint = urlsplit(config.get("reasoning", {}).get("endpoint", ""))
    if (
        endpoint.scheme != "http"
        or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}
        or endpoint.username is not None
    ):
        raise ProviderError("telegram-local-model-required")
    if build_pilot is None:
        from .model_runtime import model_health, read_model_runtime

        if read_model_runtime(config) is None or not model_health(config).get("ready"):
            raise ProviderError("telegram-local-model-unverified")
    # Reuse the same executor and configured narrow provider grants. Disable
    # every carrier fallback, and claim only the exact Telegram route. No
    # scheduling tick, public server, or old unbound work is started.
    pilot = (build_pilot or build)(config)
    try:
        if Path(pilot.store.path).resolve() != Path(store.path).resolve():
            raise ProviderError("telegram-owner-store-mismatch")
        if callable(getattr(pilot.sms_adapter, "close", None)):
            pilot.sms_adapter.close()
        pilot.sms_adapter = None
        if pilot.messages:
            raise ProviderError("telegram-other-native-route-active")
        client = TelegramBotTransport(route, token, session=session, clock=store.clock)
        channel = TelegramChannel(
            pilot.store,
            account_id,
            account["owner"],
            client,
            authorized=lambda value: manager.load(account_id, token) == value,
        )
        pilot.messages = {account_id: channel}
        deadline = clock() + minutes * 60
        while clock() < deadline and channel.binding() is not None:
            for _ in range(8):
                if clock() >= deadline or not pilot.run_telegram_once(account_id):
                    break
            if clock() >= deadline or channel.binding() is None:
                break
            pacing = channel.pending_pacing_delay()
            if pacing is not None and 0 < pacing <= 1.2:
                time.sleep(min(pacing, max(0, deadline - clock())))
                continue
            channel.poll_once(wait=5)
            # Even an unexpectedly immediate empty provider response cannot
            # cause an unbounded busy polling loop.
            time.sleep(0.25)
    finally:
        pilot.close()


def main(argv=None):
    import argparse
    import sys
    from .config import read_config
    from .store import Store
    from .supervision import RuntimeLock, runtime_directory

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    pair = sub.add_parser("pair")
    pair.add_argument("--bot-id", required=True, type=int)
    pair.add_argument("--days", type=int, default=7)
    pair.add_argument("--replace", action="store_true")
    run = sub.add_parser("run")
    run.add_argument("--minutes", type=int, default=15)
    sub.add_parser("revoke")
    args = parser.parse_args(argv)
    lock = None
    try:
        if args.command in {"pair", "revoke"} and not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ProviderError("telegram-private-terminal-required")
        config = read_config(args.config)
        database = Path(config["state_directory"]) / "pilot.sqlite3"
        if not database.is_file():
            raise ProviderError("telegram-owner-store-missing")
        lock = RuntimeLock(runtime_directory(config) / "worker.lock")
        if not lock.claim():
            raise ProviderError("telegram-existing-worker-active")
        store = Store(database)
        if args.command == "revoke":
            key = os.environ.get("VANCE_TELEGRAM_ENCRYPTION_KEY")
            if not key:
                raise ProviderError("telegram-protected-configuration-required")
            manager = TelegramGrantStore(store, key)
            if input("Type REMOVE TELEGRAM to revoke this local route: ") != "REMOVE TELEGRAM":
                raise ProviderError("telegram-removal-cancelled")
            if not manager.revoke(args.account, manager.revision(args.account)):
                raise ProviderError("telegram-removal-unverified")
            print(
                "Local Telegram grant revoked. Existing external effects and provider credentials are separate."
            )
        else:
            token, key = _local_token_and_key()
            manager = TelegramGrantStore(store, key)
            if args.command == "pair":
                pair_owner(
                    store, manager, args.account, token, args.bot_id, days=args.days, replace=args.replace
                )
                print("Private owner route saved. No live conversation or delivery has been verified.")
            else:
                print(
                    "Starting only the bounded, authenticated Telegram fallback. Ctrl+C to stop; no SMS/RCS or public listener."
                )
                run_owner(config, store, manager, args.account, token, minutes=args.minutes)
        return 0
    except KeyboardInterrupt:
        return 130
    except (ProviderError, ValueError, OSError, KeyError):
        # Not even exception text may contain a provider URL or secret.
        print(
            "Telegram setup/runtime could not complete. Check protected configuration, exact consent and current route.",
            file=sys.stderr,
        )
        return 1
    finally:
        if lock is not None:
            lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
