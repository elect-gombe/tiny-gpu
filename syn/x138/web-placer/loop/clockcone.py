# clockcone.py NET.vg OUT.json : for every register, by its full name: its clock and the clocks of everything that feeds it (through all logic and all modules). A register may only be copied when these are one family:
# two copies that sample a signal of a foreign clock could disagree. The sealed controller is one unknown source and is not looked into.
import re,sys,json,collections
sys.setrecursionlimit(1000000)
t=open(sys.argv[1],newline='').read().replace('\r',''); t=re.sub(r'`pragma protect begin.*?`pragma protect end(?!\w)','',t,flags=re.S)
ID=r'(?:\\\S+ |[A-Za-z_]\w*)'; n_=lambda s:s.strip().lstrip('\\'); M={}
class Mod: pass
for p in re.split(r'(?m)^(?=module )',t)[1:]:
    m=Mod(); name=n_(re.match(r'module (%s)'%ID,p)[1]) if re.match(r'module (%s)'%ID,p) else n_(re.match(r'module (\S+)',p)[1]); m.w={}; m.dir={}
    for d,a,b,x in re.findall(r'(?m)^(input|output|inout|wire) (?:\[(\d+):(\d+)\] )?(%s) *;'%ID,p):
        r=(int(a),int(b)) if a else None; k=n_(x); m.w[k]=r
        if d!='wire': m.dir[k]=d
    m.inst=[]
    for ty,i,c in re.findall(r'(?m)^  (\w+) (%s) *\(\n((?:    \..*\n)*?)\);'%ID,p): m.inst.append((ty,n_(i),[(n_(a),b.strip()) for a,b in re.findall(r'(?m)^    \.(%s)\s*\((.*)\)\s*,?\s*$'%ID,c)]))
    M[name]=m
def bits(m,e):   # expression -> list of (net, index), most significant first
    e=e.strip()
    if not e: return []
    if e[0]=='{':
        o=[];d=0;s=''
        for ch in e[1:-1]:
            if ch=='{': d+=1
            if ch=='}': d-=1
            if ch==',' and not d: o+=bits(m,s); s=''
            else: s+=ch
        return o+bits(m,s)
    if re.match(r"\d*'",e): return [None]*int(re.match(r'(\d*)',e)[1] or 1)
    k=n_(e)
    if k in m.w:
        r=m.w[k]
        if r is None: return [(k,0)]
        a,b=r; return [(k,i) for i in (range(a,b-1,-1) if a>=b else range(a,b+1))]
    q=re.match(r'^(.*?)\s*\[(\d+)(?::(\d+))?\]$',e)
    if q:
        k=n_(q[1]); a=int(q[2]); b=int(q[3]) if q[3] else a; return [(k,i) for i in (range(a,b-1,-1) if a>=b else range(a,b+1))]
    return [(k,0)]
OUTP={'F','Q','O','SUM','COUT','DO','DOA','DOB','DOUT','DOUTA','DOUTB','V','G','CASO','SO','SOA','SOB','CLKOUT'}
par={}
def find(x):
    r=x
    while par.get(r,r)!=r: r=par[r]
    while par.get(x,x)!=r: par[x],x=r,par[x]
    return r
drv={}; cells=[]
def go(mn,pre):
    m=M[mn]
    for ty,i,c in m.inst:
        if ty in M:
            s=M[ty]
            for a,e in c:
                x=bits(m,e); y=bits(s,a)
                for p,q in zip(reversed(x),reversed(y)):
                    if p is not None:
                        u,v=find((pre,)+p),find((pre+i+'/',)+q)
                        if u!=v: par[v]=u
            go(ty,pre+i+'/')
        else: cells.append((pre+i,ty,[(a,[(pre,)+p if p else None for p in bits(m,e)]) for a,e in c]))
go('top_ddr','')
IN={}
for k,(nm,ty,c) in enumerate(cells):
    i=[]
    for a,b in c:
        b=[find(x) for x in b if x]
        if a in OUTP or ty not in('ALU','MUX2_LUT5') and re.match(r'^(DO|Q|F|CASCADE_?OUT|SHIFTOUT)',a) and not a.startswith('FC'):
            for x in b: drv.setdefault(x,k)
        else: i+=[(a,x) for x in b]
    IN[k]=i
COMB=re.compile(r'^(LUT\d|MUX2\w*|ALU|INV|ROM16)$'); memo={}
known=lambda ty:ty.startswith('DFF')
def clk(k):
    nm,ty,c=cells[k]
    for a,x in IN[k]:
        if a in('CLK','WCLK','CLKA','WCK','CLKW','PCLK'): return x[0]+str(x[1])
    return '?'+ty
def src(x):   # clocks that reach this net
    st=[x]; 
    while st:
        y=st[-1]
        if y in memo: st.pop(); continue
        k=drv.get(y)
        if k is None: memo[y]=frozenset(['?'+y[1]]) if y[1] not in('VCC','GND') else frozenset(); st.pop(); continue
        ty=cells[k][1]
        if ty in('VCC','GND'): memo[y]=frozenset(); st.pop(); continue
        if not COMB.match(ty):
            q=clk(k)
            if not re.search(r'(^|/)(GND|VCC)\d*$',q): memo[y]=frozenset([q if q[0]!='?' else q+':'+y[1]]); st.pop(); continue   # a multiplier without a clock is logic
        w=[z for _,z in IN[k] if z not in memo and z!=y]
        if w: memo.setdefault(('busy',y),0); memo[('busy',y)]+=1
        if w and memo[('busy',y)]<3: st+=w; continue
        memo[y]=frozenset().union(*[memo.get(z,frozenset()) for _,z in IN[k]]); st.pop()
    return memo[x]
R={}
for k,(nm,ty,c) in enumerate(cells):
    if known(ty): R[nm]=[clk(k),sorted(frozenset().union(*[src(x) for a,x in IN[k] if a in('D','CE','SET','RESET','PRESET','CLEAR')]))]
json.dump(R,open(sys.argv[2],'w')); C=collections.Counter(v[0] for v in R.values()); print('cells',len(cells),'registers',len(R)); print('clocks',C.most_common(14)); print('pairs',collections.Counter((v[0],s) for v in R.values() for s in v[1]).most_common(40))
if len(sys.argv)>3:   # by pin, for one register
    rx=re.compile(sys.argv[3]); by={cells[k][0]:k for k in range(len(cells))}
    def who(x,d=0,seen=set()):
        k=drv.get(x)
        if k is None or (x in seen) or d>9: return
        seen.add(x)
        if COMB.match(cells[k][1]):
            for a,z in IN[k]:
                if any('clk_g' in q for q in src(z)): who(z,d+1,seen)
        elif 'clk_g' in clk(k): print('      from',cells[k][0],cells[k][1])
    for nm,k in by.items():
        if rx.search(nm):
            print(nm,cells[k][1])
            for a,x in IN[k]: print('   ',a,sorted(src(x)));  (a!='CLK') and who(x,0,set())
