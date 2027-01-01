# wof.py DIR [WOF=1] : a tile's write-out with less waiting (parameter WOF: 1: the clear goes behind the write-out, beside it; 2: a tile without triangles that is being written makes way; 3: both)
import sys,os
d=sys.argv[1]; V=sys.argv[2] if len(sys.argv)>2 else None
def ed(f,l):
    p=next(x for x in(f'{d}/src/{f}',f'{d}/syn/x138/{f}',f'{d}/{f}') if os.path.exists(x)); t=open(p,newline='').read(); cr='\r\n' in t; t=t.replace('\r\n','\n')
    for a,b,n in l: assert t.count(a)==n,(f,a,t.count(a)); t=t.replace(a,b)
    open(p,'w',newline='').write(t.replace('\n','\r\n') if cr else t)
ed('band_ctl.sv',[
 ("    parameter GRP = 0,              // XM, TILE: groups of passes\n","    parameter GRP = 0,              // XM, TILE: groups of passes\n    parameter WOF = 0,              // XM, TILE: 1: a tile's clear goes on beside its write-out, behind the lines that are out; 2: a tile without a triangle that is being written makes way for one that is drawn; 3: both\n",1),
 ("    output reg clr_set,\n","    output reg clr_set, output wire clr_a, output reg clr_f,      // WOF: this clear stays behind fl_line, a place a cycle; until clr_f\n",1),
 ("    reg fl_clr;\n","    reg fl_clr; reg cl_a; reg [5:0] e_line; assign clr_a = cl_a; always @(posedge clk) clr_f <= fl_clr;       // e_line: where the tile without a triangle goes on\n    wire e_park = WOF / 2 % 2 != 0 && fl_e && rs == R_END;\n",1),
 ("fl_clr <= 1'b1; clr_go <= !fl_e; clr_set <= fl_set;","fl_clr <= 1'b1; if (WOF % 2 == 0) begin clr_go <= !fl_e; clr_set <= fl_set; end",2),
 ("if (fl_pend && !back_busy[fl_set]) begin fl_pend <= 1'b0;","if (fl_pend && !back_busy[fl_set]) begin if (WOF % 2 != 0) begin clr_go <= 1'b1; clr_set <= fl_set; cl_a <= 1'b1; end fl_pend <= 1'b0;",1),
 ("                end else begin\n                    fl_line <= fl_line + (XM ? 2'd2 : 2'd1); fl_req","                end else if (e_park) begin fl_busy <= 1'b0; e_line <= 6'(fl_line) + 6'd2;\n                end else begin\n                    fl_line <= fl_line + (XM ? 2'd2 : 2'd1); fl_req",1),
 ("if (fl_busy && fl_clr && !clr_go && !clr_busy) begin fl_busy <= 1'b0; fl_clr <= 1'b0; end","if (fl_busy && fl_clr && !clr_go && !clr_busy) begin fl_busy <= 1'b0; fl_clr <= 1'b0; cl_a <= 1'b0; if (WOF / 2 % 2 != 0 && fl_e) begin te_r <= te_r + 5'd1; e_line <= 6'd0; end end",1),
 ("te_r <= te_r + 5'd1; fl_busy <= 1'b1;","if (WOF / 2 % 2 == 0) te_r <= te_r + 5'd1; fl_busy <= 1'b1;",1),
 ("{f_ty, f_tx} <= te_m[te_r[3:0]]; fl_line <= 0;","{f_ty, f_tx} <= te_m[te_r[3:0]]; fl_line <= (WOF / 2 % 2 != 0) ? $bits(fl_line)'(e_line) : '0;",1),
 ("te_w <= 5'd0; te_r <= 5'd0; fl_e <= 1'b0;","te_w <= 5'd0; te_r <= 5'd0; fl_e <= 1'b0; cl_a <= 1'b0; e_line <= 6'd0;",1)])
ed('raster_x.sv',[
 ("    parameter QMG = 0, ","    parameter WOF = 0,             // band_ctl: the write-out\n    parameter QMG = 0, ",1),
 ("band_ctl #(.MA(MA), .XM(1),","band_ctl #(.WOF(WOF), .MA(MA), .XM(1),",1),
 (".clr_set(clr_set), .clr_busy(clearing)",".clr_set(clr_set), .clr_a(clr_a), .clr_f(clr_f), .clr_busy(clearing)",1),
 ("    wire clr_step = clearing && (!BAND || w_mask == 4'd0);\n","""    // clr_a (WOF): only places whose line is out already, one a cycle, through the port that writes (the other one reads the lines behind)
    wire clr_a, clr_f; reg c_ok; wire c1p = WOF % 2 != 0 && clr_a; wire clr_step = clearing && (!BAND || w_mask == 4'd0) && (WOF % 2 == 0 || c_ok);
"""+"    always @(posedge clk) c_ok <= !clr_go && (!clr_a || clr_f || 6'(c_addr[CLB-1:CLB-5]) + 6'd1 < 6'(fl_line[YB-1:1]));\n",1),
 (": cc ? c_addr[BA-2:0] + (BA-1)'(CELLS / 2) :",": (cc && !c1p) ? c_addr[BA-2:0] + (BA-1)'(CELLS / 2) :",1),
 ("always @(posedge clk) if (cc || lb) cbuf[fa]","always @(posedge clk) if ((cc && !c1p) || lb) cbuf[fa]",1),
 ("wire c_last = HX ? (c_addr[CLB-1:0] == CLB'(CELLS / 2 - 1))","wire c_last = HX ? (c_addr[CLB-1:0] == CLB'(c1p ? CELLS - 1 : CELLS / 2 - 1))",1)])
ed('gpu.sv',[("parameter QMG = 0,","parameter QMG = 0, parameter WOF = 0,",1),("raster_x #(.QMG(QMG),","raster_x #(.QMG(QMG), .WOF(WOF),",1)])
ed('band_host_system.sv',[("    parameter QMG = 0, ","    parameter WOF = 0,             // the tiles' write-out (band_ctl.sv)\n    parameter QMG = 0, ",1),("gpu #(.BRV(BRV), .QMG(QMG),","gpu #(.BRV(BRV), .QMG(QMG), .WOF(WOF),",1)])
if V is None: ed('top_ddr.sv',[("parameter QMG = 0,","parameter QMG = 0, parameter WOF = 0,",1),("#(.PXG(PXG), .CVG(CVG),","#(.WOF(WOF), .PXG(PXG), .CVG(CVG),",1)])
else: ed('one_core.sv',[(".QMG(3)",".QMG(3), .WOF(%s)"%V,1)])
