`default_nettype none
`timescale 1ns/1ns

// FP EXECUTION UNIT (one per core)
// > NFP lanes of alu32f (FP16 + FP32-18) serve the T threads of one warp
//   instruction in T / NFP passes, one pass per cycle.
// > The core hands an FP instruction over in its EXEC cycle (start), the same way it hands
//   LDR / STR to the LSUs, and the warp waits. The first NFP lanes enter at once; the rest
//   wait in a small operand buffer. The core must not hand over a new FP instruction
//   while busy is high (with T = 4 and NFP = 2: not in the cycle right after a start).
// > All threads' results come out together, LAT = T/NFP + 1 cycles after start,
//   with the warp number and destination register, so the core can write them back.
module fp_exec #(
    parameter T = 4,
    parameter NFP = 2,
    parameter WB = 2,
    parameter HAS32 = 1,
    parameter RW = 5           // register-number bits
) (
    input  wire clk,
    input  wire reset,

    input  wire start,
    input  wire [WB-1:0] w,
    input  wire [3:0] op,
    input  wire fmt,
    input  wire [1:0] sub,
    input  wire [RW-1:0] rd,
    input  wire [31:0] rs [T-1:0],
    input  wire [31:0] rt [T-1:0],
    output wire busy,

    output wire done,
    output wire [WB-1:0] done_w,
    output wire [3:0] done_op,
    output wire [RW-1:0] done_rd,
    output wire done_wide,           // result is FP32-18 (register pair)
    output wire [31:0] res [T-1:0],
    output wire [2:0] done_nzp       // lane 0's compare result (branches use lane 0)
);
    localparam P = T / NFP;          // passes per instruction
    localparam LAT = P + 1;          // start -> done

    // ---- operand buffer for passes 1..P-1
    reg [31:0] buf_rs [T-1:0];
    reg [31:0] buf_rt [T-1:0];
    reg [3:0] cur_op; reg cur_fmt; reg [1:0] cur_sub;
    reg [$clog2(P+1)-1:0] pass;      // pass being fed this cycle (0 = idle or start)
    always @(posedge clk) begin
        if (reset) pass <= 0;
        else if (start) pass <= (P > 1) ? 1 : 0;
        else if (pass != 0) pass <= (pass == P - 1) ? 0 : pass + 1;
        if (start) begin
            cur_op <= op; cur_fmt <= fmt; cur_sub <= sub;
            for (int l = 0; l < T; l = l + 1) begin buf_rs[l] <= rs[l]; buf_rt[l] <= rt[l]; end
        end
    end
    assign busy = (pass != 0);                       // a start now would collide

    // ---- the NFP lanes
    wire [3:0] f_op = start ? op : cur_op;
    wire f_fmt = start ? fmt : cur_fmt;
    wire [1:0] f_sub = start ? sub : cur_sub;
    wire [31:0] f_out [NFP-1:0];
    wire [2:0] f_nzp [NFP-1:0];
    genvar g;
    generate
        for (g = 0; g < NFP; g = g + 1) begin : lane
            wire [31:0] a = start ? rs[g] : buf_rs[pass * NFP + g];
            wire [31:0] b = start ? rt[g] : buf_rt[pass * NFP + g];
            alu32f #(.HAS32(HAS32), .RNE(1), .PIPE(1), .INTDIV(0), .INTOPS(0)) u (
                .clk(clk), .en(1'b1), .op(f_op), .fmt(f_fmt), .sub(f_sub),
                .rs(a), .rt(b), .out(f_out[g]), .nzp(f_nzp[g]));
        end
    endgenerate

    // ---- instruction info travels alongside: one slot per cycle of latency
    reg [LAT-1:0] v_sh;
    reg [WB-1:0] w_sh [LAT-1:0];
    reg [3:0] op_sh [LAT-1:0];
    reg [RW-1:0] rd_sh [LAT-1:0];
    reg wide_sh [LAT-1:0];
    always @(posedge clk) begin
        if (reset) v_sh <= 0;
        else v_sh <= {v_sh[LAT-2:0], start};
        w_sh[0] <= w; op_sh[0] <= op; rd_sh[0] <= rd;
        wide_sh[0] <= (op == 4'hE) ? ((sub == 2'd2) ? !fmt : (sub == 2'd0 ? fmt : 1'b0)) : (fmt && op != 4'hD);
        for (int i = 1; i < LAT; i = i + 1) begin
            w_sh[i] <= w_sh[i-1]; op_sh[i] <= op_sh[i-1]; rd_sh[i] <= rd_sh[i-1]; wide_sh[i] <= wide_sh[i-1];
        end
    end

    // ---- collect each pass's results; the last pass comes straight from the lanes
    reg [31:0] r_buf [T-1:0];
    reg [2:0] nzp0;
    reg [$clog2(P+1)-1:0] opass;     // pass whose results are on f_out this cycle
    always @(posedge clk) begin
        if (reset) opass <= 0;
        else if (v_sh[1]) opass <= (P > 2) ? 1 : 0;      // pass 1 results come the cycle after pass 0's
        else if (opass != 0) opass <= (opass == P - 2) ? 0 : opass + 1;
    end
    wire out_pass0 = v_sh[1];                            // pass 0 results valid now
    always @(posedge clk) begin
        for (int gg = 0; gg < NFP; gg = gg + 1) begin
            if (out_pass0) r_buf[gg] <= f_out[gg];
            else if (opass != 0) r_buf[opass * NFP + gg] <= f_out[gg];
        end
        if (out_pass0) nzp0 <= f_nzp[0];
    end
    generate
        for (g = 0; g < T; g = g + 1) begin : outs
            if (g >= (P - 1) * NFP) begin : direct
                assign res[g] = f_out[g - (P - 1) * NFP];
            end else begin : buffered
                assign res[g] = r_buf[g];
            end
        end
    endgenerate
    assign done = v_sh[LAT-1];
    assign done_w = w_sh[LAT-1];
    assign done_op = op_sh[LAT-1];
    assign done_rd = rd_sh[LAT-1];
    assign done_wide = wide_sh[LAT-1];
    assign done_nzp = (P > 1) ? nzp0 : f_nzp[0];
endmodule
