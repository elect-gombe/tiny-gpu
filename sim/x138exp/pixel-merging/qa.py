# qa.py DIR: quads after the early depth test: how many 4-lane places and warps with other ways to pack (order kept, offline, warps always full)
import sys,collections
for d in sys.argv[1:]:
    Q=[tuple(map(int,l.split())) for l in open(d+'/quads.txt') if len(l.split())==5]; pc=[bin(i).count('1') for i in range(16)]; px=sum(pc[q[4]] for q in Q); n=len(Q); res=[]
    res.append(('2x2 today',n))
    for win in(1,2,4,8,99):      # merge into one of the last WIN open groups of the same triangle, same place in the quad, pixels not taken
        g=[]; cnt=0
        for r,s,x,y,m in Q:
            for e in reversed(g[-win:]):
                if e[0]==(r,s) and not e[1]&m: e[1]|=m; break
            else: g.append([(r,s),m]); cnt+=1
        res.append(('same place, %d back'%win,cnt))
    for win in(4,8):      # parts: every pixel by itself into the first open group with its place free (a quad may be split)
        g=[]; cnt=0
        for r,s,x,y,m in Q:
            for b in range(4):
                if m>>b&1:
                    for e in g[-win:]:
                        if e[0]==(r,s) and not e[1]>>b&1: e[1]|=1<<b; break
                    else: g.append([(r,s),1<<b]); cnt+=1
        res.append(('same place, split, %d'%win,cnt))
    for mv,nm in(((0,1),'+ mirrored'),((0,1,2,3),'+ mirrored both ways')):      # quad's pixels exchanged left/right (xor 1), up/down (xor 2)
        g=[]; cnt=0
        for r,s,x,y,m in Q:
            done=0
            for e in reversed(g[-4:]):
                if e[0]!=(r,s): continue
                for v in mv:
                    mm=sum(1<<(b^v) for b in range(4) if m>>b&1)
                    if not e[1]&mm: e[1]|=mm; done=1; break
                if done: break
            if not done: g.append([(r,s),m]); cnt+=1
        res.append((nm+', 4 back',cnt))
    c=collections.Counter((r,s) for r,s,x,y,m in Q for _ in range(pc[m])); res.append(('any pixels of a triangle',sum((v+3)//4 for v in c.values())))
    res.append(('1 pixel, any triangle',px/4))
    print(d.split('/')[-1],'quads',n,'pixels',px,'%.2f a quad'%(px/n),'triangles',len(c),'%.1f pixels each'%(px/len(c)),'masks',{k:round(100*v/n) for k,v in collections.Counter(pc[q[4]] for q in Q).items()})
    for a,b in res: print('   %-28s %8d  %6.1f %%  %.2f pixels of 4'%(a,b,100*b/n-100,px/b))
