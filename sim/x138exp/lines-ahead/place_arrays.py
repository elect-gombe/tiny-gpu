import sys; from place_lines import load; from bisect import bisect_right
from collections import Counter
B=[0x400000,0x420000,0x428000,0x450e00,0x45c000,0x478000,0x4e6a80,0x4f1000,0x4f5000,0x50c000,0x6cc000,0x7bc000,0x7d0700,0x7e8000]; BL=[b>>7 for b in B]
T={s:load(s)[2] for s in ('uf_245','uf_90')}
def pre(s): return [(p,w,a,bisect_right(BL,a)-1) for p,w,a in T[s]]
Q={s:pre(s) for s in T}
def run(s,sh,h=None):
    c=[-1]*256; m=Counter()
    for p,w,a,b in Q[s]:
        i=(a+sh[b] if h is None else h(a))&255
        if c[i]!=a: c[i]=a; m[p,w]+=1
    return m
V='1410';S='1414'
def show(n,m): print('%-34s'%n,'vertices R %5d  setup R %5d W %5d  all %d'%(m[V,False],m[S,False],m[S,True],sum(m.values())))
z=[0]*len(B)
for s in T:
    m=run(s,z); show(s+' as it is',m)
    for b in range(len(B)):
        r=Counter(); r2=Counter()
    for n,h in (('xor bits 8-15',lambda a:a^(a>>8)),('xor >>8, >>12',lambda a:a^(a>>8)^(a>>12)),('xor 4 high bits',lambda a:a^((a>>8&15)<<4)),('a + 37*(a>>8)',lambda a:a+37*(a>>8))): show(s+' '+n,run(s,z,h))
# arrays: how many accesses, distinct lines
for b in range(len(B)):
    x=[(p,w,a) for p,w,a,k in Q['uf_245'] if k==b]; print('array %x'%B[b],{(p,'W' if w else 'R'):(sum(1 for q in x if q[:2]==(p,w)),len({q[2] for q in x if q[:2]==(p,w)})) for p,w in {q[:2] for q in x}})
sh=z[:]; best=sum(run('uf_245',sh).values())
for rnd in range(2):
    for b in range(1,len(B)):
        for d in range(0,256,16):
            t=sh[:]; t[b]=d; v=sum(run('uf_245',t).values())
            if v<best: best,sh=v,t
    print('round',rnd,sh,best,flush=True)
for s in T: show(s+' arrays moved',run(s,sh))
