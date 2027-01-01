# recur.py NET.tr.gz.. : over several routed runs of one circuit, the slow groups (unit and signal names with numbers taken out): worst slack in each run; what comes back every time is the circuit's, the rest is luck
import sys,re,gzip,collections
S=lambda s:re.sub(r'\d+','#',re.sub(r'_s\d+$','',s.split('/')[-1] if s.count('/')<1 else '/'.join(s.replace('sys/','').replace('gpu_instance/','').split('/')[-2:]))); G=collections.defaultdict(dict); F=sys.argv[1:]
for k,f in enumerate(F):
    t=(gzip.open(f,'rt',errors='replace') if f.endswith('gz') else open(f,errors='replace')).read()
    for sec in re.split(r'\nReport Command:',t)[1:]:
        if '-setup' not in sec.split('\n')[0]: continue
        for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
            a,b=re.search(r'From\s*: (\S+)',q)[1],re.search(r'To\s*: (\S+)',q)[1]; s=float(re.search(r'Slack\s*:\s*(-?[\d.]+)',q)[1]); c=re.search(r'Latch Clk\s*: (\w+)',q)[1]
            if c not in('clk_gpu','clk_rf'): continue
            g=(S(a),S(b)); G[g][k]=min(G[g].get(k,9),s)
R=sorted(G.items(),key=lambda x:(-sum(v<.15 for v in x[1].values()),min(x[1].values())))
for g,v in R[:26]: print(' '.join('%6.2f'%v[k] if k in v else '     -' for k in range(len(F))),' %s -> %s'%g)
