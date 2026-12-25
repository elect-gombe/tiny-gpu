"""slotcheck.py NET.vg NET.db WANT.slots : did Gowin keep the slots?"""
import sys,os
from collections import Counter
src=open(os.path.expanduser('~/place16t/tiny-gpu/syn/x138/place/export.py')).read(); a=sys.argv; sys.argv=['x',a[1],'-',a[2]]; ns={}; exec(src[:src.index("print('cells',len(cells)")],ns); cells,pos=ns['cells'],ns['pos']
W={int(q[0]):tuple(map(int,q[1:])) for q in (l.split() for l in open(a[3]))}; r=Counter(); ex=[]
for i,w in W.items():
    p=pos[i]; k=cells[i][1][:4]; v='same' if p==w else 'none' if not p else 'same tile, other slot' if p[:2]==w[:2] else 'other tile'; r[k,v]+=1
    if v!='same' and len(ex)<4: ex.append((cells[i][1],w,p))
print('kept',sum(n for (k,v),n in r.items() if v=='same'),'of',len(W)); print({k:n for k,n in r.items() if k[1]!='same'},ex)
