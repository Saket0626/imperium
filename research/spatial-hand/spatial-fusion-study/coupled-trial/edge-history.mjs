// All timestamps are milliseconds on the same monotonic clock. Bounds cover the qualified dwell.
export class EdgeHistory {
  constructor() {
    this.samples=[];
    this.level=null;
    this.edge=null;
    this.lastPad=-Infinity;
  }
  contact(e) {
    if(e.kind!=='contact'||typeof e.pressed!=='boolean'||!Number.isFinite(e.t)||
       !Number.isFinite(e.at)||e.t>e.at||e.at-e.t>32||e.t<=this.lastPad)return;
    if(e.pressed!==this.level||e.t-this.lastPad>24){
      this.level=e.pressed;
      this.edge=e.t;
    }
    this.lastPad=e.t;
  }
  capture(time,pose,output,held){
    if(!Number.isFinite(time)||time<=(this.samples.at(-1)?.time??-Infinity))return;
    this.samples.push({time,pose,output,held});
    while(this.samples.length>2&&this.samples[1].time<time-150)this.samples.shift();
  }
  read(pressed,now,field){
    if(this.level!==pressed||this.edge===null||this.edge>now||now-this.edge>120)return null;
    const right=this.samples.findIndex(s=>s.time>=this.edge);
    if(right<1)return null;
    const a=this.samples[right-1],b=this.samples[right];
    if(b.time>now||b.time-a.time>20||!Number.isFinite(a[field])||!Number.isFinite(b[field]))return null;
    if(field==='output'&&(!a.held||!b.held))return null;
    const fraction=(this.edge-a.time)/(b.time-a.time);
    return a[field]+fraction*(b[field]-a[field]); // calibrated angles are already unwrapped
  }
}
