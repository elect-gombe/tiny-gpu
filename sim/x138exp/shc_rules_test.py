# the new rules, aimed at: programs of their own through the compiler and sim32, edge values and random ones, against Python. nt.py DIR(tools) [n]
import os,sys,random
T=sys.argv[1]; n=int(sys.argv[2]) if len(sys.argv)>2 else 400; sys.path[:0]=[T+'/tools/shc',T+'/sim']; sys.dont_write_bytecode=True
import test_cpp as t
s16,s32,A,u=t.s16,t.s32,t.A,t.u; rnd=random.Random(int(os.environ.get("SEED","3"))); mn,mx=min,max
M="min((int)(short)({}), (int)(short)({}))"; X="max((int)(short)({}), (int)(short)({}))"
def fl(b): return b&0xFFFFFFC0
def lt(a,c,le=False):      # the core's order
    b=fl(a); k=-(b&0x7FFFFFFF) if b>>31 else b; return int(k<=c if le else k<c)
C=[]
for k in (-32768,-32767,-9,-1,0,1,8,9,16368,32767): C.append((f"(int)(short)x < {k}",lambda x,y,k=k:int(s16(x)<k))); C.append((f"{X.format('x','y')} < {k}",lambda x,y,k=k:int(mx(s16(x),s16(y))<k))); C.append((f"{M.format('x','y')} > {k}",lambda x,y,k=k:int(mn(s16(x),s16(y))>k)))
C+=[(X.format('x','0'),lambda x,y:mx(s16(x),0)),(X.format(M.format('x','y'),'8')+" * 3",lambda x,y:mx(mn(s16(x),s16(y)),8)*3),(X.format(M.format(X.format('x','y'),'16368'),'8')+" - y",lambda x,y:s32(mx(mn(mx(s16(x),s16(y)),16368),8)-y)),
 (X.format('x & 0x7FFF','y'),lambda x,y:mx(x&0x7FFF,s16(y))),(X.format('x','y & 255')+" ^ x",lambda x,y:s32(u(mx(s16(x),y&255)^x))),(M.format('x & 0x7FFF','y & 0x7FFF')+" + "+X.format('x & 0x7FFF','y'),lambda x,y:mn(x&0x7FFF,y&0x7FFF)+mx(x&0x7FFF,s16(y))),
 (X.format(X.format('x','0'),X.format('y','0')),lambda x,y:mx(s16(x),s16(y),0)),("((int)"+X.format('x','1')+" << 10 | ((int)"+X.format('y','0')+" >> 3))",lambda x,y:s32(u(mx(s16(x),1)<<10|mx(s16(y),0)>>3)))]
for c in (16.0,1.0,1e-3,3.14159,65535.5,1e30):
    b=t.enc(c); z=f"{c!r}f"; S=0x7FFFFFFF
    C+=[(f"bits((uint)x & 0x7FFFFFFFu) < {z}",lambda x,y,b=b:lt(u(x)&S,b)),(f"bits((uint)x ^ ((uint)y & 0x80000000u)) < {z}",lambda x,y,b=b:lt(u(x)^(u(y)&0x80000000),b)),(f"bits((uint)x) <= {z}",lambda x,y,b=b:lt(u(x),b,True)),(f"!(bits((uint)x | 64u) < {z})",lambda x,y,b=b:1-lt(u(x)|64,b))]
E=[0,1,7,8,9,10,0x7FFF,0x8000,0x8001,0xFFFF,0x10000,0x17FFF,0x18000,0x7FFFFFFF,0x80000000,0xFFFFFFFF,0x41800000,0x417FFFC0,0x417FFFFF,0x41800001,0x4180003F,0x41800040,0xC1800000,0x3F800000,0x80000001,0x7F7FFFC0,0x47800000]
data=[(a,b) for a in E for b in E]+[(rnd.getrandbits(32),rnd.getrandbits(32)) for _ in range(n)]+[(rnd.randint(0x417FF000,0x41801000)^rnd.getrandbits(1)<<31,rnd.getrandbits(32)) for _ in range(n)]
assert len(data)<=1024; data=[(a,b,0,0) for a,b in data]
def one(k):
    s,f=C[k]; out=[]; ic=[]
    for o in (False,True):
        q=t.shc.compile_ir(t.ir(t.HEAD+"o[0] = "+s+"; }"),"kn_t",order=o); mem,_=t.execute(q.text,data,len(data)); ic.append(q.info["instructions"])
        bad=[(hex(x),hex(y),hex(int(mem[0x8000+4*i])),hex(u(f(s32(x),s32(y))))) for i,(x,y,_,_) in enumerate(data) if int(mem[0x8000+4*i])!=u(f(s32(x),s32(y)))]
        if bad: out.append((s,len(bad),bad[:2]))
    return ic[0],out
if __name__=='__main__':
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(8) as p: r=list(p.map(one,range(len(C))))
    for _,o in r:
        for x in o[:1]: print("BAD",x)
    print(len(C),"programs,",len(data),"inputs each, wrong:",sum(bool(o) for _,o in r),"instructions in all:",sum(i for i,_ in r))
