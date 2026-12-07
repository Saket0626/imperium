"""Decode generated marker pixels and replay a temporary synthetic motion clip. No webcam."""
import json
import math
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2 as cv
import numpy as np

from record_optics import DICTIONARY, record, wrap

ROOT=Path(__file__).resolve().parent
N=48

def make_svg():
    bits=cv.aruco.generateImageMarker(DICTIONARY,37,6)
    cells="\n".join(f'<rect x="{12+5*c}" y="{11+5*r}" width="5" height="5"/>' for r in range(6) for c in range(6) if not bits[r,c])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="54mm" height="58mm" viewBox="0 0 54 58">
<title>Knob reference. ArUco 4x4_50 number 37. Print at actual size.</title>
<rect width="54" height="58" fill="white"/>
<g fill="black" shape-rendering="crispEdges">
{cells}
</g>
<path d="M 12 49 H 42 M 12 47 V 51 M 42 47 V 51" stroke="black" fill="none" stroke-width="0.25"/>
<text x="27" y="55" text-anchor="middle" font-size="2.6" font-family="Arial">30 mm · knob reference 37</text>
</svg>
'''

def rotate(v,angle):
    a=math.radians(angle)
    return np.array([[math.cos(a),-math.sin(a)],[math.sin(a),math.cos(a)]]) @ v

def draw(frame,code,center,size,angle):
    tag=cv.aruco.generateImageMarker(DICTIONARY,code,60)
    corners=np.array([[-.5,-.5],[.5,-.5],[.5,.5],[-.5,.5]])
    dest=np.array([center+rotate(c*size,angle) for c in corners],dtype=np.float32)
    source=np.float32([[0,0],[59,0],[59,59],[0,59]])
    transformed=cv.warpPerspective(tag,cv.getPerspectiveTransform(source,dest),frame.shape[::-1],
                                   flags=cv.INTER_NEAREST,borderValue=255)
    cv.min(frame,transformed,dst=frame)

def pose(i):
    ref=48*math.sin(i/11.)
    slip=12 if 33<=i<=39 else 0
    return ref,ref+slip

def main():
    svg=ROOT/'knob-reference.svg'
    if not svg.exists(): svg.write_text(make_svg(),encoding='utf-8')
    shape=ET.parse(svg).getroot()
    rendered=np.full((6,6),255,np.uint8)
    for r in shape.findall('{*}g/{*}rect'):
        rendered[(int(r.attrib['y'])-11)//5,(int(r.attrib['x'])-12)//5]=0
    assert np.array_equal(rendered,cv.aruco.generateImageMarker(DICTIONARY,37,6))
    with tempfile.TemporaryDirectory() as folder:
        clip=Path(folder)/'synthetic.avi'
        writer=cv.VideoWriter(str(clip),cv.VideoWriter_fourcc(*'MJPG'),30,(640,400))
        if not writer.isOpened(): raise RuntimeError("OpenCV MJPG writer unavailable")
        for i in range(N):
            frame=np.full((400,640),255,np.uint8)
            ref,hand=pose(i)
            middle=np.array([190.,200.])
            draw(frame,2,middle+rotate(np.array([-66,0]),hand),40,hand-10)
            if not 12<=i<=19:
                draw(frame,11,middle+rotate(np.array([66,0]),hand),40,hand+8)
            if not 24<=i<=26:
                draw(frame,37,np.array([480.,190.]),78,ref)
            writer.write(cv.cvtColor(frame,cv.COLOR_GRAY2BGR))
        writer.release()
        raw=Path(folder)/'obs.jsonl'
        result=record(str(clip),'video',raw)
        packets=[json.loads(row) for row in raw.read_text().splitlines()]
        assert packets[0]['raw_video_saved'] is False
        assert result['coverage']=={'thumb':[48,48],'index':[40,48],'reference':[45,48],
                                    'gesture':[40,48],'both':[37,48]},result
        ref_errors,gesture_errors,slip_errors,thumb_errors,index_errors=[],[],[],[],[]
        for i,p in enumerate(p for p in packets if p['kind']=='frame'):
            ref,hand=pose(i)
            assert p['host_features_ready_ns']>=p['host_return_ns']>=p['frame_read_start_ns']
            assert (p['gesture'] is None)==(12<=i<=19)
            assert (p['reference'] is None)==(24<=i<=26)
            if p['reference']: ref_errors.append(abs(wrap(p['reference']['heading_deg']-ref)))
            if p['gesture']: gesture_errors.append(abs(wrap(p['gesture']['angle_deg']-hand)))
            thumb_errors.append(abs(wrap(p['hand']['thumb']['heading_deg']-(hand-10))))
            if 'index' in p['hand']: index_errors.append(abs(wrap(p['hand']['index']['heading_deg']-(hand+8))))
            if 33<=i<=39:
                delta=wrap(p['gesture']['angle_deg']-p['reference']['heading_deg'])
                slip_errors.append(abs(delta-12))
        assert max(ref_errors+gesture_errors+slip_errors+thumb_errors+index_errors)<2.
        metrics={"synthetic":True,"frames":N,"coverage":result['coverage'],"generated_slip_deg":12,
                 "max_reference_heading_error_deg":round(max(ref_errors),4),
                 "max_gesture_axis_error_deg":round(max(gesture_errors),4),
                 "max_thumb_heading_error_deg":round(max(thumb_errors),4),
                 "max_index_heading_error_deg":round(max(index_errors),4),
                 "max_error_on_known_slip_deg":round(max(slip_errors),4),
                 "retained_video":False}
        (ROOT/'selfcheck.json').write_text(json.dumps(metrics,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(metrics,indent=2))

if __name__=='__main__':main()
