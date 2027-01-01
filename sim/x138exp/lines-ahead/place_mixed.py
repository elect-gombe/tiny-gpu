from place_lines import load; from collections import Counter
S=('uf_245','uf_90','r_walk_win'); T={s:load(s)[2] for s in S}
def run(s,h):
    c=[-1]*256; m=Counter()
    for p,w,a in T[s]:
        i=h(a)&255
        if c[i]!=a: c[i]=a; m[p,w]+=1
    return m
def X(*pairs):       # (index bit, address bit)
    def h(a):
        for i,b in pairs: a^=(a>>b&1)<<i
        return a
    return h
F={'as it is':X(),'1 bit 3^8':X((3,8)),'1 bit 2^8':X((2,8)),'2 bits 2^8 3^9':X((2,8),(3,9)),'2 bits 3^8 2^9':X((3,8),(2,9)),'3 bits 1^10 2^8 3^9':X((2,8),(3,9),(1,10)),'4 bits 0-3 ^ 8-11':X((0,8),(1,9),(2,10),(3,11)),'4 bits turned':X((3,8),(2,9),(1,10),(0,11)),'5: 3-7^8-12':X((3,8),(4,9),(5,10),(6,11),(7,12)),'8 bits':X(*[(i,i+8) for i in range(8)]),'2^8 3^9 6^10 7^11':X((2,8),(3,9),(6,10),(7,11))}
for n,h in F.items():
    o='%-22s'%n
    for s in S:
        m=run(s,h); r=Counter()
        for (p,w),v in m.items(): r[p+('W' if w else 'R')]+=v
        o+=' | %s: all %d'%(s,sum(m.values()))+(' vertices R %d setup R %d W %d'%(r['1410R'],r['1414R'],r['1414W']) if s[0]=='u' else '')
    print(o)
