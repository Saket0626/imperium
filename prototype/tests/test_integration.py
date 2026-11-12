import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class CommandIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cwd = Path(__file__).resolve().parent.parent

    def command(self, *args, code=0):
        result = subprocess.run([sys.executable, "-m", "imperium.cli", "--state", str(self.root), *args],
                                cwd=self.cwd, text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def booking(self):
        self.command("grant", "booking", "booking-fixture")
        return self.command("prepare", "--venue", "Synthetic Cafe", "--date", "2030-06-12",
                            "--time", "18:00", "--timezone", "America/Chicago", "--party-size", "2",
                            "--grant", "booking")["id"]

    def witness_count(self):
        with closing(sqlite3.connect(self.root / "simulated-provider.sqlite3")) as db:
            return db.execute("SELECT count(*) FROM effects").fetchone()[0]

    def test_restart_cli_task_can_commit_once_and_refuses_replay(self):
        operation = self.booking()
        self.assertEqual(self.witness_count(), 0)
        self.command("admit", operation)
        issued = self.command("issue", operation)
        self.assertEqual(issued["receipt"]["operation"], operation)
        self.command("issue", operation, code=2)
        self.assertEqual(self.command("show", operation)["outcome"], "committed-witness")
        self.assertEqual(self.witness_count(), 1)

    def test_completed_revoke_across_processes_has_no_effect(self):
        operation = self.booking()
        self.command("admit", operation)
        self.assertEqual(self.command("revoke", "booking")["state"], "applied")
        result = self.command("issue", operation)
        self.assertEqual(result["outcome"], "pre-issue-rejected:revoked")
        self.assertEqual(self.witness_count(), 0)

    def test_source_identity_and_new_grant_do_not_restore_old_admission(self):
        self.command("load-syllabus", code=2)
        self.command("grant", "syllabus", "source-fixture")
        self.command("load-syllabus")
        plan = self.command("plan")
        self.assertEqual(plan["value"], "Friday")
        self.assertEqual(plan["citation"]["source_id"], "fixture:syllabus")
        self.command("plan", "ungranted-identical-name", code=2)
        self.command("revoke", "syllabus")
        self.command("plan", code=2)
        self.command("grant", "syllabus", "source-fixture")
        self.command("plan", code=2)
        self.command("load-syllabus")
        self.assertEqual(self.command("plan")["status"], "supported")

    def test_memory_survives_processes_without_reviving_forgotten_fact(self):
        for key in ("keep", "forget"):
            self.command("grant", key, "memory-fixture")
            self.command("remember", key, "synthetic:" + key, "--grant", key)
        self.assertEqual(len(self.command("recall")), 2)
        self.assertEqual(self.command("forget", "forget")["purge"], "not-run")
        self.assertEqual(self.command("recall"), [{"id": "keep", "value": "synthetic:keep"}])


if __name__ == "__main__":
    unittest.main()
