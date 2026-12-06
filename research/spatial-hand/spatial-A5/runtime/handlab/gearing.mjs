export const transmission=Object.freeze({sun:18,planet:18,ring:54,module:1.6,pressureAngle:20});
const TAU=2*Math.PI, rad=Math.PI/180;
export function gearPose(inputDeg){
  const c=inputDeg*transmission.sun/(transmission.sun+transmission.ring);
  return {sun:inputDeg,carrier:c,planetAbsolute:c-(inputDeg-c)*transmission.sun/transmission.planet,ring:0};
}
export function toothProfile(teeth,internal=false){
  const m=transmission.module,r=m*teeth/2,rb=r*Math.cos(transmission.pressureAngle*rad);
  const rStart=internal?r+m*1.25:r-m*1.25,rEnd=internal?r-m:r+m;
  const inv=r0=>{const alpha=Math.acos(Math.min(1,rb/r0));return Math.tan(alpha)-alpha;};
  const half=Math.PI/(2*teeth)-.025/r;
  const flank=r0=>half+(internal?1:-1)*(inv(r0)-inv(r));
  const points=[];
  function at(a,h){points.push([h*Math.cos(a),h*Math.sin(a)]);}
  for(let k=0;k<teeth;k++){
    const a=k*TAU/teeth;
    at(a-Math.PI/teeth,rStart);
    for(let i=0;i<=8;i++){const h=rStart+(rEnd-rStart)*i/8;at(a-flank(h),h);}
    for(let i=0;i<=8;i++){const h=rEnd+(rStart-rEnd)*i/8;at(a+flank(h),h);}
  }
  return points;
}

