# every quad that reaches the pixel PX, PY: the scanner's (Z) and the warps' (E), with the pair's number
import os
t=open('tb.v',newline='').read(); R='sys.core[0].sys.gpu_instance.cores[0].rast.raster_instance'; B=R+'.bandc.ctl'
p='''
    localparam PX = 200, PY = 422; integer pf, pq, pw, pr; reg [15:0] idq [0:255]; reg [7:0] iw, ir; reg [15:0] ids [0:31]; reg [7:0] tw [0:7]; reg pe; reg [2:0] pew; initial begin pf = $fopen("pix.txt", "w"); iw = 0; ir = 0; pe = 0; end
    always @(posedge clk) begin
        if (!@R.render_busy) begin iw <= 0; ir <= 0; end
        else begin
            if (@B.f_go) begin idq[iw] <= @B.cur_tri; iw <= iw + 8'd1; end
            if (@R.rec_got) begin ids[@R.pslot[5:1]] <= idq[ir]; ir <= ir + 8'd1; end
        end
        if (@R.accept) tw[@R.free_w] <= {@B.b_ty, @B.b_tx};
        if (|@R.zq_v2 && @B.b_tx == PX / 64 && @B.b_ty == PY / 64) for (pq = 0; pq < 2; pq = pq + 1)
            if (@R.zq_v2[pq] && 6'(@R.qy) >> 1 == (PY % 64) / 2 && 6'(@R.qx[pq]) >> 1 == (PX % 64) / 2)
                $fwrite(pf, "Z %0d pair %0d second %0d cover %b quad z %0d hidden %b old %0d\\n", cycles, ids[@R.q_slot[5:1]], @R.q_slot[0], @R.covq[pq], @R.q_z, @R.q_hid[pq], pq == 0 ? @R.ez_rd[0][(PY % 2) * 2 + PX % 2] : @R.ez_rd[1][(PY % 2) * 2 + PX % 2]);
        pe <= @R.emit_pre; pew <= @R.emit_pre_w;
        if (pe && tw[pew] == {4'(PY / 64), 4'(PX / 64)}) for (pq = 0; pq < 4; pq = pq + 1) if (6'(@R.ey[pq]) >> 1 == (PY % 64) / 2 && 6'(@R.ex[pq]) >> 1 == (PX % 64) / 2)
            $fwrite(pf, "E %0d warp %0d quad %0d pair %0d second %0d mask %b z %0d colour %h\\n", cycles, pew, pq, ids[@R.wt_slot[(pew*4+pq)*6+1 +: 5]], @R.wt_slot[(pew*4+pq)*6], @R.em[4*pq +: 4], @R.emit_z[4*pq + (PY % 2) * 2 + PX % 2], @R.emit_color[4*pq + (PY % 2) * 2 + PX % 2]);
    end
'''.replace('@R',R).replace('@B',B)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
