# scratch.py DIR [ROUNDS] : DIR/h.pl from nothing but the netlist (DIR/net.vg, DIR/npair): the least sum of wire (quadratic, reweighted to lengths, conjugate gradients) and the spreading by room in turn, the pull to the
# spread places growing. Fixed: kind 8 (controller, CPU, HDMI pins; those at 0,0 have no place and do not pull). Groups of npair are one body. Block RAMs and multipliers spread among their own sites.
import os,sys,re,time,collections,numpy as np
AL=float(os.environ.get('AL','.02')); PW=float(os.environ.get('PW','1.15')); SEED=int(os.environ.get('SEED','1')); REF=os.environ.get('REF')      # REF: a finished placement to measure by the same ruler
t0=time.time(); D=sys.argv[1]; RO=int(sys.argv[2]) if len(sys.argv)>2 else 34; src=open('new/tools/export.py').read(); src=src[:src.index('\npos=[None]*len(cells)')]; sys.argv=['e',D+'/net.vg','-','']; g={'__file__':'new/tools/export.py'}; exec(src,g); cells,nets=g['cells'],g['nets']; kind=[c[1] for c in cells]
H=[list(map(int,l.split())) for l in open(D+'/h.pl')]; N=len(H); assert N==len(cells); K=np.array([h[0] for h in H])
body=np.full(N,-1); grp=[]; off=np.zeros((N,2))
for l in open(D+'/npair'):
    if l[0]=='g':
        m=list(map(int,l.split()[2:])); q=[i for i in m[::2] if body[i]<0]
        for i,o in zip(m[::2],m[1::2]):
            if body[i]<0: body[i]=len(grp); off[i,1]=o
        grp.append(q)
for i in range(N):
    if body[i]<0: body[i]=len(grp); grp.append([i])
G=len(grp); cls=np.zeros(G,int)      # 0 logic, 1 block RAM, 2 multiplier, 3 fixed
for b,m in enumerate(grp):
    k=K[m]; cls[b]=3 if (k==8).any() else 1 if (k==4).any() else 2 if ((k==5)|(k==6)).any() else 0
def need(m):
    k=[kind[i] for i in m]; l=sum(x[:3] in('LUT','INV') for x in k); a=sum(x[:3]=='ALU' for x in k); r=sum(x[:3]=='RAM' for x in k); f=sum(x[:3]=='DFF' for x in k); return max(l+(a+1 if a else 0)+6*r,f if not(l or a or r) else 0,.55*f)
w=np.array([need(m) if cls[b]==0 else float(sum(2 if K[i]==6 else .5 if kind[i]=='MULT12X12' else 1 for i in m)) for b,m in enumerate(grp)]); fix=cls==3; xy=np.zeros((G,2)); xy[fix]=[H[m[0]][1:3] for b,m in enumerate(grp) if fix[b]]; no=fix&(xy.sum(1)==0)
E1=[];E2=[];EW=[]; star=G; 
for n,ps in nets.items():
    b=sorted({int(body[i]) for i,_ in ps}); b=[x for x in b if not no[x]]; p=len(b)
    if p<2 or p>300: continue
    if p<=4:
        for i in range(p):
            for j in range(i): E1.append(b[i]);E2.append(b[j]);EW.append(2/p/(p-1)*(p-1)/1.)
    else:
        for x in b: E1.append(star);E2.append(x);EW.append(1.)
        star+=1
