import sys
t=open(sys.argv[1]).read().replace('\r','')
def r(a,b):
    global t
    assert t.count(a)==1,a[:80]; t=t.replace(a,b)
r("NN = 30000)","NN = 30000, NM = 4)")
r("dcache_dp #(.CH(CH)","dcache_dp #(.NM(NM), .NR(1), .CH(CH)")
# lanes told to come again: they withdraw, and ask again when their miss is over
r("    wire [CH-1:0] ans = rr | wr;\n","    wire [CH-1:0] ans = rr | wr; reg [CH-1:0] pl = '0, ps = '0; reg [3:0] pi [CH-1:0]; int nm = 0;\n    always @(posedge clk) for (int l = 0; l < CH; l++) if (d.rm[l] && !(rv[l] || wv[l])) begin bad++; $display(\"rm for nobody\"); end\n")
r("rv <= rv & ~ans; wv <= wv & ~ans; flush <= 0; inv <= 0;","""rv <= rv & ~ans; wv <= wv & ~ans; flush <= 0; inv <= 0;
        for (int l = 0; l < CH; l++) begin
            if (d.rm[l]) begin nm++; pi[l] <= d.rm_id; if (rv[l]) begin pl[l] <= 1; rv[l] <= 0; end else begin ps[l] <= 1; wv[l] <= 0; end end
            else if ((pl[l] || ps[l]) && !d.mbusy[pi[l]]) begin rv[l] <= pl[l]; wv[l] <= ps[l]; pl[l] <= 0; ps[l] <= 0; end
        end""")
r("if (((rv | wv) & ~ans) == 0) begin","if (((rv | wv) & ~ans) == 0 && pl == 0 && ps == 0) begin")
r("$display(\"DC TIMEOUT %b %b n %0d\", rv, wv, n)","$display(\"DC TIMEOUT %b %b n %0d st %0d qv %b vv %b pl %b ps %b\", rv, wv, n, d.st, d.qv, d.vv, pl, ps)")
open(sys.argv[2],'w').write(t)
