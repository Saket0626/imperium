"""Write the v1 interface schematic. Physical ball IDs are from Frame rev 7.
Review blocks deliberately omit unqualified pins and have no assembly footprints.
"""
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

DIR = Path(__file__).resolve().parent
def uid(key):
    return str(uuid5(NAMESPACE_URL, "vance/alive/v1/" + key))

# ref, symbol, position, (physical ball or conceptual interface, pin name, net).
blocks = [
    ("U1","nRF52840_CKAA_control",55.88,53.34,[
        ("K4","P0.19","SPI_CLK"),("K7","P0.15","SPI_CIPO"),("K2","P0.25","SPI_COPI"),
        ("K3","P0.22","SPI_CS"),("J5","P0.20","FPGA_PROGRAM"),("A3","P1.11","SDA"),
        ("A4","P1.13","SCL"),("H2","SWDCLK","SWCLK"),("J2","SWDIO","SWDIO"),
        ("H10","VDD","V1P8"),("J10","VDDH","V1P8"),("D3","VSS","GND"),
        ("H8","P0.11","OLED_SCLK"),("H7","P0.13","OLED_DATA"),("F10","P1.09","OLED_CS")]),
    ("U2","LIFCL_17_control_subset",157.48,53.34,[
        ("D2","TCK_SCLK","SPI_CLK"),("D3","TDO_SSO","SPI_CIPO"),("C3","TDI_SSI","SPI_COPI"),
        ("B1","SCS","SPI_CS"),("A4","PROGRAMN","FPGA_PROGRAM"),("H9","VCC","V1P0"),
        ("E6","VCCAUX","V1P8"),("H8","VSS","GND"),("G5","PB30A","PIX_CLK"),
        ("G6","PB30B","H_SYNC"),("G4","PB56A","V_SYNC")]),
    ("U3","MAX77654B_power_subset",55.88,124.46,[
        ("E3","BATT","BENCH_CELL_SIM"),("E2","SYS","SYS"),("E4","IN_SBB","SYS"),
        ("C6","SBB0","V1P0"),("C4","SBB1","V1P8"),("A3","SDA","SDA"),("B4","SCL","SCL"),
        ("C3","GND","GND"),("E6","PGND","GND"),("E5","LXA","LXA"),
        ("C5","LXB","LXB"),("D5","LXB","LXB"),("D6","BST","BST")]),
    ("J1","Off_hand_bench_input",157.48,124.46,[("1","SIM_POS","BENCH_CELL_SIM"),("2","RETURN","GND")]),
    ("J2","Debug_sense_only",157.48,152.4,[("1","VTREF","V1P8"),("2","GROUND","GND"),("3","SWDIO","SWDIO"),("4","SWCLK","SWCLK")]),
    ("A1","ECX336C_adapter_interface",246.38,53.34,[("IF1","Pixel_clock","PIX_CLK"),("IF2","Horizontal","H_SYNC"),("IF3","Vertical","V_SYNC"),
        ("IF4","Logic_domain","V1P8"),("IF5","Analog_domain","PANEL_10V"),("IF6","Return","GND"),
        ("IF7","Config_clock","OLED_SCLK"),("IF8","Config_data","OLED_DATA"),("IF9","Config_select","OLED_CS")]),
    ("J3","Lab_display_supply",246.38,119.38,[("1","External_limited","PANEL_10V"),("2","Return","GND")]),
    ("L1","SIMO_inductor_2u2",50.8,182.88,[("1","A","LXA"),("2","B","LXB")]),
    ("C1","Bootstrap_3n3",121.92,182.88,[("1","A","BST"),("2","B","LXB")]),
    ("C2","System_cap_22u",190.5,182.88,[("1","A","SYS"),("2","B","GND")]),
]
# Explicit serializer-to-adapter signals; the adapter still needs its panel FPC mapping.
pixel_balls = ("F2","G8","E5","G7","G1","E4","H1","H2","F3","G9")
pixel_names = ("Y0","Y1","Y2","Y3","CB0","CB1","CB2","CR0","CR1","CR2")
for i,(ball,name) in enumerate(zip(pixel_balls,pixel_names)):
    blocks[1][4].append((ball,name,"VIDEO_"+name))
    blocks[5][4].append(("IF"+str(10+i),name,"VIDEO_"+name))

def effect(size=1.1):
    return f"(effects (font (size {size} {size})))"
def make():
    libs, placed = [], []
    root = uid("root")
    for ref,name,x,y,pins in blocks:
        n=len(pins)
        prop = lambda k,v,px,py: f'(property "{k}" "{v}" (at {px:.2f} {py:.2f} 0) {effect()})'
        left=-17.78
        graphics=f'(rectangle (start {left} 5.08) (end 17.78 {-2.54*n:.2f}) (stroke (width 0.254) (type default)) (fill (type background)))'
        pin_defs=[]; pin_ids=[]
        for i,(ball,label,net) in enumerate(pins):
            dy=round(-2.54*i,2); yy=round(y-dy,2); px=round(x+left-5.08,2); end=round(px-7.62,2)
            pin_defs.append(f'(pin passive line (at {left-5.08} {dy} 0) (length 5.08) (name "{label}" {effect(.9)}) (number "{ball}" {effect(.9)}))')
            pin_ids.append(f'(pin "{ball}" (uuid {uid(ref+ball)}))')
            placed.extend([f'(wire (pts (xy {end} {yy}) (xy {px} {yy})) (stroke (width 0) (type default)) (uuid {uid(ref+ball+"w")}))',
                           f'(label "{net}" (at {end} {yy} 0) (effects (font (size 0.9 0.9)) (justify left bottom)) (uuid {uid(ref+ball+"l")}))'])
        libs.append(f'(symbol "Alive:{name}" (in_bom no) (on_board no) {prop("Reference",ref,0,8)} {prop("Value",name,0,6)} (symbol "{name}_0_1" {graphics}) (symbol "{name}_1_1" {" ".join(pin_defs)}))')
        placed.append(f'(symbol (lib_id "Alive:{name}") (at {x} {y} 0) (unit 1) (in_bom no) (on_board no) (uuid {uid(ref)}) {prop("Reference",ref,x,y-10)} {prop("Value",name,x,y-7.7)} {" ".join(pin_ids)} (instances (project "alive-v1" (path "/{root}" (reference "{ref}") (unit 1)))))')
    notes=[(27,17,"Alive v1 | bench-only interface draft | NO PCB RELEASE"),(27,24,"Frame rev 7 pin subset. Verify exact suffix, all omitted pins, power tree and FPC before layout."),
           (211,142,"A1 IF numbers are interface IDs."),(211,147,"Video bit mapping and FPC pending."),
           (211,152,"J3 stays OFF until sequencing is known."),(211,157,"No Locate cell or charging path.")]
    for i,(x,y,s) in enumerate(notes):
        placed.append(f'(text "{s}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid {uid("note"+str(i))}))')
    # Keep the project symbol library synchronized with the embedded definitions.
    library = '(kicad_symbol_lib (version 20250114) (generator kicad_symbol_editor)\n'
    library += '\n'.join(s.replace('(symbol "Alive:', '(symbol "', 1) for s in libs) + '\n)\n'
    (DIR/"Alive.kicad_sym").write_text(library,encoding="utf8",newline="\n")
    return f'(kicad_sch (version 20250114) (generator eeschema) (uuid {root}) (paper "A3") (lib_symbols\n'+'\n'.join(libs)+')\n'+'\n'.join(placed)+'\n)'
if __name__ == "__main__":
    (DIR/"alive-v1.kicad_sch").write_text(make()+"\n",encoding="utf8",newline="\n")
