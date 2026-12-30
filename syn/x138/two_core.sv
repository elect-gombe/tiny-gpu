`default_nettype none
// TWO CORES that draw one frame (band_host_system twice, PAIRED): each has its own register files, caches, on-chip memories and tile buffers, so nothing
// but commands, a status byte and the memory's ports goes from one to the other.
// > Both take every command. A launch without a list is shared out: the blocks of T threads go to core 0 and core 1 in turn (dispatch.sv). One with a list (its vertices and
//   records are in the on-chip memories) is run whole by both. Neither starts the next launch before both have finished and written back the last one (lc); then both
//   drop their data caches' lines. Threads of one launch must not read what others of it write, nor write the same place with different words.
// > One memory. Two write-back caches may hold the same line: each writes back only the half words that were stored in it (x_wskip).
// > Each draws its half of the tiles, a checkerboard (band_ctl CORES = 2).
// > Core 0 has the screen, the host's port and the CPU. Memory ports 0 .. 13: core 0's (band_host_system.sv), 14 .. 27: core 1's (its 14 and 20 are not used).
module two_core #(
    parameter T = 16, parameter WARPS = 8, parameter FP_LANES = 16, parameter SLW = 9, parameter IX = 7, parameter IW = 64, parameter RB = 5, parameter I32 = 1,
    parameter BLD = 0, parameter WQ = 8, parameter RH = 0, parameter SREC = 0, parameter CRW = 2, parameter LEAN = 1, parameter DUAL = 0, parameter TILE = 1, parameter FB_W = 640, parameter FB_H = 480,
    parameter MCU = 0, parameter CPU_ROM = ""
) (
    input wire clk2, input wire clk, input wire btn_reset, input wire core_clk,
    output wire uart_tx, input wire uart_rx, output wire [5:0] mcu_led,
    input wire spi_sclk, input wire spi_mosi, input wire spi_cs_n, output wire spi_miso,
    input wire pclk, input wire preset, input wire [9:0] fb_x, input wire [9:0] fb_y, input wire row_start, input wire frame_start, output wire [15:0] fb_d,
    output wire [27:0] x_req, output wire [27:0] x_we, output wire [28*21-1:0] x_addr, output wire [28*6-1:0] x_nb, output wire [28*128-1:0] x_wdata, output wire [28*8-1:0] x_wskip,
    input wire [27:0] x_ack, input wire [27:0] x_wr_next, input wire [27:0] x_rd_valid, input wire [27:0] x_done, input wire [28*128-1:0] x_rdata
);
    wire [7:0] ws [1:0]; wire [1:0] lc [1:0]; for (genvar i = 0; i < 28; i = i + 1) begin : sk assign x_wskip[8*i +: 8] = (i == 7) ? ws[0] : (i == 21) ? ws[1] : 8'd0; end
    wire [6:0] st [1:0]; wire [1:0] pw; wire [7:0] pa [1:0]; wire [31:0] pd [1:0]; wire [1:0] miso, tx; wire [5:0] ld [1:0]; wire [15:0] fd [1:0];
    assign spi_miso = miso[0], uart_tx = tx[0], fb_d = fd[0], mcu_led = ld[0];
    for (genvar c = 0; c < 2; c = c + 1) begin : core
        band_host_system #(.PAIRED(1), .SLAVE(c), .TILE(TILE), .FB_W(FB_W), .FB_H(FB_H), .T(T), .MCU(MCU), .CPU_ROM(CPU_ROM), .SLW(SLW), .IX(IX), .IW(IW), .RB(RB), .I32(I32), .DUAL(DUAL), .LEAN(LEAN), .CRW(CRW), .WQ(WQ), .BLD(BLD), .RH(RH), .SREC(SREC), .CORES(2), .CORE(c),
            .WARPS_PER_CORE(WARPS), .CWARPS(WARPS), .FP_LANES(FP_LANES), .HAS_DIV(0), .RCP(1), .LOGIC(1), .BHB(3), .PP(1), .TCTS(3), .ATTR(0), .FMA(1), .SUBMIT(0), .HASCMP(0), .PAIRS(1), .FP_IREG(0), .FP_FPIPE(3), .SB(2), .VM(1), .FP16(0), .FPRF(1)) sys (
            .clk(clk), .clk2(clk2), .core_clk(core_clk), .btn_reset(btn_reset), .led_done(), .led_x(), .uart_tx(tx[c]), .uart_rx(uart_rx), .mcu_led(ld[c]),
            .pc_we_o(pw[c]), .pc_a_o(pa[c]), .pc_d_o(pd[c]), .pc_we(pw[0]), .pc_a(pa[0]), .pc_d(pd[0]), .st_o(st[c]), .st_i(st[1 - c]), .lc_o(lc[c]), .lc_i(lc[1 - c]), .x_wskip(ws[c]),
            .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_cs_n(spi_cs_n), .spi_miso(miso[c]),
            .pclk(pclk), .preset(preset), .fb_x(fb_x), .fb_y(fb_y), .row_start(row_start), .frame_start(frame_start), .fb_d(fd[c]),
            .x_req(x_req[14*c +: 14]), .x_we(x_we[14*c +: 14]), .x_addr(x_addr[14*21*c +: 14*21]), .x_nb(x_nb[14*6*c +: 14*6]), .x_wdata(x_wdata[14*128*c +: 14*128]),
            .x_ack(x_ack[14*c +: 14]), .x_wr_next(x_wr_next[14*c +: 14]), .x_rd_valid(x_rd_valid[14*c +: 14]), .x_done(x_done[14*c +: 14]), .x_rdata(x_rdata[14*128*c +: 14*128]));
    end
endmodule
`default_nettype wire
