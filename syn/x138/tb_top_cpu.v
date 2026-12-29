// top_cpu.sv with the stand-in CPU: iverilog -g2012 -DSIM syn/x138/ae350_{model.v,apb.sv,mem.sv,cpu.sv} syn/x138/top_cpu.sv syn/x138/tb_top_cpu.v
`timescale 1ns/1ns
module tb;
    reg clk = 0, rst_n = 0; always #10 clk = !clk;
    wire tx; wire [5:0] led; reg [5:0] q = 0;
    top_cpu #(.CPU_ROM("hello.hex"), .RSTW(4)) dut (.clk(clk), .rst_n(rst_n), .uart_tx(tx), .led(led));
    always @(posedge clk) begin
        q <= led; if (rst_n && led !== q) begin $display("lamps %0d", led); if (led == 3) begin $display("PASS"); $finish; end if (led == 63) begin $display("FAIL"); $finish; end end
    end
    initial begin repeat (5) @(negedge clk); rst_n = 1; #10000000 $display("FAIL timeout"); $finish; end
endmodule
