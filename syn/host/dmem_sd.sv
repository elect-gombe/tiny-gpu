`default_nettype none
// COMPUTE DATA MEMORY IN SDRAM for band_host_system: the gpu's CH data channels (16-bit
// words, 16-bit addresses, valid held until a one-cycle ready) served one request at a time
// through a 64-line direct-mapped, write-back, write-allocate cache in one BSRAM.
// > Data word A (16 bits) lives in SDRAM word base + A / 2, low half for even A, so the host
//   reads and writes it with MEMRD / MEMWR (8 SDRAM words = 16 data words per burst).
// > A line is one 8-word SDRAM burst (data words A[15:4]); index A[9:4], tag A[15:10].
// > Stores only write the cache (dirty line); a dirty line goes back to SDRAM when it is
//   replaced, and flush (pulse it when the gpu is done) writes back every dirty line and clears
//   the cache, busy until then: report done to the host only when busy is low. inv drops what an
//   aborted kernel left (the host may have changed the data): pulse it when a kernel starts.
// > Latency: read / store hit 4 cycles from valid to ready, miss + one SDRAM burst (+ one more
//   if the old line is dirty). Ready goes straight back to idle (the next pick skips the
//   channel being answered, whose valid drops a cycle later): 3 cycles a store hit, 4 a load hit.
//   Two regions of 32K words: A[15] = 0 -> SDRAM word base + A[14:0] / 2, A[15] = 1 -> base1 + ...
//   (both multiples of 8, set by the host between kernels): e.g. vertex chunks in region 0, the
//   host moving base per launch, and the matrices in region 1.
// > Addresses are 18 bits: A[17:16] (the LDR / STR region field) = 0 is the split above; 1, 2, 3
//   are full 64K-word windows at base1, base2, base3 (A[15:0] / 2). Don't use region 0's
//   upper half and region 1 in the same kernel (the same SDRAM word in two cache lines).
// > Region 3's upper half (A[17:15] = 7) is for arrays a kernel writes in full: a store that misses takes the line
//   without reading it from SDRAM. Every word of such a line must be written before it is replaced or flushed (no
//   other address the kernel uses may have the same A[9:4]).
// > SM = 1: region 2 is a shared memory (4K words, no cache, no misses) of 128 slots of 32 words
//   for a stream of records (the setup kernel): a DMA fills slot j % 128 with the 16 words of
//   SDRAM base1 + 8 + 8 j (triangle-list entry j: words 0..15), the kernel reads them, writes its
//   record into the same slot and finally data word 25 = any odd number; the DMA then writes the slot's 32 words to
//   SDRAM base2 + 16 j, in order of j, and clears word 25. A load from a slot the DMA has not
//   filled yet waits (PAIRS: of either slot of its pair). Kernels address slot j as (j % 256) * 32 (A[12] = j's bit 7, not stored):
//   a load of j >= out_p + 128 (the slot still holds j - 128) then waits too. j counts from 0 at inv; the DMA fills at most 128 slots ahead of the oldest
//   record not written out, so the kernel must work on triangles about in order (within 128).
//   busy stays high while a finished record waits to be written out. Word 25 = 2 instead
//   releases the slot without writing it out (the vertex kernel: it only reads its slot).
//   Up to 8191 slots a kernel (j: 13 bits).
// > VM = 1: region 0's upper half (A[17:15] = 1) is the vertex memory instead: 1024 vertices of 4 words (x, y,
//   depth, one free), vertex v at 0x8000 + 4 v, v modulo 1024 (A[11:0] counts): a ring. It is the texture cache's
//   data memory, idle while kernels run (vm_*), so it costs no BSRAM. No misses, never cleared: it stays from
//   kernel to kernel, and the setup kernel reads what the vertex kernel wrote without SDRAM. The host launches
//   the two in turn and never lets the vertex kernel pass a vertex that is still needed by 1024.
// > A read also answers every other channel waiting for the same address (all lanes loading
//   one matrix element or header word cost one access).
module dmem_sd #(
`ifndef TG_BIG
    parameter AB = 18,          // address bits; 23: with the top bit set the rest is the 16-bit word's place in the whole 8 MB, else bits 17:0 as below
`endif
    parameter IX = 6,           // log2 of the cache's lines (32 bytes each); a sweep takes as many cycles
    parameter CH = 4,
    parameter FAST = 1,
    parameter SM = 1,
`ifndef TG_BIG
    parameter TAGM = 0,                     // 1: the tags in a block RAM, read with the address being picked
`endif
    parameter PAR = 2,                      // lanes answered at once: the vertex memory (1), the shared memory's two banks too (2); 0: one
    parameter VM = 1,                       // 1: the vertex memory (vm_*)
    parameter PAIRS = 0,                    // 1: a thread uses two slots (2 p, 2 p + 1) for one record of 24 SDRAM words, 32 apart; it finishes the second first
`ifndef TG_BIG
    parameter SREC = 0,                     // LIT: 1: a record says how much of it is written out (band_ctl.sv)
`endif
    parameter LIT = 0,                      // PAIRS: 1: all 32 words of a record are written out
    parameter ERD = 1                       // the memories are read with the address being picked, so a load
                                            // answers in S_LOOK (no S_RD) when that read is good
) (
    input wire clk,
    input wire reset,
    input wire inv,
    input wire flush,
    input wire [12:0] n_ent,                // entries of the list (0: unknown)
`ifndef TG_BIG
    input wire rec4,
    input wire hin,                         // SREC = 2: a pair's input has 8 words, not 16: only the first of its two slots is filled
`endif
    output wire busy,
    input wire [20:0] base,                 // region 0 (A[15] = 0)
    input wire [20:0] base1,                // region 0 upper half (A[15] = 1) and region 1
    input wire [20:0] base2,                // region 2
    input wire [20:0] base3,                // region 3
    input wire [CH-1:0] rv,
`ifdef TG_BIG
    input wire [17:0] ra [CH-1:0],
    input wire [17:0] raq [CH-1:0],         // the same from a register (not yet in a request's first cycle, when this unit is idle)
`else
    input wire [AB-1:0] ra [CH-1:0],
    input wire [AB-1:0] raq [CH-1:0],         // the same from a register (not yet in a request's first cycle, when this unit is idle)
`endif
    output wire [CH-1:0] rr,               // in S_RD itself (with rd, rd_hi)
    output wire [15:0] rd [CH-1:0],
    output wire [15:0] rd_hi [CH-1:0],      // the odd word of an even address (both halves read anyway)
    input wire [CH-1:0] wv,
