# ins.py TB.v T : adds the recorder (a line every 512 cycles) to a bench
import sys
f=sys.argv[1]; T=int(sys.argv[2]); t=open(f,newline='').read().replace('\r','')
S='sys.core[0].sys'; K=S+'.gpu_instance.cores[0].wide.core_instance'; R=S+'.gpu_instance.cores[0].rast.raster_instance'; D=S+'.dmem'
s='''
    // ---- recorder: cyc stage | c[..]
    if (1) begin : rec localparam TT = '''+str(T)+''', NC = 64; integer c [0:NC-1]; integer pn, nl; integer pw [0:31]; integer rf, rs, rsd, rc, rk, rw_, nm, nt, ne, nf, np, no, nr, rl; reg [63:0] ri;
    initial begin rf = $fopen("rec.txt", "w"); rsd = -9; rc = 0; for (rk = 0; rk < NC; rk = rk + 1) c[rk] = 0; end
    always @(posedge clk) if (!rst) begin
        rs = @S.l_busy ? ((@S.ctl_start && !@S.g_done) ? 16 + int'(@S.pbase) : 2) : rbusy ? 3 : 0;
        if (rsd != -9 && (rs != rsd || rc == 512)) begin $fwrite(rf, "%0d %0d %0d", cycles, rsd, rc); for (rk = 0; rk < NC; rk = rk + 1) begin $fwrite(rf, " %0d", c[rk]); c[rk] = 0; end $fwrite(rf, "\\n"); rc = 0; end
        rsd = rs; rc = rc + 1;
        // warps and their threads
        nr = 0; rl = 0; nm = 0; nt = 0; ne = 0; nf = 0; np = 0; no = 0;
        for (rk = 0; rk < 8; rk = rk + 1) if (@K.running[rk]) begin
            nr = nr + 1; rl = rl + $countones(@K.am[rk]);
            if (!(@K.ibuf_valid[rk] && @K.ib_pc[rk])) nf = nf + 1;
            else if (@K.sb_tex[rk] && !@K.can_issue[rk] || @K.can_issue[rk] && @K.ib_tex[rk]) nt = nt + 1;
            else if (@K.can_issue[rk] && @K.ib_emit[rk]) ne = ne + 1;
            else if (@K.st_mem[rk] || @K.can_issue[rk] && @K.ib_mem[rk]) nm = nm + 1;
            else if (@K.st_fpw[rk] || @K.can_issue[rk] && @K.ib_fp[rk]) np = np + 1;
            else no = no + 1;
        end
        c[0] = c[0] + nr; c[1] = c[1] + rl; if (nr == 8) c[2] = c[2] + 1; if (nr == 0) c[3] = c[3] + 1;
        // the instruction that goes: what it is, its threads
        if (@K.issue_fire) begin
            ri = @K.ibuf[@K.issue_w]; rl = $countones(@K.am[@K.issue_w]);
            case (ri[31:28])
                4'hA, 4'hB: rk = 0; 4'hC: rk = 1; 4'hD, 4'hE: rk = 2;
                4'h2, 4'h3, 4'h4: rk = 3; 4'h5: rk = 4; 4'h7, 4'h8: rk = 5; 4'h1, 4'hF: rk = 8; 4'h9: rk = 9;
                4'h0: case (ri[11:8]) 4'd1: rk = 6; 4'd2: rk = 7; 4'd5, 4'd6, 4'd8: rk = 4; 4'd9: rk = 9; default: rk = 3; endcase
                4'h6: case (ri[11:7]) 5'd17, 5'd18: rk = 5; 5'd19, 5'd13: rk = 9; 5'd20, 5'd21, 5'd22: rk = 8; 5'd5, 5'd6, 5'd7, 5'd8: rk = 4; default: rk = 3; endcase
                default: rk = 3; endcase
            c[4 + rk] = c[4 + rk] + 1; c[14 + rk] = c[14 + rk] + rl;
        end else begin       // nobody goes: what most of the warps wait for
            rk = nr == 0 ? 6 : (nm >= nt && nm >= ne && nm >= np && nm >= nf && nm >= no) ? 0 : (nt >= ne && nt >= np && nt >= nf && nt >= no) ? 1 : (ne >= np && ne >= nf && ne >= no) ? 2 : (np >= nf && np >= no) ? 3 : nf >= no ? 4 : 5;
            c[24 + rk] = c[24 + rk] + 1;
        end
        // units: memory pipe, cache answers, shared, vertex memory (cycles), lanes answered
        if (@K.shlsu.q_v) c[31] = c[31] + 1;
        if (|(@D.c_rr | @D.c_wr)) c[32] = c[32] + 1; if (@D.sq_v) c[33] = c[33] + 1; if (|@D.vq_g) c[34] = c[34] + 1; c[35] = c[35] + $countones(@D.rr | @D.wr);
        if (`CBUSY) c[36] = c[36] + 1;
        // drawing: tile walk, depth test, texture cache has work / answers, ROP works, tile goes out, warps filled: quads, pixels
        if (@R.scanning) c[37] = c[37] + 1; if (@R.z_go) c[38] = c[38] + 1; if (@R.tc_busy) c[39] = c[39] + 1; if (|@R.c_dv) c[40] = c[40] + 1;
        if (@R.rop_v) c[41] = c[41] + 1; if (@R.bandc.ctl.fl_busy) c[42] = c[42] + 1; if (@R.tc_acc) begin c[43] = c[43] + 1; c[44] = c[44] + 32'(@R.tc_aq); c[45] = c[45] + 32'(@R.tc_ap); end
        // memory: beats of 128 bits each way
        if (|(xv[13:0] & 14'b11011010001110)) c[46] = c[46] + 1; if (|(xn[13:0] & 14'b11011010001110)) c[47] = c[47] + 1;
        if (|xq) c[48] = c[48] + 1; if (nr >= 4) c[49] = c[49] + 1;
        c[50] = c[50] + nm; c[51] = c[51] + nt; c[52] = c[52] + ne; c[53] = c[53] + np; c[54] = c[54] + nf; c[55] = c[55] + no;
        if (|@K.start) c[56] = c[56] + 1;
        // covered pixels, counted here (tc_ap is set with = and comes a cycle early); then at each issue while drawing
        if (@R.accept) begin pn = 0; for (rk = 0; rk < TT / 4; rk = rk + 1) if (rk < int'(@R.q_tk)) pn = pn + $countones(@R.qh[rk][2*@R.CB +: 4]); pw[@R.free_w] = pn; c[57] = c[57] + pn; c[58] = c[58] + 1; c[59] = c[59] + int'(@R.q_tk); end
        if (@K.issue_fire && rs == 3) c[60] = c[60] + pw[@K.issue_w];
        for (rk = 0; rk < 14; rk = rk + 1) if (xv[rk] || xn[rk]) c[61] = c[61] + 1;
        if (@K.issue_fire && nr > 0) begin nl = 0; for (rk = 0; rk < 8; rk = rk + 1) if (@K.iss_rdy[rk] && !@K.iss_oh[rk]) nl = nl + 1; c[62] = c[62] + nl; if (nl > 0) c[63] = c[63] + 1; end
    end
    end
'''.replace('@S',S).replace('@K',K).replace('@R',R).replace('@D',D)
k=t.index('endmodule\nmodule memarr'); t=t[:k]+s+t[k:]
open(f,'w',newline='').write(t)
