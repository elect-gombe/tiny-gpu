`default_nettype none
// Tang Nano 20K board top with HDMI and band rendering, driven by an external host over SPI
// (spi_host.sv in band_system; pins in tangnano20k_hdmi_spi.cst): the host loads the shader,
// textures and triangles; the 320 x 240 frame in the SDRAM inside the GW2AR is shown at
// 640 x 480 @ 60 Hz (each pixel as a 2 x 2 block). The GPU and the SDRAM run at 63 MHz (the
// SDRAM clock pin gets the inverted clock), the video at the 25.2 MHz pixel clock; they meet
// at the scan-out's line buffers. The SDRAM pins are the GW2AR's internal ones, found by name
// (O_sdram_*, IO_sdram_dq), not in the .cst file.
//   27 MHz -> rPLL 126 MHz (serial clock, DDR = 252 Mbit/s per lane) -> CLKDIV /5 = 25.2 MHz
//   rPLL CLKOUTD = 126 / 2 = 63 MHz for the GPU
//   video_dvi makes the TMDS symbols, OSER10 serialises them, TLVDS_OBUF drives the pairs.
// Pins in syn/tangnano20k_hdmi.cst (Sipeed's HDMI example). LEDs are active low.
module fpga_band_host #(
`ifndef TG_BIG
    parameter TEXQ = 1,                              // texture requests at once (tex_cache.sv)
    parameter RVP = 0,                               // 1: a pipelined CPU that runs from the SDRAM (mcu/rv_pipe.sv)
    parameter TILE = 0,                              // 1: 64 x 64 tiles, a picture of any size (register 2), shown as 320 x 240 or 640 x 480 (mcu/anim.c)
    parameter FB_W = 320, parameter FB_H = 240,      // TILE: the size after a reset
`endif
    parameter WARPS_PER_CORE = 4,
    parameter FP_LANES = 2,
    parameter FP32 = 1,
    parameter HAS_DIV = 1,
    parameter RCP = 1,
    parameter LOGIC = 1,
    parameter DCH = 4,
    parameter BANKED = 1,
    parameter BHB = 3,
    parameter PP = 1,
    parameter TCTS = 3,
    parameter TCWAYS = 1,
    parameter SUBMIT = 1,
    parameter FP_IREG = 1,
    parameter FP_FPIPE = 2,
    parameter SB = 0,
    parameter VM = 1,
    parameter HALF = 0,             // 1: GPU at 126 MHz, SDRAM at 63 MHz; 0: both at 63 MHz
    parameter SBX = 0,
    parameter FP16 = 1,
    parameter FPRF = 0,
    parameter ATTR = 1,
    parameter HASCMP = 1,
    parameter PAIRS = 0,                     // 1: triangle records of two triangles (band_ctl)
    parameter LIT = 0,                       // PAIRS: 1: a fourth plane, the light at the vertices (band_ctl)
`ifndef TG_BIG
    parameter SREC = 0,                      // LIT: 1: triangle records of 16, 24 or 32 words (band_ctl)
    parameter I32 = 0,                       // 1: 32-bit integers, 64-bit instructions (band_host_system); needs RF2X = 2
    parameter RF2X = 0,                      // 2: the register files read and write on both edges of clk_ser (rf_u2x.sv)
    parameter MCU = 0, parameter MCU_INIT = "",   // 1, 2: a small RISC-V gives the commands (mcu/)
`endif
    parameter FMA = 0
) (
    input wire clk,               // 27 MHz
    input wire btn_reset,         // S1, high when pressed
    input wire spi_sclk, input wire spi_mosi, input wire spi_cs_n, output wire spi_miso,   // host SPI (mode 0)
`ifndef TG_BIG
    output wire flash_clk, output wire flash_cs_n, output wire flash_mosi, input wire flash_miso,   // the board's SPI flash (MCU)
    output wire uart_tx, input wire uart_rx, output wire [1:0] led_mcu_n,      // the board's USB serial port; lamps 2 and 3
    // The lamps: with a CPU (MCU) all six are the program's, IO[133]'s bit n is LEDn (pins 15 to 20); without, 0 the drawing's end and 1 the PLL's lock
    output wire [1:0] led_hi_n,   // lamps 4 and 5
    output wire sd_clk, output wire sd_mosi, output wire sd_cs_n, input wire sd_miso,      // the SD card's slot (SPI mode)
    input wire btn_s2,            // S2, high when pressed