`ifdef TG_BIG
    input wire [17:0] wa [CH-1:0],
`else
    input wire [AB-1:0] wa [CH-1:0],
`endif
    input wire [15:0] wd [CH-1:0],
    input wire [CH-1:0] ww,                 // wide store: wd at A (even), wd_hi at A + 1, one access
    input wire [15:0] wd_hi [CH-1:0],
    output wire [CH-1:0] wr,               // in the store's S_LOOK cycle itself
    // sd_arb client (nb = 1)
    output reg m_req,
    output reg m_we,
    output wire [20:0] m_addr,
    input wire m_ack,
    input wire m_wr_next,
    output wire [31:0] m_wdata,
`ifndef TG_BIG
    output reg m_wskip,                     // beside m_wdata: the line does not have this word, SDRAM keeps its own
`endif
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire m_done,
    // SM: the DMA's sd_arb client (read data on the shared m_rdata)
    output reg n_req,
    output reg n_we,
    output reg [20:0] n_addr,
    output reg [5:0] n_nb,
    input wire n_ack,
    input wire n_wr_next,
    output wire [31:0] n_wdata,
    input wire n_rd_valid,
    input wire n_done,
    output wire [2:0] sm_out,               // SM: the oldest slot in use (mod 256) / 32
    // VM: the vertex memory, 4096 x 16, read data a cycle after the address
    output wire vm_we, output wire [11:0] vm_a, output wire [15:0] vm_d, input wire [15:0] vm_q,
    output wire vm_we2, output wire [11:0] vm_a2, output wire [15:0] vm_d2, input wire [15:0] vm_q2      // its second port
);
    localparam CB = (CH > 1) ? $clog2(CH) : 1;
    localparam BK = PAIRS ? 6 : 5;     // the shared memory's bank is this address bit: the lanes' slots are in a row, or every other one
    localparam S_IDLE = 3'd0, S_LOOK = 3'd1, S_RD = 3'd2, S_FILL = 3'd3, S_WB = 3'd4, S_ACK = 3'd5, S_FL = 3'd6;
    reg [2:0] st;
    reg [CB-1:0] cur;
    reg op_w;
`ifdef TG_BIG
    reg [17:0] A, A_save;
`else
    localparam TW = (AB > 18) ? 13 : 8;             // tag: bits 22:10 or 17:10
    reg [AB-1:0] A, A_save;
    wire far = (AB > 18) && A[AB-1];
    // (bits 21:18 say nothing in a region's address)
    function automatic [TW-1:0] tg(input [AB-1:0] a); reg [22:0] x; begin x = 23'(a); tg = (AB > 18) ? TW'({x[22], x[22] ? x[21:18] : 4'd0, x[17:10]}) : TW'(x[17:10]); end endfunction
`endif
    reg [15:0] D, Dh; reg op_ww;
    reg evict;                         // S_WB writes back the old line of a miss (then fill A_save)
    reg drop1;                         // the line was just written back: clear it
    reg drop, used;                    // the sweep only clears (no write-back); a line was filled since the last sweep
    reg [2:0] k;
    wire [15:0] rdat, rdat_hi, rdat2, rdat2_hi;
    // PAR: a second request goes along with the first one (cur, A, D ..): the next channel that asks. It is answered with it if both
    // are in the vertex memory, or in the shared memory's two banks; else it is chosen again later.
