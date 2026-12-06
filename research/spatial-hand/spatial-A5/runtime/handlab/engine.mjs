export const DIGITS = Object.freeze(['thumb', 'index', 'middle', 'ring', 'little']);
const anchors = ['middle', 'ring', 'little'];
const clamp = (n, low, high) => Math.max(low, Math.min(high, n));
const separation = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const degrees = r => r * 180 / Math.PI;
const wrap = d => ((d + 180) % 360 + 360) % 360 - 180;
const zeroPose = () => ({x:.5, y:.5, angleDeg:0, scale:1});
function validate(frame) {
  if (!frame || frame.schema !== 1 || !Number.isSafeInteger(frame.seq) || frame.seq < 0 ||
      !Number.isFinite(frame.t_ms) || frame.t_ms < 0 ||
      !Number.isInteger(frame.width) || !Number.isInteger(frame.height) ||
      frame.width < 32 || frame.width > 8192 || frame.height < 32 || frame.height > 8192 ||
      !frame.points || typeof frame.points !== 'object' || Array.isArray(frame.points))
    throw new TypeError('Invalid camera frame header');
  const points = {};
  for (const [name, p] of Object.entries(frame.points)) {
    if (!DIGITS.includes(name) || !p || !Number.isFinite(p.x) || !Number.isFinite(p.y) ||
        !Number.isFinite(p.size) || p.size <= 0 || p.size > Math.min(frame.width, frame.height) ||
        p.x < 0 || p.x >= frame.width || p.y < 0 || p.y >= frame.height)
      throw new TypeError('Invalid digit observation: ' + name);
    points[name] = {x:p.x, y:p.y, u:p.x/(frame.width-1), v:p.y/(frame.height-1), size:p.size};
  }
  return points;
}
function pinch(points) {
  const {thumb,index} = points;
  if (!thumb || !index) return null;
  const size=(thumb.size+index.size)/2;
  return {x:(thumb.x+index.x)/2, y:(thumb.y+index.y)/2, size,
          gap:separation(thumb,index)/size};
}
function median(values) {
  const sorted = [...values].sort((a,b)=>a-b);
  return sorted[Math.floor(sorted.length/2)];
}
export class HandEngine {
  constructor() { this.reset(); }
  reset() {
    this.threshold = {closed:1.98, open:2.85};
    this.samples = {}; this.history = [];
    this.s = {seq:-1,t_ms:0,width:0,height:0,points:{},visible:[],phase:'open',held:false,
              object:zeroPose(),event:null,reason:'Show separated thumb and index',anchor:null,
              gap:null,armed:false,frozen:false};
    this.grip=null; this.candidate=null; this.lastSeen=null; this.missingSince=null;
    return this.snapshot();
  }
  snapshot() { return structuredClone(this.s); }
  calibratePinch(which) {
    if (which !== 'open' && which !== 'closed') return {ok:false,message:'Choose open or closed'};
    const recent=this.history.filter(p=>this.s.t_ms-p.t <= 400).slice(-8).map(p=>p.gap);
    if (recent.length<5 || !this.s.points.thumb || !this.s.points.index)
      return {ok:false,message:'Hold both markers visible for at least five samples'};
    const m=median(recent);
    if (Math.max(...recent)-Math.min(...recent) > Math.max(.45,.18*m))
      return {ok:false,message:'Hold the pose still and sample again'};
    const next={...this.samples,[which]:m};
    if (next.open !== undefined && next.closed !== undefined) {
      if (next.open-next.closed < .85) return {ok:false,message:'Open and closed poses overlap. Try a wider open pose.'};
      this.threshold={closed:next.closed+.30*(next.open-next.closed),open:next.closed+.70*(next.open-next.closed)};
    }
    this.samples=next; this.drop('Calibration changed. Open to arm.',null);
    return {ok:true,message:next.open!==undefined && next.closed!==undefined?'Both poses saved':'Pose saved. Sample the other pose.',threshold:{...this.threshold}};
  }
  drop(reason,event) {
    Object.assign(this.s,{held:false,armed:false,frozen:false,phase:'lost',anchor:null,event,reason});
    this.grip=null; this.candidate=null; this.lastSeen=null; this.missingSince=null;
  }
  expire() {
    this.drop('Camera stream paused. Show an open hand to resume.',this.s.held?'loss':null);
    Object.assign(this.s,{points:{},visible:[],gap:null}); this.history=[];
    return this.snapshot();
  }
  reference(p,points) {
    const available=anchors.filter(k=>points[k] && separation(p,points[k]) > 2.4*p.size);
    available.sort((a,b)=>separation(p,points[b])-separation(p,points[a]));
    return available[0] || null;
  }
  rebase(p,anchor) {
    this.grip.p={x:p.x,y:p.y};
    this.grip.pose={...this.s.object};
    this.grip.r=anchor ? {r:separation(p,anchor),a:Math.atan2(anchor.y-p.y,anchor.x-p.x)} : null;
  }
  update(frame) {
    const points=validate(frame);
    if (frame.seq <= this.s.seq || (this.s.seq >= 0 && frame.t_ms <= this.s.t_ms))
      return {...this.snapshot(),event:null,rejected:'stale frame'};
    const old=this.s.points,dt=(frame.t_ms-this.s.t_ms)/1000;
    const jumped=(name)=>old[name] && points[name] && separation(old[name],points[name])>
      Math.max(2.5,150*dt)*(old[name].size+points[name].size)/2;
    const gapTime=this.s.seq>=0 && frame.t_ms-this.s.t_ms>150;
    const resize=this.s.width>0 && (frame.width!==this.s.width || frame.height!==this.s.height);
    this.s.event=null;
    if (gapTime || resize) { this.drop('Camera cadence or resolution changed. Open to arm.',this.s.held?'loss':null);this.history=[]; }
    Object.assign(this.s,{seq:frame.seq,t_ms:frame.t_ms,width:frame.width,height:frame.height,points,visible:DIGITS.filter(n=>points[n])});
    const p=pinch(points);
    this.s.gap=p?.gap ?? null;
    if (this.s.held && (jumped('thumb') || jumped('index'))) {
      this.drop('Pinch moved discontinuously. Open to resume.','loss');
      this.history=[]; return this.snapshot();
    }
    if (!p) {
      this.candidate=null; this.history=[];
      if (this.s.held && this.missingSince===null) this.missingSince=frame.t_ms;
      if (this.s.held && frame.t_ms-this.lastSeen <=150) {
        Object.assign(this.s,{frozen:true,reason:'Pinch marker hidden. Holding the last object pose.'});
      } else this.drop('Show both pinch markers and open to arm.',this.s.held?'loss':this.s.event);
      return this.snapshot();
    }
    const lostPinch=this.missingSince!==null;
    if (lostPinch && frame.t_ms-this.lastSeen>150) this.drop('Pinch lost. Reopen to arm.',this.s.held?'loss':this.s.event);
    this.missingSince=null; this.lastSeen=frame.t_ms;
    this.history.push({t:frame.t_ms,gap:p.gap});this.history=this.history.slice(-15);
    if (p.gap>=this.threshold.open) {
      if (this.s.held) this.s.event='release';
      const action=this.s.event==='release'?'Released. ':'';
      Object.assign(this.s,{held:false,armed:true,frozen:false,phase:'open',anchor:null,reason:action+'Aim the pinch midpoint at the object.'});
      this.grip=null;this.candidate=null;
      return this.snapshot();
    }
    if (!this.s.held) {
      const o=this.s.object;
      const hit=Math.hypot(p.x-o.x*(frame.width-1),p.y-o.y*(frame.height-1)) <= .13*Math.min(frame.width,frame.height);
      if (!hit && p.gap<=this.threshold.closed) this.s.armed=false;
      if (!this.s.armed || !hit || p.gap>this.threshold.closed) {
        this.candidate=null; this.s.phase=this.s.armed?'open':'lost';
        this.s.reason=!this.s.armed?'Open thumb and index to arm.':!hit?'Aim at the object before pinching.':'Pinch thumb and index.';
        return this.snapshot();
      }
      if (!this.candidate) this.candidate={n:0};
      this.candidate.n++;
      this.s.phase='arming'; this.s.reason='Confirming pinch.';
      if (this.candidate.n < 2) return this.snapshot();
      this.s.anchor=this.reference(p,points); this.grip={}; this.rebase(p,points[this.s.anchor]);
      Object.assign(this.s,{held:true,phase:'holding',event:'grab',frozen:false,reason:'Pinch engaged.'});
      return this.snapshot();
    }
    const s=this.s, g=this.grip;
    const finger=points[s.anchor], usable=finger && !jumped(s.anchor) && separation(p,finger)>1.5*p.size ? finger : null;
    // Reappearances establish new baselines. No jump from a hand moved while hidden.
    if (lostPinch || (usable && !g.r)) this.rebase(p,usable);
    s.frozen=false;
    const nx=clamp(g.pose.x+(p.x-g.p.x)/(frame.width-1),0,1);
    const ny=clamp(g.pose.y+(p.y-g.p.y)/(frame.height-1),0,1);
    // A bounded subpixel deadband absorbs stationary marker jitter without a frame queue.
    if (Math.hypot((nx-s.object.x)*(frame.width-1),(ny-s.object.y)*(frame.height-1))>.7) {
      s.object.x=nx; s.object.y=ny;
    }
    if (usable && g.r) {
      const a=Math.atan2(usable.y-p.y,usable.x-p.x);
      const angle=wrap(g.pose.angleDeg+degrees(a-g.r.a));
      const scale=clamp(g.pose.scale*separation(p,usable)/g.r.r,.35,3);
      if (Math.abs(wrap(angle-s.object.angleDeg))>.35) s.object.angleDeg=angle;
      if (Math.abs(scale-s.object.scale)>.005) s.object.scale=scale;
      s.reason='Held. Move the pinch and its anchor.';
    } else {
      g.r=null;
      s.reason='Dragging. Rotation and scale are waiting for an anchor.';
      if (!s.anchor) s.anchor=this.reference(p,points);
    }
    return this.snapshot();
  }
}