`endif
    output wire led_done_n,       // on when the drawing has finished
    output wire led_lock_n,       // on when the PLL is locked
    output wire tmds_clk_p, output wire tmds_clk_n,
    output wire [2:0] tmds_d_p, output wire [2:0] tmds_d_n,
    output wire O_sdram_clk, output wire O_sdram_cke, output wire O_sdram_cs_n,
    output wire O_sdram_cas_n, output wire O_sdram_ras_n, output wire O_sdram_wen_n,
    output wire [3:0] O_sdram_dqm, output wire [10:0] O_sdram_addr, output wire [1:0] O_sdram_ba,
    inout wire [31:0] IO_sdram_dq
);
    // clocks
    wire clk_ser, lock, clk_pix, clk_gpu, clk_63, clk_sdp;
    rPLL #(
        .FCLKIN("27"), .IDIV_SEL(2), .FBDIV_SEL(13), .ODIV_SEL(8),   // 27 * 14 / 3 = 126 MHz, VCO 1008 MHz
        .DYN_IDIV_SEL("false"), .DYN_FBDIV_SEL("false"), .DYN_ODIV_SEL("false"),
        .DYN_SDIV_SEL(2), .CLKFB_SEL("internal"), .CLKOUT_BYPASS("false"),
        .PSDA_SEL("0101"), .DUTYDA_SEL("1000"),                    // CLKOUTP: 126 MHz, 112.5 degrees (2.5 ns) later
        .CLKOUTP_BYPASS("false"), .CLKOUTD_BYPASS("false"), .DYN_DA_EN("false"),
        .CLKOUTD_SRC("CLKOUT"), .CLKOUTD3_SRC("CLKOUT"), .DEVICE("GW2AR-18C")
    ) pll (
        .CLKIN(clk), .CLKOUT(clk_ser), .LOCK(lock), .CLKOUTP(clk_sdp), .CLKOUTD(clk_63), .CLKOUTD3(),
        .RESET(1'b0), .RESET_P(1'b0), .CLKFB(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .ODSEL(6'd0),
        .PSDA(4'd0), .DUTYDA(4'd0), .FDLY(4'd0)
    );
    assign clk_gpu = HALF ? clk_ser : clk_63;
    CLKDIV #(.DIV_MODE("5"), .GSREN("false")) div (
        .HCLKIN(clk_ser), .RESETN(lock), .CALIB(1'b1), .CLKOUT(clk_pix));

    // The SDRAM's clock (HALF = 0) comes from a flip-flop at the pin, clocked by CLKOUTP: it rises 2.5 ns after clk_gpu, plus
    // about 6 ns of clock tree and output buffer, so near the middle of the cycle at the SDRAM. (An inverted clk_gpu through
    // an output buffer rises that much later: too late for the read data, whose round trip has to end with the cycle.)
    // (sd_t has 2.5 ns to reach sd_x0: kept apart from any other toggling register, which would pull it away)
    (* keep *) reg sd_t /* synthesis syn_preserve=1 */;
    initial sd_t = 1'b0;
    reg sd_x0 = 1'b0, sd_x1 = 1'b0, sd_ck = 1'b0;
    wire sd_clk_h;
    always @(posedge clk_63) sd_t <= !sd_t;
    always @(posedge clk_sdp) begin sd_x0 <= sd_t; sd_x1 <= sd_x0; sd_ck <= (sd_x0 == sd_x1); end
    assign O_sdram_clk = HALF ? sd_clk_h : sd_ck;

    // reset and start: synchronised into each clock domain
    reg [2:0] rs = 3'b111;             // pixel clock
    reg [2:0] rg = 3'b111;             // GPU clock
    always @(posedge clk_pix or negedge lock) begin
        if (!lock) rs <= 3'b111;
        else rs <= {rs[1:0], btn_reset};
    end
    always @(posedge clk_gpu or negedge lock) begin
        if (!lock) rg <= 3'b111;
        else rg <= {rg[1:0], btn_reset};
    end
    wire reset_pix = rs[2];
    wire reset = rg[2];

    // gpu, SDRAM, host port, program memory, scan-out
`ifdef TG_BIG
    wire done, unused_x;
`else
    wire done, unused_x; wire [5:0] led_mcu;
`endif
    wire [9:0] fx, fy;
    wire row_start, frame_start;
    wire [15:0] fb_d;
