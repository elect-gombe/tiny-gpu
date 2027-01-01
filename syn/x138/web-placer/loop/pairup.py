# pairup.py DIR [WANT] : registers that have no LUT in front of them get a LUT to share the slot with (DIR/npair gets a group for each): first one that takes the register's output, then one near with a common wire.
# Gowin takes a LUT and a register that have nothing to do with each other in one slot, the register's input goes straight in (gw/try_xd)
import sys,collections,shutil,os
sys.argv0=list(sys.argv); D=sys.argv[1]; want=int(sys.argv[2]) if len(sys.argv)>2 else 10**9; V=[list(map(int,l.split())) for l in open(D+'/h.pl')]
src=open('new/tools/export.py').read(); src=src[:src.index('\npos=[None]*len(cells)')]; sys.argv=['export.py',D+'/net.vg','-','']; g={'__file__':'new/tools/export.py'}; exec(src,g); cells,nets,OUTP=g['cells'],g['nets'],g['OUTP']; kind=[c[1] for c in cells]
if not os.path.exists(D+'/npair.before'): shutil.copy(D+'/npair',D+'/npair.before')
T=open(D+'/npair.before').read().split('\n'); seen=set()
for l in T:
    if l[:1]=='g': seen.update(map(int,l.split()[2::2]))
ff={i for i,k in enumerate(kind) if i not in seen and k[:3]=='DFF' and not cells[i][3].startswith('rvo_')}; lut={i for i,k in enumerate(kind) if i not in seen and k[:3]=='LUT' and k[3:4].isdigit() and len(k)==4}
NODIST=bool(os.environ.get('NODIST')); d=lambda a,b: 0 if NODIST else abs(V[a][1]-V[b][1])+abs(V[a][2]-V[b][2]); C=[]
for n,ps in nets.items():
    o=[i for i,p in ps if p.rstrip('~') in OUTP or p in OUTP]; L=[i for i,p in ps if i in lut and i not in o]
    if len(ps)>40: continue
    for f in {i for i,p in ps if i in ff}:
        q=f in o
        for l in L: C.append(((0 if q else 6)+d(f,l)+.3*len(ps),q,f,l))
C.sort(key=lambda t:t[0]); P={}; used=set(); by=collections.Counter()
for c,q,f,l in C:
    if len(P)>=want or c>24: break
    if f in P or l in used: continue
    P[f]=l; used.add(l); by['takes its output' if q else 'shares a wire']+=1
near=int(sys.argv0[3]) if len(sys.argv0)>3 else 6; B=collections.defaultdict(set)      # the rest: the nearest LUT that is still alone
for l in lut-used: B[V[l][1],V[l][2]].add(l)
R=sorted(((abs(a)+abs(b),a,b) for a in range(-near,near+1) for b in range(-near,near+1) if abs(a)+abs(b)<=near))
for f in [] if NODIST else sorted(ff-set(P)):
    if len(P)>=want: break
    for _,a,b in R:
        q=B.get((V[f][1]+a,V[f][2]+b))
        if q: l=q.pop(); P[f]=l; by['only near']+=1; break
line=next(l for l in T if l[:1]=='g'); print('example of a group line:',line[:60])
open(D+'/npair','w').write('\n'.join([x for x in T if x]+['g 2 %d 0 %d 0'%(l,f) for f,l in P.items()])+'\n')
print('registers alone',len(ff),'LUTs alone',len(lut),'paired',len(P),dict(by),'| left alone',len(ff)-len(P))
