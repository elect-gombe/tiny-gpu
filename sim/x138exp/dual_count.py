# dualb.py tb.v: with the recorder: c[57]: cycles in which an instruction goes and another warp has one ready of the other kind (FP unit / not); c[58]: FP instructions; c[59]: others that are not branches
import re
t=open('tb.v',newline='').read(); m=re.search(r'if \((\S+)\.issue_fire\) begin\s*\n',t); K=m.group(1)
s=m.group(0)+'            begin : du integer o; o = 0; for (int w = 0; w < 8; w = w + 1) if (w != int\'(@.issue_w) && @.iss_rdy[w] && @.ib_fp[w] != @.ib_fp[@.issue_w]) o = 1; c[57] = c[57] + o; if (@.ib_fp[@.issue_w]) c[58] = c[58] + 1; else c[59] = c[59] + 1; end\n'.replace('@',K)
t=t.replace(m.group(0),s,1); open('tb.v','w',newline='').write(t)
