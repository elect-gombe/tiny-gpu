// The AE350's data bus (DDR AHB, 64 bits) on a port of ddr_ports.sv, the whole 1 GB of the DDR3: for an operating system, with the CPU's caches on (ae350_mem.sv: 8 MB, one line).
// > N lines of 32 bytes, each with a mark for every byte that is here. A read of a byte that is not here fetches the line; what the CPU has written stays. A write needs no fetch:
//   a line that the CPU writes as a whole (its cache writes one back) goes out without having been read.
// > Whole lines go out by themselves while the CPU goes on. Lines written in part are completed first (a fetch), when their place is needed, after IDLE quiet cycles, or for sync.
// > Up to 4 fetches are under way. Up to STR places are followed at a time (a copy reads its source and its destination in turn): after two misses
//   in a row at one of them the lines behind are fetched ahead (up to AHEAD of them that nobody has read yet, AHT for all places together).
// > sync: first the CPU's bus has to be quiet for a while, then the CPU waits (its accesses, not the APB) until sync ends; everything is written back and forgotten, then clean: before a command goes to the GPU, and before its status is read (ae350_apb.sv).
// > L2 != 0: behind the lines a second level in block RAMs, 2 ways of 2^L2 lines each (11: 128 KB), always the same as the memory. A line that is there comes in two beats instead of from the DDR3.
//   Every line that the CPU reads or writes back goes into it. sn_*: each command to the memory in its order (ddr_ports.sv): what another port writes is forgotten here, so sync need not empty it.
//   While a line's words are on their way into it, the line is one of the N (looked at first)
// The port: a request is one line; reads 4 words a beat, in the order of the requests; writes too, in the cycle after m_wr_next; m_wdone: a later read finds what was written.
`default_nettype none
module ae350_ddr #(parameter AW = 28, LN = 3, AHEAD = 3, IDLE = 64, L2 = 0, STR = 3, AHT = 5, QT = 15) (           // 2^AW words of memory, 2^LN lines
    input  wire        clk, reset,
    input  wire [31:0] haddr, input wire [1:0] htrans, input wire hwrite, input wire [2:0] hsize, input wire [63:0] hwdata,
    output wire [63:0] hrdata, output wire hready,
    input  wire        sync_i, output wire clean,
    output reg         m_req, output reg m_we, output wire [AW-1:0] m_addr,
    input  wire        m_ack, m_wr_next, m_wdone, output reg [127:0] m_wdata,
    input  wire        m_rd_valid, input wire m_rv2, input wire [127:0] m_rdata,      // (m_rv2: m_rd_valid again, from a register of its own: for the CPU's ready alone, timing)
    input  wire        sn_v, sn_w, sn_own, input wire [AW-4:0] sn_a            // a command: a write, this port's own, the line
);
    localparam N = 1 << LN, TW = AW - 3;                       // a line's address: TW bits
    function automatic [LN-1:0] num(input [N-1:0] h); num = '0; for (int i = 0; i < N; i = i + 1) if (h[i]) num = num | LN'(i); endfunction
    function automatic [N-1:0] low(input [N-1:0] h); low = h & (~h + 1'b1); endfunction
    function automatic [N-1:0] bitn(input [LN-1:0] i); bitn = N'(1) << i; endfunction
    // ---- the lines
    reg [N-1:0] v, dt, fp, pf;                                 // there, written, a fetch is under way, fetched ahead and not yet read
    reg [TW-1:0] tag [N-1:0]; reg [31:0] mk [N-1:0];
    // ---- the access in its data phase
    reg d_v, d_w; reg [AW+1:0] d_a; reg [7:0] strb;            // strb: its bytes
    // ---- sync, once nothing of the CPU's is on its way: its fence does not wait for the last words on this bus, and the command (on the APB) came before them: the GPU read a line whose last 8 bytes were
    // old (seen on the board, circuit f99k: once in some hundred pictures). So: QT quiet cycles first, the CPU's accesses go on meanwhile; if it is never quiet, after 1,023 cycles whenever no write waits
    reg sync, syc; reg [3:0] qt; reg [9:0] qo; wire bq = !htrans[1] && !d_v, bw_ = (htrans[1] && hwrite) || (d_v && d_w);
    always @(posedge clk) begin
        qt <= !bq || !sync_i ? 4'd0 : qt == 4'(QT) ? qt : qt + 1'b1; qo <= !sync_i ? 10'd0 : (&qo) ? qo : qo + 1'b1;
        sync <= sync_i && !reset && (sync || (bq && qt == 4'(QT)) || ((&qo) && !bw_)); syc <= sync && sync_i && !reset;      // (syc: what began in the cycle before sync shows in clean)
    end
    wire [TW-1:0] d_l = d_a[AW+1:5]; wire [1:0] d_b = d_a[4:3];
    wire [N-1:0] hv, full; reg [7:0] have; wire hit = |hv; wire [LN-1:0] hl = num(hv);
    reg [N-1:0] tm;                                            // tag[i] == d_l, compared in the cycle before (timing: the answer to the CPU, whose pins are far away, begins here); see below
    for (genvar i = 0; i < N; i = i + 1) begin : cmp assign hv[i] = tm[i]; assign full[i] = &mk[i]; end
    always @(*) begin have = '0; for (int i = 0; i < N; i = i + 1) if (hv[i]) have = have | mk[i][8*d_b +: 8]; end
    wire rdok = hit && (strb & ~have) == 8'd0;
    // rk[i]: the bytes are in line i, looked up in the cycle before with tm (timing: the answer to the CPU was the slowest way in the chip); what the CPU writes in this cycle counts in the next one
    // rh: tm and rk in one; hw: tm, and the line does not go out (timing: the answer's first gates). hw may miss a line for a cycle (gpr: one could go out): then the CPU waits, and nothing is written
    reg [N-1:0] rk, rh, hw; wire rdq = |rh;
    wire [7:0] sbn = 8'((hsize == 3'd0 ? 8'h01 : hsize == 3'd1 ? 8'h03 : hsize == 3'd2 ? 8'h0f : 8'hff) << haddr[2:0]);
    reg wbusy; reg [LN-1:0] wl; reg wk, wn;                    // a line goes out; wn: m_wr_next of the cycle before, which counts in wk only now (wke), and the word goes out whether it is asked for or not (timing: it comes late and from far away)
    wire wke = wk ^ wn;
    reg [N-1:0] wbl;                                           // {wbusy, wl}, a bit a line
    // ---- a line from the second level: into line xl, beat xb now, xn: the second one
    reg xs, xb, xn; reg [31:0] xbq /* synthesis syn_preserve = 1 */; reg [LN-1:0] xl; wire [127:0] xq; wire lok, lhit, p1sq, p1same, wfin, wcopy;      // (lok: it was looked for, lhit: and is there; p1same: its place may change in this cycle; wcopy, wfin: a line that went out goes in there too, is done)
    wire fv = m_rd_valid || xs; reg xs2 /* synthesis syn_preserve = 1 */;      // (xs2: xs again, for the answer to the CPU alone: timing)
    wire [N-1:0] wh = (d_v && d_w && !sync && !fv) ? hw : '0;      // the line that takes the CPU's word: not one that goes out (one way in for the CPU's words and the memory's)
    wire serve = d_v && !sync && (d_w ? |hw && !(m_rv2 || xs2) : rdq), sw = |wh, sr = serve && !d_w;
    assign hready = !d_v || serve;
`ifdef SB_SIM
    always @(posedge clk) if (!reset && m_rv2 !== m_rd_valid) begin $display("FAIL cpu cache: m_rv2"); $finish; end
