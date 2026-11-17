/* Source VM only: local timing metadata has no playback/execution authority. */
import assert from 'node:assert/strict';
import {harness} from './test_voice_capture.mjs';

const h=harness();await h.element('mic').onclick();const capture=h.events.find(e=>e.type==='mic-start').capture;
const event={type:'speech-activity',capture,phase:'speech',source_start_sample:0,source_end_sample:1536,mode:'shadow'};
const before=h.events.length;h.receive(event);h.receive({...event,phase:'silence'});
assert.equal(h.events.length,before);assert.equal(h.utterances.length,0);
const blobs=[];h.ctx.URL={createObjectURL(blob){blobs.push(blob);return 'blob:fixture';},revokeObjectURL(){}};
h.ctx.document.createElement=()=>({click(){}});
h.element('export').onclick();let reportData=JSON.parse(await blobs.pop().text());assert.equal(reportData.local_speech_timing.length,2);
h.receive({...event,capture:'f'.repeat(24)});h.receive({...event,source_start_sample:-1});h.receive({...event,mode:'active'});
h.element('export').onclick();reportData=JSON.parse(await blobs.pop().text());assert.equal(reportData.local_speech_timing.length,2);
for(let i=0;i<105;i++)h.receive(event);
h.element('export').onclick();reportData=JSON.parse(await blobs.pop().text());assert.equal(reportData.local_speech_timing.length,100);
assert.ok(reportData.local_speech_timing.every(r=>Object.keys(r).sort().join(',')==='phase,received_at_ms,source_end_sample,source_start_sample'));
const had=h.events.length;h.receive({type:'speech-activity-unavailable',capture});assert.equal(h.events.length,had);
assert.match(h.element('activity-state').textContent,/unavailable/);
h.receive({type:'context-changed',generation:1,company:{active:false}});
h.element('export').onclick();reportData=JSON.parse(await blobs.pop().text());assert.equal(reportData.local_speech_timing.length,0);
export const report={passed:true,checks:['timing-has-no-playback-or-execution-authority','stale-or-invalid-metadata-ignored','bounded-export-has-no-audio-or-scores','provider-loss-does-not-stop-conversation','private-context-clears-local-timings'],evidence:'browser/worklet source VM, simulated shadow metadata; no microphone or acoustic proof'};
