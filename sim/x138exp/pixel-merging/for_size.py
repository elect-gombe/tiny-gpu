# for_size.py raster_x.sv : takes the simulation-only parts out of the merged queue and keeps its arrays in registers, for a size from synthesis
import sys
f=sys.argv[1]; t=open(f,newline='').read()
def r(a,b):
    global t
    assert t.count(a)==1,(t.count(a),a); t=t.replace(a,b)
r('    final $display("QM merged %0d", n_merged);\n',''); r(" integer n_merged = 0;",""); r("                if (qmd) n_merged = n_merged + 1;\n                else begin","                if (!qmd) begin")
r("    reg [4*QL-1:0] ql [G+QX-1:0]; reg [4*QL-1:0] qlw [G+QX-1:0]; reg [QE-1:0] qm [G+QX-1:0];",'    (* syn_ramstyle = "registers" *) reg [4*QL-1:0] ql [G+QX-1:0]; (* syn_ramstyle = "registers" *) reg [4*QL-1:0] qlw [G+QX-1:0]; (* syn_ramstyle = "registers" *) reg [QE-1:0] qm [G+QX-1:0];')
r("    reg [4*(2*CB+3",'    (* syn_ramstyle = "registers" *) reg [4*(2*CB+3')
open(f,'w',newline='').write(t)
