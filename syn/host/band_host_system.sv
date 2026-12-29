`default_nettype none
// The band-rendering build driven by an external host over SPI (spi_host.sv): gpu (BAND = 1,
// texture cache), the SDRAM controller shared by scan-out, the GPU and the host port, a
// the program in SDRAM (pbase, read by instruction cache refills of 8 words) and the compute data
// memory in SDRAM (dmem_sd.sv). The host writes the raster registers, polls the status byte instead
// of the old op 1 / op 2 waits, writes textures / programs and reads frames straight in SDRAM (8-word bursts).
module band_host_system #(
    parameter PAR = 2,             // dmem_sd: lanes answered at once
    parameter WARPS_PER_CORE = 4,
    parameter FP_LANES = 2,
    parameter FP32 = 1,
    parameter HAS_DIV = 0,
    parameter RCP = 1,
    parameter RF_BRAM_RS = 1,
    parameter RF_BRAM_RT = 1,
    parameter LOGIC = 1,
    parameter DCH = 4,
    parameter BANKED = 1,
    parameter BHB = 3,
    parameter PP = 1,
    parameter TCTS = 3,
    parameter TCWAYS = 1,
`ifndef TG_BIG
    parameter TEXQ = 1,             // texture requests at once (tex_cache.sv)
    parameter RVP = 0,              // 1: the CPU is rv_pipe.sv: it runs from the SDRAM through a cache of 2 KB (0: rv_min.sv, 512 words)
    parameter TILE = 0,             // 1: 64 x 64 tiles, a picture of any size (raster.sv), shown as 320 x 240 or 640 x 480 (FB_W: which one without the CPU)
`endif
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
    parameter LIT = 0,                       // PAIRS: 1: a fourth plane, the light at the vertices (band_ctl)
`ifndef TG_BIG
    parameter I32 = 0,              // 1: 32-bit integer registers, 64-bit instructions (core_pipe_wide.sv), data addresses of the whole memory (dmem_sd AB)
    parameter PF1 = 1, parameter QF = 1, parameter HQB = 5, parameter SKIP = 1, parameter SREC = 0,    // raster, band_ctl (SREC: triangle records of 16, 24 or 32 words, band_ctl.sv; the memory writes them out: dmem_sd.sv)
    parameter RF2X = 0,             // I32: how the register files are built (clk2: twice clk, or clk itself for the model of rf_u2x.sv)
    parameter MCU = 0, parameter MCU_INIT = "",                   // 1: a small RISC-V gives the commands (mcu/rv_min.sv), its program from this file; 2: it starts by itself with the loader of mcu/boot.S
    parameter RCPX = 0,             // 1: the reciprocals' table is in the HDMI table's block RAM (video_dvi.sv)
    parameter RCP1 = 1, parameter STQ = 1,                         // core_pipe_wide
`endif
    parameter FMA = 0               // with ATTR = 0: FMA with a triangle constant
) (
    input wire clk,
`ifdef TG_BIG
    input wire btn_reset,
`else
    input wire clk2,
    output wire [6:0] rcp_a, input wire [9:0] rcp_q,       // RCPX
    input wire btn_reset,
    output wire f_sck, output wire f_mosi, output wire f_cs_n, input wire f_miso,      // the board's SPI flash (MCU)
    output reg uart_tx, input wire uart_rx, output reg [5:0] mcu_led,        // (MCU) a serial line, bit by bit by the program; the lamps
    output wire sd_clk_o, output wire sd_mosi, output wire sd_cs, input wire sd_miso, input wire btn_s2,     // (MCU) the SD card (spi_host.sv), the second button
`endif
    output wire led_done,
    output wire led_x,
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
    // SDRAM pins
    output wire sd_clk, output wire sd_cke, output wire sd_cs_n, output wire sd_ras_n, output wire sd_cas_n, output wire sd_we_n,
    output wire [10:0] sd_addr, output wire [1:0] sd_ba, output wire [3:0] sd_dqm,
