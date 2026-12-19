`default_nettype none
`timescale 1ns/1ns

// PIPELINED COMPUTE CORE, WIDE VARIANT: 16-bit data, 32 registers, 32-bit instructions
// > Same pipeline as core_pipe.sv. Differences:
//     - registers and data words are DATA_BITS (16) wide
//     - 32 registers per thread: R0..R28 general, R29 %blockIdx, R30 %blockDim, R31 %threadIdx
//     - register files live in LUT RAM (regfile_lutram.sv), one per thread per warp
//     - instructions are 32 bits: op[31:28] rd[27:23] rs[22:18] rt[17:13];
//       CONST: imm16[15:0]; BRnzp: nzp[27:25] target[7:0]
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
    parameter ICACHE_LINES = 64,   // one instruction per line, direct-mapped
    parameter HAS_DIV = 1          // 0: drop the single-cycle divider (DIV returns 0)
) (
    input wire clk,
    input wire reset,
    input wire [WARPS-1:0] warp_reset,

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
    input wire [WARPS*THREADS_PER_BLOCK-1:0] data_mem_read_ready,
    input wire [DATA_MEM_DATA_BITS-1:0] data_mem_read_data [WARPS*THREADS_PER_BLOCK-1:0],
    output wire [WARPS*THREADS_PER_BLOCK-1:0] data_mem_write_valid,
    output wire [DATA_MEM_ADDR_BITS-1:0] data_mem_write_address [WARPS*THREADS_PER_BLOCK-1:0],
    output wire [DATA_MEM_DATA_BITS-1:0] data_mem_write_data [WARPS*THREADS_PER_BLOCK-1:0],
    input wire [WARPS*THREADS_PER_BLOCK-1:0] data_mem_write_ready
);
    localparam T = THREADS_PER_BLOCK;
    localparam NL = WARPS * T;
    localparam WB = (WARPS > 1) ? $clog2(WARPS) : 1;
    localparam D = DATA_MEM_DATA_BITS;
    localparam IW = PROGRAM_MEM_DATA_BITS;

    localparam OP_NOP = 4'b0000, OP_BR = 4'b0001, OP_CMP = 4'b0010, OP_ADD = 4'b0011,
               OP_SUB = 4'b0100, OP_MUL = 4'b0101, OP_DIV = 4'b0110, OP_LDR = 4'b0111,
               OP_STR = 4'b1000, OP_CONST = 4'b1001, OP_RET = 4'b1111;

    // ------------------------------------------------------------------
    // Per-warp architectural state
    // ------------------------------------------------------------------
    reg [7:0] pc [WARPS-1:0];          // next instruction to issue
    reg [2:0] nzp [WARPS-1:0];
    reg [WARPS-1:0] inflight;          // an instruction of this warp is in the pipe or at the LSUs
    reg [WARPS-1:0] retiring;          // RET issued: stop fetching

    // Register files: R0..R28 in LUT RAM (one per thread per warp), R29-R31 are ids
    wire [D-1:0] rf_rs [NL-1:0];
    wire [D-1:0] rf_rt [NL-1:0];

    // Instruction buffer and fetcher, one per warp
    reg [IW-1:0] ibuf [WARPS-1:0];
    reg [7:0]  ibuf_pc [WARPS-1:0];
    reg [WARPS-1:0] ibuf_valid;
    reg [WARPS-1:0] fetching;
    reg [7:0]  fetch_pc [WARPS-1:0];
    reg [WARPS-1:0] pf_valid;                       // per-warp fetchers (ICACHE=0)
    reg [7:0] pf_addr [WARPS-1:0];
    wire [7:0] next_target [WARPS-1:0];            // PC this warp wants after this cycle's write-backs

    wire [WARPS-1:0] running;
    wire [7:0] fetch_target [WARPS-1:0];
    wire [WARPS-1:0] can_issue;

    genvar gw, gl;

    // ------------------------------------------------------------------
    // ISSUE: round-robin over warps that can issue
    // ------------------------------------------------------------------
    reg [WB-1:0] last_issue;
    reg issue_fire;
    reg [WB-1:0] issue_w;
    always @(*) begin
        issue_fire = 1'b0;
        issue_w = last_issue;
        for (int k = 1; k <= WARPS; k = k + 1) begin
            automatic int w = (last_issue + k) % WARPS;
            if (can_issue[w] && !issue_fire) begin
                issue_fire = 1'b1;
                issue_w = w[WB-1:0];
            end
        end
    end

    // Pipeline registers
    reg s1_valid; reg [WB-1:0] s1_w; reg [IW-1:0] s1_ins; reg [7:0] s1_pc;
    reg s2_valid; reg [WB-1:0] s2_w; reg [IW-1:0] s2_ins; reg [7:0] s2_pc;
    reg [D-1:0] s2_rs [T-1:0];
    reg [D-1:0] s2_rt [T-1:0];
    reg s3_valid; reg [WB-1:0] s3_w; reg [4:0] s3_rd; reg s3_we; reg s3_nzp_we; reg s3_ret;
    reg [D-1:0] s3_val [T-1:0];
    reg [7:0] s3_next_pc;

    // Memory-op state per warp (LSU side)
    reg [WARPS-1:0] mem_busy;          // waiting for LSUs
    reg [WARPS-1:0] mem_rd_en, mem_wr_en;
    reg [WARPS-1:0] mem_kick;          // one-cycle "REQUEST" pulse to the LSUs
    reg [WARPS-1:0] mem_release;       // one-cycle "UPDATE" pulse to return LSUs to IDLE
    reg [4:0] mem_rd [WARPS-1:0];
    reg [D-1:0] mem_addr [NL-1:0];
    reg [D-1:0] mem_data [NL-1:0];
    wire [1:0] lsu_state [NL-1:0];
    wire [D-1:0] lsu_out [NL-1:0];
    wire [WARPS-1:0] mem_complete;

    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wstate
            assign running[gw] = start[gw] && !done[gw];
            assign fetch_target[gw] = inflight[gw] ? pc[gw] + 8'd1 : pc[gw];
            assign can_issue[gw] = running[gw] && !inflight[gw] && ibuf_valid[gw] && (ibuf_pc[gw] == pc[gw]);
            assign next_target[gw] = (s3_valid && s3_w == gw) ? s3_next_pc :
                                     mem_complete[gw] ? pc[gw] + 8'd1 : fetch_target[gw];
        end
    endgenerate

    // ------------------------------------------------------------------
    // LSUs (reuse lsu.sv; drive its core_state with REQUEST / UPDATE pulses)
    // ------------------------------------------------------------------
    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wlsu
            wire [T-1:0] lane_done;
            assign mem_complete[gw] = mem_busy[gw] && !mem_kick[gw] && (&lane_done);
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
    endgenerate

    // ------------------------------------------------------------------
    // READ stage helpers: R29..R31 are ids, the rest come from the LUT RAMs
    // ------------------------------------------------------------------
    function automatic [D-1:0] special(input [WB-1:0] w, input integer lane, input [4:0] r);
        if (r == 5'd29) special = block_id[w];
        else if (r == 5'd30) special = T;
        else special = lane;
    endfunction

    // ------------------------------------------------------------------
    // EXEC stage: lane ALUs (same arithmetic as alu.sv)
    // ------------------------------------------------------------------
    wire [3:0] s2_op = s2_ins[31:28];
    reg [D-1:0] alu [T-1:0];
    always @(*) begin
        for (int l = 0; l < T; l = l + 1) begin
            case (s2_op)
                OP_CMP:   alu[l] = {{(D-3){1'b0}}, (s2_rs[l] - s2_rt[l] > 0), (s2_rs[l] - s2_rt[l] == 0), (s2_rs[l] - s2_rt[l] < 0)};
                OP_ADD:   alu[l] = s2_rs[l] + s2_rt[l];
                OP_SUB:   alu[l] = s2_rs[l] - s2_rt[l];
                OP_MUL:   alu[l] = s2_rs[l] * s2_rt[l];
                OP_DIV:   alu[l] = HAS_DIV ? s2_rs[l] / s2_rt[l] : {D{1'b0}};
                OP_CONST: alu[l] = s2_ins[15:0];
                default:  alu[l] = {D{1'b0}};
            endcase
        end
    end
    wire s2_taken = (s2_op == OP_BR) && ((nzp[s2_w] & s2_ins[27:25]) != 3'b000);
    wire s2_is_mem = (s2_op == OP_LDR) || (s2_op == OP_STR);

    // ------------------------------------------------------------------
    // Sequential logic
    // ------------------------------------------------------------------
    always @(posedge clk) begin
        if (reset) begin
            last_issue <= WARPS - 1;
            s1_valid <= 1'b0;
            s2_valid <= 1'b0;
            s3_valid <= 1'b0;
        end else begin
            // ---- ISSUE -> READ
            s1_valid <= issue_fire;
            if (issue_fire) begin
                last_issue <= issue_w;
                s1_w <= issue_w;
                s1_ins <= ibuf[issue_w];
                s1_pc <= pc[issue_w];
            end

            // ---- READ -> EXEC
            s2_valid <= s1_valid;
            s2_w <= s1_w;
            s2_ins <= s1_ins;
            s2_pc <= s1_pc;
            for (int l = 0; l < T; l = l + 1) begin
                s2_rs[l] <= (s1_ins[22:18] >= 5'd29) ? special(s1_w, l, s1_ins[22:18]) : rf_rs[s1_w * T + l];
                s2_rt[l] <= (s1_ins[17:13] >= 5'd29) ? special(s1_w, l, s1_ins[17:13]) : rf_rt[s1_w * T + l];
            end

            // ---- EXEC -> WB (memory ops go to the LSUs instead)
            s3_valid <= s2_valid && !s2_is_mem;
            s3_w <= s2_w;
            s3_rd <= s2_ins[27:23];
            s3_we <= (s2_op == OP_ADD) || (s2_op == OP_SUB) || (s2_op == OP_MUL) ||
                     (s2_op == OP_DIV) || (s2_op == OP_CONST);
            s3_nzp_we <= (s2_op == OP_CMP);
            s3_ret <= (s2_op == OP_RET);
            s3_next_pc <= s2_taken ? s2_ins[7:0] : s2_pc + 8'd1;
            for (int l = 0; l < T; l = l + 1) s3_val[l] <= alu[l];
        end
    end

    // ------------------------------------------------------------------
    // Shared instruction cache (ICACHE = 1)
    // ------------------------------------------------------------------
    localparam IB = $clog2(ICACHE_LINES);
    localparam TB = 8 - IB;

    wire [WARPS-1:0] ic_want;
    reg  ic_req;
    reg  [WB-1:0] ic_w;
    reg  [WB-1:0] ic_last;
    reg  [WARPS-1:0] ic_release;
    reg  [WARPS-1:0] ic_deliver;
    reg  [IW-1:0] ic_word;
    reg  [7:0]  ic_word_pc;

    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : icw
            assign ic_want[gw] = running[gw] && !retiring[gw] && !ibuf_valid[gw] && !fetching[gw];
        end
    endgenerate

    // one lookup per cycle, round-robin between warps that need a word
    always @(*) begin
        ic_req = 1'b0;
        ic_w = ic_last;
        for (int k = 1; k <= WARPS; k = k + 1) begin
            automatic int w = (ic_last + k) % WARPS;
            if (ICACHE && ic_want[w] && !ic_req) begin
                ic_req = 1'b1;
                ic_w = w[WB-1:0];
            end
        end
    end
    wire [7:0] ic_pc = fetch_target[ic_w];

    // storage: {tag, instruction} per line, read one cycle after the request
    reg [TB+IW-1:0] ic_mem [0:ICACHE_LINES-1];
    reg [ICACHE_LINES-1:0] ic_valid;
    reg [TB+IW-1:0] ic_rdata;
    reg ic_rvalid;

    // lookup stage
    reg lk_valid;
    reg [WB-1:0] lk_w;
    reg [7:0] lk_pc;
    wire lk_hit = lk_valid && ic_rvalid && (ic_rdata[TB+IW-1:IW] == lk_pc[7:IB]);

    // refill (one miss at a time)
    reg miss_busy;
    reg [WB-1:0] miss_w;
    reg [7:0] miss_pc;
    reg miss_valid;
    wire fill_done = miss_busy && program_mem_read_ready[0];

    always @(posedge clk) begin
        if (ic_req) ic_rdata <= ic_mem[ic_pc[IB-1:0]];
        if (fill_done) ic_mem[miss_pc[IB-1:0]] <= {miss_pc[7:IB], program_mem_read_data[0]};
    end

    always @(*) begin
        ic_release = {WARPS{1'b0}};
        ic_deliver = {WARPS{1'b0}};
        ic_word = ic_rdata[IW-1:0];
        ic_word_pc = lk_pc;
        if (lk_valid) begin
            // a hit ends the lookup; a miss either starts the refill or retries later
            if (lk_hit) begin
                ic_release[lk_w] = 1'b1;
                ic_deliver[lk_w] = (lk_pc == next_target[lk_w]);
            end else if (miss_busy || program_mem_read_ready[0]) begin
                ic_release[lk_w] = 1'b1;
            end
        end
        if (fill_done) begin
            ic_release[miss_w] = 1'b1;
            ic_deliver[miss_w] = (miss_pc == next_target[miss_w]);
            ic_word = program_mem_read_data[0];
            ic_word_pc = miss_pc;
        end
    end

    always @(posedge clk) begin
        if (reset || !ICACHE) begin
            ic_last <= WARPS - 1;
            ic_valid <= {ICACHE_LINES{1'b0}};
            ic_rvalid <= 1'b0;
            lk_valid <= 1'b0;
            miss_busy <= 1'b0;
            miss_valid <= 1'b0;
            miss_w <= 0;
            miss_pc <= 8'd0;
        end else begin
            lk_valid <= ic_req;
            if (ic_req) begin
                ic_last <= ic_w;
                lk_w <= ic_w;
                lk_pc <= ic_pc;
                ic_rvalid <= ic_valid[ic_pc[IB-1:0]];
            end
            if (lk_valid && !lk_hit && !miss_busy && !program_mem_read_ready[0]) begin
                miss_busy <= 1'b1;
                miss_valid <= 1'b1;
                miss_w <= lk_w;
                miss_pc <= lk_pc;
            end
            if (fill_done) begin
                miss_busy <= 1'b0;
                miss_valid <= 1'b0;
                ic_valid[miss_pc[IB-1:0]] <= 1'b1;
            end
        end
    end

    // program ports: per-warp fetchers, or the refill unit on port 0
    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : pports
            if (ICACHE) begin : ic
                assign program_mem_read_valid[gw] = (gw == 0) ? miss_valid : 1'b0;
                assign program_mem_read_address[gw] = (gw == 0) ? miss_pc : 8'd0;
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
    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wrf
            wire wb_hit = s3_valid && (s3_w == gw) && s3_we && (s3_rd < 5'd29);
            wire ld_hit = mem_complete[gw] && mem_rd_en[gw] && (mem_rd[gw] < 5'd29);
            for (gl = 0; gl < T; gl = gl + 1) begin : lane
                localparam L = gw * T + gl;
                regfile_lutram #(.WIDTH(D), .DEPTH(32)) rf_instance (
                    .clk(clk),
                    .we((wb_hit || ld_hit) && (gl < thread_count[gw])),
                    .wa(ld_hit ? mem_rd[gw] : s3_rd),
                    .wd(ld_hit ? lsu_out[L] : s3_val[gl]),
                    .ra1(s1_ins[22:18]),
                    .rd1(rf_rs[L]),
                    .ra2(s1_ins[17:13]),
                    .rd2(rf_rt[L])
                );
            end
        end
    endgenerate

    // Per-warp state, fetch, memory ops and write-back
    generate
        for (gw = 0; gw < WARPS; gw = gw + 1) begin : wseq
            always @(posedge clk) begin
                if (warp_reset[gw]) begin
                    pc[gw] <= 8'd0;
                    nzp[gw] <= 3'b000;
                    inflight[gw] <= 1'b0;
                    retiring[gw] <= 1'b0;
                    done[gw] <= 1'b0;
                    ibuf_valid[gw] <= 1'b0;
                    ibuf[gw] <= {IW{1'b0}};
                    ibuf_pc[gw] <= 8'd0;
                    fetching[gw] <= 1'b0;
                    fetch_pc[gw] <= 8'd0;
                    pf_valid[gw] <= 1'b0;
                    pf_addr[gw] <= 8'd0;
                    mem_busy[gw] <= 1'b0;
                    mem_rd_en[gw] <= 1'b0;
                    mem_wr_en[gw] <= 1'b0;
                    mem_kick[gw] <= 1'b0;
                    mem_release[gw] <= 1'b0;
                    mem_rd[gw] <= 5'd0;
                end else begin
                    // drop a buffered word that no longer matches the PC
                    if (ibuf_valid[gw] && !inflight[gw] && ibuf_pc[gw] != pc[gw]) ibuf_valid[gw] <= 1'b0;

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
                                ibuf[gw] <= program_mem_read_data[gw];
                                ibuf_pc[gw] <= fetch_pc[gw];
                                ibuf_valid[gw] <= 1'b1;
                            end
                        end
                    end else begin
                        // ---- instruction cache side (ICACHE = 1)
                        if (ic_req && ic_w == gw) fetching[gw] <= 1'b1;
                        if (ic_release[gw]) fetching[gw] <= 1'b0;
                        if (ic_deliver[gw]) begin
                            ibuf[gw] <= ic_word;
                            ibuf_pc[gw] <= ic_word_pc;
                            ibuf_valid[gw] <= 1'b1;
                        end
                    end

                    // ---- issue
                    if (issue_fire && issue_w == gw) begin
                        inflight[gw] <= 1'b1;
                        ibuf_valid[gw] <= 1'b0;
                        if (ibuf[gw][31:28] == OP_RET) retiring[gw] <= 1'b1;
                    end

                    // ---- EXEC hands a memory op to the LSUs
                    mem_kick[gw] <= 1'b0;
                    if (s2_valid && s2_w == gw && s2_is_mem) begin
                        mem_busy[gw] <= 1'b1;
                        mem_kick[gw] <= 1'b1;
                        mem_rd_en[gw] <= (s2_op == OP_LDR);
                        mem_wr_en[gw] <= (s2_op == OP_STR);
                        mem_rd[gw] <= s2_ins[27:23];
                        for (int l = 0; l < T; l = l + 1) begin
                            mem_addr[gw * T + l] <= s2_rs[l];
                            mem_data[gw * T + l] <= s2_rt[l];
                        end
                    end

                    // ---- memory op finished: write back, release LSUs
                    mem_release[gw] <= 1'b0;
                    if (mem_complete[gw]) begin
                        mem_busy[gw] <= 1'b0;
                        mem_release[gw] <= 1'b1;
                        inflight[gw] <= 1'b0;
                        pc[gw] <= pc[gw] + 8'd1;
                    end
                    if (mem_release[gw]) begin
                        mem_rd_en[gw] <= 1'b0;
                        mem_wr_en[gw] <= 1'b0;
                    end

                    // ---- WB
                    if (s3_valid && s3_w == gw) begin
                        inflight[gw] <= 1'b0;
                        pc[gw] <= s3_next_pc;
                        if (s3_ret) done[gw] <= 1'b1;
                        if (s3_nzp_we) nzp[gw] <= s3_val[0][2:0];
                    end
                end
            end
        end
    endgenerate
endmodule