M=star; E1=np.array(E1);E2=np.array(E2);EW=np.array(EW)
# small multipliers of one chain in a row
U=(112,256); cap=np.zeros((3,)+U); y,x=np.mgrid[0:112,0:256]; hole=(y>=11)&(y<=73)&(x<=31); cap[0]=8*((y>=3)&(y<=108)&(y%9!=1)&(x>=3)&(x<=180)&~hole)
Es={'re':re}; e=open('new/emit.py').read(); exec(e[e.index('def bram('):e.index('R = int(')],Es); exec(e[e.index('def site('):e.index('for i, ((tn')],Es); shut=set(open('N1.rams').read().split())
for yy,k0 in((10,0),(28,2),(46,1),(64,1),(82,2),(100,0)):
    for k in range(k0,60-k0):
        try: s=Es['site'](yy,k)
        except Exception: s=None
        if s and s not in shut and not(11<=yy<=73 and 3*k+2<=31): cap[1,yy,3*k+2]=1
for yy in(19,37,55,73,91):
    for k in range(58 if yy==55 else 60):
        q=3*(k+2*(yy==55 and k>28))+2
        if not(11<=yy<=73 and q<=31): cap[2,yy,q]=1
I=np.zeros((3,113,257)); I[:,1:,1:]=cap.cumsum(1).cumsum(2)
print('bodies',G,'edges',len(E1),'full: logic %.0f %%, block RAM %.0f %%, multipliers %.0f %%'%tuple(100*w[cls==c].sum()/cap[c].sum() for c in range(3)),'%.0f s'%(time.time()-t0),flush=True)
def spread(P,c,mini,fill):
    J=I[c]; A=lambda a,b,x,y:J[b,y]-J[a,y]-J[b,x]+J[a,x]; o=np.where(cls==c)[0]; Q=P.copy(); st=[(0,112,0,256,o)]
    while st:
        a,b,x,y,q=st.pop(); tot=A(a,b,x,y)
        if not len(q) or tot==0: continue
        Wq=w[q].sum()
        if (b-a)<=mini and (y-x)<=mini and Wq<=tot*1.02 or (b-a==1 and y-x==1):
            Q[q,0]=np.clip(Q[q,0],a,b-1); Q[q,1]=np.clip(Q[q,1],x,y-1); continue
        ax=0 if (b-a)*1.6>=(y-x) and b-a>1 or y-x==1 else 1; lo,hi=(a,b) if ax==0 else (x,y); s=np.arange(lo+1,hi); cs=J[s,y]-J[a,y]-J[s,x]+J[a,x] if ax==0 else J[b,s]-J[a,s]-J[b,x]+J[a,x]
        k=int(np.argmin(np.abs(cs-tot/2))); s=lo+1+k; L=cs[k]; R=tot-L; f=max(Wq/tot,fill if tot>300 else min(1,fill+.1) if tot>40 else 1.)*1.0001
        t=q[np.argsort(Q[q,ax],kind='stable')]; cw=np.cumsum(w[t]); n=int((Q[t,ax]<s).sum()); mx=int(np.searchsorted(cw,L*f,side='right')); mn=int(np.searchsorted(cw,Wq-R*f,side='left'))+(Wq>R*f); n=min(max(n,min(mn,mx)),mx)
        l,r=t[:n],t[n:]
        # inside each half keep the picture, squeezed evenly, where something had to cross the cut
        for u,v,z in((l,lo,s),(r,s,hi)):
            if len(u):
                m0,m1=Q[u,ax].min(),Q[u,ax].max()
                if m0<v or m1>z-.01: lo2,hi2=max(m0,v) if m0>=v else v,min(m1,z-.01) if m1<=z-.01 else z-.01; Q[u,ax]=lo2+(Q[u,ax]-m0)*(hi2-lo2)/max(m1-m0,1e-6)
        st+=[(a,s,x,y,l),(s,b,x,y,r)] if ax==0 else [(a,b,x,s,l),(a,b,s,y,r)]
    return Q
