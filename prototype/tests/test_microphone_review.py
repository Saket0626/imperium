"""Stop while AudioContext.resume is still pending must keep its one-second release."""
import json
from pathlib import Path
import subprocess
import unittest

SCRIPT = r'''
const fs=require('fs'),vm=require('vm');
const window={};vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{window,ArrayBuffer,Number,Promise,Error,Object});
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
const flush=()=>new Promise(setImmediate);
(async()=>{
 const out={calls:0,tracks:0,closes:0,states:[],timers:new Map()};let timer=0;
 const stream={getTracks:()=>[{stop(){out.tracks++;}}]};
 const node={port:{postMessage(){}},connect(){},disconnect(){}};
 const resume=deferred();
 const context={sampleRate:48000,state:'running',audioWorklet:{addModule:async()=>{}},createMediaStreamSource:()=>({connect(){},disconnect(){}}),destination:{},resume:()=>resume.promise,close(){out.closes++;}};
 const controller=new window.ImperiumMicrophone.Controller({getUserMedia:async()=>{out.calls++;return stream;},createContext:()=>context,createNode:()=>node,setTimer:(fn,ms)=>{out.timers.set(++timer,{fn,ms});return timer;},clearTimer:id=>out.timers.delete(id),onState:s=>out.states.push(s)});
 const pending=controller.start();
 await flush();
 controller.stop();
 resume.resolve();
 await pending;
 const beforeDeadline={states:out.states.slice(),timers:[...out.timers.values()].map(item=>item.ms),tracks:out.tracks,closes:out.closes,active:controller.active};
 for (const item of [...out.timers.values()]) item.fn();
 const afterDeadline={states:out.states.slice(),tracks:out.tracks,closes:out.closes,active:controller.active,calls:out.calls};
 process.stdout.write(JSON.stringify({beforeDeadline,afterDeadline}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''


class MicrophoneStopResumeReviewTests(unittest.TestCase):
    def test_stop_during_unresolved_resume_keeps_one_second_release(self):
        result = subprocess.run(
            ['node', '-e', SCRIPT, str(Path(__file__).resolve().parents[1] / 'ui' / 'microphone.js')],
            capture_output=True, text=True, timeout=10)
        if result.returncode:
            self.fail(result.stderr)
        report = json.loads(result.stdout)
        before = report['beforeDeadline']
        self.assertEqual(before['states'], ['permission', 'starting', 'stopping'])
        self.assertEqual(before['timers'], [1000])
        self.assertGreaterEqual(before['tracks'], 1)
        self.assertEqual(before['closes'], 0)
        self.assertTrue(before['active'])
        after = report['afterDeadline']
        self.assertEqual(after['states'], ['permission', 'starting', 'stopping', 'capture-timeout'])
        self.assertEqual(after['closes'], 1)
        self.assertFalse(after['active'])
        self.assertEqual(after['calls'], 1)
