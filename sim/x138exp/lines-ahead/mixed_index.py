# mixed_index.py MASKPAIRS (where the sources lie): the place of a line in the data cache: some bits of its number ^ higher ones. "2:8,3:9": bit 2 ^= bit 8, bit 3 ^= bit 9 of the line's number.
# Inside the cache every address is the mixed one (it is its own inverse), at the memory's port it is turned back; the bits inside a line stay
import sys
P=[tuple(map(int,x.split(':'))) for x in sys.argv[1].split(',')]
f='dcache_dp.sv'; t=open(f,newline='').read().replace('\r','')
i=t.index('module dcache_dp #('); j=t.index('endmodule',i); m=t[i:j]
def r(a,c):
    global m
    assert m.count(a)==1,(a,m.count(a)); m=m.replace(a,c)
terms=lambda o:' ^ '.join("(MA'(x[LW+%d]) << (LW+%d))"%(b,a) for a,b in P)
r("    wire [MA:0] n2 [1:0];","    function automatic [MA-1:0] mix(input [MA-1:0] x); mix = x ^ %s; endfunction\n    wire [MA:0] n2 [1:0];"%terms(0))
r("assign n2[p] = p >= NR ? (MA+1)'(0) : {(f ?","wire [MA-1:0] nu; assign n2[p] = {mix(nu), p < NR && x[0]}; assign nu = p >= NR ? MA'(0) : ((f ?")
r("(f || x[17:16] != 2'd0) & x[15], x[14:1]}, x[0]};","(f || x[17:16] != 2'd0) & x[15], x[14:1]});")
r("assign m_addr = (NB != 0) ? nma : {lt, li, LW'(0)};","assign m_addr = mix((NB != 0) ? nma : {lt, li, LW'(0)});")
open(f,'w',newline='').write(t[:i]+m+t[j:])
