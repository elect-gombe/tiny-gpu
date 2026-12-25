"""export.py NETLIST.vg OUT PREV : the synthesized netlist (Gowin's .vg) flattened for anneal.cpp, OUT.names beside it.
Start places: PREV = a placement table of Gowin's (.db, of this very netlist) or the prefix of an earlier OUT with its PREV.pl:
places go over by name, what is new starts at its neighbours' middle.
export.py NETLIST.vg - PLACED.db FREE : only checks a placement: registers whose input is shut, and the wiring.
If one is shut it ends with 3, the cells that feed them and those in their way are added to the file FREE (emit.py then leaves those alone)."""
import collections,os,re,struct,sys
T={'LUT1':21,'LUT2':22,'LUT3':23,'LUT4':24,'MUX2_LUT5':33,'MUX2_LUT6':34,'MUX2_LUT7':35,'MUX2_LUT8':36,'DFFRE':64,'DFFSE':68,'ALU':106,'RAM16SDP4':97,'RAM16SDP2':96,'RAM16SDP1':95,'RAM16S4':94,'DPB':201,'SDPB':199,'SDPX9B':200,'MULTALU27X18':185,'MULT27X36':188,'MULT12X12':187,'IBUF':115,'OBUF':116,'PLL':213}
def parse(p):
    t=open(p).read(); mods={}
    for m in re.finditer(r'^module\s+(\S+)\s*\((.*?)^endmodule',t,re.S|re.M):
        name,body=m.groups(); d={}
        for q in re.finditer(r'^\s*(input|output|inout)\s*(?:\[(\d+):(\d+)\])?\s*([^;]+);',body,re.M):
            for z in q[4].split(','): d[z.strip()]=(q[1],int(q[2]) if q[2] else None,int(q[3]) if q[3] else None)
        inst=re.findall(r'^\s{2}(\\?[A-Za-z_]\S*)\s+(\\?\S+)\s*\(\s*\n(.*?)\n\);',body,re.S|re.M)
        wires={}
        for q in re.finditer(r'^\s*wire\s*(?:\[(\d+):(\d+)\])\s*([^;]+);',body,re.M):
            for z in q[3].split(','): wires[z.strip()]=(int(q[1]),int(q[2]))
        w32=set(re.findall(r'defparam\s+(\\?\S+)\s*\.BIT_WIDTH_[01]\s*=\s*32\s*;',body)); mods[name]=(d,inst,wires,w32)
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
    return [re.sub(r'\s+(?=\[)','',s)] if s else []        # '\a[1] [2]' and bit 2 of '\a[1] [7:0]' are one net
PIN=re.compile(r'\.(\\?\S+?)\s*\(((?:[^()]|\([^()]*\))*)\)')
OUTP={'F','O','Q','SUM','COUT','DO','DOA','DOB','DOUT','CASO','SO','CLKOUT0','CLKOUT1','LOCK'}
# a block RAM 32 bits wide becomes two of 16 bits with the same addresses, the upper half in a cell of its own (as Gowin does)
for m,(d,inst,wires,w32) in list(mods.items()):
    if not w32: continue
    new=[]; add=[]
    for ty,nm,con in inst:
        if ty!='SDPB' or nm not in w32:
            new.append((ty,nm,con))
            continue
        half=['','']
        for pn,net in PIN.findall(con):
            if pn in('DI','DO'):
                b=bits(net); n1=len(b)
                if n1==1 and b[0] not in('GND','VCC'):
                    w=wires.get(b[0]) or d.get(b[0],(0,None,None))[1:]
                    if w and w[0] is not None: b=['%s[%d]'%(b[0],i) for i in range(w[0],w[1]-1,-1)]
                half[0]+='.%s({%s}),'%(pn,','.join(b[-16:])); half[1]+='.%s({%s}),'%(pn,','.join(b[:-16])) if len(b)>16 else ''
            else: half[0]+='.%s(%s),'%(pn,net); half[1]+='.%s(%s),'%(pn,net)
        new.append((ty,nm,half[0])); add.append((ty,('\\' if nm[0]=='\\' else '')+'gowin_add_SDPB_'+nm.lstrip('\\'),half[1]))
    last=max(j for j,q in enumerate(new) if q[0]=='SDPB'); sub=next((j for j in range(last,len(new)) if new[j][0] in mods),len(new)); mods[m]=(d,new[:sub]+add+new[sub:],wires,w32)      # (before the next module inside, the order of Gowin's table)
cells=[]; nets=collections.defaultdict(list);
# union of nets through hierarchy: resolve top-down
def go(m,path,pmap):
    ports,inst,wires=mods[m][:3]
    def res(n):
        n=n.strip()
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
        elif ty in T or ty=='INV':
            i=len(cells); cells.append((T.get(ty,0),ty,path,nm))
            for pn,net in PIN.findall(con):
                for x in bits(net):
                    r=res(x)
                    if r: nets[r].append((i,pn))
go('top_x138','',{})

