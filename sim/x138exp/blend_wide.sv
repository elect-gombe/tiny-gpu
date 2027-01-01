`default_nettype none
module bl #(parameter W = 8, C = 4, A = 5) (input wire clk, input wire [C*W-1:0] s, sb, d, input wire [A-1:0] a, input wire add, on, output reg [C*W-1:0] o);
    // (s w + d (2^A - w) + half) >> A for each colour, in two cycles like blend_a / blend_b
    wire [A:0] w = {1'b0, a} + (A+1)'(a[A-1]); reg [A:0] wq; reg [W+A:0] pw [C-1:0]; wire [C*W-1:0] y;
    always @(posedge clk) begin wq <= add ? (A+1)'(1 << A) : (A+1)'(1 << A) - w; o <= on ? y : sb; end
    for (genvar i = 0; i < C; i = i + 1) begin : c
        always @(posedge clk) pw[i] <= (W+A+1)'(s[W*i +: W] * w) + (W+A+1)'(1 << (A-1));
        wire [W+A+1:0] t = (W+A+2)'(d[W*i +: W] * wq) + (W+A+2)'(pw[i]); assign y[W*i +: W] = |t[W+A+1:W+A] ? {W{1'b1}} : t[A +: W];
    end
endmodule
