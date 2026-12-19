`default_nettype none
// Board-level wrapper for the raster build, used for place & route timing: raster_system
// (gpu + shader ROM + texture init + command player) and a stand-in scan-out that reads the
// colour buffer continuously and folds it into led_x so nothing is optimised away.
module fpga_raster #(
    parameter WARPS_PER_CORE = 4,
    parameter FP_LANES = 2,
    parameter FP32 = 1,
    parameter HAS_DIV = 1,
    parameter LOGIC = 1,
    parameter DCH = 4,
    parameter BANKED = 1,
    parameter PROG_HEX = "prog.hex",
    parameter CMD_HEX = "cmd.hex",
    parameter TEX_HEX = "tex.hex"
) (
    input wire clk,
    input wire btn_reset,
    input wire btn_start,
    output wire led_done,
    output wire led_x
);
    reg [13:0] fb_a;
    wire [15:0] fb_d;
    reg fold;
    wire x;
    always @(posedge clk) begin
        fb_a <= (fb_a == 14'd12287) ? 14'd0 : fb_a + 14'd1;
        fold <= fold ^ (^fb_d);
    end
    assign led_x = fold ^ x;
    raster_system #(.WARPS_PER_CORE(WARPS_PER_CORE), .FP_LANES(FP_LANES), .FP32(FP32),
        .HAS_DIV(HAS_DIV), .LOGIC(LOGIC), .DCH(DCH), .BANKED(BANKED),
        .PROG_HEX(PROG_HEX), .CMD_HEX(CMD_HEX), .TEX_HEX(TEX_HEX)) sys (
        .clk(clk), .btn_reset(btn_reset), .btn_start(btn_start), .led_done(led_done),
        .led_x(x), .fb_clk(clk), .fb_a(fb_a), .fb_d(fb_d));
endmodule
