import assert from "node:assert/strict";
import test from "node:test";
import { LocateClutch } from "../workspace/alive-control.mjs";
const base = () => ({version:1,source:"ble",bridgeId:"bridge",sentEpochMs:1000,roles:{little:{
  identityVerified:true,state:"fresh",chipId:"0011223344556677",biasReady:true,sequence:65535,
  ageMs:1,integratedDeg:[0,0,90],session:1,integrationEpoch:4}}});
test("motion is relative, survives sequence wrap and holds through a replay or epoch change", () => {
  const c=new LocateClutch(), s=base(), d=s.roles.little;
  c.listen(); c.update(s,"little",1001); assert.equal(c.angle,0);
  d.sequence=0; d.integratedDeg[2]+=12; c.update(s,"little",1001); assert.equal(c.angle,12);
  d.integratedDeg[2]+=12; c.update(s,"little",1001); assert.equal(c.angle,12);
  d.integrationEpoch++; c.update(s,"little",1001); assert.equal(c.armed,false);
  c.update(s,"little",1001); assert.equal(c.angle,12);
});
test("bad identity, stale, negative age, clipping, changed role, uncalibrated or invalid angle never drive CAD", () => {
  for(const [field,value] of [["state","stale"],["identityVerified",false],["biasReady",false],
    ["chipId",""],["ageMs",-1],["ageMs",84],["integratedDeg",[0,0,Infinity]]]) {
    const c=new LocateClutch(),s=base(); c.listen(); s.roles.little[field]=value;
    c.update(s,"little",1003); assert.equal(c.armed,false); assert.equal(c.angle,0);
  }
  for(const wall of [999,1090]) {const c=new LocateClutch();c.listen();c.update(base(),"little",wall);assert.equal(c.armed,false);}
  const c=new LocateClutch();c.listen();c.update(base(),"index",1001);assert.equal(c.armed,false);
});
