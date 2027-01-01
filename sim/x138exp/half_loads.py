# halfpk.py OUTDIR : how much time fewer memory instructions would save. Timing only: the values that are not loaded are 0, what is not stored is missing, so the picture is wrong.
# p: 16-bit pairs where the precision allows it (the bones' turns, the place's x and y, the texture's slopes): a pair is one load or store and one more ALU instruction
# h: two whole words an instruction wherever two stand side by side (no more ALU instructions): upper bound, the second word costs nothing
import os,sys,re
E=os.path.expanduser; out=E(sys.argv[1]); os.makedirs(out,exist_ok=True)
M=6785024; V=6373376; R=6840320
def go(n,k,drop,op):
    L=open(E('~/tgmmd2/s/%s.s'%n)).read().replace('\r','').split('\n'); o=[]; c=0
    for l in L:
        m=re.match(r'\s*(LD|ST)(\.F)? (.*)@g',l); a=re.search(r'\+ #(\d+)\]',l)
        if m and a and int(a.group(1)) in drop:
            c+=1
            if op: o.append('    FMUL F%s, F16, F16'%re.match(r'[RF](\d+)',m.group(3)).group(1) if m.group(1)=='LD' else '    OR R0, R0, R0')
            continue
        o.append(l)
    open('%s/%s_%s.s'%(out,n,k),'w').write('\n'.join(o)); print(n,k,'left out',c)
go('mmd_vs','p',{M+2*i for i in(1,4,6,9)}|{V+2},True)
go('mmd_vs','h',{M+2*i for i in(1,3,5,7,9,11)}|{V+2,V+6},False)
go('mmd_setup','p',{R+2*i for i in(5,8,22,25)},True)
go('mmd_setup','h',{R+2*i for i in(1,5,8,11,14,16,18,22,25,27)}|{6479874},False)
