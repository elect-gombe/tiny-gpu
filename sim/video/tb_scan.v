`timescale 1ns/1ps
// The 20K's way to the screen: fb_scan.sv with two frames of an SDRAM that answers after 10 to 200 cycles, video_dvi.sv at twice the size. The TMDS symbols of four fields go to
// scan.txt for check_scan.py; the other frame is asked for in the middle of the second field.
module tb;
    reg pclk = 0, clk = 0, reset = 1; always #19.841 pclk = ~pclk; always #7.936 clk = ~clk;
    parameter integer TILE = 0, W = 320, H = 240; localparam [20:0] F1 = W > 512 ? 21'h1A0000 : 21'h10000;
    reg [15:0] fb [0:W*H-1]; wire [15:0] d; wire [9:0] t0, t1, t2, x, y; wire fs, rs; reg flip = 0; wire [20:0] shown;
    wire req; wire [20:0] a; wire [5:0] nb; reg ack = 0, v = 0; reg [31:0] q; integer k = 0, w = 0, seed = 1; reg [20:0] at; reg on = 0, dn = 0;
    fb_scan #(.TILE(TILE), .FB_W(W), .FB_H(H)) scan (.wide(W > 512), .clk(clk), .reset(reset), .base(flip ? F1 : 21'd0), .shown(shown), .m_req(req), .m_we(), .m_addr(a), .m_nb(nb), .m_ack(ack), .m_rd_valid(v), .m_rdata(q), .m_done(dn),
        .pclk(pclk), .preset(reset), .fb_x(x), .fb_y(y), .row_start(rs), .frame_start(fs), .fb_rdata(d));
    video_dvi vid (.clk(pclk), .reset(reset), .fb_raddr(), .fb_rdata(d), .tmds0(t0), .tmds1(t1), .tmds2(t2), .frame_start(fs), .fb_x(x), .fb_y(y), .row_start(rs));
    wire f1 = at >= F1; wire [20:0] ao = f1 ? at - F1 : at;
    wire [18:0] p = W > 512 ? ao[17:9] * 640 + ao[8:0] * 2 : ao[15:8] * 320 + ao[7:0] * 2;
    always @(posedge clk) begin
        ack <= 0; v <= 0; dn <= 0;
        if (!on) begin if (req && !ack) begin on <= 1; at <= a; k <= 8 * nb; w <= 10 + $unsigned($random(seed)) % 190; ack <= 1; end end
        else if (w != 0) w <= w - 1;
        else if (k == 0) begin on <= 0; dn <= 1; end
        else begin v <= 1; q <= {fb[p + 1], fb[p]} ^ {32{f1}}; at <= at + 1; k <= k - 1; if (k % 8 == 1) w <= $unsigned($random(seed)) % 12; end      // (the second frame: all bits the other way round)
    end
    integer f, i;
    initial begin
        $readmemh("fb.hex", fb); f = $fopen("scan.txt", "w"); #1000 reset = 0;
        for (i = 0; i < 4 * 800 * 525 + 10; i = i + 1) begin @(posedge pclk); #1 $fdisplay(f, "%h %h %h", t2, t1, t0); if (i == 800 * 525 + 100000) flip = 1; end
        $fclose(f); $finish;
    end
endmodule
