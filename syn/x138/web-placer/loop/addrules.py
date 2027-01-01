# addrules.py OK.in OK.out BASE.tr.gz OTHER.tr.gz.. : rules for the controller cells Gowin placed by itself: names and places from the timing reports of routed runs (BASE first; others only where the slot is free)
import gzip,re,sys
def names(p):
    o=gzip.open if p.endswith('.gz') else open; s={}
    for l in o(p,'rt',encoding='utf8',errors='replace'):
        for a,b,q in re.findall(r'(R\d+C\d+\[\d\]\[[AB]\])\s+(ddr/\S+)/([A-Z0-9]+)\s',l): s.setdefault(b,[a,set()])[1].add(q)
    return s
txt=open(sys.argv[1]).read(); rule={m[1]:m[2] for m in re.finditer(r'INS_LOC "([^"]+)" (\S+);',txt)}
kind=lambda s:'ff' if s&{'Q','CLK','CE','D','SET','RESET','CLEAR','PRESET'} else 'lut'
runs=[(p,names(p)) for p in sys.argv[3:]]; K={}
for _,s in runs:
    for n,(a,q) in s.items(): K.setdefault(n,set()).update(q)
used={(v,kind(K.get(n,set()))) for n,v in rule.items()}; new={}; clash=[]
for p,s in runs:
    k=0
    for n,(a,_) in s.items():
        if n in rule or n in new: continue
        r,c=map(int,re.match(r'R(\d+)C(\d+)',a).groups())
        if c>30 or not 11<=r<=73: continue
        t=(a,kind(K[n]))
        if t in used: clash.append(n); continue
        used.add(t); new[n]=a; k+=1
    print(p.split('/')[1],'cells',len(s),'without a rule',sum(n not in rule for n in s),'new rules',k)
left=[n for n in K if n not in rule and n not in new]; print('rules added',len(new),'| no free place known',len(left),[x.split('/')[-1] for x in left][:20]); print('luts',sum(kind(K[n])=='lut' for n in new),'ffs',sum(kind(K[n])=='ff' for n in new))
open(sys.argv[2],'w',newline='\n').write(txt.rstrip('\n')+'\n'+''.join('INS_LOC "%s" %s;\n'%x for x in new.items()))
