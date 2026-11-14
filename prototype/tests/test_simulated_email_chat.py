"""Disposable localhost API and actual chat JavaScript with a fake DOM."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from tests import test_contact_draft_chat as drafts


class SimulatedEmailHTTPTests(unittest.TestCase):
    setUp = drafts.DraftHTTPTests.setUp
    tearDown = drafts.DraftHTTPTests.tearDown
    post = drafts.DraftHTTPTests.post
    bind = drafts.DraftHTTPTests.bind

    def test_draft_send_lost_ack_and_verified_receipt(self):
        row, _, binding = self.bind()
        fields = dict(id=row["id"], kind="text", binding_id=binding["binding_id"],
                      body="Please explain exercise 11.")
        self.assertEqual(self.post(dict(fields, cmd="local-draft"))[1]["status"], "local-draft")
        send = dict(fields, cmd="simulated-email-send", authorized=True)
        check = dict(fields, cmd="simulated-email-check")
        provider = self.server.simulated_email._provider
        original = provider.submit

        def lost_ack(*args):
            original(*args)
            raise TimeoutError

        with patch.object(provider, "submit", side_effect=lost_ack) as submit:
            self.assertEqual(self.post(send, token="wrong")[0], 403)
            self.assertEqual(self.post(dict(send, to="override@example.com"))[0], 400)
            self.assertEqual(self.post(dict(send, authorized=False))[1]["status"], "rejected")
            self.assertEqual(self.post(check)[1], {"status": "outcome-unknown", "receipt": None})
            submit.assert_not_called()
            self.assertEqual(self.post(send)[1], {"status": "outcome-unknown", "receipt": None})
            receipt = self.post(check)[1]
            self.assertEqual(receipt["status"], "simulated-sent")
            fingerprint = submit.call_args[0][0]
            self.assertEqual(receipt["receipt"], provider.lookup(fingerprint).message_id)
            self.assertEqual(self.post(send)[1], receipt)
            submit.assert_called_once()
        self.predictor.complete.assert_not_called()

    def test_forgotten_source_refuses_send(self):
        row, _, binding = self.bind()
        self.post({"cmd": "attachment-forget", "id": row["id"]})
        with patch.object(self.server.simulated_email._provider, "submit") as submit:
            _, result = self.post(dict(cmd="simulated-email-send", id=row["id"],
                                      kind="text", binding_id=binding["binding_id"],
                                      body="Please explain.", authorized=True))
            self.assertEqual(result["status"], "rejected")
            submit.assert_not_called()


class SimulatedEmailDOMTests(unittest.TestCase):
    def test_gmail_send_and_receipt_check_across_setup(self):
        script = drafts.SCRIPT.split(" const good=")[0].replace(
            "body_origin:'exact user-supplied text; no model or tutor context'",
            "gmail_sender:'sender@example.test',body_origin:'exact user-supplied text; no model or tutor context'",
        ).replace(
            "await p.run('sendChat({preventDefault(){}})');\n", """
 const changeSetup=async()=>{
   await p.get('open-account-setup').listeners.click();
   await p.get('skip-account-setup').listeners.click();
 };
 if(process.argv[2]==='late-draft'){
   const original=p.handlers['local-draft'],entered=deferred(),held=deferred();
   p.handlers['local-draft']=async q=>{entered.resolve();await held.promise;return original(q);};
   const draft=p.run('sendChat({preventDefault(){}})');
   await entered.promise;
   await changeSetup();
   held.resolve();
   await draft;
 }else await p.run('sendChat({preventDefault(){}})');
 """, 1,
        ) + r"""
 const transcript=p.get('chat-transcript');
 const button=walk(transcript).find(n=>n.textContent==='Send real email via sender@example.test');
 const mode=process.argv[2];
 if(!button&&mode!=='late-draft')throw new Error('missing send button');
 const attempted=mode==='attempted';
 p.handlers['gmail-send']=()=>({status:'outcome-unknown',receipt:null});
 p.handlers['gmail-check']=()=>({status:'gmail-accepted',receipt:'synthetic-result'});
 if(attempted)await button.listeners.click();
 if(mode==='unsent'||mode==='attempted')await changeSetup();
 await button?.listeners.click();
 await button?.listeners.click();
 process.stdout.write(JSON.stringify({offered:Boolean(button),calls:p.calls.map(q=>q.cmd).filter(cmd=>cmd.startsWith('gmail-')),
   guidance:transcript.textContent.includes('Review a fresh email draft after changing account setup.'),
   accepted:transcript.textContent.includes('Gmail accepted the email'),
   busy:p.run('chatBusy')}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
"""
        app = Path(__file__).resolve().parents[1] / "ui/app.js"
        for mode, expected in (
            ("unsent", {"offered": True, "calls": [], "guidance": True, "accepted": False, "busy": False}),
            ("late-draft", {"offered": False, "calls": [], "guidance": True, "accepted": False, "busy": False}),
            ("attempted", {"offered": True, "calls": ["gmail-send", "gmail-check"],
                           "guidance": False, "accepted": True, "busy": False}),
            ("current", {"offered": True, "calls": ["gmail-send", "gmail-check"],
                         "guidance": False, "accepted": True, "busy": False}),
        ):
            with self.subTest(mode=mode):
                run = subprocess.run(["node", "-e", script, str(app), mode],
                                     capture_output=True, text=True, timeout=20)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(json.loads(run.stdout), expected)

    def test_existing_draft_card_sends_then_checks_and_shows_receipt(self):
        script = drafts.SCRIPT.split(" const good=")[0] + r"""
 const transcript=p.get('chat-transcript');
 const button=walk(transcript).find(n=>n.textContent==='Send simulated email');
 if(!button)throw new Error('missing send button');
 p.handlers['simulated-email-send']=()=>({status:'outcome-unknown',receipt:null});
 p.handlers['simulated-email-check']=()=>({status:'simulated-sent',receipt:uid});
 await button.listeners.click();
 const checkLabel=button.textContent, unknown=transcript.textContent;
 await button.listeners.click();
 await button.listeners.click();
 process.stdout.write(JSON.stringify({checkLabel,unknown,final:transcript.textContent,calls:p.calls}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
"""
        app = Path(__file__).resolve().parents[1] / "ui/app.js"
        run = subprocess.run(["node", "-e", script, str(app)], capture_output=True, text=True, timeout=20)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["checkLabel"], "Check simulated receipt")
        self.assertIn("outcome unknown", result["unknown"])
        self.assertIn("Verified simulated receipt: 00000000-0000-4000-8000-000000000001", result["final"])
        draft, send, check = result["calls"][-3:]
        self.assertEqual([draft["cmd"], send["cmd"], check["cmd"]],
                         ["local-draft", "simulated-email-send", "simulated-email-check"])
        self.assertIs(send["authorized"], True)
        for field in ("id", "kind", "binding_id", "body"):
            self.assertEqual(draft[field], send[field])
            self.assertEqual(send[field], check[field])
