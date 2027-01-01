// what LD2 adds: 16 lanes' second word from 4 banks, its register, and the choice at the register file's port; the even bank's row for the odd bank
module ld2_part(input clk, input [127:0] qa, input [31:0] s3, input [15:0] en, input ph, input [511:0] first, output [511:0] o, input db2, input [25:0] a0, a1, a2, a3, output [51:0] ar);
  genvar c; generate for (c = 0; c < 16; c = c + 1) begin : l wire [1:0] s = s3[2*c +: 2] ^ 2'd1; wire [31:0] w = qa[32*s +: 32]; reg [31:0] r; always @(posedge clk) if (en[c]) r <= w; assign o[32*c +: 32] = ph ? r : first[32*c +: 32]; end endgenerate
  assign ar = {db2 ? a2 : a3, db2 ? a0 : a1};
endmodule
// what ST2 adds: the second word's rows (4), Q's register, the way to the four banks: 16 lanes -> 4 groups' choice -> a pair of banks, then the turn
module st2_part(input clk, input [511:0] d, input [1:0] wa, ra, input [3:0] qe, input [7:0] gs, input [3:0] ps, input [1:0] lo, input dbl, input [127:0] pd, output reg [127:0] o);
  wire [511:0] q; genvar c; generate for (c = 0; c < 16; c = c + 1) begin : l reg [31:0] m [0:3]; always @(posedge clk) m[wa] <= d[32*c +: 32]; reg [31:0] r; always @(posedge clk) if (qe[c/4]) r <= m[ra]; assign q[32*c +: 32] = r; end
  for (c = 0; c < 4; c = c + 1) begin : g wire [31:0] w = q[32*(4*gs[2*c +: 2] + c) +: 32]; end
  for (c = 0; c < 2; c = c + 1) begin : p wire [1:0] s = ps[2*c +: 2]; wire [31:0] e = s == 0 ? g[0].w : s == 1 ? g[1].w : s == 2 ? g[2].w : g[3].w, f = pd[64*c +: 32];
    always @(posedge clk) begin o[64*c +: 32] <= (dbl && lo[c]) ? e : f; o[64*c + 32 +: 32] <= !dbl ? pd[64*c + 32 +: 32] : lo[c] ? f : e; end end endgenerate
endmodule
