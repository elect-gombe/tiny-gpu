# tlog.py TB : a line a tile: when its drawing begins, when its triangles are through, when R_END is left, when its write-out begins, is written, is clear
import sys
f=sys.argv[1]; t=open(f,newline='').read().replace('\r',''); B='sys.core[0].sys.gpu_instance.cores[0].rast.raster_instance.bandc.ctl'; R=B[:-10]
s='''
    if (1) begin : tlg reg [4:0] rq; reg fb, fc, fp; integer ck, hold; initial begin rq = 0; fb = 0; fc = 0; fp = 0; ck = 0; hold = 0; end
    always @(posedge clk) if (!rst) begin rq <= @B.rs; fb <= @B.fl_busy; fc <= @B.fl_clr; fp <= @B.fl_pend;
        if (@R.clearing && !@R.clr_step) hold = hold + 1; if (@R.clr_step) ck = ck + 1;
        if (@B.rs != rq) $display("TL %0d rs %0d t %0d,%0d", cycles, @B.rs, @B.b_tx, @B.b_ty);
        if (@B.fl_busy && !fb) $display("TL %0d    write %s %0d,%0d from %0d", cycles, @B.fl_e ? "empty" : "drawn", @B.f_tx, @B.f_ty, @B.fl_line);
        if (@B.fl_clr && !fc) $display("TL %0d    written, clear at %0d steps %0d held %0d", cycles, @R.c_addr[9:0], ck, hold);
        if (!@B.fl_busy && fb) begin $display("TL %0d    free, steps %0d held %0d", cycles, ck, hold); ck = 0; hold = 0; end
    end end
'''.replace('@B',B).replace('@R',R)
k=t.index('endmodule\nmodule memarr'); open(f,'w',newline='').write(t[:k]+s+t[k:])
