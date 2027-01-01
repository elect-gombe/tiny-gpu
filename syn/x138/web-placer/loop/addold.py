import sys,numpy as np
d,names,place=sys.argv[1:4]; have=[l[2:] for l in open(d+'/prev.names',encoding='utf8').read().split('\n') if l]; pl=[l for l in open(d+'/prev.pl').read().split('\n') if l]; s=set(have); nm=[x for x in open(names,encoding='utf8').read().split('\n') if x]; pp=np.fromfile(place,np.uint32); k=0
for a,v in zip(nm,pp):
    if a not in s: have.append(a); pl.append('0 %d %d'%(int(v)>>11,int(v)>>3&255)); k+=1
open(d+'/prev.names','w',newline='\n').write('\n'.join('X '+a for a in have)+'\n'); open(d+'/prev.pl','w',newline='\n').write('\n'.join(pl)+'\n'); print('from today\'s placement',k,'all',len(have))
