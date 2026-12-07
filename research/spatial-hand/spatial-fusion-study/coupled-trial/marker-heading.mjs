// Estimate the projected pinch-axis heading from a single visible proximal tag.
// Learn the difference to the two-tag axis only on paired views; all angles are degrees.
const wrap = v=>(((v+180)%360+360)%360)-180;
const median = x=>[...x].sort((a,b)=>a-b)[Math.floor(x.length/2)];
export class MarkerHeading {
  constructor(){this.history={thumb:[],index:[]};this.lastT=-Infinity;}
  observe(e){
    if(!Number.isFinite(e.t)||!Number.isFinite(e.at)||e.t<=this.lastT||e.at<e.t||e.at-e.t>60)return null;
    this.lastT=e.t;
    const a=e.points.thumb,b=e.points.index;
    const valid=p=>p&&Number.isFinite(p.yawDeg)&&p.size>=18&&Number.isFinite(p.x)&&Number.isFinite(p.y);
    if(a&&b){
      const heading=Math.atan2(b.y-a.y,b.x-a.x)*180/Math.PI;
      if(!Number.isFinite(heading)||Math.hypot(b.y-a.y,b.x-a.x)<16)return null;
      for(const [role,p] of Object.entries({thumb:a,index:b})){
        if(!valid(p))continue;
        const h=this.history[role];const off=wrap(heading-p.yawDeg);
        h.push({t:e.t,off});
        while(h.length>5 || e.t-h[0].t>160)h.shift();
      }
      return {angleDeg:heading,source:'pair'};
    }
    const role=valid(a)?'thumb':valid(b)?'index':null;
    if(!role)return null;
    const h=this.history[role];
    if(h.length<3||e.t-h.at(-1).t>225)return null;
    const center=h.at(-1).off;
    const values=h.map(v=>center+wrap(v.off-center));
    if(Math.max(...values)-Math.min(...values)>10)return null;
    return {angleDeg:wrap(e.points[role].yawDeg+median(values)),source:role+' heading'};
  }
}
