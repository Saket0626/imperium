/* Exact browser helper vs independently generated Python PCM reference.
 * Pure V8/Node: no browser, microphone, network or model.
 */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {Blob} from 'node:buffer';

const source=await readFile(new URL('../prototype/imperium/pilot/voice_lab/buffered-stock-gain.js',import.meta.url),'utf8');
globalThis.Blob=Blob;
new Function(source)();
const helper=globalThis.VanceBufferedStockGain,voice='pocket-marius';
const bytes=value=>new Uint8Array(value);
function wave(values){
  const result=new ArrayBuffer(44+values.length*2),view=new DataView(result);
  const ascii=(offset,text)=>{for(let i=0;i<text.length;i++)view.setUint8(offset+i,text.charCodeAt(i));};
  ascii(0,'RIFF');view.setUint32(4,result.byteLength-8,true);ascii(8,'WAVE');ascii(12,'fmt ');
  view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);view.setUint32(24,24000,true);
  view.setUint32(28,48000,true);view.setUint16(32,2,true);view.setUint16(34,16,true);ascii(36,'data');
  view.setUint32(40,result.byteLength-44,true);for(let i=0;i<values.length;i++)view.setInt16(44+i*2,values[i],true);
  return result;
}
function fnv64(value){
  let h=14695981039346656037n;const mask=(1n<<64n)-1n;
  for(const b of bytes(value))h=((h^BigInt(b))*1099511628211n)&mask;
  return h.toString(16).padStart(16,'0');
}
function referenceRound(x){
  const sign=x<0?-1:1,abs=Math.abs(x),integer=Math.floor(abs),remainder=abs-integer;
  return sign*(remainder>.5||(remainder===.5&&integer%2===1)?integer+1:integer);
}

// Exact complete-WAV FNV64 and gain from ops/buffered_stock_gain.py.
// Every single sample is additionally checked against its independent
// expected linear value, including signed ties and the peak ceiling.
const cases=[
  ['quiet-cap',Array.from({length:24000},(_,i)=>(i*31)%2048-1024),4,'8a7b2edaa27e7d23',4096],
  ['target-rms',Array.from({length:72000},(_,i)=>(i*53)%4000-2000),2.16506337414464,'fc06bc87df324ebc',4330],
  ['peak-bound',[19000,-17000,...Array.from({length:1000},()=>[500,-400,0]).flat()],1.5521052631578947,'ff412be73146ee59',29490],
  ['tie-even',[11796,-11796,1,-1,3,-3,5,-5,...Array(1000).fill(0)],2.5,'36249ecf68543201',29490],
  ['max-duration',Array.from({length:480000},(_,i)=>(i*17)%1536-768),4,'6f08a3bc1660c978',3072],
];
const timings=[];
for(const [name,values,gain,expectedHash,expectedPeak] of cases){
  const original=wave(values),snapshot=original.slice(0),start=Date.now();
  const adjusted=helper.adjustBuffer(original,voice),ms=Date.now()-start;
  assert.notEqual(adjusted,original,name);assert.equal(adjusted.byteLength,original.byteLength,name);
  assert.deepEqual(bytes(original),bytes(snapshot),name+' source immutable');
  assert.deepEqual(bytes(adjusted).subarray(0,44),bytes(snapshot).subarray(0,44),name+' header immutable');
  const output=new DataView(adjusted);let peak=0;
  for(let i=0;i<values.length;i++){
    const actual=output.getInt16(44+i*2,true),expected=referenceRound(values[i]*gain);
    assert.ok(actual===expected||(actual===0&&expected===0),name+' exact sample '+i);
    peak=Math.max(peak,Math.abs(actual));
  }
  assert.equal(peak,expectedPeak,name+' peak');assert.ok(peak<=29490,name);
  assert.equal(fnv64(adjusted),expectedHash,name+' complete Python reference digest');
  timings.push({case:name,samples:values.length,adjust_ms:ms});
}
const quiet=wave([600,-1000,0,400,-900]);
for(const id of ['pocket-george','pocket-alba','pocket-anna','other',null,undefined])assert.equal(helper.adjustBuffer(quiet,id),quiet);
for(const values of [[0,0,0],[12,-12,16],[32767,-32768,0],[5000,-5000,0],[28000,-12000,...Array(3000).fill(300)]]){
  const original=wave(values);assert.equal(helper.adjustBuffer(original,voice),original);
}
for(const [offset,value,width] of [[0,0,1],[4,1,4],[8,0,1],[12,0,1],[16,18,4],[20,3,2],[22,2,2],[24,16000,4],[28,32000,4],[32,4,2],[34,32,2],[36,0,1],[40,1,4]]){
  const invalid=quiet.slice(0),view=new DataView(invalid);view['setUint'+(width*8)](offset,value,true);
  assert.equal(helper.adjustBuffer(invalid,voice),invalid,'invalid canonical WAV '+offset);
}
for(const invalid of [new ArrayBuffer(0),new ArrayBuffer(44),new ArrayBuffer(45),wave(Array(480001).fill(400)),quiet.slice(0,-1),new Uint8Array(quiet),null]){
  assert.equal(helper.adjustBuffer(invalid,voice),invalid);
}
const blob=new Blob([quiet],{type:'audio/wav'}),changed=await helper.adjustBlob(blob,voice);
assert.notEqual(changed,blob);assert.equal(changed.type,blob.type);assert.equal(changed.size,blob.size);
assert.deepEqual(bytes(await changed.arrayBuffer()),bytes(helper.adjustBuffer(quiet,voice)));
assert.equal(await helper.adjustBlob(blob,'pocket-alba'),blob);
const silent=new Blob([wave([0,0,0])],{type:'audio/wav'}),wrong=new Blob([quiet],{type:'application/octet-stream'});
assert.equal(await helper.adjustBlob(silent,voice),silent);assert.equal(await helper.adjustBlob(wrong,voice),wrong);
class Denied extends Blob{async arrayBuffer(){throw Error('read refused');}}
const denied=new Denied([quiet],{type:'audio/wav'});assert.equal(await helper.adjustBlob(denied,voice),denied);
console.log(JSON.stringify({passed:true,version:helper.version,exact_cases:cases.length,timings,
  whole_wave_reference:true,other_stock_bypass:true,invalid_silent_bypass:true,raw_audio_or_network:false}));
