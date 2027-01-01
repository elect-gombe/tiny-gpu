# after.py RUN DDRCST NAME.. : margins per clock, controller cells without a rule, and whether paths through the given names are in the timing report
import re,sys,collections
run,cst,names=sys.argv[1],sys.argv[2],sys.argv[3:]
t=open('gw/%s/prj/impl/pnr/net.tr'%run,errors='replace').read(); d=dict(re.findall(r'INS_LOC "([^"]+)" ([^;]+);',open(cst).read())); at={}
for w,n in re.findall(r'\s(R\d+C\d+\S*)\s+(ddr/gw3_top/\S+)/[A-Z]+\d*(?:\[\d+\])?\s',t): at[n]=w
print('controller cells',len(at),'without a rule',[(n.split('/')[-1],w) for n,w in at.items() if n not in d],'right of 30:',sum(int(re.search(r'C(\d+)',w)[1])>30 for w in at.values()))
G=collections.defaultdict(list); H={n:[] for n in names}
for sec in re.split(r'\nReport Command:',t)[1:]:
    c=sec.split('\n')[0]; k=next((x for x in('hold','recovery','removal') if '-'+x in c),'setup')
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        g=lambda p:re.search(p,q)[1]
        s=float(g(r'Slack\s*:\s*(-?[\d.]+)')); a,b=g(r'Launch Clk\s*: (\w+)'),g(r'Latch Clk\s*: (\w+)'); G[k,a,b].append(s)
        for n in names:
            if re.search(n,q): H[n].append((s,k,b,g(r'From\s*: (\S+)')[-55:],g(r'To\s*: (\S+)')[-55:]))
for k,v in G.items(): print(k,len(v),'worst',min(v),'last listed',max(v))
for n,v in H.items():
    print(n,len(v)); [print('   ',x) for x in sorted(v)[:4]]
