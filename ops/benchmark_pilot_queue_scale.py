"""Synthetic multi-owner SQLite queue benchmark, no model/provider activity."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
from statistics import median
from threading import Lock
import time

from imperium.pilot.store import Store, identity

INDEX = "CREATE INDEX IF NOT EXISTS tasks_account_state_due ON tasks(account_id,state,due)"


def timed(fn):
    start = time.perf_counter()
    value = fn()
    return value, (time.perf_counter() - start) * 1000


def stats(values):
    return {
        "n": len(values),
        "median_ms": round(median(values), 3),
        "p95_ms": round(sorted(values)[max(0, (95 * len(values) + 99) // 100 - 1)], 3),
    }


def seed(path, accounts, turns, history):
    store = Store(path)
    ids = [f"fixture-{n:04}" for n in range(accounts)]
    for n, account in enumerate(ids):
        store.register(account, f"+1202555{n:04}", f"+1202556{n:04}", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned(account, verified=True)
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1")
        now = store.clock()
        # Historical terminal rows are synthetic fixture journal ballast,
        # never claimed or labeled as actual work. Actual new intake below.
        db.executemany(
            "INSERT INTO tasks(id,account_id,kind,args,state,due,created,expires,epoch,error) "
            "VALUES(?,?,?,'{}','failed',?,?,?,?,?)",
            (
                (
                    identity(a, "scale-history", str(i)),
                    a,
                    "conversation",
                    now - 7200,
                    now - 7200,
                    now - 3600,
                    0,
                    "synthetic-history",
                )
                for a in ids
                for i in range(history)
            ),
        )
    accepted = {}
    intake = []
    for turn in range(turns):
        for account in ids:
            event = f"fixture-{account}-{turn}"
            text = f"Test turn {turn}"
            result, ms = timed(lambda: store.receive(account, event, text))
            assert result == "accepted", result
            assert store.receive(account, event, text) == "duplicate"
            assert store.receive(account, event, text + " changed") == "refused"
            accepted[identity(account, "conversation", event)] = (account, turn)
            intake.append(ms)
    return ids, accepted, stats(intake)


def clone(source, destination):
    with sqlite3.connect(source) as old, sqlite3.connect(destination) as new:
        old.backup(new)


def execute(path, accounts, accepted, index, workers):
    store = Store(path)
    if index:
        with store.db() as db:
            db.execute(INDEX)
    # Representative account-owned journal status projection: no provider.
    status = []
    with store.read_db() as db:
        query = "SELECT id,state,due FROM tasks WHERE account_id=? AND state IN ('waiting','running') ORDER BY due LIMIT 16"
        plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + query, (accounts[0],))]
        for _ in range(3):
            for owner in accounts:
                rows, ms = timed(lambda: db.execute(query, (owner,)).fetchall())
                assert rows
                status.append(ms)
    lock = Lock()
    finished = set()
    active = set()
    counts = Counter()
    claims = []
    errors = []
    start = time.perf_counter()

    def worker():
        while True:
            with lock:
                if len(finished) == len(accepted) or errors:
                    return
            task, ms = timed(store.claim)
            if task is None:
                if time.perf_counter() - start > 120:
                    with lock:
                        errors.append("no task progress")
                    return
                time.sleep(0.01)
                continue
            key, owner = task["id"], task["account_id"]
            with lock:
                assert key in accepted and accepted[key][0] == owner
                assert key not in finished and owner not in active
                active.add(owner)
                claims.append(ms)
            # Terminal pure fixture result, no carrier/model/proposal.
            with lock:
                active.remove(owner)
            assert store.finish(task, "failed", error="synthetic-scale-fixture")
            with lock:
                assert key not in finished
                finished.add(key)
                counts[owner] += 1

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker) for _ in range(workers)]
        for future in futures:
            future.result(timeout=150)
    elapsed = time.perf_counter() - start
    with store.read_db() as db:
        waiting = db.execute("SELECT count(*) FROM tasks WHERE state IN ('waiting','running')").fetchone()[0]
        wrong = db.execute(
            "SELECT count(*) FROM tasks WHERE error='synthetic-scale-fixture' AND attempts!=1"
        ).fetchone()[0]
    assert not errors and len(finished) == len(accepted) and not waiting and not wrong
    assert len(counts) == len(accounts) and all(
        count == len(accepted) // len(accounts) for count in counts.values()
    )
    return {
        "index": index,
        "tasks": len(finished),
        "workers": workers,
        "elapsed_s": round(elapsed, 3),
        "tasks_per_s": round(len(finished) / elapsed, 2),
        "claim": stats(claims),
        "account_status": stats(status),
        "query_plan": plan,
        "duplicate_or_wrong_account": 0,
        "remaining_waiting_or_running": waiting,
    }


def run(output, accounts=64, turns=4, history=150, workers=4):
    output.mkdir(parents=True, exist_ok=False)
    source = output / "seed.sqlite3"
    owners, accepted, intake = seed(source, accounts, turns, history)
    rows = []
    for i, index in enumerate((False, True, True, False)):
        path = output / f"run-{i}.sqlite3"
        clone(source, path)
        row = execute(path, owners, accepted, index, workers)
        rows.append(row)
        print(json.dumps(row), flush=True)
    report = {
        "complete": True,
        "spend": 0,
        "external_calls": 0,
        "model_calls": 0,
        "evidence": "real local SQLite Store registration/intake/duplicate/claim/terminal fixture; historical ballast synthetic",
        "accounts": accounts,
        "new_turns": len(accepted),
        "historical_rows": accounts * history,
        "intake": intake,
        "runs": rows,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    run(a.output)
