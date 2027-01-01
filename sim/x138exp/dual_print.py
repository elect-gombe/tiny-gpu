import sys
for d in sys.argv[1:]:
    ph={}
    for l in open(d+'/rec.txt'):
        r=list(map(int,l.split())); k='draw' if r[1]==3 else 'kernels' if r[1]>=16 else 'other'; a=ph.setdefault(k,[0]*65); a[0]+=r[2]
        for i,v in enumerate(r[3:]): a[1+i]+=v
    T=sum(a[0] for a in ph.values()); print(d.split('/')[-1],T)
    for k,a in ph.items(): print('   %-8s %8d cycles, FP %4.1f %%, others %4.1f %%, a second of the other kind ready %4.1f %%'%(k,a[0],100*a[59]/a[0],100*a[60]/a[0],100*a[58]/a[0]))
