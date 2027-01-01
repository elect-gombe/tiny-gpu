# realwires.py NET.tr OUT.json : every wire in Gowin's listed setup paths: driving cell, loaded cell, real delay, loads
import re,sys,json
t=open(sys.argv[1],errors='replace').read(); W={}
for sec in re.split(r'\nReport Command:',t)[1:]:
    if '-setup' not in sec.split('\n')[0]: continue
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        a=q.split('Data Required Path')[0]; prev=None; fo=1
        for m in re.finditer(r'^\s*[\d.]+\s+(-?[\d.]+)\s+(t\w+)\s+\w+\s+(\d+)\s+(\S+)\s+(\S+)',a,re.M):
            d,k,f,node=float(m[1]),m[2],int(m[3]),m[5]; cell=node.rsplit('/',1)[0]
            if k=='tNET' and prev and not node.endswith('/CLK'): W[(prev,cell)]=max(d,W.get((prev,cell),(0,))[0]),fo
            prev=cell; fo=f
json.dump([[a,b,d,f] for (a,b),(d,f) in W.items()],open(sys.argv[2],'w')); print(len(W))
