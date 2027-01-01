# pair_ops.py IN.s OUT.s [first-last ..] : loads of two words that stand side by side (8 bytes aligned, the same base) become LD2; registers are given out anew (the two of a pair: even, odd).
# A value's life is taken from its first to its last place in the text (no loops), so the other side of a branch never loses one
import sys,re
L0=[l for l in open(sys.argv[1]).read().replace('\r','').split('\n') if l.split(';')[0].strip()]; L=[l.split(';')[0].rstrip() for l in L0]; SAME={n for n,l in enumerate(L0) if ';=' in l}      # (;= : the result stays in the register of the operand of the same name)
REG=re.compile(r'\b([RF])(\d+)\b'); SPEC={('R',29),('R',30),('R',31)}
class I: pass
def parse(l):
    i=I(); i.t=l; i.lab=l.strip().endswith(':'); i.d=[]; i.u=[]; i.op=''
    if i.lab: return i
    s=l.strip(); i.op=s.split()[0]; i.r=[(m.group(1),int(m.group(2)),m.start(),m.end()) for m in REG.finditer(l) if m.start()>l.index(i.op)+len(i.op)-1]
    nd=i.op.split('.')[0] in('ST','ST4','VOTE','BRALL','BR','BNZ','BZ','JOIN','EXIT','EMIT','RET')
    if i.op[:3] in('LD4','LDQ'):
        e=l.index('}'); i.d=[k for k,x in enumerate(i.r) if x[2]<e]; i.u=[k for k,x in enumerate(i.r) if x[2]>e]; return i
    for k,x in enumerate(i.r):
        if k==0 and not nd:
            i.d.append(0)
            if i.op.split('.')[0] in('CMOV','FMAC'): i.u.append(0)
        else: i.u.append(k)
    return i
P=[parse(l) for l in L]; lab={p.t.strip()[:-1]:n for n,p in enumerate(P) if p.lab}
def succ(n):
    p=P[n]; o=[] if p.op in('BR','EXIT') else [n+1]
    if p.op in('BR','BRALL','BNZ','BZ'): o+=[lab[x] for x in re.findall(r'\bL\w+\b',p.t)]
    return [x for x in o if x<len(P)]
# who reaches whom
IN=[{} for _ in P]; W=[0]; 
ch=True
while ch:
    ch=False
    for n,p in enumerate(P):
        o={k:set(v) for k,v in IN[n].items()}
        for k in p.d: o[p.r[k][:2]]={n}
        for s in succ(n):
            for r,v in o.items():
                c=IN[s].setdefault(r,set())
                if not v<=c: c|=v; ch=True
par={}
def find(x):
    par.setdefault(x,x)
    while par[x]!=x: x=par[x]
    return x
web=[{} for _ in P]
for n,p in enumerate(P):
    for k in p.u if not p.lab else []:
        r=p.r[k][:2]
        if r in SPEC: continue
        src=IN[n].get(r); assert src,('not written before',p.t)
        a=find((next(iter(src)),r)); 
        for s in src: par[find((s,r))]=a
for n,p in enumerate(P):
    if p.lab: continue
    for k in p.u:
        r=p.r[k][:2]
        if r not in SPEC: web[n][k]=(next(iter(IN[n][r])),r)
    for k in p.d:
        r=p.r[k][:2]
        if k in web[n]: par[find((n,r))]=find(web[n][k])
        if n in SAME:
            for j in p.u:
                if p.r[j][:2]==r: par[find((n,r))]=find(web[n][j])
        web[n][k]=(n,r)
for w in web:
    for k in w: w[k]=find(w[k])
# pairs
LD=re.compile(r'\s*LD(\.F)? .*\[\w+(?: \+ #(\d+))?\], @g'); pairs=[]; gone=set(); blk=0; seen={}; B=[]
for n,p in enumerate(P):
    if p.lab or p.op in('BR','BRALL','BNZ','BZ','JOIN','ST','ST.F') or p.op[:3] in('ST4','LD4'): seen={}; continue
    m=LD.match(p.t)
    if not m: continue
    a=int(m.group(2) or 0); key=(web[n][1],p.op); o=a^2
    if (key,o) in seen and not any(f'!{o&~2}'==x for x in sys.argv[3:]): q=seen.pop((key,o)); pairs.append((q,n) if a>o else (n,q)); late='>%d'%(o&~2) in sys.argv[3:]; gone.add(min(q,n) if late else max(q,n))      # (>address: at the place of the second one)
    else: seen[key,a]=n
pos=[]; two={}
if 'L0' in sys.argv[3:]: pairs[:]=[]; gone.clear()
# stores of two words side by side: S in the arguments. (the values: of one file, and none that belongs to another pair)
STO=re.compile(r'\s*ST(\.F)? \[\w+(?: \+ #(\d+))?\], ([RF])\d+, @g'); taken={}; spairs=[]; seen={}
for lo,hi in pairs: taken[web[lo][0]]=taken[web[hi][0]]=(web[lo][0],web[hi][0])
if 'S' in sys.argv[3:]:
    for n,p in enumerate(P):
        if p.lab or p.op in('BR','BRALL','BNZ','BZ','JOIN','LD','LD.F') or p.op[:3] in('ST4','LD4'): seen={}; continue
        m=STO.match(p.t)
        if not m: continue
        a=int(m.group(2) or 0); key=web[n][0]; o=a^2
        if (key,o) in seen:
            q=seen.pop((key,o)); lo,hi=(q,n) if a>o else (n,q); v=(web[lo].get(1),web[hi].get(1))
            if None in v or v[0][1][0]!=v[1][1][0] or v[0]==v[1] or any(taken.get(x,v)!=v for x in v): print('  not a pair:',P[lo].t.strip(),'|',P[hi].t.strip()); continue
            taken[v[0]]=taken[v[1]]=v; gone.add(min(q,n)); spairs.append((max(q,n),v,a&~2))
        else: seen[key,a]=n
