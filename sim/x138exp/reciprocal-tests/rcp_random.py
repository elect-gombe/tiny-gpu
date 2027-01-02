# rcp_random.py OUTDIR FIRST N : N images a<k>.hex (each a program of its own, six launches of up to 256 threads) with many reciprocals, and cmds.txt for them
# What is close to an FRCP: multiplies, FMAs (no: constants), additions, comparisons, conversions, pixel instructions, integers, loads of one and two words (LD4=1: four, a circuit with P4 1 or 3) into both files (from memory nobody writes, near and far: hits and misses),
# TEX.LF, branches that only some lanes take, further reciprocals of the same warp. The wait fields are the shortest ones that are right (now and then longer), so that as much as possible is under way.
# Every result goes into a running number of its thread; that and the registers are stored. The same program gives the same words whatever the memory's pace: two circuits, or two paces, are compared word by word.
import sys,os,random,struct
sys.path.insert(0,os.environ['ASM']); import asm
OUT=0x20000; INP=0x40000; LST=0x1000; PRG=0x10000; NOISE=0x80000; NN=0x10000; NL=6; NT=256; NR=40
f2b=lambda x: struct.unpack('<I',struct.pack('<f',x))[0]
class P:
    def __init__(s,r): s.r=r; s.g=random.Random(5); s.t=[]; s.nl=0; s.cut()
    def cut(s): s.fq=[]; s.ld=set(); s.tx=set(); s.all=True        # all: what came before is not known (a branch's end): wait for everything
    def add(s,line,kind,rd,wr):
        if kind=='fp' and 'FRCP' in line and BG and s.g.random()<.8: kind='bg'; line=line.replace('FRCP','FRCP_B')      # beside its warp's others: bit 35, waited for as a TEX is        # rd, wr: registers read, written. fq: what the FP instructions write that may still be on their way, in order
        u=set(rd)|set(wr); k=next((k for k in range(len(s.fq)) if s.fq[-1-k]&u),None); n=3 if k is None else min(k,2); l=not(s.ld&u); t=not(s.tx&u)
        if s.r.random()<.08: n=min(n,s.r.randrange(4))
        if kind=='ld' and s.r.random()<.05: l=False
        if kind=='join' or s.all: n=0; l=t=False
        if not l: s.ld=set()
        if not t: s.tx=set()
        if n<3: s.fq=s.fq[len(s.fq)-n:] if n else []
        if kind=='fp': s.fq.append(set(wr))
        if kind=='ld': s.ld|=set(wr)
        if kind in('tex','bg'): s.tx|=set(wr)
        s.all=False; s.t.append((line,n|l<<2|t<<3))
def words(p):
    L=[x[0] for x in p.t]; W=asm.assemble('\n'.join(l.replace('LD2','LD').replace('LD4','LD').replace('FRCP_B','FRCP') for l in L)); I=[x for x in p.t if not x[0].strip().endswith(':')]; assert len(I)==len(W); o=[]
    for (l,w4),w in zip(I,W):
        w|=(1<<17 if 'LD2' in l else 3<<16 if 'LD4' in l else 1<<35 if 'FRCP_B' in l else 0); op=w>>28&15
        pos=16 if op==9 else 8 if op==1 else 0
        assert not w>>pos&15,(l,hex(w)); w|=w4<<pos; o+=[w&0xFFFFFFFF,w>>32]
    return o
