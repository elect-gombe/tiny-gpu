# ratio.py MHZ: the speed of the DDR3 against the core (half a period in ddr3_user_model.sv, 3.995 at 80 MHz)
import sys; f='ddr3_user_model.sv'; t=open(f,newline='').read(); assert t.count('#3.995')==1; open(f,'w',newline='').write(t.replace('#3.995','#%.3f'%(3.995*float(sys.argv[1])/80)))
