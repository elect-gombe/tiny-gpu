# lanes24.py RH [QMG] [NS] (where the sources lie, simulation only): 24 lanes, kernels still in blocks of 16 (BLK = 16)
import sys,re
rh=sys.argv[1]; qm=sys.argv[2] if len(sys.argv)>2 else '3'
def ed(f,*L):
    t=open(f,newline='').read().replace('\r','')
    for a,b in L: assert t.count(a)>=1,(f,a); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed('tb.v',('.T(16),.FP_LANES(16),.BLK(0)','.T(24),.FP_LANES(24),.BLK(16)'),('.RH(29)','.RH(%s)'%rh),('localparam TT = 16','localparam TT = 24'))
ed('raster_x.sv',('!TILE || G != 4 ||','!TILE || (G != 4 && G != 6) ||'))
ed('one_core.sv',('.QMG(3)','.QMG(%s)'%qm))
t=open('raster_x.sv',newline='').read(); assert t.count('egi[2:1]')==2; open('raster_x.sv','w',newline='').write(t.replace('egi[2:1]','egi[$clog2(EV+1)-1:1]'))      # (the ROP's queue: the number of one of six quads; for four the same)
