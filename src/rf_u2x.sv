`default_nettype none
// One lane's integers and F registers in one file (core_pipe_wide RF2X = 2): 32 bits, two dual port block RAMs on clk2,
// twice clk (rising edges together). An operand is an integer or an F register, never both, so one read a port is enough.
// The edge shared with clk reads both operands (one a port); the writes wait in registers and go in at the edge between:
// one through each port. Same cycles as rf_shared; no bypass.
// All addresses have the file's half in their top bit: 0 integers, 1 F. (Either write port writes both; never the same register at a time.)
module rf_u2x #(
    parameter R3 = 0,               // 1 (SWAP): a third register through port A at the shared edge, in a cycle that writes nothing there
    parameter SWAP = 0,             // 1: rf_2x's: reads at the edge between, from addresses the core holds in registers (ra1_q, ra2_q), writes at the shared edge
    parameter AB = 7                // address bits of one half, up to 9
) (
    input wire clk, input wire clk2,
    input wire mid,                 // the next clk2 edge is the one between
    input wire wei, input wire [AB:0] wai, input wire [31:0] wdi,
    input wire wef, input wire [AB:0] waf, input wire [31:0] wdf,
    input wire [AB:0] ra1_early, input wire [AB:0] ra2_early,
    input wire [AB:0] ra1_q, input wire [AB:0] ra2_q,           // SWAP: the same a clk later
    input wire [AB:0] wai_q, input wire [AB:0] waf_q,           // SWAP: wai, waf a clk later
    input wire r3_r, input wire r3_g,       // R3: wai_q is read at the next shared edge; a clk later: rd3 takes it at the edge between, else 0
    output wire [31:0] rd3,                 // there from that edge to the next one of its kind
    output wire [31:0] rd1, output wire [31:0] rd2
);
`ifdef TG_GOWIN
    reg wi, wf; reg [AB:0] ai, af; reg [31:0] di, df;
`ifdef TG_BIG
    if (SWAP) begin : w1 always @(posedge clk) begin wi <= wei; ai <= wai; di <= wdi; wf <= wef; af <= waf; df <= wdf; end end
    else begin : w0 always @(posedge clk2) if (!mid) begin wi <= wei; ai <= wai; di <= wdi; wf <= wef; af <= waf; df <= wdf; end end
    wire rdn = (SWAP != 0) ? mid : !mid;         // this clk2 edge reads
    wire [9:0] a = 10'(!rdn ? (SWAP != 0 ? wai_q : ai) : (SWAP != 0) ? ra1_q : ra1_early), b = 10'(!rdn ? (SWAP != 0 ? waf_q : af) : (SWAP != 0) ? ra2_q : ra2_early);
`else
    always @(posedge clk) begin wi <= wei; ai <= wai; di <= wdi; wf <= wef; af <= waf; df <= wdf; end
    reg wi2, wf2; reg [AB:0] ai2, af2; reg [31:0] di2, df2;       // what they take at the shared edge is not used
    always @(posedge clk2) begin wi2 <= wi; ai2 <= ai; di2 <= di; wf2 <= wf; af2 <= af; df2 <= df; end
    wire [9:0] a = 10'(!mid ? ai2 : ra1_q), b = 10'(!mid ? af2 : ra2_q);
`endif
`ifdef TG_BIG
    if (R3 != 0) begin : t
        reg [31:0] c; always @(posedge clk2) if (mid) begin if (!r3_g) c <= '0; else c <= rd1; end
        assign rd3 = c;
    end else begin : nt assign rd3 = '0; end
`endif
    for (genvar i = 0; i < 2; i = i + 1) begin : m
        DPB #(.READ_MODE0(1'b0), .READ_MODE1(1'b0), .WRITE_MODE0(2'b00), .WRITE_MODE1(2'b00), .BIT_WIDTH_0(16), .BIT_WIDTH_1(16),
              .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
`ifdef TG_BIG
            .DOA(rd1[16*i +: 16]), .DOB(rd2[16*i +: 16]), .CLKA(clk2), .CLKB(clk2), .CEA(rdn || wi || (R3 != 0 && r3_r)), .CEB(rdn || wf), .OCEA(1'b1), .OCEB(1'b1),
            .RESETA(1'b0), .RESETB(1'b0), .WREA(!rdn && wi), .WREB(!rdn && wf), .ADA({a, 4'b0011}), .ADB({b, 4'b0011}),
            .BLKSELA(3'b000), .BLKSELB(3'b000), .DIA(di[16*i +: 16]), .DIB(df[16*i +: 16]));