`ifdef TG_BIG
    wire [31:0] dq_o; wire dq_oe;
    assign IO_sdram_dq = dq_oe ? dq_o : 32'hzzzzzzzz;
    band_host_system #(.WARPS_PER_CORE(WARPS_PER_CORE), .FP_LANES(FP_LANES), .FP32(FP32),
        .HAS_DIV(HAS_DIV), .RCP(RCP), .LOGIC(LOGIC), .DCH(DCH), .BANKED(BANKED),
        .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .ATTR(ATTR), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .LIT(LIT), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .VM(VM), .HALF(HALF), .SBX(SBX), .FP16(FP16), .FPRF(FPRF)) sys (
        .clk(clk_gpu), .btn_reset(reset), .led_done(done), .led_x(unused_x),
`else
    wire [31:0] dq_o; wire [3:0] dq_oen;
    for (genvar i = 0; i < 32; i = i + 1) begin : pad assign IO_sdram_dq[i] = dq_oen[i / 8] ? 1'bz : dq_o[i]; end
    wire [6:0] rcp_a; wire [9:0] rcp_q;
    band_host_system #(.RCPX(RF2X == 2 && !HALF && FMA != 0 && RCP != 0), .TEXQ(TEXQ), .RVP(RVP), .TILE(TILE), .FB_W(FB_W), .FB_H(FB_H), .WARPS_PER_CORE(WARPS_PER_CORE), .FP_LANES(FP_LANES), .FP32(FP32),
        .MCU(MCU), .MCU_INIT(MCU_INIT), .HAS_DIV(HAS_DIV), .RCP(RCP), .LOGIC(LOGIC), .DCH(DCH), .BANKED(BANKED),
        .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .ATTR(ATTR), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .LIT(LIT), .SREC(SREC), .I32(I32), .RF2X(RF2X), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .VM(VM), .HALF(HALF), .SBX(SBX), .FP16(FP16), .FPRF(FPRF)) sys (
        .clk(clk_gpu), .clk2(clk_ser), .rcp_a(rcp_a), .rcp_q(rcp_q), .btn_reset(reset), .led_done(done), .led_x(unused_x),
        .f_sck(flash_clk), .f_mosi(flash_mosi), .f_cs_n(flash_cs_n), .f_miso(flash_miso), .uart_tx(uart_tx), .uart_rx(uart_rx), .mcu_led(led_mcu),
        .sd_clk_o(sd_clk), .sd_mosi(sd_mosi), .sd_cs(sd_cs_n), .sd_miso(sd_miso), .btn_s2(btn_s2),
`endif
        .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_cs_n(spi_cs_n), .spi_miso(spi_miso),
        .pclk(clk_pix), .preset(reset_pix), .fb_x(fx), .fb_y(fy), .row_start(row_start),
        .frame_start(frame_start), .fb_d(fb_d),
        .sd_clk(sd_clk_h), .sd_cke(O_sdram_cke), .sd_cs_n(O_sdram_cs_n), .sd_ras_n(O_sdram_ras_n), .sd_cas_n(O_sdram_cas_n),
        .sd_we_n(O_sdram_wen_n), .sd_addr(O_sdram_addr), .sd_ba(O_sdram_ba), .sd_dqm(O_sdram_dqm),
`ifdef TG_BIG
        .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(IO_sdram_dq));
    assign led_done_n = !done;
    assign led_lock_n = !lock;
`else
        .sd_dq_out(dq_o), .sd_dq_oe(), .sd_dq_oen(dq_oen), .sd_dq_in(IO_sdram_dq));
    assign led_done_n = MCU != 0 ? !led_mcu[0] : !done;
    assign led_lock_n = MCU != 0 ? !led_mcu[1] : !lock;
    assign led_mcu_n = ~led_mcu[3:2];
    assign led_hi_n = ~led_mcu[5:4];
`endif

    // video
    wire [9:0] t0, t1, t2;
`ifdef TG_BIG
    video_dvi #(.FB_W(320), .FB_H(240), .SCALE(2)) vid (.clk(clk_pix), .reset(reset_pix), .fb_raddr(),
`else
    video_dvi #(.FB_W(TILE ? 640 : FB_W), .FB_H(TILE ? 480 : FB_H), .SCALE(TILE ? 1 : 640 / FB_W), .TAB(2)) vid (.clk(clk_pix), .clk5(clk_ser), .clk_gpu(clk_gpu), .rcp_a(rcp_a), .rcp_q(rcp_q), .reset(reset_pix), .fb_raddr(),
`endif
                   .fb_rdata(fb_d), .tmds0(t0), .tmds1(t1), .tmds2(t2), .frame_start(frame_start),
                   .fb_x(fx), .fb_y(fy), .row_start(row_start));

    wire [9:0] sym [0:3];
    assign sym[0] = t0;
    assign sym[1] = t1;
    assign sym[2] = t2;
    assign sym[3] = 10'b0000011111;            // pixel clock on the clock pair
    wire [3:0] ser;
    genvar i;
    for (i = 0; i < 4; i = i + 1) begin : lanes
        OSER10 #(.GSREN("false"), .LSREN("true")) s (
            .Q(ser[i]), .D0(sym[i][0]), .D1(sym[i][1]), .D2(sym[i][2]), .D3(sym[i][3]),
            .D4(sym[i][4]), .D5(sym[i][5]), .D6(sym[i][6]), .D7(sym[i][7]), .D8(sym[i][8]),
            .D9(sym[i][9]), .PCLK(clk_pix), .FCLK(clk_ser), .RESET(reset_pix));
    end
    for (i = 0; i < 3; i = i + 1) begin : dpairs
        TLVDS_OBUF o (.I(ser[i]), .O(tmds_d_p[i]), .OB(tmds_d_n[i]));
    end
    TLVDS_OBUF oc (.I(ser[3]), .O(tmds_clk_p), .OB(tmds_clk_n));
endmodule
