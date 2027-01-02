"""export.py NETLIST.vg OUT PREV : the synthesized netlist (Gowin's .vg) flattened for anneal.cpp, OUT.names beside it.
Start places: PREV = a placement table of Gowin's (.db, of this very netlist) or the prefix of an earlier OUT with its PREV.pl:
places go over by name, what is new starts at its neighbours' middle.
export.py NETLIST.vg - PLACED.db FREE [PL] : only checks a placement: registers whose input is shut, and the wiring.
If one is shut it ends with 3, the cells that feed them and those in their way are added to the file FREE (emit.py then leaves those alone)."""
import collections,os,re,struct,sys
T={'LUT1':21,'LUT2':22,'LUT3':23,'LUT4':24,'MUX2_LUT5':33,'MUX2_LUT6':34,'MUX2_LUT7':35,'MUX2_LUT8':36,'DFFRE':64,'DFFSE':68,'ALU':106,'RAM16SDP4':97,'RAM16SDP2':96,'RAM16SDP1':95,'RAM16S4':94,'DPB':201,'SP':88,'SDPB':199,'SDPX9B':200,'MULTALU27X18':185,'MULT27X36':188,'MULT12X12':187,'MULTADDALU12X12':186,'IBUF':115,'OBUF':116,'PLL':213}
def parse(p):
    t=open(p).read(); mods={}
    for m in re.finditer(r'^module\s+(\S+)\s*\((.*?)^endmodule',t,re.S|re.M):
        name,body=m.groups(); d={}
        for q in re.finditer(r'^\s*(input|output|inout)\s*(?:\[(\d+):(\d+)\])?\s*([^;]+);',body,re.M):
            for z in q[4].split(','): d[z.strip()]=(q[1],int(q[2]) if q[2] else None,int(q[3]) if q[3] else None)
        inst=re.findall(r'^\s{2}(\\?[A-Za-z_~]\S*)\s+(\\?\S+)\s*\(\s*\n(.*?)\n\);',body,re.S|re.M)
        wires={}
        for q in re.finditer(r'^\s*wire\s*(?:\[(\d+):(\d+)\])\s*([^;]+);',body,re.M):
            for z in q[3].split(','): wires[z.strip()]=(int(q[1]),int(q[2]))
        mods[name]=(d,inst,wires)          # (~: the encrypted controller's type is \\~GW_..; without it no placement knew of the controller)
    return mods
mods=parse(sys.argv[1])
def bits(s):
    s=s.strip()
    if s.startswith('{'):
        r=[]
        for x in s[1:-1].split(','): r+=bits(x)
        return r
    k=re.match(r'(.*)\[(\d+):(\d+)\]$',s,re.S)
    if k:
        a,b=int(k[2]),int(k[3]); return ['%s[%d]'%(k[1].strip(),i) for i in (range(a,b-1,-1) if a>=b else range(a,b+1))]
    return [s] if s else []
