# why no warp runs while a picture is drawn: band_ctl's state and what the walk of the list does
t=open('tb.v',newline='').read(); R='sys.core[0].sys.gpu_instance.cores[0].rast.raster_instance'; B=R+'.bandc.ctl'; C='sys.core[0].sys.gpu_instance.cores[0].wide.core_instance'
p='''
    integer tzq_dr = -1, tzq_tl = 0, tzq_f, tzq_i, tzq_r, tzq_s; integer tzq_c [0:3][0:9]; integer tzq_t = 0, tzq_h = 0, tzq_wd = 0, tzq_hit = 0, tzq_br = 0, tzq_skp = 0, tzq_rn = 0, tzq_rec = 0, tzq_tot = 0; reg tzq_o = 0; reg [7:0] tzq_tile = 8'hff;
    initial begin tzq_f = $fopen("tz.txt","w"); for (tzq_i = 0; tzq_i < 4; tzq_i = tzq_i + 1) for (tzq_r = 0; tzq_r < 10; tzq_r = tzq_r + 1) tzq_c[tzq_i][tzq_r] = 0; end
    always @(posedge clk) if (!rst) begin
        tzq_o <= @R.render_busy;
        if (@R.render_busy) begin
            tzq_tot = tzq_tot + 1;
            if (@B.c_rd_valid[4]) tzq_wd = tzq_wd + 1;
            if (@B.yq_t && @B.yq_hit && !@B.hq_full) tzq_hit = tzq_hit + 1;
            if (@B.y_req && @B.c_ack[4]) tzq_br = tzq_br + 1;
            if (@B.c2_req && @B.c_ack[1]) tzq_rec = tzq_rec + 1;
            if ($countones(@C.running) == 0) begin
                // what the list's side waits for
                tzq_r = @B.w_first ? 0 : @B.hq_full ? 1 : @B.ybusy ? (@B.c_rd_valid[4] || @B.yq_v ? 2 : 3) : @B.sk_v || @B.sk_p ? 4 : 5;
                if (@B.sel_v && !@B.hq_end || @B.c2_req || @B.nf != 0) tzq_r = 6;       // a record is known and on its way
                if (@B.nc != 0 || @B.p1_v || @B.tri_pend || @B.tri_go || !@B.pipe_idle) tzq_r = 7;   // triangles in the walker, quads waiting
                tzq_s = @B.rs == 5'd10 ? 0 : @B.rs == 5'd2 ? 1 : @B.rs == 5'd6 ? 2 : 3;
                tzq_c[tzq_s][tzq_r] = tzq_c[tzq_s][tzq_r] + 1;
                if (@B.rs == 5'd10) tzq_t = tzq_t + 1;
            end
            if ({@B.b_ty, @B.b_tx} != tzq_tile) begin $fwrite(tzq_f, "T %0d %0d %0d\\n", tzq_tile, tzq_t, tzq_tot); tzq_t = 0; tzq_tile = {@B.b_ty, @B.b_tx}; end
        end
        if (tzq_o && !@R.render_busy) begin $fwrite(tzq_f, "DRAW cycles %0d pairs %0d words %0d bursts %0d hits %0d records %0d\\n", tzq_tot, @B.next_id, tzq_wd, tzq_br, tzq_hit, tzq_rec);
            for (tzq_i = 0; tzq_i < 4; tzq_i = tzq_i + 1) begin $fwrite(tzq_f, "S%0d", tzq_i); for (tzq_r = 0; tzq_r < 8; tzq_r = tzq_r + 1) begin $fwrite(tzq_f, " %0d", tzq_c[tzq_i][tzq_r]); tzq_c[tzq_i][tzq_r] = 0; end $fwrite(tzq_f, "\\n"); end
            $fflush(tzq_f); tzq_tot = 0; tzq_wd = 0; tzq_hit = 0; tzq_br = 0; tzq_rec = 0; end
    end
'''.replace('@R',R).replace('@C',C).replace('@B',B)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
