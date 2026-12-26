`default_nettype none
`timescale 1ns/1ns

// y = a + b, or a - b with sub: one carry chain. With TG_ADDSUB (the Gowin builds) it is left as a
// tg_addsub cell that syn/tg_map.v maps to an ALU chain in its add / subtract mode (no LUTs beside it).
module addsub #(
    parameter W = 16
) (
    input wire [W-1:0] a,
    input wire [W-1:0] b,
    input wire sub,
    output wire [W-1:0] y
);
`ifdef TG_ADDSUB
    tg_addsub #(.W(W)) u (.a(a), .b(b), .sub(sub), .y(y));
`else
    assign y = sub ? a - b : a + b;
`endif
endmodule