`else
            .DOA(rd1[16*i +: 16]), .DOB(rd2[16*i +: 16]), .CLKA(clk2), .CLKB(clk2), .CEA(mid || wi2), .CEB(mid || wf2), .OCEA(1'b1), .OCEB(1'b1),
            .RESETA(1'b0), .RESETB(1'b0), .WREA(!mid && wi2), .WREB(!mid && wf2), .ADA({a, 4'b0011}), .ADB({b, 4'b0011}),
            .BLKSELA(3'b000), .BLKSELB(3'b000), .DIA(di2[16*i +: 16]), .DIB(df2[16*i +: 16]));
`endif
    end
`else
    reg [31:0] m [0:(2 << AB) - 1]; reg [31:0] q1, q2;
    if (R3 != 0) begin : t reg [31:0] q3, c; always @(posedge clk) begin q3 <= m[wai]; c <= r3_r ? q3 : '0; end assign rd3 = c; end else begin : nt assign rd3 = '0; end
    always @(posedge clk) begin
        q1 <= m[ra1_early]; q2 <= m[ra2_early];
        if (wei) m[wai] <= wdi;
        if (wef) m[waf] <= wdf;
    end
    assign rd1 = q1; assign rd2 = q2;
`endif
endmodule

`ifndef TG_BIG
// clk2's edges: mid = the next one is the one between two of clk (as rf_mid in core_pipe_wide.sv)
module clk_mid (input wire clk, input wire clk2, output reg mid);
    reg tg = 1'b0, tg2 = 1'b0;
    initial mid = 1'b0;
    always @(posedge clk) tg <= !tg;
    wire tg_a /* synthesis syn_keep = 1 */ = ~tg, tg_b /* synthesis syn_keep = 1 */ = ~tg_a;
    always @(posedge clk2) begin tg2 <= tg_b; mid <= tg_b == tg2; end
endmodule

// a value that is there only up to the edge between, kept until the next one. It must not change at the shared edge, where registers on clk take it:
// the two clocks come over trees of their own, and the timing report takes them for equal (a placement with 0.41 ns of hold there drew wrong pictures)
module cap_mid #(parameter N = 32) (input wire clk2, input wire mid, input wire [N-1:0] d, output wire [N-1:0] q);
`ifdef TG_GOWIN
    reg [N-1:0] cap /* synthesis syn_preserve = 1 */;
    always @(posedge clk2) if (mid) cap <= d;
    assign q = cap;
`else
    assign q = d;
`endif
endmodule

// The constants of the triangles, 512 words, two read in a cycle from one block RAM: q, the word at ra, is there from the shared edge to the
// edge between (take it with cap_mid), then q2, the one before it, to the end. full: words uw(0) .. uw(15) of slots 0 .. 3 are a row (raster.sv).
// The model: both for the whole cycle.
module cmem_2r (
    input wire clk, input wire clk2,
    input wire we, input wire [8:0] wa, input wire [31:0] wd,
    input wire full, input wire [8:0] ra,
    output wire [31:0] q, output wire [31:0] q2
);
    wire [8:0] prev = (full && ra[4:0] == 5'b11100) ? {ra[8:7], ra[6:5] - 2'd1, 5'b11111} : {ra[8:5], ra[4:0] - 5'd1};
`ifdef TG_GOWIN
    wire mid; clk_mid u_mid (.clk(clk), .clk2(clk2), .mid(mid));
    reg [8:0] cmem2x_a;
    always @(posedge clk) cmem2x_a <= prev;
    wire [31:0] o; assign q = o; assign q2 = o;
    wire [8:0] adb = mid ? cmem2x_a : ra;
    SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(32), .BIT_WIDTH_1(32), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) cmem2x_r (
        .DO(o), .DI(wd), .ADA({wa, 5'b01111}), .ADB({adb, 5'b00000}), .CLKA(clk), .CLKB(clk2), .CEA(we), .CEB(1'b1), .OCE(1'b0),
        .RESETA(1'b0), .RESETB(1'b0), .BLKSELA(3'b000), .BLKSELB(3'b000));
`else
    reg [31:0] m [0:511]; reg [31:0] r, r2;
    always @(posedge clk) begin if (we) m[wa] <= wd; r <= m[ra]; r2 <= m[prev]; end
    assign q = r; assign q2 = r2;
`endif
endmodule

`endif
// a LUT4 named as such: synthesis leaves it alone; the simulator works it out from its number
module lut4n #(parameter [15:0] INIT = 16'h0000) (input wire [3:0] i, output wire f);
`ifdef VERILATOR
    assign f = INIT[i];
`else
    LUT4 #(.INIT(INIT)) l (.F(f), .I0(i[0]), .I1(i[1]), .I2(i[2]), .I3(i[3]));
`endif
endmodule
