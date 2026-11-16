"""Local owner management and independently supervised service entry points."""

import argparse
import json
from pathlib import Path
import signal
import sys
import threading
import time

from .config import build, diagnostics, read_config, secret, twilio_client
from .service import Application
from .store import Store


def parser():
    command = argparse.ArgumentParser(prog="vance")
    command.add_argument("--config", default="pilot.local.json")
    sub = command.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    register = sub.add_parser("account-add")
    register.add_argument("account")
    register.add_argument("--owner", required=True)
    register.add_argument("--number", required=True)
    register.add_argument("--provider-account", required=True)
    register.add_argument("--timezone", required=True)
    for name in ("link", "verify-number", "status", "google-connect", "google-revoke"):
        sub.add_parser(name).add_argument("account")
    preferences = sub.add_parser("preferences")
    preferences.add_argument("account")
    preferences.add_argument("--set", dest="update", help="JSON object of owner preferences")
    grant = sub.add_parser("grant")
    grant.add_argument("account")
    grant.add_argument("capability")
    grant.add_argument("--constraints", default="{}", help="JSON of exact field values or allow-lists")
    grant.add_argument("--hours", type=float, default=24)
    revoke = sub.add_parser("revoke")
    revoke.add_argument("account")
    revoke.add_argument("capability")
    reconcile = sub.add_parser("reconcile")
    reconcile.add_argument("account")
    reconcile.add_argument("task")
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8787)
    worker = sub.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    return command


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        config = read_config(args.config)
        state = Path(config["state_directory"])
        store = Store(state / "pilot.sqlite3")
        if args.command == "doctor":
            print(json.dumps(diagnostics(config), indent=2))
        elif args.command == "account-add":
            store.register(args.account, args.owner, args.number, args.provider_account, args.timezone)
            print("Account registered; number provisioning and phone-possession verification still required.")
        elif args.command == "verify-number":
            account = store.account(args.account)
            provider = config["twilio"][args.account]
            if provider["account_sid"] != account["provider_account"]:
                raise ValueError("provider-account-mismatch")
            rows = twilio_client(provider).incoming_phone_numbers.list(
                phone_number=account["number"], limit=2
            )
            verified = (
                len(rows) == 1
                and rows[0].account_sid == provider["account_sid"]
                and rows[0].phone_number == account["number"]
                and rows[0].capabilities.get("sms") is True
            )
            store.set_provisioned(args.account, verified=verified)
            print(
                "Dedicated number ownership/SMS capability verified."
                if verified
                else "Number verification failed."
            )
            return 0 if verified else 2
        elif args.command == "link":
            account = store.account(args.account)
            if not account["provisioned"]:
                raise ValueError("verify-number-first")
            print(
                "From your configured owner phone, send this to your configured Vance number within 10 minutes:"
            )
            print(store.begin_link(args.account))
        elif args.command == "status":
            print(json.dumps(store.status(args.account), indent=2))
        elif args.command == "preferences":
            if args.update:
                from .policy import contact_decision

                update = json.loads(args.update)
                prefs = store.account(args.account)["preferences"] | update
                decision = contact_decision(prefs, time.time())
                if decision["reason"] == "invalid-policy":
                    raise ValueError("invalid-preferences")
                store.set_preferences(args.account, update)
            print(json.dumps(store.account(args.account)["preferences"], indent=2))
        elif args.command == "grant":
            pilot = build(config)
            if args.capability not in pilot.capabilities or not 0 < args.hours <= 8760:
                raise ValueError("invalid-grant")
            store.grant(
                args.account, args.capability, json.loads(args.constraints), time.time() + args.hours * 3600
            )
            print("Standing permission recorded for the specified capability and constraints.")
        elif args.command == "revoke":
            store.revoke(args.account, args.capability)
            print("Permission revoked; pending work must satisfy the new permission revision.")
        elif args.command == "reconcile":
            pilot = build(config)
            task = store.task(args.task)
            account = store.account(args.account)
            if task["account_id"] != args.account or task["state"] != "uncertain" or task["kind"] != "action":
                raise ValueError("uncertain-connected-action-required")
            if pilot.connector is None or not account["enabled"] or task["epoch"] != account["epoch"]:
                raise ValueError("current-account-connection-required")

            def current():
                live = store.account(args.account)
                return bool(live["enabled"] and live["epoch"] == task["epoch"])

            with pilot.connected(args.account) as connector:
                evidence = connector.reconcile(
                    task["args"]["name"], task["args"]["arguments"], task["id"], current
                )
            with store.db() as db:
                db.execute(
                    "UPDATE tasks SET state='verified',result=?,error=NULL WHERE id=? AND state='uncertain'",
                    (json.dumps(evidence.as_dict()), task["id"]),
                )
            print(json.dumps(evidence.as_dict(), indent=2))
        elif args.command in ("google-connect", "google-revoke"):
            from .google import EncryptedTokenStore, authorize_google, revoke_google

            store.account(args.account)
            token_store = EncryptedTokenStore(
                state / "google", secret(config["google"], "encryption_key_env")
            )
            if args.command == "google-connect":
                store.revoke(args.account, "google")
                authorize_google(args.account, config["google"]["client_secrets_file"], token_store)
                print("Google connection saved. Tool permissions remain separate.")
            else:
                store.revoke(args.account, "google")
                print(json.dumps(revoke_google(args.account, token_store)))
        elif args.command == "serve":
            if args.host not in ("127.0.0.1", "::1", "localhost") and not config.get(
                "allow_public_bind", False
            ):
                raise ValueError("public-bind-not-authorized-in-config")
            from waitress import serve

            serve(
                Application(build(config)),
                host=args.host,
                port=args.port,
                threads=4,
                max_request_body_size=24576,
                channel_timeout=30,
            )
        elif args.command == "worker":
            pilot = build(config)
            stop = threading.Event()
            signal.signal(signal.SIGINT, lambda *_: stop.set())
            signal.signal(signal.SIGTERM, lambda *_: stop.set())
            while not stop.is_set():
                did_work = pilot.run_once()
                if args.once:
                    break
                if not did_work:
                    stop.wait(1)
        return 0
    except (ValueError, KeyError, OSError) as exc:
        # Only configuration categories from our code are shown. Paths/provider errors may contain data.
        print(
            "Vance could not start this operation ("
            + type(exc).__name__
            + "). Check configuration with doctor.",
            file=sys.stderr,
        )
        return 2
    except Exception as exc:
        from .contracts import ProviderError

        if isinstance(exc, ProviderError):
            print(
                "Provider operation: " + exc.code + (" (outcome uncertain)" if exc.uncertain else ""),
                file=sys.stderr,
            )
            return 2
        print("Vance operation failed; no completion is claimed. Check local activity.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
