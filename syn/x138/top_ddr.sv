`default_nettype none
// The Tang Console 138K: one core, its memory ports (ddr_ports.sv) and Gowin's DDR3 controller (32 bits at 400 MHz; made by syn/x138/ddr3ip.sh from the IDE's own files).
// The picture (TILE = 1: 640 x 480; 0: 320 x 240, every pixel 2 x 2) goes out by the HDMI socket as DVI, 640 x 480 at 60 Hz. The host is SPI.
module top_ddr #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter TILE = 1,
    parameter T = 8,
    parameter WARPS_PER_CORE = 8,
    parameter FP_LANES = 8,
    parameter SLW = 10,
    parameter IX = 9,
    parameter FALL = 0, parameter P2L = 0, parameter P2S = 0, parameter P4 = 0, parameter QMG = 0, parameter BRV = 0, parameter FM3 = 0, parameter P4H = 0, parameter WKP = 0, parameter AHD = 2, parameter PXG = 1, parameter CVG = 1, parameter BK = 1, parameter NB = 0, parameter NV = 2, parameter NS = 2,        // the data cache goes on during misses (band_host_system.sv)
    parameter IW = 32,
    parameter RB = 5,
    parameter I32 = 0,
    parameter RH = 0,               // half the read rate of the on-chip memories (band_host_system.sv)
    parameter SREC = 0,             // 2, 3: shorter triangle records (band_host_system.sv)
    parameter BLD = 1,              // see-through triangles (raster_x.sv)
    parameter GM = 15,              // the GPU's clock: 50 MHz x GM / GO (14: 70 MHz, 15: 75, 16: 80); the chip's CPU has 50 MHz x GM
    parameter GO = 10,              // (even)
    parameter BLK = 0,              // threads of a launch's block (0: all lanes)
    parameter WQ = 8,               // quads the triangle walker looks at in a cycle (8 or 4)
    parameter CRW = 0,
    parameter LEAN = 0,
    parameter DUAL = 0,
    parameter DMA = 0,              // (CPU_BIG) 1: the shared DMA (tg_dma.sv) and the SD card's 4-bit unit (sd_host.sv), 0: none
    parameter USB = 0,              // (CPU_BIG) 1: a USB host (12 and 1.5 Mbit/s), 0: none
    parameter CPU_L2 = 0,           // (CPU_BIG) the CPU's second-level cache: 2^(CPU_L2 + 6) bytes in block RAMs (11: 128 KB), 0: none
    parameter CPU_BIG = 0,          // (MCU = 2) 1: the CPU has all of the DDR3 (1 GB), by a port of its own (ae350_ddr.sv)
    parameter AA = 0,               // 1: edges made smooth on the way to the screen (aa_scan.sv), when the program says so
    parameter MCU = 0,              // 1: the soft RISC-V (mcu/rv_pipe.sv); 2: the chip's own (ae350_cpu.sv), its program CPU_ROM
    parameter CPU_ROM = ""
) (
    input wire clk,
`ifndef TG_NOHOST
    input wire rst_n, output reg dout,                             // dout: the memory is set up
    input wire spi_sclk, input wire spi_mosi, input wire spi_cs_n, output wire spi_miso,
`endif
    output wire uart_tx, input wire uart_rx,                       // (MCU) the board's USB serial line
    output wire fl_cs, output wire fl_sck_o, output wire fl_mosi_o, input wire fl_miso,      // (MCU = 2) the configuration flash: pins T19, L12, P22, R22 (use_mspi_as_gpio)
    output wire sd_clk, inout wire sd_cmd, inout wire sd_dat3, inout wire sd_dat0, inout wire sd_dat1, inout wire sd_dat2,      // (MCU = 2) the SD card's slot: pins V15, Y16, W15, AA15, AB15, W14 (3.3 V, pulled up: x138_sd.cst)
    inout wire usb_dp, inout wire usb_dn,                          // (USB) the first of the board's USB sockets: pins H13, G13 (3.3 V, pulled down: x138_usb.cst)
    output wire tmds_clk_p, output wire tmds_clk_n, output wire [2:0] tmds_d_p, output wire [2:0] tmds_d_n,
    output wire [14:0] ddr_addr, output wire [2:0] ddr_bank, output wire ddr_cs, output wire ddr_ras, output wire ddr_cas, output wire ddr_we, output wire ddr_ck, output wire ddr_ck_n,
    output wire ddr_cke, output wire ddr_odt, output wire ddr_reset_n, output wire [3:0] ddr_dm, inout wire [31:0] ddr_dq, inout wire [3:0] ddr_dqs, inout wire [3:0] ddr_dqs_n
);
    localparam XN = 14;
`ifdef TG_NOHOST
    // the chip's CPU is the only host: no pin that has no place on the board (Gowin would put it anywhere). Reset: the first 1.3 ms after the bit file
    reg [16:0] por = 17'd0; always @(posedge clk) if (!por[16]) por <= por + 17'd1;
    wire rst_n = por[16], spi_sclk = 1'b0, spi_mosi = 1'b0, spi_cs_n = 1'b1;
    wire spi_miso; reg dout;
