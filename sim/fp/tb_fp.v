`timescale 1ns/1ns
// tiny-gpu (wide core: 16-bit data, 32-bit instructions) with FP lanes: runs prog.hex on 16 threads (4 blocks of 4),
// data memory (256 x 16 bit, from mem.hex) answers after LAT cycles. Dumps memory to dump.txt.
module tb;
    integer LAT = 0;   // run-time: +LAT=n (one build for every latency)
    parameter integer MAXCYC = 100000;
    reg clk = 0, reset = 1, start = 0, dcr_we = 0;
    reg [7:0] dcr_data = 0;
    wire done;
    wire p_valid; wire [7:0] p_addr; reg p_ready; reg [31:0] p_data;
    wire [3:0] d_rvalid; wire [31:0] d_raddr; reg [3:0] d_rready; reg [63:0] d_rdata;
    wire [3:0] d_wvalid; wire [31:0] d_waddr; wire [63:0] d_wdata; reg [3:0] d_wready;
    gpu dut (.clk(clk), .reset(reset), .start(start), .done(done),
        .device_control_write_enable(dcr_we), .device_control_data(dcr_data),
        .program_mem_read_valid(p_valid), .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_ready), .program_mem_read_data(p_data),
        .data_mem_read_valid(d_rvalid), .data_mem_read_address(d_raddr),
        .data_mem_read_ready(d_rready), .data_mem_read_data(d_rdata),
        .data_mem_write_valid(d_wvalid), .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata), .data_mem_write_ready(d_wready),
        .reg_we(1'b0), .reg_addr(5'd0), .reg_wdata(32'd0), .fb_clk(1'b0), .fb_raddr(14'd0));
    reg [31:0] pmem [0:255];
    reg [15:0] dmem [0:255];
    integer rc [0:3]; integer wc [0:3];
    integer c, i, f, cycles, issued, fpops;
    always #5 clk = ~clk;
    always @* begin
        p_ready = p_valid; p_data = pmem[p_addr];
        for (c = 0; c < 4; c = c + 1) begin
            d_rready[c] = d_rvalid[c] && (rc[c] >= LAT);
            d_rdata[c*16 +: 16] = dmem[d_raddr[c*8 +: 8]];
            d_wready[c] = d_wvalid[c] && (wc[c] >= LAT);
        end
    end
    always @(posedge clk) for (c = 0; c < 4; c = c + 1) begin
        rc[c] <= (d_rvalid[c] && !d_rready[c]) ? rc[c] + 1 : 0;
        wc[c] <= (d_wvalid[c] && !d_wready[c]) ? wc[c] + 1 : 0;
        if (d_wvalid[c] && d_wready[c]) dmem[d_waddr[c*8 +: 8]] <= d_wdata[c*16 +: 16];
    end
`ifdef STATS
    wire iss = dut.\cores[0].wide.core_instance.issue_fire ;
    wire fps = dut.\cores[0].wide.core_instance.fpu.fp_exec_instance.start ;
    integer last_fp = -100;
    always @(posedge clk) if (start && !done) begin
        issued = issued + iss; fpops = fpops + fps;
        if (fps && cycles - last_fp < `FPP) $display("ERROR fp starts %0d cycles apart", cycles - last_fp);
        if (fps) last_fp = cycles;
    end
`endif
    initial begin
        if ($value$plusargs("LAT=%d", LAT)) ;
        issued = 0; fpops = 0;
        for (i = 0; i < 256; i = i + 1) begin pmem[i] = 0; dmem[i] = 0; end
        for (c = 0; c < 4; c = c + 1) begin rc[c] = 0; wc[c] = 0; end
        $readmemh("prog.hex", pmem);
        $readmemh("mem.hex", dmem);
        repeat (4) @(posedge clk); #1 reset = 0;
        dcr_we = 1; dcr_data = 16;
        @(posedge clk); #1 dcr_we = 0;
        start = 1; cycles = 0;
        while (!done && cycles < MAXCYC) begin @(posedge clk); cycles = cycles + 1; end
        #1;
        f = $fopen("dump.txt", "w");
        for (i = 0; i < 256; i = i + 1) $fdisplay(f, "%h", dmem[i]);
        $fclose(f);
        $display("RESULT lat=%0d cycles=%0d done=%0d issued=%0d fp_instr=%0d", LAT, cycles, done, issued, fpops);
        $finish;
    end
endmodule
