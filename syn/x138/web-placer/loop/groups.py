# groups.py NET.tr[.gz] SKIP_RE : measured late GPU paths in groups: slack, ends, LUT steps, share of wire, how much of the wire is detour (beyond 0.3 ns + 0.053 ns a tile a hop)
import re,sys,gzip,collections
f,skip=sys.argv[1:3]; t=(gzip.open if f.endswith('gz') else open)(f,'rt',errors='replace').read(); G=collections.OrderedDict(); seen=set(); R=[]
S=lambda s:re.sub(r'\d+','#',re.sub(r'sys/|gpu_instance/|cores\[\d+\]\.|wide\.core_instance/|raster_instance/','',s))
def yx(p):
    m=re.match(r'(?:DSP_|BSRAM_)?R(\d+)(?:C(\d+)|\[(\d+)\])',p)
    return (int(m[1]),int(m[2]) if m[2] else None) if m else None
for sec in re.split(r'\nReport Command:',t)[1:]:
    if '-setup' not in sec.split('\n')[0]: continue
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        g=lambda p:re.search(p,q)[1]; a,b=g(r'Launch Clk\s*: (\w+)'),g(r'Latch Clk\s*: (\w+)')
        if a not in('clk_gpu','clk_rf') or b not in('clk_gpu','clk_rf'): continue
        s=float(g(r'Slack\s*:\s*(-?[\d.]+)')); x,y=g(r'From\s*: (\S+)'),g(r'To\s*: (\S+)')
        if s>=0 or re.search(skip,x) or re.search(skip,y) or (x,y) in seen: continue
        seen.add((x,y)); wire=logic=det=0; n=0; last=None; top=(0,'',0,0); go=False; own=''
        for l in q.split('\n'):
            m=re.match(r'\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(tNET|tC2Q|tINS|tSu)\s+(?:(\S\S)\s+)?(\d+)\s+(\S+)\s+(\S+)',l)
            if not m: continue
            k,d,fo,p,nm=m[3],float(m[2]),int(m[5]),yx(m[6]),m[7]
            if k=='tC2Q': go=True; logic+=d; last=p; own=nm; continue
            if not go: continue
            if k=='tNET':
                if nm.endswith('/CLK') or '/CLK' in nm[-7:]: break
                wire+=d; dist=abs(p[0]-last[0])+abs(p[1]-last[1]) if p and last and None not in(p[1],last[1]) else None
                if dist is not None:
                    e=max(0,d-.3-.053*dist); det+=e
                    if e>top[0]: top=(e,own,d,dist)
            elif k=='tINS': logic+=d; n+=1; last=p; own=nm
        R.append((s,x,y,n,wire,logic,det,top,a+'>'+b))
R.sort(key=lambda r:r[0])
for r in R: G.setdefault((S(r[1]),S(r[2])),[]).append(r)
print('late ends listed',len(R),'groups',len(G))
for (a,b),l in G.items():
    s,x,y,n,w,lo,d,top,ck=l[0]; print('%.2f | %d ends | %d steps | wire %.1f logic %.1f (%.0f %%), detour %.1f | %s | %s -> %s | biggest +%.1f ns %s (%.1f ns, %s tiles)'%(s,len(l),n,w,lo,100*w/(w+lo),d,ck.replace('clk_',''),x.replace('sys/gpu_instance/cores[0].','').replace('wide.core_instance/',''),y.replace('sys/gpu_instance/cores[0].','').replace('wide.core_instance/',''),top[0],top[1][-34:],top[2],top[3]))
