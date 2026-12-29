`default_nettype none
`timescale 1ns/1ns

// SDRAM CONTROLLER for the Tang Nano 20K's GW2AR-18 (2M x 32 SDRAM inside the package)
// > One request at a time: ACTIVE, then NB bursts of 8 words in the same row (READ or WRITE
//   every 8 cycles, back to back), the last one with auto-precharge. CAS latency 2.
// > Word address {row[10:0], bank[1:0], col[7:0]}: a 1 KB row holds 256 words, and the next
//   row in address order is in the next bank.
// > The SDRAM clock is the inverse of clk (the board top drives O_sdram_clk = ~clk), so it
//   samples commands and write data half a cycle after they leave the controller's
//   registers, and read data is captured on the clk edge between its two SDRAM edges.
// > HALF = 1: clk is twice the SDRAM's clock. Everything here moves on every second clk edge (ph; one clock domain, so the
//   timing analysis covers all paths), the cycle counts below stay SDRAM cycles, sd_clk is made by a flip-flop. The client
//   side is the same at clk: ack, wr_next, rd_valid, done last one clk cycle, at most every second one.
// > Refresh: one AUTO REFRESH every REF_CYC cycles, between requests.
//
// Client side:
//   req, we, addr (multiple of 8), nb (1..32 bursts, inside one row): held until ack.
//   Writes: wr_next pulses one cycle before each word is taken; the client puts that word on
//   wdata in the next cycle (a registered or BSRAM read fits).
//   Reads: rd_valid with rdata, in address order. done pulses after the last word.
module sdram_ctrl #(
    parameter HALF = 0,             // 1: clk = 2 x the SDRAM clock
    parameter INIT_CYC = 13000,     // power-up wait (200 us at 63 MHz)
    parameter REF_CYC = 700,        // refresh interval (4096 rows / 64 ms needs < 984 at 63 MHz)
    parameter T_RP = 2,             // precharge (18 ns)
    parameter T_RCD = 2,            // activate to read / write (18 ns)
    parameter T_RFC = 5,            // refresh cycle (70 ns)
    parameter T_WR = 2              // last write data to precharge
) (
    input wire clk,
    input wire reset,

    input wire req,
    input wire we,
    input wire [20:0] addr,
    input wire [5:0] nb,
    output wire ack,
    output wire wr_next,
    input wire [31:0] wdata,
`ifndef TG_BIG
    input wire wskip,                // beside wdata: this word stays as it is in the SDRAM
`endif
    output wire rd_valid,
    output reg [31:0] rdata,
    output wire done,
    output wire ready,               // init done

    // SDRAM pins
    output wire sd_clk,
    output reg sd_cke,
    output reg sd_cs_n,
    output reg sd_ras_n,
    output reg sd_cas_n,
    output reg sd_we_n,
    output reg [10:0] sd_addr,
    output reg [1:0] sd_ba,
`ifdef TG_BIG
    output reg [3:0] sd_dqm,
    output reg [31:0] sd_dq_out,
    output reg sd_dq_oe,
`else
    output reg [3:0] sd_dqm /* synthesis syn_preserve = 1 */,       // (all four alike, but a register beside each pad)
    output reg [31:0] sd_dq_out,
    output reg sd_dq_oe,
    output reg [3:0] sd_dq_oen /* synthesis syn_preserve = 1 */,    // its inverse for the pads, a register a byte: they are all around the chip
`endif
    input wire [31:0] sd_dq_in
);
    localparam CL = 2;
    // ph = 1: the cycle whose end moves the registers here; the first cycle after it gives the pulses
    reg ph = 1'b0;
    (* keep *) reg sd_clk_q = 1'b0;
    always @(posedge clk) begin ph <= !ph; sd_clk_q <= !ph; end
    wire ce = !HALF || ph;
    wire first = !HALF || !ph;
    assign sd_clk = HALF ? sd_clk_q : ~clk;       // rises half an SDRAM cycle after the registers move
    reg ack_q, wr_next_q, rd_valid_q, done_q;
    assign ack = ack_q && first; assign wr_next = wr_next_q && first;
    assign rd_valid = rd_valid_q && first; assign done = done_q && first;
    // HALF: the client gives a word in the cycle after wr_next only
`ifdef TG_BIG
    reg [31:0] wdata_h;
    always @(posedge clk) if (ce) wdata_h <= wdata;
`else
    reg [31:0] wdata_h; reg wskip_h;
    always @(posedge clk) if (ce) begin wdata_h <= wdata; wskip_h <= wskip; end
`endif
    wire [31:0] wd = HALF ? wdata_h : wdata;
    // command {ras_n, cas_n, we_n}
    localparam C_NOP = 3'b111, C_ACT = 3'b011, C_RD = 3'b101, C_WR = 3'b100, C_PRE = 3'b010,
               C_REF = 3'b001, C_MRS = 3'b000;
    // mode register: burst length 8, sequential, CAS latency 2, burst writes
    localparam [10:0] MODE = 11'b0_0_00_010_0_011;

    localparam S_INIT = 4'd0, S_PREA = 4'd1, S_REF1 = 4'd2, S_REF2 = 4'd3, S_MRS = 4'd4, S_IDLE = 4'd5,
               S_REF = 4'd6, S_ACT = 4'd7, S_BURST = 4'd8, S_TAIL = 4'd9;
    reg [3:0] st;
    reg [13:0] wait_c;               // wait counter for the current state
    reg [9:0] ref_c;
    reg ref_due;
    reg init_done;
    assign ready = init_done;

    reg r_we;
    reg [10:0] r_row;
    reg [1:0] r_bank;
    reg [7:0] r_col;
    reg [5:0] r_left;                // bursts still to start
    reg [2:0] bw;                    // word within the current burst
    reg in_burst;
`ifdef TG_BIG
    // read data shift: rd_pipe[k] = a word of the burst arrives k cycles from now
    reg [CL:0] rd_pipe;
    reg [CL:0] last_pipe;
`else
    // read data shift: rd_pipe[k] = a word of the burst arrives k cycles from now. The SDRAM samples the READ half a cycle after it leaves here, sends the first
    // word after its next edge (CL - 1), and the clk edge after that takes it
    reg [CL-1:0] rd_pipe;
    reg [CL-1:0] last_pipe;
`endif
    reg [8:0] wreq_left;             // write words still to ask the client for
    wire take = init_done && req && !ref_due && (st == S_IDLE || (st == S_TAIL && addr[9:8] != r_bank && !(|last_pipe)));

    always @(posedge clk) if (ce) begin
        ack_q <= 1'b0;
        done_q <= 1'b0;
        wr_next_q <= 1'b0;
        {sd_ras_n, sd_cas_n, sd_we_n} <= C_NOP;
        sd_cs_n <= 1'b0;
`ifdef TG_BIG
        sd_dq_oe <= 1'b0;
`else
        sd_dq_oe <= 1'b0; sd_dq_oen <= 4'hF;
`endif
        sd_dqm <= 4'b0000;
        // read capture
        rd_valid_q <= rd_pipe[0];
        rdata <= sd_dq_in;
        rd_pipe <= rd_pipe >> 1;
        last_pipe <= last_pipe >> 1;
        if (last_pipe[0]) done_q <= 1'b1;

        if (ref_c != 0) ref_c <= ref_c - 1'b1;
        if (ref_c == 0) ref_due <= 1'b1;
        if (wait_c != 0) wait_c <= wait_c - 1'b1;

        if (reset) begin
            st <= S_INIT;
            wait_c <= INIT_CYC[13:0];
            init_done <= 1'b0;
            sd_cke <= 1'b0;
            ref_c <= REF_CYC[9:0];
            ref_due <= 1'b0;
            rd_pipe <= 0;
            last_pipe <= 0;
            in_burst <= 1'b0;
            rd_valid_q <= 1'b0;
        end else begin
            // a request is taken when idle, or, if it is for another bank, while the last one's row still closes (its
            // done has been given: the client side takes one at a time)
            if (take) begin
                {sd_ras_n, sd_cas_n, sd_we_n} <= C_ACT;
                sd_ba <= addr[9:8];
                sd_addr <= addr[20:10];
                r_we <= we;
                r_bank <= addr[9:8];
                r_row <= addr[20:10];
                r_col <= addr[7:0];
                r_left <= nb;
                wreq_left <= {nb, 3'b000};
                ack_q <= 1'b1;
                st <= S_ACT;
                wait_c <= T_RCD - 1;
            end else case (st)
                S_INIT: begin
                    sd_cke <= 1'b1;
                    if (wait_c == 0) begin
                        {sd_ras_n, sd_cas_n, sd_we_n} <= C_PRE; sd_addr <= 11'h400;           // precharge all
                        st <= S_PREA; wait_c <= T_RP;
                    end
                end
                S_PREA: if (wait_c == 0) begin {sd_ras_n, sd_cas_n, sd_we_n} <= C_REF; st <= S_REF1; wait_c <= T_RFC; end
                S_REF1: if (wait_c == 0) begin {sd_ras_n, sd_cas_n, sd_we_n} <= C_REF; st <= S_REF2; wait_c <= T_RFC; end
                S_REF2: if (wait_c == 0) begin {sd_ras_n, sd_cas_n, sd_we_n} <= C_MRS; sd_addr <= MODE; sd_ba <= 2'b00; st <= S_MRS; wait_c <= 2; end
                S_MRS: if (wait_c == 0) begin st <= S_IDLE; init_done <= 1'b1; ref_c <= REF_CYC[9:0]; ref_due <= 1'b0; end
                S_IDLE: begin
                    if (ref_due) begin
                        {sd_ras_n, sd_cas_n, sd_we_n} <= C_REF;
                        ref_due <= 1'b0; ref_c <= REF_CYC[9:0];
                        st <= S_REF; wait_c <= T_RFC;
                    end
                end
                S_REF: if (wait_c == 0) st <= S_IDLE;
                S_ACT: begin
`ifndef TG_BIG
                    // the pads drive from here on, before the first word: turned on together with it, some bits of the first word were not there in time
                    // (measured on a Tang Nano 20K; the bus is free: a request is taken after the last word read)
                    if (r_we) begin sd_dq_oe <= 1'b1; sd_dq_oen <= 4'h0; end
`endif
                    // ask for the first two write words (word k is sampled 2 cycles after its wr_next)
                    if (r_we && wait_c <= 1) begin wr_next_q <= 1'b1; wreq_left <= wreq_left - 1'b1; end
                    if (wait_c == 0) begin
                        st <= S_BURST;
                        bw <= 3'd0;
                        in_burst <= 1'b0;
                    end
                end
                S_BURST: begin
                    // a burst command every 8 cycles; write data every cycle
                    if (bw == 3'd0) begin
                        {sd_ras_n, sd_cas_n, sd_we_n} <= r_we ? C_WR : C_RD;
                        sd_ba <= r_bank;
                        sd_addr <= {(r_left == 6'd1), 2'b00, r_col};   // A10: auto-precharge on the last burst
                        r_col <= r_col + 8'd8;
                        r_left <= r_left - 1'b1;
                    end
`ifdef TG_BIG
                    if (!r_we) rd_pipe[CL] <= 1'b1;
                    if (!r_we && bw == 3'd7 && r_left == 6'd0) last_pipe[CL] <= 1'b1;
                    if (r_we) begin
                        sd_dq_oe <= 1'b1;
                        sd_dq_out <= wd;
`else
                    if (!r_we) rd_pipe[CL-1] <= 1'b1;
                    if (!r_we && bw == 3'd7 && r_left == 6'd0) last_pipe[CL-1] <= 1'b1;
                    if (r_we) begin
                        sd_dq_oe <= 1'b1; sd_dq_oen <= 4'h0;
                        sd_dq_out <= wd; sd_dqm <= {4{HALF ? wskip_h : wskip}};
`endif
                        if (wreq_left != 0) begin wr_next_q <= 1'b1; wreq_left <= wreq_left - 1'b1; end
                    end
                    bw <= bw + 3'd1;
                    if (bw == 3'd7 && r_left == 6'd0) begin
                        st <= S_TAIL;
                        // read: data still coming (CL), then precharge; write: write recovery + precharge
`ifdef TG_BIG
                        wait_c <= r_we ? (T_WR + T_RP) : (CL + 1 + T_RP);
`else
                        wait_c <= r_we ? (T_WR + T_RP) : (CL + T_RP);
`endif
                        if (r_we) done_q <= 1'b1;
                    end
                end
                S_TAIL: if (wait_c == 0) st <= S_IDLE;
                default: st <= S_IDLE;
            endcase
        end
    end
endmodule
