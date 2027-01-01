# dcm.py FILE RULE NBK BLOCK NM NV GAP: replaces dcache_dp by a model for experiments (simulation only). RULE 0: one word a cycle; 1: one beat (128 bits);
# 4: two halves of a beat, an address each, turned; 2: NBK banks by the word's low bits; 3: NBK banks, turned from line to line. BLOCK 1: a miss holds all up (the core as it is)
import sys
f=sys.argv[1]; R,NBK,BL,NM,NV,GAP=sys.argv[2:8]; t=open(f,newline='').read().replace('\r','')
h=t[t.index('module dcache_dp #('):t.index(');\n',t.index('input wire m_rd_valid, input wire [(32<<RW)-1:0] m_rdata'))+3]
h=h.replace("parameter WNR = 1 ","parameter WNR = 1, parameter RULE = %s, parameter NBK = %s, parameter BLOCK = %s, parameter NM = %s, parameter NV = %s, parameter GAP = %s "%(R,NBK,BL,NM,NV,GAP),1); assert 'RULE' in h
b='''
    reg rst_q; always @(posedge clk) rst_q <= reset;
    localparam TW = MA - LW - IX, S_RUN = 3'd0, S_SWEEP = 3'd3, S_CLR = 3'd4, B = 1 << RW, LN = 1 << IX;
    localparam MB = (NM > 1) ? $clog2(NM) : 1, VB = (NV > 1) ? $clog2(NV) : 1, BB = $clog2(NBK);
    reg [2:0] st;
    function automatic [MA-1:0] rb(input [17:0] a, input [MA-1:0] b0, b1, b2, b3); case (a[17:16]) 2'd0: rb = a[15] ? b1 : b0; 2'd1: rb = b1; 2'd2: rb = b2; default: rb = b3; endcase endfunction
    wire [MA:0] fa [CH-1:0];
    for (genvar c = 0; c < CH; c = c + 1) begin : na
        wire [AW-1:0] a1 = rv[c] ? ra[c] : wa[c]; wire [MA+1:0] x = (MA+2)'(a1); wire f = (AW > 18) && (x[MA+1] || x[22]);
        wire [MA-16:0] xh; if (MA > 21) begin : wd assign xh = {x[MA:23], x[22] && x[MA+1], x[21:16]}; end else begin : nw assign xh = x[MA:16]; end
        assign fa[c] = {(f ? MA'(0) : rb(x[17:0], base, base1, base2, base3)) + {f ? xh : (MA-15)'(0), (f || x[17:16] != 2'd0) & x[15], x[14:1]}, x[0]};
    end
    // memories
    reg [TW-1:0] tt [0:LN-1]; reg tv [0:LN-1], td [0:LN-1], tp [0:LN-1]; reg [31:0] dm [0:LN*(1<<LW)-1]; reg [1:0] mk [0:LN*(1<<LW)-1];
    // 0, 1: which lanes go together
    reg s1v, s1w; reg [CH-1:0] s1m; reg [MA:0] s1a [CH-1:0]; reg [31:0] s1d [CH-1:0]; reg [CH-1:0] s1e;
    reg v2, w2; reg [CH-1:0] m2, e2; reg [MA:0] a2 [CH-1:0]; reg [31:0] d2 [CH-1:0];
    reg [CH-1:0] rm; reg rm_sp; reg [3:0] rm_id; wire [NM-1:0] mbusy; reg gapq, ran;
    wire [CH-1:0] ask = (rv | wv) & ~(rr | wr | rm) & ~({CH{s1v}} & s1m) & ~({CH{v2}} & m2);
    wire sw = !(|(ask & rv)), dir = !s1v && !v2 && !ran;
    reg [CH-1:0] sel; reg [NBK-1:0] bu; reg [MA-1:0] bw [NBK-1:0]; reg [BB-1:0] bi; reg [MA-1:0] w_, fw0; reg fs;
    always @(*) begin
        sel = '0; bu = '0; fs = 1'b0; fw0 = '0; bi = '0; w_ = '0; for (int i = 0; i < NBK; i = i + 1) bw[i] = '0;
        for (int c = 0; c < CH; c = c + 1) if (ask[c] && (sw ? wv[c] : rv[c])) begin
            w_ = fa[c][MA:1]; bi = RULE == 0 ? '0 : RULE == 4 ? BB'({w_[1] ^ w_[LW], w_[0]}) : RULE == 3 ? BB'(w_ ^ (w_ >> LW)) : BB'(w_); if (!fs) begin fs = 1'b1; fw0 = w_; end
            if ((RULE != 1 || w_[MA-1:2] == fw0[MA-1:2]) && !(RULE == 4 && bu[bi ^ BB'(1)] && bw[bi ^ BB'(1)][MA-1:1] != w_[MA-1:1])) begin
                if (!bu[bi]) begin bu[bi] = 1'b1; bw[bi] = w_; sel[c] = 1'b1; end else if (!sw && bw[bi] == w_) sel[c] = 1'b1;
            end
        end
    end
    // 2
    reg [NM-1:0] qv, qd, ql, qpt, qc, qr, kp, qs, qf; reg [IX-1:0] qi [NM-1:0]; reg [TW-1:0] qo [NM-1:0], qn [NM-1:0]; reg [9:0] kt;
    reg [MB-1:0] ha, hc, hr, lq [NM-1:0], lw, lr; wire [MB-1:0] hfi = lq[lr]; assign mbusy = qv;
    function automatic [MB-1:0] nx(input [MB-1:0] x); nx = (x == MB'(NM - 1)) ? '0 : x + 1'b1; endfunction
    function automatic [VB-1:0] nxv(input [VB-1:0] x); nxv = (x == VB'(NV - 1)) ? '0 : x + 1'b1; endfunction
    reg [MB-1:0] cmi; reg cmv; always @(*) begin cmi = '0; cmv = 1'b0; for (int m = 0; m < NM; m = m + 1) if (qv[m] && qf[m]) begin cmv = 1'b1; cmi = MB'(m); end end
    wire cm = cmv && st != S_CLR; reg wcl, pfl, pin;
    wire run2 = v2 && st == S_RUN && !cm && !(w2 && wcl);
    reg [CH-1:0] h, hl, fm, ims; reg [LN-1:0] hs; reg fv, im, km; reg [3:0] imi, kmi; reg [IX-1:0] fx; reg [TW-1:0] ft; reg [IX-1:0] sx_; reg od;
    always @(*) begin
        h = '0; ims = '0; hs = '0; sx_ = '0;
        for (int c = 0; c < CH; c = c + 1) if (m2[c]) begin
            sx_ = a2[c][LW+1 +: IX]; h[c] = tv[sx_] && tt[sx_] == a2[c][MA -: TW] && !(tp[sx_] && !w2);
            for (int m = 0; m < NM; m = m + 1) if (qv[m] && qi[m] == sx_) ims[c] = 1'b1;
            if (h[c] && !ims[c]) hs[sx_] = 1'b1;
        end
        hl = m2 & h & ~ims; fv = 1'b0; fx = '0; ft = '0; fm = '0;
        for (int c = CH - 1; c >= 0; c = c - 1) if (m2[c] && !hl[c] && !(w2 && hs[a2[c][LW+1 +: IX]])) begin fv = 1'b1; fx = a2[c][LW+1 +: IX]; ft = a2[c][MA -: TW]; end
        for (int c = 0; c < CH; c = c + 1) fm[c] = fv && m2[c] && !hl[c] && a2[c][LW+1 +: IX] == fx && a2[c][MA -: TW] == ft;
        im = 1'b0; imi = '0; km = 1'b0; kmi = '0;
        for (int m = 0; m < NM; m = m + 1) begin if (qv[m] && qi[m] == fx) begin im = 1'b1; imi = 4'(m); end if (kp[m] && qi[m] == fx) begin km = 1'b1; kmi = 4'(m); end end
        od = td[fx] && tv[fx];
    end
    wire ms = run2 && fv && !im, nof = ms && w2 && !od, ky = ms && !nof && km, ms0 = ms && !nof && !ky;
    wire room = !qv[ha] && !kp[ha] && !(pin && !pfl), al2 = ms0 && room, put = BLOCK == 0 && run2 && fv && !nof;
    wire [CH-1:0] m2n = m2 & ~(run2 ? hl : '0) & ~(put ? fm : '0);
    wire go = run2 && m2n == '0, ld2 = !v2 || go;
    // the sweep
    reg [IX-1:0] li, sp; reg [LW-1:0] k; reg dty, nd, ag, cf; reg [5:0] idl;
    wire act = (|ask) || s1v || v2, swc = st == S_SWEEP && td[li] && tv[li], als = swc && !act && !qv[ha] && !kp[ha];
    // victims, lines out and in
    wire fw = m_rd_valid; reg [LW-1:0] fk, ck; reg [VB-1:0] va, vw; reg [NV-1:0] vv, vfull; reg [MA-1:0] vad [NV-1:0]; reg [127:0] vd [0:NV*8-1]; reg [7:0] vm [0:NV*8-1];
    wire cpy = qv[hc] && !qc[hc] && qd[hc] && !vv[va] && !fw, cps = qv[hc] && !qc[hc] && !qd[hc];
    reg [127:0] wq; reg [7:0] wm_; reg [2:0] wk; reg wbz; reg [3:0] wdl; reg [MA-1:0] ma; assign m_addr = ma; assign m_wdata = wq; assign m_wskip = wm_;
    wire [MA-1:0] rad = {qn[hr], qi[hr], LW'(0)}; reg rhz; always @(*) begin rhz = BLOCK != 0 && (|vv); for (int v = 0; v < NV; v = v + 1) if (vv[v] && vad[v] == rad) rhz = 1'b1; end
    wire rok = qv[hr] && qc[hr] && !qr[hr] && ql[hr] && !rhz, rsk = qv[hr] && qc[hr] && !qr[hr] && !ql[hr], mfr = !m_req, wok = vfull[vw] && !wbz;
    reg [15:0] rdq [CH-1:0], rhq [CH-1:0]; for (genvar c = 0; c < CH; c = c + 1) begin : an assign rd[c] = rdq[c]; assign rd_hi[c] = rhq[c]; end
    assign m_nb = 6'(1 << (LW - 3)); wire qbz = (|qv) || (|vv);
    assign busy = qbz || st != S_RUN || flush || inv || pfl || pin; assign lbusy = inv || pin || st == S_CLR;
    integer n_al = 0, n_rm = 0, n_full = 0, n_gr = 0, n_la = 0;
    always @(posedge clk) begin
        rr <= '0; wr <= '0; rm <= '0; wcl <= 1'b0; ran <= run2; gapq <= 1'b0;
        wq <= vd[{vw, wk}]; wm_ <= vm[{vw, wk}];
        if (rst_q) begin
            st <= S_CLR; cf <= 1'b1; li <= '0; k <= '0; s1v <= 1'b0; v2 <= 1'b0; m2 <= '0; s1m <= '0; dty <= 1'b0; nd <= 1'b0; ag <= 1'b0; sp <= '0; idl <= '0; pfl <= 1'b0; pin <= 1'b0;
            qv <= '0; kp <= '0; kt <= '0; qc <= '0; qr <= '0; qf <= '0; qs <= '0; ha <= '0; hc <= '0; hr <= '0; lw <= '0; lr <= '0; ck <= '0; fk <= '0; va <= '0; vw <= '0; vv <= '0; vfull <= '0; wbz <= 1'b0; wk <= '0; wdl <= '0; m_req <= 1'b0; m_we <= 1'b0;
        end else begin
            // choose
            if (ld2) begin v2 <= s1v; w2 <= s1w; m2 <= s1v ? s1m : '0; e2 <= s1e; for (int c = 0; c < CH; c = c + 1) begin a2[c] <= s1a[c]; d2[c] <= s1d[c]; end end else if (run2) m2 <= m2n;
            if (!s1v || ld2) begin
                s1v <= (|sel) && !gapq; s1w <= sw; s1m <= gapq ? '0 : sel; s1e <= ww; gapq <= GAP != 0 && dir && !sw && (|sel); if ((|sel) && !gapq) begin n_gr = n_gr + 1; n_la = n_la + $countones(sel); end
                for (int c = 0; c < CH; c = c + 1) begin s1a[c] <= fa[c]; s1d[c] <= {ww[c] ? wd_hi[c] : wd[c], wd[c]}; end
            end
            // answer
            if (run2) for (int c = 0; c < CH; c = c + 1) if (hl[c]) begin
                if (w2) begin
                    wr[c] <= 1'b1; td[a2[c][LW+1 +: IX]] <= 1'b1; dty <= 1'b1; nd <= 1'b1;
                    if (e2[c] || !a2[c][0]) begin dm[a2[c][IX+LW:1]][15:0] <= d2[c][15:0]; mk[a2[c][IX+LW:1]][0] <= 1'b1; end
                    if (e2[c] || a2[c][0]) begin dm[a2[c][IX+LW:1]][31:16] <= d2[c][31:16]; mk[a2[c][IX+LW:1]][1] <= 1'b1; end
                end else begin rr[c] <= 1'b1; rhq[c] <= dm[a2[c][IX+LW:1]][31:16]; rdq[c] <= a2[c][0] ? dm[a2[c][IX+LW:1]][31:16] : dm[a2[c][IX+LW:1]][15:0]; end
                for (int m = 0; m < NM; m = m + 1) if (qi[m] == a2[c][LW+1 +: IX]) kp[m] <= 1'b0;
            end
            if (put) begin rm <= fm; rm_id <= im ? imi : ky ? kmi : 4'(ha); rm_sp <= !im && !al2 && (ky || !qv[ha]); n_rm = n_rm + 1; if (ms0 && !room) n_full = n_full + 1; end
            if (nof) begin tt[fx] <= ft; tv[fx] <= 1'b1; td[fx] <= 1'b0; tp[fx] <= 1'b1; for (int m = 0; m < NM; m = m + 1) if (qi[m] == fx) kp[m] <= 1'b0; end
            if (al2 || als) begin
                n_al = n_al + 1;
                qv[ha] <= 1'b1; qc[ha] <= 1'b0; qr[ha] <= 1'b0; qf[ha] <= 1'b0; ha <= nx(ha); qs[ha] <= als;
                qd[ha] <= als || od; ql[ha] <= !als && !w2; qpt[ha] <= als ? tp[li] : w2 && tp[fx]; qi[ha] <= als ? li : fx;
                qo[ha] <= als ? tt[li] : tt[fx]; qn[ha] <= als ? tt[li] : w2 ? tt[fx] : ft;
            end
            if (cm) begin qv[cmi] <= 1'b0; qf[cmi] <= 1'b0; kp[cmi] <= !qs[cmi]; kt <= '0; tt[qi[cmi]] <= qn[cmi]; tv[qi[cmi]] <= 1'b1; td[qi[cmi]] <= 1'b0; tp[qi[cmi]] <= qpt[cmi]; end
            else if (|kp) kt <= kt + 1'b1;
            if (&kt) kp <= '0;
            if (cps) begin qc[hc] <= 1'b1; hc <= nx(hc); end
            if (cpy) begin
                wcl <= 1'b1; for (int i = 0; i < 4; i = i + 1) begin vd[{va, ck[LW-1:2]}][32*i +: 32] <= dm[{qi[hc], ck[LW-1:2], 2'(i)}]; vm[{va, ck[LW-1:2]}][2*i +: 2] <= ~mk[{qi[hc], ck[LW-1:2], 2'(i)}]; mk[{qi[hc], ck[LW-1:2], 2'(i)}] <= 2'b00; end
                ck <= ck + LW'(4); if (&ck[LW-1:2]) begin qc[hc] <= 1'b1; hc <= nx(hc); vv[va] <= 1'b1; vfull[va] <= 1'b1; vad[va] <= {qo[hc], qi[hc], LW'(0)}; va <= nxv(va); end
            end
            if (m_req && m_ack) m_req <= 1'b0;
            if (rsk) begin qr[hr] <= 1'b1; qf[hr] <= 1'b1; hr <= nx(hr); end
            else if (rok && mfr) begin m_req <= 1'b1; m_we <= 1'b0; ma <= rad; lq[lw] <= hr; lw <= nx(lw); qr[hr] <= 1'b1; hr <= nx(hr); end
            else if (wok && mfr) begin m_req <= 1'b1; m_we <= 1'b1; ma <= vad[vw]; wbz <= 1'b1; end
            if (m_wr_next) begin wk <= wk + 1'b1; if (&wk) wdl <= 4'd1; end
            if (wdl != 0) wdl <= wdl == 4'd5 ? 4'd0 : wdl + 1'b1;
            if (wdl == 4'd5) begin wbz <= 1'b0; vv[vw] <= 1'b0; vfull[vw] <= 1'b0; vw <= nxv(vw); end
            if (fw) begin for (int i = 0; i < 4; i = i + 1) dm[{qi[hfi], fk[LW-1:2], 2'(i)}] <= m_rdata[32*i +: 32]; fk <= fk + LW'(4); if (&fk[LW-1:2]) begin qf[hfi] <= 1'b1; lr <= nx(lr); end end
            idl <= act ? 6'd0 : (&idl) ? idl : idl + 6'd1;
            if (inv) pin <= 1'b1;
            case (st)
                S_RUN: begin
                    k <= '0;
                    if (pfl && ag && !dty && !(pin && act)) begin pfl <= 1'b0; ag <= 1'b0; end
                    else if (pfl && !act && !(|qv) && (pin || (&idl))) begin li <= ag ? '0 : sp; if (ag) nd <= 1'b0; ag <= 1'b0; st <= S_SWEEP; end
                    else if (pin && !pfl && !qbz) begin pin <= 1'b0; li <= '0; st <= S_CLR; end
                end
                S_SWEEP: if (act) begin sp <= li; st <= S_RUN; end
                    else if (!swc || als) begin li <= li + 1'b1; if (&li) begin st <= S_RUN; dty <= nd; if (!ag) pfl <= 1'b0; end end
                default: begin
                    tv[li] <= 1'b0; td[li] <= 1'b0; tp[li] <= 1'b0; for (int i = 0; i < (1 << LW); i = i + 1) mk[{li, LW'(i)}] <= 2'b00;
                    if (cf) k <= k + LW'(4);
                    if (!cf || (&k[LW-1:2])) begin li <= li + 1'b1; dty <= 1'b0; if (&li) begin st <= S_RUN; cf <= 1'b0; end end
                end
            endcase
            if (flush) begin pfl <= 1'b1; ag <= 1'b1; end
        end
    end
    final $display("DCM rule %0d banks %0d block %0d NM %0d: misses %0d, told to wait %0d, queue full %0d, groups %0d, lanes a group x100 %0d", RULE, NBK, BLOCK, NM, n_al, n_rm, n_full, n_gr, n_gr == 0 ? 0 : 100 * n_la / n_gr);
    initial for (int i = 0; i < LN; i = i + 1) begin tv[i] = 0; td[i] = 0; tp[i] = 0; end
endmodule
'''
SEL="""    wire [CH-1:0] ask = (rv | wv) & ~(rr | wr | rm) & ~({CH{v2}} & m2);
    function automatic [BB-1:0] pt(input [MA-1:0] w); pt = RULE == 3 ? BB'(w ^ (w >> LW)) : RULE == 2 ? BB'(w) : RULE == 4 ? BB'(w[1] ^ w[LW]) : '0; endfunction      // the port of a word
    function automatic [MA-1:0] ky_(input [MA-1:0] w); ky_ = RULE == 1 ? w >> 2 : RULE == 4 ? w >> 1 : w; endfunction                                               // what lanes served together share
    reg kv, kw; reg [CH-1:0] kx, px, fol, fe; reg [NBK-1:0] ku, pu; reg [7:0] kl [NBK-1:0]; reg [MA-1:0] pa_ [NBK-1:0];
    // the place: the lanes that want its words
    reg [CH-1:0] mt; reg [NBK-1:0] tk; reg [MA-1:0] mw;
    always @(*) begin mt = '0; tk = '0; mw = '0;
        if (s1v) for (int c = 0; c < CH; c = c + 1) begin mw = fa[c][MA:1];
            if (ask[c] && (s1w ? wv[c] : rv[c]) && pu[pt(mw)] && ky_(pa_[pt(mw)]) == ky_(mw)) begin
                if (!s1w) mt[c] = 1'b1; else if (!tk[RULE == 3 ? pt(mw) : BB'(mw)]) begin mt[c] = 1'b1; tk[RULE == 3 ? pt(mw) : BB'(mw)] = 1'b1; end
            end
        end
    end
    always @(*) begin fe = '0; for (int c = 1; c < CH; c = c + 1) fe[c] = RULE == 4 ? ((rv[c] && rv[c-1] && ra[c][AW-1:2] == ra[c-1][AW-1:2]) || (wv[c] && wv[c-1] && wa[c][AW-1:2] == wa[c-1][AW-1:2])) : rv[c] && rv[c-1] && ra[c] == ra[c-1]; end      // (RULE 4: the same half of a row)
    // the choice: the first lane of each port
    wire dir = PC == 1 && !kv && !s1v && !v2 && !ran;
    wire [CH-1:0] cnd = ask & ~fol & ~({CH{kv}} & kx) & ~({CH{s1v}} & (PC == 3 ? px : mt)); wire sw = !(|(cnd & rv));
    reg [CH-1:0] sel; reg [NBK-1:0] su; reg [7:0] sl [NBK-1:0]; reg [BB-1:0] si;
    always @(*) begin sel = '0; su = '0; si = '0; for (int i = 0; i < NBK; i = i + 1) sl[i] = '0;
        for (int c = 0; c < CH; c = c + 1) if (cnd[c] && (sw ? wv[c] : rv[c])) begin si = pt(fa[c][MA:1]); if (!su[si]) begin su[si] = 1'b1; sl[si] = 8'(c); sel[c] = 1'b1; end end
    end
"""
REG="""            fol <= fe;
            if (ld2) begin v2 <= s1v && (|mt); w2 <= s1w; m2 <= mt; e2 <= ww; for (int c = 0; c < CH; c = c + 1) begin a2[c] <= fa[c]; d2[c] <= {ww[c] ? wd_hi[c] : wd[c], wd[c]}; end
                if (s1v && (|mt)) begin n_gr = n_gr + 1; n_la = n_la + $countones(mt); end if (s1v && !(|mt)) n_dup = n_dup + 1; end else if (run2) m2 <= m2n;
            if (ldp) begin
                s1v <= dir ? |sel : kv; s1w <= dir ? sw : kw; px <= dir ? sel : kx;
                for (int p = 0; p < NBK; p = p + 1) begin
                    if (dir) begin pu[p] <= su[p]; pa_[p] <= fa[sl[p]][MA:1]; end
                    else begin pu[p] <= ku[p] && (kw ? wv[kl[p]] : rv[kl[p]]) && pt(fa[kl[p]][MA:1]) == BB'(p); pa_[p] <= fa[kl[p]][MA:1]; end
                end
            end
            if (!kv || ldp) begin kv <= !dir && (|sel); kw <= sw; kx <= sel; ku <= su; for (int p = 0; p < NBK; p = p + 1) kl[p] <= sl[p]; end
"""
PC=sys.argv[8] if len(sys.argv)>8 else '0'      # 0: lanes chosen and compared in one cycle; 1: the choice is a register first, as in the circuit (with its direct start);
if PC!='0':                                      # 2: no direct start; 3: 2, and the choice does not see what the place before it compares in the same cycle
    def s(x,y):
        global b; assert b.count(x)==1,(b.count(x),x[:80]); b=b.replace(x,y)
    i=b.index("    wire [CH-1:0] ask = (rv | wv)"); j=b.index("    // 2\n    reg [NM-1:0] qv"); b=b[:i]+SEL+b[j:]
    i=b.index("            if (ld2) begin v2 <= s1v;"); j=b.index("            // answer\n"); b=b[:i]+REG+b[j:]
    s("s1v <= 1'b0; v2 <= 1'b0;","s1v <= 1'b0; kv <= 1'b0; kx <= '0; px <= '0; pu <= '0; fol <= '0; v2 <= 1'b0;")
    s("wire act = (|ask) || s1v || v2","wire act = (|ask) || kv || s1v || v2")
    s("ld2 = !v2 || go;","ld2 = !v2 || go, ldp = !s1v || ld2;")
    s("integer n_al = 0,","integer n_dup = 0, n_al = 0,")
    s('lanes a group x100 %0d", RULE','lanes a group x100 %0d, choice PC'+PC+', empty groups %0d", RULE'); s("100 * n_la / n_gr);","100 * n_la / n_gr, n_dup);")
    h=h.replace("parameter RULE","parameter PC = %s, parameter RULE"%PC,1)
a=t.index('module dcache_dp #('); z=t.index('endmodule',a)+9
open(f,'w',newline='').write(t[:a]+h+b+t[z:])
