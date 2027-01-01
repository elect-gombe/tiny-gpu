# pair_random.py OUTDIR SEED | pair_random.py OUTDIR check [FALL] : LD2 and ST2 among the other memory instructions: several accesses of one warp to the same 8 bytes close together, while their line misses; 24 launches of 120
# threads (the last warp has 8), a random program each. Two words a thread in every slot. w, v: LD / ST of word 0, 1; p: LD2 / ST2; f, g, q: the same with F registers; h, k: LDR / STR of 16 bits; r: LD2 / ST2 from the
# second word's address (the first register gets word 1, the second word 0). Some accesses stand in a branch that only some lanes take. What each load must give is worked out here, in program order
import sys,os,random,json
sys.path.insert(0,os.environ.get('TG_SIM','sim')); import asm
FBB=0x200000; NL=24; N=120; M=0xFFFFFFFF; WAY=0x4000
d=sys.argv[1]
def words(src):
    L=src.split('\n'); W=asm.assemble(src.replace('LD2','LD').replace('ST2','ST')); I=[l for l in L if l.strip() and not l.strip().endswith(':')]; assert len(I)==len(W),(len(I),len(W)); o=[]
    for l,w in zip(I,W): w|=(1<<17 if 'LD2' in l else 0)|(1<<27 if 'ST2' in l else 0); o+=[w&M,w>>32]
    return o
