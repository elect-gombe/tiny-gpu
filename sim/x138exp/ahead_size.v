// what the look-ahead adds (one bank): part 1 in the core, part 2 in the cache. AW = 27 address bits
module ahead1_part(input clk, input [431:0] a, input [15:0] en, s2en, input [3:0] h, output reg [26:0] na, output reg [3:0] l, output nsv, input w);
  wire [26:0] x [3:0]; genvar c; generate for (c = 0; c < 4; c = c + 1) begin : g wire [26:0] y0 = a[27*(4*c) +: 27], y1 = a[27*(4*c+1) +: 27], y2 = a[27*(4*c+2) +: 27], y3 = a[27*(4*c+3) +: 27]; assign x[c] = h[1] ? (h[0] ? y3 : y2) : (h[0] ? y1 : y0); end endgenerate
  always @(posedge clk) na <= h[3] ? (h[2] ? x[3] : x[2]) : (h[2] ? x[1] : x[0]);
  integer i; always @(posedge clk) for (i = 0; i < 16; i = i + 1) if (s2en[i]) l <= i;
  wire f = na[26] | na[22]; assign nsv = !f && (na[17:16] == 2 || na[17:15] == 1 || (w && na[17:15] == 7));
endmodule
module ahead2_part(input clk, input [431:0] a, input [15:0] en, input [26:0] na, output reg [3:0] l, output reg d);
  reg [15:0] nm; integer i; always @(posedge clk) for (i = 0; i < 16; i = i + 1) nm[i] <= en[i] && a[27*i +: 27] != na;
  reg [3:0] n; always @(*) begin n = 0; for (i = 15; i >= 0; i = i - 1) if (nm[i]) n = i; end always @(posedge clk) begin l <= n; d <= |nm; end
endmodule
