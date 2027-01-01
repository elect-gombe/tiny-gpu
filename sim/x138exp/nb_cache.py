# dcache_dp.sv -> the data cache that goes on while lines are on their way (experiment; NR = 1, WNR = 1, RW = 2)
import sys
f=sys.argv[1]; t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:90]); t=t.replace(a,b)
r("    parameter WNR = 1           // 1:","    parameter NM = 4,           // misses under way\n    parameter NV = 2,           // lines waiting to be written back\n    parameter WNR = 1           // 1:")
r("wire [CH-1:0] ask = (rv | wv) & ~(m2[0] | m2[1] | rr | wr)","reg [CH-1:0] rm; reg rm_sp; reg [3:0] rm_id; wire [NM-1:0] mbusy;      // rm: these lanes' line is on its way, ask again when mbusy[rm_id] is 0\n    wire [CH-1:0] ask = (rv | wv) & ~(m2[0] | m2[1] | rr | wr | rm)")
# stage 2
a=t.index("    wire vp = NR > 1 && !mis[0];"); b=t.index("    reg [IX-1:0] li; reg [TW-1:0] lt;")
t=t[:a]+'''    // ---- the misses under way: a queue. qd: the line is changed, it is copied to a victim buffer first; ql: a line is read (else it is only made clean: a store's, the sweep's)
    localparam MB = (NM > 1) ? $clog2(NM) : 1, VB = (NV > 1) ? $clog2(NV) : 1;
    reg [NM-1:0] qv, qd, ql, qpt, qc, qr; reg [IX-1:0] qi [NM-1:0]; reg [TW-1:0] qo [NM-1:0], qn [NM-1:0];      // valid, changed, load, part, copied, asked for; line, old and new tag
    reg [MB-1:0] ha, hc, hr, lq [NM-1:0], lw, lr; wire [MB-1:0] hfi = lq[lr];          // next to fill in / to copy / to ask for; the loads asked for, in order: whose words come
    assign mbusy = qv;
    function automatic [MB-1:0] nx(input [MB-1:0] x); nx = (x == MB'(NM - 1)) ? '0 : x + 1'b1; endfunction
    function automatic [VB-1:0] nxv(input [VB-1:0] x); nxv = (x == VB'(NV - 1)) ? '0 : x + 1'b1; endfunction
    wire cm;                                    // a finished one writes its tag in this cycle: stage 2 waits
    reg wcl;
    wire run2 = v2 && st == S_RUN && !cm && !(w2 && wcl);
    reg im; reg [3:0] imi; always @(*) begin im = 1'b0; imi = '0; for (int m = 0; m < NM; m = m + 1) if (qv[m] && qi[m] == a2[0][LW+1 +: IX]) begin im = 1'b1; imi = 4'(m); end end
    // a line that has come (or was made clean) stays until somebody has used it (or 1,023 cycles, never seen): else two that want the same place push each other out for ever. Who wants it otherwise comes again
    reg [NM-1:0] kp, qs; reg [9:0] kt; reg km; reg [3:0] kmi; always @(*) begin km = 1'b0; kmi = '0; for (int m = 0; m < NM; m = m + 1) if (kp[m] && qi[m] == a2[0][LW+1 +: IX]) begin km = 1'b1; kmi = 4'(m); end end
    wire ms = (|m2[0]) && !im && !hit[0], nof0 = w2 && ms && !old_d[0], ky = ms && !nof0 && km, ms0 = ms && !ky;
    wire nof = w2 && run2 && ms0 && !old_d[0];
    wire room = !qv[ha] && !kp[ha] && !(pin && !pfl);
    wire al2 = run2 && ms0 && !nof && room;     // a miss goes into the queue
    wire put = run2 && ((|m2[0]) && im || ky || ms0 && !nof);  // its lanes are told to come again (also when the queue is full: nobody stands in the way of those that hit)
    wire miss = al2;
    wire sdo = run2 && w2 && hit[0] && !im && (|m2[0]);
    assign go = run2 && !nof;
'''+t[b:]
r("    wire [1:0] mis = {(|m2[1]) && !hit[1], (|m2[0]) && !hit[0]};\n","")
r("reg pfl, pin;                               // asked to write back, to drop\n","");
r("    wire ld2 = !v2 || go;\n","    wire ld2 = !v2 || go;\n    reg pfl, pin;                               // asked to write back, to drop\n")
r("reg ag; reg [IX-1:0] sp;","reg ag; reg [IX-1:0] sp;")
a=t.index("    wire [IX-1:0] ti = (st == S_RUN)"); b=t.index("    // ---- memories\n")
t=t[:a]+'''    // the finished: the one whose line has come (in order), or one that only had to become clean
    reg [NM-1:0] qf; reg [MB-1:0] cmi; reg cmv; always @(*) begin cmi = '0; cmv = 1'b0; for (int m = 0; m < NM; m = m + 1) if (qv[m] && qf[m]) begin cmv = 1'b1; cmi = MB'(m); end end
    assign cm = cmv && st != S_CLR;
    wire [IX-1:0] ti = cm ? qi[cmi] : (st == S_RUN) ? a2[0][LW+1 +: IX] : li;
    wire old_d0, old_v0, old_p0; wire [TW-1:0] old_t0; wire [P-1:0] old_p;      // (old_p: part)
    wire swc = st == S_SWEEP && old_d0 && old_v0;
    wire als = swc && !act && !qv[ha] && !kp[ha];           // the sweep's line goes into the queue
    wire twe = cm || nof || sdo || st == S_CLR;
    wire [TW+2:0] twd = cm ? {qpt[cmi], 1'b0, 1'b1, qn[cmi]} : {(st == S_RUN) && (nof || old_p[0]), sdo, st != S_CLR, (st == S_RUN) ? a2[0][MA -: TW] : lt};
'''+t[b:]
r("wire [IX+LW-1:0] pa = (st == S_RUN) ? a2[0][IX+LW:1] : {li, k};\n    wire fw = st == S_FILL && m_rd_valid;\n    wire [1:0] we = fw ? 2'b11 : sdo ?",
'''wire [IX+LW-1:0] pa = a2[0][IX+LW:1];
    wire fw = m_rd_valid; reg [LW-1:0] fk;      // port b: the words that come, else the copy to the victim buffer
    reg [LW-1:0] ck; reg [VB-1:0] va, vw, vq, cv1; reg [NV-1:0] vv, vfull; reg [MA-1:0] vad [NV-1:0]; reg [127:0] vd [0:NV*8-1]; reg [7:0] vm [0:NV*8-1];      // victims: next to fill, to write
    wire cpy = qv[hc] && !qc[hc] && qd[hc] && !vv[va] && !fw, cps = qv[hc] && !qc[hc] && !qd[hc];      // a beat is copied; nothing to copy
    reg cpq; reg [2:0] cpk;
    wire [IX+LW-1:0] pb = fw ? {qi[hfi], fk} : {qi[hc], ck};
    wire [1:0] we = sdo ?''')
