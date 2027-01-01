# pair_scene.py SRC_PREFIX DST_PREFIX "FRAMES" LAYOUT NAME=NEW.s .. : programs put into a recorded frame, with LD2 / ST2; LAYOUT: letters, m: the mesh as x y n kind (4 words each) and z by itself; s: the steps 4 words apart
import os,sys
O=os.environ['SHC']; sys.dont_write_bytecode=True; sys.path[:0]=[O,os.environ['SBANN']]      # the folders of k138.py (shc) and of sbann.py
import k138,sbann
NO={'mmd_ps':0,'mmd_vs':1,'mmd_setup':2,'light_vs':3,'light_ps':4,'light_setup':5}; E=os.path.expanduser
old=sbann._info
def info(w,fr=False):
    k,r,x=old(w if not w>>40&7 else w&~(7<<32)|(w>>40&7)<<32,fr)
    if w>>28&15==0 and w>>9&7==5 and w>>5&1: r={('i',w>>18&31|(w>>41&1)<<5),('f',w>>13&31|(w>>42&1)<<5)}      # MIN16, MAX16 with an F register
    if w>>28&15==6:
        n=w>>7&31; im=w>>12&1; st=n==18; b=lambda i:w>>i&1; d=s_=t_=0; X=lambda at,h,f:('f' if b(f) else 'i',(w>>at&31)|h<<5); r=set(); x=set()
        if n not in(13,19,22): r.add(X(18,s_,6))
        if not im: r.add(X(13,t_,5))
        if n<18 or n==19 or n==23: x.add(X(23,d,4))
        if n==17 and b(17): x|={(a,m+j) for a,m in x for j in((1,2,3) if b(16) else (1,))}
        if st and b(27): a,m=X(13,t_,5); r|={(a,m+j) for j in((1,2,3) if b(26) else (1,))}
        ok=lambda q:q[0]=='f' or not 29<=q[1]<=31; r={q for q in r if ok(q)}; x={q for q in x if ok(q)}
    return k,r,x
def hi6(y):
    """registers 32 .. 63 of a line: the line with their low five bits, and the bits that say so"""
    import re
    q=y.split()[0]; R=[(m.group(1),int(m.group(2))) for m in re.finditer(r'\b([RF])(\d+)\b',y[y.index(q)+len(q):])]; base=q.replace('.F','').replace('LD2','LD').replace('ST2','ST')
    if not any(n>31 for _,n in R): return y,0
    role={'LD':'ds','ST':'st','VOTE':'s','BNZ':'s','BZ':'s','MOV':'dt','BITS':'dt','LDK':'d','EMITR':'st','EMITRZ':'st','CMOV':'dst'}.get(base,'dst')[:len(R)]
    i32=base in('LD','ST','MOV','BITS','LDK','CMOV','BNZ','BZ','ADD','SUB','AND','OR','XOR','SHL','SHR','MUL','MULHU') or base.startswith('CMP'); im=i32 and base!='ST' and (base in('LD','LDK','BNZ','BZ') or y.split()[-1][0]=='#')
    at={'d':15,'s':16} if im else {'s':26,'t':25} if i32 and base=='ST' else {'d':40,'s':41,'t':42}
    if base=='VOTE': at={'s':41}
    b=0
    for (f,n),c in zip(R,role): b|=(n>>5)<<at[c]
    return y[:y.index(q)+len(q)]+re.sub(r'\b([RF])(\d+)\b',lambda m:m.group(1)+str(int(m.group(2))&31),y[y.index(q)+len(q):]),b
sbann._info=info
def words(f):
    o=[]; pr=[]
    for y in open(f).read().replace('\r','').split('\n'):
        y=y.split(';')[0].rstrip()
        if not y.strip(): continue
        y,hb=(y,0) if y.endswith(':') else hi6(y); p=y.split()[0]; mm=p in('MIN16','MAX16') and y.split()[-1][0]=='F'; assert not(p in('MIN16','MAX16') and '#' in y),y; two=p[:3] in('LD2','ST2','LD4','ST4'); o.append(y.replace(p,p[:2]+p[3:],1) if two else y)
        if not y.endswith(':'): pr.append(hb|({'LD2':1<<17,'ST2':1<<27,'LD4':3<<16,'ST4':3<<26}[p[:3]] if two else 32 if mm else 0))
    w=[w for s,w in k138.words('\n'.join(o)) if not s.endswith(':')]; assert len(w)==len(pr) and None not in w
    def st4(x):      # (an ST4 in the text says in its address' two low bits which words stay; the instruction has them in bits 25 and 4)
        return x&~(3<<32)|(x>>33&1)<<25|(x>>32&1)<<4 if x>>28&15==6 and x>>7&31==k138.OP['ST'] and x>>26&3==3 else x
    return [x>>k&0xFFFFFFFF for x in map(st4,sbann.annotate([a|b for a,b in zip(w,pr)],True)) for k in(0,32)]
if __name__=='__main__':
    a,b,fr,lay=sys.argv[1:5]; N=10464; NQ=14336
    for f in fr.split():
        s,d=E(a+f),E(b+f); os.makedirs(d,exist_ok=True); F=open(s+'/frame.hex').read().split(); B=F.index('@100000')+1-0x100000
        for q in sys.argv[5:]:
            n,p=q.split('='); at=B+0x140C00+1024*NO[n]; o=words(E('mmd/%s.s'%n)); w=words(E(p)); assert len(w)<=1024
            assert [int(x,16) for x in F[at:at+len(o)]]==o,(n,'not the same program'); F[at:at+max(len(o),len(w))]=['%08x'%x for x in w+[0]*(len(o)-len(w))]
            if f==fr.split()[0]: print(n,len(o)//2,'->',len(w)//2)
        if 'm' in lay:
            M=B+0x10A000; m=F[M:M+5*N]; F[M:M+5*N]=[x for i in range(N) for x in(m[5*i],m[5*i+1],m[5*i+3],m[5*i+4])]+m[2::5]
        if 's' in lay:
            M=B+0x11E000; m=F[M:M+3*NQ]; rest=F[M+3*NQ:M+4*NQ]; assert not any(int(x,16) for x in rest),'the room behind the steps is used'; F[M:M+4*NQ]=[x for i in range(NQ) for x in m[3*i:3*i+3]+['00000000']]
        open(d+'/frame.hex','w').write('\n'.join(F)+'\n')
        for g in('cmds.txt','prog.hex','prog2.hex','dmix.hex','tri.hex'):
            if os.path.exists(s+'/'+g): os.system('ln -sf $(readlink -f %s/%s) %s/'%(s,g,d))