`ifdef TG_BIG
    output wire [31:0] sd_dq_out, output wire sd_dq_oe, input wire [31:0] sd_dq_in
);
    // host port
    wire reg_we, reg_ready, reg_pend; wire [4:0] reg_addr; wire [31:0] reg_wdata;
    wire scan_busy, busy;
`else
    output wire [31:0] sd_dq_out, output wire sd_dq_oe, output wire [3:0] sd_dq_oen, input wire [31:0] sd_dq_in
);
    // host port
    wire mcu_run; wire x_we; wire [7:0] x_a; wire [31:0] x_d;
    wire reg_we, reg_ready, reg_pend; wire [4:0] reg_addr; wire [31:0] reg_wdata;
    wire scan_busy, busy;
    wire [4:0] flip; wire wide; wire [20:0] shown; wire field;       // (MCU: the frame that goes to the screen: its word address / 65536, TILE: 640 x 480)
`endif
    wire [12:0] pbase;
    wire wb_we; wire [2:0] wb_a, rb_a; wire [31:0] wb_d; wire [31:0] rb_q;
    wire hm_go, hm_we; wire [20:0] hm_addr;
`ifdef TG_BIG
    wire ctl_reset, ctl_start, dcr_we, g_done; wire [7:0] dcr_d; wire [20:0] dbase, dbase1, dbase2, dbase3;
    reg hm_busy;
    wire [12:0] n_ent;
`else
    wire ctl_reset, ctl_start, dcr_we, g_done; wire [9:0] dcr_d; wire [20:0] dbase, dbase1, dbase2, dbase3;
    reg hm_busy;
    wire [12:0] n_ent; wire rec4, hin;
`endif
    wire l_req, l_ack, l_we, l_end, l_busy; wire [17:0] l_addr; wire [31:0] m_rdata;
    // the cache is dropped when a kernel starts and written back when it is done: the host sees
    // done (status bit 5) only after that
    reg start_d, done_d; wire dm_busy;
    always @(posedge clk) begin start_d <= ctl_start; done_d <= g_done; end
    wire h_done = done_d && !dm_busy;
`ifdef TG_BIG
    spi_host host (.clk(clk), .reset(btn_reset), .sclk(spi_sclk), .mosi(spi_mosi), .cs_n(spi_cs_n), .miso(spi_miso),
`else
    wire cp_req, cp_we, cp_ack, cp_wn, cp_rv, cp_done; wire [20:0] cp_addr; wire [31:0] cp_wd;      // (RVP: the CPU's lines)
    wire f_busy; wire [31:0] f_q; wire [2:0] mb_a; wire mb_s;       // (mb: the CPU looks at a word of the buffer)
    spi_host #(.MCU(MCU), .SREC(SREC)) host (.f_sck(f_sck), .f_mosi(f_mosi), .f_cs_n(f_cs_n), .f_miso(f_miso), .f_busy(f_busy), .f_q(f_q), .sd_clk(sd_clk_o), .sd_mosi(sd_mosi), .sd_cs_n(sd_cs), .sd_miso(sd_miso), .clk(clk), .reset(btn_reset), .sclk(spi_sclk), .mosi(spi_mosi), .cs_n(spi_cs_n), .miso(spi_miso),
`endif
        .status({2'b00, h_done && !l_busy, hm_busy, reg_pend, reg_ready, busy, scan_busy}),
        .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata), .reg_ready(reg_ready), .reg_pend(reg_pend),
        .wb_we(wb_we), .wb_a(wb_a), .wb_d(wb_d), .rb_a(rb_a), .rb_q(rb_q),
`ifdef TG_BIG
        .m_go(hm_go), .m_we(hm_we), .m_addr(hm_addr), .ctl_reset(ctl_reset), .ctl_start(ctl_start), .dcr_we(dcr_we), .dcr_d(dcr_d), .n_ent(n_ent), .dbase(dbase), .dbase1(dbase1), .dbase2(dbase2), .dbase3(dbase3), .pbase(pbase),
        .l_req(l_req), .l_addr(l_addr), .l_ack(l_ack), .l_we(l_we), .l_d(m_rdata), .l_end(l_end), .k_done(h_done), .l_busy(l_busy));
