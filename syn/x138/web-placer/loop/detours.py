# detours.py RUN.. : every wire in the listed setup paths: loads of its net, tiles, and the time over the rule .35+.055*tiles; the spread by number of loads
import re,sys,gzip,os,collections
S=collections.defaultdict(list); seen=set()
for r in sys.argv[1:]:
    f='gw/%s/prj/impl/pnr/net.tr'%r; t=(open(f,errors='replace') if os.path.exists(f) else gzip.open(f+'.gz','rt',errors='replace')).read()
    i=t.find('3.3.1'); 
    for sec in re.split(r'\n\s*Path\s*\d+\s*\n',t)[1:]:
        if 'Setup Relationship' not in sec: continue
        L=re.findall(r'\n\s*[\d.]+\s+([\d.]+)\s+(tNET|tC2Q|tINS)\s+\w\w\s+(\d+)\s+R(\d+)C(\d+)\S*\s+(\S+)',sec.split('Data Required Path')[0]); p=None
        for d,k,f,y,x,n in L:
            if k=='tNET':
                if p and p[4]:
                    key=(r,p[3],n)
                    if key not in seen:
                        seen.add(key); l=abs(int(y)-p[0])+abs(int(x)-p[1]); S[min(7,len(bin(max(1,p[2])))-3)].append((float(d)-(.25+.055*l),l,p[3],n))
                p=(int(y),int(x),0,n,False)
            else: p=(int(y),int(x),int(f),n,True)
for b in sorted(S):
    v=sorted(a[0] for a in S[b]); q=lambda z:v[int(z*(len(v)-1))]; print('loads %4d+'%(1<<b),'wires %6d'%len(v),'over the rule: middle %.2f  90%% %.2f  97%% %.2f  99%% %.2f  99.7%% %.2f'%(q(.5),q(.9),q(.97),q(.99),q(.997)))
