`default_nettype none
`timescale 1ns/1ns
// TG_SHLUT: the FP unit's shifts (alignment, normalization, conversions) in LUTs, not in DSPs
`ifdef TG_SHLUT
`define TG_SHLUT_D 1
`else
`define TG_SHLUT_D 0
`endif

`ifdef TG_BIG

// 18 x 18 bits without a sign in one DSP: GW5A's multiplier is 27 x 18 with a sign, so a's top bit goes round it, through the DSP's
// own adder. (Named here: inferred from a product and a sum, Gowin's synthesis stops with an internal error, SP00019.)
module mul18u (input wire [17:0] a, input wire [17:0] b, output wire [35:0] y);
`ifdef TG_GW5A
    wire [47:0] d; assign y = d[35:0];
    MULTALU27X18 #(.C_SEL(1'b1), .ADD_SUB_0(1'b0), .ADD_SUB_1(1'b0), .CASI_SEL(1'b0), .ACC_SEL(1'b0), .A_SEL(1'b0), .P_SEL(1'b0)) m (
        .DOUT(d), .CASO(), .SOA(), .A({9'd0, b}), .B({1'b0, a[16:0]}), .C({13'd0, b & {18{a[17]}}, 17'd0}), .D(26'd0), .SIA(27'd0), .CASI(48'd0),
        .ACCSEL(1'b0), .PSEL(1'b0), .ASEL(1'b0), .PADDSUB(1'b0), .CSEL(1'b0), .CASISEL(1'b0), .ADDSUB(2'b00), .CLK(2'b00), .CE(2'b11), .RESET(2'b00));
`else
    assign y = a * b;
