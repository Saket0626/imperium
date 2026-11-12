"""Separate installed-Python processes exercise the explicit review CLI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

from imperium.broker import Broker
from tests.test_reviewed_controls import HUMAN


class ReviewedCLITests(unittest.TestCase):
    def test_persistent_admit_inspect_plan_forget_and_duplicate_json_refusal(self):
        with tempfile.TemporaryDirectory(prefix='imperium-reviewed-cli-') as state:
            broker=Broker(state)
            broker.grant('review-course','source-fixture')
            quote='Synthetic essay due December 3.'
            broker.register_source('fixture:review',quote.encode(),'v1','review-course')
            snap=broker.source_snapshot('fixture:review')
            cite=dict(source_id=snap.source_id,revision=snap.revision,sha256=snap.sha256,
                grant_generation=snap.generation,start=0,end=len(snap.content),offset_basis='utf8-bytes')
            identity=str(uuid.uuid4())
            def run(*args, expected=0):
                proc=subprocess.run([sys.executable,'-m','imperium.cli','--state',state,*args],
                    cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,timeout=10)
                self.assertEqual(proc.returncode,expected,proc.stderr)
                return json.loads(proc.stdout)
            args=('review-admit','--id',identity,'--citation',json.dumps(cite),'--quote',quote,'--human',json.dumps(HUMAN))
            self.assertEqual(run(*args)['standing'],'human-admitted-planning')
            self.assertTrue(run(*args)['idempotent'])
            self.assertNotIn(quote,str(run('review-inspect')))
            self.assertEqual(run('review-read','--id',identity)['rows'][0]['quote'],quote)
            result=run('review-propose','--id',identity,'--now','2030-12-03T14:00:00Z','--until','2030-12-03T18:00:00Z')
            self.assertEqual(len(result['proposal']['blocks']),1)
            bad=run('review-admit','--id',str(uuid.uuid4()),'--citation','{"source_id":"x","source_id":"y"}',
                '--quote',quote,'--human',json.dumps(HUMAN),expected=2)
            self.assertEqual(bad['reason'],'review JSON')
            run('review-forget','--id',identity)
            self.assertEqual(run('review-read','--id',identity)['rows'],[])
            self.assertEqual(run('review-inspect')['items'][0]['forgotten'],1)
            self.assertEqual(run('recall'),[])
            self.assertEqual(broker.effects(),[])
