# walker's cycles: w scanning and a window comes / none / held up, split by warps running or not
t=open('tb.v',newline='').read(); R='sys.core[0].sys.gpu_instance.cores[0].rast.raster_instance'; C='sys.core[0].sys.gpu_instance.cores[0].wide.core_instance'
p='''
    integer wk [0:1][0:7]; integer wa, wb; initial for (wa = 0; wa < 2; wa = wa + 1) for (wb = 0; wb < 8; wb = wb + 1) wk[wa][wb] = 0; reg [31:0] wtri = 0, wwin = 0, wz = 0, wkill = 0; reg [15:0] wsl = 16'hffff;
    always @(posedge clk) if (!rst && @R.render_busy) begin wa = @C.running == 0 ? 0 : 1;
        wb = @R.scanning ? (@R.wf_n >= 3'd4 ? 0 : @R.wp_v ? 1 : 2) : @R.tri_busy ? 3 : (@R.wh_v || @R.zq_v || |@R.qt || @R.qf_any) ? 4 : @R.bandc.ctl.rs == 2 ? 5 : 6;
        wk[wa][wb] = wk[wa][wb] + 1; if (@R.wh_v && !@R.z_go) wk[wa][7] = wk[wa][7] + 1;
        if (@R.scanning && 16'(@R.s_slot) != wsl) wtri = wtri + 1; wsl = @R.scanning ? 16'(@R.s_slot) : 16'hffff; if (@R.w_pop) wwin = wwin + 1; if (@R.z_go) wz = wz + $countones(@R.z_go2);  end
    final begin for (wa = 0; wa < 2; wa = wa + 1) begin $write("WALK %0d", wa); for (wb = 0; wb < 8; wb = wb + 1) $write(" %0d", wk[wa][wb]); $write("\\n"); end $display("WALKN tri %0d windows %0d quads tested %0d", wtri, wwin, wz); end
'''.replace('@R',R).replace('@C',C)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
