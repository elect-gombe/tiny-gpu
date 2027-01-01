# quad_random.py OUTDIR SEED | quad_random.py OUTDIR check : LD4 and ST4 among the other memory instructions (pair_random.py with four words a thread in every slot). w: LD / ST; p: LD2 / ST2; f, q: the same with F registers;
# h: LDR / STR of 16 bits; r: LD2 / ST2 from the second word's address; x, y: LD4 / ST4 with R / F registers, an ST4 with any of its four kinds (all words, not word 3, not word 2, not words 0 and 3). ONLY=L / S: LD4 / ST4 alone.
# At the end every slot is read by LD4 and its words are put together into one result
import sys,os,random,json,re
sys.path.insert(0,os.environ.get('TG_SIM','sim')); import asm
FBB=0x200000; NL=24; N=120; M=0xFFFFFFFF; WAY=0x4000
d=sys.argv[1]
def words(src):
    L=src.split('\n'); W=asm.assemble(re.sub(r'ST4\.\d','ST',src.replace('LD2','LD').replace('ST2','ST').replace('LD4','LD'))); I=[l for l in L if l.strip() and not l.strip().endswith(':')]; assert len(I)==len(W),(len(I),len(W)); o=[]
    for l,w in zip(I,W):
        w|=(1<<17 if 'LD2' in l else 0)|(1<<27 if 'ST2' in l else 0)|(3<<16 if 'LD4' in l else 0)
        if 'ST4' in l: c=int(l.split('ST4.')[1][0]); w|=3<<26|(c>>1)<<25|(c&1)<<4
        o+=[w&M,w>>32]
    return o
