# dspcheck.py RUN_DIR FS : a run is only good if no whole-site multiplier other than a MULT27X36 sits right behind one, and no MULTADDALU12X12 has the extra setting bit (tile 1, row 11, column 20) that broke them on the board
import re,sys,collections,pathlib,numpy as np
H='C:/fpga/real138k/tools'; sys.path.insert(0,H)
from chipdb_probe import DEFAULT_DB, load
from extract_real_wiring import load_bitstream, FRAME_PAD_BITS, FRAME_DATA_BITS
D,FS=sys.argv[1:3]; t=open(D+'/net.vg',encoding='latin1').read(); K={}
for m in re.finditer(r'^\s+(MULT\w+) (\\?\S+) *\(',t,re.M): K.setdefault(m[2].lstrip('\\'),set()).add(m[1])
pos={}
for m in re.finditer(r'^INS_LOC "([^"]+)" DSP_R(\d+)\[(\d+)\]',open(D+'/x.cst').read(),re.M):
    n=m[1]; k=next((K[q] for i in range(n.count('/')+1) for q in[n.split('/',i)[-1]] if q in K),{'?'}); assert len(k)==1 and '?' not in k,(n,k); pos[int(m[2]),int(m[3])]=(n,min(k))
need=sum(1 for _ in re.finditer(r'^\s+MULTADDALU12X12 ',t,re.M))
beh=[(y,k,n) for (y,k),(n,kd) in pos.items() if kd not in('MULT27X36','MULT12X12') and pos.get((y,k-2),('',''))[1]=='MULT27X36']
db=load(DEFAULT_DB); grid,tiles=db['grid'],db['tiles']; ys=np.cumsum([0]+[tiles[grid[r][0]]['height'] for r in range(len(grid))]); xs=np.cumsum([0]+[tiles[grid[0][c]]['width'] for c in range(len(grid[0]))])
B=np.array([np.frombuffer(l.encode(),np.uint8)[FRAME_PAD_BITS:FRAME_PAD_BITS+FRAME_DATA_BITS][::-1]==49 for l in load_bitstream(pathlib.Path(FS))]); bad=[]; seen=0; ref=0
import os
FIT=.85
# row 55 has no multipliers in columns 88..93, so its sites from 29 on are six columns further right; every site is proved by the setting bits that all MULTADDALU12X12 share
col=lambda y,k: 3*(k+2)+2 if y==55 and k>=29 else 3*k+2
site=lambda y,k: np.stack([B[xs[col(y,k)+i]:xs[col(y,k)+i]+60,ys[y-1]:ys[y]] for i in(-1,0,1)])
MA=[(p,site(*p)) for p,(n,kd) in pos.items() if kd=='MULTADDALU12X12']; com=np.mean([b for _,b in MA],0)>.97 if MA else None; lost=[p for p,b in MA if (b&com).sum()<FIT*com.sum()]; assert not MA or com.sum()>=10
# the bit is the clock of a multiplier's input register: a netlist whose MULT12X12 have none (AREG_CLK BYPASS everywhere, f92) cannot show it, and then the places are proved by the shared bits alone
have=sum(1 for m in re.finditer(r'^\s+MULT12X12 .*?(?=^\s+(?!defparam)\w+ \\?\S+ *\(\s*$|\Z)',t,re.M|re.S) if re.search(r'AREG_CLK="CLK',m[0]))
for (y,k),(n,kd) in pos.items():
    x=col(y,k); on=bool(B[xs[x]+11,ys[y-1]+20])
    if kd=='MULTADDALU12X12': seen+=1; bad+=[(y,k,n)] if on else []
    if kd=='MULT12X12': ref+=on
print('DSP check: %s | MULTADDALU12X12 looked at %d, with the extra bit %d %s | right behind a 27X36: %d %s | bit seen on %d MULT12X12 of %d with that register | sites whose shared bits do not fit: %s of %d bits'%('GOOD' if not lost and not bad and not beh and (ref or not have) and (seen>0 or not need) else 'BAD',seen,len(bad),bad[:3],len(beh),beh[:3],ref,have,lost,com.sum()))

if os.environ.get('SHOW'):
    f=sorted(((b&com).sum()/com.sum(),p) for p,b in MA); print('right places, lowest',[(round(float(v),2),p) for v,p in f[:4]])
    o=[]
    for (y,k),(n,kd) in pos.items():
        if kd!='MULTADDALU12X12':
            o.append((round(float((site(y,k)&com).sum()/com.sum()),2),kd,(y,k)))
        for dx in(-9,-6,-5,-4,-2,-1,1,2,4,5,6,9) if kd=='MULTADDALU12X12' else ():
            c=col(y,k)+dx
            if 2<c<len(xs)-3 and not any(yy==y and abs(col(y,kk)-c)<1 for (yy,kk) in pos): o.append((round(float((np.stack([B[xs[c+i]:xs[c+i]+60,ys[y-1]:ys[y]] for i in(-1,0,1)])&com).sum()/com.sum()),2),'shifted %d'%dx,(y,k)))
    print('wrong places, highest',sorted(o,reverse=True)[:6])
