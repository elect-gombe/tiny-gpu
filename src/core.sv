`default_nettype none
`timescale 1ns/1ns

// COMPUTE CORE
// > Holds WARPS blocks at once. Each block runs as one warp of THREADS_PER_BLOCK threads.
// > Each warp has its own scheduler, fetcher, decoder, PCs, register files and LSUs,
//   so one warp can keep going while another waits on memory.
// > The ALUs are shared: one per thread lane. Only one warp may be in EXECUTE in a
//   given cycle; a small round-robin arbiter picks it.
// > With WARPS = 1 the core behaves exactly like the original tiny-gpu core.
module core #(
    parameter DATA_MEM_ADDR_BITS = 8,
    parameter DATA_MEM_DATA_BITS = 8,
    parameter PROGRAM_MEM_ADDR_BITS = 8,
    parameter PROGRAM_MEM_DATA_BITS = 16,
    parameter THREADS_PER_BLOCK = 4,
    parameter WARPS = 1
) (
    input wire clk,
    input wire reset,                         // Core-wide reset (shared ALUs, arbiter)
    input wire [WARPS-1:0] warp_reset,        // Per-warp reset from the dispatcher

    // Kernel Execution (one per warp slot)
    input wire [WARPS-1:0] start,
    output wire [WARPS-1:0] done,

    // Block Metadata (one per warp slot)
    input wire [7:0] block_id [WARPS-1:0],
    input wire [$clog2(THREADS_PER_BLOCK):0] thread_count [WARPS-1:0],

    // Program Memory (one fetcher per warp)
    output wire [WARPS-1:0] program_mem_read_valid,
    output wire [PROGRAM_MEM_ADDR_BITS-1:0] program_mem_read_address [WARPS-1:0],
    input wire [WARPS-1:0] program_mem_read_ready,
    input wire [PROGRAM_MEM_DATA_BITS-1:0] program_mem_read_data [WARPS-1:0],

    // Data Memory (one LSU per thread per warp; index = warp * THREADS_PER_BLOCK + thread)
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
    localparam NL = WARPS * THREADS_PER_BLOCK;
    localparam WB = (WARPS > 1) ? $clog2(WARPS) : 1;
    localparam EXECUTE = 3'b101;

    // Per-warp state
    wire [2:0] core_state [WARPS-1:0];
    wire [2:0] fetcher_state [WARPS-1:0];
    wire [15:0] instruction [WARPS-1:0];
    wire [7:0] current_pc [WARPS-1:0];

    // Per-warp decoded instruction
    wire [3:0] decoded_rd_address [WARPS-1:0];
    wire [3:0] decoded_rs_address [WARPS-1:0];
    wire [3:0] decoded_rt_address [WARPS-1:0];
    wire [2:0] decoded_nzp [WARPS-1:0];
    wire [7:0] decoded_immediate [WARPS-1:0];
    wire [WARPS-1:0] decoded_reg_write_enable;
    wire [WARPS-1:0] decoded_mem_read_enable;
    wire [WARPS-1:0] decoded_mem_write_enable;
    wire [WARPS-1:0] decoded_nzp_write_enable;
    wire [1:0] decoded_reg_input_mux [WARPS-1:0];
    wire [1:0] decoded_alu_arithmetic_mux [WARPS-1:0];
    wire [WARPS-1:0] decoded_alu_output_mux;
    wire [WARPS-1:0] decoded_pc_mux;
    wire [WARPS-1:0] decoded_ret;

    // Per-thread (per warp) signals
    wire [7:0] next_pc [NL-1:0];
    wire [7:0] rs [NL-1:0];
    wire [7:0] rt [NL-1:0];
    wire [1:0] lsu_state [NL-1:0];
    wire [7:0] lsu_out [NL-1:0];

    // Shared ALU outputs, one per thread lane
    wire [7:0] alu_out [T-1:0];

    // ---------------------------------------------------------------
    // EXECUTE arbiter: a warp asks once its LSUs are idle in WAIT.
    // One grant per cycle, round-robin. exec_warp remembers who owns the
    // ALUs during the following EXECUTE cycle.
    // ---------------------------------------------------------------
    wire [WARPS-1:0] lsu_busy;
    wire [WARPS-1:0] exec_req;
    reg  [WARPS-1:0] exec_grant;
    reg  [WB-1:0] grant_index;
    reg  [WB-1:0] last_grant;
    reg  [WB-1:0] exec_warp;

    always @(*) begin
        exec_grant = {WARPS{1'b0}};
        grant_index = last_grant;
        for (int k = 1; k <= WARPS; k = k + 1) begin
            automatic int w = (last_grant + k) % WARPS;
            if (exec_req[w] && exec_grant == {WARPS{1'b0}}) begin
                exec_grant[w] = 1'b1;
                grant_index = w[WB-1:0];
            end
        end
    end

    always @(posedge clk) begin
        if (reset) begin
            last_grant <= WARPS - 1;
            exec_warp <= 0;
        end else if (exec_grant != {WARPS{1'b0}}) begin
            last_grant <= grant_index;
            exec_warp <= grant_index;
        end
    end

    // ALU control comes from whichever warp is executing this cycle
    wire [2:0] alu_core_state = (core_state[exec_warp] == EXECUTE) ? EXECUTE : 3'b000;

    genvar w, i;
    generate
        // ---------------- Per-warp front end ----------------
        for (w = 0; w < WARPS; w = w + 1) begin : warps
            wire [T-1:0] lsu_active;

            fetcher #(
                .PROGRAM_MEM_ADDR_BITS(PROGRAM_MEM_ADDR_BITS),
                .PROGRAM_MEM_DATA_BITS(PROGRAM_MEM_DATA_BITS)
            ) fetcher_instance (
                .clk(clk),
                .reset(warp_reset[w]),
                .core_state(core_state[w]),
                .current_pc(current_pc[w]),
                .mem_read_valid(program_mem_read_valid[w]),
                .mem_read_address(program_mem_read_address[w]),
                .mem_read_ready(program_mem_read_ready[w]),
                .mem_read_data(program_mem_read_data[w]),
                .fetcher_state(fetcher_state[w]),
                .instruction(instruction[w])
            );

            decoder decoder_instance (
                .clk(clk),
                .reset(warp_reset[w]),
                .core_state(core_state[w]),
                .instruction(instruction[w]),
                .decoded_rd_address(decoded_rd_address[w]),
                .decoded_rs_address(decoded_rs_address[w]),
                .decoded_rt_address(decoded_rt_address[w]),
                .decoded_nzp(decoded_nzp[w]),
                .decoded_immediate(decoded_immediate[w]),
                .decoded_reg_write_enable(decoded_reg_write_enable[w]),
                .decoded_mem_read_enable(decoded_mem_read_enable[w]),
                .decoded_mem_write_enable(decoded_mem_write_enable[w]),
                .decoded_nzp_write_enable(decoded_nzp_write_enable[w]),
                .decoded_reg_input_mux(decoded_reg_input_mux[w]),
                .decoded_alu_arithmetic_mux(decoded_alu_arithmetic_mux[w]),
                .decoded_alu_output_mux(decoded_alu_output_mux[w]),
                .decoded_pc_mux(decoded_pc_mux[w]),
                .decoded_ret(decoded_ret[w])
            );

            scheduler scheduler_instance (
                .clk(clk),
                .reset(warp_reset[w]),
                .start(start[w]),
                .fetcher_state(fetcher_state[w]),
                .core_state(core_state[w]),
                .decoded_mem_read_enable(decoded_mem_read_enable[w]),
                .decoded_mem_write_enable(decoded_mem_write_enable[w]),
                .decoded_ret(decoded_ret[w]),
                .lsu_busy(lsu_busy[w]),
                .exec_grant(exec_grant[w]),
                .current_pc(current_pc[w]),
                .next_pc(next_pc[w * T + T - 1]),
                .done(done[w])
            );

            assign lsu_busy[w] = |lsu_active;
            assign exec_req[w] = (core_state[w] == 3'b100) && !lsu_busy[w];

            // ---------------- Per-thread state of this warp ----------------
            for (i = 0; i < T; i = i + 1) begin : threads
                localparam L = w * T + i;

                assign lsu_active[i] = (lsu_state[L] == 2'b01) || (lsu_state[L] == 2'b10);

                lsu lsu_instance (
                    .clk(clk),
                    .reset(warp_reset[w]),
                    .enable(i < thread_count[w]),
                    .core_state(core_state[w]),
                    .decoded_mem_read_enable(decoded_mem_read_enable[w]),
                    .decoded_mem_write_enable(decoded_mem_write_enable[w]),
                    .mem_read_valid(data_mem_read_valid[L]),
                    .mem_read_address(data_mem_read_address[L]),
                    .mem_read_ready(data_mem_read_ready[L]),
                    .mem_read_data(data_mem_read_data[L]),
                    .mem_write_valid(data_mem_write_valid[L]),
                    .mem_write_address(data_mem_write_address[L]),
                    .mem_write_data(data_mem_write_data[L]),
                    .mem_write_ready(data_mem_write_ready[L]),
                    .rs(rs[L]),
                    .rt(rt[L]),
                    .lsu_state(lsu_state[L]),
                    .lsu_out(lsu_out[L])
                );

                registers #(
                    .THREADS_PER_BLOCK(THREADS_PER_BLOCK),
                    .THREAD_ID(i),
                    .DATA_BITS(DATA_MEM_DATA_BITS)
                ) register_instance (
                    .clk(clk),
                    .reset(warp_reset[w]),
                    .enable(i < thread_count[w]),
                    .block_id(block_id[w]),
                    .core_state(core_state[w]),
                    .decoded_reg_write_enable(decoded_reg_write_enable[w]),
                    .decoded_reg_input_mux(decoded_reg_input_mux[w]),
                    .decoded_rd_address(decoded_rd_address[w]),
                    .decoded_rs_address(decoded_rs_address[w]),
                    .decoded_rt_address(decoded_rt_address[w]),
                    .decoded_immediate(decoded_immediate[w]),
                    .alu_out(alu_out[i]),   // shared lane ALU; valid in this warp's UPDATE cycle
                    .lsu_out(lsu_out[L]),
                    .rs(rs[L]),
                    .rt(rt[L])
                );

                pc #(
                    .DATA_MEM_DATA_BITS(DATA_MEM_DATA_BITS),
                    .PROGRAM_MEM_ADDR_BITS(PROGRAM_MEM_ADDR_BITS)
                ) pc_instance (
                    .clk(clk),
                    .reset(warp_reset[w]),
                    .enable(i < thread_count[w]),
                    .core_state(core_state[w]),
                    .decoded_nzp(decoded_nzp[w]),
                    .decoded_immediate(decoded_immediate[w]),
                    .decoded_nzp_write_enable(decoded_nzp_write_enable[w]),
                    .decoded_pc_mux(decoded_pc_mux[w]),
                    .alu_out(alu_out[i]),
                    .current_pc(current_pc[w]),
                    .next_pc(next_pc[L])
                );
            end
        end

        // ---------------- Shared ALUs, one per thread lane ----------------
        for (i = 0; i < T; i = i + 1) begin : lanes
            alu alu_instance (
                .clk(clk),
                .reset(reset),
                .enable(i < thread_count[exec_warp]),
                .core_state(alu_core_state),
                .decoded_alu_arithmetic_mux(decoded_alu_arithmetic_mux[exec_warp]),
                .decoded_alu_output_mux(decoded_alu_output_mux[exec_warp]),
                .rs(rs[exec_warp * T + i]),
                .rt(rt[exec_warp * T + i]),
                .alu_out(alu_out[i])
            );
        end
    endgenerate
endmodule
