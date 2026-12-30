// The GW5AST-138's own RISC-V (Andes A25, AE350_SOC) as the CPU that gives the GPU's commands (band_host_system, MCU = 2), in place of mcu/rv_pipe.sv.
// Program: a block RAM at 0x80000000 (CPU_ROM, $readmemh). Data: 0x00000000 up, the GPU's memory (ae350_mem). Commands: the extended APB slave at 0xF8000000,
// the same words as rv_pipe's at 0x80000000. core_clk: PLL_R[0]'s CLKOUT1 (MUG1031), up to 800 MHz; the buses run on clk. The other ties are LiteX's.
// The program is to turn the caches off first (ae350/start.S) and to "fence" between writing memory and a command that reads it.
module ae350_cpu #(parameter CPU_ROM = "", parameter ROM_AW = 11, parameter RSTW = 23, parameter BIG = 0) (      // BIG: all of the DDR3 (1 GB) at 0, by a port of its own (ae350_ddr.sv), for the caches and an operating system; 0: the first 8 MB (ae350_mem.sv)
         // 2^RSTW cycles of reset (23: 0.17 s)
    input  wire        clk, core_clk, reset,
    output wire        io_we, io_re, output wire [9:0] io_a, output wire [31:0] io_d, input wire [31:0] io_q, input wire io_ready,
    output wire        m_req, m_we, output wire [20:0] m_addr, input wire m_ack, m_wr_next, output wire [31:0] m_wdata,
    input  wire        m_rd_valid, input wire [31:0] m_rdata, input wire m_done,
    output wire        b_req, b_we, output wire [27:0] b_addr, output wire [127:0] b_wdata, input wire b_ack, b_wr_next, b_wdone, b_rd_valid, input wire [127:0] b_rdata,      // (BIG)
    input  wire        rxd, output wire txd,                               // the chip's UART2 (0xF0300000)
    output wire        fl_sck, fl_mosi, fl_cs, input wire fl_miso,         // the board's flash; fl_cs: 1 while it is chosen
    input  wire [1:0]  ev                                                  // a change to 1 of bit 0 (the drawing is done), any change of bit 1 (the screen's frame): GP_INT[0], [1]
);
    reg [RSTW:0] rc; wire hw_rstn = rc[RSTW];
    always @(posedge clk) if (reset) rc <= 0; else if (!hw_rstn) rc <= rc + 1'b1;
    wire [31:0] haddr, rom_haddr, rom_hrdata, paddr, pwdata, prdata; wire [1:0] htrans, rom_htrans; wire [2:0] hsize; wire [63:0] hwdata, hrdata;
    wire hwrite, hready, rom_hready, psel, penable, pwrite, pready, clean, we_a, re_a;
    // a command goes to the GPU, or its status is read, only once the CPU's line is in the memory (and forgotten)
    assign io_we = we_a && clean, io_re = re_a && clean;
    // words of this module's own, above the GPU's 1 KB: 0xF8000614: the flash's pins {CS, MOSI, SCK} by hand (this one goes to the lamps too); 0xF8000618: a write sends 32 bits to the
    // flash, the high one first, clk / 4 each, a read waits for the end and gives what came back; 0xF800061C: the interrupts that wait (a write of 1s takes them back)
    reg [2:0] pin; reg [31:0] sh; reg [7:0] fc; reg xh, mi; reg [31:0] xq; reg [1:0] pend, e0; wire fb = fc[7]; wire [31:0] aq; wire ar;
    // xs, sy: from registers, valid from the first cycle of penable on (the bus gives the address a cycle before): straight from the CPU's corner they were 13 gates into ae350_ddr.sv.
    // What began in the cycle before sy shows in clean; what comes later waits
    wire xa = paddr[10:3] == 8'hC3; reg xs, sy; always @(posedge clk) begin xs <= psel && xa; sy <= hw_rstn && psel && !xa; end
    wire xw = xs && penable && pwrite && !fb, xr = xs && penable && !pwrite && !fb && !xh;
    assign fl_cs = pin[2], fl_sck = fb ? fc[1] : pin[0], fl_mosi = fb ? sh[31] : pin[1], pready = xs ? (pwrite ? !fb : xh) : ar, prdata = xh ? xq : aq;
    always @(posedge clk) begin
        xh <= xr; xq <= paddr[2] ? {30'd0, pend} : sh; e0 <= ev; mi <= fl_miso;
        if (psel && penable && pwrite && paddr[10:2] == 9'h185) pin <= pwdata[2:0];
        if (xw && !paddr[2]) begin sh <= pwdata; fc <= 8'h80; end else if (fb) begin fc <= fc + 1'b1; if (fc[1:0] == 2'd3) sh <= {sh[30:0], mi}; end      // (mi: the pin a cycle before SCK falls)
        pend <= (pend & ~({2{xw && paddr[2]}} & pwdata[1:0])) | {ev[1] ^ e0[1], ev[0] && !e0[0]};
        if (!hw_rstn) begin pin <= 3'd0; fc <= 8'd0; xh <= 1'b0; pend <= 2'd0; end
    end
    // UART2's line: 1 until it is seen high for the first time (nobody could speak otherwise)
    wire t2; reg [1:0] ts; reg tu; always @(posedge clk) begin ts <= {ts[0], t2}; tu <= hw_rstn && (tu || ts[1]); end assign txd = ts[1] || !tu;
    ae350_apb apb (.clk(clk), .reset(!hw_rstn), .psel(psel && !xs), .penable(penable), .pwrite(pwrite), .paddr(paddr), .pwdata(pwdata), .prdata(aq), .pready(ar),
        .io_we(we_a), .io_re(re_a), .io_a(io_a), .io_d(io_d), .io_q(io_q), .io_ready(io_ready && clean));
    generate if (BIG) begin : big
        (* ram_style = "block" *) reg [31:0] rom [0:(1 << ROM_AW) - 1]; reg [31:0] rq;
        initial if (CPU_ROM != "") $readmemh(CPU_ROM, rom);
        always @(posedge clk) if (rom_htrans[1]) rq <= rom[rom_haddr[ROM_AW+1:2]];
        assign rom_hrdata = rq, rom_hready = 1'b1, m_req = 1'b0, m_we = 1'b0, m_addr = 21'd0, m_wdata = 32'd0;
        ae350_ddr mem (.clk(clk), .reset(!hw_rstn), .haddr(haddr), .htrans(htrans), .hwrite(hwrite), .hsize(hsize), .hwdata(hwdata), .hrdata(hrdata), .hready(hready), .sync(sy), .clean(clean),
            .m_req(b_req), .m_we(b_we), .m_addr(b_addr), .m_ack(b_ack), .m_wr_next(b_wr_next), .m_wdone(b_wdone), .m_wdata(b_wdata), .m_rd_valid(b_rd_valid), .m_rdata(b_rdata));
    end else begin : first8
    assign b_req = 1'b0, b_we = 1'b0, b_addr = 28'd0, b_wdata = 128'd0;
    ae350_mem #(.ROM_AW(ROM_AW), .ROM_FILE(CPU_ROM)) mem (.clk(clk), .reset(!hw_rstn), .haddr(haddr), .htrans(htrans), .hwrite(hwrite), .hsize(hsize), .hwdata(hwdata), .hrdata(hrdata), .hready(hready),
        .rom_haddr(rom_haddr), .rom_htrans(rom_htrans), .rom_hrdata(rom_hrdata), .rom_hready(rom_hready), .sync(psel), .clean(clean),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_ack(m_ack), .m_wr_next(m_wr_next), .m_wdata(m_wdata), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .m_done(m_done));
    end endgenerate
    // APB_CE: all the peripherals' clocks run: one that stands still never answers, and the CPU reads ahead at addresses that no program asked for
    AE350_SOC soc (
        .CORE_CLK(core_clk), .DDR_CLK(clk), .AHB_CLK(clk), .APB_CLK(clk), .RTC_CLK(clk), .POR_N(1'b1), .HW_RSTN(hw_rstn), .CORE_CE(1'b1), .AXI_CE(1'b1), .DDR_CE(1'b1), .AHB_CE(1'b1),
        .APB_CE(8'hFF), .APB2AHB_CE(1'b1), .WAKEUP_IN(1'b0), .GP_INT({14'd0, pend}), .DMA_REQ(8'd0), .ROM_HRDATA(rom_hrdata), .ROM_HREADY(rom_hready), .ROM_HRESP(1'b0),
        .ROM_HADDR(rom_haddr), .ROM_HTRANS(rom_htrans), .APB_PADDR(paddr), .APB_PENABLE(penable), .APB_PSEL(psel), .APB_PWDATA(pwdata), .APB_PWRITE(pwrite), .APB_PRDATA(prdata),
        .APB_PREADY(pready), .APB_PSLVERR(1'b0), .EXTS_HRDATA(32'd0), .EXTS_HREADYIN(1'b1), .EXTS_HRESP(1'b0), .EXTM_HADDR(32'd0), .EXTM_HBURST(3'd0), .EXTM_HPROT(4'd0),
        .EXTM_HREADY(1'b0), .EXTM_HSEL(1'b0), .EXTM_HSIZE(3'd0), .EXTM_HTRANS(2'd0), .EXTM_HWDATA(64'd0), .EXTM_HWRITE(1'b0), .DDR_HRDATA(hrdata), .DDR_HREADY(hready),
        .DDR_HRESP(1'b0), .DDR_HADDR(haddr), .DDR_HSIZE(hsize), .DDR_HTRANS(htrans), .DDR_HWDATA(hwdata), .DDR_HWRITE(hwrite), .GPIO_IN(32'd0), .SCAN_EN(1'b0), .SCAN_TEST(1'b0),
        .SCAN_IN(20'hfffff), .INTEG_TCK(1'b1), .INTEG_TDI(1'b1), .INTEG_TMS(1'b1), .INTEG_TRST(1'b0), .PGEN_CHAIN_I(1'b1), .EMA(3'b011), .EMAW(2'b01), .EMAS(1'b0), .RET1N(1'b1),
        .RET2N(1'b1), .SPI2_HOLDN_IN(1'b0), .SPI2_WPN_IN(1'b0), .SPI2_CLK_IN(1'b0), .SPI2_CSN_IN(1'b0), .SPI2_MISO_IN(1'b0), .SPI2_MOSI_IN(1'b0), .I2C_SCL_IN(1'b0),
        .I2C_SDA_IN(1'b0), .UART1_RXD(1'b0), .UART1_CTSN(1'b0), .UART1_DSRN(1'b0), .UART1_DCDN(1'b0), .UART1_RIN(1'b0), .UART2_RXD(rxd), .UART2_TXD(t2), .UART2_CTSN(1'b1), .UART2_DCDN(1'b1),
        .UART2_DSRN(1'b1), .UART2_RIN(1'b1), .DBG_TCK(1'b1), .TMS_IN(1'b1), .TRST_IN(1'b1), .TDI_IN(1'b0), .TEST_CLK(1'b0), .TEST_MODE(1'b0), .TEST_RSTN(1'b1));
endmodule
