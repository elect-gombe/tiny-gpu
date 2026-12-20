`default_nettype none
`timescale 1ns/1ns

// SDRAM ARBITER: N clients share one sdram_ctrl port. Lower index wins. The owner is picked
// when the port is free and kept until its request is done; the request goes out a cycle
// later and stays until the controller's ack (so a client's req, we, addr and nb must stay
// put from raising req until its ack). Read data goes to every client (rdata is shared);
// rd_valid, wr_next, ack and done only to the owner.
module sd_arb #(
    parameter N = 2
) (
    input wire clk,
    input wire reset,
    input wire [N-1:0] c_req,
    input wire [N-1:0] c_we,
    input wire [N-1:0] c_wide,           // read two words a cycle (sdram_2x.sv)
    input wire [20:0] c_addr [N-1:0],
    input wire [5:0] c_nb [N-1:0],
    input wire [31:0] c_wdata [N-1:0],
    output reg [N-1:0] c_ack,
    output reg [N-1:0] c_wr_next,
    output reg [N-1:0] c_rd_valid,
    output reg [N-1:0] c_done,

    output reg m_req,
    output reg m_we,
    output reg m_wide,
    output reg [20:0] m_addr,
    output reg [5:0] m_nb,
    output reg [31:0] m_wdata,
    input wire m_ack,
    input wire m_wr_next,
    input wire m_rd_valid,
    input wire m_done
);
    localparam OB = (N > 1) ? $clog2(N) : 1;
    reg busy, reqing;
    reg [OB-1:0] own;
    reg pick_any;
    reg [OB-1:0] pick;
    always @(*) begin
        pick_any = 1'b0; pick = 0;
        for (int k = N - 1; k >= 0; k = k - 1) if (c_req[k]) begin pick_any = 1'b1; pick = k[OB-1:0]; end
    end
    always @(*) begin
        m_req = reqing;
        m_we = c_we[own];
        m_wide = c_wide[own];
        m_addr = c_addr[own];
        m_nb = c_nb[own];
        m_wdata = c_wdata[own];
        c_ack = '0; c_wr_next = '0; c_rd_valid = '0; c_done = '0;
        c_ack[own] = busy && m_ack;
        c_wr_next[own] = busy && m_wr_next;
        c_rd_valid[own] = busy && m_rd_valid;
        c_done[own] = busy && m_done;
    end
    always @(posedge clk) begin
        if (reset) begin
            busy <= 1'b0; reqing <= 1'b0; own <= 0;
        end else begin
            if (!busy && pick_any) begin busy <= 1'b1; reqing <= 1'b1; own <= pick; end
            if (m_ack) reqing <= 1'b0;
            if (busy && m_done) busy <= 1'b0;
        end
    end
endmodule
