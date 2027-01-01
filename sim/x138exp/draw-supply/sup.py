# sup.py TB : while drawing and a warp is free: what stands between it and its quads (the first that holds), by how many warps run
import sys
f=sys.argv[1]; t=open(f,newline='').read().replace('\r',''); S='sys.core[0].sys'; K=S+'.gpu_instance.cores[0].wide.core_instance'; R=S+'.gpu_instance.cores[0].rast.raster_instance'; B=R+'.bandc.ctl'
s='''
    if (1) begin : sup integer h [0:127]; integer i, k, n, tot; initial begin for (i = 0; i < 128; i = i + 1) h[i] = 0; tot = 0; end
    always @(posedge clk) if (!rst && !@S.l_busy && rbusy) begin tot = tot + 1; n = $countones(@K.running);
        if (n < 8 && !@R.accept) begin
            k = @B.rs != 5'd2 ? (@B.rs == 5'd6 ? 10 : @B.rs == 5'd8 ? 11 : 12) : @R.qf_any || @R.mg_any ? 0 : @R.pl_busy ? 1 : @R.zq_v ? 2 : @R.scanning ? 3 : (@R.wf_any || @R.wp_v) ? 4 : @R.tri_busy ? 5 : @B.nc != 0 ? 6 : @B.nf != 0 || @B.c2_req ? 7 : !@B.hq_any ? 8 : !@B.hq_end ? 9 : 13;
            h[k * 8 + n] = h[k * 8 + n] + 1;
        end end
    final begin $display("SUP drawing %0d", tot); for (i = 0; i < 14; i = i + 1) $display("SUP %0d: %0d %0d %0d %0d %0d %0d %0d %0d", i, h[i*8], h[i*8+1], h[i*8+2], h[i*8+3], h[i*8+4], h[i*8+5], h[i*8+6], h[i*8+7]); end
    end
'''.replace('@S',S).replace('@K',K).replace('@R',R).replace('@B',B)
k=t.index('endmodule\nmodule memarr'); open(f,'w',newline='').write(t[:k]+s+t[k:])
