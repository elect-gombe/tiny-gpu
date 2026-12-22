`default_nettype none
`timescale 1ns/1ns

// Two lanes of rf_shared.sv side by side in the same block RAMs (one 32-bit word, a write enable
// per half): the lanes of a warp always read and write the same register number.
module rf_shared2 #(
    parameter WIDTH = 16,
    parameter AB = 7                // address bits: warp bits + 5
) (
    input wire clk,
    input wire [1:0] we,
    input wire [AB-1:0] wa,
    input wire [WIDTH-1:0] wd0,
    input wire [WIDTH-1:0] wd1,
    input wire rd_early_en,         // simulation check only: an instruction issues now
    input wire [AB-1:0] ra1_early,
    input wire [AB-1:0] ra2_early,
    output wire [WIDTH-1:0] rd1_0,
    output wire [WIDTH-1:0] rd1_1,
    output wire [WIDTH-1:0] rd2_0,
    output wire [WIDTH-1:0] rd2_1
);
    (* ram_style = "block", no_rw_check *) reg [2*WIDTH-1:0] m1 [0:(1 << AB) - 1];
    (* ram_style = "block", no_rw_check *) reg [2*WIDTH-1:0] m2 [0:(1 << AB) - 1];
    reg [2*WIDTH-1:0] q1, q2;
    always @(posedge clk) begin
        if (we[0]) m1[wa][WIDTH-1:0] <= wd0;
        if (we[1]) m1[wa][2*WIDTH-1:WIDTH] <= wd1;
        q1 <= m1[ra1_early];
    end
    always @(posedge clk) begin
        if (we[0]) m2[wa][WIDTH-1:0] <= wd0;
        if (we[1]) m2[wa][2*WIDTH-1:WIDTH] <= wd1;
        q2 <= m2[ra2_early];
    end
    assign {rd1_1, rd1_0} = q1;
    assign {rd2_1, rd2_0} = q2;
`ifndef SYNTHESIS
    always @(posedge clk)
        if (rd_early_en && (|we) && (wa == ra1_early || wa == ra2_early))
            $display("RF_BRAM_HAZARD (shared) t=%0t wa=%0d", $time, wa);
`endif
endmodule
