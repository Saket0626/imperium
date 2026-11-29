'use strict';
// Optional-end-turn presentation only. No PCM, decoder, threshold change,
// endpoint request, microphone stop, transcript or work authority.
(()=>{
  const status='Auto finish is waiting for a quiet moment. Choose Finish my turn when you’re ready.';
  const bandLow=0.003,bandHigh=0.006,strong=0.009,windowMs=250,minimumStable=3000,minimumUnchanged=3500;
  function create(){
    let age=0,stable=0,elapsed=0,sum=0,squares=0,above=0,visible=false;
    function clearWindow(){elapsed=sum=squares=above=0;}
    function reset(){age=stable=0;visible=false;clearWindow();return false;}
    function revision(){return reset();}
    function observe(rms,ms,recognized){
      if(recognized!==true||!Number.isFinite(rms)||rms<0||rms>1||!Number.isFinite(ms)||ms<=0||ms>20)return reset();
      age=Math.min(minimumUnchanged,age+ms);
      // Strong activity retires the advisory immediately. A real change in
      // recognized text is independently supplied by the owning capture.
      if(rms>strong){stable=0;visible=false;clearWindow();return false;}
      elapsed+=ms;sum+=rms*ms;squares+=rms*rms*ms;if(rms>bandLow)above+=ms;
      if(elapsed>=windowMs){
        const mean=sum/elapsed,variation=Math.sqrt(Math.max(0,squares/elapsed-mean*mean));
        const stationary=mean>bandLow&&mean<=bandHigh&&above/elapsed>=0.8&&variation<=mean*0.18;
        stable=stationary?Math.min(minimumStable,stable+elapsed):0;
        clearWindow();
      }
      visible=age>=minimumUnchanged&&stable>=minimumStable;
      return visible;
    }
    return Object.freeze({observe,revision,reset});
  }
  globalThis.VanceStudioFinishWait=Object.freeze({create,status});
})();