off={'dense':lambda t:4*t,'line':lambda t:64*t,'mix':lambda t:64*t+4*(t&15)}; BR={'dense':'R0','line':'R1','mix':'R2'}; P2=os.environ.get('ONLY','')!='S'
ONLY=os.environ.get('ONLY','')
def resw(s,t): return (s//2)*512+(s%2)*128+t
def gen(r,b1,mem,res0,nres):
    S=[('dense',j*WAY+0x2000+512*i) for j in range(8) for i in (0,1,5,11)]+[('line',j*WAY+4*w) for j in range(4) for w in (0,1,5,6)]+[('mix',j*WAY) for j in range(4,8)]
    S=r.sample(S[:32],5)+r.sample(S[32:48],4)+r.sample(S[48:],2); val={}
    for s in range(len(S)):
        for t in range(N):
            for h in (0,1): v=r.getrandbits(32); val[s,t,h]=v; mem[b1+(S[s][1]+off[S[s][0]](t))//2+h]=v
    p=[' ISHL R5, R29, #4',' IADD R5, R5, R31',' ISHL R0, R5, #2',' ISHL R1, R5, #6',' IAND R2, R5, #15',' ISHL R2, R2, #2',' IADD R2, R2, R1',' ISHL R3, R5, #1',' IADD R3, R3, #0x%x'%(0x08000000|(FBB*2))]
    exp=[]; note=[]; nb=0; cnt={}
    def out(reg,vals,what): k=res0+len(exp); p.append(f' ST R3, {reg}, #{2*(resw(k,0))}'); exp.append(vals); note.append(what)
    def adr(o): return 0x08000000|(b1*2+o) if o>=0x10000 or r.random()<.4 else 0x10000+o
    step=0
    while len(exp)<nres-2*len(S)-8 and len(p)<175:
        step+=1; s=r.randrange(len(S)); k,o=S[s]; n=r.choice([2,2,3,3,4]); ops=[(r.choice('LS'),r.choice('wvfghkpppqqr')) for _ in range(n)]
        ops=[(a,{'p':'w','q':'f','r':'v'}.get(z,z) if ONLY and a!=ONLY else z) for a,z in ops]
        if all(x[0]=='L' for x in ops): ops[r.randrange(n)]=('S','w') if ONLY=='L' else ('S',)+ops[0][1:]
        pre=[]; seq=[]; tail=[]; on=[True]*N
        if r.random()<.3:                                   # only some lanes: the bit of the thread's number
            b=r.randrange(4); inv=r.random()<.5; on=[((t>>b)&1)==(0 if inv else 1) for t in range(N)]; pre.append(f' ISHR R22, R5, #{b}'); nb+=1; seq.append((' BNZ' if inv else ' BZ')+f' R22, J{nb}, J{nb}')
        for i,(a,z) in enumerate(ops):
            if z in 'hk' and o>=0x10000: z='w' if z=='h' else 'v'
            if r.random()<.15: q=r.choice([x for x in range(len(S)) if x!=s and (S[x][1]%WAY==o%WAY or r.random()<.2)] or [s]); seq.append(f' LD R28, {BR[S[q][0]]}, #0x{adr(S[q][1]):x}')
            h=1 if z in 'vgkr' else 0; two=z in 'pqr'; F=z in 'fgq'; A=f'{BR[k]}, #0x{adr(o+2*h):x}'; X='2' if two else ''; cnt[a+z]=cnt.get(a+z,0)+1
            if z in 'hk': pre.append(f' IADD R{24+i}, {BR[k]}, #{o+2*h}'); A=f'R{24+i}, #0, @1'
            if a=='S':
                R=f'{"F" if F else "R"}{6+2*i}'; V=[]
                for e in range(2 if two else 1):
                    c=r.getrandbits(32); V.append([((t<<8)+c)&M for t in range(N)]); pre+=[f' ISHL R4, R5, #8',f' IADD R{6+2*i+e}, R4, #0x{c:x}'] if not F else [f' ISHL R4, R5, #8',f' IADD R4, R4, #0x{c:x}',f' MOV F{6+2*i+e}, R4']
                if r.random()<.3 and not F:                 # the second register comes from the instruction just before
                    x=pre.pop(); seq.append(x) if x.startswith(f' IADD R{6+2*i+(1 if two else 0)},') else pre.append(x)
                    if seq and seq[-1] is x: y=pre.pop(); seq.insert(len(seq)-1,y)
                seq.append(f' ST{X} {BR[k]}, {R}, #0x{adr(o+2*h):x}' if z not in 'hk' else f' STR R{24+i}, {R}, #0, @1')
                for t in range(N):
                    if not on[t]: continue
                    if z in 'hk': val[s,t,h]=(val[s,t,h]&0xFFFF0000)|V[0][t]&0xFFFF
                    else:
                        val[s,t,h]=V[0][t]
                        if two: val[s,t,h^1]=V[1][t]
            else:
                R=f'{"F" if F else "R"}{14+2*i}'; old=[]
                for e in range(2 if two else 1):
                    c=r.getrandbits(16); old.append(c); pre.append(f' MOV {"F" if F else "R"}{14+2*i+e}, #{c}' if not F else f' MOV F{14+2*i+e}, R5')
                seq.append(f' LD{X} {R}, {A}' if z not in 'hk' else f' LDR {R}, {A}')
                for e in range(2 if two else 1):
                    E=[((val[s,t,h^e]&0xFFFF if z in 'hk' else val[s,t,h^e]) if on[t] else (t if F else old[e])) for t in range(N)]
                    tail.append((f'{R[0]}{14+2*i+e}',E,f'step {step} {k} {" ".join(x[0]+x[1] for x in ops)} op {i} word {e}{"" if all(on) else " some lanes"}'))
        p+=pre+seq
        if not all(on): p+=[f'J{nb}:',' JOIN']
        for x in tail: out(*x)
    for s,(k,o) in enumerate(S):
        if len(exp)+2>nres: break
        p.append(f' LD2 R12, {BR[k]}, #0x{adr(o):x}' if P2 else f' LD R12, {BR[k]}, #0x{adr(o):x}')
        if not P2: p.append(f' LD R13, {BR[k]}, #0x{adr(o+2):x}')
        for h in (0,1): out(f'R{12+h}',[val[s,t,h] for t in range(N)],f'at the end, slot {s} {k} word {h}')
    return '\n'.join(p+[' RET','']),exp,note,cnt
if sys.argv[2]!='check':
    os.makedirs(d,exist_ok=True); r=random.Random(int(sys.argv[2])); mem={FBB+i:0xEEEEEEEE for i in range(480*512)}; E=[]; at=0x140000; P0=None; tot={}; kk=0
    for n in range(NL):
        src,exp,note,cnt=gen(r,0x600000+n*0x10000,mem,kk,39); W=words(src); assert len(W)<=1000,len(W); E+=list(zip(exp,note)); kk+=len(exp)
        for i,w in enumerate(W): mem[0x100000+n*0x1000+i]=w
        for i,w in enumerate([int(n==NL-1),N,0x5F0000,0x600000+n*0x10000,0,0,0x100000+n*0x1000,0]): mem[at+8*n+i]=w
        P0=P0 or W; open(d+f'/p{n}.s','w').write(src)
        for x in cnt: tot[x]=tot.get(x,0)+cnt[x]
    f=open(d+'/frame.hex','w'); q=None
    for a in sorted(mem):
        if q is None or a!=q+1: f.write('@%x\n'%a)
        f.write('%08x\n'%mem[a]); q=a
    f.close(); open(d+'/prog.hex','w').write('\n'.join('%08x'%w for w in P0)+'\n'); open(d+'/cmds.txt','w').write('00 0\nc 200\nl %x\nc 1\n'%at); json.dump(E,open(d+'/exp.json','w')); print('made',len(E),'results',sorted(tot.items()))
else:
    E=json.load(open(d+'/exp.json')); h=open('fb.hex').read().split(); bad=0; L=[]
    for s,(e,what) in enumerate(E):
        for t in range(N):
            a=resw(s,t); i=(a//512)*640+2*(a%512); w=int(h[i+1]+h[i],16)
            if w!=e[t]:
                bad+=1
                if len(L)<4 and (not L or what not in L[-1]): L.append(f'[{what}] thread {t}: {w:08x}, should be {e[t]:08x}')
    print('results',len(E)*N,'wrong',bad,' '.join(L))