`else
        .m_go(hm_go), .m_we(hm_we), .m_addr(hm_addr), .ctl_reset(ctl_reset), .ctl_start(ctl_start), .dcr_we(dcr_we), .dcr_d(dcr_d), .n_ent(n_ent), .rec4(rec4), .hin(hin), .dbase(dbase), .dbase1(dbase1), .dbase2(dbase2), .dbase3(dbase3), .pbase(pbase),
        .l_req(l_req), .l_addr(l_addr), .l_ack(l_ack), .l_we(l_we), .l_d(m_rdata), .l_end(l_end), .mcu_run(mcu_run), .x_we(x_we), .x_a(x_a), .x_d(x_d), .k_done(h_done), .l_busy(l_busy));
    generate if (MCU != 0) begin : mc           // stores: the commands of spi_host.sv, word addresses; a load: the status word (bit 9: the SD card's MISO, bit 8: S2, bit 7: uart_rx, bit 6: the frame on the screen), from 128 on the word of the flash, from 136 on the buffer's words; stores to 132, 133, 134: uart_tx, the lamps, the frame to show from the next blanking on
        wire io_we, io_re; wire [9:0] io_a; reg [3:0] x_b; reg [1:0] rx_s; reg [5:0] fl; reg [1:0] s2_s; reg sd_q; assign flip = TILE ? fl[4:0] : {4'd0, fl[0]}; assign wide = fl[5];
        wire io_ready = x_b == 4'd0 && !reg_we && !reg_pend && !hm_busy && !f_busy;
        wire [31:0] io_q = io_a[9] ? (io_a[5] ? rb_q : f_q) : {field, 21'd0, sd_q, s2_s[1], rx_s[1], |shown[20:16], h_done && !l_busy, hm_busy, reg_pend, reg_ready, busy, scan_busy};
        if (RVP != 0) begin : p
            rv_pipe #(.INIT(MCU_INIT)) cpu (.clk(clk), .reset(btn_reset || !mcu_run), .io_we(io_we), .io_re(io_re), .io_a(io_a), .io_d(x_d), .io_q(io_q), .io_ready(io_ready),
                .m_req(cp_req), .m_we(cp_we), .m_addr(cp_addr), .m_ack(cp_ack), .m_wr_next(cp_wn), .m_wdata(cp_wd), .m_rd_valid(cp_rv), .m_rdata(m_rdata), .m_done(cp_done));
        end else begin : m
            rv_min #(.INIT(MCU_INIT), .START(MCU == 2 ? 9'd480 : 9'd32)) cpu (.clk(clk), .reset(btn_reset || !mcu_run), .io_we(io_we), .io_re(io_re), .io_a(io_a), .io_d(x_d),
            .io_q(io_q), .io_ready(io_ready));
            assign cp_req = 1'b0, cp_we = 1'b0, cp_addr = 21'd0, cp_wd = 32'd0;
        end
        always @(posedge clk) x_b <= {x_b[2:0], x_we || reg_we || hm_busy};       // (reg_pend, hm_busy and the raster unit's busy come some cycles later)
        assign mb_a = io_a[4:2], mb_s = io_a[9];
        always @(posedge clk) begin
            rx_s <= {rx_s[0], uart_rx}; s2_s <= {s2_s[0], btn_s2}; sd_q <= sd_miso;
            if (btn_reset) begin uart_tx <= 1'b1; mcu_led <= 6'd0; fl <= {FB_W > 512, 5'd0}; end
            else if (x_we && x_a[7:6] == 2'b10 && x_a[2]) begin if (x_a[1]) fl <= x_d[5:0]; else if (x_a[0]) mcu_led <= x_d[5:0]; else uart_tx <= x_d[0]; end
        end
        assign x_we = io_we && io_ready; assign x_a = io_a[9:2];
    end else begin : nmc assign flip = 5'd0; assign wide = FB_W > 512; assign mb_a = 3'd0, mb_s = 1'b0; always @(posedge clk) begin uart_tx <= 1'b1; mcu_led <= 6'd0; end assign x_we = 1'b0; assign x_a = 8'd0; assign x_d = 32'd0; end endgenerate
`endif
    wire g_reset = btn_reset || ctl_reset;
    assign led_done = !busy;

