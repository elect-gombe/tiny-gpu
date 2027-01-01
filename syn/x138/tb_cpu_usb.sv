`timescale 1ns/1ps
// ae350_cpu.sv with a stand-in for the chip's CPU that plays its APB: the GPU's words, the flash's pins, the waiting interrupts, the SD card's setting and the USB host's registers and memory, in any order.
// Each has to answer at its own addresses only (all but the USB host look at the low bits only). PASS or FAIL
module AE350_SOC (input wire CORE_CLK, DDR_CLK, AHB_CLK, APB_CLK, RTC_CLK, POR_N, HW_RSTN, CORE_CE, AXI_CE, DDR_CE, AHB_CE, input wire [7:0] APB_CE, input wire APB2AHB_CE, WAKEUP_IN, input wire [15:0] GP_INT, input wire [7:0] DMA_REQ,
    input wire [31:0] ROM_HRDATA, input wire ROM_HREADY, ROM_HRESP, output wire [31:0] ROM_HADDR, output wire [1:0] ROM_HTRANS, output wire [31:0] APB_PADDR, output wire APB_PENABLE, APB_PSEL, output wire [31:0] APB_PWDATA, output wire APB_PWRITE,
    input wire [31:0] APB_PRDATA, input wire APB_PREADY, APB_PSLVERR, input wire [31:0] EXTS_HRDATA, input wire EXTS_HREADYIN, EXTS_HRESP, input wire [31:0] EXTM_HADDR, input wire [2:0] EXTM_HBURST, input wire [3:0] EXTM_HPROT, input wire EXTM_HREADY, EXTM_HSEL,
    input wire [2:0] EXTM_HSIZE, input wire [1:0] EXTM_HTRANS, input wire [63:0] EXTM_HWDATA, input wire EXTM_HWRITE, input wire [63:0] DDR_HRDATA, input wire DDR_HREADY, DDR_HRESP, output wire [31:0] DDR_HADDR, output wire [2:0] DDR_HSIZE, output wire [1:0] DDR_HTRANS,
    output wire [63:0] DDR_HWDATA, output wire DDR_HWRITE, input wire [31:0] GPIO_IN, input wire SCAN_EN, SCAN_TEST, input wire [19:0] SCAN_IN, input wire INTEG_TCK, INTEG_TDI, INTEG_TMS, INTEG_TRST, PGEN_CHAIN_I, input wire [2:0] EMA, input wire [1:0] EMAW, input wire EMAS, RET1N, RET2N,
    input wire SPI2_HOLDN_IN, SPI2_WPN_IN, SPI2_CLK_IN, SPI2_CSN_IN, SPI2_MISO_IN, SPI2_MOSI_IN, output wire SPI2_CLK_OUT, SPI2_CLK_OE, SPI2_CSN_OUT, SPI2_CSN_OE, SPI2_MOSI_OUT, SPI2_MOSI_OE, input wire I2C_SCL_IN, I2C_SDA_IN, UART1_RXD, UART1_CTSN, UART1_DSRN, UART1_DCDN, UART1_RIN,
    input wire UART2_RXD, output wire UART2_TXD, input wire UART2_CTSN, UART2_DCDN, UART2_DSRN, UART2_RIN, DBG_TCK, TMS_IN, TRST_IN, TDI_IN, TEST_CLK, TEST_MODE, TEST_RSTN);
    assign APB_PADDR = tb.paddr, APB_PSEL = tb.psel, APB_PENABLE = tb.penable, APB_PWRITE = tb.pwrite, APB_PWDATA = tb.pwdata, ROM_HADDR = 0, ROM_HTRANS = 0, DDR_HADDR = 0, DDR_HSIZE = 3, DDR_HTRANS = 0, DDR_HWDATA = 0, DDR_HWRITE = 0, UART2_TXD = 1;
    assign {SPI2_CLK_OUT, SPI2_CLK_OE, SPI2_CSN_OUT, SPI2_CSN_OE, SPI2_MOSI_OUT, SPI2_MOSI_OE} = 6'b001000;
endmodule
module tb;
    reg tv = 0, clk = 0, ck2 = 0, c48 = 0, reset = 1; initial forever begin ck2 = 1; clk = !clk; #5 ck2 = 0; #5; end realtime t0, t1; reg gpo = 0; initial forever begin #1; if (dut.soc.GP_INT[2] !== gpo) begin gpo = dut.soc.GP_INT[2]; t1 = $realtime; end end always #10.417 c48 = !c48;
    reg psel = 0, penable = 0, pwrite = 0; reg [31:0] paddr = 0, pwdata = 0;
    wire we, re; wire [9:0] a; wire [31:0] d; reg [31:0] q; reg ready = 0; wire fsck, fmosi, fcs; wire [2:0] sdo; wire [3:0] uso; reg [1:0] usi = 0;
    ae350_cpu #(.RSTW(6), .BIG(1), .L2(0), .USB(1)) dut (.clk(clk), .clk2(ck2), .core_clk(1'b0), .reset(reset), .io_we(we), .io_re(re), .io_a(a), .io_d(d), .io_q(q), .io_ready(ready), .m_ack(1'b0), .m_wr_next(1'b0), .m_rd_valid(1'b0), .m_rdata(0), .m_done(1'b0),
        .b_ack(1'b0), .b_wr_next(1'b0), .b_wdone(1'b0), .b_rd_valid(1'b0), .b_rv2(1'b0), .b_rdata(0), .sn_v(1'b0), .sn_w(1'b0), .sn_own(1'b0), .sn_a(0), .rxd(1'b1), .fl_sck(fsck), .fl_mosi(fmosi), .fl_cs(fcs), .fl_miso(1'b0), .sd_o(sdo), .sd_i(3'b111),
        .clk48(c48), .us_o(uso), .us_i(usi), .pe(1'b0), .ev(2'b00));
    reg [31:0] io [0:255], um [0:511]; reg [2:0] pin = 0; reg [5:0] sdc = 0; integer iow = 0, ior = 0, xw = 0, xr = 0, bad = 0, n, k, w, c [0:4]; reg [31:0] r, v, ur;
    always @(posedge clk) begin ready <= $urandom_range(2) == 0; q <= 32'hDEADBEEF; if (we && ready) begin io[a[9:2]] <= d; iow <= iow + 1; end if (re && ready) begin q <= io[a[9:2]]; ior <= ior + 1; end end
    task acc(input wr, input [31:0] ad, input [31:0] dt); begin
        psel <= 1; penable <= 0; pwrite <= wr; paddr <= ad; pwdata <= dt; @(posedge clk); penable <= 1; n = 0; @(posedge clk);
        while (!dut.pready) begin n = n + 1; if (n > 2000) begin $display("no answer at %h", ad); $display("FAIL"); $finish; end @(posedge clk); end
        r = dut.prdata; psel <= 0; penable <= 0; if ($urandom_range(1) == 0) @(posedge clk); end endtask
    task chk(input [31:0] x, input [31:0] y, input [31:0] ad); if (x !== y) begin bad = bad + 1; if (bad < 8) $display("at %h: %h, not %h", ad, x, y); end endtask
    initial begin
        for (k = 0; k < 5; k = k + 1) c[k] = 0;
        repeat (4) @(posedge clk); reset <= 0; repeat (100) @(posedge clk);
        for (k = 0; k < 256; k = k + 1) begin v = $urandom; acc(1, 32'hF8000000 + 4 * k, v); io[k] = v; xw = xw + 1; end
        for (k = 0; k < 512; k = k + 1) begin v = $urandom; acc(1, 32'hF8030000 + 4 * k, v); um[k] = v; end
        acc(0, 32'hF8020000, 0); chk(r, 0, paddr);
        for (k = 0; k < 40000; k = k + 1) begin
            v = $urandom; w = $urandom_range(9); c[w / 2] = c[w / 2] + 1;
            case (w)
                0: begin acc(1, 32'hF8000000 + 4 * v[7:0], v); xw = xw + 1; end
                1: begin acc(0, 32'hF8000000 + 4 * v[7:0], 0); xr = xr + 1; chk(r, io[v[7:0]], paddr); end
                2: begin acc(1, 32'hF8000614, v); pin = v[2:0]; xw = xw + 1; end          // (goes to the lamps too)
                3: begin acc(1, 32'hF8000620, {27'd0, v[4:0]}); sdc = {1'b0, v[4:0]}; end
                4: begin acc(0, 32'hF8000620, 0); chk(r & 32'h7F, sdc, paddr); end
                5: begin acc(0, 32'hF800061C, 0); chk(r, 0, paddr); end
                // (the USB memory: any word, and often the ones whose low bits are the others')
                6, 7: begin n = v[31] ? v[8:0] : 9'h185 + v[1:0]; w = n; acc(1, 32'hF8030000 + 4 * w, v); um[w] = v; end
                8: begin w = v[31] ? v[8:0] : 9'h185 + v[1:0]; acc(0, 32'hF8030000 + 4 * w, 0); chk(r, um[w], paddr); end
                9: begin ur = {v[4:1], 1'b0} & 5'h1C; acc(1, 32'hF8020000, ur); acc(0, 32'hF8020000, 0); chk(r, ur, paddr); acc(0, 32'hF8020004, 0); chk(r[31:5], 0, paddr); end
            endcase
            #1; chk({fcs, fmosi, fsck}, pin, 32'hF8000614);
        end
        repeat (4) @(posedge clk); chk(iow, xw, 1); chk(ior, xr, 2);
        chk(dut.soc.GP_INT[2], 0, 3);          // (a transfer to nobody: three errors, an interrupt; the device's side: sim/i32 has none, usb_lite's own test does it)
        for (k = 0; k < 32; k = k + 1) acc(1, 32'hF8030000 + 4 * k, 0);
        acc(1, 32'hF8030000, 32'h00080000); acc(1, 32'hF8030004, 32'h00408008); acc(1, 32'hF8020000, 32'h9); repeat (60000) @(posedge clk); chk(dut.soc.GP_INT[2], 1, 4); acc(0, 32'hF8030004, 0); chk(r[15:12], 4'h2, paddr);
        acc(1, 32'hF8020004, 32'h8); repeat (9) @(posedge clk); chk(dut.soc.GP_INT[2], 0, 5);
        tv = 0; force dut.ui = tv; for (k = 0; k < 8; k = k + 1) begin          // the lines' four places in the cycle
            acc(1, 32'hF800061C, 32'h80000000 | {k[1:0], 2'd3 ^ k[1:0], k[1:0], 8'd0}); acc(0, 32'hF800061C, 0); chk(r, {18'd0, k[1:0], 2'd3 ^ k[1:0], k[1:0], 8'd0}, 6); repeat (3) @(posedge clk);
            @(posedge clk); t0 = $realtime; tv = !tv; repeat (3) @(posedge clk); chk($rtoi(t1 - t0 + 0.5) / 5, k[1:0], 7); chk(dut.soc.GP_INT[2], tv, 8);
        end
        release dut.ui; acc(1, 32'hF800061C, 3); acc(0, 32'hF800061C, 0); chk(r[13:8], 6'b110011, 9);
        $display("GPU %0d, flash and SD %0d, SD and interrupts %0d, USB memory %0d, USB registers and memory %0d accesses, %0d wrong", c[0], c[1], c[2], c[3], c[4], bad); $display("%s", bad == 0 ? "PASS" : "FAIL"); $finish;
    end
endmodule
