# hot_spots.py TB.v : a bench with counters a program (pbase) and instruction: how often it goes, with how many lanes, and how long warps stand before it in cycles in which nothing goes (a cycle shared out among the warps that run)
# hot_spots.py read RUN FRAME.hex [lines] : the list from RUN/log.txt, with the instructions (env SHC: tools/shc)
import sys,os
if sys.argv[1]!='read':
    f=sys.argv[1]; t=open(f,newline='').read().replace('\r',''); S='sys.core[0].sys'; K=S+'.gpu_instance.cores[0].wide.core_instance'
    s='''
    if (1) begin : hot integer pb [0:15]; integer np; integer n [0:16383], ln [0:16383]; longint st [0:16383]; integer i, k, nr, cu; 
    initial begin np = 0; for (i = 0; i < 16384; i = i + 1) begin n[i] = 0; ln[i] = 0; st[i] = 0; end end
    always @(posedge clk) if (!rst) begin
        cu = -1; for (i = 0; i < np; i = i + 1) if (pb[i] == int'(@S.pbase)) cu = i; nr = $countones(@K.running);
        if (cu < 0 && nr > 0 && np < 16) begin pb[np] = int'(@S.pbase); cu = np; np = np + 1; end
        if (cu >= 0) begin
            if (@K.issue_fire) begin k = cu * 1024 + int'(@K.pc[@K.issue_w]); n[k] = n[k] + 1; ln[k] = ln[k] + $countones(@K.am[@K.issue_w]); end
            else for (i = 0; i < 8; i = i + 1) if (@K.running[i]) begin k = cu * 1024 + int'(@K.pc[i]); st[k] = st[k] + longint'(840 / nr); end
        end
    end
    final begin for (k = 0; k < np * 1024; k = k + 1) if (n[k] != 0 || st[k] != 0) $display("HOT %0d %0d %0d %0d %0d", pb[k / 1024], k % 1024, n[k], ln[k], st[k] / 840); end
    end
'''.replace('@S',S).replace('@K',K)
    k=t.index('endmodule\nmodule memarr'); open(f,'w',newline='').write(t[:k]+s+t[k:])
else:
    sys.path.insert(0,os.environ.get('SHC','tools/shc')); import k138
    M={}; x=0
    for w in open(sys.argv[3]).read().split():
        if w[0]=='@': x=int(w[1:],16)
        else: M[x]=int(w,16); x+=1
    H={}
    for l in open(sys.argv[2]+'/log.txt',errors='replace'):
        if l.startswith('HOT '): b,p,n,ln,st=map(int,l.split()[1:]); H.setdefault(b,{})[p]=(n,ln,st)
    for b,P in H.items():
        N=sum(v[0] for v in P.values()); S=sum(v[2] for v in P.values()); q=next((a for a in (b*4,b*256,b) if a in M),None); print(f'\nprogram {b:x} (at {q if q is None else hex(q)}): {N} instructions, {S} cycles without one')
        for p,(n,ln,st) in sorted(P.items()):
            w=M.get(q+2*p,0)|M.get(q+2*p+1,0)<<32; names={i:f'@{i}' for i in range(1024)}; t=None
            if w>>24&255==0x11: t=f"BRV R{w>>18&31}, @{(w>>12&3)<<8|w&255}"
            for v in (w&~15,w,w&~0xF0F):                     # (the wait field)
                try: t=t or k138.decode(v,names)
                except Exception: pass
                if t and '?' in t: t=None
            f=w>>7&31; four=w>>28==6 and (f==17 and w>>16&3==3 or f==18 and w>>26&3==3); t=(t or '?'+hex(w)).replace('LD','LD4' if four else 'LD2' if w>>28==6 and f==17 and w>>17&1 else 'LD',1).replace('ST','ST4' if four else 'ST2' if w>>28==6 and f==18 and w>>27&1 else 'ST',1)
            print(f'{p:4d} {n:6d} {ln/max(1,n):5.1f} {st:6d}  {t}')
