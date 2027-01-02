# gen.py FRCP_TAB.sv : the table of sfu.sv (512 rows of 60 bits: {r0, c2, c1, c0}) -> sfu_tab.sv
# rows 0..127 RCP (frcp.sv's own first guesses: c2 = -r0, c1 = 2^16, c0 = r0 << 2, r0), 128.. RSQ (64 for an even exponent, 64 for an odd one), 256.. SQRT (32 + 32), 320.. EXP2, 384.. LOG2, 448.. SIN (a quarter turn)
# y = c0 2^-20 + D 2^-20 (c1 2^-14 + D 2^-20 c2 2^-8), D odd: how far the argument, 19 digits, and half a digit are from the row's middle
import math,re,sys
t=open(sys.argv[1]).read(); R0=[int(v) for _,v in sorted((int(a),b) for a,b in re.findall(r"tab\[(\d+)\] = 10'd(\d+)",t))]; assert len(R0)==128
HP=math.pi/2; rs=lambda m:1/math.sqrt(m)
def fit(f,lo,hi,hb,half):      # hb: log2 of the steps of 2^-19 in a row; half: the argument was cut off (its middle counts), else it is exact
    m=(lo+hi)/2; h=(hi-lo)/2; k=h*math.cos(math.pi/6); a,b,c=f(m-k),f(m),f(m+k); c2=round((a+c-2*b)/(2*k*k)*256); c1=round((c-a)/(2*k)*16384); E=[]; n=1<<hb
    for d in [*range(0,n,max(4,n//64)),n-4]:
        D=2*d+1-n; E.append(f(lo+(d+.5*half)/2**19)-((((c1<<14)+c2*D)>>6)*D)/2**42)
    return round((max(E)+min(E))/2*2**20),c1,c2
T=[(r<<2,1<<16,-r,r) for r in R0]
T+=[(*fit(rs if p==0 else (lambda m:rs(2*m)),1+r/64,1+(r+1)/64,13,0),0) for p in (0,1) for r in range(64)]
T+=[(*fit(math.sqrt if p==0 else (lambda m:math.sqrt(2*m)),1+r/32,1+(r+1)/32,14,0),0) for p in (0,1) for r in range(32)]
T+=[(*fit(f,o+r/64,o+(r+1)/64,13,h),0) for f,o,h in ((lambda u:2.0**u,0,1),(math.log2,1,0),(lambda u:math.sin(HP*u),0,1)) for r in range(64)]
assert len(T)==512
for c0,c1,c2,r0 in T: assert 0<=c0<1<<21 and -(1<<17)<=c1<1<<17 and -(1<<10)<=c2<1<<10,(c0,c1,c2)
W=[r0<<50|(c2&2047)<<39|(c1&0x3ffff)<<21|c0 for c0,c1,c2,r0 in T]
o='// sfu_tab.sv -- made by gen.py: the rows of sfu.sv, {r0, c2, c1, c0}, read a cycle after a\nmodule sfu_tab (\n    input  wire clk,\n    input  wire [8:0] a,\n    output reg  [59:0] q\n);\n'
for b in (0,1): o+='    reg [29:0] t%d [0:511] /* synthesis syn_romstyle = "block_rom" */;\n'%b
o+='    always @(posedge clk) begin q[29:0] <= t0[a]; q[59:30] <= t1[a]; end\n    initial begin\n'
for i,w in enumerate(W): o+='        t0[%d] = 30\'h%x; t1[%d] = 30\'h%x;\n'%(i,w&0x3fffffff,i,w>>30)
open('sfu_tab.sv','w').write(o+'    end\nendmodule\n')
print('rows',len(T),'c0',min(x[0] for x in T),max(x[0] for x in T),'c1',min(x[1] for x in T[128:]),max(x[1] for x in T[128:]),'c2',min(x[2] for x in T[128:]),max(x[2] for x in T[128:]))
