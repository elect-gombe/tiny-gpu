# stopbit.py IN OUT LIST : a scene with CTRL bit 6 set in every pass of the launch list at word LIST (hex)
import sys,os,shutil,re
a,b,l=sys.argv[1],sys.argv[2],int(sys.argv[3],16); shutil.rmtree(b,ignore_errors=True); os.makedirs(b)
for f in os.listdir(a):
    if f not in('fb.hex','log.txt'): shutil.copy(os.path.join(a,f),b)
L=open(a+'/frame.hex').read().split(); M={}; p=0
for i,t in enumerate(L):
    if t[0]=='@': p=int(t[1:],16)
    else: M[p]=i; p+=1
w=lambda k:int(L[M[k]],16)
n=0; alt=len(sys.argv)>4; G=[]
for _ in range(4000):
    d=w(l)
    if d&4:
        G.append(d>>8&15)
        if not alt or n%2: L[M[l+8]]='%08x'%(w(l+8)|0x40)
        n+=1; l+=32
    else: l+=24 if d&2 else 8
    if d&1 and not(d>>8&15 and d&4): break
open(b+'/frame.hex','w').write('\n'.join(L)+'\n'); print(a,n,'passes, groups',G)
