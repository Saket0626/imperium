"""Peer adversarial probes: read-only UTD connection options (pure, real localhost HTTP, app.js DOM).

Synthetic disposable state only. HTTPTests uses REAL localhost HTTP via the disposable test
server; no external/account network, and no browser, model, account, send or install. The
DOM is the fake Node _DRIVER, not a real browser. Options are preparation text only: no
grant, fetch, login, token, account, API or remote identity is implied by any status.
"""
import copy
import json
from pathlib import Path
import subprocess
import unittest
from unittest import mock

from imperium.canvas_connection_setup import CANVAS_ORIGIN, connection_options
from imperium.scoped_browser_selection import ScopedBrowserSelection
from tests import test_web_chat as helpers
from tests.test_chat_start import _DRIVER

GOOD = dict(origin=CANVAS_ORIGIN, scope='selected-browser-text', authority='local-consent-only',
            phase='disabled', generation=0, remaining_seconds=0)


class PureTests(unittest.TestCase):
    def test_hostile_snapshot_shapes_only_ever_change_the_one_closed_state_field(self):
        base = connection_options(GOOD)
        class D(dict):
            pass
        class I(int):
            pass
        cases = {
            'unavailable': [D(GOOD), dict(GOOD, generation=I(1)), dict(GOOD, generation=-1), dict(GOOD, origin=None),
                            dict(GOOD, remaining_seconds=300.0001), dict(GOOD, remaining_seconds=-0.0001),
                            dict(GOOD, phase='ACTIVE'), dict(GOOD, authority='account'), {k: v for k, v in GOOD.items() if k != 'phase'},
                            [GOOD], 'configured', None],
            'different-site': [dict(GOOD, origin='https://evil.example/PRIVATE_ORIGIN'), dict(GOOD, origin=CANVAS_ORIGIN + '#'),
                               dict(GOOD, origin=' ' + CANVAS_ORIGIN), dict(GOOD, origin='http://utdallas.instructure.com')],
            'closed': [dict(GOOD, phase='closed')],
            # RECORDED (§62 R1): "configured" means only that the exact host-side reader origin matches;
            # it is reported for expired/revoked/clock-refused phases too, and extra snapshot keys are ignored.
            'configured': [dict(GOOD, phase='active', remaining_seconds=0.5), dict(GOOD, phase='expired'),
                           dict(GOOD, phase='revoked'), dict(GOOD, phase='clock-refused'), dict(GOOD, remaining_seconds=300),
                           dict(GOOD, extra='PRIVATE_EXTRA')],
        }
        for state, snapshots in cases.items():
            for snapshot in snapshots:
                before = copy.deepcopy(snapshot)
                out = connection_options(snapshot)
                self.assertEqual(out['browser_reader'], state, repr(snapshot)[:60])
                self.assertEqual({k: v for k, v in out.items() if k != 'browser_reader'},
                                 {k: v for k, v in base.items() if k != 'browser_reader'})
                self.assertNotIn('PRIVATE', repr(out))
                self.assertEqual(snapshot, before)                              # never mutated
        a, b = connection_options(GOOD), connection_options(GOOD)
        self.assertIsNot(a['effects'], b['effects'])                            # no shared mutable state
        self.assertEqual(len(a), 15)
        self.assertEqual((a['sign_in_url'], a['canvas_origin']), ('https://elearning.utdallas.edu/', CANVAS_ORIGIN))
        self.assertNotEqual(a['sign_in_url'].rstrip('/'), a['canvas_origin'])    # two distinct hosts, never merged


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def options(self):
        status, body = self.post({'cmd': 'canvas-connection-options'})
        self.assertEqual(status, 200)
        return body

    def test_real_route_across_actual_consent_phases_never_changes_consent_or_store(self):
        group = ScopedBrowserSelection(self.server.broker, CANVAS_ORIGIN)
        self.server.browser_selections = group
        store = self.server.broker.inspect_state()
        for _ in range(3):
            snap = group.snapshot()
            self.assertEqual(self.options()['browser_reader'], 'configured')
            self.assertEqual(group.snapshot()['generation'], snap['generation'])  # route never bumps generation
        group.issue(True, True)                                                 # synthetic local consent only
        active = group.snapshot()
        self.assertEqual(active['phase'], 'active')
        out = self.options()
        self.assertEqual((out['browser_reader'], out['permission_issued'], out['source_read']), ('configured', False, False))
        after = group.snapshot()
        self.assertEqual((after['phase'], after['generation']), (active['phase'], active['generation']))
        group.revoke()
        self.assertEqual(self.options()['browser_reader'], 'configured')
        group.close()
        self.assertEqual(self.options()['browser_reader'], 'closed')
        with mock.patch.object(group, 'snapshot', return_value=dict(GOOD, origin='https://evil.example')):
            self.assertEqual(self.options()['browser_reader'], 'different-site')
        self.server.browser_selections = type('NotScoped', (), {'close': lambda self: None})()  # not a ScopedBrowserSelection
        self.assertEqual(self.options()['browser_reader'], 'unavailable')
        self.assertEqual(self.post({'cmd': 'canvas-connection-options', 'origin': CANVAS_ORIGIN})[0], 400)
        self.assertEqual(self.server.broker.inspect_state()['sources'], store['sources'])
        self.assertEqual((self.predictor.starts, self.server.companion._history, self.server.broker.effects()), (0, [], []))


