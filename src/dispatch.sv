`default_nettype none
`timescale 1ns/1ns

// BLOCK DISPATCH
// > The GPU has one dispatch unit at the top level
// > Manages processing of threads and marks kernel execution as done
// > Sends off batches of threads in blocks to be executed by available compute cores
module dispatch #(
    parameter NUM_CORES = 2,
    parameter THREADS_PER_BLOCK = 4,
    parameter BLK = THREADS_PER_BLOCK,         // threads of a block: fewer than a warp has lanes (24 lanes, blocks of 16: launches as for 16 lanes)
    parameter USE = NUM_CORES,                 // blocks go to the first USE cores (warps) only
    parameter PART = 0                         // split: this GPU takes every other block, from block PART on (two_core.sv)
) (
    input wire clk,
    input wire reset,
    input wire start,
    input wire split,
`ifdef TG_BIG
    // sm_rec4: a block uses 4 THREADS_PER_BLOCK slots of the shared memory's ring (dmem_sd.sv: 128 slots, dmem_mb.sv: 1,024), two blocks a step of sm_out, the oldest slot in use.
    // A block waits until none of its slots is in use by a warp (hold is a cycle late)
    input wire [2:0] sm_out,
    input wire sm_rec4,
`endif

    // Kernel Metadata
    input wire [9:0] thread_count,
`ifndef TG_BIG

    // sm_rec4: thread t uses the four slots 4 t .. of the shared memory's ring of 128 (dmem_sd.sv); sm_out: the oldest slot in use, / 32.
    // A block waits until its slots are at most 96 ahead (112: hold is a cycle late), so none of its loads waits for a slot that is still in use
    input wire [2:0] sm_out,
    input wire sm_rec4,
`endif

    // Core States
    input reg [NUM_CORES-1:0] core_done,
    output reg [NUM_CORES-1:0] core_start,
    output reg [NUM_CORES-1:0] core_reset,
    output reg [7:0] core_block_id [NUM_CORES-1:0],
    output reg [$clog2(THREADS_PER_BLOCK):0] core_thread_count [NUM_CORES-1:0],

    // Kernel Execution
    output reg done
);
    // Calculate the total number of blocks based on total threads & threads per block
    reg [7:0] total_blocks;            // (a register: the count is there for some cycles before the start; timing)
    always @(posedge clk) total_blocks <= 8'((thread_count + BLK - 1) / BLK);

    // Keep track of how many blocks have been processed
    reg [7:0] blocks_dispatched; // How many blocks have been sent to cores?
    localparam SB = (NUM_CORES > 1) ? $clog2(NUM_CORES) : 1;
    reg [SB-1:0] slot;             // the core that may get a block in this cycle
    reg [NUM_CORES-1:0] core_busy; // Which cores have a block?
    reg all_out;                   // every block was sent (a cycle late)
    // threads of the last block: 1 .. THREADS_PER_BLOCK
    reg [9:0] rest; always @(posedge clk) rest <= thread_count % 10'(BLK);      // (BLK need not be a power of two; a register as total_blocks)
    wire [$clog2(THREADS_PER_BLOCK):0] last_threads = (rest == 0) ? BLK : rest;
    wire [2:0] ahead = blocks_dispatched[3:1] - sm_out;
    reg hold; always @(posedge clk) hold <= sm_rec4 && ahead > 3'd2;
    reg start_execution; // EDA: Unimportant hack used because of EDA tooling

    always @(posedge clk) begin
        if (reset) begin
            done <= 0;
            blocks_dispatched <= split ? 8'(PART) : 8'd0;
            slot <= '0; core_busy <= '0; all_out <= 1'b0;
            start_execution <= 0;

            for (int i = 0; i < NUM_CORES; i++) begin
                core_start[i] <= 0;
                core_reset[i] <= 1;
                core_block_id[i] <= 0;
                core_thread_count[i] <= BLK;
            end
        end else if (start) begin    
            // EDA: Indirect way to get @(posedge start) without driving from 2 different clocks
            if (!start_execution) begin 
                start_execution <= 1;
                for (int i = 0; i < NUM_CORES; i++) begin
                    core_reset[i] <= 1;
                end
            end

            // If the last block has finished processing, mark this kernel as done executing
            all_out <= blocks_dispatched >= total_blocks;
            if (all_out && !(|core_busy)) done <= 1;

            // One core a cycle (slot): a core reset a cycle or more ago gets the next block. The counts are
            // registers here, so nothing depends on the cores before it in the same cycle (timing).
            slot <= (slot == SB'(USE - 1)) ? '0 : slot + 1'b1;
            if (core_reset[slot] && !hold && !all_out && blocks_dispatched < total_blocks) begin
                core_reset[slot] <= 0;
                core_start[slot] <= 1;
                core_busy[slot] <= 1;
                core_block_id[slot] <= blocks_dispatched;
                core_thread_count[slot] <= (blocks_dispatched + 8'd1 == total_blocks) ? last_threads : BLK;
                blocks_dispatched <= blocks_dispatched + (split ? 8'd2 : 8'd1);
            end

            for (int i = 0; i < NUM_CORES; i++) begin
                if (core_start[i] && core_done[i]) begin
                    // If a core just finished executing it's current block, reset it
                    core_reset[i] <= 1;
                    core_start[i] <= 0;
                    core_busy[i] <= 0;
                end
            end
        end
    end
endmodule