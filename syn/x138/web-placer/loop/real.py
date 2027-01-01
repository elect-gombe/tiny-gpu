"""real.py RUN|FILE.tr ..: the speed of every clock by its worst listed path (full and half cycles), beside Gowin's own table, that does not always show the worst"""
import re,sys,os,glob
for r in sys.argv[1:]:
    f=r if os.path.isfile(r) else (glob.glob('gw/%s/prj/impl/pnr/*.tr'%r) or [None])[0]
    if not f: print(r,'no report'); continue
    t=open(f,errors='replace').read(); i=t.find('Core Timing Report',t.find('Note:Core')); tab={}
    k=t.find('Actual Fmax'); 
    for m in re.finditer(r'\n\s*\d+\s+(clk_\w+)\s+[\d.]+\(MHz\)\s+([\d.]+)\(MHz\)',t[k:k+2500]): tab[m[1]]=float(m[2])
    w={}; n={}
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',t):
        s=re.search(r'Slack\s*:\s*(-?[\d.]+)',q); a=re.search(r'Launch Clk\s*: (\w+):\[(\w)\]',q); b=re.search(r'Latch Clk\s*: (\w+):\[(\w)\]',q); e=re.search(r'Setup Relationship: ([\d.]+)',q)
        if not(s and a and b and e) or a[1]!=b[1]: continue
        g=lambda x:float(re.search(r'<Period>|',x)[0] or 0); rel=float(e[1]); d=rel-float(s[1]); full=1000/(d*(2 if a[2]!=b[2] else 1)); c=a[1]; n[c]=n.get(c,0)+1
        if c not in w or full<w[c][0]: w[c]=(full,a[2]+b[2])
    h=re.search(r'Hold Violated Endpoints>:(\d+)',t); print(os.path.basename(r) if os.path.isfile(r) else r,'hold',h and h[1],' | '.join('%s real %.1f (%s, %d paths) table %s'%(c,w[c][0],w[c][1],n[c],tab.get(c)) for c in sorted(w)))
