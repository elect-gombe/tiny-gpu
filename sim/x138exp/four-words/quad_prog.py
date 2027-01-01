# quad_prog.py : the two MMD programs with four words a load / store (by hand): work in the folder with su2k_in.s and vs2v_in.s -> su4_in.s, vs4_in.s; the numbers are the lines' (from 1)
import sys
def load(f): return [None]+open(f).read().rstrip('\n').split('\n')
L=load('su2k_in.s')
def at(n,a,b):      # line n is a (so the script notices another source): becomes b (a list: several lines, None: gone)
    assert L[n].strip()==a,(n,L[n],a); L[n]=b
I='    '
at(168,'LD R24, [R25 + #4], @g',None); at(211,'LD R8, [R25], @g',None); at(212,'LD R25, [R25 + #2], @g',I+'LD4 {R8,R25,R24,_}, [R25], @g')
B=6840320
# textured: words 0 .. 3, 12 .. 15, 16 .. 19 (17 .. 19 are the second triangle's: written even if there is none, nobody reads them then)
at(294,'ST.F [R9 + #6840320], F8, @g',None); at(295,'ST.F [R9 + #6840322], F23, @g',None); at(296,'ST.F [R9 + #6840324], F9, @g',[I+'ST4.F [R9 + #%d], {F8,F23,F9,_}, @g'%(B+1)])
for n,r in((297,17),(298,20),(299,18),(300,4),(301,2)): assert 'R%d,'%r in L[n]; L[n]=None
L[301]=[I+'BITS.F F612, R2',I+'BITS.F F613, R17',I+'BITS.F F614, R20',I+'BITS.F F615, R18',I+'BITS.F F616, R4',I+'MOV.F F617, F8',I+'ST4.F [R9 + #%d], {F612,F613,F614,F615}, @g'%(B+24),I+'ST4.F [R9 + #%d], {F616,F617,F12,F22}, @g'%(B+32)]
for n in range(302,308): L[n]=None
# 4 .. 7, 8 .. 11
at(331,'FSUB F4, F1, F4',I+'FSUB F604, F1, F4'); at(333,'ST.F [R9 + #6840328], F4, @g',None); at(335,'FSUB F2, F2, F3',I+'FSUB F605, F2, F3'); at(338,'ST.F [R9 + #6840330], F2, @g',None)
at(341,'ADD R2, R0, R2',I+'ADD R2, R0, R2'); at(342,'ADD R1, R1, R4',I+'ADD R1, R1, R4'); at(343,'ADD R0, R10, R3',I+'ADD R0, R10, R3'); at(344,'ST [R9 + #6840340], R2, @g',None); at(345,'ST [R9 + #6840338], R1, @g',None)
at(347,'FSUB F0, F0, F3',I+'FSUB F0, F0, F3'); at(348,'FSUB F1, F1, F2',I+'FSUB F607, F1, F2'); at(349,'ST.F [R9 + #6840334], F1, @g',[I+'ST4.F [R9 + #%d], {F604,F605,_,F607}, @g'%(B+10)]); at(350,'ST.F [R9 + #6840336], F0, @g',I+'MOV.F F608, F0')
at(351,'ST [R9 + #6840342], R0, @g',[I+'BITS.F F609, R1',I+'BITS.F F610, R2',I+'BITS.F F611, R0',I+'ST4.F [R9 + #%d], {F608,F609,F610,F611}, @g'%(B+16)])
# the second triangle: 20 .. 23, 24 .. 27, 29
at(354,'ST [R9 + #6840372], R1, @g',I+'MOV R701, R1'); at(363,'FSUB F9, F2, F3',I+'FSUB F622, F2, F3'); at(369,'ST.F [R9 + #6840364], F9, @g',None); at(374,'ST.F [R9 + #6840368], F6, @g',None); at(381,'ADD R1, R7, R1',I+'ADD R627, R7, R1')
at(382,'ST.F [R9 + #6840370], F2, @g',None); at(383,'ST [R9 + #6840374], R1, @g',[I+'BITS.F F626, R701',I+'BITS.F F627, R627',I+'ST4.F [R9 + #%d], {F6,F2,F626,F627}, @g'%(B+48)])
at(384,'FSUB F0, F0, F1',I+'FSUB F621, F0, F1'); at(386,'ST.F [R9 + #6840362], F0, @g',[I+'ST4.F [R9 + #%d], {_,F621,F622,_}, @g'%(B+43)])
# without a texture
for n in(423,424,425,426,427,428,429,430,431,432,433,434): L[n]=None
L[434]=[I+'BITS.F F713, R17',I+'BITS.F F714, R20',I+'BITS.F F715, R18',I+'BITS.F F716, R4',I+'MOV.F F717, F3',I+'BITS.F F712, R0',I+'ST4.F [R9 + #%d], {F712,F713,F714,F715}, @g'%(B+24),I+'ST4.F [R9 + #%d], {F3,F2,F1,_}, @g'%(B+1),I+'ST4.F [R9 + #%d], {F716,F717,F0,F4}, @g'%(B+32)]
def out(f): open(f,'w').write('\n'.join(x for l in L[1:] if l is not None for x in(l if isinstance(l,list) else [l]))+'\n')
out('su4_in.s')
L=load('vs2v_in.s'); M=6373376; A=[20,10,13,9,6,23,18,11,7,8,12,4]; n1=n2=0
def find(s): k=[n for n in range(1,len(L)) if isinstance(L[n],str) and s in L[n]]; assert len(k)==1,(s,k); return k[0]
last=[0,0]
for k in range(12):
    a=find('LD.F F%d, [R1 + #%d]'%(A[k],6785024+2*k)); L[a]=None; last[0]=max(last[0],a) if 0 else (a if not last[0] else min(last[0],a))
    a=find('LD.F F%d, [R0 + #%d]'%(110+k,6785024+2*k)); L[a]=None; last[1]=a if not last[1] else min(last[1],a)
L[last[0]]=[I+'LD4.F {F%d,F%d,F%d,F%d}, [R1 + #%d], @g'%(*A[4*k:4*k+4],6785024+8*k) for k in range(3)]
L[last[1]]=[I+'LD4.F {F%d,F%d,F%d,F%d}, [R0 + #%d], @g'%(*range(110+4*k,114+4*k),6785024+8*k) for k in range(3)]
a=find('LD R6, [R0 + #%d]'%(M+6)); L[a]=[I+'LD4 {R714,R715,R2,R6}, [R0 + #%d], @g'%M,I+'BITS.F F14, R714',I+'BITS.F F15, R715']
for s in('LD R2, [R0 + #%d]'%(M+4),'LD.F F15, [R0 + #%d]'%(M+2),'LD.F F14, [R0 + #%d]'%M): L[find(s)]=None
a=find('ST [R98 + #8291202], R2'); L[a]=[I+'MOV R802, R2',I+'ST [R98 + #8291202], R802, @g']
out('vs4_in.s')
