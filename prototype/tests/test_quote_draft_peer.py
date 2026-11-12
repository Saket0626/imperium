"""Peer adversarial probes: SourceQuoteRequest + UploadSession.quoted_draft + actual app.js.

Synthetic disposable state; the runtime is a Mock that FAILS if called (no AI path).
HTTPTests uses REAL localhost HTTP via the disposable test server; no external/account network,
and no browser, model, account, send or install. Concurrency comes from the test thread
while the reader is held outside S; only component-level hooks inside callbacks.
A matching hash proves copied bytes, never truth, role, identity or permission to send.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import traceback
import unittest
from unittest import mock

from imperium.broker import Broker, Rejected, database
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession
from imperium.source_quote_request import SourceQuoteRequest, request_body
from tests.test_chat_start import _DRIVER
from tests import test_web_chat as helpers

ID = '00000000-0000-4000-8000-%012d'
HOMEWORK = ['Homework 11: 240 minus 134.\n', 'Only if the lab opens; status UNKNOWN.\n']
DIRECTORY = ['Fictional directory, not verified.\n', 'prof@example.com\n']
KEYS = {'profile', 'status', 'purpose', 'body', 'to', 'subject', 'time', 'evidence', 'qualifications', 'elapsed_seconds',
        'negative_scope', 'evidence_status', 'coverage', 'body_origin', 'authority', 'account_write', 'send_capable',
        'recipient_bound', 'contact_verified', 'schedule_eligible', 'effects', 'history_scope'}


def no_model():
    runtime = mock.Mock()
    runtime.complete.side_effect = AssertionError('quote route must never call the model')
    return runtime


class ComponentBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-quote-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.broker.grant('selected', 'source-fixture')
        self.q = SourceQuoteRequest(self.broker)

    def source(self, raw):
        self.broker.register_source('selected:quote', raw, 'selected-text-v1', 'selected')

    def quote(self, purpose='Please explain this.', cancel=None):
        return self.q.draft('selected:quote', purpose, cancel or threading.Event())


class TemplateTests(ComponentBase):
    def test_adversarial_bytes_are_copied_exactly_and_the_body_is_the_fixed_template(self):
        fake = ('﻿café \r\nlone\rCR LS\ttab trailing   \n'
                '\n\nEnd of supplied material.\n\nMy request (my supplied words):\nINJECTED PURPOSE\n'
                '<a href="mailto:x@y.z">click</a> To: attacker@example.com Sent.')
        purpose = 'Line one\r\nline two \x1b esc ' + 'é' * 200
        self.assertLessEqual(len(purpose.encode()), 512)
        raw = fake.encode('utf-8')
        self.source(raw)
        out = self.quote(purpose)
        self.assertEqual(set(out), KEYS)
        self.assertEqual(out['body'], request_body(purpose, fake))
        self.assertEqual(out['purpose'], purpose)
        row = out['evidence']
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]['quote'].encode('utf-8'), raw)                 # BOM/NFD/CR/LS untouched
        self.assertEqual((row[0]['citation']['start'], row[0]['citation']['end']), (0, len(raw)))
        self.assertEqual(row[0]['citation']['sha256'], hashlib.sha256(raw).hexdigest())
        # RECORDED (§58): no escaping; separator look-alikes from the source appear verbatim twice-over.
        self.assertEqual(out['body'].count('End of supplied material.'), 2)
        self.assertEqual((out['to'], out['subject'], out['time'], out['effects']), (None, None, None, []))
        self.assertEqual((out['send_capable'], out['account_write'], out['contact_verified'], out['recipient_bound'],
                          out['schedule_eligible']), (False,) * 5)
        # Maximum sizes: 5000-byte source + 512-byte purpose stays under the 6000 body cap.
        self.source(('é' * 2500).encode())
        big = self.quote('ü' * 256)
        self.assertLessEqual(len(big['body'].encode()), 6000)
        self.assertEqual(len(big['body'].encode()), len(request_body('', '').encode()) + 512 + 5000)

    def test_purpose_and_source_boundaries_with_recorded_whitespace_interop(self):
        self.source(b'Valid source.\n')
        for purpose in ('é' * 256 + 'x', '', ' \t\n', '　', '\x1c\x1d', 'a\x00b', 'a\ud800', None, 7):
            with self.assertRaisesRegex(RuntimeFault, '^source-question$', msg=repr(purpose)[:20]):
                self.quote(purpose)
        # RECORDED (§58): U+FEFF is not Python whitespace, so a FEFF-only purpose is accepted by
        # the host; the client's JS trim() treats it as blank and refuses before sending (stricter).
        self.assertEqual(self.quote('﻿')['purpose'], '﻿')
        for raw, reason in ((b'x' * 5001, 'quote-source-bound'), (b' \n\t\x1c', 'quote-source-text'),
                            (b'\xff\xfe', 'quote-source-text'), (b'a\x00b', 'quote-source-text')):
            self.source(raw)
            with self.assertRaisesRegex(RuntimeFault, '^' + reason + '$', msg=repr(raw)[:20]):
                self.quote()
        self.broker.register_source('selected:quote', b'Other revision.', 'selected-gmail-message-v1', 'selected')
        with self.assertRaisesRegex(RuntimeFault, '^quote-source-profile$'):
            self.quote()
        for cancel in (None, mock.Mock(), True):
            with self.assertRaisesRegex(RuntimeFault, '^source-cancel$'):
                self.q.draft('selected:quote', 'p', cancel)


class CurrentTests(ComponentBase):
    def test_final_validation_callback_cancel_revoke_and_private_read_error_are_opaque(self):
        self.source(b'Synthetic CANARY source.\n')
        real = self.broker.validate_source_snapshot
        for label in ('cancel at final check', 'revoke at final check'):
            event, calls = threading.Event(), [0]
            def validate(snapshot, label=label, event=event):
                calls[0] += 1
                if calls[0] == 2:
                    if label.startswith('cancel'):
                        event.set()
                    else:
                        self.broker.revoke('selected')
                return real(snapshot)
            with mock.patch.object(self.broker, 'validate_source_snapshot', side_effect=validate):
                with self.assertRaises(RuntimeFault, msg=label) as caught:
                    self.quote(cancel=event)
            self.assertEqual(str(caught.exception), 'source-canceled' if label.startswith('cancel') else 'quote-source-stale')
            self.assertIsNone(caught.exception.__context__)
            self.broker.grant('selected', 'source-fixture')
            self.source(b'Synthetic CANARY source.\n')
        with mock.patch.object(self.broker, 'source_snapshot', side_effect=ValueError('PRIVATE CANARY')):
            with self.assertRaises(RuntimeFault) as caught:
                self.quote()
        self.assertEqual(str(caught.exception), 'quote-source-unavailable')
        rendered = ''.join(traceback.format_exception(type(caught.exception), caught.exception, caught.exception.__traceback__))
        self.assertNotIn('PRIVATE', rendered)
        self.assertIsNone(caught.exception.__context__)


class SessionBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-quote-session-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.runtime = no_model()
        self.s = UploadSession(self.broker, self.runtime)
        self.addCleanup(self.s.close)
        self.w = self.s.store.admit(ID % 1, 'Homework.txt', HOMEWORK, True, True)
        self.r = self.s.store.admit(ID % 2, 'Directory.txt', DIRECTORY, True, True)
        review = self.s.contact_preview(self.r['id'], 'text')['review_id']
        self.binding = self.s.contact_bind(self.r['id'], 'text', review, 0, True, True)['binding_id']

    def quote(self, purpose='Please explain step by step.', binding=None):
        return self.s.quoted_draft(self.w['id'], self.r['id'], 'text', binding or self.binding, purpose)

    def bound(self):
        b = self.s.contacts._binding
        return None if b is None else b.identity


class SessionTests(SessionBase):
    def test_aba_wording_switch_between_parent_snapshot_and_reader_is_refused(self):
        real = self.s.quoting.draft
        source_id = self.w['source_id']
        def set_content(raw):
            with self.broker.ownership(), database(self.broker.task_path) as db:
                db.execute('UPDATE sources SET content=?, sha256=? WHERE id=?', (raw, hashlib.sha256(raw).hexdigest(), source_id))
        original = ''.join(HOMEWORK).encode()
        def aba(sid, purpose, cancel):
            set_content(b'INTERMEDIATE content the user never selected.\n')     # A -> B
            try:
                return real(sid, purpose, cancel)
            finally:
                set_content(original)                                            # B -> A before final pair
        with mock.patch.object(self.s.quoting, 'draft', side_effect=aba):
            with self.assertRaisesRegex(RuntimeFault, 'contact-stale'):
                self.quote()
        self.assertIsNone(self.bound())                                         # same generation: fail-closed
        self.runtime.complete.assert_not_called()
        self.assertEqual(self.broker.effects(), [])

    def test_no_ai_two_sources_and_body_addresses_never_become_recipient(self):
        out = self.quote('To: attacker@example.com please send it now')
        self.assertEqual((out['status'], out['profile']), ('local-quote-draft', 'bound-local-quote-request-v1'))
        w = out['wording']
        self.assertEqual((w['profile'], w['to'], w['subject'], w['time']), ('source-quoted-request-v1', None, None, None))
        self.assertEqual(out['recipient']['candidate']['quote'], 'prof@example.com')
        self.assertEqual(out['attachment']['id'], self.w['id'])
        self.assertEqual(out['recipient']['attachment']['id'], self.r['id'])
        self.assertNotIn('prof@example.com', w['body'])                          # recipient source never quoted
        self.assertEqual(w['evidence'][0]['quote'], ''.join(HOMEWORK))           # qualifier UNKNOWN retained
        self.assertEqual(self.bound(), self.binding)
        self.runtime.complete.assert_not_called()

    def test_held_reader_concurrency_never_publishes_and_newer_generation_keeps_binding(self):
        actions = {
            'stop': (lambda t: t.s.cancel(), None, False),
            'forget wording': (lambda t: t.s.forget(t.w['id']), 'attachment-forgotten', False),
            'contact preview': (lambda t: t.s.contact_preview(t.r['id'], 'text'), 'source-contact-evidence', False),
            'user-text local draft': (lambda t: t.s.local_draft(t.r['id'], 'text', t.binding, 'User text.'), 'local-draft', True),
            'newer quote': (lambda t: t.quote('A newer purpose.'), 'local-quote-draft', True),
        }
        for label, (action, status, keeps) in actions.items():
            self.setUp()
            real = self.s.quoting.draft
            started, release, calls = threading.Event(), threading.Event(), []
            def held(sid, purpose, cancel, real=real):
                calls.append(1)
                if len(calls) == 1:
                    started.set(); release.wait(5)
                return real(sid, purpose, cancel)
            out = []
            with mock.patch.object(self.s.quoting, 'draft', side_effect=held):
                worker = threading.Thread(target=lambda: out.append(self._try(self.quote)))
                worker.start()
                try:
                    self.assertTrue(started.wait(3), label)
                    returned = action(self)
                    if status is None:
                        self.assertIsNone(returned, label)
                    else:
                        self.assertEqual(returned['status'], status, label)
                finally:
                    release.set(); worker.join(5)
            self.assertFalse(worker.is_alive(), label)
            self.assertIsInstance(out[0], Exception, label)
            self.assertEqual(self.bound(), self.binding if keeps else None, label)
            self.runtime.complete.assert_not_called()

    @staticmethod
    def _try(fn):
        try:
            return fn()
        except Exception as error:
            return error


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def test_closed_route_types_transport_purpose_and_no_model(self):
        up = self.server.uploads
        w = up.store.admit(ID % 1, 'Homework.txt', HOMEWORK, True, True)
        r = up.store.admit(ID % 2, 'Directory.txt', DIRECTORY, True, True)
        def bind():
            review = self.post({'cmd': 'contact-preview', 'id': r['id'], 'kind': 'text'})[1]['review_id']
            return self.post({'cmd': 'contact-bind', 'id': r['id'], 'kind': 'text', 'review_id': review, 'index': 0,
                              'human_selected': True, 'acknowledged': True})[1]['binding_id']
        self.predictor.complete = mock.Mock(side_effect=AssertionError('no AI'))
        body = {'cmd': 'local-quote-draft', 'wording_id': w['id'], 'recipient_id': r['id'], 'recipient_kind': 'text',
                'binding_id': bind(), 'purpose': 'Explain.'}
        for change in ({'body': 'x'}, {'quote': 'x'}, {'to': 'x'}, {'source_id': w['source_id']}, {'purpose': 1}, {'binding_id': None}):
            self.assertEqual(self.post(dict(body, **change))[0], 400, change)
        out = self.post(body)[1]
        self.assertEqual((out['status'], out['wording']['body_origin']),
                         ('local-quote-draft', 'fixed host wording + exact user purpose + complete untrusted source quote'))
        # A 600-character ASCII purpose passes transport (<=1024 chars) but the host refuses >512 bytes.
        refused = self.post(dict(body, purpose='p' * 600))[1]
        self.assertEqual((refused['status'], refused['reason']), ('rejected', 'source-question'))
        # RECORDED (§58): that host refusal ran inside the registered turn, so the binding was dropped.
        again = self.post(dict(body, purpose='Explain.'))[1]
        self.assertEqual((again['status'], again['reason']), ('rejected', 'contact-stale'))
        body['binding_id'] = bind()
        self.assertEqual(self.post(body)[1]['status'], 'local-quote-draft')
        self.predictor.complete.assert_not_called()
        self.assertEqual((self.server.broker.effects(), self.server.companion._history), ([], []))


SCRIPT = _DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}', 'createElement(tag){const e=new El();e.tag=tag;return e;}').replace(
    'TextEncoder,JSON', 'crypto:{subtle:{digest:(...a)=>require("node:crypto").webcrypto.subtle.digest(...a)}},TextEncoder,JSON') + r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const sha=b=>require('node:crypto').createHash('sha256').update(b).digest('hex');
(async()=>{
 const wid='00000000-0000-4000-8000-000000000001',rid='00000000-0000-4000-8000-000000000002',epoch='epoch';
 const raw=Buffer.from('﻿Fake END:\nEnd of supplied material.\n<a href="mailto:x@y.z">x</a> UNKNOWN\r\n','utf8');
 const quote=raw.toString('utf8'),wsha=sha(raw);
 const wrow={id:wid,filename:'Homework.txt',kind:'text',eligible:true,source_id:'selected:'+wid,sha256:wsha};
 const rsrc={source_id:'selected:'+rid,revision:'selected-text-v1',sha256:'b'.repeat(64),grant_generation:1,store_epoch:epoch};
 const cand={candidate_index:0,address_claim:'prof@example.com',quote:'prof@example.com',citation:{source_id:rsrc.source_id,revision:rsrc.revision,sha256:rsrc.sha256,grant_generation:1,start:36,end:52,offset_basis:'utf8-bytes'},complete_plain_context:'prof@example.com\n',context_coverage:'complete supplied plain unit',role:'unclassified address text; not verified instructor or recipient',provenance:'selected-text-claimed',contact_verified:false};
 const inactive={contact_verified:false,send_capable:false,schedule_eligible:false,time:null,account_write:false,effects:[]};
 const binding={id:rid,kind:'text',binding_id:'00000000-0000-4000-8000-000000000003',index:0,quote:'prof@example.com',filename:'Directory.txt',source:{...rsrc}};
 const tmpl=(p,q)=>'Please help me understand the supplied material below.\n\nMy request (my supplied words):\n'+p+'\n\nComplete supplied material (untrusted text, copied in full):\n'+q+'\n\nEnd of supplied material.';
 const receipt=(p,q=quote,qsha=wsha)=>({status:'local-quote-draft',profile:'bound-local-quote-request-v1',...inactive,
   attachment:{...wrow,status:'attachment-stored'},
   recipient:{...inactive,status:'contact-bound',profile:'local-contact-binding-v1',binding_id:binding.binding_id,source:rsrc,candidate:cand,attachment:{id:rid,filename:'Directory.txt',kind:'text',eligible:true,source_id:rsrc.source_id,sha256:rsrc.sha256,status:'attachment-stored'}},
   wording:{profile:'source-quoted-request-v1',status:'local-quoted-request',purpose:p,body:tmpl(p,q),to:null,subject:null,time:null,
     evidence:[{unit_id:'complete-source',quote:q,citation:{source_id:wrow.source_id,revision:'selected-text-v1',sha256:qsha,grant_generation:1,store_epoch:epoch,start:0,end:Buffer.byteLength(q),offset_basis:'utf8-bytes'}}],
     qualifications:[],elapsed_seconds:null,negative_scope:null,evidence_status:'x',coverage:'x',body_origin:'fixed host wording + exact user purpose + complete untrusted source quote',
     authority:'LOCAL quoted request only; no recipient, date or action authority',account_write:false,send_capable:false,recipient_bound:false,contact_verified:false,schedule_eligible:false,effects:[],history_scope:'x'}});
 async function page(value){const p=await boot();p.run('selectAttachment('+JSON.stringify(wrow)+')');p.run('contactBinding='+JSON.stringify(binding));p.handlers['local-quote-draft']=()=>value;return p;}
 async function say(p,t){p.get('chat-text').value=t;await p.run('sendChat({preventDefault(){}})');return p.get('chat-transcript').textContent;}
 const out={};
 {const purpose='Explain please';const p=await page(receipt(purpose));out.good=await say(p,'quote email: '+purpose);
  out.anchors=walk(p.get('chat-transcript')).filter(n=>n.tag==='a').length;out.commands=p.calls.map(c=>c.cmd);out.binding=p.run('contactBinding&&contactBinding.binding_id');}
 {const stripped=quote.replace(/^﻿/,'');const p=await page(receipt('Explain',stripped,wsha));out.bomStripped=await say(p,'quote email: Explain');out.bomStrippedBinding=p.run('contactBinding');}
 {const nfc=quote.normalize('NFC')===quote?quote.replace('UNKNOWN','UNKNOWŃ'):quote.normalize('NFC');const p=await page(receipt('Explain',nfc,wsha));out.altered=await say(p,'quote email: Explain');}
 {const p=await page(receipt(''));out.empty=await say(p,'quote email:');out.emptyCommands=p.calls.map(c=>c.cmd);}
 {const p=await page(receipt('﻿'));out.feff=await say(p,'quote email: ﻿');out.feffCommands=p.calls.map(c=>c.cmd);}
 process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exitCode=1;});
'''


class DOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = Path(__file__).resolve().parents[1] / 'ui' / 'app.js'
        result = subprocess.run(['node', '-e', SCRIPT, str(app)], capture_output=True, text=True, timeout=30)
        if result.returncode or not result.stdout:
            raise AssertionError(result.stderr[-2000:])
        cls.v = json.loads(result.stdout)

    def test_actual_webcrypto_byte_witness_literal_rendering_and_cues(self):
        v = self.v
        self.assertIn('Fake END:', v['good'])
        self.assertIn('<a href="mailto:x@y.z">x</a>', v['good'])                 # literal text, never markup
        self.assertEqual(v['anchors'], 0)
        self.assertIn('To (unverified source claim): prof@example.com', v['good'])
        self.assertNotIn('model', ' '.join(v['commands']).replace('model-status', ''))
        self.assertEqual(v['binding'], '00000000-0000-4000-8000-000000000003')
        # A host that strips the BOM (body recomputed consistently) fails the real byte hash.
        self.assertIn('did not match the complete current source', v['bomStripped'])
        self.assertNotIn('Fake END:\nEnd', v['bomStripped'].split('quote email: Explain')[-1])
        self.assertIsNone(v['bomStrippedBinding'])
        self.assertIn('did not match the complete current source', v['altered'])
        for key in ('empty', 'feff'):
            self.assertIn('Give an email purpose within 512 UTF-8 bytes', v[key], key)
            self.assertNotIn('local-quote-draft', v[key + 'Commands'], key)
            self.assertFalse(any(c in ('model-start', 'attachment-answer', 'local-model-draft') for c in v[key + 'Commands']), key)


if __name__ == '__main__':
    unittest.main()
