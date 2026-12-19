`default_nettype none
`timescale 1ns/1ns

// Register file for one thread of one warp: DEPTH x WIDTH, one write port,
// two asynchronous read ports. Marked for distributed (LUT) RAM so it lands in
// Gowin SSRAM (RAM16SDP4) and leaves BSRAM free for caches / shared textures.
// LUT RAM has no reset: kernels must write a register before reading it.
module regfile_lutram #(
    parameter WIDTH = 16,
    parameter DEPTH = 32
) (
    input wire clk,
    input wire we,
    input wire [$clog2(DEPTH)-1:0] wa,
    input wire [WIDTH-1:0] wd,
    input wire [$clog2(DEPTH)-1:0] ra1,
    output wire [WIDTH-1:0] rd1,
    input wire [$clog2(DEPTH)-1:0] ra2,
    output wire [WIDTH-1:0] rd2
);
    (* ram_style = "distributed" *) reg [WIDTH-1:0] mem [0:DEPTH-1];
    always @(posedge clk) if (we) mem[wa] <= wd;
    assign rd1 = mem[ra1];
    assign rd2 = mem[ra2];
endmodule
