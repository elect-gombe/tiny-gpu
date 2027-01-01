# showpath.py NET.tr FROM_RE TO_RE N : the N worst setup paths between the two, step by step (place, delay, loads)
import re,sys
t=open(sys.argv[1],errors='replace').read(); out=[]; seen=set()
for sec in re.split(r'\nReport Command:',t)[1:]:
    if '-setup' not in sec.split('\n')[0]: continue
    for q in re.split(r'\n\s*Path\s*\d+\s*\n',sec)[1:]:
        f,e=re.search(r'From\s*: (\S+)',q)[1],re.search(r'To\s*: (\S+)',q)[1]; s=float(re.search(r'Slack\s*:\s*(-?[\d.]+)',q)[1])
        if re.search(sys.argv[2],f) and re.search(sys.argv[3],e) and (f,e,s) not in seen: seen.add((f,e,s)); out.append((s,f,e,q))
for s,f,e,q in sorted(out,key=lambda x:x[0])[:int(sys.argv[4])]:
    print(s,f,'->',e); print('\n'.join(l for l in q.split('\n') if re.search(r'tNET|tINS|tC2Q|tSu|active|Skew|Relat',l))[:2600])
print(len(out))
