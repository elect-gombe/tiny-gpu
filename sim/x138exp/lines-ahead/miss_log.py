# miss_log.py: writes every miss of the data cache: cycle, stage, read / store, line, and the sizes of what the program asked for
f='dcache_dp.sv'; t=open(f,newline='').read().replace('\r','')
a="        integer nmi = 0, nput = 0"; assert t.count(a)==1
t=t.replace(a,"        integer mlf, mlc = 0; initial mlf = $fopen(\"misses.txt\", \"w\"); always @(posedge clk) begin mlc <= mlc + 1; if (!rst_q && al2) $fwrite(mlf, \"%0d %0d %s %h\\n\", mlc, int'(tb.sys.core[0].sys.pbase), w2 ? \"W\" : \"R\", a2[0][MA:LW+1]); end\n"+a)
open(f,'w',newline='').write(t)
