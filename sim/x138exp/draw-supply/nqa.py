# nqa.py raster_x.sv a b c d : how long quads wait for company while 0-1, 2-3, 4-5, 6-7 warps run
import sys
f=sys.argv[1]; L=sys.argv[2:6]; t=open(f,newline='').read().replace('\r','')
def r(a,b):
    global t; assert t.count(a)==1,a; t=t.replace(a,b)
r("    wire accept /* synthesis syn_keep = 1 */; reg rd_r, rq_r;","    reg [4:0] nql, nqq; wire [3:0] nrun = 4'($countones(running)); always @(posedge clk) begin nql <= nrun[3:1] == 3'd0 ? 5'd%s : nrun[3:1] == 3'd1 ? 5'd%s : nrun[3:1] == 3'd2 ? 5'd%s : 5'd%s; nqq <= nql; end\n    wire accept /* synthesis syn_keep = 1 */; reg rd_r, rq_r;"%tuple(L))
r("age_n >= 5'(NQ)","age_n >= nql"); r("(full || q_age >= 5'(NQ) || q_last)","(full || q_age >= nqq || q_last)")
open(f,'w',newline='').write(t)
