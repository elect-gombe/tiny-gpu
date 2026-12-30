`default_nettype none
// The kernels' data cache (matrices, headers: all that is neither in the shared nor in the vertex memory), for CH lanes.
// > The block RAMs' both ports read: two addresses a cycle, that of the first and that of the last lane that waits, and every lane that waits
//   for one of the two is answered. (The vertices are sorted by bone: the lanes of a warp want 2 or 3 different matrices, neighbours the same.)
//   Stores go one lane a cycle, through port a. NR = 1: only the first lane's address, one copy of the tags less.
// > 2^IX lines of 2^LW words (32 bits; a bone's two matrices are 25), direct mapped, write back, tagged with the SDRAM address: the lines stay when the next kernel comes with
//   other bases. inv drops them all (a launch list's start: the host may have written), flush writes the changed ones back when the
//   cache has had nothing to do for a while (busy until then); lbusy: the next launch has to wait.
// > Region 3 is for lines of which the kernel writes the first word before the others (all that matter): they are not read before.
// > A bit a half word says what was stored in it (mka, mkb: two copies, one to add to, one to read a beat with its data); only those half words are written back (m_wskip: not
//   to be written), so another cache may hold and write other words of the same line (two_core.sv). A line that is not changed has none set.
// > The tags are in block RAMs, one copy for each of the two addresses and one for the sweep: read as an address enters stage 2; a line written then
//   or while the address waits there comes past the RAM.
// > Pipeline: 0 choose the two lanes, 1 who else wants these words, base + address, 2 tags (a miss stays here until its lines have come), 3 data.
// > AW = 23: an address with bit 22 set is one of the whole memory (half words), without a base.
module dcache_dp #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter AW = 18,
    parameter CH = 16,
    parameter IX = 9,
    parameter RW = 0,           // log2 of the words that go to and from the DDR3 at once: 0 or 2 (as many banks side by side, the same block RAMs)
    parameter LW = 5,           // log2 of a line's words
    parameter NR = 2            // addresses a cycle (2 or 1)
) (
    input wire clk, input wire reset, input wire inv, input wire flush, output wire busy, output wire lbusy,
    input wire [MA-1:0] base, input wire [MA-1:0] base1, input wire [MA-1:0] base2, input wire [MA-1:0] base3,
    input wire [CH-1:0] rv, input wire [AW-1:0] ra [CH-1:0], output reg [CH-1:0] rr, output wire [15:0] rd [CH-1:0], output wire [15:0] rd_hi [CH-1:0],
    input wire [CH-1:0] wv, input wire [AW-1:0] wa [CH-1:0], input wire [15:0] wd [CH-1:0], input wire [CH-1:0] ww, input wire [15:0] wd_hi [CH-1:0], output reg [CH-1:0] wr,
    output reg m_req, output reg m_we, output wire [MA-1:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_wr_next, output wire [(32<<RW)-1:0] m_wdata, output wire [(2<<RW)-1:0] m_wskip,
    input wire m_rd_valid, input wire [(32<<RW)-1:0] m_rdata, input wire m_done
);
    localparam P = 2, CB = $clog2(CH), TW = MA - LW - IX;
    localparam S_RUN = 3'd0, S_WB = 3'd1, S_FILL = 3'd2, S_SWEEP = 3'd3, S_CLR = 3'd4;
    reg [2:0] st;
    wire go;                                    // stage 2 is free after this cycle
    function automatic [MA-1:0] rb(input [17:0] a, input [MA-1:0] b0, b1, b2, b3); case (a[17:16]) 2'd0: rb = a[15] ? b1 : b0; 2'd1: rb = b1; 2'd2: rb = b2; default: rb = b3; endcase endfunction
    // ---- 0: the first and the last lane that ask (one instruction's lanes all load or all store)
    reg [CH-1:0] taken;                         // asked for already, not answered yet
    reg v1, w1; reg [CH-1:0] o1; reg [AW-1:0] a1 [1:0]; reg [15:0] d1, h1; reg e1;
    wire [CH-1:0] m1 [1:0];                     // the lanes stage 1 serves
    wire [CH-1:0] ask = (rv | wv) & ~taken, need = ask & ~(v1 ? m1[0] | m1[1] : '0);
    wire any0 = |need, w0 = !(|(need & rv));
    // (by fours: which four, and which of each four; lane after lane it was a chain of ten LUTs. Nobody uses c0, c1 when no lane asks)
    localparam FG = (CH + 3) / 4, FB = (FG > 1) ? $clog2(FG) : 1;
    reg [CB-1:0] c0, c1; reg [FB-1:0] f0, f1; wire [FG-1:0] fa; wire [2*FG-1:0] i0, i1; wire [FG*4-1:0] askp; assign askp = need;      // (not named n4: Gowin's synthesis gives its own nets such names, and stopped)
    for (genvar f = 0; f < FG; f = f + 1) begin : four
        assign fa[f] = |askp[4*f +: 4];
        assign i0[2*f +: 2] = {!askp[4*f] && !askp[4*f+1], !askp[4*f] && (askp[4*f+1] || !askp[4*f+2])}; assign i1[2*f +: 2] = {askp[4*f+3] || askp[4*f+2], askp[4*f+3] || (!askp[4*f+2] && askp[4*f+1])};
    end
    always @(*) begin
        f0 = '0; f1 = '0;
        for (int f = FG - 1; f >= 0; f = f - 1) if (fa[f]) f0 = FB'(f);
        for (int f = 0; f < FG; f = f + 1) if (fa[f]) f1 = FB'(f);
        c0 = CB'({f0, i0[2*f0 +: 2]}); c1 = CB'({f1, i1[2*f1 +: 2]});
    end
    // ---- 1
    for (genvar c = 0; c < CH; c = c + 1) begin : mt
        // (each once, from LUTs: from == and != the synthesis made three carry chains a lane)
        wire e0, e1; eq_l #(.N(AW)) q0 (.a(ra[c]), .b(a1[0]), .y(e0)), q1 (.a(ra[c]), .b(a1[1]), .y(e1));
        assign m1[0][c] = w1 ? o1[c] : ask[c] && rv[c] && e0;
        assign m1[1][c] = NR > 1 && !w1 && ask[c] && rv[c] && e1 && !e0;
    end
    reg v2, w2; reg [CH-1:0] m2 [1:0]; reg [MA:0] a2 [1:0]; reg [15:0] d2, h2; reg e2, nf2;       // (nf2: region 3)
    wire adv1 = !v1 || !v2 || go;               // stage 1 is free after this cycle
    localparam OB = (AW > 22) ? 22 : 0;         // (bit 22: programs made for MA = 21, see na: an address of the whole memory has no regions; taken for region 3, a store left the rest of its line with what lay there before)
    wire ld2 = !v2 || go;
    wire [MA:0] n2 [1:0];                       // what stage 2 gets
    for (genvar p = 0; p < 2; p = p + 1) begin : na
        wire [MA+1:0] x = (MA+2)'(a1[p]); wire f = (AW > 18) && (x[MA+1] || x[22]);
        // the top bit: an address of the whole memory. MA > 21: bit 22 alone too, one of the first 8 MB (programs made for MA = 21)
        wire [MA-16:0] xh; if (MA > 21) begin : wd assign xh = {x[MA:23], x[22] && x[MA+1], x[21:16]}; end else begin : nw assign xh = x[MA:16]; end
        assign n2[p] = p >= NR ? (MA+1)'(0) : {(f ? MA'(0) : rb(x[17:0], base, base1, base2, base3)) + {f ? xh : (MA-15)'(0), (f || x[17:16] != 2'd0) & x[15], x[14:1]}, x[0]};
    end
    // ---- 2
    wire [P-1:0] hit; wire [P-1:0] old_d; wire [TW-1:0] old_t [P-1:0];      // the tag memory at each lane's line
    // (a port that hits is answered at once: two lines that want the same place would else push each other out for ever)
    wire [1:0] mis = {(|m2[1]) && !hit[1], (|m2[0]) && !hit[0]};
    wire vp = NR > 1 && !mis[0];                          // the port whose line is fetched (first)
    wire run2 = v2 && st == S_RUN;
    wire nof = w2 && nf2 && a2[0][LW:1] == '0 && run2 && mis[0] && !old_d[0];      // region 3: a store to a line's first word takes the line unread
    wire miss = run2 && (|mis) && !nof;
    wire sdo = run2 && w2 && hit[0];            // a lane's store
    assign go = run2 && !(|mis);
    reg [IX-1:0] li; reg [TW-1:0] lt; reg [LW-1:0] k;          // the line being moved, swept
    reg dty, nd;                                // some line is changed; one has been since the sweep began
    reg pfl, pin;                               // asked to write back, to drop
    reg ag; reg [IX-1:0] sp; reg [5:0] idl;     // the sweep: from the first line on; its line when a request came; cycles without a request
    wire act = any0 || v1 || v2;
    wire [IX-1:0] ti = (st == S_RUN) ? a2[0][LW+1 +: IX] : li;
    wire fdone = st == S_FILL && m_done;
    wire old_d0, old_v0; wire [TW-1:0] old_t0;
    wire swc = st == S_SWEEP && old_d0 && old_v0;
    reg swb;                                    // the write-back is the sweep's
    wire wdone = st == S_WB && m_done;
    wire twe = fdone || nof || sdo || st == S_CLR || (wdone && swb);
    wire [TW+1:0] twd = {sdo, st != S_CLR, (st == S_RUN) ? a2[0][MA -: TW] : lt};
    // ---- memories
    wire [IX+LW-1:0] pa = (st == S_RUN) ? a2[0][IX+LW:1] : {li, k};
    wire fw = st == S_FILL && m_rd_valid;
    wire [1:0] we = fw ? 2'b11 : sdo ? {e2 || a2[0][0], e2 || !a2[0][0]} : 2'b00;
    wire [31:0] std = {e2 ? h2 : d2, d2};
    localparam B = 1 << RW;
    wire [31:0] q [P-1:0][B-1:0];
    genvar g;
    generate for (g = 0; g < B; g = g + 1) begin : cp
        wire [IX+LW-1:0] aa = pa, ab = a2[1][IX+LW:1]; wire [31:0] wdt = fw ? m_rdata[32*g +: 32] : std; wire me = fw || RW == 0 || (IX+LW)'(aa % B) == (IX+LW)'(g);
        smb_ram #(.AB(IX + LW - RW)) lo (.clk(clk), .wa(we[0] && me), .a(aa[IX+LW-1:RW]), .da(wdt[15:0]), .qa(q[0][g][15:0]), .wb(1'b0), .b(ab[IX+LW-1:RW]), .db(16'd0), .qb(q[1][g][15:0]));
        smb_ram #(.AB(IX + LW - RW)) hi (.clk(clk), .wa(we[1] && me), .a(aa[IX+LW-1:RW]), .da(wdt[31:16]), .qa(q[0][g][31:16]), .wb(1'b0), .b(ab[IX+LW-1:RW]), .db(16'd0), .qb(q[1][g][31:16]));
    end
    for (g = 0; g < P; g = g + 1) if (g >= NR) begin : nt
        assign hit[g] = 1'b0; assign old_d[g] = 1'b0; assign old_t[g] = '0;
    end else begin : tg
        (* ram_style = "block", no_rw_check *) reg [TW+1:0] tag [0:(1<<IX)-1];      // {changed, valid, address}
        reg [TW+1:0] tq, by; reg bv;
        wire [IX-1:0] x = ld2 ? n2[g][LW+1 +: IX] : a2[g][LW+1 +: IX];
        wire [TW+1:0] te = bv ? by : tq;
        always @(posedge clk) begin
            if (twe) tag[ti] <= twd;
            if (ld2) tq <= tag[n2[g][LW+1 +: IX]];
            if (twe && ti == x) begin bv <= 1'b1; by <= twd; end else if (ld2) bv <= 1'b0;
        end
        assign hit[g] = te[TW] && te[TW-1:0] == a2[g][MA -: TW];
        assign old_d[g] = te[TW+1] && te[TW]; assign old_t[g] = te[TW-1:0];
    end endgenerate
    (* ram_style = "block", no_rw_check *) reg [TW+1:0] tags [0:(1<<IX)-1];     // the sweep's: read for the next cycle's li
    reg [TW+1:0] sq;
    wire swn = (st == S_SWEEP && !swc && !act) || (wdone && swb);        // the sweep's next line
    wire [IX-1:0] sx = (st == S_RUN) ? (ag ? '0 : sp) : swn ? li + 1'b1 : li;
    always @(posedge clk) begin if (twe) tags[ti] <= twd; sq <= tags[sx]; end
    assign {old_d0, old_v0, old_t0} = sq;
    // ---- the stored half words
    localparam RI = IX + LW - RW, RK = (RW > 0) ? RW : 1; reg cf;             // (cf: S_CLR goes through all of them, after a reset)
    (* ram_style = "block", no_rw_check *) reg [2*B-1:0] mka [0:(1<<RI)-1]; (* ram_style = "block", no_rw_check *) reg [2*B-1:0] mkb [0:(1<<RI)-1];
    reg [2*B-1:0] maq, mby, mbq; reg mbv, wcl; reg [RI-1:0] wca;
    wire [RI-1:0] mx = ld2 ? n2[0][IX+LW:RW+1] : a2[0][IX+LW:RW+1];
    wire [RK-1:0] mo = (RW > 0) ? a2[0][RK:1] : '0;
    wire mwe = sdo || wcl || (st == S_CLR && cf);
    wire [RI-1:0] mwa = sdo ? a2[0][IX+LW:RW+1] : wcl ? wca : {li, k[LW-1:RW]};
    wire [2*B-1:0] mwd = sdo ? (mbv ? mby : maq) | ((2*B)'(we) << {mo, 1'b0}) : '0;
    always @(posedge clk) begin
        if (mwe) mka[mwa] <= mwd; if (ld2) maq <= mka[n2[0][IX+LW:RW+1]];
        if (mwe && mwa == mx) begin mbv <= 1'b1; mby <= mwd; end else if (ld2) mbv <= 1'b0;
    end
    always @(posedge clk) begin if (mwe) mkb[mwa] <= mwd; mbq <= mkb[{li, k[LW-1:RW]}]; end
    always @(posedge clk) begin wcl <= !reset && st == S_WB && m_wr_next; wca <= {li, k[LW-1:RW]}; end      // (a beat has gone: its bits)
    assign m_wskip = ~mbq;
    // ---- 3: the answer
    reg [1:0] o3; reg [CH-1:0] s3; localparam RL = (RW > 0) ? RW : 1; reg [RL-1:0] r3 [1:0];     // (r3: the bank of the port's word)
    always @(posedge clk) begin r3[0] <= RL'(a2[0][RL:1]); r3[1] <= RL'(a2[1][RL:1]); end
    wire [31:0] qp [1:0]; assign qp[0] = q[0][(RW == 0) ? '0 : r3[0]]; assign qp[1] = q[1][(RW == 0) ? '0 : r3[1]];
    wire [15:0] qh [1:0]; for (g = 0; g < 2; g = g + 1) begin : hf wire [15:0] h /* synthesis syn_keep=1 */; assign h = o3[g] ? qp[g][31:16] : qp[g][15:0]; assign qh[g] = h; end    // (the half word asked for, once a port)
    for (g = 0; g < CH; g = g + 1) begin : an
        assign rd[g] = s3[g] ? qh[1] : qh[0]; assign rd_hi[g] = s3[g] ? qp[1][31:16] : qp[0][31:16];
    end
    assign m_addr = {lt, li, LW'(0)}; assign m_nb = 6'(1 << (LW - 3)); for (g = 0; g < B; g = g + 1) begin : mw assign m_wdata[32*g +: 32] = q[0][g]; end
    reg [TW-1:0] nt;                            // the line to read after a write-back
    assign busy = st != S_RUN || flush || inv || pfl || pin; assign lbusy = inv || pin || st == S_CLR;
    always @(posedge clk) begin
        rr <= '0; wr <= '0;
        if (reset) begin
            st <= S_CLR; cf <= 1'b1; li <= '0; k <= '0; v1 <= 1'b0; v2 <= 1'b0; taken <= '0; m_req <= 1'b0; m_we <= 1'b0; dty <= 1'b0; nd <= 1'b0; ag <= 1'b0; sp <= '0; idl <= '0; pfl <= 1'b0; pin <= 1'b0; swb <= 1'b0;
        end else begin
            taken <= (taken & ~(rr | wr)) | ((v1 && (!v2 || go)) ? m1[0] | m1[1] : '0);
            if (adv1) begin
                v1 <= any0; w1 <= w0; o1 <= CH'(1) << c0; d1 <= wd[c0]; h1 <= wd_hi[c0]; e1 <= ww[c0];
                a1[0] <= w0 ? wa[c0] : ra[c0]; a1[1] <= NR > 1 ? ra[c1] : '0;
            end
            if (run2 && !w2 && miss) for (int p = 0; p < 2; p = p + 1) if (hit[p]) m2[p] <= '0;
            if (ld2) begin
                v2 <= v1; w2 <= w1; nf2 <= (&a1[0][17:16]) && !((AW > 18) && (a1[0][AW-1] || a1[0][OB])); e2 <= e1; d2 <= d1; h2 <= h1;
                for (int p = 0; p < 2; p = p + 1) begin
                    m2[p] <= m1[p];
                    a2[p] <= n2[p];
                end
            end
            o3 <= {a2[1][0], a2[0][0]}; s3 <= m2[1];
            if (run2 && !w2) rr <= (hit[0] ? m2[0] : '0) | (hit[1] ? m2[1] : '0);
            if (sdo) begin wr <= m2[0]; dty <= 1'b1; nd <= 1'b1; end
            idl <= act ? 6'd0 : (&idl) ? idl : idl + 6'd1;
            if (inv) pin <= 1'b1;
            if (m_req && m_ack) m_req <= 1'b0;
            case (st)
                S_RUN: begin
                    k <= '0; swb <= 1'b0;
                    if (pfl && ag && !dty && !(pin && act)) begin pfl <= 1'b0; ag <= 1'b0; end
                    else if (pfl && !act && (pin || (&idl))) begin li <= ag ? '0 : sp; if (ag) nd <= 1'b0; ag <= 1'b0; st <= S_SWEEP; end
                    else if (pin && !pfl) begin pin <= 1'b0; li <= '0; st <= S_CLR; end
                    else if (miss) begin
                        li <= a2[vp][LW+1 +: IX]; nt <= a2[vp][MA -: TW]; m_req <= 1'b1;
                        if (old_d[vp]) begin lt <= old_t[vp]; m_we <= 1'b1; st <= S_WB; end
                        else begin lt <= a2[vp][MA -: TW]; m_we <= 1'b0; st <= S_FILL; end
                    end
                end
                S_WB: begin
                    if (m_wr_next) k <= k + LW'(B);
                    if (m_done) begin
                        k <= '0;
                        if (swb) begin swb <= 1'b0; li <= li + 1'b1; st <= (&li) ? S_RUN : S_SWEEP; if (&li) begin dty <= nd; if (!ag) pfl <= 1'b0; end end
                        else begin lt <= nt; m_req <= 1'b1; m_we <= 1'b0; st <= S_FILL; end
                    end
                end
                S_FILL: begin if (m_rd_valid) k <= k + LW'(B); if (m_done) st <= S_RUN; end
                S_SWEEP: if (act) begin sp <= li; st <= S_RUN; end
                    else if (swc) begin lt <= old_t0; swb <= 1'b1; k <= '0; m_req <= 1'b1; m_we <= 1'b1; st <= S_WB; end
                    else begin li <= li + 1'b1; if (&li) begin st <= S_RUN; dty <= nd; if (!ag) pfl <= 1'b0; end end
                default: begin
                    if (cf) k <= k + LW'(B);
                    if (!cf || (&k[LW-1:RW])) begin li <= li + 1'b1; dty <= 1'b0; if (&li) begin st <= S_RUN; cf <= 1'b0; end end
                end
            endcase
            if (flush) begin pfl <= 1'b1; ag <= 1'b1; end
        end
    end
`ifdef TINYGPU_STATS
    (* keep *) reg [31:0] n_ld, n_ln, n_mi, n_wb, n_st, n_fc, n_wc, n_sw, n_ms;
    // per 2^16 cycles: loads that waited in stage 2, by how many misses they had; what the fills were for (address / 2^16)
