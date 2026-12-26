`default_nettype none
`timescale 1ns/1ns

// One lane's register file shared by all warps (core_pipe_wide FPRF = 1): rows {warp, register},
// two block-RAM copies for the two read ports, one write port. Reads are synchronous on the
// early (issue-cycle) addresses, like regfile_pair_bram.sv; a write in the issue cycle to the
// row being read is not seen (the core never relies on it; the simulation reports it).
module rf_shared #(
    parameter WIDTH = 16,
    parameter AB = 7                // address bits: warp bits + 5
) (
    input wire clk,
    input wire we,
    input wire [AB-1:0] wa,
    input wire [WIDTH-1:0] wd,
    input wire rd_early_en,         // simulation check only: an instruction issues now
    input wire [AB-1:0] ra1_early,
    input wire [AB-1:0] ra2_early,
    output reg [WIDTH-1:0] rd1,
    output reg [WIDTH-1:0] rd2
);
    (* ram_style = "block", no_rw_check *) reg [WIDTH-1:0] m1 [0:(1 << AB) - 1];
    (* ram_style = "block", no_rw_check *) reg [WIDTH-1:0] m2 [0:(1 << AB) - 1];
    always @(posedge clk) begin
        if (we) m1[wa] <= wd;
        rd1 <= m1[ra1_early];
    end
    always @(posedge clk) begin
        if (we) m2[wa] <= wd;
        rd2 <= m2[ra2_early];
    end
`ifndef SYNTHESIS
    always @(posedge clk)
        if (rd_early_en && we && (wa == ra1_early || wa == ra2_early))
            $display("RF_BRAM_HAZARD (shared) t=%0t wa=%0d", $time, wa);
`endif
endmodule
