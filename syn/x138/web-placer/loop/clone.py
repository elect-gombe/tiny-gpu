# clone.py IN.vg GROUPS.json OUT.vg : busy signals (widegroups.mjs) get copies of their driver, one for each group of loads with little room; nothing else changes. A driver is a LUT or a register, or a small
# module holding just one LUT. Sealed parts are never read or touched: only whole lines outside them are changed, and modules that stand more than once are left alone. uncopy.py proves the result.
import re,sys,json,collections
L=open(sys.argv[1],newline='').read().split('\n'); G=json.load(open(sys.argv[2])); sealed=False; CONE=json.load(open(sys.argv[4])); PRE=sys.argv[5] if len(sys.argv)>5 else 'kc'; 
from clockfam import own as FAM,foreign
MOD={}; cur=None; i=0; INST=re.compile(r'^  (\w+) (\\\S+ |\w+) *\(\s*$'); PIN=re.compile(r'^\s*\.(\\\S+ |\w+)\s*\((.*)\)\s*,?\s*$'); norm=lambda s:s.strip().lstrip('\\')
while i<len(L):
    s=L[i].rstrip('\r')
    if 'pragma protect begin' in s: sealed=True
    if 'pragma protect end' in s: sealed=False; i+=1; continue
    if sealed: i+=1; continue
    m=re.match(r'^module (\\\S+ |\w+)',s)
    if m:
        cur=norm(m[1]); j=i
        while not L[j].rstrip('\r').endswith(';'): j+=1
        MOD[cur]=dict(start=i,head=j,inst={},kids=[],ports={}); i=j+1; continue
    if s.startswith('endmodule'): MOD[cur]['end']=i; cur=None
    if cur:
        m=INST.match(s)
        if m and m[1] not in('module',):
            j=i+1
            while L[j].strip().rstrip('\r')!=');': j+=1
            MOD[cur]['inst'][norm(m[2])]=(m[1],i,j); MOD[cur]['kids'].append(m[1]); i=j
        else:
            m=re.match(r'^(input|output) (?:\[(\d+):(\d+)\] )?(\\\S+ |\w+) *;',s)
            if m: MOD[cur]['ports'][norm(m[4])]=m[2]==m[3]   # True: one bit
    i+=1
use=collections.Counter(k for m in MOD.values() for k in m['kids'] if k in MOD); top=[m for m in MOD if not use[m]]
top=[m for m in top if 'sys' in MOD[m]['inst'] or 'ports' in MOD[m]['inst']][0]
def find(path):   # -> [(module, instance name)], outermost first; instance names may hold no '/'
    o=[]; m=top
    for p in path.split('/'):
        if m not in MOD or p not in MOD[m]['inst']: return None
        o.append((m,p)); m=MOD[m]['inst'][p][0]
    return o
def pins(m,inst):
    t,a,b=MOD[m]['inst'][inst]; o=[]
    for k in range(a+1,b):
        q=PIN.match(L[k].rstrip('\r'))
        if q: o.append((k,norm(q[1]),q[2].strip()))
        elif L[k].strip(): return None
    return o
OUT=('F','Q'); add=collections.defaultdict(list); n=0; no=collections.Counter(); log=[]; ren={}; declared=collections.defaultdict(list); mods=[]
fed=[]; DR={}
def DRV(m):
    if m not in DR:
        o={}
        for i,(t,a,b) in MOD[m]['inst'].items():
            q=pins(m,i) or []; z={x[1]:x[2] for x in q}
            for k,a_,v in q:
                if a_ in('F','Q','O','SUM','COUT','DO') or t in MOD and MOD[t]['ports'].get(a_) is not None and a_ in OUTP(t): o[v]=(i,t,z.get('CLK'))
        DR[m]=o
    return DR[m]
OP={}
def OUTP(t):
    if t not in OP: OP[t]={norm(x[1]) for k in range(MOD[t]['start'],MOD[t]['end']) for x in [re.match(r'^output (?:\[\d+:\d+\] )?(\\\S+ |\w+) *;',L[k].rstrip('\r'))] if x}
    return OP[t]
