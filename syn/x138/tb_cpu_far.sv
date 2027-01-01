// The CPU's side with a wide address (MA = 26): a job (cmds.txt, frame.hex: driver/test/ws_sim.c with TG_WIDE=1) started by the CPU's own writes, as the kernel driver does them, and not by SPI; then its picture
// is put on the screen by IO word 134 and every pixel that goes out is compared with the memory. A stand-in for ae350_cpu.sv plays the writes. SYSP: the build's parameters. PASS or FAIL
`timescale 1ns/1ns
module ae350_cpu #(parameter CPU_ROM = "", parameter RSTW = 23, parameter BIG = 0) (
    input wire clk, core_clk, reset, output reg io_we, io_re, output reg [9:0] io_a, output reg [31:0] io_d, input wire [31:0] io_q, input wire io_ready,
    output wire m_req, m_we, output wire [20:0] m_addr, input wire m_ack, m_wr_next, output wire [31:0] m_wdata, input wire m_rd_valid, input wire [31:0] m_rdata, input wire m_done,
    output wire b_req, b_we, output wire [27:0] b_addr, output wire [127:0] b_wdata, input wire b_ack, b_wr_next, b_wdone, b_rd_valid, input wire [127:0] b_rdata,
    input wire rxd, output wire txd, fl_sck, fl_mosi, fl_cs, input wire fl_miso, output wire [2:0] sd_o, input wire [2:0] sd_i, input wire [1:0] ev); assign sd_o = 3'b110;
    assign txd = 1'b1, fl_sck = 1'b0, fl_mosi = 1'b0, fl_cs = 1'b0;
    assign m_req = 1'b0, m_we = 1'b0, m_addr = 21'd0, m_wdata = 32'd0, b_req = 1'b0, b_we = 1'b0, b_addr = 28'd0, b_wdata = 128'd0;
    initial begin io_we = 0; io_re = 0; io_a = 0; io_d = 0; end
    task wr(input integer w, input [31:0] v); begin
        @(negedge clk); io_a = 10'(4 * w); io_d = v; io_we = 1; while (!io_ready) @(negedge clk); @(negedge clk); io_we = 0; end endtask
    task rd(output [31:0] v); begin
        @(negedge clk); io_a = 0; io_re = 1; while (!io_ready) @(negedge clk); @(negedge clk); io_re = 0; v = io_q; end endtask
endmodule
module tb;
    localparam MA = 26, XN = 14;
    reg clk = 0, rst = 1, pclk = 0; always #5 clk = !clk; initial #3 forever #10 pclk = !pclk;
    wire [XN-1:0] xq, xw, xa, xn, xv, xd; wire [XN*MA-1:0] xad; wire [XN*6-1:0] xnb; wire [XN*128-1:0] xwd, xrd; wire [15:0] fb_d; wire [9:0] fx, fy; wire row_start, frame_start;
    band_host_system #(`SYSP, .MA(MA), .MCU(2), .CPU_BIG(1)) sys (.clk(clk), .btn_reset(rst), .uart_rx(1'b1), .core_clk(1'b0), .spi_sclk(1'b0), .spi_mosi(1'b0), .spi_cs_n(1'b1),
        .pclk(pclk), .preset(rst), .fb_x(fx), .fb_y(fy), .row_start(row_start), .frame_start(frame_start), .fb_d(fb_d),
        .x_req(xq), .x_we(xw), .x_addr(xad), .x_nb(xnb), .x_wdata(xwd), .x_ack(xa), .x_wr_next(xn), .x_rd_valid(xv), .x_done(xd), .x_rdata(xrd), .b_ack(1'b0), .b_wr_next(1'b0), .b_wdone(1'b0), .b_rd_valid(1'b0), .b_rv2(1'b0), .b_rdata(128'd0));
    ddr_dut #(.MA(MA), .XN(XN), .RD(14'b00001111101111), .WR(14'b00110011010000), .WIDE(14'b11011010001110)) ddr (.clk(clk), .rst(rst), .req(xq), .we(xw), .addr(xad), .nb(xnb), .wdata(xwd), .ack(xa), .wr_next(xn), .rd_valid(xv), .done(xd), .rdata(xrd),
        .b_req(1'b0), .b_we(1'b0), .b_addr(28'd0), .b_wdata(128'd0), .b_ack(), .b_wr_next(), .b_wdone(), .b_rd_valid(), .b_rv2(), .b_rdata());
    video_dvi #(.FB_W(640), .FB_H(480), .SCALE(1)) vid (.clk(pclk), .reset(rst), .fb_raddr(), .fb_rdata(fb_d), .tmds0(), .tmds1(), .tmds2(), .frame_start(frame_start), .fb_x(fx), .fb_y(fy), .row_start(row_start));
    memarr #(MA) mem ();
    reg [9:0] px, py; reg on = 0; integer good = 0, bad = 0, k; reg [31:0] w; reg [MA-1:0] fb = 0;
    always @(negedge pclk) begin
        if (on && px < 640 && py < 480) begin w = mem.mem[fb + 512 * py + px / 2]; if (fb_d === (px[0] ? w[31:16] : w[15:0])) good = good + 1; else begin bad = bad + 1; if (bad < 4) $display("pixel %0d, %0d: %h", px, py, fb_d); end end
        px = fx; py = fy;           // (the pixel comes a cycle after its place)
    end
    integer f, r; string t; reg [31:0] d, st; reg list = 0;
    initial begin
        $readmemh("frame.hex", mem.mem); repeat (20) @(negedge clk); rst = 0; repeat (400) @(negedge clk);
        f = $fopen("cmds.txt", "r");
        while ($fscanf(f, "%s", t) == 1) begin
            if (t == "c") r = $fscanf(f, "%h", d);
            else if (t == "p") begin r = $fscanf(f, "%h", d); sys.mc.chip.cpu.wr(32, 1); sys.mc.chip.cpu.wr(38, d); sys.mc.chip.cpu.wr(32, 0); end
            else if (t == "l") begin r = $fscanf(f, "%h", d); sys.mc.chip.cpu.wr(39, d); list = 1; end
            else if (t == "i") begin st = 32'h1A; while ((st & 32'h1A) != 0 || (list && !st[5])) sys.mc.chip.cpu.rd(st); list = 0; end
            else begin r = $sscanf(t, "%h", k); r = $fscanf(f, "%h", d); if (k == 28) fb = MA'(d); sys.mc.chip.cpu.wr(k, d); end
        end
        st = 32'h1A; while ((st & 32'h1A) != 0) sys.mc.chip.cpu.rd(st);
        $display("the job is done, its picture at word %h", fb); sys.mc.chip.cpu.wr(134, 32'h80000000 | (fb >> 16));
        repeat (2) @(posedge frame_start); on = 1; @(posedge frame_start); on = 0; sys.mc.chip.cpu.rd(st);
        $display("%0d pixels on the screen right, %0d wrong, shown %h", good, bad, sys.shown);
        f = $fopen("fb.hex", "w"); for (k = 0; k < 480 * 512; k = k + 1) $fdisplay(f, "%h", mem.mem[fb + k]); $fclose(f);
        $display("%s", (good == 307200 && bad == 0 && sys.shown == fb && fb > (1 << 21) && st[6]) ? "PASS" : "FAIL"); $finish;
    end
    initial begin #80000000 $display("FAIL timeout"); $finish; end
endmodule
