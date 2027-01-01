# regs64.py core_pipe_wide.sv one_core.sv RB, after pair_load.py: F registers of 32 bits (the FP unit still looks at the upper 26 only); RB = 6: 64 integer and 64 F registers a thread (R29 .. R31 stay what they are).
# The sixth bits: rd, rs, rt in 40, 41, 42 (32 .. 38 are the pixel instructions'); where those are the number's (I32 with a number): rd 15, rs 16; ST: rs 26, rt 25
import sys,re
f=sys.argv[1]; t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:120]); t=t.replace(a,b)
r("(a_fm[gl / 4] ? FMSK : 16'hFFFF)","16'hFFFF")
r("{16'hFFFF, b_wa[AB] ? FMSK : 16'hFFFF}","32'hFFFFFFFF")
r("assign f_rs[gl][31:FLO] = uq1[31:FLO]; assign f_rt[gl][31:FLO] = uq2[31:FLO];","assign f_rs[gl] = uq1; assign f_rt[gl] = uq2;")
r("if (FLO != 0) begin : lo","if (FLO != 0 && !UW) begin : lo")      # (read whole, too)
r("assign a[gl] = FR ? {e_rs_hi","wire [31:0] a_; assign a[gl] = s_f(e_ins) ? {a_[31:16], a_[15:0] & FMSK} : a_; assign a_ = FR ? {e_rs_hi")      # (the FP unit takes an F register's low bits for 0)
r("assign a[gl] = FR ? {s2_rs_hi","wire [31:0] a_; assign a[gl] = s_f(s2_ins) ? {a_[31:16], a_[15:0] & FMSK} : a_; assign a_ = FR ? {s2_rs_hi")
for n,hi in(('fd','(is_i32(ins) && ins[12]) ? i[15] : is_st(ins) ? 1\'b0 : i[40]'),('fs','(is_i32(ins) && ins[12]) ? i[16] : (is_i32(ins) && is_st(ins)) ? i[26] : i[41]'),('ft','(is_i32(ins) && is_st(ins)) ? i[25] : i[42]')):
    b={'fd':32,'fs':33,'ft':34}[n]; r("%s = RB'({i[%d],"%(n,b),"%s = RB'({%s,"%(n,hi))
open(f,'w',newline='').write(t)
g=sys.argv[2]; u=open(g,newline='').read(); assert u.count('parameter RB = 5')==1; open(g,'w',newline='').write(u.replace('parameter RB = 5','parameter RB = '+sys.argv[3]))