P=np.zeros((M,2)); P[:]=[56,95]; P[:G][fix]=xy[fix]; rng=np.random.default_rng(SEED); P[~np.r_[fix,np.zeros(M-G,bool)]]+=rng.normal(0,2,(M-fix.sum(),2)); mov=np.ones(M,bool); mov[:G]=~fix; mv=mov[:,None].astype(float)
def solve(P,anch,al,it):
    X=P.copy()
    for ax in(0,1):
        d=np.abs(P[E1,ax]-P[E2,ax])+1.5; W=EW/d; dg=np.bincount(E1,W,M)+np.bincount(E2,W,M)+1e-9; a=np.zeros(M); 
        if anch is not None: a[:G]=al*np.where(fix,0,1)/(np.abs(P[:G,ax]-anch[:,ax])+1.5)*DG
        dg=dg+a; rhs=np.zeros(M)
        if anch is not None: rhs[:G]=a[:G]*anch[:,ax]
        mm=mov.astype(float); A=lambda v:dg*v-np.bincount(E1,W*v[E2],M)-np.bincount(E2,W*v[E1],M)
        v=X[:,ax].copy(); r=(rhs-A(v))*mm; z=r/dg; p=z.copy(); rz=r@z
        for _ in range(it):
            q=A(p)*mm; al_=rz/max(p@q,1e-12); v+=al_*p; r-=al_*q; z=r/dg; n=r@z
            if n<1e-5*M*.001: break
            p=z+(n/rz)*p; rz=n
        X[:,ax]=v
    return X
def wire(P): return sum((np.abs(P[E1,a]-P[E2,a])*EW).sum() for a in(0,1))
DG=(np.bincount(E1,EW,M)+np.bincount(E2,EW,M))[:G]
if REF:
    p=np.fromfile(REF,np.uint32); R=P.copy(); R[:G]=[[p[m[0]]>>11,p[m[0]]>>3&255] for m in grp]; R[:G][fix]=xy[fix]; q=E1>=G; c=np.bincount(E1[q],minlength=M)[G:]
    for a in(0,1): R[G:,a]=np.bincount(E1[q],R[E2[q],a],M)[G:]/np.maximum(c,1)
    print('the finished placement by this ruler %.0f'%wire(R))
for _ in range(4): P=solve(P,None,0,60)
print('free',round(wire(P)),'%.0f s'%(time.time()-t0),flush=True); S=None
for r in range(RO):
    Q=P[:G].copy(); Q[:,0]=np.clip(Q[:,0],1,110); Q[:,1]=np.clip(Q[:,1],1,181)
    for c,mini,fill in((0,6 if r<RO-6 else 3,.86),(1,1,1.),(2,1,1.)): T=spread(Q,c,mini,fill); Q[cls==c]=T[cls==c]
    S=P.copy(); S[:G]=Q
    for _ in range(3):      # the nets' own points follow
        s=E1>=G; c=np.bincount(E1[s],minlength=M)[G:]; 
        for a in(0,1): S[G:,a]=np.bincount(E1[s],S[E2[s],a],M)[G:]/np.maximum(c,1)
    if r==0: BEST=1e18
    if r>=RO//2 and wire(S)<BEST: BEST=wire(S); SB=S.copy()
    if r%5==0 or r==RO-1: print(r,'wire free %.0f spread %.0f'%(wire(P),wire(S)),'%.0f s'%(time.time()-t0),flush=True)
    if r<RO-1: P=solve(P,Q,AL*(r+1)**PW,40)
S=SB; print('kept %.0f'%BEST)
for i in range(N):
    if K[i]!=8: b=body[i]; H[i][1]=int(min(109,max(1,round(S[b,0]-.5*(cls[b]==0)+.0)))); H[i][2]=int(min(180,max(1,round(S[b,1]-.5*(cls[b]==0)+off[i,1]))))
for i in range(N):      # beside the HDMI pins (rvo.py)
    m=re.search(r'rvo_(\d)_s0',cells[i][3]); 
    if m: H[i][1:3]=[58 if m[1]=='2' else 101 if m[1]=='1' else 103,180]
open(D+'/h.pl','w').write(''.join(' '.join(map(str,x))+'\n' for x in H)); print('done %.0f s'%(time.time()-t0))