`endif
    // 50 MHz x 16 = 800 MHz; / 2 the memory (which stops its clock itself while it sets up: pll_stop)
    wire clk_g, clk2x, mclk, lock, stop;
    PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(16), .ODIV2_SEL(2), .CLKOUT2_EN("TRUE")) pll (
        .CLKIN(clk), .CLKFB(1'b0), .CLKFBOUT(), .LOCK(lock), .CLKOUT0(), .CLKOUT1(), .CLKOUT2(mclk), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
        .RESET(1'b0), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0),
        .ODSEL0(7'd0), .ODSEL0_FRAC(3'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0),
        .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0),
        .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(stop), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0));
    // the GPU's own clock; asynchronous to the memory, whose clock stays when this one is changed. With the chip's CPU it comes from the CPU's PLL (below), else from gpll
    wire glock;
    if (MCU != 2) begin : gg
        PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(GM), .ODIV0_SEL(GO), .ODIV1_SEL(GO / 2), .CLKOUT0_EN("TRUE"), .CLKOUT1_EN("TRUE")) gpll (
        .CLKIN(clk), .CLKFB(1'b0), .CLKFBOUT(), .LOCK(glock), .CLKOUT0(clk_g), .CLKOUT1(clk2x), .CLKOUT2(), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
        .RESET(1'b0), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0),
        .ODSEL0(7'd0), .ODSEL0_FRAC(3'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0),
        .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0),
        .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(1'b1), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0));
    end
    // the chip's CPU: its core clock has to be CLKOUT1 of the PLL at PLL_R[0] (MUG1031); 50 MHz x GM (the VCO, 650 .. 1300 MHz)
    wire core_clk;
    if (MCU == 2) begin : gc
        // one PLL for the core and its buses, held in reset for the first 1.3 ms after the load, as LiteX's boards do: with two of them the interrupts stuck in the CPU's PLIC after some loads and never after others
        PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(GM), .ODIV1_SEL(1), .ODIV0_SEL(GO), .ODIV2_SEL(GO / 2), .CLKOUT0_EN("TRUE"), .CLKOUT2_EN("TRUE"), .CLKOUT1_EN("TRUE")) cpu_pll (
            .CLKIN(clk), .CLKFB(1'b0), .CLKFBOUT(), .LOCK(glock), .CLKOUT0(clk_g), .CLKOUT1(core_clk), .CLKOUT2(clk2x), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
            .RESET(!rst_n), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0),
            .ODSEL0(7'd0), .ODSEL0_FRAC(3'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0),
            .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0),
            .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(1'b1), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0));
    end else begin : nc
        assign core_clk = 1'b0;
    end
    // the USB host's clock: 50 MHz x 24 / 25 = 48 MHz
    wire clk48; wire [3:0] us_o; assign usb_dp = us_o[2] ? us_o[0] : 1'bz, usb_dn = us_o[3] ? us_o[1] : 1'bz;
    if (USB != 0) begin : gu
        PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(24), .ODIV0_SEL(25), .CLKOUT0_EN("TRUE")) usb_pll (
            .CLKIN(clk), .CLKFB(1'b0), .CLKFBOUT(), .LOCK(), .CLKOUT0(clk48), .CLKOUT1(), .CLKOUT2(), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
            .RESET(1'b0), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0),
            .ODSEL0(7'd0), .ODSEL0_FRAC(3'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0),
            .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0),
            .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(1'b1), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0));
    end else begin : ngu assign clk48 = 1'b0; end
    wire ck, calib, ddr_rst;                                      // the controller's own clock, 100 MHz
    reg [2:0] rs, cs; always @(posedge clk_g) rs <= {rs[1:0], !(rst_n && lock && glock && calib)}; always @(posedge ck) cs <= {cs[1:0], !(rst_n && lock && glock && calib) || ddr_rst};
    wire [XN-1:0] rq, we, ax, wn, rv, dn; wire [MA*XN-1:0] ad; wire [6*XN-1:0] nb; wire [128*XN-1:0] wd, rd; wire [15:0] fb;
    always @(posedge clk_g) dout <= calib;
    // the picture's own PLL: 50 MHz x 25.25 = 1262.5 MHz; / 10 the serial clock (both edges), / 50 the pixels: 25.25 MHz, 60.1 Hz
    wire clk_ser, clk_pix, vlock; wire [9:0] fx, fy; wire row_start, frame_start; wire [9:0] sym [0:3]; wire [3:0] ser; reg [2:0] rv_; wire rp = rv_[2];
    PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(25), .MDIV_FRAC_SEL(2), .ODIV0_SEL(10), .ODIV1_SEL(50), .CLKOUT0_EN("TRUE"), .CLKOUT1_EN("TRUE")) vpll (
        .CLKIN(clk), .CLKFB(1'b0), .CLKFBOUT(), .LOCK(vlock), .CLKOUT0(clk_ser), .CLKOUT1(clk_pix), .CLKOUT2(), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
        .RESET(1'b0), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0),
        .ODSEL0(7'd0), .ODSEL0_FRAC(3'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0),
        .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0),
        .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(1'b1), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0));
    wire aa_on; reg [1:0] aa_s; always @(posedge clk_pix) aa_s <= {aa_s[0], aa_on};
    always @(posedge clk_pix) rv_ <= {rv_[1:0], !(rst_n && vlock && lock && calib)};
    video_dvi #(.FB_W(TILE ? 640 : 320), .FB_H(TILE ? 480 : 240), .SCALE(TILE ? 1 : 2), .AA(AA)) vid (.clk(clk_pix), .reset(rp), .aa_on(aa_s[1]), .fb_raddr(), .fb_rdata(fb), .tmds0(sym[0]), .tmds1(sym[1]), .tmds2(sym[2]),
        .frame_start(frame_start), .fb_x(fx), .fb_y(fy), .row_start(row_start));
    assign sym[3] = 10'b0000011111;                                // the pixel clock on the clock pair
    // the reset of each serializer from a register of its own beside its pads: it has to be there within half a cycle of clk_ser (3.8 ns), and one for all four was up to 2.2 ns late
    (* syn_preserve = 1 *) reg [3:0] rvo;
    always @(posedge clk_pix) rvo <= {4{rv_[1]}};
    for (genvar i = 0; i < 4; i = i + 1) begin : hd
        OSER10 s (.Q(ser[i]), .D0(sym[i][0]), .D1(sym[i][1]), .D2(sym[i][2]), .D3(sym[i][3]), .D4(sym[i][4]), .D5(sym[i][5]), .D6(sym[i][6]), .D7(sym[i][7]), .D8(sym[i][8]), .D9(sym[i][9]),
            .PCLK(clk_pix), .FCLK(clk_ser), .RESET(rvo[i]));
    end
    ELVDS_OBUF hp [3:0] (.I(ser), .O({tmds_clk_p, tmds_d_p}), .OB({tmds_clk_n, tmds_d_n}));
    wire [7:0] wk;
    wire [2:0] so_; wire [8:0] sh; wire t_req, t_we; wire [27:0] t_addr; wire [5:0] t_nb; wire [127:0] t_wdata; wire [7:0] t_wskip;
    band_host_system #(.PXG(PXG), .CVG(CVG), .AHD(AHD), .FALL(FALL), .P2L(P2L), .P2S(P2S), .P4(P4), .BRV(BRV), .FM3(FM3), .P4H(P4H), .WKP(WKP), .QMG(QMG), .BK(BK), .NB(NB), .NV(NV), .NS(NS), .MA(MA), .BLK(BLK), .TILE(TILE), .FB_W(TILE ? 640 : 320), .FB_H(TILE ? 480 : 240), .T(T), .MCU(MCU), .CPU_ROM(CPU_ROM), .CPU_BIG(CPU_BIG), .CPU_L2(CPU_L2), .USB(USB), .DMA(DMA), .SLW(SLW), .IX(IX), .IW(IW), .RB(RB), .I32(I32), .DUAL(DUAL), .LEAN(LEAN), .CRW(CRW), .WQ(WQ), .BLD(BLD), .RH(RH), .SREC(SREC), .CORES(1), .CORE(0), .WARPS_PER_CORE(WARPS_PER_CORE), .CWARPS(WARPS_PER_CORE), .FP_LANES(FP_LANES), .HAS_DIV(0), .RCP(1), .LOGIC(1), .BHB(3), .PP(1), .TCTS(3), .ATTR(0), .FMA(1), .SUBMIT(0), .HASCMP(0), .PAIRS(1), .FP_IREG(1), .FP_FPIPE(3), .SB(2), .VM(1), .FP16(0), .FPRF(1)) sys (
        .clk(clk_g), .clk2(clk2x), .core_clk(core_clk), .uart_tx(uart_tx), .uart_rx(uart_rx), .mcu_led(), .aa_on(aa_on), .btn_reset(rs[2]), .led_done(), .led_x(), .pc_we_o(), .pc_a_o(), .pc_d_o(), .pc_we(1'b0), .pc_a(8'd0), .pc_d(32'd0), .st_o(), .st_i(7'd0), .spi_sclk(MCU == 2 ? 1'b0 : spi_sclk), .spi_mosi(MCU == 2 ? 1'b0 : spi_mosi), .spi_cs_n(MCU == 2 ? 1'b1 : spi_cs_n), .spi_miso(spi_miso),
        .pclk(clk_pix), .preset(rp), .fb_x(fx), .fb_y(fy), .row_start(row_start), .frame_start(frame_start), .fb_d(fb),
        .x_req(rq), .x_we(we), .x_addr(ad), .x_nb(nb), .x_wdata(wd), .x_wskip(wk), .x_ack(ax), .x_wr_next(wn), .x_rd_valid(rv), .x_done(dn), .x_rdata(rd),
        .b_req(b_req), .b_we(b_we), .b_addr(b_addr), .b_wdata(b_wdata), .b_ack(pax[CP]), .b_wr_next(pwn[CP]), .b_wdone(pwd[CP]), .b_rd_valid(prv[CP]), .b_rv2(prv2), .b_rdata(prd[128*CP +: 128]), .sn_v(sn_v), .sn_w(sn_w), .sn_own(sn_own), .sn_a(sn_a),
        .fl_sck(fl_sck_o), .fl_mosi(fl_mosi_o), .fl_cs(fl_on), .fl_miso(fl_miso), .clk48(clk48), .us_o(us_o), .us_i({usb_dn, usb_dp}), .sd_o(so_), .sd_i({sd_dat2, sd_dat1, sd_dat0}),
        .t_req(t_req), .t_we(t_we), .t_addr(t_addr), .t_nb(t_nb), .t_wdata(t_wdata), .t_wskip(t_wskip), .t_ack(pax[XP-1]), .t_wr_next(pwn[XP-1]), .t_wdone(pwd[XP-1]), .t_rd_valid(prv[XP-1]), .t_rdata(prd[128*(XP-1) +: 128]),      // (used with DMA only)
        .ck(ck), .crst(cs[2]), .sh_o(sh), .sh_i({sd_cmd, sd_dat3, sd_dat2, sd_dat1, sd_dat0}));
    // the card's pins: sd_port's three, or (DMA, when the program says so) sd_host's six
    assign sd_clk = sh[8] ? sh[7] : so_[0], sd_cmd = !sh[8] ? so_[1] : sh[6] ? sh[5] : 1'bz, sd_dat3 = !sh[8] ? so_[2] : sh[4] ? sh[3] : 1'bz;
    assign sd_dat2 = sh[8] && sh[4] ? sh[2] : 1'bz, sd_dat1 = sh[8] && sh[4] ? sh[1] : 1'bz, sd_dat0 = sh[8] && sh[4] ? sh[0] : 1'bz;
    wire fl_on; assign fl_cs = !fl_on;
    // wk: port 7's (the data cache's) half words that are not stored; cw: the same for the controller. The cache no longer reads what it stores into, so they are needed
    // (ports 12 and 13 are the DMA's second pair: dmem_mb PN = 2)
    wire cr, ce, wr, wv, qv; wire [2:0] cm; wire [28:0] ca; wire [255:0] cd, q; wire [31:0] cw;
    // the ports: the GPU's (addresses of MA bits: from 0 on) and, CPU_BIG, the CPU's with all of the 1 GB (28 bits)
    localparam CP = XN + (CPU_BIG ? 1 : 0) - 1, XP = CP + 1 + (CPU_BIG && DMA ? 1 : 0), AW = CPU_BIG ? 28 : MA;
    wire sn_v, sn_w, sn_own; wire [AW-4:0] sna; wire [24:0] sn_a = 25'(sna);
    wire b_req, b_we; wire [27:0] b_addr; wire [127:0] b_wdata; wire [XP-1:0] pax, pwn, prv, pdn, pwd; wire prv2; wire [XP*128-1:0] prd; wire [XP*AW-1:0] pad;
    for (genvar i = 0; i < XN; i = i + 1) begin : wa assign pad[AW*i +: AW] = AW'(ad[MA*i +: MA]); end
    if (CPU_BIG) begin : bp assign pad[AW*XN +: AW] = b_addr; end
    if (CPU_BIG && DMA) begin : tp assign pad[AW*(XP-1) +: AW] = t_addr; end
    assign ax = pax[XN-1:0], wn = pwn[XN-1:0], rv = prv[XN-1:0], dn = pdn[XN-1:0], rd = prd[XN*128-1:0];
    ddr_ports #(.XN(XP), .SNP(CP), .AW(AW), .WIDE(XP'({2'b11, 14'b11011000001110 | (CRW == 2 ? 14'h0080 : 14'h0000)})), .RD(XP'(16'b1100001111101111)), .WR(XP'(16'b1100110011010000))) ports (.sn_v(sn_v), .sn_w(sn_w), .sn_own(sn_own), .sn_a(sna), .clk(clk_g), .rst(rs[2]),
        .req(XP'({t_req, b_req, rq})), .we(XP'({t_we, b_we, we})), .addr(pad), .nb((6*XP)'({t_nb, 6'd1, nb})), .wdata((128*XP)'({t_wdata, b_wdata, wd})), .wskip((8*XP)'({t_wskip, 56'd0, wk, 56'd0})), .wr_mask(cw), .ack(pax), .wr_next(pwn), .rd_valid(prv), .rd_v2(prv2), .done(pdn), .wdone(pwd), .rdata(prd),
        .ck(ck), .crst(cs[2]), .cmd_ready(cr), .cmd_en(ce), .cmd(cm), .c_addr(ca), .wr_rdy(wr), .wr_en(wv), .wr_data(cd), .rd_v(qv), .rd_data(q));
    ddr3_x ddr (.clk(clk), .pll_stop(stop), .memory_clk(mclk), .pll_lock(lock), .rst_n(rst_n), .clk_out(ck), .ddr_rst(ddr_rst), .init_calib_complete(calib),
        .cmd_ready(cr), .cmd(cm), .cmd_en(ce), .addr(ca), .wr_data_rdy(wr), .wr_data(cd), .wr_data_en(wv), .wr_data_end(wv), .wr_data_mask(cw), .rd_data(q), .rd_data_valid(qv), .rd_data_end(),
        .sr_req(1'b0), .ref_req(1'b0), .sr_ack(), .ref_ack(), .burst(1'b1),
        .O_ddr_addr(ddr_addr), .O_ddr_ba(ddr_bank), .O_ddr_cs_n(ddr_cs), .O_ddr_ras_n(ddr_ras), .O_ddr_cas_n(ddr_cas), .O_ddr_we_n(ddr_we), .O_ddr_clk(ddr_ck), .O_ddr_clk_n(ddr_ck_n),
        .O_ddr_cke(ddr_cke), .O_ddr_odt(ddr_odt), .O_ddr_reset_n(ddr_reset_n), .O_ddr_dqm(ddr_dm), .IO_ddr_dq(ddr_dq), .IO_ddr_dqs(ddr_dqs), .IO_ddr_dqs_n(ddr_dqs_n));
endmodule
`default_nettype wire
