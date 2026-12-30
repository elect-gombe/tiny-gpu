`default_nettype none
`timescale 1ns/1ns

// DVI VIDEO OUT (640 x 480 @ 60 Hz, 25.2 MHz pixel clock)
// > Reads the 128 x 96 RGB565 colour buffer and shows each pixel as a 5 x 5 block.
// > Produces the three TMDS 10-bit symbols per pixel clock (ch 0 blue + syncs, ch 1 green,
//   ch 2 red), bit 0 first. The board wrapper serialises them (OSER10) and drives the pins.
// > The colour buffer has a one-cycle read latency; syncs and blanking are delayed to match.
module video_dvi #(
    parameter FB_W = 128,
    parameter FB_H = 96,
    parameter SCALE = 5,
    parameter AA = 0,                   // 1: edges made smooth on the way (aa_scan.sv; 640 x 480 only): the picture comes 4 lines and 17 pixels later
    parameter TAB = 1                   // 1: the encoders are two block RAMs (tmds_tab.sv), 0: logic (260 LUTs)
) (
    input wire clk,                     // pixel clock
`ifndef TG_BIG
    input wire clk5,                    // TAB = 2: five times clk, from the same PLL (the serialisers' clock)
    input wire clk_gpu,                 // TAB = 2: half of clk5, for the table of the reciprocals (fp_exec.sv, RCPX) that has its place here too:
    input wire [6:0] rcp_a,             //          rcp_a from a register on clk_gpu, read at the clk5 edge between,
    output wire [9:0] rcp_q,            //          rcp_q to a register on clk_gpu
`endif
    input wire reset,
    input wire aa_on,                   // (AA) 0: the picture as it is
    output reg [$clog2(FB_W*FB_H)-1:0] fb_raddr,
    input wire [15:0] fb_rdata,
    output wire [9:0] tmds0,
    output wire [9:0] tmds1,
    output wire [9:0] tmds2,
    output wire frame_start,            // one pulse at the first visible pixel of a frame
    output wire [9:0] fb_x,             // the same position as column and row (fb_raddr = y * FB_W + x)
    output wire [9:0] fb_y,
    output wire row_start               // one pulse at the start of the first video line of each row
);
    localparam HV = 640, HFP = 16, HS = 96, HBP = 48, HT = 800;
    localparam VV = 480, VFP = 10, VS = 2, VBP = 33, VT = 525;
    localparam XB = $clog2(FB_W);

    reg [9:0] hc, vc;
    reg [2:0] sx, sy;                   // position inside the 5 x 5 block
    reg [XB-1:0] fx;                    // colour buffer column
    reg [$clog2(FB_W*FB_H)-1:0] row;    // address of the first pixel of the current row
    reg [9:0] fy;
    assign fb_x = fx;
    assign fb_y = fy;

    wire h_vis = hc < HV;
    wire v_vis = vc < VV;
    wire de0 = h_vis && v_vis;
    wire hs0 = !(hc >= HV + HFP && hc < HV + HFP + HS);   // negative sync
    wire vs0 = !(vc >= VV + VFP && vc < VV + VFP + VS);

    always @(posedge clk) begin
        if (reset) begin
            hc <= 0; vc <= 0; sx <= 0; sy <= 0; fx <= 0; row <= 0; fy <= 0;
        end else begin
            if (hc == HT - 1) begin
                hc <= 0;
                sx <= 0; fx <= 0;
                if (vc == VT - 1) begin
                    vc <= 0; sy <= 0; row <= 0; fy <= 0;
                end else begin
                    vc <= vc + 1'b1;
                    if (v_vis) begin
                        if (sy == SCALE - 1) begin sy <= 0; row <= row + FB_W; fy <= fy + 1'b1; end
                        else sy <= sy + 1'b1;
                    end
                end
            end else begin
                hc <= hc + 1'b1;
                if (h_vis) begin
                    if (sx == SCALE - 1) begin sx <= 0; fx <= fx + 1'b1; end
                    else sx <= sx + 1'b1;
                end
            end
        end
    end
    always @(*) fb_raddr = row + fx;
    assign frame_start = (hc == 0) && (vc == 0);
    assign row_start = (hc == 0) && v_vis && (sy == 0);

    // one cycle for the buffer read
    reg de1, hs1, vs1;
    wire [15:0] fb_px;
    generate if (AA) begin : smooth
        localparam LAT = 17, LINES = 4;
        reg [9:0] h1, v1; always @(posedge clk) begin h1 <= hc; v1 <= vc; end
        aa_scan #(.W(HV), .H(VV), .VR(LINES)) u (.clk(clk), .on(aa_on), .hc(h1), .vc(v1), .px(fb_rdata), .q(fb_px));
        // where the picture that comes out is: hc, vc of LAT pixels and LINES lines ago
        wire back = hc < LAT; wire [9:0] h2 = back ? hc + 10'(HT - LAT) : hc - 10'(LAT), v = vc - 10'(LINES) - back, v2 = vc < LINES + back ? v + 10'(VT) : v;
        always @(posedge clk) begin de1 <= h2 < HV && v2 < VV; hs1 <= !(h2 >= HV + HFP && h2 < HV + HFP + HS); vs1 <= !(v2 >= VV + VFP && v2 < VV + VFP + VS); end
    end else begin : plain
        assign fb_px = fb_rdata;
        always @(posedge clk) begin de1 <= de0; hs1 <= hs0; vs1 <= vs0; end
    end endgenerate
    wire [7:0] r = {fb_px[15:11], fb_px[15:13]};
    wire [7:0] g = {fb_px[10:5], fb_px[10:9]};
    wire [7:0] b = {fb_px[4:0], fb_px[4:2]};

