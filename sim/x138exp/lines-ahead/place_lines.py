import sys,os
from collections import Counter,OrderedDict,defaultdict
def load(s):
    f=open(os.environ.get('RUNS','.')+'/al_'+s+'/lines.txt'); ix,lw=map(int,f.readline().split()); L=[]
    for l in f:
        p,k,a=l.split(); L.append((p,k=='W',int(a,16)))
    return ix,lw,L
def dm(L,n,ways=1):
    sets=[OrderedDict() for _ in range(n//ways)]; m=Counter(); ev=Counter(); re_=Counter(); seen=set()
    for p,w,a in L:
        s=sets[a%(n//ways)]
        if a in s: s.move_to_end(a); continue
        m[p,w]+=1
        if not w and a in seen: re_[p,a>>7]+=1
        seen.add(a)
        if len(s)>=ways: b,_=s.popitem(last=False); ev[p,a>>7,b>>7]+=1
        s[a]=1
    return m,ev,re_
if __name__=='__main__':
    for s in sys.argv[1:]:
        ix,lw,L=load(s); n=1<<ix; print('==',s,'lines in the cache',n,'bytes a line',4<<lw,'accesses',len(L))
        for nm,c in (('as it is',dm(L,n)),('2 ways',dm(L,n,2)),('4 ways',dm(L,n,4)),('any place',dm(L,n,n)),('twice the size',dm(L,2*n))):
            m=c[0]; print('  %-15s'%nm,' '.join('%s%s %d'%(p[-5:],'W' if w else 'R',v) for (p,w),v in sorted(m.items()) if v>100))
        m,ev,re_=dm(L,n); print('  read again, by 16 KB:',[(p,'%x'%(a<<14),v) for (p,a),v in re_.most_common(14)])
        print('  who pushes whom out:',[(p,'%x'%(a<<14),'%x'%(b<<14),v) for (p,a,b),v in ev.most_common(14)])
