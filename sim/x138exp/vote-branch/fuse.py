# fuse.py IN OUT PBASE(hex) N : CMP rs, R31 and the BRp behind it become one BRV in the program of N instructions at word PBASE of frame.hex
import sys,os,shutil
a,b,p,N=sys.argv[1],sys.argv[2],int(sys.argv[3],16),int(sys.argv[4]); shutil.rmtree(b,ignore_errors=True); os.makedirs(b)
for f in os.listdir(a):
    if f not in('fb.hex','log.txt','rec.txt'): shutil.copy(os.path.realpath(os.path.join(a,f)),b)
L=open(b+'/frame.hex').read().split(); M={}; x=0
for i,t in enumerate(L):
    if t[0]=='@': x=int(t[1:],16)
    else: M[x]=i; x+=1
P=[int(L[M[p+2*i]],16)|int(L[M[p+2*i+1]],16)<<32 for i in range(N)]
op=lambda w:w>>28&15; tgt=lambda w:(w>>12&3)<<8|w&255; i32b=lambda w:op(w)==6 and (w>>7&31) in(20,21)
T={tgt(w) for w in P if op(w)==1}|{w>>s&1023 for w in P if i32b(w) for s in(32,48)}
vote=lambda w:op(w)==2 and w&0xF83FFF0==31<<13; drop=[i for i in range(1,N) if op(P[i])==1 and P[i]>>25&7==1 and vote(P[i-1]) and i not in T]
new={}; k=0
for i in range(N+1):
    new[i]=k; k+=i not in drop
Q=[]
for i,w in enumerate(P):
    if i in drop: continue
    if i+1 in drop: w=1<<28|1<<24|(w>>18&31)<<18|(w&15)<<8|P[i+1]&0x30FF
    if op(w)==1: t=new[tgt(w)]; w=w&~0x30FF|(t>>8)<<12|t&255
    if i32b(w): w=w&~(1023<<32|1023<<48)|new[w>>32&1023]<<32|new[w>>48&1023]<<48
    Q.append(w)
for i,w in enumerate(Q): L[M[p+2*i]]='%08x'%(w&0xffffffff); L[M[p+2*i+1]]='%08x'%(w>>32)
open(b+'/frame.hex','w').write('\n'.join(L)+'\n'); print(b.split('/')[-1],N,'->',len(Q))