`ifndef TG_BIG
    localparam IW = I32 ? 64 : 32, DAB = I32 ? 23 : 18;
`endif
    // program memory in SDRAM (pbase, written by the host with MEMWR): an instruction cache miss
    // reads its aligned 8 words as one burst (core ICFILL = 1), the words go straight to the core
    wire p_valid; wire [9:0] p_addr [0:0];
`ifdef TG_BIG
    wire [31:0] p_data_a [0:0];
`else
    wire [IW-1:0] p_data_a [0:0];
`endif
    reg pf_req, pf_busy;
    reg [6:0] pf_line;
    reg pf_l;                           // the read is the launch list's (the GPU is in reset then)

    // compute data memory: SDRAM words dbase + A / 2 through a small cache (dmem_sd.sv)
    wire [DCH-1:0] d_rvalid, d_wvalid, d_rready, d_wready;
`ifdef TG_BIG
    wire [17:0] d_raddr [DCH-1:0];
    wire [17:0] d_waddr [DCH-1:0];
    wire [17:0] d_raddr_q [DCH-1:0];
`else
    wire [DAB-1:0] d_raddr [DCH-1:0];
    wire [DAB-1:0] d_waddr [DCH-1:0];
    wire [DAB-1:0] d_raddr_q [DCH-1:0];
`endif
    wire [15:0] d_wdata [DCH-1:0];
    wire [2:0] sm_out;
    wire [DCH-1:0] d_wwide; wire [15:0] d_wdata_hi [DCH-1:0];
    wire [15:0] d_rdata [DCH-1:0];
    wire [15:0] d_rdata_hi [DCH-1:0];

    // SDRAM: scan-out first, then the GPU, the host port, the compute data memory, instruction refills,
    // the data memory's DMA
    wire [5:0] s_req, s_we, s_ack, s_wr_next, s_rd_valid, s_done;
    wire [20:0] s_addr [5:0];
    wire [5:0] s_nb [5:0];
    wire [31:0] s_wdata [5:0];
    wire m_req, m_we, m_ack, m_wr_next, m_rd_valid, m_done;
`ifdef TG_BIG
    wire [20:0] m_addr; wire [5:0] m_nb; wire [31:0] m_wdata;
    sd_arb #(.N(6)) arb (.clk(clk), .reset(btn_reset), .c_req(s_req), .c_we(s_we), .c_addr(s_addr), .c_nb(s_nb),
        .c_wdata(s_wdata), .c_ack(s_ack), .c_wr_next(s_wr_next), .c_rd_valid(s_rd_valid), .c_done(s_done),
`else
    wire dm_skip; wire [20:0] m_addr; wire [5:0] m_nb; wire [31:0] m_wdata;
    // the arbiter's clients: these six, RVP: and the CPU's lines, right behind the scan-out (they are short and few)
    localparam NA = RVP != 0 ? 7 : 6;
    wire [NA-1:0] a_req, a_we, a_ack, a_wr_next, a_rd_valid, a_done; wire [20:0] a_addr [NA-1:0]; wire [5:0] a_nb [NA-1:0]; wire [31:0] a_wdata [NA-1:0];
    generate for (genvar i = 0; i < NA; i = i + 1) begin : cl
        if (RVP != 0 && i == 1) begin : c
            assign a_req[i] = cp_req, a_we[i] = cp_we, a_addr[i] = cp_addr, a_nb[i] = 6'd1, a_wdata[i] = cp_wd;
            assign cp_ack = a_ack[i], cp_wn = a_wr_next[i], cp_rv = a_rd_valid[i], cp_done = a_done[i];
        end else begin : o
            localparam K = (RVP != 0 && i > 1) ? i - 1 : i;
            assign a_req[i] = s_req[K], a_we[i] = s_we[K], a_addr[i] = s_addr[K], a_nb[i] = s_nb[K], a_wdata[i] = s_wdata[K];
            assign s_ack[K] = a_ack[i], s_wr_next[K] = a_wr_next[i], s_rd_valid[K] = a_rd_valid[i], s_done[K] = a_done[i];
        end
    end
    if (RVP == 0) begin : nc assign cp_ack = 1'b0, cp_wn = 1'b0, cp_rv = 1'b0, cp_done = 1'b0; end endgenerate
    sd_arb #(.N(NA)) arb (.clk(clk), .reset(btn_reset), .c_req(a_req), .c_we(a_we), .c_addr(a_addr), .c_nb(a_nb),
        .c_wdata(a_wdata), .c_ack(a_ack), .c_wr_next(a_wr_next), .c_rd_valid(a_rd_valid), .c_done(a_done),
