# later_start.py K : experiment: the next memory operation goes into Q K cycles later than it could (K = 0: as it is); the slope says what an earlier start could bring
import sys
K=int(sys.argv[1]); f='core_pipe_wide.sv'; t=open(f,newline='').read()
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(a,t.count(a)); t=t.replace(a,b)
r("            wire tks = q_free && srdy, srn =","            reg [3:0] hcn; wire hold = (%d != 0) && ((q_v && q_end) || hcn != 0); always @(posedge clk) hcn <= rst_q ? 4'd0 : (q_v && q_end) ? 4'd%d : hcn - 4'(hcn != 0);\n            wire tks = q_free && srdy && !hold, srn ="%(K,max(K-1,0)))
r("hv <= !rst_q && q_free && !srdy && p_go;","hv <= !rst_q && q_free && !srdy && p_go && !hold;")
r("assign nx_v = srdy || p_go, nx_ld","assign nx_v = (srdy || p_go) && !hold, nx_ld")
r("wire tkp = q_free && !srdy && p_go;","wire tkp = q_free && !srdy && p_go && !hold;")
open(f,'w',newline='').write(t)
