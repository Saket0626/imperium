"""Explicit alternate owner Offline admission; no native/model/provider launch."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
import run_flash_voice_trial as trial


class AlternateOwnerOfflineTests(unittest.TestCase):
    def test_owner_arguments_are_paired_before_runtime(self):
        for args in (["--owner-config","unused.json"],["--owner-account","fixture"],
                     ["--owner-config","unused.json","--owner-account","invalid account"],["--prefer-warm-model"]):
            with patch.object(sys,"argv",["run_flash_voice_trial.py",*args]),redirect_stderr(StringIO()),self.assertRaises(SystemExit) as caught:
                trial.main()
            self.assertEqual(caught.exception.code,2)

    def test_owner_lab_requires_exact_provider_free_offline_and_local_reminders(self):
        with TemporaryDirectory() as directory:
            state=Path(directory)
            store=Store(state/"pilot.sqlite3")
            account="fixture-owner"
            store.register(account,"+13125550101","+13125550102","AC"+"1"*32,"America/Chicago")
            store.set_provisioned(account,verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id=?",(account,))
            generic=Pilot(store,reasoner=None,sms_adapter=None,capabilities={})
            self.addCleanup(generic.close)
            with self.assertRaisesRegex(ValueError,"flash-owner-offline-mode-invalid"):
                trial.TrialLab(generic,account,port=0,owner_offline=True)
            offline=build_owner_pilot({"state_directory":str(state)},store,None,account,
                                      offline=True,allow_local_only=True,daily_model_calls=0)
            self.addCleanup(offline.close)
            lab=trial.TrialLab(offline,account,port=0,owner_offline=True,local_reviews=True)
            self.assertTrue(lab.owner_offline and lab.local_reminders and not lab.external_reviews)
            self.assertIsNone(offline.connector)
            self.assertEqual(offline.external_capabilities,{})
            with self.assertRaisesRegex(ValueError,"flash-owner-offline-mode-invalid"):
                trial.TrialLab(offline,account,port=0,owner_offline=True,local_reviews=False)

    @unittest.skipUnless(sys.platform=="win32" and shutil.which("pwsh"),"Windows PowerShell required")
    def test_wrapper_plan_is_explicit_and_never_loads_owner(self):
        wrapper=Path(__file__).resolve().with_name("vance-flash-voice-trial.ps1")
        with TemporaryDirectory() as directory:
            config=Path(directory)/"synthetic-owner.json"
            config.write_text(json.dumps({"version":1,"state_directory":"never-opened"}),encoding="utf8")
            for opts,mode in (([],"disposable-local-experimental-voice"),
                              (["-OwnerConfig",str(config),"-OwnerAccount","fixture-owner"],"owner-offline-experimental-voice")):
                result=subprocess.run([shutil.which("pwsh"),"-NoProfile","-File",str(wrapper),"-PlanOnly",*opts],
                                      capture_output=True,text=True,timeout=15,check=True)
                plan=json.loads(result.stdout)
                self.assertEqual(plan["mode"],mode)
                self.assertEqual(plan["existingVerifiedWarmHostPreferred"],bool(opts))
                self.assertFalse(plan["ownerProfileLoaded"] or plan["providerWorkEnabled"] or plan["started"] or plan["normalVoiceChanged"])
                self.assertEqual(plan["spend"],0)


if __name__=="__main__":
    unittest.main()
