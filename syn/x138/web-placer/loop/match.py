# match.py OLD.vg OLD_NAMES.txt OLD.place NEW.vg OUTDIR [SHIFT] : places for a netlist whose numbered cells (n1234_s0) changed their numbers. Named registers and blocks are taken by name; the rest
# by what they are connected to (votes of the matched neighbours over the same pins). Cells of lanes that did not exist take the place of the lane SHIFT below. -> OUTDIR/prev.names, prev.pl
import sys,re,collections,time,numpy as np
t0=time.time(); src=open('new/tools/export.py').read(); src=src[:src.index('\npos=[None]*len(cells)')]
def rd(f):
    sys.argv=['export.py',f,'-','']; g={'__file__':'new/tools/export.py'}; exec(src,g); OUT=g['OUTP']; c=g['cells']; nm=[(x[2]+'/'+x[3]).replace('\\','').strip('/') for x in c]; ty=[x[1] for x in c]
    nb=[[] for _ in c]; cl=lambda p: 'I' if re.fullmatch(r'I\d',p) else p.rstrip('~')
    for n,ps in g['nets'].items():
        d=[(i,p) for i,p in ps if p.rstrip('~') in OUT]; s=[(i,p) for i,p in ps if p.rstrip('~') not in OUT]
        if len(d)!=1: continue
        i,p=d[0]
        for j,q in s:
            nb[j].append((i,cl(q),cl(p),0))
            if len(s)<=40: nb[i].append((j,cl(q),cl(p),1))
    return nm,ty,nb
argv=sys.argv[:]; on,ot,ob=rd(argv[1]); gn,gt,gb=rd(argv[4]); shift=int(argv[6]) if len(argv)>6 else 8
pn=[x for x in open(argv[2],encoding='utf8').read().split('\n') if x]; pp=np.fromfile(argv[3],np.uint32); assert len(pn)==len(pp); P={a:(int(v)>>11,int(v)>>3&255) for a,v in zip(pn,pp)}
num=re.compile(r'(^|/)n\d+_[^/]*$'); oi={a:i for i,a in enumerate(on)}; M={}; U=set()
for i,a in enumerate(gn):
    j=oi.get(a)
    if j is not None and gt[i]==ot[j] and not num.search(a): M[i]=j; U.add(j)
print('cells',len(on),'->',len(gn),'| by name',len(M),'| same number, not trusted',sum(1 for a in gn if num.search(a) and a in oi),'| %.0f s'%(time.time()-t0))
ox=[collections.defaultdict(list) for _ in on]                 # old: (relation) -> cells, from the neighbour's side
for i,l in enumerate(ob):
    for j,q,p,s in l: ox[j][q,p,s].append(i)
todo=[i for i in range(len(gn)) if i not in M]
for r in range(14):
    want=collections.defaultdict(list); need=.6 if r<6 else .4 if r<10 else .25
    for i in todo:
        l=gb[i]; v=collections.Counter(); k=0
        for j,q,p,s in l:
            m=M.get(j)
            if m is None: continue
            k+=1
            x=ox[m].get((q,p,s),())
            for o in x if len(x)<=64 else ():
                if o not in U and ot[o]==gt[i]: v[o]+=1
        if not v: continue
        b=v.most_common(2); o,n=b[0]
        if n>=2 and n>=need*len(l) and (len(b)==1 or b[1][1]<n): want[o].append((n/len(l),i))
        elif r>=6 and n>=1 and n>=need*len(l) and (len(b)==1 or b[1][1]<n): want[o].append((n/len(l)-1,i))
    got=0
    for o,l in want.items(): l.sort(reverse=True); M[l[0][1]]=o; U.add(o); got+=1
    todo=[i for i in todo if i not in M]; print('round',r,'matched',got,'left',len(todo),'%.0f s'%(time.time()-t0),flush=True)
    if got<30 and r>=11: break
pl={i:P[on[o]] for i,o in M.items() if on[o] in P}; lane=re.compile(r'(lane|l|urf|x|ilane|un|by|vmb|fuq|\w+)\[(1[6-9]|2[0-3])\]'); cop=0
for i in todo:
    a=gn[i]; b=lane.sub(lambda m:'%s[%d]'%(m[1],int(m[2])-shift),a)
    if b!=a and b in oi and not num.search(b) and b in P: pl[i]=P[b]; cop+=1
left=[i for i in range(len(gn)) if i not in pl]; print('with a place',len(pl),'of',len(gn),'| copied from the lane below',cop,'| left to the neighbours',len(left)); print(collections.Counter(re.sub(r'\d+','#',gn[i])[-45:] for i in left).most_common(8))
same=sum(1 for i,o in M.items() if num.search(gn[i]) and gn[i]==on[o]); print('numbered cells matched',sum(1 for i in M if num.search(gn[i])),'of them with the same number',same)
open(argv[5]+'/prev.names','w',newline='\n').write('\n'.join('X '+gn[i] for i in pl)+'\n'); open(argv[5]+'/prev.pl','w',newline='\n').write('\n'.join('0 %d %d'%pl[i] for i in pl)+'\n')
