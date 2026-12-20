`default_nettype none
// Tang Nano 20K board top with HDMI and band rendering: draws the scene once after reset (or
// again on S2) into a 320 x 240 frame in the SDRAM inside the GW2AR, and shows it at
// 640 x 480 @ 60 Hz (each pixel as a 2 x 2 block). The GPU and the SDRAM run at 63 MHz (the
// SDRAM clock pin gets the inverted clock), the video at the 25.2 MHz pixel clock; they meet
// at the scan-out's line buffers. The SDRAM pins are the GW2AR's internal ones, found by name
// (O_sdram_*, IO_sdram_dq), not in the .cst file.
//   27 MHz -> rPLL 126 MHz (serial clock, DDR = 252 Mbit/s per lane) -> CLKDIV /5 = 25.2 MHz
//   rPLL CLKOUTD = 126 / 2 = 63 MHz for the GPU
//   video_dvi makes the TMDS symbols, OSER10 serialises them, TLVDS_OBUF drives the pairs.
// Pins in syn/tangnano20k_hdmi.cst (Sipeed's HDMI example). LEDs are active low.
module fpga_band_hdmi #(
    parameter WARPS_PER_CORE = 4,
    parameter FP_LANES = 2,
    parameter FP32 = 1,
    parameter HAS_DIV = 1,
    parameter RCP = 1,
    parameter LOGIC = 1,
    parameter DCH = 4,
    parameter BANKED = 1,
    parameter PROG_HEX = "prog.hex",
    parameter BOOT_HEX = "boot.hex",
    parameter TEX_WORDS = 2048,
    parameter TEX_GEN = 0,
    parameter BOOT_WORDS = 2304,
    parameter BHB = 3,
    parameter PP = 1,
    parameter TCTS = 3,
    parameter TCWAYS = 1,
    parameter ICACHE_LINES = 128,
    parameter ATTR = 1,             // 0: shaders compute z / u / v (constant memory, LDC)
    parameter FMA = 0,              // with ATTR = 0: FMA with a triangle constant
    parameter SWBIN = 0,            // with ATTR = 0: binning in a kernel on the core
    parameter SD2X = 1              // 1: GPU 60 MHz, SDRAM 120 MHz from a second PLL (27 * 40 / 9)
) (
    input wire clk,               // 27 MHz
    input wire btn_reset,         // S1, high when pressed
    input wire btn_start,         // S2, high when pressed: draw again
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
    wire clk_ser, lock, clk_pix, clk_gpu;
    rPLL #(
        .FCLKIN("27"), .IDIV_SEL(2), .FBDIV_SEL(13), .ODIV_SEL(8),   // 27 * 14 / 3 = 126 MHz, VCO 1008 MHz
        .DYN_IDIV_SEL("false"), .DYN_FBDIV_SEL("false"), .DYN_ODIV_SEL("false"),
        .DYN_SDIV_SEL(2), .CLKFB_SEL("internal"), .CLKOUT_BYPASS("false"),
        .CLKOUTP_BYPASS("false"), .CLKOUTD_BYPASS("false"), .DYN_DA_EN("false"),
        .CLKOUTD_SRC("CLKOUT"), .CLKOUTD3_SRC("CLKOUT"), .DEVICE("GW2AR-18C")
    ) pll (
        .CLKIN(clk), .CLKOUT(clk_ser), .LOCK(lock), .CLKOUTP(), .CLKOUTD(clk_gpu), .CLKOUTD3(),
        .RESET(1'b0), .RESET_P(1'b0), .CLKFB(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .ODSEL(6'd0),
        .PSDA(4'd0), .DUTYDA(4'd0), .FDLY(4'd0)
    );
    CLKDIV #(.DIV_MODE("5"), .GSREN("false")) div (
        .HCLKIN(clk_ser), .RESETN(lock), .CALIB(1'b1), .CLKOUT(clk_pix));
    // SD2X: SDRAM 120 MHz (CLKOUT) and GPU 60 MHz (CLKOUTD / 2), rising edges lined up;
    // PFD 3 MHz, VCO 960 MHz
    wire clk_sd, lock2, clk_g60;
    rPLL #(
        .FCLKIN("27"), .IDIV_SEL(8), .FBDIV_SEL(39), .ODIV_SEL(8),
        .DYN_IDIV_SEL("false"), .DYN_FBDIV_SEL("false"), .DYN_ODIV_SEL("false"),
        .DYN_SDIV_SEL(2), .CLKFB_SEL("internal"), .CLKOUT_BYPASS("false"),
        .CLKOUTP_BYPASS("false"), .CLKOUTD_BYPASS("false"), .DYN_DA_EN("false"),
        .CLKOUTD_SRC("CLKOUT"), .CLKOUTD3_SRC("CLKOUT"), .DEVICE("GW2AR-18C")
    ) pll2 (
        .CLKIN(clk), .CLKOUT(clk_sd), .LOCK(lock2), .CLKOUTP(), .CLKOUTD(clk_g60), .CLKOUTD3(),
        .RESET(1'b0), .RESET_P(1'b0), .CLKFB(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .ODSEL(6'd0),
        .PSDA(4'd0), .DUTYDA(4'd0), .FDLY(4'd0)
    );
    wire clk_g = SD2X ? clk_g60 : clk_gpu;

    // reset and start: synchronised into each clock domain
    reg [2:0] rs = 3'b111;             // pixel clock
    reg [2:0] rg = 3'b111;             // GPU clock
    reg [1:0] st = 2'b00;
    reg [7:0] boot = 8'd0;
    always @(posedge clk_pix or negedge lock) begin
        if (!lock) rs <= 3'b111;
        else rs <= {rs[1:0], btn_reset};
    end
    wire locks = lock && (!SD2X || lock2);
    always @(posedge clk_g or negedge locks) begin
        if (!locks) rg <= 3'b111;
        else rg <= {rg[1:0], btn_reset};
    end
    wire reset_pix = rs[2];
    wire reset = rg[2];
    always @(posedge clk_g) begin
        st <= {st[0], btn_start};
        if (reset) boot <= 8'd0;
        else if (boot != 8'hFF) boot <= boot + 8'd1;
    end
    wire start = st[1] || (boot == 8'hFE);     // draw once after reset, again on S2

    // gpu, SDRAM, ROMs, command player, scan-out
    wire done, unused_x;
    wire [9:0] fx, fy;
    wire row_start, frame_start;
    wire [15:0] fb_d;
    wire [31:0] dq_o; wire dq_oe;
    assign IO_sdram_dq = dq_oe ? dq_o : 32'hzzzzzzzz;
    assign O_sdram_clk = SD2X ? clk_sd : ~clk_gpu;     // SD2X: same phase (sdram_ctrl SAMEPH)
    band_system #(.WARPS_PER_CORE(WARPS_PER_CORE), .FP_LANES(FP_LANES), .FP32(FP32),
        .HAS_DIV(HAS_DIV), .RCP(RCP), .LOGIC(LOGIC), .DCH(DCH), .BANKED(BANKED),
        .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .TEX_WORDS(TEX_WORDS), .TEX_GEN(TEX_GEN), .BOOT_WORDS(BOOT_WORDS), .ICACHE_LINES(ICACHE_LINES), .ATTR(ATTR), .FMA(FMA), .SWBIN(SWBIN), .SD2X(SD2X),
        .PROG_HEX(PROG_HEX), .BOOT_HEX(BOOT_HEX)) sys (
        .clk(clk_g), .clk2(clk_sd), .btn_reset(reset), .btn_start(start), .led_done(done), .led_x(unused_x),
        .pclk(clk_pix), .preset(reset_pix), .fb_x(fx), .fb_y(fy), .row_start(row_start),
        .frame_start(frame_start), .fb_d(fb_d),
        .sd_cke(O_sdram_cke), .sd_cs_n(O_sdram_cs_n), .sd_ras_n(O_sdram_ras_n), .sd_cas_n(O_sdram_cas_n),
        .sd_we_n(O_sdram_wen_n), .sd_addr(O_sdram_addr), .sd_ba(O_sdram_ba), .sd_dqm(O_sdram_dqm),
        .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(IO_sdram_dq));
    assign led_done_n = !done;
    assign led_lock_n = !lock;

    // video
    wire [9:0] t0, t1, t2;
    video_dvi #(.FB_W(320), .FB_H(240), .SCALE(2)) vid (.clk(clk_pix), .reset(reset_pix), .fb_raddr(),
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
