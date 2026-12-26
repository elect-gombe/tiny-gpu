# light.py PRIMS.v OUT.v: Gowin's cell models with the many simple ones written shortly (same function, no delays, no procedural assign), so that Verilator can take a whole netlist
import re,sys
t=open(sys.argv[1]).read(); M={}
def rep(n,b):
    global t
    t,k=re.subn(r'(?ms)^module\s+'+n+r'\b.*?^endmodule',lambda m:b,t); return k
for n in (1,2,3,4):
    I=['I%d'%i for i in range(n)]; rep('LUT%d'%n,f"module LUT{n} (output F, {', '.join('input '+i for i in I)});\nparameter INIT = {1<<n}'h0; wire [{(1<<n)-1}:0] t = INIT; assign F = t[{{{', '.join(reversed(I))}}}];\nendmodule")
for k in (5,6,7,8): rep('MUX2_LUT%d'%k,f"module MUX2_LUT{k} (output O, input I0, input I1, input S0); assign O = S0 ? I1 : I0; endmodule")
seen=[]
for n in set(re.findall(r'(?m)^module\s+(DFF\w*)',t)):
    s=n[3:]; assert re.fullmatch(r'(R|S|P|C)?E?',s),n; r=s[0] if s and s[0] in 'RSPC' else ''; e=s.endswith('E'); pin={'R':'RESET','S':'SET','P':'PRESET','C':'CLEAR','':''}[r]; v="1'b1" if r in('S','P') and r else "1'b0"
    body=("if (CE) " if e else '')+"Q <= D;"
    if r: body=f"if ({pin}) Q <= {v}; else {body}"
    rep(n,f"module {n} (output reg Q, input D, input CLK{', input CE' if e else ''}{', input '+pin if r else ''});\nparameter INIT = {v}; initial Q = INIT;\nalways @(posedge CLK{' or posedge '+pin if r in('P','C') and r else ''}) {body}\nendmodule"); seen.append(n)
rep('ALU',"""module ALU (output SUM, output COUT, input I0, input I1, input I3, input CIN);
parameter ALU_MODE = 0;
wire S = ALU_MODE == 0 ? I0 ^ I1 : (ALU_MODE == 1 || ALU_MODE == 3 || ALU_MODE == 4) ? I0 ^ ~I1 : ALU_MODE == 2 ? (I3 ? I0 ^ I1 : I0 ^ ~I1) : ALU_MODE == 5 ? ~I0 ^ I1 : ALU_MODE == 6 ? I0 : ALU_MODE == 7 ? ~I0 : ALU_MODE == 8 ? (I3 ? I0 : ~I0) : I0 & I1;
wire C = (ALU_MODE == 3 || ALU_MODE == 7) ? 1'b1 : ALU_MODE == 5 ? I1 : ALU_MODE == 6 ? 1'b0 : ALU_MODE == 9 ? I0 & I1 : I0;
assign SUM = S ^ CIN; assign COUT = S ? CIN : C;
endmodule""")
rep('IOBUF',"module IOBUF (output O, inout IO, input I, input OEN); assign O = IO; assign IO = OEN ? 1'bz : I; endmodule")
# COLLIDE=1: a block RAM's word read on one port in the cycle in which the other writes it comes out inverted (the chip promises nothing there; Gowin's model gives the old one). 2: only counted; 3: the new word (ports of the same width)
import os
if os.environ.get('COLLIDE','0')!='0':
    X='1' if os.environ['COLLIDE']=='1' else '0'
    NEW=os.environ['COLLIDE']=='3'
    def port(b,q,m,w,hit,new):             # the synchronous read of port q
        s,k=re.subn(r'(%s_sync\[[^\]]*\]\s*<=\s*%s\[[^\]]*\]);(?!\s*if\(bit_width)(?=\s*end)'%(q,m),lambda x:'begin '+(x[1].replace(m+'[','(%s) ? %s['%(hit,new) + '%s-1:0] : '%w + m+'[',1) if NEW else x[1]+' ^ {%s{%s && 1\'b%s}}'%(w,hit,X))+'; if (%s) hits = hits + 1; end'%hit,b); assert k>=1,(q,k); return s
    over="(addr_a / (BIT_WIDTH_0 > BIT_WIDTH_1 ? BIT_WIDTH_0 : BIT_WIDTH_1)) == (addr_b / (BIT_WIDTH_0 > BIT_WIDTH_1 ? BIT_WIDTH_0 : BIT_WIDTH_1))"
    for n in ('SDPB','SDPX9B','DPB'):
        m=re.search(r'(?ms)^module\s+'+n+r'\b.*?^endmodule',t)
        if not m: continue
        b=m[0]
        if n=='DPB': b=port(port(b,'bpa_reg','mem_a','BIT_WIDTH_0',f'(pceb && WREB && {over})','DIB'),'bpb_reg','mem_b','BIT_WIDTH_1',f'(pcea && WREA && {over})','DIA')
        else: b=port(b,'bp_reg','mem_b','BIT_WIDTH_1',f'(pcea && {over})','DI')
        b=re.sub(r'endmodule$','integer hits = 0; final if (hits != 0) $display("COLLISIONS %0d in %m", hits);\nendmodule',b); t=t[:m.start()]+b+t[m.end():]
open(sys.argv[2],'w').write(t); print(sorted(seen))
