# uncopy.py OLD.vg NEW.vg : proof that NEW is OLD with copied drivers: takes every kc.. cell of NEW, checks that it is the same kind with the same settings and the same inputs as the cell it copies (after all copies
# are folded back), folds it back and compares every line of every module with OLD. Written apart from clone.py; knows nothing of its list.
import re,sys,collections
PRE=sys.argv[3] if len(sys.argv)>3 else 'kc'
def read(f):
    t=open(f,newline='').read().replace('\r',''); M={}; order=[]
    parts=re.split(r'(?m)^(?=module )',t); head=parts[0]
    for p in parts[1:]:
        n=re.match(r'module (\\\S+|\w+)',p)[1]; assert n not in M,n; M[n]=p; order.append(n)
    return head,M
ho,A=read(sys.argv[1]); hn,B=read(sys.argv[2]); assert ho==hn,'the head differs'
CELL=re.compile(r'(?m)^  (\w+) ('+PRE+r'\d+_\w+) \(\n((?:    \..*\n)+?)\);\n((?:defparam \2\..*\n)*)'); total=0
inv=lambda s:re.sub(r'\s+',' ',s)
for n,b in list(B.items()):
    if n in A or not re.search(r'_'+PRE+r'\d+$',n): continue
    o=re.sub(r'_'+PRE+r'\d+$','',n); assert o in A and inv(b.replace(n,o))==inv(A[o]),('copied module differs',n)
extra=set(B)-set(A); assert all(re.search(r'_'+PRE+r'\d+$',x) for x in extra) and not set(A)-set(B)
for n,a in A.items():
    b=B[n]
    if a==b: continue
    wires=re.findall(r'(?m)^wire ('+PRE+r'\d+_\w+);\n',b); b=re.sub(r'(?m)^wire '+PRE+r'\d+_\w+;\n','',b); C=CELL.findall(b); b=CELL.sub('',b)
    cells=collections.defaultdict(list)   # output net -> cell of OLD
    for t,i,p,d in re.findall(r'(?m)^  (\w+) (\\\S+ |\w+) *\(\n((?:    \..*\n)+?)\);\n((?:defparam .*\n)*)',a):
        for q,x in re.findall(r'(?m)^    \.(\\\S+ |\w+)\((.*?)\)\s*,?\s*$',p): cells[x.strip()].append((t,i.strip(),p,d,q.strip()))
    # which net does each copy stand for? the one the folded text needs: read from the lines that differ
    la,lb=a.split('\n'),b.split('\n'); assert len(la)==len(lb),('lines',n,len(la),len(lb)); back={}
    for x,y in zip(la,lb):
        if x==y: continue
        p,q=re.match(r'^(\s*\.(?:\\\S+ |\w+)\s*\()(.*)(\)\s*,?\s*)$',x),re.match(r'^(\s*\.(?:\\\S+ |\w+)\s*\()(.*)(\)\s*,?\s*)$',y); assert p and q and p[1]==q[1] and p[3]==q[3] and q[2] in wires,('a line differs',n,x,y)
        assert back.setdefault(q[2],p[2].strip())==p[2].strip(),('one copy for two nets',q[2])
    assert len(C)==len(wires)==len(set(wires)) and set(back)==set(wires),('copies and wires',n,len(C),len(wires),len(back))
    for t,i,p,d in C:
        q=re.findall(r'(?m)^    \.(\\\S+ |\w+)\((.*?)\)\s*,?\s*$',p); o=[(k.strip(),x.strip()) for k,x in q]; out=[(k,x) for k,x in o if x in wires and k.strip() in [c[4] for c in cells[back[x]]] and any(c[0]==re.sub(r'_'+PRE+r'\d+$','',t) for c in cells[back[x]])]
        ok=False
        for k,x in out:
            for c in cells[back[x]]:
                want=[(u.strip(),v.strip()) for u,v in re.findall(r'(?m)^    \.(\\\S+ |\w+)\((.*?)\)\s*,?\s*$',c[2])]; mine=[(u,back.get(v,v)) for u,v in o]
                dp=lambda s:sorted(re.sub(r'^defparam (\\\S+ |\w+) *\.','',z) for z in s.split('\n') if z)
                if c[0]==re.sub(r'_'+PRE+r'\d+$','',t) and want==mine and dp(d)==dp(c[3]) and (re.match(r'(LUT\d|DFF\w*)$',c[0]) is None or c[4] in('F','Q')): ok=True
        assert ok,('not a true copy',n,i); total+=1
print('SAME: folding back',total,'copies gives the old circuit, line by line, in all',len(A),'modules')
