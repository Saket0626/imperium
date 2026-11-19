/* Actual browser source VM; synthetic lifecycle, no microphone or acoustic proof. */
import assert from 'node:assert/strict';
import {harness} from './test_voice_capture.mjs';

const protocol='vance-capture-v2';
const preparing=h=>h.receive({type:'ready',asr:false,recognition:{state:'preparing',elapsed_ms:null},capture_protocol:protocol,expires_in:60});
{
  const h=harness();preparing(h);
  assert.equal(h.element('send').disabled,false);assert.equal(h.element('stop').disabled,false);
  assert.equal(h.element('mic').disabled,true);assert.match(h.element('status').textContent,/You can type now/);
  await h.element('mic').onclick();assert.equal(h.tracks.length,0);
  h.element('text').value='What time is it?';h.element('form').onsubmit({preventDefault(){}});
  assert.equal(h.events.at(-1).text,'What time is it?');
}
{
  const h=harness();preparing(h);
  h.element('stop').onclick();assert.ok(h.events.some(e=>e.type==='interrupt'));
  h.receive({type:'recognition-state',state:'ready',elapsed_ms:1400,capture_protocol:protocol});
  assert.equal(h.element('mic').disabled,false);assert.equal(h.tracks.length,0);
  await h.element('mic').onclick();assert.equal(h.tracks.length,1);
  assert.ok(h.events.some(e=>e.type==='mic-start'));await h.element('leave').onclick();
}
{
  const h=harness();preparing(h);
  h.element('text').value='hello';h.element('form').onsubmit({preventDefault(){}});
  h.receive({type:'turn',generation:1,text:'hello'});
  h.receive({type:'progress',stage:'reply',generation:1,message:'Still checking.'});
  const status=h.element('status').textContent;
  h.receive({type:'recognition-state',state:'ready',elapsed_ms:1500,capture_protocol:protocol});
  assert.equal(h.element('status').textContent,status);assert.equal(h.element('mic').disabled,false);
}
{
  const h=harness();preparing(h);
  h.receive({type:'recognition-state',state:'unavailable',elapsed_ms:5000,capture_protocol:protocol});
  assert.equal(h.element('mic').disabled,true);assert.equal(h.element('send').disabled,false);
  await h.element('mic').onclick();assert.equal(h.tracks.length,0);
}
{
  const h=harness();await h.element('mic').onclick();const track=h.tracks[0];
  h.receive({type:'recognition-state',state:'unavailable',capture_protocol:protocol});
  assert.equal(h.element('mic').disabled,true);assert.equal(track.stops,1);
  await Promise.resolve();
}
{
  const h=harness();preparing(h);h.disconnect();const status=h.element('status').textContent;
  h.receive({type:'recognition-state',state:'ready',elapsed_ms:1000,capture_protocol:protocol});
  assert.equal(h.element('mic').disabled,true);assert.equal(h.element('status').textContent,status);
  await h.element('mic').onclick();assert.equal(h.tracks.length,0);
}
{
  const h=harness();preparing(h);
  h.receive({type:'recognition-state',state:'ready',capture_protocol:'unknown'});
  assert.equal(h.element('mic').disabled,true);
  h.receive({type:'recognition-state',state:'unknown',capture_protocol:protocol});
  assert.equal(h.element('mic').disabled,true);assert.equal(h.tracks.length,0);
}
export const report={passed:true,checks:['preparing-text-usable-without-mic','stop-during-preparation-and-explicit-mic-start','ready-does-not-overwrite-pending-status','failed-preparation-keeps-text','recognizer-loss-stops-owned-media','closed-session-drops-late-readiness','unknown-state-or-protocol-stays-disabled'],evidence:'actual browser source VM with synthetic state; no physical microphone, playback or hearing'};
