`default_nettype none
// Board wrapper for timing one lane ALU: operands come from a shift register fed by one pin,
// all outputs are folded into one register. Only for place-and-route Fmax estimates.
module alu_top #(
    parameter KIND = 32,     // 32: alu32f, 16: alu16f
    parameter HAS32 = 1, parameter FP = 1, parameter DENORM = 0, parameter RNE = 1,
    parameter PIPE = 1, parameter INTDIV = 1
) (
    input wire clk,
    input wire btn_reset,
    input wire btn_start,
    output reg led_done
);
    reg [71:0] sr;
    always @(posedge clk) sr <= {sr[70:0], btn_start ^ btn_reset};
    reg [71:0] in_q;
    always @(posedge clk) in_q <= sr;
    wire [31:0] out; wire [2:0] nzp;
    generate
        if (KIND == 32) begin : g32
            alu32f #(.HAS32(HAS32), .RNE(RNE), .PIPE(PIPE), .INTDIV(INTDIV)) u (
                .clk(clk), .en(1'b1), .op(in_q[71:68]), .fmt(in_q[67]), .sub(in_q[65:64]),
                .rs(in_q[63:32]), .rt(in_q[31:0]), .out(out), .nzp(nzp));
        end else begin : g16
            wire [15:0] o16;
            alu16f #(.FP(FP), .DENORM(DENORM), .RNE(RNE), .PIPE(PIPE), .INTDIV(INTDIV)) u (
                .clk(clk), .en(1'b1), .op(in_q[71:68]), .sel(in_q[64]),
                .rs(in_q[47:32]), .rt(in_q[15:0]), .out(o16), .nzp(nzp));
            assign out = {16'd0, o16};
        end
    endgenerate
    always @(posedge clk) led_done <= ^{out, nzp};
endmodule
