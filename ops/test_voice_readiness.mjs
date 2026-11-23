/* Actual browser source VM; synthetic lifecycle, no microphone or acoustic proof. */
import assert from 'node:assert/strict';
import {harness} from './test_voice_capture.mjs';

const protocol='vance-capture-v2';
const preparing=h=>h.receive({type:'ready',asr:false,recognition:{state:'preparing',elapsed_ms:null},capture_protocol:protocol,expires_in:60});
const crewKeepalive={crew_heartbeat_protocol:'vance-crew-heartbeat-v1'};
{
  let closed=0;
  const h=harness({ready:crewKeepalive,close(){closed++;}});
  await h.element('mic').onclick();
  h.receive({type:'turn',generation:1,text:'Private crew fixture'});
  h.receive({type:'reply',generation:1,text:'A local synthetic reply.',voice:{speed:1}});
  h.element('text').value='Unsubmitted draft';
  h.advance(2000);h.receive({type:'crew-keepalive'});
  h.advance(2000);h.runDue();
  assert.equal(h.tracks[0].stops,0);assert.equal(closed,0);
  h.advance(2000);h.runDue(); // Socket is still open and no close event arrives.
  assert.equal(h.tracks[0].stops,1);assert.equal(closed,1);
  assert.equal(h.element('thread').children.length,0);assert.equal(h.element('text').value,'');
  assert.equal(h.element('send').disabled,true);assert.equal(h.element('mic').disabled,true);
  assert.ok(h.events.some(e=>e.type==='cancel-playback'&&e.at===6000));
  assert.match(h.element('status').textContent,/lost contact/);
  h.receive({type:'crew-keepalive'});h.receive({type:'reply',generation:1,text:'Late private reply'});
  assert.equal(h.utterances.length,1);assert.equal(closed,1);
}
{
  const h=harness({ready:crewKeepalive});
  await h.element('mic').onclick();
  h.suspend(4500); // Wall time elapsed while the monotonic clock and timers were suspended.
  h.receive({type:'crew-keepalive'}); // A buffered frame cannot reopen an expired session.
  assert.equal(h.tracks[0].stops,1);assert.match(h.element('status').textContent,/lost contact/);
}
{
  const h=harness();
  await h.element('mic').onclick();
  h.advance(60000);h.runDue(); // Explicit expiry does not wait for the close handshake.
  assert.equal(h.tracks[0].stops,1);assert.match(h.element('status').textContent,/Private session ended/);
}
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
  const h=harness();
  h.receive({type:'turn',generation:1,text:'Private crew fixture'});
  h.receive({type:'reply',generation:1,text:'Private reply.',voice:{speed:1}});
  h.element('text').value='Unsent draft';h.element('partial').textContent='Private partial';
  h.disconnect();
  assert.equal(h.element('thread').children.length,0);
  assert.equal(h.element('text').value,'');assert.equal(h.element('partial').textContent,'');
  assert.equal(h.element('export').disabled,true);
  h.receive({type:'turn',generation:2,text:'Late private turn'});
  h.receive({type:'reply',generation:2,text:'Late private reply.',voice:{speed:1}});
  preparing(h);
  assert.equal(h.element('thread').children.length,0);
  assert.equal(h.utterances.length,1);
  assert.equal(h.element('send').disabled,true);
}
{
  const h=harness();
  const muted={active:true,context:'drycrew',recall:'facts',checkins:'off',muted:true};
  h.receive({type:'ready',asr:true,capture_protocol:protocol,expires_in:60,company:muted});
  assert.equal(h.element('speak').checked,false);
  assert.equal(h.element('mic').disabled,true);
  await h.element('mic').onclick();assert.equal(h.tracks.length,0);
  h.receive({type:'turn',generation:1,text:'Company status'});
  h.receive({type:'reply',generation:1,text:'Company is paused.',voice:{},company:muted});
  assert.equal(h.utterances.length,0);
  h.receive({type:'turn',generation:2,text:'Resume company'});
  h.receive({type:'reply',generation:2,text:'Resumed.',voice:{},company:{...muted,muted:false}});
  assert.equal(h.utterances.length,0);
  assert.equal(h.element('mic').disabled,false);
  assert.equal(h.element('speak').checked,false);
}
{
  const h=harness();
  const company={active:true,context:'drycrew',recall:'facts',checkins:'off',scope:3};
  h.receive({type:'ready',asr:true,capture_protocol:protocol,expires_in:60,company});
  await h.element('mic').onclick();
  const capture=h.events.find(e=>e.type==='mic-start').capture;
  h.receive({type:'turn',generation:1,text:'A local fixture.'});
  h.receive({type:'reply',generation:1,text:'A local synthetic reply.',voice:{speed:1},company});
  assert.equal(h.utterances.length,1);
  const cancels=h.events.filter(e=>e.type==='cancel-playback').length;
  h.receive({type:'context-changed',generation:2,company:{...company,muted:true,scope:4}});
  assert.ok(h.events.filter(e=>e.type==='cancel-playback').length>cancels);
  assert.equal(h.tracks[0].stops,1);
  assert.equal(h.element('mic').disabled,true);
  assert.equal(h.element('speak').disabled,true);
  assert.equal(h.element('thread').children.length,0);
  assert.match(h.element('status').textContent,/Muted for human communication/);
  const binary=h.events.filter(e=>e.type==='binary').length;
  h.nodes[0].port.onmessage({data:{pcm:new ArrayBuffer(3200),capture,start:0}});
  h.receive({type:'transcript',capture,text:'A stale transcript',final:true});
  h.receive({type:'reply',generation:1,text:'A stale reply.',voice:{speed:1},company});
  assert.equal(h.events.filter(e=>e.type==='binary').length,binary);
  assert.equal(h.utterances.length,1);
  assert.equal(h.element('text').value,'');
  assert.equal(h.element('thread').children.length,0);
  assert.equal(h.element('mic').disabled,true);
}
{
  const h=harness();
  const company={active:false,context:null,recall:null,checkins:'off',scope:0};
  h.receive({type:'ready',asr:true,capture_protocol:protocol,expires_in:60,company});
  await h.element('mic').onclick();
  h.receive({type:'turn',generation:1,text:'A local fixture.'});
  h.receive({type:'reply',generation:1,text:'A local synthetic reply.',voice:{speed:1},company});
  const cancels=h.events.filter(e=>e.type==='cancel-playback').length;
  h.receive({type:'priority-stop',control:'newest'});
  assert.equal(h.events.filter(e=>e.type==='cancel-playback').length,cancels+1);
  assert.equal(h.tracks[0].stops,1);
  assert.equal(h.element('mic').disabled,true);
  assert.equal(h.element('send').disabled,true);
  assert.match(h.element('status').textContent,/Saving the mute/);
  h.receive({type:'context-changed',control:'old',generation:3,company});
  h.receive({type:'reply',generation:1,text:'A stale reply.',voice:{speed:1},company});
  h.element('text').value='Resume company';h.element('form').onsubmit({preventDefault(){}});
  assert.equal(h.utterances.length,1);
  assert.equal(h.events.some(e=>['priority-received','text'].includes(e.type)),false);
  h.receive({type:'context-changed',control:'newest',generation:4,company:{...company,muted:true,scope:4}});
  assert.deepEqual(h.events.filter(e=>e.type==='priority-received').map(e=>e.control),['newest']);
  assert.equal(h.element('send').disabled,false);
  assert.equal(h.element('mic').disabled,true);
  assert.match(h.element('company-state').textContent,/Media paused for human communication/);
}
{
  const h=harness();
  h.receive({type:'ready',asr:true,capture_protocol:protocol,expires_in:60,priority_pending:'recovery'});
  assert.equal(h.element('speak').checked,false);
  assert.equal(h.element('mic').disabled,true);
  assert.equal(h.element('send').disabled,true);
  await h.element('mic').onclick();
  assert.equal(h.tracks.length,0);
}
{
  const h=harness();preparing(h);
  h.receive({type:'recognition-state',state:'ready',capture_protocol:'unknown'});
  assert.equal(h.element('mic').disabled,true);
  h.receive({type:'recognition-state',state:'unknown',capture_protocol:protocol});
  assert.equal(h.element('mic').disabled,true);assert.equal(h.tracks.length,0);
}
export const report={passed:true,checks:['preparing-text-usable-without-mic','stop-during-preparation-and-explicit-mic-start','ready-does-not-overwrite-pending-status','failed-preparation-keeps-text','recognizer-loss-stops-owned-media','closed-session-drops-late-readiness','closed-session-clears-private-view','muted-reconnect-requires-explicit-resume','operator-mute-discards-active-and-late-media','priority-stop-before-journal','unsettled-reconnect-stays-silent','unknown-state-or-protocol-stays-disabled'],evidence:'actual browser source VM with synthetic state; no physical microphone, playback or hearing'};
{
  const h=harness(),company={active:true,context:'habitat',recall:'facts',checkins:'off',scope:3};
  h.receive({type:'ready',expires_in:60,company});
  const pane=h.element('home-drafts');assert.equal(pane.hidden,false);
  pane.open=true;pane.ontoggle();
  const listing=h.events.at(-1);
  h.receive({type:'home-drafts',request:listing.request,scope:3,drafts:[],more:false});
  h.element('home-to').value='fixture@example.test';
  h.element('home-subject').value='A note';
  h.element('home-body').value='Private unsent draft';
  h.element('home-form').onsubmit({preventDefault(){}});
  const saving=h.events.at(-1);
  assert.equal(saving.operation,'save');
  assert.equal(saving.payload.body,'Private unsent draft');
  assert.equal(h.element('home-body').disabled,true);
  assert.equal(h.events.some(e=>e.type==='text'&&e.text.includes('Private unsent draft')),false);
  h.receive({type:'home-drafts-reset',company:{...company,context:'drycrew',scope:4}});
  assert.equal(pane.open,false);assert.equal(h.element('home-body').value,'');
  h.receive({type:'home-drafts',request:saving.request,scope:3,draft:{id:'x',payload:saving.payload}});
  assert.equal(h.element('home-body').value,'');assert.equal(h.utterances.length,0);
  pane.open=true;pane.ontoggle();
  h.element('home-body').value='Another private draft';
  h.disconnect();
  assert.equal(pane.hidden,true);assert.equal(h.element('home-body').value,'');
  report.checks.push('private-draft-scope-and-disconnect');
}
{
  const h=harness(),company={active:true,context:'habitat',recall:'facts',checkins:'off',scope:3};
  h.receive({type:'ready',expires_in:60,company});
  const pane=h.element('home-drafts');pane.open=true;pane.ontoggle();
  const listing=h.events.at(-1);
  const original={id:'a'.repeat(32),version:'b'.repeat(32),editable:false,
    payload:{to:'fixture@example.test',subject:'A note',body:'Private unsent draft'}};
  h.receive({type:'home-drafts',request:listing.request,scope:3,drafts:[{id:original.id,subject:'A note'}],more:false});
  h.element('home-list').value=original.id;h.element('home-open').onclick();
  const reading=h.events.at(-1);assert.equal(reading.operation,'read');
  h.receive({type:'home-drafts',request:reading.request,scope:3,draft:original});
  assert.equal(h.element('home-save').textContent,'Save a new copy');
  h.element('home-body').value='A revised note';
  h.element('home-form').onsubmit({preventDefault(){}});
  const saving=h.events.at(-1);
  assert.equal(saving.operation,'copy');assert.equal(saving.id,original.id);
  assert.equal(saving.version,original.version);assert.equal(saving.payload.body,'A revised note');
  assert.equal(h.events.some(e=>e.type==='text'),false);
  report.checks.push('frozen-draft-copy-keeps-source-and-version');
}