def prog(r):
    p=P(r); a=p.add; C=dict(FRCP=0)
    a(' ISHL R5, R29, #4','i',['R29'],['R5']); a(' IADD R5, R5, R31','i',['R5','R31'],['R5']); a(' ISHL R3, R5, #1','i',['R5'],['R3']); a(' IADD R7, R3, #0x10000','i',['R3'],['R7'])
    a(' ISHL R0, R5, #5','i',['R5'],['R0']); a(' ISHL R1, R5, #8','i',['R5'],['R1']); a(' ISHL R2, R5, #3','i',['R5'],['R2']); a(' MOV R6, R5','i',['R5'],['R6']); a(' MOV R4, #128','i',[],['R4']); a(' SETF R4','fp',['R4'],['R31x'])
    for i in range(16): a(f' LD F{i}, R7, #{512*i}','ld',['R7'],[f'F{i}'])
    for i in range(8,16): a(f' LD R{i}, R7, #{512*(i+8)}','ld',['R7'],[f'R{i}'])
    fn=lambda: '' if not SFU else ':%d'%r.randrange(7)
    F=lambda: 'F%d'%r.randrange(16); G=lambda: 'R%d'%r.randrange(8,16); st=dict(out=0,rc=None)
    def noise(al):
        b,s=r.choice([('R0',32),('R1',256),('R2',8)]); top=2*NN-s*NT-64; return b,0x08000000|(2*NOISE+(r.randrange(top)&~(al-1) if r.random()<.7 else r.randrange(4)*al))
    def one(sty):
        q=r.random(); w=[(.34,.72,.80,.88,.96),(.15,.75,.80,.90,.97),(.30,.40,.50,.85,.95),(.5,.75,.85,.9,.95),(.22,.42,.75,.85,.97)][sty]
        if q<w[0]:
            x=F(); y=st['rc'] if st['rc'] and r.random()<.35 else F(); a(f' FRCP{fn()}.32 {x}, {y}','fp',[y],[x]); C['FRCP']+=1; st['rc']=x if r.random()<.8 else None
            if r.random()<.3: z=F(); y=r.choice([x,F()]); a(f' FRCP{fn()}.32 {z}, {y}','fp',[y],[z]); C['FRCP']+=1
        elif q<w[1]:
            x,y,z=F(),F(),F(); k=r.choice(['FMUL','FMUL','FMUL','FADD','FADD','FSUB']); y=st['rc'] if st['rc'] and r.random()<.25 else y; a(f' {k}.32 {x}, {y}, {z}','fp',[y,z],[x])
        elif q<w[2]:
            k=r.randrange(7); z=f':{k}' if k else ''; c=r.randrange(6)
            if c==0: x,y,v=G(),F(),F(); a(f' FMULI.32{z} {x}, {y}, {v}','fp',[y,v],[x])
            elif c==1: x,y=G(),F(); a(f' FCVT.32{z} {x}, {y}, 1','fp',[y],[x])
            elif c==2: x,y=F(),G(); a(f' FCVTU.32{z} {x}, {y}','fp',[y],[x])
            elif c==3: x,y=G(),G(); a(f' LERP8 {x}, {y}, #0','fp',[y,'R31x'],[x])
            elif c==4: x,y,v=G(),G(),G(); a(f' MOD565 {x}, {y}, {v}','fp',[y,v],[x])
            else: x,y,v=G(),F(),F(); a(f' {r.choice(["FLT","FEQ","FLE"])} {x}, {y}, {v}','i',[y,v],[x])
        elif q<w[3]:
            c=r.randrange(8)
            if c<4: k=r.choice('FR'); x=F() if k=='F' else G(); b,o=noise(2); a(f' LD {x}, {b}, #0x{o:x}','ld',[b],[x])
            elif c<6: k=r.choice('FR'); n=r.randrange(8) if k=='F' else r.randrange(4,8); b,o=noise(4); a(f' LD2 {k}{2*n}, {b}, #0x{o:x}','ld',[b],[f'{k}{2*n}',f'{k}{2*n+1}'])
            elif c<7 and LD4: k=r.choice('FR'); n=r.randrange(4) if k=='F' else r.randrange(2,4); b,o=noise(8); a(f' LD4 {k}{4*n}, {b}, #0x{o:x}','ld',[b],[f'{k}{4*n+j}' for j in range(4)])
            else: i=r.randrange(16); a(f' LD F{i}, R7, #{512*i}','ld',['R7'],[f'F{i}'])
        elif q<w[4]:
            c=r.randrange(4)
            if c: x=r.choice([F(),G()]); a(f' ISHL R17, R6, #1','i',['R6'],['R17']); a(' IADD R6, R6, R17','i',['R6','R17'],['R6']); a(f' IXOR R6, R6, {x}','i',['R6',x],['R6'])
            else: x,y,v=G(),G(),G(); a(f' {r.choice(["IADD","IXOR","IMUL"])} {x}, {y}, {v}','i',[y,v],[x])
        elif TEX: x,y,v=G(),F(),F(); a(f' TEX.LF {x}, {y}, {v}','tex',[y,v],[x])
        else: x=F(); a(f' MOV {x}, R6','i',['R6'],[x])
    while len(p.t)<370:
        sty=r.randrange(5)
        for _ in range(r.randrange(8,30)): one(sty)
        if r.random()<.5:
            x=G(); b=r.randrange(4); a(f' ISHR R16, {r.choice([x,"R5"])}, #{b}','i',[x,'R5'],['R16']); n=p.nl; p.nl+=1; B=r.choice(['BZ','BNZ']); two=r.random()<.5
            a(f' {B} R16, L{n}, J{n}','br',['R16'],[])
            for _ in range(r.randrange(1,9)): one(sty)
            p.t.append((f'L{n}:',0)) ; p.cut()
            p.t.append((f'J{n}:',0)); a(' JOIN','join',[],[]); p.cut()
        if r.random()<.35 and st['out']<12:
            x=r.choice([F(),'R6',G()]); a(f' ST R3, {x}, #{1024*st["out"]}','st',['R3',x],[]); st['out']+=1
    for x in ['R6']+[f'F{i}' for i in range(16)]+[f'R{i}' for i in range(8,16)]: a(f' ST R3, {x}, #{1024*st["out"]}','st',['R3',x],[]); st['out']+=1
    a(' RET','join',[],[]); assert st['out']<=NR; return p,C
