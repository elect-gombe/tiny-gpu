# mulshare.py : in a copy of the source's folder; core_pipe_wide.sv gets a timing model (simulation only) of one multiplier a lane for integers and FP.
# +MS=1 switches it on. +MOFF: cycles after EXEC at which an integer multiply or shift is in the multiplier (FMUL: 1). +KS, +KL, +KH: passes of a 32-bit shift, of MUL, of MULHU (16-bit ones: one).
# The results are still made and written at once; what is modelled: the multiplier taken, the integer write port taken later, the warp waiting for the result
f='core_pipe_wide.sv'; t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a); t=t.replace(a,b)
r("!(SHLSU && ib_mem[w] && (mem_claim || (SMH != 0 && sm_far[w])));","!(SHLSU && ib_mem[w] && (mem_claim || (SMH != 0 && sm_far[w]))) && !sh_blk[w];")
r("    reg [WB-1:0] last_issue;\n","    reg [WARPS-1:0] sh_blk;\n    reg [WB-1:0] last_issue;\n")
B='''
    // ---- one multiplier for integers and FP
    wire [3:0] x_pi = tb.sys.core[0].sys.pbase[5:2]; integer MS, MOFF, KS, KL, KH;
    initial begin MS = 0; MOFF = 0; KS = 1; KL = 1; KH = 1; void'($value$plusargs("MS=%d", MS)); void'($value$plusargs("MOFF=%d", MOFF)); void'($value$plusargs("KS=%d", KS)); void'($value$plusargs("KL=%d", KL)); void'($value$plusargs("KH=%d", KH)); end
    function automatic integer mps(input [IW-1:0] i);      // passes, 0: no integer multiply or shift
        reg [4:0] f; reg n; begin f = i[11:7]; n = i[31:28] == OP_NOP; mps = 0;
        if (is_i32(i)) begin if (f == I_SHL || f == I_SHR) mps = KS; else if (f == I_MUL) mps = KL; else if (f == I_MULHU) mps = KH; end
        else if (i[31:28] == OP_MUL || (n && (i[11:8] == SUB_MULHU || i[11:8] == SUB_SHL || i[11:8] == SUB_SHR))) mps = 1; end endfunction
    reg [15:0] mr, wp; reg [RB+2:0] pq [WARPS-1:0][11:0];      // [k]: the multiplier, the integer write port in k cycles; pq: results on their way {valid, F, nzp, rd}, [0] usable in the next cycle
    wire [WARPS-1:0] xbm, xbw, xbf, xbd;
    for (genvar w = 0; w < WARPS; w = w + 1) begin : msh
        wire [IW-1:0] in = ibuf[w]; integer p, e; reg bm, bw, bf, bd;
        always @(*) begin
            p = mps(in); e = MOFF + p - 1; bm = 0; bw = 0; bf = 0; bd = 0;
            if (p != 0) begin for (int i = 0; i < p; i = i + 1) if (mr[2+MOFF+i]) bm = 1; if (wp[3+e]) bw = 1; end
            else if (w_int(in) && !is_fp(in) && !is_ld(in) && !is_tex(in) && wp[3]) bw = 1;
            if (ib_fmul[w] && mr[3]) bf = 1;
            for (int d = 0; d < 12; d = d + 1) if (pq[w][d][RB+2]) begin
                if (ib_rs[w] && s_f(in) == pq[w][d][RB+1] && fs(in) == pq[w][d][RB-1:0]) bd = 1;
                if (ib_rt[w] && t_f(in) == pq[w][d][RB+1] && ft(in) == pq[w][d][RB-1:0]) bd = 1;
                if (d >= 3 && (w_int(in) || w_fp(in) || is_ld(in) || is_tex(in)) && d_f(in) == pq[w][d][RB+1] && fd(in) == pq[w][d][RB-1:0]) bd = 1;
                if (ib_last[w] || ib_syn[w]) bd = 1;
            end
        end
        always @(*) sh_blk[w] = MS != 0 && (bm || bw || bf || bd);
        assign xbm[w] = bm, xbw[w] = bw, xbf[w] = bf, xbd[w] = bd;
    end
    longint sn [15:0][11:0]; integer sf; wire [IW-1:0] sin = ibuf[issue_w]; wire sfm = |(iss_oh & ib_fmul);
    always @(posedge clk) begin
        automatic integer p = issue_fire ? mps(sin) : 0, e = MOFF + p - 1; automatic reg [15:0] m = mr, q = wp;
        if (p != 0) begin for (int i = 0; i < p; i = i + 1) m[2+MOFF+i] = 1; q[3+e] = 1; end
        if (issue_fire && sfm) m[3] = 1;
        if (issue_fire && p != 0 && sfm) $display("ERROR mulshare: both");
        mr <= rst_q ? '0 : m >> 1; wp <= rst_q ? '0 : q >> 1;
        for (int w = 0; w < WARPS; w = w + 1) begin
            for (int d = 0; d < 11; d = d + 1) pq[w][d] <= pq[w][d+1]; pq[w][11] <= '0;
            if (p != 0 && MS != 0 && issue_w == WB'(w) && e > 0) pq[w][2+e] <= {1'b1, d_f(sin), 1'b0, fd(sin)};
            if (rst_q) for (int d = 0; d < 12; d = d + 1) pq[w][d] <= '0;
        end
        if (issue_fire) begin
            sn[x_pi][0]++; if (sfm) sn[x_pi][1]++;
            if (is_i32(sin) && (sin[11:7] == I_SHL || sin[11:7] == I_SHR)) sn[x_pi][2]++; else if (is_i32(sin) && sin[11:7] == I_MUL) sn[x_pi][3]++; else if (is_i32(sin) && sin[11:7] == I_MULHU) sn[x_pi][4]++;
            else if (sin[31:28] == OP_MUL) sn[x_pi][5]++; else if (p != 0) sn[x_pi][6]++;
        end else if (!rst_q && |sh_blk) sn[x_pi][7]++;
    end
    final begin sf = $fopen("mul.txt", "w"); for (int p = 0; p < 16; p = p + 1) if (sn[p][0] != 0) begin $fwrite(sf, "%0d", p); for (int i = 0; i < 8; i = i + 1) $fwrite(sf, " %0d", sn[p][i]); $fwrite(sf, "\\n"); end $fclose(sf); end
'''
k=t.index('\nendmodule',t.index('module core_pipe_wide #('))
t=t[:k]+B+t[k:]; open(f,'w',newline='').write(t)