r("aa = pa, ab = a2[1][IX+LW:1]; wire [31:0] wdt = fw ? m_rdata[32*g +: 32] : std; wire me = fw || RW == 0 ||","aa = pa, ab = pb; wire [31:0] wdt = std; wire me = RW == 0 ||")
r(".wb(1'b0), .b(ab[IX+LW-1:RW]), .db(16'd0), .qb(q[1][g][15:0])",".wb(fw), .b(ab[IX+LW-1:RW]), .db(m_rdata[32*g +: 16]), .qb(q[1][g][15:0])")
r(".wb(1'b0), .b(ab[IX+LW-1:RW]), .db(16'd0), .qb(q[1][g][31:16])",".wb(fw), .b(ab[IX+LW-1:RW]), .db(m_rdata[32*g+16 +: 16]), .qb(q[1][g][31:16])")
r("wire swn = (st == S_SWEEP && !swc && !act) || (wdone && swb);","wire swn = st == S_SWEEP && !act && (!swc || als);")
r("reg mbv, wcl, mqe;","reg mbv, mqe;")
r("mbq <= mkb[{li, k[LW-1:RW]}]; end","mbq <= mkb[pb[IX+LW-1:RW]]; end")
r("    always @(posedge clk) begin wcl <= !rst_q && st == S_WB && m_wr_next; wca <= {li, k[LW-1:RW]}; end","    always @(posedge clk) begin wcl <= !rst_q && cpy; wca <= pb[IX+LW-1:RW]; end")
r("    assign m_wskip = ~mbq;\n",'''    // ---- the victims go out, the lines are asked for (a read first, but not of a line that still waits here)
    reg [127:0] wq; reg [7:0] wm_; reg [2:0] wk; reg wbz; reg [3:0] wdl; reg [NV-1:0] vh; reg [MA-1:0] ma; assign m_addr = ma; assign m_wdata = wq; assign m_wskip = wm_;
    wire [MA-1:0] rad = {qn[hr], qi[hr], LW'(0)}; reg rhz; always @(*) begin rhz = 1'b0; for (int v = 0; v < NV; v = v + 1) if (vv[v] && vad[v] == rad) rhz = 1'b1; end
    wire rok = qv[hr] && qc[hr] && !qr[hr] && ql[hr] && !rhz, rsk = qv[hr] && qc[hr] && !qr[hr] && !ql[hr];
    wire mfr = !m_req; wire wok = vfull[vw] && !wbz;
    always @(posedge clk) begin
        cpq <= cpy; cpk <= ck[LW-1:RW]; cv1 <= va; if (cpq) begin vd[{cv1, cpk}] <= {q[1][3], q[1][2], q[1][1], q[1][0]}; vm[{cv1, cpk}] <= ~mbq; end
        wq <= vd[{vw, wk}]; wm_ <= vm[{vw, wk}];
        if (rst_q) begin
            qv <= '0; kp <= '0; kt <= '0; qc <= '0; qr <= '0; qf <= '0; ha <= '0; hc <= '0; hr <= '0; lw <= '0; lr <= '0; ck <= '0; fk <= '0; va <= '0; vw <= '0; vv <= '0; vfull <= '0; wbz <= 1'b0; wk <= '0; wdl <= '0; m_req <= 1'b0; m_we <= 1'b0;
        end else begin
            if (al2 || als) begin
                qv[ha] <= 1'b1; qc[ha] <= 1'b0; qr[ha] <= 1'b0; qf[ha] <= 1'b0; ha <= nx(ha);
                qd[ha] <= als || old_d[0]; ql[ha] <= !als && !w2; qpt[ha] <= als ? old_p0 : w2 && old_p[0]; qi[ha] <= als ? li : a2[0][LW+1 +: IX];
                qo[ha] <= als ? old_t0 : old_t[0]; qn[ha] <= als ? old_t0 : w2 ? old_t[0] : a2[0][MA -: TW];
            end
            if (cm) begin qv[cmi] <= 1'b0; qf[cmi] <= 1'b0; kp[cmi] <= !qs[cmi]; kt <= '0; end else if (|kp) kt <= kt + 1'b1;
            if (al2 || als) qs[ha] <= als;
            for (int m = 0; m < NM; m = m + 1) if ((&kt) || (run2 && (|m2[0]) && !im && (hit[0] || nof0) && qi[m] == a2[0][LW+1 +: IX])) kp[m] <= 1'b0;
            if (cps) begin qc[hc] <= 1'b1; hc <= nx(hc); end
            if (cpy) begin ck <= ck + LW'(B); if (&ck[LW-1:RW]) begin qc[hc] <= 1'b1; hc <= nx(hc); vv[va] <= 1'b1; vfull[va] <= 1'b1; vad[va] <= {qo[hc], qi[hc], LW'(0)}; va <= nxv(va); end end
            if (m_req && m_ack) m_req <= 1'b0;
            if (rsk) begin qr[hr] <= 1'b1; qf[hr] <= 1'b1; hr <= nx(hr); end
            else if (rok && mfr) begin m_req <= 1'b1; m_we <= 1'b0; ma <= rad; lq[lw] <= hr; lw <= nx(lw); qr[hr] <= 1'b1; hr <= nx(hr); end
            else if (wok && mfr) begin m_req <= 1'b1; m_we <= 1'b1; ma <= vad[vw]; wbz <= 1'b1; end
            if (m_wr_next) begin wk <= wk + 1'b1; if (&wk) wdl <= 4'd1; end
            if (wdl != 0) wdl <= wdl == 4'd5 ? 4'd0 : wdl + 1'b1;
            if (wdl == 4'd5) begin wbz <= 1'b0; vv[vw] <= 1'b0; vfull[vw] <= 1'b0; vw <= nxv(vw); end
            if (fw) begin fk <= fk + LW'(B); if (&fk[LW-1:RW]) begin
                qf[hfi] <= 1'b1; lr <= nx(lr); end end
        end
    end
    wire qbz = (|qv) || (|vv) || cpq;
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && fw && !(qv[hfi] && qr[hfi] && ql[hfi])) $display("SB_ERROR t=%0t dcache: words for nobody", $time);
    integer nmi = 0, nput = 0, nful = 0, nbw = 0; always @(posedge clk) if (!rst_q) begin nmi = nmi + 32'(al2); nput = nput + 32'(put && !al2); nful = nful + 32'(run2 && ms0 && !nof && !room); nbw = nbw + 32'(|qv); end
    always @(posedge clk) if (!rst_q && (&kt)) $display("SB_NOTE t=%0t dcache: a line kept for nobody", $time);
    final $display("NB cache: misses %0d, joined %0d, queue full %0d cycles, some under way %0d", nmi, nput, nful, nbw);
`endif
''')
r("assign m_addr = {lt, li, LW'(0)}; ","")
r(" for (g = 0; g < B; g = g + 1) begin : mw assign m_wdata[32*g +: 32] = q[0][g]; end","")
r("    reg [TW-1:0] nt;                            // the line to read after a write-back\n","")
r("assign busy = st != S_RUN ||","assign busy = qbz || st != S_RUN ||")
r("rr <= '0; wr <= '0;\n","rr <= '0; wr <= '0; rm <= '0;\n")
r("m_req <= 1'b0; m_we <= 1'b0; dty <= 1'b0; nd <= 1'b0; ag","dty <= 1'b0; nd <= 1'b0; ag")
r("pin <= 1'b0; swb <= 1'b0;\n","pin <= 1'b0;\n")
r("            if (run2 && !w2 && miss) for (int p = 0; p < 2; p = p + 1) if (hit[p]) m2[p] <= '0;\n","")
r("if (run2 && !w2) rr <= (hit[0] ? m2[0] : '0) | (hit[1] ? m2[1] : '0);","if (run2 && !w2 && hit[0] && !im) rr <= m2[0];\n            if (put) begin rm <= m2[0]; rm_id <= im ? imi : ky ? kmi : 4'(ha); rm_sp <= !im && !al2 && (ky || !qv[ha]); end")
r("            if (m_req && m_ack) m_req <= 1'b0;\n            case","            case")
a=t.index("                S_RUN: begin\n"); b=t.index("                default: begin\n")
t=t[:a]+'''                S_RUN: begin
                    k <= '0;
                    if (pfl && ag && !dty && !(pin && act)) begin pfl <= 1'b0; ag <= 1'b0; end
                    else if (pfl && !act && !(|qv) && (pin || (&idl))) begin li <= ag ? '0 : sp; if (ag) nd <= 1'b0; ag <= 1'b0; st <= S_SWEEP; end
                    else if (pin && !pfl && !qbz) begin pin <= 1'b0; li <= '0; st <= S_CLR; end
                end
                S_SWEEP: if (act) begin sp <= li; st <= S_RUN; end
                    else if (!swc || als) begin li <= li + 1'b1; if (&li) begin st <= S_RUN; dty <= nd; if (!ag) pfl <= 1'b0; end end
'''+t[b:]
# statistics that name what is gone
r("        if (st == S_WB && !swb) n_wc <= n_wc + 1;\n","")
r("st == S_CLR || (st == S_WB && swb)","st == S_CLR")
r("if (st == S_FILL) n_fc <= n_fc + 1; ","if (run2 && ms0 && !nof && !room) n_fc <= n_fc + 1; ")
open(f,'w',newline='').write(t)
