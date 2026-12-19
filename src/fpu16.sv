`default_nettype none
`timescale 1ns/1ns

// FP16 (IEEE 754 binary16: 1 sign, 5 exponent, 10 fraction bits) for the tiny-gpu lanes.
//
// alu16f is one lane's 16-bit ALU: the integer ops of the 16-bit core plus
//   FADD, FSUB, FMUL, FCMP (sets NZP) and FCVT (int16 <-> fp16).
// > The FP16 multiply uses the same hardware multiplier as the integer MUL:
//   the 11-bit significands are fed into the 16x16 multiplier, so FP costs no extra DSP.
// > Two stages (PIPE=1): stage 1 unpacks, aligns the adder inputs and multiplies;
//   stage 2 normalizes and rounds. PIPE=0 puts everything in one stage.
// > DENORM=1 handles subnormal inputs and outputs as IEEE does.
//   DENORM=0 flushes them to zero (inputs and results), like most GPU fast paths.
// > RNE=1 rounds to nearest even (IEEE default). RNE=0 truncates.
// > NaN results are the canonical quiet NaN 0x7E00. Infinities follow IEEE.
//
// Opcodes (instruction[15:12]): the integer ones are tiny-gpu's.
//   0x3 ADD  0x4 SUB  0x5 MUL  0x6 DIV  0x2 CMP
//   0xA FADD 0xB FSUB 0xC FMUL 0xD FCMP 0xE FCVT (sel=0: int16 -> fp16, sel=1: fp16 -> int16, truncating)
module alu16f #(
    parameter FP = 1,
    parameter DENORM = 0,
    parameter RNE = 1,
    parameter PIPE = 1,
    parameter INTDIV = 1
) (
    input  wire clk,
    input  wire en,
    input  wire [3:0] op,
    input  wire sel,             // FCVT direction
    input  wire [15:0] rs,
    input  wire [15:0] rt,
    output reg  [15:0] out,
    output reg  [2:0] nzp        // {positive, zero, negative} of rs - rt (CMP / FCMP)
);
    localparam OP_CMP = 4'h2, OP_ADD = 4'h3, OP_SUB = 4'h4, OP_MUL = 4'h5, OP_DIV = 4'h6,
               OP_FADD = 4'hA, OP_FSUB = 4'hB, OP_FMUL = 4'hC, OP_FCMP = 4'hD, OP_FCVT = 4'hE;
    localparam QNAN = 16'h7E00;

    // ------------------------------------------------------------------
    // helpers
    // ------------------------------------------------------------------
    function automatic [4:0] lzc16(input [15:0] x);
        lzc16 = 5'd16;
        for (int i = 0; i < 16; i = i + 1) if (x[i]) lzc16 = 5'(15 - i);
    endfunction
    function automatic [4:0] lzc22(input [21:0] x);
        lzc22 = 5'd22;
        for (int i = 0; i < 22; i = i + 1) if (x[i]) lzc22 = 5'(21 - i);
    endfunction

    // significand with hidden bit, subnormals flushed when DENORM = 0
    function automatic [10:0] sig(input [15:0] x);
        if (x[14:10] == 5'd0) sig = DENORM ? {1'b0, x[9:0]} : 11'd0;
        else sig = {1'b1, x[9:0]};
    endfunction
    function automatic [4:0] expo(input [15:0] x);    // effective exponent (subnormals use 1)
        expo = (x[14:10] == 5'd0) ? 5'd1 : x[14:10];
    endfunction
    function automatic isnan(input [15:0] x); isnan = (x[14:10] == 5'd31) && (x[9:0] != 0); endfunction
    function automatic isinf(input [15:0] x); isinf = (x[14:10] == 5'd31) && (x[9:0] == 0); endfunction
    function automatic [14:0] mag(input [15:0] x);    // magnitude for ordering (flushed subnormals = 0)
        mag = (!DENORM && x[14:10] == 5'd0) ? 15'd0 : x[14:0];
    endfunction

    // round and pack: e_field is the biased exponent (0 for subnormal), m has 10 fraction bits
    function automatic [15:0] pack(input s, input [4:0] e_field, input [9:0] m, input g, input st);
        reg inc;
        reg [14:0] r;
        inc = RNE ? (g & (st | m[0])) : 1'b0;
        r = {e_field, m} + inc;            // a carry moves into the exponent (and to infinity)
        pack = {s, r};
    endfunction

    // ------------------------------------------------------------------
    // stage 1
    // ------------------------------------------------------------------
    wire is_fadd = FP && ((op == OP_FADD) || (op == OP_FSUB));
    wire is_fmul = FP && (op == OP_FMUL);

    // ---- adder: order by magnitude, align the smaller one
    wire b_s = rt[15] ^ (op == OP_FSUB);
    wire swap = mag(rt) > mag(rs);
    wire [15:0] ax = swap ? {b_s, rt[14:0]} : rs;
    wire [15:0] ay = swap ? rs : {b_s, rt[14:0]};
    wire [4:0] add_ex = expo(ax);
    wire [4:0] add_d  = expo(ax) - expo(ay);
    wire [3:0] add_dc = (add_d > 5'd15) ? 4'd15 : add_d[3:0];
    wire [27:0] add_t = {sig(ay), 3'b000, 14'd0} >> add_dc;
    wire [13:0] add_mx = {sig(ax), 3'b000};
    wire [13:0] add_my = {add_t[27:15], add_t[14] | (|add_t[13:0])};   // sticky in the LSB
    wire add_sub = ax[15] ^ ay[15];
    wire add_nan = isnan(rs) || isnan(rt) || (isinf(rs) && isinf(rt) && ((rs[15] ^ rt[15]) != (op == OP_FSUB)));
    wire add_inf = isinf(rs) || isinf(rt);

    // ---- multiplier: shared between MUL (16x16) and FMUL (11x11)
    wire [15:0] mul_a = is_fmul ? {5'd0, sig(rs)} : rs;
    wire [15:0] mul_b = is_fmul ? {5'd0, sig(rt)} : rt;
    wire [31:0] prod = mul_a * mul_b;
    wire [5:0]  mul_es = expo(rs) + expo(rt);
    wire mul_s = rs[15] ^ rt[15];
    wire mul_zero_in = (sig(rs) == 0 && !isinf(rs) && !isnan(rs)) || (sig(rt) == 0 && !isinf(rt) && !isnan(rt));
    wire mul_nan = isnan(rs) || isnan(rt) || ((isinf(rs) || isinf(rt)) && mul_zero_in);
    wire mul_inf = isinf(rs) || isinf(rt);

    // ---- compares
    wire signed [15:0] srs = rs, srt = rt;
    wire [2:0] icmp = {srs > srt, rs == rt, srs < srt};
    wire fz_a = (mag(rs) == 0), fz_b = (mag(rt) == 0);
    wire f_eq = (fz_a && fz_b) || (rs == rt);
    wire f_lt = (rs[15] != rt[15]) ? (rs[15] && !(fz_a && fz_b)) :
                (rs[15] ? (mag(rs) > mag(rt)) : (mag(rs) < mag(rt)));
    wire f_un = isnan(rs) || isnan(rt);
    wire [2:0] fcmp = f_un ? 3'b000 : {!f_eq && !f_lt, f_eq, f_lt};

    // ---- conversions (single stage, they are small)
    reg [15:0] cvt;
    always @(*) begin
        reg [15:0] a;
        reg [4:0] lz;
        reg [15:0] n;
        reg signed [6:0] e;
        reg [25:0] v;
        if (!sel) begin
            // int16 -> fp16
            a = rs[15] ? -rs : rs;
            lz = lzc16(a);
            n = a << lz;
            cvt = (a == 0) ? 16'd0 : pack(rs[15], 5'd30 - lz, n[14:5], n[4], |n[3:0]);
        end else begin
            // fp16 -> int16, toward zero, saturating; NaN -> 0
            e = $signed({2'b00, rs[14:10]}) - 7'sd15;
            v = {15'd0, sig(rs)} << ((e > 0) ? e[3:0] : 4'd0);
            if (isnan(rs)) cvt = 16'd0;
            else if (e < 0) cvt = 16'd0;
            else if (e >= 15) cvt = rs[15] ? 16'h8000 : 16'h7FFF;
            else begin
                a = v[25:10];
                cvt = rs[15] ? -a : a;
            end
        end
    end

    // ---- integer results that need no second stage
    reg [15:0] ires;
    always @(*) begin
        case (op)
            OP_ADD:  ires = rs + rt;
            OP_SUB:  ires = rs - rt;
            OP_MUL:  ires = prod[15:0];
            OP_DIV:  ires = INTDIV ? rs / rt : 16'd0;
            OP_FCVT: ires = FP ? cvt : 16'd0;
            default: ires = 16'd0;
        endcase
    end
    wire [2:0] nzp1 = (FP && op == OP_FCMP) ? fcmp : icmp;

    // ------------------------------------------------------------------
    // stage register (PIPE = 1) or wires (PIPE = 0)
    // ------------------------------------------------------------------
    localparam W = 1 + 1 + 16 + 3 + 5 + 14 + 14 + 1 + 1 + 1 + 1 + 22 + 6 + 1 + 1 + 1 + 1;
    wire [W-1:0] s1 = {is_fadd, is_fmul, ires, nzp1, add_ex, add_mx, add_my, add_sub, ax[15],
                       add_nan, add_inf, prod[21:0], mul_es, mul_s, mul_zero_in, mul_nan, mul_inf};
    reg  [W-1:0] s1_q;
    generate
        if (PIPE) begin : g_pipe
            always @(posedge clk) if (en) s1_q <= s1;
        end else begin : g_comb
            always @(*) s1_q = s1;
        end
    endgenerate
    wire q_fadd, q_fmul, q_add_sub, q_add_s, q_add_nan, q_add_inf, q_mul_s, q_mul_zero, q_mul_nan, q_mul_inf;
    wire [15:0] q_ires; wire [2:0] q_nzp; wire [4:0] q_add_ex; wire [13:0] q_add_mx, q_add_my;
    wire [21:0] q_prod; wire [5:0] q_mul_es;
    assign {q_fadd, q_fmul, q_ires, q_nzp, q_add_ex, q_add_mx, q_add_my, q_add_sub, q_add_s,
            q_add_nan, q_add_inf, q_prod, q_mul_es, q_mul_s, q_mul_zero, q_mul_nan, q_mul_inf} = s1_q;

    // ------------------------------------------------------------------
    // stage 2: adder normalize + round
    // ------------------------------------------------------------------
    reg [15:0] fadd_res;
    always @(*) begin
        reg [14:0] sum;
        reg [13:0] n;
        reg [4:0] lz, sh;
        reg [5:0] e;
        reg [4:0] ef;
        sum = q_add_sub ? ({1'b0, q_add_mx} - {1'b0, q_add_my}) : ({1'b0, q_add_mx} + {1'b0, q_add_my});
        if (sum[14]) begin
            n = {sum[14:2], sum[1] | sum[0]};
            e = {1'b0, q_add_ex} + 6'd1;
        end else begin
            lz = lzc16({sum[13:0], 2'b11});
            if (DENORM) sh = (lz > q_add_ex - 5'd1) ? q_add_ex - 5'd1 : lz;
            else sh = lz;
            n = sum[13:0] << sh;
            e = {1'b0, q_add_ex} - {1'b0, sh};
        end
        ef = n[13] ? e[4:0] : 5'd0;
        if (q_add_nan) fadd_res = QNAN;
        else if (q_add_inf) fadd_res = {q_add_s, 15'h7C00};
        else if (sum == 0) fadd_res = {q_add_s & !q_add_sub, 15'd0};
        else if (!DENORM && (!n[13] || e == 0 || e[5])) fadd_res = {q_add_s, 15'd0};  // flush
        else if (e >= 6'd31) fadd_res = {q_add_s, 15'h7C00};
        else fadd_res = pack(q_add_s, ef, n[12:3], n[2], n[1] | n[0]);
    end

    // ------------------------------------------------------------------
    // stage 2: multiplier normalize + round
    // ------------------------------------------------------------------
    reg [15:0] fmul_res;
    always @(*) begin
        reg [4:0] lz;
        reg [21:0] pn;
        reg signed [7:0] e;
        reg [5:0] r;
        reg [43:0] q;
        reg [21:0] x;
        reg st_x;
        lz = DENORM ? lzc22(q_prod) : (q_prod[21] ? 5'd0 : 5'd1);
        pn = q_prod << lz;
        e = $signed({2'b00, q_mul_es}) - 8'sd14 - $signed({3'b000, lz});
        if (DENORM && e < 1) begin
            r = (e < -8'sd22) ? 6'd23 : 6'(1 - e);
            q = {pn, 22'd0} >> r;
            x = q[43:22];
            st_x = |q[21:0];
        end else begin
            x = pn;
            st_x = 1'b0;
        end
        if (q_mul_nan) fmul_res = QNAN;
        else if (q_mul_inf) fmul_res = {q_mul_s, 15'h7C00};
        else if (q_mul_zero || q_prod == 0) fmul_res = {q_mul_s, 15'd0};
        else if (!DENORM && e < 1) fmul_res = {q_mul_s, 15'd0};                  // flush
        else if (e >= 31) fmul_res = {q_mul_s, 15'h7C00};
        else fmul_res = pack(q_mul_s, (e >= 1) ? e[4:0] : 5'd0, x[20:11], x[10], (|x[9:0]) | st_x);
    end

    always @(posedge clk) begin
        if (en) begin
            out <= q_fadd ? fadd_res : (q_fmul ? fmul_res : q_ires);
            nzp <= q_nzp;
        end
    end
endmodule
