module tb (input wire clk, input wire [2:0] fn, input wire [31:0] x, output wire [31:0] y, output wire [31:0] yr);
    sfu s (.clk(clk), .fn(fn), .x(x), .y(y)); reg [31:0] x1, x2, x3; wire [31:0] r; always @(posedge clk) begin x1 <= x; x2 <= x1; x3 <= x2; end
    wire [9:0] q; frcp_tab t (.clk(clk), .a(x3[16+6-:7]), .q(q), .b(7'd0), .qb());
    frcp #(.TABREG(1), .XREG(1)) f (.clk(clk), .fmt(1'b1), .x(x3), .r0_in(q), .y(r)); assign yr = r;
endmodule
