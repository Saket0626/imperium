const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const identity = [1, 0, 0, 0];
export const inverse = ([w,x,y,z]) => [w,-x,-y,-z];
export function compose([w,x,y,z],[a,b,c,d]) {
  const q = [w*a-x*b-y*c-z*d,w*b+x*a+y*d-z*c,w*c-x*d+y*a+z*b,w*d+x*c-y*b+z*a];
  const n = Math.hypot(...q);
  return q.map(v => v/n);
}
export const axisZ = angle => [Math.cos(angle/2),0,0,Math.sin(angle/2)];

// A hand is left unassigned whenever the image contains multiple candidates.
// Palm width normalizes pinch distance. Angles use image pixels to correct for camera aspect.
export function observation(result, width, height) {
  if (![width,height].every(v=>Number.isFinite(v)&&v>0)) return null;
  if (result.landmarks?.length !== 1) return null;
  const hand = result.landmarks[0];
  if (!Array.isArray(hand)) return null;
  const needed = [0,4,5,8,9,17];
  if (needed.some(i => !hand[i] || ![hand[i].x,hand[i].y].every(Number.isFinite))) return null;
  if (needed.some(i=>[hand[i].x,hand[i].y].some(v=>v<0||v>1))) return null;
  const pixelGap=(a,b)=>Math.hypot((hand[a].x-hand[b].x)*width,(hand[a].y-hand[b].y)*height);
  const palm=Math.max(pixelGap(5,17),pixelGap(0,9));
  const dx=(hand[9].x-hand[0].x)*width, dy=(hand[9].y-hand[0].y)*height;
  if (palm<14) return null;
  const middle=hand[12];
  const middleVisible=middle && [middle.x,middle.y].every(v=>Number.isFinite(v)&&v>=0&&v<=1);
  // This screen gesture is defined by the projected tip gap. Estimated depth
  // can disagree even on a visible thumb-index circle.
  return {aperture:pixelGap(4,8)/palm,
    middleGap:middleVisible?pixelGap(4,12)/palm:Infinity,
    middleX:middleVisible?1-(hand[4].x+middle.x)/2:null,
    middleY:middleVisible?(hand[4].y+middle.y)/2:null,
    x:1-(hand[4].x+hand[8].x)/2, y:(hand[4].y+hand[8].y)/2,
    palmX:1-(hand[0].x+hand[5].x+hand[9].x+hand[17].x)/4,
    palmY:(hand[0].y+hand[5].y+hand[9].y+hand[17].y)/4,
    roll:Math.atan2(-dx,-dy)};
}

// "time" and "now" are on the renderer's monotonic clock; time marks frame capture.
export const CAMERA_MAX_AGE_MS=120;
export const PRECISE_GAP_MS=85;
export function cameraInput(result,width,height,time,now,maxAge=CAMERA_MAX_AGE_MS) {
  const age=now-time;
  if(!Number.isFinite(age)||age<0||age>maxAge)return {kind:'late'};
  const count=result?.landmarks?.length;
  if(count===0)return {kind:'lost'};
  if(count!==1)return {kind:'ambiguous'};
  const label=result.handedness?.[0]?.[0];
  if(!label || !['Left','Right'].includes(label.categoryName) || !(label.score>=.8))return {kind:'ambiguous'};
  const frame=observation(result,width,height);
  return frame ? {kind:'observed',frame:{...frame,side:label.categoryName}} : {kind:'lost'};
}

