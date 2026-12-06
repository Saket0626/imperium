const digits=['thumb','index','middle','ring','little'];
const size=24,openGap=93;
export const suites=[
 ['ordinary',true],['fast',true],['hidden-close-short',true],['hidden-close-long',true],['hidden-release',true],['rigid-turn',true],['independent-digits',true],
 ['air-twin',false],['near-pinch',false],['off-target',false],['shift-while-hidden',false],['accidental-brush',false]
];
function rng(s){
 let a=s>>>0;
 a=Math.imul(a^(a>>>16),0x21f0aaad);
 a=Math.imul(a^(a>>>15),0x735a2d97);a=(a^(a>>>15))>>>0;
 return ()=>{a=(Math.imul(1664525,a)+1013904223)>>>0;return (a+.5)/4294967296;};
}
function randn(r){return Math.sqrt(-2*Math.log(r()))*Math.cos(2*Math.PI*r());}
function ramp(t,start,duration){const q=Math.max(0,Math.min(1,(t-start)/duration));return q*q*(3-2*q);}
export function makeTrial(id,seed,options={}){
 const {cameraHz=30,radioDelay=11,contactFail=.035}=options;
 const r=rng(seed+711),rx=rng(seed+3222),ri=rng(seed+8111),rc=rng(seed+10101);
 const closeStart=280+60*r(),closeDuration=id==='fast'?65+20*r():105+65*r();
 const openStart=closeStart+closeDuration+190+40*r(),openDuration=105+40*r(),end=openStart+openDuration+250;
 const n=.36+.25*r(),gainError=digits.map(()=>.84+.32*r()),bias=digits.map(()=>randn(r)*.7);
 const wristAmp=id==='rigid-turn'?70:5,endGap=id==='near-pinch'?51:36,amplitude=openGap-endGap;
 const ineligible=['air-twin','near-pinch','off-target','shift-while-hidden','accidental-brush'].includes(id);
 const touchAt=closeStart+closeDuration*.80,breakAt=openStart+openDuration*.13;
 const truePadsClose=t=>t>=touchAt&&t<breakAt;
 const slipStart=closeStart+closeDuration*.22;
 const track=t=>{
   const f=ramp(t,closeStart,closeDuration)-ramp(t,openStart,openDuration),wrist=wristAmp*(ramp(t,closeStart-60,165)-ramp(t,openStart,105));
   const independent=id==='independent-digits'?75*Math.sin((t-closeStart)*.016):0;
   const shift=id==='off-target'?105:id==='shift-while-hidden'?104*ramp(t,slipStart,36):0;
   const splay=3*Math.sin((t-100)*.007); const cx=320+shift+splay;
   const dx=[amplitude*n*f,-amplitude*(1-n)*f];
   // Linearized 34.4 mm projected hinge lever at 2 image pixels/mm = 1.2 px/deg.
   const angles=[wrist+dx[0]/1.20,wrist+dx[1]/1.20,wrist+independent,wrist+independent*.9,wrist-independent*.25];
   return {x:[cx-openGap/2+dx[0],cx+openGap/2+dx[1],cx+50,cx+72,cx+85],angles};
 };
 const isHidden=t=>{
   if(id==='hidden-close-short')return t>=touchAt-45&&t<=touchAt+50;
   if(id==='hidden-close-long')return t>=touchAt-100&&t<=touchAt+150;
   if(id==='shift-while-hidden')return t>=slipStart-10&&t<=touchAt+95;
   if(id==='hidden-release')return t>=breakAt-42&&t<=breakAt+180;
   return false;
 };
 const inputs=[];let seq=0;
 for(let t=r()*1000/cameraHz;t<end;t+=1000/cameraHz){
   const source=track(t),points={};
   for(const [j,k] of digits.entries()){
     const nx=randn(rx)*.85,ny=randn(rx)*.7;
     if(isHidden(t)&&(j===0 || id==='shift-while-hidden'&&j===1))continue;
     points[k]={x:source.x[j]+nx,y:(j<=1?180:j===2?124:j===3?102:134)+ny,size};
   }
   inputs.push({kind:'vision',at:t+12+rx()*10,t,seq:++seq,points});
 }
 for(let j=0;j<digits.length;j++){
   const period=1000/52;
   for(let t=period+ri()*period;t<end;t+=period){
     // Each packet reports the mean over the previous sample interval. Source-specific sample phase, jitter, drops, and learned-axis error.
     const a=track(t).angles[j],b=track(t-period).angles[j];
     const rate=gainError[j]*(a-b)/(period/1000)+bias[j]+1.8*randn(ri);
     if(ri()<.012)continue;
     inputs.push({kind:'imu',role:digits[j],at:t+radioDelay+ri()*6,t,rate,period});
   }
 }
 const dead=rc()<contactFail,phase=rc()*8,bounce=1+4*rc();
 for(let t=phase;t<end;t+=8){
   let pressed=false;
   if(!dead){
     if(id==='accidental-brush')pressed=t>=touchAt&&t<touchAt+32;
     else if(id!=='air-twin'&&id!=='near-pinch')pressed=truePadsClose(t);
     if(pressed&&t-touchAt<bounce)pressed=false;
     if(!pressed&&t>=breakAt&&t<breakAt+bounce&&id!=='air-twin'&&id!=='near-pinch'&&id!=='accidental-brush')pressed=true;
   }
   inputs.push({kind:'contact',t,at:t+3+rc()*4,pressed});
 }
 inputs.sort((a,b)=>a.at-b.at);
 return {inputs,touchAt,breakAt,closeStart,openStart,end,negative:ineligible,id,seed,contactDead:dead};
}
