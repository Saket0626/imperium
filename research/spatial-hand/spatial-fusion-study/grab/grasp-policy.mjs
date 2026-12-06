const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
function atTime(history,t){
  if(!history.length||t<history[0].t)return null;
  for(let i=history.length-1;i>=0;i--){
    const p=history[i];
    if(t<p.t)continue;
    const next=history[i+1];const dt=t-p.t;
    if(next){if(next.t-p.t>48)return null;return p.v+(next.v-p.v)*dt/(next.t-p.t);}
    return dt<=38?p.v+p.rate*dt/1000:null;
  }
  return null;
}
const median=a=>a.sort((a,b)=>a-b)[Math.floor(a.length/2)];
export class AperturePreview{
 constructor(roles,timeout=110){
   this.roles=roles;this.timeout=timeout;this.buffers={};this.opt={};this.hold=false;this.armed=false;this.candidate=null;this.events=[];
 }
 input(e){
   if(e.kind==='imu'&&this.roles.includes(e.role)){
     const q=this.buffers[e.role]??=[];const prev=q.at(-1);
     if(prev&&e.t<=prev.t)return;
     if(prev&&e.t-prev.t>48)q.length=0;
     const last=q.at(-1);q.push({t:e.t,v:last?last.v+.5*(e.rate+last.rate)*(e.t-last.t)/1000:0,rate:e.rate});
     if(q.length>18)q.shift();
   }
   if(e.kind==='vision'){
     for(const k of ['thumb','index']){
       const p=e.points[k];if(!p)continue;
       const old=this.opt[k];
       this.opt[k]={t:e.t,x:p.x,v:old&&e.t-old.t<110?clamp((p.x-old.x)*1000/(e.t-old.t),-550,550):0};
     }
     if(e.points.thumb&&e.points.index&&e.points.index.x-e.points.thumb.x>=2.85*24)this.armed=true;
   }
 }
 estimate(k,now){
   const o=this.opt[k];if(!o||now-o.t>this.timeout)return null;
   const delta=role=>{
     const b=this.buffers[role]||[],a=atTime(b,o.t),z=atTime(b,now);
     return a!==null&&z!==null?z-a:null;
   };
   if(this.roles.includes(k)){
     const q=delta(k);
     if(q!==null){
       const refs=['middle','ring','little'].map(delta).filter(x=>x!==null);
       const wrist=refs.length>=2?median(refs):0;
       return o.x+1.2*(q-wrist); // Calibrated image-axis sensitivity. Geometry can differ on each fit.
     }
   }
   return o.x+o.v*Math.min(42,now-o.t)/1000;
 }
 tick(now){
   const l=this.estimate('thumb',now),r=this.estimate('index',now);
   if(l===null||r===null){if(this.hold)this.events.push({type:'loss',at:now});this.hold=false;this.armed=false;this.candidate=null;return;}
   const gap=Math.abs(r-l)/24,hit=Math.abs((r+l)/2-320)<46.8;
   if(gap>=2.85&&this.hold){this.hold=false;this.events.push({type:'release',at:now});}
   if(!this.hold&&this.armed&&gap<=1.98&&hit){
     if(this.candidate===null)this.candidate=now;
     if(now-this.candidate>=10){this.hold=true;this.armed=false;this.events.push({type:'grab',at:now});this.candidate=null;}
   }else this.candidate=null;
 }
}
export class ContactClutch{
 constructor(maxAimAge=110,onDwellMs=0){this.maxAimAge=maxAimAge;this.onDwellMs=onDwellMs;this.hit=null;this.last=null;this.stable=null;this.armed=false;this.held=false;this.count=0;this.first=0;this.events=[];}
 input(e){
   if(e.kind==='vision'&&e.points.thumb&&e.points.index){
     this.hit={at:e.t,inside:Math.abs(.5*(e.points.thumb.x+e.points.index.x)-320)<46.8};
   }
   if(e.kind!=='contact')return;
   if(this.last!==e.pressed){this.count=0;this.first=e.t;this.last=e.pressed;}
   this.count++;if(this.count<2||this.stable===e.pressed||(e.pressed&&e.t-this.first<this.onDwellMs))return;
   this.stable=e.pressed;
   if(e.pressed){
     if(this.armed&&this.hit?.inside&&e.at-this.hit.at<=this.maxAimAge){this.held=true;this.events.push({type:'grab',at:e.at});}
     this.armed=false;
   }else{
     if(this.held)this.events.push({type:'release',at:e.at});
     this.armed=true;this.held=false;
   }
 }
}
// A fresh optical closed observation may confirm an earlier preview. If that independent event
// is absent, retain the released A5 engine's two-camera-frame confirmation. Both are still
// proximal marker tests, so neither claims to measure pad contact.
export class OpticallyConfirmed{
 constructor(preview){this.preview=preview;this.held=false;this.armed=false;this.lastOpen=-Infinity;this.lastVisible=-Infinity;this.events=[];}
 input(camera,baseline){
   const l=camera.points.thumb,r=camera.points.index;
   if(!l||!r){
     if(camera.at-this.lastVisible>150){if(this.held)this.events.push({type:'loss',at:camera.at});this.held=false;this.armed=false;}
     return;
   }
   this.lastVisible=camera.at;
   const gap=Math.hypot(r.x-l.x,r.y-l.y)/24,aim=Math.hypot((r.x+l.x)/2-319.5,(r.y+l.y)/2-179.5)<=46.8;
   if(gap>=2.85){if(this.held)this.events.push({type:'release',at:camera.at});this.held=false;this.armed=true;this.lastOpen=camera.at;return;}
   if(gap<=1.98&&!aim){this.armed=false;return;}
   const predicts=this.preview.hold&&this.armed&&camera.at-this.lastOpen<=360;
   if(!this.held&&aim&&gap<=1.98&&(baseline==='grab'||predicts)){this.held=true;this.armed=false;this.events.push({type:'grab',at:camera.at});}
 }
}
