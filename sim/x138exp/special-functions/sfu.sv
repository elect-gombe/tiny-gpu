// sfu.sv -- one unit for special functions, a number a cycle, seven cycles: FP32 with 17 digits (the lowest 6 bits are 0), denormals count as 0.
// Below 0: sqrt is 0, log2 is -infinity (as the driver's programs have it), 1 / sqrt is no number.
//   fn 0: 1 / x    1: 1 / sqrt(x)    2: sqrt(x)    3: 2 ^ x    4: log2(x)    5, 6: sin, cos of x turns (x = angle / 2 pi)
// 1 / x is frcp.sv's calculation, bit for bit: y = r0 + r0 (1 - m r0). The others are a parabola for each row of a table, y = c0 + D (c1 + D c2): the same two multiplications with an addition each, so the
// multipliers, the table's block RAMs and the way out are there once. Worst error after rounding, see gen.py and sfu_test.cpp
module sfu (
    input  wire clk,
    input  wire [2:0] fn,
    input  wire [31:0] x,
    output reg  [31:0] y           // seven cycles after x
);
    localparam RCP = 3'd0, RSQ = 3'd1, SQR = 3'd2, EXP = 3'd3, LOG = 3'd4, SIN = 3'd5, COS = 3'd6;
    // ---- A: a fixed-point number for EXP, SIN, COS: 11 digits before the point, 21 behind it (the shift's first half)
    wire [7:0] e = x[30:23]; wire fx = fn == EXP || fn == SIN || fn == COS;
    wire signed [9:0] sh = 10'sd137 - $signed({2'b00, e});                // right by 0 .. 31 from 2^10
    wire [31:0] w0 = {1'b1, x[22:6], 14'd0};
    reg [2:0] a_fn; reg a_s, a_z, a_m, a_f0, a_big; reg [7:0] a_e; reg [16:0] a_f; reg [31:0] a_w; reg [2:0] a_sh;
    always @(posedge clk) begin
        a_fn <= fn; a_s <= x[31]; a_z <= e == 8'd0; a_m <= e == 8'hFF; a_f0 <= x[22:6] == 17'd0; a_e <= e; a_f <= x[22:6]; a_sh <= sh[2:0]; a_big <= e >= 8'd134;      // |x| >= 128
        a_w <= (sh[9] || (|sh[8:5]) || e == 8'd0) ? 32'd0 : w0 >> {sh[4:3], 3'd0};
    end
    // ---- B: the rest of the shift; the row, D
    wire [31:0] w = a_w >> a_sh; wire [31:0] wn = (a_fn == EXP && a_s) ? ~w : w;
    wire [1:0] q = w[20:19] + {1'b0, a_fn == COS}; wire [18:0] u = w[18:0] ^ {19{q[0]}};      // SIN, COS: the quarter of the turn, where in it (backwards in every second one)
    wire odd = ~a_e[0];                                                    // the exponent without its bias
    reg [8:0] row; reg [14:0] d;
    always @(*) case (a_fn)
        RCP: begin row = {2'b00, a_f[16:10]}; d = 15'd0; end
        RSQ: begin row = {2'b01, odd, a_f[16:11]}; d = {{2{~a_f[10]}}, a_f[9:0], 3'b001}; end
        SQR: begin row = {3'b100, odd, a_f[16:12]}; d = {~a_f[11], a_f[10:0], 3'b001}; end
        EXP: begin row = {3'b101, wn[20:15]}; d = {{2{~wn[14]}}, wn[13:2], 1'b1}; end
        LOG: begin row = {3'b110, a_f[16:11]}; d = {{2{~a_f[10]}}, a_f[9:0], 3'b001}; end
        default: begin row = {3'b111, u[18:13]}; d = {{2{~u[12]}}, u[11:0], 1'b1}; end
    endcase
    wire signed [8:0] he = $signed({1'b0, a_e}) - 9'sd127; wire signed [7:0] h2 = he[8:1];      // (the exponent, its half rounded down)
    reg signed [21:0] b_a; reg [2:0] b_fn; reg b_s, b_z, b_nan, b_inf; reg signed [8:0] b_x; reg b_l0; reg signed [8:0] b_i;
    always @(posedge clk) begin
        b_fn <= a_fn; b_a <= a_fn == RCP ? $signed({1'b0, 1'b1, a_f, 3'b000}) : 22'($signed(d));      // RCP: m << 3
        b_l0 <= a_fn == LOG && a_f0;                                        // log2 of a power of two: the digits are 0
        b_x <= a_fn == RCP ? -he : a_fn == RSQ ? -9'(h2) : a_fn == SQR ? 9'(h2) : a_fn == EXP ? 9'($signed(wn[28:21])) : 9'sd0;      // times 2 ^ this
        b_i <= he;
        b_s <= a_fn == RCP ? a_s : (a_fn == SIN || a_fn == COS) ? q[1] ^ (a_s && a_fn == SIN) : a_fn == LOG ? he[8] || a_z || a_s : 1'b0;
        b_nan <= (a_m && !a_f0) || (a_fn == RSQ && a_s && !a_z) || (a_m && (a_fn == SIN || a_fn == COS));
        b_inf <= a_fn == RCP || a_fn == RSQ ? a_z : a_fn == SQR ? a_m && !a_s : a_fn == LOG ? a_m || a_z || a_s : a_fn == EXP && a_big && !a_s;
        b_z <= a_fn == RCP || a_fn == RSQ ? a_m : a_fn == SQR ? a_z || a_s : a_fn == EXP ? a_s && a_big : (a_fn == SIN || a_fn == COS) && w[18:0] == 19'd0 && !q[0];
    end
    wire [29:0] o0, o1; sfu_tab tab (.clk(clk), .a(row), .q({o1, o0}));
    wire [20:0] c0 = o0[20:0]; wire signed [17:0] c1 = {o1[8:0], o0[29:21]}; wire signed [10:0] c2 = o1[19:9]; wire [9:0] r0 = o1[29:20];
    // ---- C: c1 + D c2 (RCP: 1 - m r0)
    wire signed [33:0] s1 = $signed({c1, 14'd0}) + 34'(b_a * c2);
    reg signed [26:0] k_s; reg signed [14:0] k_d; reg [20:0] k_c0; reg [2:0] k_fn; reg k_s_, k_z, k_nan, k_inf, k_l0; reg signed [8:0] k_x, k_i;
    always @(posedge clk) begin
        k_s <= 27'(s1 >>> 6); k_d <= b_fn == RCP ? $signed({5'd0, r0}) : $signed(b_a[14:0]); k_c0 <= c0; {k_fn, k_s_, k_z, k_nan, k_inf, k_l0, k_x, k_i} <= {b_fn, b_s, b_z, b_nan, b_inf, b_l0, b_x, b_i};
    end
    // ---- D: c0 + D (..) (RCP: r0 + r0 (..))
    wire signed [43:0] s2 = $signed({1'b0, k_c0, 22'd0}) + 44'(k_s * k_d);
    reg [22:0] l_v; reg l_s, l_z, l_nan, l_inf; reg signed [8:0] l_x, l_i; reg l_g;
    always @(posedge clk) begin
        l_v <= k_l0 ? 23'd0 : k_fn == RCP ? {1'b0, 22'd0} | 23'(s2[34:12]) : s2[42:20]; {l_s, l_z, l_nan, l_inf, l_x, l_i} <= {k_s_, k_z, k_nan, k_inf, k_x, k_i}; l_g <= k_fn == LOG;
    end
    // ---- E: LOG: the exponent goes before the point; how many zeros there are
    wire [7:0] ip = l_g ? l_i[7:0] : {7'd0, l_v[22]};      // (log2 of 1 .. 2 stays below 1: nothing to carry)
    wire [29:0] v = {ip, l_v[21:0]} ^ {30{l_g && l_s}};
    wire [31:0] vz = {v, 2'b11}; wire [7:0] nz; wire [1:0] nl [7:0]; reg [2:0] hz;      // by fours: which is the first that is not 0, and where in it
    generate for (genvar i = 0; i < 8; i = i + 1) begin : by4 wire [3:0] q4 = vz[31-4*i-:4]; assign nz[i] = |q4; assign nl[i] = {~(q4[3] | q4[2]), ~q4[3] & (q4[2] | ~q4[1])}; end endgenerate
    always @(*) hz = (|nz[3:0]) ? ((|nz[1:0]) ? {2'd0, ~nz[0]} : {2'd1, ~nz[2]}) : ((|nz[5:4]) ? {2'd2, ~nz[4]} : {2'd3, ~nz[6]});
    wire [4:0] lz = {hz, nl[hz]};
    reg [29:0] m_v; reg [4:0] m_n; reg m_s, m_z, m_nan, m_inf; reg signed [8:0] m_x;
    always @(posedge clk) begin m_v <= v; m_n <= lz; {m_s, m_nan, m_inf, m_x} <= {l_s, l_nan, l_inf, l_x}; m_z <= l_z || (v == 30'd0); end
    // ---- F: the first one to the front
    wire [29:0] nv = m_v << m_n; reg [18:0] n_v; reg n_s, n_z, n_nan, n_inf; reg signed [9:0] n_e;
    always @(posedge clk) begin n_v <= nv[29:11]; {n_s, n_z, n_nan, n_inf} <= {m_s, m_z, m_nan, m_inf}; n_e <= 10'sd134 + 10'(m_x) - $signed({5'd0, m_n}); end
    // ---- y: rounded
    wire signed [26:0] r = $signed({n_e, n_v[17:1]}) + $signed({26'd0, n_v[0]}); wire signed [9:0] re = r[26:17];
    always @(posedge clk) y <= n_nan ? 32'h7FC00000 : (n_inf || (!n_z && re >= 10'sd255)) ? {n_s, 8'hFF, 23'd0} : (n_z || re <= 0) ? {n_s, 31'd0} : {n_s, re[7:0], r[16:0], 6'd0};
endmodule
