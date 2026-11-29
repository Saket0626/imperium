'use strict';
// Optional complete-wave output calibration only. No account, preference,
// action, provider, microphone, system volume or streaming PCM authority.
(()=>{
  const version='buffered-marius-linear-gain-v1', selected='pocket-marius';
  const sampleRate=24000,maxSamples=sampleRate*20,maxBytes=44+2*maxSamples;
  const targetRms=2500,maxGain=4,peakCeiling=29490,minRms=100,minPeak=500,minGain=1.25;
  const matches=(view,offset,text)=>Array.from(text).every((char,i)=>view.getUint8(offset+i)===char.charCodeAt(0));

  function canonical(view){
    const n=view.byteLength;
    return n>44&&n<=maxBytes&&(n-44)%2===0&&matches(view,0,'RIFF')&&view.getUint32(4,true)===n-8&&
      matches(view,8,'WAVE')&&matches(view,12,'fmt ')&&view.getUint32(16,true)===16&&
      view.getUint16(20,true)===1&&view.getUint16(22,true)===1&&view.getUint32(24,true)===sampleRate&&
      view.getUint32(28,true)===sampleRate*2&&view.getUint16(32,true)===2&&view.getUint16(34,true)===16&&
      matches(view,36,'data')&&view.getUint32(40,true)===n-44;
  }
  // Match Python's round-to-nearest, ties-to-even reference exactly, including
  // negatives. A sum of at most 480,000 signed16 squares is <2^53.
  function roundEven(value){
    const lower=Math.floor(value),fraction=value-lower;
    return fraction===.5?(lower%2===0?lower:lower+1):Math.round(value);
  }

  function adjustBuffer(original,voiceId){
    if(voiceId!==selected||!(original instanceof ArrayBuffer))return original;
    try{
      const source=new DataView(original);
      if(!canonical(source))return original;
      let squares=0,peak=0;
      for(let i=44;i<source.byteLength;i+=2){
        const sample=source.getInt16(i,true);
        squares+=sample*sample;peak=Math.max(peak,Math.abs(sample));
      }
      const count=(source.byteLength-44)/2,rms=Math.sqrt(squares/count);
      if(!Number.isFinite(rms)||rms<minRms||peak<minPeak||peak>=peakCeiling||rms>=targetRms)return original;
      const gain=Math.min(maxGain,targetRms/rms,peakCeiling/peak);
      if(!Number.isFinite(gain)||gain<minGain)return original;
      const adjusted=original.slice(0),target=new DataView(adjusted);
      for(let i=44;i<source.byteLength;i+=2){
        const sample=roundEven(source.getInt16(i,true)*gain);
        // Do not clip, limit or attenuate on a bad calculation; discard the
        // entire candidate rather than returning a partially changed clip.
        if(!Number.isSafeInteger(sample)||Math.abs(sample)>peakCeiling)return original;
        target.setInt16(i,sample,true);
      }
      return adjusted;
    }catch{return original;}
  }

  async function adjustBlob(original,voiceId){
    if(voiceId!==selected||typeof Blob==='undefined'||!(original instanceof Blob)||
      original.type!=='audio/wav'||original.size<=44||original.size>maxBytes)return original;
    try{
      const source=await original.arrayBuffer();
      const adjusted=adjustBuffer(source,voiceId);
      return adjusted===source?original:new Blob([adjusted],{type:original.type});
    }catch{return original;}
  }
  globalThis.VanceBufferedStockGain=Object.freeze({version,adjustBuffer,adjustBlob});
})();
