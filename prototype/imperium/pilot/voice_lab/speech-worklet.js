'use strict';
// A bounded transport renderer. Neither this processor nor its host selects
// words, estimates word alignment, or authorizes assistant actions.
class VancePcmRenderer extends AudioWorkletProcessor {
  constructor(){
    super();this.queue=[];this.count=0;this.offset=0;this.total=0;
    this.playing=false;this.signal=false;this.ended=false;this.retired=false;this.underrun=0;
    this.port.onmessage=({data})=>{
      if(data.type==='stop'){this.retired=true;this.queue=[];this.count=0;this.offset=0;return;}
      if(this.retired)return;
      if(data.type==='end'){this.ended=true;return;}
      if(data.type!=='pcm'||this.ended||!(data.samples instanceof Int16Array)||data.samples.length<1||data.samples.length>2048||this.total+data.samples.length>480000){
        this.retired=true;this.queue=[];this.count=0;this.port.postMessage({type:'error'});return;
      }
      const block=new Float32Array(data.samples.length);
      for(let i=0;i<block.length;i++)block[i]=data.samples[i]/32768;
      this.total+=block.length;this.count+=block.length;this.queue.push(block);
    };
  }
  process(_inputs,outputs){
    const out=outputs[0][0];out.fill(0);
    if(this.retired)return false;
    // Start with 120 ms of audio (or a complete shorter clip). A late frame
    // can only fill this turn's bounded queue; it cannot revive a stopped one.
    if(!this.playing&&this.count<2880&&!this.ended)return true;
    let written=0;
    while(written<out.length&&this.queue.length){
      const part=this.queue[0],n=Math.min(out.length-written,part.length-this.offset);
      out.set(part.subarray(this.offset,this.offset+n),written);written+=n;this.offset+=n;this.count-=n;
      if(this.offset===part.length){this.queue.shift();this.offset=0;}
    }
    if(written&&!this.playing){this.playing=true;this.port.postMessage({type:'playing'});}
    if(!this.signal){for(let i=0;i<written;i++)if(Math.abs(out[i])>=300/32768){this.signal=true;this.port.postMessage({type:'signal'});break;}}
    if(written<out.length&&!this.ended&&this.signal)this.underrun+=out.length-written;
    if(!this.count&&this.ended){
      // Only a complete, drained stream can acknowledge a whole text range.
      // The browser still does not claim that a person heard these samples.
      this.retired=true;this.port.postMessage({type:'finished',samples:this.total,underrun_samples:this.underrun});return false;
    }
    return true;
  }
}
registerProcessor('vance-pcm-speech',VancePcmRenderer);
