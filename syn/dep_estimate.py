import sys, re, collections
sys.path.insert(0,'/root/lr/sim'); sys.path.insert(0,'/root/lr/sim/raster'); sys.path.insert(0,'/root/lr/syn/host')
import run_raster as RR, run_setup as S, run_vtx as V
RR.gen_shaders()
def parse(src):
    out=[]
    for raw in src.splitlines():
        l=raw.split(';')[0].strip()
        if not l or l.endswith(':'): 
            if l.endswith(':'): out.append(('LABEL',l[:-1],[],[]))
            continue
        m,_,rest=l.partition(' ')
        a=[x.strip() for x in rest.split(',')] if rest.strip() else []
        M=m.upper(); f32=M.endswith('.32'); base=M[:-3] if f32 else M
        regs=lambda xs:[x for x in xs if re.fullmatch(r'[rR]\d+|%\w+',x)]
        def R(x,pair=False):
            if x.startswith('%'): return []
            n=int(x[1:]); return [n,n+1] if pair else [n]
        dst=[];src=[]
        if base in ('FADD','FSUB','FMUL','FMA'):
            dst=R(a[0],f32); src=R(a[1],f32)+R(a[2],f32); kind='fp'
        elif base=='FCVT':
            k=int(a[2],0); dst=R(a[0], f32 and k==0); src=R(a[1], f32 and k!=0); kind='fp'
        elif base=='FRCP': dst=R(a[0],f32); src=R(a[1],f32); kind='fp'
        elif base=='FCMP': src=R(a[0],f32)+R(a[1],f32); kind='fp'; dst=['nzp']
        elif base=='LDR': dst=R(a[0]); src=R(a[1]); kind='ld'
        elif base=='STR': src=R(a[0])+R(a[1]); kind='st'
        elif base=='LDC': dst=R(a[0]); src=R(a[1]); kind='int'
        elif base=='TEX': dst=R(a[0]); src=R(a[1])+R(a[2]); kind='tex'
        elif base in ('EMIT','EMITR'): src=R(a[0])+R(a[1]); kind='int'
        elif base=='CONST': dst=R(a[0]); kind='int'
        elif base=='CMP': src=R(a[0])+R(a[1]); dst=['nzp']; kind='int'
        elif base.startswith('BR'): src=['nzp']; kind='br'
        elif base in ('RET','NOP'): kind='int'
        else: dst=R(a[0]); src=sum((R(x) for x in a[1:3] if not x.startswith('#')),[]); kind='int'
        out.append((kind,M,dst,src))
    return out
def body(prog, start_label, end_label=None):
    # straight-line body from label to the loop branch
    ins=[]; on=False
    for it in prog:
        if it[0]=='LABEL':
            if it[1]==start_label: on=True
            continue
        if on: ins.append(it)
    return ins
def sim(ins, lat, sb, ii_fp=2):
    """single warp, in order. sb=False: next issue after previous completes. sb=True: next issue
    when its sources are ready (scoreboard), 1 per cycle, FP unit initiation interval ii_fp"""
    ready=collections.defaultdict(int); t=0; fp_free=0; last_done=0
    for kind,m,dst,src in ins:
        if kind=='br': lt=lat['int']
        else: lt=lat[kind]
        if not sb:
            t=max(t,last_done)
        else:
            t=max([t]+[ready[s] for s in src]+[ready[d] for d in dst])
        if kind=='fp': t=max(t,fp_free); fp_free=t+ii_fp
        done=t+lt
        for d in dst: ready[d]=done
        last_done=done; t+=1
    return max(last_done,t)
def sched(ins, lat):
    # list scheduling within the body (keep order of branch/stores at end), greedy by earliest ready
    deps=[]; n=len(ins)
    lastw={}; reads=collections.defaultdict(list)
    for i,(k,m,d,s) in enumerate(ins):
        dep=set()
        for r in s:
            if r in lastw: dep.add(lastw[r])
        for r in d:
            if r in lastw: dep.add(lastw[r])
            for j in reads[r]: dep.add(j)
        if k in ('st','ld','br') or m in ('EMIT','EMITR','TEX'):
            for j in range(i):
                if ins[j][0] in ('st','ld','br') or ins[j][1] in ('EMIT','EMITR','TEX'): dep.add(j)
        if k=='br': dep|=set(range(i))
        deps.append(dep)
        for r in d: lastw[r]=i; reads[r]=[]
        for r in s: reads[r].append(i)
    # critical path priority
    L=[lat[ins[i][0] if ins[i][0]!='br' else 'int'] for i in range(n)]
    succ=collections.defaultdict(list)
    for i,dp in enumerate(deps):
        for j in dp: succ[j].append(i)
    prio=[0]*n
    for i in reversed(range(n)):
        prio[i]=L[i]+max([prio[j] for j in succ[i]]+[0])
    done=set(); order=[]
    while len(order)<n:
        cand=[i for i in range(n) if i not in done and deps[i]<=done]
        i=max(cand,key=lambda x:prio[x]); order.append(i); done.add(i)
    return [ins[i] for i in order], prio[0] if n else 0
