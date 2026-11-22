/* Browser event timing contracts; synthetic clocks, no microphone or hearing. */
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {harness} from './test_voice_capture.mjs';

const make=()=>harness();
function text(h,generation=1,body='A short answer.',timing={}){
  h.element('text').value='A synthetic question';h.element('form').onsubmit({preventDefault(){}});
  const request=h.events.findLast(e=>e.type==='text').request;
  h.advance(20);h.receive({type:'turn',request,generation,text:'A synthetic question'});
  h.advance(80);h.receive({type:'reply',request,generation,text:body,voice:{speed:1},timing});
}
const samples=h=>JSON.parse(vm.runInContext('JSON.stringify(samples)',h.ctx));

// Stop during playback must cancel locally before any reply teardown reaches transport.
const transportDelay=300;
const delayed=harness({send(payload){if(JSON.parse(payload).type==='interrupt')delayed.advance(transportDelay);}});
text(delayed);delayed.utterances[0].onstart();
delayed.utterances[0].onboundary({name:'word',charIndex:2});
const beforeStop=delayed.events.length;
delayed.element('stop').onclick();
assert.deepEqual(delayed.events.slice(beforeStop).map(event=>event.type),['cancel-playback','interrupt','cancel-reply']);
assert.equal(delayed.events.at(-2).heard,2);
assert.equal(delayed.events.at(-1).at-delayed.events[beforeStop].at,transportDelay);
assert.equal(samples(delayed)[0].stop_command_to_cancel_return_ms,0);

// First Stop and first terminal callback stay fixed across duplicate callbacks.
const cancelled=make();text(cancelled);const old=cancelled.utterances[0];old.onstart();
cancelled.advance(100);cancelled.element('stop').onclick();cancelled.advance(20);old.onerror();
assert.equal(samples(cancelled)[0].stop_to_synthesis_event_ms,20);
cancelled.advance(100);old.onend();
assert.equal(samples(cancelled)[0].stop_to_synthesis_event_ms,20);
cancelled.element('stop').onclick();cancelled.advance(100);old.onend();
assert.equal(samples(cancelled)[0].cancel_requested_at,200);
assert.equal(samples(cancelled)[0].stop_to_synthesis_event_ms,20);

const typed=make();text(typed,1,'First sentence. Second sentence.',{model_ms:50,proposal_ms:2,tool_ms:null,work_status:{private:'never-export'},received_reply_ms:99999});
assert.equal(samples(typed)[0].received_reply_ms,100);
assert.equal(samples(typed)[0].submit_to_turn_ms,20);
assert.equal(samples(typed)[0].turn_to_reply_ms,80);
assert.equal(samples(typed)[0].reply_to_synthesis_request_ms,0);
vm.runInContext('endSpeech=999999',typed.ctx); // Legacy mutable clock cannot rebase this turn.
typed.advance(30);typed.utterances[0].onstart();typed.advance(10);typed.utterances[0].onboundary({name:'word',charIndex:2});
typed.advance(50);typed.utterances[0].onboundary({name:'word',charIndex:5});
assert.equal(samples(typed)[0].synthesis_start_ms,130);
assert.equal(samples(typed)[0].synthesis_request_to_start_event_ms,30);
assert.equal(samples(typed)[0].synthesis_start_to_first_word_event_ms,10);
typed.utterances[0].onend();assert.equal(samples(typed)[0].synthesis_request_to_end_event_ms,null);
typed.advance(100);typed.utterances[1].onstart();typed.utterances[1].onend();
assert.equal(samples(typed)[0].synthesis_request_to_end_event_ms,190);
assert.equal(samples(typed)[0].model_ms,50);
assert.equal(samples(typed)[0].first_intelligible_audio_ms,null);
assert.equal(samples(typed)[0].acoustic_stop_ms,null);
assert.ok(!JSON.stringify(samples(typed)).includes('never-export'));
typed.element('stop').onclick();
assert.equal(samples(typed)[0].cancel_requested_at,undefined);
assert.equal(samples(typed)[0].stop_command_to_cancel_return_ms,undefined);
assert.equal(samples(typed)[0].interrupted,undefined);

