# the setup by hand: su1: the steps 4 words apart; su2: also x, y and depth, light of a vertex side by side (a pair a corner instead of two loads). vs2v: the vertices' program that stores them so
import os
E=os.path.expanduser; V=8249344; N=10464
def edit(src,dst,l):
    t=open(E(src)).read().replace('\r','')
    for a,b in l: assert t.count(a)==1,(t.count(a),a); t=t.replace(a,b)
    open(E(dst),'w').write(t)
s1=[('    MUL R0, R8, #6\n','    SHL R0, R8, #3\n')]
edit('mmd/mmd_setup.s','work/su1_in.s',s1)
c=[('R0','R20','R13',101),('R0','R17','R12',100),('R2','R18','R14',102),('R1','R4','R16',103)]
s2=s1+[('    MOV R1, #6701056\n','    MOV R1, #%d\n'%V),('CMOV R1, R6, #6721984','CMOV R1, R6, #%d'%(V+4*N)),
 ('    AND R12, R10, #32766\n    SHR R0, R10, #16\n','    AND R12, R10, #32766\n    SHL R12, R12, #1\n    SHR R0, R10, #15\n'),
 ('    AND R13, R0, #32766\n','    AND R13, R0, #65532\n'),('    AND R14, R11, #32766\n','    AND R14, R11, #32766\n    SHL R14, R14, #1\n'),
 ('    SHR R15, R11, #16\n','    SHR R15, R11, #16\n    SHR R99, R11, #15\n'),('    AND R16, R15, #32766\n','    AND R16, R99, #65532\n')]
z={'R12':'R1','R13':'R23','R14':'R3','R16':'R5'}
for b,d,a,k in c: s2+=[('    LD %s, [%s], @g\n'%(d,b),'    LD %s, [%s], @g\n    LD R%d, [%s + #2], @g\n'%(d,b,k,b)),('    LD %s, [%s + #6742912], @g\n'%(z[a],a),'    MOV %s, R%d\n'%(z[a],k))]
for a in z: s2+=[('    MUL %s, R21, %s\n'%(a,a),''),('[%s + #6763840]'%a,'[R9%s + #6763840]'%a[1:])]
edit('mmd/mmd_setup.s','work/su2_in.s',s2)
t=open(E('work/su2_in.s')).read(); i=min(t.index('[R9%s + #6763840]'%a[1:]) for a in z); i=t.rindex('\n',0,i)+1      # (the sphere map's: a word a vertex; who is not drawn reads the first one)
t=t[:i]+''.join('    SHR R9%s, %s, #1\n    MUL R9%s, R21, R9%s\n'%(a[1:],a,a[1:],a[1:]) for a in z)+t[i:]
# a value that is only copied: under its own name
for k,r in((100,'R1'),(101,'R23'),(102,'R3'),(103,'R5')): pass
open(E('work/su2_in.s'),'w').write(t)
edit('work/vs2_in.s','work/vs2v_in.s',[('    SHL R7, R7, #1\n','    SHL R7, R7, #1\n    SHL R98, R7, #1\n'),('    FCVTI R2, F3\n','    FCVTI R96, F3\n'),('    SHL R2, R2, #6\n','    SHL R96, R96, #6\n'),('    ADD R0, R0, R2\n    SHR R0, R0, #1\n','    ADD R0, R0, R96\n    SHR R0, R0, #1\n'),      # (R2, the depth, is stored once more behind this)
 ('[R7 + #6742912]','[R98 + #%d]'%(V+2)),('[R7 + #6701056]','[R98 + #%d]'%V),
 ('    ST [R7 + #6721984], R0, @g\n','    ST [R98 + #%d], R0, @g\n    ST [R98 + #%d], R2, @g\n'%(V+4*N,V+4*N+2))])
# constants in the instructions instead of registers (room for the pairs)
import re
import sys
for f in(('su1','su2') if '32' in sys.argv else ()):      # (32 registers: needs fregs32.py)
    p=E('work/%sk_in.s'%f); L=open(p.replace('k_in','_in')).read().split('\n'); i7=L.index('    MOV R7, #0'); i27=L.index('    MOV R27, #8'); L[i7]=L[i27]=''
    def sub(reg,val,start):
        for n in range(start+1,len(L)):
            l=L[n]
            if re.search(r', .*\b%s\b'%reg,l) or re.match(r'    (ST|CMOV)\S* .*\b%s\b'%reg,l):
                if l=='    SUB R0, %s, R0'%reg and val==0: L[n]='    MUL R0, R0, #-1'; continue
                k=re.match(r'    (M(?:IN|AX)16 R\d+, R\d+), %s$'%reg,l); assert k,l; L[n]='    %s, F%d'%(k.group(1),900+val)
            if re.match(r'    (?!ST|CMOV)\S+ %s,'%reg,l): return
    L[i7]='    MOV.F F900, #0x00000000f'; L[i27]='    MOV.F F908, #0x00000008f'; i2=L.index('    MOV R2, #16368'); L[i2]='    MOV.F F17268, #0x00003ff0f'
    sub('R7',0,i7); sub('R27',8,i27); sub('R2',16368,i2)
    def sink(l):      # down to its first use
        k=L.index(l); d=l.split()[1].strip(','); n=next(n for n in range(k+1,len(L)) if re.search(r'\b%s\b'%d,L[n])); L.insert(n,l); L.pop(k)
    for l in('    SHL R5, R8, #1','    LDK R25, #17','    LDK R23, #16'): sink(l)
    def move(l,after,plus=1):
        k=L.index(l); L.pop(k); n=L.index(after); assert n>=k-60; L.insert(n+plus,l)
    move('    LD R8, [R25], @g','    FCVTS F11, R26'); move('    LD R25, [R25 + #2], @g','    LD R8, [R25], @g')
    L[:]=[l for l in L if l.strip()]
    move('    MAX16 R0, R0, R26','    MIN16 R24, R0, R26'); move('    SHL R9, R8, #6','    BRALL L13',-1)
    open(p,'w').write('\n'.join(l for l in L if l.strip())+'\n')
