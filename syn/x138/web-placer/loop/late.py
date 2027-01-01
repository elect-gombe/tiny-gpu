# late.py RUN [GOAL] [N] : late GPU paths of Gowin's report in groups (two-clock paths too), and every step that took far longer than its distance asks for
import re,sys,collections
run=sys.argv[1]; N=int(sys.argv[3]) if len(sys.argv)>3 else 24; t=open('gw/%s/prj/impl/pnr/net.tr'%run,errors='replace').read(); G=collections.OrderedDict(); P=[]; D={}
S=lambda s:re.sub(r'\d+','#',s.replace('sys/','').replace('gpu_instance/','').replace('u_instance/',''))[-46:]
for sec in re.split(r'\nReport Command:',t)[1:]:
    c=sec.split('\n')[0]
    if '-hold' in c or '-recovery' in c or '-removal' in c or 'clk_ddr' in c: continue
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        g=lambda p:re.search(p,q)[1]; a,b=g(r'Launch Clk\s*: (\w+)'),g(r'Latch Clk\s*: (\w+)')
        if a not in('clk_gpu','clk_rf') or b not in('clk_gpu','clk_rf'): continue
        s=float(g(r'Slack\s*:\s*(-?[\d.]+)')); f,e=g(r'From\s*: (\S+)'),g(r'To\s*: (\S+)'); P.append((s,a[4:]+'>'+b[4:],f,e,q))
P.sort(key=lambda p:p[0]); seen=set()
for s,k,f,e,q in P:
    if (f,e) in seen: continue
    seen.add((f,e)); G.setdefault((S(f),S(e),k),[]).append(s)
    L=None; fan=src=''
    for r in re.findall(r'^\s*([\d.]+)\s+(-?[\d.]+)\s+(t\w+)\s+(\w\w)\s+(\d*)\s*(\S+)\s+(\S+)',q[q.index('Data Arrival Path'):q.index('Data Required Path')],re.M):
        p=re.search(r'R(\d+)C(\d+)',r[5]); b=re.search(r'BSRAM_R(\d+)\[(\d+)\]',r[5]); l=(int(p[1]),int(p[2])) if p else (int(b[1]),3*int(b[2])+2) if b else None
        if r[2]=='tNET' and L and l and src: D.setdefault((src,r[6]),(float(r[1]),abs(l[0]-L[0])+abs(l[1]-L[1]),fan,s))
        if r[2]!='tNET': fan,src,L=r[4],(r[6] if r[2]!='tCL' else ''),l
print('paths listed',len(P),'late',sum(p[0]<0 for p in P),'; groups:')
for (f,e,k),v in list(G.items())[:N]: print('  %.3f x%d %s | %s -> %s'%(v[0],len(v),k,f,e))
W=collections.defaultdict(list)
for (s,e),v in D.items():
    x=v[0]-(.45+.055*v[1])
    if x>1.0 and v[3]<1.0: W[s].append((x,)+v)
print('steps on paths with less than 1 ns to spare that took 1 ns more than their distance asks: drivers',len(W))
for s,v in sorted(W.items(),key=lambda i:-max(i[1])[0])[:14]: m=max(v); print('  +%.1f ns (%.2f for %d tiles) fan %s, %d ends, slack %.2f | %s'%(m[0],m[1],m[2],m[3],len(v),min(x[4] for x in v),s[-66:]))