// All distances and times here are first-prototype tuning values.
export class Grip {
  constructor({bridgeWithBoard=true, frameGapMs=PRECISE_GAP_MS}={}) {
    this.bridgeWithBoard=bridgeWithBoard;this.frameGapMs=frameGapMs;this.reset();
  }
  reset() {
    this.side=null; this.interrupted=false;
    this.mode='open'; this.openSeen=false; this.candidate=null; this.since=null;
    this.previous=null; this.lastSeen=null; this.bridging=false; this.pose={ x:0, y:0, q:identity.slice() };
  }
  stop() {
    this.interrupted=false;
    this.mode='open'; this.openSeen=false; this.candidate=null; this.previous=null;
    this.lastSeen=null; this.since=null; this.bridging=false;
  }
  // An observed disappearance breaks debounce continuity even during a short gap.
  // Polling between ordinary camera frames does not count as a disappearance.
  missing() {
    this.interrupted=true; this.candidate=null; this.since=null;
    if(!this.bridgeWithBoard)this.stop();
  }
  rotateFromBoard(t,sensor) {
    if (!sensor || this.mode!=='held' || this.previous?.source!=='imu' || this.lastSeen===null) return;
    if (t-this.lastSeen>(this.bridgeWithBoard?450:PRECISE_GAP_MS)) { this.observe(null,t,sensor); return; }
    this.pose.q=compose(this.pose.q,compose(inverse(this.previous.q),sensor));
    this.previous.q=sensor.slice();
  }
  observe(frame, t, sensor=null) {
    if (!Number.isFinite(t) || (this.lastSeen!==null && (frame?t<=this.lastSeen:t<this.lastSeen))) return;
    const age=this.lastSeen===null?Infinity:t-this.lastSeen;
    const fromBoard=this.mode==='held' && this.previous?.source==='imu' && sensor;
    const horizon=this.bridgeWithBoard?(fromBoard?450:220):this.frameGapMs;
    if (frame && age>horizon && this.lastSeen!==null) this.observe(null,t,sensor);
    if (!frame) {
      if (this.lastSeen!==null && age>horizon) {
        this.previous=null; this.candidate=null; this.openSeen=false; this.bridging=false;
        if (this.mode==='held') this.mode='suspended';
      } else if (this.bridgeWithBoard && fromBoard && age>=85) {
        this.pose.q=compose(this.pose.q,compose(inverse(this.previous.q),sensor));
        this.previous.q=sensor.slice();this.bridging=true;
      }
      return;
    }
    if(frame.side){
      if(this.side && frame.side!==this.side){this.stop(); return;}
      if(!this.side && frame.aperture>=.52)this.side=frame.side;
    }
    const reanchor=this.bridging || this.interrupted || age>this.frameGapMs;
    if(this.interrupted || age>this.frameGapMs){this.candidate=null;this.since=null;}
    if(!reanchor && this.previous &&
       Math.hypot(frame.x-this.previous.x,frame.y-this.previous.y)>.25) {
      // A sudden replacement or landmark jump must be opened and grabbed again.
      this.stop();return;
    }
    this.interrupted=false;
    this.bridging=false;
    this.lastSeen=t;
    if (frame.aperture>=0.52) this.openSeen=true;
    const signal=frame.aperture<=0.30?'pinched':frame.aperture>=0.52?'spread':'between';
    if (signal!==this.candidate) { this.candidate=signal; this.since=t; }
    if (this.mode==='suspended') {
      // An opening seen after reacquisition clears the suspended clutch. A new pinch must follow.
      if (signal==='spread' && t-this.since>=65) { this.mode='open'; this.previous=null; }
      return;
    }
    if (this.mode==='open') {
      if (!this.openSeen || signal!=='pinched' || t-this.since<90) return;
      this.mode='held'; this.previous=null;
    } else if (signal==='spread') {
      this.previous=null;
      if (!this.bridgeWithBoard || t-this.since>=65) this.mode='open';
      return;
    }
    const source=sensor?'imu':'camera';
    const orientation=sensor??axisZ(frame.roll);
    if (this.previous && this.previous.source===source) {
      const prev=this.previous;
      if (!reanchor) {
        this.pose.x=clamp(this.pose.x+(frame.x-prev.x)*1.65,-0.65,0.65);
        this.pose.y=clamp(this.pose.y+(frame.y-prev.y)*1.65,-0.65,0.65);
      }
      // IMU supplies relative rotations in its own axes. The optical pose supplies screen-space roll.
      if(sensor || !reanchor) {
        this.pose.q=sensor?compose(this.pose.q,compose(inverse(prev.q),orientation)):
          compose(compose(orientation,inverse(prev.q)),this.pose.q);
      }
    }
    this.previous={...frame,q:orientation.slice(),source};
  }
}
