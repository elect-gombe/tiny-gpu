`timescale 1ns/1ps
// rf_u2x: the block RAMs on clk2 (Gowin's DPB model) against the plain model, random reads and writes
module tb;
  reg clk2=0, clk=0; always #4 clk2=~clk2; 
  always @(posedge clk2) clk = ~clk;   // clk's edges go with every other edge of clk2
  reg tg=0,tg2=0,mid=0; always @(posedge clk) tg<= #0.1 !tg; always @(posedge clk2) begin tg2<= #0.1 tg; mid<= #0.1 (tg==tg2); end
  reg we1=0,we2=0; reg [7:0] w1=0,w2=0,r1=0,r2=0,q1=0,q2=0; reg [31:0] d1=0,d2=0; wire [31:0] a1,a2,b1,b2;
  rf_u2x #(.AB(7)) g(.clk(clk),.clk2(clk2),.mid(mid),.wei(we1),.wai(w1),.wdi(d1),.wef(we2),.waf(w2),.wdf(d2),.ra1_early(r1),.ra2_early(r2),.ra1_q(q1),.ra2_q(q2),.rd1(a1),.rd2(a2));
  rf_model #(.AB(7)) m(.clk(clk),.wei(we1),.wai(w1),.wdi(d1),.wef(we2),.waf(w2),.wdf(d2),.ra1_early(r1),.ra2_early(r2),.rd1(b1),.rd2(b2));
  integer n=0,bad=0,i; reg [7:0] pr1=0,pr2=0; reg [255:0] known=0; reg k1=0,k2=0;
  always @(posedge clk) begin n<=n+1;
    if(n>4 && ((k1&&a1!==b1)||(k2&&a2!==b2))) begin bad=bad+1; if(bad<5)$display("%0t r %0d %0d: %h %h model %h %h",$time,pr1,pr2,a1,a2,b1,b2); end   // what READ's end sees
    k1<=known[r1]; k2<=known[r2]; pr1<=r1;pr2<=r2; q1<= #0.1 r1; q2<= #0.1 r2;
    if(we1)known[w1]<=1; if(we2)known[w2]<=1;
    we1<= #0.1 $random; we2<= #0.1 $random; i=$random; w1<= #0.1 i[4:0]; w2<= #0.1 i[4:0]^(1+i[8:5]); r1<= #0.1 i[13:9]; r2<= #0.1 i[18:14]; d1<= #0.1 $random; d2<= #0.1 $random;
    if(n==20000) begin $display("rf_u2x: %0d cycles, mismatches=%0d",n,bad); $finish; end end
endmodule
module rf_model #(parameter AB=7)(input clk,input wei,input [AB:0] wai,input [31:0] wdi,input wef,input [AB:0] waf,input [31:0] wdf,input [AB:0] ra1_early,input [AB:0] ra2_early,output reg [31:0] rd1,output reg [31:0] rd2);
  reg [31:0] m[0:(2<<AB)-1]; always @(posedge clk) begin rd1<=m[ra1_early]; rd2<=m[ra2_early]; if(wei)m[wai]<=wdi; if(wef)m[waf]<=wdf; end
endmodule

module GSR; wire GSRO = 1; endmodule
