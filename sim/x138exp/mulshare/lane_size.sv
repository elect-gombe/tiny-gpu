// one lane: what stands round the integer and the FP multiplier (fc67c59), and three ways to have one. V: 0 as now, 1 FP goes to the integer one in EXEC + 1,
// 2 the same, both taken in registers at the DSP first (the integer result a cycle later), 3 integers on the FP one in passes. Two lanes' worth of control is not counted
(* blackbox *) module dsp2736(input [26:0] a, input [35:0] b, output [62:0] y); endmodule
(* blackbox *) module dsp12(input [11:0] a, input [11:0] b, output [23:0] y); endmodule
(* blackbox *) module dspa(input [26:0] a, input [17:0] b, input [47:0] c, output [47:0] y); endmodule
module lane #(parameter V = 0)(input clk, input [31:0] rs, rt, input g_i, g_shl, g_shr, kpl, kp0, kp32, kp16, input [1:0] ps, input go,
  input [31:0] frs, frt, fc, input fma, input fm /* an FMUL's operands are in frs_q */, input [31:0] x, output reg [31:0] r, output reg [35:0] fp, output [63:0] fo);
  reg [31:0] frs_q, frt_q, fc_q; reg fma_q; always @(posedge clk) begin frs_q <= frs; frt_q <= frt; fc_q <= fc; fma_q <= fma; end assign fo = {frs_q, frt_q};
  wire [31:0] fb = fma_q ? fc_q : frt_q; wire [17:0] sa = {1'b1, frs_q[22:6]}, sb = {1'b1, fb[22:6]};
  reg [4:0] n; reg [7:0] q; reg [3:0] o4; reg [31:0] mb; integer k;
  wire sr = g_shr, sr1 = rt[4] && g_i;
  always @(*) begin
    n = {rt[4] && g_i, rt[3:0]}; if (g_shr) n = 5'd16 - {1'b0, n[3:0]};
    q = {7'd0, (g_shl || g_shr)} << n[4:2]; o4 = 4'd1 << n[1:0];
    for (k = 0; k < 32; k = k + 1) mb[k] = (o4[k % 4] && q[k / 4]) || rt[k] && !(g_shl || g_shr);
  end
  generate if (V <= 2) begin : a
    wire [62:0] y; wire [23:0] y2; wire [31:0] da, db; wire [47:0] p;
    wire [47:0] pq; wire [5:0] c;
    if (V == 0) begin : v0
      assign da = rs, db = mb; wire [47:0] d; dspa m (.a({9'd0, sb}), .b({1'b0, sa[16:0]}), .c({13'd0, sb & {18{sa[17]}}, 17'd0}), .y(d)); always @(posedge clk) fp <= d[35:0];
    end else if (V == 1) begin : v1
      assign da = fm ? {14'd0, sa} : rs, db = fm ? {14'd0, sb} : mb; always @(posedge clk) fp <= y[35:0];
    end else begin : v2      // the operands of what starts: at the same time, so go to the DSP's own input registers (the blackbox has them: not counted)
      wire [31:0] fbn = fma ? fc : frt; assign da = fm ? {14'd0, 1'b1, frs[22:6]} : rs, db = fm ? {14'd0, 1'b1, fbn[22:6]} : mb; always @(posedge clk) fp <= y[35:0];
    end
    dsp2736 m (.a({1'b0, db[25:0]}), .b({4'd0, da}), .y(y)); dsp12 m2 (.a({6'd0, da[5:0]}), .b({6'd0, db[31:26]}), .y(y2));
    assign p = {y[47:32], y[31:26] + y2[5:0], y[25:0]};
    if (V == 2) begin : cq reg [5:0] z; always @(posedge clk) z <= {kpl, kp0, kp32, kp16, sr, sr1}; assign c = z; end else begin : cn assign c = {kpl, kp0, kp32, kp16, sr, sr1}; end
    always @(posedge clk) r <= x | {(p[31:16] & {16{c[5]}}) | (p[47:32] & {16{c[1] && !c[0]}}), (p[15:0] & {16{c[4]}}) | (p[47:32] & {16{c[1] && c[0]}}) | (p[31:16] & {16{c[2] || (c[1] && !c[0])}})};
  end else begin : b
    // passes: shift: a_lo * 2^m, a_hi * 2^m + (the first >> 16); MUL: lo * lo, hi * lo + (>> 16), lo * hi + that; MULHU: lo * lo, hi * lo + (>> 16), lo * hi + that, hi * hi + (>> 16)
    reg [31:0] a, b; reg [5:0] z; reg iv; reg [3:0] ph; reg hw; wire [47:0] y; reg [47:0] yq; reg [15:0] lo;
    wire [4:0] m = g_shr ? 5'd16 - {1'b0, rt[3:0]} : {1'b0, rt[3:0]}; reg [16:0] oh; integer j;
    always @(*) for (j = 0; j < 17; j = j + 1) oh[j] = m == j;
    always @(posedge clk) begin iv <= go; if (go) begin a <= rs; b <= (g_shl || g_shr) ? {16'd0, oh[15:0]} : rt; hw <= g_shr && oh[16]; z <= {kpl, kp0, kp32, kp16, sr, sr1}; end end
    // ps: {the high half of a, of b} in this pass
    wire [17:0] ia = fm ? sa : {2'b00, ps[1] ? a[31:16] : a[15:0]}, ib = fm ? sb : {1'b0, hw, ps[0] ? b[31:16] : b[15:0]};
    wire cs = ps[1] && !ps[0] || (ps[1] && ps[0]);      // the sum so far moves down by 16 before these
    wire [47:0] c = fm ? {13'd0, sb, 17'd0} : ps == 2'b00 ? 48'd0 : cs ? {16'd0, yq[47:16]} : yq;
    dspa d (.a({9'd0, ib}), .b({1'b0, ia[16:0]}), .c(c), .y(y));
    always @(posedge clk) begin yq <= y; fp <= y[35:0]; if (ps == 2'b00) lo <= y[15:0]; end
    wire [47:0] p = {yq[31:0], lo};
    always @(posedge clk) r <= x | {(p[31:16] & {16{z[5]}}) | (p[47:32] & {16{z[1] && !z[0]}}), (p[15:0] & {16{z[4]}}) | (p[47:32] & {16{z[1] && z[0]}}) | (p[31:16] & {16{z[2] || (z[1] && !z[0])}})};
  end endgenerate
endmodule
module shl32(input clk, input [31:0] a, input [4:0] n, input right, output reg [31:0] y); integer i; reg [31:0] s; always @(*) begin for (i = 0; i < 32; i = i + 1) s[i] = right ? a[31-i] : a[i]; s = s << n; end always @(posedge clk) for (i = 0; i < 32; i = i + 1) y[i] <= right ? s[31-i] : s[i]; endmodule
