import sys
def ed(f,L):
    t=open(f,newline='').read().replace('\r','')
    for a,b in L: assert t.count(a)==1,(f,t.count(a),a[:70]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed('ddr_ports.sv',[
 ("    assign rpop = rany && half;","    integer nbw = 0, w7 = 0; initial begin if ($value$plusargs(\"NBW=%d\", nbw)) ; if ($value$plusargs(\"W7=%d\", w7)) ; end\n    reg tk; always @(posedge clk) tk <= rst ? 1'b0 : rany && !tk; wire rok_ = rany && (nbw == 0 || tk), hf = half || (w7 != 0 && th[PB-1:0] == PB'(7)); reg [127:0] q2; always @(posedge clk) q2 <= rq0[255:128];\n    assign rpop = rok_ && hf;"),
 ("nl <= rany && !twide;\n        if (rany) begin","nl <= rok_ && !twide;\n        if (rok_) begin"),
 ("else if (half) begin nt[ntw] <= th;","else if (!half) begin nt[ntw] <= th;"),      # (at the first half: at the second it came too late for a slowed way back)
 ("half <= !half; if (half) begin rr","half <= !hf; if (hf) begin rr"),
 ("rdn[th[PB-1:0]] <= half && th[PB]","rdn[th[PB-1:0]] <= hf && th[PB]"),
 ("wire wok = !s1 && croom && wroom;","reg [1:0] whc; always @(posedge clk) whc <= (rst || nbw == 0) ? 2'd0 : s0 ? 2'd3 : whc != 0 ? whc - 2'd1 : 2'd0; wire wok = !s1 && croom && wroom && whc == 2'd0;")])
if len(sys.argv)>1: ed('dcache_dp.sv',[
 ("            if (fw) begin for","            if (fw && tb.dp.ddr.p.w7 != 0) begin for (int i = 0; i < 8; i = i + 1) dm[{qi[hfi], fk[LW-1:3], 3'(i)}] <= i < 4 ? m_rdata[32*(i%4) +: 32] : tb.dp.ddr.p.q2[32*(i%4) +: 32]; fk <= fk + LW'(8); if (&fk[LW-1:3]) begin qf[hfi] <= 1'b1; lr <= nx(lr); end end\n            else if (fw) begin for")])
