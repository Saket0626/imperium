"""Check independent drawing coordinates and publish the actual pad/net and return geometry.
Run with the KiCad Python interpreter. Output coordinates in mm, viewed from the top.
"""
import argparse
import csv
import json
import math
import heapq
from collections import defaultdict
from pathlib import Path
import pcbnew as pcb

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "design/digit_a3.kicad_pcb"


def mm(v):
    return (round(pcb.ToMM(v.x), 6), round(pcb.ToMM(v.y), 6))


def drawing(ref):
    """Numbered lands in component-local top view. The review identifies drawing dimensions, terminal-fit checks and custom fixture lands."""
    if ref == "U3":
        # Raytac p9 dimensions from lower left, p6 numbering viewed from above.
        lower_left = [(0.525,5.2),(.525,4.45),(1.3,4.075),(.525,3.7),(1.3,3.325),
                      (.525,2.95),(1.3,2.575),(.525,2.2),(.525,1.45),(.525,.45),
                      (1.3,1.035),(1.775,.45),(2.25,1.035),(2.725,.45),(3.2,1.035),
                      (3.675,.45),(4.15,1.035),(4.625,.45),(5.1,1.035),(5.875,.45),
                      (5.875,1.45),(5.875,2.2),(5.1,2.575),(5.875,2.95),(5.1,3.325),
                      (5.875,3.7),(5.1,4.075),(5.875,4.45),(5.875,5.2)]
        return [(x-3.2,4.2-y,.55,.4) for x,y in lower_left]
    if ref == "U4":
        return ([(-1.1625,y,.575,.35) for y in (-.75,-.25,.25,.75)] +
                [(x,.9125,.35,.575) for x in (-.5,0,.5)] +
                [(1.1625,y,.575,.35) for y in (.75,.25,-.25,-.75)] +
                [(x,-.9125,.35,.575) for x in (.5,0,-.5)])
    if ref in ("U1","U6"):
        right = (.95,-.95) if ref=="U1" else (.95,0,-.95)
        return [(-1.3,y,1.1,.6) for y in (-.95,0,.95)]+[(1.3,y,1.1,.6) for y in right]
    if ref in ("D2","U7","U8"):
        x,pitch,w,h = (1.31,.95,1.22,.6) if ref=="U8" else (1.1,.65,.9,.4)
        return [(-x,y,w,h) for y in (-pitch,0,pitch)]+[(x,y,w,h) for y in (pitch,0,-pitch)]
    if ref=="D3":
        return [(-1.055,0,.59,.45),(1.055,0,.59,.45)]
    if ref in ("U2","Q1"):
        return [(-1.05,-.95,1.3,.6),(-1.05,.95,1.3,.6),(1.05,0,1.3,.6)]
    if ref=="J1":
        return [(-.5,-2,.6,1.55),(.5,-2,.6,1.55)]
    if ref=="SW1":
        return [(x,-1.43,.7,1.5) for x in (-2.25,.75,2.25)]
    if ref=="J4":
        return [(x,0,1,1) for x in (0,1.5,3,4.5,6)]
    if ref.startswith("R"):
        x,w,h=.85,.9,.8
    else:
        x,w,h={"C1":(.75,.775,1.275),"C2":(.75,.75,.75),"C3":(.95,.7,1.3),
               "C4":(.775,.9,.95),"C5":(.75,.75,.75),"C6":(.775,.9,.95),
               "C8":(.775,.9,.95),"C9":(.775,.9,.95),"C7":(.775,.9,.95),"D1":(.75,.8,.8)}[ref]
    return [(-x,0,w,h),(x,0,w,h)]


def routed_distance(board, start, end):
    """Shortest connected track centerline between two lands; no plane shortcuts.

    Via travel uses the full board thickness for an outer-to-inner transition,
    since the manufactured dielectric stack is unknown. This is a routing
    metric, not a loop-inductance or impedance measurement.
    """
    graph=defaultdict(list)
    def edge(a,b,weight):
        graph[a].append((weight,b))
        graph[b].append((weight,a))
    layers=(pcb.F_Cu,pcb.In1_Cu,pcb.In2_Cu,pcb.B_Cu)
    for track in board.GetTracks():
        if track.GetNetname()!=start.GetNetname():
            continue
        x,y=mm(track.GetStart())
        if isinstance(track,pcb.PCB_VIA):
            for i,l in enumerate(layers):
                for other in layers[i+1:]:
                    edge((l,x,y),(other,x,y),pcb.ToMM(board.GetDesignSettings().GetBoardThickness()))
        else:
            edge((track.GetLayer(),x,y),(track.GetLayer(),*mm(track.GetEnd())),pcb.ToMM(track.GetLength()))
    points=list(graph)
    for pad,key in ((start,(-1,0,0)),(end,(-2,0,0))):
        for layer,x,y in points:
            if pad.IsOnLayer(layer) and pad.HitTest(pcb.VECTOR2I(pcb.FromMM(x),pcb.FromMM(y))):
                edge(key,(layer,x,y),math.dist(mm(pad.GetPosition()),(x,y)))
    queue=[(0,(-1,0,0))]
    visited=set()
    while queue:
        distance,node=heapq.heappop(queue)
        if node==(-2,0,0):
            return round(distance,3)
        if node not in visited:
            visited.add(node)
            for weight,neighbor in graph[node]:
                if neighbor not in visited:
                    heapq.heappush(queue,(distance+weight,neighbor))
    return None


