// one bank: what LD2 adds (the neighbour's word, a register and a choice at the register file's port for 16 lanes)
module ld2_one(input clk, input [127:0] q, input [1:0] r3, input [15:0] en, input ph, input [511:0] first, output [511:0] o);
  wire [31:0] w0 = r3[0] ? q[31:0] : q[63:32], w1 = r3[0] ? q[95:64] : q[127:96], w = r3[1] ? w1 : w0;
  genvar c; generate for (c = 0; c < 16; c = c + 1) begin : l reg [31:0] r; always @(posedge clk) if (en[c]) r <= w; assign o[32*c +: 32] = ph ? r : first[32*c +: 32]; end endgenerate
endmodule
// and ST2: the second words' rows (8), Q's register, the chosen lane's (one bit a lane), its register, the way to the four RAMs
module st2_one(input clk, input [511:0] d, input [2:0] wa, ra, input [3:0] qe, input [15:0] so, input ld, input [31:0] std, input [3:0] m2, output [127:0] o);
  wire [511:0] q; genvar c; generate for (c = 0; c < 16; c = c + 1) begin : l reg [31:0] m [0:7]; always @(posedge clk) m[wa] <= d[32*c +: 32]; reg [31:0] r; always @(posedge clk) if (qe[c/4]) r <= m[ra]; assign q[32*c +: 32] = r; end endgenerate
  reg [31:0] w, x; integer i; always @(*) begin w = 0; for (i = 0; i < 16; i = i + 1) w = w | (q[32*i +: 32] & {32{so[i]}}); end always @(posedge clk) if (ld) x <= w;
  generate for (c = 0; c < 4; c = c + 1) begin : g assign o[32*c +: 32] = m2[c] ? x : std; end endgenerate
endmodule
