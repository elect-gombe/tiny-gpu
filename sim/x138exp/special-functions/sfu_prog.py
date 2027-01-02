# sfu_prog.py OUTDIR : images a<k>.hex with one program each that puts 16 x 256 numbers through FRCP:n.32 (all seven functions, in threads' time mixed), for a comparison with sfu.sv alone (pipe.cpp, comp_sfu.py)
import sys,os,random
os.environ.setdefault('TEX','0'); src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'../reciprocal-tests/rcp_random.py')).read().rsplit('main()',1)[0]; exec(src)
d=sys.argv[1]; os.makedirs(d,exist_ok=True); r=random.Random(99); c=open(d+'/cmds.txt','w'); c.write('00 0\n1b 88\n')
for k in range(4):
    p=P(r); a=p.add
    a(' ISHL R5, R29, #4','i',['R29'],['R5']); a(' IADD R5, R5, R31','i',['R5','R31'],['R5']); a(' ISHL R3, R5, #1','i',['R5'],['R3']); a(' IADD R7, R3, #0x10000','i',['R3'],['R7'])
    for i in range(16): a(f' LD F{i}, R7, #{512*i}','ld',['R7'],[f'F{i}'])
    fns=[(i*3+k*5)%7 for i in range(16)]
    for i in range(16): a(f' FRCP:{fns[i]}.32 F{i}, F{i}','fp',[f'F{i}'],[f'F{i}'])
    for i in range(16): a(f' ST R3, F{i}, #{1024*i}','st',['R3',f'F{i}'],[])
    a(' RET','join',[],[]); W=words(p); m={PRG+i:(W[i] if i<len(W) else 0) for i in range(1024)}; X=[]
    for i in range(NL//2*NR*512): m[OUT+i]=0xEEEEEEEE
    for i in range(16):
        for t in range(256):
            f=fns[i]; q=r.random(); x=f2b((r.uniform(0,1)*r.choice([1,4,1e3,1e-3,1e9]) if f in(1,2,4) else r.uniform(-1,1)*r.choice([1,2,20,130,1e-2])))
            if q<.08: x=r.choice([0,0x80000000,0x7f800000,0xff800000,0x7fc00000,0x3f800000,0xbf800000,0x40800000,0x3e800000,0x00800000,0x7f7fffc0,0x42fc0000,0xc2fc0000])
            m[INP+256*i+t]=x; X.append((f,x&~63))
    for i,w in enumerate([1,256,OUT,INP,0,0,PRG,0]): m[LST+i]=w
    q=None
    with open(d+'/a%d.hex'%k,'w') as f:
        for a_ in sorted(m):
            if q is None or a_!=q+1: f.write('@%x\n'%a_)
            f.write('%08x\n'%m[a_]); q=a_
    open(d+'/x%d.txt'%k,'w').write(''.join('%d %08x\n'%x for x in X)); c.write('j %d\nl %x\no %d\n'%(k,LST,k))
c.close()
for n in('prog','frame'): open(d+f'/{n}.hex','w').write('@0\n00000000\n')
