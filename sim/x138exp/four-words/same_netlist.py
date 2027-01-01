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
    for r in range(N): S=[H(G[k][0],[(p,[(S[d[0]],d[1],d[2]) if len(d)==3 else d for d in e]) for p,e in sorted(In[k])]) for k in range(len(G))]
    return C.Counter(S),{s:G[k][0].split('|')[0]+' '+G[k][1] for k,s in enumerate(S)}
A,na=sig(load(sys.argv[1],sys.argv[3])); B,nb=sig(load(sys.argv[2],sys.argv[3])); a,b=A-B,B-A
print('parts',sum(A.values()),sum(B.values()),'only in the first',sum(a.values()),'only in the second',sum(b.values()))
for d,n in((a,na),(b,nb)): print([n[s][-80:] for s in list(d)[:6]])