`ifdef DC_TRACE
    // every pair of addresses that reaches stage 2: cycle, store?, line and word of both (or -), for dcsim.py
    reg [31:0] tcy; always @(posedge clk) if (reset) tcy <= 0; else begin tcy <= tcy + 1;
        if (ld2 && v1) $display("DT %0d %0d %0d %0d %0d %0d", tcy, w1, |m1[0], n2[0][MA:1], |m1[1], n2[1][MA:1]);
    end
`endif
    reg [15:0] tk; reg [31:0] n_act, n_v2; always @(posedge clk) if (reset) begin tk <= 0; n_act <= 0; n_v2 <= 0; end else begin
        tk <= tk + 1; if (act) n_act <= n_act + 1; if (v2) n_v2 <= n_v2 + 1;
        if (&tk) $display("DCACHE at 65536: reads=%0d answers=%0d misses=%0d write-backs=%0d fill=%0d evict=%0d act=%0d v2=%0d storemiss=%0d", n_ld, n_ln, n_mi, n_wb, n_fc, n_wc, n_act, n_v2, n_ms);
    end
    always @(posedge clk) if (reset) begin n_ld <= 0; n_ln <= 0; n_mi <= 0; n_wb <= 0; n_st <= 0; n_fc <= 0; n_wc <= 0; n_sw <= 0; n_ms <= 0; end else begin
        if (st == S_FILL) n_fc <= n_fc + 1;                      // the fills, the write-backs before one, the sweeps and clears
        if (st == S_WB && !swb) n_wc <= n_wc + 1;
        if (st == S_SWEEP || st == S_CLR || (st == S_WB && swb)) n_sw <= n_sw + 1;
        if (miss && !pin && w2) n_ms <= n_ms + 1;
        if (go && !w2) begin n_ld <= n_ld + 1; n_ln <= n_ln + $countones(m2[0] | m2[1]); end
        if (miss && !pin) n_mi <= n_mi + 1;
        if (m_req && m_ack && m_we) n_wb <= n_wb + 1;
        if (st != S_RUN) n_st <= n_st + 1;
        if (flush) $display("DCACHE so far: reads=%0d answers=%0d misses=%0d write-backs=%0d stalled=%0d fill=%0d evict=%0d sweep=%0d storemiss=%0d", n_ld, n_ln, n_mi, n_wb, n_st, n_fc, n_wc, n_sw, n_ms);
    end
`endif
endmodule
