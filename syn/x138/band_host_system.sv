`default_nettype none
// The band-rendering build driven by an external host over SPI (spi_host.sv): gpu (BAND = 1,
// texture cache), the SDRAM controller shared by scan-out, the GPU and the host port, a
// the program in SDRAM (pbase, read by instruction cache refills of 8 words) and the compute data
// memory in SDRAM (dmem_sd.sv). The host writes the raster registers, polls the status byte instead
// of the old op 1 / op 2 waits, writes textures / programs and reads frames straight in SDRAM (8-word bursts).
module band_host_system #(
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter T = 8,               // lanes of a warp
    parameter CORES = 1, parameter CORE = 0,     // which part of the frame this one draws
    parameter CWARPS = 8, parameter IW = 32, RB = 5, I32 = 0,       // instruction bits, register number bits, 32-bit integers (IW = 64)
    parameter SLW = 9, parameter DUAL = 0, parameter LEAN = 0, parameter CRW = 0, parameter WQ = 8, parameter BLD = 0,
    parameter SREC = 0,             // 2, 3: shorter triangle records (band_ctl.sv, raster_x.sv, dmem_mb.sv; docs/gpu-guide.md)
    parameter DMA = 0,              // (CPU_BIG) 1: the shared DMA and the SD card's 4-bit unit (ae350_cpu.sv), 0: none
    parameter RH = 0,               // half the read rate: 1: the data cache, 2: the shared memory, 4: the vertex memory; 8: no unused rows in the vertex memory; 16: 8 banks of the shared and of the vertex memory, not 4
    parameter AW = I32 ? MA + 2 : 18,   // data address bits (dmem_mb)
    parameter IX = 9,              // log2 of the data cache's lines (128 bytes each)
    parameter BK = 1,             // banks of the data cache (dmem_mb.sv)
    parameter NB = 0,              // misses of the data cache under way while others go on (0: everything waits for the line; dcache_dp.sv)
    parameter NV = 2,              // NB: its changed lines that wait to be written back
    parameter P2L = 0,             // NB, BK = 1: the core has LD2, two words a load (core_pipe_wide.sv)
    parameter AHD = 2,             // the data cache looks at the next op (core_pipe_wide.sv)
    parameter P4 = 0,              // with P2L, P2S (one bank, CRW = 2): LD4, ST4: four words (docs/pair-memory-ops.md)
    parameter QMG = 0,             // (TILE, T = 16) two quads of one triangle that leave each other room go to the lanes as one (raster_x.sv). CTRL bit 6 of a pass stops it
    parameter FM3 = 0, parameter P4H = 0, parameter WKP = 0,             // FMUL with a third register (core_pipe_wide.sv)
    parameter BRV = 0,             // a branch on a register's sign in all lanes (core_pipe_wide.sv)
    parameter P2S = 0,             // the same: ST2
    parameter PXG = 1, parameter CVG = 1,      // lanes that share a pixel unit (1, 2, 4), a converter to integers (1, 2)
    parameter FALL = 0,            // F registers keep all 32 bits
    parameter NS = 2,              // NB: memory ops of the core that wait for their lines beside the others (core_pipe_wide.sv)
    parameter WARPS_PER_CORE = 4,
    parameter FP_LANES = 2,
    parameter FP32 = 1,
    parameter HAS_DIV = 0,
    parameter RCP = 1,
    parameter RF_BRAM_RS = 1,
    parameter RF_BRAM_RT = 1,
    parameter LOGIC = 1,
    parameter DCH = T, parameter BLK = 0,       // (BLK: gpu.sv)
    parameter BANKED = 1,
    parameter BHB = 3,
    parameter PP = 1,
    parameter TCTS = 3,
    parameter TCWAYS = 1,
    parameter TILE = 0,             // 1: tiles of 64 x 64 pixels, 512 words of the memory a line; with FB_W = 640, FB_H = 480
    parameter FB_W = 320,
    parameter FB_H = 240,
    parameter SD_INIT = 13000,
    parameter SUBMIT = 1,           // 0: triangles only from the setup kernel (run_setup.py), no REG submit
    parameter ATTR = 1,             // 0: the shaders compute z / u / v from triangle constants (LDC)
    parameter FP_IREG = 1,
    parameter FP_FPIPE = 2,
    parameter SB = 0,
    parameter HALF = 0,             // 1: the SDRAM runs at half of clk (sdram_ctrl.sv)
    parameter VM = 1,               // dmem_sd's vertex memory in the texture cache's data memory
    parameter SBX = 0,
    parameter FP16 = 1,
    parameter FPRF = 0,
    parameter WRD = 1,              // dmem answers both words of an even address (LDR.F in one access)
    parameter HASCMP = 1,
    parameter PAIRS = 0,                     // 1: triangle records of two triangles (band_ctl)
    parameter FMA = 0,              // with ATTR = 0: FMA with a triangle constant
    parameter PAIRED = 0,           // 1: two of these draw one frame (two_core.sv): both take every command, both make all the vertices and records (the same words into the same places), each draws its tiles
    parameter SLAVE = 0,            // (PAIRED) the second one: no scan-out, no CPU of its own; the commands of the first one's CPU come in on pc_*
    parameter MCU = 0,              // 1: a RISC-V (mcu/rv_pipe.sv) gives the commands; it runs from the SDRAM at byte 0x7F0000 once the host has written its program there and set CTRL 0 bit 2
    parameter CPU_ROM = "",             // (MCU = 2) the chip's RISC-V: its program, and 2^CPU_RSTW cycles before it starts
    parameter USB = 0,                  // (CPU_BIG) 1: a USB host (usb_lite.sv, in ae350_cpu.sv), 0: none
    parameter CPU_L2 = 0,               // (CPU_BIG) its second-level cache: 2 ways of 2^CPU_L2 lines of 32 bytes (0: none)
    parameter CPU_BIG = 0,              // (MCU = 2) 1: it has the whole DDR3, by the port b_
    parameter CPU_RSTW = 23
) (
    input wire clk2,                // twice clk, rising edges together: the register files
    input wire clk,
    input wire btn_reset,
    output wire led_done,
    output wire led_x,
    // (MCU) a serial line, bit by bit by the program; the lamps
    output reg uart_tx, input wire uart_rx, output reg [5:0] mcu_led, output reg aa_on,    // aa_on: smooth edges (aa_scan.sv): the LEDs' word with bit 31 set: bit 30 (the LEDs stay)
    input wire core_clk,                // (MCU = 2)
    // (PAIRED) the CPU's commands of the first one; what each says to the other: {a register is written, h_done, hm_busy, reg_pend, reg_ready, busy, scan_busy}
    output wire pc_we_o, output wire [7:0] pc_a_o, output wire [31:0] pc_d_o, input wire pc_we, input wire [7:0] pc_a, input wire [31:0] pc_d,
    output wire [6:0] st_o, input wire [6:0] st_i, output wire [1:0] lc_o, input wire [1:0] lc_i,       // (lc: launches finished)
    output wire [7:0] x_wskip,          // port 7's half words that are not to be written, with x_wdata
    // host SPI (mode 0, SCLK <= clk / 8)
    input wire spi_sclk, input wire spi_mosi, input wire spi_cs_n, output wire spi_miso,
    // video side
    input wire pclk,
    input wire preset,
    input wire [9:0] fb_x,
    input wire [9:0] fb_y,
    input wire row_start,
    input wire frame_start,
    output wire [15:0] fb_d,
    // DDR3 ports: 0 scan-out, 1, 2 textures, 3 records, 4 write-out, 5 y table, 6 host, 7 data cache, 8 instructions, 9 list DMA (in), 10 record DMA (out), 11 write-out of the odd lines, 12, 13 the DMAs' second ports
    output wire [13:0] x_req, output wire [13:0] x_we, output wire [14*MA-1:0] x_addr, output wire [14*6-1:0] x_nb, output wire [14*128-1:0] x_wdata,
    input wire [13:0] x_ack, input wire [13:0] x_wr_next, input wire [13:0] x_rd_valid, input wire [13:0] x_done, input wire [14*128-1:0] x_rdata,
    output wire b_req, output wire b_we, output wire [27:0] b_addr, output wire [127:0] b_wdata, input wire b_ack, input wire b_wr_next, input wire b_wdone, input wire b_rd_valid, input wire b_rv2, input wire [127:0] b_rdata, input wire sn_v, input wire sn_w, input wire sn_own, input wire [24:0] sn_a,    // (CPU_BIG) the CPU's
    output wire fl_sck, output wire fl_mosi, output wire fl_cs, input wire fl_miso                 // (MCU = 2) the board's flash (ae350_cpu.sv); fl_cs: 1 while it is chosen
    , input wire clk48, output wire [3:0] us_o, input wire [1:0] us_i                              // (USB) 48 MHz, the pins: ae350_cpu.sv
    , output wire t_req, output wire t_we, output wire [27:0] t_addr, output wire [5:0] t_nb, output wire [127:0] t_wdata, output wire [7:0] t_wskip, input wire t_ack, input wire t_wr_next, input wire t_wdone, input wire t_rd_valid, input wire [127:0] t_rdata    // (DMA) the shared DMA's (ae350_cpu.sv)
    , input wire ck, input wire crst, output wire [8:0] sh_o, input wire [4:0] sh_i
    , output wire [2:0] sd_o, input wire [2:0] sd_i                                                 // (MCU = 2) the SD card's slot (ae350_cpu.sv)
);
    // host port
    wire reg_we, reg_ready, reg_pend; wire [4:0] reg_addr; wire [31:0] reg_wdata;
    wire scan_busy, busy;
    wire [MA-9:0] pbase;
    wire wb_we; wire [2:0] wb_a, rb_a; wire [31:0] wb_d; wire [31:0] rb_q;
    wire hm_go, hm_we; wire [MA-1:0] hm_addr;
    wire ctl_reset, ctl_start, dcr_we, g_done; wire [9:0] dcr_d; wire [MA-1:0] dbase, dbase1, dbase2, dbase3;
    reg hm_busy;
    wire mcu_run, cpu_we; wire [7:0] cpu_a; wire [31:0] cpu_d;
    wire cp_req, cp_we, cp_ack, cp_wn, cp_rv, cp_done; wire [MA-1:0] cp_addr; wire [31:0] cp_wd;      // the CPU's cache lines
    wire [2:0] mb_a; wire mb_s;                  // the CPU looks at a word of the host buffer
    wire [MA-1:0] flip, shown; wire field;         // the frame that goes to the screen
    wire [12:0] n_ent;
    wire l_req, l_ack, l_we, l_end, l_busy; wire [MA-4:0] l_addr; wire [31:0] m_rdata;                 // (instructions and the launch list)
    // the cache is dropped when a kernel starts and written back when it is done: the host sees
    // done (status bit 5) only after that
    wire l_keep, l_first;
    reg pf_req, pf_busy;
    reg pf_l;                           // the read is the launch list's
    reg start_d, done_d; wire dm_busy, dm_idle;
    reg ps_go; always @(posedge clk) ps_go <= !btn_reset && reg_we && reg_addr == 5'd1 && reg_wdata[3];      // a pass begins: its pixels' programs may read what an earlier pass drew, so the data cache drops its lines (all is written back by then)
    always @(posedge clk) begin start_d <= ctl_start; done_d <= g_done; end
    wire h_done = done_d && !dm_busy;
    // the status: both have to be done (the other's is a cycle old: the CPU waits four after a command)
    // two cores: each has its own copies of the reset, one for the data memory, one for all else (one register for both cores and the ports was the slowest path: 1,900 readers
    // all over the chip). They come a cycle later than the ports', in both cores at once; no core asks for anything in reset
    wire rst_h, rst_m, rst_g;
    generate if (PAIRED != 0) begin : rsc
        reg h /* synthesis syn_preserve=1 */; reg m /* synthesis syn_preserve=1 */; always @(posedge clk) begin h <= btn_reset; m <= btn_reset; end
        assign rst_h = h; assign rst_m = m;
    end else begin : rsw assign rst_h = btn_reset; assign rst_m = rst_g; end endgenerate
    // CTRL 0 bit 3, the way back from a program without an end: the GPU, its data memory and the launch list are in reset for 4,096 cycles. In that time the memory's ports finish
    // what they had been asked for (they need nobody for it; words that were on the way to the memory are lost). The screen, the CPU and its memory go on
    wire hard; reg [12:0] hc; reg rg /* synthesis syn_preserve=1 */; always @(posedge clk) begin hc <= rst_h ? 13'd0 : hard ? 13'h1000 : hc + 13'(hc[12]); rg <= btn_reset || hc[12]; end
    assign rst_g = PAIRED != 0 ? rst_h : rg;
    wire [6:0] st_a, st_b; reg [6:0] st_q; assign st_o = st_a; always @(posedge clk) st_q <= rst_h ? 7'b0100100 : st_i;
    wire [3:0] grp, ic_id, pt_i, sw_p; wire pt_we, sw_req, sw_rdy, sw_done; wire [1:0] pt_f; wire [31:0] pt_d;      // groups of passes
    wire l_pd; wire [11:0] l_n;                  // the launch list: its last one was a pass; how many are done
    assign st_a = {reg_we, (h_done || l_pd) && !l_busy, hm_busy, reg_pend, reg_ready, busy, scan_busy};
    assign st_b = PAIRED ? {st_a[6] || st_q[6], st_a[5] && st_q[5], st_a[4] || st_q[4], st_a[3] || st_q[3], st_a[2] && st_q[2], st_a[1] || st_q[1], st_a[0] || st_q[0]} : st_a;
    wire [1:0] nx_md; wire k_rec4, nx_h;
    wire nx_new, nx_rec, nx_take, l_go, l_ok, l_ybusy; wire [12:0] nx_ent; wire [MA-1:0] nx_b1;
    reg [1:0] lc_q; always @(posedge clk) lc_q <= rst_h ? 2'd0 : lc_i; wire l_split;
    spi_host_x #(.MA(MA), .MCU(MCU), .PAIRED(PAIRED)) host (.grp(grp), .ic_id(ic_id), .pt_we(pt_we), .pt_f(pt_f), .pt_i(pt_i), .pt_d(pt_d), .sw_req(sw_req), .sw_rdy(sw_rdy), .sw_p(sw_p), .sw_done(sw_done), .r_busy(busy), .l_pd(l_pd), .l_n(l_n), .l_cnt(lc_o), .l_cnt_i(lc_q), .l_split(l_split), .mcu_run(mcu_run), .x_we(cpu_we), .x_a(cpu_a), .x_d(cpu_d), .clk(clk), .reset(rst_g), .sclk(spi_sclk), .mosi(spi_mosi), .cs_n(spi_cs_n), .miso(spi_miso),
        .status({2'b00, st_b[5:0]}),
        .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata), .reg_ready(reg_ready), .reg_pend(reg_pend),
        .wb_we(wb_we), .wb_a(wb_a), .wb_d(wb_d), .rb_a(rb_a), .rb_q(rb_q),
        .m_go(hm_go), .m_we(hm_we), .m_addr(hm_addr), .hard(hard), .ctl_reset(ctl_reset), .ctl_start(ctl_start), .dcr_we(dcr_we), .dcr_d(dcr_d), .n_ent(n_ent), .dbase(dbase), .dbase1(dbase1), .dbase2(dbase2), .dbase3(dbase3), .pbase(pbase),
        .l_req(l_req), .l_addr(l_addr), .l_ack(l_ack), .l_we(l_we), .l_d(m_rdata), .l_end(l_end), .k_done(done_d && l_ok), .l_busy(l_busy), .l_keep(l_keep), .l_first(l_first),
        .nx_new(nx_new), .nx_rec(nx_rec), .nx_md(nx_md), .nx_h(nx_h), .nx_ent(nx_ent), .nx_b1(nx_b1), .nx_take(nx_take), .l_go(l_go), .l_ok(l_ok), .l_ybusy(l_ybusy), .l_idle(dm_idle), .pf_idle(!(pf_busy && !pf_l)));
    wire g_reset = rst_g || ctl_reset;
    wire [31:0] s_rdata [5:0];                      // the narrow ports' read data (2: the host buffer and the CPU)
    // the CPU. Stores above bit 31: spi_host_x.sv's commands, word addresses; a load: the status word (bit 31: the screen's frames, bit 7: uart_rx, bit 6: the frame at 0x1A0000 is on the
    // screen; bit 24: the GPU starts anew (CTRL 0 bit 3), 25: it can, 26: ae350_cpu.sv has the SD card's port; bits 23:20: 1: lists may have passes and groups of them, spi_host_x.sv; bits 19:8: the list's finished items), from word 136 on the host buffer's. Stores to 132, 133, 134: uart_tx, the lamps, the frame to show from the next blanking on (its word address / 65536; five bits of it, with bit 31 set all: MA > 21)
    assign pc_we_o = cpu_we, pc_a_o = cpu_a, pc_d_o = cpu_d;
    generate if (MCU != 0 && !SLAVE) begin : mc
        wire [20:0] cp_a21; assign cp_addr = MA'(cp_a21); wire io_we, io_re; wire [9:0] io_a; reg [3:0] x_b; reg [1:0] rx_s; reg [MA-17:0] fl;
        wire io_ready = x_b == 4'd0 && !st_b[6] && !st_b[3] && !st_b[4];
`ifdef TG_NOPX
        localparam PXM = 1'b0;
