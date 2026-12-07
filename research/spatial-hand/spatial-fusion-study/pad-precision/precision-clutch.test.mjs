import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PrecisionClutch} from './precision-clutch.mjs';

function play({pads=t=>t>=72&&t<184, tracks=t=>'both', rates=()=>null, stop=300}={}) {
  const c=new PrecisionClutch(); const events=[];
  for(let t=0;t<=stop;t+=8){
    const view=tracks(t);
    if(t%16===0){
      const points={};
      if(view==='both'||view==='thumb')points.thumb={x:300,y:180,size:24};
      if(view==='both'||view==='index')points.index={x:340,y:180,size:24};
      if(view==='far') {
        points.thumb={x:300,y:280,size:24};
        points.index={x:340,y:280,size:24};
      }
      events.push({kind:'vision',t,at:t+7,points});
    }
    const pressed=pads(t);
    if(pressed!==null)events.push({kind:'contact',t,at:t+3,pressed});
    const measured=rates(t);
    if(measured) for(const [role,rate] of Object.entries(measured)) {
      events.push({kind:'imu',role,rate,t,at:t+2});
    }
  }
  events.sort((a,b)=>a.at-b.at);
  let clock=0;
  for(const e of events){
    while(clock<=e.at){c.tick(clock);clock+=4;}
    c.input(e);
  }
  c.tick(stop+10);
  return c.events;
}
test('preview followed by a single confirmed grip and prompt release',()=>{
  const e=play();
  assert.deepEqual(e.map(e=>e.type),['preview','grab','release']);
  assert.deepEqual(e.map(e=>e.at),[83,107,211]); // this fixture supplies no IMUs
});
test('short brush may preview and cannot commit a grab',()=>{
  const e=play({pads:t=>t>=72&&t<104});
  assert.deepEqual(e.map(v=>v.type),['preview']);
});
test('one current finger can constrain the projected pad; loss of both blocks initial selection',()=>{
  assert.ok(play({tracks:t=>t<40?'both':'index'}).some(v=>v.type==='grab'));
  assert.ok(!play({tracks:t=>t<40?'both':'none'}).some(v=>v.type==='grab'));
  assert.ok(!play({tracks:()=> 'far'}).some(v=>v.type==='grab'));
});
test('closed at startup stays disarmed and stale radio cannot prolong an existing grab',()=>{
  assert.deepEqual(play({pads:()=>true}),[]);
  const e=play({pads:t=>t>=144?null:t>=72});
  assert.deepEqual(e.map(v=>v.type),['preview','grab','loss']);
});
test('a one-sample false-open during a held pinch is ignored',()=>{
  const e=play({pads:t=>t>=72&&t<184&&t!==152});
  assert.deepEqual(e.map(v=>v.type),['preview','grab','release']);
  assert.equal(e.at(-1).at,211);
});
test('relative opening corroborates pad release, common wrist rotation alone does not',()=>{
  const fast=play({rates:t=>t>=176?{thumb:-30,index:30}:null});
  const common=play({rates:t=>t>=176?{thumb:85,index:85}:null});
  assert.equal(fast.at(-1).at,195);
  assert.equal(common.at(-1).at,211);
});
test('both calibrated rates must be fresh near the pad release',()=>{
  const e=play({rates:t=>t<=128?{thumb:-60,index:60}:{index:60}});
  assert.equal(e.at(-1).at,211);
});
test('out-of-order camera data and stale or repeated pad samples do not create a press',()=>{
  const c=new PrecisionClutch();
  c.input({kind:'contact',pressed:false,t:0,at:3});
  c.input({kind:'contact',pressed:false,t:8,at:11});
  c.input({kind:'vision',points:{},t:20,at:35});
  c.input({kind:'vision',points:{},t:2,at:36});
  for(let j=1;j<=60;j++) c.input({kind:'contact',pressed:true,t:1,at:35+j});
  assert.equal(c.lastVision,20);
  assert.equal(c.lastPad,8);
  assert.deepEqual(c.events,[]);
});
