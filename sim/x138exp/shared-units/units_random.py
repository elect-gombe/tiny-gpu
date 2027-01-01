# units_random.py OUTDIR SEED : a straight program of FP, conversions, pixel instructions and integers, close together, some of them in a part of the lanes; units_random.py A B : compare two runs' fb.hex
import sys,os,random,struct
FBB=0x200000; ROW=512; NL=6; N=256
if os.path.exists(sys.argv[2]) or not sys.argv[2].isdigit():
    # (a run without a program leaves a picture, too: two of those are alike. So each must hold what the program writes: 28 words of 6 * 256 - 3 threads, a few halves of which may be EEEE by chance)
    P=[x+'/fb.hex' for x in sys.argv[1:3]]; E=2*28*(NL*N-3)
    for p in P:
        if not os.path.exists(p): print('FAIL: no',p); sys.exit(1)
    a,b=[open(p).read().lower().split() for p in P]; c=[sum(x!='eeee' for x in v) for v in (a,b)]; n=sum(x!=y for x,y in zip(a,b))+abs(len(a)-len(b))
    if any(not E-20<=k<=E for k in c): print('FAIL: written',c,'not',E,': the program did not run (or not to its end)'); sys.exit(1)
    print('half words',c[0],'unlike',n); sys.exit(n!=0)
sys.path.insert(0,os.environ['ASM']); import asm      # (an asm.py that knows MOD565, LERP8, FMULI ..)
d=sys.argv[1]; r=random.Random(int(sys.argv[2])); os.makedirs(d,exist_ok=True)
for x in ('frame.hex','prog.hex','cmds.txt'):      # nothing old is left if what follows fails
    if os.path.exists(d+'/'+x): os.remove(d+'/'+x)
f2b=lambda x: struct.unpack('<I',struct.pack('<f',x))[0]
def body(k,lab):
    F=lambda: 'F%d'%r.randrange(6); R=lambda: 'R%d'%r.randrange(8,16); s=''; i=0; sty=r.choice([0,1,2,3])
    while i<k:
        q=r.random(); i+=1
        w={0:(.3,.55,.8),1:(.1,.75,.85),2:(.1,.25,.9),3:(.45,.75,.8)}[sty]
        if q<w[0]: s+=r.choice([f' FMUL.32 {F()}, {F()}, {F()}\n',f' FADD.32 {F()}, {F()}, {F()}\n',f' FSUB.32 {F()}, {F()}, {F()}\n',f' FRCP.32 {F()}, {F()}\n' if r.random()<.3 else f' FMUL.32 {F()}, {F()}, {F()}\n'])
        elif q<w[1]: z=r.randrange(7); z=':%d'%z if z else ''; s+=r.choice([f' FMULI.32{z} {R()}, {F()}, {F()}\n',f' FCVT.32{z} {R()}, {F()}, 1\n',f' FCVTU.32{z} {F()}, {R()}\n'])
        elif q<w[2]: s+=r.choice([f' SETF:{r.randrange(4)} {R()}\n',f' LERP8 {R()}, {R()}, {R()}\n',f' LERP8 {R()}, {R()}, #0\n',f' PK565 {R()}, {R()}\n',f' UP565:1 {R()}, {R()}\n',f' MOD565 {R()}, {R()}, {R()}\n',f' HADD565 {R()}, {R()}, {R()}\n'])
        else: s+=r.choice([f' IADD {R()}, {R()}, {R()}\n',f' IXOR {R()}, {R()}, {R()}\n',f' IMUL {R()}, {R()}, {R()}\n'])
        if lab and r.random()<.04 and k-i>6:
            n=lab.pop(); m=r.randrange(2,6); i+=m; s+=f' IAND R4, {R()}, #1\n BZ R4, L{n}, J{n}\n'+body(m,None)+f'L{n}:\nJ{n}:\n JOIN\n'
    return s
def prog():
    s=' ISHL R5, R29, #4\n IADD R5, R5, R31\n ISHL R7, R5, #1\n IADD R7, R7, #0x10000\n ISHL R3, R5, #1\n MOV R4, #128\n SETF R4\n'
    for i in range(6): s+=f' LD F{i}, R7, #{512*i}\n'
    for i in range(8): s+=f' LD R{8+i}, R7, #{512*(6+i)}\n'
    lab=list(range(99)); at=0
    for b in range(2):
        s+=body(55,lab)
        for i in range(14): s+=f' ST R3, {"F%d"%i if i<6 else "R%d"%(i+2)}, #{2*ROW*at}\n'; at+=1
    return s+' RET\n'
t=prog(); W=[x for w in asm.assemble(t) for x in (w&0xFFFFFFFF,w>>32)]; assert len(W)<=1024,len(W)
mem={}; at=0x140000
for i in range(480*ROW): mem[FBB+i]=0xEEEEEEEE
for i,w in enumerate(W): mem[0x100000+i]=w
for n in range(NL):
    b1=0x600000+n*0x4000
    for j in range(14):
        for i in range(N): mem[b1+256*j+i]=f2b(r.uniform(-1,1)*r.choice([1,2,40,300])) if j<6 else r.getrandbits(32)
    for i,w in enumerate([int(n==NL-1),N-(n==2)*3,FBB+n*32*ROW,b1,0,0,0x100000,0]): mem[at+8*n+i]=w
f=open(d+'/frame.hex','w'); p=None
for a in sorted(mem):
    if p is None or a!=p+1: f.write('@%x\n'%a)
    f.write('%08x\n'%mem[a]); p=a
f.close(); open(d+'/prog.hex','w').write('\n'.join('%08x'%w for w in W)+'\n'); open(d+'/prog.s','w').write(t); open(d+'/cmds.txt','w').write('00 0\nc 200\nl %x\nc 1\n'%at)
