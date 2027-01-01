# flw.py TB : a tile's write-out, by phase: request not taken, taken and no data yet, data going, waiting for done; the clear behind it
import sys
f=sys.argv[1]; t=open(f,newline='').read().replace('\r',''); S='sys.core[0].sys'; R=S+'.gpu_instance.cores[0].rast.raster_instance'; B=R+'.bandc.ctl'
s='''
    if (1) begin : flw integer a, b, c, d, e, n, tl, m; initial begin a = 0; b = 0; c = 0; d = 0; e = 0; n = 0; tl = 0; m = 0; end
    always @(posedge clk) if (!rst && @B.fl_busy) begin
        if (@B.fl_clr) begin e = e + 1; if (@B.clr_go) tl = tl + 1; end else if (@B.fl_req || @B.o_r) a = a + 1; else if (@B.fl_k == 0 && @B.o_k == 0) b = b + 1; else if (@B.fl_k < 32 || @B.o_k < 32) c = c + 1; else d = d + 1;
        if (@B.fl_dn && !@B.fl_clr) n = n + 1;
    end
    final $display("FLW tiles %0d, pairs of lines %0d: asking %0d, before the data %0d, data %0d, after it %0d, clear %0d", tl, n, a, b, c, d, e);
    end
'''.replace('@B',B)
k=t.index('endmodule\nmodule memarr'); open(f,'w',newline='').write(t[:k]+s+t[k:])
