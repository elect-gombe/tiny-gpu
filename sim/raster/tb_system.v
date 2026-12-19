`timescale 1ns/1ns
// syn/raster_system.sv as it goes on the board (ROMs, command player, texture init):
// pulses start, waits for led_done, then reads the colour buffer into fb_sys.hex.
module tb;
    reg clk = 0, rst = 1, start = 0;
    always #20 clk = ~clk;
    wire done, x;
    reg [13:0] fb_a = 0; wire [15:0] fb_d;
    raster_system sys (.clk(clk), .btn_reset(rst), .btn_start(start), .led_done(done),
                       .led_x(x), .fb_clk(clk), .fb_a(fb_a), .fb_d(fb_d));
    integer f, i, cyc;
    initial begin
        repeat (4) @(posedge clk); #1 rst = 0;
        repeat (4) @(posedge clk); #1 start = 1; @(posedge clk); #1 start = 0;
        cyc = 0;
        @(posedge clk); while (!done && cyc < 2000000) begin @(posedge clk); cyc = cyc + 1; end
        f = $fopen("fb_sys.hex", "w");
        for (i = 0; i < 12288; i = i + 1) begin
            @(negedge clk); fb_a = i; @(negedge clk); @(posedge clk); #1 $fdisplay(f, "%h", fb_d);
        end
        $fclose(f);
        $display("SYSTEM done=%0d cycles=%0d", done, cyc);
        $finish;
    end
endmodule
