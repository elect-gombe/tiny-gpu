`default_nettype none
// Shared DMA: copies, fills and merges rectangles, and moves the card's data (sd_host.sv), by descriptors in memory. One wide port of ddr_ports.sv; registers: regs.md.
// > One sequencer does the arithmetic of all channels, a small task at a time (no task ever waits inside): the descriptor's words, addresses and counters are in LUT RAMs, one 32-bit adder in two halves.
// > The work goes out in pieces ("ops": at most 64 bytes read and 64 written), the lowest channel that can go first. All ops pass one data path in the order in which they went out:
//   what is read lands in a ring of 2^RB beats (asked for only when it has room), is turned by a crossbar of bytes (any distance between source and destination, red / blue, the halves of a merge)
//   and goes to a queue of 16 beats, from which the port takes it. The card's words pass the same way, but only when 8 of them are here: the card never holds up another channel.
// > A copy keeps its last beat in `h` (and the ring) for the next op. When another channel went in between, it reads that burst again (first back, then a prime, with nobody between that and the next op): so there is only one `h`.
// > Types 5 and 6 take half words out of 32-bit pixels: an op is 64 bytes of the source (16 pixels) from a multiple of 64 on, and writes one burst, or two where the destination does not fit to it (the next op
//   then writes the rest of the second one: nothing has to be remembered). Type 6 does that twice with the same beats, for the lower and for the upper halves.
module tg_dma #(
    parameter N = 2,                                    // channels (1 .. 4); the card's stream belongs to channel 0
    parameter MERGE = 1                                 // types 2 and 5 and bit 9 of a copy (red / blue); 0: they are errors
    , parameter SPLIT = 0                               // type 6 (needs MERGE)
    , parameter RB = 4                                  // the ring for what is read: 2^RB beats (5: more requests under way, about 250 LUTs)
) (
    input wire clk, input wire rst,
    input wire r_we, input wire r_re, input wire [11:2] r_a, input wire [31:0] r_d, output wire [31:0] r_q, output reg r_ack, output reg [N-1:0] irq,
    input wire rx_v, input wire [31:0] rx_d, output reg rx_r, output reg tx_v, output reg [31:0] tx_d, input wire tx_r, input wire sd_err,
    output reg req, output reg we, output wire [27:0] addr, output wire [5:0] nb, output reg [127:0] wdata, output reg [7:0] wskip,
    input wire ack, input wire wr_next, input wire wdone, input wire rd_valid, input wire [127:0] rdata
);
    localparam CW = N > 1 ? $clog2(N) : 1;
    localparam [2:0] IDLE = 0, FETCH = 1, WAITD = 2, ROW = 3, OP = 4, ADV = 5, DRAIN = 6, ABW = 7;       // where a channel is (WAITD: its descriptor comes; DRAIN: all asked for; ABW: stops, waits for what is under way)
    localparam T_BUS = 0, T_FETCH = 1, T_CHK = 2, T_ROW = 3, T_OP = 4, T_ADV = 5, T_FIN = 6, T_AB = 7, T_END = 8;
    localparam [2:0] CP = 0, FL = 1, MG = 2, RX = 3, TX = 4, PK = 5, SL = 6;                                           // types
    localparam [2:0] W_HEAD = 0, W_DONE = 1, W_S = 2, W_D = 3, W_T = 4, W_SP = 5, W_DP = 6, W_TP = 7;    // work words of a channel: the row's addresses, the running ones
    localparam [3:0] O_WD = 0, O_RX = 1, O_PR = 2, O_PF = 3, O_CP = 4, O_FL = 5, O_MA = 6, O_MB = 7;     // ops: to words (descriptor, card), from the card, a copy's prime, a fill's, copy, fill, picture 1, picture 2
    localparam [3:0] O_PL = 9, O_PU = 14;                                                               // (8, 12: halves, the lower or the upper ones) the lower ones, and the beats stay; the upper ones of the same beats

    // ---- the sequencer: which task, whose, its step
    reg busy, last; reg [8:0] tsk; reg [3:0] st; reg [10:0] sh; reg [CW-1:0] tch;      // (sh: the step, one bit each)
    reg bp, bw; reg [2:0] breg; reg bok; reg [CW-1:0] bch; reg [31:0] bd;         // an access from the bus waits
    wire [N-1:0] run, s1, s2, s3, sw, up, pr, mid, fst, lr, started, dz; wire [3*N-1:0] ty;      // the channels' flags
    wire [N-1:0] wv, wl, wm; wire [9*N-1:0] wt;                                    // a channel wants a task: valid, it starts an op, a merge's, which
    reg rr4, rr8, oqok; reg [CW-1:0] own;                                          // room in the ring, in the queues; whose op went out last (`h` and the ring's last beat are its)
    reg vb, vp, vf;                                                               // this op: go back a burst; prime; a fill's prime
    reg [N-1:0] blk;                                                               // after a prime only its own channel may go: else the others could come in between again and again, and it would never get on
    wire [N-1:0] can = wv & ~blk & (~wl | ({N{oqok}} & ((wm & {N{rr8}}) | (~wm & {N{rr4}}))));
    reg [CW-1:0] pc; reg [8:0] pt; always @(*) begin pc = '0; pt = '0; for (int i = N - 1; i >= 0; i = i - 1) if (can[i]) begin pc = CW'(i); pt = wt[9*i +: 9]; end end
    wire dsp = !busy || last;
    wire tb = tsk[T_BUS], tf = tsk[T_FETCH], tc = tsk[T_CHK], tr = tsk[T_ROW], to = tsk[T_OP], ta = tsk[T_ADV], tn = tsk[T_FIN], tab = tsk[T_AB], te = tsk[T_END];         // (one bit each; none when nothing is done)
    reg [2:0] cty; reg csw, cup, mg, sp, hv, two; wire [2:0] tyn = ty[3*tch +: 3];
    wire hvn = MERGE != 0 && (tyn == PK || (SPLIT != 0 && tyn == SL)), mgn = MERGE != 0 && tyn == MG;      // (right from step 0 on; those without n from step 1 on; hv: halves, two: two pictures)
    always @(posedge clk) begin mg <= mgn; sp <= hvn && tyn == SL; hv <= hvn; two <= mgn || (hvn && tyn == SL); cty <= tyn; csw <= sw[tch]; cup <= up[tch]; end
    reg [3:0] em; always @(*) begin em = 4'd2; if (tb) em = 4'd3; if (tf || tn) em = 4'd4; if (tc) em = 4'd6; if (tr) em = hv ? 4'd10 : 4'd9; if (to) em = two ? 4'd6 : 4'd5; end       // the step before the last
    reg [3:0] emq; always @(posedge clk) emq <= em;
    wire bin = 32'(r_a[11:5]) < N;
    always @(posedge clk) begin
        last <= busy && !last && st == emq; st <= dsp ? 4'd0 : st + 1'b1; sh <= dsp ? 11'd1 : {sh[9:0], 1'b0};
        if (dsp) begin busy <= bp || (|can); tsk <= bp ? 9'd1 << T_BUS : pt; tch <= bp ? bch : pc; bp <= 1'b0; if (!bp && (|can)) blk <= '0; end
        if (to && sh[4] && (vp || vf)) blk <= ~(N'(1) << tch);
        if (r_we || r_re) begin bp <= 1'b1; bw <= r_we; breg <= r_a[4:2]; bok <= bin; bch <= bin ? r_a[5 +: CW] : '0; bd <= r_d; end
        if (rst) begin busy <= 1'b0; tsk <= '0; last <= 1'b0; bp <= 1'b0; st <= '0; sh <= 11'd1; blk <= '0; end
    end
    reg bstart, bstop; wire bwr = tb && sh[0] && bw && bok && !rst; always @(posedge clk) begin bstart <= bwr && breg == 3'd0 && !run[tch]; bstop <= bwr && breg == 3'd1 && bd[0] && run[tch]; end      // (in step 1)
    always @(posedge clk) r_ack <= tb && sh[1] && !rst;

    // ---- LUT RAMs: the descriptor, the work words, counters {bursts to read, to write} and rows, what a row's ops need
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [31:0] dm [0:(8<<CW)-1];
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [31:0] wk [0:(8<<CW)-1];
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [23:0] km [0:(2<<CW)-1];
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [15:0] at [0:(1<<CW)-1];         // {first half word, last half word, {old, turn} or picture 1's first half word, picture 2's}
    reg [31:0] a, b, r; reg [15:0] atq; reg axa, axb; always @(posedge clk) begin atq <= at[tch]; axa <= |atq[7:4]; axb <= |atq[3:0]; end      // (axa, axb: picture 1, 2 is not aligned)
    reg [2:0] wi, ci, ut, win, cin, utn; reg ae, uv, as, aen, uvn, asn; reg [2:0] bs, bsn; reg [7:0] kc, kcn;      // a step's orders (..n), done in the next one: work word and descriptor word to read, take the word or the status, what goes to b, a small number; the sum goes to word ut
    wire [31:0] cq = dm[{tch, ci}], wq = wk[{tch, wi}];
    reg [23:0] kq; always @(posedge clk) kq <= km[{tch, tr || ta}];
    reg [1:0] nr, nw, nrc, nwc; reg [1:0] nxp; wire nx = |nxp; reg bad, zero; reg [3:0] so, dof, qh, z, a0; reg lead; reg [4:0] bm; reg [15:0] lx; reg [11:0] rlx;
    wire [11:0] kr = kq[23:12], kw = kq[11:0];
    always @(*) begin                                                             // (step 1 of an op: how many bursts; halves: 1 is 64 bytes read)
        nrc = (cty == TX || hv || vp || vf) ? 2'd1 : (cty == CP && !vb) ? ((|kr[11:1]) ? 2'd2 : {1'b0, kr[0]}) : 2'd0;
        nwc = (vb || vp || vf || cty == TX) ? 2'd0 : (cty == RX || hv) ? 2'd1 : (|kw[11:1]) ? 2'd2 : {1'b0, kw[0]};
    end
    wire [3:0] stat = {s3[tch], s2[tch], s1[tch], run[tch]};
    always @(*) begin                                                             // (a, b are there two steps after the order, r four; the word can be read again five after it)
        win = W_S; aen = 1'b1; asn = 1'b0; cin = 3'd5; bsn = 3'd0; kcn = 8'd0; uvn = 1'b0; utn = W_S;
        if (tb) begin win = breg[1] ? W_DONE : W_HEAD; aen = !bw && bok && ((breg == 3'd0 && started[tch]) || (breg == 3'd2 && dz[tch])); asn = !bw && bok && breg == 3'd1; bsn = 3'd5; uvn = bstart; utn = W_HEAD; end
        if (tf) win = W_HEAD;
        if (tc) begin aen = 1'b0; bsn = 3'd1; utn = st[2:0] - 1'b1; cin = sh[0] ? 3'd1 : st <= 4'd2 ? 3'd5 : utn; uvn = st >= 4'd3 && st <= 4'd5; end      // (words 2, 3, 4 to W_S, W_D, W_T)
        if (tr) begin
            win = (sh[0] || sh[5]) ? W_S : (sh[1] || sh[7]) ? W_D : W_T;
            bsn = st >= 4'd5 ? 3'd0 : ((mgn && !st[0] && !st[2]) || (hv && !sh[0])) ? 3'd4 : 3'd2;
            if (hv) kcn = st[1] ? -{3'd0, so, 1'b0} : -{2'd0, so, 2'b00};                         // (halves: the source from a multiple of 64 on, the destinations from where its first pixel would go)
            if (mg && !(&st[2:0])) kcn = -{4'd0, dof[3:1], 1'b0};                                 // (a merge's pictures count from the start of the destination's first burst)
            uvn = st >= 4'd5 && st <= 4'd7; utn = sh[5] ? W_SP : sh[6] ? W_TP : W_DP;
        end
        if (to) begin
            win = sh[2] ? (vf ? W_HEAD : W_SP) : ((mg && sh[3]) || (sp && sh[4])) ? W_TP : W_DP; utn = win; uvn = (sh[2] && !vf) || (sh[3] && (mg || nw != 2'd0)) || (two && sh[4]);
            kcn = sh[2] ? (vb ? 8'hE0 : mg ? 8'd32 : hv ? 8'd64 : {1'b0, nr, 5'd0}) : (mg && sh[3]) ? 8'd32 : {1'b0, nw, 5'd0};
        end
        if (ta) begin win = sh[0] ? W_S : sh[1] ? W_D : W_T; cin = (sh[2] && !sp) ? 3'd7 : 3'd6; bsn = (sh[1] || (sh[2] && sp)) ? 3'd3 : 3'd2; uvn = st <= 4'd2; utn = win; end
        if (tn) begin win = W_DONE; aen = sh[0] && dz[tch]; cin = 3'd0; bsn = sh[0] ? 3'd0 : 3'd1; kcn = 8'd1; uvn = sh[0] || (sh[2] && nx); utn = sh[0] ? W_DONE : W_HEAD; end
    end
    always @(posedge clk) begin wi <= win; ci <= cin; ut <= utn; ae <= aen; as <= asn; uv <= uvn && !rst; bs <= bsn; kc <= kcn; end
    // the adder: a, b; the low half; the high half, r
    reg [16:0] sl; reg [15:0] ah, bh; reg u1, u2, u3; reg [CW+2:0] u1t, u2t, u3t;
    always @(posedge clk) begin
        a <= ae ? wq : {28'd0, as ? stat : 4'd0};
        case (bs) 3'd0: b <= {{24{kc[7]}}, kc}; 3'd1: b <= cq; 3'd2: b <= {16'd0, cq[15:0]}; 3'd3: b <= {16'd0, cq[31:16]}; 3'd4: b <= {17'd0, cq[15:1]}; default: b <= bd; endcase
        sl <= {1'b0, a[15:0]} + {1'b0, b[15:0]}; ah <= a[31:16]; bh <= b[31:16]; r <= {ah + bh + 16'(sl[16]), sl[15:0]};
        u1 <= uv; u2 <= u1; u3 <= u2; u1t <= {tch, ut}; u2t <= u1t; u3t <= u2t;
        if (u3) wk[u3t] <= r;
        if (rst) begin u1 <= 1'b0; u2 <= 1'b0; u3 <= 1'b0; end
    end
    assign r_q = a;

    // ---- checks and the small sums of a row
    wire sdt = cty == RX || cty == TX, uS = cty == CP || mg || cty == TX || hv, uD = cty != TX, d4 = (csw && !hv) || mg;       // d4: the destination is a multiple of 4
    reg ac0, ac1, ac5; always @(posedge clk) begin ac0 <= (|a[31:30]) || a[0]; ac1 <= a[1]; ac5 <= |a[4:1]; end wire ac = ac0 || (sdt && ac5), rcn = r[30] && (|r[15:0]); reg rc; always @(posedge clk) rc <= rcn;          // an address that will not do; the row's end is behind 1 GB
    wire tyok = b[3:0] == 4'd0 ? MERGE != 0 || !b[9] : b[3:0] == 4'd1 || (MERGE != 0 && (b[3:0] == 4'd2 || b[3:0] == 4'd5 || (SPLIT != 0 && b[3:0] == 4'd6))) || ((b[3:0] == 4'd3 || b[3:0] == 4'd4) && tch == '0);
    always @(posedge clk) begin
        if (sh[0]) bad <= 1'b0; if (sh[1]) nxp <= {|cq[31:16], |cq[15:0]};
        if (tf && sh[2]) bad <= (|a[31:30]) || (|a[4:0]);
        if (tc && sh[2]) bad <= !tyok;
        if (tc && sh[4]) begin if (b[0] || (sdt && (|b[4:1])) || ((d4 || hv) && b[1])) bad <= 1'b1; zero <= b[31:16] == 16'd0 || b[15:0] == 16'd0; end
        if (tr) case (st)
            4'd2: begin so <= hv ? a[5:2] : a[4:1]; end
            4'd3: begin if (uS && (ac || (((csw && !mg) || hv) && ac1))) bad <= 1'b1; dof <= a[4:1]; end
            4'd4: begin if (uD && (ac || (d4 && ac1))) bad <= 1'b1; bm <= {1'b0, so} - 1'b1; qh <= so - dof; lead <= so > dof; end
            4'd5: begin if ((uS && rc) || (two && ac)) bad <= 1'b1; bm <= {1'b0, dof} - 1'b1; lx <= {{11{bm[4]}}, bm} + {1'b0, b[15:1]}; end          // the last half word, counted from the first burst's start: source, then destination
            4'd6: begin if (uD && rc) bad <= 1'b1; lx <= {{11{bm[4]}}, bm} + {1'b0, b[15:1]}; rlx <= lx[15:4] + 1'b1; if (hv) z <= lx[3:0]; end
            4'd7: begin if (two && rc) bad <= 1'b1; if (!hv) z <= lx[3:0]; lx[15:4] <= lx[15:4] + 1'b1; end
            4'd9: a0 <= mg ? r[4:1] : {qh != 4'd0 && qh <= 4'd8, qh[2:0]};         // (old: all that a beat needs came one beat before)
            4'd10: begin if (!hv) at[tch] <= {dof, z, a0, r[4:1]}; a0 <= r[4:1]; end
            4'd11: at[tch] <= {so, z, r[4:1], a0};                                     // (halves: first and last pixel of the 16, where the first of the 16 goes: lower or only picture, upper)
            default: ;
        endcase
        if (to && sh[0]) begin vb <= mid[tch] && own != tch; vp <= pr[tch]; vf <= tyn == FL && own != tch; end
        if (sh[1]) begin nr <= tf ? 2'd1 : nrc; nw <= tf ? 2'd0 : nwc; end
    end
    reg re; always @(posedge clk) re <= !(vb || vp || vf) && ((cty == TX || hv) ? !(|kr[11:1]) : cty == RX ? !(|kw[11:1]) : !((|kw[11:2]) || (&kw[1:0])));       // the row's last op
    wire kwe = (to && sh[4]) || (tr && sh[8]) || (tc && sh[4]) || (ta && sh[1]);
    reg [2:0] kra, kwa; always @(posedge clk) begin kra <= vb ? 3'd1 : -{1'b0, nr}; kwa <= -{1'b0, nw}; end      // (what an op takes off)
    reg [11:0] kro, kwo; always @(posedge clk) begin kro <= kr + {{9{kra[2]}}, kra}; kwo <= kw + {{9{kwa[2]}}, kwa}; end
    wire [23:0] kd = to ? {kro, kwo} : tr ? {rlx, lx[15:4]} : {8'd0, tc ? b[31:16] : kq[15:0] - 1'b1};
    reg kwq; reg [23:0] kdq; reg [CW:0] kaq; always @(posedge clk) begin kwq <= kwe && !rst; kdq <= kd; kaq <= {tch, tc || ta}; if (kwq) km[kaq] <= kdq; end

    // ---- the channels: phase and flags; what they want next
    wire go2 = (to && sh[4] && !vb) || (tf && sh[3] && !bad), go3 = to && two && sh[5], push = go2 || go3; reg pq; always @(posedge clk) pq <= push && !rst;       // an op goes out (counted a cycle later)
    reg pwq; always @(posedge clk) pwq <= !rst && ((tb && sh[0]) || (ta && sh[0]) || ((tab || te) && sh[0]) || ((tf || tn) && sh[2]) || (to && sh[3]) || (tc && sh[4]) || (tr && sh[7]));      // (now the phase changes, perhaps)
    wire pw = pwq && !(tb && !bstart) && !(to && !re); reg [2:0] pn; always @(*) begin
        pn = IDLE;
        if (tb) pn = FETCH;
        if (tf) pn = bad ? ABW : WAITD;
        if (tc) pn = bad ? ABW : zero ? DRAIN : ROW;
        if (tr) pn = bad ? ABW : OP;
        if (to) pn = lr[tch] ? DRAIN : ADV;
        if (ta) pn = ROW;
        if (tn) pn = nx ? FETCH : IDLE;
        if (tab) pn = ABW;
        if (te) pn = IDLE;
    end
    reg d1v, d2v; reg [CW-1:0] d1c, d2c;                                           // an op is over: one without a write; one whose write is done
    reg se; always @(posedge clk) se <= sd_err && !rst;
    reg gr; reg [3:0] rxw; reg [1:0] rxb, txb; wire rxgo;                          // the card's words: 8 were asked for; still to come; blocks of 8 in use
    for (genvar c = 0; c < N; c = c + 1) begin : ch
        wire me = tch == CW'(c);
        reg [2:0] ph, t_; reg run_, stp_, s1_, s2_, s3_, ie_, sw_, up_, hs_, pr_, mid_, fst_, lr_, sta_, dz_, sdon, sf; reg [4:0] oc;       // (hs_: this copy turns; sf: the card failed; oc: ops under way)
        assign run[c] = run_, s1[c] = s1_, s2[c] = s2_, s3[c] = s3_, sw[c] = sw_, up[c] = up_, pr[c] = pr_, mid[c] = mid_, fst[c] = fst_, lr[c] = lr_, started[c] = sta_, dz[c] = dz_, ty[3*c +: 3] = t_;
        always @(posedge clk) begin
            oc <= oc + 5'(me && pq) - 5'(d1v && d1c == CW'(c)) - 5'(d2v && d2c == CW'(c)); irq[c] <= 1'b0;
            if (me && pw) ph <= pn;
            if (c == 0 && sdon && se) sf <= 1'b1;
            if (me) begin
                if (bstart) begin run_ <= 1'b1; stp_ <= 1'b0; s1_ <= 1'b0; s2_ <= 1'b0; s3_ <= 1'b0; sta_ <= 1'b1; sdon <= 1'b0; sf <= 1'b0; end
                if (bstop) stp_ <= 1'b1;
                if (tc && sh[2]) begin t_ <= b[2:0]; ie_ <= b[8]; sw_ <= MERGE != 0 && b[9] && (b[2:0] == CP || b[2:0] == MG || b[2:0] == PK || b[2:0] == SL); up_ <= MERGE != 0 && b[10]; end
                if (tc && sh[5]) sdon <= sdt;
                if (bad && ((tf && sh[3]) || (tc && sh[5]) || (tr && sh[8]))) s1_ <= 1'b1;
                if (tr && sh[5]) lr_ <= kq[15:0] == 16'd1;
                if (tr && sh[8]) begin pr_ <= cty == CP && lead; hs_ <= cty == CP && qh != 4'd0; mid_ <= 1'b0; fst_ <= 1'b1; end
                if (to && sh[4]) begin if (vb) begin pr_ <= 1'b1; mid_ <= 1'b0; end else if (vp) begin pr_ <= 1'b0; mid_ <= 1'b1; end else if (!vf) mid_ <= hs_; end
                if (to && last && nw != 2'd0) fst_ <= 1'b0;
                if (tab && sh[0]) s2_ <= sf;
                if (tn && sh[3]) begin dz_ <= 1'b1; sdon <= 1'b0; sf <= 1'b0; irq[c] <= ie_ || !nx; if (!nx) run_ <= 1'b0; end
                if (te && sh[0]) begin run_ <= 1'b0; s3_ <= stp_; sdon <= 1'b0; sf <= 1'b0; irq[c] <= 1'b1; end
            end
            if (rst) begin ph <= IDLE; run_ <= 1'b0; stp_ <= 1'b0; s1_ <= 1'b0; s2_ <= 1'b0; s3_ <= 1'b0; sta_ <= 1'b0; dz_ <= 1'b0; sdon <= 1'b0; sf <= 1'b0; oc <= '0; irq[c] <= 1'b0; end
        end
        wire ab = stp_ || sf, oz = oc == 5'd0 && !pq, istx = c == 0 && t_ == TX, isrx = c == 0 && t_ == RX;
        reg v; reg [8:0] t; always @(*) begin
            v = 1'b0; t = 9'd1 << T_AB;
            case (ph)
                FETCH: begin v = 1'b1; if (!ab) t = 9'd1 << T_FETCH; end
                WAITD: begin v = oz; if (!ab) t = 9'd1 << T_CHK; end
                ROW: begin v = 1'b1; if (!ab) t = 9'd1 << T_ROW; end
                ADV: begin v = 1'b1; if (!ab) t = 9'd1 << T_ADV; end
                OP: if (ab) v = 1'b1; else begin t = 9'd1 << T_OP; v = isrx ? gr && rxw == 4'd0 : istx ? !txb[1] : 1'b1; end
                DRAIN: if (oz && (!istx || txb == 2'd0)) begin v = 1'b1; t = 9'd1 << T_FIN; end else v = ab && istx;          // (all is asked for: only the card could still keep it waiting for ever)
                ABW: begin v = oz; t = 9'd1 << T_END; end
                default: ;
            endcase
        end
        reg v_, l_, m_; reg [8:0] w_; always @(posedge clk) begin v_ <= v && !rst; w_ <= t; l_ <= t[T_FETCH] || t[T_OP]; m_ <= MERGE != 0 && t[T_OP] && t_ == MG; end
        assign wv[c] = v_, wl[c] = l_, wm[c] = m_, wt[9*c +: 9] = w_;
        if (c == 0) begin : g0 assign rxgo = ph == OP && isrx && !gr && !rxb[1] && !ab; end
    end

    // ---- ops go out: to the reads, the data path, the writes
    localparam OW = 28 + CW;
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [26:0] rq [0:15]; (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [CW+26:0] wa [0:15]; (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [OW-1:0] oq [0:15];
    reg [4:0] rqw, rqr, waw, war, oqw, oqr; reg [RB:0] al, fp;                                 // al: the ring's beats given away, fp: the first one still in use
    wire axn = st[0] ? axb : axa; wire [1:0] nrx = (to && mg) ? {axn, !axn} : (to && hv) ? {!st[0], 1'b0} : nr;           // (a merge's 32 bytes: one burst or, not aligned, two)
    reg [3:0] ok; wire axw = st[0] ? axa : axb; wire [1:0] nwo = (to && hv) ? {axn, !axn} : nw, nww = hv ? {axw, !axw} : nw;      // (halves: one burst or two are written; addresses go out a step after the ops)
    always @(*) if (tf) ok = O_WD; else if (vp) ok = O_PR; else if (vf) ok = O_PF; else case (cty) FL: ok = O_FL; MG: ok = st[0] ? O_MB : O_MA; RX: ok = O_RX; TX: ok = O_WD; PK: ok = {1'b1, cup, 2'd0}; SL: ok = st[0] ? O_PU : O_PL; default: ok = O_CP; endcase
    wire wap = to && nw != 2'd0 && ((sh[5] && !mg) || (sh[6] && two)); wire [RB:0] rgn = al - fp; wire [4:0] oqn = oqw - oqr, wan = waw - war;
    always @(posedge clk) begin
        if (push && nrx != 2'd0) begin rq[rqw[3:0]] <= {nrx, a[29:5]}; rqw <= rqw + 1'b1; al <= al + (RB+1)'({nrx, 1'b0}); end
        if (push) begin oq[oqw[3:0]] <= {tch, to && cty == TX, ok, nrx, nwo, fst[tch], re, csw && !tf, atq}; oqw <= oqw + 1'b1; own <= tch; end
        if (wap) begin wa[waw[3:0]] <= {tch, nww, a[29:5]}; waw <= waw + 1'b1; end
        rr4 <= rgn <= (RB+1)'((1<<RB) - 4); rr8 <= rgn <= (RB+1)'((1<<RB) - 8); oqok <= oqn < 5'd8 && wan < 5'd12;
        if (rst) begin rqw <= '0; al <= '0; oqw <= '0; waw <= '0; own <= '0; rr4 <= 1'b0; rr8 <= 1'b0; oqok <= 1'b0; end
    end

    // ---- the port: reads and writes take turns; tags tell whose write is done
    reg lw; reg [24:0] ad; reg [1:0] n_; reg [3:0] wrdy; reg wpl;                   // writes whose data are all in the queue; one more
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [CW-1:0] tq [0:15]; reg [3:0] tqw, tqr;
    reg rne, wne; always @(posedge clk) begin rne <= rqw != rqr && !rst; wne <= wrdy != 4'd0 && !rst; end      // (never two requests in a row: right again when the next one can go)
    wire take = (!req || ack) && (rne || wne), dow = wne && (!rne || !lw);
    wire [26:0] rqh = rq[rqr[3:0]]; wire [CW+26:0] wah = wa[war[3:0]];
    assign addr = {ad, 3'd0}, nb = {4'd0, n_};
    always @(posedge clk) begin
        if (ack) req <= 1'b0;
        if (take) begin req <= 1'b1; we <= dow; lw <= dow; {n_, ad} <= dow ? wah[26:0] : rqh; if (dow) begin war <= war + 1'b1; tqw <= tqw + 1'b1; end else rqr <= rqr + 1'b1; end
        if (take && dow) tq[tqw] <= wah[27 +: CW];
        wrdy <= wrdy + 4'(wpl) - 4'(take && dow);
        d2v <= wdone; d2c <= tq[tqr]; if (wdone) tqr <= tqr + 1'b1;
        if (rst) begin req <= 1'b0; we <= 1'b0; lw <= 1'b0; war <= '0; rqr <= '0; tqw <= '0; tqr <= '0; wrdy <= '0; d2v <= 1'b0; end
    end

    // ---- data path, step by step: an op begins when all that it reads is here
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [127:0] ring [0:(1<<RB)-1]; reg [RB-1:0] rw; reg [RB:0] got, rb;                // got: beats here that no op has taken yet; rb: where the next op's begin
    reg pv; reg [OW-1:0] p; reg dv; reg [CW-1:0] dc; reg dtx; reg [3:0] dk; reg [1:0] dw; reg ds; reg [4:0] lo, hi; reg [3:0] dx; reg [RB:0] fpn; reg [RB-1:0] rp;
    reg sq; reg [1:0] sn; reg [1:0] j, jl, sc; reg [3:0] ob, orp; reg [4:0] used; reg oroom, wn1;         // beat of the op, the last one, steps in a beat; the queue: the op's first beat, the next to go, beats in use
    wire [3:0] pk = p[26:23]; wire [1:0] pr2 = p[22:21], pw2 = p[20:19]; wire pold = (pk == O_CP || pk == O_PR) && p[7], pm = MERGE != 0 && pk[3:1] == 3'b011, ph_ = MERGE != 0 && pk[3];
    wire [3:0] px = ((pm && pk[0]) || (ph_ && pk[1])) ? p[3:0] : p[7:4]; wire [4:0] pb = ph_ ? {1'b0, px} : 5'd0; wire [1:0] prb = (SPLIT != 0 && ph_) ? {!pk[0], 1'b0} : pr2;      // (prb: bursts that the ring moves on)
    reg dmg, dhv, dwd, dwr, dtw, hf;               // hf: which half of a beat; a merge's op; halves; four words a beat; half a beat lies across two
    wire sub = dwd ? (&sc) : !(dtw && hf) || sc[0], dlast = dv && sub && j == jl;
    wire start = pv && (pr2 == 2'd0 || (pr2[0] ? (|got[RB:1]) : (|got[RB:2]))) && (pw2 == 2'd0 || oroom) && !dv;       // (a cycle between two ops: what a start needs stays short)
    reg [1:0] ewn; wire [4:0] un = used + {2'd0, ewn, 1'b0} - 5'(wn1);      // (counted when an op ends: so oroom keeps room for two)
    always @(posedge clk) begin
        if (rd_valid) begin ring[rw] <= rdata; rw <= rw + 1'b1; end
        sq <= start && !rst; sn <= pr2; got <= got + (RB+1)'(rd_valid) - (sq ? (RB+1)'({sn, 1'b0}) : '0); ewn <= (dlast && dwr && !rst) ? dw : 2'd0;
        if (start || !pv) begin pv <= oqw != oqr; p <= oq[oqr[3:0]]; if (oqw != oqr) oqr <= oqr + 1'b1; end
        wn1 <= wr_next; used <= un; oroom <= used <= 5'd8; if (wr_next) orp <= orp + 1'b1;
        if (dv) begin sc <= sub ? 2'd0 : sc + 1'b1; if (sub) begin j <= j + 1'b1; hf <= !hf; end if (dmg ? hf && !sc[0] : sub) rp <= rp + 1'b1; end
        if (dlast) begin dv <= 1'b0; fp <= fpn; if (dwr) ob <= ob + {1'b0, dw, 1'b0}; end
        if (start) begin
            dv <= 1'b1; dmg <= pm; dhv <= ph_; dtw <= (pm || ph_) && (|px[1:0]); dwd <= pk == O_WD || pk == O_RX; dwr <= pw2 != 2'd0 && pk != O_MA; {dc, dtx} <= p[27 +: CW+1]; dk <= pk; dw <= pw2; ds <= p[16]; dx <= px; hf <= px[2];
            lo <= pb + (p[18] ? {1'b0, p[15:12]} : 5'd0); hi <= pb + {!ph_ && (!p[17] || pw2[1]), p[17] ? p[11:8] : 4'd15};      // (the op's first and last half word that are written)
            j <= 2'd0; sc <= 2'd0; jl <= {((pk == O_CP || pk == O_FL || pm) && pw2[1]) || ph_, 1'b1};
            rp <= rb[RB-1:0] + RB'(pm && px[3]) - RB'(pold); rb <= rb + (RB+1)'({prb, 1'b0}); fpn <= rb + (RB+1)'({prb, 1'b0}) - (RB+1)'(pold);         // (old: the beat before is turned in; the op's last one stays for the next)
        end
        if (rst) begin rw <= '0; got <= '0; rb <= '0; pv <= 1'b0; oqr <= '0; wn1 <= 1'b0; used <= '0; oroom <= 1'b0; orp <= '0; dv <= 1'b0; ob <= '0; fp <= '0; end
    end
    // stage 1: how far to turn, what a lane is; which half words of the beat are outside the rectangle
    reg v1; reg [RB-1:0] rp1; reg [3:0] oa1, oa2, oa3, od1, od2, od3; reg [2:0] am1, as1; reg al1; reg [1:0] md1; reg rx1, fl1, ot1, wr1, sw1, par1, pal1, mw2, mw3; reg [1:0] sc1; reg [7:0] sk1, sk2, sk3; reg hl1, hl2, hl3, cw1, cw2, cw3, tw1, tw2, tw3; reg [CW+2:0] ca1, ca2, ca3;
    reg e1, e2, e3, ew1, ew2, ew3, er1, er2, er3; reg [CW-1:0] ec1, ec2, ec3;
    wire str = dk == O_CP || dk == O_PR || dk == O_FL; wire [1:0] dq = dhv ? 2'(({1'b0, dx[3:2]} + {1'b0, j}) >> 1) + {1'b0, sc[0]} : j;      // (str: lane by lane; dq: the beat to write)
    wire jlt = j < lo[4:3], jle = j == lo[4:3], jgt = j > hi[4:3], jge = j == hi[4:3];
    always @(posedge clk) begin      // md1: lanes come from 0: each its own, 1: the same word, 2: a half beat (merge), 3: every second half word; as1: the first lane of a half beat; al1: am1's last bit for the low bytes
        v1 <= dv; rp1 <= rp; oa1 <= {ob[3:1] + 3'(j[1]), j[0]}; od1 <= {ob[3:1] + 3'(dq[1]), dq[0]}; sc1 <= sc; as1 <= {hf, dx[1:0]}; al1 <= dhv ? dk[2] ^ ds : (str || dmg) && dx[0] && dk != O_FL;
        am1 <= dmg ? {hf, dx[1:0]} : dhv ? {dx[1] ^ dx[0], dx[0], dk[2]} : dk == O_WD ? {sc, 1'b0} : (dk == O_CP || dk == O_PR) ? dx[2:0] : 3'd0;
        md1 <= dmg ? 2'd2 : dhv ? 2'd3 : {1'b0, !str}; rx1 <= dk == O_RX; fl1 <= dk == O_FL; ot1 <= (dk == O_CP || dk == O_PR) && (|dx[2:0]); wr1 <= dv && dw != 2'd0; sw1 <= MERGE != 0 && ds && !dmg && !dhv; par1 <= dk[0]; pal1 <= dk[0] ^ ds;
        for (int i = 0; i < 8; i = i + 1) sk1[i] <= jlt || (jle && 3'(i) < lo[2:0]) || jgt || (jge && 3'(i) > hi[2:0]);
        hl1 <= dv && (dk == O_CP || dk == O_PR || (dk == O_PF && j[0]) || (dk == O_WD && !dtx && j[0] && sc == 2'd0)); cw1 <= dv && dk == O_WD && !dtx; tw1 <= dv && dk == O_WD && dtx; ca1 <= {dc, j[0], sc};      // (a fill's pattern is word 4: `h` takes it when the descriptor passes)
        e1 <= dlast; ew1 <= dwr; er1 <= dk == O_RX; ec1 <= dc;
        if (rst) begin v1 <= 1'b0; hl1 <= 1'b0; wr1 <= 1'b0; cw1 <= 1'b0; tw1 <= 1'b0; e1 <= 1'b0; end
    end
    // stage 2: the beat, and for each byte the half word that it comes from; 3: turned; then into the queue, `h`, the descriptor or the card's words
    reg [127:0] bt, x, h; reg [23:0] sh_, sl_; reg [15:0] we2, we3; reg [7:0] ol2, ol3;                            // sh_, sl_: for the high and the low byte of each lane; ol: from `h`
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [31:0] rf [0:15]; reg [3:0] rfw, rfr; wire [31:0] rfq = rf[rfr];
    wire flush = te && sh[0] && tch == '0;
    function automatic [2:0] from(input [2:0] i, input [1:0] m, input [2:0] am); from = (m == 2'd0 ? i : m == 2'd1 ? {2'd0, i[0]} : m == 2'd2 ? {1'b0, i[2:1]} : {i[1:0], 1'b0}) + am; endfunction
    function automatic [7:0] pick(input [63:0] d, input [2:0] s); case (s) 3'd0: pick = d[7:0]; 3'd1: pick = d[15:8]; 3'd2: pick = d[23:16]; 3'd3: pick = d[31:24]; 3'd4: pick = d[39:32]; 3'd5: pick = d[47:40]; 3'd6: pick = d[55:48]; default: pick = d[63:56]; endcase endfunction
    wire [63:0] bhi, blo; for (genvar i = 0; i < 8; i = i + 1) begin : hl assign bhi[8*i +: 8] = bt[16*i+8 +: 8], blo[8*i +: 8] = bt[16*i +: 8]; end
    for (genvar i = 0; i < 8; i = i + 1) begin : lane
        wire ov = {1'b0, as1} + 4'(i / 2) >= 4'd8, mw = ov == sc1[0];               // (a merge: this lane's half word is in the beat behind)
        wire [3:0] il = {sc1[0], 3'(i)} - {1'b0, as1}; wire hw = !(|il[3:2]);            // (halves: one of the 4 goes to this lane)
        always @(posedge clk) begin
            sh_[3*i +: 3] <= from(3'(i), md1, am1); sl_[3*i +: 3] <= from(3'(i) ^ {2'd0, sw1}, md1, {am1[2:1], al1});
            we2[2*i+1] <= wr1 && (rx1 ? sc1 == 2'(i / 2) : !md1[1] || (md1[0] ? hw : mw && par1 == 1'(i % 2)));
            we2[2*i] <= wr1 && (rx1 ? sc1 == 2'(i / 2) : !md1[1] || (md1[0] ? hw : mw && pal1 == 1'(i % 2)));
            ol2[i] <= fl1 || (ot1 && {1'b0, am1} + 4'(i) < 4'd8);
            x[16*i+8 +: 8] <= pick(bhi, sh_[3*i +: 3]); x[16*i +: 8] <= pick(blo, sl_[3*i +: 3]);
        end
        (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [7:0] mh [0:15]; (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [7:0] ml [0:15]; (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg ms [0:15];
        always @(posedge clk) begin
            if (we3[2*i+1]) mh[od3] <= ol3[i] ? h[16*i+8 +: 8] : x[16*i+8 +: 8];
            if (we3[2*i]) ml[od3] <= ol3[i] ? h[16*i +: 8] : x[16*i +: 8];
            if (mw3) ms[oa3] <= sk3[i];
            wdata[16*i +: 16] <= {mh[orp], ml[orp]}; wskip[i] <= ms[orp];          // (always the next one to go: it is right in the cycle after wr_next)
        end
    end
    (* ram_style = "distributed", syn_ramstyle = "distributed_ram" *) reg [31:0] tf_ [0:15]; reg [4:0] tfw, tfr; reg [2:0] tk; wire tne = tfw != tfr, txt = tx_v && tx_r, rxt = rx_v && rx_r;
    wire [3:0] rxn = rxgo ? 4'd8 : rxw - 4'(rxt);
    always @(posedge clk) begin
        bt <= rx1 ? {4{rfq}} : ring[rp1]; if (v1 && rx1) rfr <= rfr + 1'b1;
        oa2 <= oa1; oa3 <= oa2; od2 <= od1; od3 <= od2; mw2 <= wr1; mw3 <= mw2; sk2 <= sk1; sk3 <= sk2; hl2 <= hl1; hl3 <= hl2; cw2 <= cw1; cw3 <= cw2; tw2 <= tw1; tw3 <= tw2; ca2 <= ca1; ca3 <= ca2; we3 <= we2; ol3 <= ol2;
        e2 <= e1; e3 <= e2; ew2 <= ew1; ew3 <= ew2; er2 <= er1; er3 <= er2; ec2 <= ec1; ec3 <= ec2;
        if (hl3) h <= x; if (cw3) dm[ca3] <= x[31:0];
        d1v <= e3 && !ew3; d1c <= ec3; wpl <= e3 && ew3;
        // the card's words: asked for 8 at a time and only for an op that is next, so nothing of a later command is ever taken
        if (rxt) begin rf[rfw] <= rx_d; rfw <= rfw + 1'b1; end
        rxw <= rxn; rx_r <= rxn != 4'd0; rxb <= rxb + 2'(rxgo) - 2'(e3 && er3); if (rxgo) gr <= 1'b1; else if (go2 && to && cty == RX) gr <= 1'b0;
        if (tw3) begin tf_[tfw[3:0]] <= x[31:0]; tfw <= tfw + 1'b1; end
        if (!tx_v || tx_r) begin tx_v <= tne; tx_d <= tf_[tfr[3:0]]; if (tne) tfr <= tfr + 1'b1; end
        if (txt) tk <= tk + 1'b1; txb <= txb + 2'(go2 && to && cty == TX) - 2'(txt && (&tk));
        if (rst || flush) begin rfw <= '0; rfr <= '0; rxw <= '0; rx_r <= 1'b0; rxb <= '0; gr <= 1'b0; tfw <= '0; tfr <= '0; tx_v <= 1'b0; tk <= '0; txb <= '0; end
        if (rst) begin we3 <= '0; hl2 <= 1'b0; hl3 <= 1'b0; cw2 <= 1'b0; cw3 <= 1'b0; tw2 <= 1'b0; tw3 <= 1'b0; e2 <= 1'b0; e3 <= 1'b0; d1v <= 1'b0; wpl <= 1'b0; end
    end
endmodule
`default_nettype wire
