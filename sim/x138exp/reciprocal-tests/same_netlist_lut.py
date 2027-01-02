# same_netlist_lut.py A.vg B.vg TOP : the order of a LUT's inputs does not count (its contents are turned the same way), else as
# same_netlist.py A.vg B.vg TOP : are two synthesized netlists the same parts, joined the same way (names do not count)? (read like netlist_levels.py does)
import re,sys,json,collections
sys.setrecursionlimit(10000); C=collections
import hashlib
def load(fn,top):
    global mods,cache,par,G,bad
    txt=open(fn,encoding='utf-8',errors='replace').read(); txt=re.sub(r'`pragma protect begin_protected.*?`pragma protect end_protected','',txt,flags=re.S)
    mods={m[1]:m[0] for m in re.finditer(r'^module (\S+) \(.*?^endmodule',txt,re.S|re.M)}; cache={}; par={}; G=[]; bad=0; flat(top,''); return G
def parse(n):
    if n in cache: return cache[n]
    t=mods[n]; W={}; D={}
    for m in re.finditer(r'^(input|output|inout|wire|reg)\s+(?:\[(\d+):(\d+)\]\s*)?([^;]+);',t,re.M):
        for x in re.findall(r'\\\S+|[A-Za-z_][\w$]*',m[4]):
            if m[2]: W[x]=(int(m[2]),int(m[3]))
            if m[1]!='wire': D[x]=m[1]
    def bits(e):
        o=[]
        for x in re.findall(r"\d+'b[01xz]+|\\\S+(?:\s+\[\d+(?::\d+)?\])?|[A-Za-z_][\w$]*(?:\s*\[\d+(?::\d+)?\])?",e):
            if "'" in x and x[0].isdigit(): o+=['1' if c=='1' else '0' for c in x.split('b')[1]]; continue
            m=re.match(r'(\\\S+|[A-Za-z_][\w$]*)\s*(?:\[(\d+)(?::(\d+))?\])?$',x); b=m[1]
            if m[2]: h=int(m[2]); l=int(m[3]) if m[3] else h; o+=[f'{b}[{i}]' for i in (range(h,l-1,-1) if h>=l else range(h,l+1))]
            elif b in W: h,l=W[b]; o+=[f'{b}[{i}]' for i in range(h,l-1,-1)]
            else: o.append(b)
        return o
    I=[]; P=C.defaultdict(str)
    for m in re.finditer(r'^\s*defparam (\\?\S+?) ?\.(\w+)\s*=\s*([^;]+);',t,re.M): P[m[1].lstrip('\\')]+=m[2]+'='+m[3]+';'
    for m in re.finditer(r'^  ([A-Za-z_]\w*) (\\\S+|\w+)\s*\(\s*\n(.*?)^\);',t,re.S|re.M):
        I.append((m[1]+'|'+P.get(m[2].lstrip('\\'),''),m[2],[(p[1].strip(),bits(p[2])) for p in re.finditer(r'\.(\\\S+\s?|\w+)\s*\(((?:[^()]|\\\S+)*?)\)(?=,|\s*$|\s*\n)',m[3])]))
    al=[(bits(m[1]),bits(m[2])) for m in re.finditer(r'^\s*assign (.+?) = (.+?);',t,re.M)]
    cache[n]=(I,al,W,D,bits); return cache[n]
def find(x):
    while par.get(x,x)!=x: par[x]=par.get(par[x],par[x]); x=par[x]
    return x
def join(a,b): 
    a,b=find(a),find(b)
    if a!=b: par[a]=b
def flat(n,p):
    global bad
    I,al,W,D,bits=parse(n)
    for a,b in al:
        for x,y in zip(a,b): join(p+x,p+y)
    for ty,nm,C_ in I:
        ty0=ty; ty=ty.split('|')[0]
        if ty in mods:
            q=p+nm+'/'; flat(ty,q); bb=parse(ty)[4]
            for pin,e in C_:
                k=bb(pin if pin[0]!='\\' else pin)
                if len(k)!=len(e): bad+=1
                for x,y in zip(k,e): join(q+x,p+y)
        else: G.append((ty0,p+nm,[(pin,[p+x if x not in'01' else x for x in e]) for pin,e in C_]))

H=lambda *a:int.from_bytes(hashlib.blake2b(repr(a).encode(),digest_size=8).digest(),'big')
def sig(G,N=10):
    isout=lambda ty,p:p in('F','O','Q','SUM','COUT','CASO','SO','DOUT','Q0','Q1') or p.startswith('DO')
    drv={}; S=[H(t) for t,_,_ in G]
    for k,(t,n,c) in enumerate(G):
        for p,e in c:
            if isout(t,p):
                for i,x in enumerate(e): drv[find(x)]=(k,p,i)
    In=[[(p,[('c',x) if x in'01' else drv.get(find(x),('in',)) for x in e]) for p,e in c if not isout(t,p)] for t,n,c in G]
    lut=[re.match(r'LUT(\d)\|INIT=\d+\'h([0-9A-Fa-f]+);',g[0]) for g in G]; lut=[(int(m[1]),int(m[2],16)) if m else None for m in lut]
    S=[H('LUT') if l else s for l,s in zip(lut,S)]
    import itertools
    def one(k):
        D=[(p,[(S[d[0]],d[1],d[2]) if len(d)==3 else d for d in e]) for p,e in sorted(In[k])]
        if not lut[k]: return H(G[k][0],D)
        n,v=lut[k]; q=[repr(e) for p,e in D]; assert len(q)==n and [p for p,e in D]==['I%d'%i for i in range(n)],G[k]
        # an input the table does not look at, or tied to 0 / 1, or the same as another one is left out
        best=None; o=sorted(range(n),key=lambda i:q[i])
        for pm in itertools.permutations(range(n)):
            if [q[i] for i in pm]!=[q[i] for i in o]: continue
            w=0
            for x in range(1<<n):
                y=sum(((x>>j)&1)<<pm[j] for j in range(n)); w|=((v>>y)&1)<<x
            if best is None or w<best: best=w
        return H('LUT',n,best,[q[i] for i in o])
    for r in range(N): S=[one(k) for k in range(len(G))]
    global LAST; LAST=(S,In,lut,G); return C.Counter(S),{s:G[k][0].split('|')[0]+' '+G[k][1] for k,s in enumerate(S)}
