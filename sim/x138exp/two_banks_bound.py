# two_banks_bound.py dcache_dp.sv : the cache with four banks gives out two words a cycle at most, one of the even and one of the odd banks: what two banks would do (the same size, queue and behaviour at misses)
import sys
f=sys.argv[1]; t=open(f,newline='').read(); a="assign su[b] = |q; assign ka[b]"; assert t.count(a)==1
t=t.replace(a,"wire aq = |q; if (b < 2) begin : lo assign su[b] = aq; end else begin : hi assign su[b] = aq && !ch[b-2].aq; end assign ka[b]"); open(f,'w',newline='').write(t)