PIN=re.compile(r'\.(\\?\S+?)\s*\(((?:[^()]|\([^()]*\))*)\)')
OUTP={'F','O','Q','SUM','COUT','DO','DOA','DOB','DOUT','CASO','SO','CLKOUT0','CLKOUT1','LOCK'}
cells=[]; nets=collections.defaultdict(list); inv={}
# union of nets through hierarchy: resolve top-down
def go(m,path,pmap):
    ports,inst,wires=mods[m]
    def res(n):
        n=re.sub(r'\s+','',n)                              # (a bit of a bus is \\x[1] [3] where it stands alone, and \\x[1][3] out of a range)
        if n in('GND','VCC'): return None
        return pmap.get(n) or path+'/'+n
    for ty,nm,con in inst:
        if ty in mods:
            pm={}
            for pn,net in PIN.findall(con):
                bs=bits(net); dd=mods[ty][0].get(pn)
                if dd and dd[1] is not None:
                    a,b=dd[1],dd[2]; ix=list(range(a,b-1,-1)) if a>=b else list(range(a,b+1))
                    if len(bs)==1 and len(ix)>1:
                        w=wires.get(bs[0]) or (ports.get(bs[0]) or (0,None,None))[1:]
                        if w and w[0] is not None: bs=[bs[0]+'[%d]'%i for i in (range(w[0],w[1]-1,-1) if w[0]>=w[1] else range(w[0],w[1]+1))]
                    for i,x in zip(ix,bs): pm['%s[%d]'%(pn,i)]=res(x)
                elif bs: pm[pn]=res(bs[0])
            go(ty,path+'/'+nm,pm)
        elif ty in T:
            i=len(cells); cells.append((T[ty],ty,path,nm))
            for pn,net in PIN.findall(con):
                bs=bits(net); w=wires.get(bs[0]) or (ports.get(bs[0]) or (0,None,None))[1:] if len(bs)==1 else None
                if w and w[0] is not None: bs=[bs[0]+'[%d]'%i for i in (range(w[0],w[1]-1,-1) if w[0]>=w[1] else range(w[0],w[1]+1))]       # (a bus by its name alone)
                for x in bs:
                    r=res(x)
                    if r: nets[r].append((i,pn))
        elif ty.startswith('\\~'):                                # Gowin's DDR3 controller, encrypted: one cell that stays where its room is kept (LEFT)
            i=len(cells); cells.append((0,'IP',path,nm))
            for pn,net in PIN.findall(con):
                bs=bits(net); w=wires.get(bs[0]) or (ports.get(bs[0]) or (0,None,None))[1:] if len(bs)==1 else None
                if w and w[0] is not None: bs=[bs[0]+'[%d]'%i for i in (range(w[0],w[1]-1,-1) if w[0]>=w[1] else range(w[0],w[1]+1))]
                for x in bs:
                    r=res(x)
                    if r: nets[r].append((i,'IP'))
        elif ty=='AE350_SOC':                                    # the chip's RISC-V: a hard block, one fixed cell (its pins pull the bridges to it)
            i=len(cells); cells.append((0,ty,path,nm))
            for pn,net in PIN.findall(con):
                if pn.endswith('_CLK'): continue
                bs=bits(net); w=wires.get(bs[0]) or (ports.get(bs[0]) or (0,None,None))[1:] if len(bs)==1 else None
                if w and w[0] is not None: bs=[bs[0]+'[%d]'%i for i in (range(w[0],w[1]-1,-1) if w[0]>=w[1] else range(w[0],w[1]+1))]
                for x in bs:
                    r=res(x)
                    if r: nets[r].append((i,'IP'))
        elif ty=='OSER10':                                       # the HDMI serializers, at their pads
            i=len(cells); cells.append((0,ty,path,nm))
            for pn,net in PIN.findall(con):
                r=res(bits(net)[0]) if pn not in('PCLK','FCLK') and bits(net) else None
                if r: nets[r].append((i,pn))
        elif ty=='INV':
            q=dict(PIN.findall(con)); inv[res(q['O'])]=res(q['I'])
def top():                                                        # the one module that no other uses
    used={ty for _,inst,_ in mods.values() for ty,_,_ in inst}; t=[m for m in mods if m not in used]
    if len(t)!=1: sys.exit('the top module cannot be told: '+', '.join(t or mods))
    return t[0]
go(top(),'',{})
# an inverter is no cell of the placement: what it drives hangs on its input, by pins with a ~ after the name
for n in list(inv):
    s=n; k=0
    while s in inv: s=inv[s]; k+=1
    if n in nets: q=nets.pop(n); nets[s]+=[(i,pn+'~' if k%2 else pn) for i,pn in q] if s else []

