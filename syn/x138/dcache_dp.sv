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
    parameter P2L = 0,          // 1 (one bank; NR = 1, RW = 2): q2: the other word of the 8 bytes at each answer's address, a cycle after the answer
    parameter AHD = 2,          // what nx has: 2: all, 1: no second lane, 0: nothing
    parameter P4 = 0,           // with P2L, P2S (one bank; RW = 2): q2: the three words behind the answer's in its row; p2[1]: the stores of this op are of four words, w2i: the three behind lane sl's first; p2[3:2]: 1: not word 3, 2: not word 2, 3: not words 0 and 3
    parameter P2S = 0,          // the same: p2: the stores of this op are of two words, w2i: the second one of lane sl; it goes to the other word of the 8 bytes
    parameter NV = 2            // NB: changed lines that wait to be written back (1, 2, 4)
) (
    input wire clk, input wire reset, input wire inv, input wire flush, output wire busy, output wire lbusy,
    input wire [MA-1:0] base, input wire [MA-1:0] base1, input wire [MA-1:0] base2, input wire [MA-1:0] base3,
    input wire [CH-1:0] rv, input wire [AW-1:0] ra [CH-1:0], output reg [CH-1:0] rr, output wire [15:0] rd [CH-1:0], output wire [15:0] rd_hi [CH-1:0],
    input wire [CH-1:0] wv, input wire [AW-1:0] wa [CH-1:0], input wire [15:0] wd [CH-1:0], input wire [CH-1:0] ww, input wire [15:0] wd_hi [CH-1:0], output reg [CH-1:0] wr,
    output reg m_req, output reg m_we, output wire [MA-1:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_wr_next, output wire [(32<<RW)-1:0] m_wdata, output wire [(2<<RW)-1:0] m_wskip,
    input wire m_rd_valid, input wire [(32<<RW)-1:0] m_rdata, input wire m_done,
    // NB: rm: these lanes' line is on its way: they ask no more until bit rm_id (one of them is set) of mbusy is 0 (mbusy: as it is in the next cycle, but for a miss that comes new). rm_sp: their place is kept for somebody who has not come for his line yet: he goes first
    output wire [CH-1:0] rm, output wire [((NB > 0) ? NB : 1)-1:0] rm_id, output wire rm_sp, output wire [((NB > 0) ? NB : 1)-1:0] mbusy,
    input wire [AW+21:0] nx, output wire [((P4 % 2 != 0) ? 96 : 32)-1:0] q2, output wire [CH-1:0] sl, input wire [((P4 % 4 != 0 && P4 < 4) ? 96 : 32)-1:0] w2i, input wire [((P4 != 0) ? 4 : 1)-1:0] p2, input wire hv, input wire [5:0] h          // the first lane of an op, in the first cycle it asks (it may want another memory)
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
    wire w1 = sw[sr]; reg e1; always @(*) begin e1 = 1'b0; for (int c = 0; c < CH; c = c + 1) e1 = e1 | (ww[c] & so[sr][c]); end
    // esp: the older place holds the first lane of the op behind the one in Q (nx); it goes on with hv. If one of Q's own comes first (kv), it is dropped. Of a store the last lane (el) follows in the next cycle
    wire nav, naw, nad; wire [5:0] nal, nah; wire [AW-1:0] nxa; wire n2v, n2d; wire [4:0] n2l; assign {n2v, n2d, n2l, nav, naw, nad, nal, nah, nxa} = (AHD == 0) ? '0 : nx & {{7{AHD > 1}}, {(AW+15){1'b1}}};
    reg esp, edn; reg [5:0] el; reg [CH-1:0] elx; wire esh = esp && !hv, dir2 = hv && esp && edn && !kv, kill = esh && kv; wire v1 = sv[sr] && !esh;
    wire nfl = (AW > 18) && (nxa[AW-1] || nxa[(AW > 22) ? 22 : 0]), nsv = !nfl && (nxa[17:16] == 2'd2 || nxa[17:15] == 3'd1 || (naw && nxa[17:15] == 3'd7));      // (the shared, the vertex memory)
    wire sfl = NB != 0 && nav && !nsv && !esp && !hv && !kv && sv == 2'b00; wire [AW-1:0] a1 [1:0]; assign a1[0] = sa[sr][0], a1[1] = sa[sr][1]; 
    // what the chosen lane stores: fetched from the lane when stage 1 goes on, not kept here (it waits with it until it is answered; so: one bit a lane). Kept, it hung on the net of the choice, which came late (timing)
    reg [15:0] d1, h1; always @(*) begin d1 = '0; h1 = '0; for (int c = 0; c < CH; c = c + 1) begin d1 = d1 | (wd[c] & {16{so[sr][c]}}); h1 = h1 | (wd_hi[c] & {16{so[sr][c]}}); end end
    wire [CH-1:0] mm [1:0][1:0]; reg [CH-1:0] m2 [1:0];      // mm: the lanes each place serves
    wire [CH-1:0] m1 [1:0];                     // the lanes stage 1 serves
    reg kv, kw; reg [4*((CH+3)/4)-1:0] kxl; reg [(CH+3)/4-1:0] kxg, kxh; wire [CH-1:0] kx;      // (see below. kx: the lanes of the choice, kept as: which four, and which of each four)
    wire [CH-1:0] kl_ [1:0];                   // the lanes that load what a place loads
    // (what stage 2 has and what is answered in this cycle asks no more)
    wire [CH-1:0] ask = (rv | wv) & ~(m2[0] | m2[1] | rr | wr | rm);
    wire [1:0] gs; assign gs[0] = sv[0] && !(esh && !sr), gs[1] = sv[1] && !(esh && sr);
    // (without the compares, which come late. Put together by hand, every net a LUT of four: left alone it became a chain of five; timing)
    wire [CH-1:0] as0 /* synthesis syn_keep=1 */, as1 /* synthesis syn_keep=1 */, as2 /* synthesis syn_keep=1 */, as3 /* synthesis syn_keep=1 */, as4 /* synthesis syn_keep=1 */, asl /* synthesis syn_keep=1 */, asf /* synthesis syn_keep=1 */;
    wire [1:0] gw_ /* synthesis syn_keep=1 */; assign gw_ = gs & sw;
    for (genvar c = 0; c < CH; c = c + 1) begin : asg
        assign as0[c] = (rv[c] || wv[c]) && !m2[0][c], as1[c] = !(m2[1][c] || rr[c] || wr[c] || rm[c]), as2[c] = !((gw_[0] && so[0][c]) || (gw_[1] && so[1][c])), as3[c] = !(kv && kx[c]), as4[c] = !(dir2 && elx[c]);
        assign asl[c] = as0[c] && as1[c] && as2[c] && as3[c];
    end
    wire [CH-1:0] need = asl & as4 & ~kl_[0] & ~kl_[1];
    // The choice is a register (kv; kx: the lanes in it), their addresses are fetched from it: the places' compares went on through the choosers of all address bits (timing).
    // While it is under way only its own lanes ask no more: another that wants the same word may be chosen too, then nobody asks when it comes to stage 1, and it passes
    // (fol: this lane loads what the lane before it loads; a cycle old, at worst a lane is chosen later: only the first of such a row is chosen, the others are answered with it)
    reg [CH-1:0] fol; wire [CH-1:0] fe; assign fe[0] = 1'b0; for (genvar c = 1; c < CH; c = c + 1) begin : fo wire e; eq_l #(.N(AW)) q (.a(ra[c]), .b(ra[c-1]), .y(e)); assign fe[c] = e && rv[c] && rv[c-1]; end
    always @(posedge clk) fol <= rst_q ? '0 : fe;
    localparam FG = (CH + 3) / 4, FB = (FG > 1) ? $clog2(FG) : 1; wire [FG-1:0] fa /* synthesis syn_keep=1 */;
    assign asf = as4 & ~fol; wire [CH-1:0] cnd /* synthesis syn_keep=1 */; assign cnd = asl & asf & ~kl_[0] & ~kl_[1]; wire any0 = |fa, w0 = !(|rv);      // (an op's lanes all load or all store)
    // (by fours: which four, and which of each four; lane after lane it was a chain of ten LUTs. Nobody uses c0, c1 when no lane asks)
    reg [CB-1:0] c0, c1; reg [FB-1:0] f0, f1; wire [2*FG-1:0] i0, i1; wire [FG*4-1:0] askp; assign askp = cnd;      // (not named n4: Gowin's synthesis gives its own nets such names, and stopped)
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
    for (genvar c = 0; c < CH; c = c + 1) begin : kxo assign kx[c] = (kxg[c / 4] && kxl[c]) || (NR > 1 && kxh[c / 4] && ki1[2*(c / 4) +: 2] == 2'(c % 4)); end
    reg ran; always @(posedge clk) ran <= run2;
    // (and only for an op's first lane, hv, h: to look for it here was a long way to the registers of the address; dirk: it wants this memory)
    wire [CH-1:0] as_ = rv | wv; wire dirk; wire dir = hv && !kv && sv == 2'b00 && !v2 && !ran, wd_ = !(|rv); wire [FG*4-1:0] askd; assign askd = (rv | wv) & ~fol; assign dirk = dir && as_[h[CB-1:0]];
`ifdef SB_SIM
    reg [1:0] spx; always @(posedge clk) for (int s = 0; s < 2; s = s + 1) if (sn == s[0] && !sv[s]) spx[s] <= sfl;
    integer ne1 = 0, ne2 = 0, ne3 = 0; final $display("AHEAD ops whose first lane was ready %0d, dropped %0d, ops from P %0d", ne1, ne2, ne3); always @(posedge clk) if (!rst_q) begin ne1 = ne1 + 32'(esp && hv); ne2 = ne2 + 32'(kill); ne3 = ne3 + 32'(hv); end
    always @(posedge clk) if (!rst_q && esp && hv) for (int c = 0; c < CH; c = c + 1) if (so[sr][c] && ((w1 ? wa[c] : ra[c]) != sa[sr][0] || !(w1 ? wv[c] && !rv[c] : rv[c]))) $display("SB_ERROR t=%0t dcache: not the op that was looked at", $time);
    reg [15:0] sdx [1:0], shx [1:0]; always @(posedge clk) for (int s = 0; s < 2; s = s + 1) if (sn == s[0] && !sv[s]) begin sdx[s] <= wd0[xf0][15:0]; shx[s] <= wd0[xf0][31:16]; end
    always @(posedge clk) if (!rst_q) begin
        if (dir && ask != (rv | wv)) $display("SB_ERROR t=%0t dcache: dir", $time);
        if (ld2 && v1 && w1 && !spx[sr] && (d1 != sdx[sr] || (e1 && h1 != shx[sr]) || !(|(so[sr] & wv)))) $display("SB_ERROR t=%0t dcache: what is stored changed", $time);
    end
`endif
    wire [FG-1:0] fad; wire [5:0] hx = !hv ? nah : esp ? el : h; wire [2*FG-1:0] id0 = {FG{hx[1:0]}}; wire [2*FG-1:0] id1; wire [FB-1:0] fd0 = FB'(hx[5:2]); reg [FB-1:0] fd1;
    for (genvar f = 0; f < FG; f = f + 1) begin : fourd
        assign fad[f] = |askd[4*f +: 4];
        assign id1[2*f +: 2] = {askd[4*f+3] || askd[4*f+2], askd[4*f+3] || (!askd[4*f+2] && askd[4*f+1])};
    end
    always @(*) begin
        fd1 = '0;
        for (int f = 0; f < FG; f = f + 1) if (fad[f]) fd1 = FB'(f);
    end
    wire [FB-1:0] xf0 = kv ? kf0 : fd0, xf1 = kv ? kf1 : fd1; wire [2*FG-1:0] xi0 = kv ? ki0 : id0, xi1 = kv ? ki1 : id1; wire xw = kv ? kw : wd_;
    wire [AW-1:0] ra0 [FG-1:0], ra1 [FG-1:0], wa0 [FG-1:0]; wire [32:0] wd0 [FG-1:0]; wire [3:0] oh0 [FG-1:0];
    for (genvar f = 0; f < FG; f = f + 1) begin : ch4
        assign ra0[f] = ra[4*f + 32'(xi0[2*f +: 2])]; assign ra1[f] = ra[4*f + 32'(xi1[2*f +: 2])]; assign wa0[f] = wa[4*f + 32'(xi0[2*f +: 2])];
        assign wd0[f] = {ww[4*f + 32'(xi0[2*f +: 2])], wd_hi[4*f + 32'(xi0[2*f +: 2])], wd[4*f + 32'(xi0[2*f +: 2])]}; assign oh0[f] = 4'd1 << xi0[2*f +: 2];
    end
`ifdef SB_SIM
    reg [CB-1:0] kc0, kc1; always @(posedge clk) if (!kv || !sv[sn]) begin kc0 <= dirk ? CB'({fd1, id1[2*fd1 +: 2]}) : c0; kc1 <= c1; end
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
            wire e0, e1, e0g, e1g; eq_g #(.N(AW)) q0 (.a(ra[c]), .b(sa[s][0]), .g0(gs[s] && !sw[s]), .g1(rv[c]), .y(e0g)); assign e0 = e0g;      // (gs is 1 whenever anybody asks for mm)
            if (NR > 1) begin : r2 eq_g #(.N(AW)) q1 (.a(ra[c]), .b(sa[s][1]), .g0(gs[s] && !sw[s]), .g1(rv[c]), .y(e1g)); end else begin : r1 assign e1g = 1'b0; end assign e1 = e1g, kl_[s][c] = e0g || e1g;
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
    // P2S: the first word goes where the address says, the second into the block RAM beside it, the same row. st2w[0]: what the even ones get, [1]: the odd ones
    // P4: an ST4's words stand in order (its address is a multiple of 16 bytes): word g - 1 of w2i goes to block RAM g; qds: four words are stored, qen: which of them
    wire qds; wire [3:0] qen;
    wire no1, no2;              // P4 = 4: p2[2]: this op leaves its first word alone, p2[3]: its second
    wire dbl; wire [31:0] st2w [3:0]; assign sl = so[sr];
    if (P2S != 0 && P4 % 4 != 0 && P4 < 4) begin : ps4
        reg p, q; reg [3:0] en; wire [31:0] d [3:0]; assign dbl = p, qds = q, qen = en, no1 = 1'b0, no2 = 1'b0;
        // the words come out of block RAM in stage 2's first cycle and are kept from then on (an ST2's second word comes as all three)
        reg f; reg [95:0] hd; wire [95:0] x = f ? w2i : hd; always @(posedge clk) begin f <= ld2; hd <= x; end assign d[0] = x[31:0], d[1] = x[31:0], d[2] = x[63:32], d[3] = x[95:64];
        always @(posedge clk) if (ld2) begin
            p <= p2[0] && w1; q <= p2[1] && w1; en <= {4{p2[1] && w1}} & {!p2[2], p2[3:2] != 2'd2, 1'b1, p2[3:2] != 2'd3};
        end
        assign st2w[0] = (p && a2[0][1]) ? d[0] : std; assign st2w[1] = (p && !a2[0][1]) ? d[1] : std; assign st2w[2] = (p && (q || a2[0][1])) ? d[2] : std; assign st2w[3] = (p && !a2[0][1]) ? d[3] : std;
`ifdef SB_SIM
        always @(posedge clk) if (q && v2 && a2[0][2:0] != 3'd0) $display("SB_ERROR t=%0t dcache: ST4 at %h", $time, a2[0]);
`endif
    end else if (P2S != 0) begin : ps
        reg p; reg [31:0] d; always @(posedge clk) if (ld2) begin p <= p2[0] && w1; d <= w2i; end assign dbl = p;
        if (P4 >= 4) begin : le reg a, b; always @(posedge clk) if (ld2) begin a <= p2[2] && w1; b <= p2[3] && w1; end assign no1 = a, no2 = b; end else begin : la assign no1 = 1'b0, no2 = 1'b0; end
        assign st2w[0] = (p && a2[0][1]) ? d : std; assign st2w[1] = (p && !a2[0][1]) ? d : std; assign st2w[2] = st2w[0]; assign st2w[3] = st2w[1]; assign qds = 1'b0, qen = 4'd0;
    end else begin : nps assign dbl = 1'b0, no1 = 1'b0, no2 = 1'b0, qds = 1'b0, qen = 4'd0; assign st2w[0] = std; assign st2w[1] = std; assign st2w[2] = std; assign st2w[3] = std; end
    localparam B = 1 << RW;
    wire [31:0] q [P-1:0][B-1:0];
    genvar g;
    generate for (g = 0; g < B; g = g + 1) begin : cp
        wire [IX+LW-1:0] aa = pa, ab = (NB != 0) ? pb : a2[1][IX+LW:1]; wire [31:0] wdb = (NB != 0) ? m_rdata[32*g +: 32] : 32'd0; wire [31:0] wdt = fw ? m_rdata[32*g +: 32] : st2w[g % 4]; wire me = fw || RW == 0 || qen[g % 4] || (!qds && ((!no1 && (IX+LW)'(aa % B) == (IX+LW)'(g)) || (dbl && !no2 && (IX+LW)'(aa % B) == (IX+LW)'(g ^ 1))));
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
            if (twe && xe) bv <= 1'b1; else if (ld2) bv <= 1'b0;
            if (twe && (ld2 || !bv || ti == a2[g][LW+1 +: IX])) by <= twd;      // (not by xe, which comes late: without bv nobody looks at it)
        end
        // (the one just written and the block RAM's compared side by side: the RAM's output comes late)
        wire hb = by[TW] && by[TW-1:0] == a2[g][MA -: TW] && !(by[TW+2] && !w2), hq = tq[TW] && tq[TW-1:0] == a2[g][MA -: TW] && !(tq[TW+2] && !w2);
        assign hit[g] = bv ? hb : hq;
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
    // (where and what: the same whether the lane's store goes on or not, only mwe asks that, which waits for the tags' compare: timing. sdo and wcl are never there together)
    wire [RI-1:0] mwa = wcl ? wca : (st == S_CLR) ? {li, k[LW-1:RW]} : a2[0][IX+LW:RW+1];
    wire mh = mqe && mqa == a2[0][IX+LW:RW+1];      // (compared after n2 has become a2: timing)
    wire [2*B-1:0] mwd = !(wcl || st == S_CLR) ? (mh ? mqd : mbv ? mby : maq) | ((P4 != 0 && qds) ? (2*B)'({{2{qen[3]}}, {2{qen[2]}}, {2{qen[1]}}, {2{qen[0]}}}) : ((2*B)'({(e2 || a2[0][0]) && !no1, (e2 || !a2[0][0]) && !no1}) << {mo, 1'b0}) | (dbl ? (2*B)'({{2{!(mo[0] ? no1 : no2)}}, {2{!(mo[0] ? no2 : no1)}}}) << {mo[RK-1:1], 2'b00} : '0)) : '0;
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && sdo && (wcl || st == S_CLR)) $display("SB_ERROR t=%0t dcache: a store while the masks are cleared", $time);
`endif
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
        for (genvar m = 0; m < NB; m = m + 1) begin : mbn assign mbusy[m] = qv[m] && !(cmr && cmo[m]) && !((rsk || fe) && fi == MB'(m)); end      // (of the next cycle: the core has a register for it)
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
    reg [1:0] o3, o3b /* synthesis syn_preserve = 1 */; reg [CH-1:0] s3; localparam RL = (RW > 0) ? RW : 1; reg [RL-1:0] r3 [1:0];     // (r3: the bank of the port's word)
    always @(posedge clk) begin r3[0] <= RL'(a2[0][RL:1]); r3[1] <= RL'(a2[1][RL:1]); end
    // (port 0's again for every four bits of the word, and for q2 by itself: one net to all of them ran the length of the block RAMs' column; timing)
    wire [31:0] qp [1:0], qo; for (g = 0; g < 8; g = g + 1) begin : r3c
        reg [RL-1:0] a /* synthesis syn_preserve = 1 */, b /* synthesis syn_preserve = 1 */; always @(posedge clk) begin a <= RL'(a2[0][RL:1]); b <= RL'(a2[0][RL:1]) ^ RL'(1); end
        wire [31:0] qa = q[0][(RW == 0) ? '0 : a], qb = q[0][(RW == 0) ? '0 : b]; assign qp[0][4*g +: 4] = qa[4*g +: 4], qo[4*g +: 4] = qb[4*g +: 4];
    end
    assign qp[1] = q[1][(RW == 0) ? '0 : r3[1]];
    // (the half word asked for, twice a port: the lower lanes' and the upper lanes'; timing)
    wire [15:0] qh [3:0]; for (g = 0; g < 2; g = g + 1) begin : hf wire [15:0] h /* synthesis syn_keep=1 */, h2 /* synthesis syn_keep=1 */; assign h = o3[g] ? qp[g][31:16] : qp[g][15:0]; assign h2 = o3b[g] ? qp[g][31:16] : qp[g][15:0]; assign qh[g] = h, qh[2 + g] = h2; end
    for (g = 0; g < CH; g = g + 1) begin : an
        assign rd[g] = s3[g] ? qh[g < CH / 2 ? 1 : 3] : qh[g < CH / 2 ? 0 : 2]; assign rd_hi[g] = s3[g] ? qp[1][31:16] : qp[0][31:16];
    end
    // the word beside it: the block RAMs of a row are read together, so it is there; through a register before it goes to the lanes (timing)
    if (P2L != 0 && P4 % 2 != 0) begin : two4 reg [95:0] r; always @(posedge clk) r <= {q[0][3], q[0][2], qo}; assign q2 = r; end      // (an LD4's address is a multiple of 16 bytes: words 2 and 3 need no choice)
    else if (P2L != 0) begin : two reg [31:0] r; always @(posedge clk) r <= qo; assign q2 = r; end else begin : ntwo assign q2 = '0; end
`ifdef SB_SIM
    initial if ((P2L != 0 || P2S != 0) && (NR != 1 || RW == 0)) begin $display("ERROR dcache_dp: P2L needs NR = 1, RW > 0"); $finish; end
    initial if (P4 != 0 && (P2L == 0 || P2S == 0 || RW != 2)) begin $display("ERROR dcache_dp: P4 needs P2L, P2S, RW = 2"); $finish; end
`endif
    assign m_addr = (NB != 0) ? nma : {lt, li, LW'(0)}; assign m_nb = 6'(1 << (LW - 3)); for (g = 0; g < B; g = g + 1) begin : mw assign m_wdata[32*g +: 32] = (NB != 0) ? nwd[32*g +: 32] : q[0][g]; end
    reg [TW-1:0] nt;                            // the line to read after a write-back
    assign busy = nbz || st != S_RUN || flush || inv || pfl || pin; assign lbusy = inv || pin || st == S_CLR;
    always @(posedge clk) begin
        rr <= '0; wr <= '0;
        if (rst_q) begin
            st <= S_CLR; cf <= 1'b1; li <= '0; k <= '0; sv <= 2'b00; kv <= 1'b0; esp <= 1'b0; sr <= 1'b0; sn <= 1'b0; v2 <= 1'b0; m2[0] <= '0; m2[1] <= '0; m_req <= 1'b0; m_we <= 1'b0; dty <= 1'b0; nd <= 1'b0; ag <= 1'b0; sp <= '0; idl <= '0; pfl <= 1'b0; pin <= 1'b0; swb <= 1'b0;
        end else begin
            if (!kv || !sv[sn]) begin
                // (a store that went in at once: the last lane's is the next)
                kv <= dirk ? wd_ && (|fad) && (fd0 != fd1 || h[1:0] != id1[2*fd1 +: 2]) : any0; kw <= w0; kf0 <= dirk ? fd1 : f0; kf1 <= f1; ki0 <= dirk ? id1 : i0; ki1 <= i1;
                for (int f = 0; f < FG; f = f + 1) begin      // (the first that asks; if nobody does, kv is 0 and anything will do)
                    kxg[f] <= dirk ? fd1 == FB'(f) : (f == FG - 1 || fa[f]) && !(|(fa & FG'((1 << f) - 1))); kxh[f] <= NR > 1 && !dirk && !w0 && f1 == FB'(f);
                    for (int c = 0; c < 4; c = c + 1) kxl[4*f + c] <= dirk ? id1[2*f +: 2] == 2'(c) : (c == 3 || askp[4*f + c]) && !(|(askp[4*f +: 4] & 4'((1 << c) - 1)));
                end
            end
            for (int s = 0; s < 2; s = s + 1) if (sn == s[0] && !sv[s]) begin
                sv[s] <= kv || dirk || dir2 || sfl; if (kv || dirk || dir2 || sfl) sn <= !sn; sw[s] <= sfl ? naw : dir2 ? w1 : xw; for (int c = 0; c < CH; c = c + 1) so[s][c] <= xf0 == FB'(c / 4) && oh0[c / 4][c % 4]; se[s] <= wd0[xf0][32];
                sa[s][0] <= sfl ? nxa : (dir2 ? w1 : xw) ? wa0[xf0] : ra0[xf0]; sa[s][1] <= NR > 1 ? ra1[xf1] : '0;
            end
            if ((ld2 && v1) || kill) begin sv[sr] <= 1'b0; sr <= !sr; end
            if (sfl) begin esp <= 1'b1; edn <= naw && nad; el <= nal; elx <= CH'(1) << nal; end else if (hv || kv) esp <= 1'b0; else if (esp && n2v) begin edn <= n2d; el <= 6'(n2l); elx <= CH'(1) << n2l; end
            if (run2 && !w2 && miss) for (int p = 0; p < 2; p = p + 1) if (hit[p]) m2[p] <= '0;
            if (ld2) begin
                v2 <= v1; w2 <= w1; nf2 <= (&a1[0][17:16]) && !((AW > 18) && (a1[0][AW-1] || a1[0][OB])); e2 <= e1; d2 <= d1; h2 <= h1;
                for (int p = 0; p < 2; p = p + 1) begin
                    m2[p] <= v1 ? m1[p] : '0;
                    a2[p] <= n2[p];
                end
            end
            o3 <= {a2[1][0], a2[0][0]}; o3b <= {a2[1][0], a2[0][0]}; s3 <= m2[1];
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

// The data cache with four banks: up to four words a cycle, an address each (dmem_mb.sv: BK = 4). Ports and behaviour as dcache_dp with NB: misses under way (NB), victim buffers (NV), lanes that are told
// to come again (rm).
// > A line's words lie in four banks: bank = (word ^ word >> LW) % 4 of the memory address, so the words of a beat (128 bits) are all in different banks, and turned from line to line (RT): equal words
//   of neighbouring lines are in different banks. Each bank: its block RAMs, a copy of the tags, a chooser of lanes, an address.
// > Stages, a register between all of them: pt: each lane's bank; k: a group of four lanes, its first lane of each bank; p: its address (the next lanes that load the same word go along; stores: only the chosen one);
//   2: the tags; then the answer, or 3.
// > Stage 2 answers who hits, and the stores to one line that is not changed yet (it is marked, or taken unread: stage 3 writes its tag). The others go on to stage 3 (from registers: timing), which takes
//   one cycle whatever comes: one miss goes into the queue, the lanes that want that line or one that is on its way already are told to wait. Everybody else asks again by himself.
//   What stage 3 is about to change is not touched by stage 2 meanwhile (c3, cn).
module dcache_bk #(
    parameter MA = 21, parameter AW = 18, parameter CH = 16, parameter IX = 9, parameter RW = 2, parameter LW = 5, parameter NR = 1, parameter WNR = 1, parameter NB = 4, parameter NV = 2,
    parameter PD = 0            // 1: the choosers take a lane's bank from a register (a cycle more for an op's first access, two levels less before them)
) (
    input wire clk, input wire reset, input wire inv, input wire flush, output wire busy, output wire lbusy,
    input wire [MA-1:0] base, input wire [MA-1:0] base1, input wire [MA-1:0] base2, input wire [MA-1:0] base3,
    input wire [CH-1:0] rv, input wire [AW-1:0] ra [CH-1:0], output reg [CH-1:0] rr, output wire [15:0] rd [CH-1:0], output wire [15:0] rd_hi [CH-1:0],
    input wire [CH-1:0] wv, input wire [AW-1:0] wa [CH-1:0], input wire [15:0] wd [CH-1:0], input wire [CH-1:0] ww, input wire [15:0] wd_hi [CH-1:0], output reg [CH-1:0] wr,      // (wa: the same as ra)
    output reg m_req, output reg m_we, output wire [MA-1:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_wr_next, output wire [127:0] m_wdata, output wire [7:0] m_wskip,
    input wire m_rd_valid, input wire [127:0] m_rdata, input wire m_done,
    output wire [CH-1:0] rm, output wire [NB-1:0] rm_id, output wire rm_sp, output wire [NB-1:0] mbusy      // rm_id: one bit or several: all of them have to be 0 in mbusy
);
    reg rst_q /* synthesis syn_preserve = 1 */; always @(posedge clk) rst_q <= reset;
    localparam B = 4, TW = MA - LW - IX, B4 = LW - 2, RI = IX + B4, OB = (AW > 22) ? 22 : 0;
    localparam S_RUN = 3'd0, S_SWEEP = 3'd3, S_CLR = 3'd4; localparam FG = (CH + 3) / 4, FB = (FG > 1) ? $clog2(FG) : 1;
    localparam MB = (NB > 1) ? $clog2(NB) : 1, VB = (NV > 1) ? $clog2(NV) : 1;
    reg [2:0] st; genvar g, b, c;
    function automatic [MA-1:0] rb(input [17:0] a, input [MA-1:0] b0, b1, b2, b3); case (a[17:16]) 2'd0: rb = a[15] ? b1 : b0; 2'd1: rb = b1; 2'd2: rb = b2; default: rb = b3; endcase endfunction
    wire cm, run2, ld2; reg v2, w2; reg [CH-1:0] m2, m3; reg kv, pv, v3, w3; reg [CH-1:0] rmr;
    // ---- each lane's bank (the low bits of the memory address: the base's are in them)
    wire [1:0] pn [CH-1:0]; reg [1:0] pq [CH-1:0]; wire [1:0] pt [CH-1:0]; reg [CH-1:0] rq;
    generate for (c = 0; c < CH; c = c + 1) begin : bk
        wire [AW-1:0] x = ra[c]; wire f = (AW > 18) && (x[AW-1] || x[OB]); wire [MA-1:0] bs = rb(x[17:0], base, base1, base2, base3); wire [6:0] lo = (f ? 7'd0 : bs[6:0]) + x[7:1];
        assign pn[c] = lo[1:0] ^ lo[6:5]; always @(posedge clk) pq[c] <= pn[c]; assign pt[c] = PD ? pq[c] : pn[c];
    end endgenerate
    always @(posedge clk) rq <= rst_q ? '0 : (rv | wv) & ~(rr | wr | rmr);        // (the address is the one of the cycle before: pq is right)
    wire [CH-1:0] ask = (rv | wv) & (PD ? rq : {CH{1'b1}}) & ~(m2 | m3 | rmr);      // (m3: the answered ones too)
    // ---- the choice: each bank's first lane (of the first four lanes of which one asks). Not: who is chosen or in the place already, and who loads what the lane before it loads (a cycle old; it goes along)
    reg [CH-1:0] fol; wire [CH-1:0] fe; assign fe[0] = 1'b0; generate for (c = 1; c < CH; c = c + 1) begin : fo wire e; eq_l #(.N(AW-1)) q (.a(ra[c][AW-1:1]), .b(ra[c-1][AW-1:1]), .y(e)); assign fe[c] = e && rv[c] && rv[c-1]; end endgenerate
    always @(posedge clk) fol <= rst_q ? '0 : fe;
    wire [CH-1:0] kx; reg [CH-1:0] px; wire [CH-1:0] cnd = ask & ~(fol | kx | px);
    wire ldp = !pv || ld2, ldk = !kv || ldp;
    // (one group of four lanes a cycle, the first that has somebody: so the banks share the first half of the muxes, and each lane's address and data go to one place only: wires. +1.7 % cycles in MMD)
    wire [B-1:0] su; reg [FB-1:0] kf, pf; wire [FB-1:0] f0; reg [1:0] ki [B-1:0], pi [B-1:0]; reg [B-1:0] ku, pu; reg [AW-1:0] pa [B-1:0];
    wire [AW-1:0] ka [B-1:0]; wire [33:0] pd [B-1:0]; wire [3:0] kl; wire [CH-1:0] mt; wire [B-1:0] mb;
    wire [FG-1:0] fa; wire [FG*4-1:0] cw = (FG*4)'(cnd); reg [FB-1:0] f0_; always @(*) begin f0_ = '0; for (int f = FG - 1; f >= 0; f = f - 1) if (fa[f]) f0_ = FB'(f); end assign f0 = f0_;
    wire [3:0] gc = cw[4 * 32'(f0) +: 4]; wire [1:0] gp [3:0]; wire [AW-1:0] gq [3:0]; wire [33:0] gd [3:0];
    generate for (c = 0; c < FG; c = c + 1) begin : gr assign fa[c] = |cw[4*c +: 4]; end
    for (c = 0; c < 4; c = c + 1) begin : ln
        wire [1:0] p4 [FG-1:0]; wire [AW-1:0] a4 [FG-1:0]; wire [33:0] d4 [FG-1:0];
        for (g = 0; g < FG; g = g + 1) begin : q if (4*g + c < CH) begin : y assign p4[g] = pt[4*g+c]; assign a4[g] = ra[4*g+c]; assign d4[g] = {ww[4*g+c], ra[4*g+c][0], wd_hi[4*g+c], wd[4*g+c]}; end else begin : n assign p4[g] = '0; assign a4[g] = '0; assign d4[g] = '0; end end
        assign gp[c] = p4[f0]; assign gq[c] = a4[kf]; assign gd[c] = d4[pf];
        wire [B-1:0] o; for (b = 0; b < B; b = b + 1) begin : k assign o[b] = ku[b] && ki[b] == 2'(c); end assign kl[c] = |o;
    end
    for (b = 0; b < B; b = b + 1) begin : ch
        wire [3:0] q; for (c = 0; c < 4; c = c + 1) begin : l assign q[c] = gc[c] && gp[c] == 2'(b); end
        assign su[b] = |q; assign ka[b] = gq[ki[b]]; assign pd[b] = gd[pi[b]];
        always @(posedge clk) begin
            if (ldk) begin ku[b] <= su[b]; ki[b] <= {!q[0] && !q[1], !q[0] && (q[1] || !q[2])}; end
            if (ldp) begin pa[b] <= ka[b]; pi[b] <= ki[b]; end
        end
    end
    for (c = 0; c < CH; c = c + 1) begin : kd assign kx[c] = kv && kf == FB'(c / 4) && kl[c % 4]; end endgenerate
    always @(posedge clk) begin if (ldk) kf <= f0; if (ldp) pf <= kf; end
    // ---- the place: the chosen lanes, and who loads what the lane before it loads (fol: from the cycle before; the addresses of an op stand still since it was chosen)
    generate for (c = 0; c < CH; c = c + 1) begin : mat
        wire l; if (c == 0) begin : f assign l = 1'b0; end else begin : n assign l = fol[c] && rv[c] && mt[c-1]; end assign mt[c] = ask[c] && (px[c] || l);
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && pv && ld2 && mt[c] && !(pu[pq[c]] && ra[c][AW-1:1] == pa[pq[c]][AW-1:1])) $display("SB_ERROR t=%0t dcache: lane %0d goes along with another's word", $time, c);
        always @(posedge clk) if (!rst_q && pv && ld2 && px[c] && !ask[c]) $display("SB_ERROR t=%0t dcache: lane %0d was chosen and does not ask", $time, c);
`endif
    end endgenerate
    assign mb = pu;
    wire [MA:0] n2 [B-1:0]; reg [MA:1] a2 [B-1:0]; reg [33:0] d2 [B-1:0];
    generate for (b = 0; b < B; b = b + 1) begin : na
        wire [MA+1:0] x = (MA+2)'(pa[b]); wire f = (AW > 18) && (x[MA+1] || x[22]);
        wire [MA-16:0] xh; if (MA > 21) begin : wd assign xh = {x[MA:23], x[22] && x[MA+1], x[21:16]}; end else begin : nw assign xh = x[MA:16]; end
        assign n2[b] = {(f ? MA'(0) : rb(x[17:0], base, base1, base2, base3)) + {f ? xh : (MA-15)'(0), (f || x[17:16] != 2'd0) & x[15], x[14:1]}, x[0]};
    end endgenerate
    // ---- 2
    reg [IX-1:0] li; reg [LW-1:0] k; reg dty, nd, pfl, pin, ag, cf; reg [IX-1:0] sp; reg [5:0] idl;      // (as in dcache_dp: the sweep)
    wire act = (|((rv | wv) & ~(rr | wr | rmr))) || kv || pv || v2 || v3;
    reg cmr, wcl; reg [IX-1:0] cmiq; reg [TW:0] cmtq; reg [NB-1:0] cmo; assign cm = cmr;
    assign run2 = v2 && st == S_RUN && !cm && !(w2 && wcl); assign ld2 = !v2 || run2;       // (cm: a line that has come writes its tag; wcl: the marks are written)
    reg [B-1:0] u2; wire [B-1:0] hit, od, op, im, c3, cn; wire cmn; wire [TW-1:0] ot [B-1:0]; wire [NB-1:0] eq [B-1:0]; wire [B-1:0] sl [B-1:0], se [B-1:0];      // sl: the same line; se: the same set as one in stage 3
    reg [NB-1:0] qv, qw, qc, qd, ql, qs, kp; reg [IX-1:0] qi [NB-1:0];
    wire [IX-1:0] ai [B-1:0]; wire [TW-1:0] at [B-1:0];
    function automatic [B-1:0] fst(input [B-1:0] x); fst = {x[3] && !x[2] && !x[1] && !x[0], x[2] && !x[1] && !x[0], x[1] && !x[0], x[0]}; endfunction
    // (bad: a bank before it stores to another line: one tag a cycle; cmn: a line that has come writes its tag in the next cycle)
    wire [B-1:0] bad; wire [B-1:0] nc = {B{w2}} & u2 & ~od; generate for (b = 0; b < B; b = b + 1) begin : bd wire [B-1:0] o; for (g = 0; g < B; g = g + 1) begin : q assign o[g] = g < b && u2[g] && !sl[b][g]; end assign bad[b] = |o; end endgenerate
    wire [B-1:0] lh = {B{!w2}} & u2 & ~im & ~cn & hit, sn2 = nc & ~bad & ~im & ~c3 & {B{!cmn}}, sh = ({B{w2}} & u2 & ~im & ~c3 & od & hit) | sn2, sdo = {B{run2}} & sh;
    // ---- 3: x3: who did not hit, n3: whose tag is written. (cn: that tag is written for this set just now; c3: the same, or this is a store and stage 3 has a miss of its set: it asks again)
    reg [B-1:0] x3, n3, od3, op3, ht3, sn; reg [MA:LW+1] a3 [B-1:0]; reg [TW-1:0] t3 [B-1:0]; reg [NB-1:0] e3 [B-1:0]; reg [B-1:0] sl3 [B-1:0]; reg alq; reg [NB-1:0] haq;
    // (the lines under way: e3 is from the cycle before; sn, alq: one that went in just then, from the same set as this one or from another: then it waits for nothing of his own, and asks again)
    wire [NB-1:0] qk = qv | kp; wire [B-1:0] ik3, ko3, ml; wire [B-1:0] jn = sn & {B{alq}}, wn = fst(n3), miso = x3 & ~ik3, mw = fst(miso);      // ik3: under way or kept; ko3: kept
    generate for (b = 0; b < B; b = b + 1) begin : sm assign ml[b] = |(mw & sl3[b]); assign ik3[b] = (|(qk & e3[b])) || jn[b]; assign ko3[b] = (|(kp & e3[b])) && !(|(qv & e3[b])) && !jn[b]; end endgenerate
    wire [B-1:0] tol = (x3 & ik3) | (miso & ml);
    wire [IX-1:0] wi = (a3[0][LW+1 +: IX] & {IX{wn[0]}}) | (a3[1][LW+1 +: IX] & {IX{wn[1]}}) | (a3[2][LW+1 +: IX] & {IX{wn[2]}}) | (a3[3][LW+1 +: IX] & {IX{wn[3]}}), mi = (a3[0][LW+1 +: IX] & {IX{mw[0]}}) | (a3[1][LW+1 +: IX] & {IX{mw[1]}}) | (a3[2][LW+1 +: IX] & {IX{mw[2]}}) | (a3[3][LW+1 +: IX] & {IX{mw[3]}});
    wire [TW-1:0] wt = (a3[0][MA -: TW] & {TW{wn[0]}}) | (a3[1][MA -: TW] & {TW{wn[1]}}) | (a3[2][MA -: TW] & {TW{wn[2]}}) | (a3[3][MA -: TW] & {TW{wn[3]}}), mn = (a3[0][MA -: TW] & {TW{mw[0]}}) | (a3[1][MA -: TW] & {TW{mw[1]}}) | (a3[2][MA -: TW] & {TW{mw[2]}}) | (a3[3][MA -: TW] & {TW{mw[3]}}),
                  mo = (t3[0] & {TW{mw[0]}}) | (t3[1] & {TW{mw[1]}}) | (t3[2] & {TW{mw[2]}}) | (t3[3] & {TW{mw[3]}});
    wire mod = |(mw & od3), mop = |(mw & op3), run3 = v3 && st == S_RUN, twr = run3 && (|n3);
    // the tags: a copy for each bank and one for the sweep, all written together
    wire twe = cm || twr || st == S_CLR; wire [IX-1:0] te_ = cm ? cmiq : li, ti = (st == S_RUN && !cm) ? wi : te_;
    wire [TW+2:0] twd = cm ? {cmtq[TW], 2'b01, cmtq[TW-1:0]} : {(st == S_RUN) && (|(wn & (~ht3 | op3))), st == S_RUN, st == S_RUN, wt};      // {part, changed, valid, address}
    reg bw; reg [IX-1:0] bi; reg [TW+2:0] by; always @(posedge clk) begin bw <= twe; bi <= ti; by <= twd; end      // what was written in the cycle before: the block RAMs do not show it yet
    generate for (b = 0; b < B; b = b + 1) begin : tg
        (* ram_style = "block", no_rw_check *) reg [TW+2:0] tag [0:(1<<IX)-1]; reg [TW+2:0] tq;
        wire [IX-1:0] ni = n2[b][LW+1 +: IX]; assign ai[b] = a2[b][LW+1 +: IX]; assign at[b] = a2[b][MA -: TW]; wire [IX-1:0] ra_ = ld2 ? ni : ai[b];      // (while stage 2 waits: once more)
        always @(posedge clk) begin if (twe) tag[ti] <= twd; tq <= tag[ra_]; end
        wire xb; eq_l #(.N(IX)) c0 (.a(bi), .b(ai[b]), .y(xb)); wire bv = bw && xb; wire [TW+2:0] te = bv ? by : tq; wire hq, hb; eq_l #(.N(TW)) e0 (.a(tq[TW-1:0]), .b(at[b]), .y(hq)), e1 (.a(by[TW-1:0]), .b(at[b]), .y(hb));
        assign hit[b] = (bv ? hb && by[TW] && !(by[TW+2] && !w2) : hq && tq[TW] && !(tq[TW+2] && !w2)); assign od[b] = te[TW+1] && te[TW]; assign op[b] = te[TW+2]; assign ot[b] = te[TW-1:0];
        for (g = 0; g < NB; g = g + 1) begin : q eq_l #(.N(IX)) z (.a(qi[g]), .b(ai[b]), .y(eq[b][g])); end
        assign im[b] = |(qv & eq[b]); assign cn[b] = |(se[b] & n3); assign c3[b] = |(se[b] & (n3 | (x3 & {B{w2}})));
        for (g = 0; g < B; g = g + 1) begin : s3 eq_l #(.N(IX)) q (.a(ai[b]), .b(a3[g][LW+1 +: IX]), .y(se[b][g])); end
        for (g = 0; g < B; g = g + 1) begin : sa if (g == b) begin : y assign sl[b][g] = 1'b1; end else if (g > b) begin : n eq_l #(.N(MA-LW)) q (.a(a2[b][MA:LW+1]), .b(a2[g][MA:LW+1]), .y(sl[b][g])); end else begin : o assign sl[b][g] = sl[g][b]; end end
    end endgenerate
    (* ram_style = "block", no_rw_check *) reg [TW+2:0] tags [0:(1<<IX)-1]; reg [TW+2:0] sq; wire [TW-1:0] old_t0 = sq[TW-1:0]; wire old_p0 = sq[TW+2];
    wire als; wire swc = st == S_SWEEP && sq[TW+1] && sq[TW], swn = st == S_SWEEP && (!swc || als) && !act;
    wire [IX-1:0] sxx = (st == S_RUN) ? (ag ? '0 : sp) : swn ? li + 1'b1 : li; always @(posedge clk) begin if (twe) tags[ti] <= twd; sq <= tags[sxx]; end
    // ---- the words and the marks of what was stored (a bit a half word)
    wire cpy, nfw; wire [RI-1:0] pb; wire [1:0] rf; reg [1:0] rc; reg [RI-1:0] wca; wire [31:0] qa [B-1:0], qb [B-1:0]; wire [1:0] mq_ [B-1:0];      // rf, rc: how the line that comes, goes is turned
    always @(posedge clk) begin wcl <= !rst_q && cpy; wca <= pb; end
    generate for (b = 0; b < B; b = b + 1) begin : mem
        wire [RI-1:0] ar = a2[b][IX+LW:3]; wire [1:0] we = {d2[b][33] || d2[b][32], d2[b][33] || !d2[b][32]} & {2{sdo[b]}}; wire [31:0] f = m_rdata[32 * (2'(b) ^ rf) +: 32];
        wire [RI-1:0] mr = wcl ? wca : (st == S_CLR) ? {li, k[LW-1:2]} : ar; wire clr = wcl || (st == S_CLR && cf);
        for (g = 0; g < 2; g = g + 1) begin : h
            smb_ram #(.AB(RI)) r (.clk(clk), .wa(we[g]), .a(ar), .da((g == 1 && d2[b][33]) ? d2[b][31:16] : d2[b][15:0]), .qa(qa[b][16*g +: 16]), .wb(nfw), .b(pb), .db(f[16*g +: 16]), .qb(qb[b][16*g +: 16]));
            (* ram_style = "block", no_rw_check *) reg mk [0:(1<<RI)-1]; reg mq; always @(posedge clk) if (we[g] || clr) mk[mr] <= !clr; always @(posedge clk) mq <= mk[pb]; assign mq_[b][g] = mq;
        end
    end endgenerate
    // ---- the misses under way: a ring, as in dcache_dp (there: what each bit means)
    function automatic [MB-1:0] nx(input [MB-1:0] x); nx = (x == MB'(NB - 1)) ? '0 : x + 1'b1; endfunction
    function automatic [VB-1:0] nxv(input [VB-1:0] x); nxv = (x == VB'(NV - 1)) ? '0 : x + 1'b1; endfunction
    (* ram_style = "distributed" *) reg [TW-1:0] qo [0:NB-1]; (* ram_style = "distributed" *) reg [TW:0] qn [0:NB-1];
    reg [MB-1:0] ha, hc, hr, lw, lr; reg [MB-1:0] lq [NB-1:0]; wire [MB-1:0] hf = lq[lr];
    wire ful = qv[ha] || kp[ha] || (pin && !pfl), al2 = run3 && (|miso) && !ful, swp = st == S_SWEEP, alc = al2 || als; assign als = swc && !act && !qv[ha] && !kp[ha];
    reg [NB-1:0] rmi; reg rms; assign rm = rmr, rm_id = rmi, rm_sp = rms; wire tn = |miso;      // (tn: one for the queue)
    always @(posedge clk) begin
        for (int l = 0; l < CH; l = l + 1) rmr[l] <= !rst_q && run3 && m3[l] && tol[pq[l]];
        rms <= (|(x3 & ko3)) || (tn && ful && !qv[ha]);
        for (int m = 0; m < NB; m = m + 1) rmi[m] <= (qk[m] && ((x3[0] && e3[0][m]) || (x3[1] && e3[1][m]) || (x3[2] && e3[2][m]) || (x3[3] && e3[3][m]))) || (haq[m] && (|(x3 & jn))) || (tn && ha == MB'(m));
    end
    always @(posedge clk) if (!qv[ha] && !kp[ha]) begin
        qd[ha] <= swp || mod; ql[ha] <= !swp && !w3; qs[ha] <= swp; qi[ha] <= swp ? li : mi;
        qo[ha] <= swp ? old_t0 : mo; qn[ha] <= swp ? {old_p0, old_t0} : w3 ? {mop, mo} : {1'b0, mn};
    end
    reg [B4-1:0] fk, ck; reg [VB-1:0] va, vw; reg [NV-1:0] vv, vf; reg [MA-LW-1:0] vad [NV-1:0] /* synthesis syn_ramstyle="registers" */;
    assign nfw = m_rd_valid && st != S_CLR; assign cpy = qw[hc] && qd[hc] && !vv[va] && !m_rd_valid; wire cps = qw[hc] && !qd[hc];
    wire [IX-1:0] qf = qi[hf], qh = qi[hc]; assign pb = m_rd_valid ? {qf, fk} : {qh, ck}; assign rf = qf[1:0]; always @(posedge clk) rc <= qh[1:0];
    (* ram_style = "distributed" *) reg [135:0] vd [0:(NV<<B4)-1]; reg cpq; reg [VB+B4-1:0] cpa; reg [135:0] wq; wire [135:0] vi;
    generate for (b = 0; b < B; b = b + 1) begin : vq assign vi[32*b +: 32] = qb[2'(b) ^ rc]; assign vi[128 + 2*b +: 2] = ~mq_[2'(b) ^ rc]; end endgenerate
    reg [B4-1:0] wk; reg wbz; reg [1:0] wdl; wire wlast = wbz && m_wr_next && (&wk); wire [VB+B4-1:0] vra = {vw, wk};
    always @(posedge clk) begin cpq <= cpy && !rst_q; cpa <= {va, ck}; if (cpq) vd[cpa] <= vi; wq <= vd[vra]; end
    assign m_wdata = wq[127:0]; assign m_wskip = wq[135:128] | {8{!wbz}}; assign m_nb = 6'(1 << (LW - 3));
    reg [MA-LW-1:0] rad; reg hrs; wire [NV-1:0] vh; generate for (g = 0; g < NV; g = g + 1) begin : hz wire e; eq_l #(.N(MA-LW)) z (.a(vad[g]), .b(rad), .y(e)); assign vh[g] = vv[g] && e; end endgenerate wire rhz = |vh;
    wire flast = &fk, rok = qc[hr] && ql[hr] && hrs && !rhz && !m_req, rsk = qc[hr] && !ql[hr] && !flast, wok = vf[vw] && !wbz && !m_req;
    reg [MA-LW-1:0] ma; assign m_addr = {ma, LW'(0)}; wire fl = nfw && flast; wire [MB-1:0] fi = flast ? hf : hr; assign cmn = rsk || fl;
    generate for (g = 0; g < NB; g = g + 1) begin : mbn assign mbusy[g] = qv[g] && !(cmr && cmo[g]) && !(cmn && fi == MB'(g)); end endgenerate
    always @(posedge clk) begin
        rad <= {qn[hr][TW-1:0], qi[hr]}; if (!m_req) ma <= rok ? rad : vad[vw];
        cmiq <= qi[fi]; cmtq <= qn[fi]; for (int m = 0; m < NB; m = m + 1) cmo[m] <= fi == MB'(m);
    end
    reg [9:0] kt; wire [B-1:0] us = lh | sh; reg [B-1:0] uq; always @(posedge clk) uq <= {B{run2 && !rst_q}} & us;
    always @(posedge clk) if (rst_q) begin
        qv <= '0; qw <= '0; qc <= '0; kp <= '0; kt <= '0; ha <= '0; hc <= '0; hr <= '0; lw <= '0; lr <= '0; cmr <= 1'b0; hrs <= 1'b0;
        fk <= '0; ck <= '0; va <= '0; vw <= '0; vv <= '0; vf <= '0; wk <= '0; wbz <= 1'b0; wdl <= '0;
    end else begin
        if ((&kt) || st == S_CLR) kp <= '0; else kp <= kp & ~((e3[0] & {NB{uq[0]}}) | (e3[1] & {NB{uq[1]}}) | (e3[2] & {NB{uq[2]}}) | (e3[3] & {NB{uq[3]}}));
        if (cmr) begin for (int m = 0; m < NB; m = m + 1) if (cmo[m]) begin qv[m] <= 1'b0; kp[m] <= !qs[m]; end kt <= '0; end else if (|kp) kt <= kt + 1'b1;
        if (alc) begin qv[ha] <= 1'b1; qw[ha] <= 1'b1; ha <= nx(ha); end
        if (cpy) ck <= ck + 1'b1;
        if (cps || (cpy && (&ck))) begin qw[hc] <= 1'b0; qc[hc] <= 1'b1; hc <= nx(hc); end
        if (cpy && (&ck)) begin vv[va] <= 1'b1; vf[va] <= 1'b1; vad[va] <= {qo[hc], qi[hc]}; va <= nxv(va); end
        hrs <= !(rok || rsk); if (rok || rsk) begin qc[hr] <= 1'b0; hr <= nx(hr); end
        if (rok) begin lq[lw] <= hr; lw <= nx(lw); end
        cmr <= rsk || fl; if (nfw) fk <= fk + 1'b1; if (fl) lr <= nx(lr);
        if (wok && !rok) wbz <= 1'b1;
        if (wbz && m_wr_next) wk <= wk + 1'b1;
        wdl <= {wdl[0], wlast}; if (wdl[1]) begin wbz <= 1'b0; vv[vw] <= 1'b0; vf[vw] <= 1'b0; vw <= nxv(vw); end
    end
    wire nbq = |qv, nbz = (|qv) || (|vv) || cpq;
    // ---- the answer
    reg [1:0] s3 [CH-1:0]; reg [CH-1:0] o3; generate for (c = 0; c < CH; c = c + 1) begin : an wire [31:0] w = qa[s3[c]]; assign rd[c] = o3[c] ? w[31:16] : w[15:0]; assign rd_hi[c] = w[31:16]; end endgenerate
    assign busy = nbz || st != S_RUN || flush || inv || pfl || pin; assign lbusy = inv || pin || st == S_CLR;
    always @(posedge clk) begin
        for (int l = 0; l < CH; l = l + 1) begin s3[l] <= pq[l]; o3[l] <= ra[l][0]; rr[l] <= !rst_q && run2 && m2[l] && lh[pq[l]]; wr[l] <= !rst_q && run2 && m2[l] && sh[pq[l]]; end
        for (int i = 0; i < B; i = i + 1) begin x3[i] <= !rst_q && run2 && u2[i] && (im[i] || (!hit[i] && !(w2 && !od[i]))) && !c3[i]; n3[i] <= !rst_q && run2 && sn2[i]; od3[i] <= od[i]; op3[i] <= op[i]; ht3[i] <= hit[i]; a3[i] <= a2[i][MA:LW+1]; t3[i] <= ot[i]; e3[i] <= eq[i]; sl3[i] <= sl[i]; sn[i] <= |(se[i] & x3); end
        v3 <= !rst_q && run2; w3 <= w2; m3 <= (run2 && !rst_q) ? m2 : '0; alq <= al2 && !rst_q; for (int m = 0; m < NB; m = m + 1) haq[m] <= ha == MB'(m);
        for (int i = 0; i < B; i = i + 1) if (ld2) begin a2[i] <= n2[i][MA:1]; d2[i] <= pd[i]; end
        if (rst_q) begin
            st <= S_CLR; cf <= 1'b1; li <= '0; k <= '0; kv <= 1'b0; pv <= 1'b0; v2 <= 1'b0; w2 <= 1'b0; m2 <= '0; u2 <= '0; px <= '0; pu <= '0; m_req <= 1'b0; m_we <= 1'b0; dty <= 1'b0; nd <= 1'b0; ag <= 1'b0; sp <= '0; idl <= '0; pfl <= 1'b0; pin <= 1'b0;
        end else begin
            if (ldk) kv <= |cnd;
            if (ldp) begin pv <= kv; px <= kx; pu <= kv ? ku : '0; end
            if (ld2) begin v2 <= pv; m2 <= pv ? mt : '0; u2 <= pv ? mb : '0; w2 <= !(|rv); end       // (an op's lanes all load or all store)
            if (twr) begin dty <= 1'b1; nd <= 1'b1; end
            idl <= act ? 6'd0 : (&idl) ? idl : idl + 6'd1;
            if (inv) pin <= 1'b1;
            if (m_req && m_ack) m_req <= 1'b0;
            if (rok || wok) begin m_req <= 1'b1; m_we <= !rok; end
            case (st)
                S_RUN: begin
                    k <= '0;
                    if (pfl && ag && !dty && !(pin && act)) begin pfl <= 1'b0; ag <= 1'b0; end
                    else if (pfl && !act && !nbq && (pin || (&idl))) begin li <= ag ? '0 : sp; if (ag) nd <= 1'b0; ag <= 1'b0; st <= S_SWEEP; end
                    else if (pin && !pfl && !nbz) begin pin <= 1'b0; li <= '0; st <= S_CLR; end
                end
                S_SWEEP: if (act) begin sp <= li; st <= S_RUN; end
                    else if (!swc || als) begin li <= li + 1'b1; if (&li) begin st <= S_RUN; dty <= nd; if (!ag) pfl <= 1'b0; end end
                default: begin
                    if (cf) k <= k + LW'(B);
                    if (!cf || (&k[LW-1:2])) begin li <= li + 1'b1; dty <= 1'b0; if (&li) begin st <= S_RUN; cf <= 1'b0; end end
                end
            endcase
            if (flush) begin pfl <= 1'b1; ag <= 1'b1; end
        end
    end
`ifdef SB_SIM
    reg [NB-1:0] snt; always @(posedge clk) begin      // (snt: asked for, not here yet)
        if (rst_q) snt <= '0; else begin if (rok) snt[hr] <= 1'b1; if (fl) snt[hf] <= 1'b0; end
        if (!rst_q && nfw && !(snt[hf] && qv[hf])) $display("SB_ERROR t=%0t dcache: words for nobody", $time);
        if (!rst_q && (&kt)) $display("SB_NOTE t=%0t dcache: a line kept for nobody", $time);
        if (!rst_q && run2) for (int i = 0; i < B; i = i + 1) begin : chu reg o; o = 1'b0; for (int l = 0; l < CH; l = l + 1) o = o || (m2[l] && pq[l] == 2'(i)); if (o != u2[i]) $display("SB_ERROR t=%0t dcache: bank %0d in use", $time, i); end
        if (!rst_q && alq && !(|(qv & haq))) $display("SB_ERROR t=%0t dcache: a miss gone at once", $time);
        if (!rst_q && run3 && (|n3) && cm) $display("SB_ERROR t=%0t dcache: two tags at once", $time);
        if (!rst_q && al2) for (int m = 0; m < NB; m = m + 1) if (qv[m] && qi[m] == mi) $display("SB_ERROR t=%0t dcache: a second miss for a set", $time);
        if (!rst_q && alc && qv[ha]) $display("SB_ERROR t=%0t dcache: queue", $time);
        if (!rst_q && run2) for (int l = 0; l < CH; l = l + 1) if (m2[l] && (ra[l] != wa[l] || !(rv[l] || wv[l]) || (w2 ? !wv[l] : !rv[l]) || pq[l] != pn[l])) $display("SB_ERROR t=%0t dcache: lane %0d asks for something else", $time, l);
        if (!rst_q && (|rv) && (|wv)) $display("SB_ERROR t=%0t dcache: loads and stores at once", $time);
        if (!rst_q && run2) for (int i = 0; i < B; i = i + 1) if (u2[i] && (a2[i][2:1] ^ a2[i][7:6]) != 2'(i)) $display("SB_ERROR t=%0t dcache: bank %0d", $time, i);
    end
    integer nmi = 0, nput = 0, nful = 0, nbw = 0, nkt = 0, ng = 0, nla = 0, nba = 0, ndr = 0, nem = 0, nl1 = 0, nl2 = 0, nl3 = 0; always @(posedge clk) if (!rst_q) begin nmi = nmi + 32'(al2); nput = nput + 32'(run3 && (|tol)); nful = nful + 32'(run3 && tn && ful); nbw = nbw + 32'(|qv); nkt = nkt + 32'(&kt);
        if (run2) begin if (|m2) begin ng = ng + 1; nla = nla + $countones(m2); nba = nba + $countones(u2); end else nem = nem + 1; end if (run3) ndr = ndr + $countones(x3 & ~tol); end
    always @(posedge clk) if (!rst_q && run2) begin if (!w2 && (|(u2 & cn))) nl1 = nl1 + 1; if (w2 && !w3) for (int i = 0; i < B; i = i + 1) if (u2[i] && (|(se[i] & x3))) nl2 = nl2 + 1; for (int i = 0; i < B; i = i + 1) if (x3[i] && jn[i]) nl3 = nl3 + 1; end      // (the locks between 2 and 3 at work)
    final $display("NB locks: a load after a store's tag %0d, a store after a load's miss %0d, a miss right after one %0d", nl1, nl2, nl3);
    final $display("NB cache: misses %0d, told to wait %0d, queue full %0d, cycles with some under way %0d, kept for nobody %0d; lookups %0d (empty %0d), lanes x100 %0d, banks x100 %0d, banks that ask again %0d", nmi, nput, nful, nbw, nkt, ng, nem, ng ? 100 * nla / ng : 0, ng ? 100 * nba / ng : 0, ndr);
`endif
endmodule

// one address a cycle (dcache_dp) or four banks (dcache_bk)
module dcache_sel #(
    parameter BK = 1,           // banks with an address each: 1 or 4
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter AW = 18,
    parameter CH = 16,
    parameter IX = 9,
    parameter RW = 0,           // log2 of the words that go to and from the DDR3 at once: 0 or 2 (as many banks side by side, the same block RAMs)
    parameter LW = 5,           // log2 of a line's words
    parameter NR = 2,           // addresses a cycle (2 or 1)
    parameter WNR = 1,          // 1: a store that misses does not read the line
    parameter NB = 0,           // misses under way at a time (1, 2, 4, 8; NR = 1, WNR = 1, RW = 2). Hits go on meanwhile, a lane that misses is told to come again (rm). 0: everything waits for the line
    parameter P2L = 0,          // 1 (one bank; NR = 1, RW = 2): q2: the other word of the 8 bytes at each answer's address, a cycle after the answer
    parameter AHD = 2,          // what nx has: 2: all, 1: no second lane, 0: nothing
    parameter P4 = 0,           // with P2L, P2S (one bank; RW = 2): q2: the three words behind the answer's in its row; p2[1]: the stores of this op are of four words, w2i: the three behind lane sl's first; p2[3:2]: 1: not word 3, 2: not word 2, 3: not words 0 and 3
    parameter P2S = 0,          // the same: p2: the stores of this op are of two words, w2i: the second one of lane sl; it goes to the other word of the 8 bytes
    parameter NV = 2            // NB: changed lines that wait to be written back (1, 2, 4)
) (
    input wire clk, input wire reset, input wire inv, input wire flush, output wire busy, output wire lbusy,
    input wire [MA-1:0] base, input wire [MA-1:0] base1, input wire [MA-1:0] base2, input wire [MA-1:0] base3,
    input wire [CH-1:0] rv, input wire [AW-1:0] ra [CH-1:0], output wire [CH-1:0] rr, output wire [15:0] rd [CH-1:0], output wire [15:0] rd_hi [CH-1:0],
    input wire [CH-1:0] wv, input wire [AW-1:0] wa [CH-1:0], input wire [15:0] wd [CH-1:0], input wire [CH-1:0] ww, input wire [15:0] wd_hi [CH-1:0], output wire [CH-1:0] wr,
    output wire m_req, output wire m_we, output wire [MA-1:0] m_addr, output wire [5:0] m_nb, input wire m_ack, input wire m_wr_next, output wire [(32<<RW)-1:0] m_wdata, output wire [(2<<RW)-1:0] m_wskip,
    input wire m_rd_valid, input wire [(32<<RW)-1:0] m_rdata, input wire m_done,
    // NB: rm: these lanes' line is on its way: they ask no more until bit rm_id (one of them is set) of mbusy is 0 (mbusy: as it is in the next cycle, but for a miss that comes new). rm_sp: their place is kept for somebody who has not come for his line yet: he goes first
    output wire [CH-1:0] rm, output wire [((NB > 0) ? NB : 1)-1:0] rm_id, output wire rm_sp, output wire [((NB > 0) ? NB : 1)-1:0] mbusy,
    input wire [AW+21:0] nx, output wire [((P4 % 2 != 0) ? 96 : 32)-1:0] q2, output wire [CH-1:0] sl, input wire [((P4 % 4 != 0 && P4 < 4) ? 96 : 32)-1:0] w2i, input wire [((P4 != 0) ? 4 : 1)-1:0] p2, input wire hv, input wire [5:0] h          // the first lane of an op, in the first cycle it asks (it may want another memory)
);
    wire [2:0] st;              // (for the benches)
    generate if (BK == 4) begin : b4
        assign q2 = '0, sl = '0;             // (P2L, P2S: not with four banks)
        dcache_bk #(.MA(MA), .AW(AW), .CH(CH), .IX(IX), .RW(RW), .LW(LW), .NR(NR), .WNR(WNR), .NB(NB), .NV(NV)) c (.clk(clk), .reset(reset), .inv(inv), .flush(flush), .busy(busy), .lbusy(lbusy), .base(base), .base1(base1), .base2(base2), .base3(base3), .rv(rv), .ra(ra), .rr(rr), .rd(rd), .rd_hi(rd_hi), .wv(wv), .wa(wa), .wd(wd), .ww(ww), .wd_hi(wd_hi), .wr(wr), .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_ack(m_ack), .m_wr_next(m_wr_next), .m_wdata(m_wdata), .m_wskip(m_wskip), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .m_done(m_done), .rm(rm), .rm_id(rm_id), .rm_sp(rm_sp), .mbusy(mbusy));
`ifdef VERILATOR
        assign st = c.st;
`endif
    end else begin : b1
        dcache_dp #(.AHD(AHD), .P2L(P2L), .P2S(P2S), .P4(P4), .MA(MA), .AW(AW), .CH(CH), .IX(IX), .RW(RW), .LW(LW), .NR(NR), .WNR(WNR), .NB(NB), .NV(NV)) c (.q2(q2), .sl(sl), .w2i(w2i), .p2(p2), .hv(hv), .h(h), .nx(nx), .clk(clk), .reset(reset), .inv(inv), .flush(flush), .busy(busy), .lbusy(lbusy), .base(base), .base1(base1), .base2(base2), .base3(base3), .rv(rv), .ra(ra), .rr(rr), .rd(rd), .rd_hi(rd_hi), .wv(wv), .wa(wa), .wd(wd), .ww(ww), .wd_hi(wd_hi), .wr(wr), .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_ack(m_ack), .m_wr_next(m_wr_next), .m_wdata(m_wdata), .m_wskip(m_wskip), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .m_done(m_done), .rm(rm), .rm_id(rm_id), .rm_sp(rm_sp), .mbusy(mbusy));
`ifdef VERILATOR
        assign st = c.st;
`endif
    end endgenerate
endmodule
