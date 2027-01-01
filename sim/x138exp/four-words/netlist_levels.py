# netlist_levels.py NET.vg OUT.json TOP : LUT levels before every register / memory, and which register each LUT feeds, from Gowin's synthesized netlist (modules under TOP flattened; encrypted parts are skipped, not read)
import re,sys,json,collections
sys.setrecursionlimit(10000); C=collections
txt=open(sys.argv[1],encoding='utf-8',errors='replace').read(); txt=re.sub(r'`pragma protect begin_protected.*?`pragma protect end_protected','',txt,flags=re.S); top=sys.argv[3]
mods={m[1]:m[0] for m in re.finditer(r'^module (\S+) \(.*?^endmodule',txt,re.S|re.M)}; del txt
ID=r'(?:\\\S+ ?|[A-Za-z_][\w$]*)(?:\s*\[\d+(?::\d+)?\])?'; cache={}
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
    I=[]
    for m in re.finditer(r'^  ([A-Za-z_]\w*) (\\\S+|\w+)\s*\(\s*\n(.*?)^\);',t,re.S|re.M):
        I.append((m[1],m[2],[(p[1].strip(),bits(p[2])) for p in re.finditer(r'\.(\\\S+\s?|\w+)\s*\(((?:[^()]|\\\S+)*?)\)(?=,|\s*$|\s*\n)',m[3])]))
    al=[(bits(m[1]),bits(m[2])) for m in re.finditer(r'^\s*assign (.+?) = (.+?);',t,re.M)]
    cache[n]=(I,al,W,D,bits); return cache[n]
par={}
def find(x):
    while par.get(x,x)!=x: par[x]=par.get(par[x],par[x]); x=par[x]
    return x
def join(a,b): 
    a,b=find(a),find(b)
    if a!=b: par[a]=b
G=[]; bad=0
def flat(n,p):
    global bad
    I,al,W,D,bits=parse(n)
    for a,b in al:
        for x,y in zip(a,b): join(p+x,p+y)
    for ty,nm,C_ in I:
        if ty in mods:
            q=p+nm+'/'; flat(ty,q); bb=parse(ty)[4]
            for pin,e in C_:
                k=bb(pin if pin[0]!='\\' else pin)
                if len(k)!=len(e): bad+=1
                for x,y in zip(k,e): join(q+x,p+y)
        else: G.append((ty,p+nm,[(pin,[p+x if x not in'01' else x for x in e]) for pin,e in C_]))
flat(top,'')
drv={}; OUT={'F','O','Q','DO','SUM','COUT','DOA','DOB','DOUT','CASO','SO'}
for k,(ty,nm,c) in enumerate(G):
    for pin,e in c:
        if pin in OUT or pin.startswith('DO'):
            for x in e: drv[find(x)]=(k,pin)
comb=lambda ty:ty.startswith(('LUT','MUX2','ALU','INV')) or ty.startswith('RAM16'); INP={k:{p:e for p,e in c} for k,(t,n,c) in enumerate(G)}
memo={}
def lev(x):
    x=find(x)
    if x in memo: return memo[x]
    memo[x]=(0,x); d=drv.get(x)
    if not d: return memo[x]
    k,pin=d; ty=G[k][0]; c=INP[k]
    if not comb(ty): return memo[x]
    own=1 if ty.startswith(('LUT','ALU','RAM16')) else 0; best=(0,x)
    for p,e in c.items():
        if p in OUT or p.startswith('DO') or (ty.startswith('RAM16') and not p.startswith(('RAD','AD'))): continue
        for y in e:
            if y in'01': continue
            l=lev(y); v=(l[0]+(0 if ty=='ALU' and p=='CIN' else own),l[1])
            if v[0]>best[0]: best=v
    memo[x]=best; return best
stem=lambda s:re.sub(r'\d+','#',re.sub(r'_(s|G|ins)\d+$|_\d+_s\d+$','',s)).replace('\\','')
E=C.defaultdict(lambda:[0,0,'']); feed=C.Counter(); seen=set()
def cone(x,s):
    st=[x]
    while st:
        y=find(st.pop()); d=drv.get(y)
        if not d or d[0] in seen or not comb(G[d[0]][0]): continue
        seen.add(d[0])
        if G[d[0]][0].startswith('LUT'): feed[s]+=1
        for p,e in INP[d[0]].items():
            if p not in OUT and not p.startswith('DO'): st+=[z for z in e if z not in'01']
for k,(ty,nm,c) in enumerate(G):
    if ty in('VCC','GND') or (comb(ty) and not ty.startswith('RAM16')): continue
    for p,e in c:
        if p in OUT or p.startswith(('DO','CLK','RAD')) or ty.startswith('RAM16S') and p.startswith('RAD'): continue
        for x in e:
            if x in'01': continue
            s=stem(nm)+'.'+re.sub(r'\d+','',p); l=lev(x); q=E[s]; q[1]+=1
            if l[0]>q[0]: q[0]=l[0]; q[2]=l[1]
            cone(x,s)
n=C.Counter(t for t,_,_ in G); print(len(G),'parts; ports of other width',bad,{t:n[t] for t in('LUT2','LUT3','LUT4','ALU','DFFRE','RAM16SDP4')}, 'deepest',max(v[0] for v in E.values()), 'LUTs placed',sum(feed.values()))
json.dump({'E':E,'feed':feed},open(sys.argv[2],'w'))
