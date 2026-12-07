import assert from 'node:assert/strict';
import test from 'node:test';
import {EdgeHistory} from './edge-history.mjs';
import {MarkerHeading} from './marker-heading.mjs';

test('edge rewind is confined to observed history in the same hold',()=>{
  const h=new EdgeHistory();
  h.capture(0,10,3,false);h.capture(8,14,4,true);h.capture(16,18,6,true);
  h.contact({kind:'contact',pressed:true,t:4,at:6});
  assert.equal(h.read(true,18,'pose'),12);
  assert.equal(h.read(true,5,'pose'),null);
  assert.equal(h.read(true,18,'output'),null);
  h.contact({kind:'contact',pressed:false,t:12,at:16});
  assert.equal(h.read(false,22,'output'),5);
  assert.equal(h.read(false,200,'output'),null);
});
test('single-marker projected heading needs a stable, recent paired calibration',()=>{
  const m=new MarkerHeading();
  const thumb={x:0,y:0,yawDeg:33,size:21}, index={x:35,y:0,yawDeg:-14,size:20};
  const obs=(t,points)=>m.observe({t,at:t+12,points});
  assert.equal(obs(0,{index}),null);
  for(const t of [40,70,100])assert.equal(obs(t,{thumb,index}).angleDeg,0);
  assert.equal(obs(130,{index:{...index,yawDeg:-4}}).angleDeg,10);
  assert.equal(obs(165,{}),null);
  assert.equal(obs(200,{index:{...index,size:10}}),null);
  assert.equal(obs(400,{index}),null);
});
test('paired calibration is invalidated by an excessive relative heading spread',()=>{
  const m=new MarkerHeading(), index={x:29,y:0,size:20,yawDeg:0};
  for(const [i,yawDeg] of [0,0,17].entries())m.observe({t:i*30,at:i*30+5,points:{thumb:{x:0,y:0,size:20,yawDeg:0},index:{...index,yawDeg}}});
  assert.equal(m.observe({t:100,at:105,points:{index}}),null);
});
