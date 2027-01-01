// The system with CPU_BIG = 1 and the stand-in for the chip's CPU (ae350_model.v): its port, and what the GPU's side writes is what the CPU then reads. PASS: its lamps show 3
`timescale 1ns/1ns
module tb;
    reg clk = 0, rst = 1; always #5 clk = !clk; localparam XN = 14;
    wire [XN-1:0] xq, xw, xa, xn, xv, xd; wire [XN*21-1:0] xad; wire [XN*6-1:0] xnb; wire [XN*128-1:0] xwd, xrd; wire sq, sw, bk, bn, bf, bv; wire [27:0] sa; wire [127:0] sd, bq; wire [5:0] led; reg [5:0] q = 0;
    band_host_system #(`SYSP, .MCU(2), .CPU_BIG(1), .CPU_ROM("hello.hex"), .CPU_RSTW(6)) sys (.clk(clk), .btn_reset(rst), .mcu_led(led), .uart_rx(1'b1), .core_clk(1'b0), .spi_sclk(1'b0), .spi_mosi(1'b0), .spi_cs_n(1'b1),
        .pclk(clk), .preset(rst), .fb_x(10'd0), .fb_y(10'd0), .row_start(1'b0), .frame_start(1'b0),
        .x_req(xq), .x_we(xw), .x_addr(xad), .x_nb(xnb), .x_wdata(xwd), .x_ack(xa), .x_wr_next(xn), .x_rd_valid(xv), .x_done(xd), .x_rdata(xrd),
        .b_req(sq), .b_we(sw), .b_addr(sa), .b_wdata(sd), .b_ack(bk), .b_wr_next(bn), .b_wdone(bf), .b_rd_valid(bv), .b_rv2(bv), .b_rdata(bq));
    ddr_dut #(.XN(XN), .RD(14'b00001111101111), .WR(14'b00110011010000), .WIDE(14'b11011010001110)) ddr (.clk(clk), .rst(rst), .req(xq), .we(xw), .addr(xad), .nb(xnb), .wdata(xwd), .ack(xa), .wr_next(xn), .rd_valid(xv), .done(xd), .rdata(xrd),
        .b_req(sq), .b_we(sw), .b_addr(sa), .b_wdata(sd), .b_ack(bk), .b_wr_next(bn), .b_wdone(bf), .b_rd_valid(bv), .b_rv2(bv), .b_rdata(bq));
    memarr mem ();
    integer nb = 0, nx = 0; always @(posedge clk) begin nb <= nb + (sq && bk); nx <= nx + xa[6]; q <= led; if (!rst && led !== q) begin $display("lamps %0d; the CPU's port %0d requests, port 6 %0d", led, nb, nx); if (led == 3) begin $display("PASS"); $finish; end if (led == 63) begin $display("FAIL"); $finish; end end end
    initial begin repeat (20) @(negedge clk); rst = 0; #20000000 $display("FAIL timeout"); $finish; end
endmodule
