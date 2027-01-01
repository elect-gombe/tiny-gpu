# offline: quads put together with OPEN waiting quads, at most K sources, mirror set, same row or not
import sys
MV={'-':(0,),'x':(0,1),'y':(0,2),'xy':(0,1,2,3)}
def mir(m,v): return sum(1<<(b^v) for b in range(4) if m>>b&1)
for d in sys.argv[1:]:
    Q=[tuple(map(int,l.split())) for l in open(d+'/quads.txt') if len(l.split())==5]; n=len(Q); print(d.split('/')[-1],n)
    for op in (1,2,4):
        for K in (2,4):
            for row in (0,1):
                o=[]
                for mv in MV:
                    c=0; g=[]
                    for r,s,x,y,m in Q:
                        ok=0
                        for e in reversed(g):
                            if e[0]!=(r,s) or e[2]>=K or (row and e[3]!=y): continue
                            for v in MV[mv]:
                                if not e[1]&mir(m,v): e[1]|=mir(m,v); e[2]+=1; ok=1; break
                            if ok: break
                        if not ok: c+=1; g.append([(r,s),m,1,y]); g=g[-op:]
                    o.append('%s %.1f'%(mv,100*c/n-100))
                print('  open %d, sources %d, %s:'%(op,K,'same row' if row else 'any row '),'  '.join(o))
