`default_nettype none
`timescale 1ns/1ns

// EDGES MADE SMOOTH ON THE WAY TO THE SCREEN (after FXAA; the same numbers as gt/new/aa.py)
// > The finished picture's pixels come in the order of the scan; the frame memory and the GPU see nothing of it: it takes no time from them.
// > An edge's pixel is blended with its neighbour across the edge, by how much it stands out of the 3 x 3 around it or by its place on its step
//   (HR pixels to the left and right, VR up and down).
// > hc, vc: the place of px (the counters of the video timing; px is there while hc < W, vc < H). The picture comes out VR lines and LAT clocks later.
// > Beside the picture its border goes on: the first row fills all lines, below the last row it is read again.
module aa_scan #(parameter W = 640, H = 480, HR = 8, VR = 4, MIN = 6) (
    input wire clk, input wire on,
    input wire [9:0] hc, vc, input wire [15:0] px,
    output reg [15:0] q
);
    // LAT = 1 (lines) + 1 (light) + 1 + HR (window) + 6 (S1 .. S6)
    localparam NR = 2 * VR + 1, P = 6, NW = 2 * HR + 1 + P;
    function automatic [7:0] luma(input [15:0] c); luma = {2'd0, c[15:11], 1'b0} + {1'b0, c[10:5], 1'b0} + {3'd0, c[4:0]}; endfunction
    function automatic [9:0] mag(input signed [10:0] v); mag = v[10] ? 10'(-v) : v[9:0]; endfunction

    // the lines: the VR + 1 newest rows as colours, the older ones as light
    reg [9:0] ax; reg [15:0] ap; reg av, first, below;
    always @(posedge clk) begin ax <= hc; ap <= px; av <= hc < W; first <= vc == 0; below <= vc >= H; end
    wire [15:0] c [0:VR+1]; wire [15:0] lc [0:VR]; wire [7:0] ll [VR+2:NR-1], l [0:NR-1];
    assign c[0] = below ? lc[0] : ap;
    genvar i, k;
    generate
        for (k = 0; k <= VR; k = k + 1) begin : lines
            (* syn_ramstyle = "block_ram" *) reg [15:0] m [0:1023]; reg [15:0] r;
            always @(posedge clk) begin if (av && vc < H + VR) m[ax] <= c[k]; r <= m[hc]; end
            assign lc[k] = r; assign c[k+1] = first ? c[0] : r;
        end
        for (k = 0; k <= VR + 1; k = k + 1) assign l[k] = luma(c[k]);
        for (k = VR + 2; k < NR; k = k + 1) begin : lights
            (* syn_ramstyle = "block_ram" *) reg [7:0] m [0:1023]; reg [7:0] r;
            always @(posedge clk) begin if (av && vc < H + VR) m[ax] <= l[k-1]; r <= m[hc]; end
            assign ll[k] = r; assign l[k] = first ? l[0] : r;
        end
    endgenerate

    // the window: w[row][n] is n clocks old; row 0 the newest (the lowest). The pixel in work is in row VR, HR + (stage) old
    reg [7:0] w [0:NR-1][0:NW-1]; reg [15:0] z [0:2][0:HR+P]; reg [7:0] l1 [0:NR-1]; reg [15:0] c1 [0:2]; reg s1, v1; integer a, b;
    always @(posedge clk) begin
        s1 <= ax == 0; v1 <= av;
        for (a = 0; a < NR; a = a + 1) begin
            l1[a] <= l[a];
            for (b = 0; b < NW; b = b + 1) if (b == 0) w[a][0] <= v1 ? l1[a] : w[a][0]; else w[a][b] <= s1 && b <= 2 * HR ? l1[a] : w[a][b-1];
        end
        for (a = 0; a < 3; a = a + 1) begin
            c1[a] <= c[VR-1+a];
            for (b = 0; b <= HR + P; b = b + 1) if (b == 0) z[a][0] <= v1 ? c1[a] : z[a][0]; else z[a][b] <= s1 && b <= HR + 1 ? c1[a] : z[a][b-1];
        end
    end

    // S1: sums and differences of the 3 x 3
    wire [7:0] M = w[VR][HR], U = w[VR+1][HR], D = w[VR-1][HR], L = w[VR][HR+1], R = w[VR][HR-1], UL = w[VR+1][HR+1], UR = w[VR+1][HR-1], DL = w[VR-1][HR+1], DR = w[VR-1][HR-1];
    function automatic [9:0] bend(input [7:0] p, m, n); bend = mag($signed({3'd0, p}) + $signed({3'd0, n}) - $signed({2'd0, m, 1'b0})); endfunction
    function automatic [7:0] mx(input [7:0] p, n); mx = p > n ? p : n; endfunction
    function automatic [7:0] mn(input [7:0] p, n); mn = p < n ? p : n; endfunction
    reg [7:0] hi, lo, m1, u1, d1, e1, f1; reg [11:0] sum; reg [11:0] eh, ev;
    always @(posedge clk) begin
        hi <= mx(mx(mx(U, D), mx(L, R)), M); lo <= mn(mn(mn(U, D), mn(L, R)), M); m1 <= M; u1 <= U; d1 <= D; e1 <= L; f1 <= R;
        sum <= {2'd0, {1'b0, U} + {1'b0, D}, 1'b0} + {2'd0, {1'b0, L} + {1'b0, R}, 1'b0} + UL + UR + DL + DR;
        eh <= bend(UL, L, DL) + {bend(U, M, D), 1'b0} + bend(UR, R, DR); ev <= bend(UL, U, UR) + {bend(L, M, R), 1'b0} + bend(DL, D, DR);
    end
    // S2: is it an edge, which way does it run (h: along the row), on which side (s: above or left)
    wire h_ = eh >= ev; wire [7:0] g1 = h_ ? u1 : e1, g2 = h_ ? d1 : f1; wire [7:0] a1 = 8'(mag($signed({3'd0, g1}) - $signed({3'd0, m1}))), a2 = 8'(mag($signed({3'd0, g2}) - $signed({3'd0, m1}))); wire [7:0] rg_ = hi - lo;
    wire signed [12:0] t_ = $signed({1'b0, sum}) - $signed({2'b0, m1, 3'd0}) - $signed({3'b0, m1, 2'd0});
    reg h, s, e2; reg [7:0] G, rg; reg [8:0] two; reg up; reg [11:0] t;
    always @(posedge clk) begin
        h <= h_; s <= a1 >= a2; G <= a1 >= a2 ? a1 : a2; two <= m1 + (a1 >= a2 ? g1 : g2); up <= m1 < (a1 >= a2 ? g1 : g2); rg <= rg_; e2 <= rg_ >= MIN && rg_ >= hi[7:3]; t <= t_[12] ? 12'(-t_) : t_[11:0];
    end
    // S3: along the edge: where is the step's end, and to which side does it go there; how much the pixel stands out: 4 t / 3 rg against the steps of 12 smoothstep^2
    reg [HR:1] n0, n1, v0, v1_; reg h3, s3, e3, up3; reg [3:0] k3;
    (* syn_dspstyle = "logic" *) wire [9:0] r3 = {1'b0, rg, 1'b0} + rg; wire [13:0] t4 = {t, 2'd0};
    generate for (i = 1; i <= HR; i = i + 1) begin : along
        localparam C = HR + 2;                                            // (two clocks after the window)
        wire [7:0] p0, o0, p1, o1;
        if (i <= VR) begin assign p0 = h ? w[VR][C+i] : w[VR+i][C], o0 = h ? (s ? w[VR+1][C+i] : w[VR-1][C+i]) : (s ? w[VR+i][C+1] : w[VR+i][C-1]), p1 = h ? w[VR][C-i] : w[VR-i][C], o1 = h ? (s ? w[VR+1][C-i] : w[VR-1][C-i]) : (s ? w[VR-i][C+1] : w[VR-i][C-1]); end
        else begin assign p0 = w[VR][C+i], o0 = s ? w[VR+1][C+i] : w[VR-1][C+i], p1 = w[VR][C-i], o1 = s ? w[VR+1][C-i] : w[VR-1][C-i]; end
        wire signed [10:0] d0 = $signed({3'd0, p0}) + $signed({3'd0, o0}) - $signed({2'd0, two}), d1_ = $signed({3'd0, p1}) + $signed({3'd0, o1}) - $signed({2'd0, two});
        always @(posedge clk) begin n0[i] <= {mag(d0), 1'b0} >= {3'd0, G}; n1[i] <= {mag(d1_), 1'b0} >= {3'd0, G}; v0[i] <= d0[10]; v1_[i] <= d1_[10]; end
    end endgenerate
    always @(posedge clk) begin
        h3 <= h; s3 <= s; e3 <= e2; up3 <= up;
        k3 <= t4 >= r3 * 15 ? 4'd12 : t4 >= r3 * 14 ? 4'd11 : t4 >= r3 * 13 ? 4'd10 : t4 >= r3 * 12 ? 4'd9 : t4 >= r3 * 11 ? 4'd7 : t4 >= {r3, 3'd0} + {r3, 1'b0} ? 4'd6 : t4 >= {r3, 3'd0} + r3 ? 4'd4 : t4 >= {r3, 3'd0} ? 4'd3 : t4 >= r3 * 7 ? 4'd2 : t4 >= r3 * 5 ? 4'd1 : 4'd0;
    end
    // S4: the nearer end (none: the reach)
    reg [3:0] d0, d1_; reg z0, z1; integer j; reg [3:0] m0, m1_; reg y0, y1, h4, s4, e4, up4; reg [3:0] k4; wire [3:0] lim = h3 ? 4'(HR) : 4'(VR);
    always @* begin
        d0 = lim; z0 = v0[lim]; d1_ = lim; z1 = v1_[lim];
        for (j = HR; j >= 1; j = j - 1) begin if (n0[j] && j <= lim) begin d0 = 4'(j); z0 = v0[j]; end if (n1[j] && j <= lim) begin d1_ = 4'(j); z1 = v1_[j]; end end
    end
    always @(posedge clk) begin m0 <= d0; m1_ <= d1_; y0 <= z0; y1 <= z1; h4 <= h3; s4 <= s3; e4 <= e3; up4 <= up3; k4 <= k3; end
    // S5: 16 (1/2 - near / all), or what S3 found
    wire near0 = m0 <= m1_; wire [3:0] near = near0 ? m0 : m1_, other = near0 ? m1_ : m0; wire side = near0 ? y0 : y1; reg [3:0] place [0:255]; integer n, f;
    initial for (n = 0; n < 16; n = n + 1) for (f = 0; f < 16; f = f + 1) place[n * 16 + f] = n == 0 || f < n ? 0 : (17 * (n + f) - 32 * n) / (2 * (n + f));
    wire [3:0] pl = up4 != side ? place[{near, other}] : 4'd0;
    reg [3:0] kk; reg h5, s5;
    always @(posedge clk) begin kk <= !e4 || !on ? 4'd0 : pl > k4 ? pl : k4; h5 <= h4; s5 <= s4; end
    // S6: the blend. The outermost pixels stay
    wire [15:0] own = z[1][HR+5], oth = h5 ? (s5 ? z[2][HR+5] : z[0][HR+5]) : (s5 ? z[1][HR+6] : z[1][HR+4]);
    localparam LAT = HR + 9; wire [9:0] ox = hc - 10'(LAT - 1), oy = vc - 10'(VR);
    wire [3:0] kb = ox == 0 || ox == W - 1 || oy == 0 || oy == H - 1 ? 4'd0 : kk; wire [4:0] ka = 5'd16 - kb;
    (* syn_dspstyle = "logic" *) wire [9:0] br = own[15:11] * ka + oth[15:11] * kb + 10'd8, bb = own[4:0] * ka + oth[4:0] * kb + 10'd8; (* syn_dspstyle = "logic" *) wire [10:0] bg = own[10:5] * ka + oth[10:5] * kb + 11'd8;
    always @(posedge clk) q <= {br[8:4], bg[9:4], bb[8:4]};
endmodule
`default_nettype wire
