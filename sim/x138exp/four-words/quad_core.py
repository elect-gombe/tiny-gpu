# quad_core.py FOLDER : LD4 rd, [rs + #k] (LD with ins[17] and ins[16]) and ST4 [rs + #k], rt (ST with ins[27], ins[26]): four words, rd / rt a multiple of 4, from a line's row of 16 bytes of the data cache (one bank).
# The address is a multiple of 16 bytes. Words that an ST4 leaves alone: ins[25], ins[4] = 1: word 3, 2: word 2, 3: words 0 and 3. On top of P2L, P2S, FALL. Its timing is the real one (ports, cycles), nothing by name.
import sys,os,re
# With two banks (two-banks.diff on the source: parameter P2W) a lane's four words take both banks for its cycle.
os.chdir(sys.argv[1])
def ed(f,l):
    t=open(f,newline='').read().replace('\r','')
    for x in l:
        a,b=x[:2]; n=x[2] if len(x)>2 else 1
        assert t.count(a)==n,(f,t.count(a),a[:150]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
P2='parameter P2W' in open('core_pipe_wide.sv').read()
# ports: three words instead of one, two bits of kind instead of one
for f in('gpu.sv','dmem_mb.sv','band_host_system.sv','core_pipe_wide.sv'):
    t=open(f,newline='').read(); k=0
    for a,b in((r'input wire \[31:0\] dm_q2\b','input wire [95:0] dm_q2'),(r'output wire \[31:0\] dm_q2\b','output wire [95:0] dm_q2'),(r'output wire \[31:0\] dm_w2\b','output wire [95:0] dm_w2'),(r'input wire \[31:0\] dm_w2\b','input wire [95:0] dm_w2'),
               (r'output wire dm_p2\b','output wire [3:0] dm_p2'),(r'input wire dm_p2\b','input wire [3:0] dm_p2'),(r'wire \[31:0\] dm_q2, dm_w2;','wire [95:0] dm_q2, dm_w2;'),(r'wire dm_p2;','wire [3:0] dm_p2;'),(r'(wire|reg) \[32\*P2W-1:0\] (dm_q2|dm_w2|o)\b',r'\1 [96*P2W-1:0] \2'),(r'\[\(\(BK == 2\) \? 64 : 32\)-1:0\] (dm_q2|dm_w2)',r'[((BK == 2) ? 192 : 96)-1:0] \1')):
        t,n=re.subn(a,b,t); k+=n
    print(f,k); open(f,'w',newline='').write(t)
ed('dcache_dp.sv',[
("output wire [31:0] q2, output wire [CH-1:0] sl, input wire [31:0] w2i, input wire p2,","output wire [95:0] q2, output wire [CH-1:0] sl, input wire [95:0] w2i, input wire [3:0] p2,",1 if P2 else 2),
("        reg p; reg [31:0] d; always @(posedge clk) if (ld2) begin p <= p2 && w1; d <= w2i; end assign dbl = p;","        reg p; always @(posedge clk) if (ld2) begin p <= p2[0] && w1; qds <= p2[1] && w1; qen <= {4{p2[1] && w1}} & {!p2[2], p2[3:2] != 2'd2, 1'b1, p2[3:2] != 2'd3}; dg[0] <= w2i[31:0]; dg[1] <= w2i[31:0]; dg[2] <= p2[1] ? w2i[63:32] : w2i[31:0]; dg[3] <= p2[1] ? w2i[95:64] : w2i[31:0]; end assign dbl = p;\n        always @(posedge clk) if (qds && v2 && a2[0][2:0] != 3'd0 && !(&a2[0][2:0] === 1'bx)) $display(\"SB_ERROR t=%0t dcache: ST4 at %h\", $time, a2[0]);"),
("assign st2w[0] = (p && a2[0][1]) ? d : std; assign st2w[1] = (p && !a2[0][1]) ? d : std;","assign st2w[0] = (p && a2[0][1]) ? dg[0] : std; assign st2w[1] = (p && !a2[0][1]) ? dg[1] : std; assign st2w[2] = (p && (qds || a2[0][1])) ? dg[2] : std; assign st2w[3] = (p && !a2[0][1]) ? dg[3] : std;"),
("assign st2w[0] = std; assign st2w[1] = std; end","assign st2w[0] = std; assign st2w[1] = std; assign st2w[2] = std; assign st2w[3] = std; end"),
("    wire dbl; wire [31:0] st2w [1:0];","    // an ST4's words stand in order (its address is a multiple of 16 bytes): word g - 1 of w2i goes to block RAM g; qen: the words that it stores\n    reg qds; reg [3:0] qen; reg [31:0] dg [3:0];\n    wire dbl; wire [31:0] st2w [3:0];"),
("st2w[g % 2]; wire me = fw ||","st2w[g % 4]; wire me = fw || qen[g] || (!qds && ("),
("(IX+LW)'(aa % B) == (IX+LW)'(g ^ 1));","(IX+LW)'(aa % B) == (IX+LW)'(g ^ 1))));"),
("((2*B)'({e2 || a2[0][0], e2 || !a2[0][0]}) << {mo, 1'b0}) | (dbl ? (2*B)'(4'hf) << {mo[RK-1:1], 2'b00} : '0) : '0;","{{2{qen[3]}}, {2{qen[2]}}, {2{qen[1]}}, {2{qen[0]}}} | ({(2*B){!qds}} & (((2*B)'({e2 || a2[0][0], e2 || !a2[0][0]}) << {mo, 1'b0}) | (dbl ? (2*B)'(4'hf) << {mo[RK-1:1], 2'b00} : '0))) : '0;"),
("begin : two reg [31:0] r; always @(posedge clk) r <= qo; assign q2 = r; end","begin : two reg [95:0] r; always @(posedge clk) r <= {q[0][3], q[0][2], qo}; assign q2 = r; end"),
])
if P2: ed('dcache_dp.sv',[
("output wire [((BK == 2) ? 64 : 32)-1:0] q2, output wire [CH-1:0] qs, output wire [((BK == 2) ? 2 : 1)*CH-1:0] sl, input wire [((BK == 2) ? 64 : 32)-1:0] w2i, input wire p2,","output wire [((BK == 2) ? 192 : 96)-1:0] q2, output wire [CH-1:0] qs, output wire [((BK == 2) ? 2 : 1)*CH-1:0] sl, input wire [((BK == 2) ? 192 : 96)-1:0] w2i, input wire [3:0] p2,"),
("output wire [63:0] q2, output wire [CH-1:0] qs, output wire [2*CH-1:0] sl, input wire [63:0] w2i, input wire p2,","output wire [191:0] q2, output wire [CH-1:0] qs, output wire [2*CH-1:0] sl, input wire [191:0] w2i, input wire [3:0] p2,"),
("assign any[g] = !la && (|fa);","assign any[g] = !la && (|fa) && !(p2[1] && g == 1 && any[0]);"),
("ld2 = !v2 || go; wire [MA:0] n2 [1:0];","ld2 = !v2 || go; wire [MA:0] n2 [1:0], n2r [1:0];      // (four words: both banks get the lane's address)"),
("        assign n2[g] = {(f ?","        assign n2[g] = p2[1] ? n2r[sp[sr][1]] : n2r[g]; assign n2r[g] = {(f ?"),
("    wire dbl; wire [31:0] dx [1:0];","    wire dbl; wire [31:0] dx [1:0]; reg qds; wire [95:0] qdw; wire hxq = ^(am[IX+LW:1] & HX); reg [1:0] qk; wire [3:0] qen = {!qk[0], qk != 2'd2, 1'b1, qk != 2'd3};"),
("reg p; reg [63:0] d; always @(posedge clk) if (ld2) begin p <= p2 && w1; d <= w2i; end assign dbl = p; assign dx[0] = d[31:0], dx[1] = d[63:32]; end","reg p; reg [191:0] d; always @(posedge clk) if (ld2) begin p <= p2[0] && w1; qds <= p2[1] && w1; qk <= p2[3:2]; d <= w2i; end assign dbl = p; assign dx[0] = d[31:0], dx[1] = d[127:96]; assign qdw = d[96*mp +: 96]; end"),
("m_rdata[32*g +: 32], wdt = me ? {e2[K] ? h2[K] : d2[K], d2[K]} : dx[K];","m_rdata[32*g +: 32]; wire [1:0] qn = {1'(K) ^ hxq, 1'(g % 2)}; wire [31:0] wdt = qds ? (qn == 2'd0 ? {h2[mp], d2[mp]} : qdw[32*(qn - 2'd1) +: 32]) : me ? {e2[K] ? h2[K] : d2[K], d2[K]} : dx[K];"),
("wire [1:0] w = {2{sdo[K]}} & (me ?","wire [1:0] w = qds ? {2{sdo[mp] && qen[qn]}} : {2{sdo[K]}} & (me ?"),
("wire mwe = sdo[g] || wcl || (st == S_CLR && cf); wire [RI-1:0] mwa = sdo[g] ? ar","wire sdg = qds ? sdo[mp] : sdo[g], qh = 1'(g) ^ hxq; wire mwe = sdg || wcl || (st == S_CLR && cf); wire [RI-1:0] mwa = sdg ? ar"),
("wire [3:0] mwd = sdo[g] ? (mh ? mqd : mbv ? mby : maq) | (a2[g][1]","wire [3:0] mwd = sdg ? (mh ? mqd : mbv ? mby : maq) | (qds ? {{2{qen[{qh, 1'b1}]}}, {2{qen[{qh, 1'b0}]}}} : a2[g][1]"),
("begin : two reg [63:0] r; reg [CH-1:0] s; always @(posedge clk) begin r <= {q[0][2 + 32'(!r3[1])], q[0][32'(!r3[0])]}; s <= s3; end","begin : two reg [191:0] r; reg [CH-1:0] s; always @(posedge clk) begin r <= {q[0][1], q[0][0], q[0][2 + 32'(!r3[1])], q[0][3], q[0][2], q[0][32'(!r3[0])]}; s <= s3; end"),
])
S='core_pipe_wide.sv'
ed(S,[
# READ: four cycles for an ST4
("wire s1_b = (P2S != 0) ? s1_bk : s1_l1;","reg s1_c1, s1_c2; wire s1_q4 = s1_sq[0] && s1_ins[26]; wire s1_b = (P2S != 0) ? s1_bk : s1_l1;"),
("if (s1_sq[(4*q) / (T + 1)]) r2[0] <= 1'b1; else r2","if (s1_sq[(4*q) / (T + 1)] || s1_c1 || s1_c2) r2[1:0] <= r2[1:0] + 2'd1; else r2"),
("    always @(posedge clk) s1_sq <= {2{(P2S != 0) && !rst_q && (|(iss_oh & ib_st2))}};","    always @(posedge clk) begin s1_sq <= {2{(P2S != 0) && !rst_q && (|(iss_oh & ib_st2))}}; s1_c1 <= !rst_q && (P2S != 0) && s1_q4; s1_c2 <= !rst_q && s1_c1; end      // (s1_q4, s1_c1, s1_c2: an ST4's registers 1, 2, 3)"),
("s1_bk <= |(iss_ao & (ib_ldc | ib_st2));","s1_bk <= (|(iss_ao & (ib_ldc | ib_st2))) || ((P2S != 0) && (s1_q4 || s1_c1));"),
(".ra2_early((P2S != 0 && s1_sq[0]) ? rqu2[gl / 2] | (AB+1)'(1) :",".ra2_early((P2S != 0 && (s1_sq[0] || s1_c1 || s1_c2)) ? {rqu2[gl / 2][AB:2], rqu2[gl / 2][1:0] + 2'd1} :"),
("    wire [WARPS-1:0] ib_st2;\n","    wire [WARPS-1:0] ib_st2, ib_st4; for (genvar w4 = 0; w4 < WARPS; w4 = w4 + 1) begin : ist4 assign ib_st4[w4] = ib_st2[w4] && ibuf[w4][26]; end\n"),
("hz(v1 && s1_hw, s1_hf, r1 | RB'(ib_st2[gw]), ib_rt[gw], ib_tf[gw], rt | RB'(ib_st2[gw]))","hz(v1 && s1_hw, s1_hf, r1 | RB'({ib_st4[gw], ib_st2[gw]}), ib_rt[gw], ib_tf[gw], rt | RB'({ib_st4[gw], ib_st2[gw]}))"),
("hz(v2 && s2_hw, s2_hf, r2, ib_rt[gw], ib_tf[gw], rt) || (ib_nz[gw] && ((v1 && s1_cmp) || (v2 && s2_cmp)));\n                    wire c_wt","hz(v2 && s2_hw, s2_hf, r2, ib_rt[gw], ib_tf[gw], rt) || (ib_nz[gw] && ((v1 && s1_cmp) || (v2 && s2_cmp)));\n                    wire c_wt"),
# the unit
("        reg q_pr; wire [RG-1:0] r_prq, r_ph; wire r_pr = r_prq[0]; reg [31:0] mu_o2 [T-1:0];","        reg q_pr, q_p4; wire [RG-1:0] r_prq, r_ph; wire r_pr = r_prq[0]; reg [95:0] mu_o4 [T-1:0]; wire [31:0] mu_o2 [T-1:0]; reg [1:0] r_pn; for (gl = 0; gl < T; gl = gl + 1) begin : o4 assign mu_o2[gl] = mu_o4[gl][31:0]; end wire s2_p4 = s2_pr && (s2_ld ? s2_ins[16] : s2_ins[26]);"),
("if (an2[l]) mu_o2[l] <= (P2W == 2 && dm_qs[l]) ? dm_q2[32*P2W-1 -: 32] : dm_q2[31:0];","if (an2[l]) mu_o4[l] <= (P2W == 2 && dm_qs[l]) ? dm_q2[96*P2W-1 -: 96] : dm_q2[95:0]; else if (o4s) mu_o4[l][63:0] <= mu_o4[l][95:32];") if P2 else ("if (an2[l]) mu_o2[l] <= dm_q2;","if (an2[l]) mu_o4[l] <= dm_q2; else if (o4s) mu_o4[l][63:0] <= mu_o4[l][95:32];"),
("begin r_rd[0] <= 1'b1; r_lq <= r_ll; end","begin r_rd[1:0] <= r_rd[1:0] + 2'd1; r_lq <= r_ll && (!r_p4 || r_pn == 2'd2); end"),
("begin pr <= {RG{q_pr && q_ld}}; ph2 <= '0; end\n","begin pr <= {RG{q_pr && q_ld}}; ph2 <= '0; r_pn <= 2'd0; r_p4 <= q_p4; end\n"),
("else if (mem_take[mu_w] && pr[0]) begin pr <= '0; ph2 <= '1; end","else if (mem_take[mu_w] && pr[0]) begin if (!r_p4 || r_pn == 2'd2) pr <= '0; ph2 <= '1; r_pn <= r_pn + 2'd1; end"),
("            assign dm_p2 = (P2S != 0) && q_pr && !q_ld;","            reg r_p4; reg [1:0] q_sk, pf_sk [1:0], sl_sk [NS-1:0]; wire [1:0] s2_sk = {s2_ins[25], s2_ins[4]}; assign dm_p2 = {(q_ld || !q_p4) ? 2'd0 : q_sk, (P2S != 0) && q_p4, (P2S != 0) && q_pr && !q_ld}; reg [1:0] pf_p4; reg [NS-1:0] sl_p4;"),
("wire [31:0] w2 [T-1:0]; reg [96*P2W-1:0] o;","wire [95:0] w2 [T-1:0]; reg [96*P2W-1:0] o; reg [EB-1:0] fe2, fe3; always @(posedge clk) begin fe2 <= fe1; fe3 <= fe2; end") if P2 else ("wire [31:0] w2 [T-1:0]; reg [31:0] o;","wire [95:0] w2 [T-1:0]; reg [95:0] o; reg [EB-1:0] fe2, fe3; always @(posedge clk) begin fe2 <= fe1; fe3 <= fe2; end"),
("always @(posedge clk) t2[fe1] <= {s2_rt_hi[gl], s2_rt[gl]}; assign w2[gl] = t2[qe4[gl / 4]]; end","reg [31:0] t3 [0:NE-1], t4 [0:NE-1]; always @(posedge clk) begin t2[fe1] <= {s2_rt_hi[gl], s2_rt[gl]}; t3[fe2] <= {s2_rt_hi[gl], s2_rt[gl]}; t4[fe3] <= {s2_rt_hi[gl], s2_rt[gl]}; end assign w2[gl] = {t4[qe4[gl / 4]], t3[qe4[gl / 4]], t2[qe4[gl / 4]]}; end") if P2 else ("always @(posedge clk) t2[fe1] <= {s2_rt_hi[gl], s2_rt[gl]}; assign w2[gl] = t2[qe4[gl / 4]] & {32{dm_sl[gl]}}; end","reg [31:0] t3 [0:NE-1], t4 [0:NE-1]; always @(posedge clk) begin t2[fe1] <= {s2_rt_hi[gl], s2_rt[gl]}; t3[fe2] <= {s2_rt_hi[gl], s2_rt[gl]}; t4[fe3] <= {s2_rt_hi[gl], s2_rt[gl]}; end assign w2[gl] = {t4[qe4[gl / 4]], t3[qe4[gl / 4]], t2[qe4[gl / 4]]} & {96{dm_sl[gl]}}; end"),
("reg [T-1:0] an2; always @(posedge clk) an2 <=","reg [T-1:0] an2; wire o4s = mem_take[mu_w] && r_prq[0] && r_pn != 2'd0; always @(posedge clk) if (!rst_q && o4s && (|an2)) $display(\"SB_ERROR t=%0t LSU: a word comes while the others move\", $time);      // (o4s: the next word moves to the front)\n                always @(posedge clk) an2 <="),
# an ST4's words come in over four cycles: it does not go on before the last is in its row
("            wire p_go = pn != 2'd0 && !pblk,","            reg [1:0] p4h [1:0]; always @(posedge clk) for (int h = 0; h < 2; h = h + 1) p4h[h] <= {p4h[h][0], !rst_q && s2_m && s2_p4 && !s2_ld && pt == h[0]}; wire p_go = pn != 2'd0 && !pblk && p4h[ph] == 2'd0,"),
("if (s2_en[l] && s2_a[l][0] && (s2_ld","if (s2_en[l] && s2_a[l][0] && !(s2_p4 && !s2_ld) && (s2_ld"),
("q_pr <= srdy ? sl_pr[sri] : pf_pr[ph];","q_pr <= srdy ? sl_pr[sri] : pf_pr[ph]; q_p4 <= srdy ? sl_p4[sri] : pf_p4[ph]; q_sk <= srdy ? sl_sk[sri] : pf_sk[ph];"),
("sl_pr[s] <= q_pr;","sl_pr[s] <= q_pr; sl_p4[s] <= q_p4; sl_sk[s] <= q_sk;"),("pf_pr[pt] <= s2_pr;","pf_pr[pt] <= s2_pr; pf_p4[pt] <= s2_p4; pf_sk[pt] <= s2_sk;"),
("q_rd[0]) $display(\"SB_ERROR t=%0t LD2: an odd register\", $time);","(q_rd[0] || (q_p4 && q_rd[1]))) $display(\"SB_ERROR t=%0t LD2: an odd register\", $time);\n            always @(posedge clk) if (!rst_q && s2_m && s2_p4) for (int l = 0; l < T; l = l + 1) if (s2_en[l] && s2_a[l][2:0] != 3'd0) $display(\"SB_ERROR t=%0t pc %0d: LD4 / ST4 at %h\", $time, s2_pc, s2_a[l]);"),
])
if P2: ed(S,[("o[32*p +: 32] = o[32*p +: 32] | (w2[l] & {32{dm_sl[p * T + l]}})","o[96*p +: 96] = o[96*p +: 96] | (w2[l] & {96{dm_sl[p * T + l]}})")])
