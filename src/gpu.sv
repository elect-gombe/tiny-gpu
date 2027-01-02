`default_nettype none
`timescale 1ns/1ns

// GPU
// > Built to use an external async memory with multi-channel read/write
// > Assumes that the program is loaded into program memory, data into data memory, and threads into
//   the device control register before the start signal is triggered
// > Has memory controllers to interface between external memory and its multiple cores
// > Configurable number of cores and thread capacity per core
module gpu #(
    parameter BLK = 0,                       // threads of a launch's block (0: all lanes)
    parameter MA = 21,             // bits of a memory address (32-bit words): 21: 8 MB, 26: 256 MB
    parameter DATA_MEM_ADDR_BITS = 8,        // Number of bits in data memory address (256 rows)
    parameter DATA_MEM_DATA_BITS = 8,        // Number of bits in data memory value (8 bit data)
    parameter DATA_MEM_NUM_CHANNELS = 4,     // Number of concurrent channels for sending requests to data memory
    parameter PROGRAM_MEM_ADDR_BITS = 8,     // Number of bits in program memory address (256 rows)
    parameter PROGRAM_MEM_DATA_BITS = 16,    // Number of bits in program memory value (16 bit instruction)
    parameter RB = 5,                        // register number bits of core_pipe_wide
    parameter PROGRAM_MEM_NUM_CHANNELS = 1,  // Number of concurrent channels for sending requests to program memory
    parameter NUM_CORES = 2,                 // Number of cores to include in this GPU
    parameter THREADS_PER_BLOCK = 4,         // Number of threads to handle per block (determines the compute resources of each core)
    parameter WARPS_PER_CORE = 1,            // Blocks (warps) each core holds at once; they share the core's ALUs
    parameter PIPELINE = 0,                  // 1: use the 4-stage barrel pipeline core (core_pipe.sv)
    parameter ICACHE = 0,                    // 1 (with PIPELINE): shared instruction cache per core
    parameter WIDE = 0,                      // 1 (with PIPELINE): core_pipe_wide.sv; set DATA_MEM_DATA_BITS=16, PROGRAM_MEM_DATA_BITS=32
    parameter FP_LANES = 0,                  // with WIDE: FP16 / FP32-18 lanes per core (0 = no FP)
    parameter FP32 = 1,                      // with FP_LANES: FP32-18 in register pairs as well as FP16
    parameter HAS_DIV = 1,                   // with WIDE: 0 drops the single-cycle integer divider
    parameter RASTER = 0,                    // with WIDE, ICACHE, NUM_CORES = 1: raster unit (raster.sv), TEX / EMIT
    parameter LOGIC = 0,                     // with WIDE: AND / OR / SHL / SHR
    parameter RCP = 1,                       // with FP_LANES: FRCP
    parameter I32 = 0,                       // core_pipe_wide: 32-bit integer registers
    parameter DUAL = 0,                      // core_pipe_wide
    parameter LEAN = 0,                      // core_pipe_wide: RCP1, DSP1
    parameter RF2X = 0,                      // core_pipe_wide: register files on clk2 (twice clk)
    parameter ICK = 0,                       // core_pipe_wide: the instruction cache may stay over a reset (ic_keep)
    parameter ICACHE_LINES = 64,             // instruction cache lines (one instruction each)
    parameter ICFILL = 0,                    // core_pipe_wide: 8-word instruction refills (program memory in SDRAM)
    parameter FB_W = 128,                    // with RASTER: colour / Z buffer size
    parameter FB_H = 96,
    parameter TEX_INIT = "",                 // with RASTER: optional texture init file
    parameter DATA_MEM_BANKED = 0,           // 1: LSU j uses data channel j % channels (controller_banked.sv)
    parameter SHARED_LSU = 1,                // with WIDE + PIPELINE: THREADS_PER_BLOCK LSUs per core, shared by its warps
    parameter TEXC = 0,                      // with RASTER: texture in SDRAM behind a cache (gfx_* port)
    parameter TILE = 0,                      // with XM, BAND: 64 x 64 tiles (raster_x.sv)
    parameter BAND = 0,                      // with RASTER: band rendering, frame in SDRAM (FB_W x FB_H up to 1023)
    parameter BHB = 3,                       // with BAND: log2 band height
    parameter PP = 1,                        // with BAND: two band buffers
    parameter TCTS = 2,                      // with TEXC: log2 texture tile side
    parameter TCWAYS = 1,                    // with TEXC: texture cache ways
    parameter TEXQ = 1,                      // with TEXC: texture requests at once (1 to 3): gtexi gains nothing from more (docs/speed.md 37)
    parameter CSCALE = 1,                    // with LOGIC: 0 drops CSCALE
    parameter RF_BRAM_RS = 0,                // with WIDE + FP32: rs register read port in BSRAM
    parameter RF_BRAM_RT = 0,                // with WIDE + FP32: rt read port in BSRAM for this many warps
    parameter FP_IREG = 1,                   // FP unit input register (0: one cycle less, longer paths)
    parameter FP_FPIPE = 2,                  // alu32f PIPE (1: one cycle less)
    parameter PF1 = 0, parameter QF = 2, parameter HQB = 5, parameter SKIP = 1, parameter SREC = 0,      // raster
    parameter RCP1 = 0,                      // core_pipe_wide: one reciprocal unit
    parameter STQ = 0,                       // core_pipe_wide: every memory op through the LSU's first register
    parameter SMF = 0,                       // core_pipe_wide
    parameter SMH = 0,                       // core_pipe_wide: sm_out holds back a warp that is too far ahead in the shared memory
    parameter SB = 0,                        // core_pipe_wide scoreboard
    parameter SBX = 0,
    parameter FP16 = 1,
    parameter FPRF = 0,
    parameter WRD = 0,                       // data_mem_read_data_hi: the odd word of an even address (core_pipe_wide)
    parameter CWARPS = 4,                    // most warps a kernel runs on (the others only draw): the shared memory's slots do for 5
    parameter HASCMP = 1,                    // 0: no FCMP
    parameter PAIRS = 0,                     // 1: triangle records of two triangles (band_ctl)
    parameter P2L = 0, parameter P2S = 0, parameter FM3 = 0, parameter P4H = 0, parameter WKP = 0, parameter BRV = 0, parameter QMG = 0, parameter P4 = 0, parameter AHD = 2,    // core_pipe_wide: LD2, ST2
    parameter PXG = 1, parameter CVG = 1,    // core_pipe_wide: lanes that share a pixel unit, a converter
    parameter FALL = 0,                      // core_pipe_wide: F registers of 32 bits
    parameter NB = 0, parameter NS = 2,      // core_pipe_wide: the data cache goes on during misses (dcache_dp.sv)
    parameter WQ = 8,                        // raster_x: quads the walker looks at in a cycle
    parameter BLD = 0,                       // raster_x: see-through triangles
    parameter XM = 0,                        // 1: raster_x with DDR3 ports (gx_*)
    parameter CORES = 1, parameter CORE = 0, // XM: the bands this one draws
    parameter LIT = 0,                       // PAIRS: 1: a fourth plane, the light at the vertices (band_ctl)
    parameter FMA = 0,                       // with FP_LANES, RASTER, ATTR = 0: FMA with a triangle constant
    parameter HALF = 0,                      // the SDRAM runs at half of clk (its answers take longer: band_ctl asks earlier)
    parameter TEXUP = 1,                     // TEXC: 0 no texture upload through the raster registers
    parameter SUBMIT = 1,                    // BAND: 0 no host triangle submit (records from a GPU program)
    parameter RCPX = 0,                      // RCP1: its table is outside (rcp_a, rcp_q), core 0's
    parameter ATTR = 1                       // with RASTER: 1 the scanner interpolates z / u / v; 0 the shader
                                             // computes them from triangle constants (LDC)
) (
    input wire clk,
    input wire reset,
    input wire clk2,                         // RF2X
    output wire [6:0] rcp_a, input wire [9:0] rcp_q,    // RCPX
    input wire ic_keep, input wire ic_ctx,   // ICK
    input wire [3:0] ic_id, input wire [3:0] grp, input wire pt_we, input wire [1:0] pt_f, input wire [3:0] pt_i, input wire [31:0] pt_d, output wire sw_req, output wire sw_rdy, output wire [3:0] sw_p, input wire sw_done,      // groups of passes (raster_x.sv)

    // Kernel Execution
    input wire start,
    output wire done,

    // Device Control Register
    input wire device_control_write_enable,
    input wire [9:0] device_control_data,

    // Program Memory
    output wire [PROGRAM_MEM_NUM_CHANNELS-1:0] program_mem_read_valid,
    output wire [PROGRAM_MEM_ADDR_BITS-1:0] program_mem_read_address [PROGRAM_MEM_NUM_CHANNELS-1:0],
    input wire [PROGRAM_MEM_NUM_CHANNELS-1:0] program_mem_read_ready,
    input wire [PROGRAM_MEM_DATA_BITS-1:0] program_mem_read_data [PROGRAM_MEM_NUM_CHANNELS-1:0],

    // Data Memory
    output wire [DATA_MEM_NUM_CHANNELS-1:0] data_mem_read_valid,
    output wire [DATA_MEM_ADDR_BITS-1:0] data_mem_read_address [DATA_MEM_NUM_CHANNELS-1:0],
    input wire [DATA_MEM_NUM_CHANNELS-1:0] data_mem_read_ready,
    input wire [DATA_MEM_DATA_BITS-1:0] data_mem_read_data [DATA_MEM_NUM_CHANNELS-1:0],
    input wire [DATA_MEM_DATA_BITS-1:0] data_mem_read_data_hi [DATA_MEM_NUM_CHANNELS-1:0],
    output wire [DATA_MEM_NUM_CHANNELS-1:0] data_mem_write_valid,
    output wire [DATA_MEM_ADDR_BITS-1:0] data_mem_write_address [DATA_MEM_NUM_CHANNELS-1:0],
    output wire [DATA_MEM_DATA_BITS-1:0] data_mem_write_data [DATA_MEM_NUM_CHANNELS-1:0],
    output wire [DATA_MEM_NUM_CHANNELS-1:0] data_mem_write_wide,                            // WRD
    output wire [DATA_MEM_DATA_BITS-1:0] data_mem_write_data_hi [DATA_MEM_NUM_CHANNELS-1:0],
    input wire [((P4 % 2 != 0) ? 96 : 32)-1:0] dm_q2, input wire [DATA_MEM_NUM_CHANNELS-1:0] dm_sl, output wire [((P4 % 4 != 0 && P4 < 4) ? 96 : 32)-1:0] dm_w2, output wire [((P4 != 0) ? 4 : 1)-1:0] dm_p2,      // P2L, P2S
    input wire [DATA_MEM_NUM_CHANNELS-1:0] dm_rm, input wire [((NB > 0) ? NB : 1)-1:0] dm_rm_id, input wire dm_rm_sp, input wire [((NB > 0) ? NB : 1)-1:0] dm_busy, output wire dm_hv, output wire [5:0] dm_h, output wire [DATA_MEM_ADDR_BITS+21:0] dm_nx,      // NB: dcache_dp.sv
    output wire [3*DATA_MEM_NUM_CHANNELS-1:0] data_mem_pre,                                  // core_pipe_wide.sv (one core)
    output wire [DATA_MEM_ADDR_BITS-1:0] data_mem_read_address_q [DATA_MEM_NUM_CHANNELS-1:0],   // WIDE + MEMQ: from a register, good from a read's second cycle on
    input wire [DATA_MEM_NUM_CHANNELS-1:0] data_mem_write_ready,
    input wire [2:0] sm_out,                                                                // SMH
    input wire split = 1'b0,                 // dispatch: every other block only
    input wire sm_rec4,                                                                     // dispatch: records of four slots

    // Raster unit (RASTER = 1): host registers, status, colour buffer read-back
    input wire reg_we,
    input wire [4:0] reg_addr,
    input wire [31:0] reg_wdata,
    output wire raster_scan_busy,
    output wire raster_busy,
    input wire fb_clk,                       // clock of the colour buffer read port
    input wire [$clog2(FB_W*FB_H)-1:0] fb_raddr,
    output wire [15:0] fb_rdata,
    output wire reg_ready,                   // the host may write a register
    // SDRAM client port of the raster unit (TEXC = 1), see sdram_ctrl.sv
    output wire gfx_req,
    output wire gfx_we,
    output wire [MA-1:0] gfx_addr,
    output wire [5:0] gfx_nb,
    input wire gfx_ack,
    input wire gfx_wr_next,
    output wire [31:0] gfx_wdata,
    input wire gfx_rd_valid,
    input wire [31:0] gfx_rdata,
    input wire gfx_done,
    output wire [5:0] gx_req, output wire [5:0] gx_we, output wire [MA-1:0] gx_addr [5:0], output wire [5:0] gx_nb [5:0], output wire [31:0] gx_wdata, output wire [31:0] gx_wdata2,
    input wire [5:0] gx_ack, input wire gx_wr_next, input wire gx_wr_next2, input wire [5:0] gx_rd_valid, input wire [127:0] gx_rdata [5:0], input wire [5:0] gx_done,

    // TEXC: the texture cache's data memory for the host's data memory while kernels run (raster.sv vm_*)
    input wire vm_we = 1'b0,
    input wire [11:0] vm_a = 12'd0,
    input wire [15:0] vm_d = 16'd0,
    output wire [15:0] vm_q,
    input wire vm_we2 = 1'b0,
    input wire [11:0] vm_a2 = 12'd0,
    input wire [15:0] vm_d2 = 16'd0,
    output wire [15:0] vm_q2
);
    // Control
    wire [9:0] thread_count;

    // Compute Core State
    // One dispatch slot per warp: slot = core * WARPS_PER_CORE + warp
    localparam NUM_SLOTS = NUM_CORES * WARPS_PER_CORE;
    reg [NUM_SLOTS-1:0] core_start;
    reg [NUM_SLOTS-1:0] core_reset;
    reg [NUM_SLOTS-1:0] core_done;
    reg [7:0] core_block_id [NUM_SLOTS-1:0];
    reg [$clog2(THREADS_PER_BLOCK):0] core_thread_count [NUM_SLOTS-1:0];

    // LSU <> Data Memory Controller Channels
    localparam NUM_LSUS = NUM_SLOTS * THREADS_PER_BLOCK;
    // shared LSUs on one core with one channel per lane: lane l drives channel l directly,
    // with no controller and no register stage in between
    localparam SHL = SHARED_LSU && WIDE && PIPELINE;
    localparam DIRECT = SHL && (NUM_CORES == 1) && (DATA_MEM_NUM_CHANNELS == THREADS_PER_BLOCK);
    reg [NUM_LSUS-1:0] lsu_read_valid;
    reg [DATA_MEM_ADDR_BITS-1:0] lsu_read_address [NUM_LSUS-1:0];
    reg [NUM_LSUS-1:0] lsu_read_ready;
    reg [DATA_MEM_DATA_BITS-1:0] lsu_read_data [NUM_LSUS-1:0];
    reg [NUM_LSUS-1:0] lsu_write_valid;
    reg [DATA_MEM_ADDR_BITS-1:0] lsu_write_address [NUM_LSUS-1:0];
    reg [DATA_MEM_DATA_BITS-1:0] lsu_write_data [NUM_LSUS-1:0];
    reg [NUM_LSUS-1:0] lsu_write_ready;

    // Fetcher <> Program Memory Controller Channels
    localparam NUM_FETCHERS = NUM_SLOTS;
    reg [NUM_FETCHERS-1:0] fetcher_read_valid;
    reg [PROGRAM_MEM_ADDR_BITS-1:0] fetcher_read_address [NUM_FETCHERS-1:0];
    reg [NUM_FETCHERS-1:0] fetcher_read_ready;
    reg [PROGRAM_MEM_DATA_BITS-1:0] fetcher_read_data [NUM_FETCHERS-1:0];
    
    // Device Control Register
    dcr dcr_instance (
        .clk(clk),
        .reset(reset),

        .device_control_write_enable(device_control_write_enable),
        .device_control_data(device_control_data),
        .thread_count(thread_count)
    );

    // Data Memory Controller
    generate if (DIRECT) begin : ddirect
        // driven from cores[0] below
    end else if (DATA_MEM_BANKED) begin : dbank
        controller_banked #(
            .ADDR_BITS(DATA_MEM_ADDR_BITS),
            .DATA_BITS(DATA_MEM_DATA_BITS),
            .NUM_CONSUMERS(NUM_LSUS),
            .NUM_CHANNELS(DATA_MEM_NUM_CHANNELS)
        ) data_memory_controller (
            .clk(clk),
            .reset(reset),

            .consumer_read_valid(lsu_read_valid),
            .consumer_read_address(lsu_read_address),
            .consumer_read_ready(lsu_read_ready),
            .consumer_read_data(lsu_read_data),
            .consumer_write_valid(lsu_write_valid),
            .consumer_write_address(lsu_write_address),
            .consumer_write_data(lsu_write_data),
            .consumer_write_ready(lsu_write_ready),

            .mem_read_valid(data_mem_read_valid),
            .mem_read_address(data_mem_read_address),
            .mem_read_ready(data_mem_read_ready),
            .mem_read_data(data_mem_read_data),
            .mem_write_valid(data_mem_write_valid),
            .mem_write_address(data_mem_write_address),
            .mem_write_data(data_mem_write_data),
            .mem_write_ready(data_mem_write_ready)
        );

    end else begin : dfull
        controller #(
            .ADDR_BITS(DATA_MEM_ADDR_BITS),
            .DATA_BITS(DATA_MEM_DATA_BITS),
            .NUM_CONSUMERS(NUM_LSUS),
            .NUM_CHANNELS(DATA_MEM_NUM_CHANNELS)
        ) data_memory_controller (
            .clk(clk),
            .reset(reset),

            .consumer_read_valid(lsu_read_valid),
            .consumer_read_address(lsu_read_address),
            .consumer_read_ready(lsu_read_ready),
            .consumer_read_data(lsu_read_data),
            .consumer_write_valid(lsu_write_valid),
            .consumer_write_address(lsu_write_address),
            .consumer_write_data(lsu_write_data),
            .consumer_write_ready(lsu_write_ready),

            .mem_read_valid(data_mem_read_valid),
            .mem_read_address(data_mem_read_address),
            .mem_read_ready(data_mem_read_ready),
            .mem_read_data(data_mem_read_data),
            .mem_write_valid(data_mem_write_valid),
            .mem_write_address(data_mem_write_address),
            .mem_write_data(data_mem_write_data),
            .mem_write_ready(data_mem_write_ready)
        );

    end endgenerate

    // Program Memory Controller. With the shared instruction cache on one core only its refill
    // (fetcher port 0) reads program memory, so that port goes straight to channel 0.
    localparam PDIRECT = ICACHE && WIDE && PIPELINE && (NUM_CORES == 1) && (PROGRAM_MEM_NUM_CHANNELS == 1);
    generate if (PDIRECT) begin : pdirect
        assign program_mem_read_valid[0] = fetcher_read_valid[0];
        assign program_mem_read_address[0] = fetcher_read_address[0];
        for (genvar f = 0; f < NUM_FETCHERS; f = f + 1) begin : fr
            if (f == 0) begin : p0
                assign fetcher_read_ready[f] = program_mem_read_ready[0];
                assign fetcher_read_data[f] = program_mem_read_data[0];
            end else begin : pn
                assign fetcher_read_ready[f] = 1'b0;
                assign fetcher_read_data[f] = '0;
            end
        end
    end else begin : pctrl
    controller #(
        .ADDR_BITS(PROGRAM_MEM_ADDR_BITS),
        .DATA_BITS(PROGRAM_MEM_DATA_BITS),
        .NUM_CONSUMERS(NUM_FETCHERS),
        .NUM_CHANNELS(PROGRAM_MEM_NUM_CHANNELS),
        .WRITE_ENABLE(0)
    ) program_memory_controller (
        .clk(clk),
        .reset(reset),

        .consumer_read_valid(fetcher_read_valid),
        .consumer_read_address(fetcher_read_address),
        .consumer_read_ready(fetcher_read_ready),
        .consumer_read_data(fetcher_read_data),

        .mem_read_valid(program_mem_read_valid),
        .mem_read_address(program_mem_read_address),
        .mem_read_ready(program_mem_read_ready),
        .mem_read_data(program_mem_read_data)
    );
    end endgenerate

    // Dispatcher
    dispatch #(
        .NUM_CORES(NUM_SLOTS),
        .USE((CWARPS != 0 && CWARPS < NUM_SLOTS) ? CWARPS : NUM_SLOTS),
        .THREADS_PER_BLOCK(THREADS_PER_BLOCK), .BLK(BLK != 0 ? BLK : THREADS_PER_BLOCK), .PART(CORE)
    ) dispatch_instance (
        .split(split),
        .clk(clk),
        .reset(reset),
        .start(start),
        .sm_out(sm_out), .sm_rec4(sm_rec4),
        .thread_count(thread_count),
        .core_done(core_done),
        .core_start(core_start),
        .core_reset(core_reset),
        .core_block_id(core_block_id),
        .core_thread_count(core_thread_count),
        .done(done)
    );

    // Compute Cores
    genvar i;
    generate
        for (i = 0; i < NUM_CORES; i = i + 1) begin : cores
            localparam W = WARPS_PER_CORE;
            localparam CL = WARPS_PER_CORE * THREADS_PER_BLOCK; // LSUs in this core

            reg [CL-1:0] core_lsu_read_valid;
            reg [DATA_MEM_ADDR_BITS-1:0] core_lsu_read_address [CL-1:0];
            reg [CL-1:0] core_lsu_read_ready;
            reg [DATA_MEM_DATA_BITS-1:0] core_lsu_read_data [CL-1:0];
            reg [CL-1:0] core_lsu_write_valid;
            reg [DATA_MEM_ADDR_BITS-1:0] core_lsu_write_address [CL-1:0];
            reg [DATA_MEM_DATA_BITS-1:0] core_lsu_write_data [CL-1:0];
            reg [CL-1:0] core_lsu_write_ready;
            wire [DATA_MEM_DATA_BITS-1:0] core_rd_hi [THREADS_PER_BLOCK-1:0];
            wire [THREADS_PER_BLOCK-1:0] core_ww;
            wire [DATA_MEM_DATA_BITS-1:0] core_wd_hi [THREADS_PER_BLOCK-1:0];
            wire [DATA_MEM_ADDR_BITS-1:0] core_ra_q [THREADS_PER_BLOCK-1:0];
            wire [3*THREADS_PER_BLOCK-1:0] core_pre;
            if (i == 0) begin : pre assign data_mem_pre = (3*DATA_MEM_NUM_CHANNELS)'(core_pre); end
            for (genvar j = 0; j < DATA_MEM_NUM_CHANNELS; j = j + 1) begin : wwo
                if (i == 0) begin : c0
                    assign data_mem_write_wide[j] = (WRD && j < THREADS_PER_BLOCK) ? core_ww[j % THREADS_PER_BLOCK] : 1'b0;
                    assign data_mem_read_address_q[j] = (WRD && j < THREADS_PER_BLOCK) ? core_ra_q[j % THREADS_PER_BLOCK] : '0;
                    assign data_mem_write_data_hi[j] = (WRD && j < THREADS_PER_BLOCK) ? core_wd_hi[j % THREADS_PER_BLOCK] : '0;
                end
            end
            for (genvar j = 0; j < THREADS_PER_BLOCK; j = j + 1) begin : rdhi
                assign core_rd_hi[j] = (WRD && j < DATA_MEM_NUM_CHANNELS) ? data_mem_read_data_hi[j % DATA_MEM_NUM_CHANNELS] : '0;
            end

            wire [W-1:0] warp_reset;
            wire [W-1:0] warp_start;
            wire [W-1:0] warp_done;
            wire [7:0] warp_block_id [W-1:0];
            wire [$clog2(THREADS_PER_BLOCK):0] warp_thread_count [W-1:0];
            wire [W-1:0] warp_fetch_valid;
            wire [PROGRAM_MEM_ADDR_BITS-1:0] warp_fetch_address [W-1:0];
            wire [W-1:0] warp_fetch_ready;
            wire [PROGRAM_MEM_DATA_BITS-1:0] warp_fetch_data [W-1:0];

            // raster unit (core 0 only)
            localparam RA = RASTER && WIDE && PIPELINE && (i == 0);
            localparam WBI = (W > 1) ? $clog2(W) : 1;
            localparam TAB = 12;
            wire r_mode;
            wire [W-1:0] r_reset, r_start, r_pl_we;
            wire [9:0] r_pc [W-1:0]; wire [$clog2(THREADS_PER_BLOCK):0] r_th [W-1:0];
            if (!(RA && XM)) begin : rth for (genvar q = 0; q < W; q = q + 1) begin : w assign r_th[q] = THREADS_PER_BLOCK; end end
            wire [9:0] warp_reset_pc [W-1:0];
            wire [RB-1:0] r_pl_ra;
            wire [DATA_MEM_DATA_BITS-1:0] r_pl_d [THREADS_PER_BLOCK-1:0];
            wire [DATA_MEM_DATA_BITS-1:0] r_pl_d_hi [THREADS_PER_BLOCK-1:0];
            wire r_pl_wide;
            wire [TAB-1:0] r_tex_addr_a, r_tex_addr_b;
            wire [DATA_MEM_DATA_BITS-1:0] r_tex_data_a, r_tex_data_b;
            wire [1:0] r_pl_nx; wire r_tq_valid, r_tq_pop, r_tr_valid, r_tr_ready, r_pl_ok; wire [(THREADS_PER_BLOCK+3)/4-1:0] r_tr_v2;
            wire [WBI-1:0] r_tq_w, r_tr_w;
            wire [RB-1:0] r_tq_rd, r_tr_rd;
            wire [15:0] r_tq_a [THREADS_PER_BLOCK-1:0]; wire r_tq_l; wire [7:0] r_tq_f [THREADS_PER_BLOCK-1:0]; wire [(THREADS_PER_BLOCK+3)/4-1:0] r_tq_lf; wire [31:0] r_tq_x [THREADS_PER_BLOCK-1:0];     // (TEX.L: raster_x only)
            wire [DATA_MEM_DATA_BITS-1:0] r_tr_d [THREADS_PER_BLOCK-1:0];
            wire r_emit_valid, r_emit_ok, r_emit_pre;
            wire [W-1:0] r_emit_okw; wire [5:0] r_emit_a [THREADS_PER_BLOCK-1:0];
            if (!(RA && XM)) begin : eokw assign r_emit_okw = '1; end
            wire [WBI-1:0] r_emit_pre_w;
            wire [WBI-1:0] r_emit_w;
            wire [DATA_MEM_DATA_BITS-1:0] r_emit_color [THREADS_PER_BLOCK-1:0];
            wire [DATA_MEM_DATA_BITS-1:0] r_emit_z [THREADS_PER_BLOCK-1:0];
            localparam TG = (THREADS_PER_BLOCK + 3) / 4;
            localparam CM2X = (RF2X == 2) && !XM && !ATTR && FPRF && (FMA != 0) && FP_IREG == 0;       // raster.sv
            wire [6:0] rcp_ai;
            if (i == 0) begin : rcpo assign rcp_a = rcp_ai; end
            wire r_c_t16; wire [1:0] r_c_ty [TG-1:0];
            wire [10:0] r_c_raddr [TG-1:0]; wire [31:0] r_c_q [TG-1:0], r_c2_q [TG-1:0];
            wire r_pf_we; wire [RB-1:0] r_pf_a; wire [31:0] r_pf_d [THREADS_PER_BLOCK-1:0];
            if (RA && XM) begin : rast
                assign gfx_req = 1'b0; assign gfx_we = 1'b0; assign gfx_addr = MA'(0); assign gfx_nb = 6'd1; assign gfx_wdata = 32'd0; assign vm_q = 16'd0; assign vm_q2 = 16'd0;
                raster_x #(.QMG(QMG), .MA(MA), .WQ(WQ), .BLD(BLD), .RNB(RB), .CORES(CORES), .CORE(CORE), .WARPS(W), .T(THREADS_PER_BLOCK), .D(DATA_MEM_DATA_BITS),
                         .FB_W(FB_W), .FB_H(FB_H), .TEX_AB(TAB), .TEX_INIT(TEX_INIT),
                         .PAIR((FP_LANES > 0) && FP32 && !FPRF), .TEXC(TEXC), .TILE(TILE), .BAND(BAND), .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS),
                         .EW(BAND ? (ATTR ? 28 : 24) : 26), .ATTR(ATTR), .TEXUP(TEXUP), .HALF(HALF), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .SREC(SREC), .FPIN(FPRF && (FMA != 0) && !ATTR)) raster_instance (
                    .clk(clk), .clk2(clk2), .reset(reset),
                    .grp(grp), .pt_we(pt_we), .pt_f(pt_f), .pt_i(pt_i), .pt_d(pt_d), .sw_req(sw_req), .sw_rdy(sw_rdy), .sw_p(sw_p), .sw_done(sw_done),
                    .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata),
                    .raster_mode(r_mode), .scan_busy(raster_scan_busy), .busy(raster_busy),
                    .warp_reset(r_reset), .warp_threads(r_th), .warp_start(r_start), .warp_pc(r_pc), .warp_done(warp_done),
                    .preload_we(r_pl_we), .preload_ra(r_pl_ra), .preload_d(r_pl_d),
                    .preload_wide(r_pl_wide), .preload_d_hi(r_pl_d_hi), .preload_nx(r_pl_nx), .preload_ok(r_pl_ok),
                    .tex_raddr_a(r_tex_addr_a), .tex_raddr_b(r_tex_addr_b),
                    .tex_rdata_a(r_tex_data_a), .tex_rdata_b(r_tex_data_b),
                    .tq_valid(r_tq_valid), .tq_w(r_tq_w), .tq_rd(r_tq_rd), .tq_a(r_tq_a), .tq_l(r_tq_l), .tq_f(r_tq_f), .tq_lf(r_tq_lf), .tq_x(r_tq_x), .tq_pop(r_tq_pop),
                    .tr_valid(r_tr_valid), .tr_v2(r_tr_v2), .tr_w(r_tr_w), .tr_rd(r_tr_rd), .tr_d(r_tr_d), .tr_ready(r_tr_ready),
                    .x_req(gx_req), .x_we(gx_we), .x_addr(gx_addr), .x_nb(gx_nb), .x_wdata(gx_wdata), .x_wdata2(gx_wdata2), .x_ack(gx_ack), .x_wr_next(gx_wr_next), .x_wr_next2(gx_wr_next2),
                    .x_rd_valid(gx_rd_valid), .x_rdata(gx_rdata), .x_done(gx_done), .reg_ready(reg_ready),
                    .emit_pre(r_emit_pre), .emit_pre_w(r_emit_pre_w),
                    .emit_valid(r_emit_valid), .emit_w(r_emit_w), .emit_color(r_emit_color),
                    .emit_z(r_emit_z), .emit_ok(r_emit_ok), .emit_okw(r_emit_okw), .emit_a(r_emit_a),
                    .fb_clk(fb_clk), .fb_raddr(fb_raddr), .fb_rdata(fb_rdata),
                    .c_ty(r_c_ty), .c_t16(r_c_t16), .c_raddr(r_c_raddr), .c_q(r_c_q), .c2_q(r_c2_q), .preload_f_we(r_pf_we), .preload_fa(r_pf_a), .preload_fd(r_pf_d));
            end else if (RA) begin : rast
                assign gx_req = 6'd0; assign gx_we = 6'd0; assign gx_wdata = 32'd0; assign gx_wdata2 = 32'd0;
                for (genvar q = 0; q < 6; q = q + 1) begin : gz assign gx_addr[q] = MA'(0); assign gx_nb[q] = 6'd1; end
                assign r_tr_v2 = {((THREADS_PER_BLOCK+3)/4){r_tr_valid}};
                raster #(.MA(MA), .WARPS(W), .T(THREADS_PER_BLOCK), .D(DATA_MEM_DATA_BITS),
                         .FB_W(FB_W), .FB_H(FB_H), .TEX_AB(TAB), .TEX_INIT(TEX_INIT),
                         .PAIR((FP_LANES > 0) && FP32 && !FPRF), .TEXC(TEXC), .TILE(TILE), .BAND(BAND), .BHB(BHB), .PP(PP), .TCTS(TCTS), .TCWAYS(TCWAYS),
                         .EW(BAND ? (ATTR ? 28 : 24) : 26), .ATTR(ATTR), .TEXQ(TEXQ), .TEXUP(TEXUP), .HALF(HALF), .SUBMIT(SUBMIT), .PAIRS(PAIRS), .LIT(LIT), .PF1(PF1), .QF(QF), .HQB(HQB), .SKIP(SKIP), .SREC(SREC), .T28(I32 != 0 && PAIRS != 0 && LIT != 0), .FPIN(FPRF && (FMA != 0) && !ATTR), .CM2X(CM2X)) raster_instance (
                    .clk(clk), .clk2(clk2), .reset(reset),
                    .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata),
                    .raster_mode(r_mode), .scan_busy(raster_scan_busy), .busy(raster_busy),
                    .warp_reset(r_reset), .warp_start(r_start), .warp_pc(r_pc), .warp_done(warp_done),
                    .preload_we(r_pl_we), .preload_ra(r_pl_ra), .preload_d(r_pl_d),
                    .preload_wide(r_pl_wide), .preload_d_hi(r_pl_d_hi), .preload_nx(r_pl_nx), .preload_ok(r_pl_ok),
                    .tex_raddr_a(r_tex_addr_a), .tex_raddr_b(r_tex_addr_b),
                    .tex_rdata_a(r_tex_data_a), .tex_rdata_b(r_tex_data_b),
                    .tq_valid(r_tq_valid), .tq_w(r_tq_w), .tq_rd(r_tq_rd), .tq_a(r_tq_a), .tq_pop(r_tq_pop),
                    .tr_valid(r_tr_valid), .tr_w(r_tr_w), .tr_rd(r_tr_rd), .tr_d(r_tr_d), .tr_ready(r_tr_ready),
                    .m_req(gfx_req), .m_we(gfx_we), .m_addr(gfx_addr), .m_nb(gfx_nb), .m_ack(gfx_ack),
                    .m_wr_next(gfx_wr_next), .m_wdata(gfx_wdata), .m_rd_valid(gfx_rd_valid),
                    .m_rdata(gfx_rdata), .m_done(gfx_done), .reg_ready(reg_ready),
                    .vm_we(vm_we), .vm_a(vm_a), .vm_d(vm_d), .vm_q(vm_q), .vm_we2(vm_we2), .vm_a2(vm_a2), .vm_d2(vm_d2), .vm_q2(vm_q2),
                    .emit_pre(r_emit_pre), .emit_pre_w(r_emit_pre_w),
                    .emit_valid(r_emit_valid), .emit_w(r_emit_w), .emit_color(r_emit_color),
                    .emit_z(r_emit_z), .emit_ok(r_emit_ok),
                    .fb_clk(fb_clk), .fb_raddr(fb_raddr), .fb_rdata(fb_rdata),
                    .c_t16(r_c_t16), .c_raddr({r_c_raddr[0][8:5], r_c_raddr[0][4] | r_c_raddr[0][10], r_c_raddr[0][3:0]}), .c_q(r_c_q[0]), .c2_q(r_c2_q[0]), .preload_f_we(r_pf_we), .preload_fa(r_pf_a), .preload_fd(r_pf_d));
            end else begin : norast
                for (genvar q = 0; q < TG; q = q + 1) begin : cz assign r_c_q[q] = 32'd0; assign r_c2_q[q] = 32'd0; end assign r_pf_we = 1'b0; assign r_pf_a = 5'd0;
                for (genvar gp = 0; gp < THREADS_PER_BLOCK; gp = gp + 1) begin : pfz assign r_pf_d[gp] = 32'd0; end
                assign r_mode = 1'b0;
                assign r_reset = {W{1'b1}};
                assign r_start = {W{1'b0}};
                assign r_pl_we = {W{1'b0}};
                assign r_pl_ra = 5'd0;
                assign r_pl_wide = 1'b0;
                assign r_tex_data_a = '0;
                assign r_tex_data_b = '0;
                assign r_emit_ok = 1'b1;
                assign r_tq_pop = 1'b0;
                assign r_tr_valid = 1'b0; assign r_tr_v2 = '0;
                assign r_tr_w = '0;
                assign r_tr_rd = 5'd0;
                for (genvar q = 0; q < W; q = q + 1) begin : zp
                    assign r_pc[q] = 10'd0;
                end
                for (genvar q = 0; q < THREADS_PER_BLOCK; q = q + 1) begin : z
                    assign r_pl_d[q] = '0;
                    assign r_pl_d_hi[q] = '0;
                    assign r_tr_d[q] = '0;
                end
                if (i == 0) begin : st
                    assign raster_scan_busy = 1'b0;
                    assign raster_busy = 1'b0;
                    assign fb_rdata = 16'd0;
                    assign reg_ready = 1'b1;
                    assign vm_q = 16'd0; assign vm_q2 = 16'd0;
                    assign gfx_req = 1'b0;
                    assign gfx_we = 1'b0;
                    assign gfx_addr = MA'(0);
                    assign gfx_nb = 6'd1;
                    assign gfx_wdata = 32'd0;
                end
            end

            genvar j, k;
            for (k = 0; k < W; k = k + 1) begin : slots
                localparam s = i * W + k;
                assign warp_reset[k] = r_mode ? r_reset[k] : core_reset[s];
                assign warp_reset_pc[k] = r_mode ? r_pc[k] : 10'd0;
                assign warp_start[k] = r_mode ? r_start[k] : core_start[s];
                assign core_done[s] = warp_done[k];
                assign warp_block_id[k] = r_mode ? 8'd0 : core_block_id[s];
                assign warp_thread_count[k] = r_mode ? r_th[k] : core_thread_count[s];
                assign fetcher_read_valid[s] = warp_fetch_valid[k];
                assign fetcher_read_address[s] = warp_fetch_address[k];
                assign warp_fetch_ready[k] = fetcher_read_ready[s];
                assign warp_fetch_data[k] = fetcher_read_data[s];
            end

            if (DIRECT) begin : direct
                for (j = 0; j < CL; j = j + 1) begin : dl
                    if (j < THREADS_PER_BLOCK) begin : ch
                        assign data_mem_read_valid[j] = core_lsu_read_valid[j];
                        assign data_mem_read_address[j] = core_lsu_read_address[j];
                        assign data_mem_write_valid[j] = core_lsu_write_valid[j];
                        assign data_mem_write_address[j] = core_lsu_write_address[j];
                        assign data_mem_write_data[j] = core_lsu_write_data[j];
                        assign core_lsu_read_ready[j] = data_mem_read_ready[j];
                        assign core_lsu_read_data[j] = data_mem_read_data[j];
                        assign core_lsu_write_ready[j] = data_mem_write_ready[j];
                    end else begin : none
                        assign core_lsu_read_ready[j] = 1'b0;
                        assign core_lsu_read_data[j] = '0;
                        assign core_lsu_write_ready[j] = 1'b0;
                    end
                end
            end else
            for (j = 0; j < CL; j = j + 1) begin : lsus
                localparam lsu_index = i * CL + j;
                always @(posedge clk) begin 
                    lsu_read_valid[lsu_index] <= core_lsu_read_valid[j];
                    lsu_read_address[lsu_index] <= core_lsu_read_address[j];

                    lsu_write_valid[lsu_index] <= core_lsu_write_valid[j];
                    lsu_write_address[lsu_index] <= core_lsu_write_address[j];
                    lsu_write_data[lsu_index] <= core_lsu_write_data[j];
                    
                    core_lsu_read_ready[j] <= lsu_read_ready[lsu_index];
                    core_lsu_read_data[j] <= lsu_read_data[lsu_index];
                    core_lsu_write_ready[j] <= lsu_write_ready[lsu_index];
                end
            end

            if (PIPELINE && WIDE) begin : wide
                core_pipe_wide #(
                    .NB(NB), .NS(NS), .P2L(P2L), .P2S(P2S), .FM3(FM3), .P4H(P4H), .WKP(WKP), .BRV(BRV), .P4(P4), .AHD(AHD), .FALL(FALL),
                    .ICACHE(ICACHE),
                    .FP_LANES(FP_LANES),
                    .FP32(FP32),
                    .HAS_DIV(HAS_DIV),
                    .RASTER(RA),
`ifdef TG_BIG
                    .LOGIC(LOGIC), .RCP(RCP), .CSCALE(CSCALE), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .SBX(SBX), .SMH(SMH), .SMF(SMF), .ICFILL(ICFILL), .FP16(FP16), .FPRF(FPRF), .WRD(WRD), .SHLSU(SHL), .RB(RB), .TEXQ(XM ? 1 : TEXQ),
                    .ICK(ICK), .DUAL(DUAL), .PXG(PXG), .CVG(CVG), .RCP1(LEAN), .RCN(8), .SFU(1), .DSP1(LEAN), .RF2X(RF2X), .I32(I32), .MEMQ(!XM),         // (XM: dmem_mb picks its beat from the addresses in the same cycle, so they come from registers)
`else
                    .LOGIC(LOGIC), .RCP(RCP), .CSCALE(CSCALE), .FMA(FMA), .HASCMP(HASCMP), .FP_IREG(FP_IREG), .FP_FPIPE(FP_FPIPE), .SB(SB), .SBX(SBX), .SMH(SMH), .SMF(SMF), .ICFILL(ICFILL), .FP16(FP16), .FPRF(FPRF), .WRD(WRD), .SHLSU(SHL), .RB(RB), .TEXQ(XM ? (THREADS_PER_BLOCK > 8 ? 4 : 8) : TEXQ),
                    .ICK(ICK), .RF2X(RF2X), .CM2X(CM2X), .RCPX(RCPX), .I32(I32), .RCP1(RCP1), .STQ(STQ), .MEMQ(!XM),         // (XM: dmem_mb picks its beat from the addresses in the same cycle, so they come from registers)
`endif
                    .ICACHE_LINES(ICACHE_LINES),
                    .TEX_AB(TAB), .TEXC(TEXC && RA), .RF_BRAM_RS(RF_BRAM_RS), .RF_BRAM_RT(RF_BRAM_RT),
                    .DATA_MEM_ADDR_BITS(DATA_MEM_ADDR_BITS),
                    .DATA_MEM_DATA_BITS(DATA_MEM_DATA_BITS),
                    .PROGRAM_MEM_ADDR_BITS(PROGRAM_MEM_ADDR_BITS),
                    .PROGRAM_MEM_DATA_BITS(PROGRAM_MEM_DATA_BITS),
                    .THREADS_PER_BLOCK(THREADS_PER_BLOCK),
                    .WARPS(W)
                ) core_instance (
                    .clk(clk),
                    .reset(reset),
`ifdef TG_BIG
                    .clk2(clk2), .ic_id(ic_id), .ic_keep(ic_keep), .ic_ctx(ic_ctx),
`else
                    .clk2(clk2), .rcp_a(rcp_ai), .rcp_q(rcp_q), .ic_id(ic_id), .ic_keep(ic_keep), .ic_ctx(ic_ctx),
`endif
                    .r_mode(r_mode),
                    .warp_reset(warp_reset),
                    .reset_pc(warp_reset_pc),
                    .start(warp_start),
                    .done(warp_done),
                    .block_id(warp_block_id),
                    .thread_count(warp_thread_count),
                    
                    .program_mem_read_valid(warp_fetch_valid),
                    .program_mem_read_address(warp_fetch_address),
                    .program_mem_read_ready(warp_fetch_ready),
                    .program_mem_read_data(warp_fetch_data),
    
                    .data_mem_read_valid(core_lsu_read_valid),
                    .data_mem_read_address(core_lsu_read_address),
                    .data_mem_read_ready(core_lsu_read_ready),
                    .data_mem_read_data(core_lsu_read_data),
                    .data_mem_read_data_hi(core_rd_hi),
                    .dm_rm(THREADS_PER_BLOCK'(dm_rm)), .dm_rm_id(dm_rm_id), .dm_rm_sp(dm_rm_sp), .dm_busy(dm_busy), .dm_hv(dm_hv), .dm_h(dm_h), .dm_nx(dm_nx), .dm_q2(dm_q2), .dm_sl(THREADS_PER_BLOCK'(dm_sl)), .dm_w2(dm_w2), .dm_p2(dm_p2),
                    .data_mem_read_address_q(core_ra_q), .data_mem_pre(core_pre), .data_mem_write_wide(core_ww), .data_mem_write_data_hi(core_wd_hi),
                    .data_mem_write_valid(core_lsu_write_valid),
                    .data_mem_write_address(core_lsu_write_address),
                    .data_mem_write_data(core_lsu_write_data),
                    .data_mem_write_ready(core_lsu_write_ready), .sm_out(sm_out),

                    .preload_we(r_pl_we),
                    .preload_ra(r_pl_ra),
                    .preload_d(r_pl_d),
                    .preload_wide(r_pl_wide),
                    .preload_d_hi(r_pl_d_hi),
                    .tex_raddr_a(r_tex_addr_a),
                    .tex_raddr_b(r_tex_addr_b),
                    .tex_rdata_a(r_tex_data_a),
                    .tex_rdata_b(r_tex_data_b),
`ifdef TG_BIG
                    .tq_valid(r_tq_valid), .tq_w(r_tq_w), .tq_rd(r_tq_rd), .tq_a(r_tq_a), .tq_l(r_tq_l), .tq_f(r_tq_f), .tq_lf(r_tq_lf), .tq_x(r_tq_x), .tq_pop(r_tq_pop),
`else
                    .tq_valid(r_tq_valid), .tq_w(r_tq_w), .tq_rd(r_tq_rd), .tq_a(r_tq_a), .tq_pop(r_tq_pop),
`endif
                    .tr_valid(r_tr_valid), .tr_v2(r_tr_v2), .tr_w(r_tr_w), .tr_rd(r_tr_rd), .tr_d(r_tr_d), .tr_ready(r_tr_ready),
                    .preload_nx(r_pl_nx), .preload_ok(r_pl_ok),
                    .emit_pre(r_emit_pre),
                    .emit_pre_w(r_emit_pre_w),
                    .emit_valid(r_emit_valid),
                    .emit_w(r_emit_w),
                    .emit_color(r_emit_color),
                    .emit_z(r_emit_z),
                    .emit_ok(r_emit_ok), .emit_okw(r_emit_okw), .emit_a(r_emit_a),
                    .c_raddr(r_c_raddr), .c_t16(r_c_t16), .c_ty(r_c_ty),
                    .c_q(r_c_q), .c2_q(r_c2_q), .preload_f_we(r_pf_we), .preload_fa(r_pf_a), .preload_fd(r_pf_d)
                );
            end else if (PIPELINE) begin : pipe
                assign r_tr_ready = 1'b1; assign r_pl_ok = 1'b1;
                core_pipe #(
                    .ICACHE(ICACHE),
                    .DATA_MEM_ADDR_BITS(DATA_MEM_ADDR_BITS),
                    .DATA_MEM_DATA_BITS(DATA_MEM_DATA_BITS),
                    .PROGRAM_MEM_ADDR_BITS(PROGRAM_MEM_ADDR_BITS),
                    .PROGRAM_MEM_DATA_BITS(PROGRAM_MEM_DATA_BITS),
                    .THREADS_PER_BLOCK(THREADS_PER_BLOCK),
                    .WARPS(W)
                ) core_instance (
                    .clk(clk),
                    .reset(reset),
                    .warp_reset(warp_reset),
                    .start(warp_start),
                    .done(warp_done),
                    .block_id(warp_block_id),
                    .thread_count(warp_thread_count),
                    
                    .program_mem_read_valid(warp_fetch_valid),
                    .program_mem_read_address(warp_fetch_address),
                    .program_mem_read_ready(warp_fetch_ready),
                    .program_mem_read_data(warp_fetch_data),
    
                    .data_mem_read_valid(core_lsu_read_valid),
                    .data_mem_read_address(core_lsu_read_address),
                    .data_mem_read_ready(core_lsu_read_ready),
                    .data_mem_read_data(core_lsu_read_data),
                    .data_mem_write_valid(core_lsu_write_valid),
                    .data_mem_write_address(core_lsu_write_address),
                    .data_mem_write_data(core_lsu_write_data),
                    .data_mem_write_ready(core_lsu_write_ready)
                );
            end else begin : multi
                assign r_tr_ready = 1'b1; assign r_pl_ok = 1'b1;
                core #(
                    .DATA_MEM_ADDR_BITS(DATA_MEM_ADDR_BITS),
                    .DATA_MEM_DATA_BITS(DATA_MEM_DATA_BITS),
                    .PROGRAM_MEM_ADDR_BITS(PROGRAM_MEM_ADDR_BITS),
                    .PROGRAM_MEM_DATA_BITS(PROGRAM_MEM_DATA_BITS),
                    .THREADS_PER_BLOCK(THREADS_PER_BLOCK),
                    .WARPS(W)
                ) core_instance (
                    .clk(clk),
                    .reset(reset),
                    .warp_reset(warp_reset),
                    .start(warp_start),
                    .done(warp_done),
                    .block_id(warp_block_id),
                    .thread_count(warp_thread_count),
                    
                    .program_mem_read_valid(warp_fetch_valid),
                    .program_mem_read_address(warp_fetch_address),
                    .program_mem_read_ready(warp_fetch_ready),
                    .program_mem_read_data(warp_fetch_data),
    
                    .data_mem_read_valid(core_lsu_read_valid),
                    .data_mem_read_address(core_lsu_read_address),
                    .data_mem_read_ready(core_lsu_read_ready),
                    .data_mem_read_data(core_lsu_read_data),
                    .data_mem_write_valid(core_lsu_write_valid),
                    .data_mem_write_address(core_lsu_write_address),
                    .data_mem_write_data(core_lsu_write_data),
                    .data_mem_write_ready(core_lsu_write_ready)
                );
            end
        end
    endgenerate
endmodule
