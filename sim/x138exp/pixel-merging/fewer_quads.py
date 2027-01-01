# fewer_quads.py N : no merging, but a warp takes N quads at most (only the grouping and so the order of the warps changes)
import sys
N=sys.argv[1]; t=open('raster_x.sv',newline='').read().replace('\r','')
for a,b in(("wire full = qn >= 4'(G);","wire full = qn >= 4'(%s);"%N),("wire [3:0] q_tk = full ? 4'(G) : qn;","wire [3:0] q_tk = full ? 4'(%s) : qn;"%N),("qb_a = full ? qn - 4'(G) : 4'd0","qb_a = full ? qn - 4'(%s) : 4'd0"%N),("else if (accept && q < QX) qh_r[q*QE +: QE] <= qh_r[((q + G) % (G + QX))*QE +: QE];","else if (accept && q + %s < G + QX) qh_r[q*QE +: QE] <= qh_r[((q + %s) %% (G + QX))*QE +: QE];"%(N,N))):
    assert t.count(a)==1,a; t=t.replace(a,b)
open('raster_x.sv','w',newline='').write(t)
