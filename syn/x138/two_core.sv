`default_nettype none
// TWO CORES that draw one frame (band_host_system twice, PAIRED): each has its own register files, caches, on-chip memories and tile buffers, so nothing
// but commands, a status byte and the memory's ports goes from one to the other.
// > Both take every command and run every launch: both make all the vertices and records. Each draws its half of the tiles, a checkerboard (band_ctl CORES = 2).
// > Core 1 has a memory of its own, the second 2^21 words (ddr_ports BK): two write-back caches over the same words lost some of them. What the host or the CPU
//   writes goes to both (below); only the picture is core 0's memory for both. (So a picture that is read as a texture later is not for this circuit.)
// > Core 0 has the screen, the host's port and the CPU. Memory ports 0 .. 13: core 0's (band_host_system.sv), 14 .. 27: core 1's; 20: the copies of what port 6 writes.
module two_core #(
    parameter T = 16, parameter WARPS = 8, parameter FP_LANES = 16, parameter SLW = 9, parameter IX = 7, parameter IW = 64, parameter RB = 5, parameter I32 = 1,
    parameter CRW = 2, parameter LEAN = 1, parameter DUAL = 0, parameter TILE = 1, parameter FB_W = 640, parameter FB_H = 480,
    parameter MCU = 0, parameter CPU_ROM = ""
) (
    input wire clk2, input wire clk, input wire btn_reset, input wire core_clk,
    output wire uart_tx, input wire uart_rx, output wire [5:0] mcu_led, output wire [5:0] mcu_led,
    input wire spi_sclk, input wire spi_mosi, input wire spi_cs_n, output wire spi_miso,
    input wire pclk, input wire preset, input wire [9:0] fb_x, input wire [9:0] fb_y, input wire row_start, input wire frame_start, output wire [15:0] fb_d,
    output wire [27:0] x_req, output wire [27:0] x_we, output wire [28*21-1:0] x_addr, output wire [28*6-1:0] x_nb, output wire [28*128-1:0] x_wdata,
    input wire [27:0] x_ack, input wire [27:0] x_wr_next, input wire [27:0] x_rd_valid, input wire [27:0] x_done, input wire [28*128-1:0] x_rdata
);
    wire [27:0] q, w, k, n, v, d; wire [28*21-1:0] a; wire [28*6-1:0] b; wire [28*128-1:0] o;
    // port 6 writes (8 words): once more into core 1's memory; the write is done when both are
    reg [31:0] cb [0:7]; reg [2:0] ck; reg [31:0] cq; reg [20:0] ca; reg cw, c2, cr, wd, cd;       // a write is under way; its second half; asked for
    always @(posedge clk) begin
        wd <= x_wr_next[6]; cd <= 1'b0; if (wd) begin cb[ck] <= o[128*6 +: 32]; ck <= ck + 3'd1; end
        if (x_wr_next[20]) begin cq <= cb[ck]; ck <= ck + 3'd1; end
        if (x_ack[6] && w[6]) begin cw <= 1'b1; ca <= a[21*6 +: 21]; ck <= 3'd0; end
        if (cw && !c2 && x_done[6]) begin c2 <= 1'b1; cr <= 1'b1; ck <= 3'd0; end
        if (x_ack[20]) cr <= 1'b0;
        if (x_done[20]) begin cw <= 1'b0; c2 <= 1'b0; cd <= 1'b1; end
        if (btn_reset) begin cw <= 1'b0; c2 <= 1'b0; cr <= 1'b0; cd <= 1'b0; wd <= 1'b0; ck <= 3'd0; end
    end
    for (genvar i = 0; i < 28; i = i + 1) begin : p
        if (i == 20) begin : c assign x_req[i] = cr; assign x_we[i] = 1'b1; assign x_addr[21*i +: 21] = ca; assign x_nb[6*i +: 6] = 6'd1; assign x_wdata[128*i +: 128] = {96'd0, cq}; assign k[i] = 1'b0, n[i] = 1'b0, v[i] = 1'b0, d[i] = 1'b0; end
        else begin : t assign x_req[i] = q[i]; assign x_we[i] = w[i]; assign x_addr[21*i +: 21] = a[21*i +: 21]; assign x_nb[6*i +: 6] = b[6*i +: 6]; assign x_wdata[128*i +: 128] = o[128*i +: 128];
            assign k[i] = x_ack[i], n[i] = x_wr_next[i], v[i] = x_rd_valid[i], d[i] = (i == 6) ? (cw ? 1'b0 : x_done[i]) || cd : x_done[i]; end
    end
    wire [6:0] st [1:0]; wire [1:0] pw; wire [7:0] pa [1:0]; wire [31:0] pd [1:0]; wire [1:0] miso, tx; wire [5:0] ld [1:0]; wire [5:0] ld [1:0]; wire [15:0] fd [1:0];
    assign spi_miso = miso[0], uart_tx = tx[0], fb_d = fd[0], mcu_led = ld[0];
    for (genvar c = 0; c < 2; c = c + 1) begin : core
        band_host_system #(.PAIRED(1), .SLAVE(c), .TILE(TILE), .FB_W(FB_W), .FB_H(FB_H), .T(T), .MCU(MCU), .CPU_ROM(CPU_ROM), .SLW(SLW), .IX(IX), .IW(IW), .RB(RB), .I32(I32), .DUAL(DUAL), .LEAN(LEAN), .CRW(CRW), .CORES(2), .CORE(c),
            .WARPS_PER_CORE(WARPS), .CWARPS(WARPS), .FP_LANES(FP_LANES), .HAS_DIV(0), .RCP(1), .LOGIC(1), .BHB(3), .PP(1), .TCTS(3), .ATTR(0), .FMA(1), .SUBMIT(0), .HASCMP(0), .PAIRS(1), .FP_IREG(0), .FP_FPIPE(3), .SB(2), .VM(1), .FP16(0), .FPRF(1)) sys (
            .clk(clk), .clk2(clk2), .core_clk(core_clk), .btn_reset(btn_reset), .led_done(), .led_x(), .uart_tx(tx[c]), .uart_rx(uart_rx), .mcu_led(ld[c]),
            .pc_we_o(pw[c]), .pc_a_o(pa[c]), .pc_d_o(pd[c]), .pc_we(pw[0]), .pc_a(pa[0]), .pc_d(pd[0]), .st_o(st[c]), .st_i(st[1 - c]),
            .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_cs_n(spi_cs_n), .spi_miso(miso[c]),
            .pclk(pclk), .preset(preset), .fb_x(fb_x), .fb_y(fb_y), .row_start(row_start), .frame_start(frame_start), .fb_d(fd[c]),
            .x_req(q[14*c +: 14]), .x_we(w[14*c +: 14]), .x_addr(a[14*21*c +: 14*21]), .x_nb(b[14*6*c +: 14*6]), .x_wdata(o[14*128*c +: 14*128]),
            .x_ack(k[14*c +: 14]), .x_wr_next(n[14*c +: 14]), .x_rd_valid(v[14*c +: 14]), .x_done(d[14*c +: 14]), .x_rdata(x_rdata[14*128*c +: 14*128]));
    end
endmodule
`default_nettype wire