pos=[None]*len(cells); prev=sys.argv[3]
if prev.endswith('.db'):
    # 20 bytes a cell from byte 24 on: kind, row, column, slot ..; the netlist's order, with a few cells of the tool's own between
    b=open(prev,'rb').read(); m=struct.unpack('<I',b[:4])[0]
    R=[struct.unpack('<HHHHIII',b[4+20*i:24+20*i]) for i in range(1,m+1) if 24+20*i<=len(b)]
    a=[c[0] for c in cells]; seq=[r[0] for r in R]; i=j=0
    while i<len(a) and j<len(seq):
        if a[i]==0: i+=1; continue                             # (the controller; its own cells are somewhere in Gowin's table)
        if a[i]==seq[j] and (a[i:i+12]==seq[j:j+12] or len(a)-i<12): pos[i]=R[j][1:4]; i+=1; j+=1; continue
        best=next(((d,s-d) for s in range(1,60) for d in range(s+1) if a[i+d:i+d+12]==seq[j+s-d:j+s-d+12]),None)
        if not best:
            k=next((k for k in range(j,min(len(seq),j+20000)) if seq[k]==a[i] and seq[k:k+40]==a[i:i+40]),None) if 0 in a else None
            if k is None: i+=1; j+=1
            else: j=k
            continue
        for k in range(min(best)):
            if a[i+k]==seq[j+k]: pos[i+k]=R[j+k][1:4]
        i+=best[0]; j+=best[1]
    if len(sys.argv)>5:
        # the places that were asked for (x.cst beside PL) mark where the netlist and the table meet: the cells between two marks are taken in order, or not
        # at all if their number is not the same (without the marks a few of Gowin's own cells moved the rest by one, and registers seemed shut off)
        name={(p+'/'+nm).replace('\\','').strip('/'):i for i,(_,_,p,nm) in enumerate(cells)}; at={r[:4]:j for j,r in enumerate(R)}; mark=[]
        for l in open(os.path.join(os.path.dirname(sys.argv[5]),'x.cst')):
            m=re.match(r'INS_LOC "([^"]+)" R(\d+)C(\d+)\[(\d)\]\[([AB])\];',l); i=name.get(m[1]) if m else None
            if i is not None: j=at.get((a[i],int(m[2]),int(m[3]),2*int(m[4])+(m[5]=='B'))); mark+=[(i,j)] if j is not None else []
        for i,l in enumerate(open(sys.argv[5])):
            w=tuple(map(int,l.split()))
            if w[0] in(4,5): js=[j for s in range(8) for j in [at.get((a[i],)+w[1:]+(s,))] if j is not None]; mark+=[(i,js[0])] if len(js)==1 else []
        mark.sort(); up=[]; back=[]; best=[]                    # the longest row of marks that rises in both
        import bisect
        for k,(i,j) in enumerate(mark):
            q=bisect.bisect_left(best,j); back.append(up[q-1] if q else None); best[q:q+1]=[j]; up[q:q+1]=[k]
        k=up[-1] if up else None; row=[]
        while k is not None: row.append(mark[k]); k=back[k]
        row=[(-1,-1)]+row[::-1]+[(len(a),len(seq))]; pos=[None]*len(cells); lost=0
        for (i,j),(i1,j1) in zip(row,row[1:]):
            if i>=0: pos[i]=R[j][1:4]
            ca=collections.Counter(a[i+1:i1]); cs=collections.Counter(seq[j+1:j1]); by={}
            for t in range(j+1,j1): by.setdefault(seq[t],[]).append(t)
            for t in range(i+1,i1):
                if a[t] and ca[a[t]]==cs[a[t]]: pos[t]=R[by[a[t]].pop(0)][1:4]
                else: lost+=1
        print('marks %d, out of order %d; cells whose place cannot be told %d'%(len(mark),len(mark)-len(row)+2,lost))
else:
    old=dict(zip((l.split(' ',1)[1] for l in open(prev+'.names').read().split('\n') if l),(tuple(map(int,l.split()[1:])) for l in open(prev+'.pl'))))
    for i,(ty,tn,p,nm) in enumerate(cells): q=(p+'/'+nm).replace('\\','').strip('/'); pos[i]=old.get(q) or old.get('core[0].'+q)       # (top_ddr has no row of cores)
