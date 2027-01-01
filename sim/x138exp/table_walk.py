t=open('tb.v',newline='').read(); R='sys.core[0].sys.gpu_instance.cores[0].rast.raster_instance'; B=R+'.bandc.ctl'; C='sys.core[0].sys.gpu_instance.cores[0].wide.core_instance'
p='''
    integer yw [0:31]; integer yi, yk; initial for (yi = 0; yi < 32; yi = yi + 1) yw[yi] = 0;
    always @(posedge clk) if (@R.render_busy) begin
        yk = @B.c_rd_valid[4] ? 1 : @B.ybusy ? 2 : @B.w_go && @B.sk_chk && @B.wtri != @B.wn ? 3 : @B.w_go && @B.wtri == @B.wn ? 4 : @B.w_go ? 5 : @B.wrun ? 6 : 7;
        yw[yk] = yw[yk] + 1; yw[0] = yw[0] + 1;
        if (@C.running == 0 && !@R.scanning && !@R.wf_any && !@R.qf_any && !@R.pl_busy && !@R.tri_pend && @B.nc == 0 && @B.nf == 0) begin if (@B.rs == 10) yw[8+yk] = yw[8+yk] + 1; if (@B.rs == 2) yw[16+yk] = yw[16+yk] + 1; end
        if (@B.y_req && @B.c_ack[4]) yw[24] = yw[24] + 1; if (@B.yq_t && @B.yq_hit && !@B.hq_full) yw[25] = yw[25] + 1; if (@B.yq_t && !(@B.yq_hit && @B.hq_full)) yw[26] = yw[26] + 1; if (@B.w_end && !@B.hq_full) yw[27] = yw[27] + 1;
    end
    final begin $write("YWALK"); for (yi = 0; yi < 32; yi = yi + 1) $write(" %0d", yw[yi]); $write("\\n"); end
'''.replace('@R',R).replace('@B',B).replace('@C',C)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
