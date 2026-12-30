`default_nettype none
// For synthesis and timing only (not for the board): NC cores of syn/x138, each with its memory ports on a chain of registers instead of
// the DDR3 controller: a word is shifted in from a pin, what goes out is folded onto a pin.
module top_x138 #(
    parameter NC = 1,
    parameter T = 8,
    parameter WARPS_PER_CORE = 8,
    parameter FP_LANES = 8,
    parameter SLW = 10,
    parameter IX = 9,
    parameter IW = 32,
    parameter RB = 5,
    parameter I32 = 0,
    parameter CRW = 0,              // log2 of the words a port of the data cache reads
    parameter LEAN = 0,             // one register file a lane, fewer DSPs (DUAL = 0)
    parameter DUAL = 0              // core_pipe_wide
) (
    input wire clk, input wire rst, input wire din, output reg dout,
    input wire spi_sclk, input wire spi_mosi, input wire spi_cs_n, output wire [NC-1:0] spi_miso
);
    localparam XN = 14;
    // both clocks from one PLL, so they arrive together: from two pins the register files' transfers between them have no common path
    // (50 MHz x 20 = 1000 MHz; / 20, / 10)
    wire clk_g, clk2x, lock;
    PLL #(.FCLKIN("50"), .IDIV_SEL(1), .FBDIV_SEL(1), .MDIV_SEL(20), .ODIV0_SEL(20), .ODIV1_SEL(10), .CLKOUT0_EN("TRUE"), .CLKOUT1_EN("TRUE")) pll (
        .CLKIN(clk), .CLKFB(1'b0), .CLKFBOUT(), .LOCK(lock), .CLKOUT0(clk_g), .CLKOUT1(clk2x), .CLKOUT2(), .CLKOUT3(), .CLKOUT4(), .CLKOUT5(), .CLKOUT6(),
        .RESET(1'b0), .PLLPWD(1'b0), .RESET_I(1'b0), .RESET_O(1'b0), .FBDSEL(6'd0), .IDSEL(6'd0), .MDSEL(7'd0), .MDSEL_FRAC(3'd0),
        .ODSEL0(7'd0), .ODSEL0_FRAC(3'd0), .ODSEL1(7'd0), .ODSEL2(7'd0), .ODSEL3(7'd0), .ODSEL4(7'd0), .ODSEL5(7'd0), .ODSEL6(7'd0),
        .DT0(4'd0), .DT1(4'd0), .DT2(4'd0), .DT3(4'd0), .ICPSEL(6'd0), .LPFRES(3'd0), .LPFCAP(2'd0), .PSSEL(3'd0), .PSDIR(1'b0), .PSPULSE(1'b0),
        .ENCLK0(1'b1), .ENCLK1(1'b1), .ENCLK2(1'b1), .ENCLK3(1'b1), .ENCLK4(1'b1), .ENCLK5(1'b1), .ENCLK6(1'b1), .SSCPOL(1'b0), .SSCON(1'b0), .SSCMDSEL(7'd0), .SSCMDSEL_FRAC(3'd0));
    reg [1:0] rs; always @(posedge clk_g) rs <= {rs[0], rst || !lock};
    reg [NC-1:0] fold;
    for (genvar c = 0; c < NC; c = c + 1) begin : core
        wire [XN-1:0] rq, we; wire [21*XN-1:0] ad; wire [6*XN-1:0] nb; wire [128*XN-1:0] wd; wire [15:0] fb;
        reg [4*XN+129-1:0] sr; reg [128*XN-1:0] rd;
        always @(posedge clk_g) begin sr <= {sr[4*XN+127:0], din}; end
        always @(posedge clk_g) for (int i = 0; i < XN; i = i + 1) rd[128*i +: 128] <= sr[127:0];
        wire [XN-1:0] ax = sr[128 +: XN], wn = sr[128+XN +: XN], rv = sr[128+2*XN +: XN], dn = sr[128+3*XN +: XN];
        reg [157*XN+15:0] o; reg [XN*5+3:0] o2;
        always @(posedge clk_g) begin
            o <= {fb, rq, we, ad, nb, wd};
            for (int i = 0; i < XN * 5 + 4; i = i + 1) o2[i] <= ^(o[(32*i) % (157*XN) +: 32]);
            fold[c] <= ^o2;
        end
        band_host_system #(.T(T), .SLW(SLW), .IX(IX), .IW(IW), .RB(RB), .I32(I32), .DUAL(DUAL), .LEAN(LEAN), .CRW(CRW), .CORES(NC), .CORE(c), .WARPS_PER_CORE(WARPS_PER_CORE), .CWARPS(WARPS_PER_CORE), .FP_LANES(FP_LANES), .HAS_DIV(0), .RCP(1), .LOGIC(1), .BHB(3), .PP(1), .TCTS(3),
            .ATTR(0), .FMA(1), .SUBMIT(0), .HASCMP(0), .PAIRS(1), .FP_IREG(0), .FP_FPIPE(3), .SB(2), .VM(1), .FP16(0), .FPRF(1)) sys (
            .clk(clk_g), .clk2(clk2x), .btn_reset(rs[1]), .led_done(), .led_x(), .pc_we_o(), .pc_a_o(), .pc_d_o(), .pc_we(1'b0), .pc_a(8'd0), .pc_d(32'd0), .st_o(), .st_i(7'd0), .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_cs_n(spi_cs_n), .spi_miso(spi_miso[c]),
            .pclk(clk_g), .preset(rs[1]), .fb_x(sr[9:0]), .fb_y(sr[19:10]), .row_start(sr[20]), .frame_start(sr[21]), .fb_d(fb),
            .x_req(rq), .x_we(we), .x_addr(ad), .x_nb(nb), .x_wdata(wd), .x_ack(ax), .x_wr_next(wn), .x_rd_valid(rv), .x_done(dn), .x_rdata(rd));
    end
    always @(posedge clk_g) dout <= ^fold;
endmodule
