`default_nettype none
// The kernels' data cache (matrices, headers: all that is neither in the shared nor in the vertex memory), for CH lanes.
// > The block RAMs' both ports read: two addresses a cycle, that of the first and that of the last lane that waits, and every lane that waits
//   for one of the two is answered. (The vertices are sorted by bone: the lanes of a warp want 2 or 3 different matrices, neighbours the same.)
//   Stores go one lane a cycle, through port a. NR = 1: only the first lane's address, one copy of the tags less.
// > 2^IX lines of 2^LW words (32 bits; a bone's two matrices are 25), direct mapped, write back, tagged with the SDRAM address: the lines stay when the next kernel comes with
//   other bases. inv drops them all (a launch list's start: the host may have written), flush writes the changed ones back when the
//   cache has had nothing to do for a while (busy until then); lbusy: the next launch has to wait.
// > A store that misses takes its line without reading it (WNR = 1): what it stores is noted below, the tag says that the rest is not here (part). A load from such a line writes
//   the stored words back and reads the line. Kernels mostly write whole records, so nearly all of those reads were for nothing.
// > Region 3 (WNR = 0: only there, and only for a line's first word): lines of which the kernel writes the first word before the others (all that matter): they are not read before.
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
    parameter NR = 2,           // addresses a cycle (2 or 1)
    parameter WNR = 1,          // 1: a store that misses does not read the line
    parameter NB = 0,           // misses under way at a time (1, 2, 4, 8; NR = 1, WNR = 1, RW = 2). Hits go on meanwhile, a lane that misses is told to come again (rm). 0: everything waits for the line
    parameter NV = 2            // NB: changed lines that wait to be written back (1, 2, 4)
) (
    input wire clk, input wire reset, input wire inv, input wire flush, output wire busy, output wire lbusy,
    input wire [MA-1:0] base, input wire [MA-1:0] base1, input wire [MA-1:0] base2, input wire [MA-1:0] base3,
    input wire [CH-1:0] rv, input wire [AW-1:0] ra [CH-1:0], output reg [CH-1:0] rr, output wire [15:0] rd [CH-1:0], output wire [15:0] rd_hi [CH-1:0],
    input wire [CH-1:0] wv, input wire [AW-1:0] wa [CH-1:0], input wire [15:0] wd [CH-1:0], input wire [CH-1:0] ww, input wire [15:0] wd_hi [CH-1:0], output reg [CH-1:0] wr,
    output reg m_req, output reg m_we, output wire [MA-1:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_wr_next, output wire [(32<<RW)-1:0] m_wdata, output wire [(2<<RW)-1:0] m_wskip,
    input wire m_rd_valid, input wire [(32<<RW)-1:0] m_rdata, input wire m_done,
    // NB: rm: these lanes' line is on its way: they ask no more until bit rm_id (one of them is set) of mbusy is 0. rm_sp: their place is kept for somebody who has not come for his line yet: he goes first
    output wire [CH-1:0] rm, output wire [((NB > 0) ? NB : 1)-1:0] rm_id, output wire rm_sp, output wire [((NB > 0) ? NB : 1)-1:0] mbusy
);
    // (each block has a register of its own for the reset, a cycle later: one for all of them was a net over the whole chip; timing)
    reg rst_q /* synthesis syn_preserve = 1 */; always @(posedge clk) rst_q <= reset;
    localparam P = 2, CB = $clog2(CH), TW = MA - LW - IX;
    localparam S_RUN = 3'd0, S_WB = 3'd1, S_FILL = 3'd2, S_SWEEP = 3'd3, S_CLR = 3'd4;
    reg [2:0] st;
    wire go;                                    // stage 2 is free after this cycle
    function automatic [MA-1:0] rb(input [17:0] a, input [MA-1:0] b0, b1, b2, b3); case (a[17:16]) 2'd0: rb = a[15] ? b1 : b0; 2'd1: rb = b1; 2'd2: rb = b2; default: rb = b3; endcase endfunction
    // ---- 0: the first and the last lane that ask (one instruction's lanes all load or all store)
    // Stage 1 has two places, taken in turn: a request goes into a free one, so whether stage 2 goes on (its tags' compare) is not asked for that (timing); with one always
    // moving on the other is free: a request a cycle as before
    reg [1:0] sv, sw, se; reg sr, sn; reg [CH-1:0] so [1:0]; reg [AW-1:0] sa [1:0][1:0];      // sr: the older one, sn: the next to fill
    wire v1 = sv[sr], w1 = sw[sr], e1 = se[sr]; wire [AW-1:0] a1 [1:0]; assign a1[0] = sa[sr][0], a1[1] = sa[sr][1]; 
    // what the chosen lane stores: fetched from the lane when stage 1 goes on, not kept here (it waits with it until it is answered; so: one bit a lane). Kept, it hung on the net of the choice, which came late (timing)
    reg [15:0] d1, h1; always @(*) begin d1 = '0; h1 = '0; for (int c = 0; c < CH; c = c + 1) begin d1 = d1 | (wd[c] & {16{so[sr][c]}}); h1 = h1 | (wd_hi[c] & {16{so[sr][c]}}); end end
    wire [CH-1:0] mm [1:0][1:0]; reg [CH-1:0] m2 [1:0];      // mm: the lanes each place serves
    wire [CH-1:0] m1 [1:0];                     // the lanes stage 1 serves
    reg kv, kw; reg [CH-1:0] kx;               // (see below)
    // (what stage 2 has and what is answered in this cycle asks no more)
    wire [CH-1:0] ask = (rv | wv) & ~(m2[0] | m2[1] | rr | wr | rm), need = ask & ~({CH{kv}} & kx) & ~({CH{sv[0]}} & (mm[0][0] | mm[0][1])) & ~({CH{sv[1]}} & (mm[1][0] | mm[1][1]));
    // The choice is a register (kv; kx: the lanes in it), their addresses are fetched from it: the places' compares went on through the choosers of all address bits (timing).
    // While it is under way only its own lanes ask no more: another that wants the same word may be chosen too, then nobody asks when it comes to stage 1, and it passes
    // (fol: this lane loads what the lane before it loads; a cycle old, at worst a lane is chosen later: only the first of such a row is chosen, the others are answered with it)
    reg [CH-1:0] fol; wire [CH-1:0] fe; assign fe[0] = 1'b0; for (genvar c = 1; c < CH; c = c + 1) begin : fo wire e; eq_l #(.N(AW)) q (.a(ra[c]), .b(ra[c-1]), .y(e)); assign fe[c] = e && rv[c] && rv[c-1]; end
    always @(posedge clk) fol <= rst_q ? '0 : fe;
    wire [CH-1:0] cnd = need & ~fol; wire any0 = |cnd, w0 = !(|(need & rv));
    // (by fours: which four, and which of each four; lane after lane it was a chain of ten LUTs. Nobody uses c0, c1 when no lane asks)
    localparam FG = (CH + 3) / 4, FB = (FG > 1) ? $clog2(FG) : 1;
    reg [CB-1:0] c0, c1; reg [FB-1:0] f0, f1; wire [FG-1:0] fa; wire [2*FG-1:0] i0, i1; wire [FG*4-1:0] askp; assign askp = cnd;      // (not named n4: Gowin's synthesis gives its own nets such names, and stopped)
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
    // what the chosen lanes ask for: first within each four, then the four (timing: the lane's number was one net to all the choosers)
    reg [FB-1:0] kf0, kf1; reg [2*FG-1:0] ki0, ki1;
    // With nothing under way (no choice, both places free) nobody needs to be compared: the choice is made of ask itself and goes into a place at once, a cycle earlier (a chooser of its own: timing)
    // (and only when stage 2 is empty and nobody is being answered, seen from registers: then ask is what the lanes say, and the choice need not wait for it: timing)
    reg ran; always @(posedge clk) ran <= run2;
    wire dir = !kv && sv == 2'b00 && !v2 && !ran, wd_ = !(|rv); wire [FG*4-1:0] askd; assign askd = (rv | wv) & ~fol; wire anyd = |askd;
`ifdef SB_SIM
    reg [15:0] sdx [1:0], shx [1:0]; always @(posedge clk) for (int s = 0; s < 2; s = s + 1) if (sn == s[0] && !sv[s]) begin sdx[s] <= wd0[xf0][15:0]; shx[s] <= wd0[xf0][31:16]; end
    always @(posedge clk) if (!rst_q) begin
        if (dir && ask != (rv | wv)) $display("SB_ERROR t=%0t dcache: dir", $time);
        if (ld2 && v1 && w1 && (d1 != sdx[sr] || (e1 && h1 != shx[sr]) || !(|(so[sr] & wv)))) $display("SB_ERROR t=%0t dcache: what is stored changed", $time);
    end
