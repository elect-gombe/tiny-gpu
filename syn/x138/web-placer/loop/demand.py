# demand.py NETDIR : LUT slots a circuit needs by the rules of slots.py (a register without its own LUT in front closes the LUT of its slot), against the slots there are
import sys,re,collections
D=sys.argv[1]; src=open('new/tools/export.py').read(); src=src[:src.index('\npos=[None]*len(cells)')]; sys.argv=['export.py',D+'/net.vg','-','']; g={'__file__':'new/tools/export.py'}; exec(src,g)
kind=[c[1] for c in g['cells']]; seen=set(); S=collections.Counter(); n=collections.Counter()
def need(m):
    k=[kind[i] for i in m]; c=[x for x in k if x[:3]!='DFF']
    if not c: return 'register alone',len(k)
    if any(x[:3]=='ALU' for x in c): return 'carry chain',len(c)+1
    if any(x[:3]=='RAM' for x in c): return 'LUT RAM',6*sum(x[:3]=='RAM' for x in c)
    l=sum(x[:3] in('LUT','INV') for x in c); return ('LUT tree' if any(x[:4]=='MUX2' for x in c) else 'LUT with its register' if len(c)<len(k) else 'LUT'),l
soft=lambda k:k[:3] in('LUT','ALU','DFF','RAM','MUX','INV')
def add(m):
    a,b=need(m); S[a]+=b; n[a]+=1
for l in open(D+'/npair'):
    if l[0]=='g':
        m=[i for i in list(map(int,l.split()[2:]))[::2]]; seen.update(m)
        if all(soft(kind[i]) for i in m): add(m)
for i,k in enumerate(kind):
    if i not in seen and soft(k): add([i])
ok=lambda y,x,h:3<=y<=108 and y%9!=1 and 3<=x<=180 and not(h and 11<=y<=73 and 1<=x<=30)
a,b=[8*sum(ok(y,x,h) for y in range(112) for x in range(256)) for h in(1,0)]; t=sum(S.values())
print(D.split('/')[-1],'need',t,'have',a,'(%.1f %%), without the hole'%(100*t/a),b,'(%.1f %%)'%(100*t/b)); print('  ',', '.join('%s %d'%x for x in S.most_common()))
