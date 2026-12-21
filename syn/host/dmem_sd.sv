`default_nettype none
// COMPUTE DATA MEMORY IN SDRAM for band_host_system: the gpu's CH data channels (16-bit
// words, 16-bit addresses, valid held until a one-cycle ready) served one request at a time
// through a 64-line direct-mapped, write-through, write-allocate cache in one BSRAM.
// > Data word A (16 bits) lives in SDRAM word base + A / 2, low half for even A, so the host
//   reads and writes it with MEMRD / MEMWR (8 SDRAM words = 16 data words per burst).
// > A line is one 8-word SDRAM burst (data words A[15:4]); index A[9:4], tag A[15:10].
// > Stores write the cache and then the whole line back to SDRAM before write_ready, so the
//   SDRAM is up to date whenever the gpu is done. inv drops every line (the host may have
//   changed the data): pulse it when a kernel starts.
// > Latency: read hit 4 cycles from valid to ready, miss + one SDRAM burst; store ~ burst + 6.
//   base (a multiple of 8, set by the host between kernels) moves this 64K-word window over SDRAM.
module dmem_sd #(
    parameter CH = 4
) (
    input wire clk,
    input wire reset,
    input wire inv,
    input wire [20:0] base,
    input wire [CH-1:0] rv,
    input wire [15:0] ra [CH-1:0],
    output reg [CH-1:0] rr,
    output wire [15:0] rd [CH-1:0],
    input wire [CH-1:0] wv,
    input wire [15:0] wa [CH-1:0],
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
    localparam S_IDLE = 3'd0, S_LOOK = 3'd1, S_RD = 3'd2, S_FILL = 3'd3, S_WB = 3'd4, S_ACK = 3'd5;
    reg [2:0] st;
    reg [CB-1:0] cur, last;
    reg op_w;
    reg [15:0] A, D;
    reg [2:0] k;
    reg [15:0] rdat;

    wire [5:0] idx = A[9:4];
    reg [63:0] valid;
    (* ram_style = "distributed" *) reg [5:0] tag [0:63];
    wire hit = valid[idx] && (tag[idx] == A[15:10]);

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

    assign m_addr = base + {6'd0, A[15:4], 3'b000};
    assign m_wdata = q;                         // wr_next cycle reads word k, taken the next cycle
    genvar g;
    generate for (g = 0; g < CH; g = g + 1) begin : rdo
        assign rd[g] = rdat;
    end endgenerate

    reg pick; reg [CB-1:0] pc;
    always @(*) begin
        pick = 1'b0; pc = last;
        for (int j = 1; j <= CH; j = j + 1) begin
            automatic int c = (last + j) % CH;
            if (!pick && (rv[c] || wv[c])) begin pick = 1'b1; pc = c[CB-1:0]; end
        end
    end

    always @(posedge clk) begin
        if (reset) begin
            st <= S_IDLE; last <= '0; rr <= '0; wr <= '0; m_req <= 1'b0; m_we <= 1'b0; valid <= '0;
        end else begin
            if (inv) valid <= '0;
            case (st)
                S_IDLE: if (pick) begin
                    cur <= pc; last <= pc;
                    op_w <= !rv[pc];
                    A <= rv[pc] ? ra[pc] : wa[pc];
                    D <= wd[pc];
                    st <= S_LOOK;
                end
                S_LOOK: begin
                    k <= 3'd0;
                    if (!hit) begin m_req <= 1'b1; m_we <= 1'b0; st <= S_FILL; end
                    else if (op_w) begin m_req <= 1'b1; m_we <= 1'b1; st <= S_WB; end
                    else st <= S_RD;
                end
                S_RD: begin
                    rdat <= A[0] ? q[31:16] : q[15:0];
                    rr[cur] <= 1'b1;
                    st <= S_ACK;
                end
                S_FILL: begin
                    if (m_ack) m_req <= 1'b0;
                    if (m_rd_valid) k <= k + 3'd1;
                    if (m_done) begin
                        valid[idx] <= 1'b1;
                        tag[idx] <= A[15:10];
                        st <= S_LOOK;
                    end
                end
                S_WB: begin
                    if (m_ack) m_req <= 1'b0;
                    if (m_wr_next) k <= k + 3'd1;
                    if (m_done) begin wr[cur] <= 1'b1; st <= S_ACK; end
                end
                default: begin             // S_ACK: ready is seen this cycle, valid drops after it
                    rr <= '0; wr <= '0;
                    st <= S_IDLE;
                end
            endcase
        end
    end
endmodule
