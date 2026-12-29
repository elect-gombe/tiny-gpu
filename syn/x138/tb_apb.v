// ae350_apb.sv against a model of band_host_system's side (io_ready as it pleases, io_q a cycle late): iverilog -g2012 syn/x138/ae350_apb.sv syn/x138/tb_apb.v
`timescale 1ns/1ns
module tb;
    reg clk = 0, reset = 1; always #5 clk = !clk;
    reg psel = 0, penable = 0, pwrite = 0; reg [31:0] paddr = 0, pwdata = 0; wire [31:0] prdata; wire pready;
    wire io_we, io_re; wire [9:0] io_a; wire [31:0] io_d; reg [31:0] io_q; reg io_ready = 0;
    ae350_apb dut (.clk(clk), .reset(reset), .psel(psel), .penable(penable), .pwrite(pwrite), .paddr(paddr), .pwdata(pwdata), .prdata(prdata), .pready(pready),
        .io_we(io_we), .io_re(io_re), .io_a(io_a), .io_d(io_d), .io_q(io_q), .io_ready(io_ready));
    reg [31:0] mem [0:255]; integer writes = 0, taken = 0, bad = 0, i, k;
    always @(posedge clk) begin
        io_ready <= ($random % 3) == 0;
        if (io_we && io_ready) begin mem[io_a[9:2]] <= io_d; writes <= writes + 1; end
        if (io_re && io_ready) begin io_q <= mem[io_a[9:2]]; taken <= taken + 1; end else io_q <= 32'hdeadbeef;
    end
    task access(input w, input [9:0] a, input [31:0] d, output [31:0] q);
        begin
            @(negedge clk) psel = 1; penable = 0; pwrite = w; paddr = 32'hF0600000 + a; pwdata = d;
            @(negedge clk) penable = 1;
            #4; while (!pready) begin @(negedge clk); #4; end
            q = prdata; @(negedge clk) psel = 0; penable = 0;
        end
    endtask
    reg [31:0] q; integer reads = 0;
    initial begin
        repeat (3) @(negedge clk); reset = 0;
        for (i = 0; i < 256; i = i + 1) access(1, i * 4, i * 32'h01010101 ^ 32'h5a, q);
        for (k = 0; k < 2000; k = k + 1) begin
            i = {$random} % 256; access(0, i * 4, 0, q); reads = reads + 1;
            if (q !== (i * 32'h01010101 ^ 32'h5a)) bad = bad + 1;
        end
        $display("writes %0d reads %0d taken %0d wrong %0d", writes, reads, taken, bad);
        if (writes != 256 || taken != reads || bad != 0) $display("FAIL"); else $display("PASS");
        $finish;
    end
    initial begin #2000000 $display("FAIL timeout"); $finish; end
endmodule
