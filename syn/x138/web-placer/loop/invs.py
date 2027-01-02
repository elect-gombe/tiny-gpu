# invs.py NET.vg [MIN] [OUT.json] : inverters by their loads on data pins (control pins take an inverted net inside the register's tile, LUTs and carry cells take it into themselves: Gowin then has no such cell any more); nets are followed down through the modules
import collections,json,os,re,sys
T=os.environ.get('TOOLS_NL','C:/fpga/gpu-place/tools/netlist')
src=open(T+'/export.py').read(); vg=sys.argv[1]; lo=int(sys.argv[2]) if len(sys.argv)>2 else 2
src=src.replace("q=dict(PIN.findall(con)); inv[","q=dict(PIN.findall(con)); INVN[res(q['O'])]=(path+'/'+nm); inv[")
i=src.index('for n in list(inv):'); src=src[:i].rstrip()+'\nRAW={n:list(nets[n]) for n in inv if n in nets}; SRC=dict(inv)\n'+src[i:]
out=sys.argv[3] if len(sys.argv)>3 else ''
sys.argv=['export.py',vg,'-','']; g={'INVN':{}}; exec(src[:src.index('\npos=[None]*len(cells)')],g)
C=g['cells']; L=[]; J=[]; CT=('CE','RESET','SET','CLEAR','PRESET','CLK','CLKA','CLKB','CEA','CEB','RESETA','RESETB')
full=lambda i:(C[i][2]+'/'+C[i][3]).replace('\\','').strip('/')
drv={n:i for n,ps in g['nets'].items() for i,p in ps if p in g['OUTP']}
for n,ps in g['RAW'].items():
    c=collections.Counter((C[i][1][:4],p.split('[')[0]) for i,p in ps); soft=lambda k,p: k in('LUT1','LUT2','LUT3','LUT4','ALU') and p[0]=='I'; data=sum(v for (k,p),v in c.items() if p not in CT and not soft(k,p))
    q=n
    while q in g['SRC']: q=g['SRC'][q]
    if data>=lo and q in drv: J.append([g['INVN'][n].replace('\\','').strip('/'),full(drv[q]),[full(i) for i,p in ps if p.split('[')[0] not in CT and not soft(C[i][1][:4],p)]])
    L.append((data,len(ps),g['INVN'][n].replace('\\','').strip('/'),dict(c)))
if out: json.dump(J,open(out,'w')); print('inverters to place',len(J)); sys.exit()
L.sort(key=lambda x:-x[0]); print('INV',len(L),'by loads on data pins',sorted(collections.Counter(min(x[0],9) for x in L).items()))
for x in L:
    if x[0]>=lo: print(x[0],x[1],x[2][-80:],x[3])