`endif
    // ---- the bytes: two banks of 64 bits (even and odd double words), read by the CPU and by the way out
    reg [LN-1:0] ff [0:3]; reg [1:0] fw, fr; reg [2:0] fc; reg fb;      // whose fetches are under way, in order; the beat that comes
    wire [LN-1:0] fl = m_rd_valid ? ff[fr] : xl; wire fk = m_rd_valid ? fb : xb;
    wire [LN:0] ia = fv ? {fl, fk} : {hl, d_b[1]}, oa = {wl, wke};
    wire [15:0] fwe = {16{fv}} & ~mk[fl][16*fk +: 16];        // (what the CPU wrote is newer)
    wire [127:0] cq, oq;
    for (genvar b = 0; b < 16; b = b + 1) begin : by
        (* ram_style = "distributed" *) reg [7:0] ra [0:2*N-1]; (* ram_style = "distributed" *) reg [7:0] rb [0:2*N-1];
        wire we = fwe[b] || (sw && d_b[0] == 1'(b / 8) && strb[b % 8]); wire [7:0] wd = m_rd_valid ? m_rdata[8*b +: 8] : xs ? xq[8*b +: 8] : hwdata[8*(b % 8) +: 8];
        always @(posedge clk) if (we) begin ra[ia] <= wd; rb[ia] <= wd; end
        assign cq[8*b +: 8] = ra[{hl, d_b[1]}], oq[8*b +: 8] = rb[oa];
    end
    assign hrdata = d_b[0] ? cq[127:64] : cq[63:0];
    // ---- a place for a new line; a line to clean (both looked for in the cycle before, and looked at again)
    reg [LN-1:0] mru; reg [LN-1:0] rot;                       // the line of the last access; where the search starts
    reg vok; reg [LN-1:0] vi, vn /* synthesis syn_preserve = 1 */, vk /* synthesis syn_preserve = 1 */; reg cok, cfull; reg [LN-1:0] ci;
    reg [$clog2(IDLE):0] quiet; wire idle = quiet[$clog2(IDLE)];
    wire [N-1:0] empty = ~v, usable = v & ~dt & ~fp & ~pf & ~wbl & ~bitn(mru), after = ~((N'(1) << rot) - 1'b1);
    wire [N-1:0] place = |empty ? low(empty) : |(usable & after) ? low(usable & after) : low(usable);
    wire squeeze = !(|empty) && !(|usable);
    wire [N-1:0] out1 = dt & ~fp & ~wbl & full & (~bitn(mru) | {N{sync || idle}}), out2 = dt & ~fp & ~wbl & ~full & ((~bitn(mru) & {N{squeeze}}) | {N{sync || idle}});
    wire [N-1:0] outw = |out1 ? low(out1) : low(out2);
    // ---- fetched ahead
    localparam SW = STR > 1 ? $clog2(STR) : 1;
    reg pup; reg [SW-1:0] pks;                               // pn[pks] takes pa1 now: a cycle after the fetch ahead (timing: that decision is late)
    reg [STR-1:0] strm; reg pchk, phere; reg [TW-1:0] pn [STR-1:0], nx [STR-1:0], ll; reg lu; reg [SW-1:0] ls;    // nx: the line behind the last one that was read there; pn: the next one to fetch; it was looked for, and is here
    reg [SW-1:0] ps [N-1:0], ks, mrs, vr;                     // whose line it is; the place that is looked at; the one of the last access; the one that a new place takes
    wire [TW-1:0] pa = pn[ks], d_n = d_l + 1'b1; function automatic [SW-1:0] nxt(input [SW-1:0] i); nxt = i == SW'(STR - 1) ? '0 : i + 1'b1; endfunction
    // paq, pa1: pa and the line behind it, from the cycle before: right whenever pchk is 1 (it is looked at only then: neither ks nor its pn changed since). From ks on it was a table, an adder and the table again (timing)
    reg [TW-1:0] paq, pa1; always @(posedge clk) begin paq <= pa; pa1 <= pa + 1'b1; end
    wire [N-1:0] ph, pk; for (genvar i = 0; i < N; i = i + 1) begin : pc assign ph[i] = v[i] && tag[i] == pa; assign pk[i] = pf[i] && ps[i] == ks; end
    reg [LN:0] np, npk; always @(*) begin np = '0; npk = '0; for (int i = 0; i < N; i = i + 1) begin np = np + (LN+1)'(pf[i]); npk = npk + (LN+1)'(pk[i]); end end
    reg [STR-1:0] used; reg [3:0] uc;
    wire oth = |(strm & ~(STR'(1) << ks)), more = strm[ks] && npk < (LN+1)'(AHEAD);
`ifdef SB_SIM
    always @(posedge clk) if (!reset && pchk && (paq != pa || pa1 != pa + 1'b1 || (strm[ks] && !more))) begin $display("FAIL cpu cache: paq"); $finish; end
`endif
    // en, ep: d_l == nx[i], d_l == pn[i], compared in the cycle before, with what goes into them now (timing). They are asked only when a line comes for a read (put): d_l is the same then since that cycle
    reg [STR-1:0] en, ep; always @(posedge clk) for (int i = 0; i < STR; i = i + 1) begin
        en[i] <= (lu && ls == SW'(i)) ? d_l == ll : d_l == nx[i]; ep[i] <= (pup && pks == SW'(i)) ? d_l == pa1 : d_l == pn[i]; end
    reg [SW-1:0] sk; reg seq; always @(*) begin seq = 1'b0; sk = STR > 1 && vr == mrs ? nxt(vr) : vr; for (int i = STR - 1; i >= 0; i = i - 1) if (en[i] || (strm[i] && ep[i])) begin seq = 1'b1; sk = SW'(i); end end
    reg pok; wire miss = d_v && !hit, place_ok = pok;
    // pok: vi is a place that a line may take now. Worked out with vi in the cycle before (speed): what could spoil it since is a write to the line, or a fetch for the line the CPU waits for
`ifdef SB_SIM
    always @(posedge clk) if (!reset && pok && !(vok && !(v[vi] && (dt[vi] || fp[vi] || pf[vi])))) begin $display("FAIL cpu cache: pok"); $finish; end
`endif
    reg mq, lh; wire put = mq && place_ok && !sync && !xs && !p1sq; wire xgo = put && !d_w && lh;                // (mq: a miss of the cycle before, for speed; nothing took its place since)
`ifdef SB_SIM
    always @(posedge clk) if (!reset && put && !d_w) for (int i = 0; i < STR; i = i + 1) if (en[i] != (d_l == nx[i]) || (strm[i] && ep[i] != (d_l == pn[i]))) begin $display("FAIL cpu cache: en, ep"); $finish; end
`endif
    wire old = &uc && (lu || (put && !d_w));                   // a place that was not read during 16 lines is not followed any longer: what was fetched for it may go
    // ---- requests, one at a time
    reg [TW-1:0] ma; assign m_addr = {ma, 3'd0};
    wire go = !m_req && !reset, room = fc < 3'd4;
    reg rr; reg [LN-1:0] rl;                                  // the CPU waits for the rest of line rl (seen in the cycle before, for speed)
    wire g_read = go && room && !sync && ((put && !d_w && !lh) || (rr && !fp[rl]));                                               // what the CPU waits for
    reg [N-1:0] fullq;                                        // full, a cycle later (timing: at worst a line is fetched that was just complete)
    wire g_out = go && !g_read && cok && dt[ci] && !wbusy && !fp[ci] && cfull;                                         // a line goes out
    wire gpr = go && cok && dt[ci] && !wbusy && !fp[ci] && cfull;      // (g_out without g_read)
    wire g_fix = go && !g_read && cok && dt[ci] && !(wbusy && wl == ci) && !fp[ci] && !cfull && room && !fullq[ci];    // the rest of one
    // the CPU may be at this line: tl: v and six bits of the address, compared in the cycle before, as tm (more often than it is: that also keeps lines of the same place in another array; timing)
    reg [N-1:0] tl; wire near = tl[vn];
    reg syq; always @(posedge clk) syq <= sync;     // (what is still fetched ahead in sync's first cycle shows in clean before anybody looks at it, and is forgotten like the rest; timing)
    wire g_ahead = go && !g_read && !g_out && !g_fix && room && strm[ks] && pchk && !phere && !mq && !(d_v && near) && !syq && place_ok && np < (LN+1)'(AHT);
    wire g_f = g_read || g_fix || g_ahead; wire [LN-1:0] gl = g_read ? (put ? vi : rl) : g_fix ? ci : vi;
    wire fend = m_rd_valid && fb;
    assign clean = syc && sync_i && v == '0 && fc == 3'd0 && !m_req && !wbusy && !xs;
    // the marks and tags, each line for itself
    wire [TW-1:0] ha = haddr[AW+1:5]; wire dn = d_l == ha, an = paq == ha, ao = paq == d_l;      // (pa: for a line that is fetched ahead)
`ifdef SB_SIM
    always @(posedge clk) if (!reset && d_v && !d_w && rdq && !rdok) begin $display("FAIL cpu cache: rk"); $finish; end
    always @(posedge clk) if (!reset && d_v) for (int i = 0; i < N; i = i + 1) if (!sync && (tm[i] != (v[i] && tag[i] == d_l) || tl[i] != (v[i] && tag[i][5:0] == d_l[5:0]))) begin $display("FAIL cpu cache: tm, tl"); $finish; end
`endif
    wire dh6 = d_l[5:0] == ha[5:0], ph6 = paq[5:0] == ha[5:0], pd6 = paq[5:0] == d_l[5:0];
`ifdef SB_SIM
    always @(posedge clk) if (!reset && d_v && (rdq != |(hv & rk) || |(hw & ~(hv & ~wbl)))) begin $display("FAIL cpu cache: rh, hw"); $finish; end
`endif
    for (genvar i = 0; i < N; i = i + 1) begin : ln
        // (tm: for the next access if this one ends now, else for the same again; and against the tag that comes now if one does)
        wire nw = (put || g_ahead) && vi == LN'(i), fi = fv && fl == LN'(i), wi = wh[i];
        wire tn = tag[i] == ha, to = tag[i] == d_l;
        // kn: all 8 bytes, from a register (dw); fewer are looked at in the cycle after (ko): the bus' address comes late (timing)
        reg [3:0] dw; always @(posedge clk) for (int k = 0; k < 4; k = k + 1) dw[k] <= ((&mk[i][8*k +: 8]) || (fi && fk == k[1])) && !nw;
        wire kn = dw[haddr[4:3]] || (fi && fk == haddr[4]), ko = (strb & ~mk[i][8*d_b +: 8]) == 8'd0 || (fi && fk == d_b[1]);
        always @(posedge clk) fullq[i] <= full[i] && !nw;
        always @(posedge clk) rk[i] <= (hready ? kn : ko) && !nw;
        // (tm: v is in it, too: a line that goes, for sync, is seen here a cycle later, and the CPU waits then)
        always @(posedge clk) tm[i] <= (nw || (v[i] && !reset)) && (hready ? (nw ? (put ? dn : an) : tn) : (nw ? (put || ao) : to));
        wire th6 = tag[i][5:0] == ha[5:0], td6 = tag[i][5:0] == d_l[5:0];      // (compared first, chosen last: timing)
        always @(posedge clk) tl[i] <= (nw || (v[i] && !reset)) && (hready ? (nw ? (put ? dh6 : ph6) : th6) : (nw ? (put || pd6) : td6));
        always @(posedge clk) begin rh[i] <= !nw && v[i] && !reset && (hready ? kn && tn : ko && to); hw[i] <= (nw || (v[i] && !reset)) && (hready ? (nw ? (put ? dn : an) : tn) : (nw ? (put || ao) : to)) && !(wbl[i] && !wfin) && !(gpr && ci == LN'(i)); end
        always @(posedge clk) begin
            if (nw) tag[i] <= put ? d_l : paq;
            if ((put || g_ahead) && vk == LN'(i)) mk[i] <= '0;       // (nw, from a copy of vi: one gate for the tag and the marks had 69 loads; timing)
            else for (int b = 0; b < 32; b = b + 1) if ((fi && fk == 1'(b / 16)) || (wi && d_b == 2'(b / 8) && strb[b % 8])) mk[i][b] <= 1'b1;
        end
    end
    always @(posedge clk) begin
        rr <= d_v && !d_w && hit && !rdok && !g_read && !sync && !reset; rl <= hl;
        mq <= miss && !put && !g_ahead && !sync && !reset && (d_w || lok); lh <= lhit;
        xs2 <= !reset && (xgo || (xs && !(!m_rd_valid && xn)));
        if (xgo) begin xs <= 1'b1; xb <= d_b[1]; xbq <= {32{d_b[1]}}; xn <= 1'b0; xl <= vi; fp[vi] <= 1'b1; end
        else if (xs && !m_rd_valid) begin xb <= !xb; xbq <= ~xbq; xn <= 1'b1; if (xn) begin xs <= 1'b0; fp[xl] <= 1'b0; end end
        if (hready) begin d_v <= htrans[1]; d_w <= hwrite; d_a <= haddr[AW+1:0]; strb <= sbn; end
        if (htrans[1] || d_v || sync) quiet <= '0; else if (!idle) quiet <= quiet + 1'b1;
        // the CPU's access
        if (serve) mru <= hl;
        dt <= dt | wh;
        if (sr && pf[hl]) pf[hl] <= 1'b0;
        lu <= sr && pf[hl] && !reset; ll <= d_n; ls <= ps[hl]; if (lu) begin nx[ls] <= ll; mrs <= ls; end
        // a new line for it
        vok <= |(place) && !put && !g_ahead; pok <= |(place & ~wh & ~(rr ? bitn(rl) : '0)) && !put && !g_ahead && !reset; vi <= num(place); vn <= num(place); vk <= num(place); rot <= vi + 1'b1;
        cok <= |outw; ci <= num(outw); cfull <= |out1;
        pup <= !put && (g_ahead || (pchk && phere)) && !reset; pks <= ks; if (pup) pn[pks] <= pa1;
        if (put) begin
            v[vi] <= 1'b1; pf[vi] <= 1'b0;
            if (!d_w) begin
                nx[sk] <= d_n; pn[sk] <= d_n; mrs <= sk;
                if (!seq) begin strm[sk] <= 1'b0; vr <= nxt(sk); for (int i = 0; i < N; i = i + 1) if (ps[i] == sk) pf[i] <= 1'b0; end else if (!lh) strm[sk] <= 1'b1;     // (a line of the second level does not start it, nor end it)
            end
        end
        // ahead
        pchk <= more && !put && !g_ahead && !(pup && pks == ks); phere <= |ph;
        if (!put && (g_ahead || (pchk && phere))) pchk <= 1'b0;
        if (!put && (g_ahead || (pchk && phere) || !more) && (oth || !strm[ks])) begin ks <= nxt(ks); pchk <= 1'b0; end
        if (g_ahead) begin v[vi] <= 1'b1; pf[vi] <= 1'b1; ps[vi] <= ks; end
        // places that are not read any longer
        if (lu || (put && !d_w)) uc <= uc + 1'b1;
        if (old) begin used <= '0; strm <= strm & used; for (int i = 0; i < N; i = i + 1) if (!used[ps[i]]) pf[i] <= 1'b0; end
        if (lu) used[ls] <= 1'b1; if (put && !d_w) begin used[sk] <= 1'b1; if (seq && !lh) strm[sk] <= 1'b1; end
        if (g_ahead) pf[vi] <= 1'b1;
        // requests
        if (m_ack) m_req <= 1'b0;
        if (g_f || g_out) begin m_req <= 1'b1; m_we <= g_out; ma <= g_read ? d_l : g_ahead ? paq : tag[ci]; end
        if (g_f) begin ff[fw] <= gl; fw <= fw + 1'b1; fp[gl] <= 1'b1; end
        fc <= fc + 3'(g_f) - 3'(fend);
        if (m_rd_valid) begin fb <= !fb; if (fb) begin fr <= fr + 1'b1; fp[fl] <= 1'b0; end end
        if (g_out) begin wbusy <= 1'b1; wl <= ci; wbl <= bitn(ci); end
        m_wdata <= oq; wn <= m_wr_next && !g_out; wk <= !g_out && (wke ^ wcopy);
        if (wfin) begin wbusy <= 1'b0; wbl <= '0; dt[wl] <= 1'b0; end
        // forget
        if (sync) begin strm <= '0; pf <= '0; for (int i = 0; i < N; i = i + 1) if (v[i] && !dt[i] && !fp[i] && !(g_f && gl == LN'(i))) v[i] <= 1'b0; end
        if (reset) begin d_v <= 1'b0; v <= '0; dt <= '0; fp <= '0; pf <= '0; m_req <= 1'b0; wbusy <= 1'b0; wbl <= '0; fw <= '0; fr <= '0; fc <= '0; fb <= 1'b0; strm <= '0; ks <= '0; mrs <= '0; vr <= '0; used <= '0; uc <= '0; pchk <= 1'b0; xs <= 1'b0; vok <= 1'b0; cok <= 1'b0; quiet <= '0; mru <= '0; rot <= '0; for (int i = 0; i < STR; i = i + 1) nx[i] <= '0; end
    end
    // ---- the second level
    generate if (L2 != 0) begin : l2
        localparam GW = TW - L2;                              // a tag: GW bits, and "there"
        wire [2*GW+1:0] q1, q2; wire [L2-1:0] di = d_l[L2-1:0];
        // the CPU's side: looked for with the bus' address; as long as the CPU waits, again with the one that waits
        reg st, src; wire nst = d_v && !serve;                 // st: it waited in the cycle before; src: q1 is d_l's
        always @(posedge clk) begin st <= nst && !reset; src <= st == nst && !reset; end
        // the commands: p0 is looked for, p1 changes the tags. iw: after a reset all are emptied
        reg p0, p1, p0w, p1w, p0o, p1o; reg [TW-1:0] p0a, p1a; reg [L2:0] iw; wire up_ = iw[L2]; reg [1:0] bw; reg [L2-1:0] bi; reg [GW:0] bt; reg rnd;
        wire [L2-1:0] pi = p1a[L2-1:0]; wire [1:0] m, th; wire [GW:0] w [1:0];
        // (the place of p1's line against the last command's (bsm) and against the line that goes to the CPU (hsm): compared a cycle ahead; timing)
        reg bsm, hsx, hsd, xgq; wire hsm = xgq ? hsd : hsx;
        for (genvar k = 0; k < 2; k = k + 1) begin : wy
            assign w[k] = bw[k] && bsm ? bt : q2[(GW+1)*k +: GW+1];              // (the command before changed it in the cycle in which it was read)
            assign th[k] = w[k][GW], m[k] = th[k] && w[k][GW-1:0] == p1a[TW-1:L2];
        end
        reg xw; reg [15:0] xwq /* synthesis syn_preserve = 1 */; reg [L2-1:0] xi;
        wire hold = xs && hsm;                                 // (not the place from which a line goes to the CPU)
        wire way = |m ? m[1] : hold ? !xw : !th[0] ? 1'b0 : !th[1] ? 1'b1 : rnd;
        wire [1:0] tw = !up_ ? 2'b11 : !p1 ? 2'b00 : p1o ? {way, !way} : p1w ? m : 2'b00; wire [L2-1:0] ti = up_ ? pi : iw[L2-1:0]; wire [GW:0] td = {up_ && p1o, p1a[TW-1:L2]};
        for (genvar k = 0; k < 2; k = k + 1) begin : wt            // a way's tags, for the CPU's side and again for the memory's commands
            (* ram_style = "block" *) reg [GW:0] t1 [0:(1<<L2)-1]; (* ram_style = "block" *) reg [GW:0] t2 [0:(1<<L2)-1]; reg [GW:0] a1, a2;
            always @(posedge clk) begin if (tw[k]) t1[ti] <= td; a1 <= t1[st ? di : haddr[5 +: L2]]; end
            always @(posedge clk) begin if (tw[k]) t2[ti] <= td; a2 <= t2[p0a[L2-1:0]]; end
            assign q1[(GW+1)*k +: GW+1] = a1, q2[(GW+1)*k +: GW+1] = a2;
        end
        always @(posedge clk) begin
            p0 <= sn_v && (sn_w || sn_own) && !reset; p0w <= sn_w; p0o <= sn_own; p0a <= sn_a; p1 <= p0 && !reset; p1w <= p0w; p1o <= p0o; p1a <= p0a;
            bsm <= ti == p0a[L2-1:0]; hsx <= xi == p0a[L2-1:0]; hsd <= di == p0a[L2-1:0]; xgq <= xgo;
            bw <= tw; bi <= ti; bt <= td; rnd <= rnd ^ (p1 && p1o); if (reset) begin iw <= '0; rnd <= 1'b0; end else if (!up_) iw <= iw + 1'b1;
        end
        assign p1same = p1 && pi == di;
        // (put asks this only while a miss waits, so d_l was there a cycle ago too: compared then; timing)
        reg p1r; always @(posedge clk) p1r <= p0 && !reset && p0a[L2-1:0] == di; assign p1sq = p1r;
`ifdef SB_SIM
        always @(posedge clk) if (!reset && mq && p1sq != p1same) begin $display("FAIL second level: p1sq"); $finish; end
`endif
        wire [1:0] h; for (genvar k = 0; k < 2; k = k + 1) begin : hh assign h[k] = q1[(GW+1)*k + GW] && q1[(GW+1)*k +: GW] == d_l[TW-1:L2]; end
        // (not while another port's write to such a place has yet to be looked at here: its owner may know already that it is done)
        wire late = (sn_v && sn_w && sn_a[L2-1:0] == di) || (p0 && p0w && p0a[L2-1:0] == di);
        assign lok = !up_ || (src && !p1same && !late && !(|bw && bi == di)), lhit = up_ && |h; reg lw; always @(posedge clk) lw <= h[1];
        // whose words come: the reads under way, in their order; dead: its place is another line's by now
        reg [L2:0] sl [3:0]; reg [3:0] dead; reg [1:0] si, so; reg cv, cd; reg [L2:0] cs;           // cv: the line that went out is to go in, at cs
        assign wcopy = cv && !m_rd_valid, wfin = wcopy && wke;
        wire [3:0] slp; for (genvar i = 0; i < 4; i = i + 1) begin : sp assign slp[i] = sl[i][L2-1:0] == pi; end wire csp = cs[L2-1:0] == pi;      // (the place apart from the way, which comes late: timing)
`ifdef SB_SIM
        always @(posedge clk) if (!reset && p1 && (bsm != (bi == pi) || (xs && hsm != (xi == pi)))) begin $display("FAIL second level: compared ahead"); $finish; end
`endif
        reg dv; reg [1:0] dh; reg [L2:0] da; reg [127:0] dd;                                         // a beat to write: its half, its place
        always @(posedge clk) begin
            if (p1 && p1o && !p1w) begin sl[si] <= {way, pi}; si <= si + 1'b1; end
            for (int i = 0; i < 4; i = i + 1) if (p1 && p1o && !p1w && si == 2'(i)) dead[i] <= !up_; else if (p1 && p1o && slp[i] && sl[i][L2] == way) dead[i] <= 1'b1;
            if (p1 && p1o && p1w) begin cv <= 1'b1; cs <= {way, pi}; cd <= !up_; end
            else begin if (wfin) cv <= 1'b0; if (p1 && p1o && csp && cs[L2] == way) cd <= 1'b1; end
            if (m_rd_valid && fb) so <= so + 1'b1;
            dv <= (m_rd_valid ? !dead[so] : wcopy && !cd) && !reset; dh <= (m_rd_valid ? fb : wke) ? 2'b10 : 2'b01; da <= m_rd_valid ? sl[so] : cs; dd <= m_rd_valid ? m_rdata : oq;
            if (xgo) begin xw <= lw; xwq <= {16{lw}}; xi <= di; end
            if (reset) begin si <= '0; so <= '0; cv <= 1'b0; end
        end
        // the words: a way, a half of the line: a RAM of 128 bits
        wire [127:0] o [3:0]; wire [L2-1:0] ra = xs ? xi : di;
        for (genvar k = 0; k < 4; k = k + 1) begin : ram
            (* ram_style = "block" *) reg [127:0] r [0:(1<<L2)-1]; reg [127:0] q;
            always @(posedge clk) begin if (dv && da[L2] == 1'(k / 2) && dh[k % 2]) r[da[L2-1:0]] <= dd; q <= r[ra]; end
            assign o[k] = q;
        end
        for (genvar k = 0; k < 32; k = k + 1) begin : xm assign xq[4*k +: 4] = xwq[k/2] ? (xbq[k] ? o[3][4*k +: 4] : o[2][4*k +: 4]) : (xbq[k] ? o[1][4*k +: 4] : o[0][4*k +: 4]); end      // (the way once a byte, the beat once every 4 bits: a net with 32 loads went round, timing)
`ifdef SB_SIM
        integer nh = 0, nm = 0, nk = 0, nd = 0; always @(posedge clk) if (!reset) begin nh <= nh + 32'(xgo); nm <= nm + 32'(put && !d_w && !lh); nk <= nk + 32'(p1 && !p1o && |m); nd <= nd + 32'(p1 && p1o && dead != 4'd0); end
        final $display("second level: %0d lines from it, %0d from the memory, %0d forgotten after another port's write", nh, nm, nk);
        reg [1:0] so_n; always @(posedge clk) if (!reset && m_rd_valid && !fb && so == si && fc != 3'd4) begin $display("FAIL second level: words come before their place is known"); $finish; end
`endif
    end else begin : nl2 assign xq = 128'd0, lok = 1'b1, lhit = 1'b0, p1same = 1'b0, p1sq = 1'b0, wcopy = 1'b0, wfin = m_wdone; end endgenerate
endmodule
`default_nettype wire
