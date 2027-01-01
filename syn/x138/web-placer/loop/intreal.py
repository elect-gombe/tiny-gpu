# intreal.py NET.tr.gz : Gowin's own slack of every listed path in the interrupt chain (pend/ui -> i1 -> i2 -> i3 -> GP_INT), with the time it was given
import re,sys,gzip
t=gzip.open(sys.argv[1],'rt',errors='replace').read(); seen=set()
for sec in re.split(r'\nReport Command:',t)[1:]:
    c=sec.split('\n')[0]; k='setup' if '-setup' in c else 'hold'
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        g=lambda p:(re.search(p,q) or [0,'?'])[1]; f,e=g(r'From\s*: (\S+)'),g(r'To\s*: (\S+)')
        if not(re.search(r'cpu/i[123]_\d',f+' '+e) or 'GP_INT' in e or 'cpu/soc' in e and re.search(r'cpu/(pend_|ui)',f)): continue
        x=(k,f.split('/')[-1],e.split('/')[-1],g(r'Slack\s*:\s*(-?[\d.]+)'),g(r'Setup Relationship\s*:\s*(-?[\d.]+)'),g(r'Launch Clk\s*: (\S+)'),g(r'Latch Clk\s*: (\S+)'))
        if x not in seen: seen.add(x); print(*x)
