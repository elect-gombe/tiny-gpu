# pair_random_onchip.py OUTDIR SEED | check : LD2 and ST2 in the vertex memory (0x8000 + 16 v + 2 w; 16 bits are looked at, it has no 32-bit words here) and the shared memory (0x24000 + 32 s + 2 w: slots that wait for no DMA), between pairs in SDRAM: the first word is as for LD and ST, ST2 leaves the
# second word as it was, LD2's second register may hold anything, nothing hangs
import sys,os,random,json
sys.argv,av=[sys.argv[0],'x','check0'],sys.argv
src0=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'pair_random.py')).read().split("if sys.argv[2]!='check'")[0]; exec(src0)
d=av[1]; NL=16; PL=os.environ.get('PLAIN'); KS=os.environ.get('KS','dvs'); LO={'v':0xFFFF}
def gen2(r,b1,mem,res0):
    p=[' ISHL R5, R29, #4',' IADD R5, R5, R31',' ISHL R0, R5, #2',' ISHL R1, R5, #4',' IADD R1, R1, #0x8000',' ISHL R2, R5, #5',' IADD R2, R2, #0x24000',' ISHL R3, R5, #1',' IADD R3, R3, #0x%x'%(0x08000000|(FBB*2))]
    exp=[]; note=[]; val={}
    def out(reg,v,what): p.append(f' ST R3, {reg}, #{2*resw(res0+len(exp),0)}'); exp.append(v); note.append(what)
    B={'d':'R0','v':'R1','s':'R2'}; W={'d':[0],'v':[0,2,4],'s':[0,2,4,6]}
    def adr(k,w): return 0x10000+2*w if k=='d' else 2*w
    for k in KS:
        for w in W[k]:
            for h in (0,1):
                c=r.getrandbits(15); p.extend([' ISHL R4, R5, #16',f' IADD R4, R4, #{c}',f' ST {B[k]}, R4, #0x{adr(k,w+h):x}']); val[k,w+h]=[((t<<16)+c)&M for t in range(N)]
    for step in range(9):
        todo=[]
        for i in range(3):
            k=r.choice([x for x in 'ddvvss' if x in KS]); w=r.choice(W[k]); h=r.choice((0,0,1)) if k=='d' else 0
            if r.random()<.5:
                R=6+2*i; V=[]
                for e in (0,1): c=r.getrandbits(15); p.extend([' ISHL R4, R5, #16',f' IADD R{R+e}, R4, #{c}']); V.append([((t<<16)+c)&M for t in range(N)])
                todo.append((f' ST2 {B[k]}, R{R}, #0x{adr(k,w+h):x}',None)); val[k,w+h]=V[0]
                if k=='d': val[k,w+(h^1)]=V[1]
            else:
                R=14+2*i; todo.append((f' LD2 R{R}, {B[k]}, #0x{adr(k,w+h):x}',[(f'R{R}',val[k,w+h],f'step {step} {k} word {w+h}')]+([(f'R{R+1}',val[k,w+(h^1)],f'step {step} {k} second of {w+h}')] if k=='d' else [])))
        p.extend(x for x,_ in todo)
        for _,y in todo:
            for z in y or []:
                if ' v word' in z[2]: p.append(f' IAND {z[0]}, {z[0]}, #65535'); z=(z[0],[x&65535 for x in z[1]],z[2])
                out(*z)
    for k in KS:
        for w in W[k]:
            for h in (0,1): p.append(f' LD R12, {B[k]}, #0x{adr(k,w+h):x}'); p.extend([' IAND R12, R12, #65535'] if k=='v' else []); out('R12',[x&LO.get(k,M) for x in val[k,w+h]],f'at the end {k} word {w+h}')
    if PL: p=[x.replace('LD2','LD').replace('ST2','ST') for x in p]
    return '\n'.join(p+[' RET','']),exp,note
if av[2]!='check':
    os.makedirs(d,exist_ok=True); r=random.Random(int(av[2])); mem={FBB+i:0xEEEEEEEE for i in range(480*512)}; E=[]; at=0x140000; P0=None; kk=0
    for n in range(NL):
        src,exp,note=gen2(r,0,mem,kk); W_=words(src); assert len(W_)<=1000,len(W_); E+=list(zip(exp,note)); kk+=len(exp)
        for i,w in enumerate(W_): mem[0x100000+n*0x1000+i]=w
        for i,w in enumerate([int(n==NL-1),N,0x5F0000,0x600000+n*0x10000,0,0,0x100000+n*0x1000,0]): mem[at+8*n+i]=w
        P0=P0 or W_; open(d+f'/p{n}.s','w').write(src)
    f=open(d+'/frame.hex','w'); q=None
    for a in sorted(mem):
        if q is None or a!=q+1: f.write('@%x\n'%a)
        f.write('%08x\n'%mem[a]); q=a
    f.close(); open(d+'/prog.hex','w').write('\n'.join('%08x'%w for w in P0)+'\n'); open(d+'/cmds.txt','w').write('00 0\nc 200\nl %x\nc 1\n'%at); json.dump(E,open(d+'/exp.json','w')); print('made',len(E))
else:
    sys.argv=[av[0],d,'check']; exec("if sys.argv[2]!='check'"+open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'pair_random.py')).read().split("if sys.argv[2]!='check'")[1])