SCRIPT = _DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}',
    'createElement(tag){const e=new El();e.tag=tag;return e;}') + r'''
const walk=n=>[n,...n.children.flatMap(walk)];
const opts=(s='configured',extra={})=>({status:'canvas-connection-options',profile:'utd-canvas-connection-options-v1',institution:'The University of Texas at Dallas',sign_in_url:'https://elearning.utdallas.edu/',canvas_origin:'https://utdallas.instructure.com',origin_evidence_url:'https://ets.utdallas.edu/elearning-services/canvas-migration/',origin_status:'institution-linked host; authenticated API unverified',browser_reader:s,api_connection:'not-configured',account_connected:false,permission_issued:false,source_read:false,account_write:false,send_capable:false,effects:[],...extra});
const consent=(o={})=>({status:'browser-read-consent',origin:'https://utdallas.instructure.com',scope:'selected-browser-text',authority:'local-consent-only',phase:'disabled',generation:3,remaining_seconds:0,...o});
const btn=(p,t)=>walk(p.get('chat-transcript')).find(x=>x.tag==='button'&&x.textContent===t);
const cmds=p=>p.calls.map(c=>c.cmd).filter(c=>c!=='model-status');
async function page(v=opts()){const p=await boot();p.handlers['canvas-connection-options']=()=>v;p.clicks=0;p.get('attachment-file').click=()=>{p.clicks++;};return p;}
async function send(p,t='connect my canvas'){p.get('chat-text').value=t;await p.run('sendChat({preventDefault(){}})');}
(async()=>{
 const out={};
 // 1. Rendered structure: no input/anchor/token field; review disabled unless exactly configured; forced listener inert.
 out.states={};
 for(const s of ['configured','different-site','closed','unavailable']){
  const p=await page(opts(s));await send(p);const nodes=walk(p.get('chat-transcript'));const review=btn(p,'Review selected-page permissions');
  if(s!=='configured'){await review.listeners.click();}
  out.states[s]={tags:[...new Set(nodes.map(n=>n.tag).filter(Boolean))].sort(),disabled:review.disabled,cmds:cmds(p),text:p.get('chat-transcript').textContent,busy:p.run('chatBusy')};
 }
 // 2. Double and cross clicks: one effect total, pinned exact status command, never issue.
 {const p=await page();p.handlers['browser-read-status']=()=>consent();await send(p);const r=btn(p,'Review selected-page permissions'),f=btn(p,'Choose a course text file');
  const a=r.listeners.click(),b=r.listeners.click();await a;await b;f.listeners.click();out.doubleReview={cmds:cmds(p),clicks:p.clicks};}
 {const p=await page();p.handlers['browser-read-status']=()=>consent();await send(p);const r=btn(p,'Review selected-page permissions'),f=btn(p,'Choose a course text file');
  f.listeners.click();f.listeners.click();await r.listeners.click();out.pickFirst={cmds:cmds(p),clicks:p.clicks};}
 // 3. Pinned origin: same UTD origin but closed/active statuses; look-alike origin refused before prose.
 out.pin={};
 for(const [name,c] of Object.entries({closed:consent({phase:'closed'}),active:consent({phase:'active',remaining_seconds:120}),lookalike:consent({origin:'https://utdallas.instructure.com.evil.example'}),slash:consent({origin:'https://utdallas.instructure.com/'})})){
  const p=await page();p.handlers['browser-read-status']=()=>c;await send(p);await btn(p,'Review selected-page permissions').listeners.click();
  const enable=btn(p,'Enable for 5 minutes');out.pin[name]={cmds:cmds(p),enable:enable?enable.disabled:null,text:p.get('chat-transcript').textContent};
 }
 // 4. Cue exactness: accepted variants and near-misses.
 out.cues={};
 for(const t of ['Connect Canvas!','  SET UP CANVAS.  ','show canvas connection options?!','connect canvas please','connect canvas .','connect canvas','connect canvas,','please connect canvas']){
  const p=await page();p.handlers['model-start']=()=>({state:'stopped'});await send(p,t);out.cues[t]=cmds(p).includes('canvas-connection-options');
 }
 // 5. PRIMARY regression: discard stale options but release this chat ticket after failed attachment confirmation.
 {const p=await page();const d=deferred();p.handlers['canvas-connection-options']=()=>d.promise;p.handlers['attachment-prepare']=()=>({status:'refused'});
  p.run('pendingAttachment={kind:"text",basename:"x.txt",chunks:["x"]}');const pending=send(p);await flush();
  await p.run('confirmAttachment()');d.resolve(opts());await pending;
  out.lateConfirm={staleRendered:!!btn(p,'Choose a course text file'),busy:p.run('chatBusy'),sendDisabled:p.get('chat-send').disabled};
  const before=cmds(p).length;await send(p,'connect canvas');
  out.lateConfirm.retryRendered=!!btn(p,'Choose a course text file');out.lateConfirm.extra=cmds(p).length-before;
  await p.run('clearChat()');out.lateConfirm.afterClear=p.run('chatBusy');await send(p,'connect canvas');out.lateConfirm.recovered=!!btn(p,'Choose a course text file');}
 // PRIMARY: a real Start click is disabled while options are busy; it does not create a model-generation transition.
 {const p=await page();const d=deferred();p.handlers['canvas-connection-options']=()=>d.promise;p.handlers['model-start']=()=>state('ready');
  const pending=send(p);await flush();await p.run('startModel()');d.resolve(opts());await pending;
  out.modelStartWhileBusy={rendered:!!btn(p,'Choose a course text file'),busy:p.run('chatBusy'),starts:cmds(p).filter(c=>c==='model-start').length};}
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

    def test_rendered_options_have_no_fields_links_or_enabled_review_unless_exact(self):
        for state, item in self.v['states'].items():
            self.assertFalse({'input', 'textarea', 'form', 'a', 'select'} & set(item['tags']), state)  # no token/password field or link
            self.assertEqual(item['disabled'], state != 'configured', state)
            self.assertEqual(item['cmds'], ['canvas-connection-options'], state)  # forced click on disabled: inert
            self.assertFalse(item['busy'], state)
            self.assertIn('not configured', item['text'])
            self.assertIn('will not ask you to paste a password or access token', item['text'])
            self.assertIn('does not verify an account or API connection', item['text'])
            for phrase in ('is connected', 'verified account', 'signed in'):
                self.assertNotIn(phrase, item['text'].lower(), state)

    def test_one_effect_per_view_and_the_review_is_exact_fresh_status_never_issue(self):
        self.assertEqual(self.v['doubleReview'], {'cmds': ['canvas-connection-options', 'browser-read-status'], 'clicks': 0})
        self.assertEqual(self.v['pickFirst'], {'cmds': ['canvas-connection-options'], 'clicks': 1})

    def test_origin_pin_blocks_lookalikes_before_prose_and_keeps_closed_disabled(self):
        pin = self.v['pin']
        for name in ('lookalike', 'slash'):
            self.assertIn('unavailable for the requested site', pin[name]['text'], name)
            self.assertIsNone(pin[name]['enable'], name)
        self.assertIs(pin['closed']['enable'], True)
        self.assertIs(pin['active']['enable'], False)                          # shown, but only a user click issues
        for name, item in pin.items():
            self.assertEqual(item['cmds'], ['canvas-connection-options', 'browser-read-status'], name)

    def test_exact_cues_and_late_ticket_change_release_owned_busy(self):
        cues = self.v['cues']
        for text in ('Connect Canvas!', '  SET UP CANVAS.  ', 'show canvas connection options?!'):
            self.assertTrue(cues[text], text)
        for text in ('connect canvas please', 'connect canvas .', 'connect canvas', 'connect canvas,', 'please connect canvas'):
            self.assertFalse(cues[text], text)
        late = self.v['lateConfirm']
        self.assertFalse(late['staleRendered'])
        # PRIMARY repaired §62 R2: keep all stale-content guards; only the matching chat ticket releases busy.
        self.assertEqual((late['busy'], late['sendDisabled'], late['extra'],late['retryRendered']), (False, False, 1, True))
        self.assertEqual(self.v['modelStartWhileBusy'], {'rendered':True,'busy':False,'starts':0})
        self.assertEqual((late['afterClear'], late['recovered']), (False, True))


if __name__ == '__main__':
    unittest.main()