`endif
    wire [FG-1:0] fad; wire [2*FG-1:0] id0, id1; reg [FB-1:0] fd0, fd1;
    for (genvar f = 0; f < FG; f = f + 1) begin : fourd
        assign fad[f] = |askd[4*f +: 4];
        assign id0[2*f +: 2] = {!askd[4*f] && !askd[4*f+1], !askd[4*f] && (askd[4*f+1] || !askd[4*f+2])}; assign id1[2*f +: 2] = {askd[4*f+3] || askd[4*f+2], askd[4*f+3] || (!askd[4*f+2] && askd[4*f+1])};
    end
    always @(*) begin
        fd0 = '0; fd1 = '0;
        for (int f = FG - 1; f >= 0; f = f - 1) if (fad[f]) fd0 = FB'(f);
        for (int f = 0; f < FG; f = f + 1) if (fad[f]) fd1 = FB'(f);
    end
    wire [FB-1:0] xf0 = kv ? kf0 : fd0, xf1 = kv ? kf1 : fd1; wire [2*FG-1:0] xi0 = kv ? ki0 : id0, xi1 = kv ? ki1 : id1; wire xw = kv ? kw : wd_;
    wire [AW-1:0] ra0 [FG-1:0], ra1 [FG-1:0], wa0 [FG-1:0]; wire [32:0] wd0 [FG-1:0]; wire [3:0] oh0 [FG-1:0];
    for (genvar f = 0; f < FG; f = f + 1) begin : ch4
        assign ra0[f] = ra[4*f + 32'(xi0[2*f +: 2])]; assign ra1[f] = ra[4*f + 32'(xi1[2*f +: 2])]; assign wa0[f] = wa[4*f + 32'(xi0[2*f +: 2])];
        assign wd0[f] = {ww[4*f + 32'(xi0[2*f +: 2])], wd_hi[4*f + 32'(xi0[2*f +: 2])], wd[4*f + 32'(xi0[2*f +: 2])]}; assign oh0[f] = 4'd1 << xi0[2*f +: 2];
    end
`ifdef SB_SIM
    reg [CB-1:0] kc0, kc1; always @(posedge clk) if (!kv || !sv[sn]) begin kc0 <= dir ? CB'({fd1, id1[2*fd1 +: 2]}) : c0; kc1 <= c1; end
    always @(posedge clk) if (!rst_q && kv) begin
        if (kw && !wv[kc0]) $display("SB_ERROR t=%0t dcache: a store went away", $time);
        if (ra0[kf0] != ra[kc0] || ra1[kf1] != ra[kc1] || wa0[kf0] != wa[kc0] || wd0[kf0] != {ww[kc0], wd_hi[kc0], wd[kc0]}) $display("SB_ERROR t=%0t dcache lanes", $time);
        for (int c = 0; c < CH; c = c + 1) if ((kf0 == FB'(c / 4) && oh0[c / 4][c % 4]) != (kc0 == CB'(c))) $display("SB_ERROR t=%0t dcache lane %0d", $time, c);
    end
