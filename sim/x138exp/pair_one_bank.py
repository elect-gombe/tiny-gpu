# pair_one_bank.py core_pipe_wide.sv dcache_dp.sv, after pair_load.py and pair_store.py: LD2, ST2 on the cache with one bank. Its block RAMs are four words side by side (RW = 2), all at the same row:
# the second word is the neighbour's, no second address and no second tag. One lane's pair a cycle. Simulation: between core and cache by name
import sys
def ed(f,l):
    t=open(f,newline='').read().replace('\r','')
    for a,b,*n in l:
        n=n[0] if n else 1
        assert t.count(a)==n,(t.count(a),a[:120]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed(sys.argv[1],[("dmem.cache.b4.c.rd2","dmem.cache.b1.c.rd2")])
S="tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu."
t=open(sys.argv[2],newline='').read().replace('\r',''); j=t.index('module dcache_bk #('); u=t[:j]
def r(a,b):
    global u
    assert u.count(a)==1,(u.count(a),a[:120]); u=u.replace(a,b)
r("    wire [CH-1:0] mm [1:0][1:0];","    wire dbl = "+S+"q_v && "+S+"q_pr; reg [31:0] d1b, d2b; always @(*) begin d1b = '0; for (int c = 0; c < CH; c = c + 1) d1b = d1b | ("+S+"q_wd2[c] & {32{so[sr][c]}}); end wire [31:0] rd2 [CH-1:0];\n    wire [CH-1:0] mm [1:0][1:0];")
r("wire [31:0] wdt = fw ? m_rdata[32*g +: 32] : std; wire me = fw || RW == 0 || (IX+LW)'(aa % B) == (IX+LW)'(g);","wire m2nd = dbl && (IX+LW)'(aa % B) == (IX+LW)'(g ^ 1); wire [31:0] wdt = fw ? m_rdata[32*g +: 32] : m2nd ? d2b : std; wire me = fw || RW == 0 || (IX+LW)'(aa % B) == (IX+LW)'(g) || m2nd;")
r("| ((2*B)'(we) << {mo, 1'b0}) : '0;","| (dbl ? (2*B)'(4'hf) << {mo[RK-1:1], 2'b00} : (2*B)'(we) << {mo, 1'b0}) : '0;")
r("assign rd_hi[g] = s3[g] ? qp[1][31:16] : qp[0][31:16];","assign rd_hi[g] = s3[g] ? qp[1][31:16] : qp[0][31:16]; assign rd2[g] = q[0][r3[0] ^ RL'(1)];")
r("d2 <= d1; h2 <= h1;","d2 <= d1; h2 <= h1; d2b <= d1b;")
open(sys.argv[2],'w',newline='').write(u+t[j:])
