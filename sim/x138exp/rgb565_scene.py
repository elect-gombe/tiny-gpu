# rgb565_scene.py SHC SIM OLD_PS.s SCENE_PREFIX OUT_PREFIX FRAMES..: a recorded frame with the drawing program of mmd_ps_new.s
# scene: m_final_F -> x_final_F: the pixel program with MOD565 / HADD565, the light's table as 565 in its first rows
import os,sys,re
SHC,SIM,OLDS,SCENES,OUT=sys.argv[1:6]; sys.path[:0]=[SHC,SIM]
sys.dont_write_bytecode=True
import k138,sbann
NEW=open(os.path.dirname(os.path.abspath(__file__))+'/mmd_ps_new.s').read(); OLD=open(OLDS).read()
info=sbann._info
def info2(w,fr=False):
    if w>>28&15==14 and w>>10&3==1 and w>>35&7: I=lambda n:('i',n); return ('fp',{I(w>>18&31)}|({I(w>>13&31)} if w>>35&7 in(2,5,6) else set()),{I(w>>23&31)})
    return info(w,fr)
sbann._info=info2
def px(l):
    m=re.match(r'\s*(MOD565|HADD565)\s+R(\d+), R(\d+), R(\d+)',l)
    return 0xE<<28|int(m[2])<<23|int(m[3])<<18|int(m[4])<<13|1<<12|1<<10|({'MOD565':5,'HADD565':6}[m[1]]<<3)<<32 if m else None
def words(t):
    L=[x.split(';')[0].rstrip() for x in t.split('\n')]; L=[x for x in L if x.strip()]
    enc=k138.words('\n'.join('    MOV R1, R2' if px(x) else x for x in L)); ws=[px(x) or w for x,(s,w) in zip(L,enc) if not s.endswith(':')]; assert None not in ws
    return [x>>k&0xFFFFFFFF for x in sbann.annotate(ws,True) for k in(0,32)]
o,n=words(OLD),words(NEW); print('instructions',len(o)//2,'->',len(n)//2)
for f in sys.argv[6:]:
    s=SCENES+f; d=OUT+f; os.makedirs(d,exist_ok=True)
    F=open(s+'/frame.hex').read().split(); b=F.index('@100000')+1; W=lambda a:b+a-0x100000
    at=W(0x140C00); assert [int(x,16) for x in F[at:at+len(o)]]==o, 'not the same program'
    F[at:at+len(o)]=['%08x'%x for x in n+[0]*(len(o)-len(n))]
    def tx(r,c,v=None):
        i=((r>>3)*32+(c>>3))*64+(r&7)*8+(c&7); k=W(0x100000+i//2); w=int(F[k],16); s=16*(i&1)
        if v is None: return w>>s&0xFFFF
        F[k]='%08x'%(w&~(0xFFFF<<s)|v<<s)
    R=[r for r in range(240) if all(1<=tx(r,c)&1023<=32 and 1<=tx(r,c)>>10<=32 and 1<=tx(r+16,c)<=64 for c in range(80,96))]; print('rows of the table',R)
    ok=lambda r,c: 0<=c<256 and 1<=tx(r,c)&1023<=32 and 1<=tx(r,c)>>10<=32 and 1<=tx(r+16,c)<=64
    V=[]; E=set()
    for r in R:
        a,b_=80,95
        while ok(r,a-1): a-=1
        while ok(r,b_+1): b_+=1
        E.add((a,b_)); V+=[(r,c,(tx(r,c)&1023)-1<<11|tx(r+16,c)-1<<5|(tx(r,c)>>10)-1) for c in range(a,b_+1)]
    print('columns',E)
    for v in V: tx(*v)
    open(d+'/frame.hex','w').write('\n'.join(F)+'\n')
    for g in os.listdir(s):
        if g in('cmds.txt','prog.hex','prog2.hex','dmix.hex','tri.hex'): os.system('ln -sf %s/%s %s/'%(s,g,d))
