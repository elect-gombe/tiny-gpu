`default_nettype none
// The edges of a triangle in a band, a triangle a cycle (band_ctl's R_CHK .. R_WR, spread over six stages): the box, clipped to
// the frame and the band, then the edge functions at the box's first pixel. Triangles without a pixel centre in the box are dropped.
module tri_setup #(parameter CB = 10, parameter EW = 24, parameter SLB = 5, parameter BH = 12, parameter FB_W = 320, parameter FB_H = 240, parameter TILE = 0) (
    input wire clk, input wire reset, input wire [CB-1:0] band_y0, input wire [CB-1:0] band_x0,    // TILE: clipped to 64 columns from band_x0 too
    input wire i_v, output wire i_ready, input wire [31:0] i_p0, input wire [31:0] i_p1, input wire [31:0] i_p2, input wire i_neg, input wire [15:0] i_z, input wire [SLB-1:0] i_slot,
    output wire o_v, input wire o_ready, output wire [CB-1:0] o_x0, output wire [CB-1:0] o_x1, output wire [CB-1:0] o_y0, output wire [CB-1:0] o_y1,
    output wire signed [EW-1:0] o_e [0:2], output wire signed [15:0] o_a [0:2], output wire signed [15:0] o_b [0:2],
    output wire [31:0] o_org, output wire [15:0] o_z, output wire [SLB-1:0] o_slot,
    output wire busy, input wire [SLB-1:0] near_s, input wire [SLB-1:0] near_n, output reg near            // a slot in near_s .. near_s + near_n is in use here
);
    reg [5:0] v; reg [SLB-1:0] sl [0:5]; reg [31:0] p [0:4][0:2]; reg ng [0:2]; reg [15:0] z [0:5];
    wire en = !v[5] || o_ready;
    assign i_ready = en; assign busy = |v; assign o_v = v[5];
    // 1: least and most x, y
    function automatic signed [15:0] mn(input signed [15:0] a, input signed [15:0] b, input signed [15:0] c);
        begin mn = a < b ? (a < c ? a : c) : (b < c ? b : c); end endfunction      // (side by side: timing)
    function automatic signed [15:0] mx(input signed [15:0] a, input signed [15:0] b, input signed [15:0] c);
        begin mx = a < b ? (b < c ? c : b) : (a < c ? c : a); end endfunction
    reg signed [15:0] xn, xm, yn, ym;
    // 2: the box
    wire signed [16:0] fx0 = ($signed({xn[15], xn}) + 17'sd7) >>> 4, fx1 = ($signed({xm[15], xm}) - 17'sd8) >>> 4;
    wire signed [16:0] fy0 = ($signed({yn[15], yn}) + 17'sd7) >>> 4, fy1 = ($signed({ym[15], ym}) - 17'sd8) >>> 4;
    wire signed [16:0] a0 = TILE ? $signed(17'(band_x0)) : 17'sd0;
    wire signed [16:0] a1 = (TILE && $signed(17'(band_x0)) + 17'sd63 < FB_W - 1) ? $signed(17'(band_x0)) + 17'sd63 : 17'(FB_W - 1);
    wire signed [16:0] x0 = fx0[16] ? 17'sd0 : {fx0[16:1], 1'b0}, x1 = (fx1 > a1) ? a1 : fx1;
    wire signed [16:0] y0 = fy0[16] ? 17'sd0 : {fy0[16:1], 1'b0}, y1 = (fy1 > FB_H - 1) ? FB_H - 1 : fy1;
    wire signed [16:0] b0 = $signed({7'd0, band_y0}), b1 = b0 + BH - 1;
    wire none = fx0 > x1 || fx1[16] || fy0 > y1 || fy1[16] || y0 > b1 || y1 < b0 || TILE && x1 < a0;
    reg [CB-1:0] cx0 [2:5], cx1 [2:5], cy0 [2:5], cy1 [2:5];
    // 3: A, B, distances; 4: products; 5: sums
    reg signed [15:0] a3 [0:2], bb3 [0:2], a4 [0:2], b4 [0:2], a5 [0:2], b5 [0:2]; reg signed [16:0] dx [0:2], dy [0:2];
    reg signed [32:0] pa [0:2], pb [0:2]; reg [2:0] tl; reg [EW-1:0] e5 [0:2]; reg [31:0] org5;
    wire signed [15:0] ea [0:2], eb [0:2]; wire [32:0] es [0:2];
    for (genvar k = 0; k < 3; k = k + 1) begin : ed
        wire signed [15:0] xa = p[2][k][15:0], ya = p[2][k][31:16], xb = p[2][(k + 1) % 3][15:0], yb = p[2][(k + 1) % 3][31:16];
        assign ea[k] = ng[2] ? yb - ya : ya - yb;
        assign eb[k] = ng[2] ? xa - xb : xb - xa;
        assign es[k] = pa[k] + pb[k] - {32'd0, !tl[k]};
        // TILE: inside a tile an edge's value moves by less than 2^22 (63 columns, 63 lines, slopes of 16 bits), so one further away than that keeps its sign: cut off there, 24 bits
        // do for a picture of 1024 x 1024 too
        wire signed [28:0] ev = es[k][32:4]; wire far = TILE && !(&ev[28:22] || ~|ev[28:22]);
        assign o_e[k] = e5[k]; assign o_a[k] = a5[k]; assign o_b[k] = b5[k];
        always @(posedge clk) if (en) begin
            a3[k] <= ea[k]; bb3[k] <= eb[k];
            dx[k] <= $signed({3'b000, cx0[2], 4'b1000}) - xa; dy[k] <= $signed({3'b000, cy0[2], 4'b1000}) - ya;
            pa[k] <= a3[k] * dx[k]; pb[k] <= bb3[k] * dy[k]; tl[k] <= (a3[k] > 0) || (a3[k] == 0 && bb3[k] > 0); a4[k] <= a3[k]; b4[k] <= bb3[k];
            e5[k] <= far ? EW'($signed({ev[28], {22{!ev[28]}}})) : es[k][EW+3:4]; a5[k] <= a4[k]; b5[k] <= b4[k];
        end
    end
    assign o_x0 = cx0[5]; assign o_x1 = cx1[5]; assign o_y0 = cy0[5]; assign o_y1 = cy1[5]; assign o_org = org5; assign o_z = z[5]; assign o_slot = sl[5];
    always @(posedge clk) begin
        if (reset) v <= '0;
        else if (en) v <= {v[4:2], v[1] && !none, v[0], i_v};
        if (en) begin
            p[0][0] <= i_p0; p[0][1] <= i_p1; p[0][2] <= i_p2; ng[0] <= i_neg; z[0] <= i_z; sl[0] <= i_slot;
            for (int s = 1; s < 6; s = s + 1) begin z[s] <= z[s-1]; sl[s] <= sl[s-1]; end
            for (int s = 1; s < 5; s = s + 1) for (int k = 0; k < 3; k = k + 1) p[s][k] <= p[s-1][k];
            ng[1] <= ng[0]; ng[2] <= ng[1]; org5 <= p[4][0];
            xn <= mn(p[0][0][15:0], p[0][1][15:0], p[0][2][15:0]); xm <= mx(p[0][0][15:0], p[0][1][15:0], p[0][2][15:0]);
            yn <= mn(p[0][0][31:16], p[0][1][31:16], p[0][2][31:16]); ym <= mx(p[0][0][31:16], p[0][1][31:16], p[0][2][31:16]);
            cx0[2] <= (TILE && x0 < a0) ? a0[CB-1:0] : x0[CB-1:0]; cx1[2] <= x1[CB-1:0]; cy0[2] <= y0 < b0 ? b0[CB-1:0] : y0[CB-1:0]; cy1[2] <= y1 > b1 ? b1[CB-1:0] : y1[CB-1:0];
            for (int s = 3; s < 6; s = s + 1) begin cx0[s] <= cx0[s-1]; cx1[s] <= cx1[s-1]; cy0[s] <= cy0[s-1]; cy1[s] <= cy1[s-1]; end
        end
    end
    always @(*) begin near = 1'b0; for (int s = 0; s < 6; s = s + 1) if (v[s] && SLB'(sl[s] - near_s) <= near_n) near = 1'b1; end
endmodule