`ifdef TG_BIG
    reg v2; reg [CB-1:0] cur2; reg [17:0] A2; reg [15:0] D2, D2h; reg op_ww2;
    wire ok2, pa_ready2;
    reg [CH-1:0] same_a, ans, ans2;
    wire [17:0] nA2;

    wire [IX-1:0] idx = A[4 +: IX];
    (* ram_style = "distributed" *) reg [9:0] tag [0:(1<<IX)-1];      // {dirty, valid, A[17:10]}
    wire [9:0] te = tag[idx];
    wire vm_sel = VM && A[17:15] == 3'd1;    // the vertex memory (below): always a hit
    wire nofill = op_w && (A[17:15] == 3'd7) && !(te[8] && te[9]);     // a store that takes the line without reading it
    wire hit = vm_sel || nofill || (te[8] && (te[7:0] == A[17:10]));
    wire sm_sel = SM && A[17:16] == 2'd2;      // region 2: the shared memory (below)
    reg qv;                                     // q / sq / vm_q hold A's word already (below)
    wire go_new, early, fast_go, pick_w;        // ERD (below)
    wire [17:0] nA;
`else
    reg v2; reg [CB-1:0] cur2; reg [AB-1:0] A2; reg [15:0] D2, D2h; reg op_ww2;
    wire ok2, pa_ready2;
    reg [CH-1:0] same_a, ans, ans2;
    wire [AB-1:0] nA2;

    wire [IX-1:0] idx = A[4 +: IX];
    reg fl_v;                                   // S_FL: te is idx's (TAGM: not in the first cycle)
    wire [TW+1:0] te;                           // the line's tag: {dirty, valid, A's bits from 10 on}
    wire vm_sel = VM && !far && A[17:15] == 3'd1;    // the vertex memory (below): always a hit
    wire nofill = op_w && !far && (A[17:15] == 3'd7) && !(te[TW] && te[TW+1]);     // a store that takes the line without reading it
    // TAGM: the words the line has (tm); a whole-word store takes a line that need not be written back first (evd: it was, just now)
    wire [7:0] tm; reg evd;
    wire te_eq; eq_l #(.N(TW)) u_te (.a(te[TW-1:0]), .b(tg(A)), .y(te_eq));
    wire same = te[TW] && te_eq;
    wire alloc = (TAGM != 0) && op_w && op_ww && !same && (evd || !(te[TW] && te[TW+1]));
    wire hit = vm_sel || nofill || alloc || (same && (tm[A[3:1]] || (op_w && op_ww)));
    wire [7:0] tm_w = nofill ? 8'hff : (same ? tm : 8'd0) | (8'd1 << A[3:1]);        // after this store
    wire sm_sel = SM && !far && A[17:16] == 2'd2;      // region 2: the shared memory (below)
    reg qv;                                     // q / sq / vm_q hold A's word already (below)
    wire go_new, early, fast_go, pick_w;        // ERD (below)
    wire [AB-1:0] nA;
`endif
    wire [CB-1:0] pc_w, pc2_w;
    reg fbusy;                                  // flush in progress

    // line data: {line index, word}
    wire [31:0] q;
    // ERD: the request taken this cycle (S_IDLE pick or FAST's next one); nA = the address S_LOOK will have
    assign go_new = (st == S_IDLE && !fbusy && pick_w) || fast_go;
    // (the choice does not wait for the tag or for a request to be there: a shared-memory read that is not answered in its
    // first S_LOOK, when qv is high, is looked up again with qv low, and A's word is read then; the cache's S_LOOK reads A's)
    wire nsel = (st == S_IDLE) || (st == S_RD) || (st == S_ACK) || (st == S_LOOK && qv && !op_w && (sm_sel || vm_sel));
    assign nA = (ERD && nsel) ? (rv[pc_w] ? ra[pc_w] : wa[pc_w]) : A;
    assign nA2 = (ERD && nsel) ? (rv[pc2_w] ? ra[pc2_w] : wa[pc2_w]) : A2;
    wire [IX+2:0] raddr = (st == S_WB) ? {idx, k} : {nA[4 +: IX], nA[3:1]};
`ifdef TG_BIG
    wire fill_we = (st == S_FILL) && m_rd_valid;
`else
    wire fill_we = (st == S_FILL) && m_rd_valid && !(same && tm[k]);         // (words the line has already stay)
`endif
    wire hw_we = (st == S_LOOK) && hit && op_w && !sm_sel && !vm_sel;
    // one tag write port, always line idx: a fill, a store hit, the sweep (S_FL, after its write-back too)
    wire t_fill = (st == S_FILL) && m_done;
`ifdef TG_BIG
    wire t_clr = (st == S_FL) && !(te[9] && te[8] && !drop && !drop1);
    always @(posedge clk) if (t_fill || hw_we || t_clr) tag[idx] <= {hw_we, !t_clr, A[17:10]};
`else
    wire t_clr = (st == S_FL) && fl_v && !(te[TW+1] && te[TW] && !drop && !drop1);
    generate if (TAGM) begin : tgm
        (* ram_style = "block", no_rw_check *) reg [TW+9:0] tag [0:(1<<IX)-1];
        reg [TW+9:0] tq; reg tf, tfd;           // tfd: and is dirty still; tf: the line was filled in the last cycle (its tag was written while it was read)
        // the address A will have in the next cycle: of the request that is picked (a store to the cache goes on in S_ACK), of the next line of the sweep
        wire tsel = (st == S_IDLE && !fbusy) || (st == S_RD) || (st == S_ACK) || (st == S_LOOK && (sm_sel || vm_sel));
        wire [AB-1:0] pA = rv[pc_w] ? ra[pc_w] : wa[pc_w];
        wire [IX-1:0] ta = tsel ? pA[4 +: IX] : (st == S_FL && t_clr) ? idx + 1'b1 : idx;
        always @(posedge clk) begin
            if (t_fill || hw_we || t_clr) tag[idx] <= {hw_we ? tm_w : 8'hff, hw_we || (t_fill && same && te[TW+1]), !t_clr, tg(A)};
            tfd <= same && te[TW+1];
            tq <= tag[ta];
            tf <= t_fill; fl_v <= (st == S_FL) || (st == S_WB);
        end
        assign tm = tq[TW+2 +: 8] | {8{tf}};
        assign te = {tf ? tfd : tq[TW+1], tq[TW] || tf, tf ? tg(A) : tq[TW-1:0]};
    end else begin : tgl
        (* ram_style = "distributed" *) reg [TW+1:0] tag [0:(1<<IX)-1];
        always @(posedge clk) if (t_fill || hw_we || t_clr) tag[idx] <= {hw_we, !t_clr, tg(A)};
        assign te = tag[idx]; assign tm = 8'hff;
        always @(*) fl_v = 1'b1;
    end endgenerate
`endif
    ram_be2 #(.W(16), .AB(IX + 3)) m (.clk(clk), .we({fill_we || (hw_we && (A[0] || op_ww)), fill_we || (hw_we && !A[0])}),
        .wa({idx, fill_we ? k : A[3:1]}), .wd(fill_we ? m_rdata : {op_ww ? Dh : D, D}), .ra(raddr), .q(q));

    reg [20:0] rbase;
    always @(*) case (A[17:16])
        2'd0: rbase = A[15] ? base1 : base;
        2'd1: rbase = base1;
        2'd2: rbase = base2;
        default: rbase = base3;
    endcase
`ifdef TG_BIG
    assign m_addr = rbase + {6'd0, (A[17:16] != 2'd0) & A[15], A[14:4], 3'b000};
`else
    assign m_addr = far ? {A[AB-2 : 4], 3'b000} : rbase + {6'd0, (A[17:16] != 2'd0) & A[15], A[14:4], 3'b000};
    always @(posedge clk) m_wskip <= m_wr_next && !tm[k];
`endif
    assign m_wdata = q;                         // wr_next cycle reads word k, taken the next cycle
    genvar g;
    generate for (g = 0; g < CH; g = g + 1) begin : rdo
        assign rd[g] = (ok2 && ans2[g]) ? rdat2 : rdat;
        assign rd_hi[g] = (ok2 && ans2[g]) ? rdat2_hi : rdat_hi;
    end endgenerate

    // FAST = 1: the cycle that answers a request (a store hit in S_LOOK, a read in S_RD that no other channel shares) also picks the next
    // one (no S_IDLE cycle after a store hit); ans = the channel answered now
    // (a store to the shared or the vertex memory is answered in S_LOOK, one to the cache in S_ACK, a cycle later: the
    // answer, and all it starts in the core, does not wait for the tag: timing. Loads: early, and S_RD for the cache)
    wire st_hit_w = ((st == S_LOOK) && (sm_sel || vm_sel) && op_w) || (st == S_ACK);
    always @(*) begin
        for (int c = 0; c < CH; c = c + 1) same_a[c] = rv[c] && raq[c] == A;        // (used in S_LOOK / S_RD only)
        ans = '0;
        ans[cur] = 1'b1;
        ans2 = '0;
        ans2[cur2] = v2;
    end
    assign rr = (st == S_RD || early) ? (same_a | ans | (ok2 ? ans2 : '0)) : '0;
    assign wr = st_hit_w ? (ans | (ok2 ? ans2 : '0)) : '0;
`ifdef TINYGPU_STATS
    always @(posedge clk) if (!reset && (st == S_LOOK || st == S_RD))
        for (int c = 0; c < CH; c = c + 1) if (rv[c] && raq[c] != ra[c]) $display("ERROR dmem_sd: read address not registered, t=%0t", $time);
`endif
    reg pick, pick2, any; reg [CB-1:0] pc, pc2;
    always @(*) begin
        // (the lowest channel first: all channels of one instruction are answered before the next one's come, so none starves)
        // (in S_IDLE the channel answered last comes after the others: alone it is chosen, too)
        pick = FAST && st == S_IDLE && (rv[cur] || wv[cur]); pc = cur; pick2 = 1'b0; pc2 = '0; any = 1'b0;
        for (int c = 0; c < CH; c = c + 1) begin
            // rr / wr high: that channel was answered last cycle and its valid drops this cycle
            // (answered assumes a hit: after a miss the choice is not used; so it does not wait for the tag, timing)
            // (the second channel is left out here even if it was not answered after all: it is chosen a cycle later then)
            if ((rv[c] || wv[c]) && !(st == S_LOOK && op_w ? ans[c] : (st == S_RD || st == S_LOOK) && (same_a[c] || ans[c])) &&
                !(FAST && ans[c]) && !(FAST && st == S_LOOK && ans2[c])) begin
                if (!any) begin any = 1'b1; pick = 1'b1; pc = c[CB-1:0]; end
                else if (!pick2) begin pick2 = 1'b1; pc2 = c[CB-1:0]; end
            end
        end
    end
    wire lone_rd = (st == S_RD || early) && ((same_a & ~ans & ~ans2) == '0);       // no other channel shares this read
    assign fast_go = FAST && (st_hit_w || lone_rd) && pick && !fbusy && !flush;
    assign pick_w = pick; assign pc_w = pc; assign pc2_w = pc2;
    always @(posedge clk) begin
        if (reset) v2 <= 1'b0;
        else if (go_new) begin
            v2 <= (PAR != 0) && pick2; cur2 <= pc2; A2 <= rv[pc2] ? ra[pc2] : wa[pc2]; D2 <= wd[pc2]; D2h <= wd_hi[pc2]; op_ww2 <= !rv[pc2] && ww[pc2];
        end
    end
`ifdef TG_BIG
    assign ok2 = v2 && (st == S_LOOK) && ((vm_sel && A2[17:15] == 3'd1) ||
`else
    // the vertex memory's addresses with bit 14 (AB > 18): 32-bit loads and stores of even addresses; both ports are for the one lane then
    wire vw = (AB > 18) && ((st == S_LOOK && op_w) ? A[14] : nA[14]), vwA = (AB > 18) && A[14];
    assign ok2 = v2 && (st == S_LOOK) && !((AB > 18) && A2[AB-1]) && ((vm_sel && !vwA && A2[17:14] == 4'b0010 && !(op_w && A2[0] == A[0])) ||
`endif
                 (PAR >= 2 && sm_sel && A2[17:16] == 2'd2 && A2[BK] != A[BK] && (op_w || pa_ready2)));


    // ---------------- shared memory (SM = 1: region 2) and its DMA ----------------
    // two 16-bit halves (data word A: half A[0], entry A[11:1]); port a: the gpu, port b: the DMA
    // in two banks by the slot's lowest bit (A[5]; two slots a thread, A[6]): lanes work on slots in a row, so two of them can go at once (PAR = 2)
    reg [10:0] sb_i; reg sb_we_lo, sb_we_hi; reg [31:0] sb_d;
    function automatic [9:0] bka(input [10:0] e);           // an entry's place in its bank: without the bank bit
        bka = (BK == 5) ? {e[10:5], e[3:0]} : {e[10:6], e[4:0]};
    endfunction
    wire [15:0] kq_lo [0:1], kq_hi [0:1], kb_lo [0:1], kb_hi [0:1];
    wire sa_we = (st == S_LOOK) && sm_sel && op_w;
    wire sa_we2 = sa_we && ok2;
    // one address a port (the shared memory's port a, the vertex memory): a store's cycle has A
    wire [11:0] sa_a = (st == S_LOOK && op_w) ? A[11:0] : nA[11:0];
    wire [11:0] sa_a2 = (st == S_LOOK && op_w) ? A2[11:0] : nA2[11:0];
    assign vm_we = (st == S_LOOK) && vm_sel && op_w;
    assign vm_a = sa_a; assign vm_d = D;
`ifdef TG_BIG
    assign vm_we2 = vm_we && ok2; assign vm_a2 = sa_a2; assign vm_d2 = D2;
`else
    assign vm_we2 = vm_we && (ok2 || (vwA && op_ww)); assign vm_a2 = vw ? {sa_a[11:1], 1'b1} : sa_a2; assign vm_d2 = vwA ? Dh : D2;
`endif
    generate for (g = 0; g < 2; g = g + 1) begin : smb
        // the first request's bank gets its address, the other bank the second request's
        wire me = sa_a[BK] == g[0];
        wire [9:0] ka = (me || PAR < 2) ? bka(sa_a[11:1]) : bka(sa_a2[11:1]);
        wire kw = me ? sa_we : (PAR >= 2) && sa_we2;
        wire k0 = me ? A[0] : A2[0], kww = me ? op_ww : op_ww2;
        wire [15:0] kd = me ? D : D2, kdh = me ? (op_ww ? Dh : D) : (op_ww2 ? D2h : D2);
        wire [9:0] kb = bka(sb_i);
        wire kbs = sb_i[BK-1] == g[0];
        sm_bank lo (.clk(clk), .wa(kw && !k0), .a(ka), .da(kd), .qa(kq_lo[g]), .wb(sb_we_lo && kbs), .b(kb), .db(sb_d[15:0]), .qb(kb_lo[g]));
        sm_bank hi (.clk(clk), .wa(kw && (k0 || kww)), .a(ka), .da(kdh), .qa(kq_hi[g]), .wb(sb_we_hi && kbs), .b(kb), .db(sb_d[31:16]), .qb(kb_hi[g]));
    end endgenerate
    reg sb_q; always @(posedge clk) sb_q <= sb_i[BK-1];
    wire [15:0] sb_lo = kb_lo[sb_q], sb_hi = kb_hi[sb_q];
    wire [15:0] sq_lo = kq_lo[A[BK]], sq_hi = kq_hi[A[BK]];
    assign rdat = sm_sel ? (A[0] ? sq_hi : sq_lo) : vm_sel ? vm_q : (A[0] ? q[31:16] : q[15:0]);
`ifdef TG_BIG
    assign rdat_hi = sm_sel ? sq_hi : q[31:16];
`else
    assign rdat_hi = sm_sel ? sq_hi : (vm_sel && AB > 18) ? vm_q2 : q[31:16];
`endif
    assign rdat2 = sm_sel ? (A2[0] ? kq_hi[A2[BK]] : kq_lo[A2[BK]]) : vm_q2;
    assign rdat2_hi = kq_hi[A2[BK]];
    assign n_wdata = {sb_hi, sb_lo};
    // in_p: slots filled (triangle-list entries read), out_p: records written out (both = j)
    reg [12:0] in_p, out_p;
    reg [7:0] mk;                       // finished records not written out yet
    reg run;                            // a kernel runs (inv .. flush): the DMA may fill slots
    wire [12:0] fill_n = in_p - out_p;  // 0..128
    assign sm_out = out_p[7:5];
    // a slot's address carries j's bit 7 in A[12] ((j % 256) * 32): a load of j >= out_p + 128 waits
    // filled = j < in_p. The low 8 bits decide: j - in_p is -128 .. -1 (the 128 slots) or, not filled yet, 0 .. a few
    // (only the threads in flight are ahead of the filling), so its bit 7 is the answer.
    // (PAIRS: until both slots of a pair are filled: a thread stores into its second slot, too, after loads from the first one only,
    // and the filling of the second one may come much later, after records written out)
    localparam [7:0] PR = PAIRS ? 8'd1 : 8'd0;
    wire [7:0] a_rel = (A[12:5] | PR) - in_p[7:0];
    wire sm_ready = a_rel[7];
    // A's slot was filled already in the pick cycle (before S_LOOK's word was read): the pointers of
    // that cycle against A, so the compare is not behind the pick (timing)
    reg [7:0] in_d;
    always @(posedge clk) in_d <= in_p[7:0];
    wire [7:0] pa_rel = (A[12:5] | PR) - in_d;
    wire pa_ready = pa_rel[7];
    wire [7:0] pa_rel2 = (A2[12:5] | PR) - in_d;
    assign pa_ready2 = pa_rel2[7];
`ifdef TINYGPU_STATS
    // a store does not wait for the filling: one that comes first is written over by the list's entry
    wire [7:0] cs_rel = A[12:5] - in_p[7:0], cs_rel2 = A2[12:5] - in_p[7:0];
    always @(posedge clk) if (!reset && run) begin
`ifdef TG_BIG
        if (sa_we && A[4:0] < 5'd16 && !cs_rel[7]) $display("ERROR dmem_sd: a store to slot %0d (mod 256), word %0d, before it is filled (in %0d out %0d), t=%0t", A[12:5], A[4:0], in_p, out_p, $time);
        if (sa_we2 && A2[4:0] < 5'd16 && !cs_rel2[7]) $display("ERROR dmem_sd: a store to slot %0d (mod 256), word %0d, before it is filled (in %0d out %0d), t=%0t", A2[12:5], A2[4:0], in_p, out_p, $time);
`else
        if (sa_we && A[4:0] < 5'd16 && !cs_rel[7] && !rec4) $display("ERROR dmem_sd: a store to slot %0d (mod 256), word %0d, before it is filled (in %0d out %0d), t=%0t", A[12:5], A[4:0], in_p, out_p, $time);
        if (sa_we2 && A2[4:0] < 5'd16 && !cs_rel2[7] && !rec4) $display("ERROR dmem_sd: a store to slot %0d (mod 256), word %0d, before it is filled (in %0d out %0d), t=%0t", A2[12:5], A2[4:0], in_p, out_p, $time);
`endif
    end
    wire [7:0] ck_rel = (A[12:5] | PR) - out_p[7:0];
    always @(posedge clk) if (!reset && st == S_LOOK && sm_sel && !op_w && sm_ready != ({5'd0, ck_rel} < fill_n))
        $display("ERROR dmem_sd: slot ready wrong, j = %0d (mod 256) in %0d out %0d, t=%0t", A[12:5], in_p, out_p, $time);
`endif
`ifdef TINYGPU_STATS
`ifdef TG_BIG
    reg [17:0] nA_d;                    // a read is answered with the word the bank was asked for a cycle before
`else
    reg [AB-1:0] nA_d;                    // a read is answered with the word the bank was asked for a cycle before
`endif
    always @(posedge clk) begin
        nA_d <= nA;
        if (!reset && sm_sel && !op_w && (st == S_RD || early) && nA_d != A) $display("ERROR dmem_sd: shared memory read of %h answered with %h's word, t=%0t", A, nA_d, $time);
    end
`endif
    // qv: S_LOOK's q / sq hold A's word (read in the pick cycle): not after a fill, not when the pick
    // cycle also stored (the cache's read of the same word gives the old value, the SM port reads A)
    always @(posedge clk)
        qv <= ERD && go_new && !(st == S_LOOK && op_w);
    assign early = ERD && (st == S_LOOK) && qv && !op_w && (sm_sel ? pa_ready : vm_sel);
    // The DMA reads 4 list entries a request (SDRAM row bursts) when they are 32-word aligned and there is room, else 1; it writes
    // 2 records a request when both are finished and the first is an even one, else 1.
    localparam D_POLL = 3'd0, D_W = 3'd1, D_CHK = 3'd2, D_OUT = 3'd3, D_CLR = 3'd4, D_IN = 3'd5, D_W2 = 3'd6, D_CHK2 = 3'd7;
    reg [2:0] ds;
    reg [4:0] dk;
`ifdef TG_BIG
    reg two;                            // the write-out has two records
    reg [6:0] in_w; reg in_inc;         // slot being filled; in_p counts it a cycle after its last word was given to port b
    wire [1:0] mk_set = {1'b0, sa_we && A[4:0] == 5'd25} + {1'b0, sa_we2 && sm_sel && A2[4:0] == 5'd25};
    wire [20:0] in_a = base1 + 21'd8 + {5'd0, in_p, 3'd0};
    wire in4 = (in_a[4:3] == 2'd0) && !(&fill_n[6:2]);          // (fill_n < 124)
`else
    reg [1:0] out_s;                    // bursts fewer: the kind of the record (bits 19:18 of its word 12: band_ctl.sv, SREC)
    reg two;                            // the write-out has two records
    reg [6:0] in_w; reg in_inc;         // slot being filled; in_p counts it a cycle after its last word was given to port b
    wire end_a = (A[4:0] == 5'd25) || (op_ww && A[4:0] == 5'd24 && (!rec4 || (!A[5] && A[6] == A[7])));
    wire end_a2 = (A2[4:0] == 5'd25) || (op_ww2 && A2[4:0] == 5'd24 && (!rec4 || (!A2[5] && A2[6] == A2[7])));
    wire [1:0] mk_set = {1'b0, sa_we && end_a} + {1'b0, sa_we2 && sm_sel && end_a2};
    localparam S8 = SREC >= 2; wire o8 = S8 && (&out_s);      // (kind 3: words 8 .. 15)
    reg skip4;                          // rec4: the record is released, nothing to write out
    wire [12:0] out_x = {out_p[12:2], out_p[1] ^ (rec4 && out_p[2]), out_p[0]};       // the slot's place in the memory (rec4: the halves)
    wire h8 = SREC >= 2 && hin;
    wire [20:0] in_a = base1 + 21'd8 + {5'd0, h8 ? {1'b0, in_p[12:1]} : in_p, 3'd0};
    wire in4 = !rec4 && (in_a[4:3] == 2'd0) && !(h8 ? &fill_n[6:3] : &fill_n[6:2]);          // (fill_n < 124)
`endif
    reg in_end;                         // all read (4 at a time: maybe a few more)
    always @(posedge clk) in_end <= !inv && (n_ent != 13'd0) && (in_p >= n_ent) && !(PAIRS && in_p[0]);
    always @(posedge clk) begin
        sb_we_lo <= 1'b0; sb_we_hi <= 1'b0; in_inc <= 1'b0;
        if (reset || inv) begin
            in_p <= 13'd0; out_p <= 13'd0; mk <= 8'd0; ds <= D_POLL; n_req <= 1'b0; n_we <= 1'b0; in_w <= 7'd0;
            run <= !reset;
        end else if (SM) begin
            if (flush) run <= 1'b0;
`ifdef TG_BIG
            mk <= mk + {6'd0, mk_set} - {7'd0, ds == D_CLR};
            if (in_inc) in_p <= in_p + 13'd1;
            case (ds)
                D_POLL: begin sb_i <= {out_p[6:0], 4'd12}; ds <= D_W; end   // data word 25 of the oldest slot
                D_W: ds <= D_CHK;
                D_CHK: begin
                    two <= 1'b0; dk <= 5'd0;
                    if (out_p != in_p && sb_hi[0]) begin
`else
            mk <= mk + {6'd0, mk_set} - {7'd0, ds == D_CLR && (!rec4 || skip4 || &out_p[1:0])};
            if (in_inc) in_p <= in_p + {10'd0, rec4, h8, !rec4 && !h8};
            case (ds)
                D_POLL: begin sb_i <= {out_x[6:0], 4'd12}; ds <= D_W; end   // data word 25 of the oldest slot
                D_W: ds <= D_CHK;
                D_CHK: begin
                    two <= 1'b0; dk <= 5'd0; skip4 <= 1'b0; out_s <= SREC ? {&sb_hi[3:2], S8 ? |sb_hi[3:2] : ^sb_hi[3:2]} : 2'd0;
                    if (out_p != in_p && (sb_hi[0] || (rec4 && out_p[1]))) begin      // (rec4: the second half goes with the first)
`endif
                        sb_i <= {out_p[6:1], 1'b1, 4'd12};
                        ds <= D_W2;
                    end else if (out_p != in_p && sb_hi[1]) begin
`ifdef TG_BIG
                        sb_d <= 32'd0; sb_we_hi <= 1'b1; ds <= D_CLR;      // released, nothing to write out
`else
                        skip4 <= rec4; sb_d <= 32'd0; sb_we_hi <= 1'b1; ds <= D_CLR;      // released, nothing to write out
`endif
                    end else if (run && !fill_n[7] && !in_end) begin
                        n_req <= 1'b1; n_we <= 1'b0; n_addr <= in_a; n_nb <= in4 ? 6'd4 : 6'd1;
                        ds <= D_IN;
                    end else ds <= D_POLL;
                end
                D_W2: ds <= D_CHK2;
                D_CHK2: begin                    // the record after it too?
`ifdef TG_BIG
                    n_req <= 1'b1; n_we <= 1'b1; n_addr <= base2 + {4'd0, out_p, 4'd0};
                    if (!out_p[0] && sb_hi[0] && fill_n[12:1] != 12'd0) begin two <= 1'b1; n_nb <= (PAIRS && !LIT) ? 6'd3 : 6'd4; end
                    else n_nb <= 6'd2;
                    sb_i <= {out_p[6:0], 4'd0}; ds <= D_OUT;
`else
                    n_req <= 1'b1; n_we <= 1'b1; n_addr <= base2 + {4'd0, out_p, o8, 3'd0}; if (S8) dk <= {1'b0, o8, 3'd0};
                    if (!out_p[0] && (sb_hi[0] || rec4) && fill_n[12:1] != 12'd0) begin two <= 1'b1; n_nb <= (PAIRS && !LIT) ? 6'd3 : 6'd4 - {4'd0, out_s}; end
                    else n_nb <= 6'd2;
                    sb_i <= {out_x[6:0], o8, 3'd0}; ds <= D_OUT;
`endif
                end
                D_OUT: begin                     // like the cache's write-back: word dk the cycle after wr_next
                    if (n_ack) n_req <= 1'b0;
`ifdef TG_BIG
                    if (n_wr_next) begin dk <= dk + 5'd1; sb_i <= {out_p[6:1], out_p[0] ^ (two && (dk + 5'd1) >> 4 == 5'd1), dk[3:0] + 4'd1}; end
                    if (n_done) begin
                        sb_i <= {out_p[6:0], 4'd12}; sb_d <= 32'd0; sb_we_hi <= 1'b1; ds <= D_CLR;
`else
                    if (n_wr_next) begin dk <= dk + 5'd1; sb_i <= {out_x[6:1], out_p[0] ^ (two && (dk + 5'd1) >> 4 == 5'd1), dk[3:0] + 4'd1}; end
                    if (n_done) begin
                        sb_i <= {out_x[6:0], 4'd12}; sb_d <= 32'd0; sb_we_hi <= 1'b1; ds <= D_CLR;
`endif
                    end
                end
                D_CLR: begin
`ifdef TG_BIG
                    out_p <= out_p + 13'd1; two <= 1'b0;
                    if (two) begin sb_i <= {out_p[6:1], 1'b1, 4'd12}; sb_we_hi <= 1'b1; end       // the second one next
`else
                    out_p <= out_p + {10'd0, skip4, 1'b0, !skip4}; two <= 1'b0;
                    if (two) begin sb_i <= {out_x[6:1], 1'b1, 4'd12}; sb_we_hi <= 1'b1; end       // the second one next
`endif
                    else ds <= D_POLL;
                end
                D_IN: begin
                    if (n_ack) n_req <= 1'b0;
                    if (n_rd_valid) begin
                        sb_i <= {in_w, 1'b0, dk[2:0]}; sb_d <= m_rdata; sb_we_lo <= 1'b1; sb_we_hi <= 1'b1; dk <= dk + 5'd1;
`ifdef TG_BIG
                        if (dk[2:0] == 3'd7) begin in_w <= in_w + 7'd1; in_inc <= 1'b1; end
`else
                        if (dk[2:0] == 3'd7) begin in_w <= in_w + {4'd0, rec4, h8, !rec4 && !h8}; in_inc <= 1'b1; end
`endif
                    end
                    if (n_done) ds <= D_POLL;
                end
            endcase
        end
    end
    assign busy = fbusy || (SM && (mk != 8'd0 || ds == D_OUT || ds == D_CLR || ds == D_IN || ds == D_W2 || ds == D_CHK2));
`ifndef TG_BIG
`ifdef TINYGPU_STATS
    integer z_left = 0;                   // the kernel is over, but records behind one that nobody finished wait
    always @(posedge clk) begin
        z_left <= (reset || run || mk == 8'd0 || ds == D_CLR) ? 0 : z_left + 1;
        if (z_left == 20000) $display("ERROR dmem_sd: all threads ended, record %0d was never finished, %0d after it wait (a thread got lost), t=%0t", out_p, mk, $time);
    end
`endif
`endif

`ifdef TINYGPU_STATS
    // trace: port a (gpu) writes / answered reads of the shared memory, port b (DMA) writes, DMA state
    (* keep *) reg tr_aw, tr_ar, tr_bw; (* keep *) reg [17:0] tr_aa; (* keep *) reg [31:0] tr_ad;
    (* keep *) reg [10:0] tr_bi; (* keep *) reg [31:0] tr_bd; (* keep *) reg [1:0] tr_bwe;
`ifdef TG_BIG
    (* keep *) reg [2:0] tr_ds, tr_st; (* keep *) reg [12:0] tr_in, tr_out;
    always @(posedge clk) begin
        tr_aw <= sa_we; tr_ar <= sm_sel && (st == S_RD || early); tr_aa <= A;
        tr_ad <= {op_ww ? Dh : (sa_we ? 16'd0 : rdat_hi), sa_we ? D : rdat};
        tr_bw <= sb_we_lo || sb_we_hi; tr_bwe <= {sb_we_hi, sb_we_lo}; tr_bi <= sb_i; tr_bd <= sb_d;
        tr_ds <= ds; tr_st <= st; tr_in <= in_p; tr_out <= out_p;
`else
    (* keep *) reg [1:0] tr_k;      // {the shared memory's, a store}
    (* keep *) reg [2:0] tr_ds, tr_st; (* keep *) reg [12:0] tr_in, tr_out;
    always @(posedge clk) begin
        tr_aw <= sa_we; tr_ar <= sm_sel && (st == S_RD || early); tr_aa <= A[17:0];
        tr_ad <= {op_ww ? Dh : (sa_we ? 16'd0 : rdat_hi), sa_we ? D : rdat};
        tr_bw <= sb_we_lo || sb_we_hi; tr_bwe <= {sb_we_hi, sb_we_lo}; tr_bi <= sb_i; tr_bd <= sb_d;
        tr_ds <= ds; tr_st <= st; tr_k <= {sm_sel, op_w}; tr_in <= in_p; tr_out <= out_p;
`endif
    end
    (* keep *) reg [31:0] n_acc, n_miss, n_wb, n_busy;
    // how far ahead of the oldest record not written out a load of region 2 was (128 or more waits, and
    // while it waits no other access gets through: if the oldest record needs one, this never ends)
    (* keep *) reg [7:0] n_ahead; reg [14:0] n_stuck;
    always @(posedge clk)
        if (reset) begin n_ahead <= 8'd0; n_stuck <= 15'd0; end
        else if (st == S_LOOK && sm_sel && !op_w) begin
            if (a_rel > n_ahead) n_ahead <= a_rel;
            n_stuck <= &n_stuck ? n_stuck : n_stuck + 15'd1;
            if (n_stuck == 15'd20000)
                $display("ERROR dmem_sd: deadlock, a load of slot %0d waits, the oldest record not written out is %0d", A[12:5], out_p);
        end else n_stuck <= 15'd0;
    // misses by region (A[17:16]) and kind, cycles waiting on SDRAM (fill / write-back)
    (* keep *) reg [31:0] n_ml0, n_ml1, n_ml2, n_ml3, n_ms0, n_ms1, n_ms2, n_ms3, n_cfill, n_cwb;
    always @(posedge clk) begin
        if (reset) begin n_acc <= 0; n_miss <= 0; n_wb <= 0; n_busy <= 0;
            n_ml0 <= 0; n_ml1 <= 0; n_ml2 <= 0; n_ml3 <= 0; n_ms0 <= 0; n_ms1 <= 0; n_ms2 <= 0; n_ms3 <= 0; n_cfill <= 0; n_cwb <= 0; end
        else begin
            if ((st == S_IDLE && !fbusy && pick) || fast_go) n_acc <= n_acc + 1;
            if (st == S_LOOK && !hit && !sm_sel) n_miss <= n_miss + 1;
            if (st == S_LOOK && !hit && !sm_sel) case ({op_w, A[17:16]})
                3'd0: n_ml0 <= n_ml0 + 1; 3'd1: n_ml1 <= n_ml1 + 1; 3'd2: n_ml2 <= n_ml2 + 1; 3'd3: n_ml3 <= n_ml3 + 1;
                3'd4: n_ms0 <= n_ms0 + 1; 3'd5: n_ms1 <= n_ms1 + 1; 3'd6: n_ms2 <= n_ms2 + 1; default: n_ms3 <= n_ms3 + 1;
            endcase
            if (st == S_FILL) n_cfill <= n_cfill + 1;
            if (st == S_WB) n_cwb <= n_cwb + 1;
            if (st == S_WB && m_done) n_wb <= n_wb + 1;
            if (st != S_IDLE) n_busy <= n_busy + 1;
        end
    end
`endif
    always @(posedge clk) begin
        if (reset) begin
            st <= S_IDLE; m_req <= 1'b0; m_we <= 1'b0;
`ifdef TG_BIG
            fbusy <= 1'b1; drop <= 1'b1; used <= 1'b0; evict <= 1'b0; drop1 <= 1'b0;     // the tags are cleared first (64 cycles)
`else
            fbusy <= 1'b1; drop <= 1'b1; used <= 1'b0; evict <= 1'b0; drop1 <= 1'b0; evd <= 1'b0;     // the tags are cleared first (64 cycles)
`endif
        end else begin
            // (nothing to drop at inv if the last kernel's flush ran: it leaves no valid line)
            if (inv && used) begin fbusy <= 1'b1; drop <= 1'b1; end
            if (flush) fbusy <= 1'b1;
            case (st)
                S_IDLE: if (fbusy) begin
                    A[4 +: IX] <= '0; st <= S_FL;
                end else if (pick) begin
                    cur <= pc;
                    op_w <= !rv[pc];
                    A <= rv[pc] ? ra[pc] : wa[pc];
                    D <= wd[pc]; Dh <= wd_hi[pc]; op_ww <= !rv[pc] && ww[pc];
                    st <= S_LOOK;
                end
                S_LOOK: begin
`ifdef TG_BIG
                    k <= 3'd0;
`else
                    k <= 3'd0; evd <= 1'b0;
`endif
                    if (early) st <= S_IDLE;     // answered now (rr above)
                    else if (sm_sel) begin
                        // shared memory: a store is done now, a load once its slot is filled
                        if (op_w) st <= S_IDLE;
                        else if (sm_ready && !qv) st <= S_RD;       // (qv: the bank read the next pick's word in this cycle, not A's: look again)
`ifdef TG_BIG
                    end else if (!hit && te[8] && te[9]) begin
                        // write the old line back first
                        A_save <= A; A[17:4+IX] <= te[7:IX-6]; evict <= 1'b1;
`else
                    end else if (!hit && te[TW] && te[TW+1] && !same) begin
                        // write the old line back first
                        A_save <= A; A <= {te[TW-1:IX-6], A[4+IX-1:0]}; evict <= 1'b1;
`endif
                        m_req <= 1'b1; m_we <= 1'b1; st <= S_WB;
                    end else if (!hit) begin m_req <= 1'b1; m_we <= 1'b0; st <= S_FILL; end
                    else if (op_w) st <= vm_sel ? S_IDLE : S_ACK;
                    else st <= S_RD;
                    if (fast_go) begin          // next request now (after the store hit above)
                        cur <= pc; op_w <= !rv[pc]; A <= rv[pc] ? ra[pc] : wa[pc]; D <= wd[pc]; Dh <= wd_hi[pc]; op_ww <= !rv[pc] && ww[pc]; st <= S_LOOK;
                    end
                end
                S_RD, S_ACK: begin
                    st <= S_IDLE;           // rr, rd: below (every channel reading A)
                    if (fast_go) begin
                        cur <= pc; op_w <= !rv[pc]; A <= rv[pc] ? ra[pc] : wa[pc]; D <= wd[pc]; Dh <= wd_hi[pc]; op_ww <= !rv[pc] && ww[pc]; st <= S_LOOK;
                    end
                end
                S_FILL: begin
                    if (m_ack) m_req <= 1'b0;
                    if (m_rd_valid) k <= k + 3'd1;
                    if (m_done) begin
                        used <= 1'b1;
                        st <= S_LOOK;
                    end
                end
                S_WB: begin
                    if (m_ack) m_req <= 1'b0;
                    if (m_wr_next) k <= k + 3'd1;
                    if (m_done) begin
                        if (evict) begin
`ifdef TG_BIG
                            evict <= 1'b0; A <= A_save; k <= 3'd0;
                            m_req <= 1'b1; m_we <= 1'b0; st <= S_FILL;
`else
                            evict <= 1'b0; A <= A_save; k <= 3'd0; m_we <= 1'b0;
                            if ((TAGM != 0) && op_w && op_ww) begin evd <= 1'b1; st <= S_LOOK; end
                            else begin m_req <= 1'b1; st <= S_FILL; end
`endif
                        end else begin drop1 <= 1'b1; st <= S_FL; end
                    end
                end
                S_FL: begin                // sweep: write back each dirty line (unless drop), clear its tag
`ifdef TG_BIG
                    k <= 3'd0; drop1 <= 1'b0;
                    if (!t_clr) begin
                        A[17:4+IX] <= te[7:IX-6];
`else
                    k <= 3'd0; if (fl_v) drop1 <= 1'b0;
                    if (!fl_v) ;
                    else if (!t_clr) begin
                        A <= {te[TW-1:IX-6], A[4+IX-1:0]};
`endif
                        m_req <= 1'b1; m_we <= 1'b1; st <= S_WB;
                    end else begin
                        A[4 +: IX] <= idx + 1'b1;
                        if (&idx) begin fbusy <= 1'b0; drop <= 1'b0; used <= 1'b0; st <= S_IDLE; end
                    end
                end
                default: st <= S_IDLE;
            endcase
        end
    end
endmodule

// one true dual-port block RAM, 1024 x 16
module sm_bank (
    input wire clk,
    input wire wa, input wire [9:0] a, input wire [15:0] da, output reg [15:0] qa,
    input wire wb, input wire [9:0] b, input wire [15:0] db, output reg [15:0] qb
);
    (* ram_style = "block", no_rw_check *) reg [15:0] m [0:1023];
    always @(posedge clk) begin
        if (wa) m[a] <= da;
        qa <= m[a];
    end
    always @(posedge clk) begin
        if (wb) m[b] <= db;
        qb <= m[b];
    end
endmodule
