# nb_lap.py core_pipe_wide.sv STORES DEEP : on top of nb_core.py. The memory op behind the one that is being answered asks already, lane by lane (a lane whose part of the first is done): experiment.
# STORES = 1: two stores of one warp too. DEEP = 1: three ops may be on their way, not two
import sys
f=sys.argv[1]; ST,DEEP=sys.argv[2:4]; EX=sys.argv[4] if len(sys.argv)>4 else "1'b1"; t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:120]); t=t.replace(a,b)
r("        op_t qn; reg qnv; always @(*) begin qnv = srdy || pgo; qn = srdy ? sl[sri] : ph; end\n",'''        // LAP
        reg e_act, q_pc; reg [T-1:0] e_done, e_mis; reg [15:0] e_ids; reg e_sp; reg [D-1:0] e_r [T-1:0], e_rh [T-1:0]; reg psl; always @(*) begin psl = 1'b0; for (int s = 0; s < NS; s = s + 1) if (sl[s].v && sl[s].w == ph.w && !(ph.ld && sl[s].ld)) psl = 1'b1; end
        wire eo = ('''+EX+''') && pn != 3'd0 && q_v && pc && q_pc && !psl && (e_act || !srdy) && (q_w != ph.w || (ph.ld && q_ld) || ('''+ST+''' && !ph.ld && !q_ld));
        wire [T-1:0] ue = {T{eo}} & ph.en & ~e_done & ~e_mis & ~q_en & ~q_mis, e_ans = ue & (ph.ld ? data_mem_read_ready[T-1:0] : data_mem_write_ready[T-1:0]);
        wire [T-1:0] e_dn = e_done | e_ans, e_mn = e_mis | (ue & c_rm); wire [15:0] e_in = e_ids | (|(ue & c_rm) ? 16'd1 << c_id : 16'd0);
        wire srd = srdy && !e_act;
        op_t qn; reg qnv; always @(*) begin qnv = srd || pgo; qn = srd ? sl[sri] : ph;
            if (!srd && eo) begin qn.en = ph.en & ~e_dn & ~e_mn; qn.done = ph.done | e_dn; qn.old = e_dn; for (int l = 0; l < T; l = l + 1) begin qn.r[l] = e_ans[l] ? data_mem_read_data[l] : e_r[l]; qn.rh[l] = e_ans[l] ? data_mem_read_data_hi[l] : e_rh[l]; end end end
        integer n_lap = 0, n_lla = 0; always @(posedge clk) if (!rst_q) begin n_lla = n_lla + $countones(e_ans); if (q_free && !srd && pgo && eo && |(e_dn | e_mn)) n_lap = n_lap + 1; end
        final $display("LAP ops that had begun %0d, lanes answered ahead %0d", n_lap, n_lla);
        always @(posedge clk) if (rst_q || (q_free && !srd && pgo)) begin e_act <= 1'b0; e_done <= '0; e_mis <= '0; e_ids <= '0; e_sp <= 1'b0; end
            else begin e_act <= e_act || (|ue); e_done <= e_dn; e_mis <= e_mn; e_ids <= e_in; e_sp <= e_sp || (|(ue & c_rm) && tb.sys.core[0].sys.dmem.cache.rm_sp); for (int l = 0; l < T; l = l + 1) if (e_ans[l]) begin e_r[l] <= data_mem_read_data[l]; e_rh[l] <= data_mem_read_data_hi[l]; end end
''')
r("wire q_rdy = q_wt && !(|(q_ids & c_busy)) && !(q_sp && srdy);","wire srd_; assign srd_ = srdy && !e_act_; wire q_rdy = q_wt && !(|(q_ids & c_busy)) && !(q_sp && srd_);")
r("wire q_park = q_wt && !q_rdy && (srdy || (sfree && pgo));","wire q_park = q_wt && !q_rdy && (srd_ || (sfree && pgo));")
r("        wire pgo = pn != 3'd0 && !pblk;\n","        wire pgo = pn != 3'd0 && !pblk; wire e_act_ = e_act;\n")
r("q_mis <= '0; q_ids <= '0; q_sp <= 1'b0; q_ph <= '0; q_again <= '0; q_rep <= srdy; q_rst <= srdy && qn.ld && (|qn.old); q_old <= qn.old;",
  "q_mis <= (!srd && eo) ? e_mn : '0; q_ids <= (!srd && eo) ? e_in : '0; q_sp <= (!srd && eo) && (e_sp || (|(ue & c_rm) && tb.sys.core[0].sys.dmem.cache.rm_sp)); q_ph <= '0; q_again <= '0; q_rep <= srd; q_rst <= qn.ld && (|qn.old); q_old <= qn.old; q_pc <= srd || pc;")
r("q_ten <= srdy ? (qn.en | qn.old) : qn.en;","q_ten <= srd ? (qn.en | qn.old) : ph.en;")
r("if (srdy) begin if (!(q_park && !sfree)) sl[sri].v <= 1'b0; srr <= SB_'(sri + 1); end else if (pgo) pr <= pr + 1'b1;","if (srd) begin if (!(q_park && !sfree)) sl[sri].v <= 1'b0; srr <= SB_'(sri + 1); end else if (pgo) pr <= pr + 1'b1;")
r("pn <= pn + 3'(s2_m) - 3'(q_free && !srdy && pgo);","pn <= pn + 3'(s2_m) - 3'(q_free && !srd && pgo);")
# the ports
r("assign data_mem_pre = {q_cs, q_cv, q_rq};","assign data_mem_pre = {q_cs & ~ue, q_cv & ~ue, q_rq | ue};")
a=t.index("                wire [DATA_MEM_ADDR_BITS-1:0] a = (MEMQ && !q_v) ? s2_a[gl] : q_addr[gl];"); b=t.index("`else",a); p=t[a:b]
p=p.replace("(MEMQ && !q_v) ? s2_a[gl] : q_addr[gl]","ue[gl] ? ph.a[gl] : q_addr[gl]").replace("PQ ? q_rq[gl] && q_ld :","PQ ? (q_rq[gl] && q_ld) || (ue[gl] && ph.ld) :").replace("PQ ? q_rq[gl] && !q_ld :","PQ ? (q_rq[gl] && !q_ld) || (ue[gl] && !ph.ld) :")
p=p.replace("(MEMQ && !q_v) ? s2_rt[gl] : q_wd[gl]","ue[gl] ? ph.wd[gl] : q_wd[gl]").replace("(MEMQ && !q_v) ? s2_rt_hi[gl] : q_wd_hi[gl]","ue[gl] ? ph.wh[gl] : q_wd_hi[gl]").replace("((MEMQ && !q_v) ? s2_two : EVF ? q_two : q_fst[gl])","(ue[gl] ? ph.two : EVF ? q_two : q_fst[gl])")
t=t[:a]+p+t[b:]
r("assign data_mem_read_address_q[gl] = q_addr[gl];","assign data_mem_read_address_q[gl] = ue[gl] ? ph.a[gl] : q_addr[gl];")
if DEEP=='1':
    r("always @(posedge clk) mc_q <= !rst_q && mu_n[1];","always @(posedge clk) mc_q <= !rst_q && (&mu_n);"); r("if (!rst_q && mc_q != mu_cnt[1]) $display","if (!rst_q && mc_q != (&mu_cnt)) $display")
# the slow loops' names come later than their use
open(f,'w',newline='').write(t)
