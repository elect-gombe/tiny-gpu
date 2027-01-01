# clkffs.py NET.vg CLOCKNET OUT.txt : full names of all registers on that clock net (our own modules; the net keeps its name through the modules)
import re,sys,collections
t=open(sys.argv[1],newline='').read().replace('\r',''); t=re.sub(r'`pragma protect begin.*?`pragma protect end(?!\w)','',t,flags=re.S); M={}
for p in re.split(r'(?m)^(?=module )',t)[1:]:
    n=re.match(r'module (\\\S+|\w+)',p)[1]; M[n]=[(a,b.strip().lstrip('\\'),c) for a,b,c in re.findall(r'(?m)^  (\w+) (\\\S+ |\w+) *\(\n((?:    \..*\n)+?)\);',p)]
used={a for v in M.values() for a,_,_ in v}; out=[]
def go(m,pre):
    for a,b,c in M[m]:
        if a in M: go(a,pre+b+'/')
        elif a.startswith('DFF') and re.search(r'\.CLK\(%s\)'%sys.argv[2],c): out.append(pre+b)
go('top_ddr',''); open(sys.argv[3],'w',newline='\n').write('\n'.join(out)+'\n'); print('registers',len(out),collections.Counter(x.rsplit('/',1)[0] for x in out).most_common(8))
