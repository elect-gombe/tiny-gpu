// band_host_system with MCU = 1: the SDRAM from frame.hex (data, textures, GPU programs, and the CPU's program at word 0x1FC000), the SPI only lets the CPU go (CTRL 0 bit 2).
// A screen is faked (ROW cycles a line, VT lines; the circuit with TILE = 1) so that the frames change. A change of the lamps is a frame done (the demos: gpu::leds(frame)); at LEDS all of the SDRAM
// goes to mem.hex. The serial line is printed as it comes (UBIT cycles a bit: the program built with -DUN=(UBIT - 6) / 3).
`timescale 1ns/1ns
module tb;
    parameter integer TEST = 0, WN = 8, LAT = 24, BW = 4, CRW = 0, DDRP = 0, DL = 22, TRB = 0;
    parameter integer ROW = 700, VT = 490, UBIT = 54, LEDS = 1, SIMT = 2000000000;
    localparam XN = 14;
    reg clk = 0; reg rst = 1; always #5 clk = ~clk;
    reg sclk = 0, mosi = 0, cs_n = 1; wire miso;
    wire [15:0] fb_d; wire led_done, led_x, tx; wire [5:0] leds;
    reg [9:0] fb_x = 0, fb_y = 0; integer col = 0, row = 0;         // (TILE's scan-out: fb_x stays at 640 beside a line, fb_y at 480 below the picture)
    always @(posedge clk) begin
        col <= col == ROW - 1 ? 0 : col + 1;
        if (col == ROW - 1) row <= row == VT - 1 ? 0 : row + 1;
        fb_x <= col < 640 ? col : 10'd640; fb_y <= row < 480 ? row : 10'd480;
    end
    wire [XN-1:0] xq, xw, xa, xn, xv, xd; wire [XN*21-1:0] xad; wire [XN*6-1:0] xnb; wire [XN*128-1:0] xwd, xrd;
    band_host_system sys (.clk(clk), .btn_reset(rst), .led_done(led_done), .led_x(led_x), .uart_tx(tx), .uart_rx(1'b1), .mcu_led(leds),
        .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n), .spi_miso(miso),
        .pclk(clk), .preset(rst), .fb_x(fb_x), .fb_y(fb_y), .row_start(1'b0), .frame_start(1'b0), .fb_d(fb_d),
        .x_req(xq), .x_we(xw), .x_addr(xad), .x_nb(xnb), .x_wdata(xwd), .x_ack(xa), .x_wr_next(xn), .x_rd_valid(xv), .x_done(xd), .x_rdata(xrd));
    ddr_model #(.XN(XN), .LAT(LAT), .BW(BW), .WIDE(14'b11011000001110 | (CRW == 2 ? 14'h0080 : 14'h0000))) ddr (.clk(clk), .rst(rst), .req(xq), .we(xw), .addr(xad), .nb(xnb), .wdata(xwd),
        .ack(xa), .wr_next(xn), .rd_valid(xv), .done(xd), .rdata(xrd));
    memarr mem ();

    integer cycles = 0; always @(posedge clk) begin cycles <= cycles + 1; if (cycles % 100000 == 99999) begin $display("MARK running cycle=%0d", cycles + 1); $fflush; end end
    // the serial line
    integer ut = -1; reg [9:0] ub; reg [8*80-1:0] line = 0; integer ln = 0;
    always @(posedge clk) if (!rst) begin
        if (ut < 0) begin if (!tx) ut <= 0; end
        else begin
            ut <= ut + 1;
            if (ut % UBIT == UBIT / 2) ub[ut / UBIT] <= tx;
            if (ut == 9 * UBIT + UBIT / 2) begin
                ut <= -1;
                if (ub[8:1] == 8'd10) begin $display("UART cycle=%0d: %0s", cycles, line); $fflush; line <= 0; ln <= 0; end
                else if (ub[8:1] != 8'd13) begin line <= {line[8*79-1:0], ub[8:1]}; ln <= ln + 1; end
            end
        end
    end
    // the frames
    reg [5:0] led_q = 0; integer done = 0;
    always @(posedge clk) begin
        led_q <= leds;
        if (!rst && leds != led_q) begin
            done = done + 1; $display("MARK frame done cycle=%0d lamps=%0d", cycles, leds); $fflush;
            if (done == LEDS) begin $writememh("mem.hex", mem.mem); $finish; end
        end
    end

    task xfer(input [7:0] o);
        integer b;
        begin for (b = 7; b >= 0; b = b - 1) begin mosi = o[b]; #40 sclk = 1; #40 sclk = 0; end end
    endtask
    integer i;
    initial begin
        $readmemh("frame.hex", mem.mem);
        repeat (20) @(posedge clk); #1 rst = 0;
        repeat (200) @(posedge clk);
        cs_n = 0; #40; xfer(8'h07); xfer(0); xfer(0); xfer(0); xfer(0); xfer(0); xfer(0); xfer(8'd4); #40 cs_n = 1;
        #(SIMT); $display("TIMEOUT"); $writememh("mem.hex", mem.mem); $finish;
    end
endmodule
module memarr; reg [31:0] mem [0:(1 << 21) - 1]; endmodule