print('cells',len(cells),'with a place',sum(q is not None for q in pos))
drv={n:i for n,ps in nets.items() for i,pn in ps if pn in OUTP}
if sys.argv[2]=='-':
    # a register is reached only through the LUT or ALU of its own slot: another cell in that slot shuts it, and the net cannot be routed
    at=collections.defaultdict(list); shut=0; free=[]; wl=0; ns=0
    for i,q in enumerate(pos):
        if q: at[q].append(i)
    for n,ps in nets.items():
        q=[pos[i] for i,_ in ps if pos[i]]
        if 2<=len(q) and len(ps)<=1500: wl+=max(a[0] for a in q)-min(a[0] for a in q)+max(a[1] for a in q)-min(a[1] for a in q); ns+=1
        for i,pn in ps:
            if pn=='D' and cells[i][1][:3]=='DFF' and pos[i] and n in drv:
                o=[j for j in at[pos[i]] if cells[j][1][:3] in('LUT','ALU','RAM')]; d=drv[n]
                if o and d not in o and pos[d] and not(cells[d][1][:4]=='MUX2' and pos[d] and pos[d][:2]==pos[i][:2]): shut+=1; free+=[(cells[j][2]+'/'+cells[j][3]).replace('\\','').strip('/') for j in [d]+o]
    if len(sys.argv)>5:                                     # are the block RAMs and multipliers on the sites that were asked for?
        off=[(i,p) for i,p in enumerate(tuple(map(int,l.split())) for l in open(sys.argv[5])) if p[0] in(4,5,6) and pos[i] and pos[i][:2]!=p[1:]]
        print('block RAMs and multipliers not on their site: %d'%len(off))
        for i,p in off[:12]: print('  ',cells[i][1],cells[i][3][-50:],'asked',p[1:],'is at',pos[i][:2])
    # registers of the encrypted controller behind LUTs of ours are shut off too (3,851 of them once: such a build does not route, and Gowin does not say why)
    if any(c[0]==0 for c in cells):
        ff={q for i,q in enumerate(pos) if q and cells[i][1][:3]=='DFF'}; lu={q for i,q in enumerate(pos) if q and cells[i][1][:3] in('LUT','ALU','RAM')}
        q=sum(r[0] in(54,60,64,68) and r[1:4] in lu and r[1:4] not in ff for r in R); x=collections.Counter(r[2]//10 for r in R if r[0] in(54,60)); print("controller's registers behind LUTs of ours: %d"%q,'; its registers with a clear by 10 columns',[x[i] for i in range(19)])
        if q>int(os.environ.get('CSHUT',0)): sys.exit(4)
    print('registers shut off: %d; wiring %d tiles, %.1f a net'%(shut,wl,wl/ns)); open(sys.argv[4],'a').write(''.join(f+'\n' for f in free)); sys.exit(3 if shut else 0)
pos=[q and tuple(q[:2]) for q in pos]
nb=collections.defaultdict(list)
for n,ps in nets.items():
    if len(ps)<=40:
        for i,_ in ps:
            if pos[i] is None: nb[i]+=[j for j,_ in ps if j!=i]
for _ in range(8):
    for i,js in nb.items():
        q=[pos[j] for j in js if pos[j]]
        if q: pos[i]=(sorted(a for a,b in q)[len(q)//2],sorted(b for a,b in q)[len(q)//2])
for i,x in enumerate(cells):
    if x[1]=='OSER10': pos[i]=((103,101,58,105)[int(re.search(r'\d',x[3])[0])],180)        # (IOR103, 101, 58, 105: tmds_d_p[0 .. 2], tmds_clk_p of x138_ddr.cst)
    if x[1]=='AE350_SOC': pos[i]=(0,160)                  # (R0C160 in Gowin's timing report of top_cpu)
    if x[1]=='IP': pos[i]=(55,int(os.environ.get('SHR') or os.environ.get('LEFT',3))//2)
K={'LUT':0,'DFF':1,'ALU':2,'RAM':3,'DPB':4,'SDP':4,'SP':4,'MUX':7}
# a register that alone reads a LUT, ALU or multiplexer shares its slot (kind 1); any other takes a slot of its own (kind 10)
mate={}
for n,ps in nets.items():
    if len(ps)==2 and n in drv and cells[drv[n]][1][:3] in('LUT','ALU','MUX'):
        for i,pn in ps:
            if pn=='D' and cells[i][1][:3]=='DFF': mate[drv[n]]=i
kept=set(mate.values())
o=open(sys.argv[2],'w')
for i,(ty,tn,p,nm) in enumerate(cells):
    k=5 if tn in('MULTALU27X18','MULT12X12','MULTADDALU12X12') else 6 if tn=='MULT27X36' else 10 if tn[:3]=='DFF' and i not in kept else K.get(tn[:3],8)
    o.write('c %d %d %d\n'%((k,)+tuple(pos[i] or (58,90))))
for n,ps in nets.items():
    s=sorted(set(i for i,_ in ps))
    if 2<=len(s)<=int(os.environ.get("BIG",200)): o.write('n %d %s\n'%(len(s),' '.join(map(str,s))))
with open(sys.argv[2]+'.names','w') as f:
    for ty,tn,p,nm in cells: f.write(tn+' '+(p+'/'+nm).replace('\\','').strip('/')+'\n')
# what must stay together: carry chains (6 a tile, along the row), wide multiplexers with their LUTs (one tile)
cin={}; cout={}; inp=collections.defaultdict(list)
for n,ps in nets.items():
    for i,pn in ps:
        tn=cells[i][1]
        if tn=='ALU' and pn=='CIN': cin[i]=n
        if tn=='ALU' and pn=='COUT': cout[n]=i
        if tn.startswith('MUX2') and pn in('I0','I1'): inp[i].append((pn,n))
# (a carry that something else reads too leaves the chain there, and Gowin begins a new one behind it)
prev={i:cout[n] for i,n in cin.items() if n in cout and all(pn in('CIN','COUT') for _,pn in nets[n])}; nxt={p:i for i,p in prev.items()}; gr=[]; ng=0
for i,x in enumerate(cells):
    if x[1]=='ALU' and i not in prev:
        q=[i]
        while q[-1] in nxt: q.append(nxt[q[-1]])
        gr.append([(c,k//6) for k,c in enumerate(q)])
# multipliers wired to one another directly (SOA > SIA, CASO > CASI) take sites side by side, left to right: "h k i .."
cas={n:i for n,ps in nets.items() for i,pn in ps if pn in('SOA','CASO')}; hn={}
for n,ps in nets.items():
    for i,pn in ps:
        if pn in('SIA','CASI') and n in cas: hn[cas[n]]=i
for a in [a for a in hn if a not in hn.values()]:
    q=[a]
    while q[-1] in hn: q.append(hn[q[-1]])
    o.write('h %d %s\n'%(len(q),' '.join(map(str,q))))
top={}
order={'MUX2_LUT8':0,'MUX2_LUT7':1,'MUX2_LUT6':2,'MUX2_LUT5':3}
def tree(i,out,dx=0):
    if i in top: return
    top[i]=1; out.append((i,dx))
    if cells[i][1].startswith('MUX2'):
        for pn,n in inp[i]:
            if n in drv and (cells[drv[n]][1].startswith('MUX2') or cells[drv[n]][1].startswith('LUT')): tree(drv[n],out,dx+(cells[i][1]=='MUX2_LUT8' and pn=='I0'))        # (the largest takes two tiles)
for i in sorted((i for i,x in enumerate(cells) if x[1].startswith('MUX2')),key=lambda i:order[cells[i][1]]):
    if i in top: continue
    out=[]; tree(i,out)
    gr.append(out)
seen={c for q in gr for c,_ in q}
gr+=[[(i,0)] for i in mate if i not in seen]
for q in gr:
    q+=[(mate[c],dx) for c,dx in q if c in mate]        # (the chain or tree first, then its registers)
    if len(q)>1: o.write('g %d %s\n'%(len(q),' '.join('%d %d'%c for c in q))); ng+=1
# the lanes' small multipliers, two and two on a site (one each would need more sites than there are)
m12=[i for i,x in enumerate(cells) if x[1]=='MULT12X12' and 'core_instance' in x[2]]
if os.environ.get('LEFT'):
    for a,b in zip(m12[::2],m12[1::2]): o.write('p %d %d\n'%(a,b))
print('groups',ng,'registers in a shared slot',len(kept))
o.close()
with open(sys.argv[2]+'.names','w') as f:
    for ty,tn,p,nm in cells: f.write(tn+' '+(p+'/'+nm).replace('\\','').strip('/')+'\n')
