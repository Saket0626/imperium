"""Live, local framing preview; open only the camera the operator explicitly selects."""
import argparse
import math
from pathlib import Path
import sys

import cv2 as cv
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"optical-bench"))
from record_optics import detector, get_features


def alignment(frame):
    height,width=frame.shape[:2]
    scale=min(640/width,360/height)
    # Invert the bench replayer's centered letterbox mapping.
    center=((319.5-(640-width*scale)/2)/scale,(179.5-(360-height*scale)/2)/scale)
    return center, (46.8-8)/scale


def inspect(frame,decode):
    features=get_features(frame,decode)
    center,radius=alignment(frame)
    hand=features["hand"]
    aim=False
    if "thumb" in hand and "index" in hand:
        a,b=hand["thumb"]["center_px"],hand["index"]["center_px"]
        mid=((a[0]+b[0])/2,(a[1]+b[1])/2)
        aim=math.dist(center,mid)<radius
    return features, {
        "both_fingers":set(hand)=={"thumb","index"},
        "gesture_axis_visible":features["gesture"] is not None,
        "knob":features["reference"] is not None,
        "pinch_midpoint_in_default_aim_region":aim,
    }


def paint(frame,features,state):
    center,radius=alignment(frame)
    green=(60,210,100)
    cv.circle(frame,tuple(round(x) for x in center),round(radius),green,2)
    for name,tag in {**features["hand"],"knob":features["reference"]}.items():
        if tag is None:
            continue
        corners=np.rint(tag["corners_px"]).astype(np.int32)
        cv.polylines(frame,[corners],True,green,2)
        cv.putText(frame,name,tuple(corners[0]),cv.FONT_HERSHEY_SIMPLEX,.5,green,1,cv.LINE_AA)
    labels=[("Thumb", "thumb" in features["hand"]),("Index","index" in features["hand"]),
            ("Knob",state["knob"]),("Axis",state["gesture_axis_visible"]),("Aim",state["pinch_midpoint_in_default_aim_region"])]
    msg="  ".join(name+(" OK" if ok else " --") for name,ok in labels)
    cv.rectangle(frame,(0,0),(min(frame.shape[1]-1,580),34),(19,23,24),-1)
    cv.putText(frame,msg,(8,22),cv.FONT_HERSHEY_SIMPLEX,.50,(245,245,245),1,cv.LINE_AA)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--camera",type=int,help="Preview this webcam. Q, Esc or closing the window releases it.")
    source.add_argument("--image",type=Path,help="Check a supplied local still without opening a camera or window.")
    args=parser.parse_args()
    decode=detector()
    if args.image:
        image=cv.imread(str(args.image))
        if image is None:
            parser.error("Unable to read the supplied image.")
        features,state=inspect(image,decode)
        print(state, features["rejected"])
        return
    if args.camera<0:
        parser.error("Camera index must be nonnegative.")
    camera=cv.VideoCapture(args.camera)
    if not camera.isOpened():
        camera.release()
        sys.exit("Cannot open the selected camera.")
    title="Thumb and index framing | Q or Esc to finish"
    try:
        while True:
            ok,frame=camera.read()
            if not ok:
                sys.exit("Camera stopped returning frames.")
            features,state=inspect(frame,decode)
            paint(frame,features,state)
            cv.imshow(title,frame)
            if cv.waitKey(5)&255 in (ord("q"),27) or cv.getWindowProperty(title,cv.WND_PROP_VISIBLE)<1:
                break
    finally:
        camera.release()
        cv.destroyAllWindows()


if __name__=="__main__":
    main()