LD4=int(os.environ.get('LD4','0')); TEX=int(os.environ.get('TEX','1')); SFU=int(os.environ.get('SFU','0')); BG=int(os.environ.get('BG','0'))      # SFU=1: FRCP:n, a circuit with special_functions.py. BG=1: four of five FRCPs with bit 35 (frcp_aside.py); the same programs otherwise
def main():
    d,f0,n=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); os.makedirs(d,exist_ok=True); tot=0
    nr=random.Random(4711); noise={NOISE+i:(nr.getrandbits(32) if nr.random()<.4 else f2b(nr.uniform(-1,1)*nr.choice([1,2,40,300,1e-3]))) for i in range(NN)}
    c=open(d+'/cmds.txt','w'); c.write('00 0\n1a %x\n1b 88\n'%NOISE)
    for k in range(n):
        r=random.Random(f0+k); m=dict(noise) if k==0 else {}; p,C=prog(r); W=words(p); assert len(W)<=1024,len(W); tot+=C['FRCP']
        for i in range(1024): m[PRG+i]=W[i] if i<len(W) else 0
        for i in range(NL//2*NR*512): m[OUT+i]=0xEEEEEEEE
        for l in range(NL):
            b=INP+l*0x2000; nt=NT-(l==2)*3-(l==4)*130
            for j in range(24):
                for i in range(NT): m[b+256*j+i]=f2b(r.uniform(-1,1)*r.choice([1,2,40,300])) if j<16 else r.getrandbits(32)
            for i,w in enumerate([int(l==NL-1),nt,OUT+l//2*NR*512+l%2*256,b,0,0,PRG,0]): m[LST+8*l+i]=w
        q=None
        with open(d+'/a%d.hex'%k,'w') as f:
            for a in sorted(m):
                if q is None or a!=q+1: f.write('@%x\n'%a)
                f.write('%08x\n'%m[a]); q=a
        open(d+'/p%d.s'%k,'w').write('\n'.join('%s ; %x'%x for x in p.t)); c.write('j %d\nl %x\no %d\n'%(k,LST,k))
    c.close(); open(d+'/prog.hex','w').write('@0\n00000000\n'); open(d+'/frame.hex','w').write('@0\n00000000\n'); print(d,'programs',n,'FRCP in them',tot)
main()
