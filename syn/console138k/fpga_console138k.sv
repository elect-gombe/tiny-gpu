`default_nettype none
// Tang Console 138K (GW5AST-LV138PG484A): SYNTHESIS CHECK ONLY, not a board build yet. The same system as fpga_band_host.sv (Tang
// Nano 20K) with the GW5A PLL and the 50 MHz clock of the board.
// > The SDRAM port is still the 32 bit one of the 20K (the die in the GW2AR). The console's SDRAM module has 16 data bits and 13
//   address bits: sdram_ctrl.sv needs a 16-bit mode before pins can be given.
module fpga_console138k #(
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
    parameter FMA = 0
) (
    input wire clk,               // 50 MHz (V22)
    input wire btn_reset,         // high when pressed (S0 of the board is active low: invert it at the pin)
    input wire spi_sclk, input wire spi_mosi, input wire spi_cs_n, output wire spi_miso,   // host SPI (mode 0)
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
    // 50 MHz x 25.25 = VCO 1262.5 MHz: / 10 = 126.25 (serial), / 20 = 63.125 (GPU, and the SDRAM's clock half a cycle later)
    PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(25), .MDIV_FRAC_SEL(2), .ODIV0_SEL(10), .ODIV1_SEL(20), .ODIV2_SEL(20), .CLKOUT0_EN("TRUE"), .CLKOUT1_EN("TRUE"), .CLKOUT2_EN("TRUE"), .CLKOUT2_PE_COARSE(10), .CLKFB_SEL("INTERNAL")) pll (
        .CLKIN(clk), .CLKFB(1'b0), .CLKOUT0(clk_ser), .CLKOUT1(clk_63), .CLKOUT2(clk_sdp), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
        .CLKFBOUT(), .LOCK(lock), .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(1'b1), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .ODSEL0(7'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0), .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0), .ODSEL0_FRAC(3'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .RESET(1'b0), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0));
    assign clk_gpu = HALF ? clk_ser : clk_63;
    CLKDIV #(.DIV_MODE("5")) div (
        .HCLKIN(clk_ser), .RESETN(lock), .CALIB(1'b1), .CLKOUT(clk_pix));

    wire sd_clk_h;
    assign O_sdram_clk = HALF ? sd_clk_h : clk_sdp;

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
    wire done, unused_x;
    wire [9:0] fx, fy;
    wire row_start, frame_start;
    wire [15:0] fb_d;
    wire [31:0] dq_o; wire dq_oe;
    assign IO_sdram_dq = dq_oe ? dq_o : 32'hzzzzzzzz;
    band_host_system #(.WARPS_PER_CORE(WARPS_PER_CORE), .FP_LANES(FP_LANES), .FP32(FP32),
        .HAS_DIV(HAS_DIV), .RCP(RCP), .LOGIC(LOGIC), .DCH(DCH), .BANKED(BANKED),
        .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .ATTR(ATTR), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .VM(VM), .HALF(HALF), .SBX(SBX), .FP16(FP16), .FPRF(FPRF)) sys (
        .clk(clk_gpu), .btn_reset(reset), .led_done(done), .led_x(unused_x),
        .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_cs_n(spi_cs_n), .spi_miso(spi_miso),
        .pclk(clk_pix), .preset(reset_pix), .fb_x(fx), .fb_y(fy), .row_start(row_start),
        .frame_start(frame_start), .fb_d(fb_d),
        .sd_clk(sd_clk_h), .sd_cke(O_sdram_cke), .sd_cs_n(O_sdram_cs_n), .sd_ras_n(O_sdram_ras_n), .sd_cas_n(O_sdram_cas_n),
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
        OSER10 s (
            .Q(ser[i]), .D0(sym[i][0]), .D1(sym[i][1]), .D2(sym[i][2]), .D3(sym[i][3]),
            .D4(sym[i][4]), .D5(sym[i][5]), .D6(sym[i][6]), .D7(sym[i][7]), .D8(sym[i][8]),
            .D9(sym[i][9]), .PCLK(clk_pix), .FCLK(clk_ser), .RESET(reset_pix));
    end
    for (i = 0; i < 3; i = i + 1) begin : dpairs
        ELVDS_OBUF o (.I(ser[i]), .O(tmds_d_p[i]), .OB(tmds_d_n[i]));
    end
    ELVDS_OBUF oc (.I(ser[3]), .O(tmds_clk_p), .OB(tmds_clk_n));
endmodule
