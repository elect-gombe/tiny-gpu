import re,sys,collections
for n in sys.argv[1:]:
    L=open(n+'/log.txt',errors='replace').read().split('\n'); R=[];W=[];F=[]; 
    M=[int(x) for l in L for x in re.findall(r'MARK cycle=(\d+)',l)]
    for l in L:
        if l[:3]=='DQ ': _,c,k,a,d=l.split(); (R if k=='R' else W).append((int(c),int(a),int(d)))
        if l[:3]=='DF ': _,c,a,d=l.split(); F.append((int(c),int(a),int(d)))
    seen={}; again=collections.Counter()
    for i,(c,a,d) in enumerate(R):
        if a in seen: g=i-seen[a]; again['<8' if g<8 else '<32' if g<32 else '<128' if g<128 else 'later']+=1
        seen[a]=i
    gap=[b[0]-a[0] for a,b in zip(R,R[1:])]; seq=sum(abs(b[1]-a[1])==1 for a,b in zip(R,R[1:])); row=sum(b[1]>>6!=a[1]>>6 for a,b in zip(R,R[1:]))
    print(n.split('/')[-1],'cycles',M[-1]-M[0],[b-a for a,b in zip(M,M[1:])],'reads',len(R),'different lines',len(seen),'again',dict(again),'writes',len(W),'next line',seq,'other 4 KB',row,'ask wait',round(sum(x[2] for x in R)/max(1,len(R)),1),'read takes',round(sum(x[2] for x in F)/max(1,len(F)),1)); print('   ',[l for l in L if l[:8]=='DC hits '])
