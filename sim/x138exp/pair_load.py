# pair_load.py core_pipe_wide.sv dcache_dp.sv : LD2 rd, [rs + #k] : two words, rd (even) and rd + 1, from an address of 8 bytes (ins[17] of LD; the data cache with four banks, BK = 4).
# The cache: the chosen lane's address goes to two banks side by side (the same row of both block RAMs, one tag), so two lanes' pairs a cycle. The core: a second result register a lane,
# written through the same port a cycle after the first. For simulation: the second word and "it is a pair" go between core and cache by name, not through ports
import sys
def ed(f,l):
    t=open(f,newline='').read().replace('\r','')
    for a,b in l:
        assert t.count(a)==1,(t.count(a),a[:140]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed(sys.argv[1],[
("(ins[31:28] == OP_STR && ins[4]) || (is_i32(ins) && ins[5]));","(ins[31:28] == OP_STR && ins[4]) || (ins[31:28] == 4'd0 && ins[11:9] == 3'd5 && !ins[12] && ins[5]) || (is_i32(ins) && ins[5]));      // (MIN16, MAX16: rt may be an F register)"),
("        wire s2_ld = s2_ldq;\n","        wire s2_ld = s2_ldq; wire s2_pr = s2_ld && s2_i && s2_ins[17]; reg q_pr, r_pr, r_ph; wire r_p1 = r_pr && !r_ph; reg [31:0] mu_o2 [T-1:0]; wire [31:0] ld2w [T-1:0]; for (gl = 0; gl < T; gl = gl + 1) begin : l2w assign ld2w[gl] = tb.sys.core[0].sys.dmem.cache.b4.c.rd2[gl]; end     // a pair; r_ph: its second word goes to the registers\n"),
("!r_v || !r_ld || !(iwl || (RASTER && tr_v2[0])) :","!r_v || !r_ld || !(iwl || r_p1 || (RASTER && tr_v2[0])) :"),
("!rvq[q] || !rldq[q] || !(iwlq[q] || (RASTER && tr_v2[q])) :","!rvq[q] || !rldq[q] || !(iwlq[q] || r_p1 || (RASTER && tr_v2[q])) :"),
("r_ok != (!r_v || mem_take[mu_w]))","r_ok != (!r_v || (mem_take[mu_w] && !r_p1)))"),
("reg [1:0] pf_two, pf_f, pf_ld; reg [EB-1:0] pf_e [1:0];","reg [1:0] pf_two, pf_f, pf_ld, pf_pr; reg [EB-1:0] pf_e [1:0]; reg [NS-1:0] sl_pr;"),
("r_nq <= q_park ? ~(q_done & q_ten) : ~q_ten; end\n                else if (mem_take[mu_w]) begin r_v <= 1'b0; rvq <= '0; end","r_nq <= q_park ? ~(q_done & q_ten) : ~q_ten; r_pr <= q_pr; r_ph <= 1'b0; end\n                else if (mem_take[mu_w]) begin if (r_p1) r_ph <= 1'b1; else begin r_v <= 1'b0; rvq <= '0; end end"),
("mu_out[l] <= data_mem_read_data[l]; mu_out_hi[l] <= data_mem_read_data_hi[l]; end\n                    if (q_ans[l]) begin q_en[l] <= 1'b0; q_done","mu_out[l] <= data_mem_read_data[l]; mu_out_hi[l] <= data_mem_read_data_hi[l]; mu_o2[l] <= ld2w[l]; end\n                    if (q_ans[l]) begin q_en[l] <= 1'b0; q_done"),
("q_f <= srdy ? sl_f[sri] : pf_f[ph]; q_e <= re;","q_f <= srdy ? sl_f[sri] : pf_f[ph]; q_pr <= srdy ? sl_pr[sri] : pf_pr[ph]; q_e <= re;"),
("sl_f[s] <= q_f; sl_ld[s] <= q_ld; end","sl_f[s] <= q_f; sl_ld[s] <= q_ld; sl_pr[s] <= q_pr; end"),
("pf_ld[pt] <= s2_ld; pf_en[pt] <= s2_en;","pf_ld[pt] <= s2_ld; pf_pr[pt] <= s2_pr; pf_en[pt] <= s2_en;"),
("assign ml_rd[gw] = r_rd; assign ml_ldl[gw] = r_ld && r_l; assign ml_l[gw] = r_l;","assign ml_rd[gw] = r_rd | RB'(r_ph); assign ml_ldl[gw] = r_ld && r_l && !r_p1; assign ml_l[gw] = r_l && !r_p1;"),
("assign lsu_out[gw * T + gl] = mu_out[gl];","assign lsu_out[gw * T + gl] = r_ph ? mu_o2[gl][15:0] : mu_out[gl];"),
("assign lsu_out_hi[gl] = mu_out_hi[gl];","assign lsu_out_hi[gl] = r_ph ? mu_o2[gl][31:16] : mu_out_hi[gl];"),
("mmw = sb_mc[gw] != SCW'(LKW && mem_take[gw]),","mmw = sb_mc[gw] != SCW'(LKW && mem_take[gw] && ml_l[gw]),"),
("            wire tks = q_free","            wire nx_pr = srdy ? sl_pr[sri] : pf_pr[ph]; wire tks = q_free"),
("            always @(posedge clk) if (!rst_q && pkq &&","            always @(posedge clk) if (!rst_q && q_v && q_pr) for (int l = 0; l < T; l = l + 1) if (q_en[l] && ((|q_addr[l][1:0]) || (data_mem_pre[T + l]) || (data_mem_pre[2 * T + l]) || q_rd[0])) $display(\"SB_ERROR t=%0t LD2: address or register\", $time);\n            always @(posedge clk) if (!rst_q && pkq &&"),
])
raw=open(sys.argv[2],newline='').read().replace('\r',''); i=raw.index('module dcache_bk #('); j=raw.index('endmodule',i); t=raw[i:j]
def r(a,b):
    global t
    assert t.count(a)==1,(t.count(a),a[:120]); t=t.replace(a,b)
r("    wire [1:0] pn [CH-1:0];","    wire dbl = tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu.q_v && tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu.q_pr; reg db2; reg [CH-1:0] plo; wire [31:0] rd2 [CH-1:0];      // (a pair: the even bank of two is chosen and looks at the tags; plo: whether the first word is in the odd one)\n    wire [1:0] pn [CH-1:0];")
EA='n_pq' in t      # (after early_choice.py: the op behind the one in Q may be a pair too)
if EA:
    r("assign pn[c] = lo[1:0] ^ lo[6:5]; always @(posedge clk) pq[c] <= swq ? n_b[c] : pn[c];","wire [1:0] pr = lo[1:0] ^ lo[6:5]; assign pn[c] = {pr[1], pr[0] && !dbl}; always @(posedge clk) begin pq[c] <= swq ? n_b[c] : pn[c]; plo[c] <= swq ? n_pl[c] : pr[0]; end")
    r("assign n_b[c] = lo[1:0] ^ lo[6:5];","wire [1:0] pr = lo[1:0] ^ lo[6:5]; assign n_b[c] = {pr[1], pr[0] && !n_dbl}; assign n_pl[c] = pr[0]; always @(posedge clk) n_plq[c] <= pr[0];")
    r("wire n_ld = `LS.nx_ld;","wire n_ld = `LS.nx_ld; wire n_dbl = `LS.nx_v && `LS.qn.nx_pr; wire [CH-1:0] n_pl; reg [CH-1:0] n_plq;")
else: r("assign pn[c] = lo[1:0] ^ lo[6:5]; always @(posedge clk) pq[c] <= pn[c];","wire [1:0] pr = lo[1:0] ^ lo[6:5]; assign pn[c] = {pr[1], pr[0] && !dbl}; always @(posedge clk) begin pq[c] <= pn[c]; plo[c] <= pr[0]; end")
r("wire [RI-1:0] ar = a2[b][IX+LW:3];","wire [RI-1:0] ar = (db2 && b % 2 == 1) ? a2[b ^ 1][IX+LW:3] : a2[b][IX+LW:3];")
r("assign rd_hi[c] = w[31:16];","assign rd_hi[c] = w[31:16]; assign rd2[c] = qa[s3[c] ^ 2'd1];")
r("s3[l] <= pq[l]; o3","s3[l] <= {pq[l][1], plo[l]}; o3")
V="            if (ld2) begin v2 <= pv"+("x" if EA else ";"); r(V,"            if (ld2) db2 <= "+("(pego ? n_dbl && n_ld : dbl && !(|wv))" if EA else "dbl && !(|wv)")+";\n"+V)
r("if (u2[i] && (a2[i][2:1]","if (u2[i] && !db2 && (a2[i][2:1]")
raw=raw[:i]+t+raw[j:]; open(sys.argv[2],'w',newline='').write(raw)