# INV cells: taken into the pin they feed where that can invert (enable, set/reset, controls of blocks, adder inputs); a LUT1 anywhere else. INVP: (cell, pin) read inverted
INVP=set(); invc=[i for i,c in enumerate(cells) if c[1]=='INV']; at_=collections.defaultdict(dict)
for n,ps in nets.items():
    for i,pn in ps:
        if cells[i][1]=='INV': at_[i][pn]=n
gone=set(); base=lambda pn: re.sub(r'\d+$','',pn)
def soak(i,pn):
    t=cells[i][1]; b=base(pn); return t[:3]=='DFF' and b in('CE','RESET','SET','CLEAR','PRESET') or t in('DPB','SDPB','SDPX9B') and b in('CEA','CEB','OCE','OCEA','OCEB','RESET','RESETA','RESETB','WREA','WREB') or t=='ALU' and pn in('I0','I1','I3') or t[:4]=='MULT' and b in('CE','RESET')
for i in invc:
    a,b=at_[i].get('I'),at_[i].get('O'); sk=[q for q in nets.get(b,[]) if q[0]!=i] if b else []
    if a and all(soak(*q) for q in sk):
        gone.add(i); nets[a]=[q for q in nets[a] if q[0]!=i]+sk; INVP^=set(sk); nets.pop(b,None)
    else:
        cells[i]=(21,'LUT1')+cells[i][2:]
        for n,x,y in((a,'I','I0'),(b,'O','F')):
            if n: nets[n]=[(j,y if j==i else pn) for j,pn in nets[n]]
if gone:
    nw={}; k_=0
    for i in range(len(cells)):
        if i not in gone: nw[i]=k_; k_+=1
    cells=[c for i,c in enumerate(cells) if i not in gone]; INVP={(nw[i],pn) for i,pn in INVP}
    for n in list(nets): nets[n]=[(nw[i],pn) for i,pn in nets[n]]

pos=[None]*len(cells); prev=sys.argv[3]
if prev.endswith('.db'):
    # 20 bytes a cell from byte 24 on: kind, row, column, slot ..; the netlist's order, with a few cells of the tool's own between
    b=open(prev,'rb').read(); m=struct.unpack('<I',b[:4])[0]
    R=[struct.unpack('<HHHHIII',b[4+20*i:24+20*i]) for i in range(1,m+1) if 24+20*i<=len(b)]
    a=[c[0] for c in cells]; seq=[r[0] for r in R]; i=j=0
    while i<len(a) and j<len(seq):
        if a[i]==seq[j] and (a[i:i+12]==seq[j:j+12] or len(a)-i<12): pos[i]=R[j][1:4]; i+=1; j+=1; continue
        best=next(((d,s-d) for s in range(1,60) for d in range(s+1) if a[i+d:i+d+12]==seq[j+s-d:j+s-d+12]),None)
        if not best: i+=1; j+=1; continue
        for k in range(min(best)):
            if a[i+k]==seq[j+k]: pos[i+k]=R[j+k][1:4]
        i+=best[0]; j+=best[1]
else:
    old=dict(zip((l.split(' ',1)[1] for l in open(prev+'.names').read().split('\n') if l),(tuple(map(int,l.split()[1:])) for l in open(prev+'.pl'))))
    for i,(ty,tn,p,nm) in enumerate(cells): pos[i]=old.get((p+'/'+nm).replace('\\','').strip('/'))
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
                if o and d not in o and not(cells[d][1][:4]=='MUX2' and pos[d] and pos[d][:2]==pos[i][:2]): shut+=1; free+=[(cells[j][2]+'/'+cells[j][3]).replace('\\','').strip('/') for j in [d]+o]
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
K={'LUT':0,'DFF':1,'ALU':2,'RAM':3,'DPB':4,'SDP':4,'MUX':7}
# a register that alone reads a LUT, ALU or multiplexer shares its slot (kind 1); any other takes a slot of its own (kind 10)
mate={}
for n,ps in nets.items():
    if len(ps)==2 and n in drv and cells[drv[n]][1][:3] in('LUT','ALU','MUX'):
        for i,pn in ps:
            if pn=='D' and cells[i][1][:3]=='DFF': mate[drv[n]]=i
kept=set(mate.values())
o=open(sys.argv[2],'w')
for i,(ty,tn,p,nm) in enumerate(cells):
    k=5 if tn=='MULTALU27X18' else 6 if tn=='MULT27X36' else 9 if tn=='MULT12X12' else 10 if tn[:3]=='DFF' and i not in kept else K.get(tn[:3],8)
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
prev={i:cout[n] for i,n in cin.items() if n in cout}; nxt={p:i for i,p in prev.items()}; gr=[]; ng=0
for i,x in enumerate(cells):
    if x[1]=='ALU' and i not in prev:
        q=[i]
        while q[-1] in nxt: q.append(nxt[q[-1]])
        gr.append([(c,k//6) for k,c in enumerate(q)])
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
print('groups',ng,'registers in a shared slot',len(kept))
o.close()
with open(sys.argv[2]+'.names','w') as f:
    for ty,tn,p,nm in cells: f.write(tn+' '+(p+'/'+nm).replace('\\','').strip('/')+'\n')