`endif
        .m_req(m_req), .m_we(m_we), .m_addr(m_addr), .m_nb(m_nb), .m_wdata(m_wdata), .m_ack(m_ack),
        .m_wr_next(m_wr_next), .m_rd_valid(m_rd_valid), .m_done(m_done));
    wire vm_we, vm_we2; wire [11:0] vm_a, vm_a2; wire [15:0] vm_d, vm_q, vm_d2, vm_q2;
`ifdef TG_BIG
    dmem_sd #(.PAR(PAR), .CH(DCH), .VM(VM), .PAIRS(PAIRS), .LIT(LIT)) dmem (.clk(clk), .reset(btn_reset), .inv(ctl_start && !start_d),
        .flush(g_done && !done_d), .busy(dm_busy), .n_ent(n_ent), .base(dbase), .base1(dbase1), .base2(dbase2), .base3(dbase3),
`else
    dmem_sd #(.IX(I32 != 0 ? 8 : 6), .TAGM(I32 != 0), .AB(DAB), .PAR(PAR), .CH(DCH), .VM(VM), .PAIRS(PAIRS), .LIT(LIT), .SREC(SREC)) dmem (.clk(clk), .reset(btn_reset), .inv(ctl_start && !start_d),
        .flush(g_done && !done_d), .busy(dm_busy), .n_ent(n_ent), .rec4(rec4 && I32 != 0), .hin(hin && SREC >= 2 && I32 != 0), .base(dbase), .base1(dbase1), .base2(dbase2), .base3(dbase3),
`endif
        .rv(d_rvalid), .ra(d_raddr), .raq(d_raddr_q), .rr(d_rready), .rd(d_rdata), .rd_hi(d_rdata_hi),
        .wv(d_wvalid), .wa(d_waddr), .wd(d_wdata), .wr(d_wready), .sm_out(sm_out), .ww(d_wwide), .wd_hi(d_wdata_hi),
        .m_req(s_req[3]), .m_we(s_we[3]), .m_addr(s_addr[3]), .m_ack(s_ack[3]), .m_wr_next(s_wr_next[3]),
`ifdef TG_BIG
        .m_wdata(s_wdata[3]), .m_rd_valid(s_rd_valid[3]), .m_rdata(m_rdata), .m_done(s_done[3]),
`else
        .m_wdata(s_wdata[3]), .m_wskip(dm_skip), .m_rd_valid(s_rd_valid[3]), .m_rdata(m_rdata), .m_done(s_done[3]),