`endif
endmodule

// FP32-18 -> int16, toward zero, saturating, NaN -> 0 (core_pipe_wide's f2i16; the FP unit makes one NaN only, 7FC00000), the shift and the sign in one DSP: 45 LUTs, not 125.
// The 16 bits of the significand times 2^k, k = exponent - 126 = 1 .. 15, less than nothing if negative; 2^16 - 1 more then: toward zero.
module f2i16d #(parameter SHLUT = `TG_SHLUT_D, FLD = 0) (input wire [31:0] f, input wire [12:0] c, output wire [15:0] y);      // FLD: c: the field it becomes (core_pipe_wide's fkdec)
    wire [3:0] k = f[26:23] + 4'd2; wire s = f[31];
    wire lo = f[30:23] < 8'd127 || (&f[30:22]), hi = f[30:23] >= 8'd142;
    wire [15:0] p;
    generate if (FLD) begin : g_fld
        wire [3:0] sh = c[7:4] - f[26:23]; wire [15:0] m = {1'b1, f[22:8]} >> sh, fm = {{5{c[12]}}, {3{c[11]}}, {3{c[10]}}, {5{c[9]}}};
        assign p = s ? -m : m;
        wire big = f[30] && ((|f[29:27]) || f[26:23] >= c[3:0]), en = !lo && !big && !(s && c[8]), mx = !lo && big && !s, mn = !lo && big && s && !c[8];
        assign y = (p & fm & {16{en}}) | (fm & {mx && c[8] || mn, {15{mx}}});
    end else if (SHLUT) begin : g_lut
        // (sig << k) >> 16 = sig >> (16 - k), then the sign
        wire [15:0] m = {1'b1, f[22:8]} >> (5'd16 - {1'b0, k});
        assign p = s ? -m : m;
    end else begin : g_dsp
    wire [15:0] b = 16'd1 << k;
`ifdef TG_GW5A
    wire [47:0] d; assign p = d[31:16];
    MULTALU27X18 #(.C_SEL(1'b1), .DYN_ADD_SUB_0("TRUE"), .ADD_SUB_1(1'b0), .CASI_SEL(1'b0), .ACC_SEL(1'b0), .A_SEL(1'b0), .P_SEL(1'b0)) m (
        .DOUT(d), .CASO(), .SOA(), .A({11'd0, 1'b1, f[22:8]}), .B({2'b00, b}), .C({32'd0, {16{s}}}), .D(26'd0), .SIA(27'd0), .CASI(48'd0),
        .ACCSEL(1'b0), .PSEL(1'b0), .ASEL(1'b0), .PADDSUB(1'b0), .CSEL(1'b0), .CASISEL(1'b0), .ADDSUB({1'b0, s}), .CLK(2'b00), .CE(2'b11), .RESET(2'b00));
`else
    wire [31:0] u = {1'b1, f[22:8]} * b; assign p = s ? 16'(({16'd0, {16{s}}} - u) >> 16) : u[31:16];
`endif
    end endgenerate
    if (!FLD) assign y = (p & {16{!lo && !hi}}) | ({s, {15{!s}}} & {16{hi && !lo}});
endmodule
`endif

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
    parameter INTOPS = 1,    // 0: FP ops only (for a separate FP unit next to the integer lanes)
    parameter U16 = 0,       // 1: FCVT kind 0 takes rs[15:0] as unsigned when rs[16] is set
    parameter HASF2I = 1,    // 0: no FCVT kind 1 (the core converts results behind the unit)
    parameter HASCMP = 1,    // 0: no FCMP
    parameter HASMUL = 1,    // 0: no FMUL (a multiplier in front does it)
`ifdef TG_BIG
    parameter HASADD = 1,    // 0: FMUL only (that multiplier)
    parameter ONLY32 = 0,    // 1 (with HAS32): every value is FP32-18 (no FP16 format)
    parameter DSP1 = 0,      // 1 (ONLY32): a significand's top bit goes round the multipliers, which are 17 x 18 bits then (GW5A: one DSP with its adder, not two)
`else
    parameter ONLY32 = 0,    // 1 (with HAS32): every value is FP32-18 (no FP16 format)
`endif
    parameter SHLUT = `TG_SHLUT_D,   // 1: the alignment, normalization and conversion shifts in LUTs, not as DSP multiplies
    parameter FAST = 0       // 1: the same results with fewer LUTs in a row: the operands' order from a carry chain, the leading zeros from nm_oh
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

    wire f32 = HAS32 && (fmt || ONLY32);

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
    // ordering key of the magnitude
    // (a zero / subnormal's exponent is below any other's; two of those: see f_eq0, f_lt0, and the
    // adder takes both as 0, whichever is xx)
    function automatic [9+SW-2:0] key(input [31:0] x, input f);
        key = {u_e(x, f)[8:0], u_sig(x, f)[SW-2:0]};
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
    wire is_fmul = HASMUL && (op == OP_FMUL);
    wire is_cvtf = (op == OP_FCVT) && (sub != 2'd1) && !(ONLY32 && sub == 2'd2);   // result is a float
    // ONLY32: FCVT kind 2 has no format to convert to; it copies the high half (bits 31:16) to an
    // integer register instead (sign, exponent and top fraction bits, exact)

    // ---- adder (also carries the conversions)
    wire bsub = (op == OP_FSUB);
    wire [9+SW-2:0] ka = key(rs, f32), kb = key(rt, f32);
    wire swap;
    generate
        if (FAST) begin : g_swap
            wire [9+SW-1:0] kd;                            // kb > ka: the subtraction's borrow
            addsub #(.W(9 + SW)) u_cmp (.a({1'b0, ka}), .b({1'b0, kb}), .sub(1'b1), .y(kd));
            assign swap = kd[9+SW-1];
        end else begin : g_cmp
            assign swap = kb > ka;
        end
    endgenerate
    wire [31:0] xx = swap ? rt : rs, yy = swap ? rs : rt;
    wire sx = u_s(xx, f32) ^ (swap & bsub);
    wire sy = u_s(yy, f32) ^ (!swap & bsub);
    // (exponent and zero of both numbers first, then the choice: swap comes late; timing)
    wire [9:0] ea, eb; wire za0 /* synthesis syn_keep = 1 */, zb0 /* synthesis syn_keep = 1 */;
    wire [9:0] ex = swap ? eb : ea, ey = swap ? ea : eb;
    wire zx = swap ? zb0 : za0, zy = swap ? za0 : zb0;
    // (the exponents' own difference, taken both ways: which number is the larger comes later, and with equal exponents it is 0 anyway; timing)
    assign ea = u_e(rs, f32), eb = u_e(rt, f32); wire [9:0] dab = ea - eb, dba = eb - ea;
    wire [4:0] dc = dab[9] ? ((dba > 10'(AW)) ? 5'(AW) : dba[4:0]) : ((dab > 10'(AW)) ? 5'(AW) : dab[4:0]);
`ifdef SB_SIM
    wire [9:0] dd = ex - ey; always @(posedge clk) if (en && dc != ((dd > 10'(AW)) ? 5'(AW) : dd[4:0]) && !$isunknown(rs) && !$isunknown(rt)) $display("SB_ERROR t=%0t fpu dc", $time);
`endif
    wire a_nan = u_nan(rs, f32) || u_nan(rt, f32) ||
                 (u_inf(rs, f32) && u_inf(rt, f32) && ((u_s(rs, f32) ^ u_s(rt, f32)) != bsub));
    wire a_inf = u_inf(rs, f32) || u_inf(rt, f32);

    // ---- compares (from the original operands, before the split)
    wire [2:0] fcmp_a;
    assign za0 = u_zero(rs, f32), zb0 = u_zero(rt, f32);
    wire k_eq = (ka == kb);
    wire f_eq0 = (za0 && zb0) || (u_s(rs, f32) == u_s(rt, f32) && k_eq);
    // swap = |rs| < |rt|
    wire f_lt0 = !(za0 && zb0) && ((u_s(rs, f32) != u_s(rt, f32)) ? u_s(rs, f32) :
                                   (u_s(rs, f32) ? (!swap && !k_eq) : swap));
    assign fcmp_a = !HASCMP ? 3'b000 : (u_nan(rs, f32) || u_nan(rt, f32)) ? 3'b000 : {!f_eq0 && !f_lt0, f_eq0, f_lt0};

    // ------------------------------------------------------------------
    // PIPE = 2: a register here splits stage 1 (compare / swap / exponent difference, then
    // alignment, conversions and the multiplier). The names below the split are the
    // registered copies; with PIPE < 2 they are the same signals.
    // ------------------------------------------------------------------
    reg [3:0] op_b; reg [1:0] sub_b; reg f32_b;
    reg [31:0] rs_b, rt_b, xx_b, yy_b;
    reg sx_b, sy_b, zx_b, zy_b, an_b, ai_b, bsub_b;
    reg [9:0] ex_b; reg [4:0] dc_b; reg [2:0] fcmp_b;
    generate
        if (PIPE >= 2) begin : g_split
            always @(posedge clk) if (en) begin
                op_b <= op; sub_b <= sub; f32_b <= f32; rs_b <= rs; rt_b <= rt; xx_b <= xx; yy_b <= yy;
                sx_b <= sx; sy_b <= sy; zx_b <= zx; zy_b <= zy; an_b <= a_nan; ai_b <= a_inf; bsub_b <= bsub;
                ex_b <= ex; dc_b <= dc; fcmp_b <= fcmp_a;
            end
        end else begin : g_nosplit
            always @(*) begin
                op_b = op; sub_b = sub; f32_b = f32; rs_b = rs; rt_b = rt; xx_b = xx; yy_b = yy;
                sx_b = sx; sy_b = sy; zx_b = zx; zy_b = zy; an_b = a_nan; ai_b = a_inf; bsub_b = bsub;
                ex_b = ex; dc_b = dc; fcmp_b = fcmp_a;
            end
        end
    endgenerate
    wire is_fmul_b = HASMUL && (op_b == OP_FMUL);
    wire is_fadd_b = (op_b == OP_FADD) || (op_b == OP_FSUB);
    wire is_cvtf_b = (op_b == OP_FCVT) && (sub_b != 2'd1) && !(ONLY32 && sub_b == 2'd2);
    // Alignment: sig >> dc with sticky, as a multiply by 2^(SW-1-dc) (a DSP, not a barrel
    // shifter): q_al = sig << (SW-1-dc) keeps the bits above SW-1 and the ones shifted out
    // below. A shift past SW-1 (dc = SW .. AW) multiplies by 1 and shifts the top 3 bits of
    // the product the rest of the way.
    wire al_far = dc_b >= 5'(SW);
    wire [SW-1:0] al_oh = al_far ? SW'(1) : (SW'(1) << (5'(SW - 1) - dc_b));
`ifdef TG_BIG
    wire [SW-1:0] al_sg = u_sig(yy_b, f32_b);
    wire [2*SW-1:0] q_al;
    generate if (!HASADD || SHLUT) begin : g_al0 assign q_al = '0;
    end else if (DSP1) begin : g_al1 mul18u u_al (.a(al_oh), .b(al_sg), .y(q_al));
    end else begin : g_al2 assign q_al = al_sg * al_oh; end endgenerate
`else
    wire [2*SW-1:0] q_al = u_sig(yy_b, f32_b) * al_oh;
`endif
    wire [2:0] al_top = q_al[SW-1:SW-3];
    wire [2:0] al_far_sh = dc_b - 5'(SW - 1);             // 1 .. 4 (AW = SW + 3)
    wire [2:0] al_top_r = al_far ? (al_top >> al_far_sh) : al_top;
    wire al_top_st = al_far && ((al_far_sh >= 3'd3) ? (|al_top) : (al_far_sh == 3'd2) ? (|al_top[1:0]) : al_top[0]);
    wire [AW-1:0] my_al;
    generate if (SHLUT && HASADD) begin : g_al_lut
        // {sig, 000} >> dc, everything shifted out ORed into bit 0
        reg [AW-1:0] x; reg st;
        always @(*) begin
            x = {u_sig(yy_b, f32_b), 3'b000}; st = 1'b0;
            if (dc_b[4]) begin st = st | (|x[15:0]); x = x >> 16; end
            if (dc_b[3]) begin st = st | (|x[7:0]);  x = x >> 8;  end
            if (dc_b[2]) begin st = st | (|x[3:0]);  x = x >> 4;  end
            if (dc_b[1]) begin st = st | (|x[1:0]);  x = x >> 2;  end
            if (dc_b[0]) begin st = st | x[0];       x = x >> 1;  end
        end
        assign my_al = zy_b ? '0 : {x[AW-1:1], x[0] | st};
    end else begin : g_al_dsp
        assign my_al = zy_b ? '0 : {q_al[2*SW-2:SW], al_top_r, (|q_al[SW-4:0]) | al_top_st};
    end endgenerate
    wire [AW-1:0] mx_al = zx_b ? '0 : {u_sig(xx_b, f32_b), 3'b000};

    // ---- conversions into the adder's second stage
    reg c_s, c_nan, c_inf, c_zero;
    reg [9:0] c_e;
    reg [AW-1:0] c_n;
    reg [15:0] f2i;
    // the two conversion shifts as multiplies by a power of two (DSPs)
    wire i2f_s = rs_b[15] && !(U16 != 0 && rs_b[16]);
    wire [15:0] i2f_a = i2f_s ? -rs_b[15:0] : rs_b[15:0];
    wire [4:0] i2f_lz = lzc16(i2f_a);
    wire [31:0] i2f_p;                                            // lz = 16 only for a = 0
    generate if (SHLUT) begin : g_i2f_lut assign i2f_p = {16'd0, i2f_a << i2f_lz[3:0]};
    end else begin : g_i2f_dsp assign i2f_p = i2f_a * (16'd1 << i2f_lz[3:0]); end endgenerate
    wire signed [10:0] f2i_e = $signed({1'b0, u_e(rs_b, f32_b)}) - $signed(11'(BIAS));
    wire [SW+15:0] f2i_p;
    generate if (SHLUT) begin : g_f2i_lut assign f2i_p = (SW+16)'(u_sig(rs_b, f32_b)) << f2i_e[3:0];
    end else begin : g_f2i_dsp assign f2i_p = u_sig(rs_b, f32_b) * (16'd1 << f2i_e[3:0]); end endgenerate
    always @(*) begin
        reg [15:0] a;
        reg [4:0] lz;
        reg [31:0] tmp;
        reg signed [10:0] e;
        reg [SW+15:0] v;
        c_s = 0; c_nan = 0; c_inf = 0; c_zero = 0; c_e = 0; c_n = 0;
        if (sub_b == 2'd0) begin                       // int16 -> float
            a = i2f_a;
            lz = lzc16(a);
            tmp = {i2f_p[15:0], 16'd0};                 // a << lz
            c_s = i2f_s;
            c_zero = (a == 0);
            c_e = 10'(BIAS + 15) - {5'd0, lz};
            c_n = {tmp[31:32-AW+1], |tmp[32-AW:0]};
        end else begin                               // float -> other format (exact widening or rounding)
            c_s = u_s(rs_b, f32_b);
            c_nan = u_nan(rs_b, f32_b);
            c_inf = u_inf(rs_b, f32_b);
            c_zero = u_zero(rs_b, f32_b);
            c_e = u_e(rs_b, f32_b);
            c_n = {u_sig(rs_b, f32_b), 3'b000};
        end
        // float -> int16, toward zero, saturating, NaN -> 0
        e = $signed({1'b0, u_e(rs_b, f32_b)}) - $signed(11'(BIAS));
        v = f2i_p;                                   // sig << e[3:0] (e = 0 .. 14 used)
        if (!HASF2I) f2i = 16'd0;
        else if (u_nan(rs_b, f32_b) || u_zero(rs_b, f32_b) || e < 0) f2i = 16'd0;
        else if (e >= 15) f2i = u_s(rs_b, f32_b) ? 16'h8000 : 16'h7FFF;
        else begin
            a = v[SW+15:MW];
            f2i = (a ^ {16{u_s(rs_b, f32_b)}}) + 16'(u_s(rs_b, f32_b));
        end
    end

    // ---- multiplier (FMUL of both formats and integer MUL share it)
    wire [MULW-1:0] ma = (is_fmul_b || !INTOPS) ? MULW'(u_sig(rs_b, f32_b)) : MULW'(rs_b[15:0]);
    wire [MULW-1:0] mb = (is_fmul_b || !INTOPS) ? MULW'(u_sig(rt_b, f32_b)) : MULW'(rt_b[15:0]);
`ifdef TG_BIG
    wire [2*MULW-1:0] prod;
    generate if (!HASMUL && !INTOPS) begin : g_mu0 assign prod = '0;          // (a named DSP stays, also if nobody reads it)
    end else if (DSP1 && !INTOPS) begin : g_mu1 mul18u u_mu (.a(ma), .b(mb), .y(prod));
    end else begin : g_mu2 assign prod = ma * mb; end endgenerate
`else
    wire [2*MULW-1:0] prod = ma * mb;
`endif
    wire [9:0] m_e = u_e(rs_b, f32_b) + u_e(rt_b, f32_b) - 10'(BIAS);
    wire m_s = u_s(rs_b, f32_b) ^ u_s(rt_b, f32_b);
    wire m_zin = u_zero(rs_b, f32_b) || u_zero(rt_b, f32_b);
    wire m_nan = u_nan(rs_b, f32_b) || u_nan(rt_b, f32_b) || ((u_inf(rs_b, f32_b) || u_inf(rt_b, f32_b)) && m_zin);
    wire m_inf = u_inf(rs_b, f32_b) || u_inf(rt_b, f32_b);

    // ---- compares
    wire signed [15:0] srs = rs_b[15:0], srt = rt_b[15:0];
    wire [2:0] icmp = {srs > srt, rs_b[15:0] == rt_b[15:0], srs < srt};
    wire [2:0] fcmp = fcmp_b;

    // ---- integer results
    reg [15:0] ires;
    always @(*) begin
        if (!INTOPS) ires = (ONLY32 && op_b == OP_FCVT && sub_b == 2'd2) ? rs_b[31:16] : f2i;
        else case (op_b)
            OP_ADD:  ires = rs_b[15:0] + rt_b[15:0];
            OP_SUB:  ires = rs_b[15:0] - rt_b[15:0];
            OP_MUL:  ires = prod[15:0];
            OP_DIV:  ires = INTDIV ? rs_b[15:0] / rt_b[15:0] : 16'd0;
            OP_FCVT: ires = (ONLY32 && sub_b == 2'd2) ? rs_b[31:16] : f2i;
            default: ires = 16'd0;
        endcase
    end

    // what goes into the adder's second stage
    // I2F (ONLY32: int16 -> float is the only conversion here): the adder's normalizer does it.
    // |x| = x or 2^16 - x, 4 zero bits below, so bit AW-1 stands for 2^16.
    localparam I2F = ONLY32 && HAS32;
    wire [AW-1:0] iv = {1'b0, rs_b[15:0], {(AW-17){1'b0}}};
    wire        p_cvt = is_cvtf_b;
    wire        p_s   = p_cvt ? (I2F ? i2f_s : c_s) : sx_b;
    wire [9:0]  p_e   = p_cvt ? (I2F ? 10'(BIAS + 16) : c_e) : ex_b;
    wire [AW-1:0] p_mx = p_cvt ? (I2F ? (i2f_s ? {1'b1, {(AW-1){1'b0}}} : iv) : c_zero ? '0 : c_n) : mx_al;
    wire [AW-1:0] p_my = p_cvt ? ((I2F && i2f_s) ? iv : '0) : my_al;
    wire        p_sub = p_cvt ? (I2F && i2f_s) : (sx_b ^ sy_b);
    wire        p_nan = p_cvt ? (!I2F && c_nan) : an_b;
    wire        p_inf = p_cvt ? (!I2F && c_inf) : ai_b;
    wire        p_zs  = p_cvt ? (!I2F && c_s) : (sx_b & sy_b);          // sign of an exact zero
    wire        o_fmt = (op_b == OP_FCVT && sub_b == 2'd2 && !ONLY32) ? !f32_b : f32_b;

    // ------------------------------------------------------------------
    // stage register
    // ------------------------------------------------------------------
    localparam W = 3 + 1 + 16 + 3 + 1 + 10 + AW + AW + 1 + 1 + 1 + 1 + 1 + 10 + 2*MULW + 1 + 1 + 1 + 1;
    wire [W-1:0] s1 = {is_fadd_b, is_fmul_b, p_cvt, o_fmt, ires, (op_b == OP_FCMP || !INTOPS) ? fcmp : icmp,
                       p_s, p_e, p_mx, p_my, p_sub, p_nan, p_inf, p_zs, m_s, m_e, prod, m_zin, m_nan, m_inf, 1'b0};
    reg [W-1:0] q;
    generate
        if (PIPE) begin : g_pipe
            always @(posedge clk) if (en) q <= s1;
        end else begin : g_comb
            always @(*) q = s1;
        end
    endgenerate
    // PIPE = 3: another register behind the adder and the leading-one search: q2, a_sum and nm_oh belong to its far side
    // (with PIPE < 3 it is not there: q2 = q)
    wire [AW-1:0] q1_mx, q1_my; wire q1_sub;
    assign {q1_mx, q1_my, q1_sub} = q[W-1-(3+1+16+3+1+10) -: 2*AW+1];
    wire [W-1:0] q2;
    wire q_fadd, q_fmul, q_cvt, q_fmt, q_s, q_sub, q_nan, q_inf, q_zs, q_ms, q_mzin, q_mnan, q_minf, q_unused;
    wire [15:0] q_ires; wire [2:0] q_nzp; wire [9:0] q_e, q_me;
    wire [AW-1:0] q_mx, q_my; wire [2*MULW-1:0] q_prod;
    assign {q_fadd, q_fmul, q_cvt, q_fmt, q_ires, q_nzp, q_s, q_e, q_mx, q_my, q_sub, q_nan, q_inf, q_zs,
            q_ms, q_me, q_prod, q_mzin, q_mnan, q_minf, q_unused} = q2;
`ifdef TG_BIG
    wire q_mul = !HASADD || (HASMUL && q_fmul);
`endif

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

    // Normalization shift as a multiply (a DSP). A leading zero count lz >= 2 only comes from
    // a cancelling subtraction with exponent difference <= 1, where sum[1:0] = 0: then
    // n = {sum[AW-3:2] << (lz - 2), 4'b0}, and the power of two is the leading-one position
    // of sum, reversed. lz = 0, 1 shift by hand.
    wire [AW:0] c_sum, a_sum;
    addsub #(.W(AW + 1)) u_sum (.a({1'b0, q1_mx}), .b({1'b0, q1_my}), .sub(q1_sub), .y(c_sum));
    reg [AW-4:0] c_oh;
    wire [AW-4:0] nm_oh;
    always @(*) begin
        reg seen;
        seen = c_sum[AW-1] | c_sum[AW-2];
        for (int j = 0; j < AW - 3; j = j + 1) begin      // bit AW-3-j of the sum
            c_oh[j] = c_sum[AW-3-j] && !seen;
            seen = seen | c_sum[AW-3-j];
        end
    end
    generate
        if (PIPE >= 3) begin : g_norm
            reg [W-1:0] qr; reg [AW:0] sr; reg [AW-4:0] ohr;
            always @(posedge clk) if (en) begin qr <= q; sr <= c_sum; ohr <= c_oh; end
            assign q2 = qr; assign a_sum = sr; assign nm_oh = ohr;
        end else begin : g_nonorm
            assign q2 = q; assign a_sum = c_sum; assign nm_oh = c_oh;
        end
    endgenerate
    wire [2*(AW-3)-1:0] nm_p;                                // (only bits AW-5:0 are used)
    generate if (SHLUT) begin : g_nm_lut
        // sum[AW-3:2] << j, j the one bit set in nm_oh (none: 0)
        reg [4:0] j;
        always @(*) begin
            j = 5'd0;
            for (int k = 0; k < AW - 3; k = k + 1) if (nm_oh[k]) j = j | 5'(k);
        end
        wire [AW-5:0] sh = a_sum[AW-3:2] << j;
        assign nm_p = (2*(AW-3))'(sh & {(AW-4){|nm_oh}});
    end else begin : g_nm_dsp
        assign nm_p = a_sum[AW-3:2] * nm_oh;
    end endgenerate
    // With ONLY32 such a result has at most AW - 4 bits and needs no rounding, so it goes around the
    // rounding adder (far: lz >= 2, far_r: its packed value; 0 when the exponent runs out).
`ifdef TG_BIG
    wire far = ONLY32 && HAS32 && !q_mul && !(|a_sum[AW:AW-2]);
`else
    wire far = ONLY32 && HAS32 && !q_fmul && !(|a_sum[AW:AW-2]);
`endif
    reg [4:0] far_lz;                                       // (used when far: then nm_oh[j] is set for lz = j + 2)
    always @(*) begin
        far_lz = 5'd0;
        if (FAST) begin for (int j = 0; j < AW - 3; j = j + 1) if (nm_oh[j]) far_lz = far_lz | 5'(j + 2); end
        else far_lz = lzcA(a_sum[AW-1:0]);
    end
    wire [9:0] far_e = q_e - {5'd0, far_lz};
    wire [AW-1:0] far_n = {nm_p[AW-5:0], 4'b0};
    wire [31:0] far_r = {q_s, (far_e[9] || far_e[8:0] == 9'd0) ? 31'd0 : {far_e[7:0], far_n[AW-2:3], 6'd0}};

    // one round-and-pack for both the multiplier and the adder
    reg [31:0] fres;
    always @(*) begin
        reg [AW:0] sum;
        reg [AW-1:0] n;
        reg [4:0] lz;
        reg [9:0] e;
        reg hi, s, r_nan, r_inf, r_zero, zs;
        reg [2*SW-1:0] pp;
        sum = a_sum;
`ifdef TG_BIG
        if (q_mul) begin
`else
        if (q_fmul) begin
`endif
            pp = q_prod[2*SW-1:0];
            hi = pp[2*SW-1];
            if (!hi) pp = pp << 1;
            n = {pp[2*SW-1:2*SW-AW+1], |pp[2*SW-AW:0]};
            e = q_me + {9'd0, hi};
            s = q_ms; r_nan = q_mnan; r_inf = q_minf;
            r_zero = q_mzin || e[9];                     // e[9]: deep underflow
            zs = q_ms;
        end else begin
            if (sum[AW]) begin
                n = {sum[AW:2], sum[1] | sum[0]};
                e = q_e + 10'd1;
            end else begin
                lz = (ONLY32 && HAS32) ? {4'd0, !sum[AW-1]} : lzcA(sum[AW-1:0]);
                n = sum[AW-1] ? sum[AW-1:0] : (sum[AW-2] || (ONLY32 && HAS32)) ? {sum[AW-2:0], 1'b0} : {nm_p[AW-5:0], 4'b0};   // sum[AW-1:0] << lz
                e = q_e - {5'd0, lz};
            end
            s = q_s; r_nan = q_nan; r_inf = q_inf;
            r_zero = (sum == 0) || (e[9] && !far);
            zs = (sum == 0) ? q_zs : q_s;
        end
        if (r_nan) fres = q_fmt ? 32'h7FC00000 : 32'h00007E00;
        else if (r_inf) fres = q_fmt ? {s, 31'h7F800000} : {16'd0, s, 15'h7C00};
        else if (r_zero) fres = q_fmt ? {zs, 31'd0} : {16'd0, zs, 15'd0};
        else if (far) fres = far_r;
        else fres = pack(q_fmt, s, e, n);
    end

    always @(posedge clk) begin
        if (en) begin
`ifdef TG_BIG
            out <= (q_fadd || q_mul || q_cvt) ? fres : {16'd0, q_ires};
`else
            out <= (q_fadd || q_fmul || q_cvt) ? fres : {16'd0, q_ires};
`endif
            nzp <= q_nzp;
        end
    end
endmodule

// One lane of the PXU (core_pipe_wide.sv): four a * c + b * d + 128 of 12 bits, a DSP each, registers at their inputs, products and outputs.
// The blend factor waits in LUT RAM, a word a warp; by: which bits of a it comes from. m[2:0]: 1 SETF, 2 LERP8, 3 PK565, 4 UP565, 5 MOD565, 6 HADD565; o: a cycle before y (bytes, 565)
module px8 #(parameter WB = 3, parameter R = 0, parameter LW = 0) (       // R: a register more, behind the factor's memory (mr: m a cycle later); LW (R): the factor is written from there
    input wire clk, input wire [3:0] m, input wire [3:0] mr, input wire [2:0] by, input wire [WB-1:0] w, input wire we, input wire [31:0] a_, input wire [31:0] b_,
    input wire [1:0] o, output reg [31:0] y
);
    (* ram_style = "distributed" *) reg [8:0] fm [(1<<WB)-1:0];
    wire [31:0] a, b; wire [31:0] aw; wire [2:0] byw; wire [WB-1:0] ww; wire wew; wire [7:0] ab = aw[8*byw[1:0] +: 8];
    generate if (LW && R) begin : lw reg [2:0] y1; reg [WB-1:0] w1; reg e1; always @(posedge clk) begin y1 <= by; w1 <= w; e1 <= we; end assign aw = a, byw = y1, ww = w1, wew = e1; end
    else begin : nlw assign aw = a_, byw = by, ww = w, wew = we; end endgenerate
    always @(posedge clk) if (wew) fm[ww] <= byw[2] ? {1'b0, ab} + 9'(ab[7]) : aw[8:0];
    wire [8:0] f; wire [8:0] g = 9'd256 - f; wire [3:0] n;
    generate if (R) begin : r1 reg [31:0] ar, br; reg [8:0] fr; always @(posedge clk) begin ar <= a_; br <= b_; fr <= fm[w]; end assign a = ar, b = br, f = fr, n = mr; end
    else begin : r0 assign a = a_, b = b_, f = fm[w], n = m; end endgenerate
    wire l = !n[2] && !n[0], u = n[2], s = n[3], mo = n[0], ha = n[1]; wire [11:0] c2;      // (mo, ha: where u) MOD565 a * (b + 1) >> 5, 6, 5; HADD565 a + b[12:8], [12:7], [12:8], held at the top
             // LERP8, UP565 (else PK565); the other order of red and blue
    wire [4:0] lo = s ? a[15:11] : a[4:0], hi = s ? a[4:0] : a[15:11];
    wire [7:0] xl = s ? a[23:16] : a[7:0], xh = s ? a[7:0] : a[23:16];
    wire [11:0] a0 [3:0], a1 [3:0], c0, c1, d; wire [47:0] r [3:0];
    // (s is LERP8's "rt is 0": its bytes must not change places)
    assign a0[0] = {4'd0, l ? a[7:0] : u ? {lo, 2'b00} : xl}, a0[1] = {4'd0, u ? {a[10:5], 2'b00} : a[15:8]}, a0[2] = {4'd0, l ? a[23:16] : u ? {hi, 2'b00} : xh}, a0[3] = {4'd0, u ? 8'd124 : a[31:24]};
    assign c0 = l ? {3'd0, g} : !u ? 12'd249 : mo ? {3'd0, b[4:0], 4'd0} : ha ? 12'd512 : 12'd527, c2 = l ? {3'd0, g} : !u ? 12'd249 : mo ? {3'd0, b[15:11], 4'd0} : ha ? 12'd512 : 12'd527, c1 = l ? {3'd0, g} : !u ? 12'd253 : mo ? {4'd0, b[10:5], 2'd0} : ha ? 12'd256 : 12'd259, d = l ? {3'd0, f} : u && ha ? 12'd256 : u && mo ? 12'd16 : 12'd1;
    for (genvar k = 0; k < 4; k = k + 1) begin : q
        assign a1[k] = u && mo ? (k == 1 ? {6'd0, a[10:5]} : {5'd0, a0[k][6:0]}) - 12'd8 : u && ha ? (k == 1 ? {4'd0, b[12:7], 2'd0} : {4'd0, b[12:8], 3'd0}) : l ? {4'd0, s ? 8'd0 : b[8*k +: 8]} : k == 1 ? (u ? 12'd4 : 12'd377) : (u ? -12'sd36 : 12'd886);
`ifdef TG_GOWIN
        MULTADDALU12X12 #(.A0REG_CLK("CLK0"), .A1REG_CLK("CLK0"), .B0REG_CLK("CLK0"), .B1REG_CLK("CLK0"), .PREG0_CLK("CLK0"), .PREG1_CLK("CLK0"), .OREG_CLK("CLK0"), .PRE_LOAD(48'd128)) x (
            .DOUT(r[k]), .CASO(), .A0(a0[k]), .B0(k == 1 ? c1 : k == 2 ? c2 : c0), .A1(a1[k]), .B1(d), .CASI(48'd0), .ACCSEL(1'b0), .CASISEL(1'b0), .ADDSUB(2'b00), .CLK({1'b0, clk}), .CE(2'b11), .RESET(2'b00));
`else
        reg signed [11:0] p0, q0, p1, q1; reg signed [23:0] h0, h1; reg signed [47:0] z; assign r[k] = z;
        always @(posedge clk) begin p0 <= a0[k]; q0 <= k == 1 ? c1 : k == 2 ? c2 : c0; p1 <= a1[k]; q1 <= d; h0 <= p0 * q0; h1 <= p1 * q1; z <= 48'(h0) + 48'(h1) + 48'sd128; end
`endif
    end
    always @(posedge clk) begin
        y[31:16] <= {r[3][15:8], r[2][15:8]} & {16{o[0]}};
        y[15:0] <= ({r[1][15:8], r[0][15:8]} & {16{o[0]}}) | ({r[2][15:11] | {5{r[2][16]}}, r[1][15:10] | {6{r[1][16]}}, r[0][15:11] | {5{r[0][16]}}} & {16{o[1]}});
    end
endmodule
