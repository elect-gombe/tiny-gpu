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