`endif
        // its shared memory's DMA (region 2: setup records), last in line
        .n_req(s_req[5]), .n_we(s_we[5]), .n_addr(s_addr[5]), .n_nb(s_nb[5]), .n_ack(s_ack[5]),
        .n_wr_next(s_wr_next[5]), .n_wdata(s_wdata[5]), .n_rd_valid(s_rd_valid[5]), .n_done(s_done[5]),
        .vm_we(vm_we), .vm_a(vm_a), .vm_d(vm_d), .vm_q(vm_q), .vm_we2(vm_we2), .vm_a2(vm_a2), .vm_d2(vm_d2), .vm_q2(vm_q2));
    assign s_nb[3] = 6'd1;
    always @(posedge clk) begin
        if (btn_reset) begin pf_req <= 1'b0; pf_busy <= 1'b0; end
        else begin
            if (l_req && !pf_busy) begin pf_req <= 1'b1; pf_busy <= 1'b1; pf_l <= 1'b1; end
            else if (p_valid && !pf_busy) begin pf_l <= 1'b0; pf_req <= 1'b1; pf_busy <= 1'b1; pf_line <= p_addr[0][9:3]; end
            if (s_ack[4]) pf_req <= 1'b0;
            if (s_done[4]) pf_busy <= 1'b0;
        end
    end
`ifdef TG_BIG
    assign s_req[4] = pf_req; assign s_we[4] = 1'b0; assign s_addr[4] = pf_l ? {l_addr, 3'b000} : {pbase[12:2], pf_line, 3'b000};
    assign l_ack = l_req && !pf_busy; assign l_we = pf_l && s_rd_valid[4]; assign l_end = pf_l && s_done[4];
    assign s_nb[4] = 6'd1; assign s_wdata[4] = 32'd0;
    wire p_ready = s_rd_valid[4];
    assign p_data_a[0] = m_rdata;
`else
    assign s_req[4] = pf_req; assign s_we[4] = 1'b0; assign s_addr[4] = pf_l ? {l_addr, 3'b000} : I32 ? {pbase[12:3], pbase[2] | pf_line[6], pf_line[5:0], 4'b0000} : {pbase[12:2], pf_line, 3'b000};      // (I32, a program of more than 512 words: pbase a multiple of 2048)
    assign l_ack = l_req && !pf_busy; assign l_we = pf_l && s_rd_valid[4]; assign l_end = pf_l && s_done[4];
    assign s_nb[4] = (I32 && !pf_l) ? 6'd2 : 6'd1; assign s_wdata[4] = 32'd0;
    wire p_ready;
    generate if (I32) begin : ins64          // two SDRAM words an instruction, the lower half first
        reg p_h; reg [31:0] p_lo;
        always @(posedge clk) begin if (pf_req) p_h <= 1'b0; else if (s_rd_valid[4]) p_h <= !p_h; if (s_rd_valid[4]) p_lo <= m_rdata; end
        assign p_ready = s_rd_valid[4] && p_h && !pf_l; assign p_data_a[0] = {m_rdata, p_lo};
    end else begin : ins32 assign p_ready = s_rd_valid[4]; assign p_data_a[0] = m_rdata; end endgenerate
`endif
    assign led_x = 1'b0;
    // host buffer (one BSRAM): MEMWR fills it from SPI and then bursts it to SDRAM, MEMRD bursts
    // SDRAM into it and then SPI sends it (one command at a time, so one 8-word buffer serves both)
`ifdef TG_BIG
    (* ram_style = "block", no_rw_check *) reg [31:0] hbuf [0:7];
`else
    (* ram_style = "distributed", no_rw_check *) reg [31:0] hbuf [0:7];
`endif
    reg [2:0] hw_k, hr_k;
    reg h_req;
    wire hb_we = wb_we || s_rd_valid[2];
    wire [2:0] hb_wa = s_rd_valid[2] ? hr_k : wb_a;
    wire [31:0] hb_wd = s_rd_valid[2] ? m_rdata : wb_d;
`ifdef TG_BIG
    wire [2:0] hb_ra = hm_busy ? hw_k : rb_a;
`else
    wire [2:0] hb_ra = hm_busy ? hw_k : mb_s ? mb_a : rb_a;
`endif
    reg [31:0] hb_q; reg wrn_d;
    wire [31:0] h_wd = wrn_d ? hb_q : 32'd0;          // 0 except the cycle after wr_next
    assign rb_q = hb_q;                               // SPI reads it once the burst is done
    always @(posedge clk) begin
        if (hb_we) hbuf[hb_wa] <= hb_wd;
        hb_q <= hbuf[hb_ra];
        wrn_d <= s_wr_next[2];
        if (btn_reset) begin h_req <= 1'b0; hm_busy <= 1'b0; end
        else begin
            if (hm_go) begin h_req <= 1'b1; hm_busy <= 1'b1; hw_k <= 3'd0; hr_k <= 3'd0; end
            if (s_ack[2]) h_req <= 1'b0;
            if (s_done[2]) hm_busy <= 1'b0;
            if (s_wr_next[2]) hw_k <= hw_k + 3'd1;
            if (s_rd_valid[2]) hr_k <= hr_k + 3'd1;
        end
    end
    reg hm_we_r; reg [20:0] hm_addr_r;
    always @(posedge clk) if (hm_go) begin hm_we_r <= hm_we; hm_addr_r <= hm_addr; end
    assign s_req[2] = h_req; assign s_we[2] = hm_we_r; assign s_addr[2] = {hm_addr_r[20:3], 3'b000};
    assign s_nb[2] = 6'd1; assign s_wdata[2] = h_wd;
    sdram_ctrl #(.INIT_CYC(SD_INIT), .HALF(HALF)) sdc (.clk(clk), .reset(btn_reset), .req(m_req), .we(m_we), .addr(m_addr), .nb(m_nb),
`ifdef TG_BIG
        .ack(m_ack), .wr_next(m_wr_next), .wdata(m_wdata), .rd_valid(m_rd_valid), .rdata(m_rdata), .done(m_done), .ready(),
        .sd_clk(sd_clk), .sd_cke(sd_cke), .sd_cs_n(sd_cs_n), .sd_ras_n(sd_ras_n), .sd_cas_n(sd_cas_n), .sd_we_n(sd_we_n),
        .sd_addr(sd_addr), .sd_ba(sd_ba), .sd_dqm(sd_dqm), .sd_dq_out(sd_dq_out), .sd_dq_oe(sd_dq_oe), .sd_dq_in(sd_dq_in));
`else
        .ack(m_ack), .wr_next(m_wr_next), .wdata(m_wdata), .wskip(dm_skip), .rd_valid(m_rd_valid), .rdata(m_rdata), .done(m_done), .ready(),
        .sd_clk(sd_clk), .sd_cke(sd_cke), .sd_cs_n(sd_cs_n), .sd_ras_n(sd_ras_n), .sd_cas_n(sd_cas_n), .sd_we_n(sd_we_n),
        .sd_addr(sd_addr), .sd_ba(sd_ba), .sd_dqm(sd_dqm), .sd_dq_out(sd_dq_out), .sd_dq_oe(sd_dq_oe), .sd_dq_oen(sd_dq_oen), .sd_dq_in(sd_dq_in));
`endif
    wire sc_req;
    assign s_req[0] = sc_req;
    assign s_wdata[0] = 32'd0;
`ifdef TG_BIG
    fb_scan #(.FB_W(FB_W), .FB_H(FB_H)) scan (.clk(clk), .reset(btn_reset), .base(21'd0),
`else
    fb_scan #(.TILE(TILE), .FB_W(FB_W), .FB_H(FB_H)) scan (.clk(clk), .reset(btn_reset), .wide(wide), .base({flip, 16'd0}), .shown(shown), .field(field),
`endif
        .m_req(sc_req), .m_we(s_we[0]), .m_addr(s_addr[0]), .m_nb(s_nb[0]), .m_ack(s_ack[0]),
        .m_rd_valid(s_rd_valid[0]), .m_rdata(m_rdata), .m_done(s_done[0]),
        .pclk(pclk), .preset(preset), .fb_x(fb_x), .fb_y(fb_y), .row_start(row_start),
        .frame_start(frame_start), .fb_rdata(fb_d));

    gpu #(
        .NUM_CORES(1), .WARPS_PER_CORE(WARPS_PER_CORE), .PIPELINE(1), .ICACHE(1), .WIDE(1),
