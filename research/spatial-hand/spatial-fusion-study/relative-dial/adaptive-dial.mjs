import {RelativeDial} from './relative-dial.mjs';
import {PrecisionTurn} from '../turn-precision/precision-turn.mjs';

// Use short relative motion only when the two radios have supplied a recent,
// uninterrupted history. Keep the existing camera-anchored estimator running
// so a degraded link or long gesture can continue without a change of coordinates.
export class AdaptiveDial {
  constructor(settings = {}) {
    this.dial=new RelativeDial(settings);
    this.reference=new PrecisionTurn();
    this.events=this.dial.events;
    this.history={thumb:[],index:[]};
    this.output=0;
    this.cursor=0;
    this.held=false;
    this.source='idle';
  }

  healthy(at) {
    return Object.values(this.history).every(list=>{
      const recent=list.filter(p=>p.t>=at-260);
      return recent.length>=8 && recent[0].t<=at-140 && at-recent.at(-1).t<=45 &&
        recent.every((p,i)=>p.lag<=30 && (!i||p.t-recent[i-1].t<=62));
    });
  }

  pose(at) {
    const x=this.reference.at(at);
    return x.ageMs!==null&&x.ageMs<=150&&x.status!=='expired'?x.angleDeg:null;
  }

  moveReference(at) {
    const p=this.pose(at);
    if(p===null){this.referenceStart=null;return false;}
    if(this.referenceStart===null){this.referenceStart=p;this.referenceBase=this.shadow;}
    this.shadow=this.referenceBase+this.dial.gain*(p-this.referenceStart);
    return true;
  }

  followShadow(at) {
    const ready=this.moveReference(at);
    if(!ready)return false;
    const residual=this.offset*Math.max(0,1-(at-this.switched)/50);
    this.output=this.shadow+residual;
    return true;
  }

  input(e) {
    if(!Number.isFinite(e.t)||!Number.isFinite(e.at)||e.t>e.at||e.at<this.dial.last)return;
    if(e.kind==='imu' && Object.hasOwn(this.history,e.role) && Number.isFinite(e.dps) &&
       Math.abs(e.dps)<980 && e.epoch!=null){
      if(this.reference.imu({role:e.role,t:e.t,dps:e.dps,epoch:e.epoch},e.at)){
        const list=this.history[e.role];
        if(list.length && list.at(-1).epoch!==e.epoch)list.length=0;
        list.push({t:e.t,lag:e.at-e.t,epoch:e.epoch});
        while(list.length && list[0].t<e.at-300)list.shift();
      }
    } else if(e.kind==='vision' && e.points?.thumb && e.points?.index){
      const {thumb,index}=e.points;
      const dx=index.x-thumb.x,dy=index.y-thumb.y;
      if(dx!==0||dy!==0)this.reference.optical({t:e.t,angleDeg:Math.atan2(dy,dx)*180/Math.PI},e.at);
    }
    this.dial.input(e);
    this.transitions(e.at);
  }

  transitions(at) {
    while(this.cursor<this.events.length) {
      const {type}=this.events[this.cursor++];
      if(type==='grab'){
        this.held=true;
        this.shadow=this.output;
        this.referenceBase=this.output;
        this.referenceStart=this.pose(at);
        this.switched=at;
        this.offset=0;
        this.relativeBase=this.output-this.dial.base;
        this.unsupportedSince=null;
        if(this.healthy(at)){this.source='relative';this.output=this.relativeBase+this.dial.output;}
        else this.source='optical';
      }else if(this.held && (type==='release'||type==='loss')){
        if(this.source==='relative')this.output=this.relativeBase+this.dial.output;
        else if(type==='release')this.followShadow(at);
        this.held=false;this.source='idle';
      }
    }
  }

  tick(at) {
    const s=this.dial.tick(at);
    this.transitions(at);
    let responding=false;
    if(this.held && this.source==='relative'){
      this.output=this.relativeBase+s.angle;
      this.moveReference(at);
      if(s.responding)this.unsupportedSince=null;
      else this.unsupportedSince??=at;
      if(this.dial.paused || (this.unsupportedSince!==null && at-this.unsupportedSince>=40)){
        this.source='optical';
        this.switched=at;
        this.offset=this.output-this.shadow;
      }else responding=s.responding;
    }
    if(this.held&&this.source==='optical')responding=this.followShadow(at);
    return {angle:this.output,held:this.held,responding,source:this.source};
  }
}