`ifdef TG_BIG
    generate if (TAB) begin : tab
        wire [13:0] q0, q1, q2;
        tmds_tab #(.SIX(0)) t0 (.clk(clk), .rst(reset), .a({q0[13:10], !de1, de1 ? fb_px[4:0] : {3'd0, vs1, hs1}}), .q(q0),
                                .rst_b(reset), .b({q2[13:10], !de1, de1 ? fb_px[15:11] : 5'd0}), .qb(q2));
        tmds_tab #(.SIX(1)) t1 (.clk(clk), .rst(reset || !de1), .a({q1[13:10], fb_px[10:5]}), .q(q1), .rst_b(1'b1), .b(10'd0), .qb());
        assign tmds0 = q0[9:0] ^ 10'h354; assign tmds1 = q1[9:0] ^ 10'h354; assign tmds2 = q2[9:0] ^ 10'h354;
`else
    generate if (TAB == 2) begin : tab3
        // A pixel is five cycles of clk5, edges 0 (clk's) to 4. Port A reads blue at edge 2 and green at edge 4. Port B reads for the GPU at
        // every edge between two of clk_gpu, and red at edge 2 or 3, whichever is not one of those. The serialisers take all three with
        // clk's next edge (one pixel earlier than TAB = 1). Colour and syncs have two cycles to the first read (band_host.sdc).
        reg tp = 1'b0; reg [4:1] p = 4'd0; reg grn = 1'b0;
        always @(posedge clk) tp <= !tp;
        always @(posedge clk5) begin p <= {p[3:1], tp}; grn <= p[1] ^ p[3]; end      // grn: edges 2 to 4
        wire rd_b = p[1] ^ p[2], rd_g = p[3] ^ p[4];                                // before edges 2 and 4
        reg [14:0] qb = 15'd0, qr = 15'd0; reg [3:0] sg = 4'd0;                     // blue's and red's words; green's disparity
        wire [14:0] qa, qo;
        wire mid; clk_mid u_mid (.clk(clk_gpu), .clk2(clk5), .mid(mid));
        wire rd_r = (p[1] ^ p[3]) && !mid; reg got_r = 1'b0;                        // before edges 2 and 3
        always @(posedge clk5) begin got_r <= rd_r; if (got_r) qr <= qo; end
        assign rcp_q = qo[9:0];
        always @(posedge clk5) begin if (rd_g) qb <= qa; if (rd_b) sg <= qa[13:10]; end
        wire [4:0] lo_b = {fb_px[4:2], de1 ? fb_px[1:0] : {vs1, hs1}};
        tmds_tab3 t (.clk(clk5), .ce(rd_b || rd_g), .a(grn ? {de1 ? sg : 4'd13, fb_px[10] || !de1, fb_px[9:7], fb_px[6:5] & {2{de1}}} : {de1 ? qb[14:10] : 5'd27, lo_b}), .q(qa),
                     .ce_b(mid || rd_r), .b(mid ? {3'b111, rcp_a} : {de1 ? qr[14:10] : 5'd27, fb_px[15:13], fb_px[12:11] & {2{de1}}}), .qb(qo));
        assign tmds0 = qb[9:0]; assign tmds1 = qa[9:0]; assign tmds2 = qr[9:0];
    end else if (TAB) begin : tab
        wire [13:0] q0, q2;
        tmds_tab #(.SIX(0)) t0 (.clk(clk), .rst(reset), .a({q0[13:10], !de1, de1 ? fb_px[4:0] : {3'd0, vs1, hs1}}), .q(q0),
                                .rst_b(reset), .b({q2[13:10], !de1, de1 ? fb_px[15:11] : 5'd0}), .qb(q2));
        tmds_encode e1 (.clk(clk), .reset(reset), .d(g), .c(2'b00), .de(de1), .q(tmds1));      // green: no block RAM of its own
        assign tmds0 = q0[9:0] ^ 10'h354; assign tmds2 = q2[9:0] ^ 10'h354;
`endif
    end else begin : enc
        tmds_encode e0 (.clk(clk), .reset(reset), .d(b), .c({vs1, hs1}), .de(de1), .q(tmds0));
        tmds_encode e1 (.clk(clk), .reset(reset), .d(g), .c(2'b00), .de(de1), .q(tmds1));
        tmds_encode e2 (.clk(clk), .reset(reset), .d(r), .c(2'b00), .de(de1), .q(tmds2));
    end endgenerate
endmodule

// TMDS 8b/10b encoder (DVI 1.0, section 3.2.2), registered output
module tmds_encode (
    input wire clk,
    input wire reset,
    input wire [7:0] d,
    input wire [1:0] c,                 // {c1, c0} during blanking
    input wire de,
    output reg [9:0] q
);
    function automatic [3:0] ones8(input [7:0] v);
        ones8 = v[0] + v[1] + v[2] + v[3] + v[4] + v[5] + v[6] + v[7];
    endfunction
    wire [3:0] n1d = ones8(d);
    wire use_xnor = (n1d > 4) || (n1d == 4 && !d[0]);
    reg [8:0] qm;
    always @(*) begin
        qm[0] = d[0];
        for (int i = 1; i < 8; i = i + 1)
            qm[i] = use_xnor ? ~(qm[i-1] ^ d[i]) : (qm[i-1] ^ d[i]);
        qm[8] = !use_xnor;
    end
    wire [3:0] n1q = ones8(qm[7:0]);
    wire signed [4:0] diff = $signed({1'b0, n1q}) - $signed(5'd4);      // (n1 - n0) / 2
    reg signed [4:0] cnt;                                                // running disparity / 2

    always @(posedge clk) begin
        if (reset) begin
            cnt <= 0;
            q <= 10'b1101010100;
        end else if (!de) begin
            cnt <= 0;
            case (c)
                2'b00: q <= 10'b1101010100;
                2'b01: q <= 10'b0010101011;
                2'b10: q <= 10'b0101010100;
                default: q <= 10'b1010101011;
            endcase
        end else if (cnt == 0 || diff == 0) begin
            q <= {~qm[8], qm[8], qm[8] ? qm[7:0] : ~qm[7:0]};
            cnt <= qm[8] ? cnt + diff : cnt - diff;
        end else if ((cnt > 0 && diff > 0) || (cnt < 0 && diff < 0)) begin
            q <= {1'b1, qm[8], ~qm[7:0]};
            cnt <= cnt + {3'b0, qm[8]} - diff;
        end else begin
            q <= {1'b0, qm[8], qm[7:0]};
            cnt <= cnt - {3'b0, !qm[8]} + diff;
        end
    end
endmodule
