import os,re
E=os.path.expanduser; t=open(E('mmd/mmd_vs.s')).read().replace('\r','')
M=6373376; Z=M+41856*2
def r(a,b):
    global t
    assert t.count(a)==1,(a,t.count(a)); t=t.replace(a,b)
r('    MUL R0, R7, #10\n','    SHL R0, R7, #3\n    SHL R99, R7, #1\n')
r('[R0 + #%d]'%(M+8),'[R0 + #%d]'%(M+600)); r('[R0 + #%d]'%(M+6),'[R0 + #%d]'%(M+4)); r('[R0 + #%d]'%(M+600),'[R0 + #%d]'%(M+6)) if 0 else None
# px +0, py +2, pz by itself, n +4, kind +6
t=t.replace('[R0 + #%d]'%(M+600),'[R0 + #%d]'%(M+6)) 
import sys
L=t.split('\n')
for i,l in enumerate(L):
    if 'LD.F F17, [R0 + #' in l: L[i]='    LD.F F17, [R99 + #%d], @g'%Z
open(E('work/vs2_in.s'),'w').write('\n'.join(L))
# the second bone: all its loads first, then g * A, h * B, and the sums
t='\n'.join(L); i=t.index('    AND R1, R2, #255\n'); j=t.index('L2:')
A=[20,10,13,9,6,23,18,11,7,8,12,4]      # A[k]'s register in the first part: +0 .. +22 (6785024 ..)
for k,f in enumerate(A): assert re.search(r'LD\.F F%d, \[R1 \+ #%d\]'%(f,6785024+2*k),t[:i]),(k,f)
b=['AND R1, R2, #255','SHR R0, R6, #19','FCVTS F100, R1','AND R0, R0, #8160','MOV.F F101, #0.00999999978','FMUL F102, F100, F101','MOV.F F103, #-0.00999999978','FMUL F103, F100, F103','MOV.F F104, #1.0','FADD F105, F103, F104']
b[4:4]=[]; b+=['LD.F F%d, [R0 + #%d], @g'%(110+k,6785024+2*k) for k in range(12)]
b+=['FMUL F%d, F102, F%d ;='%(f,f) for f in A]
for s in (0,6): b+=['FMUL F%d, F105, F%d ;='%(110+k,110+k) for k in range(s,s+6)]+['FADD F%d, F%d, F%d ;='%(A[k],A[k],110+k) for k in range(s,s+6)]
t=t[:i]+''.join('    '+x+'\n' for x in b)+t[j:]; open(E('work/vs2_in.s'),'w').write(t)
# the same with the data as it lies today: one-word loads of the place, pairs of the bones only
t2=t.replace('    SHL R0, R7, #3\n    SHL R99, R7, #1\n','    MUL R0, R7, #10\n').replace('[R99 + #%d]'%Z,'[R0 + #%d]'%(M+4)).replace('LD R6, [R0 + #%d]'%(M+6),'LD R6, [R0 + #%d]'%(M+8)).replace('LD R2, [R0 + #%d]'%(M+4),'LD R2, [R0 + #%d]'%(M+6))
open(E('work/vs1_in.s'),'w').write(t2)
