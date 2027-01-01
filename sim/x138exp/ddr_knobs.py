import sys
f=sys.argv[1]; t=open(f,newline='').read().replace('\r','')
def r(a,b):
    global t; assert t.count(a)==1,(t.count(a),a[:70]); t=t.replace(a,b)
r("integer jit = 1; reg rdy = 0;","integer jit = 1; reg rdy = 0; integer dl = DL, bx = 0, fh, nr = 0, nw = 0, wt = 0, lst = 0; initial begin if ($value$plusargs(\"DLX=%d\", dl)) ; if ($value$plusargs(\"BWX=%d\", bx)) ; fh = $fopen(\"bw.txt\"); end\n    always @(posedge ck) begin if (qt != qh) wt = wt + 1; if (now % 512 == 511) $fdisplay(fh, \"%0d %0d %0d %0d %0d\", $time / 10, nr, nw, wt, n_miss); end")
r("bus = t + 1;","bus = t + 1 + bx; if (cmd == 0) nw = nw + 1; else nr = nr + 1;")
r("(cmd == 0 ? 2 : DL)","(cmd == 0 ? 2 : dl)")
r("initial begin #1.3; forever #3.329 ck = ~ck; end","real hp = 3.329; integer hx = 1; initial begin if ($value$plusargs(\"HPX=%d\", hx)) hp = hp / hx; #1.3; forever #(hp) ck = ~ck; end")
open(f,'w',newline='').write(t)
