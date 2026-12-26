`timescale 1ns/1ns
// Testbench for tiny-gpu with a data memory that answers after LAT cycles.
// Program memory answers at once (as if there were an instruction cache).
// TEST=0: matadd, 8 threads (2 blocks).  TEST=1: 4x4 matmul, 16 threads (4 blocks).
module tb;
    integer LAT  = 0;     // run-time: +LAT=n +TEST=n (one build for every run)
    integer TEST = 0;
    parameter integer MAXCYC = 200000;

    reg clk = 0, reset = 1, start = 0, dcr_we = 0;
    reg [7:0] dcr_data = 0;
    wire done;

`ifndef PCH
`define PCH 1
`endif
`ifdef WIDE
`define DW 16
`define PW 32
`else
`define DW 8
`define PW 16
`endif
    wire [`PCH-1:0]    p_valid;
    wire [8*`PCH-1:0]  p_addr;
    reg  [`PCH-1:0]    p_ready;
    reg  [`PW*`PCH-1:0] p_data;

    wire [3:0]  d_rvalid;
    wire [31:0] d_raddr;
    reg  [3:0]  d_rready;
    reg  [4*`DW-1:0] d_rdata;
    wire [3:0]  d_wvalid;
    wire [31:0] d_waddr;
    wire [4*`DW-1:0] d_wdata;
    reg  [3:0]  d_wready;

    gpu dut (
        .clk(clk), .reset(reset), .start(start), .done(done),
        .device_control_write_enable(dcr_we), .device_control_data(dcr_data),
        .program_mem_read_valid(p_valid), .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_ready), .program_mem_read_data(p_data),
        .data_mem_read_valid(d_rvalid), .data_mem_read_address(d_raddr),
        .data_mem_read_ready(d_rready), .data_mem_read_data(d_rdata),
        .data_mem_write_valid(d_wvalid), .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata), .data_mem_write_ready(d_wready),
        .reg_we(1'b0), .reg_addr(5'd0), .reg_wdata(32'd0), .fb_clk(1'b0), .fb_raddr(14'd0)
    );

    reg [`PW-1:0] pmem [0:255];
    reg [`DW-1:0] dmem [0:255];
    integer rc [0:3];
    integer wc [0:3];
    integer c, i, k, r, col, acc, errors, cycles, busy_r, waits;

    always #5 clk = ~clk;

    always @* begin
        p_ready = p_valid;
        for (c = 0; c < `PCH; c = c + 1) p_data[c*`PW +: `PW] = pmem[p_addr[c*8 +: 8]];
        for (c = 0; c < 4; c = c + 1) begin
            d_rready[c]       = d_rvalid[c] && (rc[c] >= LAT);
            d_rdata[c*`DW +: `DW] = dmem[d_raddr[c*8 +: 8]];
            d_wready[c]       = d_wvalid[c] && (wc[c] >= LAT);
        end
    end

    always @(posedge clk) begin
        for (c = 0; c < 4; c = c + 1) begin
            rc[c] <= (d_rvalid[c] && !d_rready[c]) ? rc[c] + 1 : 0;
            wc[c] <= (d_wvalid[c] && !d_wready[c]) ? wc[c] + 1 : 0;
            if (d_wvalid[c] && d_wready[c]) dmem[d_waddr[c*8 +: 8]] <= d_wdata[c*`DW +: `DW];
        end
    end


`ifdef CORE_STATS
    // Activity of core 0 (single-core builds). NW = warps per core.
    wire [3*`NW-1:0] cst  = dut.\cores[0].multi.core_instance.core_state ;
    wire [`NW-1:0]   busy = dut.\cores[0].multi.core_instance.lsu_busy ;
    wire [2:0]       ast  = dut.\cores[0].multi.core_instance.alu_core_state ;
    integer alu_cycles = 0, stall_cycles = 0, w;
    reg any_wait, all_blocked;
    always @(posedge clk) if (start && !done) begin
        any_wait = 0; all_blocked = 1;
        for (w = 0; w < `NW; w = w + 1) begin
            if (cst[3*w +: 3] == 3'b100 && busy[w]) any_wait = 1;
            else if (cst[3*w +: 3] != 3'b000 && cst[3*w +: 3] != 3'b111) all_blocked = 0;
        end
        if (any_wait && all_blocked) stall_cycles = stall_cycles + 1;
        if (ast == 3'b101) alu_cycles = alu_cycles + 1;
    end
`endif

`ifdef PIPE_STATS
    // Pipelined core 0: issued instructions and cycles where every live warp waits on memory
`ifdef WIDE
    wire          issue = dut.\cores[0].wide.core_instance.issue_fire ;
    wire [`NW-1:0] mbusy = dut.\cores[0].wide.core_instance.mem_busy ;
    wire [`NW-1:0] runw  = dut.\cores[0].wide.core_instance.running ;
`else
    wire          issue = dut.\cores[0].pipe.core_instance.issue_fire ;
    wire [`NW-1:0] mbusy = dut.\cores[0].pipe.core_instance.mem_busy ;
    wire [`NW-1:0] runw  = dut.\cores[0].pipe.core_instance.running ;
`endif
    integer alu_cycles = 0, stall_cycles = 0;
    always @(posedge clk) if (start && !done) begin
        if (issue) alu_cycles = alu_cycles + 1;
        if (runw != 0 && (runw & ~mbusy) == 0) stall_cycles = stall_cycles + 1;
    end
`endif

    initial begin
        if ($value$plusargs("LAT=%d", LAT)) ; if ($value$plusargs("TEST=%d", TEST)) ;
        for (i = 0; i < 256; i = i + 1) begin pmem[i] = 0; dmem[i] = 0; end
        for (c = 0; c < 4; c = c + 1) begin rc[c] = 0; wc[c] = 0; end
`ifdef WIDE
        // 16-bit build: values and sums well above 255
        if (TEST == 0) begin
            $readmemh("matadd_wide.hex", pmem);
            for (i = 0; i < 8; i = i + 1) begin dmem[i] = 1000 + 300 * i; dmem[8 + i] = 500 * i; end
        end else begin
            $readmemh("matmul4_wide.hex", pmem);
            for (i = 0; i < 16; i = i + 1) begin dmem[i] = 10 * (i % 4) + i / 4 + 1; dmem[16 + i] = 7 * (i / 4) + i % 4 + 2; end
        end
`else
        if (TEST == 0) begin
            $readmemh("matadd.hex", pmem);
            for (i = 0; i < 8; i = i + 1) begin dmem[i] = i; dmem[8 + i] = i; end
        end else begin
            $readmemh("matmul4.hex", pmem);
            for (i = 0; i < 16; i = i + 1) begin dmem[i] = (i % 4) + 1; dmem[16 + i] = (i / 4) + 1; end
        end
`endif
        repeat (4) @(posedge clk); #1 reset = 0;
        dcr_we = 1; dcr_data = (TEST == 0) ? 8 : 16;
        @(posedge clk); #1 dcr_we = 0;
        start = 1;
        cycles = 0;
        while (!done && cycles < MAXCYC) begin @(posedge clk); cycles = cycles + 1; end
        #1;
        errors = 0;
        if (TEST == 0) begin
            for (i = 0; i < 8; i = i + 1)
                if (dmem[16 + i] !== ((dmem[i] + dmem[8 + i]) & {`DW{1'b1}})) errors = errors + 1;
        end else begin
            for (r = 0; r < 4; r = r + 1)
                for (col = 0; col < 4; col = col + 1) begin
                    acc = 0;
                    for (k = 0; k < 4; k = k + 1) acc = acc + dmem[r*4 + k] * dmem[16 + k*4 + col];
                    if (dmem[32 + r*4 + col] !== (acc & {`DW{1'b1}})) errors = errors + 1;
                end
        end
`ifdef ANY_STATS
        $display("RESULT test=%0d lat=%0d cycles=%0d errors=%0d done=%0d alu_busy=%0d mem_stall=%0d", TEST, LAT, cycles, errors, done, alu_cycles, stall_cycles);
`else
        $display("RESULT test=%0d lat=%0d cycles=%0d errors=%0d done=%0d", TEST, LAT, cycles, errors, done);
`endif
        $finish;
    end
endmodule