`ifdef TG_BIG
        .FP_LANES(FP_LANES), .FP32(FP32), .HAS_DIV(HAS_DIV), .RCP(RCP), .CSCALE(0), .ATTR(ATTR), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .LIT(LIT), .TEXUP(0), .HALF(HALF), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .SBX(SBX), .SMH(1), .FP16(FP16), .FPRF(FPRF), .WRD(WRD), .RF_BRAM_RS(RF_BRAM_RS), .RF_BRAM_RT(RF_BRAM_RT), .RASTER(1), .LOGIC(LOGIC),
        .ICACHE_LINES(256), .ICFILL(1), .PROGRAM_MEM_ADDR_BITS(10), .DATA_MEM_ADDR_BITS(18), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_DATA_BITS(32),
        .DATA_MEM_NUM_CHANNELS(DCH), .PROGRAM_MEM_NUM_CHANNELS(1), .DATA_MEM_BANKED(BANKED),
        .TEXC(1), .BAND(1), .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .FB_W(FB_W), .FB_H(FB_H)
    ) gpu_instance (
        .clk(clk), .reset(g_reset), .start(ctl_start), .done(g_done),
`else
        .FP_LANES(FP_LANES), .FP32(FP32), .HAS_DIV(HAS_DIV), .RCP(RCP), .CSCALE(0), .ATTR(ATTR), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .LIT(LIT), .TEXUP(0), .HALF(HALF), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .SBX(SBX), .SMH(1), .RCP1(RCP1), .RCPX(RCPX), .STQ(STQ), .PF1(PF1), .QF(QF), .HQB(HQB), .SKIP(SKIP), .SREC(SREC), .FP16(FP16), .FPRF(FPRF), .WRD(WRD), .RF_BRAM_RS(RF_BRAM_RS), .RF_BRAM_RT(RF_BRAM_RT), .RASTER(1), .LOGIC(LOGIC),
        .ICACHE_LINES(I32 ? 512 : 256), .I32(I32), .RF2X(RF2X), .ICFILL(1), .PROGRAM_MEM_ADDR_BITS(10), .DATA_MEM_ADDR_BITS(DAB), .DATA_MEM_DATA_BITS(16), .PROGRAM_MEM_DATA_BITS(IW),
        .DATA_MEM_NUM_CHANNELS(DCH), .PROGRAM_MEM_NUM_CHANNELS(1), .DATA_MEM_BANKED(BANKED),
        .TEXC(1), .TEXQ(TEXQ), .TILE(TILE), .BAND(1), .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS), .FB_W(FB_W), .FB_H(FB_H)
    ) gpu_instance (
        .clk(clk), .clk2(clk2), .rcp_a(rcp_a), .rcp_q(rcp_q), .reset(g_reset), .start(ctl_start), .done(g_done),
`endif
        .device_control_write_enable(dcr_we), .device_control_data(dcr_d),
        .program_mem_read_valid(p_valid), .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_ready), .program_mem_read_data(p_data_a),
        .data_mem_read_valid(d_rvalid), .data_mem_read_address(d_raddr), .data_mem_read_address_q(d_raddr_q),
        .data_mem_read_ready(d_rready), .data_mem_read_data(d_rdata), .data_mem_read_data_hi(d_rdata_hi),
        .data_mem_write_valid(d_wvalid), .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata), .data_mem_write_ready(d_wready),
`ifdef TG_BIG
        .data_mem_write_wide(d_wwide), .data_mem_write_data_hi(d_wdata_hi), .sm_out(sm_out), .sm_rec4(1'b0),
`else
        .data_mem_write_wide(d_wwide), .data_mem_write_data_hi(d_wdata_hi), .sm_out(sm_out), .sm_rec4(rec4 && I32 != 0),
`endif
        .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata),
        .raster_scan_busy(scan_busy), .raster_busy(busy),
        .fb_clk(clk), .fb_raddr('0), .fb_rdata(), .reg_ready(reg_ready),
        .gfx_req(s_req[1]), .gfx_we(s_we[1]), .gfx_addr(s_addr[1]), .gfx_nb(s_nb[1]), .gfx_ack(s_ack[1]),
        .gfx_wr_next(s_wr_next[1]), .gfx_wdata(s_wdata[1]), .gfx_rd_valid(s_rd_valid[1]), .gfx_rdata(m_rdata),
        .gfx_done(s_done[1]),
        .vm_we(vm_we), .vm_a(vm_a), .vm_d(vm_d), .vm_q(vm_q), .vm_we2(vm_we2), .vm_a2(vm_a2), .vm_d2(vm_d2), .vm_q2(vm_q2)
    );
endmodule
