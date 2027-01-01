# atclk.py NET.tr NEWGPU_NS OLDGPU_NS NEWDDR_NS : slack of every listed path if the GPU clock (clk_rf twice as fast) had another period: the time a path has is scaled, the delays stay
import re,sys,collections
t=open(sys.argv[1],errors='replace').read(); n,o,dd=map(float,sys.argv[2:5]); G=collections.OrderedDict(); R={}; seen=set(); rows=[]
S=lambda s:re.sub(r'\d+','#',s.replace('sys/','').replace('gpu_instance/','').replace('u_instance/',''))[-44:]
for sec in re.split(r'\nReport Command:',t)[1:]:
    c=sec.split('\n')[0]
    if '-setup' not in c: continue
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        g=lambda p:re.search(p,q)[1]; a,b=g(r'Launch Clk\s*: (\w+)'),g(r'Latch Clk\s*: (\w+)'); s=float(g(r'Slack\s*:\s*(-?[\d.]+)')); f,e=g(r'From\s*: (\S+)'),g(r'To\s*: (\S+)')
        if (f,e,s) in seen: continue
        seen.add((f,e,s)); r=re.search(r'Setup Relationship\s*:\s*(-?[\d.]+)',q); L=[float(x) for x in re.findall(r'^\s*(-?[\d.]+)\s+(-?[\d.]+)\s+active clock edge',q,re.M) for x in x[:1]]
        rel=float(r[1]) if r else (L[1]-L[0] if len(L)>1 else None); k=n/o if a in('clk_gpu','clk_rf') else dd/8.0 if a=='clk_ddr' else 1
        rows.append((s+rel*(k-1),s,rel,a,b,f,e))
for ab in sorted({(r[3],r[4]) for r in rows}):
    l=[r for r in rows if (r[3],r[4])==ab]; m=min(l); print('%s -> %s: paths %d, time given %s ns, worst as reported %.3f, at the new clock %.3f, below 0: %d'%(ab+(len(l),sorted({x[2] for x in l}),min(x[1] for x in l),m[0],sum(x[0]<0 for x in l))))
for r in sorted(rows)[:400]:
    if r[0]<.1: G.setdefault((r[3],r[4],S(r[5]),S(r[6])),[]).append(r)
for k,v in list(G.items())[:16]: print('  %.3f x%d %s>%s %s -> %s'%(v[0][0],len(v),*k))
