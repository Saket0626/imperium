"""Actual Windows DPAPI synthetic fixtures for local-only Hume readiness."""
from pathlib import Path
import json
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
LAUNCHER=ROOT/'ops/vance-hume-readiness.ps1'
EXPRESSION='VANCE_HUME_EXPRESSION_API_KEY'
DECISIONS='VANCE_HUME_AUDIO_DECISIONS_API_KEY'
PWSH=shutil.which('pwsh.exe') or shutil.which('pwsh')


@unittest.skipUnless(os.name=='nt' and PWSH, 'Windows PowerShell 7 CurrentUser DPAPI required')
class HumeReadinessLauncherTest(unittest.TestCase):
    def invoke(self,root,*args,ambient=None):
        env=os.environ.copy()
        env.pop(EXPRESSION,None)
        env.pop(DECISIONS,None)
        if ambient:
            env.update(ambient)
        result=subprocess.run([PWSH,'-NoProfile','-NonInteractive','-File',str(LAUNCHER),'-SecretDirectory',str(root),*args],env=env,cwd=ROOT,capture_output=True,text=True,timeout=25)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn('synthetic-expression-key',result.stdout+result.stderr)
        self.assertNotIn('synthetic ambient key',result.stdout+result.stderr)
        return json.loads(result.stdout)

    def seal(self,directory,name,secret):
        # Only test-authored literals, no real account credentials.
        if secret not in ('synthetic-expression-key','synthetic invalid decision key'):
            raise ValueError('fixture-literal-only')
        path=directory/(name.lower()+'.dpapi')
        env=os.environ.copy()
        env['VANCE_TEST_DPAPI_DEST']=str(path)
        env['VANCE_TEST_DPAPI_LITERAL']=secret
        command="$b=[Text.Encoding]::UTF8.GetBytes($env:VANCE_TEST_DPAPI_LITERAL); $p=[Security.Cryptography.ProtectedData]::Protect($b,[Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser); [IO.File]::WriteAllBytes($env:VANCE_TEST_DPAPI_DEST,$p); [Array]::Clear($b,0,$b.Length)"
        result=subprocess.run([PWSH,'-NoProfile','-NonInteractive','-Command',command],env=env,capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(path.is_file())

    def test_plan_and_no_keys(self):
        with TemporaryDirectory(prefix='vance-hume-readiness-fixture-') as tmp:
            directory=Path(tmp)
            report=self.invoke(directory,'-PlanOnly')
            self.assertIs(report['key_decryption'],False)
            self.assertEqual(report['products'],{'expression_measurement':False,'audio_decisions':False})
            report=self.invoke(directory)
            self.assertEqual({key:val['access'] for key,val in report['products'].items()},{'expression_measurement':'not-configured','audio_decisions':'not-configured'})
            self.assertEqual(report['provider_requests'],0)
            self.assertIs(report['audio_transmitted'],False)

    def test_independent_dpapi_and_exact_status(self):
        with TemporaryDirectory(prefix='vance-hume-readiness-fixture-') as tmp:
            directory=Path(tmp)
            self.seal(directory,EXPRESSION,'synthetic-expression-key')
            self.seal(directory,DECISIONS,'synthetic invalid decision key')
            report=self.invoke(directory,'-PlanOnly')
            self.assertEqual(report['products'],{'expression_measurement':True,'audio_decisions':True})
            self.assertIs(report['key_decryption'],False)
            report=self.invoke(directory)
            self.assertEqual(report['products']['expression_measurement']['access'],'configured-unchecked')
            self.assertEqual(report['products']['audio_decisions']['access'],'invalid-key-format')
            self.assertEqual(report['provider_requests'],0)
            self.assertIs(report['free_media_verified'],False)

    def test_ambient_and_bad_protected_file_never_reused(self):
        with TemporaryDirectory(prefix='vance-hume-readiness-fixture-') as tmp:
            directory=Path(tmp)
            self.seal(directory,EXPRESSION,'synthetic-expression-key')
            (directory/(DECISIONS.lower()+'.dpapi')).write_bytes(b'bad-dpapi')
            report=self.invoke(directory,ambient={EXPRESSION:'synthetic ambient key'})
            self.assertEqual(report['products']['expression_measurement']['access'],'ambient-key-not-loaded')
            self.assertEqual(report['products']['audio_decisions']['access'],'protected-value-unavailable')
            self.assertEqual(report['provider_requests'],0)
            self.assertIs(report['audio_transmitted'],False)


if __name__=='__main__':
    unittest.main()