single=lambda m:use[m]==1 or m==top
for g in G:
    if re.search(r'(^|/)(rst|por|rg_s)|reset',g['name']): no['reset']+=1; continue
    w=find(g['name'])
    if not w: no['driver not found']+=1; continue
    m,inst=w[-1]; t=MOD[m]['inst'][inst][0]; p=pins(m,inst)
    if not re.match(r'^(LUT[1-4]|DFF\w*)$',t) or p is None: no['kind '+t]+=1; continue
    out=[x for x in p if x[1] in OUT]
    if len(out)!=1: no['outputs']+=1; continue
    net=out[0][2]; level=len(w)-1
    if len(MOD[m]['inst'])<=3 and (MOD[m]['ports'].get(net.split('[')[0].strip().lstrip('\\')) or MOD[m]['ports'].get(norm(net))) and level and sum(1 for z in MOD[m]['inst'].values() if z[0] not in('VCC','GND','GSR'))==1:   # a module that only holds this LUT
        o=norm(net); o=o if o in MOD[m]['ports'] else o.split('[')[0]; m,inst=w[-2]; t=MOD[m]['inst'][inst][0]; p=pins(m,inst); out=[x for x in p or [] if x[1]==o]; level-=1
        if p is None or len(out)!=1: no['small module']+=1; continue
        net=out[0][2]
    if not all(single(w[k][0]) for k in range(level+1)): no['stands twice']+=1; continue
    if t.startswith('DFF'):   # only a register whose whole cone is of its own clock family (clockcone.py), else two copies could disagree
        k=CONE.get('/'.join(z[1] for z in w[:level]+[(m,inst)]))
        if k is None: no['register unknown']+=1; continue
        if not FAM(k): no['foreign clock']+=1; fed.append(g['name']+' '+','.join(foreign(k))[:60]); continue
    for h in g['groups']:
        new='%s%d_%s'%(PRE,n,re.sub(r'\W','_',norm(net))); hit=[]
        for ld in h:
            v=find(ld)
            if not v or len(v)<=level or [z[0] for z in v[:level+1]]!=[z[0] for z in w[:level+1]] or [z[1] for z in v[:level]]!=[z[1] for z in w[:level]]: no['load elsewhere']+=1; continue
            kid=v[level][1]
            if len(v)>level+1 and len([z for z in MOD[v[level+1][0]]['inst'].values()])>4: no['load deep inside']+=1; continue
            q=pins(m,kid)
            if q is None: no['load pins']+=1; continue
            l=[x for x in q if x[2]==net and x[1] not in OUT and (m,x[0]) not in ren]
            if not l: no['load already moved or a bus']+=1
            hit+=[x[0] for x in l]
        if not hit: no['group empty']+=1; continue
        for k in hit: ren[(m,k)]=(net,new)
        declared[m].append(new); n+=1; nt,a,b=MOD[m]['inst'][inst]; nn='%s%d_%s'%(PRE,n-1,re.sub(r'\W','_',inst)); body=[L[k] for k in range(a,b+1)]
        typ=nt
        if nt in MOD: typ='%s_%s%d'%(nt,PRE,n-1); mods.append((nt,typ))
        body[0]=re.sub(r'^  \w+ (\\\S+ |\w+) *\(',lambda _:'  %s %s ('%(typ,nn),body[0]); k=out[0][0]-a; body[k]=re.sub(r'\(.*\)',lambda _:'(%s)'%new,body[k]); extra=[]
        k=b+1
        while re.match(r'^defparam (\\\S+ |\w+) *\.',L[k]) and norm(re.match(r'^defparam (\\\S+ |\w+) *\.',L[k])[1])==inst: extra.append(re.sub(r'^defparam (\\\S+ |\w+) *\.',lambda _:'defparam %s.'%nn,L[k])); k+=1
        add[k-1]+=body+extra; log.append((g['name'],nt,net,new,len(hit)))
for (m,k),(net,new) in ren.items():
    q=re.match(r'^(\s*\.(?:\\\S+ |\w+)\s*\()(.*)(\)\s*,?\s*)$',L[k].rstrip('\r')); assert q and q[2].strip()==net; L[k]=q[1]+new+q[3]
T={MOD[m]['head']:v for m,v in declared.items()}; O=[]; last=max(MOD[m]['end'] for m in MOD if m!=top)
src=L[:]; 
for i,s in enumerate(L):
    O.append(s)
    if i in T: O+=['wire %s;'%x for x in T[i]]
    if i in add: O+=add[i]
    for m in MOD:
        pass
text='\n'.join(O)
if mods:
    k=text.index('\nmodule %s '%top)+1; c=[]
    for o,new in mods: b=src[MOD[o]['start']:MOD[o]['end']+1]; c.append('\n'.join([b[0].replace('module '+o,'module '+new,1)]+b[1:-1]+['endmodule /* %s */'%new]))
    text=text[:k]+'\n'.join(c)+'\n'+text[k:]
text=re.sub(r'\r?\n','\r\n' if L[0].endswith('\r') else '\n',text); open(sys.argv[3],'w',newline='').write(text); print('copies',n,'loads moved',len(ren),'| left out',dict(no)); print('fed from outside:',' '.join(x.split('/',2)[-1] for x in fed[:40])); print('kinds',collections.Counter(x[1] if not x[1].startswith('lut') else 'small module' for x in log)); json.dump(log,open(sys.argv[3]+'.copies.json','w'))
