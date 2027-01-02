`default_nettype none
`timescale 1ns/1ns

// PIPELINED COMPUTE CORE, WIDE VARIANT: 16-bit data, 32 registers, 32-bit instructions
// > Same pipeline as core_pipe.sv. Differences:
//     - registers and data words are DATA_BITS (16) wide
//     - 32 registers per thread: R0..R28 general, R29 %blockIdx, R30 %blockDim, R31 %threadIdx
//     - register files live in LUT RAM (regfile_lutram.sv), one per thread per warp
//     - instructions are 32 bits: op[31:28] rd[27:23] rs[22:18] rt[17:13];
//       CONST: imm16[15:0]; BRnzp: nzp[27:25] target {[13:12], [7:0]} (absolute; bits 13:12 with a 10-bit PC)
//       CMP rs, rt: n thread 0's rs != rt, z equal, p != and rs < 0 in all threads (a warp may skip what none of its threads needs)
// > FP_LANES > 0: FP16 and FP32-18 instructions run in fp_exec, whose FP_LANES lanes take
//   a warp's threads in T / FP_LANES passes. Like LDR / STR the warp waits and the result
//   is written back when it comes out. Format bit f = ins[12] (0 FP16, 1 FP32-18).
//   FP32-18 values live in a register pair {R(n+1), R(n)}, n even (n <= 26); the
//   register files are split into even / odd banks (regfile_pair.sv) to read a pair at once.
//     0xA FADD rd, rs, rt   0xB FSUB   0xC FMUL   0xD FCMP rs, rt (sets NZP like CMP)
//     0xE FCVT rd, rs, k = ins[11:10]: 0 int16 -> float, 1 float -> int16 (toward zero),
//                                      2 float -> the other format
//   An FP instruction does not issue in the T / FP_LANES - 1 cycles after another one.
//
// > RASTER = 1: opcode 0 is a group, sub-op ins[11:8] (0 = NOP):
//     1 TEX rd, rs, rt   texel at u = rs, v = rt (8.8 texel units, wraps) -> rd of every lane;
//                        a shared, pipelined unit reads two lanes per cycle, the warp waits like LDR
//     2 EMIT rs, rt      colour rs and depth rt of each lane go to the ROP (Z test, framebuffer)
//                        the cycle after EXEC; the ROP takes a quad per cycle, so EMIT finishes
//                        in WB like an ALU instruction (no EMIT issues while emit_ok is low)
//   LOGIC = 1 adds 3 AND, 4 OR, 5 SHL rd, rs, rt (by rt[3:0]), 6 SHR (logical),
//   7 CSCALE rd, rs, rt: each RGB565 channel of rs times rt[5:0] / 32 (rt = 0..32),
//   8 MULHU rd, rs, rt: high half of the unsigned product rs * rt.
//   10 MIN, 11 MAX rd, rs, rt: signed 16-bit.
//   12 SHADE rd, rs, rt: rt < 0: the RGB565 colour rs less 1/4 of red, 1/4 + 1/8 of green and of blue; else rs.
//   EMIT with ins[12] set (EMIT.R) also ends the warp, like a RET after it. RET and EMIT.R
//   mark the warp done as they issue.
//   Fragment warps get their inputs written into their registers before they start
//   (preload port; the raster unit writes R1 x, R2 y, R3 z, R4 u, R5 v).
//
// (original description follows)
// PIPELINED COMPUTE CORE (barrel style)
// > Same ports as core.sv. WARPS blocks live in the core at once.
// > Four stages shared by all warps:
//     ISSUE  pick a warp whose next instruction is in its buffer, decode it
//     READ   read rs / rt of every lane from that warp's register file
//     EXEC   lane ALUs, branch decision; LDR / STR leave here for the LSUs
//     WB     write rd and NZP, update PC
// > Each warp has at most one instruction in flight, and the issue stage
//   rotates between warps. So two back-to-back instructions in the pipeline
//   always belong to different warps: no forwarding and no stall logic.
//   With WARPS >= 4 the pipeline can issue every cycle.
// > Each warp prefetches PC+1 while its instruction is in flight; a taken
//   branch throws the prefetched word away.
// > Loads and stores park the warp until its LSUs finish, then write back
//   directly. Register files are per warp, so that write never collides with WB.
// > Branches use lane 0's NZP (tiny-gpu has no divergence support).
// > ICACHE=1: instead of one fetcher per warp, all warps share a direct-mapped
//   instruction cache with one lookup per cycle (synchronous read, BSRAM-style).
//   A miss refills one word through program port 0; other warps keep hitting.
module core_pipe_wide #(
    parameter DATA_MEM_ADDR_BITS = 8,
    parameter DATA_MEM_DATA_BITS = 16,
    parameter PROGRAM_MEM_ADDR_BITS = 8,
    parameter PROGRAM_MEM_DATA_BITS = 32,
    parameter THREADS_PER_BLOCK = 4,
    parameter WARPS = 4,
    parameter ICACHE = 0,          // 1: shared instruction cache, refills through program port 0
    parameter ICK = 0,
    parameter RF2X = 0,             // FPRF: the register files run on clk2, twice clk (1: rf_2x, half the block RAMs; 2 (DUAL = 0): rf_u2x, integers and F in one, a quarter)
`ifdef TG_BIG
    parameter SFU = 0,              // (RCN) 1: the unit knows more than 1 / x (sfu.sv): FRCP's ins[34:32] say what; 3 cycles more
    parameter RCN = 0,              // (RCP1, DUAL = 0) 4, 8, 16: a reciprocal unit every so many lanes, and only what would meet FRCP's result is held while it works. FRCP takes RCN cycles more
    parameter RCP1 = 0,             // 1 (FPRF, FMA, FP_FPIPE = 3): a reciprocal unit every four lanes; FRCP takes 4 cycles more, and no FP instruction issues in the 4 cycles after it
    parameter DSP1 = 0,             // 1 (I32, FP16 = 0): multipliers of 5 DSPs a lane, not 9: alu32f's DSP1, integers 32 x 26 bits; IMULHU is not there (gives nothing useful)
    parameter DUAL = 0,             // 1 (FPRF, SB = 2, RF2X = 1, I32): the FP unit's instructions issue on their own, beside another warp's instruction of any other kind; 2: and that one is rather one that leaves the F file alone;
                                    // 3: a register (xm) says a cycle ahead whether an instruction that needs the other side's read ports may go, alone then (timing)
`endif
    parameter ICACHE_LINES = 64,   // one instruction per line, direct-mapped
    parameter ICFILL = 0,          // 1: a miss reads the aligned 8 words {pc[7:3], 000}: ready pulses 8 times, in order
    parameter HAS_DIV = 1,         // 0: drop the single-cycle divider (DIV returns 0)
    parameter FP_LANES = 0,        // FP lanes (fp_exec) shared by the warps; 0 = no FP
    parameter FP32 = 1,            // FP32-18 (register pairs) as well as FP16
    parameter RASTER = 0,          // 1: TEX / EMIT instructions and register preload for fragment warps
    parameter LOGIC = 0,           // 1: AND / OR / SHL / SHR (opcode 0 group)
    parameter RCP = 1,             // 1: FRCP (FCVT sub 3) in the FP unit
    parameter RB = 5,              // register number bits (6: 64 registers, needs 64-bit instructions)
    parameter SHLSU = 0,           // 1: T LSUs shared by the warps (one memory op at a time, on ports 0..T-1)
    parameter MSHIFT = 1,          // 1: SHL / SHR go through the lane's multiplier (no barrel shifters)
    parameter TEX_AB = 12,         // texture address bits ({v, u}, 6 + 6 = 64 x 64 texels)
    parameter TEXC = 0,            // 1: TEX goes to the texture cache (tq / tr ports), which may take longer
    parameter TEXQ = 1,            // TEXC: texture requests at once (tex_cache's NS)
    parameter CSCALE = 1,          // with LOGIC: 0 drops CSCALE (returns 0)
    parameter HASCMP = 1,          // 0: no FCMP
    parameter FP_IREG = 1,         // fp_exec IREG / FPIPE: 1 / 2 add a cycle each for timing; 0 / 1 shorten FP to 6 cycles
    parameter FP_FPIPE = 2,
    parameter FMA = 0,             // with RASTER: FMA.32 rd, rs, rt, #k = rs * C[k] + rt (C: the warp's triangle constants)
    parameter RF_BRAM_RS = 0,      // 1: rs read port of every register file in BSRAM (regfile_pair_bram.sv)
    parameter RF_BRAM_RT = 0,      // rt read port in BSRAM for warps 0 .. RF_BRAM_RT-1
    parameter FP16 = 1,            // 0: no FP16 format: every FP instruction is FP32-18 (.32 or not)
    parameter IPF = 1,             // ICACHE, SB: fetch pc + 1 into a second buffer while ibuf waits to issue
    parameter F26 = 1,             // FPRF without FP16: the F file and the FP operands drop fraction bits 5:0
    parameter ISSP = 1,            // issue in kernels: 1 the same warp while it can, then the next (the warps drift apart:
                                   // one loads while another computes); 0, and fragment warps: round robin
    parameter MPW = 1,             // SHLSU, SB = 2: a warp's memory ops overlap too (sbann waits for its loads)
    parameter SMF = 0,             // SMH: 1: it waits from two quarters of the ring on, not three (a warp's next slot may be half the ring further: two_core.sv, 256 of 512)
    parameter SMH = 0,             // SHLSU: 1: a warp waits when the slot it read of the shared memory (region 2) is 65 or more ahead of sm_out;
                                   // above 1: the lowest of the address bits compared (13, with 1024 slots: 513 or more ahead)
    parameter MEMQ = 1,            // SHLSU: 1: EXEC asks the data memory directly (a cycle before the LSU)
    parameter WRD = 0,             // 1 (FPRF, SHLSU): the data memory also answers the odd word of an even
                                   // address (data_mem_read_data_hi): LDR.F at an even address is one access
    parameter FPRF = 0,            // 1 (with FP16 = 0, SHLSU): FP registers F0..F31 (32-bit) in a file of
                                   //    their own; both files shared by the warps (rf_shared.sv)
    parameter EVENF = 1,           // with WRD: LDR.F / STR.F addresses must be even (one access each)
    parameter I32 = 0,             // 1 (FPRF, 64-bit instructions): 32-bit integer registers and opcode 6 (is_i32 below); the 16-bit instructions
                                   //    stay as they are: they take operands below 65536 and give such results
`ifndef TG_BIG
    parameter CM2X = 0,            // 1 (RF2X = 2): c_q is there for the first half of a cycle, c2_q for the second (cmem_2r in rf_u2x.sv)
    parameter RCPX = 0,            // 1 (RCP1): the reciprocals' table is outside: rcp_a goes out, rcp_q is taken at the next edge
    parameter RCP1 = 0,            // 1 (FPRF, FMA, FP_FPIPE = 3): one reciprocal unit for all lanes; FRCP takes 4 cycles more, and no FP instruction issues in the 4 cycles after it
    parameter STQ = 0,             // SHLSU: 1: every memory op goes through the LSU's first register (P): a load asks the data memory from there, a store from Q
`endif
    parameter SIMT = 1,            // I32: a warp's threads may go different ways (BNZ, BZ, JOIN)
    parameter SBX = 0,             // (LUT experiments only: 1 no register checks, 2 no TEX hold, 4 no port reservation)
    parameter LKA = 2,             // TG_BIG, SB = 2, FPRF, ICACHE: a warp's hazards are looked at a cycle ahead and wait in a register (rdy_q), so the choice of the warp starts from registers (timing).
                                   // 1: only for the instruction in ibuf (a warp issues every second cycle); 2: for the one in nbuf too, as if ibuf's went now
    parameter LKW = 1,             // LKA: a result that is written in this cycle counts as there
    parameter NB = 0,              // TG_BIG, SHLSU, RF2X = 2, !MEMQ, FPRF, WRD, SB = 2: the data cache goes on during NB misses (dcache_dp.sv): a lane whose line is on its way is told so (dm_rm);
    parameter NS = 2,              //    NS: an op that only waits for lines goes aside into one of NS places, and others go on
    parameter P2L = 0,             // NB, one bank of data cache: 1: LD2 rd, [rs + #k] (LD with ins[17]): two words, rd (even) and rd + 1, from an address of 8 bytes in the data cache. They are written one after the other
    parameter AHD = 2,             // NB, one bank: the op at the head of P is looked at ahead: 2: its first lane and the next one that wants another word, 1: the first lane, 0: no
    parameter P4 = 0,              // with P2L, P2S: LD4 rd, [rs + #k] (LD with ins[17:16]) and ST4 [rs + #k], rt (ST with ins[27:26]): four words; rd, rt multiples of 4, the address one of 16 bytes. An ST4's ins[25], ins[4]: 1: word 3 stays as it is, 2: word 2, 3: words 0 and 3.
                                   // P4 = 4: ST4 alone, sent as two ST2s by the LSU: needs no block RAM and no wire to the cache (2 keeps words 2 to 4 in block RAM, too many on the GW5AST-138)
                                   // 1: both; 2: ST4 alone (an LD4 is an LD2); 3: both, an LD4's words stay where they came in (mu_o2) and the way to the register file chooses
    parameter WKP = 0,             // (NB) 1: a warp whose loads are through is the first one asked in the next cycle
    parameter P4H = 0,             // (P4 = 1, 3; NE = 8) 1: an ST4's words wait in the lanes' own LUT-RAMs, twice as deep and read twice a cycle (clk2), not in block RAM; a register beside each lane is 0 if the lane is not the one, so the way to the cache is an OR
    parameter FM3 = 0,             // (RF2X = 2) FMUL / FMULI with ins[46]: rd = +- rs * rt +- F[ins[45:41]]; ins[39]: minus the product, ins[38]: minus the third. Read through port A in a write slot that the reservation keeps free
    parameter BRV = 0,             // BRV rs, L: BR with nzp = 0 and ins[24]: to L if bit 15 of rs is set in every lane that runs (CMP rs, R31 and BRp in one)
    parameter P2S = 0,             // the same: 1: ST2 [rs + #k], rt (ST with ins[27]): two words, rt (even) and rt + 1. rt + 1 is read a cycle after rt: no instruction issues in between
    parameter PXG = 1,             // lanes that share a pixel unit (px8): 1, 2, 4. One then takes PXG cycles, its result comes PXG - 1 later, and no FP instruction issues in the PXG - 1 cycles after it
    parameter CVG = 1,             // lanes that share a converter to integers (FMAI, FMULI, FCVT): 1, 2. The same
    parameter FALL = 0,            // RF2X = 2, F26: 1: F registers keep all 32 bits (loads, LDC.F, MOV.F, the preload), and MIN16, MAX16 may have one as rt (ins[5]). The FP unit still takes the lowest 6 for 0
    parameter SB = 0               // 1: scoreboard: a warp keeps issuing while earlier instructions are
                                   //    in flight (in order; stalls on a busy source / destination)
                                   // 2: the same, but the program says what to wait for (sim/sbann.py):
                                   //    a count of FP instructions in flight, a pending load / TEX;
                                   //    integer results are checked against READ / EXEC / WB
) (
    input wire clk,
    input wire reset,
    input wire clk2,                           // RF2X
`ifndef TG_BIG
    output wire [6:0] rcp_a, input wire [9:0] rcp_q,       // RCPX
`endif
    input wire [3:0] ic_id,                    // ICK: the program's number in a group of passes (part of the tag)
    input wire ic_keep, input wire ic_ctx,     // ICK: in reset, the instruction cache keeps its words; which half of it the program uses
    input wire r_mode,                                     // fragment warps run (ISSP)
    input wire [WARPS-1:0] warp_reset,
    input wire [9:0] reset_pc [WARPS-1:0],                 // PC a warp starts at after reset

    input wire [WARPS-1:0] start,
    output reg [WARPS-1:0] done,

    input wire [7:0] block_id [WARPS-1:0],
    input wire [$clog2(THREADS_PER_BLOCK):0] thread_count [WARPS-1:0],

    output wire [WARPS-1:0] program_mem_read_valid,
    output wire [PROGRAM_MEM_ADDR_BITS-1:0] program_mem_read_address [WARPS-1:0],
    input wire [WARPS-1:0] program_mem_read_ready,
    input wire [PROGRAM_MEM_DATA_BITS-1:0] program_mem_read_data [WARPS-1:0],

    output wire [WARPS*THREADS_PER_BLOCK-1:0] data_mem_read_valid,
    output wire [DATA_MEM_ADDR_BITS-1:0] data_mem_read_address [WARPS*THREADS_PER_BLOCK-1:0],
    output wire [3*THREADS_PER_BLOCK-1:0] data_mem_pre,    // RF2X = 2, !MEMQ: from registers, a lane: it asks (read_valid || write_valid); its address is the vertex memory's; the shared memory's (dmem_mb.sv: timing)
    output wire [DATA_MEM_ADDR_BITS-1:0] data_mem_read_address_q [THREADS_PER_BLOCK-1:0],   // the same from a register: good from a request's second cycle on
    input wire [WARPS*THREADS_PER_BLOCK-1:0] data_mem_read_ready,
    input wire [DATA_MEM_DATA_BITS-1:0] data_mem_read_data [WARPS*THREADS_PER_BLOCK-1:0],
    input wire [DATA_MEM_DATA_BITS-1:0] data_mem_read_data_hi [THREADS_PER_BLOCK-1:0],   // WRD
    output wire [WARPS*THREADS_PER_BLOCK-1:0] data_mem_write_valid,
    output wire [DATA_MEM_ADDR_BITS-1:0] data_mem_write_address [WARPS*THREADS_PER_BLOCK-1:0],
    output wire [DATA_MEM_DATA_BITS-1:0] data_mem_write_data [WARPS*THREADS_PER_BLOCK-1:0],
    output wire [THREADS_PER_BLOCK-1:0] data_mem_write_wide,                            // WRD: STR.F (at an odd address dmem_mb's shared memory stores the high half only, at the address before)
    output wire [DATA_MEM_DATA_BITS-1:0] data_mem_write_data_hi [THREADS_PER_BLOCK-1:0], // ... its second word
    input wire [WARPS*THREADS_PER_BLOCK-1:0] data_mem_write_ready,
    input wire [THREADS_PER_BLOCK-1:0] dm_rm, input wire [((NB > 0) ? NB : 1)-1:0] dm_rm_id, input wire dm_rm_sp, input wire [((NB > 0) ? NB : 1)-1:0] dm_busy, output wire dm_hv, output wire [5:0] dm_h, output wire [DATA_MEM_ADDR_BITS+21:0] dm_nx,      // NB
    input wire [THREADS_PER_BLOCK-1:0] dm_sl, output wire [((P4 % 4 != 0 && P4 < 4) ? 96 : 32)-1:0] dm_w2, output wire [((P4 != 0) ? 4 : 1)-1:0] dm_p2,     // P2S: the lane whose words are stored next; its second word; the op in Q stores two
    input wire [((P4 % 2 != 0) ? 96 : 32)-1:0] dm_q2,                               // P2L: the second word of what was answered a cycle ago
    input wire [2:0] sm_out,                               // SMH: the oldest slot in use of the shared memory, / 32

    // Fragment warps (RASTER = 1)
    input wire [WARPS-1:0] preload_we,                     // write preload_d into register preload_ra of every lane
    input wire [RB-1:0] preload_ra,
    input wire [DATA_MEM_DATA_BITS-1:0] preload_d [THREADS_PER_BLOCK-1:0],
    input wire preload_wide,                               // pair write {R(ra+1), R(ra)} (needs FP32 pairs)
    input wire [DATA_MEM_DATA_BITS-1:0] preload_d_hi [THREADS_PER_BLOCK-1:0],
    output reg [TEX_AB-1:0] tex_raddr_a,                   // texture memory, two read ports,
    output reg [TEX_AB-1:0] tex_raddr_b,                   // data one cycle later
    input wire [DATA_MEM_DATA_BITS-1:0] tex_rdata_a,
    input wire [DATA_MEM_DATA_BITS-1:0] tex_rdata_b,
    output wire tq_valid,                                  // TEXC: a TEX in EXEC, all 4 lanes' texels
    output wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] tq_w,
    output wire [RB-1:0] tq_rd,
    output wire [15:0] tq_a [THREADS_PER_BLOCK-1:0],       // {v[15:8], u[15:8]}
`ifdef TG_BIG
    output wire tq_l,                                      // TEX.L (ins[12]): bilinear; where between the texels, 16ths: {v, u}
    output wire [7:0] tq_f [THREADS_PER_BLOCK-1:0],
    output wire [(THREADS_PER_BLOCK+3)/4-1:0] tq_lf, output wire [31:0] tq_x [THREADS_PER_BLOCK-1:0],      // TEX.LF: the upper halves of v, u (tq_a, tq_f have the lower ones)
`endif
    input wire tq_pop,                                     // the cache took a request off its queue
    input wire tr_valid,                                   // the texels of a TEX, any order
    input wire [(T+3)/4-1:0] tr_v2,                        // the same from registers of their own, one for four lanes: the load unit, the choice of what is written (timing)
    input wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] tr_w,
    input wire [RB-1:0] tr_rd,
    input wire [DATA_MEM_DATA_BITS-1:0] tr_d [THREADS_PER_BLOCK-1:0],
    output wire emit_pre,                                  // an EMIT is in EXEC (its warp: emit_pre_w)
    output wire [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] emit_pre_w,
    output reg emit_valid,                                 // one-cycle EMIT to the ROP
    output reg [((WARPS > 1) ? $clog2(WARPS) : 1)-1:0] emit_w,
    output reg [DATA_MEM_DATA_BITS-1:0] emit_color [THREADS_PER_BLOCK-1:0],
    output reg [DATA_MEM_DATA_BITS-1:0] emit_z [THREADS_PER_BLOCK-1:0],
    input wire emit_ok,                                    // the ROP takes EMITs (not clearing)
`ifdef TG_BIG
    input wire [WARPS-1:0] emit_okw,                       // ... of this warp (see-through quads are drawn in order: raster_x.sv)
    output reg [5:0] emit_a [THREADS_PER_BLOCK-1:0],       // the colour register's bits 31:27 how much of the colour, 16 it is added
`endif
    // triangle constants (raster ATTR = 0): LDC rd, rs, #k reads 16-bit word k after the 32-bit
    // word address in lane 0's rs (the same value to every lane); LDC.32 a register pair
    output wire [10:0] c_raddr [(THREADS_PER_BLOCK+3)/4-1:0],     // one a quad of lanes; bit 10: FMA's constant has a number of 16 or more (raster.sv: the slot's upper half; raster_x.sv: the frame's)
    output wire [1:0] c_ty [(THREADS_PER_BLOCK+3)/4-1:0],         // R1's bits 11:10 (raster_x.sv, SREC)
    output wire c_t16,                                                                   // I32, the constant's number has bit 5: number 16 .. 31 of the triangle (raster.sv: CTRL bit 5)
    input wire [31:0] c_q [(THREADS_PER_BLOCK+3)/4-1:0],
    input wire [31:0] c2_q [(THREADS_PER_BLOCK+3)/4-1:0],                                // the constant word before it (FMAC's addend)
    input wire preload_f_we,                               // FPRF: with the preload, preload_fd into F register preload_fa (preload_ok is for both)
    input wire [RB-1:0] preload_fa,
    input wire [31:0] preload_fd [THREADS_PER_BLOCK-1:0],
    output wire tr_ready,              // FPRF: the TEX answer goes into the register file this cycle
    input wire [1:0] preload_nx,       // the raster unit has something to write in the next cycle; [1]: to F registers too
    output wire preload_ok             // FPRF: the preload is written this cycle
);
    // (each block has a register of its own for the reset, a cycle later: one for all of them was a net over the whole chip; timing)
    reg rst_q /* synthesis syn_preserve = 1 */; always @(posedge clk) rst_q <= reset;
    localparam T = THREADS_PER_BLOCK;
    localparam TG = (T + 3) / 4;               // quads of lanes
    localparam NL = WARPS * T;
    localparam WB = (WARPS > 1) ? $clog2(WARPS) : 1;
    localparam D = DATA_MEM_DATA_BITS;
    localparam IW = PROGRAM_MEM_DATA_BITS;
    localparam FLO = (F26 && FPRF && FP32 && !FP16) ? 6 : 0;
    localparam [15:0] FMSK = 16'hFFFF << FLO;
    localparam HAS_FP = (FP_LANES > 0) && (D == 16);
    localparam FPP = HAS_FP ? T / FP_LANES : 1;     // passes per FP instruction

    // register numbers: bits 27:23, 22:18, 17:13; with 64 registers (64-bit instructions) their top bits are 32, 33, 34.
    // 29 .. 31 as integers are the ids. A constant's number: 4 bits where the 32-bit instruction has them, bits 36:35 above them
    function automatic [RB-1:0] fd(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); fd = RB'({i[32], i[27:23]}); end endfunction
    function automatic [RB-1:0] fs(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); fs = RB'({i[33], i[22:18]}); end endfunction
    function automatic [RB-1:0] ft(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); ft = RB'({i[34], i[17:13]}); end endfunction
    function automatic [1:0] fkh(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); fkh = i[36:35]; end endfunction
    function automatic spr(input [RB-1:0] n); spr = n >= RB'(29) && n <= RB'(31); endfunction
    localparam PB = PROGRAM_MEM_ADDR_BITS;   // PC bits (8 or 10)
    function automatic [PB-1:0] br_tgt(input [IW-1:0] ins);   // branch target
        br_tgt = (PB > 8) ? PB'({ins[13:12], ins[7:0]}) : PB'(ins[7:0]);
    endfunction
    localparam OP_NOP = 4'b0000, OP_BR = 4'b0001, OP_CMP = 4'b0010, OP_ADD = 4'b0011,
               OP_SUB = 4'b0100, OP_MUL = 4'b0101, OP_DIV = 4'b0110, OP_LDR = 4'b0111,
               OP_STR = 4'b1000, OP_CONST = 4'b1001, OP_RET = 4'b1111,
               OP_FADD = 4'hA, OP_FSUB = 4'hB, OP_FMUL = 4'hC, OP_FCMP = 4'hD, OP_FCVT = 4'hE;

    // I32: opcode 6, 32-bit integers. [63:32] immediate, [27:23] rd, [22:18] rs, [17:13] rt, [12] the immediate instead of rt, [11:7] what,
    // [6] rs, [5] rt, [4] rd in F, [3:0] wait. CMOV writes the lanes with bit 0 of rs set. LD / ST: 32 bits at rs + immediate, in 16-bit words, even
    localparam I_ADD = 5'd0, I_SUB = 5'd1, I_AND = 5'd2, I_OR = 5'd3, I_XOR = 5'd4, I_SHL = 5'd5, I_SHR = 5'd6, I_MUL = 5'd7, I_MULHU = 5'd8,
               I_EQ = 5'd9, I_LT = 5'd10, I_LTU = 5'd11, I_CMOV = 5'd12, I_MOV = 5'd13, I_FEQ = 5'd14, I_FLT = 5'd15, I_FLE = 5'd16, I_LD = 5'd17, I_ST = 5'd18, I_LDK = 5'd19, I_BNZ = 5'd20, I_BZ = 5'd21, I_JOIN = 5'd22, I_FSAT = 5'd23;     // LDK rd, #k: constant k, 0 .. 15 the triangle's (its quad's), 16 .. 31 the frame's
    function automatic is_i32(input [IW-1:0] ins); is_i32 = (I32 != 0) && (ins[31:28] == OP_DIV); endfunction
    function automatic is_ld(input [IW-1:0] ins); is_ld = (ins[31:28] == OP_LDR) || (is_i32(ins) && ins[11:7] == I_LD); endfunction
    function automatic is_st(input [IW-1:0] ins); is_st = (ins[31:28] == OP_STR) || (is_i32(ins) && ins[11:7] == I_ST); endfunction
    // BNZ / BZ rs, L, J: the threads with bit 0 of rs set / clear go to L ([41:32]), the others on; all meet again at J ([57:48]), where a JOIN
    // stands. [42]: L is J, [58]: the next instruction is J. One part of the threads runs first (those at L, unless that is J), the rest is kept.
    function automatic is_i32b(input [IW-1:0] ins); is_i32b = (SIMT != 0) && is_i32(ins) && ins[11:9] == I_BNZ[4:2] && !(&ins[8:7]); /* 20 .. 22 (FSAT is 23) */ endfunction
    function automatic is_br(input [IW-1:0] ins); is_br = (ins[31:28] == OP_BR) || is_i32b(ins); endfunction
    function automatic [31:0] imm(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); imm = i[63:32]; end endfunction

    function automatic is_fp(input [IW-1:0] ins);
        is_fp = HAS_FP && (ins[31:28] >= OP_FADD) && (ins[31:28] <= OP_FCVT);
    endfunction
    localparam SUB_TEX = 4'd1, SUB_EMIT = 4'd2, SUB_AND = 4'd3, SUB_OR = 4'd4, SUB_SHL = 4'd5, SUB_SHR = 4'd6,
               SUB_CSCALE = 4'd7, SUB_MULHU = 4'd8, SUB_LDC = 4'd9, SUB_MIN = 4'd10, SUB_MAX = 4'd11, SUB_SHADE = 4'd12;
    // the warp is finished once this issues: RET, or EMIT with ins[12] set (EMIT.R)
    function automatic is_last(input [IW-1:0] ins);
        is_last = (ins[31:28] == OP_RET) || (RASTER && (ins[31:28] == OP_NOP) && (ins[11:8] == SUB_EMIT) && ins[12]);
    endfunction
    function automatic is_tex(input [IW-1:0] ins);
        is_tex = RASTER && (ins[31:28] == OP_NOP) && (ins[11:8] == SUB_TEX);
    endfunction
    function automatic is_texf(input [IW-1:0] ins);   // TEX.LF (138K): TEX.L with u, v in F registers, 1.0 the texture's whole side (raster_x.sv, uv_fix)
        is_texf = is_tex(ins) && ins[12] && ins[6];
    endfunction
    function automatic is_emit(input [IW-1:0] ins);
        is_emit = RASTER && (ins[31:28] == OP_NOP) && (ins[11:8] == SUB_EMIT);
    endfunction
    function automatic is_logic(input [IW-1:0] ins);
        is_logic = LOGIC && (ins[31:28] == OP_NOP) && (((ins[11:8] >= SUB_AND) && (ins[11:8] <= SUB_MULHU)) || ins[11:8] == SUB_MIN || ins[11:8] == SUB_MAX || ins[11:8] == SUB_SHADE);
    endfunction

    // Scoreboard (SB = 1): what an instruction reads and writes
    function automatic is_ldc_f(input [IW-1:0] ins);
        is_ldc_f = RASTER && (ins[31:28] == OP_NOP) && (ins[11:8] == SUB_LDC);
    endfunction
    function automatic f_src32(input [IW-1:0] ins);    // rs (and rt) read as an FP32-18 pair
        f_src32 = is_fp(ins) && FP32 && (ins[12] || !FP16) && !(ins[31:28] == OP_FCVT && ins[11:10] == 2'd0);
    endfunction
    function automatic f_wide(input [IW-1:0] ins);     // rd written as a pair
        if (!is_fp(ins)) f_wide = 1'b0;
        else if (ins[31:28] == OP_FCVT) f_wide = FP32 && ((ins[11:10] == 2'd2) ? (!ins[12] && FP16) : ((ins[11:10] == 2'd0 || ins[11:10] == 2'd3) ? (ins[12] || !FP16) : 1'b0));
        else f_wide = FP32 && (ins[12] || !FP16) && (ins[31:28] != OP_FCMP);
    endfunction
    // written at WB (3 cycles after issue)
    function automatic w_int(input [IW-1:0] ins);
        w_int = (ins[31:28] == OP_ADD) || (ins[31:28] == OP_SUB) || (ins[31:28] == OP_MUL) || ((ins[31:28] == OP_DIV) && !is_ld(ins) && !is_st(ins) && !is_i32b(ins)) ||
                (ins[31:28] == OP_CONST) || is_logic(ins) || is_ldc_f(ins);
    endfunction
    function automatic w_fp(input [IW-1:0] ins);       // written by the FP unit
        w_fp = is_fp(ins) && (ins[31:28] != OP_FCMP);
    endfunction
    function automatic w_reg(input [IW-1:0] ins);      // writes rd at all
        w_reg = (w_int(ins) || w_fp(ins) || is_ld(ins) || is_tex(ins)) && (!spr(fd(ins)));
    endfunction
    function automatic r_rs(input [IW-1:0] ins);
        case (ins[31:28])
            OP_NOP: r_rs = is_tex(ins) || is_emit(ins) || is_logic(ins) || is_ldc_f(ins);
            OP_BR: r_rs = BRV != 0 && ins[27:24] == 4'b0001;
            OP_CONST, OP_RET: r_rs = 1'b0;
            OP_DIV: r_rs = !(is_i32(ins) && (ins[11:7] == I_MOV || ins[11:7] == I_LDK || ins[11:7] == I_JOIN));
            default: r_rs = 1'b1;
        endcase
    endfunction
    function automatic px_two(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); px_two = i[38:35] == 4'b0010 || i[38:35] == 4'b0101 || i[38:35] == 4'b0110; end endfunction
    function automatic r_rt(input [IW-1:0] ins);
        case (ins[31:28])
            OP_NOP: r_rt = is_tex(ins) || is_emit(ins) || is_logic(ins);
            OP_DIV: r_rt = !(is_i32(ins) && ins[12]);
            OP_CMP, OP_ADD, OP_SUB, OP_MUL, OP_STR, OP_FADD, OP_FSUB, OP_FMUL, OP_FCMP: r_rt = 1'b1;
            OP_FCVT: r_rt = is_px(ins) && px_two(ins);
            default: r_rt = 1'b0;
        endcase
    endfunction
    function automatic w_nzp(input [IW-1:0] ins);
        w_nzp = (ins[31:28] == OP_CMP) || (is_fp(ins) && ins[31:28] == OP_FCMP);
    endfunction
    // FP write-back, cycles after issue (READ, EXEC, the input register, the passes and stages)
    localparam L_INT = 3;
    localparam L_FP = 2 + FP_IREG + FPP + FP_FPIPE;
    localparam L_FPM = L_FP + ((FMA != 0) ? 2 : 0);      // FMA: a multiply's products enter 2 cycles late
    localparam CVD = (CVG == 2 && T % 4 == 0 && T == FP_LANES && FMA != 0 && FPRF != 0 && FP16 == 0 && DUAL == 0 && RF2X == 2) ? 1 : 0;      // a converter for two lanes: a cycle later, and one behind the other
    localparam L_FPX = L_FPM + 1 + CVD;                  // FMAI: its integer a cycle after that
    localparam RSVN = L_FPX + 1;
    localparam RCS = RCP1 && (RCP != 0) && FPRF != 0 && FP16 == 0 && FMA != 0 && FPP == 1 && FP_FPIPE == 3;     // four lanes share a reciprocal unit: a thread a cycle
    // the reservations that can come at all (one write port a file, UW, with the FP unit of the 138K): integers after 3 cycles, LDC.F after 4, the FP unit's integers after L_FP + 1, L_FPX; F after L_FP, L_FPM, FRCP after L_FP + 4.
    // (synthesis finds the others constant only after its LUTs are made: LUTs that look at ground stayed in the choice of a warp, and a level with them)
`ifdef TG_NOPX
    localparam PXU = 1'b0;      // (left out: 3,000 LUTs and 64 DSPs in the middle of the core; band_host_system.sv's status says so in bit 30)
`else
    localparam PXU = (I32 != 0) && (FMA != 0) && (FPRF != 0) && (FP16 == 0) && (IW == 64) && (DUAL == 0) && (T == FP_LANES);
`endif
    localparam PXD = (PXU && (PXG == 2 || PXG == 4) && T % 4 == 0 && RF2X == 2) ? PXG - 1 : 0, XD = (PXD > CVD) ? PXD : CVD;      // a pixel unit for PXG lanes: so many cycles later
    localparam RMK = (RF2X == 2) && RCS;
    localparam [RSVN-1:0] RIM = RMK ? RSVN'(FM3 != 0) | (RSVN'(1) << (L_INT - 1)) | (RSVN'(1) << L_INT) | (RSVN'(1) << (L_FP + CVD)) | (RSVN'(1) << (L_FP + PXD)) | (RSVN'(1) << (L_FPX - 1)) : ~RSVN'(0);
    localparam [RSVN-1:0] RFM = RMK ? (RSVN'(1) << (L_FP - 1)) | (RSVN'(1) << (L_FPM - 1)) | (RSVN'(1) << (L_FP + 3)) : ~RSVN'(0);
    localparam XF2I = (FMA != 0) && (FPRF != 0) && (FP16 == 0);      // FCVT kind 1 uses the converter behind the FP unit too
    // PXU (138K): four bytes at once and RGB565, FCVT kind 1 with ins[37:35] not 0: it takes the converter's way out of the FP unit (px8 in fpu32r.sv).
    // 1: SETF rs: the lane's blend factor for this warp's next LERP8s: rs[8:0] (0 .. 256), ins[34]: byte ins[33:32] of rs, 0 .. 255 made 0 .. 256 (use rd = R31: a 0 is written)
    // 2: LERP8 rd, rs, rt: each byte (rs * (256 - f) + rt * f + 128) >> 8; ins[38]: rt is 0
    // 5: MOD565 rd, rs, rt: 565 each, rs * (rt + 1) >> 5 (green: 6) a colour; 6: HADD565 rd, rs, rt: rt[12:8] to red and blue, rt[12:7] to green, held at the top; the upper half word is 0
    // 3: PK565 rd, rs: 8888 to 565, rounded; 4: UP565 rd, rs: 565 in rs[15:0] to 8888, alpha 255; ins[38]: red and blue change places
    function automatic is_px(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); is_px = PXU && (ins[31:28] == OP_FCVT) && (ins[11:10] == 2'd1) && (i[37:35] != 3'd0); end endfunction
    function automatic is_fmai(input [IW-1:0] ins);  // rd (integer) = int(rs * C[k] + ..), or FMUL.I: int(rs * rt)
        is_fmai = (FMA != 0) && (FPRF != 0) && (ins[31:28] == OP_FMUL) && ins[5];
    endfunction
    function automatic [3:0] l_fpf(input [IW-1:0] ins);     // ... to an F register
        l_fpf = 4'(((FMA != 0) && ins[31:28] == OP_FMUL) ? L_FPM : (RCS && ins[31:28] == OP_FCVT && ins[11:10] == 2'd3) ? L_FP + 4 : L_FP);
    endfunction
    // write-back of an FP instruction whose result goes to the integer file
    function automatic [3:0] l_fpi(input [IW-1:0] ins);
        l_fpi = 4'(is_fmai(ins) ? L_FPX : (XF2I && ins[11:10] == 2'd1) ? L_FP + 1 + ((XD != 0 && is_px(ins)) ? PXD : CVD) : L_FP);
    endfunction
    function automatic is_f3(input [IW-1:0] ins); reg [63:0] i; begin i = 64'(ins); is_f3 = (FM3 != 0) && RMK && (ins[31:28] == OP_FMUL) && !ins[11] && i[46]; end endfunction
    // FPRF = 1: which file each operand / result uses
    localparam FR = (FPRF != 0) && (FP_LANES > 0) && (D == 16) && (FP32 != 0) && (FP16 == 0);
    function automatic d_f(input [IW-1:0] ins);       // the result goes to F
        d_f = FR && ((w_fp(ins) && !is_fmai(ins) && !(ins[31:28] == OP_FCVT && (ins[11:10] == 2'd1 || ins[11:10] == 2'd2))) ||
                     (is_ldc_f(ins) && ins[12]) || (ins[31:28] == OP_CONST && ins[22]) || ((ins[31:28] == OP_LDR || is_i32(ins)) && ins[4]));
    endfunction
    function automatic s_f(input [IW-1:0] ins);       // rs is an F register
        s_f = FR && (is_texf(ins) || (is_fp(ins) && !(ins[31:28] == OP_FCVT && (ins[11:10] == 2'd0 || is_px(ins)))) || (is_i32(ins) && ins[6]));
    endfunction
    function automatic t_f(input [IW-1:0] ins);       // rt is an F register
        t_f = FR && (is_texf(ins) || (is_fp(ins) && ins[31:28] != OP_FCVT) || (ins[31:28] == OP_STR && ins[4]) || (FALL != 0 && ins[31:28] == 4'd0 && ins[11:9] == 3'd5 && !ins[12] && ins[5]) || (is_i32(ins) && ins[5]));
    endfunction
    function automatic wb_f(input [IW-1:0] ins);      // written at WB into F (LDC.F, CONST.F)
        wb_f = FR && w_int(ins) && d_f(ins);
    endfunction
`ifdef TG_BIG
    // RF2X = 2: one file, so the write ports go by where a result comes from (one selection of the data, not two): the first has WB, the converter
    // behind the FP unit, TEX, loads and the preload's integers, the second the FP unit and the preload's F registers. rsv_i, rsv_f: reserved by those
    localparam UW = RF2X == 2;
    localparam LDA = UW;           // loads go through the first port (through the second, beside the FP unit's results: 1 % slower)
    function automatic fp_b(input [IW-1:0] ins);      // an integer that comes straight out of the FP unit
        fp_b = UW && fp_i(ins) && !is_fmai(ins) && !(XF2I && ins[11:10] == 2'd1);
    endfunction
    function automatic fp_i(input [IW-1:0] ins);      // the FP unit writes the integer file (FCVT kind 1)
        fp_i = FR && w_fp(ins) && !d_f(ins);
`else
    function automatic fp_i(input [IW-1:0] ins);      // the FP unit writes the integer file (FCVT kind 1)
        fp_i = FR && w_fp(ins) && !d_f(ins);
    endfunction
    // RF2X = 2: one file, so the write ports go by where a result comes from (its data is chosen once, not for each half of the file): port A
    // has WB, the converter behind the FP unit, TEX, loads and the preload's integers, port B the FP unit and the preload's F registers;
    // rsv_i and rsv_f are A's and B's reservations then
    localparam UW = RF2X == 2;
    function automatic fp_b(input [IW-1:0] ins);      // an integer straight out of the FP unit
        fp_b = UW && fp_i(ins) && !is_fmai(ins) && !(XF2I && ins[11:10] == 2'd1);
`endif
    endfunction
    // the shared files' write ports, taken k cycles from now (bit k), reserved at issue
    reg [RSVN-1:0] rsv_i, rsv_f;

    // ------------------------------------------------------------------
    // Per-warp architectural state
    // ------------------------------------------------------------------
    reg [PB-1:0] pc [WARPS-1:0];          // next instruction to issue
    reg [2:0] nzp [WARPS-1:0];
    reg [WARPS-1:0] inflight;          // an instruction of this warp is in the pipe or at the LSUs
    reg [WARPS-1:0] retiring;          // RET issued: stop fetching
    // SB = 1
    reg [31:0] sb_busy [WARPS-1:0];    // a write to the register is on its way
    reg [WARPS-1:0] sb_nzp;            // a compare is on its way
    reg [WARPS-1:0] sb_br;             // a branch is between issue and WB (no issue meanwhile)
    localparam SCW = (NB != 0) ? $clog2(NS + 6) : 2;      // (NB: NS aside, one in Q again, two before Q or in it, one in R)
    reg [1:0] sb_lq [WARPS-1:0];       // NB: sb_lc for the comparison with 0 and 1: 2 and more are 2 or 3 (timing)
    reg [SCW-1:0] sb_mc [WARPS-1:0];       // memory ops between issue and write-back (MPW: up to 3), and
    reg [SCW-1:0] sb_lc [WARPS-1:0];       // ... the loads among them (a store's registers are read by EXEC)
    wire [WARPS-1:0] sb_mem, sb_ld;
    // the finished memory op: a load, its data register, in F (FPRF)
    wire [WARPS-1:0] ml_ld, ml_f, ml_ldl, ml_l;      // ml_ldl, ml_l: the op is over with this (NB: else only some of its lanes are written, the others' lines are on their way): a load; any
    wire [RB-1:0] ml_rd [WARPS-1:0];
    localparam OVM = MPW && SHLSU && SB == 2;
    reg [WARPS-1:0] sb_tex;            // a TEX is between issue and its write-back
    reg [RSVN-1:0] sb_rsv [WARPS-1:0]; // bit k: the register file port is taken k cycles from now
    reg [3:0] sb_fpc [WARPS-1:0];      // SB = 2: FP instructions in flight (products alone: 8)
    reg [2:0] sb_fpq [WARPS-1:0];      // ... for the comparisons with 0 .. 2: 4 and more are 4 .. 7 (timing)
    reg [WARPS-1:0] sm_far;            // SMH: the warp waits
    wire [WARPS-1:0] sb_ok;            // scoreboard lets this warp's next instruction issue

    // Register files: R0..R28 in LUT RAM (one per thread per warp), R29-R31 are ids
    wire [D-1:0] rf_rs [NL-1:0];
    wire [D-1:0] rf_rt [NL-1:0];
    wire [D-1:0] rf_rs_hi [NL-1:0];    // odd register of the pair (FP32-18)
    wire [D-1:0] rf_rt_hi [NL-1:0];
    wire [D-1:0] i_rs [T-1:0];         // FPRF: this cycle's (READ) operands from the shared files
    wire [D-1:0] i_rt [T-1:0];
    wire [D-1:0] i_rs_hi [T-1:0];      // I32
    wire [D-1:0] i_rt_hi [T-1:0];
    wire [31:0] f_rs [T-1:0];
    wire [31:0] f_rt [T-1:0];

    // Instruction buffer and fetcher, one per warp
    reg [IW-1:0] ibuf [WARPS-1:0];
    reg [PB-1:0]  ibuf_pc [WARPS-1:0];
    reg [WARPS-1:0] ibuf_valid;
    reg [IW-1:0] nbuf [WARPS-1:0];                  // IPF: the instruction after ibuf
    reg [WARPS-1:0] nbuf_valid;
    wire [WARPS-1:0] ib_pc;                         // ibuf's word is the one at pc. PF: always (outside a
                                                    // branch) but in the cycle after a taken branch's WB
                                                    // (ib_old, which drops ibuf and nbuf): a delivery
                                                    // matches the PC, and words move up in order. (Dropping
                                                    // them in WB itself made the MMD setup 5 % slower: the
                                                    // warps drift apart less and queue at the LSU)
    reg [WARPS-1:0] ib_old;
    reg [WARPS-1:0] fetching;
    reg [PB-1:0]  fetch_pc [WARPS-1:0];
    reg [WARPS-1:0] pf_valid;                       // per-warp fetchers (ICACHE=0)
    reg [PB-1:0] pf_addr [WARPS-1:0];
    wire [PB-1:0] next_target [WARPS-1:0];            // PC this warp wants after this cycle's write-backs

    wire [WARPS-1:0] running;
    wire [PB-1:0] fetch_target [WARPS-1:0];
    wire [WARPS-1:0] can_issue;
    wire wk_v; wire [WARPS-1:0] wk_h; wire [WB-1:0] wk_w;      // WKP: a warp's loads are through, which one's, the warps from it on
    reg f3h;                           // FM3: one waits a cycle: a load, TEX or the preload needs port A's slot, which FM3s one after another would take for good
    reg [WARPS-1:0] rdy_q;             // LKA: what the warp itself waits for is over (all but the ports and units, which other warps take)

    genvar gw, gl;

    // ------------------------------------------------------------------
    // ISSUE: round-robin over warps that can issue
    // ------------------------------------------------------------------
    // FP issue spacing: fp_exec takes a new instruction every FPP cycles
    reg [FPP:0] fp_hist;               // fp_hist[k]: an FP instruction issued k+1 cycles ago
    reg [3:0] rcp_hist; reg rcp_rec;   // rcp_rec: one of them (its own register: timing)
`ifdef TG_BIG
    localparam RN = RCS && RCN != 0, RK = RN ? RCN + (SFU != 0 ? 3 : 0) : 4;
    reg [RK-1:0] rc_d;                 // RCN: rc_d[k]: FRCP issued k + 1 cycles ago
    reg [WARPS-1:0] rc_w;              // .. whose it was
    reg [1:0] sb_rc [WARPS-1:0]; reg [WARPS-1:0] rcx;      // FRCPs of a warp beside its others, under way (without the one that ends in this cycle); are there any (a register: timing)
    wire [WARPS-1:0] ib_rcb;           // ibuf holds such a one
    wire pre_bg, pre_n; wire [WB-1:0] pre_w; reg [WARPS-1:0] end_n;      // end_n: an FP instruction of the warp that is counted ends in this cycle (end_fp without those, a register)
    always @(posedge clk) for (int w = 0; w < WARPS; w = w + 1) end_n[w] <= pre_n && pre_w == w;
    reg rc_busy;                       // the unit is taken in the next cycle as well (a register: timing)
`endif
`ifdef TG_BIG
    reg fpr_q, mul_q; reg [WARPS-1:0] cvw /* synthesis syn_preserve = 1 */, fpw /* synthesis syn_preserve = 1 */, muw /* synthesis syn_preserve = 1 */; wire fp_recent = fpr_q;      // (fpw, muw: a copy a warp)      // (each said a cycle ahead, one register: the choice of a warp begins with them: timing)
`else
    wire fp_recent = ((FPP > 1) && (|fp_hist[(FPP > 1 ? FPP - 2 : 0):0])) || (RCS && rcp_rec);
`endif
    // FMA: a multiply's products enter the FP lanes 2 cycles late, so no other FP op may
    // follow it within 2 + FPP - 1 cycles (another multiply may)
    reg [2:0] mul_hist;
    function automatic is_fmul(input [IW-1:0] ins);
        is_fmul = HAS_FP && (FMA != 0) && (ins[31:28] == OP_FMUL);
    endfunction
`ifdef TG_BIG
    wire mul_recent = mul_q;
`else
    wire mul_recent = (FMA != 0) && (|mul_hist);
`endif

    reg tex_pending;                   // a TEX issued in the last cycle (TEX issues every 2 cycles at most)
    reg [3:0] tex_credit;              // TEXC: free request slots in the cache (TEXQ)
`ifdef TG_BIG
    // A TEX is taken off one cycle after its issue: tex_pending keeps the next one back in that cycle anyway. So the count, which sits beside the cache, and "none left", beside the
    // issue logic, both come from registers only (timing: it was issue > count > issue through the whole chip in one cycle)
    wire [3:0] tex_credit_n = tex_credit - ((TEXC && tex_pending) ? 4'd1 : 4'd0) + ((TEXC && tq_pop) ? 4'd1 : 4'd0);
    reg tex_none; reg [WARPS-1:0] tnq /* synthesis syn_preserve = 1 */, okq /* synthesis syn_preserve = 1 */; always @(posedge clk) okq <= emit_okw;      // (tnq: tex_none, a copy a warp, for the choice of the next one; okq: a cycle later: a warp's quads are entered long before its first EMIT; timing)
`endif
    wire mem_claim;                    // SHLSU: the LSU pipeline takes no further memory op
    function automatic is_mem(input [IW-1:0] ins);
        is_mem = is_ld(ins) || is_st(ins);
    endfunction

    reg [WB-1:0] last_issue;
    reg issue_fire;
    reg [WARPS-1:0] iss_rdy, iss_oh;   // iss_oh: the warp that issues, one bit a warp
    // what the issue decision needs to know of an instruction, decoded as it enters ibuf (timing): ibd goes with ibuf
`ifdef TG_BIG
    localparam SWAP = ((DUAL == 3) && (RF2X != 0)) || (RF2X == 2);     // rf_2x: reads half a cycle after the issue's end. LDC, whose constant's address comes from a register, then is in READ for two cycles (s1_l1: the first)
    reg s1_c1, s1_c2; wire s1_q4;      // P4: READ has an ST4 whose registers 1 (s1_q4), 2 (s1_c1), 3 (s1_c2) are asked for
    reg s1_l1; reg s1_bk; wire s1_b = (P2S != 0) ? s1_bk : s1_l1; reg [1:0] s1_sq /* synthesis syn_preserve = 1 */;      // P2S: s1_bk: nobody issues after an LDC or an ST2; s1_sq: READ has an ST2 for the first time
    localparam DW = 30 + 2 * RSVN;
    function automatic [DW-1:0] pdec(input [IW-1:0] ins);
        pdec = {PXD != 0 && is_px(ins), CVD != 0 && is_fp(ins) && fp_i(ins) && !is_px(ins) && (is_fmai(ins) || ins[31:28] == OP_FCVT),      // takes a shared pixel unit, converter (ib_pxs, ib_cvs)
                is_i32(ins) && ins[12],          // the second operand is the immediate (ib_im)
                RCS && RCN != 0 && ins[31:28] == OP_FCVT && ins[11:10] == 2'd3 && ins[35], s_f(ins) || !spr(fs(ins)), !(is_i32(ins) && ins[12]) && (t_f(ins) || !spr(ft(ins))),          // rs, rt come from the register file, not special numbers or the immediate (ib_xr, ib_xt)
                is_mem(ins), is_fp(ins), is_fmul(ins), is_tex(ins), is_emit(ins), is_last(ins), is_br(ins),
                w_int(ins) && (wb_f(ins) || !spr(fd(ins))), wb_f(ins), ins[31:28] == OP_CMP,
                r_rs(ins), r_rt(ins), s_f(ins), t_f(ins), f_src32(ins) && !FR, (ins[31:28] == OP_BR) || w_nzp(ins), (P2S != 0) && is_i32(ins) && ins[11:7] == I_ST && ins[27], is_ldc_f(ins), (is_i32(ins) && ins[11:7] == I_LDK) || is_ldc_f(ins), is_i32b(ins),
`else
    // RF2X = 2: the register file is read half a cycle after the issue's end, from addresses in registers (rf_u2x), so the choice of the warp and the way to the block RAMs are
    // in two cycles. LDC, whose constant's address comes from a register, then is in READ for two cycles (s1_l1: the first)
    localparam SWAP = RF2X == 2;
    reg s1_l1; wire [WARPS-1:0] ib_ldc;
    localparam DW = 24 + 2 * RSVN;
    function automatic [DW-1:0] pdec(input [IW-1:0] ins);
        pdec = {is_mem(ins), is_fp(ins), is_fmul(ins), is_tex(ins), is_emit(ins), is_last(ins), is_br(ins),
                w_int(ins) && (wb_f(ins) || !spr(fd(ins))), wb_f(ins), ins[31:28] == OP_CMP,
                r_rs(ins), r_rt(ins), s_f(ins), t_f(ins), f_src32(ins) && !FR, (ins[31:28] == OP_BR) || w_nzp(ins), 1'b0, is_ldc_f(ins), is_ld(ins), is_i32b(ins),
`endif
                (ins[31:28] == OP_CONST) ? ins[19:16] : (ins[31:28] == OP_BR) ? ins[11:8] : ins[3:0],        // the wait field
                // the write port it takes: bit k - 1 for k cycles from its issue (FMA: 2 late)
                RSVN'(is_f3(ins)) | ((w_int(ins) && (UW || !wb_f(ins))) ? RSVN'(1) << (L_INT - 1 + 32'(SWAP && is_ldc_f(ins))) : (fp_i(ins) && !fp_b(ins)) ? RSVN'(1) << (l_fpi(ins) - 4'd1) : RSVN'(0)),
`ifdef TG_BIG
                (wb_f(ins) && !UW) ? RSVN'(1) << (L_INT - 1 + 32'(SWAP && is_ldc_f(ins))) : (w_fp(ins) && !fp_i(ins)) ? RSVN'(1) << (l_fpf(ins) - 4'd1) : fp_b(ins) ? RSVN'(1) << (l_fpi(ins) - 4'd1) : RSVN'(0)};
    endfunction
    reg [DW-1:0] ibd [WARPS-1:0];
    reg [DW-1:0] nbd [WARPS-1:0];          // LEAN: the next word is decoded once, as it comes, for all warps, and its decoding waits with it (nbuf)
    wire [WARPS-1:0] ib_st2, ib_st4; for (genvar w4 = 0; w4 < WARPS; w4 = w4 + 1) begin : ist4 assign ib_st4[w4] = (P4 != 0) && ib_st2[w4] && ibuf[w4][26]; end
    wire [WARPS-1:0] ib_ldk, ib_ldc;       // ib_ldk: takes the constants' read port in READ (LDK, LDC)
    wire [WARPS-1:0] ib_syn;           // waits for all its warp's writes (they go by the threads that run)
    wire [WARPS-1:0] ib_pxs, ib_cvs, ib_im, ib_xr, ib_xt, ib_mem, ib_fp, ib_fmul, ib_tex, ib_emit, ib_last, ib_br, ib_hw, ib_hf, ib_cmp, ib_rs, ib_rt, ib_sf, ib_tf, ib_s32, ib_nz;
    wire [3:0] ib_wf [WARPS-1:0]; wire [RSVN-1:0] ib_ri [WARPS-1:0], ib_rf [WARPS-1:0];
    generate for (gw = 0; gw < WARPS; gw = gw + 1) begin : ibcls
        wire [3:0] z; assign ib_syn[gw] = z[0]; assign ib_ldk[gw] = z[1]; assign ib_ldc[gw] = z[2]; assign ib_st2[gw] = z[3];
        assign {ib_pxs[gw], ib_cvs[gw], ib_im[gw], ib_rcb[gw], ib_xr[gw], ib_xt[gw], ib_mem[gw], ib_fp[gw], ib_fmul[gw], ib_tex[gw], ib_emit[gw], ib_last[gw], ib_br[gw], ib_hw[gw], ib_hf[gw], ib_cmp[gw],
                ib_rs[gw], ib_rt[gw], ib_sf[gw], ib_tf[gw], ib_s32[gw], ib_nz[gw], z, ib_wf[gw], ib_ri[gw], ib_rf[gw]} = ibd[gw];
    end endgenerate
    wire iss_mem = |(iss_oh & ib_mem), iss_fp = |(iss_oh & ib_fp), iss_fmul = |(iss_oh & ib_fmul), iss_tex = |(iss_oh & ib_tex);
`else
                (wb_f(ins) && !UW) ? RSVN'(1) << (L_INT - 1) : (w_fp(ins) && !fp_i(ins)) ? RSVN'(1) << (l_fpf(ins) - 4'd1) : fp_b(ins) ? RSVN'(1) << (l_fpi(ins) - 4'd1) : RSVN'(0)};
    endfunction
    reg [DW-1:0] ibd [WARPS-1:0], nbd [WARPS-1:0];      // (nbd goes with nbuf)
    wire [DW-1:0] ic_dec;              // ... of the word the instruction cache has now: the one decoder
    wire [WARPS-1:0] ib_ld;
    wire [WARPS-1:0] ib_syn;           // waits for all its warp's writes (they go by the threads that run)
    wire [WARPS-1:0] ib_mem, ib_fp, ib_fmul, ib_tex, ib_emit, ib_last, ib_br, ib_hw, ib_hf, ib_cmp, ib_rs, ib_rt, ib_sf, ib_tf, ib_s32, ib_nz;
    wire [3:0] ib_wf [WARPS-1:0]; wire [RSVN-1:0] ib_ri [WARPS-1:0], ib_rf [WARPS-1:0];
    generate for (gw = 0; gw < WARPS; gw = gw + 1) begin : ibcls
        wire [3:0] z; assign ib_syn[gw] = z[0]; assign ib_ld[gw] = z[1]; assign ib_ldc[gw] = z[2];
        assign {ib_mem[gw], ib_fp[gw], ib_fmul[gw], ib_tex[gw], ib_emit[gw], ib_last[gw], ib_br[gw], ib_hw[gw], ib_hf[gw], ib_cmp[gw],
                ib_rs[gw], ib_rt[gw], ib_sf[gw], ib_tf[gw], ib_s32[gw], ib_nz[gw], z, ib_wf[gw], ib_ri[gw], ib_rf[gw]} = ibd[gw];
    end endgenerate
`endif
    wire [WARPS-1:0] ib_rcp;           // (RCS) FRCP: the only one that writes F so late
    generate for (gw = 0; gw < WARPS; gw = gw + 1) begin : ibrc assign ib_rcp[gw] = ib_rf[gw][RSVN-1-CVD]; end endgenerate
    wire iss_rcp = |(iss_oh & ib_rcp);
`ifndef TG_BIG
    always @(posedge clk) rcp_hist <= (rst_q || !RCS) ? 4'd0 : {rcp_hist[2:0], issue_fire && iss_rcp};
    wire iss_mem = |(iss_oh & ib_mem), iss_fp = |(iss_oh & ib_fp), iss_fmul = |(iss_oh & ib_fmul), iss_tex = |(iss_oh & ib_tex);
`endif
    function automatic [WB-1:0] winc(input [WB-1:0] w);        // the next warp
        winc = (w == WB'(WARPS - 1)) ? '0 : w + 1'b1;
    endfunction
    // the warp looked at first: the last one again (ISSP), or the one after it
`ifdef TG_BIG
    reg r_mode_q; always @(posedge clk) r_mode_q <= r_mode;            // (only who goes first: a cycle late does no harm, and the raster unit may be far away)
    wire [WB-1:0] iss_first = (ISSP && !r_mode_q) ? last_issue : winc(last_issue);
`else
    wire [WB-1:0] iss_first = (ISSP && !r_mode) ? last_issue : winc(last_issue);
`endif
    reg [WB-1:0] issue_w;
    reg [WARPS-1:0] iss_hi;            // the ready warps from iss_first on
`ifdef TG_BIG
    reg [WARPS-1:0] lth, hm /* synthesis syn_preserve = 1 */; wire [WARPS-1:0] lth_n; wire [7:0] pk_oh, pk_hb; wire [3:0] pk_h2; wire pk_any;      // DUAL = 0: lth[w]: w >= last_issue; hm: w >= iss_first (after the last warp: none, and then all are looked at). (timing: no compare)
    // DUAL: iss_ao: the warp whose instruction goes down READ, EXEC, WB; iss_fo: the one whose instruction goes to the FP unit (issue_f, issue_fw); iss_oh: both.
    // Each register file and the constants have one set of read ports: ib_xa, ib_xf: an instruction that needs the other side's
    reg [WARPS-1:0] iss_ao, iss_fo, fhi, ra, rf; reg issue_f; reg [WB-1:0] issue_fw, last_f; reg dprio, clash; reg [1:0] xm;      // xm: 1: this cycle is for one that is not the FP unit's and needs the F file or a constant, 2: for an FP instruction that reads integers
    wire [WARPS-1:0] ib_xa = (ib_rs & ib_sf) | (ib_rt & ib_tf) | ib_ldk, ib_xf = (ib_rs & ~ib_sf) | (ib_rt & ~ib_tf);
    wire [WB-1:0] f_first = winc(last_f);
    wire xm_a = |(iss_rdy & ~ib_fp & ib_xa), xm_f = |(iss_rdy & ib_fp & ib_xf), xm_p = |(iss_rdy & ((ib_fp & ~ib_xf) | (~ib_fp & ~ib_xa)));
    function automatic [WARPS-1:0] low1(input [WARPS-1:0] x); if (DUAL == 0) low1 = x & (~x + 1'b1); else for (int i = 0; i < WARPS; i = i + 1) low1[i] = x[i] && !(|(x & ((WARPS'(1) << i) - 1'b1)));      // (no carry chain: timing)
    endfunction
`endif
    always @(*) begin
        for (int w = 0; w < WARPS; w = w + 1) begin
`ifdef TG_BIG
            iss_rdy[w] = can_issue[w] && !(SWAP && s1_b) && !(ib_fp[w] && (fpw[w] || (!ib_fmul[w] && muw[w]))) && !(CVD != 0 && ib_cvs[w] && cvw[w]) &&
`else
            iss_rdy[w] = can_issue[w] && !(SWAP && s1_l1) && !(ib_fp[w] && fp_recent) && !(ib_fp[w] && !ib_fmul[w] && mul_recent) &&
`endif
`ifdef TG_BIG
                !(ib_tex[w] && (tex_pending || (TEXC && tnq[w]))) && !(ib_emit[w] && !(emit_ok && okq[w])) &&
`else
                !(ib_tex[w] && (tex_pending || (TEXC && tex_credit == 4'd0))) && !(ib_emit[w] && !emit_ok) &&
`endif
                !(SHLSU && ib_mem[w] && (mem_claim || (SMH != 0 && sm_far[w])));
            iss_hi[w] = iss_rdy[w] && WB'(w) >= iss_first;
        end
`ifdef TG_BIG
        ra = iss_rdy & ~ib_fp; rf = iss_rdy & ib_fp; fhi = '0; clash = 1'b0; iss_fo = '0; issue_f = 1'b0; issue_fw = '0;
        if (DUAL == 3) begin
            // (nothing here waits for a warp to be picked: no clash can come)
            ra = ra & (xm[0] ? ib_xa : ~ib_xa) & {WARPS{!xm[1]}}; rf = rf & (xm[1] ? ib_xf : ~ib_xf) & {WARPS{!xm[0]}};
            for (int w = 0; w < WARPS; w = w + 1) begin iss_hi[w] = ra[w] && WB'(w) >= iss_first; fhi[w] = rf[w] && WB'(w) >= f_first; end
            iss_ao = low1((|iss_hi) ? iss_hi : ra); iss_fo = low1((|fhi) ? fhi : rf);
            iss_oh = iss_ao | iss_fo; issue_fire = |ra; issue_f = |rf;
        end else if (DUAL != 0) begin
            if (DUAL == 2 && (|rf) && (|(ra & ~ib_xa))) ra = ra & ~ib_xa;
            for (int w = 0; w < WARPS; w = w + 1) begin iss_hi[w] = ra[w] && WB'(w) >= iss_first; fhi[w] = rf[w] && WB'(w) >= f_first; end
            iss_ao = low1((|iss_hi) ? iss_hi : ra); iss_fo = low1((|fhi) ? fhi : rf);
            clash = (|ra) && (|rf) && ((|(iss_ao & ib_xa)) || (|(iss_fo & ib_xf)));
            if (clash && dprio) iss_fo = '0; else if (clash) iss_ao = '0;
            iss_oh = iss_ao | iss_fo; issue_fire = |iss_ao; issue_f = |iss_fo;
        end else begin
            issue_fire = |iss_rdy;
            iss_hi = iss_rdy & hm; for (int w = 0; w < WARPS; w = w + 1) begin fhi[w] = iss_hi[w] && !(|(iss_hi & ((WARPS'(1) << w) - 1'b1))); rf[w] = iss_rdy[w] && !(|(iss_rdy & ((WARPS'(1) << w) - 1'b1))); end
            iss_oh = WARPS == 8 ? WARPS'(pk_oh) : (|iss_hi) ? fhi : rf; iss_ao = iss_oh;      // (the lowest of each found side by side, no carry chain: timing)
        end
        issue_w = '0;
        for (int w = 0; w < WARPS; w = w + 1) begin if (iss_ao[w]) issue_w = issue_w | WB'(w); if (iss_fo[w]) issue_fw = issue_fw | WB'(w); end
    end
    wire rc_i = (issue_fire || issue_f) && iss_rcp, rc_v = (RK > 4) ? rc_d[RK > 4 ? RK - 5 : 0] : rc_i;      // rc_v: RK - 4 cycles later; from here on it is the FRCP of four cycles
    always @(posedge clk) rcp_hist <= (rst_q || !RCS) ? 4'd0 : {rcp_hist[2:0], rc_v};
    always @(posedge clk) begin rc_d <= (rst_q || !RN) ? '0 : RK'({rc_d, rc_i}); if (rc_i) rc_w <= iss_oh & ~ib_rcb; rc_busy <= RN && !rst_q && (rc_i || (rc_busy && !rc_d[RK-2])); end
    // the first ready warp from hm on, else the first ready one (DUAL = 0, 8 warps): LUTs named as such, three one after the other (timing: synthesis makes five or six of it)
    for (genvar w = 0; w < 8 && WARPS == 8 && DUAL == 0; w = w + 1) begin : pk
        wire hi, lo, nh, r0, r1;       // hi: ready and in hm; nh: a warp below is that; lo: ready, not in hm, no ready one below
        lut4n #(.INIT(16'h8888)) l_hi (.f(hi), .i({2'b00, hm[w], iss_rdy[w]}));
        lut4n #(.INIT(16'hFFFE)) l_nh (.f(nh), .i({w % 2 == 1 && pk_hb[w - w % 2], w > 5 && pk_h2[2], w > 3 && pk_h2[1], w > 1 && pk_h2[0]}));
        lut4n #(.INIT(16'hFFFE)) l_r0 (.f(r0), .i({w > 3 && iss_rdy[3], w > 2 && iss_rdy[2], w > 1 && iss_rdy[1], w > 0 && iss_rdy[0]}));
        lut4n #(.INIT(16'hFFFE)) l_r1 (.f(r1), .i({1'b0, w > 6 && iss_rdy[6], w > 5 && iss_rdy[5], w > 4 && iss_rdy[4]}));
        lut4n #(.INIT(16'h0002)) l_lo (.f(lo), .i({r1, r0, hm[w], iss_rdy[w]}));
        lut4n #(.INIT(16'h2F22)) l_oh (.f(pk_oh[w]), .i({lo, pk_any, nh, hi}));
        assign pk_hb[w] = hi;
    end
    for (genvar i = 0; i < 4 && WARPS == 8 && DUAL == 0; i = i + 1) begin : pk2
        lut4n #(.INIT(16'hF888)) l_h2 (.f(pk_h2[i]), .i({hm[2*i+1], iss_rdy[2*i+1], hm[2*i], iss_rdy[2*i]}));
    end
    if (WARPS == 8 && DUAL == 0) begin : pka lut4n #(.INIT(16'hFFFE)) l_any (.f(pk_any), .i(pk_h2)); end
    else begin : pkn assign pk_any = 1'b0; assign pk_h2 = '0; assign pk_hb = '0; assign pk_oh = '0; end
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && DUAL == 0 && iss_oh != ((|(iss_rdy & hm)) ? (iss_rdy & hm) & (~(iss_rdy & hm) + 1'b1) : iss_rdy & (~iss_rdy + 1'b1))) $display("SB_ERROR t=%0t the picked warp %b of %b, %b", $time, iss_oh, iss_rdy, hm);
`endif
    // lth, hm: what they will be (timing: hm = (ISSP && !r_mode_q) ? lth : lth << 1 stood before the picking)
    for (genvar w = 0; w < WARPS; w = w + 1) begin : lt assign lth_n[w] = rst_q ? w == WARPS - 1 : issue_fire ? |(iss_ao & (WARPS'(2) << w) - 1'b1) : lth[w]; end
    always @(posedge clk) begin lth <= lth_n; hm <= (ISSP && !r_mode) ? lth_n : WARPS'({lth_n, 1'b0}); if (wk_v) hm <= wk_h; end
    // WKP: only the register of who goes first changes, not the choice itself (timing)
    assign wk_v = (WKP != 0) && !rst_q && (|(mem_take & ml_ldl)); for (genvar w = 0; w < WARPS; w = w + 1) begin : wkh assign wk_h[w] = WB'(w) >= wk_w; end
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && WKP == 0 && hm != ((ISSP && !r_mode_q) ? lth : WARPS'({lth, 1'b0}))) $display("SB_ERROR t=%0t hm %b", $time, hm);
`endif
    // (issue_w again, for what it chooses among the warps: one net to all of it was slow. 0..3: a quarter of the instruction each, 5: the warp's block (s1_bid), 4: the rest.
    //  Gowin's synthesis makes one of equal logic whatever syn_keep says; LUTs named as such stay)
    for (genvar q = 0; q < 6; q = q + 1) begin : iwc
        wire [WB-1:0] w;
        for (genvar b = 0; b < WB; b = b + 1) begin : bt
            wire [WARPS-1:0] m; for (genvar i = 0; i < WARPS; i = i + 1) begin : on assign m[i] = iss_ao[i] && ((i >> b) & 1) != 0; end
`ifndef VERILATOR
            if (WARPS == 8) begin : k
                wire [3:0] f = b == 0 ? {iss_ao[7], iss_ao[5], iss_ao[3], iss_ao[1]} : b == 1 ? {iss_ao[7], iss_ao[6], iss_ao[3], iss_ao[2]} : iss_ao[7:4];
                LUT4 #(.INIT(16'hFFFE)) o (.F(w[b]), .I0(f[0]), .I1(f[1]), .I2(f[2]), .I3(f[3]));
            end else
`endif
            begin : g assign w[b] = |m; end
        end
    end
    wire [IW-1:0] ibn; for (genvar q = 0; q < 4; q = q + 1) begin : ibq wire [IW-1:0] x = ibuf[iwc[q].w]; assign ibn[q*(IW/4) +: IW/4] = x[q*(IW/4) +: IW/4]; end
    // PXG: no FP instruction while the units are taken. It also keeps the results in the order of issue (sb_fpc counts on that)
    reg [1:0] px_h; wire iss_pxs = issue_fire && (|(iss_oh & ib_pxs)), sh_n = (PXD != 0 && (iss_pxs || (PXD > 1 && (|px_h))));
    always @(posedge clk) px_h <= (rst_q || PXD < 2) ? 2'd0 : {px_h[0], iss_pxs};
    wire rcp_n = (RCS && (rc_i || rcp_hist[0] || (!RN && (|rcp_hist[2:1])))) || sh_n; wire [FPP:0] fph_n = {fp_hist[FPP-1:0], iss_fp};
    always @(posedge clk) begin
        rcp_rec <= !rst_q && rcp_n;
        fpr_q <= !rst_q && (rcp_n || ((FPP > 1) && (|fph_n[(FPP > 1 ? FPP - 2 : 0):0]))); mul_q <= !rst_q && (FMA != 0) && ((|mul_hist[1:0]) || iss_fmul);
        fpw <= {WARPS{!rst_q && (rcp_n || ((FPP > 1) && (|fph_n[(FPP > 1 ? FPP - 2 : 0):0])))}} | ((CVD != 0 && !rst_q && issue_fire) ? iss_oh & ib_cvs : WARPS'(0));      // (CVG: the same warp's next FP instruction a cycle later: its result must not come first)
        cvw <= {WARPS{CVD != 0 && !rst_q && issue_fire && (|(iss_oh & ib_cvs))}}; muw <= {WARPS{!rst_q && (FMA != 0) && ((|mul_hist[1:0]) || iss_fmul || (RN && rcp_hist[2]))}};
    end
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && (fpr_q != (((FPP > 1) && (|fp_hist[(FPP > 1 ? FPP - 2 : 0):0])) || (RCS && rcp_rec)) || mul_q != ((FMA != 0) && (|mul_hist)))) $display("SB_ERROR t=%0t fpr_q, mul_q", $time);
`endif
    reg [WB+RB-1:0] ad_a1, ad_a2, ad_f1, ad_f2;
    reg [WB+RB-1:0] iss_b1, iss_b2;    // DUAL: the F file's
    reg [WB+RB-1:0] iss_a1, iss_a2;    // RF2X: the register file's read addresses {issue_w, rs}, {issue_w, rt}, straight from iss_oh (timing)
    always @(*) begin
        iss_a1 = '0; iss_a2 = '0; iss_b1 = '0; iss_b2 = '0; ad_a1 = '0; ad_a2 = '0; ad_f1 = '0; ad_f2 = '0;
        // DUAL = 3: one address pair for each of the two instructions; which file's ports they go to is in a register (xm) already (timing: chip-wide wires follow)
        if (DUAL == 3) begin
            for (int w = 0; w < WARPS; w = w + 1) begin
                ad_a1 = ad_a1 | ({WB'(w), fs(ibuf[w])} & {(WB+RB){iss_ao[w]}}); ad_a2 = ad_a2 | ({WB'(w), ft(ibuf[w])} & {(WB+RB){iss_ao[w]}});
                ad_f1 = ad_f1 | ({WB'(w), fs(ibuf[w])} & {(WB+RB){iss_fo[w]}}); ad_f2 = ad_f2 | ({WB'(w), ft(ibuf[w])} & {(WB+RB){iss_fo[w]}});
            end
            iss_a1 = xm[1] ? ad_f1 : ad_a1; iss_a2 = xm[1] ? ad_f2 : ad_a2; iss_b1 = xm[0] ? ad_a1 : ad_f1; iss_b2 = xm[0] ? ad_a2 : ad_f2;
        end else for (int w = 0; w < WARPS; w = w + 1) begin
            iss_b1 = iss_b1 | ({WB'(w), fs(ibuf[w])} & {(WB+RB){iss_fo[w] || (iss_ao[w] && ib_xa[w])}});
            iss_b2 = iss_b2 | ({WB'(w), ft(ibuf[w])} & {(WB+RB){iss_fo[w] || (iss_ao[w] && ib_xa[w])}});
            if (DUAL != 0) begin
                iss_a1 = iss_a1 | ({WB'(w), fs(ibuf[w])} & {(WB+RB){iss_ao[w] || (iss_fo[w] && ib_xf[w])}});
                iss_a2 = iss_a2 | ({WB'(w), ft(ibuf[w])} & {(WB+RB){iss_ao[w] || (iss_fo[w] && ib_xf[w])}});
            end else begin
            iss_a1 = iss_a1 | ({WB'(w), fs(ibuf[w])} & {(WB+RB){iss_oh[w]}});
            iss_a2 = iss_a2 | ({WB'(w), ft(ibuf[w])} & {(WB+RB){iss_oh[w]}});
            end
        end
    end
    reg [WB+RB-1:0] rq_a1, rq_a2, rq_b1, rq_b2;     // SWAP: the read addresses, in READ
    wire iss_f1 = |(iss_oh & ib_sf), iss_f2 = |(iss_oh & ib_tf); reg rq_f1, rq_f2; always @(posedge clk) begin rq_f1 <= iss_f1; rq_f2 <= iss_f2; end      // RF2X = 2: they are F registers
    wire [WB+RB:0] rqu1 [(T+1)/2-1:0], rqu2 [(T+1)/2-1:0];       // UW: a copy for every two lanes (timing; each a register of its own: in an array syn_preserve does nothing)
    // (the warp's number for these: for every four lanes from a LUT of its own, straight from iss_oh; see iwc)
    wire [WB-1:0] rqw [(T+3)/4-1:0];
    for (genvar q = 0; q < (T + 3) / 4; q = q + 1) begin : rqn
`ifndef VERILATOR
        if (WARPS == 8 && DUAL == 0) begin : k
            LUT4 #(.INIT(16'hFFFE)) o0 (.F(rqw[q][0]), .I0(iss_oh[1]), .I1(iss_oh[3]), .I2(iss_oh[5]), .I3(iss_oh[7]));
            LUT4 #(.INIT(16'hFFFE)) o1 (.F(rqw[q][1]), .I0(iss_oh[2]), .I1(iss_oh[3]), .I2(iss_oh[6]), .I3(iss_oh[7]));
            LUT4 #(.INIT(16'hFFFE)) o2 (.F(rqw[q][2]), .I0(iss_oh[4]), .I1(iss_oh[5]), .I2(iss_oh[6]), .I3(iss_oh[7]));
        end else
`endif
        begin : g assign rqw[q] = iss_a1[RB +: WB]; end
    end
    // (what the picked warp's instruction reads, {F, number}: pairs of warps, then all: two LUTs one after the other; as such in synthesis: timing)
    wire [RB:0] rqs1, rqs2;
    for (genvar b = 0; b <= RB; b = b + 1) begin : rqs
        wire [WARPS-1:0] m1, m2;
        for (genvar w = 0; w < WARPS; w = w + 1) begin : on
            wire [RB-1:0] f1 = fs(ibuf[w]), f2 = ft(ibuf[w]); wire [RB:0] g1 = {ib_sf[w], f1}, g2 = {ib_tf[w], f2}; assign m1[w] = g1[b]; assign m2[w] = g2[b];
        end
        if (WARPS == 8 && DUAL == 0) begin : k
            wire [3:0] p1, p2;
            for (genvar i = 0; i < 4; i = i + 1) begin : pr
                lut4n #(.INIT(16'hF888)) a1 (.f(p1[i]), .i({m1[2*i+1], iss_oh[2*i+1], m1[2*i], iss_oh[2*i]}));
                lut4n #(.INIT(16'hF888)) a2 (.f(p2[i]), .i({m2[2*i+1], iss_oh[2*i+1], m2[2*i], iss_oh[2*i]}));
            end
            lut4n #(.INIT(16'hFFFE)) o1 (.f(rqs1[b]), .i(p1));
            lut4n #(.INIT(16'hFFFE)) o2 (.f(rqs2[b]), .i(p2));
        end else begin : g assign rqs1[b] = |(iss_oh & m1); assign rqs2[b] = |(iss_oh & m2); end
    end
    for (genvar q = 0; q < (T + 1) / 2; q = q + 1) begin : rqc
        reg [WB+RB:0] r1 /* synthesis syn_preserve = 1 */, r2 /* synthesis syn_preserve = 1 */;
        always @(posedge clk) r1 <= {rqs1[RB], rqw[q / 2], rqs1[RB-1:0]};
        if (P2S != 0 && P4 != 0) begin : st4      // (an ST4 counts 0, 1, 2, 3 in the two low bits by set and enable alone, no LUT: nobody is picked meanwhile (s1_bk), so rqs2 is 0 when bit 0 has to go back to 0. An ST2: bit 0 is set, bit 1 stays: timing)
            wire sq = s1_sq[(4*q) / (T + 1)];
            always @(posedge clk) begin
                if (sq || s1_c2) r2[0] <= 1'b1; else r2[0] <= rqs2[0];
                if (s1_c1 || s1_c2) r2[1] <= 1'b1; else if (!sq) r2[1] <= rqs2[1];
                if (!(sq || s1_c1 || s1_c2)) r2[WB+RB:2] <= {rqs2[RB], rqw[q / 2], rqs2[RB-1:2]};
            end
`ifdef SB_SIM
            always @(posedge clk) if (!rst_q && (sq || s1_c1 || s1_c2) && ((|iss_oh) || (s1_q4 && r2[1:0] != 2'd0))) $display("SB_ERROR t=%0t ST4: a warp %b picked, or registers %0d", $time, iss_oh, r2[1:0]);
`endif
        end
        else if (P2S != 0) begin : st2 always @(posedge clk) if (s1_sq[(4*q) / (T + 1)]) r2[0] <= 1'b1; else r2 <= {rqs2[RB], rqw[q / 2], rqs2[RB-1:0]}; end      // (ST2's second register: the address stays, its lowest bit is set; enable and set, no LUT: timing)
        else begin : nst2 always @(posedge clk) r2 <= {rqs2[RB], rqw[q / 2], rqs2[RB-1:0]}; end
        assign rqu1[q] = r1; assign rqu2[q] = r2;
    end
    always @(posedge clk) s1_sq <= {2{(P2S != 0) && !rst_q && (|(iss_oh & ib_st2))}};
    assign s1_q4 = (P4 != 0) && s1_sq[0] && s1_ins[26]; always @(posedge clk) begin s1_c1 <= (P4 != 0) && !rst_q && s1_q4; s1_c2 <= (P4 != 0) && !rst_q && s1_c1; end
    always @(posedge clk) begin rq_a1 <= iss_a1; rq_a2 <= iss_a2; rq_b1 <= iss_b1; rq_b2 <= iss_b2; end
`else
        issue_fire = |iss_rdy;
        iss_oh = (|iss_hi) ? iss_hi & (~iss_hi + 1'b1) : iss_rdy & (~iss_rdy + 1'b1);
        issue_w = '0;
        for (int w = 0; w < WARPS; w = w + 1) if (iss_oh[w]) issue_w = issue_w | WB'(w);
    end
    reg [WB+RB-1:0] iss_a1, iss_a2;    // RF2X: the register file's read addresses {issue_w, rs}, {issue_w, rt}, straight from iss_oh (timing)
    reg iss_f1, iss_f2;                // RF2X = 2: they are F registers
    always @(*) begin
        iss_a1 = '0; iss_a2 = '0; iss_f1 = 1'b0; iss_f2 = 1'b0;
        for (int w = 0; w < WARPS; w = w + 1) begin
            iss_a1 = iss_a1 | ({WB'(w), fs(ibuf[w])} & {(WB+RB){iss_oh[w]}});
            iss_a2 = iss_a2 | ({WB'(w), ft(ibuf[w])} & {(WB+RB){iss_oh[w]}});
            iss_f1 = iss_f1 | (ib_sf[w] && iss_oh[w]);
            iss_f2 = iss_f2 | (ib_tf[w] && iss_oh[w]);
        end
    end
    reg [WB+RB:0] rq_a1, rq_a2;        // SWAP: the read addresses, in READ
    always @(posedge clk) begin rq_a1 <= {iss_f1, iss_a1}; rq_a2 <= {iss_f2, iss_a2}; end
`endif
    reg [RSVN-1:0] iss_ri, iss_rf;     // the write ports taken now
    always @(*) begin
        iss_ri = '0; iss_rf = '0;
        for (int w = 0; w < WARPS; w = w + 1) if (iss_oh[w]) begin iss_ri = iss_ri | (ib_ri[w] & RIM); iss_rf = iss_rf | (ib_rf[w] & RFM); end
`ifdef TG_BIG
        if (RK > 4) iss_rf[RSVN-1-CVD] = rc_v;      // (RCN: reserved when the latency is down to what fits)
`endif
    end

`ifdef TG_BIG
    // Pipeline registers
    reg s1_valid; reg [WB-1:0] s1_w; reg [WB-1:0] s1_wi /* synthesis syn_preserve = 1 */, s1_ws /* synthesis syn_preserve = 1 */;      // (s1_ws: for the special numbers; s1_wi: the same for the issue's hazard checks, near them: timing)
    reg [IW-1:0] s1_ins; reg [PB-1:0] s1_pc;
    reg s1f_valid; reg [WB-1:0] s1f_w; reg [IW-1:0] s1f_ins;      // DUAL: the FP unit's instruction in READ, EXEC
    reg s2f_valid; reg [WB-1:0] s2f_w; reg [IW-1:0] s2f_ins; reg [31:0] s2f_rs [T-1:0], s2f_rt [T-1:0];
`else
    // The buffered instructions' words (IPF, SB = 2): in a small RAM, two places a warp (ib_hp: which one ibuf's is), read for the warp that issues.
    // ibuf and nbuf themselves are then needed for rs and rt only (and in simulation)
    localparam IRAM = IPF && ICACHE && SB == 2;
    reg [WARPS-1:0] ib_hp;
    wire ir_we, ir_hp; wire [WB-1:0] ir_w; wire [IW-1:0] ir_d;
    wire iss_hp = |(iss_oh & ib_hp);
    wire [IW-1:0] iss_ins;
    generate if (IRAM) begin : irm
        (* ram_style = "distributed", no_rw_check *) reg [IW-1:0] iram [0:(2 << WB)-1];
        always @(posedge clk) if (ir_we) iram[{ir_w, ir_hp}] <= ir_d;
        assign iss_ins = iram[{issue_w, iss_hp}];
    end else begin : nirm assign iss_ins = ibuf[issue_w]; end endgenerate

    // Pipeline registers
    reg s1_valid; reg [WB-1:0] s1_w; reg [IW-1:0] s1_ins; reg [PB-1:0] s1_pc;
`endif
    reg op_shl, op_shr;                // decoded in READ (timing: they pick the multiplier's operand)
    reg s2_i;                          // I32: opcode 6
    reg [T-1:0] s3_no;                 // ... CMOV: the lanes that do not write
    reg s2_mv, s2_ldq, s2_fpv;         // decoded a cycle early: a memory op / an FP op is in EXEC, LDR
    reg [T-1:0] s2_ten;                // the lanes the warp has (its thread count does not change while it runs)
    reg s2_valid; reg [WB-1:0] s2_w; reg [IW-1:0] s2_ins; reg [PB-1:0] s2_pc;
    // SB = 2: the READ / EXEC instruction's integer-result write, decoded at issue (timing)
    reg s1_hw, s1_hf, s1_cmp, s2_hw, s2_hf, s2_cmp;
    reg [D-1:0] s2_rs [T-1:0];
    reg [D-1:0] s2_rt [T-1:0];
    reg [D-1:0] s2_rs_hi [T-1:0];
    reg [D-1:0] s2_rt_hi [T-1:0];
    reg s3_valid; reg [WB-1:0] s3_w; reg [RB-1:0] s3_rd; reg s3_we; reg s3_nzp_we; reg s3_ret; reg s3_br; reg s3_tk;
    reg s3_f;                          // FPRF: the WB result goes to F (LDC.F, CONST.F)
    reg [D-1:0] s3_val_hi [T-1:0];
    reg [D-1:0] s3_val [T-1:0];
    reg s3_ne;                         // CMP: rs != rt
    reg s3_an;                         // ... and rs < 0 in every lane
    reg [PB-1:0] s3_next_pc;

    // Memory-op state per warp (LSU side)
    (* keep *) reg [WARPS-1:0] mem_busy;   // waiting for LSUs (kept: testbenches count stalls with it)
    reg [WARPS-1:0] mem_rd_en, mem_wr_en;
    reg [WARPS-1:0] mem_kick;          // one-cycle "REQUEST" pulse to the LSUs
    reg [WARPS-1:0] mem_release;       // one-cycle "UPDATE" pulse to return LSUs to IDLE
    reg [RB-1:0] mem_rd [WARPS-1:0];
    reg [D-1:0] mem_addr [NL-1:0];
    reg [D-1:0] mem_data [NL-1:0];
    wire [1:0] lsu_state [NL-1:0];
    wire [D-1:0] lsu_out [NL-1:0];
    wire [D-1:0] lsu_out_hi [T-1:0];   // FPRF: LDR.F's second word
    wire [WARPS-1:0] mem_complete;
    wire [WARPS-1:0] end_fp, end_xi, end_tx;      // LKA: an FP instruction, one whose result is an integer, a TEX of the warp ends in this cycle
    wire [WARPS-1:0] mem_take;         // the finished memory op is done with (SB: its load got the port)

    wire [WARPS-1:0] st_op, st_fpw, st_mem;   // statistics (SB = 2): why a warp did not issue
    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wstate
            assign running[gw] = start[gw] && !done[gw];
            // RF2X (timing): start from a register here (it falls only after done, so done alone stops the warp in time)
            reg start_q; always @(posedge clk) start_q <= start[gw];
            wire run_i = RF2X ? start_q && !done[gw] : running[gw];
            if (SB) begin : sbt
                wire [IW-1:0] in = ibuf[gw];
                wire [RB-1:0] rs = fs(in), rt = ft(in), rd = fd(in);
                wire p = ib_s32[gw];
                wire hz_rs, hz_rt, hz_rd, hz_nzp;
                if (SB == 2) begin : bar
                    // the program's wait field, and integer results still in READ / EXEC / WB
                    wire [3:0] wf = ib_wf[gw];
`ifdef TG_BIG
                    wire w1 = s1_valid && (s1_wi == gw) && s1_hw;
`else
                    wire w1 = s1_valid && (s1_w == gw) && s1_hw;
`endif
                    wire w2 = s2_valid && (s2_w == gw) && s2_hw;
                    wire w3 = s3_valid && (s3_w == gw) && s3_we;
                    wire f1 = s1_hf, f2 = s2_hf, f3 = s3_f;   // which file (FPRF)
                    wire rsf = ib_sf[gw], rtf = ib_tf[gw];
                    wire [RB-1:0] d1 = fd(s1_ins), d2 = fd(s2_ins), d3 = s3_rd;
`ifdef TG_BIG
                    wire [2:0] qs, qt; wire [RB-1:0] dd [2:0]; assign dd[0] = d1; assign dd[1] = d2; assign dd[2] = d3;
                    for (genvar k = 0; k < 3; k = k + 1) begin : eq
                        wire us, ut; eq_l #(.N(RB - 1)) s (.a(rs[RB-1:1]), .b(dd[k][RB-1:1]), .y(us)), t (.a(rt[RB-1:1]), .b(dd[k][RB-1:1]), .y(ut));
                        assign qs[k] = us && (p || rs[0] == dd[k][0]); assign qt[k] = ut && (p || rt[0] == dd[k][0]);       // (p: a pair)
                    end
                    assign hz_rs = ib_rs[gw] && ((w1 && (f1 == rsf) && qs[0]) || (w2 && (f2 == rsf) && qs[1]) || (w3 && (f3 == rsf) && qs[2]));
                    assign hz_rt = ib_rt[gw] && ((w1 && (f1 == rtf) && qt[0]) || (w2 && (f2 == rtf) && qt[1]) || (w3 && (f3 == rtf) && qt[2]));
`else
                    function automatic hit(input [RB-1:0] r, input pr, input v, input [RB-1:0] d);
                        hit = v && (pr ? (r[RB-1:1] == d[RB-1:1]) : (r == d));
                    endfunction
                    wire [2:0] qs, qt; wire [RB-1:0] dd [2:0]; assign dd[0] = d1; assign dd[1] = d2; assign dd[2] = d3;
                    for (genvar k = 0; k < 3; k = k + 1) begin : eq
                        eq_l #(.N(RB)) s (.a(rs), .b(dd[k]), .y(qs[k])), t (.a(rt), .b(dd[k]), .y(qt[k]));
                    end
                    assign hz_rs = FR ? ib_rs[gw] && ((w1 && (f1 == rsf) && qs[0]) || (w2 && (f2 == rsf) && qs[1]) || (w3 && (f3 == rsf) && qs[2])) : ib_rs[gw] && (hit(rs, p, w1 && (f1 == rsf), d1) || hit(rs, p, w2 && (f2 == rsf), d2) || hit(rs, p, w3 && (f3 == rsf), d3));
                    assign hz_rt = FR ? ib_rt[gw] && ((w1 && (f1 == rtf) && qt[0]) || (w2 && (f2 == rtf) && qt[1]) || (w3 && (f3 == rtf) && qt[2])) : ib_rt[gw] && (hit(rt, p, w1 && (f1 == rtf), d1) || hit(rt, p, w2 && (f2 == rtf), d2) || hit(rt, p, w3 && (f3 == rtf), d3));
`endif
                    assign hz_rd = ((wf[1:0] != 2'd3) && (sb_fpq[gw] > {1'b0, wf[1:0]})) || (!wf[2] && sb_ld[gw]) || (!wf[3] && (sb_tex[gw] || rcx[gw]));
                    assign st_op[gw] = hz_rs || hz_rt;
                    assign st_fpw[gw] = (wf[1:0] != 2'd3) && (sb_fpq[gw] > {1'b0, wf[1:0]});
                    assign st_mem[gw] = (!wf[2] && sb_ld[gw]) || (!OVM && ib_mem[gw] && sb_mem[gw]);
                    assign hz_nzp = ib_nz[gw] &&
`ifdef TG_BIG
                                    ((s1_valid && s1_wi == gw && s1_cmp) ||
`else
                                    ((s1_valid && s1_w == gw && s1_cmp) ||
`endif
                                     (s2_valid && s2_w == gw && s2_cmp) || (s3_valid && s3_w == gw && s3_nzp_we));
                end else begin : reg_sb
                    assign st_op[gw] = 1'b0; assign st_fpw[gw] = 1'b0; assign st_mem[gw] = 1'b0;
                    assign hz_rs = !SBX[0] && r_rs(in) && (sb_busy[gw][rs] || (p && sb_busy[gw][rs | 5'd1]));
                    assign hz_rt = !SBX[0] && r_rt(in) && (sb_busy[gw][rt] || (p && sb_busy[gw][rt | 5'd1]));
                    assign hz_rd = !SBX[0] && w_reg(in) && (sb_busy[gw][rd] || (f_wide(in) && sb_busy[gw][rd | 5'd1]));
                    assign hz_nzp = ((in[31:28] == OP_BR) || w_nzp(in)) && sb_nzp[gw];
                end
                // a TEX result never meets another write of its warp: TEX issues with no writes
                // reserved, and nothing that writes at WB or from the FP unit issues while it is out
                wire hz_port = FR ? (((rsv_i >> 1) & ib_ri[gw]) != '0) || (((rsv_f >> 1) & ib_rf[gw]) != '0) :
                               !SBX[2] && ((w_int(in) && sb_rsv[gw][L_INT]) ||
                               (w_fp(in) && sb_rsv[gw][(FMA != 0 && in[31:28] == OP_FMUL) ? L_FPM : L_FP]) ||
                               (!SBX[1] && is_tex(in) && (sb_rsv[gw] != '0)) ||
                               (!SBX[1] && (w_int(in) || w_fp(in)) && sb_tex[gw]));
`ifdef TG_BIG
                wire sb_empty = ((SB == 2) ? (sb_fpq[gw] == 3'd0 && !(s1_valid && s1_wi == gw) && !(s2_valid && s2_w == gw) && !(s3_valid && s3_w == gw))
`else
                wire sb_empty = ((SB == 2) ? (sb_fpq[gw] == 3'd0 && !(s1_valid && s1_w == gw) && !(s2_valid && s2_w == gw) && !(s3_valid && s3_w == gw))
`endif
                                           : ((sb_busy[gw] == 32'd0) && !sb_nzp[gw])) && !sb_mem[gw] && !sb_tex[gw] && !rcx[gw] && !sb_br[gw];
                assign sb_ok[gw] = !sb_br[gw] && !hz_rs && !hz_rt && !hz_rd && !hz_nzp && !hz_port &&
                                   !((ib_last[gw] || ib_syn[gw]) && !sb_empty) && !(!OVM && ib_mem[gw] && sb_mem[gw]) && !(ib_tex[gw] && sb_tex[gw]);
                assign fetch_target[gw] = sb_br[gw] ? pc[gw] + PB'(1) : pc[gw];
`ifdef TG_BIG
                if (LKA != 0 && SB == 2 && FR && ICACHE != 0) begin : la
                    // in the next cycle s2 and s3 hold what s1 and s2 hold now, and s1 what issues now: nothing of this warp (c: ibuf's instruction stays), or ibuf's (n: nbuf's is the next one)
                    wire v1 = s1_valid && (s1_wi == gw), v2 = s2_valid && (s2_w == gw), v3 = s3_valid && (s3_w == gw);
                    wire [RB-1:0] r1 = fd(s1_ins), r2 = fd(s2_ins);
                    function automatic hz(input v, input vf, input [RB-1:0] d, input u, input f, input [RB-1:0] r); hz = v && u && (vf == f) && (d == r); endfunction
                    wire c_go = run_i && !warp_reset[gw] && !sb_br[gw] && ib_pc[gw];
                    wire [3:0] cw = ib_wf[gw];
                    // (what is written in this cycle is there for the next one)
                    wire d1 = RN ? end_n[gw] : end_fp[gw], d2 = end_xi[gw]; wire [2:0] dn = {1'b0, d1 && d2, d1 ^ d2};
                    wire ldw = ((NB != 0) ? sb_lq[gw] : 2'(sb_lc[gw])) != {1'b0, LKW && mem_take[gw] && ml_ldl[gw]}, mmw = sb_mc[gw] != SCW'(LKW && mem_take[gw]), txw = sb_tex[gw] && !(LKW && end_tx[gw]);
                    wire [3:0] fpw [2:0]; for (genvar k = 0; k < 3; k = k + 1) begin : fw assign fpw[k] = 4'(k) + (LKW ? 4'(dn) : 4'd0); end
                    wire [2:0] fgt, fge; for (genvar k = 0; k < 3; k = k + 1) begin : fc assign fgt[k] = sb_fpc[gw] > fpw[k]; assign fge[k] = sb_fpc[gw] >= fpw[k]; end      // more than k are on their way still; that with one more
                    wire c_op = hz(v1 && s1_hw, s1_hf, r1, ib_rs[gw], ib_sf[gw], rs) || hz(v2 && s2_hw, s2_hf, r2, ib_rs[gw], ib_sf[gw], rs) ||
                                hz(v1 && s1_hw, s1_hf, r1 | RB'({ib_st4[gw], ib_st2[gw]}), ib_rt[gw], ib_tf[gw], rt | RB'({ib_st4[gw], ib_st2[gw]})) || hz(v2 && s2_hw, s2_hf, r2, ib_rt[gw], ib_tf[gw], rt) || (ib_nz[gw] && ((v1 && s1_cmp) || (v2 && s2_cmp)));
                    wire f3_w = (FM3 != 0) && v1 && s1_hw && s1_hf;
                    wire c_wt = (ib_ri[gw][0] && (f3_w || f3h)) || ((cw[1:0] != 2'd3) && fgt[cw[1:0]]) || (!cw[2] && ldw) || (!cw[3] && (txw || rcx[gw])) || (!OVM && ib_mem[gw] && mmw) || (ib_tex[gw] && txw);
                    wire c_em = sb_fpq[gw] == 3'd0 && !v1 && !v2 && !v3 && !sb_mem[gw] && !sb_tex[gw] && !rcx[gw];
                    wire c_ok = !(rc_busy && (ib_rcp[gw] || (rc_w[gw] && ib_fp[gw]))) && c_go && ibuf_valid[gw] && !c_op && !c_wt && !((ib_last[gw] || ib_syn[gw]) && !c_em);
                    wire [IW-1:0] ni = nbuf[gw]; wire [RB-1:0] ns = fs(ni), nt = ft(ni); wire i_ld = is_ld(in);
                    wire n_rcb, n_xr, n_xt, n_mem, n_fp, n_fmul, n_tex, n_emit, n_last, n_br, n_hw, n_hf, n_cmp, n_rs, n_rt, n_sf, n_tf, n_s32, n_nz; wire [3:0] n_z, nw; wire [RSVN-1:0] n_ri, n_rf;
                    assign {n_rcb, n_xr, n_xt, n_mem, n_fp, n_fmul, n_tex, n_emit, n_last, n_br, n_hw, n_hf, n_cmp, n_rs, n_rt, n_sf, n_tf, n_s32, n_nz, n_z, nw, n_ri, n_rf} = nbd[gw];
                    wire [RB-1:0] n_m4 = RB'({(P4 != 0) && n_z[3] && ni[26], n_z[3]});      // (an ST2's, an ST4's registers)
                    wire n_op /* synthesis syn_keep = 1 */ = hz(v1 && s1_hw, s1_hf, r1, n_rs, n_sf, ns) || hz(v2 && s2_hw, s2_hf, r2, n_rs, n_sf, ns) || hz(ib_hw[gw], ib_hf[gw], rd, n_rs, n_sf, ns) ||
                                hz(v1 && s1_hw, s1_hf, r1 | n_m4, n_rt, n_tf, nt | n_m4) || hz(v2 && s2_hw, s2_hf, r2, n_rt, n_tf, nt) || hz(ib_hw[gw], ib_hf[gw], rd | n_m4, n_rt, n_tf, nt | n_m4) || (n_nz && (ib_cmp[gw] || (v1 && s1_cmp) || (v2 && s2_cmp)));
                    wire n_wt /* synthesis syn_keep = 1 */ = (n_ri[0] && (f3_w || f3h || ((FM3 != 0) && ib_hw[gw] && ib_hf[gw]))) || ((nw[1:0] != 2'd3) && (ib_fp[gw] && !ib_rcb[gw] ? fge[nw[1:0]] : fgt[nw[1:0]])) || (!nw[2] && (ldw || i_ld)) || (!nw[3] && (txw || ib_tex[gw] || rcx[gw] || ib_rcb[gw])) ||
                                (!OVM && n_mem && (mmw || ib_mem[gw])) || (n_tex && (txw || ib_tex[gw]));
                    wire n_ok = LKA > 1 && UW && PF && c_go && nbuf_valid[gw] && !ib_br[gw] && !ib_last[gw] && !n_last && !n_z[0] && !n_op && !n_wt && !(rc_busy && (n_rf[RSVN-1-CVD] || (rc_w[gw] && n_fp)));
                    // the write ports, looked at in the cycle before: what is reserved by then, moved on by one. An instruction that issues now can only take the port of the next one if its
                    // latency is one more than that one's: LDC.F and integers. That alone is left for the cycle itself (timing)
                    wire c_pt = (|((rsv_i >> 2) & RIM & ib_ri[gw])) || (|((rsv_f >> 2) & RFM & ib_rf[gw])), n_pt = (|((rsv_i >> 2) & RIM & n_ri)) || (|((rsv_f >> 2) & RFM & n_rf));
                    wire l_pt = (|((rsv_i >> 1) & RIM & (RIM >> 1) & ib_ri[gw])) || (|((rsv_f >> 1) & RFM & (RFM >> 1) & ib_rf[gw]));
                    always @(posedge clk) rdy_q[gw] <= !rst_q && (iss_oh[gw] ? n_ok && !n_pt : c_ok && !c_pt);
                    assign can_issue[gw] = rdy_q[gw] && !l_pt;
`ifdef SB_SIM
                    reg rdy_o; always @(posedge clk) rdy_o <= !rst_q && (iss_oh[gw] ? n_ok : c_ok);
                    always @(posedge clk) if (!rst_q && ((rdy_o && !hz_port) != can_issue[gw] || (ib_ri[gw] & ~RIM) != '0 || (ib_rf[gw] & ~RFM) != '0)) $display("SB_ERROR t=%0t warp %0d: the ports, looked at ahead", $time, gw);
`endif
`ifdef SB_SIM
                    always @(posedge clk) if (!rst_q && can_issue[gw] && !(run_i && sb_ok[gw] && ibuf_valid[gw] && ib_pc[gw])) $display("SB_ERROR t=%0t warp %0d: ready ahead, but it has to wait", $time, gw);
`endif
                end else begin : nla always @(*) rdy_q[gw] = 1'b0; assign can_issue[gw] = run_i && sb_ok[gw] && ibuf_valid[gw] && ib_pc[gw]; end
`else
                assign can_issue[gw] = run_i && sb_ok[gw] && ibuf_valid[gw] && ib_pc[gw];
`endif
                assign next_target[gw] = (s3_valid && s3_w == gw && s3_br && s3_tk) ? s3_next_pc :
                                         (iss_oh[gw] || sb_br[gw]) ? pc[gw] + PB'(1) : pc[gw];
            end else begin : nsb
                wire [IW-1:0] in = ibuf[gw];
                assign st_op[gw] = 1'b0; assign st_fpw[gw] = 1'b0; assign st_mem[gw] = 1'b0;
                wire port_fr = FR && ((w_int(in) && (wb_f(in) ? rsv_f[L_INT] : rsv_i[L_INT])) ||
                                      (w_fp(in) && (fp_i(in) ? rsv_i[l_fpi(in)] : rsv_f[l_fpf(in)])));
                assign sb_ok[gw] = 1'b1;
                assign fetch_target[gw] = inflight[gw] ? pc[gw] + PB'(1) : pc[gw];
                assign can_issue[gw] = running[gw] && !inflight[gw] && ibuf_valid[gw] && (ibuf_pc[gw] == pc[gw]) && !port_fr;
                assign next_target[gw] = (s3_valid && s3_w == gw) ? s3_next_pc :
                                         mem_complete[gw] ? pc[gw] + PB'(1) : fetch_target[gw];
            end
        end
    endgenerate

    // ------------------------------------------------------------------
    // LSUs
    // ------------------------------------------------------------------
    generate if (!SHLSU) begin : nwk assign wk_w = '0; end endgenerate
    generate if (SHLSU) begin : shlsu
        // One LSU of T lanes for the whole core, like the FP unit, as a pipeline for the memory ops
        // (of any warp with MPW, else one a warp), in order:
        //   P  waits for the ports (only when Q is taken as the op leaves EXEC; PQ: every op goes through P, a cycle more when Q is free, but
        //      Q's registers then have one source: 55 LUTs a lane)
        //   Q  drives the data ports (lane l: port l); its answers go into R
        //   R  a finished op: its results wait for the register file port
        // Issue lets two ops past it that have not finished Q (mu_cnt), so P always has room.
        // A load answered while R still holds the op before is not taken: its request stays and
        // is answered again.
        localparam RG = (T + 3) / 4; localparam EVF = EVENF && WRD && FR, PQ = (RF2X == 2) && !MEMQ;
        reg [1:0] mu_cnt; localparam QED = UW;
        reg p_v, p_two, p_ld, q_v, q_two, q_ld, r_v; reg q_ldm /* synthesis syn_preserve = 1 */;      // (q_ldm: q_ld again, for the request to the memory alone; timing)
        reg [WB-1:0] p_w, q_w, mu_w;                        // mu_w: R's warp
        reg [RB-1:0] p_rd, q_rd, r_rd; reg r_two, r_ld;        // data register, two words, a load
        reg p_f, q_f, r_f;                                     // FPRF: the register is in F
        wire s2_two = FR && (s2_ins[4] || s2_i);
        reg [T-1:0] p_en, q_en, q_done, q_ph, q_again;      // q_en: lanes asking now, q_done: lanes finished
        reg [DATA_MEM_ADDR_BITS-1:0] p_addr [T-1:0], q_addr [T-1:0];
        reg [D-1:0] p_wd [T-1:0], p_wd_hi [T-1:0], q_wd [T-1:0], q_wd_hi [T-1:0];
        reg [D-1:0] mu_out [T-1:0], mu_out_hi [T-1:0];
        wire s2_m = s2_mv;
        wire s2_ld = s2_ldq; wire s2_pr = s2_i && (s2_ld ? P2L != 0 && s2_ins[17] : P2S != 0 && s2_ins[27]);      // a pair
        // P2L: r_pr: R has a pair whose first word is not written yet: nothing else may come into R. Then r_ph (for every four lanes: timing): its second word goes, out of mu_o2
        reg q_pr; wire [RG-1:0] r_prq, r_ph; wire r_pr = r_prq[0]; reg [((P4 % 2 != 0) ? 96 : 32)-1:0] mu_o2 [T-1:0];      // (P4 = 1: mu_o2's next word moves to the front; 3: it stays, r_sl chooses)
        reg [1:0] r_sl [RG-1:0] /* synthesis syn_preserve = 1 */;
        wire s2_p4 = (P4 != 0) && s2_pr && (s2_ld ? P4 % 2 != 0 && s2_ins[16] : s2_ins[26]); reg q_p4, r_p4; reg [1:0] r_pn; wire r_mr = (P4 != 0) && r_p4 && r_pn != 2'd2;      // P4: r_pn: words of R that are written; r_mr: after this one another comes
        // (UW: R's result is taken unless the port is reserved or a TEX answer goes first, said by registers of its own; mem_take is the same: timing)
        // (what R waits for, once for every four lanes: one for all went to 236 readers; timing)
        reg [RG-1:0] iwlq /* synthesis syn_preserve = 1 */, rvq /* synthesis syn_preserve = 1 */, rldq /* synthesis syn_preserve = 1 */; wire [RG-1:0] r_okq;
        reg iwl /* synthesis syn_preserve = 1 */; wire iwl_n = !rst_q && (rsv_i[1] || iss_ri[0] || (RASTER && preload_nx[0] && !(preload_nx[1] && rsv_f[1]))); always @(posedge clk) begin iwl <= iwl_n; iwlq <= {RG{iwl_n}}; end
        wire r_ok = (UW && FR && TEXC) ? !r_v || !r_ld || !(iwl || r_pr || (RASTER && tr_v2[0])) : !r_v || mem_take[mu_w];
        for (genvar q = 0; q < RG; q = q + 1) begin : rok assign r_okq[q] = (UW && FR && TEXC && P2L != 0) ? !rldq[q] || !(iwlq[q] || r_prq[q] || (RASTER && tr_v2[q])) : (UW && FR && TEXC) ? !rvq[q] || !rldq[q] || !(iwlq[q] || (RASTER && tr_v2[q])) : r_ok; end
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && r_okq != {RG{r_ok}}) $display("SB_ERROR t=%0t LSU: r_okq", $time);
        always @(posedge clk) if (!rst_q && r_ok != (!r_v || (mem_take[mu_w] && !r_pr))) $display("SB_ERROR t=%0t LSU: r_ok", $time);
`endif
        // FPRF: LDR.F / STR.F move two words (k, k + 1): a lane goes again for the second (q_again)
        // unless one access has both (WRD, even address). EVF: the address is always even (a rule for programs)
        wire [T-1:0] q_ans, q_fst, q_last, s2_en;
        wire [DATA_MEM_ADDR_BITS-1:0] s2_a [T-1:0];
        for (gl = 0; gl < T; gl = gl + 1) begin : qans
            assign s2_en[gl] = s2_ten[gl];
            // 18-bit data addresses: region ins[12:11], offset ins[10:5] (LDR / STR rs, #k, @r)
            // I32, more than 18 bits: LD / ST have the sum's low bits; its top bit set: the rest is an address of the whole memory, else [17:0] as ever
            assign s2_a[gl] = (DATA_MEM_ADDR_BITS > D) ?
                ((I32 != 0) ? DATA_MEM_ADDR_BITS'({s2_i ? s2_rs_hi[gl] : {14'd0, s2_ins[12:11]}, s2_rs[gl]} + (s2_i ? imm(s2_ins) : {26'd0, s2_ins[10:5]})) :
                 {s2_ins[12:11], s2_rs[gl] + {{(D-6){1'b0}}, s2_ins[10:5]}}) : s2_rs[gl][DATA_MEM_ADDR_BITS-1:0];
            assign q_ans[gl] = q_v && q_en[gl] && (q_ld ? (data_mem_read_ready[gl] && r_okq[gl / 4]) : data_mem_write_ready[gl]);
            assign q_fst[gl] = !EVF && q_two && !q_ph[gl];
            assign q_last[gl] = q_ans[gl] && (!q_fst[gl] || (WRD && !q_addr[gl][0]));
        end
        // SMH: the data memory answers in order, so a load of a slot 128 or more ahead of the oldest one in use would wait for ever: nobody could finish that one.
        // A warp whose last such load was 65 (in steps of 32: 3) or more ahead issues no memory op until the others are nearer; its next slot, up to 32 further, is then within the 128
        localparam SMB = (SMH > 1) ? SMH : 10, RGB = (DATA_MEM_ADDR_BITS > 18) ? 17 : DATA_MEM_ADDR_BITS - 1;
        // (lane 0 speaks for the warp, if it takes part: the address of one that waits in a branch says nothing)
        reg [WARPS-1:0] far_v, fa0, fa1, fa2;           // (bits, not a small RAM)
        function automatic f24(input [2:0] d); f24 = d == 3'd2 || d == 3'd3 || d == 3'd4; endfunction      // (the last slot of a warp that goes on is at most 255 ahead: its next one, 256 further, is in the ring)
        function automatic f34(input [2:0] a, input [2:0] b);           // a - b (mod 8) is 3 or 4 (no carry chain)
            f34 = ((a[2] ^ b[2] ^ (a[1] ? b[1] && !a[0] && b[0] : b[1] || (!a[0] && b[0]))) != (a[1] ^ b[1] ^ (!a[0] && b[0]))) && ((a[1] ^ b[1] ^ (!a[0] && b[0])) == (a[0] ^ b[0]));
        endfunction
        // (a wild address may look like that too, and then nobody comes nearer: after 2^14 cycles without any memory op they go on)
        reg [13:0] fst; always @(posedge clk) fst <= rst_q || !(|sm_far) || q_v ? '0 : fst + 1'b1;
        always @(posedge clk) for (int w = 0; w < WARPS; w = w + 1) begin
            if (rst_q || warp_reset[w] || (&fst)) far_v[w] <= 1'b0;
            else if (SMH && q_v && q_ld && q_en[0] && q_w == w[WB-1:0] && DATA_MEM_ADDR_BITS > 16 && q_addr[0][RGB -: 2] == 2'd2 && !(DATA_MEM_ADDR_BITS > 18 && (q_addr[0][DATA_MEM_ADDR_BITS-1] || q_addr[0][(DATA_MEM_ADDR_BITS > 22) ? 22 : 0]))) begin far_v[w] <= 1'b1; {fa2[w], fa1[w], fa0[w]} <= q_addr[0][SMB +: 3]; end
            sm_far[w] <= SMH && far_v[w] && !warp_reset[w] && (SMF ? f24({fa2[w], fa1[w], fa0[w]} - sm_out) : f34({fa2[w], fa1[w], fa0[w]}, sm_out));
        end
        wire q_end = q_v && r_ok && (&(q_done | q_last));
        // NB: the cache says of a lane that its line is on its way (dm_rm, as miss dm_rm_id): it asks no more until dm_busy says that the line is there. When all the others are answered the op can go
        // aside (q_park): those answered are written back now, the rest later (r_l, r_nm), so a place only keeps which lanes wait for which misses (sl_*). Addresses and data of all ops lie in
        // LUT RAMs from EXEC on (tab; an op has the same row all the time), Q reads them from there; P, two deep, and the places are only the order.
        // An op passes one that is aside only if that is another warp's or both are loads.
        // A line stays in the cache until somebody has used it. Who wants its place is told (dm_rm_sp), and lets a waiting op go first that can go on: else they would stand in each other's way for ever
        wire q_park, q_rdy, q_rep, nx_v, nx_ld; wire [T-1:0] nx_en, q_mis; wire [DATA_MEM_ADDR_BITS-1:0] nx_a [T-1:0]; wire r_l; wire [T-1:0] r_nm;      // q_rep: this op has been aside; nx: what Q gets
        wire q_free = !q_v || q_end || q_park; assign wk_w = mu_w;
`ifdef TG_BIG
        wire [(T+3)/4-1:0] qtk /* synthesis syn_keep=1 */; for (gl = 0; gl < (T+3)/4; gl = gl + 1) begin : qtc assign qtk[gl] = !q_v || (&(q_done | q_last)); end     // (one for every four lanes' registers: 960 of them; timing)
        reg [T-1:0] qv2 /* synthesis syn_preserve = 1 */;
        wire [T-1:0] qt2 /* synthesis syn_keep=1 */; for (gl = 0; gl < T; gl = gl + 1) begin : qt2c assign qt2[gl] = !qv2[gl] || (&(q_done | q_last)) || q_park; end       // (PQ && EVF: one for every lane, each from a q_v of its own, or the synthesis makes one of them; and no reset in it; timing)
        wire q_take = !q_v || (&(q_done | q_last));         // addresses and data: also while the result still waits for its write port (P keeps them, so again the same; timing)
`else
        wire pq = STQ || p_v;                                  // Q is filled from P (STQ: always)
`endif
        reg mc_q /* synthesis syn_preserve = 1 */; wire q_fi; reg qe; always @(posedge clk) qe <= !rst_q && (q_end || q_park) && !q_rep && !q_fi;      // (Q's end counts a cycle later: the way from the data memory's answers to the choice of a warp was the slowest: timing)
        wire q_ec = QED ? qe : q_end; wire [1:0] mu_n = mu_cnt + 2'(iss_mem) - 2'(q_ec); always @(posedge clk) mc_q <= !rst_q && mu_n[1];
        assign mem_claim = mc_q;      // (= mu_cnt[1], a register of its own that can sit beside the choice of a warp: timing)
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && mc_q != mu_cnt[1]) $display("SB_ERROR t=%0t mc_q", $time);
`endif
        // dm_h, dm_hv: the first lane of the op that asks, in the first cycle it asks (timing: the data cache needs not look for it)
        if (NB == 0) begin : q0
        assign dm_hv = 1'b0, dm_h = '0, dm_nx = '0, dm_p2 = '0, dm_w2 = '0, q_fi = 1'b0;
        assign q_park = 1'b0, q_rdy = 1'b0, q_rep = 1'b0, nx_v = p_v, nx_ld = p_ld, nx_en = p_en, q_mis = '0, r_l = 1'b1, r_nm = '0;
        for (gl = 0; gl < T; gl = gl + 1) begin : nxa assign nx_a[gl] = p_addr[gl]; end
        always @(posedge clk) begin
`ifdef TG_BIG
            if (PQ && EVF) for (int l = 0; l < T; l = l + 1) if (qt2[l]) begin q_addr[l] <= p_addr[l]; q_wd[l] <= p_wd[l]; q_wd_hi[l] <= p_wd_hi[l]; end
`endif
            if (rst_q) begin
                p_v <= 1'b0; q_v <= 1'b0;
`ifdef TG_BIG
                qv2 <= '0;
`endif
                r_v <= 1'b0; rvq <= '0; mu_cnt <= '0; q_en <= '0; q_again <= '0;
            end else begin
                mu_cnt <= mu_cnt + 2'(iss_mem) - 2'(q_ec);
                // R
                if (q_end) begin r_v <= 1'b1; rvq <= '1; rldq <= {RG{q_ld}}; mu_w <= q_w; r_rd <= q_rd; r_two <= q_two; r_f <= q_f; r_ld <= q_ld; end
                else if (mem_take[mu_w]) begin r_v <= 1'b0; rvq <= '0; end
                // Q
                for (int l = 0; l < T; l = l + 1) begin
                    if (q_ans[l] && q_ld) begin
                        if (EVF || !q_ph[l]) mu_out[l] <= data_mem_read_data[l];
                        if (!EVF && q_ph[l]) mu_out_hi[l] <= data_mem_read_data[l];
                        else if (WRD) mu_out_hi[l] <= data_mem_read_data_hi[l];
                    end
                    if (q_ans[l]) begin
                        q_en[l] <= 1'b0;
                        if (q_last[l]) q_done[l] <= 1'b1;
                        else if (!EVF) begin q_ph[l] <= 1'b1; q_again[l] <= 1'b1; end
                    end
                    if (!EVF && q_again[l]) begin     // the second word, a cycle later (EVF: there is none, but the synthesis does not see it: 60 LUTs a lane)
                        q_again[l] <= 1'b0; q_en[l] <= 1'b1;
                        q_addr[l] <= q_addr[l] + 1'b1;
                        q_wd[l] <= q_wd_hi[l];
                    end
                end
                if (q_free) begin
`ifdef TG_BIG
                    q_v <= p_v || (s2_m && !PQ); qv2 <= {T{p_v || (s2_m && !PQ)}};
                    q_w <= (p_v || PQ) ? p_w : s2_w; q_rd <= (p_v || PQ) ? p_rd : fd(s2_ins);
                    q_two <= (p_v || PQ) ? p_two : s2_two; q_f <= (p_v || PQ) ? p_f : (FR && s2_ins[4]);
                    q_ld <= (p_v || PQ) ? p_ld : s2_ld; q_ldm <= (p_v || PQ) ? p_ld : s2_ld;
                    q_en <= (p_v || PQ) ? p_en : s2_en; q_done <= ~((p_v || PQ) ? p_en : s2_en);
                    q_ph <= '0; q_again <= '0;
                end
                    for (int l = 0; l < T; l = l + 1) if (!(PQ && EVF) && (PQ ? qtk[l / 4] : q_free)) begin
                        q_addr[l] <= (p_v || PQ) ? p_addr[l] : s2_a[l];
                        q_wd[l] <= (p_v || PQ) ? p_wd[l] : s2_rt[l];
                        q_wd_hi[l] <= (p_v || PQ) ? p_wd_hi[l] : s2_rt_hi[l];
                    end
                // P
                p_v <= (p_v && !q_free) || (s2_m && (PQ || p_v || !q_free));
`else
                    q_v <= p_v || (!STQ && s2_m);
                    q_w <= pq ? p_w : s2_w; q_rd <= pq ? p_rd : fd(s2_ins);
                    q_two <= pq ? p_two : s2_two; q_f <= pq ? p_f : (FR && s2_ins[4]);
                    q_ld <= pq ? p_ld : s2_ld; q_ldm <= pq ? p_ld : s2_ld;
                    q_en <= pq ? p_en : s2_en; q_done <= ~(pq ? p_en : s2_en);
                    q_ph <= '0; q_again <= '0;
                    for (int l = 0; l < T; l = l + 1) begin
                        q_addr[l] <= pq ? p_addr[l] : s2_a[l];
                        q_wd[l] <= pq ? p_wd[l] : s2_rt[l];
                        q_wd_hi[l] <= pq ? p_wd_hi[l] : s2_rt_hi[l];
                    end
                end
                // P
                p_v <= (p_v && !q_free) || (s2_m && (STQ || p_v || !q_free));
`endif
                if (s2_m) begin
                    p_w <= s2_w; p_rd <= fd(s2_ins); p_two <= s2_two; p_f <= FR && s2_ins[4]; p_ld <= s2_ld; p_en <= s2_en;
                    for (int l = 0; l < T; l = l + 1) begin
                        p_addr[l] <= s2_a[l]; p_wd[l] <= s2_rt[l]; p_wd_hi[l] <= s2_rt_hi[l];
                    end
                end
            end
        end
        end else begin : qn
            localparam SB_ = (NS > 1) ? $clog2(NS) : 1, NE = (NS > 4) ? 16 : 8, EB = $clog2(NE), EX = EB + 32'(P4 >= 4), PH = (P4H != 0 && P4 % 4 != 0 && P4 < 4) ? 1 : 0, EY = EX + PH;      // rows of tab: NS places, one in Q, two in P, one that is filled in next, and one that became free a cycle ago
            // the order: P
            reg [1:0] pn; reg ph, pt; reg [2*((T+3)/4)-1:0] phq /* synthesis syn_preserve = 1 */;     // phq: ph for every four lanes, for the addresses and for the data (timing)
            reg [WB-1:0] pf_w [1:0]; reg [RB-1:0] pf_rd [1:0]; reg [T-1:0] pf_en [1:0]; reg [1:0] pf_two, pf_f, pf_ld, pf_pr; reg [EB-1:0] pf_e [1:0];
            // P4 = 4: an ST4 stays at P's head after it has gone into Q once (stay) and goes again for its other two words (pf_hi), 8 bytes on: two ST2s out of one instruction. Their words lie
            // in the upper half of the data's RAMs, in the same row (the top bit of EX); the address is the same but for bit 2. The second does not wait for the first when that goes aside; the row is
            // free when both are through (eu has a bit for each), and only the second counts in mu_cnt
            reg [1:0] pf_hi, pf_st; wire stay = (P4 >= 4) && pf_st[ph] && !pf_hi[ph];
            // the places
            reg [NS-1:0] sl_v, sl_r, sl_two, sl_f, sl_ld, sl_pr; reg [WB-1:0] sl_w [NS-1:0]; reg [RB-1:0] sl_rd [NS-1:0]; reg [T-1:0] sl_en [NS-1:0]; reg [EX-1:0] sl_e [NS-1:0]; wire [NS-1:0] sl_b;      // sl_r: its lines are there
            // Q
            reg [EX-1:0] q_e; reg q_fir; assign q_fi = (P4 >= 4) && q_fir; reg [T-1:0] q_ms, q_ten; reg [NB-1:0] q_id; reg q_sp, q_rp, q_w8, q_any; reg r_lq, r_ll; reg [T-1:0] r_nq; assign q_mis = q_ms, q_rep = q_rp, r_l = r_lq, r_nm = r_nq;      // lanes that wait, those of the op; q_w8: nobody of it asks; q_any: some are answered
            // the places are looked at in turn, a cycle ahead: srdy: one goes on next, sri: which, sle: its row (for every four lanes). Chosen in the same cycle it was 3 levels and two long ways before the table's address (timing)
            reg [SB_-1:0] srr, sri, sfi, si0, si1; reg srdy; wire [NS-1:0] sc0 = sl_v & ~sl_b, sc1 = sc0 & ~(NS'(1) << sri);      // (what sl_r has next; 0: nobody goes on now, 1: sri does)
            wire [SB_-1:0] sr1 = (sri == SB_'(NS - 1)) ? '0 : sri + 1'b1, sin = tks ? si1 : si0; always @(*) begin
                si0 = '0; si1 = '0; sfi = '0;
                for (int s = NS - 1; s >= 0; s = s - 1) begin
                    if (sc0[(32'(srr) + s) % NS]) si0 = SB_'((32'(srr) + s) % NS);
                    if (sc1[(32'(sr1) + s) % NS]) si1 = SB_'((32'(sr1) + s) % NS);
                    if (!sl_v[s]) sfi = SB_'(s);
                end
            end
            wire tks = q_free && srdy, srn = !rst_q && (tks ? |sc1 : |sc0); always @(posedge clk) begin srdy <= srn; sri <= sin; end
            wire [2*((T+3)/4)-1:0] srq; wire [EX-1:0] sle [2*((T+3)/4)-1:0];      // (the upper half: for the data, which are stored elsewhere than the addresses go)
            for (genvar q = 0; q < 2*((T+3)/4); q = q + 1) begin : srqc reg v /* synthesis syn_preserve = 1 */; reg [EX-1:0] e /* synthesis syn_preserve = 1 */; always @(posedge clk) begin v <= srn; e <= sl_e[sin]; end assign srq[q] = v, sle[q] = e; end
`ifdef SB_SIM
            always @(posedge clk) if (!rst_q && srdy && !(sl_v[sri] && sl_r[sri] && sle[0] == sl_e[sri])) $display("SB_ERROR t=%0t LSU: the place that goes on", $time);
`endif
            reg hv; reg [5:0] hl, pf_h [1:0], s2_h; assign dm_hv = hv, dm_h = hl; always @(*) begin s2_h = '0; for (int i = T - 1; i >= 0; i = i - 1) if (s2_en[i]) s2_h = 6'(i); end
            always @(posedge clk) begin hv <= !rst_q && q_free && !srdy && p_go; if (q_free) hl <= pf_h[ph]; if (s2_m) pf_h[pt] <= s2_h; end
            // dm_nx: the op at P's head, a cycle old: {it is there, a store, more than one lane, its last lane, its first, the first's address}; before it the same op's second lane, if it loads another word: {it is known, there is one, the lane}
            reg nav, naw, nad; reg [5:0] nah, nal, s2_l, pf_l [1:0]; reg [DATA_MEM_ADDR_BITS-1:0] na; reg nmv, n2v, n2d; reg [T-1:0] nm; reg [5:0] n2l, n2c; assign dm_nx = (AHD == 0) ? '0 : {(AHD > 1) ? {n2v, n2d, n2l[4:0]} : 7'd0, nav, naw, nad, nal, nah, na};
            always @(*) begin s2_l = '0; for (int i = 0; i < T; i = i + 1) if (s2_en[i]) s2_l = 6'(i); end
            wire [DATA_MEM_ADDR_BITS-1:0] na4 [(T+3)/4-1:0]; for (genvar q = 0; q < (T+3)/4; q = q + 1) begin : nag assign na4[q] = nx_a[4*q + 32'(pf_h[ph][1:0])]; end
            wire [T-1:0] nmc; for (gl = 0; gl < T; gl = gl + 1) begin : nme wire e; eq_l #(.N(DATA_MEM_ADDR_BITS)) q (.a(nx_a[gl]), .b(na), .y(e)); assign nmc[gl] = pf_en[ph][gl] && !e; end
            always @(*) begin n2c = '0; for (int i = T - 1; i >= 0; i = i - 1) if (nm[i]) n2c = 6'(i); end
            wire sfree = !(&sl_v);
            always @(posedge clk) begin
                if (s2_m) pf_l[pt] <= s2_l;
                nav <= !rst_q && !srdy && p_go && !q_free; nmv <= nav && !srdy && p_go && !q_free; nm <= nmc; n2v <= nmv && !srdy && p_go && !q_free && pf_ld[ph]; n2d <= |nm; n2l <= n2c; naw <= !pf_ld[ph]; nad <= pf_l[ph] != pf_h[ph]; nal <= pf_l[ph]; nah <= pf_h[ph]; na <= na4[pf_h[ph][5:2]];
            end
            wire h_ld = pf_ld[ph]; wire [WB-1:0] h_w = pf_w[ph];
            reg pblk; always @(*) begin pblk = 1'b0; for (int s = 0; s < NS; s = s + 1) if (sl_v[s] && sl_w[s] == h_w && !(h_ld && sl_ld[s]) && !(P4 >= 4 && pf_hi[ph])) pblk = 1'b1; end      // (an ST4's second half: whoever of its warp is aside is its first)
            reg [1:0] p4h [1:0]; always @(posedge clk) for (int h = 0; h < 2; h = h + 1) p4h[h] <= {p4h[h][0], !rst_q && s2_m && s2_p4 && !s2_ld && pt == h[0]};      // P4: an ST4's words come in over four cycles: it does not go on before the last is in its row
            wire p_go = pn != 2'd0 && !pblk && !((P4 % 4 != 0 && P4 < 4) && p4h[ph] != 2'd0), p_gq = p_go && !(q_w == h_w && !(h_ld && q_ld) && !(P4 >= 4 && pf_hi[ph]));       // P's first can go; also if Q's goes aside
            reg q_clr; always @(posedge clk) q_clr <= !(|(q_id & dm_busy));      // (dm_busy: of the next cycle; q_id stays from the cycle before q_w8 on: timing)
            assign q_rdy = q_w8 && q_clr && !(q_sp && srdy);                                         // its lines are there: it asks again
            // (pkq: whether another could go on, from the cycle before: once true it stays so until Q is free; at worst Q goes aside a cycle later. It was on the way to all of Q's enables; timing)
            reg pkq; wire w8n = q_v && (|q_ms) && (&(q_done | q_ms)) && !q_rdy && !q_park, pkn = srdy || (sfree && p_gq); always @(posedge clk) pkq <= !rst_q && w8n && pkn;
`ifdef SB_SIM
            always @(posedge clk) if (!rst_q && pkq && !(q_w8 && pkn)) $display("SB_ERROR t=%0t LSU: pkq", $time);
`endif
            assign q_park = pkq && !q_rdy && (!q_ld || r_ok);          // (all places taken: it changes places with the one that goes on)
            wire [SB_-1:0] spi = sfree ? sfi : sri;
            assign nx_v = srdy || p_go, nx_ld = srdy ? sl_ld[sri] : h_ld, nx_en = srdy ? sl_en[sri] : pf_en[ph];
            // (the lines each place waits for: all rows change in one cycle, so a register for each, no array: Gowin)
            for (genvar s = 0; s < NS; s = s + 1) begin : sid reg [NB-1:0] v; assign sl_b[s] = |v; always @(posedge clk) v <= ((q_park && spi == SB_'(s)) ? q_id : v) & dm_busy; end
            wire eot; wire tkp = q_free && !srdy && p_go, pop = tkp && !stay;
            // addresses and data
            reg [(1<<EX)-1:0] eu; reg [EB-1:0] fe, fen; always @(*) begin fen = '0; for (int i = NE - 1; i >= 0; i = i - 1) if (!eu[i] && !(P4 >= 4 && eu[(i + NE) % (1 << EX)]) && fe != EB'(i)) fen = EB'(i); end
            wire [EX-1:0] pfx [1:0]; assign pfx[0] = EX'({pf_hi[0], pf_e[0]}), pfx[1] = EX'({pf_hi[1], pf_e[1]}); wire [EX-1:0] re = srdy ? sl_e[sri] : pfx[ph];
            wire [EX-1:0] req [2*((T+3)/4)-1:0]; for (genvar q = 0; q < 2*((T+3)/4); q = q + 1) begin : reqc assign req[q] = srq[q] ? sle[q] : pfx[phq[q]]; end
            reg f4a, f4b; reg [EB-1:0] fe1, fe2; always @(posedge clk) begin fe1 <= fe; fe2 <= fe1; f4a <= !rst_q && s2_m && s2_p4 && !s2_ld; f4b <= f4a; end      // (an ST4's words come in four cycles one after another)
            assign eot = (P4 >= 4) && eu[q_e ^ (EX'(NE))];      // (the other half of this ST4 is not through: the op ends with that one)
            wire [EY-1:0] wd; if (P4 >= 4 || PH != 0) begin : wdr reg [EY-1:0] r; always @(posedge clk) r <= rst_q ? '0 : f4a ? {1'b1, fe1} : {1'b0, s2_m ? fen : fe}; assign wd = r; end else begin : wdf assign wd = EY'(fe); end      // where EXEC's word goes: fe, and for an ST4's third the other half
            // P4H: the first half of a cycle reads word 3 of the op in Q, the second what goes into Q next
            wire [EY-1:0] rdd [(T+3)/4-1:0]; wire [31:0] od3 [T-1:0]; wire [EX-1:0] qe5 [(T+3)/4-1:0]; wire [(T+3)/4-1:0] hf1;
            for (genvar q = 0; q < (T+3)/4; q = q + 1) begin : rddq assign rdd[q] = (PH != 0 && hf1[q]) ? EY'({1'b1, qe5[q]}) : EY'(req[(T+3)/4 + q]); end
            for (gl = 0; gl < T; gl = gl + 1) begin : tb
                (* ram_style = "distributed" *) reg [DATA_MEM_ADDR_BITS-1:0] taba [0:NE-1]; (* ram_style = "distributed" *) reg [2*D-1:0] tabd [0:(1<<EY)-1];
                wire [DATA_MEM_ADDR_BITS-1:0] o = taba[req[gl / 4][EB-1:0]] | ((P4 >= 4) ? DATA_MEM_ADDR_BITS'({req[gl / 4][EX-1], 2'b00}) : '0); wire [2*D-1:0] od = tabd[rdd[gl / 4]]; assign nx_a[gl] = o; assign od3[gl] = 32'(od);
                always @(posedge clk) begin taba[fe] <= s2_a[gl]; tabd[wd] <= {s2_rt_hi[gl], s2_rt[gl]}; end       // (all the time: row fe is free, and with s2_m it is the op's)
                always @(posedge clk) if (qt2[gl]) begin q_addr[gl] <= o; {q_wd_hi[gl], q_wd[gl]} <= od; end
            end
            always @(posedge clk) begin      // the words themselves and what only counts with a valid bit need no reset, and get none: it came from far away in front of their enables (timing)
                mu_cnt <= mu_cnt + 2'(iss_mem) - 2'(q_ec);
                // R
                if (q_end || (q_park && q_ld && q_any)) begin r_v <= 1'b1; rvq <= '1; rldq <= {RG{q_ld}}; mu_w <= q_w; r_rd <= q_rd; r_two <= q_two; r_f <= q_f; r_ld <= q_ld; r_lq <= !q_park && !((P2L != 0) && q_pr && q_ld) && !eot; r_ll <= !q_park; r_nq <= q_park ? ~(q_done & q_ten) : ~q_ten; end
                else if (mem_take[mu_w] && r_pr) begin if (P4 != 0) r_rd[1:0] <= r_rd[1:0] + 2'd1; else r_rd[0] <= 1'b1; r_lq <= r_ll && !r_mr; end      // (the same lanes again, the other register; with it the op may be over)
                else if (mem_take[mu_w]) begin r_v <= 1'b0; rvq <= '0; if (P2L != 0) rldq <= '0; end
                // Q
                for (int l = 0; l < T; l = l + 1) begin
                    if (q_ans[l] && q_ld) begin mu_out[l] <= data_mem_read_data[l]; mu_out_hi[l] <= data_mem_read_data_hi[l]; end
                    if (q_ans[l]) begin q_en[l] <= 1'b0; q_done[l] <= 1'b1; end
                    if (q_v && q_en[l] && dm_rm[l]) begin q_en[l] <= 1'b0; q_ms[l] <= 1'b1; end
                end
                if (q_v && (|(q_en & dm_rm))) begin q_id <= q_id | dm_rm_id; q_sp <= q_sp || dm_rm_sp; end
                q_w8 <= w8n; q_any <= |(q_done & q_ten);
                if (q_rdy) begin q_en <= q_ms; q_ms <= '0; q_id <= '0; q_sp <= 1'b0; end
                if (q_free) begin
                    q_v <= nx_v; qv2 <= {T{nx_v}}; q_rp <= srdy; q_ld <= nx_ld; q_ldm <= nx_ld; q_en <= nx_en; q_done <= ~nx_en; q_ten <= nx_en; q_ms <= '0; q_id <= '0; q_sp <= 1'b0;
                    q_w <= srdy ? sl_w[sri] : h_w; q_rd <= srdy ? sl_rd[sri] : pf_rd[ph]; q_two <= srdy ? sl_two[sri] : pf_two[ph]; q_f <= srdy ? sl_f[sri] : pf_f[ph]; q_pr <= srdy ? sl_pr[sri] : pf_pr[ph]; q_e <= re;
                end
                // the places
                for (int s = 0; s < NS; s = s + 1) begin
                    sl_r[s] <= sl_v[s] && !sl_b[s];
                    if (tks && sri == SB_'(s)) begin sl_v[s] <= 1'b0; sl_r[s] <= 1'b0; end
                    if (q_park && spi == SB_'(s)) begin sl_v[s] <= 1'b1; sl_r[s] <= 1'b0; sl_two[s] <= q_two; sl_f[s] <= q_f; sl_ld[s] <= q_ld; sl_pr[s] <= q_pr; end
                end
                if (q_park) begin sl_w[spi] <= q_w; sl_rd[spi] <= q_rd; sl_en[spi] <= q_ms; sl_e[spi] <= q_e; end       // (one write port)
                if (tks) srr <= sr1;
                // P
                pn <= pn + 2'(s2_m) - 2'(pop); if (tkp) pf_hi[ph] <= 1'b1; if (pop) begin ph <= !ph; phq <= {(2*((T+3)/4)){!ph}}; end
                if (s2_m) begin pt <= !pt; pf_w[pt] <= s2_w; pf_rd[pt] <= fd(s2_ins); pf_two[pt] <= s2_two; pf_f[pt] <= FR && s2_ins[4]; pf_ld[pt] <= s2_ld; pf_pr[pt] <= s2_pr; pf_en[pt] <= s2_en; pf_e[pt] <= fe; pf_st[pt] <= s2_p4 && !s2_ld; pf_hi[pt] <= 1'b0; end
                // the rows
                if (q_end) eu[q_e] <= 1'b0; if (s2_m) begin eu[fe] <= 1'b1; if (P4 >= 4 && s2_p4 && !s2_ld) eu[{1'b1, fe}] <= 1'b1; fe <= fen; end
                if (rst_q) begin      // (last: it counts)
                    p_v <= 1'b0; q_v <= 1'b0; qv2 <= '0; r_v <= 1'b0; rvq <= '0; rldq <= '0; mu_cnt <= '0; q_en <= '0; q_again <= '0; q_ph <= '0; pn <= '0; ph <= 1'b0; phq <= '0; pt <= 1'b0; pf_hi <= '0; sl_v <= '0; sl_r <= '0; q_ms <= '0; q_id <= '0; q_sp <= 1'b0; q_rp <= 1'b0; q_w8 <= 1'b0; srr <= '0; eu <= '0; fe <= '0;
                end
            end
            // ST2: the second word is in EXEC's operand a cycle after the op has left it, and goes into the op's row then (written all the time: a row that is filled or free has no use for it in that cycle).
            // It is fetched from the row when the cache takes the lane's first word: no register a lane
            reg [1:0] pf_p4, pf_sk [1:0], q_sk, sl_sk [NS-1:0]; reg [NS-1:0] sl_p4;      // P4: an op of four words; the words that an ST4 leaves alone
            if (P4 != 0) begin : p4
                if (P4 >= 4) begin : tw assign dm_p2 = {q_ld ? 2'd0 : q_sk, 1'b0, q_pr && !q_ld}; end else begin : fo assign dm_p2 = {(q_p4 && !q_ld) ? q_sk : 2'd0, q_p4 && !q_ld, q_pr && !q_ld}; end      // (4: q_sk: the words this half leaves alone)
                wire [1:0] ps = (P4 < 4) ? pf_sk[ph] : !pf_st[ph] ? 2'd0 : pf_hi[ph] ? {pf_sk[ph][0], pf_sk[ph] == 2'd2} : {1'b0, pf_sk[ph] == 2'd3};
                always @(posedge clk) begin
                    if (q_free) begin q_p4 <= srdy ? sl_p4[sri] : pf_p4[ph]; q_sk <= srdy ? sl_sk[sri] : ps; q_fir <= !srdy && stay; end
                    for (int s = 0; s < NS; s = s + 1) if (q_park && spi == SB_'(s)) begin sl_p4[s] <= q_p4; sl_sk[s] <= q_sk; end
                    if (s2_m) begin pf_p4[pt] <= s2_p4; pf_sk[pt] <= {s2_ins[25], s2_ins[4]}; end
                end
            end else begin : np4 assign dm_p2 = (P2S != 0) && q_pr && !q_ld; end
            if (P2S != 0) begin : p2s
                wire [EX-1:0] qe4 [(T+3)/4-1:0]; wire [31:0] w2 [T-1:0]; reg [31:0] o;
                for (genvar q = 0; q < (T+3)/4; q = q + 1) begin : qe reg [EX-1:0] r /* synthesis syn_preserve = 1 */; always @(posedge clk) if (q_free) r <= req[q]; assign qe4[q] = r, qe5[q] = r; end
                wire [EX-1:0] wt; if (P4 >= 4) begin : wtr reg [EX-1:0] r; always @(posedge clk) r <= f4b ? {1'b1, fe2} : {1'b0, fe}; assign wt = r; end else begin : wtf assign wt = EX'(fe1); end
                if (PH != 0) begin : w2h
                    // written as with P4 = 4: word 2 (an ST2's second) to the lower half, word 4 to the upper one; word 3 is in tabd. An ST2 takes its second word for all three
                    reg [EY-1:0] wh; always @(posedge clk) wh <= f4b ? {1'b1, fe2} : {1'b0, fe};
                    wire [(T+3)/4-1:0] md; wire [31:0] g2 [T-1:0], g3 [T-1:0], g4 [T-1:0]; reg [31:0] o2, o3, o4_, x2, x3;
`ifdef TG_GW5A
                    reg tg = 1'b0, tg2 = 1'b0, m0 = 1'b0; always @(posedge clk) tg <= !tg;
                    wire tg_a /* synthesis syn_keep = 1 */ = ~tg, tg_b /* synthesis syn_keep = 1 */ = ~tg_a; always @(posedge clk2) begin tg2 <= tg_b; m0 <= tg_b == tg2; end
                    for (genvar q = 0; q < (T+3)/4; q = q + 1) begin : mq reg r /* synthesis syn_preserve = 1 */ = 1'b0; always @(posedge clk2) r <= !m0; assign md[q] = r; end      // (1: the first half: the next edge of clk2 is the one between, as m0)
`else
                    assign md = '0;
`endif
                    assign hf1 = md;
                    for (gl = 0; gl < T; gl = gl + 1) begin : l
                        (* ram_style = "distributed" *) reg [31:0] t2 [0:(1<<EY)-1]; always @(posedge clk) t2[wh] <= {s2_rt_hi[gl], s2_rt[gl]};
                        wire [31:0] y = t2[{q_p4 && !md[gl / 4], qe4[gl / 4]}]; reg [31:0] r2 /* synthesis syn_preserve = 1 */, r3 /* synthesis syn_preserve = 1 */, r4 /* synthesis syn_preserve = 1 */; assign g2[gl] = r2, g3[gl] = r3, g4[gl] = r4;
`ifdef TG_GW5A
                        // (r4 on clk2 with an enable as well: without one the tool made its reset of a LUT a bit)
                        reg ml /* synthesis syn_preserve = 1 */ = 1'b0; always @(posedge clk2) ml <= !m0;      // (md, one for each lane's enables: one for four drove 256 of them in half a cycle)
                        always @(posedge clk2) if (!ml) begin if (!dm_sl[gl]) r4 <= '0; else r4 <= y; end
                        always @(posedge clk2) if (ml) begin if (!dm_sl[gl]) begin r2 <= '0; r3 <= '0; end else begin r2 <= y; r3 <= od3[gl]; end end
`else
                        always @(posedge clk) if (!dm_sl[gl]) r4 <= '0; else r4 <= y;
                        always @(*) begin r2 = dm_sl[gl] ? t2[{1'b0, qe4[gl / 4]}] : '0; r3 = dm_sl[gl] ? tb[gl].tabd[{1'b1, qe4[gl / 4]}] : '0; end
`endif
                    end
                    always @(*) begin o2 = '0; o3 = '0; o4_ = '0; for (int l = 0; l < T; l = l + 1) begin o2 = o2 | g2[l]; o3 = o3 | g3[l]; o4_ = o4_ | g4[l]; end end
                    always @(posedge clk) begin x2 <= o2; x3 <= q_p4 ? o3 : o2; end
                    assign dm_w2 = {o4_, x3, x2};
                end else begin : nh assign hf1 = '0; end
                if ((P4 % 4 == 0 || P4 > 4)) begin : w2l for (gl = 0; gl < T; gl = gl + 1) begin : l (* ram_style = "distributed" *) reg [31:0] t2 [0:(1<<EX)-1]; always @(posedge clk) t2[wt] <= {s2_rt_hi[gl], s2_rt[gl]}; assign w2[gl] = t2[qe4[gl / 4]] & {32{dm_sl[gl]}}; end
                always @(*) begin o = '0; for (int l = 0; l < T; l = l + 1) o = o | w2[l]; end assign dm_w2[31:0] = o; end
                // P4: words 2, 3 and 4, in block RAM. All are written at the same time, so an ST2's second word is in all three; an ST4's registers 2, 3 a cycle and two later. They come by the edge that takes the op, a cycle later than t2's
                if (P4 % 4 != 0 && P4 < 4 && PH == 0) begin : w34
                    reg [EB-1:0] wa3, wa4; always @(posedge clk) begin wa3 <= f4a ? fe1 : fe; wa4 <= f4b ? fe2 : fe; end
                    localparam LB = (T > 1) ? $clog2(T) : 1; reg [LB-1:0] ln; always @(*) begin ln = '0; for (int l = 0; l < T; l = l + 1) if (dm_sl[l]) ln = ln | LB'(l); end
                    wire [32*T-1:0] sw; for (gl = 0; gl < T; gl = gl + 1) begin : s assign sw[32*gl +: 32] = {s2_rt_hi[gl], s2_rt[gl]}; end
                    lane_ram #(.CH(T), .N(32), .EB(EB), .LB(LB)) m2 (.clk(clk), .wa(fe1), .d(sw), .ra(qe4[(T > 8) ? 2 : 0]), .ln(ln), .q(dm_w2[31:0]));
                    lane_ram #(.CH(T), .N(32), .EB(EB), .LB(LB)) m3 (.clk(clk), .wa(wa3), .d(sw), .ra(qe4[0]), .ln(ln), .q(dm_w2[32 +: 32]));
                    lane_ram #(.CH(T), .N(32), .EB(EB), .LB(LB)) m4 (.clk(clk), .wa(wa4), .d(sw), .ra(qe4[(T > 4) ? 1 : 0]), .ln(ln), .q(dm_w2[64 +: 32]));
                end
`ifdef SB_SIM
                always @(posedge clk) if (!rst_q && q_v && q_pr && !q_ld && qe4[0] != q_e) $display("SB_ERROR t=%0t ST2: the row", $time);
`endif
            end else begin : np2s assign dm_w2 = '0, hf1 = '0; for (genvar q = 0; q < (T+3)/4; q = q + 1) begin : z assign qe5[q] = '0; end end
            // (the second word comes a cycle after the answer, out of one register for all lanes; R's first word goes at the earliest in that cycle, so the second finds it here)
            if (P2L != 0) begin : p2l
                reg [T-1:0] an2; wire o2s = (P4 == 1) && mem_take[mu_w] && r_prq[0] && r_pn != 2'd0; always @(posedge clk) an2 <= rst_q ? '0 : q_ans & {T{q_ld && q_pr}};
                always @(posedge clk) for (int l = 0; l < T; l = l + 1) if (an2[l]) mu_o2[l] <= dm_q2; else if (o2s) for (int b = 32; b < $bits(dm_q2); b = b + 1) mu_o2[l][b-32] <= mu_o2[l][b];
`ifdef SB_SIM
                always @(posedge clk) if (!rst_q && o2s && (|an2)) $display("SB_ERROR t=%0t LSU: a word comes while the others move", $time);
`endif
                always @(posedge clk) for (int q = 0; q < RG; q = q + 1) if (q_end || (q_park && q_ld && q_any)) r_sl[q] <= 2'd0; else if (mem_take[mu_w] && r_prq[q]) r_sl[q] <= r_pn + 2'd1;
                reg [RG-1:0] pr /* synthesis syn_preserve = 1 */, ph2 /* synthesis syn_preserve = 1 */; assign r_prq = pr, r_ph = ph2;
                always @(posedge clk) if (rst_q) begin pr <= '0; ph2 <= '0; end
                    else if (q_end || (q_park && q_ld && q_any)) begin pr <= {RG{q_pr && q_ld}}; ph2 <= '0; r_pn <= 2'd0; r_p4 <= q_p4; end
                    else if (mem_take[mu_w] && pr[0]) begin if (!r_mr) pr <= '0; ph2 <= '1; r_pn <= r_pn + 2'd1; end
            end else begin : np2l assign r_prq = '0, r_ph = '0; end
`ifdef SB_SIM
            always @(posedge clk) if (P2L != 0 && !rst_q && q_v && q_pr && q_ld && (q_rd[0] || ((P4 != 0) && q_p4 && q_rd[1]))) $display("SB_ERROR t=%0t LD2, LD4: the register", $time);
            always @(posedge clk) if (!rst_q && s2_m && s2_p4) for (int l = 0; l < T; l = l + 1) if (s2_en[l] && s2_a[l][2:0] != 3'd0) $display("SB_ERROR t=%0t pc %0d: LD4 / ST4 at %h", $time, s2_pc, s2_a[l]);
            // pairs that do not do what a program most likely wants (docs/pair-memory-ops.md): counted, the first ones shown. The address is the program's, before the region's base
            integer pm = 0, pa = 0; always @(posedge clk) if (!rst_q && s2_m && s2_pr) begin : pw
                logic m, o; m = 1'b0; o = 1'b0;
                for (int l = 0; l < T; l = l + 1) if (s2_en[l]) begin
                    if (!(DATA_MEM_ADDR_BITS > 18 && (s2_a[l][DATA_MEM_ADDR_BITS-1] || s2_a[l][(DATA_MEM_ADDR_BITS > 22) ? 22 : 0])) && (s2_a[l][17:16] == 2'd2 || s2_a[l][17:15] == 3'd1 || (!s2_ld && s2_a[l][17:15] == 3'd7))) m = 1'b1; else if (s2_a[l][1]) o = 1'b1;
                end
                if (m && pm < 4) $display("PAIR NOTE t=%0t pc %0d: %s in the shared or the vertex memory", $time, s2_pc, s2_ld ? "LD2" : "ST2");
                if (o && pa < 4) $display("PAIR NOTE t=%0t pc %0d: %s at 8 n + 4", $time, s2_pc, s2_ld ? "LD2" : "ST2");
                pm = pm + 32'(m); pa = pa + 32'(o);
            end
            final if (pm != 0 || pa != 0) $display("PAIR NOTE: %0d pairs in the shared or the vertex memory, %0d at 8 n + 4", pm, pa);
            always @(posedge clk) if (!rst_q && ((s2_m && pn == 2'd2 && !pop) || eu[fe] || (P4 >= 4 && (eu[(32'(fe) + NE) % (1 << EX)] || (s2_m && wd != EX'(fe)) || (s2_m && f4a) || (s2_m && f4b) || (tkp && pf_hi[ph] && ((f4a && fe1 == pf_e[ph]) || (f4b && fe2 == pf_e[ph]))))) || (s2_m && fen == fe) || (q_v && !eu[q_e]))) $display("SB_ERROR t=%0t LSU: P or the rows are full", $time);
            integer np = 0, nw = 0, nh = 0, nb = 0, nt = 0; always @(posedge clk) if (!rst_q) begin np = np + 32'(q_park); nw = nw + 32'(q_w8 && !q_park); nh = nh + 32'(q_w8 && !q_park && !q_rdy && pn != 0); nb = nb + 32'(q_free && !srdy && pn != 0 && pblk); nt = nt + 32'(q_park && q_ld && q_any); end
            final $display("NB core: put aside %0d (in two parts %0d), waited in Q %0d (another behind it %0d), order kept %0d cycles", np, nt, nw, nh, nb);
            initial if (!(EVF && PQ && UW && TEXC)) begin $display("ERROR core_pipe_wide: NB needs EVF, RF2X = 2, !MEMQ, TEXC"); $finish; end
`endif
        end
`ifdef TINYGPU_STATS
        always @(posedge clk) if (NB == 0 && !rst_q && s2_m && p_v && !q_free) $display("SB_ERROR t=%0t LSU: P taken", $time);
        always @(posedge clk) if (EVF && !rst_q && s2_m && s2_two)
            for (int l = 0; l < T; l = l + 1) if (s2_en[l] && s2_a[l][0] && (s2_ld || s2_i || s2_ins[12:11] != 2'd2)) $display("SB_ERROR t=%0t LDR.F / STR.F at an odd address", $time);   // (but STR.F to the shared memory: dmem_mb)
`endif
        wire [31:0] o4 [T-1:0]; for (gl = 0; gl < T; gl = gl + 1) begin : lo4
            if (P4 % 4 == 3) begin : y wire [1:0] s = r_sl[gl / 4]; wire [95:0] m = 96'(mu_o2[gl]); assign o4[gl] = s[1] ? (s[0] ? m[95:64] : m[63:32]) : (s[0] ? m[31:0] : {mu_out_hi[gl], mu_out[gl]}); end else begin : n assign o4[gl] = '0; end
        end
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wdone
            assign mem_complete[gw] = r_v && (mu_w == gw);
            assign ml_ld[gw] = r_ld; assign ml_f[gw] = r_f; assign ml_rd[gw] = r_rd; assign ml_ldl[gw] = r_ld && r_l; assign ml_l[gw] = r_l;
            for (gl = 0; gl < T; gl = gl + 1) begin : lane
                assign lsu_out[gw * T + gl] = (P2L != 0 && P4 % 4 == 3) ? o4[gl][15:0] : (P2L != 0 && r_ph[gl / 4]) ? mu_o2[gl][15:0] : mu_out[gl];
            end
        end
        for (gl = 0; gl < T; gl = gl + 1) begin : lhi
            assign data_mem_read_address_q[gl] = q_addr[gl];
            assign lsu_out_hi[gl] = (P2L != 0 && P4 % 4 == 3) ? o4[gl][31:16] : (P2L != 0 && r_ph[gl / 4]) ? mu_o2[gl][31:16] : mu_out_hi[gl];
        end
        // what the data memory wants to know first, a register each: known when Q is filled from P
        reg [T-1:0] q_rq, q_cv, q_cs;
        if (PQ) begin : pre
            always @(posedge clk) for (int l = 0; l < T; l = l + 1) begin
                if (q_ans[l]) q_rq[l] <= 1'b0;
                if (NB != 0 && q_v && dm_rm[l]) q_rq[l] <= 1'b0;
                if (q_rdy && q_mis[l]) q_rq[l] <= 1'b1;
                if (q_free) q_rq[l] <= nx_v && nx_en[l];
                if (rst_q) q_rq[l] <= 1'b0;
                if (q_free || !q_v || (&(q_done | q_last))) begin
                    q_cs[l] <= nx_a[l][17:16] == 2'd2 && !(DATA_MEM_ADDR_BITS > 18 && (nx_a[l][DATA_MEM_ADDR_BITS-1] || nx_a[l][(DATA_MEM_ADDR_BITS > 22) ? 22 : 0]));
                    q_cv[l] <= (nx_a[l][17:15] == 3'd1 || (!nx_ld && nx_a[l][17:15] == 3'd7)) && !(DATA_MEM_ADDR_BITS > 18 && (nx_a[l][DATA_MEM_ADDR_BITS-1] || nx_a[l][(DATA_MEM_ADDR_BITS > 22) ? 22 : 0]));
                end
            end
        end else begin : npre always @(*) begin q_rq = '0; q_cv = '0; q_cs = '0; end end
        assign data_mem_pre = {q_cs, q_cv, q_rq};
        // EXEC also asks the data memory straight away when Q is empty (Q takes over the cycle after)
`ifdef TG_BIG
        wire s2_mem = MEMQ && s2_m && !q_v;
        for (gl = 0; gl < NL; gl = gl + 1) begin : port
            if (gl < T) begin : used
                wire [DATA_MEM_ADDR_BITS-1:0] a = (MEMQ && !q_v) ? s2_a[gl] : q_addr[gl];
                assign data_mem_read_valid[gl] = PQ ? q_rq[gl] && q_ldm : (q_v && q_en[gl] && q_ld) || (s2_mem && s2_en[gl] && s2_ld);
                assign data_mem_write_valid[gl] = PQ ? q_rq[gl] && !q_ldm : (q_v && q_en[gl] && !q_ld) || (s2_mem && s2_en[gl] && !s2_ld);
`ifdef SB_SIM
                always @(posedge clk) if (!rst_q && PQ && q_rq[gl] != (q_v && q_en[gl])) $display("SB_ERROR t=%0t LSU: q_rq", $time);
`endif
                assign data_mem_read_address[gl] = a;
                assign data_mem_write_address[gl] = a;
                assign data_mem_write_data[gl] = (MEMQ && !q_v) ? s2_rt[gl] : q_wd[gl];
                assign data_mem_write_data_hi[gl] = (MEMQ && !q_v) ? s2_rt_hi[gl] : q_wd_hi[gl];
                assign data_mem_write_wide[gl] = WRD && (!a[0] || EVF) && ((MEMQ && !q_v) ? s2_two : EVF ? q_two : q_fst[gl]);
`else
        // (STQ: P does)
        wire s2_mem = MEMQ && (STQ ? p_v && p_ld : s2_m) && !q_v;
        for (gl = 0; gl < NL; gl = gl + 1) begin : port
            if (gl < T) begin : used
                wire [DATA_MEM_ADDR_BITS-1:0] a = (MEMQ && !q_v) ? (STQ ? p_addr[gl] : s2_a[gl]) : q_addr[gl];
                assign data_mem_read_valid[gl] = (q_v && q_en[gl] && q_ld) || (s2_mem && (STQ ? p_en[gl] : s2_en[gl] && s2_ld));
                assign data_mem_write_valid[gl] = (q_v && q_en[gl] && !q_ld) || (!STQ && s2_mem && s2_en[gl] && !s2_ld);
                assign data_mem_read_address[gl] = a;
                assign data_mem_write_address[gl] = a;
                assign data_mem_write_data[gl] = (MEMQ && !STQ && !q_v) ? s2_rt[gl] : q_wd[gl];
                assign data_mem_write_data_hi[gl] = (MEMQ && !STQ && !q_v) ? s2_rt_hi[gl] : q_wd_hi[gl];
                assign data_mem_write_wide[gl] = WRD && (!a[0] || EVF) && ((MEMQ && !STQ && !q_v) ? s2_two : EVF ? q_two : q_fst[gl]);
`endif
            end else begin : idle
                assign data_mem_read_valid[gl] = 1'b0;
                assign data_mem_read_address[gl] = '0;
                assign data_mem_write_valid[gl] = 1'b0;
                assign data_mem_write_address[gl] = '0;
                assign data_mem_write_data[gl] = '0;
            end
        end
    end else begin : perlsu
        always @(*) sm_far = '0;
        assign data_mem_pre = '0;
        for (gl = 0; gl < T; gl = gl + 1) begin : lhi
            assign lsu_out_hi[gl] = '0;
            assign data_mem_read_address_q[gl] = '0;
            assign data_mem_write_wide[gl] = 1'b0;
            assign data_mem_write_data_hi[gl] = '0;
        end
        // one LSU per thread per warp (lsu.sv; core_state carries REQUEST / UPDATE pulses)
        assign mem_claim = 1'b0;
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wlsu
            wire [T-1:0] lane_done;
            assign mem_complete[gw] = mem_busy[gw] && !mem_kick[gw] && (&lane_done);
            assign ml_ldl[gw] = mem_rd_en[gw], ml_l[gw] = 1'b1;
            assign ml_ld[gw] = mem_rd_en[gw]; assign ml_f[gw] = mem_f[gw]; assign ml_rd[gw] = mem_rd[gw];
            for (gl = 0; gl < T; gl = gl + 1) begin : lane
                localparam L = gw * T + gl;
                wire en = gl < thread_count[gw];
                assign lane_done[gl] = !en || (lsu_state[L] == 2'b11);
                lsu #(.DATA_BITS(D), .ADDR_BITS(DATA_MEM_ADDR_BITS)) lsu_instance (
                    .clk(clk),
                    .reset(warp_reset[gw]),
                    .enable(en),
                    .core_state(mem_kick[gw] ? 3'b011 : (mem_release[gw] ? 3'b110 : 3'b000)),
                    .decoded_mem_read_enable(mem_rd_en[gw]),
                    .decoded_mem_write_enable(mem_wr_en[gw]),
                    .mem_read_valid(data_mem_read_valid[L]),
                    .mem_read_address(data_mem_read_address[L]),
                    .mem_read_ready(data_mem_read_ready[L]),
                    .mem_read_data(data_mem_read_data[L]),
                    .mem_write_valid(data_mem_write_valid[L]),
                    .mem_write_address(data_mem_write_address[L]),
                    .mem_write_data(data_mem_write_data[L]),
                    .mem_write_ready(data_mem_write_ready[L]),
                    .rs(mem_addr[L]),
                    .rt(mem_data[L]),
                    .lsu_state(lsu_state[L]),
                    .lsu_out(lsu_out[L])
                );
            end
        end
    end endgenerate

    // ------------------------------------------------------------------
    // READ stage helpers: R29..R31 are ids, the rest come from the LUT RAMs
    // ------------------------------------------------------------------
    function automatic [D-1:0] special(input [WB-1:0] w, input integer lane, input [RB-1:0] r);
        if (r == 5'd29) special = block_id[w];
        else if (r == 5'd30) special = T;
        else special = lane;
    endfunction

    // ------------------------------------------------------------------
    // EXEC stage: lane ALUs (same arithmetic as alu.sv)
    // ------------------------------------------------------------------
    wire [3:0] s2_op = s2_ins[31:28];
    // CSCALE: each RGB565 channel of c times f / 32 (f = 0..32). Red and blue share one
    // multiply ({r, 7'b0, b} * f keeps them apart), green has its own.
    function automatic [15:0] cscale(input [15:0] c, input [5:0] f);
        reg [22:0] rb;
        reg [11:0] g;
        rb = {c[15:11], 7'b0, c[4:0]} * f;
        g = c[10:5] * f;
        cscale = {rb[21:17], g[10:5], rb[9:5]};
    endfunction
`ifdef TG_BIG
    // What a lane's integer side needs to know of the instruction in EXEC. LEAN: worked out in READ and kept in a register for every eight lanes,
    // near them (timing: the decoding and one net to all lanes took a third of the cycle)
    localparam KW = 23, KMU = 22, KSUB = 0, KADD = 1, KSHD = 2, KMM = 3, KI8 = 4, KAB = 5, KANB = 6, KBNA = 7, KP0 = 8, KP32 = 9, KP16 = 10, KAS = 11, KPL = 12, KPH = 13, KEQ = 14, KLT = 15,
        KUN = 16, KFC = 17, KSHL = 18, KSHR = 19, KI = 20, KFS = 21, KG = (T + 3) / 4;      // (KG: a copy for every four lanes: timing)
    function automatic [KW-1:0] kdec(input [IW-1:0] ins);
        reg i, nop, mm, shd, lsh, mhi, mul; reg [4:0] f; reg [3:0] op, su;
        i = is_i32(ins); f = ins[11:7]; op = ins[31:28]; su = ins[11:8]; nop = op == OP_NOP;
        mm = LOGIC && nop && (ins[11:9] == SUB_MIN[3:1]); shd = LOGIC && nop && su == SUB_SHADE; lsh = LOGIC && nop && (su == SUB_SHL || su == SUB_SHR);
        mul = (op == OP_MUL) || (LOGIC && nop && su == SUB_MULHU) || lsh; mhi = nop && !ins[8];
        kdec = '0; kdec[KI] = i; kdec[KFS] = i && f == I_FSAT; kdec[KI8] = ins[8]; kdec[KMM] = mm; kdec[KSHD] = shd;
        kdec[KAS] = i && (f == I_ADD || f == I_SUB); kdec[KSUB] = (op == OP_SUB) || mm || shd || (i && f != I_ADD);
        kdec[KADD] = (op == OP_ADD) || (op == OP_SUB) || shd || kdec[KAS];
        kdec[KBNA] = i && (f == I_OR || f == I_XOR || f == I_MOV || f == I_CMOV) || (LOGIC && nop && su == SUB_OR);
        kdec[KANB] = i && (f == I_OR || f == I_XOR) || (LOGIC && nop && su == SUB_OR);
        kdec[KAB] = i && (f == I_AND || f == I_OR || f == I_MOV || f == I_CMOV) || (LOGIC && nop && (su == SUB_AND || su == SUB_OR)) || mm;
        kdec[KPL] = i && (f == I_SHL || f == I_MUL); kdec[KPH] = i && (f == I_SHR || f == I_MULHU);
        kdec[KP0] = kdec[KPL] || (mul && !mhi); kdec[KP32] = kdec[KPH] || (lsh && mhi); kdec[KP16] = mul && mhi && !lsh;
        kdec[KEQ] = i && (f == I_EQ || f == I_FEQ || f == I_FLE); kdec[KLT] = i && (f == I_LT || f == I_LTU || f == I_FLT || f == I_FLE);
        kdec[KUN] = f == I_LTU; kdec[KFC] = f == I_FEQ || f == I_FLT || f == I_FLE;
        kdec[KSHL] = LOGIC && nop && su == SUB_SHL || (i && f == I_SHL); kdec[KSHR] = LOGIC && nop && su == SUB_SHR || (i && f == I_SHR);
        kdec[KMU] = !(kdec[KSHL] || kdec[KSHR]);
    endfunction
    wire [KW-1:0] kk [KG-1:0];
    // and the FP unit: FMAC's constant, FMA, the operation; FCVT from an unsigned number
    wire [8:0] go [KG-1:0]; wire [T-1:0] gz; wire [31:0] f3_d [T-1:0];      // f3_d: FM3's third register, 0 when there is none, from the edge between in the cycle after EXEC
    function automatic zdec(input [IW-1:0] ins); zdec = ins[31:28] == OP_FCVT && ins[11:10] == 2'd1; endfunction
    function automatic [8:0] gdec(input [IW-1:0] ins); gdec = {(I32 != 0) && ins[31:28] == OP_FCVT && ins[11:10] == 2'd0, (ins[31:28] == OP_FMUL) && ins[11], (FM3 != 0) ? !ins[11] || ins[6] : ins[6], zdec(ins) ? 4'hA : ins[31:28], ins[11:10]}; endfunction
    if (UW) begin : gzr reg [T-1:0] z /* synthesis syn_preserve = 1 */; always @(posedge clk) z <= {T{zdec(s1_ins)}}; assign gz = z; end else begin : gzc assign gz = {T{zdec(s2_ins)}}; end
    for (genvar q = 0; q < KG; q = q + 1) begin : kg
        if (UW) begin : r
            reg [KW-1:0] k /* synthesis syn_preserve = 1 */; reg [8:0] o /* synthesis syn_preserve = 1 */; always @(posedge clk) begin k <= kdec(s1_ins); o <= gdec(s1_ins); end
            assign kk[q] = k; assign go[q] = o;
        end else begin : c
            wire [KW-1:0] k = kdec(s2_ins); assign kk[q] = {k[KW-1:KSHR+1], op_shr, op_shl, k[KSHL-1:0]}; assign go[q] = gdec(s2_ins);
        end
    end
`endif
    // One multiplier per lane serves MUL (low half), MULHU (high half) and, with MSHIFT, the
    // shifts: rs << n = low half of rs * 2^n, rs >> n = high half of rs * 2^(16 - n).
    // I32: 32 x 33 bits, the 16-bit shifts are the 32-bit ones (their operands are below 65536)
    reg [D:0] mb [T-1:0];
    reg [2*D:0] prod [T-1:0];
    reg [32:0] mb32 [T-1:0];
    reg [64:0] prod32 [T-1:0];
`ifdef TG_BIG
    // DSP1: the multiplier's second operand: rt, or for a left shift by n 2^n, for a right shift 2^(16 - n % 16), decoded in two parts: q: which four bits, o4: which of them.
    // Three LUTs one after the other (timing): the right shift's straight from n, without 16 - n first
    wire [31:0] mbd [T-1:0];
    generate for (gl = 0; gl < T; gl = gl + 1) begin : gmb
        if (I32 != 0 && DSP1 != 0) begin : d
            wire [KW-1:0] k = kk[gl / 4]; wire [4:0] n = s2_rt[gl][4:0];
            wire n4 /* synthesis syn_keep = 1 */; wire [3:0] ts /* synthesis syn_keep = 1 */, o4 /* synthesis syn_keep = 1 */; wire [4:0] er /* synthesis syn_keep = 1 */; wire [7:0] q /* synthesis syn_keep = 1 */;
            assign n4 = n[4] && k[KI];
            for (genvar j = 0; j < 4; j = j + 1) begin : a assign ts[j] = k[KSHL] && n[3:2] == 2'(j), o4[j] = k[KSHR] ? 2'(2'd0 - n[1:0]) == 2'(j) : n[1:0] == 2'(j); end
            for (genvar j = 0; j < 5; j = j + 1) begin : b wire [4:0] m = 5'd16 - {1'b0, n[3:0]}; assign er[j] = m[4:2] == 3'(j); end
            for (genvar j = 0; j < 8; j = j + 1) begin : c if (j < 5) assign q[j] = (ts[j % 4] && n4 == (j > 3)) || (er[j] && k[KSHR]); else assign q[j] = ts[j % 4] && n4; end
            for (genvar i = 0; i < 32; i = i + 1) begin : f assign mbd[gl][i] = (o4[i % 4] && q[i / 4]) || ((i < 16 ? s2_rt[gl][i % 16] : s2_rt_hi[gl][i % 16]) && k[KMU]); end
        end else begin : n assign mbd[gl] = '0; end
    end endgenerate
    always @(*) begin
        reg [4:0] n; reg [7:0] q; reg [3:0] o4;
        reg g_shl, g_shr, g_i;
        n = '0; q = '0; o4 = '0;
        for (int l = 0; l < T; l = l + 1) begin
            g_shl = kk[l / 4][KSHL]; g_shr = kk[l / 4][KSHR]; g_i = kk[l / 4][KI];
`else
    // (kept: else the multiplier gets a copy of these registers in its input, half a cycle after the register file's read, and the way there is long)
    (* syn_keep = 1 *) wire [31:0] mul_a [T-1:0];
    generate for (gl = 0; gl < T; gl = gl + 1) begin : gma assign mul_a[gl] = {s2_rs_hi[gl], s2_rs[gl]}; end endgenerate
    always @(*) begin
        reg [4:0] n; reg [7:0] q; reg [3:0] o4;
        n = '0; q = '0; o4 = '0;
        for (int l = 0; l < T; l = l + 1) begin
`endif
            mb32[l] = '0; prod32[l] = '0;
            if (I32 != 0) begin
                // a shift by n: 2^n or 2^(32 - n), decoded in two parts (they are 0 for a multiply, rt for a shift)
`ifdef TG_BIG
                n = {s2_rt[l][4] && g_i, s2_rt[l][3:0]};
                if (g_shr) n = 5'd0 - n;
                q = 8'(g_shl || g_shr) << n[4:2]; o4 = 4'd1 << n[1:0];
                for (int k = 0; k < 32; k = k + 1) mb32[l][k] = (o4[k % 4] && q[k / 4] && !(k == 0 && g_shr)) || (k < 16 ? s2_rt[l][k % 16] : s2_rt_hi[l][k % 16]) && !(g_shl || g_shr);
                mb32[l][32] = g_shr && n == 5'd0;
                if (DSP1) begin
                    // 32 x 26 bits (the DSP's 27 have a sign). Right shifts by n: times 2^(16 - n % 16), then the bits from 16 on, or from 32 on (n >= 16). The second operand's upper 6 bits
                    // give 6 more bits of the lower half
                    mb32[l] = {1'b0, mbd[l]};
                    prod32[l] = 65'(58'({s2_rs_hi[l], s2_rs[l]} * mb32[l][25:0]));
                    prod32[l][31:26] = prod32[l][31:26] + 6'(s2_rs[l][5:0] * mb32[l][31:26]);
                end else
                prod32[l] = {s2_rs_hi[l], s2_rs[l]} * mb32[l];
`else
                n = {s2_rt[l][4] && s2_i, s2_rt[l][3:0]};
                if (op_shr) n = 5'd0 - n;
                q = 8'(op_shl || op_shr) << n[4:2]; o4 = 4'd1 << n[1:0];
                for (int k = 0; k < 32; k = k + 1) mb32[l][k] = (o4[k % 4] && q[k / 4] && !(k == 0 && op_shr)) || (k < 16 ? s2_rt[l][k % 16] : s2_rt_hi[l][k % 16]) && !(op_shl || op_shr);
                mb32[l][32] = op_shr && n == 5'd0;
                prod32[l] = mul_a[l] * mb32[l];
`endif
                mb[l] = '0; prod[l] = '0;
            end else begin
            mb[l] = (MSHIFT && op_shl) ? ((D+1)'(1) << s2_rt[l][3:0]) :
                    (MSHIFT && op_shr) ? ((D+1)'(1) << (5'd16 - {1'b0, s2_rt[l][3:0]})) : {1'b0, s2_rt[l]};
            prod[l] = s2_rs[l] * mb[l];
            end
        end
    end
    // LDC: the constant word address is lane 0's rs plus k (bits 17:14), read in READ
    // FMA's constant: word k (bits 4, 10:7) of the warp's constant block (base from the R1 preload: a multiple of the block, 16 or 32)
    // (a register for each warp and quad, not arrays: Gowin makes one memory of registers of the two and reads it with its bits in another order than they are written)
    wire [9:0] wt_base [WARPS-1:0][TG-1:0]; wire [1:0] wt_ty [WARPS-1:0][TG-1:0];
    for (genvar w = 0; w < WARPS; w = w + 1) begin : wtw
        for (genvar q = 0; q < TG; q = q + 1) begin : wtq
            reg [11:0] r; assign wt_base[w][q] = r[9:0]; assign wt_ty[w][q] = r[11:10];
            always @(posedge clk) if (RASTER && FMA && preload_we[w] && preload_ra == 5'd1) r <= preload_d[4*q][11:0];
        end
    end
`ifdef TG_BIG
    wire s1_ldk = is_i32(s1_ins) && s1_ins[11:7] == I_LDK && (DUAL == 0 || s1_valid);
    wire s1_cst = s1_ldk || (s1_valid && is_ldc_f(s1_ins));
    wire [IW-1:0] c_ins = (DUAL != 0 && !s1_cst) ? s1f_ins : s1_ins; wire [WB-1:0] c_w = (DUAL != 0 && !s1_cst) ? s1f_w : s1_w;      // (LDK, LDC never go beside an FP instruction)
    wire s1_fma = (FMA != 0) && (c_ins[31:28] == OP_FMUL) && c_ins[11];
    // UW: the constant's number (bit 5: c_t16, bit 4: c_raddr's bit 10) is chosen at the issue, with copies for every two quads (timing: from s1_ins it was decoded on the way to block RAMs all over the chip)
    localparam CKR = UW && DUAL == 0 && I32 != 0; wire [5:0] ckn [TG-1:0]; wire [TG-1:0] ckl; wire [WB-1:0] ckw [TG-1:0];
    if (CKR) begin : ckr
        reg [5:0] kn;      // (each warp's own number first, then the choice: timing)
        always @(*) begin kn = '0; for (int w = 0; w < WARPS; w = w + 1) kn = kn | ({ibuf[w][IW-27], (ib_ldk[w] && !ib_ldc[w]) ? ibuf[w][IW-28 -: 5] : {ibuf[w][4], ibuf[w][10:7]}} & {6{iss_oh[w]}}); end
        for (genvar q = 0; q < TG; q = q + 2) begin : c
            reg [5:0] num /* synthesis syn_preserve = 1 */; reg ldc /* synthesis syn_preserve = 1 */; reg [WB-1:0] w /* synthesis syn_preserve = 1 */;
            always @(posedge clk) if (issue_fire) begin num <= kn; ldc <= |(iss_oh & ib_ldc); w <= issue_w; end
            assign ckn[q] = num; assign ckl[q] = ldc; assign ckw[q] = w;
            if (q + 1 < TG) begin : o assign ckn[q+1] = num; assign ckl[q+1] = ldc; assign ckw[q+1] = w; end
        end
    end else begin : nckr for (genvar q = 0; q < TG; q = q + 1) begin : c assign ckn[q] = '0; assign ckl[q] = 1'b0; assign ckw[q] = '0; end end
    assign c_t16 = CKR ? ckn[0][5] && !ckl[0] : (I32 != 0) && (s1_ldk || s1_fma) && c_ins[IW-27];
`else
    wire s1_ldk = is_i32(s1_ins) && s1_ins[11:7] == I_LDK;
    wire s1_fma = (FMA != 0) && (s1_ins[31:28] == OP_FMUL) && s1_ins[11];
    assign c_t16 = (I32 != 0) && (s1_ldk || s1_fma) && s1_ins[IW-27];
`endif
    for (genvar q = 0; q < TG; q = q + 1) begin : cra
        wire [9:0] ldc_a = rf_rs[(FR ? 0 : s1_w * T) + 4 * q][9:0] + {4'b0000, fkh(s1_ins), s1_ins[17:14]};
        reg [9:0] ldc_ix; always @(posedge clk) ldc_ix <= ldc_a;
`ifdef TG_BIG
        wire [1:0] ldc_t = rf_rs[(FR ? 0 : s1_w * T) + 4 * q][11:10]; reg [1:0] ldc_tq; always @(posedge clk) ldc_tq <= ldc_t;
        assign c_ty[q] = !RASTER ? 2'd0 : CKR ? (ckl[q] ? ldc_tq : wt_ty[ckw[q]][q]) : s1_ldk ? wt_ty[s1_w][q] : s1_fma ? wt_ty[c_w][q] : SWAP ? ldc_tq : ldc_t;
        assign c_raddr[q] = !RASTER ? 11'd0 : CKR ? (ckl[q] ? {1'b0, ldc_ix} : {ckn[q][4], wt_base[ckw[q]][q] | {6'd0, ckn[q][3:0]}}) : s1_ldk ? {s1_ins[IW-28], wt_base[s1_w][q] | {6'd0, s1_ins[IW-29 -: 4]}} : s1_fma ? {c_ins[4], wt_base[c_w][q] | {6'd0, c_ins[10:7]}} :
`else
        assign c_ty[q] = 2'd0;
        assign c_raddr[q] = !RASTER ? 11'd0 : s1_ldk ? {s1_ins[IW-28], wt_base[s1_w][q] | {6'd0, s1_ins[IW-29 -: 4]}} : s1_fma ? {s1_ins[4], wt_base[s1_w][q] | {6'd0, s1_ins[10:7]}} :
`endif
                            {1'b0, SWAP ? ldc_ix : ldc_a};
    end
    wire s2_ldc = RASTER && (s2_op == OP_NOP) && (s2_ins[11:8] == SUB_LDC);
    // The integer result, per lane: the adder, the product's low / high half, AND / OR, or a word all
    // lanes share (CONST, LDC). An op that writes no register may give anything here.
    wire s2_nop = (s2_op == OP_NOP);
    wire s2_mm = LOGIC && s2_nop && (s2_ins[11:9] == SUB_MIN[3:1]);           // MIN, MAX (ins[8]): rs - rt decides
    wire s2_sub = (s2_op == OP_SUB) || s2_mm || (LOGIC && s2_nop && s2_ins[11:8] == SUB_SHADE);
    wire s2_add = (s2_op == OP_ADD) || (s2_op == OP_SUB) || (LOGIC && s2_nop && s2_ins[11:8] == SUB_SHADE);
    wire s2_and = LOGIC && s2_nop && (s2_ins[11:8] == SUB_AND), s2_or = LOGIC && s2_nop && (s2_ins[11:8] == SUB_OR);
    wire s2_lsh = LOGIC && s2_nop && ((s2_ins[11:8] == SUB_SHL) || (s2_ins[11:8] == SUB_SHR));
    wire s2_mul = (s2_op == OP_MUL) || (LOGIC && s2_nop && (s2_ins[11:8] == SUB_MULHU)) || s2_lsh;
    // SHADE: rs minus a part of each channel, on the adder: each part is less than its channel, so no borrow goes from one to the next
    wire s2_shade = LOGIC && s2_nop && (s2_ins[11:8] == SUB_SHADE);
    function automatic [15:0] shade(input [15:0] c);
        shade = {2'b0, c[15:13], 1'b0, 5'({1'b0, c[10:7]} + {2'b0, c[10:8]}), 1'b0, 4'({1'b0, c[4:2]} + {2'b0, c[4:3]})};
    endfunction
    wire s2_mhi = s2_nop && !s2_ins[8];                                  // of a multiply: SHR, MULHU
`ifdef TG_BIG
    wire [D-1:0] s2_cmn = (s2_op == OP_CONST) ? ((FR && s2_ins[22]) ? {D{1'b0}} : s2_ins[D-1:0]) :
                          s2_ldc ? (s2_ins[13] ? c_q[0][31:16] : c_q[0][15:0]) : {D{1'b0}};
`else
    wire [31:0] c_qk [TG-1:0];                 // c_q for the integer side
    wire c_mid; generate if (CM2X) begin : cmid clk_mid u (.clk(clk), .clk2(clk2), .mid(c_mid)); end else begin : ncmid assign c_mid = 1'b0; end endgenerate
    generate for (gl = 0; gl < TG; gl = gl + 1) begin : cqk
        if (CM2X) begin : m cap_mid u (.clk2(clk2), .mid(c_mid), .d(c_q[gl]), .q(c_qk[gl])); end else begin : d assign c_qk[gl] = c_q[gl]; end
    end endgenerate
    wire [D-1:0] s2_cmn = (s2_op == OP_CONST) ? ((FR && s2_ins[22]) ? {D{1'b0}} : s2_ins[D-1:0]) :
                          s2_ldc ? (s2_ins[13] ? c_qk[0][31:16] : c_qk[0][15:0]) : {D{1'b0}};
`endif
    wire [D-1:0] alu [T-1:0];
    wire [D-1:0] alu_hi [T-1:0];
    // I32: a and b, a and not b, b and not a: AND, OR, XOR, MOV / CMOV
    wire [4:0] s2_f = s2_ins[11:7];
    wire k_mv = s2_i && (s2_f == I_MOV || s2_f == I_CMOV);
    wire k_ab = s2_i && (s2_f == I_AND || s2_f == I_OR) || k_mv, k_anb = s2_i && (s2_f == I_OR || s2_f == I_XOR), k_bna = k_anb || k_mv;
    wire k_as = s2_i && (s2_f == I_ADD || s2_f == I_SUB), k_sub = s2_i && s2_f != I_ADD;
    wire k_pl = s2_i && (s2_f == I_SHL || s2_f == I_MUL), k_ph = s2_i && (s2_f == I_SHR || s2_f == I_MULHU);
    wire k_eq = s2_i && (s2_f == I_EQ || s2_f == I_FEQ || s2_f == I_FLE), k_lt = s2_i && (s2_f == I_LT || s2_f == I_LTU || s2_f == I_FLT || s2_f == I_FLE);
    wire k_un = s2_f == I_LTU, k_fc = s2_f == I_FEQ || s2_f == I_FLT || s2_f == I_FLE;
    wire n_ab = k_ab || s2_and || s2_or || s2_mm, n_anb = k_anb || s2_or, n_bna = k_bna || s2_or;
    wire n_p0 = k_pl || (s2_mul && !s2_mhi), n_p32 = k_ph || (s2_lsh && s2_mhi), n_p16 = s2_mul && s2_mhi && !s2_lsh;
    wire s2_wr = (s2_op == OP_ADD) || (s2_op == OP_SUB) || (s2_op == OP_MUL) || (s2_op == OP_DIV && !is_i32b(s2_ins)) || (s2_op == OP_CONST) || is_logic(s2_ins) || s2_ldc;      // writes a register in WB
    wire s2_ldk = s2_i && s2_f == I_LDK; wire [15:0] s2_cml [TG-1:0];
    wire [15:0] s2_cmh [TG-1:0];               // CONST.F, LDC.F: the upper half
`ifdef TG_BIG
    // (what the instruction says is decoded in READ, a copy for every four lanes: the constants come late from their memory; timing)
    reg [15:0] cst_q, csh_q; reg [TG-1:0] kcl /* synthesis syn_preserve = 1 */, kch /* synthesis syn_preserve = 1 */, kck /* synthesis syn_preserve = 1 */, kcu /* synthesis syn_preserve = 1 */;
    wire s1_lcd = RASTER && s1_ins[31:28] == OP_NOP && s1_ins[11:8] == SUB_LDC, s1_lkd = is_i32(s1_ins) && s1_ins[11:7] == I_LDK, s1_cs = s1_ins[31:28] == OP_CONST;
    reg s1_lcq /* synthesis syn_preserve = 1 */, s1_lkq /* synthesis syn_preserve = 1 */; always @(posedge clk) if (issue_fire) begin s1_lcq <= |(iss_ao & ib_ldc); s1_lkq <= |(iss_ao & ib_ldk & ~ib_ldc); end
    wire s1_lc = (CKR != 0) ? s1_lcq : s1_lcd, s1_lk = (CKR != 0) ? s1_lkq : s1_lkd;      // (said at issue: s1_ins lies far from the constants; timing)
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && s1_valid && (s1_lc != s1_lcd || s1_lk != s1_lkd)) $display("SB_ERROR t=%0t constants: the kind said at issue", $time);
`endif
    always @(posedge clk) begin
        cst_q <= s1_ins[15:0] & {16{s1_cs && !(FR && s1_ins[22])}}; csh_q <= s1_ins[15:0] & {16{s1_cs && s1_ins[22]}};
        kcl <= {TG{s1_lc && !s1_ins[13]}}; kch <= {TG{s1_lc && s1_ins[13]}}; kck <= {TG{s1_lk}}; kcu <= {TG{(s1_lc && s1_ins[12]) || s1_lk}};
    end
`endif
    generate for (gl = 0; gl < TG; gl = gl + 1) begin : cmh
`ifdef TG_BIG
        assign s2_cmh[gl] = csh_q | (c_q[gl][31:16] & {16{kcu[gl]}});
        assign s2_cml[gl] = cst_q | (c_q[0][31:16] & {16{kch[gl]}}) | (c_q[0][15:0] & {16{kcl[gl]}}) | (c_q[gl][15:0] & {16{kck[gl]}});
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && s2_valid && (s2_cml[gl] !== (s2_cmn | (c_q[gl][15:0] & {16{s2_ldk}})) || s2_cmh[gl] !== ((s2_ins[15:0] & {16{s2_op == OP_CONST && s2_ins[22]}}) | (c_q[gl][31:16] & {16{(s2_ldc && s2_ins[12]) || s2_ldk}})))) $display("SB_ERROR t=%0t the constant's decode", $time);
`endif
`else
        assign s2_cmh[gl] = (s2_ins[15:0] & {16{s2_op == OP_CONST && s2_ins[22]}}) | (c_q[gl][31:16] & {16{(s2_ldc && s2_ins[12]) || s2_ldk}});
        assign s2_cml[gl] = s2_cmn | (c_q[gl][15:0] & {16{s2_ldk}});
`endif
    end endgenerate
    // the second operand when it is no register: the immediate, or a special number (the thread's own is added a lane)
    wire s1_im = is_i32(s1_ins) && s1_ins[12], s1_ts = !s1_im && !t_f(s1_ins) && spr(ft(s1_ins)), s1_ti = !s1_im && !t_f(s1_ins) && !spr(ft(s1_ins));
    wire s1_ss = !s_f(s1_ins) && spr(fs(s1_ins)), s1_si = !s_f(s1_ins) && !spr(fs(s1_ins));
`ifdef TG_BIG
    // UW: the registers' words are taken or not: known at the issue, a copy for every four lanes (timing: one net to all lanes' operands took a third of the cycle)
    reg [TG-1:0] s1_xr /* synthesis syn_preserve = 1 */, s1_xt /* synthesis syn_preserve = 1 */, s1_imq /* synthesis syn_preserve = 1 */, s1_tsq /* synthesis syn_preserve = 1 */, s1_ssq /* synthesis syn_preserve = 1 */;      // (s1_imq, s1_tsq, s1_ssq: s1_im, s1_ts, s1_ss)
    always @(posedge clk) if (issue_fire) begin s1_xr <= {TG{|(iss_oh & ib_xr)}}; s1_xt <= {TG{|(iss_oh & ib_xt)}}; s1_ssq <= {TG{|(iss_oh & ~ib_xr)}}; s1_imq <= {TG{|(iss_oh & ib_im)}}; s1_tsq <= {TG{|(iss_oh & ~ib_im & ~ib_xt)}}; end
    // R30's upper half (I32): the number of the warp's first thread among all the core's, for memory of a thread's own
    // (which of R29, R30, R31: the register's two low bits, as the ones above)
    reg [2*TG-1:0] s1_fs2 /* synthesis syn_preserve = 1 */, s1_ft2 /* synthesis syn_preserve = 1 */; always @(posedge clk) if (issue_fire) begin s1_fs2 <= {TG{2'(fs(ibn))}}; s1_ft2 <= {TG{2'(ft(ibn))}}; end
    // (s1_bid: R29, the warp's block, chosen among the warps at the issue. s1_ssq, s1_tsq say that the register is R29, R30 or R31, its two low bits which one: timing)
    wire [15:0] s1_wt = (16'(s1_ws)) * 16'(T); reg [D-1:0] s1_bid; always @(posedge clk) if (issue_fire) s1_bid <= D'(block_id[iwc[5].w]);
    wire [31:0] s1_aq [TG-1:0]; for (genvar q = 0; q < TG; q = q + 1) begin : s1ag
        wire [31:0] x /* synthesis syn_keep = 1 */; assign s1_aq[q] = x; wire [1:0] r = s1_fs2[2*q +: 2];
        assign x = {s1_wt & {16{s1_ssq[q] && r[1:0] == 2'd2}}, (s1_bid & {D{s1_ssq[q] && r[1:0] == 2'd1}}) | (D'(T) & {D{s1_ssq[q] && r[1:0] == 2'd2}})};
    end
    wire [31:0] s1_bq [TG-1:0]; for (genvar q = 0; q < TG; q = q + 1) begin : s1bg
        wire [31:0] x /* synthesis syn_keep = 1 */; assign s1_bq[q] = x; wire [1:0] r = s1_ft2[2*q +: 2];
        assign x = (imm(s1_ins) & {32{s1_imq[q]}}) | {s1_wt & {16{s1_tsq[q] && r[1:0] == 2'd2}}, (s1_bid & {D{s1_tsq[q] && r[1:0] == 2'd1}}) | (D'(T) & {D{s1_tsq[q] && r[1:0] == 2'd2}})};
    end
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && s1_valid && ((s1_ss && !spr(fs(s1_ins))) || s1_bid != D'(block_id[s1_w]))) $display("SB_ERROR t=%0t s1_bid", $time);
    always @(posedge clk) if (!rst_q && s1_valid && (s1_imq != {TG{s1_im}} || s1_tsq != {TG{s1_ts}} || s1_ssq != {TG{s1_ss}} || s1_fs2 != {TG{2'(fs(s1_ins))}} || s1_ft2 != {TG{2'(ft(s1_ins))}})) $display("SB_ERROR t=%0t s1_imq, s1_tsq", $time);
`endif
    generate for (gl = 0; gl < T; gl = gl + 1) begin : ilane
        wire [KW-1:0] k = kk[gl / 4];
        wire [D-1:0] as;
        wire s2_dk = k[KSHD] && s2_rt[gl][15];
        wire [D-1:0] sb = (s2_rt[gl] & {D{!k[KSHD]}}) | (D'(shade(s2_rs[gl][15:0])) & {D{s2_dk}});
        wire lt = (s2_rs[gl][D-1] ^ s2_rt[gl][D-1]) ? s2_rs[gl][D-1] : as[D-1];
        wire tks = k[KMM] && (lt != k[KI8]), tkt = k[KMM] && (lt == k[KI8]);
`else
    // R30's upper half (I32): the number of the warp's first thread among all the core's, for memory of a thread's own
    wire [15:0] s1_wt = 16'(s1_w) * 16'(T);
    wire [31:0] s1_b = (imm(s1_ins) & {32{s1_im}}) | {s1_wt & {16{s1_ts && ft(s1_ins) == RB'(30)}}, special(s1_w, 0, ft(s1_ins)) & {16{s1_ts}}};
    generate for (gl = 0; gl < T; gl = gl + 1) begin : ilane
        wire [D-1:0] as;
        wire s2_dk = s2_shade && s2_rt[gl][15];
        wire [D-1:0] sb = (s2_rt[gl] & {D{!s2_shade}}) | (D'(shade(s2_rs[gl][15:0])) & {D{s2_dk}});
        wire lt = (s2_rs[gl][D-1] ^ s2_rt[gl][D-1]) ? s2_rs[gl][D-1] : as[D-1];
        wire tks = s2_mm && (lt != s2_ins[8]), tkt = s2_mm && (lt == s2_ins[8]);
`endif
        wire [D-1:0] alu0;
        wire [D-1:0] ash; wire i_c;            // I32: the sum's upper half, a comparison's result
        if (I32 != 0) begin : a32
            wire [31:0] as32, a, b;
            assign a = {s2_rs_hi[gl], s2_rs[gl]}; assign b = {s2_rt_hi[gl], s2_rt[gl]};
`ifdef TG_BIG
            addsub #(.W(32)) u_as (.a(a), .b({s2_rt_hi[gl], sb}), .sub(k[KSUB]), .y(as32));
            assign as = as32[D-1:0]; assign ash = as32[31:16];
            // comparisons, from a - b; floating point: sign and magnitude, -0 = 0 (NaN is not looked at)
            wire z31 = (as32[30:0] == '0), df = a[31] ^ b[31], zz = k[KFC] && (a[30:23] == '0);
            wire lt32 = df ? (k[KUN] ? b[31] : a[31] && !(z31 && zz)) : as32[31] ^ (k[KFC] && a[31] && !z31);
            assign i_c = (k[KLT] && lt32) || (k[KEQ] && z31 && (!as32[31] || zz));
            // the 16-bit instructions share all this: their operands' upper halves are 0, so a logic result's is too, a sum's or product's is masked
            // FSAT rd, rs, #0: rs, from 0 to 1 (below 0: 0, from 1 on: 1; the FP unit's NaN, 7FC00000: 0)
            wire fs1 = k[KFS] && !a[31] && (a[30] || (&a[29:23])) && !(a[30] && (&a[29:22])), fs0 = k[KFS] && !a[31] && !(a[30] || (&a[29:23]));
            // a bit in 4 or 5 LUTs, each written out: a logic result and the constant on the two sides of a multiplexer (by a), the sum and a product in one LUT, the rest in the last
            wire [15:0] lgl, lgh; wire [15:0] th /* synthesis syn_keep=1 */;
            for (genvar i = 0; i < 16; i = i + 1) begin : lb
                bit_ab ll (.a(a[i]), .b(b[i]), .kab(k[KAB]), .kanb(k[KANB] || tks || fs0), .kbna(k[KBNA] || tkt), .c(s2_cml[gl / 4][i]), .y(lgl[i]));
                bit_ab lh (.a(a[16 + i]), .b(b[16 + i]), .kab(k[KAB]), .kanb(k[KANB] || fs0), .kbna(k[KBNA]), .c(s2_cmh[gl / 4][i] || (fs1 && i >= 7 && i < 14)), .y(lgh[i]));
            end
            wire sr = DSP1 && k[KSHR], sr1 = s2_rt[gl][4] && k[KI];       // DSP1: a right shift, by 16 or more
            assign th = (ash & {D{k[KAS]}}) | (prod32[gl][31:16] & {D{k[KPL]}});
            assign alu_hi[gl] = th | (DSP1 ? prod32[gl][47:32] & {D{sr && !sr1}} : prod32[gl][63:48] & {D{k[KPH]}}) | lgh;
            assign alu[gl] = (as & {D{k[KADD]}}) | (prod32[gl][15:0] & {D{k[KP0]}}) | (prod32[gl][47:32] & {D{DSP1 ? sr && sr1 : k[KP32]}}) | (prod32[gl][31:16] & {D{k[KP16] || (sr && !sr1)}}) | lgl | D'(i_c);
`else
            addsub #(.W(32)) u_as (.a(a), .b({s2_rt_hi[gl], sb}), .sub(s2_sub || k_sub), .y(as32));
            assign as = as32[D-1:0]; assign ash = as32[31:16];
            // comparisons, from a - b; floating point: sign and magnitude, -0 = 0 (NaN is not looked at)
            wire z31 = (as32[30:0] == '0), df = a[31] ^ b[31], zz = k_fc && (a[30:23] == '0);
            wire lt32 = df ? (k_un ? b[31] : a[31] && !(z31 && zz)) : as32[31] ^ (k_fc && a[31] && !z31);
            assign i_c = (k_lt && lt32) || (k_eq && z31 && (!as32[31] || zz));
            // the 16-bit instructions share all this: their operands' upper halves are 0, so a logic result's is too, a sum's or product's is masked
            wire [15:0] lgl = (a[15:0] & b[15:0] & {16{n_ab}}) | (a[15:0] & ~b[15:0] & {16{n_anb || tks}}) | (~a[15:0] & b[15:0] & {16{n_bna || tkt}});
            wire [15:0] lgh = (a[31:16] & b[31:16] & {16{n_ab}}) | (a[31:16] & ~b[31:16] & {16{n_anb}}) | (~a[31:16] & b[31:16] & {16{n_bna}});
            assign alu_hi[gl] = (ash & {D{k_as}}) | (prod32[gl][31:16] & {D{k_pl}}) | (prod32[gl][63:48] & {D{k_ph}}) | lgh | s2_cmh[gl / 4];
            assign alu[gl] = (as & {D{s2_add || k_as}}) | (prod32[gl][15:0] & {D{n_p0}}) | (prod32[gl][47:32] & {D{n_p32}}) | (prod32[gl][31:16] & {D{n_p16}}) | lgl | s2_cml[gl / 4] | D'(i_c);
`endif
        end else begin : a16
            addsub #(.W(D)) u_as (.a(s2_rs[gl]), .b(sb), .sub(s2_sub), .y(as));
            assign ash = '0; assign i_c = 1'b0; assign alu_hi[gl] = '0; assign alu[gl] = alu0;
        end
        wire [D-1:0] pr = s2_mhi ? prod[gl][2*D-1:D] : prod[gl][D-1:0];
        wire [D-1:0] lg = (s2_rs[gl] & {D{tks}}) | (s2_rt[gl] & {D{tkt}}) | (s2_rs[gl] & s2_rt[gl] & {D{s2_and}}) | ((s2_rs[gl] | s2_rt[gl]) & {D{s2_or}});
        wire [D-1:0] sh = (LOGIC && !MSHIFT && s2_lsh) ? (s2_mhi ? (s2_rs[gl] >> s2_rt[gl][3:0]) : (s2_rs[gl] << s2_rt[gl][3:0])) : {D{1'b0}};
        wire [D-1:0] ot = (HAS_DIV && I32 == 0 && s2_op == OP_DIV) ? s2_rs[gl] / s2_rt[gl] :
                          (LOGIC && CSCALE && s2_nop && s2_ins[11:8] == SUB_CSCALE) ? cscale(s2_rs[gl], s2_rt[gl][5:0]) : {D{1'b0}};
        assign alu0 = (as & {D{s2_add}}) | (pr & {D{s2_mul && !(s2_lsh && !MSHIFT)}}) | lg | s2_cmn | sh | ot;
    end endgenerate
    // CMP (lane 0; branches use lane 0): {rs != rt, rs == rt, 0} (rs - rt against 0 as unsigned numbers)
    wire s2_eq = (s2_rs[0] == s2_rt[0]);
    logic s2_an;
    always @(*) begin s2_an = 1'b1; for (int l = 0; l < T; l = l + 1) s2_an = s2_an && (s2_rs[l][15] || !s2_ten[l]); end      // (a lane without a thread has no vote: the last block of a launch whose count is no multiple of T)
    wire s2_taken = (s2_op == OP_BR) && ((nzp[s2_w] & s2_ins[27:25]) != 3'b000 || (I32 != 0 && (&s2_ins[27:25])) || (BRV != 0 && s2_ins[27:24] == 4'b0001 && s2_an));      // (I32: BR also before any CMP)
    // ---- threads that go different ways. A warp has the threads that run (am), where they stop (cj: valid, J) and whether others wait to run
    // up to there (cw). A level of the stack: what all this was before (fa), and the place and threads that wait (fb).
    reg [T-1:0] am [WARPS-1:0];
    wire s2_bi = s2_valid && is_i32b(s2_ins);
    wire dv_tk; wire [PB-1:0] dv_pc;           // EXEC: a branch taken, to there
    generate if (I32 != 0 && SIMT != 0) begin : dv
        localparam SD = 4;                     // log2 of the levels
        reg [PB:0] cj [WARPS-1:0]; reg [SD-1:0] sp [WARPS-1:0]; reg [WARPS-1:0] cw;
        (* ram_style = "block", no_rw_check *) reg [T+PB+1:0] fa [0:(WARPS<<SD)-1];
        (* ram_style = "block", no_rw_check *) reg [T+PB-1:0] fb [0:(WARPS<<SD)-1];
        reg [T+PB+1:0] qa; reg [T+PB-1:0] qb;
`ifdef TG_BIG
        reg fw, gw; reg [WB+SD-1:0] fwa, gwa; reg [T+PB+1:0] fwd; reg [T+PB-1:0] gwd;
`endif
        // what the warp in EXEC has (am: s2_ten), read in READ: nothing changes it in between, a warp waits for its branch (timing)
        reg [PB:0] cj2; reg [SD-1:0] sp2; reg cw2; always @(posedge clk) begin cj2 <= cj[s1_w]; sp2 <= sp[s1_w]; cw2 <= cw[s1_w]; end
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && s2_bi && (s2_ten !== am[s2_w] || cj2 !== cj[s2_w] || sp2 !== sp[s2_w] || cw2 !== cw[s2_w])) $display("SB_ERROR t=%0t branch: the warp's threads changed", $time);
`endif
        wire [31:0] im = imm(s2_ins);
        // (jn, fz, same, sp1: known in READ, a register of this unit's own each: the instruction's bits have far to go, and the stack's address and write came last of all; timing)
        wire jn1 = s1_ins[11:7] == I_JOIN; wire [31:0] im1 = imm(s1_ins);
        reg jn /* synthesis syn_preserve = 1 */, fz /* synthesis syn_preserve = 1 */, same; reg [SD-1:0] sp1; wire lj = im[10], nj = im[26];
        always @(posedge clk) begin jn <= jn1; fz <= s1_ins[7]; same <= cj[s1_w] == {1'b1, jn1 ? s1_pc : im1[16 +: PB]}; sp1 <= sp[s1_w] + SD'(1); end
        wire [PB:0] j = {1'b1, jn ? s2_pc : im[16 +: PB]};
        reg [T-1:0] t, n;
        reg [WARPS-1:0] st_q; always @(posedge clk) st_q <= start;   // am is taken a cycle after the start too: dispatch.sv sets thread_count at the start's edge
        always @(*) for (int l = 0; l < T; l = l + 1) begin t[l] = s2_ten[l] && (s2_rs[l][0] ^ fz); n[l] = s2_ten[l] && !(s2_rs[l][0] ^ fz); end
        wire two = !jn && (|t) && (|n), kp = !lj && !nj;
        wire nw = two && (!same || (kp && cw2));       // a level more
        wire [SD-1:0] ns = nw ? sp1 : sp2;
        wire up = jn && same && !cw2, ot = jn && same && cw2;     // all are here: back to what was before; the others' turn
        assign dv_tk = jn ? ot || (up && qa[PB:0] == j) : (|t) && !(two && lj);
        assign dv_pc = !jn ? im[PB-1:0] : ot ? qb[PB-1:0] : s2_pc;
`ifdef TG_BIG
        always @(posedge clk) begin
            qa <= fa[{s1_w, sp[s1_w]}]; qb <= fb[{s1_w, sp[s1_w]}];
            // (written a cycle later, from registers: the warp's next branch cannot be in READ by then)
            fw <= !rst_q && s2_bi && nw; gw <= !rst_q && s2_bi && two && kp; fwa <= {s2_w, sp1}; gwa <= {s2_w, ns}; fwd <= {cw2, s2_ten, cj2}; gwd <= {n, s2_pc + PB'(1)};
            if (fw) fa[fwa] <= fwd;
            if (gw) fb[gwa] <= gwd;
`ifdef SB_SIM
            if (!rst_q && s2_bi && (jn !== (s2_f == I_JOIN) || fz !== s2_f[0] || same !== (cj2 == j) || sp1 !== SD'(sp2 + 1))) $display("SB_ERROR t=%0t branch: known too early", $time);
            if (s1_valid && is_i32b(s1_ins) && ((fw && fwa[SD +: WB] == s1_w) || (gw && gwa[SD +: WB] == s1_w))) $display("SB_ERROR t=%0t branch: the stack is read while it is written", $time);
`endif
`else
        // (both halves are always written: the GW2AR's block RAM changes bits of a half that is not enabled, syn/gw2a/bram_be; no new level: fa as it was read)
        ram_be2 #(.W(T + PB + 2), .AB(WB + SD)) f (.clk(clk), .we({2{s2_bi && two && (kp || nw)}}), .wa({s2_w, ns}),
            .wd({2'b00, n, s2_pc + PB'(1), nw ? {cw2, s2_ten, cj2} : qa}), .ra({s1_w, sp[s1_w]}), .q({qb, qa}));
        always @(posedge clk) begin
`endif
            for (int w = 0; w < WARPS; w = w + 1)
                if (rst_q || !running[w] || !st_q[w]) begin
                    for (int l = 0; l < T; l = l + 1) am[w][l] <= l < thread_count[w];
                    cj[w] <= '0; sp[w] <= '0; cw[w] <= 1'b0;
                end else if (s2_bi && s2_w == WB'(w)) begin
                    if (two) begin am[w] <= lj ? n : t; cj[w] <= j; sp[w] <= ns; cw[w] <= kp || (cw[w] && !nw); end
                    if (ot) begin am[w] <= qb[PB +: T]; cw[w] <= 1'b0; end
                    if (up) begin {cw[w], am[w], cj[w]} <= qa; sp[w] <= sp[w] - SD'(1); end
                end
        end
`ifdef DVT
        always @(posedge clk) if (!rst_q && s2_bi) $display("DV t=%0t w%0d pc=%0d f=%0d am=%b t=%b n=%b cj=%h cw=%b sp=%0d tk=%b to=%0d qa=%h qb=%h b%0d", $time, s2_w, s2_pc, s2_f, am[s2_w], t, n, cj[s2_w], cw[s2_w], sp[s2_w], dv_tk, dv_pc, qa, qb, block_id[s2_w]);
`endif
`ifdef TINYGPU_STATS
        // no warp has started or ended for 100000 cycles while some run: what they are doing (4 times, 50 cycles apart: do they move?)
        integer z_quiet = 0; reg [WARPS-1:0] z_run;
        always @(posedge clk) begin
            z_run <= running; z_quiet <= (rst_q || running != z_run || running == '0) ? 0 : z_quiet + 1;
            if (z_quiet >= 100000 && z_quiet < 100200 && z_quiet % 50 == 0) begin
                $display("ERROR core: no warp ended for 100000 cycles, t=%0t", $time);
                for (int w = 0; w < WARPS; w = w + 1) $display("  DUMP warp %0d: running %b, block %0d, pc %0d, threads %b, meet at %0d (valid %b), others wait %b, level %0d", w, running[w], block_id[w], pc[w], am[w], cj[w][PB-1:0], cj[w][PB], cw[w], sp[w]);
            end
        end
        always @(posedge clk) if (!rst_q && s2_bi && nw && &sp[s2_w]) $display("SB_ERROR t=%0t too many levels of branches", $time);
        always @(posedge clk) if (!rst_q && s2_valid && s2_op == OP_RET && cj[s2_w][PB]) $display("SB_ERROR t=%0t RET while threads wait", $time);
`endif
    end else begin : ndv
        assign dv_tk = 1'b0; assign dv_pc = '0;
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : c for (genvar l = 0; l < T; l = l + 1) begin : m always @(*) am[gw][l] = l < thread_count[gw]; end end
    end endgenerate
    wire s2_is_mem = is_mem(s2_ins);
    wire s2_is_fp = is_fp(s2_ins);
    wire s2_is_tex = is_tex(s2_ins);
    wire s2_is_emit = is_emit(s2_ins);

    // ------------------------------------------------------------------
    // Sequential logic
    // ------------------------------------------------------------------
    always @(posedge clk) begin
        begin      // the words themselves and what only counts with a valid bit need no reset, and get none: it came from far away in front of their enables (timing)
            // ---- ISSUE -> READ
`ifdef TG_BIG
            s1_valid <= issue_fire || (SWAP && s1_l1); s1_l1 <= SWAP && (|(iss_ao & ib_ldc)); s1_bk <= (|(iss_ao & (ib_ldc | ib_st2))) || s1_q4 || ((P4 != 0) && s1_c1);
            s1f_valid <= issue_f; s2f_valid <= s1f_valid; s2f_w <= s1f_w; s2f_ins <= s1f_ins;
            if (clash) dprio <= !dprio;
            // after a cycle of such an instruction comes one for the others, if any is ready
            if (DUAL == 3) xm <= (xm != 2'd1 && xm_a) ? 2'd1 : (xm != 2'd2 && xm_f) ? 2'd2 : (xm_p || xm == 2'd0) ? 2'd0 : (xm == 2'd1 && xm_a) ? 2'd1 : (xm == 2'd2 && xm_f) ? 2'd2 : 2'd0;
            if (issue_f) begin last_f <= issue_fw; s1f_w <= issue_fw; s1f_ins <= ibuf[issue_fw]; end
            if (DUAL != 0) for (int l = 0; l < T; l = l + 1) begin
                s2f_rs[l] <= s_f(s1f_ins) ? f_rs[l] : spr(fs(s1f_ins)) ? (fs(s1f_ins) == RB'(30) ? {(16'(s1f_w)) * 16'(T), special(s1f_w, l, fs(s1f_ins))} : {16'd0, special(s1f_w, l, fs(s1f_ins))}) : {i_rs_hi[l], i_rs[l]};
                if (I32 != 0 && s1f_ins[31:28] == OP_FCVT && s1f_ins[11:10] == 2'd0) s2f_rs[l][16] <= s1f_ins[9];       // (see opnd: timing)
                s2f_rt[l] <= (XF2I && s1f_ins[31:28] == OP_FCVT && s1f_ins[11:10] == 2'd1) ? 32'h80000000 : f_rt[l];      // (fp_exec XIN)
            end
`else
            s1_valid <= issue_fire || (SWAP && s1_l1); s1_l1 <= SWAP && (|(iss_oh & ib_ldc));
`endif
            if (FR) begin
                rsv_i <= (rsv_i >> 1) | iss_ri;
                rsv_f <= (rsv_f >> 1) | iss_rf;
            end
            fp_hist <= {fp_hist[FPP-1:0], iss_fp};
            mul_hist <= {mul_hist[1:0], iss_fmul};
            if (issue_fire) begin
                last_issue <= issue_w;
`ifdef TG_BIG
                s1_w <= issue_w; s1_wi <= issue_w; s1_ws <= issue_w;
                s1_ins <= ibn;
`else
                s1_w <= issue_w;
                s1_ins <= iss_ins;
`endif
`ifdef TG_BIG
                s1_hw <= ib_hw[iwc[4].w]; s1_hf <= ib_hf[iwc[4].w]; s1_cmp <= ib_cmp[iwc[4].w];
`else
                s1_hw <= ib_hw[issue_w]; s1_hf <= ib_hf[issue_w]; s1_cmp <= ib_cmp[issue_w];
`endif
`ifdef TG_BIG
                s1_pc <= pc[iwc[4].w];
`else
                s1_pc <= pc[issue_w];
`endif
            end

            // ---- READ -> EXEC
            s2_valid <= s1_valid && !(SWAP && s1_l1);
            s2_mv <= s1_valid && is_mem(s1_ins); s2_ldq <= is_ld(s1_ins); s2_i <= is_i32(s1_ins); s2_fpv <= s1_valid && is_fp(s1_ins);
            s2_w <= s1_w;
            for (int l = 0; l < T; l = l + 1) s2_ten[l] <= am[s1_w][l];
            s2_ins <= s1_ins;            op_shl <= LOGIC && (s1_ins[31:28] == OP_NOP) && (s1_ins[11:8] == SUB_SHL) || (is_i32(s1_ins) && s1_ins[11:7] == I_SHL);            op_shr <= LOGIC && (s1_ins[31:28] == OP_NOP) && (s1_ins[11:8] == SUB_SHR) || (is_i32(s1_ins) && s1_ins[11:7] == I_SHR);
            s2_hw <= s1_hw; s2_hf <= s1_hf; s2_cmp <= s1_cmp;
            s2_pc <= s1_pc;
            for (int l = 0; l < T; l = l + 1) begin
                if (FR) begin
                    s2_rs[l] <= s_f(s1_ins) ? f_rs[l][15:0] : (spr(fs(s1_ins))) ? special(s1_w, l, fs(s1_ins)) : i_rs[l];
                    s2_rt[l] <= t_f(s1_ins) ? f_rt[l][15:0] : (spr(ft(s1_ins))) ? special(s1_w, l, ft(s1_ins)) : i_rt[l];
                    s2_rs_hi[l] <= f_rs[l][31:16];
                    s2_rt_hi[l] <= f_rt[l][31:16];
                    if (I32 != 0) begin
`ifdef TG_BIG
                        {s2_rs_hi[l], s2_rs[l]} <= (UW ? {i_rs_hi[l], i_rs[l]} & {32{s1_xr[l / 4]}} : (f_rs[l] & {32{s_f(s1_ins)}}) | ({i_rs_hi[l], i_rs[l]} & {32{s1_si}})) | s1_aq[l / 4] | (32'(l) & {32{s1_ssq[l / 4] && (&s1_fs2[2*(l/4) +: 2])}});
                        {s2_rt_hi[l], s2_rt[l]} <= (UW ? {i_rt_hi[l], i_rt[l]} & {32{s1_xt[l / 4]}} : (f_rt[l] & {32{t_f(s1_ins) && !s1_im}}) | ({i_rt_hi[l], i_rt[l]} & {32{s1_ti}})) | s1_bq[l / 4] | (32'(l) & {32{s1_tsq[l / 4] && (&s1_ft2[2*(l/4) +: 2])}});
                    end
                end else begin
                    s2_rs[l] <= (spr(fs(s1_ins))) ? special(s1_ws, l, fs(s1_ins)) : rf_rs[(FR ? 0 : s1_w * T) + l];
                    s2_rt[l] <= (spr(ft(s1_ins))) ? special(s1_ws, l, ft(s1_ins)) : rf_rt[(FR ? 0 : s1_w * T) + l];
`else
                        {s2_rs_hi[l], s2_rs[l]} <= (f_rs[l] & {32{s_f(s1_ins)}}) | ({i_rs_hi[l], i_rs[l]} & {32{s1_si}}) | {s1_wt & {16{s1_ss && fs(s1_ins) == RB'(30)}}, special(s1_w, l, fs(s1_ins)) & {16{s1_ss}}};
                        {s2_rt_hi[l], s2_rt[l]} <= (f_rt[l] & {32{t_f(s1_ins) && !s1_im}}) | ({i_rt_hi[l], i_rt[l]} & {32{s1_ti}}) | s1_b | (32'(l) & {32{s1_ts && ft(s1_ins) == RB'(31)}});
                    end
                end else begin
                    s2_rs[l] <= (spr(fs(s1_ins))) ? special(s1_w, l, fs(s1_ins)) : rf_rs[(FR ? 0 : s1_w * T) + l];
                    s2_rt[l] <= (spr(ft(s1_ins))) ? special(s1_w, l, ft(s1_ins)) : rf_rt[(FR ? 0 : s1_w * T) + l];
`endif
                    if (HAS_FP && FP32) begin
                        s2_rs_hi[l] <= rf_rs_hi[(FR ? 0 : s1_w * T) + l];
                        s2_rt_hi[l] <= rf_rt_hi[(FR ? 0 : s1_w * T) + l];
                    end
                end
            end

            // ---- EXEC -> WB (memory ops go to the LSUs instead)
            s3_valid <= s2_valid && !s2_is_mem && !s2_is_fp && !s2_is_tex && !is_last(s2_ins);
            s3_w <= s2_w;
            s3_rd <= fd(s2_ins);
`ifdef TG_BIG
            s3_we <= s2_wr;
`else
            s3_we <= (s2_op == OP_ADD) || (s2_op == OP_SUB) || (s2_op == OP_MUL) ||
                     (s2_op == OP_DIV && !is_i32b(s2_ins)) || (s2_op == OP_CONST) || is_logic(s2_ins) || s2_ldc;
`endif
            s3_nzp_we <= (s2_op == OP_CMP);
            s3_ret <= (s2_op == OP_RET);
            s3_br <= is_br(s2_ins);
            s3_tk <= s2_taken || (s2_bi && dv_tk);
            // SB: only a taken branch uses it (pc still holds the branch's own address)
            s3_next_pc <= is_i32b(s2_ins) ? dv_pc : (SB || s2_taken) ? br_tgt(s2_ins) : s2_pc + PB'(1);
            for (int l = 0; l < T; l = l + 1) s3_val[l] <= alu[l];
            s3_ne <= !s2_eq;
            s3_an <= !s2_eq && s2_an;
            s3_f <= wb_f(s2_ins);
            for (int l = 0; l < T; l = l + 1) begin
                s3_val_hi[l] <= (I32 != 0) ? alu_hi[l] :
                                (s2_op == OP_CONST) ? s2_ins[15:0] : c_q[l / 4][31:16];   // CONST.F / LDC.F
                s3_no[l] <= s2_i && (s2_ins[11:7] == I_CMOV) && !s2_rs[l][0];
            end
        end
        if (rst_q) begin      // (last: it counts)
            last_issue <= WARPS - 1;
            rsv_i <= '0; rsv_f <= '0;
            fp_hist <= '0;
            mul_hist <= '0;
`ifdef TG_BIG
            s1_valid <= 1'b0; s1_l1 <= 1'b0; s1_bk <= 1'b0; s1f_valid <= 1'b0; s2f_valid <= 1'b0; dprio <= 1'b0; xm <= 2'd0; last_f <= WARPS - 1;
`else
            s1_valid <= 1'b0; s1_l1 <= 1'b0;
`endif
            s2_valid <= 1'b0; s2_mv <= 1'b0; s2_fpv <= 1'b0;
            s3_valid <= 1'b0;
        end
    end

    // ------------------------------------------------------------------
    // FP unit (FP_LANES > 0)
    // ------------------------------------------------------------------
    wire fp_done, fp_done_wide, fp_done_r;
    wire [WB-1:0] fp_done_w;
    wire [3:0] fp_done_op;
    wire [RB-1:0] fp_done_rd;
    wire [31:0] fp_res [T-1:0];
    // FMAI: the result comes out of the FP unit as FP32 (done_op 9), becomes an int16 here (toward zero, like FCVT kind 1) and is
    // written a cycle later
    function automatic [15:0] f2i16(input [31:0] f);
        reg [15:0] m;
        m = {1'b1, f[22:8]} >> (4'd14 - f[26:23]);
        if (f[30:23] < 8'd127 || (f[30:23] == 8'hFF && f[22:6] != 0)) f2i16 = 16'd0;
        else if (f[30:23] >= 8'd142) f2i16 = f[31] ? 16'h8000 : 16'h7FFF;
        else f2i16 = f[31] ? -m : m;
    endfunction
    reg xi_v; reg [TG-1:0] xi_vq /* synthesis syn_preserve = 1 */; reg [WB-1:0] xi_w; reg [RB-1:0] xi_rd; wire [15:0] xi_d [T-1:0]; wire [31:0] fp_lo [FP_LANES-1:0];
    wire fp_x = (FMA != 0) && (FPRF != 0) && (fp_done_op == 4'h9);
    assign fp_done = fp_done_r && !fp_x;
    wire [KG-1:0] px_z; reg [KG-1:0] xpx /* synthesis syn_preserve = 1 */;      // xpx (XD): what is written is the pixel unit's
    if (XD != 0) begin : xil      // results on their way: [k]: k cycles more
        reg [XD:1] v, x; reg [WB-1:0] w [XD:1]; reg [RB-1:0] d [XD:1]; wire [XD:0] e; wire [XD:0] m; wire i = fp_done_r && fp_x;
        for (genvar k = 0; k <= XD; k = k + 1) begin : q assign e[k] = i && ((px_z[0] ? PXD : CVD) == k); end
        always @(posedge clk) begin
            for (int k = 1; k < XD; k = k + 1) begin v[k] <= !rst_q && (e[k] || v[k+1]); x[k] <= e[k] ? px_z[0] : x[k+1]; w[k] <= e[k] ? fp_done_w : w[k+1]; d[k] <= e[k] ? fp_done_rd : d[k+1]; end
            v[XD] <= !rst_q && e[XD]; x[XD] <= px_z[0]; w[XD] <= fp_done_w; d[XD] <= fp_done_rd;
            xi_v <= !rst_q && (e[0] || v[1]); xi_vq <= {TG{!rst_q && (e[0] || v[1])}}; xpx <= {KG{e[0] ? px_z[0] : x[1]}}; xi_w <= e[0] ? fp_done_w : w[1]; xi_rd <= e[0] ? fp_done_rd : d[1];
`ifdef SB_SIM
            for (int k = 0; k < XD; k = k + 1) if (!rst_q && e[k] && v[k+1]) $display("SB_ERROR t=%0t xil: two results in one place", $time);
`endif
        end
    end else
    always @(posedge clk) begin
        xpx <= '0; xi_v <= !rst_q && fp_done_r && fp_x; xi_vq <= {TG{!rst_q && fp_done_r && fp_x}}; xi_w <= fp_done_w; xi_rd <= fp_done_rd;
    end
    // FMAI, FMULI, FCVT to an integer, ins[34:32]: a field of a pixel. 0: an int16; 1: 0 .. 31 at bit 0, 2: 0 .. 63 at bit 5, 3: 0 .. 31 at bit 11,
    // 4: 0 .. 255 at bit 0, 5: 0 .. 255 at bit 8, 6: 0 .. 65535 (below 0: 0, above: the largest; the other bits are 0).
    // FCVTU from one: 1, 2, 3 as above, 4 .. 7: byte 0 .. 3 of rs. (fkc: a copy for every four lanes: timing)
    wire [2:0] fp_pfk; wire [12:0] fkc [KG-1:0];
`ifdef TG_BIG
    wire cv_d = fp_done_r && fp_x && !px_z[0];      // CVD: a result for the converters: the even lanes' now, the odd ones' (and its kind) in the next cycle
    function automatic [12:0] fkdec(input [2:0] k);      // {which bits: 15:11, 10:8, 7:5, 4:0; without a sign; the place: 14 - it; the exponent from which it is too large}
        case (k)
            3'd1: fkdec = {4'b0001, 1'b1, 4'd14, 4'd4}; 3'd2: fkdec = {4'b0110, 1'b1, 4'd9, 4'd5}; 3'd3: fkdec = {4'b1000, 1'b1, 4'd3, 4'd4};
            3'd4: fkdec = {4'b0011, 1'b1, 4'd14, 4'd7}; 3'd5: fkdec = {4'b1100, 1'b1, 4'd6, 4'd7}; 3'd6: fkdec = {4'b1111, 1'b1, 4'd14, 4'd15};
            default: fkdec = {4'b1111, 1'b0, 4'd14, 4'd14};
        endcase
    endfunction
    for (genvar q = 0; q < KG; q = q + 1) begin : fkq reg [12:0] r /* synthesis syn_preserve = 1 */; always @(posedge clk) if (CVD == 0 || !cv_d) r <= fkdec(fp_pfk); assign fkc[q] = r; end
    function automatic [15:0] fld(input [3:0] k, input [31:0] x);      // k[3]: a field (k[2:0] is not 0): none has more than 8 bits
        reg [7:0] y; begin case (k[2:0])
            3'd1: y = {3'd0, x[4:0]}; 3'd2: y = {2'd0, x[10:5]}; 3'd3: y = {3'd0, x[15:11]};
            3'd5: y = x[15:8]; 3'd6: y = x[23:16]; 3'd7: y = x[31:24];
            default: y = x[7:0];
        endcase fld = {k[3] ? 8'd0 : x[15:8], y}; end
    endfunction
    wire [(T+1)/2-1:0] fam;             // FALL: the FP unit's rs is an F register: its lowest bits do not count
    for (genvar q = 0; q < (T + 1) / 2; q = q + 1) begin : famq
        if (FALL != 0 && FLO != 0) begin : y reg r /* synthesis syn_preserve = 1 */; always @(posedge clk) r <= s_f(s1_ins); assign fam[q] = r; end else begin : n assign fam[q] = 1'b0; end
    end
    wire [3:0] fuk [(T+1)/2-1:0];       // (for every two lanes: timing)
    for (genvar q = 0; q < (T + 1) / 2; q = q + 1) begin : fuq
        reg [3:0] r /* synthesis syn_preserve = 1 */; always @(posedge clk) r <= (s1_ins[31:28] == OP_FCVT && s1_ins[11:10] == 2'd0) ? {|s1_ins[34:32], s1_ins[34:32]} : 4'd0;
        assign fuk[q] = r;
    end
`else
    for (genvar q = 0; q < KG; q = q + 1) begin : fkq assign fkc[q] = '0; end
`endif
    // PXU: EXEC's operands are taken in one register more (FP_IREG: two, the factor's memory lies between them), then the DSPs' three; what comes out is there with the converter's register x, which is 0 then
    wire [31:0] px_q [T-1:0];
    generate if (PXD != 0) begin : pxs      // a unit for G lanes side by side, one after the other: EXEC's operands wait in a, b (hs), the results in y's shift registers till the last is there
        localparam G = PXD + 1, GB = (G == 4) ? 2 : 1; reg [3+FP_IREG:1] v; wire p_in = !rst_q && s2_fpv && is_px(s2_ins);
        always @(posedge clk) v <= {v[2+FP_IREG:1], p_in};
        for (genvar q = 0; q < KG; q = q + 1) begin : c reg z /* synthesis syn_preserve = 1 */; always @(posedge clk) z <= !rst_q && v[3+FP_IREG]; assign px_z[q] = z; end
        for (genvar u = 0; u < T / G; u = u + 1) begin : un
            reg [PXD:0] hs /* synthesis syn_preserve = 1 */; reg [GB-1:0] n /* synthesis syn_preserve = 1 */; reg [3+FP_IREG:1] r /* synthesis syn_preserve = 1 */; reg [3:0] m1, m2, m3, m4; reg [2:0] b1; reg [WB-1:0] w1; reg [1:0] o;
            wire hd = hs[0]; wire [2:0] me = FP_IREG ? m4[2:0] : m3[2:0]; wire ve = r[3+FP_IREG];      // hs: lanes that wait; r: one is in this stage
            always @(posedge clk) begin
                hs <= p_in ? (PXD+1)'((1 << PXD) - 1) : hs >> 1; n <= hd ? n + 1'b1 : '0; r <= {r[2+FP_IREG:1], p_in || (!rst_q && hd)};
                if (!hd) begin m1 <= s2_ins[38:35]; b1 <= s2_ins[34:32]; w1 <= s2_w; end
                m2 <= m1; m3 <= m2; m4 <= m3; o <= {ve && (me == 3'd3 || me == 3'd5 || me == 3'd6), ve && (me == 3'd2 || me == 3'd4)};
            end
            wire [31:0] a [G-1:0], b [G-1:0]; wire [G-1:0] e; wire [31:0] y;
            for (genvar j = 0; j < G; j = j + 1) begin : l
                localparam L = u * G + j; reg [31:0] ar, br; reg er; always @(posedge clk) if (!hd) begin ar <= {s2_rs_hi[L], s2_rs[L]}; br <= {s2_rt_hi[L], s2_rt[L]}; er <= s2_ten[L]; end
                assign a[j] = ar, b[j] = br, e[j] = er;
                if (j == G - 1) begin : d0 assign px_q[L] = y; end
                else begin : dn reg [31:0] s [G-2-j:0]; always @(posedge clk) begin s[G-2-j] <= y; for (int k = 0; k < G - 2 - j; k = k + 1) s[k] <= s[k+1]; end assign px_q[L] = s[0]; end
            end
            px8 #(.WB(WB + GB), .R(FP_IREG), .LW(FP_IREG)) x (.clk(clk), .m(m1), .mr(m2), .by(b1), .w({n, w1}), .we(r[1] && m1[2:0] == 3'd1 && e[n]), .a_(a[n]), .b_(b[n]), .o(o), .y(y));
        end
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && px_z[0] && !(fp_done_r && fp_x)) $display("SB_ERROR t=%0t PXU: not with the FP unit's result", $time);
        always @(posedge clk) if (p_in && un[0].hs[0]) $display("SB_ERROR t=%0t PXU: its lanes still wait", $time);
`endif
    end else if (PXU) begin : pxu
        reg [3+FP_IREG:1] v; reg [3:0] m1, m2, m3, m4; wire [2:0] me = FP_IREG ? m4[2:0] : m3[2:0]; wire ve = v[3+FP_IREG]; reg [2:0] b1; reg [WB-1:0] w1;
        always @(posedge clk) begin
            v <= {v[2+FP_IREG:1], !rst_q && s2_fpv && is_px(s2_ins)}; m4 <= m3; m1 <= s2_ins[38:35]; b1 <= s2_ins[34:32]; w1 <= s2_w; m2 <= m1; m3 <= m2;
        end
        for (genvar q = 0; q < (T+3)/4; q = q + 1) begin : mc      // the kind for every four lanes (one for all had 600 loads)
            reg [3:0] r1 /* synthesis syn_preserve = 1 */; reg [3:0] r2 /* synthesis syn_preserve = 1 */; always @(posedge clk) begin r1 <= s2_ins[38:35]; r2 <= r1; end
        end
        for (genvar q = 0; q < KG; q = q + 1) begin : c
            reg z /* synthesis syn_preserve = 1 */; reg [1:0] o /* synthesis syn_preserve = 1 */;      // o: the result is bytes; 565
            always @(posedge clk) begin z <= !rst_q && ve; o <= {ve && (me == 3'd3 || me == 3'd5 || me == 3'd6), ve && (me == 3'd2 || me == 3'd4)}; end
            assign px_z[q] = z;
        end
        for (gl = 0; gl < T; gl = gl + 1) begin : l
            reg e; always @(posedge clk) e <= s2_ten[gl];      // (SETF: a lane that takes no part keeps its factor)
            reg [31:0] a, b; always @(posedge clk) begin a <= {s2_rs_hi[gl], s2_rs[gl]}; b <= {s2_rt_hi[gl], s2_rt[gl]}; end
            px8 #(.WB(WB), .R(FP_IREG)) u (.clk(clk), .m(mc[gl / 4].r1), .mr(mc[gl / 4].r2), .by(b1), .w(w1), .we(v[1] && m1[2:0] == 3'd1 && e), .a_(a), .b_(b), .o(c[gl / 4].o), .y(px_q[gl]));
        end
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && px_z[0] && !(fp_done_r && fp_x)) $display("SB_ERROR t=%0t PXU: not with the FP unit's result", $time);
`endif
    end else begin : npx
        assign px_z = '0; for (gl = 0; gl < T; gl = gl + 1) begin : l assign px_q[gl] = 32'd0; end
    end endgenerate
    // (one converter a lane of the FP unit: the last pass's results come with done, the others' as many cycles earlier)
    generate if (CVD != 0) begin : xcs      // a converter for two lanes side by side
`ifdef TG_BIG
        reg [KG-1:0] s /* synthesis syn_preserve = 1 */; always @(posedge clk) s <= {KG{!rst_q && cv_d}};
        for (gl = 0; gl < T; gl = gl + 2) begin : c
            reg [31:0] h; always @(posedge clk) h <= fp_lo[gl+1]; wire [31:0] f = s[gl / 4] ? h : fp_lo[gl]; wire [15:0] xv; reg [15:0] x0, x1;
            if (DSP1) begin : fd f2i16d #(.FLD(1)) u_f2i (.f(f), .c(fkc[gl / 4]), .y(xv)); end else begin : fl assign xv = f2i16(f); end
            always @(posedge clk) begin x1 <= xv; x0 <= x1; end
            assign xi_d[gl] = xpx[gl / 4] ? px_q[gl][15:0] : x0, xi_d[gl+1] = xpx[gl / 4] ? px_q[gl+1][15:0] : x1;
        end
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && s[0] && cv_d) $display("SB_ERROR t=%0t xcs: two results one behind the other", $time);
`endif
`endif
    end else for (gl = 0; gl < FP_LANES; gl = gl + 1) begin : xic
        localparam P = T / FP_LANES;
`ifdef TG_BIG
        reg [15:0] x [P-1:0]; wire [15:0] xv;
        if (DSP1) begin : fd f2i16d #(.FLD(1)) u_f2i (.f(fp_lo[gl]), .c(fkc[gl / 4]), .y(xv)); end else begin : fl assign xv = f2i16(fp_lo[gl]); end
        always @(posedge clk) begin
            x[P-1] <= xv; if (px_z[gl / 4]) x[P-1] <= '0;
`else
        reg [15:0] x [P-1:0];
        always @(posedge clk) begin
            x[P-1] <= f2i16(fp_lo[gl]);
`endif
            for (int i = 0; i < P - 1; i = i + 1) x[i] <= x[i+1];
        end
        for (genvar p = 0; p < P; p = p + 1) begin : o if (XD != 0) begin : s assign xi_d[p * FP_LANES + gl] = xpx[gl / 4] ? px_q[gl][15:0] : x[p]; end else begin : n assign xi_d[p * FP_LANES + gl] = x[p] | px_q[gl][15:0]; end end
    end endgenerate
    wire [2:0] fp_done_nzp;
    generate
        if (HAS_FP) begin : fpu
`ifdef TG_BIG
            // (the instruction for the FP unit in EXEC: DUAL's own, or the pipeline's)
            wire [IW-1:0] e_ins = DUAL != 0 ? s2f_ins : s2_ins, r_ins = DUAL != 0 ? s1f_ins : s1_ins; wire [3:0] e_op = e_ins[31:28]; wire e_fpv = DUAL != 0 ? s2f_valid : s2_fpv;
            wire [WB-1:0] e_w = DUAL != 0 ? s2f_w : s2_w, r_w = DUAL != 0 ? s1f_w : s1_w;
            wire [15:0] e_rs [T-1:0], e_rt [T-1:0], e_rs_hi [T-1:0], e_rt_hi [T-1:0];
            for (gl = 0; gl < T; gl = gl + 1) begin : eop
                assign {e_rs_hi[gl], e_rs[gl]} = DUAL != 0 ? s2f_rs[gl] : {s2_rs_hi[gl], s2_rs[gl]};
                assign {e_rt_hi[gl], e_rt[gl]} = DUAL != 0 ? s2f_rt[gl] : {s2_rt_hi[gl], s2_rt[gl]};
            end
            wire s2_f32 = FP32 && (e_ins[12] || !FP16);
            wire src32 = s2_f32 && !(e_op == OP_FCVT && e_ins[11:10] == 2'd0);
`else
            wire s2_f32 = FP32 && (s2_ins[12] || !FP16);
            wire src32 = s2_f32 && !(s2_op == OP_FCVT && s2_ins[11:10] == 2'd0);
`endif
            wire [31:0] a [T-1:0];
            wire [31:0] b [T-1:0];
            for (gl = 0; gl < T; gl = gl + 1) begin : opnd
                // FPRF: an F register's low FLO bits are 0 already; FCVT int -> float looks at bits 15:0 only
`ifdef TG_BIG
                assign a[gl] = FR ? {e_rs_hi[gl][15:1], (DUAL == 0 && go[gl / 4][8]) ? e_ins[9] : e_rs_hi[gl][0], DUAL == 0 ? fld(fuk[gl / 2], {e_rs_hi[gl], e_rs[gl]}) & (fam[gl / 2] ? FMSK : 16'hFFFF) : e_rs[gl]} :     // (I32: FCVT kind 0, ins[9]: unsigned)
                               src32 ? {e_rs_hi[gl], e_rs[gl] & FMSK} : {16'd0, e_rs[gl]};
                assign b[gl] = FLO != 0 ? {e_rt_hi[gl], e_rt[gl] & FMSK} : src32 ? {e_rt_hi[gl], e_rt[gl]} : {16'd0, e_rt[gl]};
`else
                assign a[gl] = FR ? {s2_rs_hi[gl][15:1], (I32 != 0 && s2_op == OP_FCVT && s2_ins[11:10] == 2'd0) ? s2_ins[9] : s2_rs_hi[gl][0], s2_rs[gl]} :     // (I32: FCVT kind 0, ins[9]: unsigned)
                               src32 ? {s2_rs_hi[gl], s2_rs[gl] & FMSK} : {16'd0, s2_rs[gl]};
                assign b[gl] = FLO != 0 ? {s2_rt_hi[gl], s2_rt[gl] & FMSK} : src32 ? {s2_rt_hi[gl], s2_rt[gl]} : {16'd0, s2_rt[gl]};
`endif
            end
            // FRCP table index of each thread's rs, from READ (fp_exec reads its table a cycle early)
            wire [6:0] ridx [T-1:0];
            for (gl = 0; gl < T; gl = gl + 1) begin : rix
                assign ridx[gl] = (FP32 && (s1_ins[12] || !FP16)) ? rf_rs_hi[(FR ? 0 : s1_w * T) + gl][6:0] : rf_rs[(FR ? 0 : s1_w * T) + gl][9:3];
            end
            wire unused_busy;
            wire [31:0] cq_m [TG-1:0], c2q_m [TG-1:0];
            for (gl = 0; gl < TG; gl = gl + 1) begin : cm assign cq_m[gl] = c_q[gl] & {16'hFFFF, FMSK}; assign c2q_m[gl] = c2_q[gl] & {16'hFFFF, FMSK}; end
`ifdef TG_BIG
            fp_exec #(.T(T), .NFP(FP_LANES), .WB(WB), .HAS32(FP32), .RW(RB), .RCP(RCP), .RCP1(RCS), .RCN(RCN), .SFU(SFU), .FAST(DSP1), .DSP1(DSP1), .IREG(FP_IREG), .FPIPE(FP_FPIPE), .FMA(FMA), .HASCMP(HASCMP), .XF2I(XF2I), .XIN(DUAL != 0), .U16(I32), .ONLY32(!FP16), .GOP(UW), .FM3(FM3)) fp_exec_instance (
                .clk(clk), .reset(rst_q), .f3_p({is_f3(e_ins) && e_ins[IW-25], is_f3(e_ins) && e_ins[IW-26], is_f3(e_ins)}), .r3(f3_d),
                .gop_p(go), .gz_p(gz), .start_p(e_fpv), .w_p(e_w), .op_p(e_op), .fmt_p(s2_f32),
                .sub_p(e_ins[11:10]), .rd_p(fd(e_ins)), .rs_p(a), .rt_p(b), .busy(unused_busy),
                .mul_p(e_op == OP_FMUL), .fma_p((e_op == OP_FMUL) && e_ins[11]), .cst_p(cq_m), .fmac_p(e_ins[6]), .fmai_p(is_fmai(e_ins)), .fk_p(e_ins[34:32]), .bg_p(e_ins[35]), .pre_bg(pre_bg), .pre_n(pre_n), .pre_w(pre_w), .pre_fk(fp_pfk), .cst2_p(c2q_m), .ridx_e(ridx),
`else
            fp_exec #(.T(T), .NFP(FP_LANES), .WB(WB), .HAS32(FP32), .RW(RB), .RCP(RCP), .RCP1(RCS), .IREG(FP_IREG), .FPIPE(FP_FPIPE), .FMA(FMA), .HASCMP(HASCMP), .XF2I(XF2I), .U16(I32), .ONLY32(!FP16), .FAST(RF2X == 2), .CM2X(CM2X), .RCPX(RCPX)) fp_exec_instance (
                .clk(clk), .clk2(clk2), .mid(c_mid), .rcp_a(rcp_a), .rcp_q(rcp_q), .reset(rst_q),
                .start_p(s2_fpv), .w_p(s2_w), .op_p(s2_op), .fmt_p(s2_f32),
                .sub_p(s2_ins[11:10]), .rd_p(fd(s2_ins)), .rs_p(a), .rt_p(b), .busy(unused_busy),
                .mul_p(s2_op == OP_FMUL), .fma_p((s2_op == OP_FMUL) && s2_ins[11]), .cst_p(cq_m), .fmac_p(s2_ins[6]), .fmai_p(is_fmai(s2_ins)), .cst2_p(c2q_m), .ridx_e(ridx),
`endif
                .done(fp_done_r), .done_w(fp_done_w), .done_op(fp_done_op), .done_rd(fp_done_rd),
                .done_wide(fp_done_wide), .res(fp_res), .lane_out(fp_lo), .done_nzp(fp_done_nzp));
        end else begin : nofpu
            assign fp_done_r = 1'b0; assign pre_bg = 1'b0; assign pre_n = 1'b0; assign pre_w = '0;
`ifndef TG_BIG
            assign rcp_a = 7'd0;
`endif
            assign fp_done_wide = 1'b0;
            assign fp_done_w = '0;
            assign fp_done_op = 4'd0;
            assign fp_done_rd = 5'd0;
            assign fp_done_nzp = 3'd0;
            for (gl = 0; gl < T; gl = gl + 1) begin : z
                assign fp_res[gl] = 32'd0;
            end
            for (gl = 0; gl < FP_LANES; gl = gl + 1) begin : zl assign fp_lo[gl] = 32'd0; end
        end
    endgenerate

    // ------------------------------------------------------------------
    // Texture unit and EMIT (RASTER = 1)
    // ------------------------------------------------------------------
    // TEX: the texture memory has two read ports. In EXEC lanes 0, 1 are addressed straight
    // from the operands; lanes 2, 3 in the next cycle (t2). Lanes 0, 1 come back in t2 and are
    // kept (t3_res); lanes 2, 3 come back a cycle later, when all four are written back
    // (tex_done, straight from the memory output). A new TEX can enter every 2 cycles.
    localparam TH = TEX_AB / 2;
    reg t2_valid;
    reg [WB-1:0] t2_w;
    reg [RB-1:0] t2_rd;
    reg [TEX_AB-1:0] t2_addr [1:0];
    reg [D-1:0] t3_res [1:0];
    reg tex_done_b;                        // write-back this cycle (texture BSRAM)
    reg [WB-1:0] tex_w_b;
    reg [RB-1:0] tex_rd_b;
    wire tex_done = TEXC ? tr_valid : tex_done_b;
    wire [WB-1:0] tex_w = TEXC ? tr_w : tex_w_b;
    wire [RB-1:0] tex_rd = TEXC ? tr_rd : tex_rd_b;
    wire [D-1:0] tex_res [T-1:0];
    assign tex_res[0] = TEXC ? tr_d[0] : t3_res[0];
    assign tex_res[1] = TEXC ? tr_d[1] : t3_res[1];
    assign tex_res[2] = TEXC ? tr_d[2] : tex_rdata_a;
    assign tex_res[3] = TEXC ? tr_d[3] : tex_rdata_b;
    for (genvar l = 4; l < T; l = l + 1) begin : txh assign tex_res[l] = tr_d[l]; end
    wire tex_now = s2_valid && s2_is_tex;
    assign tq_valid = TEXC && tex_now;
    assign tq_w = s2_w;
`ifdef TG_BIG
    assign tq_rd = fd(s2_ins); assign tq_l = s2_ins[12];
    reg [TG-1:0] txf /* synthesis syn_preserve = 1 */; assign tq_lf = txf;      // (with tq_valid in it, one for every four lanes: their FP32 places are 512 registers; timing)
    always @(posedge clk) txf <= {TG{TEXC && !rst_q && s1_valid && !(SWAP && s1_l1) && is_tex(s1_ins) && s1_ins[12] && s1_ins[6]}};
`ifdef SB_SIM
    always @(posedge clk) if (!rst_q && txf != {TG{tq_valid && s2_ins[12] && s2_ins[6]}}) $display("SB_ERROR t=%0t txf", $time);
`endif
    genvar gq;
    for (gq = 0; gq < T; gq = gq + 1) begin : tqa
        assign tq_a[gq] = {s2_rt[gq][15:8], s2_rs[gq][15:8]}; assign tq_f[gq] = {s2_rt[gq][7:4], s2_rs[gq][7:4]}; assign tq_x[gq] = {s2_rt_hi[gq], s2_rs_hi[gq]};
`else
    assign tq_rd = fd(s2_ins);
    genvar gq;
    for (gq = 0; gq < T; gq = gq + 1) begin : tqa
        assign tq_a[gq] = {s2_rt[gq][15:8], s2_rs[gq][15:8]};
`endif
    end
    assign emit_pre = s2_valid && s2_is_emit;
    assign emit_pre_w = s2_w;
    always @(posedge clk) begin
        if (rst_q || !RASTER) begin
            t2_valid <= 1'b0; tex_done_b <= 1'b0;
            tex_pending <= 1'b0; emit_valid <= 1'b0;
`ifdef TG_BIG
            tex_credit <= 4'(TEXQ); tex_none <= 1'b0; tnq <= '0;
        end else begin
            t2_valid <= tex_now && !TEXC;
            tex_credit <= tex_credit_n; tex_none <= tex_credit_n == 4'd0; tnq <= {WARPS{tex_credit_n == 4'd0}};
`else
            tex_credit <= 4'(TEXQ);
        end else begin
            t2_valid <= tex_now && !TEXC;
            tex_credit <= tex_credit - ((TEXC && iss_tex) ? 4'd1 : 4'd0)
                                     + ((TEXC && tq_pop) ? 4'd1 : 4'd0);
`endif
            t2_w <= s2_w;
            t2_rd <= fd(s2_ins);
            t2_addr[0] <= {s2_rt[2][8+TH-1:8], s2_rs[2][8+TH-1:8]};
            t2_addr[1] <= {s2_rt[3][8+TH-1:8], s2_rs[3][8+TH-1:8]};
            t3_res[0] <= tex_rdata_a; t3_res[1] <= tex_rdata_b;      // lanes 0, 1
            tex_done_b <= t2_valid; tex_w_b <= t2_w; tex_rd_b <= t2_rd;

            // a TEX does not issue in the cycle after another one
            tex_pending <= iss_tex;

            // EMIT: one quad to the ROP, the cycle after EXEC
            emit_valid <= s2_valid && s2_is_emit;
            emit_w <= s2_w;
            for (int l = 0; l < T; l = l + 1) begin
                emit_color[l] <= s2_rs[l];
`ifdef TG_BIG
                emit_a[l] <= {s2_rs_hi[l][15:11], s2_rs_hi[l][0]};
`endif
                emit_z[l] <= s2_rt[l] ^ {s2_ins[4], {(D-1){1'b0}}};      // EMITRZ: int16 -> 0 .. 65535
            end
        end
    end
    always @(*) begin
        tex_raddr_a = tex_now ? {s2_rt[0][8+TH-1:8], s2_rs[0][8+TH-1:8]} : t2_addr[0];
        tex_raddr_b = tex_now ? {s2_rt[1][8+TH-1:8], s2_rs[1][8+TH-1:8]} : t2_addr[1];
    end

    // ------------------------------------------------------------------
    // Shared instruction cache (ICACHE = 1)
    // ------------------------------------------------------------------
    localparam IB = $clog2(ICACHE_LINES);
    localparam IBP = ICK ? IB - 1 : IB;       // address bits in the index (ICK: ic_ctx is the top one)
    localparam TB = PB - IBP;
    reg icc; always @(posedge clk) icc <= ic_ctx;      // (it changes only in reset or while the warps are held, cycles before anybody fetches; the host's register lies far away: timing)
    function automatic [IB-1:0] icx(input [PB-1:0] p); icx = ICK ? IB'({icc, p[IBP-1:0]}) : p[IB-1:0]; endfunction
    localparam TBL = (TB > 0) ? TB : 1, TBW = TBL + (ICK ? 4 : 0); function automatic [TBW-1:0] ict(input [PB-1:0] p); ict = TBW'({ic_id, TBL'(p >> IBP)}); endfunction
    //      // tag bits stored (256 lines: a constant 0, always equal)

    localparam PF = IPF && ICACHE && SB;
    generate for (gw = 0; gw < WARPS; gw = gw + 1) begin : ends assign end_fp[gw] = HAS_FP && fp_done && fp_done_w == gw; assign end_xi[gw] = HAS_FP && xi_v && xi_w == gw; end endgenerate
    wire [WARPS-1:0] ic_want;
    wire [PB-1:0] ic_tgt [WARPS-1:0];
    reg  [WARPS-1:0] ic_pfd;           // IPF: deliver into nbuf
    reg  ic_req;
    reg  [WB-1:0] ic_w;
    reg  [WB-1:0] ic_last;
    reg  [WARPS-1:0] ic_release;
    reg  [WARPS-1:0] ic_deliver;

    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : icw
            // IPF: also while ibuf holds a non-branch at pc and nothing is after it yet
            assign ib_pc[gw] = PF ? !ib_old[gw] : (ibuf_pc[gw] == pc[gw]);
            wire pf_ok = PF && ib_pc[gw] && !nbuf_valid[gw] && !sb_br[gw] &&
                         !ib_br[gw] && !ib_last[gw];
            assign sb_mem[gw] = (sb_mc[gw] != '0); assign sb_ld[gw] = (sb_lc[gw] != '0);
            // (raster mode: a warp out of rst_q and not started yet fetches its first two instructions already)
            assign ic_want[gw] = (running[gw] || (RASTER && r_mode_q && !warp_reset[gw] && !done[gw])) && !retiring[gw] && (!ibuf_valid[gw] || pf_ok) && !fetching[gw];
            assign ic_tgt[gw] = ibuf_valid[gw] ? pc[gw] + PB'(1) : fetch_target[gw];
        end
    endgenerate

`ifdef TG_BIG
    // DUAL: a second lookup a cycle, for another warp, through the block RAMs' other port (a refill's word then takes the first port)
    localparam IC2 = DUAL != 0;
    reg dv_1, dv_2, dv_e0, dv_e1, dv_t, dv_et;
    reg ic_req2; reg [WB-1:0] ic_w2; reg lk2_valid; wire lk2_bad; reg bad_v; reg [IB-1:0] bad_a; reg [WB-1:0] lk2_w; reg [PB-1:0] lk2_pc;
`endif
    reg lk_valid;
    reg [WB-1:0] lk_w;
    reg [PB-1:0] lk_pc;
    reg miss_busy;
    reg [IB:0] ic_sw;                  // sweep line counter, done at ICACHE_LINES
    wire ic_sweeping = ICACHE && !ic_sw[IB];

`ifdef TG_BIG
    wire ic_p1off = IC2 && miss_busy && program_mem_read_ready[0];      // (fill_wr)
`endif
    // one lookup per cycle, round-robin between warps that need a word
    reg [WARPS-1:0] ic_hi, ic_oh;
    function automatic [WARPS-1:0] low1f(input [WARPS-1:0] x); for (int i = 0; i < WARPS; i = i + 1) low1f[i] = x[i] && !(|(x & ((WARPS'(1) << i) - 1'b1))); endfunction
    always @(*) begin
        ic_req = 1'b0;
        ic_w = ic_last;
        // (the first one behind the last one's place, else the first: ic_oh, one bit a warp; timing)
        for (int k = 0; k < WARPS; k = k + 1) ic_hi[k] = ic_want[k] && WB'(k) > ic_last;
        ic_oh = low1f((|ic_hi) ? ic_hi : ic_want);
        if (ICACHE && !ic_sweeping && (|ic_want)) begin ic_req = 1'b1; ic_w = '0; for (int k = 0; k < WARPS; k = k + 1) if (ic_oh[k]) ic_w = ic_w | WB'(k); end
`ifdef TG_BIG
        ic_req2 = 1'b0; ic_w2 = ic_last;
        if (IC2) for (int s = 0; s < WARPS; s = s + 1)
            if (ic_last == s[WB-1:0])
                for (int k = WARPS; k >= 1; k = k - 1)          // (from the other end, beside the first pick instead of after it: timing)
                    if (ic_want[(s + k) % WARPS] && !ic_req2 && !ic_sweeping) begin
                        ic_req2 = 1'b1;
                        ic_w2 = WB'((s + k) % WARPS);
                    end
        if (ic_p1off) ic_req = 1'b0; else if (ic_w2 == ic_w) ic_req2 = 1'b0;
`endif
    end
    // (the word after the one now looked up, for the same warp, when no warp asks: so a warp that issues every cycle is
    // fed every cycle. If that lookup misses or there is no room the word is dropped: a delivery compares addresses)
`ifdef TG_BIG
    wire ic_spec = PF && !ic_p1off && lk_valid && !(|ic_want) && !ic_sweeping && running[lk_w] && !retiring[lk_w] && !nbuf_valid[lk_w] && !miss_busy;
`else
    wire ic_spec = PF && lk_valid && !(|ic_want) && !ic_sweeping && running[lk_w] && !retiring[lk_w] && !nbuf_valid[lk_w] && !miss_busy;
`endif
    reg [PB-1:0] ic_tm; always @(*) begin ic_tm = '0; for (int k = 0; k < WARPS; k = k + 1) ic_tm = ic_tm | (ic_tgt[k] & {PB{ic_oh[k]}}); end
    wire [PB-1:0] ic_pc = (|ic_want) ? ic_tm : lk_pc + PB'(1);
    wire ic_go = ic_req || ic_spec;
    wire [WB-1:0] ic_gw = (|ic_want) ? ic_w : lk_w;

    // storage: {valid, tag, instruction} per line (one BSRAM), read one cycle after the request.
    // After rst_q a sweep clears every line (ICACHE_LINES cycles, no lookups meanwhile).
    (* no_rw_check *) reg [TBW+IW:0] ic_mem [0:ICACHE_LINES-1];
    reg lk_bad;                        // the line was being written while it was read: no hit
    reg [TBW+IW:0] ic_rdata;

    // lookup stage
    wire [IW-1:0] ic_word = ic_rdata[IW-1:0];
    wire [PB-1:0] ic_word_pc = lk_pc;
`ifndef TG_BIG
    assign ic_dec = pdec(ic_word);
    assign ir_we = (|ic_deliver) || (|ic_pfd); assign ir_w = lk_w; assign ir_hp = ib_hp[lk_w] ^ (|ic_pfd); assign ir_d = ic_word;
`endif
    wire lk_hit = lk_valid && !lk_bad && ic_rdata[TBW+IW] && (ic_rdata[TBW+IW-1:IW] == ict(lk_pc));

    // refill (one miss at a time)
    reg [WB-1:0] miss_w;
    reg [PB-1:0] miss_pc;
    reg miss_valid;
    reg [2:0] fill_k;                  // ICFILL: the word of the 8-word refill now arriving
    // (a line written while it was looked up is looked up again, not fetched again: with a fast program
    // memory the warps could go on fetching one word for ever while others waited for theirs)
`ifdef TG_BIG
    wire miss_go1 = lk_valid && !lk_hit && !lk_bad && !miss_busy && !program_mem_read_ready[0];
    reg [TBW+IW:0] ic_rdata2;
    wire [DW-1:0] ic_dc1 = UW ? pdec(ic_word) : '0, ic_dc2 = (UW && IC2) ? pdec(ic_rdata2[IW-1:0]) : '0;
    wire lk2_hit = lk2_valid && !lk2_bad && ic_rdata2[TBW+IW] && (ic_rdata2[TBW+IW-1:IW] == ict(lk2_pc));
    wire miss_go2 = lk2_valid && !lk2_hit && !lk2_bad && !miss_busy && !program_mem_read_ready[0] && !miss_go1;
    wire miss_go = miss_go1 || miss_go2;
`else
    wire miss_go = lk_valid && !lk_hit && !lk_bad && !miss_busy && !program_mem_read_ready[0];
`endif
    wire fill_wr = miss_busy && program_mem_read_ready[0];
    wire fill_done = fill_wr && (!ICFILL || fill_k == miss_pc[2:0]);   // the missed word
    wire fill_end = fill_wr && (!ICFILL || fill_k == 3'd7);
    wire [PB-1:0] fill_pc = ICFILL ? {miss_pc[PB-1:3], fill_k} : miss_pc;
    // (the half of the cache the refill is for, from when it was asked for: the rest of a finished program's line may still come in the one cycle in which the next launch's program has taken over
    // and miss_busy is not reset yet. With icc it went into the new program's half: an instruction of it was another one's until the next sweep)
    reg icm; always @(posedge clk) if (!miss_busy) icm <= icc; wire [IB-1:0] fill_ix = ICK ? IB'({icm, fill_pc[IBP-1:0]}) : fill_pc[IB-1:0];

    always @(posedge clk) begin
`ifdef TG_BIG
        bad_v <= fill_wr; bad_a <= fill_ix;
    end
    // (IC2: compared a cycle later, beside the tag: timing)
    generate if (IC2 || RF2X != 0) begin : bad2 always @(*) lk_bad = bad_v && bad_a == icx(lk_pc); end
    else begin : bad1 always @(posedge clk) lk_bad <= fill_wr && (fill_ix == icx(ic_pc)); end endgenerate
    assign lk2_bad = bad_v && bad_a == icx(lk2_pc);
    generate if (IC2) begin : icm2             // true dual port: port 1 reads or writes, port 2 reads
        wire [IB-1:0] a1 = ic_sweeping ? ic_sw[IB-1:0] : fill_wr ? fill_ix : icx(ic_pc), a2 = icx(ic_tgt[ic_w2]); wire w1 = ic_sweeping || fill_wr;
        wire [TBW+IW:0] d1 = ic_sweeping ? '0 : {1'b1, ict(miss_pc), program_mem_read_data[0]};
        always @(posedge clk) if (w1) ic_mem[a1] <= d1; else ic_rdata <= ic_mem[a1];
        always @(posedge clk) ic_rdata2 <= ic_mem[a2];
    end else begin : icm1
        always @(posedge clk) begin
            if (ic_go) ic_rdata <= ic_mem[icx(ic_pc)];
`else
        if (ic_go) ic_rdata <= ic_mem[icx(ic_pc)];
        lk_bad <= fill_wr && (fill_ix == icx(ic_pc));
`endif
            if (ic_sweeping) ic_mem[ic_sw[IB-1:0]] <= '0;
            else if (fill_wr) ic_mem[fill_ix] <= {1'b1, ict(miss_pc), program_mem_read_data[0]};
        end
`ifdef TG_BIG
        always @(*) ic_rdata2 = '0;
    end endgenerate
`endif

`ifdef TG_BIG
    // the word that comes (1, 2: from which lookup) against each warp's pc (0) and the next (1), against a branch's target (t): each address first, then whether it is there (timing;
    // eq_l: from == the synthesis makes a carry chain for each)
    wire [WARPS-1:0] q1_0, q1_1, q2_0, q2_1; wire q1_t, q2_t;
    for (genvar w = 0; w < WARPS; w = w + 1) begin : dvq
        wire [PB-1:0] n = pc[w] + PB'(1);
        eq_l #(.N(PB)) a0 (.a(lk_pc), .b(pc[w]), .y(q1_0[w])), a1 (.a(lk_pc), .b(n), .y(q1_1[w])), b0 (.a(lk2_pc), .b(pc[w]), .y(q2_0[w])), b1 (.a(lk2_pc), .b(n), .y(q2_1[w]));
    end
    eq_l #(.N(PB)) dvta (.a(lk_pc), .b(s3_next_pc), .y(q1_t)), dvtb (.a(lk2_pc), .b(s3_next_pc), .y(q2_t));
`endif
    // p == next_target[w], with the late issue decision only choosing between compares (timing)
    function automatic tgt_eq(input [WB-1:0] w, input [PB-1:0] p);
        if (SB) begin
            if (s3_valid && s3_w == w && s3_br && s3_tk) tgt_eq = (p == s3_next_pc);
            else if (iss_oh[w] || sb_br[w]) tgt_eq = (p == pc[w] + PB'(1));
            else tgt_eq = (p == pc[w]);
        end else tgt_eq = (p == next_target[w]);
    endfunction
    // IPF: p is the word after ibuf, which stays (no issue this cycle)
    function automatic pf_eq(input [WB-1:0] w, input [PB-1:0] p);
        pf_eq = PF && ibuf_valid[w] && !iss_oh[w] && !sb_br[w] && !nbuf_valid[w] &&
                ib_pc[w] && p == pc[w] + PB'(1) && !ib_br[w] && !ib_last[w];
    endfunction

    always @(*) begin
        ic_release = {WARPS{1'b0}};
        ic_deliver = {WARPS{1'b0}};
        ic_pfd = {WARPS{1'b0}};
        if (lk_valid) begin
            // a hit ends the lookup; a miss either starts the refill or retries later
            if (lk_hit) begin
                ic_release[lk_w] = 1'b1;
                ic_deliver[lk_w] = tgt_eq(lk_w, lk_pc);
                ic_pfd[lk_w] = pf_eq(lk_w, lk_pc);
            end else if (lk_bad || miss_busy || program_mem_read_ready[0]) begin
                ic_release[lk_w] = 1'b1;
            end
        end
`ifdef TG_BIG
        if (lk2_valid) begin
            if (lk2_hit) begin
                ic_release[lk2_w] = 1'b1;
                ic_deliver[lk2_w] = tgt_eq(lk2_w, lk2_pc);
                ic_pfd[lk2_w] = pf_eq(lk2_w, lk2_pc);
            end else if (!miss_go2) ic_release[lk2_w] = 1'b1;
        end
        // the same for each warp apart, the late issue decision last (timing)
        if (DUAL != 0 || (SB && PF)) for (int w = 0; w < WARPS; w = w + 1) begin
            dv_1 = lk_hit && lk_w == WB'(w); dv_2 = lk2_hit && lk2_w == WB'(w);
            dv_e1 = dv_2 ? q2_1[w] : dv_1 && q1_1[w]; dv_e0 = dv_2 ? q2_0[w] : dv_1 && q1_0[w];
            dv_t = s3_valid && s3_w == WB'(w) && s3_br && s3_tk; dv_et = dv_2 ? q2_t : dv_1 && q1_t;
            ic_deliver[w] = dv_t ? dv_et : (iss_oh[w] || sb_br[w]) ? dv_e1 : dv_e0;
            ic_pfd[w] = !iss_oh[w] && dv_e1 && PF && ibuf_valid[w] && !sb_br[w] && !nbuf_valid[w] && ib_pc[w] && !ib_br[w] && !ib_last[w];
        end
`endif
        if (fill_done) ic_release[miss_w] = 1'b1;    // the word is in the cache: look it up again
    end

    always @(posedge clk) begin
        if (rst_q || !ICACHE) begin
            ic_last <= WARPS - 1;
            ic_sw <= (ICK && ic_keep) ? (IB+1)'(ICACHE_LINES) : '0;
`ifdef TG_BIG
            lk_valid <= 1'b0; lk2_valid <= 1'b0;
`else
            lk_valid <= 1'b0;
`endif
            miss_busy <= 1'b0;
            miss_valid <= 1'b0;
            miss_w <= 0;
            miss_pc <= '0;
        end else begin
            if (ic_sweeping) ic_sw <= ic_sw + 1'b1;
`ifdef TG_BIG
            lk_valid <= ic_go; lk2_valid <= ic_req2;
            if (ic_req) ic_last <= ic_w;
            if (ic_req2) begin lk2_w <= ic_w2; lk2_pc <= ic_tgt[ic_w2]; end
`else
            lk_valid <= ic_go;
            if (ic_req) ic_last <= ic_w;
`endif
            if (ic_go) begin
                lk_w <= ic_gw;
                lk_pc <= ic_pc;
            end
            if (miss_go) begin
                miss_busy <= 1'b1;
                miss_valid <= 1'b1;
`ifdef TG_BIG
                miss_w <= miss_go1 ? lk_w : lk2_w;
                miss_pc <= miss_go1 ? lk_pc : lk2_pc;
`else
                miss_w <= lk_w;
                miss_pc <= lk_pc;
`endif
            end
            if (miss_go) fill_k <= 3'd0;
            else if (fill_wr) fill_k <= fill_k + 3'd1;
            if (fill_end) begin
                miss_busy <= 1'b0;
                miss_valid <= 1'b0;
            end
        end
    end

    // program ports: per-warp fetchers, or the refill unit on port 0
    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : pports
            if (ICACHE) begin : ic
                assign program_mem_read_valid[gw] = (gw == 0) ? miss_valid : 1'b0;
                assign program_mem_read_address[gw] = (gw == 0) ? (ICFILL ? {miss_pc[PB-1:3], 3'b000} : miss_pc) : '0;
            end else begin : pf
                assign program_mem_read_valid[gw] = pf_valid[gw];
                assign program_mem_read_address[gw] = pf_addr[gw];
            end
        end
    endgenerate

    // ------------------------------------------------------------------
    // Register files in LUT RAM. Write port: WB of this warp, or its load
    // finishing (never both: one instruction in flight per warp).
    // ------------------------------------------------------------------
    wire [WARPS-1:0] wrf_any;
    wire [WARPS-1:0] tex_hold, tex_wr;
    assign end_tx = tex_wr;
    reg [WARPS-1:0] mem_f;             // FPRF: the memory op's data register is in F (LDR.F / STR.F)
    generate if (FR) begin : frf
        // ---- FPRF: two files shared by the warps, one write port each. WB and FP-unit results
        // took their cycle at issue (rsv_i / rsv_f); a TEX answer, a load and the preload wait
        // for a free cycle (in that order).
        localparam AB = WB + RB;
        wire [WB-1:0] mw = shlsu.mu_w;                     // the warp whose memory op is in the LSUs
        wire wb_i = s3_valid && s3_we && !s3_f && (!spr(s3_rd));
        wire wb_f2 = s3_valid && s3_we && s3_f;
        wire fp_wr = HAS_FP && fp_done && (fp_done_op != OP_FCMP);
        wire fp_iw = fp_wr && (fp_done_op == OP_FCVT) && !fp_done_wide && (!spr(fp_done_rd));
        wire fp_fw = fp_wr && !((fp_done_op == OP_FCVT) && !fp_done_wide);
        // the port's reservation for this cycle, a register, holds back the others (instead of wb_i || fp_iw: timing)
        // UW: the preload has its cycle reserved too (pl_g, a register), before TEX and loads: whether they come this cycle was on the way to the launcher (timing)
        reg pl_g; always @(posedge clk) pl_g <= UW && RASTER && !rst_q && preload_nx[0] && !rsv_i[1] && !(FM3 != 0 && iss_ri[0]) && !(preload_nx[1] && rsv_f[1]);
        // (UW: both in one register, and one for the texture cache's answers: timing)
        reg iwr /* synthesis syn_preserve = 1 */, iwt /* synthesis syn_preserve = 1 */;
        wire iwn = !rst_q && (rsv_i[1] || iss_ri[0] || (RASTER && preload_nx[0] && !(preload_nx[1] && rsv_f[1]))); always @(posedge clk) begin iwr <= iwn; iwt <= iwn; end
        wire iw_rsv = UW ? iwr : rsv_i[0] || pl_g;
`ifdef SB_SIM
        always @(posedge clk) if (!rst_q && UW && iwr != (rsv_i[0] || pl_g)) $display("SB_ERROR t=%0t iwr", $time);
        // FM3: its slot is its own, and nothing writes the register it reads in the cycle it is read or later
        reg f3_q; reg [AB:0] f3_a; integer f3_n = 0; final if (FM3 != 0) $display("FM3: %0d", f3_n);
        always @(posedge clk) if (UW && FM3 != 0) begin
            f3_q <= s1_f3; f3_a <= a_wa; if (!rst_q && s1_f3) f3_n = f3_n + 1;
            if (!rst_q && s1_f3 != (s1_valid && !s1_l1 && is_f3(s1_ins))) $display("SB_ERROR t=%0t FM3: said at issue", $time);
            if (!rst_q && s1_f3 && (a_any || !rsv_i[0])) $display("SB_ERROR t=%0t FM3: its slot is not free", $time);
            if (!rst_q && s1_f3 && ((b_any && b_wa == a_wa) || (s2_valid && s2_w == s1_w && s2_hw && s2_hf && fd(s2_ins) == a_wa[RB-1:0]) || (s3_valid && s3_we && s3_f && {s3_w, s3_rd} == a_wa[AB-1:0]))) $display("SB_ERROR t=%0t FM3: r3 is not written yet", $time);
        end
`endif
        wire tx_go = RASTER && tex_done && !iw_rsv;
        wire ld_any = mem_complete[mw] && ml_ld[mw];
        wire f3n = FM3 != 0 && !rst_q && ((iw_rsv && (ld_any || (RASTER && tex_done))) || (RASTER && preload_nx[0] && !pl_g));
        reg [2:0] f3c; always @(posedge clk) begin f3h <= f3n && f3c == 3'd0; f3c <= rst_q ? 3'd0 : {f3c[1:0], f3n && f3c == 3'd0}; end
        wire ld_i = ld_any && !ml_f[mw] && !iw_rsv && !tx_go;
        wire ld_f = ld_any && ml_f[mw] && (UW ? !iw_rsv && !tx_go : !rsv_f[0]);       // (the reservation, a register, instead of wb_f2 || fp_fw: timing)
        wire pl_any = RASTER && (|preload_we);
        wire pl_go = pl_any && preload_ok;
        reg [WB-1:0] pl_w;
        always @(*) begin pl_w = 0; for (int w = 0; w < WARPS; w = w + 1) if (preload_we[w]) pl_w = w[WB-1:0]; end
        assign tr_ready = UW ? !iwt : !iw_rsv;
        assign preload_ok = UW ? pl_g : !iw_rsv && !tx_go && !(UW ? ld_any : ld_i) && !(preload_f_we && (rsv_f[0] || (!UW && ld_f)));
        wire pl_f = pl_go && preload_f_we;
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wt
            assign tex_wr[gw] = tx_go && (tex_w == gw);
            assign tex_hold[gw] = 1'b0;
            assign mem_take[gw] = mem_complete[gw] && (gw == mw) && (!ml_ld[gw] || (ml_f[gw] ? ld_f : ld_i));
            assign wrf_any[gw] = (wb_i && s3_w == gw) || (fp_wr && fp_done_w == gw) || (xi_v && xi_w == gw) || (tx_go && tex_w == gw) || ((ld_i || ld_f) && mw == gw) || (pl_go && pl_w == gw);
        end
`ifndef TG_BIG
        // RF2X = 2: port A, port B
        wire a_wb = wb_i || wb_f2, b_fp = fp_iw || fp_fw, a_ld = ld_i || ld_f;
        wire [AB:0] a_wa = {wb_f2 || ld_f, a_wb ? {s3_w, s3_rd} : xi_v ? {xi_w, xi_rd} : tx_go ? {tex_w, tex_rd} : a_ld ? {mw, ml_rd[mw]} : {pl_w, preload_ra}};
        wire [AB:0] b_wa = {!fp_iw, b_fp ? {fp_done_w, fp_done_rd} : {pl_w, preload_fa}};
        wire a_any = a_wb || xi_v || (tx_go && !spr(tex_rd)) || ld_f || (ld_i && !spr(ml_rd[mw])) || pl_go, b_any = b_fp || pl_f;
        wire a_all = !a_wb && !xi_v && !tx_go && !a_ld;
        wire [T-1:0] a_am = am[a_wa[AB-1:RB]], b_am = am[b_wa[AB-1:RB]];
`endif
`ifdef TINYGPU_STATS
        always @(posedge clk) begin
            if (!rst_q && UW && (((wb_i || wb_f2 || xi_v) && !rsv_i[0]) || ((fp_iw || fp_fw) && !rsv_f[0]) || ((wb_i || wb_f2) && xi_v))) $display("SB_ERROR t=%0t one file: a write without its reservation", $time);
            if (!UW && !rst_q && (wb_i || fp_iw || xi_v) && !rsv_i[0]) $display("SB_ERROR t=%0t integer file: a write without its reservation", $time);
`ifndef TG_BIG
            if (UW && a_any && b_any && a_wa == b_wa && |(a_am & b_am)) $display("SB_ERROR t=%0t one file: both ports write one register", $time);
`endif
            if (!UW && 32'(wb_i) + 32'(fp_iw) + 32'(xi_v) > 1) $display("SB_ERROR t=%0t integer file: WB and FP result in one cycle", $time);
            if (!UW && wb_f2 && fp_fw) $display("SB_ERROR t=%0t F file: WB and FP result in one cycle", $time);
        end
`endif
        // integer file
        wire [WB-1:0] iw_w = wb_i ? s3_w : fp_iw ? fp_done_w : xi_v ? xi_w : tx_go ? tex_w : ld_i ? mw : pl_w;
        wire [RB-1:0] iw_r = wb_i ? s3_rd : fp_iw ? fp_done_rd : xi_v ? xi_rd : tx_go ? tex_rd : ld_i ? ml_rd[mw] : preload_ra;
        wire iw_any = wb_i || fp_iw || xi_v || (tx_go && !spr(tex_rd)) || (ld_i && !spr(ml_rd[mw])) || pl_go;
        // F file
        wire [WB-1:0] fw_w = wb_f2 ? s3_w : fp_fw ? fp_done_w : pl_f ? pl_w : mw;
        wire [RB-1:0] fw_r = wb_f2 ? s3_rd : fp_fw ? fp_done_rd : pl_f ? preload_fa : ml_rd[mw];
        wire fw_any = wb_f2 || fp_fw || ld_f || pl_f;
`ifdef TG_BIG
        // RF2X = 2
        wire a_wb = wb_i || wb_f2, b_fp = fp_iw || fp_fw;
        // the lanes' choices, from registers, a copy for every eight lanes (timing): a result of WB's (also one for R29 .. R31, that a_any drops), and one of the FP unit's by its reservation
        reg [KG-1:0] s3_wq /* synthesis syn_preserve = 1 */, b_fq /* synthesis syn_preserve = 1 */;
        always @(posedge clk) begin
            s3_wq <= {KG{!rst_q && s2_valid && !s2_is_mem && !s2_is_fp && !s2_is_tex && !is_last(s2_ins) && s2_wr}};
            b_fq <= {KG{!rst_q && (rsv_f[1] || iss_rf[0])}};
        end
        wire a_tx = RASTER && tex_done && !pl_g, a_ld = LDA && ld_any && !pl_g;     // (with the port reserved and nothing to write, or taken by the one before, a_any is 0 or theirs: timing)
        wire a_lh = !xi_v && !a_tx && a_ld;                       // the upper half is the load's (the others that write by this port have none, WB its own)
        wire a_fl = !a_wb && a_lh && ml_f[mw];
        wire [TG-1:0] a_txq, a_lhq; for (genvar q = 0; q < TG; q = q + 1) begin : atq assign a_txq[q] = RASTER && (TEXC ? tr_v2[q] : tex_done) && !pl_g; assign a_lhq[q] = !xi_vq[q] && !a_txq[q] && a_ld; end
        reg s1_f3; always @(posedge clk) s1_f3 <= (FM3 != 0) && !rst_q && iss_ri[0];      // FM3: READ has one: port A's address for the next shared edge is its third register's
        wire [AB:0] a_wa = s1_f3 ? {1'b1, s1_w, RB'(s1_ins[IW-19 -: 5])} : {wb_f2 || a_fl, a_wb ? {s3_w, s3_rd} : xi_v ? {xi_w, xi_rd} : a_tx ? {tex_w, tex_rd} : a_ld ? {mw, ml_rd[mw]} : {pl_w, preload_ra}};
        wire [TG-1:0] a_fm; for (genvar q = 0; q < TG; q = q + 1) begin : afm assign a_fm[q] = s3_wq[q] ? s3_f : a_lhq[q] && ml_f[mw]; end      // (= a_wa[AB] where something is written: that was one net to all lanes: timing)
        wire [AB:0] b_wa = {!(fp_iw || (ld_i && !LDA)), b_fp ? {fp_done_w, fp_done_rd} : (pl_f || LDA) ? {pl_w, preload_fa} : {mw, ml_rd[mw]}};
        wire a_any = a_wb || xi_v || (tx_go && !spr(tex_rd)) || pl_go || (LDA && (ld_f || (ld_i && !spr(ml_rd[mw])))), b_any = b_fp || (!LDA && (ld_f || (ld_i && !spr(ml_rd[mw])))) || pl_f;
        wire a_all = !a_wb && !xi_v && !a_tx && !a_ld;
        // (RF2X = 2: the write addresses for the edge after, a copy for every four lanes: one register for all lanes was routed 10 ns)
        wire [AB:0] a_wq [TG-1:0], b_wq [TG-1:0]; wire [TG-1:0] r3_r, r3_g;      // r3_r: the next shared edge reads a third register; r3_g: the edge between takes it
        for (genvar q = 0; q < TG; q = q + 1) begin : wac
            reg [AB:0] a /* synthesis syn_preserve = 1 */; reg [AB:0] b /* synthesis syn_preserve = 1 */;
            always @(posedge clk) begin a <= a_wa; b <= b_wa; end
            reg r, g /* synthesis syn_preserve = 1 */; if (FM3 != 0) begin : f3 reg x /* synthesis syn_preserve = 1 */, y /* synthesis syn_preserve = 1 */; always @(posedge clk) begin x <= s1_f3; y <= x; end always @(*) begin r = x; g = y; end end else begin : nf3 always @(*) begin r = 1'b0; g = 1'b0; end end
            assign r3_r[q] = r; assign r3_g[q] = g;
            assign a_wq[q] = a; assign b_wq[q] = b;
        end
        wire [T-1:0] a_am = am[a_wa[AB-1:RB]], b_am = am[b_wa[AB-1:RB]];
`ifdef TINYGPU_STATS
        always @(posedge clk) begin
            if (!rst_q && UW && ((a_any && (|s3_wq) != a_wb) || (b_any && (|b_fq) != b_fp) || (s1_valid && !s1_l1 && (s1_xr[0] != (s_f(s1_ins) || !spr(fs(s1_ins))) || s1_xt[0] != (!s1_im && !s1_ts))))) $display("SB_ERROR t=%0t one file: a choice made ahead is wrong", $time);
            if (!rst_q && UW && a_any && a_fm != {TG{a_wa[AB]}}) $display("SB_ERROR t=%0t one file: the low bits' mask %b, the file %b", $time, a_fm, a_wa[AB]);
            if (!rst_q && UW && a_any && b_any && a_wa == b_wa && (|((a_all ? {T{1'b1}} : a_am) & (pl_f ? {T{1'b1}} : b_am)))) $display("SB_ERROR t=%0t one file: both ports write register %0d", $time, a_wa);
        end
`endif
`endif
        wire [D-1:0] iwd [T-1:0];
        wire [D-1:0] iwd_hi [T-1:0];           // I32 (a 16-bit result: 0)
        wire [T-1:0] ien;
        // RF2X: rf_mid = the next clk2 edge is the one between two of clk (tg turns with clk; a clk2 edge that sees it turned is that one).
        // A register a lane: one for all has 850 loads, goes over the lines for clocks and takes 4 ns to anywhere
        reg tg = 1'b0, tg2 = 1'b0;
        reg [T-1:0] rf_mid /* synthesis syn_preserve = 1 */ = '0;
        if (RF2X) begin : ph
            always @(posedge clk) tg <= !tg;
            wire tg_a /* synthesis syn_keep = 1 */ = ~tg, tg_b /* synthesis syn_keep = 1 */ = ~tg_a;       // two LUTs: at the shared edge the old tg is still there, however far apart clk and clk2 arrive
            // (it turns with every edge of clk2, so two cycles later it is the same again: one register beside tg, one for every four lanes, then the lanes')
            reg m0 = 1'b0; reg [(T+3)/4-1:0] m1 /* synthesis syn_preserve = 1 */ = '0;
            always @(posedge clk2) begin tg2 <= tg_b; m0 <= tg_b == tg2; m1 <= {(T+3)/4{m0}}; for (int l = 0; l < T; l = l + 1) rf_mid[l] <= m1[l/4]; end
        end
        for (gl = 0; gl < T; gl = gl + 1) begin : lane
            assign iwd[gl] = wb_i ? s3_val[gl] : fp_iw ? fp_res[gl][D-1:0] : xi_v ? xi_d[gl] : tx_go ? tex_res[gl] : ld_i ? lsu_out[gl] : preload_d[gl];
            assign iwd_hi[gl] = wb_i ? s3_val_hi[gl] : (ld_i && shlsu.r_two) ? lsu_out_hi[gl] : '0;
            wire [31:0] fwd = wb_f2 ? {s3_val_hi[gl], s3_val[gl]} : fp_fw ? fp_res[gl] : pl_f ? preload_fd[gl] : {lsu_out_hi[gl], lsu_out[gl]};
            assign ien[gl] = iw_any && ((!wb_i && !fp_iw && !xi_v && !tx_go && !ld_i) || am[iw_w][gl]) && !(I32 != 0 && wb_i && s3_no[gl]);
            wire fen = fw_any && (pl_f || am[fw_w][gl]) && !(I32 != 0 && wb_f2 && s3_no[gl]);
            wire [31:0] uq1, uq2;              // RF2X = 2: the operands, integers or F
            if (RF2X == 2) begin : urf
`ifdef TG_BIG
                rf_u2x #(.AB(AB), .SWAP(1), .R3(FM3)) rf (.clk(clk), .clk2(clk2), .mid(rf_mid[gl]), .r3_r(r3_r[gl / 4]), .r3_g(r3_g[gl / 4]), .rd3(f3_d[gl]),
                    .wei(a_any && (a_all || a_am[gl]) && !(s3_wq[gl / 4] ? s3_no[gl] : NB != 0 && a_lhq[gl / 4] && shlsu.r_nm[gl])), .wai(a_wa), .wai_q(a_wq[gl / 4]), .waf_q(b_wq[gl / 4]),
                    .wdi({s3_wq[gl / 4] ? s3_val_hi[gl] : (lsu_out_hi[gl] & {16{a_lhq[gl / 4] && (ml_f[mw] || shlsu.r_two)}}) | (px_q[gl][31:16] & {16{XD == 0 || (xpx[gl / 4] && xi_vq[gl / 4])}}),
                          (s3_wq[gl / 4] ? s3_val[gl] : xi_vq[gl / 4] ? xi_d[gl] : a_txq[gl / 4] ? tex_res[gl] : a_ld ? lsu_out[gl] : preload_d[gl]) & ((FALL == 0 && a_fm[gl / 4]) ? FMSK : 16'hFFFF)}),
                    .wef(b_any && (pl_f || b_am[gl])), .waf(b_wa),
                    .wdf((b_fq[gl / 4] ? fp_res[gl] : (pl_f || LDA) ? preload_fd[gl] : {lsu_out_hi[gl] & {16{ld_f || shlsu.r_two}}, lsu_out[gl]}) & {16'hFFFF, (FALL == 0 && b_wa[AB]) ? FMSK : 16'hFFFF}),
                    .ra1_early({iss_f1, iss_a1}), .ra2_early((P4 != 0 && (s1_sq[0] || s1_c1 || s1_c2)) ? {rqu2[gl / 2][AB:2], rqu2[gl / 2][1:0] + 2'd1} : (P2S != 0 && s1_sq[0]) ? rqu2[gl / 2] | (AB+1)'(1) : {iss_f2, iss_a2}), .ra1_q(rqu1[gl / 2]), .ra2_q(rqu2[gl / 2]), .rd1(uq1), .rd2(uq2));
`else
                rf_u2x #(.AB(AB)) rf (.clk(clk), .clk2(clk2), .mid(rf_mid[gl]),
                    .wei(a_any && (a_all || a_am[gl]) && !(I32 != 0 && a_wb && s3_no[gl])), .wai(a_wa),
                    .wdi({a_wb ? s3_val_hi[gl] : lsu_out_hi[gl] & {16{a_ld && (ld_f || shlsu.r_two)}},
                          (a_wb ? s3_val[gl] : xi_v ? xi_d[gl] : tx_go ? tex_res[gl] : a_ld ? lsu_out[gl] : preload_d[gl]) & (a_wa[AB] ? FMSK : 16'hFFFF)}),
                    .wef(b_any && (pl_f || b_am[gl])), .waf(b_wa), .wdf((b_fp ? fp_res[gl] : preload_fd[gl]) & {fp_iw ? 16'h0000 : 16'hFFFF, fp_iw ? 16'hFFFF : FMSK}),
                    .ra1_early({iss_f1, iss_a1}), .ra2_early({iss_f2, iss_a2}), .ra1_q(rq_a1), .ra2_q(rq_a2), .rd1(uq1), .rd2(uq2));
`endif
                assign i_rs[gl] = uq1[D-1:0]; assign i_rt[gl] = uq2[D-1:0]; assign i_rs_hi[gl] = uq1[31:16]; assign i_rt_hi[gl] = uq2[31:16];
            end else begin : nurf assign uq1 = '0; assign uq2 = '0; end
            if (RF2X == 2) begin : irfu
            end else if (RF2X) begin : irfx
                localparam XW = (I32 != 0) ? 32 : D;
                wire [31:0] q1, q2;
                assign i_rs[gl] = q1[D-1:0]; assign i_rt[gl] = q2[D-1:0]; assign i_rs_hi[gl] = q1[31:16]; assign i_rt_hi[gl] = q2[31:16];
                if (XW < 32) begin : z assign q1[31:XW] = '0; assign q2[31:XW] = '0; end
                rf_2x #(.SWAP(SWAP), .WIDTH(XW), .AB(AB)) irf (
                    .clk(clk), .clk2(clk2), .mid(rf_mid[gl]), .we(ien[gl]), .wa({iw_w, iw_r}), .wd(XW'({iwd_hi[gl], iwd[gl]})), .rd_early_en(issue_fire || issue_f),
                    .ra1_early(iss_a1), .ra2_early(iss_a2), .ra1_q(rq_a1), .ra2_q(rq_a2), .rd1(q1[XW-1:0]), .rd2(q2[XW-1:0]));
            end else if (gl % 2 == 0 && gl + 1 < T) begin : irf2     // two lanes a block RAM pair
                rf_shared2 #(.WIDTH(D), .AB(AB)) irf (
                    .clk(clk), .we(ien[gl+1:gl]), .wa({iw_w, iw_r}), .wd0(iwd[gl]), .wd1(iwd[gl+1]), .rd_early_en(issue_fire),
                    .ra1_early({issue_w, fs(ibuf[issue_w])}), .ra2_early({issue_w, ft(ibuf[issue_w])}),
                    .rd1_0(i_rs[gl]), .rd1_1(i_rs[gl+1]), .rd2_0(i_rt[gl]), .rd2_1(i_rt[gl+1]));
            end else if (gl % 2 == 0) begin : irf1
                rf_shared #(.WIDTH(D), .AB(AB)) irf (
                    .clk(clk), .we(ien[gl]), .wa({iw_w, iw_r}), .wd(iwd[gl]), .rd_early_en(issue_fire),
                    .ra1_early({issue_w, fs(ibuf[issue_w])}), .ra2_early({issue_w, ft(ibuf[issue_w])}),
                    .rd1(i_rs[gl]), .rd2(i_rt[gl]));
            end
            if (!RF2X) begin : nhi assign i_rs_hi[gl] = '0; assign i_rt_hi[gl] = '0; end        // (I32 needs RF2X)
            // F26: FP32-18 ignores fraction bits 5:0 and writes them as 0: not stored, read as 0
            if (RF2X == 2) begin : frfu
                assign f_rs[gl][31:FLO] = uq1[31:FLO]; assign f_rt[gl][31:FLO] = uq2[31:FLO];      // (the low ones: nobody looks here for them: UW takes uq1, uq2 as they are)
            end else if (RF2X) begin : frfx
                rf_2x #(.SWAP(SWAP), .WIDTH(32 - FLO), .AB(AB)) frf (
                    .clk(clk), .clk2(clk2), .mid(rf_mid[gl]), .we(fen), .wa({fw_w, fw_r}), .wd(fwd[31:FLO]), .rd_early_en(issue_fire || issue_f),
                    .ra1_early(DUAL != 0 ? iss_b1 : iss_a1), .ra2_early(DUAL != 0 ? iss_b2 : iss_a2), .ra1_q(rq_b1), .ra2_q(rq_b2),
                    .rd1(f_rs[gl][31:FLO]), .rd2(f_rt[gl][31:FLO]));
            end else begin : frf1
            rf_shared #(.WIDTH(32 - FLO), .AB(AB)) frf (
                .clk(clk), .we(fen), .wa({fw_w, fw_r}), .wd(fwd[31:FLO]), .rd_early_en(issue_fire),
                .ra1_early({issue_w, fs(ibuf[issue_w])}), .ra2_early({issue_w, ft(ibuf[issue_w])}),
                .rd1(f_rs[gl][31:FLO]), .rd2(f_rt[gl][31:FLO]));
            end
            if (FLO != 0) begin : lo
                assign f_rs[gl][FLO-1:0] = '0; assign f_rt[gl][FLO-1:0] = '0;
            end
            for (gw = 0; gw < WARPS; gw = gw + 1) begin : rv
                assign rf_rs[gw * T + gl] = i_rs[gl];
                assign rf_rt[gw * T + gl] = i_rt[gl];
                assign rf_rs_hi[gw * T + gl] = f_rs[gl][31:16];
                assign rf_rt_hi[gw * T + gl] = f_rt[gl][31:16];
            end
        end
    end else begin : nfrf
        assign tr_ready = 1'b1;
        assign preload_ok = 1'b1;
        for (gl = 0; gl < T; gl = gl + 1) begin : z
            assign i_rs[gl] = '0; assign i_rt[gl] = '0; assign i_rs_hi[gl] = '0; assign i_rt_hi[gl] = '0; assign f_rs[gl] = '0; assign f_rt[gl] = '0;
        end
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wrf
            wire wb_hit = s3_valid && (s3_w == gw) && s3_we && (!spr(s3_rd));
            wire fp_hit = HAS_FP && fp_done && (fp_done_w == gw) && (fp_done_op != OP_FCMP) && (!spr(fp_done_rd));
            // SB: WB and FP results reserved the port at issue; a TEX result that finds it taken
            // waits in tb, a load waits in the LSUs
            wire rsv0 = SB && !SBX[2] && sb_rsv[gw][0];
            wire tx_new = RASTER && tex_done && (tex_w == gw);
            wire tx_go = tx_new;
            wire [RB-1:0] tx_rd = tex_rd;
            wire tx_hit = tx_go && (!spr(tx_rd));
            wire ld_go = SB ? (mem_complete[gw] && !(ml_ld[gw] && (rsv0 || tx_go))) : mem_complete[gw];
            wire ld_hit = ld_go && ml_ld[gw] && (!spr(ml_rd[gw]));
            wire pl_hit = RASTER && preload_we[gw];
            assign mem_take[gw] = ld_go;
            assign tex_hold[gw] = 1'b0;
`ifdef TINYGPU_STATS
            always @(posedge clk) if (SB && tx_new && rsv0) $display("SB_ERROR t=%0t warp %0d: TEX result meets a reserved write", $time, gw);
`endif
            assign tex_wr[gw] = tx_go;
            assign wrf_any[gw] = wb_hit || ld_hit || fp_hit || tx_hit || pl_hit;
            for (gl = 0; gl < T; gl = gl + 1) begin : lane
                localparam L = gw * T + gl;
                wire we = ((wb_hit || ld_hit || fp_hit || tx_hit) && (gl < thread_count[gw])) || pl_hit;
                wire [D-1:0] tx_d = tex_res[gl];
                wire [RB-1:0] wa = pl_hit ? preload_ra : tx_hit ? tx_rd : fp_hit ? fp_done_rd : (ld_hit ? ml_rd[gw] : s3_rd);
                wire [D-1:0] wd = pl_hit ? preload_d[gl] : tx_hit ? tx_d : fp_hit ? fp_res[gl][D-1:0] : (ld_hit ? lsu_out[L] : s3_val[gl]);
                if (HAS_FP && FP32 && (RF_BRAM_RS || gw < RF_BRAM_RT)) begin : pairb
                    regfile_pair_bram #(.WIDTH(D), .DEPTH(32), .RS_BRAM(RF_BRAM_RS), .RT_BRAM(gw < RF_BRAM_RT)) rf_instance (
                        .clk(clk), .we(we), .wide(pl_hit ? preload_wide : (fp_hit && fp_done_wide)), .wa(wa), .wd(wd),
                        .wd_hi(pl_hit ? preload_d_hi[gl] : fp_res[gl][31:16]),
                        .rd_early_en(iss_oh[gw]),
                        .ra1_early(fs(ibuf[issue_w])), .ra2_early(ft(ibuf[issue_w])),
                        .ra1(fs(s1_ins)), .rd1(rf_rs[L]), .rd1_hi(rf_rs_hi[L]),
                        .ra2(ft(s1_ins)), .rd2(rf_rt[L]), .rd2_hi(rf_rt_hi[L])
                    );
                end else if (HAS_FP && FP32) begin : pair
                    regfile_pair #(.WIDTH(D), .DEPTH(32)) rf_instance (
                        .clk(clk), .we(we), .wide(pl_hit ? preload_wide : (fp_hit && fp_done_wide)), .wa(wa), .wd(wd),
                        .wd_hi(pl_hit ? preload_d_hi[gl] : fp_res[gl][31:16]),
                        .ra1(fs(s1_ins)), .rd1(rf_rs[L]), .rd1_hi(rf_rs_hi[L]),
                        .ra2(ft(s1_ins)), .rd2(rf_rt[L]), .rd2_hi(rf_rt_hi[L])
                    );
                end else begin : single
                    regfile_lutram #(.WIDTH(D), .DEPTH(32)) rf_instance (
                        .clk(clk), .we(we), .wa(wa), .wd(wd),
                        .ra1(fs(s1_ins)), .rd1(rf_rs[L]),
                        .ra2(ft(s1_ins)), .rd2(rf_rt[L])
                    );
                    assign rf_rs_hi[L] = '0;
                    assign rf_rt_hi[L] = '0;
                end
            end
        end
    end endgenerate

    // Per-warp state, fetch, memory ops and write-back
    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wseq
`ifdef TG_BIG
            wire ic_s2 = IC2 && lk2_valid && lk2_w == gw; wire [IW-1:0] ic_wd = ic_s2 ? ic_rdata2[IW-1:0] : ic_word; wire [DW-1:0] ic_dc = !UW ? pdec(ic_wd) : ic_s2 ? ic_dc2 : ic_dc1; wire [PB-1:0] ic_wpc = ic_s2 ? lk2_pc : ic_word_pc;      // the word delivered to this warp
            // IFW: what ibuf takes does not ask whether the word that comes is the right one (ibuf_valid says that), so the late choice of a warp is its last gate (timing):
            // it takes a word whenever its own goes or is no longer wanted; the next one if that is there, else what the cache shows
            localparam IFW = PF && ICACHE != 0 && SB != 0 && UW && DUAL == 0;
            wire ib_tk = s3_valid && s3_w == gw && s3_br && s3_tk, ib_nx = nbuf_valid[gw] && !ib_tk && !ib_old[gw], ib_fr = !ibuf_valid[gw] || ib_tk || ib_old[gw];
            // nbuf, as long as nothing valid is in it, takes whatever the cache shows (nbuf_valid says whether it was the right word)
            if (IFW) begin : nfw always @(posedge clk) if (!nbuf_valid[gw]) begin nbuf[gw] <= ic_wd; nbd[gw] <= ic_dc; end end
            if (IFW) begin : ifw      // (a gate each for the word's halves and for what is decoded of it: one for all had a hundred loads; timing)
                // (the second and the third ask once more for what is in fr already: three alike became one)
                wire fr /* synthesis syn_keep = 1 */ = ib_fr; wire [2:0] ce /* synthesis syn_keep = 1 */; assign ce = {iss_oh[gw] || fr || ib_old[gw], iss_oh[gw] || fr || !ibuf_valid[gw], iss_oh[gw] || fr};
                wire [IW-1:0] ibw = ib_nx ? nbuf[gw] : ic_wd;
                always @(posedge clk) begin if (ce[0]) ibuf[gw][IW/2-1:0] <= ibw[IW/2-1:0]; if (ce[1]) ibuf[gw][IW-1:IW/2] <= ibw[IW-1:IW/2]; if (ce[2]) ibd[gw] <= ib_nx ? nbd[gw] : ic_dc; end
            end
`ifdef SB_SIM
            reg [IW-1:0] ibx, nbx; reg [DW-1:0] idx, ndx;
            always @(posedge clk) begin
                if (!ic_deliver[gw] && ic_pfd[gw]) begin nbx <= ic_wd; ndx <= ic_dc; end
                if (IFW && !warp_reset[gw] && !rst_q && nbuf_valid[gw] && (nbx != nbuf[gw] || ndx != nbd[gw])) $display("SB_ERROR t=%0t warp %0d: nbuf", $time, gw);
                if (iss_oh[gw] && nbuf_valid[gw]) begin ibx <= nbx; idx <= ndx; end else if (ic_deliver[gw]) begin ibx <= ic_wd; idx <= ic_dc; end
                if (IFW && !warp_reset[gw] && !rst_q && ibuf_valid[gw] && !ib_old[gw] && (ibx != ibuf[gw] || idx != ibd[gw])) $display("SB_ERROR t=%0t warp %0d: ibuf", $time, gw);
            end
`endif
`endif
            always @(posedge clk) begin
                if (warp_reset[gw]) begin
                    pc[gw] <= PB'(reset_pc[gw]);
                    nzp[gw] <= 3'b000;
                    inflight[gw] <= 1'b0;
                    retiring[gw] <= 1'b0;
                    done[gw] <= 1'b0;
                    ibuf_valid[gw] <= 1'b0;
`ifdef TG_BIG
                    nbuf_valid[gw] <= 1'b0; ib_old[gw] <= 1'b0;
`else
                    nbuf_valid[gw] <= 1'b0; ib_old[gw] <= 1'b0; ib_hp[gw] <= 1'b0;
`endif
                    ibuf_pc[gw] <= '0;
                    fetching[gw] <= 1'b0;
                    fetch_pc[gw] <= '0;
                    pf_valid[gw] <= 1'b0;
                    pf_addr[gw] <= '0;
                    mem_busy[gw] <= 1'b0;
                    mem_rd_en[gw] <= 1'b0;
                    mem_wr_en[gw] <= 1'b0;
                    mem_kick[gw] <= 1'b0;
                    mem_release[gw] <= 1'b0;
                    mem_rd[gw] <= 5'd0;
                    sb_busy[gw] <= 32'd0; sb_nzp[gw] <= 1'b0; sb_br[gw] <= 1'b0;
                    sb_mc[gw] <= '0; sb_lc[gw] <= '0; sb_lq[gw] <= '0; sb_tex[gw] <= 1'b0; sb_rsv[gw] <= '0; sb_fpc[gw] <= 4'd0; sb_fpq[gw] <= 3'd0; sb_rc[gw] <= 2'd0; rcx[gw] <= 1'b0;
                end else begin
                    // drop a buffered word that no longer matches the PC
                    ib_old[gw] <= s3_valid && s3_w == gw && s3_br && s3_tk && !ic_deliver[gw];
                    if (PF ? ib_old[gw] :
                             (ibuf_valid[gw] && !(SB ? sb_br[gw] : inflight[gw]) && !ib_pc[gw])) begin
                        ibuf_valid[gw] <= 1'b0; nbuf_valid[gw] <= 1'b0;
                    end

                    // ---- fetcher (one per warp, used when ICACHE = 0)
                    if (!ICACHE) begin
                        if (!fetching[gw]) begin
                            if (running[gw] && !retiring[gw] && !ibuf_valid[gw] && !program_mem_read_ready[gw]) begin
                                fetching[gw] <= 1'b1;
                                fetch_pc[gw] <= fetch_target[gw];
                                pf_valid[gw] <= 1'b1;
                                pf_addr[gw] <= fetch_target[gw];
                            end
                        end else if (program_mem_read_ready[gw]) begin
                            fetching[gw] <= 1'b0;
                            pf_valid[gw] <= 1'b0;
                            // keep the word only if it is still the one we need
                            if (fetch_pc[gw] == next_target[gw]) begin
                                ibuf[gw] <= program_mem_read_data[gw]; ibd[gw] <= pdec(program_mem_read_data[gw]);
                                ibuf_pc[gw] <= fetch_pc[gw];
                                ibuf_valid[gw] <= 1'b1;
                            end
                        end
                    end else begin
                        // ---- instruction cache side (ICACHE = 1)
                        if (ic_release[gw]) fetching[gw] <= 1'b0;
`ifdef TG_BIG
                        if ((ic_go && ic_gw == gw) || (ic_req2 && ic_w2 == gw)) fetching[gw] <= 1'b1;
                        if (ic_deliver[gw]) begin
                            if (!IFW) begin ibuf[gw] <= ic_wd; ibd[gw] <= ic_dc; end
                            ibuf_pc[gw] <= ic_wpc;
                            ibuf_valid[gw] <= 1'b1;
                        end else if (ic_pfd[gw]) begin
                            if (!IFW) begin nbuf[gw] <= ic_wd; nbd[gw] <= ic_dc; end
`else
                        if (ic_go && ic_gw == gw) fetching[gw] <= 1'b1;
                        if (ic_deliver[gw]) begin
                            ibuf[gw] <= ic_word; ibd[gw] <= ic_dec;
                            ibuf_pc[gw] <= ic_word_pc;
                            ibuf_valid[gw] <= 1'b1;
                        end else if (ic_pfd[gw]) begin
                            nbuf[gw] <= ic_word; nbd[gw] <= ic_dec;
`endif
                            nbuf_valid[gw] <= 1'b1;
                        end
                    end

                    // ---- issue
                    // RET / EMIT.R finish the warp as they issue: nothing after them needs it,
                    // and they don't write back (EMIT.R still reaches the ROP from EXEC)
                    if (iss_oh[gw]) begin
                        // IPF: the next word moves up (nbuf), or arrives this cycle (ic_deliver, pc + 1)
                        if (PF && nbuf_valid[gw]) begin
`ifdef TG_BIG
                            if (!IFW) begin ibuf[gw] <= nbuf[gw]; ibd[gw] <= UW ? nbd[gw] : pdec(nbuf[gw]); end ibuf_pc[gw] <= pc[gw] + PB'(1); nbuf_valid[gw] <= 1'b0;
`else
                            ibuf[gw] <= nbuf[gw]; ibd[gw] <= nbd[gw]; ibuf_pc[gw] <= pc[gw] + PB'(1); nbuf_valid[gw] <= 1'b0; ib_hp[gw] <= !ib_hp[gw];
`endif
                        end else if (!(PF && ic_deliver[gw])) ibuf_valid[gw] <= 1'b0;
                        if (ib_last[gw]) begin
                            retiring[gw] <= 1'b1;
                            done[gw] <= 1'b1;
                        end else if (!SB) begin
                            inflight[gw] <= 1'b1;
                        end else if (ib_br[gw]) begin
                            sb_br[gw] <= 1'b1;
                        end else begin
                            pc[gw] <= pc[gw] + PB'(1);
                        end
                    end

                    // ---- EXEC hands a memory op to the LSUs
                    mem_kick[gw] <= 1'b0;
                    if (s2_valid && s2_w == gw && s2_is_mem) begin
                        mem_busy[gw] <= 1'b1;
                        mem_kick[gw] <= 1'b1;
                        mem_rd_en[gw] <= is_ld(s2_ins);
                        mem_wr_en[gw] <= is_st(s2_ins);
                        mem_rd[gw] <= fd(s2_ins);
                        mem_f[gw] <= FR && s2_ins[4];
                        for (int l = 0; l < T; l = l + 1) begin
                            mem_addr[gw * T + l] <= s2_rs[l];
                            mem_data[gw * T + l] <= s2_rt[l];
                        end
                    end

                    // ---- memory op finished: write back, release LSUs
                    mem_release[gw] <= 1'b0;
                    if (mem_take[gw]) begin
                        mem_busy[gw] <= 1'b0;
                        mem_release[gw] <= 1'b1;
                        if (!SB) begin
                            inflight[gw] <= 1'b0;
                            pc[gw] <= pc[gw] + PB'(1);
                        end
                    end
                    if (mem_release[gw]) begin
                        mem_rd_en[gw] <= 1'b0;
                        mem_wr_en[gw] <= 1'b0;
                    end

                    // ---- FP instruction finished (results go in through the register file port)
                    if (HAS_FP && fp_done && fp_done_w == gw) begin
                        if (!SB) begin
                            inflight[gw] <= 1'b0;
                            pc[gw] <= pc[gw] + PB'(1);
                        end
                        if (fp_done_op == OP_FCMP) nzp[gw] <= fp_done_nzp;
                    end

                    // ---- TEX written back
                    if (!SB && RASTER && tex_wr[gw]) begin
                        inflight[gw] <= 1'b0;
                        pc[gw] <= pc[gw] + PB'(1);
                    end

                    // ---- WB
                    if (s3_valid && s3_w == gw) begin
                        if (!SB) begin
                            inflight[gw] <= 1'b0;
                            pc[gw] <= s3_next_pc;
                        end else if (s3_br) begin
                            pc[gw] <= s3_tk ? s3_next_pc : pc[gw] + PB'(1);
                            sb_br[gw] <= 1'b0;
                        end
                        if (s3_ret) done[gw] <= 1'b1;
                        if (s3_nzp_we) nzp[gw] <= {s3_ne, !s3_ne, s3_an};
                    end

                    // ---- scoreboard: set at issue, cleared by the write that ends the wait
                    if (SB) begin : sbu
                        automatic reg [31:0] bset, bclr;
                        automatic reg [RSVN-1:0] rnew;
                        automatic reg [3:0] fpn; automatic reg [1:0] rcn;
                        automatic reg [SCW-1:0] lcn;
                        automatic reg [IW-1:0] in;
                        automatic reg iss;
                        in = ibuf[gw];
                        iss = iss_oh[gw] && !ib_last[gw];
                        bset = 32'd0; bclr = 32'd0; rnew = '0;
                        if (iss && w_reg(in)) begin
                            bset[fd(in)] = 1'b1;
                            if (f_wide(in)) bset[fd(in) | 5'd1] = 1'b1;
                        end
                        if (iss && w_int(in)) rnew[L_INT - 1] = 1'b1;
                        if (iss && w_fp(in)) rnew[((FMA != 0 && in[31:28] == OP_FMUL) ? L_FPM : L_FP) - 1] = 1'b1;
                        if (s3_valid && s3_w == gw && s3_we) bclr[s3_rd] = 1'b1;
                        if (HAS_FP && fp_done && fp_done_w == gw && fp_done_op != OP_FCMP) begin
                            bclr[fp_done_rd] = 1'b1;
                            if (fp_done_wide) bclr[fp_done_rd | 5'd1] = 1'b1;
                        end
                        if (tex_wr[gw]) bclr[tex_rd] = 1'b1;
                        if (mem_take[gw] && ml_ld[gw]) bclr[ml_rd[gw]] = 1'b1;
                        if (SB != 2) sb_busy[gw] <= (sb_busy[gw] & ~bclr) | bset;
`ifdef TG_BIG
                        rcn = sb_rc[gw] + 2'(iss && ib_rcb[gw]) - 2'(pre_bg && pre_w == gw); sb_rc[gw] <= rcn; rcx[gw] <= |rcn;
                        fpn = sb_fpc[gw] + ((iss && is_fp(in) && !ib_rcb[gw]) ? 4'd1 : 4'd0) - ((RN ? end_n[gw] : HAS_FP && fp_done && fp_done_w == gw) ? 4'd1 : 4'd0) - ((HAS_FP && xi_v && xi_w == gw) ? 4'd1 : 4'd0);
`else
                        fpn = sb_fpc[gw] + ((iss && ib_fp[gw]) ? 4'd1 : 4'd0) - ((HAS_FP && fp_done && fp_done_w == gw) ? 4'd1 : 4'd0) - ((HAS_FP && xi_v && xi_w == gw) ? 4'd1 : 4'd0);
`endif
                        sb_fpc[gw] <= fpn; sb_fpq[gw] <= {fpn[3] | fpn[2], fpn[1:0]};
                        sb_rsv[gw] <= (sb_rsv[gw] >> 1) | rnew;
                        if (iss && w_nzp(in)) sb_nzp[gw] <= 1'b1;
                        else if ((s3_valid && s3_w == gw && s3_nzp_we) || (HAS_FP && fp_done && fp_done_w == gw && fp_done_op == OP_FCMP)) sb_nzp[gw] <= 1'b0;
`ifdef TG_BIG
                        sb_mc[gw] <= sb_mc[gw] + SCW'(iss && is_mem(in)) - SCW'(mem_take[gw] && ml_l[gw]);
                        lcn = sb_lc[gw] + SCW'(iss && is_ld(in)) - SCW'(mem_take[gw] && ml_ldl[gw]);
                        sb_lc[gw] <= lcn; sb_lq[gw] <= {|(lcn >> 1), lcn[0]};
                        if (iss && is_tex(in)) sb_tex[gw] <= 1'b1;
`else
                        sb_mc[gw] <= sb_mc[gw] + SCW'(iss && ib_mem[gw]) - SCW'(mem_take[gw]);
                        sb_lc[gw] <= sb_lc[gw] + SCW'(iss && ib_ld[gw]) - SCW'(mem_take[gw] && ml_ld[gw]);
                        if (iss && ib_tex[gw]) sb_tex[gw] <= 1'b1;
`endif
                        else if (tex_wr[gw]) sb_tex[gw] <= 1'b0;

                    end
                end
            end
        end
    endgenerate
`ifdef TINYGPU_STATS
    // statistics: register-file writes per cycle summed over the warps (any lane), and cycles
    // with writes to two or more warps (what a register file shared by the warps would see)
    (* keep *) reg [31:0] n_rfw, n_rfcol;
    // per warp and cycle while it runs: issued, no instruction fetched, waits (SB = 2: an operand
    // still in the pipe, its FP-count wait field, a memory op), other hazards (port, nzp, branch,
    // TEX), ready but not picked (another warp issued, FP / multiply spacing, LSU claim)
    (* keep *) reg [31:0] n_cyc, n_iss, n_fetch, n_op, n_fpw, n_memw, n_oth, n_lost, n_lfp, n_lmul, n_lmem, n_lw, n_mc, n_mops;
    // trace (the testbench samples these every cycle): per warp 4 bits: 0 not running, 1 issued,
    // 2 fetch, 3 memory wait, 4 FP wait, 5 operand, 6 other hazard, 7 another warp issued,
    // 8 FP spacing, 9 multiply spacing, 10 memory op in flight (mem_claim), 11 other; the issued
    // instruction's opcode and pc; mem_claim
    (* keep *) reg [4*WARPS-1:0] tc_st;
    (* keep *) reg [3:0] tc_op;
    (* keep *) reg [15:0] tc_pc;
    (* keep *) reg [WB-1:0] tc_w;
    (* keep *) reg tc_iss, tc_mc, tc_tex;
    (* keep *) reg [7:0] tc_th;        // the lanes with a thread of the warp that issued
    always @(posedge clk) begin
        tc_iss <= issue_fire; tc_w <= issue_w; tc_op <= ibuf[issue_w][31:28]; tc_pc <= 16'(pc[issue_w]); tc_mc <= mem_claim; tc_th <= 8'(thread_count[issue_w]); tc_tex <= issue_fire && iss_tex;
        for (int w = 0; w < WARPS; w = w + 1)
            tc_st[4 * w +: 4] <= !running[w] ? 4'd0 : iss_oh[w] ? 4'd1 :
                !(ibuf_valid[w] && ib_pc[w]) ? 4'd2 : st_mem[w] ? 4'd3 : st_fpw[w] ? 4'd4 :
                st_op[w] ? 4'd5 : !can_issue[w] ? 4'd6 : issue_fire ? 4'd7 :
                (is_fp(ibuf[w]) && fp_recent) ? 4'd8 : (is_fp(ibuf[w]) && !is_fmul(ibuf[w]) && mul_recent) ? 4'd9 :
                (SHLSU && is_mem(ibuf[w]) && mem_claim) ? 4'd10 : 4'd11;
    end
    integer nw_c;
    always @(posedge clk) begin
        if (rst_q) begin n_rfw <= 0; n_rfcol <= 0; n_cyc <= 0; n_iss = 0; n_fetch = 0; n_op = 0; n_fpw = 0; n_memw = 0; n_oth = 0; n_lost = 0; n_lfp = 0; n_lmul = 0; n_lmem = 0; n_lw = 0; n_mc = 0; n_mops = 0; end
        else begin
            if (|running) n_cyc <= n_cyc + 1;
            if (mem_claim) n_mc = n_mc + 1;
            if (issue_fire && is_mem(ibuf[issue_w])) n_mops = n_mops + 1;
            for (int w = 0; w < WARPS; w = w + 1) if (running[w]) begin
                if (iss_oh[w]) n_iss = n_iss + 1;
                else if (!(ibuf_valid[w] && ib_pc[w])) n_fetch = n_fetch + 1;
                else if (st_mem[w]) n_memw = n_memw + 1;
                else if (st_fpw[w]) n_fpw = n_fpw + 1;
                else if (st_op[w]) n_op = n_op + 1;
                else if (!can_issue[w]) n_oth = n_oth + 1;
                else begin
                    n_lost = n_lost + 1;
                    if (issue_fire) n_lw = n_lw + 1;
                    else if (is_fp(ibuf[w]) && fp_recent) n_lfp = n_lfp + 1;
                    else if (is_fp(ibuf[w]) && !is_fmul(ibuf[w]) && mul_recent) n_lmul = n_lmul + 1;
                    else if (SHLSU && is_mem(ibuf[w]) && mem_claim) n_lmem = n_lmem + 1;
                end
            end
            nw_c = 0;
            for (int w = 0; w < WARPS; w = w + 1) if (|wrf_any[w]) nw_c = nw_c + 1;
            n_rfw <= n_rfw + nw_c;
            if (nw_c > 1) n_rfcol <= n_rfcol + 1;
        end
    end
`endif
endmodule

// a & b, a & ~b, b & ~a, each if asked for, or c: two LUTs and the multiplexer behind them (GW5A)
// a == b from LUTs for two bits each (from == the synthesis makes a carry chain: more cells, and all of them in one row)
module eq_g #(parameter N = 28) (input wire [N-1:0] a, input wire [N-1:0] b, input wire g0, input wire g1, output wire y);      // a == b && g0 && g1: up to 28 bits in three levels of LUTs, whatever is done with y
    localparam H = (N + 1) / 2, K = (H + 5) / 4; wire [2*H-1:0] x = (2*H)'(a), z = (2*H)'(b); wire [4*K-1:0] ok /* synthesis syn_keep=1 */; wire [K-1:0] k4 /* synthesis syn_keep=1 */;
    for (genvar i = 0; i < 4*K; i = i + 1) begin : p if (i < H) begin : c assign ok[i] = x[2*i] == z[2*i] && x[2*i+1] == z[2*i+1]; end else if (i == 4*K - 2) begin : q assign ok[i] = g0; end else if (i == 4*K - 1) begin : r assign ok[i] = g1; end else begin : o assign ok[i] = 1'b1; end end
    for (genvar i = 0; i < K; i = i + 1) begin : q assign k4[i] = &ok[4*i +: 4]; end
    assign y = &k4;
endmodule
// rows of CH lanes' N bits, written whole; read: one lane of a row, a cycle later. On a GW5A: block RAMs written 32 bits wide and read two (one with more than 16 lanes), so they choose the lane themselves
// (a row is not read in the cycle it is written)
module lane_ram #(parameter CH = 16, parameter N = 32, parameter EB = 3, parameter LB = 4) (input wire clk, input wire [EB-1:0] wa, input wire [N*CH-1:0] d, input wire [EB-1:0] ra, input wire [LB-1:0] ln, output wire [N-1:0] q);
`ifdef TG_GW5A
    localparam BW = (CH > 16) ? 1 : 2;
    for (genvar i = 0; i < N / BW; i = i + 1) begin : b
        wire [31:0] di, x; assign q[BW*i +: BW] = x[BW-1:0];
        for (genvar l = 0; l < 32 / BW; l = l + 1) begin : a if (l < CH) begin : y assign di[BW*l +: BW] = d[N*l + BW*i +: BW]; end else begin : n assign di[BW*l +: BW] = '0; end end
        wire [13:0] ab = (CH > 16) ? {9'(ra), 5'(ln)} : {9'(ra), 4'(ln), 1'b0};
        SDPB #(.READ_MODE(1'b0), .BIT_WIDTH_0(32), .BIT_WIDTH_1(BW), .BLK_SEL_0(3'b000), .BLK_SEL_1(3'b000), .RESET_MODE("SYNC")) r (
            .DO(x), .DI(di), .BLKSELA(3'b000), .BLKSELB(3'b000), .ADA({9'(wa), 1'b0, 4'b1111}), .ADB(ab), .CLKA(clk), .CLKB(clk), .CEA(1'b1), .CEB(1'b1), .OCE(1'b1), .RESET(1'b0));
    end
`else
    reg [N*CH-1:0] m [0:(1<<EB)-1]; reg [N-1:0] o; always @(posedge clk) begin m[wa] <= d; o <= m[ra][N*ln +: N]; end assign q = o;
`endif
endmodule
module eq_l #(parameter N = 5) (input wire [N-1:0] a, input wire [N-1:0] b, output wire y);
    localparam H = (N + 1) / 2; wire [2*H-1:0] x = (2*H)'(a), z = (2*H)'(b); wire [H-1:0] ne /* synthesis syn_keep=1 */;
    for (genvar i = 0; i < H; i = i + 1) begin : p assign ne[i] = x[2*i] != z[2*i] || x[2*i+1] != z[2*i+1]; end
    assign y = ~|ne;
endmodule
`ifdef TG_BIG
module bit_ab(input wire a, input wire b, input wire kab, input wire kanb, input wire kbna, input wire c, output wire y);
    wire x1 /* synthesis syn_keep=1 */; wire x0 /* synthesis syn_keep=1 */;
    assign x1 = (b ? kab : kanb) | c; assign x0 = (b & kbna) | c;
`ifdef TG_GW5A
    MUX2_LUT5 m (.I0(x0), .I1(x1), .S0(a), .O(y));
`else
    assign y = a ? x1 : x0;
`endif
endmodule
`endif
