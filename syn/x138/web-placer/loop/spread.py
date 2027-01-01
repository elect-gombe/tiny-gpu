# spread.py DIR OLD.place : DIR/h.pl with the cells spread so that no region holds more than it has room for. Regions are halved again and again; only what does not fit in its half crosses the cut,
# so cells in tiles with room stay, and the order is kept. Groups move as one. Rows, columns and the hole are those of OLD.place
import sys,re,time,numpy as np
t0=time.time(); D,old=sys.argv[1:3]; W=[list(map(int,l.split())) for l in open(D+'/h.pl')]; N=len(W)
src=open('new/tools/export.py').read(); src=src[:src.index('\npos=[None]*len(cells)')]; sys.argv=['export.py',D+'/net.vg','-','']; g={'__file__':'new/tools/export.py'}; exec(src,g); kind=[c[1] for c in g['cells']]; assert len(kind)==N
wt=[1. if k[:3] in('LUT','ALU','INV') else 8/3 if k.startswith('RAM16') else 0. for k in kind]; grp=[]; seen=set()
for l in open(D+'/npair'):
    if l[0]=='g': m=list(map(int,l.split()[2::2])); grp.append(m); seen.update(m)
soft=lambda k: k[:3] in('LUT','ALU','DFF','RAM','MUX','INV'); grp=[m for m in grp if all(soft(kind[i]) for i in m)]+[[i] for i in range(N) if i not in seen and soft(kind[i])]
ffs=lambda m: sum(kind[i].startswith('DFF') for i in m); w=np.array([max(sum(wt[i] for i in m),.55*ffs(m)) for m in grp]); xy=np.array([[W[m[0]][1],W[m[0]][2]] for m in grp],float); was=xy.copy()
U=np.zeros((112,256))
for f in old.split(","): p=np.fromfile(f,np.uint32); np.add.at(U,(np.minimum(p>>11,111),p>>3&255),1)
R=np.where((U>0).sum(1)>90)[0]; C=np.where((U>0).sum(0)>40)[0]
cap=np.zeros((112,256)); cap[np.ix_(R,C)]=8; cap[11:74,1:31]=0; I=np.zeros((113,257)); I[1:,1:]=cap.cumsum(0).cumsum(1); A=lambda a,b,x,y: I[b,y]-I[a,y]-I[b,x]+I[a,x]
print('groups',len(grp),'demand %.0f'%w.sum(),'room %.0f (%d rows, %d columns)'%(cap.sum(),len(R),len(C)),'full %.0f %%'%(100*w.sum()/cap.sum()))
st=[(0,112,0,256,np.arange(len(grp)))]
while st:
    a,b,x,y,q=st.pop()
    if not len(q): continue
    if b-a==1 and y-x==1: xy[q]=(a,x); continue
    ax=0 if (b-a)*1.6>=(y-x) and b-a>1 or y-x==1 else 1; lo,hi=(a,b) if ax==0 else (x,y); cs=[(A(a,s,x,y) if ax==0 else A(a,b,x,s)) for s in range(lo+1,hi)]; tot=A(a,b,x,y); W0=w[q].sum()
    if tot==0: continue
    k=min(range(len(cs)),key=lambda i:abs(cs[i]-tot/2)); s=lo+1+k; L,Rr=cs[k],tot-cs[k]; full=max(W0/tot,.86 if tot>256 else .95 if tot>32 else 1.)*1.0001
    o=q[np.argsort(xy[q,ax],kind='stable')]; cw=np.cumsum(w[o]); n=int((xy[o,ax]<s).sum())
    hiN=int(np.searchsorted(cw,L*full,side='right')); loN=int(np.searchsorted(cw,W0-Rr*full)); n=min(max(n,min(loN+(cw[loN-1 if loN else 0]<0),len(o))),max(hiN,0)) if hiN>=loN else hiN
    l,e=o[:n],o[n:]; xy[l,ax]=np.minimum(xy[l,ax],s-1); xy[e,ax]=np.maximum(xy[e,ax],s)
    st+= [(a,s,x,y,l),(s,b,x,y,e)] if ax==0 else [(a,b,x,s,l),(a,b,s,y,e)]
dl=np.abs(xy-was).sum(1)
for m,d in zip(grp,(xy-was).astype(int)):
    for i in m: W[i][1]=min(110,max(1,W[i][1]+int(d[0]))); W[i][2]=min(int(C.max()),max(1,W[i][2]+int(d[1])))
open(D+'/h.pl','w').write(''.join(' '.join(map(str,x))+'\n' for x in W)); print('moved: median %.0f, 75 %% %.0f, 90 %% %.0f, 98 %% %.0f, most %.0f | %.0f s'%(*np.percentile(dl,[50,75,90,98,100]),time.time()-t0))
