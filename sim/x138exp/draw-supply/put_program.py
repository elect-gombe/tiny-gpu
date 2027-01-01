# put.py OLD.s NEW.s IN OUT
import os,sys,shutil
sys.dont_write_bytecode=True; D=os.getcwd(); A=sys.argv[1:5]
src=open(D+'/repo/sim/x138exp/rgb565_scene.py').read().split("o,n=words(OLD)")[0]; sys.argv=['x',D+'/repo/tools/shc',os.environ['SBANN'],A[0],'','']; __file__=D+'/repo/sim/x138exp/rgb565_scene.py'; exec(src)
o,n=words(open(A[0]).read()),words(open(A[1]).read()); a,b=A[2:]; shutil.rmtree(b,ignore_errors=True); os.makedirs(b)
for f in os.listdir(a):
    if f not in('fb.hex','log.txt','rec.txt'): shutil.copy(os.path.realpath(a+'/'+f),b)
F=open(b+'/frame.hex').read().split(); k=F.index('@100000')+1+0x40c00; assert [int(x,16) for x in F[k:k+len(o)]]==o
assert all(int(x,16)==0 for x in F[k+len(o):k+max(len(n),len(o))]); F[k:k+len(n)]=['%08x'%x for x in n]
if len(n)<len(o): F[k+len(n):k+len(o)]=['00000000']*(len(o)-len(n))
open(b+'/frame.hex','w').write('\n'.join(F)+'\n'); print(len(o)//2,len(n)//2)