off={'dense':lambda t:8*t,'line':lambda t:64*t,'mix':lambda t:64*t+8*(t&7)}; BR={'dense':'R0','line':'R1','mix':'R2'}; P2=os.environ.get('ONLY','')!='S'
ONLY=os.environ.get('ONLY','')
def resw(s,t): return (s//2)*512+(s%2)*128+t
def gen(r,b1,mem,res0,nres):
    S=[('dense',j*WAY+0x2000+1024*i) for j in range(8) for i in (0,1,3,6)]+[('line',j*WAY+8*w) for j in range(4) for w in (0,1,3,6)]+[('mix',j*WAY) for j in range(4,8)]
    S=r.sample(S[:32],5)+r.sample(S[32:48],4)+r.sample(S[48:],2); val={}
    for s in range(len(S)):
        for t in range(N):
            for h in range(4): v=r.getrandbits(32); val[s,t,h]=v; mem[b1+(S[s][1]+off[S[s][0]](t))//2+h]=v
    p=[' ISHL R5, R29, #4',' IADD R5, R5, R31',' ISHL R0, R5, #3',' ISHL R1, R5, #6',' IAND R2, R5, #7',' ISHL R2, R2, #3',' IADD R2, R2, R1',' ISHL R3, R5, #1',' IADD R3, R3, #0x%x'%(0x08000000|(FBB*2))]
    exp=[]; note=[]; nb=0; cnt={}
    def out(reg,vals,what): k=res0+len(exp); p.append(f' ST R3, {reg}, #{2*(resw(k,0))}'); exp.append(vals); note.append(what)
    def adr(o): return 0x08000000|(b1*2+o) if o>=0x10000 or r.random()<.4 else 0x10000+o
    step=0
    while len(exp)<nres-len(S)-16 and len(p)<175:
        step+=1; s=r.randrange(len(S)); k,o=S[s]; n=r.choice([2,2,3,3,4]); ops=[(r.choice('LS'),r.choice('wwfhhppqrxxxxyyy')) for _ in range(n)]
        ops=[(a,{'x':'p','y':'q'}.get(z,z) if ONLY and a!=ONLY else z) for a,z in ops]
        if all(x[0]=='L' for x in ops): ops[r.randrange(n)]=('S','w') if ONLY=='L' else ('S',)+ops[0][1:]
        pre=[]; seq=[]; tail=[]; on=[True]*N
        if r.random()<.3:                                   # only some lanes: the bit of the thread's number
            b=r.randrange(4); inv=r.random()<.5; on=[((t>>b)&1)==(0 if inv else 1) for t in range(N)]; pre.append(f' ISHR R6, R5, #{b}'); nb+=1; seq.append((' BNZ' if inv else ' BZ')+f' R6, J{nb}, J{nb}')
        for i,(a,z) in enumerate(ops):
            if z=='h' and o>=0x10000: z='w'
            if r.random()<.15: q=r.choice([x for x in range(len(S)) if x!=s and (S[x][1]%WAY==o%WAY or r.random()<.2)] or [s]); seq.append(f' LD R28, {BR[S[q][0]]}, #0x{adr(S[q][1]):x}')
            k4=z in 'xy'; h=0 if k4 else r.randrange(4) if z in 'wfh' else 2*r.randrange(2)+(z=='r'); two=z in 'pqr'; nw=4 if k4 else 2 if two else 1; F=z in 'fqy'; at=[h^e for e in range(nw)]; sk=r.randrange(4) if k4 and a=='S' else 0; keep=[e for e in range(nw) if e not in ((),(3,),(2,),(0,3))[sk]]; A=f'{BR[k]}, #0x{adr(o+2*h):x}'; X=(f'4.{sk}' if a=='S' else '4') if k4 else '2' if two else ''; cnt[a+z]=cnt.get(a+z,0)+1
            if z=='h': pre.append(f' IADD R{24+i}, {BR[k]}, #{o+2*h}'); A=f'R{24+i}, #0, @1'
            if a=='S':
                R=f'{"F" if F else "R"}{8+4*i}'; V=[]
                for e in range(nw):
                    c=r.getrandbits(32); V.append([((t<<8)+c)&M for t in range(N)]); pre+=[f' ISHL R4, R5, #8',f' IADD R{8+4*i+e}, R4, #0x{c:x}'] if not F else [f' ISHL R4, R5, #8',f' IADD R4, R4, #0x{c:x}',f' MOV F{8+4*i+e}, R4']
                if r.random()<.3 and not F:                 # the second register comes from the instruction just before
                    x=pre.pop(); seq.append(x) if x.startswith(f' IADD R{8+4*i+nw-1},') else pre.append(x)
                    if seq and seq[-1] is x: y=pre.pop(); seq.insert(len(seq)-1,y)
                seq.append(f' ST{X} {BR[k]}, {R}, #0x{adr(o+2*h):x}' if z!='h' else f' STR R{24+i}, {R}, #0, @1')
                for t in range(N):
                    if not on[t]: continue
                    if z=='h': val[s,t,h]=(val[s,t,h]&0xFFFF0000)|V[0][t]&0xFFFF
                    else:
                        for e in keep: val[s,t,at[e]]=V[e][t]
            else:
                R=f'{"F" if F else "R"}{8+4*i}'; old=[]
                for e in range(nw):
                    c=r.getrandbits(16); old.append(c); pre.append(f' MOV {"F" if F else "R"}{8+4*i+e}, #{c}' if not F else f' MOV F{8+4*i+e}, R5')
                seq.append(f' LD{X} {R}, {A}' if z!='h' else f' LDR {R}, {A}')
                for e in range(nw):
                    E=[((val[s,t,at[e]]&0xFFFF if z=='h' else val[s,t,at[e]]) if on[t] else (t if F else old[e])) for t in range(N)]
                    tail.append((f'{R[0]}{8+4*i+e}',E,f'step {step} {k} {" ".join(x[0]+x[1] for x in ops)} op {i} word {e}{"" if all(on) else " some lanes"}'))
        p+=pre+seq
        if not all(on): p+=[f'J{nb}:',' JOIN']
        for x in tail: out(*x)
    for s,(k,o) in enumerate(S):
        assert len(exp)<nres
        if ONLY=='S': p+=[f' LD2 R12, {BR[k]}, #0x{adr(o):x}',f' LD2 R14, {BR[k]}, #0x{adr(o+4):x}']
        else: p.append(f' LD4 R12, {BR[k]}, #0x{adr(o):x}')
        for e in (1,2,3): p+=[' ISHL R12, R12, #1',f' IADD R12, R12, R{12+e}']
        out('R12',[(val[s,t,0]*8+val[s,t,1]*4+val[s,t,2]*2+val[s,t,3])&M for t in range(N)],f'at the end, slot {s} {k}')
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
