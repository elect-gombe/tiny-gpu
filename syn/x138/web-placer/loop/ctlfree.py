# ctlfree.py OK RUN.. : controller parts that have no rule of their own: where Gowin put them in each run (names and places as its timing report prints them)
import re,sys,gzip,collections,os
d=set(re.findall(r'INS_LOC "([^"]+)"',open(sys.argv[1]).read())); W={}; R=sys.argv[2:]
for r in R:
    f='gw/%s/prj/impl/pnr/net.tr'%r; t=(open(f,errors='replace') if os.path.exists(f) else gzip.open(f+'.gz','rt',errors='replace')).read()
    for w,n in re.findall(r'\s(R\d+C\d+\S*)\s+(ddr/gw3_top/\S+)/[A-Z]+\d*(?:\[\d+\])?\s',t):
        if n not in d: W.setdefault(n,{})[r]=w
print('runs',R,'parts without a rule',len(W))
for n,v in sorted(W.items()): print(n[len('ddr/gw3_top/'):].ljust(70),*[v.get(r,'-').ljust(14) for r in R])
