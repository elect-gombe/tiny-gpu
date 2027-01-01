# emit.py DIR.. : other shapes than 2x2 handed from the rasterizer to the lanes, counted offline from the quads behind the early depth test (quads.txt: row, slot, x, y, mask; x, y in pixels of the quad's corner)
# every unit carries one triangle's constants; lanes used = units * size
import sys,collections
for d in sys.argv[1:]:
    Q=[tuple(map(int,l.split())) for l in open(d+'/quads.txt') if len(l.split())==5]; px=sum(bin(q[4]).count('1') for q in Q); n=4*len(Q); R=[('2x2 (now)',n,4)]
    R.append(('1x2 across',2*sum((q[4]&3>0)+(q[4]>>2>0) for q in Q),2)); R.append(('1x2 down',2*sum((q[4]&5>0)+(q[4]&10>0) for q in Q),2)); R.append(('1 pixel',px,1))
    s=2 if all(q[2]%2==0 for q in Q) else 1
    for nm,kx,ky in(('4x2',2,1),('4x4',2,2)):
        g=0; last={}
        for i,(r,t,x,y,m) in enumerate(Q):
            k=(r,t,x//(s*kx),y//(s*ky))
            if k not in last or i-last[k]>8: g+=1
            last[k]=i
        R.append((nm,g*4*kx*ky,4*kx*ky))
    print(d.split('/')[-1],'pixels',px,'x step',s); [print('   %-11s lanes %8d  %+6.1f %%   sets of constants a warp %2d'%(a,b,100*b/n-100,16//c)) for a,b,c in R]
