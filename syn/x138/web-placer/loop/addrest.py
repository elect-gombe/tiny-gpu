# addrest.py OK.in OK.out RUN.tr.. : rules for names seen only astray: a slot with nothing in it, nearest to the middle of the ruled cells of the same family (name without _s and number), inside rows 11-73, columns 1-30
import gzip,re,sys,statistics as st,collections
txt=open(sys.argv[1]).read(); rule={m[1]:m[2] for m in re.finditer(r'INS_LOC "(ddr/[^"]+)" (\S+);',txt)}
S=collections.defaultdict(set)
for p in sys.argv[3:]:
    o=gzip.open if p.endswith('.gz') else open
    for l in o(p,'rt',encoding='utf8',errors='replace'):
        for a,b,q in re.findall(r'(R\d+C\d+\[\d\]\[[AB]\])\s+(ddr/\S+)/([A-Z0-9]+)\s',l): S[b].add(q)
fam=lambda n:re.sub(r'_s\d+$','',n); xy=lambda v:tuple(map(int,re.match(r'R(\d+)C(\d+)',v).groups())); F=collections.defaultdict(list); G=collections.defaultdict(list)
for n,v in rule.items():
    if re.match(r'R\d+C\d+\[\d\]\[[AB]\]$',v): F[fam(n)].append(xy(v)); G[re.sub(r'[\d_]+$','',fam(n))].append(xy(v)); G[n.rsplit('/',1)[0]].append(xy(v))
used=set(rule.values()); tiles=collections.Counter(re.match(r'R\d+C\d+',v)[0] for v in used if re.match(r'R\d+C\d+',v)); regs={v for n,v in rule.items()}; out=[]
for n in S:
    if n in rule: continue
    l=F.get(fam(n)) or G.get(re.sub(r'[\d_]+$','',fam(n))) or G.get(n.rsplit('/',1)[0]); y0=st.median(a for a,_ in l); x0=st.median(b for _,b in l); best=None
    for y in range(11,74):
        for x in range(2,30):
            t='R%dC%d'%(y,x)
            if not 0<tiles[t]<=7: continue       # a tile that holds logic already, so it is a logic tile
            for s in ('[3][B]','[3][A]','[2][B]','[2][A]','[1][B]','[1][A]','[0][B]','[0][A]'):
                if t+s in used: continue
                d=abs(y-y0)+abs(x-x0)
                if best is None or d<best[0]: best=(d,t+s,t)
    used.add(best[1]); tiles[best[2]]+=1; out.append((n,best[1])); print(n.split('/')[-1],sorted(S[n])[:4],best[1],'distance %.0f'%best[0])
open(sys.argv[2],'w',newline='\n').write(txt+''.join('INS_LOC "%s" %s;\n'%x for x in out)); print('added',len(out))
