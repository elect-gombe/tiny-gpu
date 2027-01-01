# core_pipe_wide.sv, fpu32r.sv: MOD565 rd, rs, rt (mode 5), HADD565 rd, rs, rt (mode 6); the channels come in where UP565 has them
def ed(f,L):
    t=open(f,newline='').read().replace('\r','')
    for a,b in L: assert t.count(a)==1,(f,t.count(a),a[:80]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed('core_pipe_wide.sv',[
 ("px_two = i[38:35] == 4'b0010;","px_two = i[38:35] == 4'b0010 || i[38:35] == 4'b0101 || i[38:35] == 4'b0110;"),
 ("o <= {ve && me == 3'd3, ve &&","o <= {ve && (me == 3'd3 || me == 3'd5 || me == 3'd6), ve &&")])
ed('fpu32r.sv',[
 ("wire l = !n[2] && !n[0], u = n[2], s = n[3];","wire l = !n[2] && !n[0], u = n[2], s = n[3], mo = n[0], ha = n[1]; wire [11:0] c2;      // (mo, ha: where u) MOD565 a * (b + 1) >> 5, 6, 5; HADD565 a + b[12:8], [12:7], [12:8], held at the top\n   "),
 ("assign c0 = l ? {3'd0, g} : u ? 12'd527 : 12'd249, c1 = l ? {3'd0, g} : u ? 12'd259 : 12'd253, d = l ? {3'd0, f} : 12'd1;",
  "assign c0 = l ? {3'd0, g} : !u ? 12'd249 : mo ? {3'd0, b[4:0], 4'd0} : ha ? 12'd512 : 12'd527, c2 = l ? {3'd0, g} : !u ? 12'd249 : mo ? {3'd0, b[15:11], 4'd0} : ha ? 12'd512 : 12'd527, c1 = l ? {3'd0, g} : !u ? 12'd253 : mo ? {4'd0, b[10:5], 2'd0} : ha ? 12'd256 : 12'd259, d = l ? {3'd0, f} : u && ha ? 12'd256 : u && mo ? 12'd16 : 12'd1;"),
 ("assign a1[k] = l ?","assign a1[k] = u && mo ? (k == 1 ? {6'd0, a[10:5]} : {5'd0, a0[k][6:0]}) - 12'd8 : u && ha ? (k == 1 ? {4'd0, b[12:7], 2'd0} : {4'd0, b[12:8], 3'd0}) : l ?"),
 (".B0(k == 1 ? c1 : c0), .A1(a1[k])",".B0(k == 1 ? c1 : k == 2 ? c2 : c0), .A1(a1[k])"),
 ("q0 <= k == 1 ? c1 : c0;","q0 <= k == 1 ? c1 : k == 2 ? c2 : c0;"),
 ("| ({r[2][15:11], r[1][15:10], r[0][15:11]} & {16{o[1]}});","| ({r[2][15:11] | {5{r[2][16]}}, r[1][15:10] | {6{r[1][16]}}, r[0][15:11] | {5{r[0][16]}}} & {16{o[1]}});")])
