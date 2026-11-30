/* Exact-source numerical guards for optional comparison-only WAV matching. */
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let guards=0;const check=(v,m)=>{if(!v)throw Error(m);guards++;};
  const scope={};new Function('globalThis',source)(scope);const helper=scope.VanceComparisonLevel;
  function wave(values){const b=new ArrayBuffer(44+values.length*2),v=new DataView(b),s=(off,t)=>Array.from(t).forEach((x,i)=>v.setUint8(off+i,x.charCodeAt(0)));
    s(0,'RIFF');v.setUint32(4,b.byteLength-8,true);s(8,'WAVE');s(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,24000,true);v.setUint32(28,48000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);s(36,'data');v.setUint32(40,b.byteLength-44,true);values.forEach((x,i)=>v.setInt16(44+i*2,x,true));return b;}
  const equal=(a,b)=>new Uint8Array(a).every((x,i)=>x===new Uint8Array(b)[i]);
  const values=amp=>Array.from({length:480*16},(_,i)=>i<480*3?0:i%2===0?amp:-amp);
  for(const amplitude of [600,800,1200,2400,32000]){
    const original=wave(values(amplitude)),copy=original.slice(),adjusted=helper.matchBuffer(original),out=new DataView(adjusted);
    check(adjusted!==original&&adjusted.byteLength===original.byteLength&&equal(original,copy)&&equal(adjusted.slice(0,44),original.slice(0,44)),'immutable canonical result');
    check(values(amplitude).every((x,i)=>out.getInt16(44+2*i,true)===(x===0?0:x>0?1200:-1200)),'exact linear matched output, preserved silence');
  }
  const peak=values(800);peak[0]=32000;
  for(const input of [wave(values(100)),wave(values(0)),wave(peak),wave(Array(480*7).fill(1000)),wave(Array(480001).fill(1200)),new ArrayBuffer(43),null])check(helper.matchBuffer(input)===input,'quiet/silent/peak/short/long/malformed fallback');
  const stereo=wave(values(1200));new DataView(stereo).setUint16(22,2,true);check(helper.matchBuffer(stereo)===stereo,'stereo not admitted');
  const wrongRate=wave(values(1200));new DataView(wrongRate).setUint32(24,16000,true);check(helper.matchBuffer(wrongRate)===wrongRate,'wrong rate not admitted');
  const clipped=values(2400);clipped[clipped.length-1]=-32768;const c=helper.matchBuffer(wave(clipped));check(new DataView(c).getInt16(c.byteLength-2,true)===-16384,'signed extreme attenuated, not clipped');
  return {passed:true,guards};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/buffered-stock-gain.js',import.meta.url),'utf8'))));
