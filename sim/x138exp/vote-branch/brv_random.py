# brv_random.py OUTDIR SEED [PAIR] | brv_random.py OUTDIR check : BRV rs, L (to L if bit 15 of rs is set in every lane that runs) in programs made at random; PAIR: the same programs with CMP rs, R31 and BRp instead.
# NL: launches, TH: threads of each, PB: where the first program is (hex words).
# f: forwards over some instructions; c: several in a row, each the next one's target; b: backwards, a loop until a lane's number is not negative; z: between a CMP and the BRp that belongs to it (the flags stay as they are).
# Each with all lanes or only some of them (between BNZ / BZ and JOIN; those that wait have bit 15 set or not), launches of 113 .. 127 threads (the last warp has lanes without a thread), rs from memory, or written 0 .. 3 instructions before
import sys,os,random,json
sys.path.insert(0,os.environ.get('TG_SIM','sim')); import asm
FBB=0x200000; NL=int(os.environ.get('NL','24')); PB=int(os.environ.get('PB','100000'),16); TH=int(os.environ.get('TH','0')); M=0xFFFFFFFF; NR=39; NS=400
d=sys.argv[1]; PAIR=len(sys.argv)>3
def resw(s,t): return (s//2)*512+(s%2)*128+t
def words(src):
    L=[l for l in src.split('\n') if l.strip()]; X=[]
    for l in L: X.append(l.replace('BRV ','BRP ').split('BRP ')[0]+'BRP '+l.split(',')[1] if 'BRV' in l else l)
    I=[l for l in L if not l.strip().endswith(':')]; W=asm.assemble('\n'.join(X)); assert len(I)==len(W); o=[]
    for l,w in zip(I,W):
        if 'BRV' in l: w=w&~(7<<25)|1<<24|int(l.split('BRV R')[1].split(',')[0])<<18
        o+=[w&M,w>>32]
    return o
def gen(r,b1,mem,res0,N):
    p=[' ISHL R5, R29, #4',' IADD R5, R5, R31',' ISHL R0, R5, #1',' ISHL R3, R5, #1',' IADD R3, R3, #0x%x'%(0x08000000|(FBB*2)),' IADD R10, R5, #77']
    acc=[(t+77)&M for t in range(N)]; exp=[]; note=[]; cnt={}; nl=[0]; ns=[0]; G=[range(a,min(a+16,N)) for a in range(0,N,16)]; flip=[False]
    def lab(): nl[0]+=1; return f'L{nl[0]}'
    def slot(v): s=ns[0]; ns[0]+=1; [mem.__setitem__(b1+128*s+t,v[t]&M) for t in range(N)]; return f'[R0, #0x{0x08000000|(b1*2+256*s):x}]'.strip('[]')
    def brv(x,L): return [f' CMP {x}, R31',f' BRP {L}'] if PAIR else [f' BRV {x}, {L}']
    def val(on):        # a number for every thread; the lanes that run: all of them negative, all but one, none, at random
        v=[0]*N
        for g in G:
            k=r.choice('aaaa1110r'); o=[t for t in g if on[t]]; u=r.choice(o) if o else None
            for t in g:
                b=(k=='a' or k=='1' and t!=u or k=='r' and r.random()<.5) if on[t] else r.random()<.5
                v[t]=r.getrandbits(32)&0xFFFF7FFF|b<<15
        return v
    def neg(v,on,g): return all(v[t]>>15&1 for t in g if on[t])
    def make(x,v,pre):  # the last instruction (the one that writes x), what it needs goes before
        k=r.choice('llmxaf'); cnt['by '+k]=cnt.get('by '+k,0)+1
        if k=='l': return f' LD {x}, {slot(v)}'
        y='R20' if x=='R12' else 'R21' if x=='R13' else 'R22'
        if k=='m': pre.append(f' LD {y}, {slot(v)}'); return f' MOV {x}, {y}'
        if k=='x': c=r.getrandbits(32); pre.append(f' LD {y}, {slot([a^c for a in v])}'); return f' IXOR {x}, {y}, #0x{c:x}'
        if k=='a': c=r.getrandbits(32); pre.append(f' LD {y}, {slot([a-c for a in v])}'); return f' IADD {x}, {y}, #0x{c:x}'
        pre.append(f' LD {y.replace("R","F")}, {slot(v)}'); return f' MOV {x}, {y.replace("R","F")}'
    def bump(seq,on,gs):
        c=r.getrandbits(20)
        if r.random()<.3: seq.append(' ISHL R10, R10, #1'); [acc.__setitem__(t,acc[t]*2&M) for g in gs for t in g if on[t]]
        seq.append(f' IADD R10, R10, #{c}'); [acc.__setitem__(t,acc[t]+c&M) for g in gs for t in g if on[t]]
    step=0; since=[]
    while len(exp)<NR-1 and ns[0]<NS-12 and len(p)<880:
        step+=1; k=r.choice('fffccbbz'); on=[True]*N; J=None; pre=[]; seq=[]; head=[]
        if r.random()<.5:
            b=r.randrange(5); inv=r.random()<.5; on=[((t>>b)&1)==(0 if inv else 1) for t in range(N)]; J=lab(); head=[f' ISHR R6, R5, #{b}']
        cnt[k+(' some' if J else ' all')]=cnt.get(k+(' some' if J else ' all'),0)+1
        gs=[g for g in G if any(on[t] for t in g)]
        # what the lanes that wait have in the registers: bit 15 at random, from before
        for x in ('R12','R13','R14'): pre.append(f' LD {x}, {slot([r.getrandbits(32) for _ in range(N)])}')
        fill=lambda n:[r.choice([' IADD R24, R24, #1',' IXOR R25, R24, R5',' MOV R26, R10',' NOP']) for _ in range(n)]
        if k=='f':
            v=val(on); w=make('R12',v,pre); seq+=[w]+fill(r.choice([0,0,0,1,2,3])); L=J if J and r.random()<.3 else lab(); seq+=brv('R12',L)
            bump(seq,on,[g for g in gs if not neg(v,on,g)]); seq+=fill(r.randrange(3))
            if L!=J: seq.append(L+':'); bump(seq,on,gs)
        elif k=='c':
            n=r.choice([2,3]); X=['R12','R13','R14'][:n]; V=[val(on) for _ in X]; seq+=[make(x,v,pre) for x,v in zip(X,V)][::r.choice([1,-1])]; Ls=[lab() for _ in X]; T=gs
            for i,x in enumerate(X):
                seq+=brv(x,Ls[i])
                if r.random()<.6: bump(seq,on,[g for g in T if not neg(V[i],on,g)])
                seq.append(Ls[i]+':')
            bump(seq,on,gs)
        elif k=='b':
            n0=[r.randrange(1,7) for _ in range(N)]; v=[(r.getrandbits(16)<<16|(0x10000-n0[t])) for t in range(N)]; hi=[a>>16 for a in v]; seq.append(make('R12',v,pre)); L=lab(); seq.append(L+':'); c=r.getrandbits(16); one=r.random()<.5
            body=[' IADD R12, R12, #1',f' IADD R10, R10, #{c}']; body=body if one else body[::-1]; seq+=body+brv('R12',L)
            for g in gs:
                m=min(n0[t] for t in g if on[t])
                for t in g:
                    if on[t]: acc[t]=acc[t]+c*m&M
            bump(seq,on,gs)
        else:
            a=val(on); v=val(on); seq+=[make('R13',a,pre),make('R12',v,pre)]; L=lab(); L2=lab(); seq+=[' CMP R13, R31']+brv('R12',L); bump(seq,on,[g for g in gs if not neg(v,on,g)]); seq.append(L+':'); seq+=[' CMP R13, R31'] if PAIR else []; seq.append(f' BRP {L2}')
            bump(seq,on,[g for g in gs if not neg(a,on,g)]); seq.append(L2+':'); bump(seq,on,gs)
        p+=pre+head
        if J: p.append((' BNZ' if inv else ' BZ')+f' R6, {J}, {J}')
        p+=seq
        if J: p+=[J+':',' JOIN']
        since.append(k+('/some' if J else ''))
        if r.random()<.7: q=res0+len(exp); p.append(f' ST R3, R10, #{2*resw(q,0)}'); exp.append(acc[:]); note.append(f'step {step} {" ".join(since)}'); since=[]
    q=res0+len(exp); p.append(f' ST R3, R10, #{2*resw(q,0)}'); exp.append(acc[:]); note.append('end'); return '\n'.join(p+[' RET','']),exp,note,cnt
if sys.argv[2]!='check':
    os.makedirs(d,exist_ok=True); r=random.Random(int(sys.argv[2])); mem={FBB+i:0xEEEEEEEE for i in range(480*512)}; E=[]; at=0x140000; P0=None; tot={}; big=0
    for n in range(NL):
        N=TH or r.randrange(113,128); src,exp,note,cnt=gen(r,0x600000+n*0x10000,mem,len(E),N); W=words(src); assert len(W)<=2000,len(W); big=max(big,len(W)//2); E+=list(zip(exp,note))
        for i,w in enumerate(W): mem[PB+n*0x1000+i]=w
        for i,w in enumerate([int(n==NL-1),N,0x5F0000,0x600000+n*0x10000,0,0,PB+n*0x1000,0]): mem[at+8*n+i]=w
        P0=P0 or W; open(d+f'/p{n}.s','w').write(src)
        for x in cnt: tot[x]=tot.get(x,0)+cnt[x]
    f=open(d+'/frame.hex','w'); q=None
    for a in sorted(mem):
        if q is None or a!=q+1: f.write('@%x\n'%a)
        f.write('%08x\n'%mem[a]); q=a
    f.close(); open(d+'/prog.hex','w').write('\n'.join('%08x'%w for w in P0)+'\n'); open(d+'/cmds.txt','w').write('00 0\nc 200\nl %x\nc 1\n'%at); json.dump(E,open(d+'/exp.json','w')); print('made',len(E),'results, longest program',big,sorted(tot.items()))
else:
    E=json.load(open(d+'/exp.json')); h=open('fb.hex').read().split(); bad=n=0; L=[]
    for s,(e,what) in enumerate(E):
        for t in range(len(e)):
            a=resw(s,t); i=(a//512)*640+2*(a%512); w=int(h[i+1]+h[i],16); n+=1
            if w!=e[t]:
                bad+=1
                if len(L)<4 and (not L or what not in L[-1]): L.append(f'[{s} {what}] thread {t}: {w:08x}, should be {e[t]:08x}')
    print('results',n,'wrong',bad,' '.join(L))
