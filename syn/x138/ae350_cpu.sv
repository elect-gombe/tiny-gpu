// The GW5AST-138's own RISC-V (Andes A25, AE350_SOC) as the CPU that gives the GPU's commands (band_host_system, MCU = 2), in place of mcu/rv_pipe.sv.
// Program: a block RAM at 0x80000000 (CPU_ROM, $readmemh). Data: 0x00000000 up, the GPU's memory (ae350_mem). Commands: the extended APB slave at 0xF8000000,
// the same words as rv_pipe's at 0x80000000. core_clk: PLL_R[0]'s CLKOUT1 (MUG1031), up to 800 MHz; the buses run on clk. The other ties are LiteX's.
// The program is to turn the caches off first (ae350/start.S) and to "fence" between writing memory and a command that reads it.
module ae350_cpu #(parameter CPU_ROM = "", parameter ROM_AW = 11, parameter RSTW = 23, parameter BIG = 0, parameter L2 = 0) (      // BIG: all of the DDR3 (1 GB) at 0, by a port of its own (ae350_ddr.sv), for the caches and an operating system; 0: the first 8 MB (ae350_mem.sv). L2 (with BIG): a second-level cache of 2^(L2 + 6) bytes (11: 128 KB), 0: none
         // 2^RSTW cycles of reset (23: 0.17 s)
    input  wire        clk, core_clk, reset,
    output wire        io_we, io_re, output wire [9:0] io_a, output wire [31:0] io_d, input wire [31:0] io_q, input wire io_ready,
    output wire        m_req, m_we, output wire [20:0] m_addr, input wire m_ack, m_wr_next, output wire [31:0] m_wdata,
    input  wire        m_rd_valid, input wire [31:0] m_rdata, input wire m_done,
    output wire        b_req, b_we, output wire [27:0] b_addr, output wire [127:0] b_wdata, input wire b_ack, b_wr_next, b_wdone, b_rd_valid, input wire [127:0] b_rdata, input wire sn_v, sn_w, sn_own, input wire [24:0] sn_a,      // (BIG)
    input  wire        rxd, output wire txd,                               // the chip's UART2 (0xF0300000)
    output wire        fl_sck, fl_mosi, fl_cs, input wire fl_miso,         // the board's flash; fl_cs: 1 while it is chosen
    output wire [2:0]  sd_o, input wire [2:0] sd_i,                        // the SD card's slot: {DAT3 = CS (0: chosen), CMD = MOSI, CLK}, {DAT2, DAT1, DAT0 = MISO}
    input  wire        pe,                                                 // a cycle: triangles that a register started are drawn: as ev[0]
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
    // 0xF8000620, 624: the SD card (sd_port, at the end of this file)
    reg [2:0] pin; reg [31:0] sh; reg [7:0] fc; reg xh, mi; reg [31:0] xq; reg [1:0] pend, e0; wire fb = fc[7]; wire [31:0] aq; wire ar;
    // xs, sy: from registers, valid from the first cycle of penable on (the bus gives the address a cycle before): straight from the CPU's corner they were 13 gates into ae350_ddr.sv.
    // What began in the cycle before sy shows in clean; what comes later waits
    wire xa = paddr[10:3] == 8'hC3 || paddr[10:3] == 8'hC4; reg xs, sy; always @(posedge clk) begin xs <= psel && xa; sy <= hw_rstn && psel && !xa; end
    wire sb; wire [31:0] sq; wire sd = paddr[5]; wire xb = sd ? sb : fb;            // (sd: one of the SD card's two)
    wire xw = xs && penable && pwrite && !xb, xr = xs && penable && !pwrite && !xb && !xh;
    assign fl_cs = pin[2], fl_sck = fb ? fc[1] : pin[0], fl_mosi = fb ? sh[31] : pin[1], pready = xs ? (pwrite ? !xb : xh) : ar, prdata = xh ? xq : aq;
    always @(posedge clk) begin
        xh <= xr; xq <= sd ? sq : paddr[2] ? {30'd0, pend} : sh; e0 <= ev; mi <= fl_miso;
        if (psel && penable && pwrite && paddr[10:2] == 9'h185) pin <= pwdata[2:0];
        if (xw && !sd && !paddr[2]) begin sh <= pwdata; fc <= 8'h80; end else if (fb) begin fc <= fc + 1'b1; if (fc[1:0] == 2'd3) sh <= {sh[30:0], mi}; end      // (mi: the pin a cycle before SCK falls)
        pend <= (pend & ~({2{xw && !sd && paddr[2]}} & pwdata[1:0])) | {ev[1] ^ e0[1], (ev[0] && !e0[0]) || pe};
        if (!hw_rstn) begin pin <= 3'd0; fc <= 8'd0; xh <= 1'b0; pend <= 2'd0; end
    end
    wire [2:0] so, se; sd_port card (.clk(clk), .rstn(hw_rstn), .cw(xw && sd && !paddr[2]), .dw(xw && sd && paddr[2]), .dr(xr && sd && paddr[2]), .a(paddr[2]), .d(pwdata), .q(sq), .wt(sb), .pw(pwrite), .so(so), .se(se), .sd_o(sd_o), .sd_i(sd_i));
    // UART2's line: 1 until it is seen high for the first time (nobody could speak otherwise)
    wire t2; reg [1:0] ts; reg tu; always @(posedge clk) begin ts <= {ts[0], t2}; tu <= hw_rstn && (tu || ts[1]); end assign txd = ts[1] || !tu;
    ae350_apb apb (.clk(clk), .reset(!hw_rstn), .psel(psel && !xs), .penable(penable), .pwrite(pwrite), .paddr(paddr), .pwdata(pwdata), .prdata(aq), .pready(ar),
        .io_we(we_a), .io_re(re_a), .io_a(io_a), .io_d(io_d), .io_q(io_q), .io_ready(io_ready && clean));
    generate if (BIG) begin : big
        (* ram_style = "block" *) reg [31:0] rom [0:(1 << ROM_AW) - 1]; reg [31:0] rq;
        initial if (CPU_ROM != "") $readmemh(CPU_ROM, rom);
        always @(posedge clk) if (rom_htrans[1]) rq <= rom[rom_haddr[ROM_AW+1:2]];
        assign rom_hrdata = rq, rom_hready = 1'b1, m_req = 1'b0, m_we = 1'b0, m_addr = 21'd0, m_wdata = 32'd0;
        ae350_ddr #(.L2(L2)) mem (.sn_v(sn_v), .sn_w(sn_w), .sn_own(sn_own), .sn_a(sn_a), .clk(clk), .reset(!hw_rstn), .haddr(haddr), .htrans(htrans), .hwrite(hwrite), .hsize(hsize), .hwdata(hwdata), .hrdata(hrdata), .hready(hready), .sync(sy), .clean(clean),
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
        .RET2N(1'b1), .SPI2_HOLDN_IN(1'b1), .SPI2_WPN_IN(1'b1), .SPI2_CLK_IN(se[0] && so[0]), .SPI2_CSN_IN(!se[2] || so[2]), .SPI2_MISO_IN(sd_i[0]), .SPI2_MOSI_IN(!se[1] || so[1]),
        .SPI2_CLK_OUT(so[0]), .SPI2_CLK_OE(se[0]), .SPI2_CSN_OUT(so[2]), .SPI2_CSN_OE(se[2]), .SPI2_MOSI_OUT(so[1]), .SPI2_MOSI_OE(se[1]), .I2C_SCL_IN(1'b0),
        .I2C_SDA_IN(1'b0), .UART1_RXD(1'b0), .UART1_CTSN(1'b0), .UART1_DSRN(1'b0), .UART1_DCDN(1'b0), .UART1_RIN(1'b0), .UART2_RXD(rxd), .UART2_TXD(t2), .UART2_CTSN(1'b1), .UART2_DCDN(1'b1),
        .UART2_DSRN(1'b1), .UART2_RIN(1'b1), .DBG_TCK(1'b1), .TMS_IN(1'b1), .TRST_IN(1'b1), .TDI_IN(1'b0), .TEST_CLK(1'b0), .TEST_MODE(1'b0), .TEST_RSTN(1'b1));
endmodule

// THE SD CARD in its SPI mode (mode 0). Two words of the CPU's: the setting and the data.
// 0xF8000620 (it can be written when nothing is under way): bit 0: the card is chosen (CS low); 2:1: the clock: 0: clk / 128 (391 kHz, for the card's start), 1: clk / 4 (12.5 MHz), 2: clk / 2 (25 MHz),
//   3: clk / 8 (6.25 MHz); 3: the data's words are single bytes; 4: a read of the data sends the next 1s at once (for blocks: the last word of a block is read with this bit 0);
//   5: the pins are the chip's own SPI2's (0xF0F00000), CS too: bit 0 keeps it low between its transfers. Read: these bits; 6: a transfer is under way (a read of this word does not wait);
//   8: DAT0, 9: DAT1, 10: DAT2 as they are now
// 0xF8000624: a write sends the word, bits 7:0 first, each byte's bit 7 first; a read waits for the end and gives what came back in the same order. With bit 3 of the setting only bits 7:0
// What is read is taken when the clock falls again, a whole period after the card began to give it
module sd_port (
    input wire clk, rstn, cw, dw, dr, a, pw, input wire [31:0] d, output wire [31:0] q, output wire wt,      // the setting is written, the data is written, read; a: the address is the data's; wt: the access waits
    input wire [2:0] so, se,                                                                   // SPI2's {CS, MOSI, CLK} and which of them it drives
    output wire [2:0] sd_o, input wire [2:0] sd_i
);
    reg [5:0] ct, n, dv; reg ck; reg [31:0] sh; wire on = n != 6'd0; wire go = dw || (dr && ct[4]);
    wire [5:0] half = ct[2:1] == 2'd0 ? 6'd63 : ct[2:1] == 2'd1 ? 6'd1 : ct[2:1] == 2'd2 ? 6'd0 : 6'd3;
    assign wt = on && (a || pw), q = !a ? {21'd0, sd_i[2:0], 1'b0, on, ct} : ct[3] ? {24'd0, sh[7:0]} : {sh[7:0], sh[15:8], sh[23:16], sh[31:24]};
    always @(posedge clk) begin
        if (cw) ct <= d[5:0];
        dv <= !on || dv == 6'd0 ? half : dv - 6'd1;
        if (go) begin sh <= dw ? {d[7:0], d[15:8], d[23:16], d[31:24]} : 32'hFFFFFFFF; n <= ct[3] ? 6'd8 : 6'd32; end
        else if (on && dv == 6'd0) begin ck <= !ck; if (ck) begin sh <= {sh[30:0], sd_i[0]}; n <= n - 6'd1; end end
        if (!rstn) begin ct <= 6'd0; n <= 6'd0; ck <= 1'b0; end
    end
    assign sd_o = ct[5] ? {!ct[0] && (so[2] || !se[2]), so[1] || !se[1], so[0] && se[0]} : {!ct[0], sh[31] || !on, ck};
endmodule
