`timescale 1ns/1ns
// Vector testbench for alu32f / alu16f. Each line of vec.hex: {op, 000 fmt, 00 sub, rs[31:0], rt[31:0]}.
// Writes one line per vector to out.txt: out[31:0] nzp.
module tb;
    parameter N = 1000;
    parameter LAT = 2;
    reg clk = 0;
    reg [75:0] vec [0:N-1];
    reg [3:0] op; reg fmt; reg [1:0] sub; reg [31:0] rs, rt;
    wire [31:0] out; wire [2:0] nzp;
`ifdef ALU16
    wire [15:0] o16;
    alu16f dut (.clk(clk), .en(1'b1), .op(op), .sel(sub[0]), .rs(rs[15:0]), .rt(rt[15:0]), .out(o16), .nzp(nzp));
    assign out = {16'd0, o16};
`else
    alu32f dut (.clk(clk), .en(1'b1), .op(op), .fmt(fmt), .sub(sub), .rs(rs), .rt(rt), .out(out), .nzp(nzp));
`endif
    integer i, f;
    initial begin
        $readmemh("vec.hex", vec);
        f = $fopen("out.txt", "w");
        for (i = 0; i < N + LAT; i = i + 1) begin
            if (i < N) {op, fmt, sub, rs, rt} = {vec[i][75:72], vec[i][68], vec[i][65:64], vec[i][63:0]};
            #1 clk = 1; #1 clk = 0;
            if (i >= LAT - 1 && i - LAT + 1 < N) $fdisplay(f, "%h %b", out, nzp);
        end
        $fclose(f);
        $finish;
    end
endmodule
