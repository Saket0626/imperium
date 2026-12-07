import assert from 'node:assert/strict';
import test from 'node:test';
import {PrecisionTurn} from './precision-turn.mjs';
import {TurnFusion} from '../turn/turn-fusion.mjs';
import {scene} from './stimulus.mjs';

function send(f,e) {
  if(e.k === 'opt') return f.optical(e,e.a);
  return f.imu(e,e.a);
}
function runUntil(events,deadline) {
  const f=new PrecisionTurn();
  for(const e of events) {
    if(e.a>deadline) break;
    send(f,e);
  }
  return f.at(deadline);
}
test('fresh or clock-synchronized observations only', () => {
  const f = new PrecisionTurn();
  assert.equal(f.at(0).angleDeg,null);
  assert.equal(f.optical({t:12,angleDeg:0},11),false);
  assert.equal(f.optical({t:100,angleDeg:0},123),true);
  assert.equal(f.optical({t:100,angleDeg:20},125),false);
  assert.equal(f.imu({t:110,epoch:0,role:'little',dps:24},125),false);
  assert.equal(f.optical({t:130,angleDeg:0},260),false);
});
test('constant-rate increments recover a known delayed turn between frames', () => {
  const f = new PrecisionTurn(), events=[];
  for(let t=0;t<500;t+=1000/52)for(const role of ['thumb','index'])events.push({k:'imu',t,role,epoch:0,dps:120,a:t+10});
  for(let t=0;t<450;t+=1000/30)events.push({k:'opt',t,angleDeg:.12*t,a:t+25});
  events.sort((a,b)=>a.a-b.a).forEach(e=>send(f,e));
  assert.ok(Math.abs(f.at(510).angleDeg-.12*510)<.01);
});
test('unwrapped signed angle and restart do not introduce a fake turn', () => {
  const f=new PrecisionTurn();
  f.optical({t:0,angleDeg:179},0);
  f.optical({t:30,angleDeg:-179},40);
  assert.ok(f.at(40).angleDeg>179);
  f.reset();
  assert.equal(f.at(100).angleDeg,null);
  assert.equal(f.scale,1);
});
test('future optical/gyro evidence is unavailable before delivery',()=>{
  const trial=scene('fingerPivot',77,250,'rough');
  const cut=940;
  const altered=trial.events.map(e=>e.a<=cut?e:{...e,angleDeg:777,dps:-700});
  assert.deepEqual(runUntil(trial.events,cut),runUntil(altered,cut));
});
test('long optical loss freezes the output even while packets continue',()=>{
  const f=new PrecisionTurn();
  f.optical({t:0,angleDeg:0},0);
  for(let t=0;t<760;t+=20)f.imu({t,role:'index',dps:50,epoch:0},t+5);
  const a=f.at(770), b=f.at(800);
  assert.equal(a.status,'expired');
  assert.equal(a.angleDeg,b.angleDeg);
});
test('identical held pad and per-finger rates can imply two different object angles',()=>{
  // At t=0 the camera hides the interface while the hand starts twisting.
  // World A: object rotates. World B: finger pads slip. A separate encoder would
  // see the difference. Any estimator receiving either identical packet trace must agree.
  const packets=[];
  for(let t=-240;t<=130;t+=10){
    if(t<=0 && (t+240)%30===0)packets.push({k:'opt',t,angleDeg:0,a:t+20});
    for(const role of ['thumb','index'])packets.push({k:'imu',t,role,dps:t<=0?0:90,epoch:0,a:t+6});
  }
  packets.sort((a,b)=>a.a-b.a);
  const contactHeld = true;
  const output=runUntil(packets,130).angleDeg;
  const turningTruth=90*.130, slippingTruth=0;
  assert.equal(contactHeld,true);
  assert.ok(Math.max(Math.abs(output-turningTruth),Math.abs(output-slippingTruth))>=5.85-1e-8);
});
test('independent archived baseline can replay the same stream',()=>{
  const f=new TurnFusion(), s=scene('hardStop',1,100,'clean');
  for(const e of s.events) send(f,e);
  assert.equal(typeof f.at(2310).angleDeg,'number');
});
