# wf.py RUN.. : where a frame's cycles go, by the recorder's rec.txt (recorder.py): a column a stage (a program of the list, drawing, the list between)
import sys,collections
N={2:'between',3:'drawing',0:'idle'}
for d in sys.argv[1:]:
    M=[l.split() for l in open(d+'/log.txt',errors='replace') if l.startswith('MARK')]; t0=int(M[0][1].split('=')[1]); t1=int(M[-1][1].split('=')[1])
    S=collections.OrderedDict()
    for l in open(d+'/rec.txt'):
        v=list(map(int,l.split()))
        if v[0]<=t0 or v[0]>t1+600: continue
        k=v[1]; a=S.setdefault(k,[0]*65); a[0]+=v[2]
        for i in range(64): a[i+1]+=v[3+i]
    T=sum(a[0] for a in S.values()); S['all']=[sum(a[i] for a in S.values()) for i in range(65)]
    ks=[k for k in S if S[k][0]>T*.01]; print('\n'+d.split('/')[-1],t1-t0,'cycles')
    def row(n,f): print('%-34s'%n+''.join('%10s'%f(S[k]) for k in ks))
    print('%-34s'%'stage'+''.join('%10s'%N.get(k,hex(k-16) if k!='all' else k) for k in ks))
    P=lambda i:(lambda a:'%.1f'%(100*a[i+1]/a[0])); row('% of the frame',lambda a:'%.1f'%(100*a[0]/T)); row('cycles',lambda a:a[0])
    row('instruction issued %',lambda a:'%.1f'%(100*sum(a[5:15])/a[0]))
    for i,n in enumerate(['memory','texture','EMIT','FP/units','fetch','other','no warp there']): row('  none: most wait for '+n,P(24+i))
    row('warps running',lambda a:'%.2f'%(a[1]/a[0])); row('lanes an instruction',lambda a:'%.1f'%(sum(a[15:25])/max(1,sum(a[5:15])))); row('pixels an instruction (drawing)',lambda a:'%.1f'%(a[61]/max(1,sum(a[5:15]))))
    row('another warp ready too %',P(63))
    for i,n in((31,'LSU taken'),(32,'data cache answers'),(33,'shared memory'),(34,'vertex memory'),(36,'cache has misses'),(37,'triangle walk'),(38,'depth test'),(39,'texture cache has work'),(40,'texture answers'),(41,'ROP writes'),(42,'tile goes out'),(46,'DDR beats read'),(47,'DDR beats written'),(48,'DDR asked')): row(n+' %',P(i))
    for i,n in enumerate(['FP add','FP mul','FP other','int, compare','logic, shift','LD / ST','TEX','EMIT, SHADE','branch','constants, moves']): row('  issued '+n+' %',P(4+i))
    row('warps filled',lambda a:a[59]); row('quads a warp',lambda a:'%.2f'%(a[60]/max(1,a[59]))); row('pixels a warp',lambda a:'%.1f'%(a[58]/max(1,a[59])))
