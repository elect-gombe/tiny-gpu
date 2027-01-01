# access_log.py (where the sources lie): every line that reaches the data cache's tags, for place_lines.py: program, R / W, line (the same one again and again: once)
f='dcache_dp.sv'; t=open(f,newline='').read().replace('\r','')
a="        integer nmi = 0, nput = 0"; assert t.count(a)==1
t=t.replace(a,"""        integer alf; reg [MA-LW:0] all_ = '1; initial begin alf = $fopen("lines.txt", "w"); $fwrite(alf, "%0d %0d\\n", IX, LW); end
        always @(posedge clk) if (!rst_q && run2 && any2 && {w2, a2[0][MA:LW+1]} != all_) begin all_ <= {w2, a2[0][MA:LW+1]}; $fwrite(alf, "%0h %s %h\\n", tb.sys.core[0].sys.pbase, w2 ? "W" : "R", a2[0][MA:LW+1]); end
"""+a)
open(f,'w',newline='').write(t)
