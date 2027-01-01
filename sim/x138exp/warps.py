import sys,re
n=sys.argv[1]; t=open('tb.v',newline='').read()
def r(a,b,k=1):
    global t; assert t.count(a)>=1,a; t=t.replace(a,b)
r(".WARPS(8)",".WARPS(%s)"%n); r("rk < 8; rk = rk + 1) if (@".replace('@','sys.'),"rk < %s; rk = rk + 1) if (sys."%n); open('tb.v','w',newline='').write(t)
import glob
for f in glob.glob('band_host_system.sv'):
    s=open(f,newline='').read(); assert s.count("parameter CWARPS = 8")==1; open(f,'w',newline='').write(s.replace("parameter CWARPS = 8","parameter CWARPS = %s"%n))
