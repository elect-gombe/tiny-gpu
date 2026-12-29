`default_nettype none
`timescale 1ns/1ns

// Block RAM with one write port that has an enable per half, and one read port (registered, the old word when
// both use one address: callers avoid that). Yosys maps the plain form to an SDPX9B with byte enables; Gowin's
// own synthesis does not infer them, so with TG_GOWIN (syn/gowin/run.sh RTL=1) the primitive is named here.
module ram_be2 #(
    parameter W = 16,               // bits of a half
    parameter AB = 9
) (
    input wire clk,
    input wire [1:0] we,
    input wire [AB-1:0] wa,
    input wire [2*W-1:0] wd,
    input wire [AB-1:0] ra,
    output wire [2*W-1:0] q
);
`ifdef TG_GOWIN
`ifndef TG_BIG
    if (AB <= 9) begin : g9         // one block RAM: 512 words of up to 36 bits
`endif
    wire [35:0] d, o;               // W <= 18, AB <= 9
    wire [8:0] a9, b9;
    assign a9 = wa; assign b9 = ra;
    assign d[17:0] = wd[W-1:0]; assign d[35:18] = wd[2*W-1:W];
    assign q = {o[18+W-1:18], o[W-1:0]};
    SDPX9B #(.READ_MODE(1'b0), .BIT_WIDTH_0(36), .BIT_WIDTH_1(36), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
        .DO(o), .DI(d), .BLKSELA(3'b000), .BLKSELB(3'b000), .ADA({a9, 1'b0, {2{we[1]}}, {2{we[0]}}}), .ADB({b9, 5'b00000}),
        .CLKA(clk), .CLKB(clk), .CEA(|we), .CEB(1'b1), .OCE(1'b1),
`ifdef TG_GW5A
        .RESET(1'b0));              // (the Arora V parts have one reset here)
`else
        .RESETA(1'b0), .RESETB(1'b0));
`endif
`ifndef TG_BIG
        if (W > 18) begin : bad  ram_be2_too_large stop (); end
    end else begin : gn             // W <= 16: a half in one block RAM of 1024 x 16 (AB = 10), or in two of 2048 x 8 (AB = 11)
        localparam BW = (AB == 10) ? 16 : 8;
        wire [31:0] d = {16'(wd[2*W-1:W]), 16'(wd[W-1:0])}; wire [31:0] o;
        wire [13:0] aa = (AB == 10) ? {wa[9:0], 4'b0011} : {wa, 3'b000}, ab = (AB == 10) ? {ra[9:0], 4'b0000} : {ra, 3'b000};
        assign q = {o[16+W-1:16], o[W-1:0]};
        for (genvar i = 0; i < 32 / BW; i = i + 1) begin : r
            wire [31:0] x; assign o[BW*i +: BW] = x[BW-1:0];
            SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(BW), .BIT_WIDTH_1(BW), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) m (
                .DO(x), .DI(32'(d[BW*i +: BW])), .BLKSELA(3'b000), .BLKSELB(3'b000), .ADA(aa), .ADB(ab),
                .CLKA(clk), .CLKB(clk), .CEA(we[(i * BW) / 16]), .CEB(1'b1), .OCE(1'b1),
`ifdef TG_GW5A
                .RESET(1'b0));
`else
                .RESETA(1'b0), .RESETB(1'b0));
`endif
        end
        if (AB > 11 || W > 16) begin : bad  ram_be2_too_large stop (); end      // (no such module: better an error than an address cut short)
    end
`endif
`else
    (* ram_style = "block", no_rw_check *) reg [2*W-1:0] m [0:(1 << AB) - 1];
    reg [2*W-1:0] qr;
    always @(posedge clk) begin
        if (we[0]) m[wa][W-1:0] <= wd[W-1:0];
        if (we[1]) m[wa][2*W-1:W] <= wd[2*W-1:W];
`ifdef BE_FAULT      // the GW2AR changes bits of the half that is not enabled (syn/gw2a/bram_be); here the worst case: all of them become what stands at the input
        if (AB <= 9 && ^we) m[wa] <= wd;
`endif
        qr <= m[ra];
    end
    assign q = qr;
`ifdef BE_CHECK      // the 20K: one block RAM with an enable per half must always be written whole
    always @(posedge clk) if (AB <= 9 && ^we) $display("ERROR ram_be2: only one half written, address %h, enables %b, t=%0t %m", wa, we, $time);
`endif
`endif
endmodule