const captured=make();captured.element('auto').checked=true;await captured.element('mic').onclick();
captured.feed(Float32Array.from({length:3200},(_,i)=>.2*Math.sin(2*Math.PI*320*i/16000)));
captured.element('finish').onclick();const capture=captured.events.find(e=>e.type==='mic-finish').capture;
captured.advance(30);captured.receive({type:'transcript',capture:'f'.repeat(24),final:true,text:'stale',timing:{asr_feed_ms:999}});
captured.receive({type:'transcript',capture,final:true,text:'hello',timing:{asr_feed_ms:5.5,asr_feed_calls:2,asr_flush_ms:1,private_text:'never-export'}});
captured.receive({type:'turn',request:capture,generation:1,text:'hello'});
captured.advance(40);captured.receive({type:'reply',request:capture,generation:1,text:'A reply.',voice:{speed:1},timing:{model_ms:-1,proposal_ms:'2',tool_ms:Infinity}});
const audio=samples(captured)[0];assert.equal(audio.input_kind,'audio');assert.equal(audio.finish_send_to_transcript_ms,30);
assert.equal(audio.asr_feed_ms,5.5);assert.equal(audio.asr_feed_calls,2);assert.equal(audio.asr_flush_ms,1);
assert.equal(audio.model_ms,undefined);assert.ok(!JSON.stringify(audio).includes('never-export'));
assert.ok(audio.activity_to_finish_request_ms>=0);

const presentationReady={type:'ready',expires_in:60,presentation_protocol:'vance-reply-presentation-v1'};
const silent=make();silent.receive(presentationReady);silent.element('speak').checked=false;text(silent);
assert.equal(silent.utterances.length,0);assert.equal(samples(silent)[0].synthesis_start_ms,null);
assert.equal(samples(silent)[0].reply_to_synthesis_request_ms,null);
assert.equal(samples(silent)[0].first_intelligible_audio_ms,null);
const silentRequest=silent.events.find(e=>e.type==='text').request;
assert.deepEqual(silent.events.filter(e=>e.type==='reply-presentation').map(e=>[e.mode,e.generation,e.request]),[['text',1,silentRequest]]);
assert.ok(!silent.events.some(e=>e.type==='played'));
const voiced=make();voiced.receive(presentationReady);text(voiced);
assert.equal(voiced.utterances.length,1);
assert.equal(voiced.events.find(e=>e.type==='reply-presentation').mode,'speech');
const legacy=make();text(legacy);
assert.ok(!legacy.events.some(e=>e.type==='reply-presentation'));

function statusOffer(h,generation){
  h.element('text').value='What happened with the task?';h.element('form').onsubmit({preventDefault(){}});
  const request=h.events.findLast(e=>e.type==='text').request;
  h.receive({type:'turn',request,generation,text:'What happened with the task?'});
  h.receive({type:'playback-pending',request:'wrong',generation});
  assert.equal(h.events.filter(e=>e.type==='prepare-playback').length,0);
  const offer={type:'playback-pending',request,generation};
  h.receive(offer);h.receive(offer);
  const prepares=h.events.filter(e=>e.type==='prepare-playback');
  assert.equal(prepares.length,1);
  assert.equal(prepares[0].request,request);
  assert.equal(h.utterances.length,0);
  assert.equal(h.element('thread').children.length,1);
  return {type:'reply',request,generation,text:'The fixture event was verified.',voice:{speed:1.1},timing:{playback_refresh_ms:3.5}};
}

const gated=make();const fresh=statusOffer(gated,1);gated.advance(7);gated.receive(fresh);
assert.equal(gated.utterances.length,1);
assert.equal(gated.utterances[0].text,fresh.text);
assert.equal(gated.utterances[0].rate,1.1);
assert.equal(samples(gated)[0].playback_request_to_reply_ms,7);
assert.equal(samples(gated)[0].playback_refresh_ms,3.5);
gated.receive(fresh);assert.equal(gated.utterances.length,1);

const stopped=make();const late=statusOffer(stopped,1);stopped.element('stop').onclick();stopped.receive(late);
assert.equal(stopped.utterances.length,0);
assert.ok(!stopped.events.some(e=>e.type==='played'));
console.log(JSON.stringify({passed:true,checks:['local-stop-and-prefix-before-request-cancel','first-cancel-event','pinned-turn-stages','idle-stop-excluded','capture-correlated-decoder','text-only-no-audio-claim','generation-bound-presentation','status-requires-fresh-playback','stop-fences-status-playback']}));