for lo,hi in pairs: two[(set((lo,hi))-gone).pop()]=(web[lo][0],web[hi][0],lo)
quad={}
for n,p in enumerate(P):
    if p.op[:3] in('LD4','ST4'):
        b=p.t[p.t.index('{')+1:p.t.index('}')].split(','); ks=[k for k,x in enumerate(p.r) if p.t.index('{')<x[2]<p.t.index('}')]; it=iter(ks); quad[n]=[None if x.strip()=='_' else web[n][next(it)] for x in b]; assert len(quad[n])==4 and next(it,None) is None,p.t
life={}
def touch(w,n): a=life.setdefault(w,[n,n]); a[0]=min(a[0],n); a[1]=max(a[1],n)
for n,p in enumerate(P):
    if n in gone: continue
    for k,w in web[n].items(): touch(w,n)
    if n in two: touch(two[n][0],n); touch(two[n][1],n)
mate={}
for a,b,_ in two.values(): mate[a]=(a,b); mate[b]=(a,b)
for n,v,_ in spairs:
    for w in v: touch(w,n)
    mate[v[0]]=mate[v[1]]=v
spair={n:(v,a) for n,v,a in spairs}
for g in quad.values():
    for w in g:
        if w: assert w not in mate,('in two groups',w); mate[w]=tuple(g)
def go(order_key):
    busy={'R':[-1]*29+[10**9]*3+[-1]*32,'F':[-1]*64} if '64' in sys.argv[3:] else {'R':[-1]*29,'F':[-1]*32}; col={}      # the last place of who has it
    for w in sorted(life,key=lambda w:(life[w][0],order_key(w))):
        if w in col: continue
        s=life[w][0]; k=w[1][0]; free=lambda i: busy[k][i]<=s if s not in starts_read else busy[k][i]<=s
        if w in mate:
            g=mate[w]; N=len(g); lo=min(life[x][0] for x in g if x); c=[i for i in range(0,len(busy[k])-N+1,N) if all(x is None or busy[k][i+j]<=lo for j,x in enumerate(g))]
            if not c: return None,(w,s)
            i=c[0] if N==2 else min(c,key=lambda i:sum(x is None and busy[k][i+j]>s for j,x in enumerate(g)))
            for j,x in enumerate(g):
                if x: col[x]=i+j; busy[k][i+j]=life[x][1]
        else:
            c=[i for i in range(len(busy[k])) if free(i)]
            if not c: return None,(w,s)
            lone=[i for i in c if busy[k][i^1 if (i^1)<len(busy[k]) else i]>s] or c; col[w]=lone[0]; busy[k][lone[0]]=life[w][1]
    return col,None
starts_read=set(); col,bad=go(lambda w:0)
if col is None:
    print('no room at',bad,P[bad[1]].t)
    for k in 'RF': live=[sum(1 for w,a in life.items() if w[1][0]==k and a[0]<=n<a[1]) for n in range(len(P))]; print(k,' '.join('%d:%d'%(n,x) for n,x in enumerate(live) if x>=27))
    sys.exit(1)
out=[]
for n,p in enumerate(P):
    if n in gone: continue
    t=p.t
    if not p.lab:
        for k in sorted(web[n],reverse=True):
            a=p.r[k]; t=t[:a[2]]+a[0]+str(col[web[n][k]])+t[a[3]:]
        if n in spair:
            (v0,v1),ad=spair[n]; t='    ST2%s [R%d + #%d], %s%d, @g'%('.F' if v0[1][0]=='F' else '',col[web[n][0]] if 0 in web[n] else 0,ad,v0[1][0],col[v0])
        if n in two:
            a,b,lo=two[n]; x=LD.match(P[lo].t); t=re.sub(r'LD(\.F)? ([RF])\d+',lambda m:'LD2%s %s%d'%(m.group(1) or '',m.group(2),col[a]),t,count=1); ad=x.group(2); t=re.sub(r'\+ #\d+','+ #'+ad,t) if ad else re.sub(r' \+ #\d+','',t)
        if n in quad:
            g=quad[n]; w=next(x for x in g if x); b=col[w]-g.index(w); t=re.sub(r'\{[^}]*\}',w[1][0]+str(b),t)
            if p.op[:3]=='LD4':
                for j,x in enumerate(g):
                    if x is None: assert not any(c==b+j and v[1][0]==w[1][0] and life[v][0]<n<life[v][1] for v,c in col.items()),('a LD4 writes over a register in use',p.t)
    out.append(t)
open(sys.argv[2],'w').write('\n'.join(out)+'\n')
print(len([p for p in P if not p.lab]),'->',len([o for o in out if not o.endswith(':')]),'instructions,',len(pairs),'+',len(spairs),'pairs; registers R',1+max([c for w,c in col.items() if w[1][0]=='R']),'F',1+max([c for w,c in col.items() if w[1][0]=='F'],default=-1))
