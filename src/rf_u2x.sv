`default_nettype none
// One lane's integers and F registers in one file (core_pipe_wide RF2X = 2): 32 bits, two dual port block RAMs on clk2,
// twice clk (rising edges together). An operand is an integer or an F register, never both, so one read a port is enough.
// The edge between reads both operands (one a port), from addresses the core holds in registers; the writes wait in registers and go in at the shared edge
// (from registers on clk2, which took them at the edge between: from clk's straight into the block RAM there was 0.04 ns of hold left between two clock trees, now 0.27):
// one through port A (wei), one through port B (wef), never both to one register. Same cycles as rf_shared; no bypass.
// Addresses have the file's half in their top bit: 0 integers, 1 F.
module rf_u2x #(
    parameter AB = 7                // address bits of one half, up to 9
) (
    input wire clk, input wire clk2,
    input wire mid,                 // the next clk2 edge is the one between
    input wire wei, input wire [AB:0] wai, input wire [31:0] wdi,
    input wire wef, input wire [AB:0] waf, input wire [31:0] wdf,
    input wire [AB:0] ra1_early, input wire [AB:0] ra2_early,
    input wire [AB:0] ra1_q, input wire [AB:0] ra2_q,           // the same a clk later
    output wire [31:0] rd1, output wire [31:0] rd2
);
`ifdef TG_GOWIN
    reg wi, wf; reg [AB:0] ai, af; reg [31:0] di, df;
    always @(posedge clk) begin wi <= wei; ai <= wai; di <= wdi; wf <= wef; af <= waf; df <= wdf; end
    reg wi2, wf2; reg [AB:0] ai2, af2; reg [31:0] di2, df2;       // what they take at the shared edge is not used
    always @(posedge clk2) begin wi2 <= wi; ai2 <= ai; di2 <= di; wf2 <= wf; af2 <= af; df2 <= df; end
    wire [9:0] a = 10'(!mid ? ai2 : ra1_q), b = 10'(!mid ? af2 : ra2_q);
    for (genvar i = 0; i < 2; i = i + 1) begin : m
        DPB #(.READ_MODE0(1'b0), .READ_MODE1(1'b0), .WRITE_MODE0(2'b00), .WRITE_MODE1(2'b00), .BIT_WIDTH_0(16), .BIT_WIDTH_1(16),
              .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
            .DOA(rd1[16*i +: 16]), .DOB(rd2[16*i +: 16]), .CLKA(clk2), .CLKB(clk2), .CEA(mid || wi2), .CEB(mid || wf2), .OCEA(1'b1), .OCEB(1'b1),
            .RESETA(1'b0), .RESETB(1'b0), .WREA(!mid && wi2), .WREB(!mid && wf2), .ADA({a, 4'b0011}), .ADB({b, 4'b0011}),
            .BLKSELA(3'b000), .BLKSELB(3'b000), .DIA(di2[16*i +: 16]), .DIB(df2[16*i +: 16]));
    end
`else
    reg [31:0] m [0:(2 << AB) - 1]; reg [31:0] q1, q2;
    always @(posedge clk) begin
        q1 <= m[ra1_early]; q2 <= m[ra2_early];
        if (wei) m[wai] <= wdi;
        if (wef) m[waf] <= wdf;
    end
    assign rd1 = q1; assign rd2 = q2;
`endif
endmodule