// A stand-in for AE350_SOC in simulation: no RISC-V, only the bus accesses syn/host/ae350/hello.c makes, in its order (the chip's primitive has no model)
`timescale 1ns/1ns
module AE350_SOC (
    input wire CORE_CLK,
    input wire DDR_CLK,
    input wire AHB_CLK,
    input wire APB_CLK,
    input wire RTC_CLK,
    input wire POR_N,
    input wire HW_RSTN,
    input wire CORE_CE,
    input wire AXI_CE,
    input wire DDR_CE,
    input wire AHB_CE,
    input wire [7:0] APB_CE,
    input wire APB2AHB_CE,
    input wire WAKEUP_IN,
    input wire [15:0] GP_INT,
    input wire [ 7:0] DMA_REQ,
    input wire [31:0] ROM_HRDATA,
    input wire ROM_HREADY,
    input wire ROM_HRESP,
    output reg [31:0] ROM_HADDR,
    output reg [1:0] ROM_HTRANS,
    output reg [31:0] APB_PADDR,
    output reg APB_PENABLE,
    output reg APB_PSEL,
    output reg [31:0] APB_PWDATA,
    output reg APB_PWRITE,
    input wire [31:0] APB_PRDATA,
    input wire APB_PREADY,
    input wire APB_PSLVERR,
    input wire [31:0] EXTS_HRDATA,
    input wire EXTS_HREADYIN,
    input wire EXTS_HRESP,
    input wire [31:0] EXTM_HADDR,
    input wire [2:0] EXTM_HBURST,
    input wire [3:0] EXTM_HPROT,
    input wire EXTM_HREADY,
    input wire EXTM_HSEL,
    input wire [2:0] EXTM_HSIZE,
    input wire [1:0] EXTM_HTRANS,
    input wire [63:0] EXTM_HWDATA,
    input wire EXTM_HWRITE,
    input wire [63:0] DDR_HRDATA,
    input wire DDR_HREADY,
    input wire DDR_HRESP,
    output reg [31:0] DDR_HADDR,
    output reg [2:0] DDR_HSIZE,
    output reg [1:0] DDR_HTRANS,
    output reg [63:0] DDR_HWDATA,
    output reg DDR_HWRITE,
    input wire [31:0] GPIO_IN,
    input wire SCAN_EN,
    input wire SCAN_TEST,
    input wire [19:0] SCAN_IN,
    input wire INTEG_TCK,
    input wire INTEG_TDI,
    input wire INTEG_TMS,
    input wire INTEG_TRST,
    input wire PGEN_CHAIN_I,
    input wire [2:0] EMA,
    input wire [1:0] EMAW,
    input wire EMAS,
    input wire RET1N,
    input wire RET2N,
    input wire SPI2_HOLDN_IN,
    input wire SPI2_WPN_IN,
    input wire SPI2_CLK_IN,
    input wire SPI2_CSN_IN,
    input wire SPI2_MISO_IN,
    input wire SPI2_MOSI_IN,
    input wire I2C_SCL_IN,
    input wire I2C_SDA_IN,
    input wire UART1_RXD,
    input wire UART1_CTSN,
    input wire UART1_DSRN,
    input wire UART1_DCDN,
    input wire UART1_RIN,
    input wire UART2_RXD,
    output wire UART2_TXD,
    output wire SPI2_CLK_OUT,
    output wire SPI2_CLK_OE,
    output wire SPI2_CSN_OUT,
    output wire SPI2_CSN_OE,
    output wire SPI2_MOSI_OUT,
    output wire SPI2_MOSI_OE,
    input wire UART2_CTSN,
    input wire UART2_DCDN,
    input wire UART2_DSRN,
    input wire UART2_RIN,
    input wire DBG_TCK,
    input wire TMS_IN,
    input wire TRST_IN,
    input wire TDI_IN,
    input wire TEST_CLK,
    input wire TEST_MODE,
    input wire TEST_RSTN
);
    assign SPI2_CLK_OUT = 1'b0, SPI2_CLK_OE = 1'b0, SPI2_CSN_OUT = 1'b1, SPI2_CSN_OE = 1'b0, SPI2_MOSI_OUT = 1'b1, SPI2_MOSI_OE = 1'b0;      // (no SPI2)
    assign UART2_TXD = APB_CE[2] ? UART2_RXD : 1'b0;      // (no UART: what comes in goes out)
    initial begin ROM_HTRANS = 0; ROM_HADDR = 0; APB_PSEL = 0; APB_PENABLE = 0; APB_PWRITE = 0; APB_PADDR = 0; APB_PWDATA = 0; DDR_HTRANS = 0; DDR_HWRITE = 0; DDR_HADDR = 0; DDR_HSIZE = 2; DDR_HWDATA = 0; end
    task ddr(input w, input [31:0] a, input [31:0] d, output [31:0] q);
        begin
            @(negedge AHB_CLK) DDR_HADDR = a; DDR_HTRANS = 2'b10; DDR_HWRITE = w; DDR_HSIZE = 3'd2;
            #4; while (!DDR_HREADY) begin @(negedge AHB_CLK); #4; end
            @(negedge AHB_CLK) DDR_HTRANS = 0; DDR_HWDATA = {d, d};
            #4; while (!DDR_HREADY) begin @(negedge AHB_CLK); #4; end
            q = a[2] ? DDR_HRDATA[63:32] : DDR_HRDATA[31:0];
        end
    endtask
    task apb(input w, input [31:0] word, input [31:0] d, output [31:0] q);
        begin
            @(negedge APB_CLK) APB_PSEL = 1; APB_PENABLE = 0; APB_PWRITE = w; APB_PADDR = 32'hF8000000 + word * 4; APB_PWDATA = d;
            @(negedge APB_CLK) APB_PENABLE = 1;
            #4; while (!APB_PREADY) begin @(negedge APB_CLK); #4; end
            q = APB_PRDATA; @(negedge APB_CLK) APB_PSEL = 0; APB_PENABLE = 0;
        end
    endtask
    reg [31:0] q; integer i, b, bad; reg [9:0] f; reg [8*9-1:0] msg;
    initial begin
        bad = 0;
        wait (HW_RSTN === 1'b1); repeat (10) @(negedge AHB_CLK);
        ROM_HADDR = 32'h80000000; ROM_HTRANS = 2'b10; @(negedge AHB_CLK) ROM_HTRANS = 0;
        if (ROM_HRDATA !== 32'h7ca1f073) begin bad = bad + 1; $display("MARK wrong first instruction %h", ROM_HRDATA); end
        for (i = 0; i < 16; i = i + 1) ddr(1, 32'h7E0000 + i * 4, 32'h1234 * i + 7, q);
        for (i = 0; i < 16; i = i + 1) begin ddr(0, 32'h7E0000 + i * 4, 0, q); if (q !== 32'h1234 * i + 7) bad = bad + 1; end
        apb(1, 133, bad ? 63 : 1, q);
        apb(1, 128, 32'h100000 / 4, q);
        for (i = 0; i < 8; i = i + 1) apb(1, 64 + i, 32'hC0DE0000 + i, q);
        apb(0, 0, 0, q);
        for (i = 0; i < 8; i = i + 1) begin ddr(0, 32'h100000 + i * 4, 0, q); if (q !== 32'hC0DE0000 + i) begin bad = bad + 1; $display("MARK burst word %0d is %h", i, q); end end
        apb(1, 133, bad ? 63 : 2, q);
        msg = bad ? "AE350 NG\n" : "AE350 OK\n";
        for (i = 8; i >= 0; i = i - 1) begin
            f = {1'b1, msg[8*i +: 8], 1'b0};
            for (b = 0; b < 10; b = b + 1) begin apb(1, 132, f[b], q); repeat (54 - 3) @(negedge APB_CLK); end
        end
        repeat (100) @(negedge APB_CLK);
        apb(1, 133, 3, q);
    end
endmodule
