# pair_store.py core_pipe_wide.sv dcache_dp.sv, after pair_load.py: ST2 [rs + #k], rt : two words, rt (even) and rt + 1, to an address of 8 bytes (ins[27] of ST). It is in READ for two cycles (the second reads rt + 1);
# the data go to the two banks side by side. For simulation: rt + 1 is taken from the register file's array by name (an integer result of the instruction just before would need one more cycle of waiting)
import sys
def ed(f,l):
    t=open(f,newline='').read().replace('\r','')
    for a,b,n in l:
        assert t.count(a)==n,(t.count(a),a[:140]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed(sys.argv[1],[
("s1_l1 <= SWAP && (|(iss_ao & ib_ldc));","s1_l1 <= SWAP && (|(iss_ao & ib_ldc)); s1_s1 <= |(iss_ao & ib_st2);",1),
("can_issue[w] && !(SWAP && s1_l1)","can_issue[w] && !s1_s1 && !(SWAP && s1_l1)",2),      # (the op goes on after its first READ; the second READ of rt + 1: no instruction is issued in that cycle)
("s1_valid <= 1'b0; s1_l1 <= 1'b0;","s1_valid <= 1'b0; s1_l1 <= 1'b0; s1_s1 <= 1'b0;",2),
("hz(v1 && s1_hw, s1_hf, r1, ib_rt[gw], ib_tf[gw], rt) || hz(v2 && s2_hw, s2_hf, r2, ib_rt[gw], ib_tf[gw], rt)","hz(v1 && s1_hw, s1_hf, r1 | RB'(ib_st2[gw]), ib_rt[gw], ib_tf[gw], rt | RB'(ib_st2[gw])) || hz(v2 && s2_hw, s2_hf, r2 | RB'(ib_st2[gw]), ib_rt[gw], ib_tf[gw], rt | RB'(ib_st2[gw]))",1),
("hz(v1 && s1_hw, s1_hf, r1, n_rt, n_tf, nt) || hz(v2 && s2_hw, s2_hf, r2, n_rt, n_tf, nt) || hz(ib_hw[gw], ib_hf[gw], rd, n_rt, n_tf, nt)","hz(v1 && s1_hw, s1_hf, r1 | n_p, n_rt, n_tf, nt | n_p) || hz(v2 && s2_hw, s2_hf, r2 | n_p, n_rt, n_tf, nt | n_p) || hz(ib_hw[gw], ib_hf[gw], rd | n_p, n_rt, n_tf, nt | n_p)",1),
("wire [IW-1:0] ni = nbuf[gw];","wire [IW-1:0] ni = nbuf[gw]; wire [RB-1:0] n_p = RB'(is_i32(ni) && ni[11:7] == I_ST && ni[27]);",1),
("    wire [WARPS-1:0] ib_ldk, ib_ldc; ","    reg s1_s1; wire [WARPS-1:0] ib_st2; for (genvar w2 = 0; w2 < WARPS; w2 = w2 + 1) begin : ist2 assign ib_st2[w2] = is_i32(ibuf[w2]) && ibuf[w2][11:7] == I_ST && ibuf[w2][27]; end\n    wire [WARPS-1:0] ib_ldk, ib_ldc; ",1),
("wire s2_pr = s2_ld && s2_i && s2_ins[17];","wire s2_pr = s2_i && (s2_ld ? s2_ins[17] : s2_ins[27]); wire [31:0] s2_r2 [T-1:0]; for (gl = 0; gl < T; gl = gl + 1) begin : r2w assign s2_r2[gl] = frf.lane[gl].urf.rf.m[{s2_ins[5], s2_w, ft(s2_ins) | RB'(1)}]; end",1),
("always @(posedge clk) if (qt2[gl]) {q_wd_hi[gl], q_wd[gl], q_addr[gl]} <= o;","always @(posedge clk) if (qt2[gl]) {q_wd_hi[gl], q_wd[gl], q_addr[gl]} <= o;\n                reg [31:0] tb2 [0:NE-1]; reg [31:0] q_w2; always @(posedge clk) begin tb2[fe] <= s2_r2[gl]; if (qt2[gl]) q_w2 <= tb2[req[gl / 4]]; end assign q_wd2[gl] = q_w2; assign nw2[gl] = tb2[req[gl / 4]];",1),
("            wire nx_pr = ","            wire [31:0] nw2 [T-1:0]; wire nx_pr = ",1),
("reg [31:0] mu_o2 [T-1:0];","reg [31:0] mu_o2 [T-1:0]; wire [31:0] q_wd2 [T-1:0];",1),
("|| q_rd[0]))","|| (q_ld && q_rd[0])))",1),
("r_pr <= q_pr;","r_pr <= q_pr && q_ld;",1),
])
raw=open(sys.argv[2],newline='').read().replace('\r',''); i=raw.index('module dcache_bk #('); j=raw.index('endmodule',i); t=raw[i:j]
def r(a,b):
    global t
    assert t.count(a)==1,(t.count(a),a[:120]); t=t.replace(a,b)
EA="n_pq" in t; r("db2 <= (pego ? n_dbl && n_ld : dbl && !(|wv));" if EA else "db2 <= dbl && !(|wv);","db2 <= pego ? n_dbl : dbl;" if EA else "db2 <= dbl;")
# the pair's data: w1 the lane's first word, w2 its second; the even bank gets the one that belongs there
r("wire [33:0] gd [3:0];","wire [33:0] gd [3:0]; wire [31:0] ge [3:0]; wire [3:0] gl_; wire [33:0] pdx [B-1:0]; wire dbx;")
r("wire [33:0] d4 [FG-1:0];","wire [33:0] d4 [FG-1:0]; wire [31:0] e4 [FG-1:0]; wire [FG-1:0] l4;")
C="tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu."
K="{ww[4*g+c], ra[4*g+c][0], wd_hi[4*g+c], wd[4*g+c]};"
r(K,K+(" assign e4[g] = pego ? "+C+"qn.nw2[4*g+c] : "+C+"q_wd2[4*g+c]; assign l4[g] = pego ? n_plq[4*g+c] : plo[4*g+c];" if EA else " assign e4[g] = "+C+"q_wd2[4*g+c]; assign l4[g] = plo[4*g+c];"))
r("    wire [31:0] rd2","    wire [31:0] rd2") if 0 else None
t=t.replace("    wire [1:0] pn [CH-1:0];","    wire [1:0] pn [CH-1:0];",1)
DB="assign dbx = "+("pego ? n_dbl : dbl;" if EA else "dbl;")
r("assign d4[g] = '0; end end","assign d4[g] = '0; assign e4[g] = '0; assign l4[g] = 1'b0; end end")
r("assign gd[c] = d4[pf];","assign gd[c] = d4[pf]; assign ge[c] = e4[pf]; assign gl_[c] = l4[pf];")
r("assign pd[b] = gd[pi[b]];","assign pd[b] = gd[pi[b]]; if (b % 2 == 0) begin : e assign pdx[b] = !dbx ? pd[b] : gl_[pi[b]] ? {pd[b][33:32], ge[pi[b]]} : pd[b]; end else begin : o assign pdx[b] = !dbx ? pd[b] : gl_[pi[b-1]] ? pd[b-1] : {pd[b-1][33:32], ge[pi[b-1]]}; end")
r("d2[i] <= pd[i];","d2[i] <= pdx[i];")
r("sdo = {B{run2}} & sh;","sdo_ = {B{run2}} & sh, sdo = db2 ? {sdo_[2], sdo_[2], sdo_[0], sdo_[0]} : sdo_;")
k=t.index("wire [33:0] pdx [B-1:0]; wire dbx;")+len("wire [33:0] pdx [B-1:0]; wire dbx;"); t=t[:k]+" "+DB+t[k:]
raw=raw[:i]+t+raw[j:]; open(sys.argv[2],'w',newline='').write(raw)
