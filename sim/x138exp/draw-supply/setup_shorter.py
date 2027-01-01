# su5.py IN OUT : the triangle setup with fewer instructions (box, `seen`, the line word; no moves between the depths)
import re,sys
L=[x.strip() for x in open(sys.argv[1]) if x.strip()]
a=L.index('FMUL F11, F6, F4'); b=L.index('BRALL L16')
fp=[x for x in L[a:b] if x.startswith('F')]; print('FP kept:',fp)
assert fp==['FMUL F11, F6, F4','FMUL F8, F3, F7','FMUL F9, F5, F4','FMUL F12, F3, F10','FSUB F13, F9, F8','FSUB F11, F12, F11']
new='''FMUL F11, F6, F4
XOR R20, R2, #-1
FMUL F8, F3, F7
SHL R9, R2, #16
FMUL F9, F5, F4
OR R20, R20, #2147483647
FMUL F12, F3, F10
AND R9, R9, #-2147483648
MIN16 R21, R14, R16
MAX16 R25, R14, R16
MIN16 R26, R13, R4
MAX16 R4, R13, R4
FSUB F13, F9, F8
LDK R27, #16
FSUB F11, F12, F11
LDK R28, #17
XOR R22, R9, F13
XOR R9, R9, F11
AND R22, R22, R20
AND R9, R9, R20
CMP.lt R20, R22, #1098907648
CMP.lt R22, R9, #1098907648
MOV.F F12, #0x00003ff0f
CMOV R10, R20, R14
CMOV R18, R22, R14
AND R20, R20, R22
MIN16 R23, R10, R18
MAX16 R24, R10, R18
SHR R9, R10, #16
SHR R13, R18, #16
MIN16 R21, R21, R23
MAX16 R25, R25, R24
MIN16 R23, R9, R13
MAX16 R24, R9, R13
MIN16 R26, R26, R23
MAX16 R4, R4, R24
MAX16 R21, R21, F1
MIN16 R25, R25, F12
MAX16 R26, R26, F1
MIN16 R4, R4, F12
MAX16 R25, R25, F2
MAX16 R4, R4, F2
SUB R27, R21, R27
SUB R28, R26, R28
ADD R25, R25, #-8
ADD R4, R4, #-8
AND R27, R27, R28
MIN16 R23, R25, R4
SHR R21, R21, #6
SHL R25, R25, #10
SHL R9, R4, #16
ADD R23, R23, #2147483647
ADD R21, R21, R25
ADD R9, R9, R26
AND R27, R27, R23
AND R21, R21, #66061296
AND R9, R9, #-67044352
CMOV R27, R20, #0
MOV R20, #-2147450881
ADD R21, R21, R9
SHR R4, R27, #31
SHL R13, R0, #1
CMOV R20, R4, R21
ADD R9, R4, #-1
ST [R13 + #6793216], R20, @g
VOTE R9'''.split('\n')
# the int lines of the old block that come before the first FP product belong to it too
pre=[x for x in L[:a] if x not in('SHL R9, R2, #16',)]; assert len(pre)==a-1
old=sum(not x.endswith(':') for x in L)
rest=L[b+1:]
for x in('MOV R9, R17','MOV R15, R15','MOV R17, R19','MOV R19, #32768','CMOV R19, R4, #0','MOV R11, R11'): assert rest.count(x)==1,x; rest.remove(x)
P={'R9':'R17','R17':'R19','R19':'R9'}; rest=[re.sub(r'\bR(9|17|19)\b',lambda m:P[m[0]],x) for x in rest]
T=pre+new+[L[b]]+rest; print(old,'->',sum(not x.endswith(':') for x in T)); open(sys.argv[2],'w').write('\n'.join(('' if x.endswith(':') else '    ')+x for x in T)+'\n')
