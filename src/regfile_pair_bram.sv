`default_nettype none
`timescale 1ns/1ns

// regfile_pair with read ports in block RAM instead of LUT RAM (same ports and behaviour,
// plus the early read addresses).
// > Each BSRAM read port is one 16 x 2*WIDTH memory, row r = {R(2r+1), R(2r)}, written with
//   half-word enables (one SDPX9B, no LUTs). A port not in BSRAM stays in LUT RAM.
// > BSRAM reads are synchronous: ra1_early / ra2_early are the addresses ra1 / ra2 will hold
//   in the next cycle (the instruction being issued), so rd1 / rd2 come out in the same cycle
//   as with the LUT RAM. A write in the cycle the early address is taken is not seen; the
//   core never does that (a warp's write-back clears inflight, and it issues the cycle after),
//   and the simulation checks it with rd_early_en.
module regfile_pair_bram #(
    parameter WIDTH = 16,
    parameter DEPTH = 32,
    parameter RS_BRAM = 1,    // read port 1 in BSRAM
    parameter RT_BRAM = 1     // read port 2 in BSRAM
) (
    input wire clk,
    input wire we,
    input wire wide,
    input wire [$clog2(DEPTH)-1:0] wa,
    input wire [WIDTH-1:0] wd,
    input wire [WIDTH-1:0] wd_hi,
    input wire rd_early_en,                       // simulation check only: this warp issues now
    input wire [$clog2(DEPTH)-1:0] ra1_early,
    input wire [$clog2(DEPTH)-1:0] ra2_early,
    input wire [$clog2(DEPTH)-1:0] ra1,
    output wire [WIDTH-1:0] rd1,
    output wire [WIDTH-1:0] rd1_hi,
    input wire [$clog2(DEPTH)-1:0] ra2,
    output wire [WIDTH-1:0] rd2,
    output wire [WIDTH-1:0] rd2_hi
);
    localparam AB = $clog2(DEPTH) - 1;
    wire [AB-1:0] wrow = wa[AB:1];
    wire we_lo = we && (wide || !wa[0]);
    wire we_hi = we && (wide || wa[0]);
    wire [WIDTH-1:0] whi = wide ? wd_hi : wd;

    // LUT RAM banks, only for the ports left out of BSRAM
    wire [WIDTH-1:0] e1, o1, e2, o2;
    generate if (!RS_BRAM || !RT_BRAM) begin : lut
        (* ram_style = "distributed" *) reg [WIDTH-1:0] even [0:DEPTH/2-1];
        (* ram_style = "distributed" *) reg [WIDTH-1:0] odd  [0:DEPTH/2-1];
        always @(posedge clk) begin
            if (we_lo) even[wrow] <= wd;
            if (we_hi) odd[wrow]  <= whi;
        end
        if (!RS_BRAM) begin : p1
            assign e1 = even[ra1[AB:1]];
            assign o1 = odd[ra1[AB:1]];
        end
        if (!RT_BRAM) begin : p2
            assign e2 = even[ra2[AB:1]];
            assign o2 = odd[ra2[AB:1]];
        end
    end endgenerate

    generate if (RS_BRAM) begin : b1
        (* ram_style = "block", no_rw_check *) reg [2*WIDTH-1:0] m [0:DEPTH/2-1];
        reg [2*WIDTH-1:0] q;
        always @(posedge clk) begin
            if (we_lo) m[wrow][WIDTH-1:0] <= wd;
            if (we_hi) m[wrow][2*WIDTH-1:WIDTH] <= whi;
            q <= m[ra1_early[AB:1]];
        end
        assign e1 = q[WIDTH-1:0];
        assign o1 = q[2*WIDTH-1:WIDTH];
    end endgenerate

    generate if (RT_BRAM) begin : b2
        (* ram_style = "block", no_rw_check *) reg [2*WIDTH-1:0] m [0:DEPTH/2-1];
        reg [2*WIDTH-1:0] q;
        always @(posedge clk) begin
            if (we_lo) m[wrow][WIDTH-1:0] <= wd;
            if (we_hi) m[wrow][2*WIDTH-1:WIDTH] <= whi;
            q <= m[ra2_early[AB:1]];
        end
        assign e2 = q[WIDTH-1:0];
        assign o2 = q[2*WIDTH-1:WIDTH];
    end endgenerate

`ifndef SYNTHESIS
    always @(posedge clk)
        if (rd_early_en && (we_lo || we_hi) &&
            ((RS_BRAM && wrow == ra1_early[AB:1]) || (RT_BRAM && wrow == ra2_early[AB:1])))
            $display("RF_BRAM_HAZARD t=%0t wa=%0d ra1=%0d ra2=%0d", $time, wa, ra1_early, ra2_early);
`endif

    assign rd1 = ra1[0] ? o1 : e1;
    assign rd2 = ra2[0] ? o2 : e2;
    assign rd1_hi = o1;
    assign rd2_hi = o2;
endmodule