A,na=sig(load(sys.argv[1],sys.argv[3])); LA=LAST; B,nb=sig(load(sys.argv[2],sys.argv[3])); LB=LAST; a,b=A-B,B-A
print('parts',sum(A.values()),sum(B.values()),'only in the first',sum(a.values()),'only in the second',sum(b.values()))
for d,n in((a,na),(b,nb)): print([n[s][-80:] for s in list(d)[:6]])

# what is left: each unlike part's inputs (and a LUT's output) as functions of the signals both netlists have; LUT trees are multiplied out
def names(L): return {g[1]:k for k,g in enumerate(L[3])}
NA,NB=names(LA),names(LB); ua=[k for k,s in enumerate(LA[0]) if s in a]; ub=[k for k,s in enumerate(LB[0]) if s in b]
print('kinds',C.Counter(LA[3][k][0].split('|')[0] for k in ua),C.Counter(LB[3][k][0].split('|')[0] for k in ub)); common=set(LA[0])&set(LB[0])
def leaves(L,k,o,seen):
    if k in seen: return
    seen.add(k)
    for p,e in L[1][k]:
        d=e[0]
        if len(d)==3:
            if L[2][d[0]] and L[0][d[0]] not in common: leaves(L,d[0],o,seen)
            else: o.add((L[0][d[0]] if L[0][d[0]] in common else 'N'+L[3][d[0]][1],d[1],d[2]))
        else: o.add(d)
import random
def ev(L,k,val,memo):
    if k in memo: return memo[k]
    n,v=L[2][k]; i=0; r=[]
    for p,e in sorted(L[1][k]):
        d=e[0]
        if len(d)==3: x=ev(L,d[0],val,memo) if L[2][d[0]] and L[0][d[0]] not in common else val[(L[0][d[0]] if L[0][d[0]] in common else 'N'+L[3][d[0]][1],d[1],d[2])]
        elif d[0]=='c': x=-(d[1]=='1')&M
        else: x=val[d]
        r.append(x)
    w=0
    for m in range(1<<n):
        if v>>m&1:
            q=M
            for j in range(n): q&=r[j] if m>>j&1 else ~r[j]&M
            w|=q
    memo[k]=w; return w
# the unlike LUTs that are seen from outside (by a register or a part both have): compared by name
bits=1<<16; M=(1<<bits)-1; same=un=0; miss=[]
for k in ua:
    nm=LA[3][k][1]
    if not LA[2][k]: miss.append(nm); continue
    if nm not in NB: miss.append(nm); continue
    o=set(); leaves(LA,k,o,set()); o2=set(); leaves(LB,NB[nm],o2,set()); val={}
    ol=sorted(o|o2,key=repr)
    for i,x in enumerate(ol): val[x]=random.getrandbits(bits) if len(ol)>16 else sum(((1<<(1<<i))-1)<<(1<<i)+((2<<i)*j) for j in range(bits>>i+1))
    r=ev(LA,k,val,{})==ev(LB,NB[nm],val,{}); same+=r; un+=not r
    if not r and un<5: print('unlike function',nm,len(o),len(o2),len(o^o2))
print('of the unlike LUTs: the same function',same,'another function',un,'no partner',len(miss),miss[:5]); print('their inputs, at most',max(len(ol) for _ in [0]) if ua else 0)
# the unlike registers: every input as a function
ok=no=0; sizes=C.Counter()
def pats(o):      # all combinations up to 22 signals, else a million random ones
    global M
    n=len(o); sizes[n]+=1
    if n>22: M=(1<<(1<<20))-1; return {x:random.getrandbits(1<<20) for x in o}
    N=1<<n; M=(1<<N)-1; v={}
    for i,x in enumerate(sorted(o,key=repr)):
        w=((1<<(1<<i))-1)<<(1<<i); k=2<<i
        while k<N: w|=w<<k; k*=2
        v[x]=w
    return v
def fn(L,d,o,val=None):
    if len(d)==3 and L[2][d[0]] and L[0][d[0]] not in common:
        if val is None: leaves(L,d[0],o,set()); return
        return ev(L,d[0],val,{})
    x=(L[0][d[0]] if L[0][d[0]] in common else 'N'+L[3][d[0]][1],d[1],d[2]) if len(d)==3 else d
    if val is None: o.add(x); return
    return val[x]
for k in ua:
    nm=LA[3][k][1]
    if LA[2][k]: continue
    if nm not in NB: print('no partner',nm); no+=1; continue
    for (p,e),(p2,e2) in zip(sorted(LA[1][k]),sorted(LB[1][NB[nm]])):
        for d,d2 in zip(e,e2):
            o=set(); fn(LA,d,o); fn(LB,d2,o); val=pats(o)
            if fn(LA,d,o,val)==fn(LB,d2,o,val): ok+=1
            else: no+=1; print('unlike input',nm,p)
print('inputs of the unlike registers: the same function',ok,'not',no,'signals:',dict(sizes))
