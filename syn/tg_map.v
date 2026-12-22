// techmap for src/addsub.sv: an ALU chain whose mode bit is sub (a - b = a + ~b + 1)
module tg_addsub (a, b, sub, y);
    parameter W = 16;
    input [W-1:0] a, b;
    input sub;
    output [W-1:0] y;
    wire [W-1:0] x, co;
    \$alu #(.A_SIGNED(0), .B_SIGNED(0), .A_WIDTH(W), .B_WIDTH(W), .Y_WIDTH(W))
        u (.A(a), .B(b), .BI(sub), .CI(sub), .X(x), .Y(y), .CO(co));
endmodule
