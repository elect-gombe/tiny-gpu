`default_nettype none
`timescale 1ns/1ns

// SDRAM AT TWICE THE GPU CLOCK: sdram_ctrl.sv on clk2 (e.g. 120 MHz), clients on clk (60 MHz).
// > The two clocks come from one PLL (CLKOUT and CLKOUTD / 2) and their rising edges line up
//   every other clk2 edge, so the crossing needs no synchroniser: the clk2 side reads the
//   clk side's registers at any edge, and it changes what the clk side sees only at the clk2
//   edges that line up with clk edges (ph = 1 in the clk2 cycle before such an edge).
// > The client port is the same as sdram_ctrl's, a word per clk cycle each way. Reads land in
//   a 32-word FIFO at the SDRAM's rate; a read burst starts only with room for its 8 words.
//   Writes collect in a 32-word FIFO from the client (wr_next as usual); a write burst starts
//   once 8 words are waiting. A wide read hands over two words a clk cycle (rdata, rdata2). So the SDRAM's own overhead (ACTIVE, CAS latency, precharge)
//   takes half as long in clk cycles; data still moves a word per clk cycle.
module sdram_2x #(
    parameter INIT_CYC = 26000,     // 200 us at 120 MHz
    parameter REF_CYC = 1400,       // < 1875 at 120 MHz (4096 rows / 64 ms)
    parameter T_RP = 3,             // 18 ns
    parameter T_RCD = 3,            // 18 ns
    parameter T_RFC = 9,            // 70 ns
    parameter T_WR = 2,
    parameter CL = 3,
    parameter SAMEPH = 1            // SDRAM clock pin = clk2 (see sdram_ctrl.sv)
) (
    input wire clk,                 // client clock
    input wire clk2,                // SDRAM clock (2 x clk, aligned)
    input wire reset,               // on clk

    input wire req,
    input wire we,
    input wire wide,                // read: two words a clk cycle (rdata, rdata2)
    input wire [20:0] addr,
    input wire [5:0] nb,
    output reg ack,
    output reg wr_next,
    input wire [31:0] wdata,
    output reg rd_valid,
    output reg [31:0] rdata,
    output reg [31:0] rdata2,       // wide: the word after rdata
    output reg done,
    output wire ready,

    output wire sd_cke, output wire sd_cs_n, output wire sd_ras_n, output wire sd_cas_n, output wire sd_we_n,
    output wire [10:0] sd_addr, output wire [1:0] sd_ba, output wire [3:0] sd_dqm,
    output wire [31:0] sd_dq_out, output wire sd_dq_oe, input wire [31:0] sd_dq_in
);
    // phase: st toggles on clk; on clk2, st_f == st in the second half of a clk cycle
    reg st = 1'b0;
    always @(posedge clk) st <= !st;
    reg st_f = 1'b0;
    always @(posedge clk2) st_f <= st;
    wire ph = (st_f == st);
    reg rst2;
    always @(posedge clk2) rst2 <= reset;

    // controller on clk2
    reg c_req;
    wire c_ack, c_wr_next, c_rv, c_done, c_take, c_rburst;
    wire [31:0] c_rdata;
    reg go;
    localparam FD = 16;                // FIFO depth (LUT RAM)
    reg [31:0] wf [0:FD-1];
    reg [3:0] wf_rp, wf_wp;
    reg [5:0] wf_n;                    // words in the write FIFO
    sdram_ctrl #(.INIT_CYC(INIT_CYC), .REF_CYC(REF_CYC), .T_RP(T_RP), .T_RCD(T_RCD), .T_RFC(T_RFC),
                 .T_WR(T_WR), .CL(CL), .SAMEPH(SAMEPH)) ctrl (
        .clk(clk2), .reset(rst2), .req(c_req), .we(we), .addr(addr), .nb(nb),
        .ack(c_ack), .wr_next(c_wr_next), .wdata(wf[wf_rp]), .rd_valid(c_rv), .rdata(c_rdata),
        .done(c_done), .ready(ready), .go_burst(go), .wr_take(c_take), .rd_burst(c_rburst),
        .sd_cke(sd_cke), .sd_cs_n(sd_cs_n), .sd_ras_n(sd_ras_n), .sd_cas_n(sd_cas_n), .sd_we_n(sd_we_n),
        .sd_addr(sd_addr), .sd_ba(sd_ba), .sd_dqm(sd_dqm), .sd_dq_out(sd_dq_out), .sd_dq_oe(sd_dq_oe),
        .sd_dq_in(sd_dq_in));

    // read FIFO
    reg [31:0] rf [0:FD-1];
    reg [3:0] rf_rp, rf_wp;
    reg [5:0] rf_n;                    // words in it
    reg [5:0] rf_used;                 // words in it plus words of started bursts still to come
    always @(posedge clk2) if (c_rv) rf[rf_wp] <= c_rdata;

    reg busy;                          // a request between accept and its done on clk
    reg r_we;
    reg [8:0] left;                    // read: words still to hand over; write: words still to ask for
    reg [1:0] wsh;                     // write words asked for 1, 2 clk cycles ago
    reg ack_p;                         // ack waiting for the next clk edge
    reg acked;                         // ack has gone to the clk side
    reg c_fin;                         // the controller finished the request
    // a read word for the clk side; a write word to ask the client for (room counted with
    // the words already asked for)
    reg r_wide;
    wire rd_valid_next = busy && !r_we && (rf_n >= (r_wide ? 6'd2 : 6'd1));
    wire [5:0] npop = (ph && rd_valid_next) ? (r_wide ? 6'd2 : 6'd1) : 6'd0;
    wire wr_ask = busy && r_we && acked && (left != 0) && (wf_n + {5'd0, wsh[0]} + {5'd0, wsh[1]} < 6'(FD - 1));
    wire wr_cap = ph && wsh[1];        // the client's word for an earlier wr_next is on wdata now
    always @(posedge clk2) if (wr_cap) wf[wf_wp] <= wdata;

    always @(*) begin
        // burst pacing
        if (r_we) go = (wf_n >= 6'd8);
        else go = (rf_used <= 6'(FD - 8));
    end

    always @(posedge clk2) begin
        if (rst2) begin
            c_req <= 1'b0; busy <= 1'b0; ack_p <= 1'b0; acked <= 1'b0; c_fin <= 1'b0;
            rf_rp <= 0; rf_wp <= 0; rf_n <= 0; rf_used <= 0;
            wf_rp <= 0; wf_wp <= 0; wf_n <= 0; wsh <= 2'b00;
            ack <= 1'b0; wr_next <= 1'b0; rd_valid <= 1'b0; done <= 1'b0;
        end else begin
            // accept a request (the client holds req until it sees ack)
            if (!busy && req && !c_req && ph) begin
                c_req <= 1'b1; busy <= 1'b1; r_we <= we; r_wide <= wide && !we; left <= {nb, 3'b000}; c_fin <= 1'b0; acked <= 1'b0;
            end
            if (c_ack) begin c_req <= 1'b0; if (!ph) ack_p <= 1'b1; end
            if (c_done) c_fin <= 1'b1;

            // FIFO bookkeeping on clk2
            rf_used <= rf_used + (c_rburst ? 6'd8 : 6'd0) - npop;
            if (c_rv) rf_wp <= rf_wp + 1'b1;
            rf_n <= rf_n + (c_rv ? 6'd1 : 6'd0) - npop;
            if (c_take) wf_rp <= wf_rp + 1'b1;
            if (wr_cap) wf_wp <= wf_wp + 1'b1;
            wf_n <= wf_n + (wr_cap ? 6'd1 : 6'd0) - (c_take ? 6'd1 : 6'd0);

            // the clk side's view, changed only at aligned edges
            if (ph) begin
                ack <= ack_p || c_ack; ack_p <= 1'b0;
                if (ack_p || c_ack) acked <= 1'b1;
                rd_valid <= rd_valid_next;
                if (rd_valid_next) begin
                    rdata <= rf[rf_rp]; rdata2 <= rf[rf_rp + 1'b1];
                    rf_rp <= rf_rp + (r_wide ? 4'd2 : 4'd1);
                end
                wr_next <= wr_ask;
                wsh <= {wsh[0], wr_ask};
                if (busy && !r_we && rd_valid_next) left <= left - (r_wide ? 9'd2 : 9'd1);
                if (busy && r_we && wr_ask) left <= left - 1'b1;
                // done: reads with their last word, writes once the controller is through
                done <= 1'b0;
                if (busy && !r_we && rd_valid_next && left == (r_wide ? 9'd2 : 9'd1)) begin done <= 1'b1; busy <= 1'b0; end
                if (busy && r_we && c_fin && !c_req) begin done <= 1'b1; busy <= 1'b0; end
            end
        end
    end
endmodule
