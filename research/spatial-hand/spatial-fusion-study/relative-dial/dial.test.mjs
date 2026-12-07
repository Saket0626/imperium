import test from 'node:test';
import assert from 'node:assert/strict';
import {RelativeDial} from './relative-dial.mjs';
import {AdaptiveDial} from './adaptive-dial.mjs';
const imu=(role,t,dps=80,lag=10,epoch='a')=>({kind:'imu',t,at:t+lag,role,period:20,dps,rate:0,epoch});
const visual=t=>({kind:'vision',t,at:t+12,points:{thumb:{x:300,y:180,size:24},index:{x:340,y:180,size:24}}});
function drive(model,options={}){
  const events=[],samples=[];
  for(let t=0;t<900;t+=20)for(const role of ['thumb','index']){
    if(options.drop&&t>=350&&t<495)continue;
    events.push(imu(role,t,options.dps??80));
  }
  for(let t=0;t<900;t+=30)events.push(visual(t));
  for(let t=0;t<900;t+=8)events.push({kind:'contact',t,at:t+4,pressed:t>=240&&t<(options.release??440)});
  events.sort((a,b)=>a.at-b.at);
  let i=0;
  for(let at=0;at<900;at+=5){
    while(i<events.length&&events[i].at<=at)model.input(events[i++]);
    samples.push({at,...model.tick(at)});
  }
  return samples;
}
test('only confirmed contacts can move a dial; it holds its final angle',()=>{
  const dial=new RelativeDial();
  const series=drive(dial);
  assert.deepEqual(dial.events.map(e=>e.type),['preview','grab','release']);
  assert.ok(series.filter(x=>x.at<dial.events[1].at).every(x=>x.angle===0));
  assert.ok(Math.abs(series.at(-1).angle-16)<.01);
  assert.equal(series.at(-1).held,false);
});
test('independent sensor phase and gain preserve signed angle',()=>{
  for(const gain of [1,.25]){
    const x=drive(new AdaptiveDial({gain}),{dps:-80});
    assert.ok(x.some(s=>s.source==='relative'));
    assert.ok(Math.abs(x.at(-1).angle+gain*16)<.01);
  }
});
test('unsupported rate intervals do not grow indefinitely and a new epoch suspends a stroke',()=>{
  const dial=new RelativeDial();
  dial.record(imu('thumb',100));dial.record(imu('index',102));
  const delta=dial.delta(95,250);
  assert.equal(delta.valid,false);
  assert.ok(delta.through<=127.01);
  dial.held=true;
  dial.record(imu('thumb',124,50,5,'reconnected'));
  assert.equal(dial.paused,true);
});
test('handover starts continuously and a prolonged grip leaves the incremental estimator',()=>{
  const series=drive(new AdaptiveDial({gain:.25}),{drop:true,release:650,dps:0});
  assert.ok(series.some(s=>s.source==='relative'));
  assert.ok(series.some(s=>s.at>350&&s.source==='optical'));
  assert.ok(series.every(s=>Math.abs(s.angle)<1e-10));
  const held=drive(new AdaptiveDial(),{release:780});
  assert.ok(held.some(s=>s.held&&s.source==='optical'&&s.at>540));
});
test('camera-only input cannot be interpreted as a relative gyro stroke',()=>{
  const m=new AdaptiveDial();for(let t=0;t<500;t+=30)m.input(visual(t));
  assert.equal(m.healthy(500),false);
  assert.equal(m.tick(510).angle,0);
});
