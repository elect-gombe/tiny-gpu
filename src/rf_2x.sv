`default_nettype none
// One lane's register file for all warps, one write and two reads a cycle like rf_shared, in half its block RAMs:
// 16 bits a block RAM (dual port), which runs on clk2, twice clk (rising edges together).
// The edge shared with clk reads both operands (one a port); the write waits in registers and goes in at the edge between.
// Same cycles as rf_shared: a write in cycle t is seen by the reads of cycle t + 1; neither has a bypass.
// The addresses come from logic on clk and are taken at the shared edge only, the outputs change there only: two clk2 periods
// each way (x138.sdc).
module rf_2x #(
    parameter WIDTH = 16,
`ifdef TG_BIG
    parameter SWAP = 0,             // 1: reads at the edge between, from addresses the core holds in registers (ra1_q, ra2_q), writes at the shared edge. As many cycles for the instructions; the choice of the
                                    // warp and the way over the chip are in two cycles then, the read data has half a cycle, and no path needs a multicycle exception
`endif
    parameter AB = 8                // address bits, up to 10
) (
    input wire clk, input wire clk2,
    input wire mid,                 // the next clk2 edge is the one between
    input wire we, input wire [AB-1:0] wa, input wire [WIDTH-1:0] wd,
    input wire rd_early_en,         // simulation check only: an instruction issues now
    input wire [AB-1:0] ra1_early, input wire [AB-1:0] ra2_early,
`ifdef TG_BIG
    input wire [AB-1:0] ra1_q, input wire [AB-1:0] ra2_q,       // SWAP: the same a clk later
`endif
    output wire [WIDTH-1:0] rd1, output wire [WIDTH-1:0] rd2
);
`ifdef TG_GOWIN
    localparam N = (WIDTH + 15) / 16;
    reg we_r; reg [AB-1:0] wa_r; reg [WIDTH-1:0] wd_r;
`ifdef TG_BIG
    if (SWAP) begin : w1 always @(posedge clk) begin we_r <= we; wa_r <= wa; wd_r <= wd; end end
    else begin : w0 always @(posedge clk2) if (!mid) begin we_r <= we; wa_r <= wa; wd_r <= wd; end end
    wire rdn = (SWAP != 0) ? mid : !mid;         // this clk2 edge reads
    wire [9:0] a = 10'(!rdn ? wa_r : (SWAP != 0) ? ra1_q : ra1_early), b = 10'((SWAP != 0) ? ra2_q : ra2_early);
    wire cea = rdn || we_r, wea = !rdn && we_r, ceb = rdn;
`else
    always @(posedge clk2) if (!mid) begin we_r <= we; wa_r <= wa; wd_r <= wd; end
    wire [9:0] a = 10'(mid ? wa_r : ra1_early), b = 10'(ra2_early);
    wire cea = !mid || we_r, wea = mid && we_r, ceb = !mid;
`endif
    wire [16*N-1:0] qa, qb;
    wire [16*N-1:0] d; assign d = wd_r;
    assign rd1 = qa[WIDTH-1:0]; assign rd2 = qb[WIDTH-1:0];
    for (genvar i = 0; i < N; i = i + 1) begin : m
        DPB #(.READ_MODE0(1'b0), .READ_MODE1(1'b0), .WRITE_MODE0(2'b00), .WRITE_MODE1(2'b00), .BIT_WIDTH_0(16), .BIT_WIDTH_1(16),
              .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
            .DOA(qa[16*i +: 16]), .DOB(qb[16*i +: 16]), .CLKA(clk2), .CLKB(clk2), .CEA(cea), .CEB(ceb), .OCEA(1'b1), .OCEB(1'b1),
            .RESETA(1'b0), .RESETB(1'b0), .WREA(wea), .WREB(1'b0), .ADA({a, 4'b0011}), .ADB({b, 4'b0011}),
            .BLKSELA(3'b000), .BLKSELB(3'b000), .DIA(d[16*i +: 16]), .DIB(16'd0));
    end
`else
    rf_shared #(.WIDTH(WIDTH), .AB(AB)) m (.clk(clk), .we(we), .wa(wa), .wd(wd), .rd_early_en(rd_early_en),
        .ra1_early(ra1_early), .ra2_early(ra2_early), .rd1(rd1), .rd2(rd2));
`endif
endmodule
