`timescale 1ns/1ns
// tiny-gpu with the raster unit: loads prog.hex (fragment shader) into program memory,
// replays cmds.txt (host register writes and waits), then reads the colour buffer
// back into fb.hex. Command lines: "<addr> <data>" hex register write,
// "w" wait until the scanner is free, "i" wait until everything is idle.
module tb;
    parameter integer MAXCYC = 4000000;
    parameter integer NPIX = 128 * 96;
    parameter integer WR1 = 1;          // 1: one register write a cycle, 0: one every 2 cycles
    reg clk = 0, reset = 1;
    wire done;
    wire p_valid; wire [7:0] p_addr; reg [31:0] p_data;
    wire [3:0] d_rvalid; wire [31:0] d_raddr; wire [3:0] d_wvalid; wire [31:0] d_waddr; wire [63:0] d_wdata;
    reg reg_we = 0; reg [4:0] reg_addr = 0; reg [31:0] reg_wdata = 0;
    wire scan_busy, busy;
    reg [13:0] fb_raddr = 0; wire [15:0] fb_rdata;
    gpu dut (.clk(clk), .reset(reset), .start(1'b0), .done(done),
        .device_control_write_enable(1'b0), .device_control_data(8'd0),
        .program_mem_read_valid(p_valid), .program_mem_read_address(p_addr),
        .program_mem_read_ready(p_valid), .program_mem_read_data(p_data),
        .data_mem_read_valid(d_rvalid), .data_mem_read_address(d_raddr),
        .data_mem_read_ready(d_rvalid), .data_mem_read_data(64'd0),
        .data_mem_write_valid(d_wvalid), .data_mem_write_address(d_waddr),
        .data_mem_write_data(d_wdata), .data_mem_write_ready(d_wvalid),
        .reg_we(reg_we), .reg_addr(reg_addr), .reg_wdata(reg_wdata),
        .raster_scan_busy(scan_busy), .raster_busy(busy),
        .fb_clk(clk), .fb_raddr(fb_raddr), .fb_rdata(fb_rdata));
    reg [31:0] pmem [0:255];
    always #5 clk = ~clk;
    always @* p_data = pmem[p_addr];
    integer f, r, i, cycles, quads, emits, issued, texs;
    reg [8*8-1:0] tok; reg [31:0] a, d;
    always @(posedge clk) if (!reset) begin
        cycles = cycles + 1;
        quads = quads + dut.\cores[0].rast.raster_instance.quad_take ;
        emits = emits + dut.\cores[0].rast.raster_instance.emit_valid ;
        issued = issued + dut.\cores[0].wide.core_instance.issue_fire ;
    end
    task wr(input [4:0] ad, input [31:0] da);
        begin
            @(negedge clk); reg_we = 1; reg_addr = ad; reg_wdata = da;
            if (!WR1) begin @(negedge clk); reg_we = 0; end
        end
    endtask
    initial begin
        cycles = 0; quads = 0; emits = 0; issued = 0;
        for (i = 0; i < 256; i = i + 1) pmem[i] = 0;
        $readmemh("prog.hex", pmem);
        repeat (4) @(posedge clk); #1 reset = 0;
        f = $fopen("cmds.txt", "r");
        while (!$feof(f)) begin
            r = $fscanf(f, "%s", tok);
            if (r == 1) begin
                if (tok != "w" && tok != "i" && tok != "c") ;
                else begin @(negedge clk); reg_we = 0; end
                if (tok == "w") begin
                    while (scan_busy) @(negedge clk);
                end else if (tok == "i") begin
                    while (busy) @(negedge clk);
                end else if (tok == "c") begin
                    r = $fscanf(f, "%d", a);
                    $display("MARK cycle=%0d tag=%0d quads=%0d emits=%0d issued=%0d", cycles, a, quads, emits, issued);
                end else begin
                    r = $sscanf(tok, "%h", a);
                    r = $fscanf(f, "%h", d);
                    wr(a[4:0], d);
                end
            end
            if (cycles > MAXCYC) begin $display("TIMEOUT"); $finish; end
        end
        $fclose(f);
        @(negedge clk); reg_we = 0;
        f = $fopen("fb.hex", "w");
        for (i = 0; i < NPIX; i = i + 1) begin
            @(negedge clk); fb_raddr = i; @(negedge clk); @(posedge clk); #1 $fdisplay(f, "%h", fb_rdata);
        end
        $fclose(f);
        $display("RESULT cycles=%0d quads=%0d emits=%0d issued=%0d", cycles, quads, emits, issued);
        $finish;
    end
endmodule
