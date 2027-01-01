// px8 (rgb565_ops.py applied) against px0 (the px8 before, renamed) and the plain arithmetic: 60,000 random operations. The prints: both must be 0
module tb; reg clk=0; always #1 clk=~clk; reg [3:0] m=0,mr=0; reg [2:0] by=0; reg [31:0] a=0,b=0; reg we=0; reg [1:0] o=0; wire [31:0] y,z; integer bad=0,bad0=0,n=0,i,j,r,g,l; reg [15:0] e;
px8 #(.R(1)) u(.clk(clk),.m(m),.mr(mr),.by(by),.w(3'd2),.we(we),.a_(a),.b_(b),.o(o),.y(y)); px0 #(.R(1)) v(.clk(clk),.m(m),.mr(mr),.by(by),.w(3'd2),.we(we),.a_(a),.b_(b),.o(o),.y(z));
initial begin
 for(i=0;i<60000;i=i+1) begin
  @(negedge clk); by=$random; a=$random; we=1; m=1; @(negedge clk); we=0; 
  j=2+i%5; m=j; if(j<5) m[3]=$random; mr=m; a=i<32768?i*65537:$random; b=$random; o=j==4?2:j==2?2:j==3?1:1; o=(j==2||j==4)?2'b01:2'b10;
  @(negedge clk);@(negedge clk);@(negedge clk);@(negedge clk);@(negedge clk);@(negedge clk); n=n+1;
  if(j<5) begin if(y!==z) bad0=bad0+1; end else begin
   if(j==5) begin r=(a[15:11]*(b[15:11]+1))>>5; g=(a[10:5]*(b[10:5]+1))>>6; l=(a[4:0]*(b[4:0]+1))>>5; end
   else begin r=a[15:11]+b[12:8]; g=a[10:5]+b[12:7]; l=a[4:0]+b[12:8]; if(r>31) r=31; if(g>63) g=63; if(l>31) l=31; end
   e={r[4:0],g[5:0],l[4:0]}; if(y!=={16'd0,e}) begin bad=bad+1; if(bad<6) $display("%0d a %h b %h y %h want %h",j,a,b,y,e); end end
 end
 $display("tests %0d old instructions unlike %0d new ones wrong %0d",n,bad0,bad); $finish; end endmodule
