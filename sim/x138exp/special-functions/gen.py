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
open('sfu_model.h','w').write('''// sfu_model.h -- made by gen.py: sfu.sv bit by bit
#include <cstdint>
static const uint64_t SFU_TAB[512] = { '''+', '.join('0x%xull'%w for w in W)+''' };
static uint32_t sfu(int fn, uint32_t x)
{
	typedef int64_t I; const bool s = x >> 31, z = !(x >> 23 & 255), m = (x >> 23 & 255) == 255, f0 = !(x >> 6 & 0x1FFFF), fx = fn == 3 || fn >= 5; const int e = x >> 23 & 255, he = e - 127; const uint32_t f = x >> 6 & 0x1FFFF;
	uint32_t w = fx && !z && e <= 137 && e >= 106 ? (0x80000000u | f << 14) >> (137 - e) : 0; if (fn == 3 && s) w = ~w;
	const int q = (w >> 19 & 3) + (fn == 6); const uint32_t u = (w & 0x7FFFF) ^ (q & 1 ? 0x7FFFF : 0); int row; I d;
	switch (fn) {
	case 0: row = f >> 10; d = 0; break;
	case 1: row = 128 | (he & 1) << 6 | f >> 11; d = (I)(f & 2047) * 8 + 1 - 8192; break;
	case 2: row = 256 | (he & 1) << 5 | f >> 12; d = (I)(f & 4095) * 8 + 1 - 16384; break;
	case 3: row = 320 | (w >> 15 & 63); d = (I)(w >> 2 & 8191) * 2 + 1 - 8192; break;
	case 4: row = 384 | f >> 11; d = (I)(f & 2047) * 8 + 1 - 8192; break;
	default: row = 448 | u >> 13; d = (I)(u & 8191) * 2 + 1 - 8192; }
	const uint64_t t = SFU_TAB[row]; const I c0 = t & 0x1FFFFF, c1 = (I)((t >> 21 & 0x3FFFF) ^ 0x20000) - 0x20000, c2 = (I)((t >> 39 & 2047) ^ 1024) - 1024, r0 = t >> 50;
	const I k = ((c1 << 14) + (fn == 0 ? (I)(0x20000 | f) << 3 : d) * c2) >> 6, s2 = (c0 << 22) + k * (fn == 0 ? r0 : d); uint32_t v = fn == 4 && f0 ? 0 : fn == 0 ? s2 >> 12 & 0x7FFFFF : s2 >> 20 & 0x7FFFFF;
	const int b = fn == 0 ? -he : fn == 1 ? -(he >> 1) : fn == 2 ? he >> 1 : fn == 3 ? (int8_t)(w >> 21) : 0; const bool ng = fn == 0 ? s : fn >= 5 ? (q >> 1 & 1) ^ (s && fn == 5) : fn == 4 ? he < 0 || z || s : 0;
	const bool nan = (m && !f0) || (fn == 1 && s && !z) || (m && fn >= 5), big = e >= 134, inf = fn < 2 ? z : fn == 2 ? m && !s : fn == 4 ? m || z || s : fn == 3 && big && !s, zero = fn < 2 ? m : fn == 2 ? z || s : fn == 3 ? s && big : fn >= 5 && !(w & 0x7FFFF) && !(q & 1);
	if (fn == 4) { v = (uint32_t)(he & 255) << 22 | (v & 0x3FFFFF); if (ng) v = ~v & 0x3FFFFFFF; }
	if (nan) return 0x7FC00000; if (inf) return (uint32_t)ng << 31 | 0x7F800000; if (zero || !v) return (uint32_t)ng << 31;
	const int n = __builtin_clz(v) - 2; const uint32_t g = v << n >> 11; I r = ((I)(134 + b - n) << 17 | (g >> 1 & 0x1FFFF)) + (g & 1); const I re = r >> 17;
	return re >= 255 ? (uint32_t)ng << 31 | 0x7F800000 : re <= 0 ? (uint32_t)ng << 31 : (uint32_t)ng << 31 | (uint32_t)re << 23 | (uint32_t)(r & 0x1FFFF) << 6;
}
''')