`endif
    // ---- 1
    for (genvar c = 0; c < CH; c = c + 1) begin : mt
        // (each once, from LUTs: from == and != the synthesis made three carry chains a lane)
        for (genvar s = 0; s < 2; s = s + 1) begin : pl
            wire e0, e1; eq_l #(.N(AW)) q0 (.a(ra[c]), .b(sa[s][0]), .y(e0)), q1 (.a(ra[c]), .b(sa[s][1]), .y(e1));
            assign mm[s][0][c] = sw[s] ? so[s][c] : ask[c] && rv[c] && e0;
            assign mm[s][1][c] = NR > 1 && !sw[s] && ask[c] && rv[c] && e1 && !e0;
        end
        assign m1[0][c] = mm[sr][0][c]; assign m1[1][c] = mm[sr][1][c];
    end
    reg v2, w2; reg [MA:0] a2 [1:0]; reg [15:0] d2, h2; reg e2, nf2;       // (nf2: region 3)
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
    // NB (below, nb): s2h: stage 2 waits a cycle; im: this line is under way; cm: one that has come writes its tag (line cmq, {part, tag} cmt); al2: a miss goes into the queue; als: the sweep's line does
    wire s2h, im, cm, al2, als, nbz, nbq; wire [IX-1:0] cmq; wire [TW:0] cmt; wire cpy, nfw, mq, mqw; wire [IX+LW-1:0] pb; wire [MA-1:0] nma; wire [(32<<RW)-1:0] nwd; wire [(2<<RW)-1:0] nws;
    wire run2 = v2 && st == S_RUN && !s2h;
    wire nof = w2 && (WNR != 0 || nf2 && a2[0][LW:1] == '0) && run2 && mis[0] && !old_d[0] && !im;      // a store takes the line unread (region 3: a store to a line's first word)
    wire miss = (NB != 0) ? al2 : run2 && (|mis) && !nof;
    wire sdo = run2 && w2 && hit[0] && !im;     // a lane's store
    assign go = run2 && ((NB != 0) ? !nof : !(|mis));          // (NB: nobody stands in the way of those that hit)
    reg [IX-1:0] li; reg [TW-1:0] lt; reg [LW-1:0] k;          // the line being moved, swept
    reg dty, nd;                                // some line is changed; one has been since the sweep began
    reg pfl, pin;                               // asked to write back, to drop
    reg ag; reg [IX-1:0] sp; reg [5:0] idl;     // the sweep: from the first line on; its line when a request came; cycles without a request
    wire act = (|ask) || kv || v1 || v2;              // (= any0 || kv || v1 || v2: with kv = v1 = 0 need is ask; so no compare is in the sweep's way: timing)
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && act != ((|need) || kv || v1 || v2)) $display("SB_ERROR t=%0t dcache act", $time);
`endif
    wire [IX-1:0] ti = cm ? cmq : (st == S_RUN) ? a2[0][LW+1 +: IX] : li;
    wire fdone = NB == 0 && st == S_FILL && m_done;
    wire old_d0, old_v0, old_p0; wire [TW-1:0] old_t0; wire [P-1:0] old_p;      // (old_p: part)
    wire swc = st == S_SWEEP && old_d0 && old_v0;
    reg swb;                                    // the write-back is the sweep's
    wire wdone = NB == 0 && st == S_WB && m_done;
    wire wst = WNR != 0 && w2;                  // a store's line was written back: it is only not changed any more, nof follows
    wire twe = cm || fdone || nof || sdo || st == S_CLR || (wdone && (swb || wst));
    wire [TW+2:0] twd = cm ? {cmt[TW], 2'b01, cmt[TW-1:0]} : {WNR != 0 && ((st == S_RUN) ? nof || old_p[0] : st == S_WB && old_p0), sdo, st != S_CLR, (st == S_RUN) ? a2[0][MA -: TW] : lt};
    // ---- memories
    wire [IX+LW-1:0] pa = (NB != 0 || st == S_RUN) ? a2[0][IX+LW:1] : {li, k};      // (NB: the lines that come and go use port b)
    wire fw = NB == 0 && st == S_FILL && m_rd_valid;
    wire [1:0] we = fw ? 2'b11 : sdo ? {e2 || a2[0][0], e2 || !a2[0][0]} : 2'b00;
    wire [31:0] std = {e2 ? h2 : d2, d2};
    localparam B = 1 << RW;
    wire [31:0] q [P-1:0][B-1:0];
    genvar g;
    generate for (g = 0; g < B; g = g + 1) begin : cp
        wire [IX+LW-1:0] aa = pa, ab = (NB != 0) ? pb : a2[1][IX+LW:1]; wire [31:0] wdb = (NB != 0) ? m_rdata[32*g +: 32] : 32'd0; wire [31:0] wdt = fw ? m_rdata[32*g +: 32] : std; wire me = fw || RW == 0 || (IX+LW)'(aa % B) == (IX+LW)'(g);
        smb_ram #(.AB(IX + LW - RW)) lo (.clk(clk), .wa(we[0] && me), .a(aa[IX+LW-1:RW]), .da(wdt[15:0]), .qa(q[0][g][15:0]), .wb(nfw), .b(ab[IX+LW-1:RW]), .db(wdb[15:0]), .qb(q[1][g][15:0]));
        smb_ram #(.AB(IX + LW - RW)) hi (.clk(clk), .wa(we[1] && me), .a(aa[IX+LW-1:RW]), .da(wdt[31:16]), .qa(q[0][g][31:16]), .wb(nfw), .b(ab[IX+LW-1:RW]), .db(wdb[31:16]), .qb(q[1][g][31:16]));
    end
    for (g = 0; g < P; g = g + 1) if (g >= NR) begin : nt
        assign hit[g] = 1'b0; assign old_d[g] = 1'b0; assign old_p[g] = 1'b0; assign old_t[g] = '0;
    end else begin : tg
        (* ram_style = "block", no_rw_check *) reg [TW+2:0] tag [0:(1<<IX)-1];      // {part, changed, valid, address}
        reg [TW+2:0] tq, by; reg bv;
        wire xe = ld2 ? ti == n2[g][LW+1 +: IX] : ti == a2[g][LW+1 +: IX];      // (compared side by side: ld2 comes late)
        wire [TW+2:0] te = bv ? by : tq;
        always @(posedge clk) begin
            if (twe) tag[ti] <= twd;
            if (ld2) tq <= tag[n2[g][LW+1 +: IX]];
            if (twe && xe) begin bv <= 1'b1; by <= twd; end else if (ld2) bv <= 1'b0;
        end
        assign hit[g] = te[TW] && te[TW-1:0] == a2[g][MA -: TW] && !(te[TW+2] && !w2);
        assign old_d[g] = te[TW+1] && te[TW]; assign old_p[g] = te[TW+2]; assign old_t[g] = te[TW-1:0];
    end endgenerate
    (* ram_style = "block", no_rw_check *) reg [TW+2:0] tags [0:(1<<IX)-1];     // the sweep's: read for the next cycle's li
    reg [TW+2:0] sq;
    wire swn = (st == S_SWEEP && (!swc || als) && !act) || (wdone && swb);        // the sweep's next line
    wire [IX-1:0] sx = (st == S_RUN) ? (ag ? '0 : sp) : swn ? li + 1'b1 : li;
    always @(posedge clk) begin if (twe) tags[ti] <= twd; sq <= tags[sx]; end
    assign {old_p0, old_d0, old_v0, old_t0} = sq;
    // ---- the stored half words
    localparam RI = IX + LW - RW, RK = (RW > 0) ? RW : 1; reg cf;             // (cf: S_CLR goes through all of them, after a rst_q)
    (* ram_style = "block", no_rw_check *) reg [2*B-1:0] mka [0:(1<<RI)-1]; (* ram_style = "block", no_rw_check *) reg [2*B-1:0] mkb [0:(1<<RI)-1];
    reg [2*B-1:0] maq, mby, mbq, mqd; reg mbv, wcl, mqe; reg [RI-1:0] wca, mqa;      // (mqe, mqa, mqd: the write of the cycle before)
    wire [RK-1:0] mo = (RW > 0) ? a2[0][RK:1] : '0;
    wire mwe = sdo || wcl || (st == S_CLR && cf);
    wire [RI-1:0] mwa = sdo ? a2[0][IX+LW:RW+1] : wcl ? wca : {li, k[LW-1:RW]};
    wire mh = mqe && mqa == a2[0][IX+LW:RW+1];      // (compared after n2 has become a2: timing)
    wire [2*B-1:0] mwd = sdo ? (mh ? mqd : mbv ? mby : maq) | ((2*B)'(we) << {mo, 1'b0}) : '0;
    always @(posedge clk) begin
        if (mwe) mka[mwa] <= mwd; if (ld2) maq <= mka[n2[0][IX+LW:RW+1]];
        mqe <= mwe; mqa <= mwa; mqd <= mwd; mbv <= !ld2 && (mh || mbv); if (mh) mby <= mqd;
    end
    always @(posedge clk) begin if (mwe) mkb[mwa] <= mwd; mbq <= mkb[(NB != 0) ? pb[IX+LW-1:RW] : {li, k[LW-1:RW]}]; end
    always @(posedge clk) begin wcl <= !rst_q && ((NB != 0) ? cpy : st == S_WB && m_wr_next); wca <= (NB != 0) ? pb[IX+LW-1:RW] : {li, k[LW-1:RW]}; end      // (a beat has gone: its bits)
    assign m_wskip = (NB != 0) ? nws : ~mbq;
    // ---- NB: the misses under way, a ring: ha: the next to fill in, hc: to copy to a victim buffer, hr: to be asked for, lq[lr]: whose words come.
    // qv: taken; qw: its old line is not copied yet; qc: it is, its line can be asked for. qd: the old line is changed; ql: a line is read, else it is only made clean (a store's, the sweep's, qs).
    // qi: line, qo, qn: old tag, {part, new tag}.
    // A line that has come, or was made clean, is kept (kp) until somebody has used it (or for 1,023 cycles: never seen): else two that want the same place push each other out for ever. Who wants the place
    // meanwhile is told so (rm_sp)
    generate if (NB != 0) begin : nb
        localparam MB = (NB > 1) ? $clog2(NB) : 1, VB = (NV > 1) ? $clog2(NV) : 1, B4 = LW - RW;
        function automatic [MB-1:0] nx(input [MB-1:0] x); nx = (x == MB'(NB - 1)) ? '0 : x + 1'b1; endfunction
        function automatic [VB-1:0] nxv(input [VB-1:0] x); nxv = (x == VB'(NV - 1)) ? '0 : x + 1'b1; endfunction
        reg [NB-1:0] qv, qw, qc, qd, ql, qs, kp; reg [IX-1:0] qi [NB-1:0];
        (* ram_style = "distributed" *) reg [TW-1:0] qo [0:NB-1]; (* ram_style = "distributed" *) reg [TW:0] qn [0:NB-1];
        reg [MB-1:0] ha, hc, hr, lw, lr; reg [MB-1:0] lq [NB-1:0]; wire [MB-1:0] hf = lq[lr];
        reg cmr; reg [IX-1:0] cmiq; reg [TW:0] cmtq; reg [NB-1:0] cmo; assign cm = cmr, cmq = cmiq, cmt = cmtq;      // (from registers: stage 2 waits for it)
        assign s2h = cmr || (w2 && wcl);        // (wcl: port a of the masks is taken)
        assign mbusy = qv & ~({NB{cmr}} & cmo);
        wire [NB-1:0] eq; for (genvar m = 0; m < NB; m = m + 1) begin : cmp eq_l #(.N(IX)) c (.a(qi[m]), .b(a2[0][LW+1 +: IX]), .y(eq[m])); end
        assign im = |(qv & eq); wire km = |(kp & eq), any2 = |m2[0], nof0 = w2 && !old_d[0];      // (a store takes a place that is not changed at once, also a kept one: it is through then)
        wire ful = qv[ha] || kp[ha] || (pin && !pfl);
        assign al2 = run2 && any2 && !im && !hit[0] && !nof0 && !km && !ful;
        wire put = run2 && any2 && (im || (!hit[0] && !nof0));      // the lanes are told (also when the queue is full)
        reg [CH-1:0] rmr; reg [NB-1:0] rmi; reg rms; assign rm = rmr, rm_id = rmi, rm_sp = rms;
        always @(posedge clk) begin
            rmr <= (rst_q || !put) ? '0 : m2[0]; rms <= !im && (km || (ful && !qv[ha]));
            for (int m = 0; m < NB; m = m + 1) rmi[m] <= (im || km) ? eq[m] && (qv[m] || kp[m]) : ha == MB'(m);
        end
        // the sweep's line goes into the queue
        assign als = swc && !act && !qv[ha] && !kp[ha]; wire alc = al2 || als, swp = st == S_SWEEP;
        always @(posedge clk) if (!qv[ha] && !kp[ha]) begin       // (written all the time while the place is free: whether it is a miss comes late)
            qd[ha] <= swp || old_d[0]; ql[ha] <= !swp && !w2; qs[ha] <= swp; qi[ha] <= swp ? li : a2[0][LW+1 +: IX];
            qo[ha] <= swp ? old_t0 : old_t[0]; qn[ha] <= swp ? {old_p0, old_t0} : w2 ? {old_p[0], old_t[0]} : {1'b0, a2[0][MA -: TW]};
        end
        // the words that come, else a changed line goes out to a victim buffer
        reg [B4-1:0] fk, ck; reg [VB-1:0] va, vw; reg [NV-1:0] vv, vf; reg [MA-LW-1:0] vad [NV-1:0] /* synthesis syn_ramstyle="registers" */;      // victims: the next to fill, to write; taken, full
        assign nfw = m_rd_valid && st != S_CLR;            // (S_CLR: words that were asked for before a reset)
        assign cpy = qw[hc] && qd[hc] && !vv[va] && !m_rd_valid; wire cps = qw[hc] && !qd[hc];
        assign pb = m_rd_valid ? {qi[hf], fk, RW'(0)} : {qi[hc], ck, RW'(0)};
        (* ram_style = "distributed" *) reg [(34<<RW)-1:0] vd [0:(NV<<B4)-1]; reg cpq; reg [VB+B4-1:0] cpa, wa_; reg [(34<<RW)-1:0] wq;
        wire [(32<<RW)-1:0] q1; for (genvar b = 0; b < B; b = b + 1) begin : vq assign q1[32*b +: 32] = q[1][b]; end
        reg [B4-1:0] wk; reg wbz; reg [1:0] wdl; wire wlast = wbz && m_wr_next && (&wk);
        wire [VB+B4-1:0] vra = {vw, wk};
        always @(posedge clk) begin
            cpq <= cpy && !rst_q; cpa <= {va, ck};
            if (cpq) vd[cpa] <= {~mbq, q1};
            wq <= vd[vra];
        end
        assign nwd = wq[(32<<RW)-1:0], nws = wq[(34<<RW)-1 -: (2<<RW)] | {(2<<RW){!wbz}};      // (!wbz: a write from before a reset: nothing more of it)
        // the requests: a read first, but not of a line that still waits here to be written. rad: the line of hr, a cycle late (hrs: it is)
        reg [MA-LW-1:0] rad; reg hrs; wire [NV-1:0] vh; for (genvar v = 0; v < NV; v = v + 1) begin : hz wire e; eq_l #(.N(MA-LW)) c (.a(vad[v]), .b(rad), .y(e)); assign vh[v] = vv[v] && e; end wire rhz = |vh;
        wire flast = &fk, rok = qc[hr] && ql[hr] && hrs && !rhz && !m_req, rsk = qc[hr] && !ql[hr] && !flast;      // (!flast: the line that comes finishes then)
        wire wok = vf[vw] && !wbz && !m_req; assign mq = rok || wok, mqw = !rok;
        reg [MA-LW-1:0] ma; assign nma = {ma, LW'(0)};
        wire fe = nfw && flast; wire [MB-1:0] fi = flast ? hf : hr;
        always @(posedge clk) begin
            rad <= {qn[hr][TW-1:0], qi[hr]}; if (!m_req) ma <= rok ? rad : vad[vw];
            cmiq <= qi[fi]; cmtq <= qn[fi]; for (int m = 0; m < NB; m = m + 1) cmo[m] <= fi == MB'(m);
        end
        reg [9:0] kt;
        always @(posedge clk) if (rst_q) begin
            qv <= '0; qw <= '0; qc <= '0; kp <= '0; kt <= '0; ha <= '0; hc <= '0; hr <= '0; lw <= '0; lr <= '0; cmr <= 1'b0; hrs <= 1'b0;
            fk <= '0; ck <= '0; va <= '0; vw <= '0; vv <= '0; vf <= '0; wk <= '0; wbz <= 1'b0; wdl <= '0;
        end else begin
            if (cmr) begin for (int m = 0; m < NB; m = m + 1) if (cmo[m]) begin qv[m] <= 1'b0; kp[m] <= !qs[m]; end kt <= '0; end else if (|kp) kt <= kt + 1'b1;
            if ((&kt) || st == S_CLR) kp <= '0; else if (run2 && any2 && !im && (hit[0] || nof0)) kp <= kp & ~eq;
            if (alc) begin qv[ha] <= 1'b1; qw[ha] <= 1'b1; ha <= nx(ha); end
            if (cpy) ck <= ck + 1'b1;
            if (cps || (cpy && (&ck))) begin qw[hc] <= 1'b0; qc[hc] <= 1'b1; hc <= nx(hc); end
            if (cpy && (&ck)) begin vv[va] <= 1'b1; vf[va] <= 1'b1; vad[va] <= {qo[hc], qi[hc]}; va <= nxv(va); end
            hrs <= !(rok || rsk); if (rok || rsk) begin qc[hr] <= 1'b0; hr <= nx(hr); end
            if (rok) begin lq[lw] <= hr; lw <= nx(lw); end
            cmr <= rsk || fe; if (nfw) fk <= fk + 1'b1; if (fe) lr <= nx(lr);
            if (wok && !rok) wbz <= 1'b1;
            if (wbz && m_wr_next) wk <= wk + 1'b1;
            wdl <= {wdl[0], wlast};             // (ddr_ports.sv: two cycles after the last beat was asked for the write's command is in the queue, before every read that starts then; its done comes in that cycle too)
            if (wdl[1]) begin wbz <= 1'b0; vv[vw] <= 1'b0; vf[vw] <= 1'b0; vw <= nxv(vw); end
        end
        assign nbq = |qv, nbz = (|qv) || (|vv) || cpq;
`ifdef SB_SIM
        reg [NB-1:0] sl; always @(posedge clk) begin      // (sl: asked for, not here yet)
            if (rst_q) sl <= '0; else begin if (rok) sl[hr] <= 1'b1; if (fe) sl[hf] <= 1'b0; end
            if (!rst_q && nfw && !(sl[hf] && qv[hf])) $display("SB_ERROR t=%0t dcache: words for nobody", $time);
            if (!rst_q && (&kt)) $display("SB_NOTE t=%0t dcache: a line kept for nobody", $time);
            if (!rst_q && alc && qv[ha]) $display("SB_ERROR t=%0t dcache: queue", $time);
        end
        integer nmi = 0, nput = 0, nful = 0, nbw = 0, nkt = 0; always @(posedge clk) if (!rst_q) begin nmi = nmi + 32'(al2); nput = nput + 32'(put && !al2); nful = nful + 32'(put && !im && !km && ful); nbw = nbw + 32'(|qv); nkt = nkt + 32'(&kt); end
        final $display("NB cache: misses %0d, joined %0d, queue full %0d, cycles with some under way %0d, kept for nobody %0d", nmi, nput, nful, nbw, nkt);
        initial if (NR != 1 || WNR != 1 || RW == 0 || CH > 32) begin $display("ERROR dcache_dp: NB needs NR = 1, WNR = 1, RW > 0"); $finish; end
`endif
    end else begin : nnb
        assign s2h = 1'b0, im = 1'b0, cm = 1'b0, cmq = '0, cmt = '0, al2 = 1'b0, als = 1'b0, nbz = 1'b0, nbq = 1'b0, cpy = 1'b0, nfw = 1'b0, mq = 1'b0, mqw = 1'b0, pb = '0, nma = '0, nwd = '0, nws = '0;
        assign rm = '0, rm_id = '0, rm_sp = 1'b0, mbusy = '0;
    end endgenerate
    // ---- 3: the answer
    reg [1:0] o3; reg [CH-1:0] s3; localparam RL = (RW > 0) ? RW : 1; reg [RL-1:0] r3 [1:0];     // (r3: the bank of the port's word)
    always @(posedge clk) begin r3[0] <= RL'(a2[0][RL:1]); r3[1] <= RL'(a2[1][RL:1]); end
    wire [31:0] qp [1:0]; assign qp[0] = q[0][(RW == 0) ? '0 : r3[0]]; assign qp[1] = q[1][(RW == 0) ? '0 : r3[1]];
    wire [15:0] qh [1:0]; for (g = 0; g < 2; g = g + 1) begin : hf wire [15:0] h /* synthesis syn_keep=1 */; assign h = o3[g] ? qp[g][31:16] : qp[g][15:0]; assign qh[g] = h; end    // (the half word asked for, once a port)
    for (g = 0; g < CH; g = g + 1) begin : an
        assign rd[g] = s3[g] ? qh[1] : qh[0]; assign rd_hi[g] = s3[g] ? qp[1][31:16] : qp[0][31:16];
    end
    assign m_addr = (NB != 0) ? nma : {lt, li, LW'(0)}; assign m_nb = 6'(1 << (LW - 3)); for (g = 0; g < B; g = g + 1) begin : mw assign m_wdata[32*g +: 32] = (NB != 0) ? nwd[32*g +: 32] : q[0][g]; end
    reg [TW-1:0] nt;                            // the line to read after a write-back
    assign busy = nbz || st != S_RUN || flush || inv || pfl || pin; assign lbusy = inv || pin || st == S_CLR;
    always @(posedge clk) begin
        rr <= '0; wr <= '0;
        if (rst_q) begin
            st <= S_CLR; cf <= 1'b1; li <= '0; k <= '0; sv <= 2'b00; kv <= 1'b0; sr <= 1'b0; sn <= 1'b0; v2 <= 1'b0; m2[0] <= '0; m2[1] <= '0; m_req <= 1'b0; m_we <= 1'b0; dty <= 1'b0; nd <= 1'b0; ag <= 1'b0; sp <= '0; idl <= '0; pfl <= 1'b0; pin <= 1'b0; swb <= 1'b0;
        end else begin
            if (!kv || !sv[sn]) begin
                // (a store that went in at once: the last lane's is the next)
                kv <= dir ? anyd && wd_ && (fd0 != fd1 || id0[2*fd0 +: 2] != id1[2*fd1 +: 2]) : any0; kw <= w0; kf0 <= dir ? fd1 : f0; kf1 <= f1; ki0 <= dir ? id1 : i0; ki1 <= i1;
                for (int c = 0; c < CH; c = c + 1) kx[c] <= dir ? fd1 == FB'(c / 4) && id1[2*(c / 4) +: 2] == 2'(c % 4) : (f0 == FB'(c / 4) && i0[2*(c / 4) +: 2] == 2'(c % 4)) || (NR > 1 && !w0 && f1 == FB'(c / 4) && i1[2*(c / 4) +: 2] == 2'(c % 4));
            end
            for (int s = 0; s < 2; s = s + 1) if (sn == s[0] && !sv[s]) begin
                sv[s] <= kv || (dir && anyd); if (kv || (dir && anyd)) sn <= !sn; sw[s] <= xw; for (int c = 0; c < CH; c = c + 1) so[s][c] <= xf0 == FB'(c / 4) && oh0[c / 4][c % 4]; se[s] <= wd0[xf0][32];
                sa[s][0] <= xw ? wa0[xf0] : ra0[xf0]; sa[s][1] <= NR > 1 ? ra1[xf1] : '0;
            end
            if (ld2 && v1) begin sv[sr] <= 1'b0; sr <= !sr; end
            if (run2 && !w2 && miss) for (int p = 0; p < 2; p = p + 1) if (hit[p]) m2[p] <= '0;
            if (ld2) begin
                v2 <= v1; w2 <= w1; nf2 <= (&a1[0][17:16]) && !((AW > 18) && (a1[0][AW-1] || a1[0][OB])); e2 <= e1; d2 <= d1; h2 <= h1;
                for (int p = 0; p < 2; p = p + 1) begin
                    m2[p] <= v1 ? m1[p] : '0;
                    a2[p] <= n2[p];
                end
            end
            o3 <= {a2[1][0], a2[0][0]}; s3 <= m2[1];
            if (run2 && !w2 && !im) rr <= (hit[0] ? m2[0] : '0) | (hit[1] ? m2[1] : '0);
            if (sdo) begin wr <= m2[0]; dty <= 1'b1; nd <= 1'b1; end
            idl <= act ? 6'd0 : (&idl) ? idl : idl + 6'd1;
            if (inv) pin <= 1'b1;
            if (m_req && m_ack) m_req <= 1'b0;
            if (mq) begin m_req <= 1'b1; m_we <= mqw; end      // (NB)
            case (st)
                S_RUN: begin
                    k <= '0; swb <= 1'b0;
                    if (pfl && ag && !dty && !(pin && act)) begin pfl <= 1'b0; ag <= 1'b0; end
                    else if (pfl && !act && !nbq && (pin || (&idl))) begin li <= ag ? '0 : sp; if (ag) nd <= 1'b0; ag <= 1'b0; st <= S_SWEEP; end
                    else if (pin && !pfl && !nbz) begin pin <= 1'b0; li <= '0; st <= S_CLR; end
                    else if (NB == 0 && miss) begin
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
                        else if (wst) st <= S_RUN;
                        else begin lt <= nt; m_req <= 1'b1; m_we <= 1'b0; st <= S_FILL; end
                    end
                end
                S_FILL: begin if (m_rd_valid) k <= k + LW'(B); if (m_done) st <= S_RUN; end
                S_SWEEP: if (act) begin sp <= li; st <= S_RUN; end
                    else if (NB == 0 && swc) begin lt <= old_t0; swb <= 1'b1; k <= '0; m_req <= 1'b1; m_we <= 1'b1; st <= S_WB; end
                    else if (NB == 0 || !swc || als) begin li <= li + 1'b1; if (&li) begin st <= S_RUN; dty <= nd; if (!ag) pfl <= 1'b0; end end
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
    reg [31:0] tcy; always @(posedge clk) if (rst_q) tcy <= 0; else begin tcy <= tcy + 1;
        if (ld2 && v1) $display("DT %0d %0d %0d %0d %0d %0d", tcy, w1, |m1[0], n2[0][MA:1], |m1[1], n2[1][MA:1]);
    end
`endif
    reg [15:0] tk; reg [31:0] n_act, n_v2; always @(posedge clk) if (rst_q) begin tk <= 0; n_act <= 0; n_v2 <= 0; end else begin
        tk <= tk + 1; if (act) n_act <= n_act + 1; if (v2) n_v2 <= n_v2 + 1;
        if (&tk) $display("DCACHE at 65536: reads=%0d answers=%0d misses=%0d write-backs=%0d fill=%0d evict=%0d act=%0d v2=%0d storemiss=%0d", n_ld, n_ln, n_mi, n_wb, n_fc, n_wc, n_act, n_v2, n_ms);
    end
    always @(posedge clk) if (rst_q) begin n_ld <= 0; n_ln <= 0; n_mi <= 0; n_wb <= 0; n_st <= 0; n_fc <= 0; n_wc <= 0; n_sw <= 0; n_ms <= 0; end else begin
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
