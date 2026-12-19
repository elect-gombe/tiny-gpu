`timescale 1ns/1ns
// video_dvi with a colour buffer loaded from fb.hex: records the TMDS symbols of two frames
// into tmds.txt (one line per pixel clock: ch2 ch1 ch0, hex) for check_video.py.
module tb;
    reg clk = 0, reset = 1;
    always #20 clk = ~clk;
    reg [15:0] fb [0:12287];
    reg [15:0] fb_rdata;
    wire [13:0] fb_raddr;
    wire [9:0] t0, t1, t2;
    wire fs;
    video_dvi dut (.clk(clk), .reset(reset), .fb_raddr(fb_raddr), .fb_rdata(fb_rdata),
                   .tmds0(t0), .tmds1(t1), .tmds2(t2), .frame_start(fs));
    always @(posedge clk) fb_rdata <= fb[fb_raddr];
    integer f, i;
    initial begin
        $readmemh("fb.hex", fb);
        f = $fopen("tmds.txt", "w");
        repeat (3) @(posedge clk); #1 reset = 0;
        for (i = 0; i < 2 * 800 * 525 + 10; i = i + 1) begin
            @(posedge clk); #1 $fdisplay(f, "%h %h %h", t2, t1, t0);
        end
        $fclose(f);
        $finish;
    end
endmodule