def report(name, ins, units):
    nfp=sum(1 for x in ins if x[0]=='fp'); n=len(ins); nmem=sum(1 for x in ins if x[0] in('ld','st'))
    res={}
    for tag,lat in (('now',dict(int=4,fp=8,ld=14,st=10,tex=10)),('fast',dict(int=3,fp=6,ld=13,st=9,tex=9))):
        a=sim(ins,lat,False); b=sim(ins,lat,True); so,_=sched(ins,lat); c=sim(so,lat,True)
        # 3 warps: limits = per-warp latency / 3, issue n, FP unit 2*nfp
        for k,v in (('inorder',a),('scoreboard',b),('sb+sched',c)):
            per=max(v/3, n, 2*nfp)
            res[(tag,k)]=(v,per)
    print(f"{name}: {n} instr, FP {nfp}, mem {nmem}  (per {units})")
    for (tag,k),(v,per) in res.items():
        print(f"  {tag:4} {k:10}: one warp {v:4} cyc, 3 warps {per:6.1f} cyc/{units}")
    return res
gt=parse(RR.SHADERS['gtex'])
report('gtex shader (per 2x2)', body(gt,'main'), '2x2')
import copy
RR.FMA=1; RR.gen_shaders(); gf=parse(RR.SHADERS['gtex']); RR.FMA=0
report('gtex + FMA (per 2x2)', body(gf,'main'), '2x2')
vk=parse(V.kernel()); report('vertex kernel (per 4 vertices / warp iter)', body(vk,'LOOP'), 'warp-iter')
sk=parse(S.kernel()); report('setup kernel (per 4 tris / warp iter)', body(sk,'LOOP'), 'warp-iter')

def sim_one_long(ins, lat, ii_fp=2):
    """variant: one int-pipe instruction at a time (wait for it), plus at most one FP / memory /
    TEX op outstanding; issue only if sources are ready"""
    ready=collections.defaultdict(int); t=0; int_done=0; long_done=0; fp_free=0; last=0
    for kind,m,dst,src in ins:
        k='int' if kind=='br' else kind
        t=max([t,int_done]+[ready[s] for s in src]+[ready[d] for d in dst])
        if k!='int': t=max(t,long_done)
        if k=='fp': t=max(t,fp_free); fp_free=t+ii_fp
        done=t+lat[k]
        if k=='int': int_done=done
        else: long_done=done
        if kind=='br': t=max(t,done)
        for d in dst: ready[d]=done
        last=max(last,done); t+=1
    return max(last,t)
print("variant: one int + one long op in flight")
for name,ins in (('gtex',body(gt,'main')),('gtex FMA',body(gf,'main')),('vtx',body(vk,'LOOP')),('setup',body(sk,'LOOP'))):
    for tag,lat in (('now',dict(int=4,fp=8,ld=14,st=10,tex=10)),('fast',dict(int=3,fp=6,ld=13,st=9,tex=9))):
        v=sim_one_long(ins,lat); so,_=sched(ins,lat); v2=sim_one_long(so,lat)
        n=len(ins); nfp=sum(1 for x in ins if x[0]=='fp')
        print(f"  {name:8} {tag}: one warp {v} -> 3 warps {max(v/3,n,2*nfp):.1f}; scheduled {v2} -> {max(v2/3,n,2*nfp):.1f}")

print("FP/INT register file split: cross-file uses (FCVT does the conversion transfers)")
def split_count(ins):
    # side of each instruction's destination and sources
    def sides(k,m,d,s):
        if k=='fp':
            if m.startswith('FCVT'):
                return None
            return ('f','f')
        if k in ('ld',): return ('i','i')   # LDR writes int file (data memory port)
        if k=='st': return (None,'i')
        return ('i','i')
    writer={}; cross=collections.Counter(); ex=[]
    for (k,m,d,s) in ins:
        if m.startswith('FCVT'):
            kind=None
        sd=None
        if m.startswith('FCVT'):
            # parse kind from source text unavailable; guess: dst pair -> int->float
            src_side,dst_side=('i','f') if len(d)==2 else ('f','i')
        elif k=='fp': src_side,dst_side=('f','f')
        elif k=='st': src_side,dst_side=('i',None)
        else: src_side,dst_side=('i','i')
        for r in s:
            if r in writer and writer[r]!=src_side and isinstance(r,int):
                cross[m.split('.')[0]+' reads '+('int' if writer[r]=='i' else 'fp')+'-written']+=1
        for r in d:
            if isinstance(r,int): writer[r]=dst_side
    return cross
for name,ins in (('gtex',body(gt,'main')),('vtx',body(vk,'LOOP')),('setup',body(sk,'LOOP'))):
    c=split_count(ins); print(f"  {name}: {sum(c.values())} cross-file operand reads", dict(c))
