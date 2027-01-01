# regs64.py core_pipe_wide.sv one_core.sv RB : RB = 6: 64 integer and 64 F registers a thread (R29 .. R31 stay what they are).
# The sixth bits: rd, rs, rt in 40, 41, 42 (32 .. 38 are the pixel instructions'); where those are the number's (I32 with a number): rd 15, rs 16; ST: rs 26, rt 25
import sys,re
f=sys.argv[1]; t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:120]); t=t.replace(a,b)
for n,hi in(('fd','(is_i32(ins) && ins[12]) ? i[15] : is_st(ins) ? 1\'b0 : i[40]'),('fs','(is_i32(ins) && ins[12]) ? i[16] : (is_i32(ins) && is_st(ins)) ? i[26] : i[41]'),('ft','(is_i32(ins) && is_st(ins)) ? i[25] : i[42]')):
    b={'fd':32,'fs':33,'ft':34}[n]; r("%s = RB'({i[%d],"%(n,b),"%s = RB'({%s,"%(n,hi))
open(f,'w',newline='').write(t)
g=sys.argv[2]; u=open(g,newline='').read(); assert u.count('parameter RB = 5')==1; open(g,'w',newline='').write(u.replace('parameter RB = 5','parameter RB = '+sys.argv[3]))
