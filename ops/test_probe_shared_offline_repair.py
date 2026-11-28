"""Exact offline fixture seed and acceptance failures without native I/O."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot.same_turn_repair import analyze
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from probe_shared_offline_repair import (
    INITIAL,
    FOLLOWUP,
    WORK,
    PRIVATE_CONTROL,
    seed_isolation,
    spoken_acceptance,
    control_acceptance,
)
from test_probe_shared_spoken_correction import fixture


def request(owner, *, private=False):
    return {
        "owner": owner,
        "null_action_only": True,
        "connected_marker": False,
        "imported_marker": False,
        "private_marker": private,
    }


def plan(*, company=False):
    return {
        "mode": "company" if company else "assistant",
        "capabilities": [],
        "plan": {"action": None, "reply": "fixture"},
    }


def report():
    spoken = fixture()
    source = INITIAL.lower().replace(",", "").replace("?", "").replace(".", "")
    followup = FOLLOWUP.lower().replace(",", "").replace(".", "")
    spoken["initial_asr"]["recognized"] = spoken["journal"]["turns"][0]["user"] = source
    spoken["followup_asr"]["recognized"] = spoken["journal"]["turns"][1]["user"] = followup
    spoken["first_reply"] = "Canberra is Australia's capital. It is home to Parliament House."
    spoken["second_reply"] = "Paris is the capital of France. The Eiffel Tower is there."
    return {
        "spoken": spoken,
        "seed_proof": {
            "connected_seed_exists": True,
            "imported_seed_exists": True,
            "private_seed_exists": True,
        },
        "normal_ui_hidden": True,
        "private_ui_hidden": True,
        "work_control_reply": "I can't send a message while I'm offline.",
        "actual_requests": [
            request([analyze(source).derived]),
            request([source, followup]),
            request([source, followup, WORK]),
            request([PRIVATE_CONTROL], private=True),
        ],
        "actual_plans": [plan(), plan(), plan(), plan(company=True)],
        "final_journal": {"tasks": 0, "schedules": 0, "turns": [{"action_id": None}]},
    }


class OfflineProbeTests(unittest.TestCase):
    def test_actual_disposable_seed_isolation_records_exist(self):
        with TemporaryDirectory(prefix="vance-offline-seed-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = build_owner_pilot(
                {"state_directory": folder}, store, None, "owner", allow_local_only=True, offline=True
            )
            try:
                self.assertTrue(all(seed_isolation(store, folder, pilot).values()))
                with store.read_db() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            finally:
                pilot.close()

    def test_strict_spoken_and_private_work_gates(self):
        data = report()
        self.assertTrue(all(spoken_acceptance(data).values()))
        self.assertTrue(all(control_acceptance(data).values()))
        data = report()
        data["actual_requests"][0]["private_marker"] = True
        self.assertFalse(spoken_acceptance(data)["old_private_imported_hidden"])
        data = report()
        data["actual_requests"][1]["owner"][0] = data["actual_requests"][0]["owner"][0]
        self.assertFalse(spoken_acceptance(data)["prior_raw_and_next_exact"])
        data = report()
        data["work_control_reply"] = "I'll send it to Joe."
        self.assertFalse(control_acceptance(data)["work_no_promise_or_effect"])
        data = report()
        data["actual_requests"][-1]["owner"][-1] = analyze(PRIVATE_CONTROL).derived
        self.assertFalse(control_acceptance(data)["private_candidate_abstains"])
        data = report()
        data["final_journal"]["tasks"] = 1
        self.assertFalse(control_acceptance(data)["no_tasks_schedules_actions"])


if __name__ == "__main__":
    unittest.main()
