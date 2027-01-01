# dangling.py NET.vg [..] : inputs of LUTs, registers, adders, memories and multipliers that nothing drives. Gowin stops on these (PA2126), after it has read the netlist. Encrypted blocks are not looked at
import re,sys
OUT={'F','O','Q','DO','DOA','DOB','SUM','COUT','DOUT','CASO','SO','V','G'}; PRIM=re.compile(r'(LUT\d|MUX2\w*|DFF\w*|DL\w*|ALU|INV|SDPB|SDPX9B|DPB|DPX9B|SP|SPX9|pROM\w*|RAM16\w+|ROM16)$')
def bits(e):
    r=[]
    for x in re.split(r',',e.replace('{','').replace('}','')):
        x=x.strip(); m=re.match(r'(.*?)\s*\[(\d+):(\d+)\]$',x)
        if m: a,b=int(m[2]),int(m[3]); r+=[m[1].strip()+'[%d]'%k for k in range(min(a,b),max(a,b)+1)]
        elif x: r.append(re.sub(r'\s+','',x))
    return r
bad=0
for f in sys.argv[1:]:
    s=open(f,errors='replace').read().replace('\r\n','\n'); n=0
    for m in re.finditer(r'(?ms)^module (\S+).*?^endmodule',s):
        t=m[0]
        if 'pragma protect' in t: continue
        ok={'VCC','GND'}; want=[]
        for d in re.finditer(r'(?m)^\s*(?:input|inout)\s+(?:\[(\d+):(\d+)\]\s*)?([^;]+);',t):
            for q in d[3].split(','):
                q=re.sub(r'\s+','',q); ok.add(q)
                if d[1]: ok.update(q+'[%d]'%k for k in range(min(int(d[1]),int(d[2])),max(int(d[1]),int(d[2]))+1))
        for a in re.finditer(r'(?m)^\s*assign\s+(.*?)=',t): ok.update(bits(a[1]))
        for k,i,p in re.findall(r'(?ms)^  (\w+) (\\\S+ |[\w]+)\s*\(\n(.*?)^\s*\)\s*;',t):
            prim=PRIM.match(k)
            for a,b in re.findall(r'(?s)\.(\w+|\\\S+ )\s*\(((?:\\\S+ |[^()])*)\)',p):
                if prim and a not in OUT: want+=[(k,i.strip(),a,q) for q in bits(b)]
                else: ok.update(bits(b))
        for w in want:
            if w[3] not in ok and "'" not in w[3]:
                n+=1
                if n<=6: print('nothing drives',m[1],*w)
    print(f.replace('\\','/').split('/')[-2],'inputs without a driver:',n); bad+=n
sys.exit(bad>0)
