# cewires.py NET.tr[.gz] .. : what the last wire of a path really takes, by the kind of pin it ends on and its length: mean and 85 % of (real - 0.35 - 0.053 * tiles)
import re,sys,gzip,collections
K=collections.defaultdict(dict)
for f in sys.argv[1:]:
    t=(gzip.open(f,'rt',errors='replace') if f.endswith('.gz') else open(f,errors='replace')).read()
    last=None
    for m in re.finditer(r'^\s*[\d.]+\s+(-?[\d.]+)\s+(tNET|tINS|tC2Q)\s+\w+\s+\d+\s+R(\d+)C(\d+)\S*\s+(\S+)/(\w+)(?:\[\d+\])?\s*$',t,re.M):
        inc,k,r,c,cell,pin=float(m[1]),m[2],int(m[3]),int(m[4]),m[5],m[6]
        if k=='tNET' and last and pin!='CLK':
            L=abs(r-last[0])+abs(c-last[1]); p=pin if pin in('CE','D','SET','RESET','CLEAR','PRESET') else 'LUT' if re.match(r'I\d|S0|CIN',pin) else 'other'; K[p][(f,last[2],cell,pin)]=(L,inc)
        last=(r,c,cell)
for p,d in sorted(K.items()):
    print(p,len(d),end=' | ')
    for a in range(0,48,8):
        v=sorted(i-.35-.053*l for l,i in d.values() if a<=l<a+8)
        if len(v)>9: print('%d-%d: %.2f / %.2f (%d)'%(a,a+7,v[len(v)//2],v[int(len(v)*.85)],len(v)),end='  ')
    print()
