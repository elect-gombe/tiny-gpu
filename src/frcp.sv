`default_nettype none
`timescale 1ns/1ns

// FRCP: reciprocal for one FP lane (FP16 or FP32-18), two stages with a registered output,
// the same 2-cycle latency as alu32f with PIPE = 1.
// > The significand m (1.17) picks r0 ~ 1 / m from a 128-entry table (10 bits, in LUTs:
//   no BSRAM), then one Newton step: d = 1 - m r0, r1 = r0 + r0 d.
// > Stage 1 (the issue cycle): table and m * r0. Stage 2: r0 * d, normalize, round, pack.
// > FP16 results are correctly rounded for 99.4% of inputs and within 0.51 ulp for all;
//   FP32-18 results are within 4.6 ulp (relative error under 2^-15.6). The model is
//   sim/fpu/frcp_model.py.
// > 1/0 = inf, 1/inf = 0, NaN in -> quiet NaN; subnormal inputs count as 0, results that
//   would be subnormal are flushed to 0.
module frcp #(
    parameter TABREG = 0,          // 1: an extra first stage: r0_in comes a cycle after x, from a block ROM outside
                                   //    (frcp_tab; y three cycles after x instead of two, no table LUTs)
    parameter XREG = 0,            // 1: a register behind stage 2's sum (y one cycle later)
    parameter TABIN = 0            // 1 (TABREG = 0): r0_in is the table entry for x, read outside (with x)
) (
    input  wire clk,
    input  wire fmt,               // 0 FP16, 1 FP32-18
    input  wire [31:0] x,
    input  wire [9:0] r0_in,
    output reg  [31:0] y           // two cycles after x (TABREG = 1: three)
);
    function automatic [9:0] rcp_tab(input [6:0] i);
        case (i)
            7'd0: rcp_tab = 10'd1020;
            7'd1: rcp_tab = 10'd1012;
            7'd2: rcp_tab = 10'd1004;
            7'd3: rcp_tab = 10'd997;
            7'd4: rcp_tab = 10'd989;
            7'd5: rcp_tab = 10'd982;
            7'd6: rcp_tab = 10'd975;
            7'd7: rcp_tab = 10'd967;
            7'd8: rcp_tab = 10'd960;
            7'd9: rcp_tab = 10'd953;
            7'd10: rcp_tab = 10'd946;
            7'd11: rcp_tab = 10'd940;
            7'd12: rcp_tab = 10'd933;
            7'd13: rcp_tab = 10'd926;
            7'd14: rcp_tab = 10'd920;
            7'd15: rcp_tab = 10'd913;
            7'd16: rcp_tab = 10'd907;
            7'd17: rcp_tab = 10'd901;
            7'd18: rcp_tab = 10'd895;
            7'd19: rcp_tab = 10'd889;
            7'd20: rcp_tab = 10'd883;
            7'd21: rcp_tab = 10'd877;
            7'd22: rcp_tab = 10'd871;
            7'd23: rcp_tab = 10'd865;
            7'd24: rcp_tab = 10'd859;
            7'd25: rcp_tab = 10'd854;
            7'd26: rcp_tab = 10'd848;
            7'd27: rcp_tab = 10'd843;
            7'd28: rcp_tab = 10'd838;
            7'd29: rcp_tab = 10'd832;
            7'd30: rcp_tab = 10'd827;
            7'd31: rcp_tab = 10'd822;
            7'd32: rcp_tab = 10'd817;
            7'd33: rcp_tab = 10'd812;
            7'd34: rcp_tab = 10'd807;
            7'd35: rcp_tab = 10'd802;
            7'd36: rcp_tab = 10'd797;
            7'd37: rcp_tab = 10'd792;
            7'd38: rcp_tab = 10'd787;
            7'd39: rcp_tab = 10'd783;
            7'd40: rcp_tab = 10'd778;
            7'd41: rcp_tab = 10'd773;
            7'd42: rcp_tab = 10'd769;
            7'd43: rcp_tab = 10'd764;
            7'd44: rcp_tab = 10'd760;
            7'd45: rcp_tab = 10'd755;
            7'd46: rcp_tab = 10'd751;
            7'd47: rcp_tab = 10'd747;
            7'd48: rcp_tab = 10'd743;
            7'd49: rcp_tab = 10'd738;
            7'd50: rcp_tab = 10'd734;
            7'd51: rcp_tab = 10'd730;
            7'd52: rcp_tab = 10'd726;
            7'd53: rcp_tab = 10'd722;
            7'd54: rcp_tab = 10'd718;
            7'd55: rcp_tab = 10'd714;
            7'd56: rcp_tab = 10'd710;
            7'd57: rcp_tab = 10'd707;
            7'd58: rcp_tab = 10'd703;
            7'd59: rcp_tab = 10'd699;
            7'd60: rcp_tab = 10'd695;
            7'd61: rcp_tab = 10'd692;
            7'd62: rcp_tab = 10'd688;
            7'd63: rcp_tab = 10'd684;
            7'd64: rcp_tab = 10'd681;
            7'd65: rcp_tab = 10'd677;
            7'd66: rcp_tab = 10'd674;
            7'd67: rcp_tab = 10'd670;
            7'd68: rcp_tab = 10'd667;
            7'd69: rcp_tab = 10'd664;
            7'd70: rcp_tab = 10'd660;
            7'd71: rcp_tab = 10'd657;
            7'd72: rcp_tab = 10'd654;
            7'd73: rcp_tab = 10'd650;
            7'd74: rcp_tab = 10'd647;
            7'd75: rcp_tab = 10'd644;
            7'd76: rcp_tab = 10'd641;
            7'd77: rcp_tab = 10'd638;
            7'd78: rcp_tab = 10'd635;
            7'd79: rcp_tab = 10'd632;
            7'd80: rcp_tab = 10'd629;
            7'd81: rcp_tab = 10'd626;
            7'd82: rcp_tab = 10'd623;
            7'd83: rcp_tab = 10'd620;
            7'd84: rcp_tab = 10'd617;
            7'd85: rcp_tab = 10'd614;
            7'd86: rcp_tab = 10'd611;
            7'd87: rcp_tab = 10'd608;
            7'd88: rcp_tab = 10'd605;
            7'd89: rcp_tab = 10'd603;
            7'd90: rcp_tab = 10'd600;
            7'd91: rcp_tab = 10'd597;
            7'd92: rcp_tab = 10'd594;
            7'd93: rcp_tab = 10'd592;
            7'd94: rcp_tab = 10'd589;
            7'd95: rcp_tab = 10'd586;
            7'd96: rcp_tab = 10'd584;
            7'd97: rcp_tab = 10'd581;
            7'd98: rcp_tab = 10'd579;
            7'd99: rcp_tab = 10'd576;
            7'd100: rcp_tab = 10'd574;
            7'd101: rcp_tab = 10'd571;
            7'd102: rcp_tab = 10'd569;
            7'd103: rcp_tab = 10'd566;
            7'd104: rcp_tab = 10'd564;
            7'd105: rcp_tab = 10'd561;
            7'd106: rcp_tab = 10'd559;
            7'd107: rcp_tab = 10'd557;
            7'd108: rcp_tab = 10'd554;
            7'd109: rcp_tab = 10'd552;
            7'd110: rcp_tab = 10'd550;
            7'd111: rcp_tab = 10'd547;
            7'd112: rcp_tab = 10'd545;
            7'd113: rcp_tab = 10'd543;
            7'd114: rcp_tab = 10'd541;
            7'd115: rcp_tab = 10'd538;
            7'd116: rcp_tab = 10'd536;
            7'd117: rcp_tab = 10'd534;
            7'd118: rcp_tab = 10'd532;
            7'd119: rcp_tab = 10'd530;
            7'd120: rcp_tab = 10'd527;
            7'd121: rcp_tab = 10'd525;
            7'd122: rcp_tab = 10'd523;
            7'd123: rcp_tab = 10'd521;
            7'd124: rcp_tab = 10'd519;
            7'd125: rcp_tab = 10'd517;
            7'd126: rcp_tab = 10'd515;
            7'd127: rcp_tab = 10'd513;
            default: rcp_tab = 10'd0;
        endcase
    endfunction

    // ---- stage 1 (TABREG = 1: stage 0 unpacks and reads the table, stage 1 multiplies)
    wire s0 = fmt ? x[31] : x[15];
    wire [7:0] e0 = fmt ? x[30:23] : {3'b0, x[14:10]};
    wire [16:0] fr0 = fmt ? x[22:6] : {x[9:0], 7'b0};
    wire f_zero0 = fmt ? (x[22:6] == 17'd0) : (x[9:0] == 10'd0);
    reg fmt_t, s, f_zero; reg [7:0] e; reg [16:0] fr; reg [9:0] r0;
    generate
        if (TABREG) begin : treg
            always @(posedge clk) begin
                fmt_t <= fmt; s <= s0; e <= e0; fr <= fr0; f_zero <= f_zero0;
            end
            always @(*) r0 = r0_in;
        end else begin : tcomb
            always @(*) begin
                fmt_t = fmt; s = s0; e = e0; fr = fr0; f_zero = f_zero0;
                r0 = TABIN ? r0_in : rcp_tab(fr0[16:10]);
            end
        end
    endgenerate
    wire e_zero = (e == 8'd0);
    wire e_max = fmt_t ? (e == 8'hFF) : (e == 8'd31);
    wire [17:0] m = {1'b1, fr};
    wire [27:0] p = m * r0;                                  // 2^-27
    wire signed [28:0] d = $signed({1'b0, 28'h8000000}) - $signed({1'b0, p});

    reg q_fmt, q_s, q_nan, q_inf, q_zero;
    reg [7:0] q_e;
    reg [9:0] q_r0;
    reg signed [17:0] q_d;
    always @(posedge clk) begin
        q_fmt <= fmt_t; q_s <= s; q_e <= e; q_r0 <= r0; q_d <= d[20:3];
        q_nan <= e_max && !f_zero;
        q_inf <= e_max && f_zero;                             // 1 / inf = 0
        q_zero <= e_zero;                                     // 1 / 0 = inf
    end

    // ---- stage 2
    wire signed [17:0] dp = q_d;                             // 2^-24, |d| < 2^20
    wire signed [28:0] rd = $signed({1'b0, q_r0}) * dp;     // 2^-34
    // the rounding half is added in the same sum: q_r0's low 24 bits are free
    wire [34:0] c1 = {1'b0, q_r0, q_fmt ? 24'h008000 : 24'h400000} + {{6{rd[28]}}, rd};
    wire [9:0] bias2 = q_fmt ? 10'd253 : 10'd29;             // 2 * bias - 1
    wire signed [10:0] c_eo0 = $signed({1'b0, bias2}) - $signed({3'b0, q_e});
    reg [34:0] r1; reg signed [10:0] eo0; reg x_fmt, x_s, x_nan, x_inf, x_zero;
    generate
        if (XREG) begin : xreg
            always @(posedge clk) begin r1 <= c1; eo0 <= c_eo0; {x_fmt, x_s, x_nan, x_inf, x_zero} <= {q_fmt, q_s, q_nan, q_inf, q_zero}; end
        end else begin : xcomb
            always @(*) begin r1 = c1; eo0 = c_eo0; {x_fmt, x_s, x_nan, x_inf, x_zero} = {q_fmt, q_s, q_nan, q_inf, q_zero}; end
        end
    endgenerate
    wire [18:0] sig32 = r1[34:16];
    wire [11:0] sig16 = r1[34:23];
    wire c32 = sig32[18], c16 = sig16[11];
    wire signed [10:0] eo = eo0 + (x_fmt ? c32 : c16);
    wire [16:0] fr32 = c32 ? sig32[17:1] : sig32[16:0];
    wire [9:0] fr16 = c16 ? sig16[10:1] : sig16[9:0];
    wire [7:0] emax = x_fmt ? 8'hFF : 8'd31;
    reg [7:0] eout; reg [16:0] fout; reg [31:0] yc;
    always @(*) begin
        eout = eo[7:0]; fout = x_fmt ? fr32 : {fr16, 7'b0};
        if (x_zero || eo >= $signed({3'b0, emax})) begin eout = emax; fout = 17'd0; end
        else if (x_inf || eo <= 0) begin eout = 8'd0; fout = 17'd0; end
        if (x_nan) yc = x_fmt ? 32'h7FC00000 : 32'h00007E00;
        else if (x_fmt) yc = {x_s, eout, fout, 6'b0};
        else yc = {16'b0, x_s, eout[4:0], fout[16:7]};
    end
    always @(posedge clk) y <= yc;
endmodule
