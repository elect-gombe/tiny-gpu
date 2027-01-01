# wishes.py, after next_line.py: +PFW=n wishes are kept (up to 16, the oldest goes first) instead of one
f='dcache_dp.sv'; t=open(f,newline='').read().replace('\r','')
def r(a,c):
    global t
    assert t.count(a)==1,(a,t.count(a)); t=t.replace(a,c)
r("reg pw; reg [MA-LW-1:0] pl;","integer pfw = 1; initial if ($value$plusargs(\"PFW=%d\", pfw)) ; reg [MA-LW-1:0] wf [0:15]; reg [4:0] wn; wire pw = wn != 0; wire [MA-LW-1:0] pl = wf[0];")
r("begin pw <= 1'b0; pp <= '0; end else begin","begin wn <= '0; pp <= '0; end else begin logic [4:0] n; n = wn;")
r("if (pok || pin) pw <= 1'b0; if (pok && (phit || pq))","if (pin) n = '0; else if (pok) begin for (int q = 0; q < 15; q = q + 1) wf[q] <= wf[q + 1]; n = n - 1'b1; end if (pok && (phit || pq))")
r("begin pw <= 1'b1; pl <= a2[0][MA:LW+1] + 1'b1; end","begin if (pfw == 1) n = '0; if (n < pfw) begin wf[n[3:0]] <= a2[0][MA:LW+1] + 1'b1; n = n + 1'b1; end end\n            wn <= n;")
open(f,'w',newline='').write(t)
