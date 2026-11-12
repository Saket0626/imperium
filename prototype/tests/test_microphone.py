"""Microphone lifecycle with simulated browser dependencies. Never opens hardware."""
import json
from pathlib import Path
import subprocess
import unittest

SCRIPT=r'''
const fs=require('fs'),vm=require('vm');
const window={};vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{window,ArrayBuffer,Number,Promise,Error,Object});
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
const flush=()=>new Promise(setImmediate);
function fixture(extra={}){
 const out={calls:0,tracks:0,closes:0,contexts:0,nodes:0,states:[],ready:[],timers:new Map(),sent:[]};let timer=0;
 const stream={getTracks:()=>[{stop(){out.tracks++;}}]};
 const node={port:{postMessage(m){out.sent.push(m.type);}},connect(){},disconnect(){}};
 const context={sampleRate:48000,state:'running',audioWorklet:{addModule:async path=>{out.module=path;}},createMediaStreamSource:()=>({connect(){},disconnect(){}}),destination:{},resume:async()=>{},close:()=>{out.closes++;}};
 const controller=new window.ImperiumMicrophone.Controller({getUserMedia:async c=>{out.calls++;out.constraints=c;return stream;},createContext:()=>{out.contexts++;return context;},createNode:()=>{out.nodes++;return node;},setTimer:(f,ms)=>{out.timers.set(++timer,{f,ms});return timer;},clearTimer:id=>out.timers.delete(id),onState:s=>out.states.push(s),onReady:b=>out.ready.push(b.byteLength),...extra});
 return {out,stream,node,context,controller};
}
(async()=>{
 const normal=fixture();const before=normal.out.calls;await normal.controller.start();const handler=normal.node.port.onmessage;normal.controller.stop();const releasedBeforeResult=normal.out.tracks;handler({data:{type:'wav',bytes:new ArrayBuffer(46)}});handler({data:{type:'wav',bytes:new ArrayBuffer(46)}});
 const late=deferred(),cancelled=fixture({getUserMedia:()=>late.promise});const waiting=cancelled.controller.start();cancelled.controller.cancel();late.resolve(cancelled.stream);await waiting;
 const denial=fixture({getUserMedia:async()=>{const e=new Error('PRIVATE_CANARY');e.name='NotAllowedError';throw e;}});await denial.controller.start();
 const added=deferred(),moduleLate=fixture();moduleLate.context.audioWorklet.addModule=()=>added.promise;const opening=moduleLate.controller.start();await flush();moduleLate.controller.cancel();added.resolve();await opening;
 const timed=fixture();await timed.controller.start();timed.controller.stop();for(const x of [...timed.out.timers.values()])x.f();
 const stuck=deferred(),setupStall=fixture();setupStall.context.audioWorklet.addModule=()=>stuck.promise;const stalled=setupStall.controller.start();await flush();const setupTimers=setupStall.out.timers.size;for(const x of [...setupStall.out.timers.values()])x.f();stuck.resolve();await stalled;
 const malformed=fixture();await malformed.controller.start();malformed.node.port.onmessage({data:{type:'wav',bytes:new ArrayBuffer(2097153)}});
 const report=f=>({calls:f.out.calls,tracks:f.out.tracks,closes:f.out.closes,contexts:f.out.contexts,nodes:f.out.nodes,states:f.out.states,ready:f.out.ready,active:f.controller.active,timers:f.out.timers.size});
 process.stdout.write(JSON.stringify({before,normal:{...report(normal),releasedBeforeResult,constraints:normal.out.constraints,module:normal.out.module},cancelled:report(cancelled),denial:report(denial),moduleLate:report(moduleLate),timed:report(timed),setupStall:{...report(setupStall),setupTimers},malformed:report(malformed)}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class MicrophoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui'/'microphone.js')],capture_output=True,text=True,timeout=10)
        if result.returncode:raise AssertionError(result.stderr)
        cls.report=json.loads(result.stdout)

    def test_explicit_start_stop_releases_before_one_ready_message(self):
        self.assertEqual(self.report['before'],0)
        value=self.report['normal']
        self.assertEqual(value['calls'],1);self.assertFalse(value['constraints']['video'])
        self.assertNotIn('sampleRate',value['constraints']['audio'])
        self.assertGreaterEqual(value['releasedBeforeResult'],1)
        self.assertEqual(value['ready'],[46]);self.assertEqual(value['closes'],1)
        self.assertFalse(value['active']);self.assertEqual(value['timers'],0)
        self.assertEqual(value['module'],'/capture-worklet.js')

    def test_late_permission_after_cancel_stops_stream_without_context(self):
        value=self.report['cancelled']
        self.assertEqual(value['tracks'],1);self.assertEqual(value['contexts'],0)
        self.assertEqual(value['ready'],[]);self.assertFalse(value['active'])

    def test_permission_denial_does_not_retry_or_expose_error(self):
        value=self.report['denial']
        self.assertEqual(value['states'],['permission','permission-denied'])
        self.assertEqual(value['contexts'],0);self.assertEqual(value['ready'],[])
        self.assertNotIn('PRIVATE_CANARY',str(value))

    def test_cancel_during_module_load_releases_and_creates_no_node(self):
        value=self.report['moduleLate']
        self.assertEqual(value['closes'],1);self.assertEqual(value['nodes'],0)
        self.assertGreaterEqual(value['tracks'],1);self.assertFalse(value['active'])

    def test_unresolved_module_setup_has_deadline_and_releases_capture(self):
        value=self.report['setupStall']
        self.assertEqual(value['setupTimers'],1)
        self.assertIn('starting',value['states'])
        self.assertGreaterEqual(value['tracks'],1);self.assertEqual(value['closes'],1)
        self.assertEqual(value['nodes'],0);self.assertFalse(value['active'])

    def test_stop_timeout_or_overcap_worklet_data_discards_and_releases(self):
        for key in ['timed','malformed']:
            value=self.report[key]
            self.assertEqual(value['ready'],[]);self.assertEqual(value['closes'],1)
            self.assertGreaterEqual(value['tracks'],1);self.assertFalse(value['active'])
