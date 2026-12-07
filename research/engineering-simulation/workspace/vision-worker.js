// Keep computer vision off the UI and Bluetooth event loop. Own at most one image.
let detector;
self.onmessage=async({data})=>{
  let image=data.image;
  try{
    if(data.kind==='init'){
      const {FilesetResolver,HandLandmarker}=await import('./vendor/vision/vision_bundle.mjs');
      const files=await FilesetResolver.forVisionTasks(new URL('./vendor/vision/wasm',self.location.href).href);
      const modelAssetPath=new URL('./vendor/vision/hand_landmarker.task',self.location.href).href;
      const init=delegate=>HandLandmarker.createFromOptions(files,{baseOptions:{modelAssetPath,delegate},runningMode:'VIDEO',numHands:2});
      const probe=new OffscreenCanvas(16,16).getContext('webgl2');
      const info=probe?.getExtension('WEBGL_debug_renderer_info');
      const software=info && /swiftshader|llvmpipe|software|basic render/i.test(probe.getParameter(info.UNMASKED_RENDERER_WEBGL));
      if(probe&&!software){try{detector=await init('GPU');}catch{}}
      probe?.getExtension('WEBGL_lose_context')?.loseContext();
      const profile=detector?"GPU":"CPU";
      if(!detector)detector=await init('CPU');
      self.postMessage({kind:'ready',profile});return;
    }
    const start=performance.now();
    const r=detector.detectForVideo(image,data.time);
    self.postMessage({kind:'result',result:{landmarks:r.landmarks,worldLandmarks:r.worldLandmarks,handedness:r.handedness},
      elapsed:performance.now()-start,time:data.time,width:image.width,height:image.height});
  }catch(error){self.postMessage({kind:'error',reason:error.message||String(error)});}
  finally{if(image)image.close();}
};
