`default_nettype none
`timescale 1ns/1ns

// FP16 + reduced FP32 ("FP32-18") lane ALU, one shared datapath.
//
// FP32-18 keeps the FP32 bit layout (1 sign, 8 exponent, 23 fraction bits) but only
// the top 17 fraction bits take part: the low 6 are ignored on input and written as 0.
// With the hidden bit that is an 18-bit significand, so a product fits one 18x18 multiplier.
//
// > Operands are unpacked into one internal form (sign, exponent biased like FP32,
//   18-bit significand). FP16 goes through it with its exponent rebiased and its
//   significand padded with zeros, then is rounded once, at FP16's own position.
// > The 18x18 multiplier is shared by FMUL (both formats) and the 16-bit integer MUL.
// > Conversions (int16 -> float, float -> int16, FP16 <-> FP32-18) reuse the adder's
//   normalize-and-round stage.
// > Subnormals are flushed to zero (inputs and results). RNE=1 rounds to nearest even.
// > HAS32=0 builds the same unit for FP16 only (internal significand 11 bits, 11x11 / 16x16 multiplier).
//
// Inputs: op = tiny-gpu opcode (integer ops unchanged, 0xA FADD, 0xB FSUB, 0xC FMUL,
// 0xD FCMP, 0xE FCVT), fmt = 0 FP16 / 1 FP32-18, sub = FCVT kind
// (0 int16 -> float, 1 float -> int16 toward zero, 2 float -> the other format).
// 16-bit values sit in out[15:0]; FP32-18 values use all 32 bits (a register pair).
module alu32f #(
    parameter HAS32 = 1,
    parameter RNE = 1,
    parameter PIPE = 1,
    parameter INTDIV = 1,
    parameter INTOPS = 1     // 0: FP ops only (for a separate FP unit next to the integer lanes)
) (
    input  wire clk,
    input  wire en,
    input  wire [3:0] op,
    input  wire fmt,
    input  wire [1:0] sub,
    input  wire [31:0] rs,
    input  wire [31:0] rt,
    output reg  [31:0] out,
    output reg  [2:0] nzp
);
    localparam OP_CMP = 4'h2, OP_ADD = 4'h3, OP_SUB = 4'h4, OP_MUL = 4'h5, OP_DIV = 4'h6,
               OP_FADD = 4'hA, OP_FSUB = 4'hB, OP_FMUL = 4'hC, OP_FCMP = 4'hD, OP_FCVT = 4'hE;
    localparam MW = HAS32 ? 17 : 10;    // stored fraction bits inside the unit
    localparam SW = MW + 1;             // significand
    localparam AW = SW + 3;             // significand + guard, round, sticky
    localparam BIAS = HAS32 ? 127 : 15;
    localparam MULW = (SW > 16) ? SW : 16;

    wire f32 = HAS32 && fmt;

    // ------------------------------------------------------------------
    // unpack
    // ------------------------------------------------------------------
    function automatic [9:0] u_e(input [31:0] x, input f);      // biased by BIAS
        if (f) u_e = {2'b00, x[30:23]};
        else   u_e = {5'b0, x[14:10]} - 10'd15 + 10'(BIAS);
    endfunction
    function automatic [SW-1:0] u_sig(input [31:0] x, input f);
        if (f) u_sig = {1'b1, x[22:22-MW+1]};
        else   u_sig = {1'b1, x[9:0], {(MW-10){1'b0}}};
    endfunction
    function automatic u_s(input [31:0] x, input f);   u_s = f ? x[31] : x[15]; endfunction
    function automatic u_zero(input [31:0] x, input f); u_zero = f ? (x[30:23] == 0) : (x[14:10] == 0); endfunction
    function automatic u_inf(input [31:0] x, input f);
        u_inf = f ? (x[30:23] == 8'hFF && x[22:0] == 0) : (x[14:10] == 5'h1F && x[9:0] == 0);
    endfunction
    function automatic u_nan(input [31:0] x, input f);
        u_nan = f ? (x[30:23] == 8'hFF && x[22:0] != 0) : (x[14:10] == 5'h1F && x[9:0] != 0);
    endfunction
    // ordering key of the magnitude (zero = 0)
    function automatic [9+SW-1:0] key(input [31:0] x, input f);
        key = u_zero(x, f) ? '0 : {u_e(x, f)[8:0], u_sig(x, f)};
    endfunction

    function automatic [4:0] lzc16(input [15:0] x);
        lzc16 = 5'd16;
        for (int i = 0; i < 16; i = i + 1) if (x[i]) lzc16 = 5'(15 - i);
    endfunction
    function automatic [4:0] lzcA(input [AW-1:0] x);
        lzcA = 5'(AW);
        for (int i = 0; i < AW; i = i + 1) if (x[i]) lzcA = 5'(AW - 1 - i);
    endfunction

    // ------------------------------------------------------------------
    // stage 1
    // ------------------------------------------------------------------
    wire is_fadd = (op == OP_FADD) || (op == OP_FSUB);
    wire is_fmul = (op == OP_FMUL);
    wire is_cvtf = (op == OP_FCVT) && (sub != 2'd1);       // result is a float

    // ---- adder (also carries the conversions)
    wire bsub = (op == OP_FSUB);
    wire [9+SW-1:0] ka = key(rs, f32), kb = key(rt, f32);
    wire swap = kb > ka;
    wire [31:0] xx = swap ? rt : rs, yy = swap ? rs : rt;
    wire sx = u_s(xx, f32) ^ (swap & bsub);
    wire sy = u_s(yy, f32) ^ (!swap & bsub);
    wire [9:0] ex = u_e(xx, f32), ey = u_e(yy, f32);
    wire zx = u_zero(xx, f32), zy = u_zero(yy, f32);
    wire [9:0] dd = ex - ey;
    wire [4:0] dc = (dd > 10'(AW)) ? 5'(AW) : dd[4:0];
    wire [2*AW-1:0] tt = {u_sig(yy, f32), 3'b000, {AW{1'b0}}} >> dc;
    wire [AW-1:0] my_al = zy ? '0 : {tt[2*AW-1:AW+1], tt[AW] | (|tt[AW-1:0])};
    wire [AW-1:0] mx_al = zx ? '0 : {u_sig(xx, f32), 3'b000};
    wire a_nan = u_nan(rs, f32) || u_nan(rt, f32) ||
                 (u_inf(rs, f32) && u_inf(rt, f32) && ((u_s(rs, f32) ^ u_s(rt, f32)) != bsub));
    wire a_inf = u_inf(rs, f32) || u_inf(rt, f32);

    // ---- conversions into the adder's second stage
    reg c_s, c_nan, c_inf, c_zero;
    reg [9:0] c_e;
    reg [AW-1:0] c_n;
    reg [15:0] f2i;
    always @(*) begin
        reg [15:0] a;
        reg [4:0] lz;
        reg [31:0] tmp;
        reg signed [10:0] e;
        reg [SW+15:0] v;
        c_s = 0; c_nan = 0; c_inf = 0; c_zero = 0; c_e = 0; c_n = 0;
        if (sub == 2'd0) begin                       // int16 -> float
            a = rs[15] ? -rs[15:0] : rs[15:0];
            lz = lzc16(a);
            tmp = {a << lz, 16'd0};
            c_s = rs[15];
            c_zero = (a == 0);
            c_e = 10'(BIAS + 15) - {5'd0, lz};
            c_n = {tmp[31:32-AW+1], |tmp[32-AW:0]};
        end else begin                               // float -> other format (exact widening or rounding)
            c_s = u_s(rs, f32);
            c_nan = u_nan(rs, f32);
            c_inf = u_inf(rs, f32);
            c_zero = u_zero(rs, f32);
            c_e = u_e(rs, f32);
            c_n = {u_sig(rs, f32), 3'b000};
        end
        // float -> int16, toward zero, saturating, NaN -> 0
        e = $signed({1'b0, u_e(rs, f32)}) - $signed(11'(BIAS));
        v = {16'd0, u_sig(rs, f32)} << ((e > 0) ? e[3:0] : 4'd0);
        if (u_nan(rs, f32) || u_zero(rs, f32) || e < 0) f2i = 16'd0;
        else if (e >= 15) f2i = u_s(rs, f32) ? 16'h8000 : 16'h7FFF;
        else begin
            a = v[SW+15:MW];
            f2i = u_s(rs, f32) ? -a : a;
        end
    end

    // ---- multiplier (FMUL of both formats and integer MUL share it)
    wire [MULW-1:0] ma = (is_fmul || !INTOPS) ? MULW'(u_sig(rs, f32)) : MULW'(rs[15:0]);
    wire [MULW-1:0] mb = (is_fmul || !INTOPS) ? MULW'(u_sig(rt, f32)) : MULW'(rt[15:0]);
    wire [2*MULW-1:0] prod = ma * mb;
    wire [9:0] m_e = u_e(rs, f32) + u_e(rt, f32) - 10'(BIAS);
    wire m_s = u_s(rs, f32) ^ u_s(rt, f32);
    wire m_zin = u_zero(rs, f32) || u_zero(rt, f32);
    wire m_nan = u_nan(rs, f32) || u_nan(rt, f32) || ((u_inf(rs, f32) || u_inf(rt, f32)) && m_zin);
    wire m_inf = u_inf(rs, f32) || u_inf(rt, f32);

    // ---- compares
    wire signed [15:0] srs = rs[15:0], srt = rt[15:0];
    wire [2:0] icmp = {srs > srt, rs[15:0] == rt[15:0], srs < srt};
    wire za = u_zero(rs, f32), zb = u_zero(rt, f32);
    wire f_eq = (za && zb) || (u_s(rs, f32) == u_s(rt, f32) && ka == kb);
    wire f_lt = (u_s(rs, f32) != u_s(rt, f32)) ? (u_s(rs, f32) && !(za && zb)) :
                (u_s(rs, f32) ? (ka > kb) : (ka < kb));
    wire f_un = u_nan(rs, f32) || u_nan(rt, f32);
    wire [2:0] fcmp = f_un ? 3'b000 : {!f_eq && !f_lt, f_eq, f_lt};

    // ---- integer results
    reg [15:0] ires;
    always @(*) begin
        if (!INTOPS) ires = f2i;
        else case (op)
            OP_ADD:  ires = rs[15:0] + rt[15:0];
            OP_SUB:  ires = rs[15:0] - rt[15:0];
            OP_MUL:  ires = prod[15:0];
            OP_DIV:  ires = INTDIV ? rs[15:0] / rt[15:0] : 16'd0;
            OP_FCVT: ires = f2i;
            default: ires = 16'd0;
        endcase
    end

    // what goes into the adder's second stage
    wire        p_cvt = is_cvtf;
    wire        p_s   = p_cvt ? c_s : sx;
    wire [9:0]  p_e   = p_cvt ? c_e : ex;
    wire [AW-1:0] p_mx = p_cvt ? (c_zero ? '0 : c_n) : mx_al;
    wire [AW-1:0] p_my = p_cvt ? '0 : my_al;
    wire        p_sub = p_cvt ? 1'b0 : (sx ^ sy);
    wire        p_nan = p_cvt ? c_nan : a_nan;
    wire        p_inf = p_cvt ? c_inf : a_inf;
    wire        p_zs  = p_cvt ? c_s : (sx & sy);          // sign of an exact zero
    wire        o_fmt = (op == OP_FCVT && sub == 2'd2) ? !f32 : f32;

    // ------------------------------------------------------------------
    // stage register
    // ------------------------------------------------------------------
    localparam W = 3 + 1 + 16 + 3 + 1 + 10 + AW + AW + 1 + 1 + 1 + 1 + 1 + 10 + 2*MULW + 1 + 1 + 1 + 1;
    wire [W-1:0] s1 = {is_fadd, is_fmul, p_cvt, o_fmt, ires, (op == OP_FCMP || !INTOPS) ? fcmp : icmp,
                       p_s, p_e, p_mx, p_my, p_sub, p_nan, p_inf, p_zs, m_s, m_e, prod, m_zin, m_nan, m_inf, 1'b0};
    reg [W-1:0] q;
    generate
        if (PIPE) begin : g_pipe
            always @(posedge clk) if (en) q <= s1;
        end else begin : g_comb
            always @(*) q = s1;
        end
    endgenerate
    wire q_fadd, q_fmul, q_cvt, q_fmt, q_s, q_sub, q_nan, q_inf, q_zs, q_ms, q_mzin, q_mnan, q_minf, q_unused;
    wire [15:0] q_ires; wire [2:0] q_nzp; wire [9:0] q_e, q_me;
    wire [AW-1:0] q_mx, q_my; wire [2*MULW-1:0] q_prod;
    assign {q_fadd, q_fmul, q_cvt, q_fmt, q_ires, q_nzp, q_s, q_e, q_mx, q_my, q_sub, q_nan, q_inf, q_zs,
            q_ms, q_me, q_prod, q_mzin, q_mnan, q_minf, q_unused} = q;

    // ------------------------------------------------------------------
    // stage 2
    // ------------------------------------------------------------------
    // round and pack the internal number (s, e, n) into FP16 or FP32-18; n[AW-1] is the leading 1
    function automatic [31:0] pack(input f, input s, input [9:0] e, input [AW-1:0] n);
        reg signed [10:0] E;
        reg inc;
        reg [24:0] r32;
        reg [14:0] r16;
        if (f) begin
            E = $signed({1'b0, e});
            if (E < 1) pack = {s, 31'd0};
            else if (E >= 255) pack = {s, 31'h7F800000};
            else begin
                inc = RNE ? (n[2] & ((n[1] | n[0]) | n[3])) : 1'b0;
                r32 = {E[7:0], n[AW-2:3]} + 25'(inc);
                pack = {s, r32[24:0], 6'd0};
            end
        end else begin
            E = $signed({1'b0, e}) - $signed(11'(BIAS - 15));
            if (E < 1) pack = {16'd0, s, 15'd0};
            else if (E >= 31) pack = {16'd0, s, 15'h7C00};
            else begin
                inc = RNE ? (n[AW-12] & ((|n[AW-13:0]) | n[AW-11])) : 1'b0;
                r16 = {E[4:0], n[AW-2:AW-11]} + 15'(inc);
                pack = {16'd0, s, r16};
            end
        end
    endfunction

    reg [31:0] fres;
    always @(*) begin
        reg [AW:0] sum;
        reg [AW-1:0] n;
        reg [4:0] lz;
        reg [9:0] e;
        reg hi;
        reg [2*SW-1:0] pp;
        if (q_fmul) begin
            pp = q_prod[2*SW-1:0];
            hi = pp[2*SW-1];
            if (!hi) pp = pp << 1;
            n = {pp[2*SW-1:2*SW-AW+1], |pp[2*SW-AW:0]};
            e = q_me + {9'd0, hi};
            if (q_mnan) fres = q_fmt ? 32'h7FC00000 : 32'h00007E00;
            else if (q_minf) fres = q_fmt ? {q_ms, 31'h7F800000} : {16'd0, q_ms, 15'h7C00};
            else if (q_mzin || e[9]) fres = q_fmt ? {q_ms, 31'd0} : {16'd0, q_ms, 15'd0};   // e[9]: deep underflow
            else fres = pack(q_fmt, q_ms, e, n);
        end else begin
            sum = q_sub ? ({1'b0, q_mx} - {1'b0, q_my}) : ({1'b0, q_mx} + {1'b0, q_my});
            if (sum[AW]) begin
                n = {sum[AW:2], sum[1] | sum[0]};
                e = q_e + 10'd1;
            end else begin
                lz = lzcA(sum[AW-1:0]);
                n = sum[AW-1:0] << lz;
                e = q_e - {5'd0, lz};
            end
            if (q_nan) fres = q_fmt ? 32'h7FC00000 : 32'h00007E00;
            else if (q_inf) fres = q_fmt ? {q_s, 31'h7F800000} : {16'd0, q_s, 15'h7C00};
            else if (sum == 0) fres = q_fmt ? {q_zs, 31'd0} : {16'd0, q_zs, 15'd0};
            else if (e[9]) fres = q_fmt ? {q_s, 31'd0} : {16'd0, q_s, 15'd0};
            else fres = pack(q_fmt, q_s, e, n);
        end
    end

    always @(posedge clk) begin
        if (en) begin
            out <= (q_fadd || q_fmul || q_cvt) ? fres : {16'd0, q_ires};
            nzp <= q_nzp;
        end
    end
endmodule
