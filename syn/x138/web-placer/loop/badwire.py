# badwire.py NET.vg NET.tr[.gz] LIMIT : of every late group (slack below LIMIT) the wire that lost most against 0.35 + 0.053 ns a tile, and how many loads its net has
import re,sys,gzip,collections
v=open(sys.argv[1],errors='replace').read(); f=sys.argv[2]; t=(gzip.open(f,'rt',errors='replace') if f.endswith('.gz') else open(f,errors='replace')).read(); lim=float(sys.argv[3])
load=collections.Counter(); drv={}
for m in re.finditer(r'^\s*(\w+)\s+(\\\S+ |[\w$]+)\s*\((.*?)\);',v,re.S|re.M):
    for p,n in re.findall(r'\.(\w+)\(\s*(\\\S+|[^\s(){},]+)\s*\)',m[3]):
        if p in('F','Q','O','COUT','SUM') : drv[(m[2].strip().lstrip('\\'))]=drv.get(m[2].strip().lstrip('\\'),n) if p!='F' else n
        else: load[n]+=1
S=lambda s:re.sub(r'\d+','#',s.replace('sys/gpu_instance/cores[0].','').replace('wide.core_instance/','c/'))
seen=set()
for q in re.split(r'\n\s*Path\s*\d+\s*\n',t)[1:]:
    g=lambda p:re.search(p,q)
    s=float(g(r'Slack\s*:\s*(-?[\d.]+)')[1])
    if s>lim or 'clk_gpu' not in g(r'Launch Clk\s*: (\w+)')[1]: continue
    k=(S(g(r'From\s*: (\S+)')[1]),S(g(r'To\s*: (\S+)')[1]))
    if k in seen: continue
    seen.add(k); last=None; best=None
    for m in re.finditer(r'^\s*[\d.]+\s+(-?[\d.]+)\s+(tNET|tINS|tC2Q)\s+\w+\s+\d+\s+(?:R(\d+)C(\d+)|(\w+)_R(\d+)\[(\d+)\])\S*\s+(\S+)/(\w+(?:\[\d+\])?)\s*$',q,re.M):
        r,c=(int(m[3]),int(m[4])) if m[3] else (int(m[6]),None)
        if m[2]=='tNET' and last and not m[9].startswith('CLK'):
            if c is not None and last[1] is not None:
                L=abs(r-last[0])+abs(c-last[1]); x=float(m[1])-.35-.053*L
                if best is None or x>best[0]: best=(x,L,float(m[1]),last[2],m[8],m[9])
        last=(r,c,m[8])
    if best: n=drv.get(best[3].split('/')[-1]) or drv.get(best[3]); cell=best[3]; n=next((drv[z] for z in(cell,'/'.join(cell.split('/')[1:])) if z in drv),n); print('%.2f lost %.2f (%.1f ns, %d tiles) loads %s | %s -> %s/%s'%(s,best[0],best[2],best[1],load.get(n,'?'),S(cell)[-40:],S(best[4])[-36:],best[5]))
