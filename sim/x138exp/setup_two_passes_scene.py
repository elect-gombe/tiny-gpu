# apscene.py DST_PREFIX MODE FRAMES: recorded frames with the setup in two passes. MODE mixed: the list in the pairs' order; kinds: those with a texture first, then the plain ones
import os,sys
sys.dont_write_bytecode=True; E=os.path.expanduser; O=E('~/nb/shn/tools'); sys.path[:0]=[O+'/tools/shc',O+'/sim']
import k138,sbann
def words(f): return [x>>k&0xFFFFFFFF for x in sbann.annotate([w for s,w in k138.words('\n'.join(y for y in (x.split(';')[0].rstrip() for x in open(f)) if y.strip())) if not s.endswith(':')],True) for k in(0,32)]
dst,mode,fr=sys.argv[1:4]
for f in fr.split():
    s=E('~/nb/x_final_'+f); d=E(dst+f); os.makedirs(d,exist_ok=True); F=open(s+'/frame.hex').read().split(); ia,ib=F.index('@80000')+1-0x80000,F.index('@100000')+1-0x100000
    at=lambda k: k+(ia if k<0x100000 else ib); g=lambda k:int(F[at(k)],16)
    def w(k,v): F[at(k)]='%08x'%(v&0xFFFFFFFF)
    c,h=words(E('~/nb/shn/c_mmd_cull.s')),words(E('~/nb/shn/c_mmd_heavy.s')); assert max(len(c),len(h))<=1024; old=[g(0x141400+i) for i in range(len(c))]
    for i in range(1024): w(0x141400+i,c[i] if i<len(c) else 0); w(0x142400+i,h[i] if i<len(h) else 0)
    Y=[int(x,16) for x in open(E('~/nb/t/xd_new%s/ytab.txt'%f))]; v=[q for q,y in enumerate(Y) if not y>>31]
    plain=lambda q: g(0x117000+2*q+1)>>15&1
    if mode=='kinds':
        a=[q for q in v if not plain(q)]; b=[q for q in v if plain(q)]; v=a+[-1]*(-len(a)%16)+b
    v+=[-1]*(-len(v)%16)
    for i,q in enumerate(v): assert g(0x1E0000+i)==0; w(0x1E0000+i,q)
    k=0x80168; last=None
    while g(k):
        assert g(k+6)==0x141400; last=k; k+=24
    t=[g(last+i) for i in range(24)]; w(last,2); z=next(i for i in range(7,24) if t[i]==14*992)
    for j,n in enumerate(range(0,len(v),992)):
        p=k+24*j; assert not any(g(p+i) for i in range(24)); q=list(t); q[0]=2; q[1]=min(992,len(v)-n); q[6]=0x142400; q[z]=n
        for i in range(24): w(p+i,q[i])
    w(p,3); open(d+'/frame.hex','w').write('\n'.join(F)+'\n'); print(f,mode,'visible',sum(x>=0 for x in v),'plain',sum(plain(x) for x in v if x>=0),'second warps',len(v)//16,'word of the first pair',z)
    for n in('cmds.txt','prog.hex','prog2.hex','dmix.hex','tri.hex'):
        if os.path.exists(s+'/'+n): os.system('ln -sf $(readlink -f %s/%s) %s/'%(s,n,d))
