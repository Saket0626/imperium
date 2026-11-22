/* Recognition-gated real worklet/browser source VM, not a microphone or listener. */
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {harness} from './test_voice_capture.mjs';

const sine=(n,amplitude=.2)=>Float32Array.from({length:n},(_,i)=>amplitude*Math.sin(2*Math.PI*320*i/16000));
async function watching(auto=false){
  const h=harness();h.receive({type:'ready',asr:true,capture_protocol:'vance-capture-v2',interruption_protocol:'vance-recognition-interruption-v1',expires_in:60});
  h.element('barge').checked=true;h.element('auto').checked=auto;await h.element('mic').onclick();h.element('finish').onclick();
  const first=h.events.findLast(e=>e.type==='mic-finish').capture;
  h.receive({type:'transcript',capture:first,text:'Fixture reply',final:true,review_required:!auto});
  if(!auto){
    h.element('barge').onchange();
    assert.equal(h.events.filter(e=>e.type==='mic-start').length,1);
    h.element('form').onsubmit({preventDefault(){}});
  }
  const request=auto?first:h.events.findLast(e=>e.type==='text').request;
  h.receive({type:'turn',generation:1,text:'Fixture reply',request});
  const capture=h.events.findLast(e=>e.type==='mic-start');assert.equal(capture.watch,true);assert.equal(capture.generation,1);
  return {h,capture};
}
const {h,capture}=await watching();h.feed(sine(8000));
assert.equal(h.events.filter(e=>e.type==='interrupt').length,0); // Loud alone never stops current-server playback.
const starts=h.events.filter(e=>e.type==='mic-start').length;
h.receive({type:'speech-confirmed',capture:capture.capture,generation:0,review_required:false});assert.equal(h.events.filter(e=>e.type==='interrupt').length,0);
h.receive({type:'speech-confirmed',capture:'f'.repeat(24),generation:1,review_required:false});assert.equal(h.events.filter(e=>e.type==='interrupt').length,0);
h.receive({type:'speech-confirmed',capture:capture.capture,generation:1,review_required:false,source_samples:8000});
const stop=h.events.findLast(e=>e.type==='interrupt');assert.equal(stop.capture,capture.capture);
assert.equal(h.events.filter(e=>e.type==='mic-start').length,starts);
assert.ok(!h.events.some(e=>e.type==='mic-cancel'&&e.capture===capture.capture));
h.feed(sine(1600));h.element('finish').onclick();
assert.equal(h.events.findLast(e=>e.type==='mic-finish').capture,capture.capture);
const packets=h.events.filter(e=>e.type==='binary'&&new DataView(e.buffer).getUint8(4)===parseInt(capture.capture.slice(0,2),16));
assert.deepEqual(packets.map(e=>new DataView(e.buffer).getUint32(16)),[0,1,2,3,4,5]);

const {h:r,capture:rc}=await watching(true);r.feed(sine(1600));
r.receive({type:'speech-confirmed',capture:rc.capture,generation:1,review_required:true});r.element('finish').onclick();
r.receive({type:'transcript',capture:rc.capture,text:'Playback plus actually Friday',final:true});
assert.equal(r.element('text').value,'Playback plus actually Friday');assert.ok(!r.events.some(e=>e.type==='text'));

const {h:e,capture:ec}=await watching();const cancellations=e.events.filter(v=>v.type==='cancel-reply'||v.type==='interrupt').length;
e.feed(sine(80));e.receive({type:'watch-ended',capture:ec.capture});
const renewed=e.events.findLast(v=>v.type==='mic-start');assert.notEqual(renewed.capture,ec.capture);assert.equal(renewed.watch,true);
assert.equal(e.events.filter(v=>v.type==='cancel-reply'||v.type==='interrupt').length,cancellations);
e.element('barge').checked=false;e.element('barge').onchange();assert.equal(e.tracks[0].stops,1);
e.receive({type:'speech-confirmed',capture:ec.capture,generation:1,review_required:false});assert.equal(e.events.filter(v=>v.type==='interrupt').length,0);

const {h:q,capture:qc}=await watching(true);q.receive({type:'speech-confirmed',capture:qc.capture,generation:1,review_required:false});
q.feed(sine(32000,.008));assert.equal(q.events.filter(v=>v.type==='mic-finish').length,1); // Initial turn only; quiet voiced correction not cut off.
q.feed(new Float32Array(19200));assert.equal(q.events.filter(v=>v.type==='mic-finish').length,2);

const {h:p,capture:pc}=await watching();p.element('priority').onclick();
assert.equal(p.tracks[0].stops,1);assert.equal(p.element('speak').checked,false);
const after=p.events.length;p.receive({type:'speech-confirmed',capture:pc.capture,generation:1,review_required:false});assert.equal(p.events.length,after);

const {h:n,capture:nc}=await watching();
n.receive({type:'reply',generation:1,text:'A complete reply.',voice:{speed:1}});
n.utterances[0].onstart();n.utterances[0].onend();
n.receive({type:'speech-confirmed',capture:nc.capture,generation:1,review_required:false,source_samples:14400});
assert.equal(n.events.findLast(v=>v.type==='interrupt').capture,nc.capture);
assert.equal(n.element('finish').disabled,false);
const finished=JSON.parse(vm.runInContext('JSON.stringify(samples.at(-1))',n.ctx));
assert.equal(finished.interruption_basis,undefined);
assert.equal(finished.detection_source_samples,undefined);
assert.equal(finished.cancel_requested_at,undefined);

export const report={passed:true,checks:['loud-alone-does-not-stop-recognition-mode','stale-confirmation-cannot-stop-current-turn','confirmed-stop-preserves-capture-and-sample-sequence',
 'echo-contamination-forces-manual-review','bounded-watch-renewal-does-not-cancel-reply','watch-disable-closes-microphone','quiet-confirmed-turn-retains-patience','priority-mute-rejects-late-watch-results','recognition-after-completion-keeps-capture-without-stop-metrics'],
 evidence:'real browser/worklet source VM, simulated recognition events; no acoustic or human proof'};