def inspect(out):
    b=pcb.LoadBoard(str(BOARD))
    fps={f.GetReference():f for f in b.GetFootprints()}
    pads={}
    rows=[]
    labels={"U1":"PROTECTED GND UV_RUN - VPRE","U2":"GND UV_RUN SW_IN",
            "U3":"GND SWCLK RESET_N SWDIO FLASH_CTL I2C_SCL - I2C_SDA IMU_INT GND - - - - - - - GND - VDD2V5 - - - - - - - - GND",
            "U4":"GND GND GND IMU_INT VDD2V5 GND GND VDD2V5 - - - VDD2V5 I2C_SCL I2C_SDA",
            "U6":"VPRE GND UV_RUN SLEW_CT VDD2V5 VDD2V5","C1":"VPRE GND","C2":"PROTECTED GND",
            "C3":"VDD2V5 GND","C4":"VDD2V5 GND","C5":"VPRE SLEW_CT","C6":"VDD2V5 GND",
            "C7":"VDD2V5 GND","D1":"GND /Head-camera_timing_witness/FLASH_A",
            "R1":"UV_RUN GND","R3":"VDD2V5 RESET_N","R6":"VDD2V5 I2C_SCL","R7":"VDD2V5 I2C_SDA",
            "R11":"FLASH_CTL /Head-camera_timing_witness/FLASH_A","J1":"GND PACK_IN","SW1":"- POL_OK SW_IN",
            "U7":"PACK_IN GND GND GND GND POL_OK","U8":"FAULT_TIMER GND UV_RUN GATE SENSE SW_IN",
            "Q1":"GATE PROTECTED SENSE","D2":"SWCLK GND RESET_N SWDIO - VDD2V5",
            "D3":"GATE PROTECTED","R2":"SW_IN SENSE","R4":"GATE DAMP","C9":"DAMP GND",
            "C8":"FAULT_TIMER GND","R5":"VPRE GND",
            "J4":"VDD2V5 GND SWDIO RESET_N SWCLK"}
    assert set(labels)==set(fps)
    for ref,f in sorted(fps.items()):
        # Remove the side/rotation transform on a copy for the drawing check.
        front=pcb.FOOTPRINT(f)
        if front.IsFlipped():
            front.Flip(front.GetPosition(),pcb.FLIP_DIRECTION_TOP_BOTTOM)
        front.SetOrientationDegrees(0)
        front.SetPosition(pcb.VECTOR2I(0,0))
        expect=drawing(ref)
        lands={p.GetNumber():p for p in front.Pads() if p.GetNumber().isdigit()}
        assert len(lands)==len(expect)==len(labels[ref].split()),ref
        for i,(dims,net) in enumerate(zip(expect,labels[ref].split()),1):
            p=lands[str(i)]
            got=mm(p.GetPosition())+mm(p.GetSize())
            assert all(abs(a-b)<0.00001 for a,b in zip(dims,got)),(ref,i,dims,got)
            assert (p.GetNetname().startswith('unconnected-') if net=='-' else p.GetNetname().replace(' ','_')==net),(ref,i,net)
        mech=sorted((*mm(p.GetPosition()),*mm(p.GetSize()),*mm(p.GetDrillSize()))
                    for p in front.Pads() if not p.GetNumber().isdigit())
        expected_mech={"J1":[(x,1.875,1.2,1.8,0,0) for x in (-1.8,1.8)],
                       "SW1":[(x,y,1,.8,0,0) for x in (-3.65,3.65) for y in (-.78,1.43)]+
                             [(x,.33,.9,.9,.9,.9) for x in (-1.5,1.5)]}
        assert mech==sorted(expected_mech.get(ref,[])),(ref,mech)
        for p in f.Pads():
            rows.append([ref,p.GetNumber(),b.GetLayerName(f.GetLayer()),f.GetOrientationDegrees(),
                         *mm(p.GetPosition()),*mm(p.GetSize()),p.GetNetname()])
            if p.GetNumber().isdigit():
                pads[ref+"."+p.GetNumber()]=mm(p.GetPosition())
    planes={}
    for z in b.Zones():
        if not z.GetIsRuleArea():
            for layer in z.GetLayerSet().Seq():
                ps=z.GetFilledPolysList(layer)
                planes[b.GetLayerName(layer)]={"net":z.GetNetname(),"filled_outlines":ps.OutlineCount()}
    vias=[t for t in b.GetTracks() if isinstance(t,pcb.PCB_VIA)]
    gv=[mm(t.GetPosition()) for t in vias if t.GetNetname()=="GND"]
    def length(a,c):return round(math.dist(a,c),3)
    pairs=[("C2.1","U1.1"),("C1.1","U1.5"),("U8.4","R4.1"),("R4.2","C9.1"),("R2.1","U8.6"),("R2.2","U8.5"),("R2.2","Q1.3"),("J1.2","U7.1"),("U7.6","SW1.2"),("D2.1","J4.5"),("D2.3","J4.4"),("D2.4","J4.3"),("D2.6","J4.1"),("C3.1","U3.20"),
           ("C4.1","U3.20"),("C5.2","U6.4"),("C6.1","U4.8"),("C7.1","U4.5")]
    distances={a+" to "+c:length(pads[a],pads[c]) for a,c in pairs}
    def pad_for(key):
        ref,num=key.split(".")
        return fps[ref].FindPadByNumber(num)
    routes={a+" to "+c:routed_distance(b,pad_for(a),pad_for(c)) for a,c in pairs}
    nearest={p:min((length(pads[p],q),q) for q in gv) for p in
             ["D2.2","U3.1","U3.10","U3.18","U3.29","C1.2","C2.2","C4.2","C6.2","C7.2"]}
    assert nearest["D2.2"][0] <= .8, "TVS ground stitch moved"
    assert all(length for length in routes.values()), "Electrical endpoints lack a routed path"
    zone_boxes=[]
    for z in b.Zones():
        if z.GetIsRuleArea():
            r=z.GetBoundingBox()
            zone_boxes.append([b.GetLayerName(l) for l in z.GetLayerSet().Seq()]+
                              [list(mm(r.GetOrigin())),list(mm(r.GetEnd()))])
    def require_zone(bounds,layers,tracks,vias):
        matches=[z for z in b.Zones() if z.GetIsRuleArea()
                 and (mm(z.GetBoundingBox().GetOrigin()),mm(z.GetBoundingBox().GetEnd()))==bounds]
        assert len(matches)==1,bounds
        z=matches[0]
        assert set(z.GetLayerSet().Seq())==layers and z.GetDoNotAllowZoneFills()
        assert z.GetDoNotAllowTracks()==tracks and z.GetDoNotAllowVias()==vias
    require_zone(((0,0),(14,3.15)),{pcb.F_Cu,pcb.In1_Cu,pcb.In2_Cu,pcb.B_Cu},True,True)
    require_zone(((3.8,3.15),(6,4.275)),{pcb.F_Cu},False,False)
    require_zone(((4.7,10.25),(7.7,12.75)),{pcb.F_Cu},False,True)
    require_zone(((5.44,11.02),(6.96,11.98)),{pcb.F_Cu},True,True)
    assert planes["In1.Cu"]=={"net":"GND","filled_outlines":1}
    assert len(vias)==56 and all((pcb.ToMM(t.GetDrillValue()),pcb.ToMM(t.GetWidth(pcb.F_Cu)))==(.2,.45)
                                 for t in vias)
    report=dict(layer_fills=planes,rule_areas=zone_boxes,ground_vias=len(gv),total_vias=len(vias),
                projected_center_distance_mm=distances,track_only_path_estimate_mm=routes,
                nearest_ground_via_mm_and_xy=nearest)
    out.mkdir(parents=True,exist_ok=True)
    with (out/"pad-review.csv").open("w",newline="",encoding="utf8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow("Ref Pad Face Rotation_deg X_mm Y_mm Pad_X_mm Pad_Y_mm Net".split())
        w.writerows(sorted(rows))
    (out/"geometry.json").write_bytes((json.dumps(report,indent=2,sort_keys=True)+"\n").encode())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    inspect(parser.parse_args().output)
