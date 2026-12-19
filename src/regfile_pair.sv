`default_nettype none
`timescale 1ns/1ns

// Register file for one thread of one warp, split into an even and an odd bank
// (DEPTH/2 x WIDTH each, LUT RAM) so that a register pair {R(n+1), R(n)}, n even,
// reads and writes in one go. Same LUT RAM as regfile_lutram.sv: each bank has
// one write port and two read ports.
// > rd1 / rd2: the register named by ra1 / ra2. rd1_hi / rd2_hi: the odd register of its pair.
// > wide = 1 writes wd to R(wa) and wd_hi to R(wa+1) (wa even).
module regfile_pair #(
    parameter WIDTH = 16,
    parameter DEPTH = 32
) (
    input wire clk,
    input wire we,
    input wire wide,
    input wire [$clog2(DEPTH)-1:0] wa,
    input wire [WIDTH-1:0] wd,
    input wire [WIDTH-1:0] wd_hi,
    input wire [$clog2(DEPTH)-1:0] ra1,
    output wire [WIDTH-1:0] rd1,
    output wire [WIDTH-1:0] rd1_hi,
    input wire [$clog2(DEPTH)-1:0] ra2,
    output wire [WIDTH-1:0] rd2,
    output wire [WIDTH-1:0] rd2_hi
);
    localparam AB = $clog2(DEPTH) - 1;
    (* ram_style = "distributed" *) reg [WIDTH-1:0] even [0:DEPTH/2-1];
    (* ram_style = "distributed" *) reg [WIDTH-1:0] odd  [0:DEPTH/2-1];
    wire [AB-1:0] wrow = wa[AB:1];
    always @(posedge clk) begin
        if (we && (wide || !wa[0])) even[wrow] <= wd;
        if (we && (wide || wa[0]))  odd[wrow]  <= wide ? wd_hi : wd;
    end
    wire [WIDTH-1:0] e1 = even[ra1[AB:1]], o1 = odd[ra1[AB:1]];
    wire [WIDTH-1:0] e2 = even[ra2[AB:1]], o2 = odd[ra2[AB:1]];
    assign rd1 = ra1[0] ? o1 : e1;
    assign rd2 = ra2[0] ? o2 : e2;
    assign rd1_hi = o1;
    assign rd2_hi = o2;
endmodule
