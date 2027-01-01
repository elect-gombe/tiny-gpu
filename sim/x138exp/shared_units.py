# shared_units.py : in a copy of the source's folder; core_pipe_wide.sv gets a timing model of units shared by the lanes (simulation only). The results are still made and written at once;
# what is modelled: a unit that is taken for K cycles, and results that the warp may use K - 1 cycles later (FP: in the order of issue, a warp)
import re
f='core_pipe_wide.sv'; t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a); t=t.replace(a,b)
r("!(SHLSU && ib_mem[w] && (mem_claim || (SMH != 0 && sm_far[w])));","!(SHLSU && ib_mem[w] && (mem_claim || (SMH != 0 && sm_far[w]))) && !sh_blk[w];")
r("    reg [WB-1:0] last_issue;\n","    reg [WARPS-1:0] sh_blk;\n    reg [WB-1:0] last_issue;\n")
B='''
    // ---- SHARE
    localparam NC = 12; wire [3:0] x_pi = tb.sys.core[0].sys.pbase[5:2];
    integer K [NC-1:0]; integer krb;
    initial begin
        for (int c = 0; c < NC; c = c + 1) K[c] = 1; K[7] = 4; krb = 0;
        void'($value$plusargs("K_M32=%d", K[0])); void'($value$plusargs("K_M16=%d", K[1])); void'($value$plusargs("K_MM=%d", K[2])); void'($value$plusargs("K_ALU=%d", K[3])); void'($value$plusargs("K_INT=%d", K[4]));
        void'($value$plusargs("K_CV=%d", K[5])); void'($value$plusargs("K_PX=%d", K[6])); void'($value$plusargs("K_RCP=%d", K[7])); void'($value$plusargs("K_FM=%d", K[8])); void'($value$plusargs("K_FP=%d", K[9]));
        void'($value$plusargs("K_ADD=%d", K[10])); void'($value$plusargs("K_CVX=%d", K[11])); void'($value$plusargs("RCPB=%d", krb));
    end
    function automatic [NC-1:0] scls(input [IW-1:0] i);
        reg m32, m16, mm, alu, mv, ad; reg [4:0] f; reg n; begin
        f = i[11:7]; n = i[31:28] == OP_NOP;
        m32 = is_i32(i) && (f == I_SHL || f == I_SHR || f == I_MUL || f == I_MULHU);
        m16 = i[31:28] == OP_MUL || (n && (i[11:8] == SUB_MULHU || i[11:8] == SUB_SHL || i[11:8] == SUB_SHR));
        mm = n && (i[11:8] == SUB_MIN || i[11:8] == SUB_MAX);
        ad = mm || i[31:28] == OP_ADD || i[31:28] == OP_SUB || i[31:28] == OP_CMP || (n && i[11:8] == SUB_SHADE) || (is_i32(i) && (f == I_ADD || f == I_SUB || f == I_EQ || f == I_LT || f == I_LTU || f == I_FEQ || f == I_FLT || f == I_FLE || f == I_FSAT));
        alu = m32 || m16 || ad || (n && (i[11:8] == SUB_AND || i[11:8] == SUB_OR)) || (is_i32(i) && (f == I_AND || f == I_OR || f == I_XOR));
        mv = i[31:28] == OP_CONST || (is_i32(i) && (f == I_MOV || f == I_CMOV));
        scls = {1'b0, ad, is_fp(i), is_fmul(i), is_fp(i) && i[31:28] == OP_FCVT && i[11:10] == 2'd3, is_px(i),
                is_fmai(i) || (is_fp(i) && i[31:28] == OP_FCVT && i[11:10] == 2'd1 && !is_px(i)), alu || mv, alu, mm, m16, m32};
        end endfunction
    function automatic integer sext(input [NC-1:0] c); begin sext = 0; for (int i = 0; i < NC; i = i + 1) if (c[i] && (i == 7 ? K[i] - 4 : K[i] - 1) > sext) sext = i == 7 ? K[i] - 4 : K[i] - 1; end endfunction
    integer bc [NC-1:0]; integer bm, brb;                               // cycles for which no more may start; bm: after a multiply, none that is not one; brb: all of the FP unit
    reg [RB+2:0] pq [WARPS-1:0][19:0];                                  // {valid, F, nzp, rd}: [0] is usable in the next cycle
    integer cyc; integer qe [WARPS-1:0][31:0]; reg [4:0] qh [WARPS-1:0], qt [WARPS-1:0]; integer lv [WARPS-1:0][31:0]; integer lst [WARPS-1:0]; reg [4:0] lp [WARPS-1:0];
    integer late [WARPS-1:0];
    always @(*) for (int w = 0; w < WARPS; w = w + 1) begin
        automatic reg [IW-1:0] in = ibuf[w]; automatic reg [NC-1:0] c = scls(ibuf[w]); automatic reg b = 1'b0; automatic reg any = 1'b0; automatic reg wr;
        for (int i = 0; i < NC; i = i + 1) if (c[i] && bc[i] != 0) b = 1'b1;
        if (c[9] && brb != 0) b = 1'b1;
        if (c[9] && !c[8] && bm != 0) b = 1'b1;
        wr = (w_int(in) || w_fp(in) || is_ld(in) || is_tex(in)) && (d_f(in) || !spr(fd(in)));
        for (int d = 0; d < 20; d = d + 1) if (pq[w][d][RB+2]) begin
            any = 1'b1;
            if (ib_rs[w] && s_f(in) == pq[w][d][RB+1] && fs(in) == pq[w][d][RB-1:0] && !pq[w][d][RB]) b = 1'b1;
            if (ib_rt[w] && t_f(in) == pq[w][d][RB+1] && ft(in) == pq[w][d][RB-1:0] && !pq[w][d][RB]) b = 1'b1;
            if (d >= 3 && wr && d_f(in) == pq[w][d][RB+1] && fd(in) == pq[w][d][RB-1:0] && !pq[w][d][RB]) b = 1'b1;
            if (ib_nz[w] && pq[w][d][RB]) b = 1'b1;
        end
        late[w] = 0; for (int i = 0; i < 32; i = i + 1) if (lv[w][i] > cyc) late[w] = late[w] + 1;
        if (ib_wf[w][1:0] != 2'd3 && 32'(sb_fpc[w]) + late[w] > 32'(ib_wf[w][1:0])) b = 1'b1;
        if ((ib_last[w] || ib_syn[w]) && (any || late[w] != 0)) b = 1'b1;
        if (ib_nz[w] && late[w] != 0) b = 1'b1;
        sh_blk[w] = b;
    end
    longint sn [15:0][NC+7:0]; longint sl [15:0][NC+7:0]; integer sf;
    wire [IW-1:0] sin = ibuf[issue_w]; wire [NC-1:0] sic = scls(sin);
    always @(posedge clk) begin
        cyc <= cyc + 1;
        for (int i = 0; i < NC; i = i + 1) if (bc[i] != 0) bc[i] <= bc[i] - 1;
        if (bm != 0) bm <= bm - 1; if (brb != 0) brb <= brb - 1;
        for (int w = 0; w < WARPS; w = w + 1) begin
            automatic reg iw = issue_fire && issue_w == WB'(w); automatic integer e = sext(sic);
            for (int d = 0; d < 19; d = d + 1) pq[w][d] <= pq[w][d+1]; pq[w][19] <= '0;
            if (iw && !is_ldc_f(sin) && (sic[3] || sic[4] || w_int(sin)) && (sin[31:28] == OP_CMP || d_f(sin) || !spr(fd(sin)))) pq[w][2+e] <= {1'b1, d_f(sin), sin[31:28] == OP_CMP, fd(sin)};
            if (iw && sic[9]) begin qe[w][qh[w]] <= e; qh[w] <= qh[w] + 5'd1; end
            begin automatic reg [4:0] h = qt[w], p = lp[w]; automatic integer l = lst[w];
                for (int j = 0; j < 2; j = j + 1) if (j == 0 ? xi_v && xi_w == WB'(w) : fp_done && fp_done_w == WB'(w)) begin
                    if (h == qh[w]) $display("ERROR share: an FP result without its issue");
                    if (cyc + 1 + qe[w][h] > l) l = cyc + 1 + qe[w][h];
                    lv[w][p] <= l; p = p + 5'd1; h = h + 5'd1;
                end
                qt[w] <= h; lp[w] <= p; lst[w] <= l;
            end
        end
        if (issue_fire) begin
            for (int i = 0; i < NC; i = i + 1) if (sic[i]) bc[i] <= i == 7 ? K[i] : K[i] - 1;
            if (sic[7] && krb != 0) brb <= K[7];
            if (sic[8]) bm <= 3 + sext(sic);
            for (int i = 0; i < NC; i = i + 1) if (sic[i]) begin sn[x_pi][i] = sn[x_pi][i] + 1; sl[x_pi][i] = sl[x_pi][i] + $countones(am[issue_w]); end
            sn[x_pi][NC] = sn[x_pi][NC] + 1;
            if (sin[31:28] == OP_FCVT && sin[11:10] == 2'd0) sn[x_pi][NC+1] = sn[x_pi][NC+1] + 1;
            if (sin[31:28] == OP_FCMP) sn[x_pi][NC+2] = sn[x_pi][NC+2] + 1;
            if (is_i32(sin) && (sin[11:7] == I_SHL || sin[11:7] == I_SHR)) sn[x_pi][NC+3] = sn[x_pi][NC+3] + 1;
            if (sin[31:28] == OP_NOP && (sin[11:8] == SUB_SHL || sin[11:8] == SUB_SHR)) sn[x_pi][NC+4] = sn[x_pi][NC+4] + 1;
            if (is_i32(sin) && sin[11:7] == I_MULHU) sn[x_pi][NC+5] = sn[x_pi][NC+5] + 1;
            if (sin[31:28] == OP_NOP && sin[11:8] == SUB_SHADE) sn[x_pi][NC+6] = sn[x_pi][NC+6] + 1;
            if (sin[31:28] == OP_FCVT && sin[11:10] == 2'd1 && is_px(sin)) sn[x_pi][NC+7] = sn[x_pi][NC+7] + 1;
        end
        if (rst_q) begin cyc <= 0; bm <= 0; brb <= 0; for (int i = 0; i < NC; i = i + 1) bc[i] <= 0; for (int w = 0; w < WARPS; w = w + 1) begin qh[w] <= 0; qt[w] <= 0; lp[w] <= 0; lst[w] <= 0; for (int i = 0; i < 32; i = i + 1) lv[w][i] <= 0; for (int d = 0; d < 20; d = d + 1) pq[w][d] <= '0; end end
    end
    final begin sf = $fopen("share.txt", "w"); for (int p = 0; p < 16; p = p + 1) if (sn[p][NC] != 0) begin $fwrite(sf, "%0d", p); for (int i = 0; i < NC + 8; i = i + 1) $fwrite(sf, " %0d", sn[p][i]); $fwrite(sf, " |"); for (int i = 0; i < NC; i = i + 1) $fwrite(sf, " %0d", sl[p][i]); $fwrite(sf, "\\n"); end $fclose(sf); end
'''
k=t.index('\nendmodule',t.index('module core_pipe_wide #('))
t=t[:k]+B+t[k:]; open(f,'w',newline='').write(t)
