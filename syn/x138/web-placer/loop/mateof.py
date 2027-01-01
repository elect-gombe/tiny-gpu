# mateof.py DATA PLACE NAME : NAME with whatever shares its slot, in gather.mjs's words
import sys,numpy as np
A='C:/fpga/gpu-place/'; n=open(A+'data/%s/names.txt'%sys.argv[1]).read().split('\n'); p=np.fromfile(sys.argv[2],np.uint32); i=n.index(sys.argv[3]); print(','.join([n[i]]+[n[k]+':+0' for k in np.where(p==p[i])[0] if k!=i]))
