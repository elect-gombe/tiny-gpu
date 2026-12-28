"""Makes the testbench for a netlist from Gowin's place and route (prj.vo): syn/host/tb_host.v with the whole board top
in place of band_host_system, and without the lines' internal signals (they read 0). Usage: net_tb.py PRJ.VO OUTDIR [GOWIN_PRIM_SIM.V [-video]]
Writes OUTDIR/tb_net.v, net.v (the netlist) and prims.v (Gowin's models of the cells used, if given)."""
import re, sys
vo, out = sys.argv[1], sys.argv[2]
tb = re.sub(r'(?m)^`timescale.*$', '', open('syn/host/tb_host.v').read())      # (its 1 ns steps would round the PLL's 2.5 ns)
i = tb.index('    band_host_system sys ('); j = tb.index(';', i) + 1
tb = tb[:i] + '''    // the board top at its own clocks: rPLL below gives clk_gpu 10 ns, like clk
    reg clk27 = 0; always #11.6667 clk27 = ~clk27;
    wire led_n, lock_n, sd_clk_pin;
    assign fb_d = 16'd0; assign led_done = !led_n; assign led_x = 1'b0; assign dq_oe = 1'b0; assign dq_o = 32'd0;
    // (the pin's output buffer and clock tree: about 3 of 10 ns; the netlist itself has no delays)
    assign #3 sd_clk = sd_clk_pin;
    fpga_band_host top (.clk(clk27), .btn_reset(rst), .led_done_n(led_n), .led_lock_n(lock_n),
''' + ('''        .flash_clk(f_sck), .flash_cs_n(f_cs_n), .flash_mosi(f_mosi), .flash_miso(f_miso), .uart_tx(uart_tx), .uart_rx(u_rx), .led_mcu_n(), .led_hi_n(), .sd_clk(), .sd_mosi(), .sd_cs_n(), .sd_miso(1'b1), .btn_s2(1'b0),
''' if 'flash_clk' in open(vo).read() else '''        // (a netlist from before the flash)
''') + '''        .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n), .spi_miso(miso),
        .tmds_clk_p(), .tmds_clk_n(), .tmds_d_p(), .tmds_d_n(),
        .O_sdram_clk(sd_clk_pin), .O_sdram_cke(sd_cke), .O_sdram_cs_n(sd_cs_n), .O_sdram_ras_n(sd_ras_n), .O_sdram_cas_n(sd_cas_n),
        .O_sdram_wen_n(sd_we_n), .O_sdram_addr(sd_addr), .O_sdram_ba(sd_ba), .O_sdram_dqm(sd_dqm), .IO_sdram_dq(dq));''' + tb[j:]
tb = re.sub(r'sys\.\\\S+\s(?:\s*\[\w+\])?', "1'b0 ", tb)
tb = re.sub(r'\bsys\.\w+(?:\[\w+\])?', "1'b0", tb)
tb += '''
// The PLL as ideal clocks (time scaled: clk_gpu 63 MHz is 10 ns here): CLKOUT 5 ns, CLKOUTD 10 ns, CLKOUTP 5 ns and 112.5 degrees later
module rPLL (output reg CLKOUT, output reg LOCK, output CLKOUTP, output reg CLKOUTD, output CLKOUTD3, input RESET, input RESET_P,
    input CLKIN, input CLKFB, input [5:0] FBDSEL, input [5:0] IDSEL, input [5:0] ODSEL, input [3:0] PSDA, input [3:0] DUTYDA, input [3:0] FDLY);
    parameter FCLKIN = "27", DYN_IDIV_SEL = "false", IDIV_SEL = 0, DYN_FBDIV_SEL = "false", FBDIV_SEL = 0, DYN_ODIV_SEL = "false",
        ODIV_SEL = 8, PSDA_SEL = "0000", DYN_DA_EN = "false", DUTYDA_SEL = "1000", CLKOUT_FT_DIR = 1'b1, CLKOUTP_FT_DIR = 1'b1,
        CLKOUT_DLY_STEP = 0, CLKOUTP_DLY_STEP = 0, CLKFB_SEL = "internal", CLKOUT_BYPASS = "false", CLKOUTP_BYPASS = "false",
        CLKOUTD_BYPASS = "false", DYN_SDIV_SEL = 2, CLKOUTD_SRC = "CLKOUT", CLKOUTD3_SRC = "CLKOUT", DEVICE = "GW2AR-18C";
    initial begin CLKOUT = 0; CLKOUTD = 0; LOCK = 0; #52 LOCK = 1; end
    always #2.5 begin CLKOUT = ~CLKOUT; if (CLKOUT) CLKOUTD = ~CLKOUTD; end
    assign #1.5625 CLKOUTP = CLKOUT;
    assign CLKOUTD3 = 1'b0;
endmodule
'''
assert not re.search(r'\bsys\b[.(]', tb)
open(out + '/tb_net.v', 'w').write('`timescale 1ns/1ps\n' + tb)
net = open(vo).read()
open(out + '/net.v', 'w').write(net)
if len(sys.argv) > 3:
    lib = open(sys.argv[3]).read()
    mods = {m[1]: m[0] for m in re.finditer(r'(?ms)^(?:module|primitive)\s+(\w+).*?^end(?:module|primitive)\b', lib)}
    need, todo = [], sorted((set(re.findall(r'(?m)^\s*([A-Za-z]\w*)\s+(?:#|\\|\w)', net))) - {'rPLL'})
    while todo:
        m = todo.pop()
        if m in need or m not in mods: continue
        need.append(m)
        todo += [w for w in re.findall(r'(?m)^\s*(\w+)\s+\w+\s*\(', mods[m]) if w in mods]
    if '-video' not in sys.argv:        # the pixel clock stands still: no video, no reads for the display, a faster run
        mods['CLKDIV'] = '''module CLKDIV #(parameter DIV_MODE = "5", parameter GSREN = "false") (input HCLKIN, input RESETN, input CALIB, output CLKOUT);
    assign CLKOUT = 1'b0;
endmodule'''
        mods['OSER10'] = re.sub(r'(?s)//synthesis translate_off.*//synthesis translate_on', "assign Q = 1'b0;", mods['OSER10'])
    open(out + '/prims.v', 'w').write('`timescale 1ns/1ps\n' + '\n'.join(mods[m] for m in need) + '\n')
    print('NET cells:', ' '.join(sorted(need)))
else:                           # the sources: plain stand-ins for the three video cells
    open(out + '/prims.v', 'w').write('''`timescale 1ns/1ps
module CLKDIV #(parameter DIV_MODE = "5", parameter GSREN = "false") (input HCLKIN, input RESETN, input CALIB, output reg CLKOUT);
    reg [3:0] n;                // edges of HCLKIN: 5 up, 5 down
    initial begin n = 0; CLKOUT = 0; end
    always @(posedge HCLKIN or negedge HCLKIN) if (RESETN) begin n = (n == 9) ? 0 : n + 1; CLKOUT = (n < 5); end
endmodule
module OSER10 #(parameter GSREN = "false", parameter LSREN = "true") (output Q, input D0, input D1, input D2, input D3, input D4,
    input D5, input D6, input D7, input D8, input D9, input PCLK, input FCLK, input RESET);
    assign Q = 1'b0;
endmodule
module TLVDS_OBUF (input I, output O, output OB);
    assign O = I; assign OB = ~I;
endmodule
''')
