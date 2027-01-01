# fregs32.py core_pipe_wide.sv : F registers of 32 bits (they lost the lowest 6); the FP unit still takes those 6 for 0. Alone or before regs64.py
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
open(f,'w',newline='').write(t)
