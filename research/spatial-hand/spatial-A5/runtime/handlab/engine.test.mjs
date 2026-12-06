import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {HandEngine} from './engine.mjs';

const demo=JSON.parse(fs.readFileSync(new URL('./demo.json',import.meta.url))).frames;
const o=(x,y)=>({x,y,size:25});
function make(gap=90,cx=320,cy=180) {
  return {thumb:o(cx-gap/2,cy),index:o(cx+gap/2,cy),middle:o(cx+10,cy-65),ring:o(cx+58,cy-80),little:o(cx+110,cy-68)};
}
function sequence() {
  const e=new HandEngine();let seq=0,t=0;
  function push(points,dt=32) {return e.update({schema:1,seq:++seq,t_ms:t+=dt,width:640,height:360,points});}
  function grab() {push(make());push(make(40));return push(make(40));}
  return {e,push,grab};
}
test('OpenCV fixture performs a selectable, continuous placement with five independent identities',()=>{
  const e=new HandEngine();const states=demo.map(f=>e.update(f));
  assert.deepEqual(states.filter(s=>s.event).map(s=>s.event),['grab','release']);
  const result=states.at(-1);
  assert(Math.abs(result.object.x-.68)<.003 && Math.abs(result.object.y-.38)<.003);
  assert(Math.abs(result.object.angleDeg-30)<.65 && Math.abs(result.object.scale-1.30)<.012);
  assert(states.some(s=>s.visible.length===4 && !s.points.middle && s.held));
  assert(states.some(s=>s.visible.length===4 && !s.points.ring && s.held));
});
test('missing one pinch marker freezes, reappearance rebases, long absence needs open',()=>{
  const {e,push,grab}=sequence();
  assert(grab().held);
  const pose=push(make(39,330)).object;
  const one=make(39,345); delete one.thumb;
  assert(push(one).frozen); assert.deepEqual(push(one).object,pose);
  assert.deepEqual(push(make(40,370)).object,pose);  // pose cannot jump on reacquisition
  assert(push(make(40,380)).object.x>pose.x);
  for(let i=0;i<6;i++)push(one);
  assert.equal(e.snapshot().held,false);
  assert(!push(make(40,350)).armed); assert(push(make(90,350)).armed);
});
test('hidden anchor can still drag; rotation and scale resume continuously',()=>{
  const {push,grab}=sequence(); assert.equal(grab().anchor,'little');
  let p=make(40,335);delete p.little;
  const a=push(p);assert(a.object.x>.50);assert.equal(a.object.angleDeg,0);
  p=make(40,335);p.little=o(340,45);
  const b=push(p);assert.deepEqual(a.object,b.object);
  p.little.x+=20;
  assert(Math.abs(push(p).object.angleDeg)>5);
});
test('a pinch away from object never grabs during a closed sweep, including startup',()=>{
  const {push}=sequence();
  assert(!push(make(40)).held);assert(!push(make(40)).held);
  push(make(100,110));push(make(40,110));
  for(let x=140;x<=320;x+=20) assert(!push(make(40,x)).held);
  push(make(90));push(make(40));assert(push(make(40)).held);
});
test('stale/reordered observations and fresh-clock gap cannot advance the task',()=>{
  const {e,push,grab}=sequence();grab(); const before=e.snapshot();
  for(const params of [{seq:before.seq,t_ms:before.t_ms+5},{seq:99,t_ms:before.t_ms-5}]) {
    assert(e.update({schema:1,...params,width:640,height:360,points:make(36,460)}).rejected);
    assert.deepEqual(e.snapshot(),before);
  }
  const gap=push(make(36,450),180);assert.equal(gap.event,'loss');assert(!gap.held);assert.deepEqual(gap.object,before.object);
  assert.throws(()=>push({thumb:{x:1,y:2,size:0}}));
});
test('transport timeout keeps placement and prevents reclutch from closed hand',()=>{
  const {e,push,grab}=sequence();grab();const pose=push(make(40,350)).object;
  assert.equal(e.expire().event,'loss'); assert.deepEqual(e.snapshot().visible,[]);
  assert.deepEqual(push(make(39,320)).object,pose);assert(!e.snapshot().armed);
});
test('fit calibration needs both independently observed, stable, distinct postures',()=>{
  const {e,push}=sequence();assert(!e.calibratePinch('open').ok);
  for(let i=0;i<8;i++)push(make(110));
  assert(e.calibratePinch('open').ok);assert(!e.calibratePinch('closed').ok);
  for(let i=0;i<8;i++)push(make(60));
  const c=e.calibratePinch('closed');assert(c.ok && c.threshold.closed>2.4);
  push(make(110));push(make(60));assert(push(make(60)).held);
});
test('bad frames, bad axes and unknown hand identities fail validation without mutation',()=>{
  const {e,grab}=sequence();grab();const initial=e.snapshot();
  for (const bad of [{schema:2},{width:0},{points:{pinky:o(50,50)}},{points:{index:o(-1,50)}},{points:{index:o(2,NaN)}}])
    assert.throws(()=>e.update({schema:1,seq:99,t_ms:999,width:640,height:360,points:{},...bad}));
  assert.deepEqual(e.snapshot(),initial);
});
test('a 120 Hz source grabs on the second distinct closed frame',()=>{
  const {push}=sequence();push(make(95),8.333);push(make(64),8.333);
  assert.equal(push(make(40),8.333).phase,'arming');
  assert.equal(push(make(40),8.333).event,'grab');
});
test('a sudden same-ID discontinuity cannot throw the held model across the screen',()=>{
  const {push,grab}=sequence();const held=grab();
  const lost=push(make(40,510),8.3);
  assert.equal(lost.event,'loss');assert.deepEqual(lost.object,held.object);assert(!lost.armed);
});

