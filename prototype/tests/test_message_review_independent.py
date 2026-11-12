"""Uncovered message review paths. Mocked runtime and a disposable store only."""
import json
import subprocess
import unittest
from pathlib import Path

from imperium.runtime import RuntimeFault
from tests.test_chat_start import _DRIVER
from tests import test_message_review_store as store_helpers

_PREVIEW = {
    "status": "gmail-message",
    "authority": "supplied-message-claims-only",
    "schedule_eligible": False,
    "coverage": "complete",
    "snippet": "SNIPPET-SECRET",
    "headers": [{"name": "Subject", "value": "SUBJECT-LINE"}],
    "texts": [{"path": "payload", "text": "Plain body sentence."}],
    "unparsed": [],
}
_SCRIPT = _DRIVER.split("(async()=>{")[0] + r'''
(async()=>{
 const preview=''' + json.dumps(_PREVIEW) + r''';
 const ask=async (page,text)=>{page.get('chat-text').value=text;await page.run('sendChat({preventDefault(){}})');};
 const bubbles=page=>page.get('chat-transcript').children.filter(item=>item.className==='chat-model').map(item=>item.children.find(child=>child.className==='bubble').textContent);
 const page=await boot();
 page.run('activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');
 page.handlers['message-preview']=()=>preview;
 await ask(page,'what does this message say');
 const shown=bubbles(page).join('\n');
 const refused=await boot();
 refused.run('activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');
 refused.handlers['message-preview']=()=>({...preview,schedule_eligible:true});
 await ask(refused,'what does this message say');
 const late=await boot(),held=deferred();
 late.run('activeAttachment={id:"message-id",filename:"Synthetic.json",kind:"message"}');
 late.handlers['message-preview']=()=>held.promise;
 late.get('chat-text').value='what does this message say';
 const waiting=late.run('sendChat({preventDefault(){}})');
 await flush();await late.run('clearChat()');held.resolve(preview);await waiting;
 process.stdout.write(JSON.stringify({
  calls:page.calls.map(item=>item.cmd),
  shown,evidence:page.get('chat-transcript').textContent.includes('SNIPPET-SECRET'),
  refused:refused.get('chat-transcript').textContent,
  lateCalls:late.calls.map(item=>item.cmd),
  lateText:late.get('chat-transcript').textContent}));
})().catch(error=>{process.stderr.write(String(error.stack));process.exitCode=1;});
'''


class MessageReviewIndependentTests(unittest.TestCase):
    setUp=store_helpers.MessageReviewStoreTests.setUp
    admit=store_helpers.MessageReviewStoreTests.admit
    def test_replay_and_forget_do_not_republish_a_composite_review(self):
        saved = self.admit()
        chunks = [self.snapshot.content.decode()]
        replay = self.upload.admit(self.identity, "synthetic.json", chunks, True, True, "message")
        self.assertTrue(replay["idempotent"])
        self.assertTrue(replay["eligible"])
        row = self.store.read([saved["id"]])["rows"][0]
        self.assertEqual(row["citation"]["basis"], "gmail-decoded-part-v1")
        self.assertEqual(row["human"]["role"], "reply-needed")
        self.assertIsNone(row["human"]["deadline"])
        self.assertEqual(self.store.planning_inputs([saved["id"]])["work"], [])
        changed = chunks[0].replace("SNIPPETONLY", "SNIPPETOTHER")
        with self.assertRaisesRegex(RuntimeFault, "attachment-replay-conflict"):
            self.upload.admit(self.identity, "synthetic.json", [changed], True, True, "message")
        self.assertEqual(self.broker.source_snapshot(self.snapshot.source_id).content, self.snapshot.content)
        self.assertEqual(self.store.read([saved["id"]])["rows"][0]["quote"], self.quote)
        self.upload.forget(self.identity, "message")
        self.assertEqual(self.store.read([saved["id"]])["rows"], [])
        with self.assertRaisesRegex(RuntimeFault, "attachment-canceled"):
            self.upload.admit(self.identity, "synthetic.json", chunks, True, True, "message")
        dormant = self.upload.messages.admit(self.identity, "synthetic.json", chunks, True, True)
        self.assertTrue(dormant["idempotent"])
        self.assertFalse(dormant["eligible"])
        self.assertEqual(dormant["retrieval"], "excluded")
        self.assertEqual(self.store.read([saved["id"]])["rows"], [])
        self.assertEqual(self.store.planning_inputs([saved["id"]])["work"], [])
        self.assertEqual(self.broker.effects(), [])
        self.runtime.complete.assert_not_called()

    def test_explicit_message_preview_hides_snippet_and_drops_a_late_render(self):
        result = subprocess.run(
            ["node", "-e", _SCRIPT, str(Path(__file__).resolve().parents[1] / "ui" / "app.js")],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["calls"], ["model-status", "message-preview"])
        self.assertIn("Plain body sentence.", report["shown"])
        self.assertIn("SUBJECT-LINE", report["shown"])
        self.assertNotIn("SNIPPET-SECRET", report["shown"])
        self.assertTrue(report["evidence"])
        self.assertIn("Message preview unavailable", report["refused"])
        self.assertNotIn("Plain body sentence.", report["refused"])
        self.assertIn("chat-clear", report["lateCalls"])
        self.assertNotIn("Plain body sentence.", report["lateText"])
        self.assertNotIn("SNIPPET-SECRET", report["lateText"])


if __name__ == "__main__":
    unittest.main()
