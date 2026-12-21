`default_nettype none
// COMPUTE DATA MEMORY IN SDRAM for band_host_system: the gpu's CH data channels (16-bit
// words, 16-bit addresses, valid held until a one-cycle ready) served one request at a time
// through a 64-line direct-mapped, write-back, write-allocate cache in one BSRAM.
// > Data word A (16 bits) lives in SDRAM word base + A / 2, low half for even A, so the host
//   reads and writes it with MEMRD / MEMWR (8 SDRAM words = 16 data words per burst).
// > A line is one 8-word SDRAM burst (data words A[15:4]); index A[9:4], tag A[15:10].
// > Stores only write the cache (dirty line); a dirty line goes back to SDRAM when it is
//   replaced, and flush (pulse it when the gpu is done) writes back every dirty line, busy
//   until then: report done to the host only when busy is low. inv drops every line (the
//   host may have changed the data): pulse it when a kernel starts.
// > Latency: read / store hit 4 cycles from valid to ready, miss + one SDRAM burst (+ one more
//   if the old line is dirty). Ready goes straight back to idle (the next pick skips the
//   channel being answered, whose valid drops a cycle later): 3 cycles a store hit, 4 a load hit.
//   Two regions of 32K words: A[15] = 0 -> SDRAM word base + A[14:0] / 2, A[15] = 1 -> base1 + ...
//   (both multiples of 8, set by the host between kernels): e.g. vertex chunks in region 0, the
//   host moving base per launch, and the matrices in region 1.
// > Addresses are 18 bits: A[17:16] (the LDR / STR region field) = 0 is the split above; 1, 2, 3
//   are full 64K-word windows at base1, base2, base3 (A[15:0] / 2). Don't use region 0's
//   upper half and region 1 in the same kernel (the same SDRAM word in two cache lines).
// > NOFILL = 1: a store miss to word 0 of a region-2 line (the setup records) takes the line
//   without reading SDRAM; the next cycle stores into it. Kernels must store word 0 of such a line
//   before its other words (run_setup.py kernel_f stores each record in order, words 0..29); a
//   line evicted half written is read back as usual on its next store miss (not word 0).
// > A read also answers every other channel waiting for the same address (all lanes loading
//   one matrix element or header word cost one access).
module dmem_sd #(
    parameter CH = 4,
    parameter FAST = 1,
    parameter NOFILL = 1
) (
    input wire clk,
    input wire reset,
    input wire inv,
    input wire flush,
    output reg busy,
    input wire [20:0] base,                 // region 0 (A[15] = 0)
    input wire [20:0] base1,                // region 0 upper half (A[15] = 1) and region 1
    input wire [20:0] base2,                // region 2
    input wire [20:0] base3,                // region 3
    input wire [CH-1:0] rv,
    input wire [17:0] ra [CH-1:0],
    output reg [CH-1:0] rr,
    output wire [15:0] rd [CH-1:0],
    input wire [CH-1:0] wv,
    input wire [17:0] wa [CH-1:0],
    input wire [15:0] wd [CH-1:0],
    output reg [CH-1:0] wr,
    // sd_arb client (nb = 1)
    output reg m_req,
    output reg m_we,
    output wire [20:0] m_addr,
    input wire m_ack,
    input wire m_wr_next,
    output wire [31:0] m_wdata,
    input wire m_rd_valid,
    input wire [31:0] m_rdata,
    input wire m_done
);
    localparam CB = (CH > 1) ? $clog2(CH) : 1;
    localparam S_IDLE = 3'd0, S_LOOK = 3'd1, S_RD = 3'd2, S_FILL = 3'd3, S_WB = 3'd4, S_ACK = 3'd5, S_FL = 3'd6, S_FL2 = 3'd7;
    reg [2:0] st;
    reg [CB-1:0] cur, last;
    reg op_w;
    reg [17:0] A, A_save;
    reg [15:0] D;
    reg evict;                         // S_WB writes back the old line of a miss (then fill A_save)
    reg [6:0] fi;                      // flush scan
    reg [2:0] k;
    reg [15:0] rdat;

    wire [5:0] idx = A[9:4];
    reg [63:0] valid, dirty;
    (* ram_style = "distributed" *) reg [7:0] tag [0:63];
    wire hit = valid[idx] && (tag[idx] == A[17:10]);

    // line data: {line index, word}
    (* ram_style = "block", no_rw_check *) reg [31:0] m [0:511];
    reg [31:0] q;
    wire [8:0] raddr = {idx, (st == S_WB) ? k : A[3:1]};
    wire fill_we = (st == S_FILL) && m_rd_valid;
    wire hw_we = (st == S_LOOK) && hit && op_w;
    always @(posedge clk) begin
        if (fill_we) m[{idx, k}] <= m_rdata;
        if (hw_we && !A[0]) m[{idx, A[3:1]}][15:0] <= D;
        if (hw_we && A[0]) m[{idx, A[3:1]}][31:16] <= D;
        q <= m[raddr];
    end

    reg [20:0] rbase;
    always @(*) case (A[17:16])
        2'd0: rbase = A[15] ? base1 : base;
        2'd1: rbase = base1;
        2'd2: rbase = base2;
        default: rbase = base3;
    endcase
    assign m_addr = rbase + {6'd0, (A[17:16] != 2'd0) & A[15], A[14:4], 3'b000};
    assign m_wdata = q;                         // wr_next cycle reads word k, taken the next cycle
    genvar g;
    generate for (g = 0; g < CH; g = g + 1) begin : rdo
        assign rd[g] = rdat;
    end endgenerate

    // FAST = 1: the cycle that answers a request (a store hit in S_LOOK, a read in S_RD that no other channel shares) also picks the next
    // one (no S_IDLE cycle after a store hit); ans = the channel answered now
    wire st_hit_w = (st == S_LOOK) && hit && op_w;
    reg [CH-1:0] same_a, ans;
    always @(*) begin
        for (int c = 0; c < CH; c = c + 1) same_a[c] = rv[c] && ra[c] == A;
        ans = '0;
        ans[cur] = 1'b1;
    end
    reg pick; reg [CB-1:0] pc;
    always @(*) begin
        pick = 1'b0; pc = last;
        for (int j = 1; j <= CH; j = j + 1) begin
            automatic int c = (last + j) % CH;
            // rr / wr high: that channel was answered last cycle and its valid drops this cycle
            if (!pick && (rv[c] || wv[c]) && !rr[c] && !wr[c] && !(FAST && ans[c])) begin pick = 1'b1; pc = c[CB-1:0]; end
        end
    end
    wire lone_rd = (st == S_RD) && ((same_a & ~ans) == '0);       // no other channel shares this read
    wire fast_go = FAST && (st_hit_w || lone_rd) && pick && !busy && !flush;

`ifdef TINYGPU_STATS
    (* keep *) reg [31:0] n_acc, n_miss, n_wb, n_busy;
    // misses by region (A[17:16]) and kind, cycles waiting on SDRAM (fill / write-back)
    (* keep *) reg [31:0] n_ml0, n_ml1, n_ml2, n_ml3, n_ms0, n_ms1, n_ms2, n_ms3, n_cfill, n_cwb;
    always @(posedge clk) begin
        if (reset) begin n_acc <= 0; n_miss <= 0; n_wb <= 0; n_busy <= 0;
            n_ml0 <= 0; n_ml1 <= 0; n_ml2 <= 0; n_ml3 <= 0; n_ms0 <= 0; n_ms1 <= 0; n_ms2 <= 0; n_ms3 <= 0; n_cfill <= 0; n_cwb <= 0; end
        else begin
            if ((st == S_IDLE && !busy && pick) || fast_go) n_acc <= n_acc + 1;
            if (st == S_LOOK && !hit) n_miss <= n_miss + 1;
            if (st == S_LOOK && !hit) case ({op_w, A[17:16]})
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
            st <= S_IDLE; last <= '0; rr <= '0; wr <= '0; m_req <= 1'b0; m_we <= 1'b0; valid <= '0;
            dirty <= '0; busy <= 1'b0; evict <= 1'b0;
        end else begin
            rr <= '0; wr <= '0;
            if (inv) begin valid <= '0; dirty <= '0; end
            if (flush) busy <= 1'b1;
            case (st)
                S_IDLE: if (busy) begin
                    fi <= 7'd0; st <= S_FL;
                end else if (pick) begin
                    cur <= pc; last <= pc;
                    op_w <= !rv[pc];
                    A <= rv[pc] ? ra[pc] : wa[pc];
                    D <= wd[pc];
                    st <= S_LOOK;
                end
                S_LOOK: begin
                    k <= 3'd0;
                    if (!hit && valid[idx] && dirty[idx]) begin
                        // write the old line back first
                        A_save <= A; A <= {tag[idx], idx, 4'd0}; evict <= 1'b1;
                        m_req <= 1'b1; m_we <= 1'b1; st <= S_WB;
                    end else if (!hit && NOFILL && op_w && A[17:16] == 2'd2 && A[3:0] == 4'd0) begin
                        valid[idx] <= 1'b1; tag[idx] <= A[17:10];     // record stream: no fill (see above)
                    end else if (!hit) begin m_req <= 1'b1; m_we <= 1'b0; st <= S_FILL; end
                    else if (op_w) begin dirty[idx] <= 1'b1; wr[cur] <= 1'b1; st <= S_IDLE; end
                    else st <= S_RD;
                    if (fast_go) begin          // next request now (after the store hit above)
                        cur <= pc; last <= pc; op_w <= !rv[pc]; A <= rv[pc] ? ra[pc] : wa[pc]; D <= wd[pc]; st <= S_LOOK;
                    end
                end
                S_RD: begin
                    rdat <= A[0] ? q[31:16] : q[15:0];
                    rr[cur] <= 1'b1;
                    for (int c = 0; c < CH; c = c + 1)
                        if (same_a[c] && !rr[c]) rr[c] <= 1'b1;
                    st <= S_IDLE;
                    if (fast_go) begin
                        cur <= pc; last <= pc; op_w <= !rv[pc]; A <= rv[pc] ? ra[pc] : wa[pc]; D <= wd[pc]; st <= S_LOOK;
                    end
                end
                S_FILL: begin
                    if (m_ack) m_req <= 1'b0;
                    if (m_rd_valid) k <= k + 3'd1;
                    if (m_done) begin
                        valid[idx] <= 1'b1;
                        tag[idx] <= A[17:10];
                        st <= S_LOOK;
                    end
                end
                S_WB: begin
                    if (m_ack) m_req <= 1'b0;
                    if (m_wr_next) k <= k + 3'd1;
                    if (m_done) begin
                        dirty[idx] <= 1'b0;
                        if (evict) begin
                            evict <= 1'b0; A <= A_save; k <= 3'd0;
                            m_req <= 1'b1; m_we <= 1'b0; st <= S_FILL;
                        end else st <= S_FL;
                    end
                end
                S_FL: begin                // flush: write back every dirty line, then idle
                    k <= 3'd0;
                    if (fi[6]) begin busy <= 1'b0; st <= S_IDLE; end
                    else begin
                        fi <= fi + 7'd1;
                        if (valid[fi[5:0]] && dirty[fi[5:0]]) begin
                            A <= {8'd0, fi[5:0], 4'd0}; st <= S_FL2;     // idx = fi, then its tag
                        end
                    end
                end
                S_FL2: begin
                    A[17:10] <= tag[idx];
                    m_req <= 1'b1; m_we <= 1'b1; st <= S_WB;
                end
                default: st <= S_IDLE;
            endcase
        end
    end
endmodule
