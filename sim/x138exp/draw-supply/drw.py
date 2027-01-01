# drw.py TB : while drawing and no warp runs: what the tile control and the walker do
import sys
f=sys.argv[1]; t=open(f,newline='').read().replace('\r',''); S='sys.core[0].sys'; K=S+'.gpu_instance.cores[0].wide.core_instance'; R=S+'.gpu_instance.cores[0].rast.raster_instance'
s='''
    if (1) begin : drw integer h [0:1023]; integer i, k, run, tl, hr [0:15], ht [0:15], lo; reg [4:0] rq; 
    initial begin for (i = 0; i < 1024; i = i + 1) h[i] = 0; for (i = 0; i < 16; i = i + 1) begin hr[i] = 0; ht[i] = 0; end run = 0; tl = 0; lo = 0; end
    always @(posedge clk) if (!rst && !@S.l_busy && rbusy) begin
        rq <= @R.bandc.ctl.rs; if (@R.bandc.ctl.rs == 5'd10 && rq != 5'd10) tl = tl + 1;
        if (!(|@K.running)) begin
            k = {22'd0, @R.q_any_, @R.bandc.ctl.fl_pend, @R.bandc.ctl.fl_busy, @R.scanning, @R.bandc.ctl.hq_any, @R.bandc.ctl.rs}; h[k] = h[k] + 1; run = run + 1;
        end else if (run != 0) begin i = $clog2(run + 1) ; hr[i] = hr[i] + 1; ht[i] = ht[i] + run; run = 0; end
        if ($countones(@K.running) < 8) lo = lo + 1;
    end
    final begin $display("DRW tiles %0d, cycles with a free warp %0d", tl, lo); for (i = 0; i < 1024; i = i + 1) if (h[i] > 200) $display("DRW rs %0d hq_any %0d scan %0d fl_busy %0d fl_pend %0d quads %0d : %0d", i % 32, i / 32 % 2, i / 64 % 2, i / 128 % 2, i / 256 % 2, i / 512, h[i]); for (i = 0; i < 16; i = i + 1) if (hr[i] != 0) $display("DRW run < %0d: %0d times, %0d cycles", 1 << i, hr[i], ht[i]); end
    end
'''.replace('@R.q_any_','(|'+R+'.q_tk)').replace('@S',S).replace('@K',K).replace('@R',R)
k=t.index('endmodule\nmodule memarr'); open(f,'w',newline='').write(t[:k]+s+t[k:])
