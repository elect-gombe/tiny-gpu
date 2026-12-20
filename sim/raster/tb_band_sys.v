`timescale 1ns/1ps
// syn/band_system.sv as built for the board (command player, boot ROM, SDRAM at twice the GPU
// clock, scan-out idle), against the SDRAM model: press start, wait until the player stops, then
// read the frame back from the model into fb.hex.
module tb;
    parameter integer NPIX = 320 * 240;
    parameter integer FBW = 320;
    parameter integer MAXCYC = 3000000;
    reg clk = 0, clk2 = 1, reset = 1, start = 0;
    always #8.332 clk = ~clk;
    always #4.166 clk2 = ~clk2;
    reg pclk = 0;
    always #19.84 pclk = ~pclk;           // scan-out side held in reset: no rows requested
    wire led_done, led_x;
    wire cke, cs_n, ras_n, cas_n, we_n; wire [10:0] sa; wire [1:0] sba; wire [3:0] dqm;
    wire [31:0] dq_o; wire dq_oe; wire [31:0] dq;
    assign dq = dq_oe ? dq_o : 32'hzzzzzzzz;
    wire [15:0] fb_d;
    band_system sys (.clk(clk), .clk2(clk2), .btn_reset(reset), .btn_start(start), .led_done(led_done), .led_x(led_x),
        .pclk(pclk), .preset(1'b1), .fb_x(10'd0), .fb_y(10'd0), .row_start(1'b0), .frame_start(1'b0), .fb_d(fb_d),
        .sd_cke(cke), .sd_cs_n(cs_n), .sd_ras_n(ras_n), .sd_cas_n(cas_n), .sd_we_n(we_n),
        .sd_addr(sa), .sd_ba(sba), .sd_dqm(dqm), .sd_dq_out(dq_o), .sd_dq_oe(dq_oe), .sd_dq_in(dq));
    sdram_model #(.MEMW(21), .TCK(8.332), .TAC(5.4)) mem (.clk(clk2),
        .cke(cke), .cs_n(cs_n), .ras_n(ras_n), .cas_n(cas_n), .we_n(we_n), .addr(sa), .ba(sba), .dqm(dqm), .dq(dq));
    integer cycles = 0, i, f, t0;
    reg [31:0] d;
    always @(posedge clk) begin
        cycles <= cycles + 1;
        if (cycles % 50000 == 0) $display("PROGRESS cycle=%0d pc=%0d st=%0d running=%b", cycles, sys.pc, sys.st, sys.running); $fflush;
    end
    initial begin
        repeat (8) @(posedge clk);
        reset = 0;
        repeat (400) @(posedge clk);       // SDRAM init (SD_INIT is small in this netlist)
        start = 1; @(posedge clk); start = 0;
        t0 = cycles;
        wait (!led_done);
        while (!led_done && cycles < MAXCYC) @(posedge clk);
        if (!led_done) $display("TIMEOUT");
        $display("RESULT cycles=%0d", cycles - t0);
        f = $fopen("fb.hex", "w");
        for (i = 0; i < NPIX; i = i + 1) begin
            d = mem.mem[(i / FBW) * 256 + (i % FBW) / 2];
            $fdisplay(f, "%h", (i % 2) ? d[31:16] : d[15:0]);
        end
        $fclose(f);
        $display("SDRAM model_errors=%0d", mem.errors);
        $finish;
    end
endmodule
