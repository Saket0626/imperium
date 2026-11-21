/* Actual browser/worklet source VM. Recognition/endpoint decisions are fixtures. */
import assert from 'node:assert/strict';
import {harness} from './test_voice_capture.mjs';

const tone=(n,amp=.2)=>Float32Array.from({length:n},(_,i)=>amp*Math.sin(2*Math.PI*320*i/16000));
async function setup(explicit=false, voice={}){
  const h=harness();h.receive({type:'ready',asr:true,capture_protocol:'vance-capture-v2',interruption_protocol:'vance-recognition-interruption-v1',endpoint_protocol:'vance-asr-endpoint-v1',expires_in:60,voice});
  h.element('auto').checked=true;if(explicit){h.element('patience').value='500';h.element('patience').oninput();}
  await h.element('mic').onclick();h.feed(tone(8000));return h;
}
const h=await setup();h.feed(new Float32Array(19200));
const check=h.events.findLast(e=>e.type==='mic-end-check');assert.ok(check);
assert.equal(h.events.filter(e=>e.type==='mic-finish').length,0);
h.receive({type:'end-decision',capture:check.capture,check:check.check,finish:false,retry_ms:200,reason:'unfinished-phrase',required_silence_ms:1900});
assert.equal(h.events.filter(e=>e.type==='mic-finish').length,0);
h.feed(new Float32Array(12800));const approved=h.events.findLast(e=>e.type==='mic-end-check');
h.receive({type:'end-decision',capture:approved.capture,check:approved.check,finish:true,retry_ms:0,reason:'silence',required_silence_ms:1900});
assert.equal(h.events.filter(e=>e.type==='mic-finish').length,1);

const stale=await setup();stale.feed(new Float32Array(19200));const old=stale.events.findLast(e=>e.type==='mic-end-check');
stale.feed(tone(1600));stale.receive({type:'end-decision',capture:old.capture,check:old.check,finish:true,required_silence_ms:1100});
assert.equal(stale.events.filter(e=>e.type==='mic-finish').length,0);
stale.element('finish').onclick();assert.equal(stale.events.filter(e=>e.type==='mic-finish').length,1);

const click=await setup();click.feed(new Float32Array(19200));
const beforeClick=click.events.findLast(e=>e.type==='mic-end-check');
click.feed(Float32Array.from({length:128},(_,i)=>i<60?.65:0));
click.receive({type:'end-decision',capture:beforeClick.capture,check:beforeClick.check,finish:true,required_silence_ms:1100});
assert.equal(click.events.filter(e=>e.type==='mic-finish').length,0);
click.feed(new Float32Array(4800));
const afterClick=click.events.findLast(e=>e.type==='mic-end-check');
assert.notEqual(afterClick.check,beforeClick.check,'an isolated click must not restart the whole silence timer');
click.receive({type:'end-decision',capture:afterClick.capture,check:afterClick.check,finish:true,required_silence_ms:1100});
assert.equal(click.events.filter(e=>e.type==='mic-finish').length,1);

const resumed=await setup();const active=resumed.events.findLast(e=>e.type==='mic-start').capture;
resumed.receive({type:'transcript',capture:active,text:'could you tell me',final:false});
resumed.feed(new Float32Array(19200));const beforeResume=resumed.events.findLast(e=>e.type==='mic-end-check');
resumed.feed(tone(256,.008));
resumed.receive({type:'end-decision',capture:active,check:beforeResume.check,finish:true,required_silence_ms:1100});
assert.equal(resumed.events.filter(e=>e.type==='mic-finish').length,0);
resumed.feed(tone(960,.008));resumed.feed(new Float32Array(16000));
assert.equal(resumed.events.findLast(e=>e.type==='mic-end-check').check,beforeResume.check);
resumed.feed(new Float32Array(3200));
assert.notEqual(resumed.events.findLast(e=>e.type==='mic-end-check').check,beforeResume.check);

const quiet=await setup();const qc=quiet.events.findLast(e=>e.type==='mic-start').capture;
quiet.receive({type:'transcript',capture:qc,text:'could you stay',final:false});quiet.feed(tone(32000,.008));
assert.equal(quiet.events.filter(e=>e.type==='mic-end-check').length,0);
quiet.feed(new Float32Array(19200));assert.ok(quiet.events.some(e=>e.type==='mic-end-check'));

const explicit=await setup(true);explicit.feed(new Float32Array(9600));const ec=explicit.events.findLast(e=>e.type==='mic-end-check');
assert.equal(ec.explicit,true);assert.equal(ec.patience_ms,500);assert.equal(ec.extra_ms,0);
explicit.receive({type:'end-decision',capture:ec.capture,check:ec.check,finish:false,reason:'manual-finish-required'});
const before=explicit.events.filter(e=>e.type==='mic-end-check').length;explicit.feed(new Float32Array(16000));
assert.equal(explicit.events.filter(e=>e.type==='mic-end-check').length,before);explicit.element('finish').onclick();
assert.equal(explicit.events.filter(e=>e.type==='mic-finish').length,1);

const saved=await setup(false,{patience_ms:1400});
saved.receive({type:'capture',capture:'room'});
saved.receive({type:'cadence',capture:'room',extra_silence_ms:200});
saved.feed(new Float32Array(19200));
assert.equal(saved.events.filter(e=>e.type==='mic-end-check').length,0);
saved.feed(new Float32Array(4400));
const savedCheck=saved.events.findLast(e=>e.type==='mic-end-check');
assert.equal(savedCheck.patience_ms,1400);assert.equal(savedCheck.extra_ms,0);assert.equal(savedCheck.explicit,false);
saved.receive({type:'voice-selected',voice:{patience_ms:null}});
assert.equal(saved.element('patience').value,'1100');
const localOverride=await setup(true,{patience_ms:1400});
localOverride.receive({type:'voice-selected',voice:{patience_ms:1700}});localOverride.feed(new Float32Array(9600));
assert.equal(localOverride.events.findLast(e=>e.type==='mic-end-check').patience_ms,500);

const progress=harness();progress.element('text').value='A fixture question';progress.element('form').onsubmit({preventDefault(){}});
const request=progress.events.find(e=>e.type==='text').request;
progress.receive({type:'turn',generation:1,request,text:'A fixture question'});
const utterances=progress.utterances.length;
progress.receive({type:'progress',generation:1,request,stage:'reply',message:"I'm still working on your reply."});
assert.equal(progress.utterances.length,utterances);assert.match(progress.element('status').textContent,/still working/);
progress.element('stop').onclick();const status=progress.element('status').textContent;
progress.receive({type:'progress',generation:1,request,stage:'reply',message:'stale'});assert.equal(progress.element('status').textContent,status);

export const report={passed:true,checks:['automatic-end-waits-for-server-suggestion','unfinished-phrase-defers-without-flushing','matching-finish-preserves-tail-path','speech-resumption-rejects-late-finish',
 'click-starts-a-fresh-check-without-resetting-patience','sustained-quiet-new-speech-resets-patience',
 'manual-finish-remains-immediate','recognized-quiet-speech-keeps-patience','explicit-patience-preserved','saved-patience-retains-phrase-guards-and-local-override','bounded-checks-fall-back-to-manual','reply-progress-is-status-only-and-stale-fenced'],
 evidence:'browser/worklet source VM, controlled ASR/decisions; no native UI or acoustic proof'};
