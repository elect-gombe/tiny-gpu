import re,sys,glob
out={}
for t in sys.argv[1:]:
    for l in open(t,encoding='utf8',errors='replace'):
        m=re.match(r'(== )(\S+)',l)
        if m: g=m[2]
        if 'without a rule' in l:
            k=re.findall(r"\('([^']+)', 'R(\d+)C(\d+)",l); out[g]={a:(int(b),int(c)) for a,b,c in k}
            far=[a for a,(r,c) in out[g].items() if c>45]; print(g,l.split('without')[0].strip(),'listed',len(out[g]),'far right (column over 45)',len(far))
print()
if len(out)>1:
    gs=list(out); u=set.union(*[set(out[g]) for g in gs]); print('names in all',len(set.intersection(*[set(out[g]) for g in gs])),'in any',len(u))
    for a in sorted(u): print(a.ljust(40),' '.join((g+':'+('R%dC%d'%out[g][a] if a in out[g] else '-')).ljust(18) for g in gs))
