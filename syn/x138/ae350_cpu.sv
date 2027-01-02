// The GW5AST-138's own RISC-V (Andes A25, AE350_SOC) as the CPU that gives the GPU's commands (band_host_system, MCU = 2), in place of mcu/rv_pipe.sv.
// Program: a block RAM at 0x80000000 (CPU_ROM, $readmemh). Data: 0x00000000 up, the GPU's memory (ae350_mem). Commands: the extended APB slave at 0xF8000000,
// the same words as rv_pipe's at 0x80000000. core_clk: PLL_R[0]'s CLKOUT1 (MUG1031), up to 800 MHz; the buses run on clk. The other ties are LiteX's.
// The program is to turn the caches off first (ae350/start.S) and to "fence" between writing memory and a command that reads it.
module ae350_cpu #(parameter CPU_ROM = "", parameter ROM_AW = 11, parameter RSTW = 23, parameter BIG = 0, parameter L2 = 0, parameter USB = 0, parameter DMA = 0, parameter P2L = 0, parameter P2S = 0, parameter FALL = 0, parameter P4 = 0, parameter QMG = 0, parameter BRV = 0, parameter FM3 = 0) (      // BIG: all of the DDR3 (1 GB) at 0, by a port of its own (ae350_ddr.sv), for the caches and an operating system; 0: the first 8 MB (ae350_mem.sv). L2 (with BIG): a second-level cache of 2^(L2 + 6) bytes (11: 128 KB), 0: none. USB: 1: a USB host (usb_lite.sv), 0: none. DMA (with BIG): 1: the shared DMA (tg_dma.sv) and the SD card's 4-bit unit (sd_host.sv), 0: none
         // 2^RSTW cycles of reset (23: 0.17 s)
    input  wire        clk, core_clk, reset, clk2,                         // clk2: twice clk, an edge of it at each of clk's
    output wire        io_we, io_re, output wire [9:0] io_a, output wire [31:0] io_d, input wire [31:0] io_q, input wire io_ready,
    output wire        m_req, m_we, output wire [20:0] m_addr, input wire m_ack, m_wr_next, output wire [31:0] m_wdata,
    input  wire        m_rd_valid, input wire [31:0] m_rdata, input wire m_done,
    output wire        b_req, b_we, output wire [27:0] b_addr, output wire [127:0] b_wdata, input wire b_ack, b_wr_next, b_wdone, b_rd_valid, b_rv2, input wire [127:0] b_rdata, input wire sn_v, sn_w, sn_own, input wire [24:0] sn_a,      // (BIG)
    input  wire        rxd, output wire txd,                               // the chip's UART2 (0xF0300000)
    output wire        fl_sck, fl_mosi, fl_cs, input wire fl_miso,         // the board's flash; fl_cs: 1 while it is chosen
    output wire [2:0]  sd_o, input wire [2:0] sd_i,                        // the SD card's slot: {DAT3 = CS (0: chosen), CMD = MOSI, CLK}, {DAT2, DAT1, DAT0 = MISO}
    input  wire        clk48, output wire [3:0] us_o, input wire [1:0] us_i,      // (USB) 48 MHz; {D- driven, D+ driven, D-, D+}, {D-, D+}
    // (DMA) its port of the memory; the DDR3 controller's clock and its reset; the card's pins: {on: they are sd_host's, CLK, CMD driven, CMD, DAT driven, DAT[3:0]}, {CMD, DAT[3:0]}
    output wire        t_req, t_we, output wire [27:0] t_addr, output wire [5:0] t_nb, output wire [127:0] t_wdata, output wire [7:0] t_wskip, input wire t_ack, t_wr_next, t_wdone, t_rd_valid, input wire [127:0] t_rdata,
    input  wire        ck, crst, output wire [8:0] sh_o, input wire [4:0] sh_i,
    input  wire        pe,                                                 // a cycle: triangles that a register started are drawn: as ev[0]
    input  wire [1:0]  ev                                                  // a change to 1 of bit 0 (the drawing is done), any change of bit 1 (the screen's frame): GP_INT[0], [1]
);
    reg [RSTW:0] rc; wire hw_rstn = rc[RSTW];
    reg mrst /* synthesis syn_preserve = 1 */; always @(posedge clk) mrst <= !hw_rstn;      // (the memory's own: timing)
    reg porq = 1'b0; always @(posedge clk) if (rc[RSTW-3]) porq <= 1'b1;      // the CPU's power-on reset: over after an eighth of the first reset, once and for all
    always @(posedge clk) if (reset) rc <= 0; else if (!hw_rstn) rc <= rc + 1'b1;
    wire [31:0] haddr, rom_haddr, rom_hrdata, paddr, pwdata, prdata; wire [1:0] htrans, rom_htrans; wire [2:0] hsize; wire [63:0] hwdata, hrdata;
    wire hwrite, hready, rom_hready, psel, penable, pwrite, pready, clean, we_a, re_a;
    // a command goes to the GPU, or its status is read, only once the CPU's line is in the memory (and forgotten)
    assign io_we = we_a && clean, io_re = re_a && clean;
    // words of this module's own, above the GPU's 1 KB: 0xF8000614: the flash's pins {CS, MOSI, SCK} by hand (this one goes to the lamps too); 0xF8000618: a write sends 32 bits to the
    // flash, the high one first, clk / 4 each, a read waits for the end and gives what came back; 0xF800061C: the interrupts that wait (a write of 1s takes them back)
    // 0xF8000620, 624: the SD card (sd_port, at the end of this file)
    // 0xF8040000, 0xF8050000 (DMA): the shared DMA's and sd_host's registers; their interrupts: GP_INT[3], bits 4:2 of 0xF800061C; its bits 19:16 say what is there (split, merge, sd_host, tg_dma)
    // 0xF8020000 .. 0xF803FFFF (USB): the USB host: its two registers, and from 0xF8030000 on its memory (2 KB); whole words only; its interrupt: GP_INT[2]. Nothing else may answer there: all else looks at the low bits only
    reg [2:0] pin; reg [31:0] sh; reg [7:0] fc; reg xh, mi; reg [31:0] xq; reg [1:0] pend, e0; wire fb = fc[7]; wire [31:0] aq; wire ar;
    // xs, sy: from registers, valid from the first cycle of penable on (the bus gives the address a cycle before): straight from the CPU's corner they were 13 gates into ae350_ddr.sv.
    // What began in the cycle before sy shows in clean; what comes later waits
    wire ta = DMA != 0 && paddr[18], ua = USB != 0 && paddr[17] && !ta, xa = !ua && !ta && (paddr[10:3] == 8'hC3 || paddr[10:3] == 8'hC4); reg xs, us, sy; always @(posedge clk) begin xs <= psel && xa; us <= psel && ua; sy <= hw_rstn && psel && !xa && !ua && !(ta && paddr[16]); end      // (sd_host's words do not need the memory)
    wire ur, u0; wire [31:0] uq;              // the USB host's answer, its interrupt
    reg u1 /* synthesis syn_preserve = 1 */, ui /* synthesis syn_preserve = 1 */; always @(posedge clk) begin u1 <= u0; ui <= u1; end      // (from registers to the chip's corner, as pend: straight from its LUT the CPU's interrupt unit got stuck on the board, circuit f25)
    // the interrupts' lines 0, 1/4, 1/2 or 3/4 of a cycle after clk's edge, chosen for each (0xF800061C, a write with bit 31: bits 9:8 GP_INT[0], 11:10 [1], 13:12 [2], 15:14 [3]). On the board the interrupt unit lost some
    // that came at one distance from the edges of its own clock, which is not ours (a quarter: with a core of ten times clk, half a cycle of the core's)
    // (pdq: pend once more, by the CPU's corner, so that all the lines have the same short way)
    // (this word's bit 20: the core has MOD565 and HADD565; 21: LD2; 22: ST2; 23: the F registers keep all 32 bits)
    reg [1:0] pdq /* synthesis syn_preserve = 1 */; always @(posedge clk) pdq <= pend;
    wire tpq; reg tpqq /* synthesis syn_preserve = 1 */; always @(posedge clk) tpqq <= tpq;      // (the DMA's and the SD unit's, in the same way)
    localparam NI = DMA != 0 ? 4 : 3; reg [7:0] iph; wire [NI-1:0] i0 = NI'({tpqq, ui, pdq}); wire [NI-1:0] gpi; reg [NI-1:0] i1 /* synthesis syn_preserve = 1 */, i2 /* synthesis syn_preserve = 1 */, i3 /* synthesis syn_preserve = 1 */;
    always @(negedge clk2) begin i1 <= i0; i3 <= i2; end
    always @(posedge clk2) i2 <= i1;
    for (genvar k = 0; k < NI; k = k + 1) begin : iq assign gpi[k] = iph[2*k+1] ? (iph[2*k] ? i3[k] : i2[k]) : iph[2*k] ? i1[k] : i0[k]; end
    // these words' access: the bus in registers first (xo: it is under way), so that nothing goes from the CPU's pins to its pready without one (timing; ae350_apb.sv does the same)
    reg xo, pwq; reg [5:2] pq; reg [31:0] dq; wire xdn;
    always @(posedge clk) begin pwq <= pwrite; pq <= paddr[5:2]; dq <= pwdata; xo <= hw_rstn && xs && penable && !xdn; end
    wire tdn, tsl; wire [31:0] tq; wire [2:0] tpd; wire [3:0] tmk;      // (DMA) an access is done, one is for it; what was read; its interrupts that wait; what is there
    wire sb; wire [31:0] sq; wire sd = pq[5]; wire xb = sd ? sb : fb;            // (sd: one of the SD card's two)
    wire xw = xo && pwq && !xb, xr = xo && !pwq && !xb && !xh; assign xdn = xo && (pwq ? !xb : xh);
    assign fl_cs = pin[2], fl_sck = fb ? fc[1] : pin[0], fl_mosi = fb ? sh[31] : pin[1], pready = ur || xdn || ar || tdn, prdata = us ? uq : tdn ? tq : xh ? xq : aq;
    always @(posedge clk) begin
        xh <= xr; xq <= sd ? sq : pq[2] ? {1'b0, 1'(FM3 != 0), 1'b1, 1'(P4 != 0), 1'(BRV != 0), 1'(QMG != 0), 1'(P4 % 2 != 0), 1'b1, 1'(FALL != 0), 1'(P2S != 0), 1'(P2L != 0), 1'b1, tmk, iph, 3'd0, tpd, pend} : sh; e0 <= ev; mi <= fl_miso;
        if (psel && penable && pwrite && !ua && !ta && paddr[10:2] == 9'h185) pin <= pwdata[2:0];
        if (xw && !sd && !pq[2]) begin sh <= dq; fc <= 8'h80; end else if (fb) begin fc <= fc + 1'b1; if (fc[1:0] == 2'd3) sh <= {sh[30:0], mi}; end      // (mi: the pin a cycle before SCK falls)
        pend <= (pend & ~({2{xw && !sd && pq[2] && !dq[31]}} & dq[1:0])) | {ev[1] ^ e0[1], (ev[0] && !e0[0]) || pe};
        if (xw && !sd && pq[2] && dq[31]) iph <= {DMA != 0 ? dq[15:14] : 2'd0, dq[13:8]};
        if (!hw_rstn) begin iph <= 8'd0; pin <= 3'd0; fc <= 8'd0; xh <= 1'b0; pend <= 2'd0; end
    end
    wire [2:0] so, se; sd_port card (.clk(clk), .rstn(hw_rstn), .cw(xw && sd && !pq[2]), .dw(xw && sd && pq[2]), .dr(xr && sd && pq[2]), .a(pq[2]), .d(dq), .q(sq), .wt(sb), .pw(pwq), .so(so), .se(se), .sd_o(sd_o), .sd_i(sd_i));
    generate if (USB != 0) begin : ush
        wire dp, dm, oe; assign us_o = {oe, oe, dm, dp};
        usb_lite usb (.clk(clk), .rst(!hw_rstn), .clk48(clk48), .psel(us), .penable(penable), .pwrite(pwrite), .paddr(paddr[16:0]), .pwdata(pwdata), .prdata(uq), .pready(ur), .irq(u0),
            .dp_i(us_i[0]), .dp_o(dp), .dm_i(us_i[1]), .dm_o(dm), .oe(oe));
    end else begin : nu assign us_o = 4'd0, uq = 32'd0, ur = 1'b0, u0 = 1'b0; end endgenerate
    generate if (DMA != 0) begin : dma
        // an access: the bus in registers, then one cycle of we or re to one of the two; to tg_dma only once the CPU's lines are in the memory and forgotten, as for the GPU
        reg td, th, tp, sent, tw, we1, re1, hi; reg [11:2] ta_; reg [31:0] tdw, tq_; reg dn; reg trst /* synthesis syn_preserve = 1 */; wire [31:0] q0, q1; wire k0, k1; wire go = tp && !sent && (th || clean);
        always @(posedge clk) begin
            trst <= !hw_rstn; td <= hw_rstn && psel && ta && !paddr[16]; th <= hw_rstn && psel && ta && paddr[16];
            tp <= hw_rstn && (td || th) && penable && !dn; tw <= pwrite; ta_ <= paddr[11:2]; tdw <= pwdata; hi <= th;
            sent <= tp && (sent || go); we1 <= go && tw; re1 <= go && !tw; dn <= hw_rstn && (k0 || k1); if (k0 || k1) tq_ <= k1 ? q1 : q0;
        end
        assign tsl = td || th, tdn = dn, tq = tq_, tmk = 4'b1111;
        wire [1:0] i0_; wire i1_; reg [2:0] pd; reg pq3 /* synthesis syn_preserve = 1 */; assign tpd = pd, tpq = pq3;
        always @(posedge clk) begin pd <= trst ? 3'd0 : (pd & ~({3{xw && !sd && pq[2] && !dq[31]}} & dq[4:2])) | {i1_, i0_}; pq3 <= |pd; end
        // sh_o[8]: the pins are sd_host's: when its CTRL says so, and after a reset until a program writes 0xF8000620: a transfer that the reset cut short may still be on the card's side, and sd_port drives CMD and DAT3
        wire on_; reg used, pins = 1'b1; assign sh_o[8] = pins;
        always @(posedge clk) begin used <= hw_rstn && ((xw && sd && !pq[2]) || (used && !on_)); pins <= on_ || !used; end
        wire rxv, rxr, txv, txr, serr; wire [31:0] rxd_, txd_;
        tg_dma #(.N(2), .MERGE(1), .SPLIT(1), .RB(4)) u (.clk(clk), .rst(trst), .r_we(we1 && !hi), .r_re(re1 && !hi), .r_a(ta_), .r_d(tdw), .r_q(q0), .r_ack(k0), .irq(i0_),
            .rx_v(rxv), .rx_d(rxd_), .rx_r(rxr), .tx_v(txv), .tx_d(txd_), .tx_r(txr), .sd_err(serr), .req(t_req), .we(t_we), .addr(t_addr), .nb(t_nb), .wdata(t_wdata), .wskip(t_wskip),
            .ack(t_ack), .wr_next(t_wr_next), .wdone(t_wdone), .rd_valid(t_rd_valid), .rdata(t_rdata));
        sd_host #(.DDRO(0)) h (.clk(clk), .rst(trst), .ck(ck), .crst(crst), .r_we(we1 && hi), .r_re(re1 && hi), .r_a(ta_), .r_d(tdw), .r_q(q1), .r_ack(k1), .irq(i1_),
            .rx_v(rxv), .rx_d(rxd_), .rx_r(rxr), .tx_v(txv), .tx_d(txd_), .tx_r(txr), .sd_err(serr), .on(on_), .sd_ck_o(sh_o[7]), .cmd_oe(sh_o[6]), .cmd_o(sh_o[5]), .dat_oe(sh_o[4]), .dat_o(sh_o[3:0]), .cmd_i(sh_i[4]), .dat_i(sh_i[3:0]));
    end else begin : nd assign tdn = 1'b0, tsl = 1'b0, tq = 32'd0, tpd = 3'd0, tmk = 4'd0, tpq = 1'b0, t_req = 1'b0, t_we = 1'b0, t_addr = 28'd0, t_nb = 6'd0, t_wdata = 128'd0, t_wskip = 8'd0, sh_o = 9'd0; end endgenerate
    // UART2's line: 1 until it is seen high for the first time (nobody could speak otherwise)
    wire t2; reg [1:0] ts; reg tu; always @(posedge clk) begin ts <= {ts[0], t2}; tu <= hw_rstn && (tu || ts[1]); end assign txd = ts[1] || !tu;
    ae350_apb apb (.clk(clk), .reset(!hw_rstn), .psel(psel && !xs && !us && !tsl), .penable(penable), .pwrite(pwrite), .paddr(paddr), .pwdata(pwdata), .prdata(aq), .pready(ar),
        .io_we(we_a), .io_re(re_a), .io_a(io_a), .io_d(io_d), .io_q(io_q), .io_ready(io_ready && clean));
    generate if (BIG) begin : big
        (* ram_style = "block" *) reg [31:0] rom [0:(1 << ROM_AW) - 1]; reg [31:0] rq;
        initial if (CPU_ROM != "") $readmemh(CPU_ROM, rom);
        always @(posedge clk) if (rom_htrans[1]) rq <= rom[rom_haddr[ROM_AW+1:2]];
        assign rom_hrdata = rq, rom_hready = 1'b1, m_req = 1'b0, m_we = 1'b0, m_addr = 21'd0, m_wdata = 32'd0;
        ae350_ddr #(.L2(L2)) mem (.sn_v(sn_v), .sn_w(sn_w), .sn_own(sn_own), .sn_a(sn_a), .clk(clk), .reset(mrst), .haddr(haddr), .htrans(htrans), .hwrite(hwrite), .hsize(hsize), .hwdata(hwdata), .hrdata(hrdata), .hready(hready), .sync_i(sy), .clean(clean),
            .m_req(b_req), .m_we(b_we), .m_addr(b_addr), .m_ack(b_ack), .m_wr_next(b_wr_next), .m_wdone(b_wdone), .m_wdata(b_wdata), .m_rd_valid(b_rd_valid), .m_rv2(b_rv2), .m_rdata(b_rdata));
    end else begin : first8
    assign b_req = 1'b0, b_we = 1'b0, b_addr = 28'd0, b_wdata = 128'd0;
    ae350_mem #(.ROM_AW(ROM_AW), .ROM_FILE(CPU_ROM)) mem (.clk(clk), .reset(mrst), .haddr(haddr), .htrans(htrans), .hwrite(hwrite), .hsize(hsize), .hwdata(hwdata), .hrdata(hrdata), .hready(hready),
        .rom_haddr(rom_haddr), .rom_htrans(rom_htrans), .rom_hrdata(rom_hrdata), .rom_hready(rom_hready), .sync(psel), .clean(clean),
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_ack(m_ack), .m_wr_next(m_wr_next), .m_wdata(m_wdata), .m_rd_valid(m_rd_valid), .m_rdata(m_rdata), .m_done(m_done));
    end endgenerate
    // APB_CE: all the peripherals' clocks run: one that stands still never answers, and the CPU reads ahead at addresses that no program asked for
    AE350_SOC soc (
        .CORE_CLK(core_clk), .DDR_CLK(clk), .AHB_CLK(clk), .APB_CLK(clk), .RTC_CLK(clk), .POR_N(porq), .HW_RSTN(hw_rstn), .CORE_CE(1'b1), .AXI_CE(1'b1), .DDR_CE(1'b1), .AHB_CE(1'b1),
        .APB_CE(8'hFF), .APB2AHB_CE(1'b1), .WAKEUP_IN(1'b0), .GP_INT(16'(gpi)), .DMA_REQ(8'd0), .ROM_HRDATA(rom_hrdata), .ROM_HREADY(rom_hready), .ROM_HRESP(1'b0),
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
// 0xF8000620 (it can be written when nothing is under way): bit 0: the card is chosen (CS low); 2:1: the clock: 0: clk / 256 (260 kHz at 66.7 MHz, for the card's start), 1: clk / 4 (16.7 MHz), 2: clk / 2 (33 MHz),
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
    reg [5:0] ct, n; reg [6:0] dv; reg ck; reg [31:0] sh; wire on = n != 6'd0; wire go = dw || (dr && ct[4]);
    wire [6:0] half = ct[2:1] == 2'd0 ? 7'd127 : ct[2:1] == 2'd1 ? 7'd1 : ct[2:1] == 2'd2 ? 7'd0 : 7'd3;      // (setting 0: clk / 256, a card's start allows 400 kHz: 260 kHz at 66.7 MHz)
    assign wt = on && (a || pw), q = !a ? {21'd0, sd_i[2:0], 1'b0, on, ct} : ct[3] ? {24'd0, sh[7:0]} : {sh[7:0], sh[15:8], sh[23:16], sh[31:24]};
    always @(posedge clk) begin
        if (cw) ct <= d[5:0];
        dv <= !on || dv == 7'd0 ? half : dv - 7'd1;
        if (go) begin sh <= dw ? {d[7:0], d[15:8], d[23:16], d[31:24]} : 32'hFFFFFFFF; n <= ct[3] ? 6'd8 : 6'd32; end
        else if (on && dv == 7'd0) begin ck <= !ck; if (ck) begin sh <= {sh[30:0], sd_i[0]}; n <= n - 6'd1; end end
        if (!rstn) begin ct <= 6'd0; n <= 6'd0; ck <= 1'b0; end
    end
    assign sd_o = ct[5] ? {!ct[0] && (so[2] || !se[2]), so[1] || !se[1], so[0] && se[0]} : {!ct[0], sh[31] || !on, ck};
endmodule
