# fitlen.py NET.tr : Gowin's real delay of every listed wire (tNET) against its length in tiles: median and 90 % by length, for wires of up to 20 loads and more
import re,sys,collections
t=open(sys.argv[1],errors='replace').read(); W={}
for sec in re.split(r'\nReport Command:',t)[1:]:
    if '-setup' not in sec.split('\n')[0]: continue
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        a=q.split('Data Required Path')[0]; prev=None; fo=1
        for m in re.finditer(r'^\s*[\d.]+\s+(-?[\d.]+)\s+(t\w+)\s+\w+\s+(\d+)\s+(\S+)\s+(\S+)',a,re.M):
            d,k,f,loc,node=float(m[1]),m[2],int(m[3]),m[4],m[5]; p=re.match(r'R(\d+)C(\d+)',loc)
            if k=='tNET' and prev and p and not node.endswith('/CLK'):
                l=abs(int(p[1])-prev[0])+abs(int(p[2])-prev[1]); W[(prev,loc,node)]=(l,d,fo,abs(int(p[1])-prev[0]))
            if p: prev=(int(p[1]),int(p[2]))
            fo=f
B=collections.defaultdict(list)
for l,d,f,r in W.values(): B[(min(l,79)//8*8,f>20)].append(d)
for k in sorted(B):
    v=sorted(B[k]); n=len(v); print(f'{k[0]:3d}-{k[0]+7} tiles {"many" if k[1] else "few "} n {n:5d} median {v[n//2]:.2f} 80% {v[int(n*.8)]:.2f} 90% {v[int(n*.9)]:.2f} 97% {v[int(n*.97)]:.2f}')
