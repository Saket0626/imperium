// All dimensions in mm. View in OpenSCAD, select a digit and part and render with F6.
part="tag"; // [tag,lid,shell,active,plate]
digit="little"; // [thumb,index,middle,ring,little]
$fn=96;
digits=["thumb","index","middle","ring","little"];
dims=[[21.8,19],[17.6,17.4],[17,18.8],[16,18.6],[15,16.4]];
land=3.65;
function idx(d)=search([d],digits)[0];
module slice(s) {
    z=s[0]; half=s[1]; low=s[2]; hi=s[3]; r=s[4];
    linear_extrude(height=.016) translate([-half,low])
       offset(r=r,$fn=36) translate([r,r]) square([2*half-2*r,hi-low-2*r]);
}
module body(d="little",small=false) {
    dim=dims[idx(d)]; w=dim[0]; dep=dim[1]; side=small?12:16;
    wide=side+1.4;len=side+3.6; r=w*w/(2*dep)+2.1;
    sections=[[-3.4,min(wide/2-1.3,w*.43),-len/2+1.35,len/2-1.35,2.7],
      [-2.4,min(wide/2-.75,w*.47),-len/2+.85,len/2-.75,2.5],
      [-.15,wide/2-.2,-len/2+.33,len/2-.33,2.1],[.85,wide/2,-len/2,len/2,1.8],
      [land-.38,wide/2,-len/2,len/2,1.6],[land-.016,wide/2-.28,-len/2+.28,len/2-.28,1.4]];
    difference() {
        union() for(i=[0:len(sections)-2]) hull() for(j=[i,i+1]) translate([0,0,sections[j][0]]) slice(sections[j]);
        // Radius exceeds the reference digit crest curvature; a thin washable liner accommodates local shapes.
        translate([0,0,-r]) rotate([90,0,0]) cylinder(h=40,r=r,center=true);
        // 7.20-mm full-height belt opening plus rounded runout. 1.53 mm slot thickness.
        hull() for(yy=[-3.6,3.6]) translate([0,yy,(.95+2.48)/2]) rotate([0,90,0]) cylinder(h=48,r=(2.48-.95)/2,center=true,$fn=48);
        translate([0,len/2-.22,land-.48]) cylinder(h=2,r=.44,$fn=40);
    }
}
module fitted_lid(d) {
    union(){
        import("reference/03_strap_lid.stl",convexity=12);
        translate([0,2,land+11.57]) rotate([0,180,0]) body(d,true);
    }
}
module active_shell() {
    union() {
        import("reference/external-flare-study.stl",convexity=16);
        // Nominal paper center (0,-5.50,-3.80). Flat top plus rounded shoulders.
        // The full paper including corners is supported. The distal LED has its own unobstructed window.
        hull() {
            translate([0,-5.50,-3.80]) linear_extrude(.20)
                offset(r=.75) square([15.5,15.5],center=true);
            translate([0,-5.50,-2.16]) linear_extrude(.16)
                offset(r=1.1) square([14.95,14.95],center=true);
        }
    }
}
module active_preview(d) {
    color([.13,.21,.23]) active_shell();
    color([.26,.32,.32]) fitted_lid(d);
    color("silver") import("reference/02_cell_tray.stl",convexity=8);
    color([.64,.71,.70]) import("reference/07_ASR00072_max.stl",convexity=5);
    color("orange") import("reference/disc_reference_die_cut.stl",convexity=5);
    for(name=["M1p6_screw_1","M1p6_screw_2","M1p6_nut_1","M1p6_nut_2","M2_nylon_nose_screw","M2_dielectric_nut","08_SHR02_exposed","09_103JT025_max","battery_lead_1","battery_lead_2","ntc_lead_1","ntc_lead_2"])
        color([.52,.54,.53]) import(str("reference/",name,".stl"),convexity=6);
    color([.13,.37,.26]) import("reference/board-seated.stl",convexity=16);
}
if(part=="tag") body(digit);
if(part=="lid") fitted_lid(digit);
if(part=="shell") active_shell();
if(part=="active") active_preview(digit);
if(part=="plate") for(i=[0:4]) translate([12+26*(i%3),12+28*floor(i/3),land]) rotate([0,180,0]) body(digits[i]);
