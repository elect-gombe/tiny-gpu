// The AE350's data bus (DDR AHB, 64 bits) on a port of ddr_ports.sv, the whole 1 GB of the DDR3: for an operating system, with the CPU's caches on (ae350_mem.sv: 8 MB, one line).
// > N lines of 32 bytes, each with a mark for every byte that is here. A read of a byte that is not here fetches the line; what the CPU has written stays. A write needs no fetch:
//   a line that the CPU writes as a whole (its cache writes one back) goes out without having been read.
// > Whole lines go out by themselves while the CPU goes on. Lines written in part are completed first (a fetch), when their place is needed, after IDLE quiet cycles, or for sync.
// > Up to 4 fetches are under way. After two misses in a row the lines behind are fetched ahead (up to AHEAD of them that nobody has read yet).
// > sync: the CPU waits (its accesses, not the APB) until sync ends; everything is written back and forgotten, then clean: before a command goes to the GPU, and before its status is read (ae350_apb.sv).
// The port: a request is one line; reads 4 words a beat, in the order of the requests; writes too, in the cycle after m_wr_next; m_wdone: a later read finds what was written.
`default_nettype none
module ae350_ddr #(parameter AW = 28, LN = 3, AHEAD = 3, IDLE = 64) (           // 2^AW words of memory, 2^LN lines
    input  wire        clk, reset,
    input  wire [31:0] haddr, input wire [1:0] htrans, input wire hwrite, input wire [2:0] hsize, input wire [63:0] hwdata,
    output wire [63:0] hrdata, output wire hready,
    input  wire        sync, output wire clean,
    output reg         m_req, output reg m_we, output wire [AW-1:0] m_addr,
    input  wire        m_ack, m_wr_next, m_wdone, output reg [127:0] m_wdata,
    input  wire        m_rd_valid, input wire [127:0] m_rdata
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
    wire [TW-1:0] d_l = d_a[AW+1:5]; wire [1:0] d_b = d_a[4:3];
    wire [N-1:0] hv, full; reg [7:0] have; wire hit = |hv; wire [LN-1:0] hl = num(hv);
    for (genvar i = 0; i < N; i = i + 1) begin : cmp assign hv[i] = v[i] && tag[i] == d_l; assign full[i] = &mk[i]; end
    always @(*) begin have = '0; for (int i = 0; i < N; i = i + 1) if (hv[i]) have = have | mk[i][8*d_b +: 8]; end
    wire rdok = hit && (strb & ~have) == 8'd0;
    reg wbusy; reg [LN-1:0] wl; reg wk;                       // a line goes out
    reg [N-1:0] wbl;                                           // {wbusy, wl}, a bit a line
    wire [N-1:0] wh = (d_v && d_w && !sync && !m_rd_valid) ? hv & ~wbl : '0;      // the line that takes the CPU's word: not one that goes out (one way in for the CPU's words and the memory's)
    wire serve = d_v && !sync && (d_w ? |(hv & ~wbl) && !m_rd_valid : rdok), sw = |wh, sr = serve && !d_w;
    assign hready = !d_v || serve;
    // ---- the bytes: two banks of 64 bits (even and odd double words), read by the CPU and by the way out
    reg [LN-1:0] ff [0:3]; reg [1:0] fw, fr; reg [2:0] fc; reg fb;      // whose fetches are under way, in order; the beat that comes
    wire [LN-1:0] fl = ff[fr];
    wire [LN:0] ia = m_rd_valid ? {fl, fb} : {hl, d_b[1]}, oa = {wl, wk};
    wire [15:0] fwe = {16{m_rd_valid}} & ~mk[fl][16*fb +: 16];        // (what the CPU wrote is newer)
    wire [127:0] cq, oq;
    for (genvar b = 0; b < 16; b = b + 1) begin : by
        (* ram_style = "distributed" *) reg [7:0] ra [0:2*N-1]; (* ram_style = "distributed" *) reg [7:0] rb [0:2*N-1];
        wire we = fwe[b] || (sw && d_b[0] == 1'(b / 8) && strb[b % 8]); wire [7:0] wd = m_rd_valid ? m_rdata[8*b +: 8] : hwdata[8*(b % 8) +: 8];
        always @(posedge clk) if (we) begin ra[ia] <= wd; rb[ia] <= wd; end
        assign cq[8*b +: 8] = ra[{hl, d_b[1]}], oq[8*b +: 8] = rb[oa];
    end
    assign hrdata = d_b[0] ? cq[127:64] : cq[63:0];
    // ---- a place for a new line; a line to clean (both looked for in the cycle before, and looked at again)
    reg [LN-1:0] mru; reg [LN-1:0] rot;                       // the line of the last access; where the search starts
    reg vok; reg [LN-1:0] vi; reg cok, cfull; reg [LN-1:0] ci;
    reg [$clog2(IDLE):0] quiet; wire idle = quiet[$clog2(IDLE)];
    wire [N-1:0] empty = ~v, usable = v & ~dt & ~fp & ~pf & ~wbl & ~bitn(mru), after = ~((N'(1) << rot) - 1'b1);
    wire [N-1:0] place = |empty ? low(empty) : |(usable & after) ? low(usable & after) : low(usable);
    wire squeeze = !(|empty) && !(|usable);
    wire [N-1:0] out1 = dt & ~fp & ~wbl & full & (~bitn(mru) | {N{sync || idle}}), out2 = dt & ~fp & ~wbl & ~full & ((~bitn(mru) & {N{squeeze}}) | {N{sync || idle}});
    wire [N-1:0] outw = |out1 ? low(out1) : low(out2);
    // ---- fetched ahead
    reg strm, pchk, phere; reg [TW-1:0] pa, last, ll; reg lu;              // pa: the next one; it was looked for, and is here
    wire [N-1:0] ph; for (genvar i = 0; i < N; i = i + 1) begin : pc assign ph[i] = v[i] && tag[i] == pa; end
    reg [LN:0] np; always @(*) begin np = '0; for (int i = 0; i < N; i = i + 1) np = np + (LN+1)'(pf[i]); end
    wire miss = d_v && !hit, place_ok = vok && !(v[vi] && (dt[vi] || fp[vi] || pf[vi]));
    reg mq; wire put = mq && place_ok && !sync;                // (mq: a miss of the cycle before, for speed; nothing took its place since)
    wire seq = d_l == last + 1'b1 || (strm && d_l == pa);
    // ---- requests, one at a time
    reg [TW-1:0] ma; assign m_addr = {ma, 3'd0};
    wire go = !m_req && !reset, room = fc < 3'd4;
    reg rr; reg [LN-1:0] rl;                                  // the CPU waits for the rest of line rl (seen in the cycle before, for speed)
    wire g_read = go && room && !sync && ((put && !d_w) || (rr && !fp[rl]));                                               // what the CPU waits for
    wire g_out = go && !g_read && cok && dt[ci] && !wbusy && !fp[ci] && cfull;                                         // a line goes out
    wire g_fix = go && !g_read && cok && dt[ci] && !(wbusy && wl == ci) && !fp[ci] && !cfull && room && !full[ci];    // the rest of one
    wire g_ahead = go && !g_read && !g_out && !g_fix && room && strm && pchk && !phere && !mq && !(d_v && hv[vi]) && !sync && place_ok && np < (LN+1)'(AHEAD);
    wire g_f = g_read || g_fix || g_ahead; wire [LN-1:0] gl = g_read ? (put ? vi : rl) : g_fix ? ci : vi;
    wire fend = m_rd_valid && fb;
    assign clean = v == '0 && fc == 3'd0 && !m_req && !wbusy;
    // the marks and tags, each line for itself
    for (genvar i = 0; i < N; i = i + 1) begin : ln
        wire nw = (put || g_ahead) && vi == LN'(i), fi = m_rd_valid && fl == LN'(i), wi = wh[i];
        always @(posedge clk) begin
            if (nw) begin tag[i] <= put ? d_l : pa; mk[i] <= '0; end
            else for (int b = 0; b < 32; b = b + 1) if ((fi && fb == 1'(b / 16)) || (wi && d_b == 2'(b / 8) && strb[b % 8])) mk[i][b] <= 1'b1;
        end
    end
    always @(posedge clk) begin
        rr <= d_v && !d_w && hit && !rdok && !g_read && !sync && !reset; rl <= hl;
        mq <= miss && !put && !g_ahead && !sync && !reset;
        if (hready) begin d_v <= htrans[1]; d_w <= hwrite; d_a <= haddr[AW+1:0]; strb <= 8'((hsize == 3'd0 ? 8'h01 : hsize == 3'd1 ? 8'h03 : hsize == 3'd2 ? 8'h0f : 8'hff) << haddr[2:0]); end
        if (htrans[1] || d_v || sync) quiet <= '0; else if (!idle) quiet <= quiet + 1'b1;
        // the CPU's access
        if (serve) mru <= hl;
        dt <= dt | wh;
        if (sr && pf[hl]) pf[hl] <= 1'b0;
        lu <= sr && pf[hl] && !reset; ll <= d_l; if (lu) last <= ll;
        // a new line for it
        vok <= |(place) && !put && !g_ahead; vi <= num(place); rot <= vi + 1'b1;
        cok <= |outw; ci <= num(outw); cfull <= |out1;
        if (put) begin
            v[vi] <= 1'b1; pf[vi] <= 1'b0;
            if (!d_w) begin last <= d_l; strm <= seq; if (!seq) pf <= '0; end
        end
        // ahead
        pchk <= strm && !put && !g_ahead; phere <= |ph;
        if (put && !d_w && seq) pa <= d_l + 1'b1;
        else if (g_ahead || (pchk && phere && !put)) begin pa <= pa + 1'b1; pchk <= 1'b0; end
        if (g_ahead) begin v[vi] <= 1'b1; pf[vi] <= 1'b1; end
        // requests
        if (m_ack) m_req <= 1'b0;
        if (g_f || g_out) begin m_req <= 1'b1; m_we <= g_out; ma <= g_read ? d_l : g_ahead ? pa : tag[ci]; end
        if (g_f) begin ff[fw] <= gl; fw <= fw + 1'b1; fp[gl] <= 1'b1; end
        fc <= fc + 3'(g_f) - 3'(fend);
        if (m_rd_valid) begin fb <= !fb; if (fb) begin fr <= fr + 1'b1; fp[fl] <= 1'b0; end end
        if (g_out) begin wbusy <= 1'b1; wl <= ci; wbl <= bitn(ci); wk <= 1'b0; end
        if (m_wr_next) begin m_wdata <= oq; wk <= !wk; end
        if (m_wdone) begin wbusy <= 1'b0; wbl <= '0; dt[wl] <= 1'b0; end
        // forget
        if (sync) begin strm <= 1'b0; pf <= '0; for (int i = 0; i < N; i = i + 1) if (v[i] && !dt[i] && !fp[i] && !(g_f && gl == LN'(i))) v[i] <= 1'b0; end
        if (reset) begin d_v <= 1'b0; v <= '0; dt <= '0; fp <= '0; pf <= '0; m_req <= 1'b0; wbusy <= 1'b0; wbl <= '0; fw <= '0; fr <= '0; fc <= '0; fb <= 1'b0; strm <= 1'b0; pchk <= 1'b0; vok <= 1'b0; cok <= 1'b0; quiet <= '0; mru <= '0; rot <= '0; last <= '0; end
    end
endmodule
`default_nettype wire