`else
        localparam PXM = 1'b1;
`endif
        wire [31:0] io_q = io_a[9] ? rb_q : {field, PXM, 1'b1, 1'(CPU_BIG != 0 && CPU_L2 != 0), 2'd3, 1'b1, hc[12], 4'd1, l_n, rx_s[1], |shown[MA-1:16], st_b[5:0]};
        // pe: triangles that a register started, no list, are drawn and in the memory (once for all that were started until then). Bit 27 of the status: this is here; bit 29: FSAT and the pixel fields of FMAI, FMULI, FCVT, FCVTU, bit 30: SETF, LERP8, PK565, UP565 (core_pipe_wide.sv); bit 28: the CPU has its second level
        reg pw; wire pq = !busy && !hm_busy && !reg_pend && !cpu_we && x_b == 4'd0; wire pe = pw && pq; always @(posedge clk) pw <= !rst_h && !l_busy && (busy || (pw && !pq));
        reg utx; wire txd2;                         // the line by the program's bits, and by the chip's own UART2
        if (MCU == 2) begin : chip                  // the chip's own RISC-V: it runs by itself, not waiting for the host
            ae350_cpu #(.FM3(FM3), .BRV(BRV), .QMG(QMG), .P2L(P2L), .P2S(P2S), .P4(P4), .FALL(FALL), .CPU_ROM(CPU_ROM), .RSTW(CPU_RSTW), .BIG(CPU_BIG), .L2(CPU_BIG ? CPU_L2 : 0), .USB(USB), .DMA(CPU_BIG ? DMA : 0)) cpu (.t_req(t_req), .t_we(t_we), .t_addr(t_addr), .t_nb(t_nb), .t_wdata(t_wdata), .t_wskip(t_wskip), .t_ack(t_ack), .t_wr_next(t_wr_next), .t_wdone(t_wdone), .t_rd_valid(t_rd_valid), .t_rdata(t_rdata), .ck(ck), .crst(crst), .sh_o(sh_o), .sh_i(sh_i), .clk48(clk48), .us_o(us_o), .us_i(us_i), .sn_v(sn_v), .sn_w(sn_w), .sn_own(sn_own), .sn_a(sn_a), .pe(pe), .clk(clk), .clk2(clk2), .core_clk(core_clk), .reset(rst_h), .io_we(io_we), .io_re(io_re), .io_a(io_a), .io_d(cpu_d), .io_q(io_q), .io_ready(io_ready),
                .m_req(cp_req), .m_we(cp_we), .m_addr(cp_a21), .m_ack(cp_ack), .m_wr_next(cp_wn), .m_wdata(cp_wd), .m_rd_valid(cp_rv), .m_rdata(s_rdata[2]), .m_done(cp_done),
                .b_req(b_req), .b_we(b_we), .b_addr(b_addr), .b_wdata(b_wdata), .b_ack(b_ack), .b_wr_next(b_wr_next), .b_wdone(b_wdone), .b_rd_valid(b_rd_valid), .b_rv2(b_rv2), .b_rdata(b_rdata),
                .rxd(uart_rx), .txd(txd2), .fl_sck(fl_sck), .fl_mosi(fl_mosi), .fl_cs(fl_cs), .fl_miso(fl_miso), .sd_o(sd_o), .sd_i(sd_i), .ev({field, st_b[5]}));
        end else begin : rvp
            assign t_req = 1'b0, t_we = 1'b0, t_addr = 28'd0, t_nb = 6'd0, t_wdata = 128'd0, t_wskip = 8'd0, sh_o = 9'd0, b_req = 1'b0, b_we = 1'b0, b_addr = 28'd0, b_wdata = 128'd0, txd2 = 1'b1, us_o = 4'd0, sd_o = 3'b110, fl_sck = 1'b0, fl_mosi = 1'b0, fl_cs = 1'b0;
            rv_pipe #(.BOOT(64), .START(23'h7F0000)) cpu (.clk(clk), .reset(rst_h || !mcu_run), .io_we(io_we), .io_re(io_re), .io_a(io_a), .io_d(cpu_d), .io_q(io_q), .io_ready(io_ready),
                .m_req(cp_req), .m_we(cp_we), .m_addr(cp_a21), .m_ack(cp_ack), .m_wr_next(cp_wn), .m_wdata(cp_wd), .m_rd_valid(cp_rv), .m_rdata(s_rdata[2]), .m_done(cp_done));
        end
        always @(posedge clk) x_b <= {x_b[2:0], cpu_we || st_b[6] || st_b[4]};       // (reg_pend, hm_busy and the raster unit's busy come some cycles later)
        always @(posedge clk) begin
            rx_s <= {rx_s[0], fl_cs ? fl_miso : uart_rx}; uart_tx <= utx && txd2;
            if (rst_h) begin utx <= 1'b1; mcu_led <= 6'd0; aa_on <= 1'b0; fl <= '0; end
            else if (cpu_we && cpu_a[7:6] == 2'b10 && cpu_a[2]) begin if (cpu_a[1]) fl <= (MA > 21 && cpu_d[31]) ? cpu_d[MA-17:0] : (MA-16)'(cpu_d[4:0]); else if (cpu_a[0]) begin if (cpu_d[31]) aa_on <= cpu_d[30]; else mcu_led <= cpu_d[5:0]; end else utx <= cpu_d[0]; end
        end
        assign cpu_we = io_we && io_ready, cpu_a = io_a[9:2], mb_a = io_a[4:2], mb_s = io_a[9], flip = {fl, 16'd0};
    end else begin : nmc
        assign cpu_we = SLAVE ? pc_we : 1'b0, cpu_a = SLAVE ? pc_a : 8'd0, cpu_d = SLAVE ? pc_d : 32'd0, mb_a = 3'd0, mb_s = 1'b0, t_req = 1'b0, t_we = 1'b0, t_addr = 28'd0, t_nb = 6'd0, t_wdata = 128'd0, t_wskip = 8'd0, sh_o = 9'd0, sd_o = 3'b110, fl_sck = 1'b0, fl_mosi = 1'b0, fl_cs = 1'b0, flip = MA'(0), cp_req = 1'b0, cp_we = 1'b0, cp_addr = MA'(0), cp_wd = 32'd0, b_req = 1'b0, b_we = 1'b0, b_addr = 28'd0, b_wdata = 128'd0;
        always @(posedge clk) begin uart_tx <= 1'b1; mcu_led <= 6'd0; aa_on <= 1'b0; end
    end endgenerate
    assign led_done = !busy;

    // program memory in SDRAM (pbase, written by the host with MEMWR): an instruction cache miss
    // reads its aligned 8 words as one burst (core ICFILL = 1), the words go straight to the core
    wire p_valid; wire [9:0] p_addr [0:0];
    wire [IW-1:0] p_data_a [0:0];
    reg [6:0] pf_line; reg [MA-11:0] pf_hi;      // (64-bit instructions: the program's base with bit 9 of the instruction's number added: programs of more than 512 instructions)

    // compute data memory: SDRAM words dbase + A / 2 through a small cache (dmem_sd.sv)
    wire [DCH-1:0] d_rvalid, d_wvalid, d_rready, d_wready;
    wire [AW-1:0] d_raddr [DCH-1:0];
    wire [AW-1:0] d_waddr [DCH-1:0];
    wire [AW-1:0] d_raddr_q [DCH-1:0]; wire [3*DCH-1:0] d_pre;
    wire [15:0] d_wdata [DCH-1:0];
    wire [DCH-1:0] d_wwide; wire [15:0] d_wdata_hi [DCH-1:0];
    wire [15:0] d_rdata [DCH-1:0];
    wire [15:0] d_rdata_hi [DCH-1:0];

    // SDRAM: scan-out first, then the GPU, the host port, the compute data memory, instruction refills,
    // the data memory's DMA
    wire [5:0] s_req, s_we, s_ack, s_wr_next, s_rd_valid, s_done;
    wire [MA-1:0] s_addr [5:0];
    wire [5:0] s_nb [5:0];
    wire [31:0] s_wdata [5:0];
    // old client numbers (0 scan-out, 1 -, 2 host, 3 data cache, 4 instructions) -> ports
    function automatic integer pn(input integer c); pn = c == 0 ? 0 : c + 4; endfunction
    for (genvar c = 0; c < 5; c = c + 1) if (c != 1) begin : pm
        localparam P = c == 0 ? 0 : c + 4;
        assign x_req[P] = s_req[c]; assign x_we[P] = s_we[c]; assign x_addr[MA*P +: MA] = s_addr[c]; assign x_nb[6*P +: 6] = s_nb[c]; if (c != 3) assign x_wdata[128*P +: 128] = {96'd0, s_wdata[c]};
        assign s_ack[c] = x_ack[P]; assign s_wr_next[c] = x_wr_next[P]; assign s_rd_valid[c] = x_rd_valid[P]; assign s_done[c] = x_done[P]; assign s_rdata[c] = x_rdata[128*P +: 32];
    end
    assign m_rdata = s_rdata[4];
    wire [(2<<CRW)-1:0] dc_wskip; assign x_wskip = 8'(dc_wskip); wire [(32<<CRW)-1:0] dc_wdata; assign x_wdata[128*7 +: 128] = 128'(dc_wdata);      // the data cache's port: 32 bits a beat, or 128 (CRW = 2)
    wire [5:0] gx_req, gx_we; wire [MA-1:0] gx_addr [5:0]; wire [5:0] gx_nb [5:0]; wire [31:0] gx_wdata, gx_wdata2; wire [127:0] gx_rdata [5:0];
    assign x_req[11] = gx_req[5]; assign x_we[11] = 1'b1; assign x_addr[MA*11 +: MA] = gx_addr[5]; assign x_nb[6*11 +: 6] = gx_nb[5]; assign x_wdata[128*11 +: 128] = {96'd0, gx_wdata2}; assign gx_rdata[5] = 128'd0;
    for (genvar c = 0; c < 5; c = c + 1) begin : gm
        assign x_req[1+c] = gx_req[c]; assign x_we[1+c] = gx_we[c]; assign x_addr[MA*(1+c) +: MA] = gx_addr[c]; assign x_nb[6*(1+c) +: 6] = gx_nb[c]; assign x_wdata[128*(1+c) +: 128] = {96'd0, gx_wdata};
        assign gx_rdata[c] = x_rdata[128*(1+c) +: 128];
    end
    assign x_we[10:9] = 2'b10; assign x_wdata[128*9 +: 128] = 128'd0; assign x_we[13:12] = 2'b10; assign x_wdata[128*12 +: 128] = 128'd0;
    wire [1:0] dr_req, dw_req; wire [MA-1:0] dr_addr [1:0], dw_addr [1:0]; wire [5:0] dr_nb [1:0], dw_nb [1:0]; wire [127:0] dr_data [1:0], dw_data [1:0];
    for (genvar s = 0; s < 2; s = s + 1) begin : dp
        localparam R = s ? 12 : 9, W = s ? 13 : 10;
        assign x_req[R] = dr_req[s]; assign x_addr[MA*R +: MA] = dr_addr[s]; assign x_nb[6*R +: 6] = dr_nb[s]; assign dr_data[s] = x_rdata[128*R +: 128];
        assign x_req[W] = dw_req[s]; assign x_addr[MA*W +: MA] = dw_addr[s]; assign x_nb[6*W +: 6] = dw_nb[s]; assign x_wdata[128*W +: 128] = dw_data[s];
    end
    wire [2:0] sm_out;       // (gpu SMH = SLW + 3 would hold back a warp 513 slots ahead: 8 warps work on 512 of the 1,024 slots at a time, so none gets that far; about 150 LUT. Two cores: 256 of 512, and launches of four rounds: a warp two rounds ahead did stop all, so there it is on)
    wire [DCH-1:0] dm_rm; wire [((NB > 0) ? NB : 1)-1:0] dm_rm_id, dm_mb; wire dm_rm_sp, dm_hv; wire [5:0] dm_h; wire [AW+21:0] dm_nx; wire [((P4 % 2 != 0) ? 96 : 32)-1:0] dm_q2; wire [((P4 % 4 != 0 && P4 < 4) ? 96 : 32)-1:0] dm_w2; wire [DCH-1:0] dm_sl; wire [((P4 != 0) ? 4 : 1)-1:0] dm_p2;      // (NB: the data cache to the core: come again)
    dmem_mb #(.AHD(AHD), .P2L(P2L), .P2S(P2S), .P4(P4), .BK(BK), .DNB(NB), .DNV(NV), .MA(MA), .SREC(SREC), .NR(RH[0] ? 1 : 2), .SLS(RH[4] ? 3 : RH[1] ? 1 : 2), .VLB(RH[4] ? 3 : 2), .VP(RH[2] ? 1 : 2), .VD(RH[3]), .CRW(CRW), .IX(IX), .AW(AW), .CH(DCH), .SLW(SLW), .PAIRS(PAIRS)) dmem (.dm_q2(dm_q2), .dm_sl(dm_sl), .dm_w2(dm_w2), .dm_p2(dm_p2), .dm_hv(dm_hv), .dm_h(dm_h), .dm_nx(dm_nx), .dm_rm(dm_rm), .dm_rm_id(dm_rm_id), .dm_rm_sp(dm_rm_sp), .dm_busy(dm_mb), .clk(clk), .reset(rst_m), .inv((ctl_start && !start_d && l_first) || ps_go || (PAIRED != 0 && g_done && !done_d)),       // (PAIRED: the other core's results are read from the memory)
        .flush(g_done && !done_d), .busy(dm_busy), .idle_l(dm_idle), .nx_new(nx_new), .nx_pr(nx_rec), .nx_md(nx_md), .nx_h(nx_h), .k_rec4(k_rec4), .nx_ent(nx_ent), .nx_b1(nx_b1), .nx_take(nx_take), .l_go(l_go), .l_ok(l_ok), .l_ybusy(l_ybusy), .n_ent(n_ent), .base(dbase), .base1(dbase1), .base2(dbase2), .base3(dbase3),
        .rv(d_rvalid), .ra(d_raddr), .raq(d_raddr_q), .pre(d_pre), .rr(d_rready), .rd(d_rdata), .rd_hi(d_rdata_hi),
        .wv(d_wvalid), .wa(d_waddr), .wd(d_wdata), .wr(d_wready), .sm_out(sm_out), .ww(d_wwide), .wd_hi(d_wdata_hi),
        .m_req(s_req[3]), .m_we(s_we[3]), .m_addr(s_addr[3]), .m_nb(s_nb[3]), .m_ack(s_ack[3]), .m_wr_next(s_wr_next[3]),
        .m_wdata(dc_wdata), .m_wskip(dc_wskip), .m_rd_valid(s_rd_valid[3]), .m_rdata(x_rdata[128*7 +: (32<<CRW)]), .m_done(s_done[3]),
        .r_req(dr_req), .r_addr(dr_addr), .r_nb(dr_nb), .r_ack({x_ack[12], x_ack[9]}), .r_rd_valid({x_rd_valid[12], x_rd_valid[9]}), .r_rdata(dr_data),
        .w_req(dw_req), .w_addr(dw_addr), .w_nb(dw_nb), .w_ack({x_ack[13], x_ack[10]}), .w_wr_next({x_wr_next[13], x_wr_next[10]}), .w_wdata(dw_data), .w_done({x_done[13], x_done[10]}));
    always @(posedge clk) begin
        if (rst_g) begin pf_req <= 1'b0; pf_busy <= 1'b0; end
        else begin
            if (l_req && !pf_busy) begin pf_req <= 1'b1; pf_busy <= 1'b1; pf_l <= 1'b1; end
            else if (p_valid && !pf_busy) begin pf_l <= 1'b0; pf_req <= 1'b1; pf_busy <= 1'b1; pf_line <= p_addr[0][9:3]; pf_hi <= pbase[MA-9:2] + (MA-10)'(p_addr[0][9]); end
            if (s_ack[4]) pf_req <= 1'b0;
            if (s_done[4]) pf_busy <= 1'b0;
        end
    end
    assign s_req[4] = pf_req; assign s_we[4] = 1'b0; assign s_addr[4] = pf_l ? {l_addr, 3'b000} : (IW == 64) ? {pf_hi, pf_line[5:0], 4'b0000} : {pbase[MA-9:2], pf_line, 3'b000};
    assign l_ack = l_req && !pf_busy; assign l_we = pf_l && s_rd_valid[4]; assign l_end = pf_l && s_done[4];
    assign s_nb[4] = (IW == 64 && !pf_l) ? 6'd2 : 6'd1; assign s_wdata[4] = 32'd0;
    // (64-bit instructions: two words each, the low one first)
    reg p_h; reg [31:0] p_lo; wire p_ready;
    always @(posedge clk) begin if (pf_req) p_h <= 1'b0; else if (s_rd_valid[4]) p_h <= !p_h; if (s_rd_valid[4]) p_lo <= m_rdata; end
    generate if (IW == 64) begin : i64 assign p_ready = s_rd_valid[4] && p_h && !pf_l; assign p_data_a[0] = {m_rdata, p_lo}; end
    else begin : i32 assign p_ready = s_rd_valid[4] && !pf_l; assign p_data_a[0] = m_rdata; end endgenerate
    assign led_x = 1'b0;
    // host buffer (LUT RAM: a block RAM of 32 bits is two for Gowin's placement): MEMWR fills it from SPI and then bursts it to SDRAM, MEMRD bursts
    // SDRAM into it and then SPI sends it (one command at a time, so one 8-word buffer serves both)
    (* ram_style = "distributed" *) reg [31:0] hbuf [0:7];
    reg [2:0] hw_k, hr_k;
    reg h_req;
    reg p_on, p_cpu;                    // the port (6) is taken; by the CPU (MCU)
    wire h_ack = s_ack[2] && !p_cpu, h_wn = s_wr_next[2] && !p_cpu, h_rv = s_rd_valid[2] && !p_cpu, h_fin = s_done[2] && !p_cpu;
    assign cp_ack = s_ack[2] && p_cpu, cp_wn = s_wr_next[2] && p_cpu, cp_rv = s_rd_valid[2] && p_cpu, cp_done = s_done[2] && p_cpu;
    always @(posedge clk) begin
        if (rst_h || s_done[2]) p_on <= 1'b0; else if (!p_on && (h_req || cp_req)) p_on <= 1'b1;
        if (MCU == 0) p_cpu <= 1'b0; else if (!p_on) p_cpu <= !h_req && cp_req;
    end
    wire hb_we = wb_we || h_rv;
    wire [2:0] hb_wa = h_rv ? hr_k : wb_a;
    wire [31:0] hb_wd = h_rv ? s_rdata[2] : wb_d;
    wire [2:0] hb_ra = hm_busy ? hw_k : mb_s ? mb_a : rb_a;
    reg [31:0] hb_q; reg wrn_d;
    wire [31:0] h_wd = wrn_d ? hb_q : 32'd0;          // 0 except the cycle after wr_next
    assign rb_q = hb_q;                               // SPI reads it once the burst is done
    always @(posedge clk) begin
        if (hb_we) hbuf[hb_wa] <= hb_wd;
        hb_q <= hbuf[hb_ra];
        wrn_d <= h_wn;
        if (rst_h) begin h_req <= 1'b0; hm_busy <= 1'b0; end
        else begin
            if (hm_go && !SLAVE) begin h_req <= 1'b1; hm_busy <= 1'b1; hw_k <= 3'd0; hr_k <= 3'd0; end
            if (h_ack) h_req <= 1'b0;
            if (h_fin) hm_busy <= 1'b0;
            if (h_wn) hw_k <= hw_k + 3'd1;
            if (h_rv) hr_k <= hr_k + 3'd1;
        end
    end
    reg hm_we_r; reg [MA-1:0] hm_addr_r;
    always @(posedge clk) if (hm_go) begin hm_we_r <= hm_we; hm_addr_r <= hm_addr; end
    assign s_req[2] = p_on && (p_cpu ? cp_req : h_req); assign s_we[2] = p_cpu ? cp_we : hm_we_r; assign s_addr[2] = p_cpu ? cp_addr : {hm_addr_r[MA-1:3], 3'b000};
    assign s_nb[2] = 6'd1; assign s_wdata[2] = p_cpu ? cp_wd : h_wd;
    wire sc_req;
    assign s_req[0] = SLAVE ? 1'b0 : sc_req;
    assign s_wdata[0] = 32'd0;
    if (SLAVE) begin : nscan assign sc_req = 1'b0; assign s_we[0] = 1'b0; assign s_addr[0] = MA'(0); assign s_nb[0] = 6'd1; assign shown = MA'(0); assign field = 1'b0; assign fb_d = 16'd0; end
    else fb_scan #(.MA(MA), .TILE(TILE), .FB_W(FB_W), .FB_H(FB_H)) scan (.clk(clk), .reset(rst_h), .wide(TILE != 0), .base(flip), .shown(shown), .field(field),
        .m_req(sc_req), .m_we(s_we[0]), .m_addr(s_addr[0]), .m_nb(s_nb[0]), .m_ack(s_ack[0]),
        .m_rd_valid(s_rd_valid[0]), .m_rdata(s_rdata[0]), .m_done(s_done[0]),
        .pclk(pclk), .preset(preset), .fb_x(fb_x), .fb_y(fb_y), .row_start(row_start),
        .frame_start(frame_start), .fb_rdata(fb_d));

    gpu #(.FM3(FM3), .P4H(P4H), .WKP(WKP), .BRV(BRV), .QMG(QMG), .AHD(AHD), .FALL(FALL), .P2L(P2L), .P2S(P2S), .P4(P4), .NB(NB), .NS(NS), .MA(MA), .WQ(WQ), .BLD(BLD), .SREC(SREC),
        .NUM_CORES(1), .XM(1), .CORES(CORES), .CORE(CORE), .CWARPS(CWARPS), .BLK(BLK), .THREADS_PER_BLOCK(T), .WARPS_PER_CORE(WARPS_PER_CORE), .PIPELINE(1), .ICACHE(1), .WIDE(1),
        .FP_LANES(FP_LANES), .FP32(FP32), .HAS_DIV(HAS_DIV), .RCP(RCP), .CSCALE(0), .ATTR(ATTR), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .TEXUP(0), .HALF(HALF), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .SBX(SBX), .SMH(PAIRED != 0 ? SLW + 3 : 0), .SMF(PAIRED), .FP16(FP16), .FPRF(FPRF), .WRD(WRD), .RF_BRAM_RS(RF_BRAM_RS), .RF_BRAM_RT(RF_BRAM_RT), .RASTER(1), .LOGIC(LOGIC),
        .ICACHE_LINES(1024), .ICK(1), .PXG(PXG), .CVG(CVG), .DUAL(DUAL), .LEAN(LEAN), .RF2X((LEAN != 0) ? 2 : 1), .I32(I32), .ICFILL(1), .PROGRAM_MEM_ADDR_BITS(10), .DATA_MEM_ADDR_BITS(AW), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_DATA_BITS(IW), .RB(RB),
        .DATA_MEM_NUM_CHANNELS(DCH), .PROGRAM_MEM_NUM_CHANNELS(1), .DATA_MEM_BANKED(BANKED),
        .TEXC(1), .TILE(TILE), .BAND(1), .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .FB_W(FB_W), .FB_H(FB_H)
    ) gpu_instance (
        .dm_q2(dm_q2), .dm_sl(dm_sl), .dm_w2(dm_w2), .dm_p2(dm_p2), .dm_hv(dm_hv), .dm_h(dm_h), .dm_nx(dm_nx), .dm_rm(dm_rm), .dm_rm_id(dm_rm_id), .dm_rm_sp(dm_rm_sp), .dm_busy(dm_mb),
        .split(l_split),
        .ic_id(ic_id), .grp(grp), .pt_we(pt_we), .pt_f(pt_f), .pt_i(pt_i), .pt_d(pt_d), .sw_req(sw_req), .sw_rdy(sw_rdy), .sw_p(sw_p), .sw_done(sw_done),
        .ic_keep(l_keep), .ic_ctx(pbase[2]),
        .clk(clk), .clk2(clk2), .reset(g_reset), .start(ctl_start), .done(g_done),
        .device_control_write_enable(dcr_we), .device_control_data(dcr_d),
        .program_mem_read_valid(p_valid), .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_ready), .program_mem_read_data(p_data_a),
        .data_mem_read_valid(d_rvalid), .data_mem_read_address(d_raddr), .data_mem_read_address_q(d_raddr_q), .data_mem_pre(d_pre),
        .data_mem_read_ready(d_rready), .data_mem_read_data(d_rdata), .data_mem_read_data_hi(d_rdata_hi),
        .data_mem_write_valid(d_wvalid), .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata), .data_mem_write_ready(d_wready),
        .data_mem_write_wide(d_wwide), .data_mem_write_data_hi(d_wdata_hi), .sm_out(sm_out), .sm_rec4(k_rec4),
        .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata),
        .raster_scan_busy(scan_busy), .raster_busy(busy),
        .fb_clk(clk), .fb_raddr('0), .fb_rdata(), .reg_ready(reg_ready),
        .gx_req(gx_req), .gx_we(gx_we), .gx_addr(gx_addr), .gx_nb(gx_nb), .gx_wdata(gx_wdata), .gx_wdata2(gx_wdata2), .gx_ack({x_ack[11], x_ack[5:1]}), .gx_wr_next(x_wr_next[4]), .gx_wr_next2(x_wr_next[11]),
        .gx_rd_valid({1'b0, x_rd_valid[5:1]}), .gx_rdata(gx_rdata), .gx_done({x_done[11], x_done[5:1]})
    );
endmodule
