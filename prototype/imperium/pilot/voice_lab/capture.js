/* Stateful area downsampling to 16 kHz; outputs exactly 100 ms s16le frames. */
class VanceCapture extends AudioWorkletProcessor {
  constructor() {
    super(); this.ratio=sampleRate/16000; this.weight=0; this.sum=0;
    this.frame=new Int16Array(1600); this.offset=0;
  }
  process(inputs) {
    const input=inputs[0]?.[0]; if(!input) return true;
    let power=0;
    for(const sample of input) {
      power+=sample*sample;
      let remaining=1;
      while(remaining>1e-9) {
        const amount=Math.min(remaining,this.ratio-this.weight);
        this.sum+=sample*amount; this.weight+=amount; remaining-=amount;
        if(this.weight>=this.ratio-1e-9) {
          const value=Math.max(-1,Math.min(1,this.sum/this.ratio));
          this.frame[this.offset++]=Math.round(value*(value<0?32768:32767));
          this.weight=0; this.sum=0;
          if(this.offset===1600) {
            const out=new ArrayBuffer(3200), view=new DataView(out);
            for(let i=0;i<1600;i++)view.setInt16(i*2,this.frame[i],true);
            this.port.postMessage({pcm:out},[out]); this.offset=0;
          }
        }
      }
    }
    this.port.postMessage({rms:Math.sqrt(power/input.length),ms:input.length*1000/sampleRate});
    return true;
  }
}
registerProcessor('vance-capture',VanceCapture);
