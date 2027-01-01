# core_pipe_wide.sv: memory ops that wait for the data cache are put aside (NS places) and others go on (experiment; TG_BIG, PQ, EVF)
import sys
f=sys.argv[1]; NS=sys.argv[2]; t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:100]); t=t.replace(a,b)
C='tb.sys.core[0].sys.dmem.cache'
r("        wire q_end = q_v && r_ok && (&(q_done | q_last));\n        wire q_free = !q_v || q_end;\n",'''        // NB: the cache says of a lane that its line is on its way (c_rm, number c_id): the lane asks no more until c_busy[c_id] is 0. When all others are answered the op goes aside.
        // An op passes one that is aside only if it is another warp's, or both are loads, or it is not the cache's
        localparam NS = '''+NS+''', SB_ = (NS > 1) ? $clog2(NS) : 1;
        wire [T-1:0] c_rm = '''+C+'''.rm; wire [3:0] c_id = '''+C+'''.rm_id; wire [15:0] c_busy = 16'('''+C+'''.mbusy);
        reg [T-1:0] q_mis; reg q_sp; reg [15:0] q_ids; reg q_rst;            // lanes that wait, for which misses; the answers from before are put back first
        reg [T-1:0] q_old; reg [D-1:0] q_r [T-1:0], q_rh [T-1:0];
        typedef struct packed { logic v; logic [WB-1:0] w; logic [RB-1:0] rd; logic two, f, ld; logic [T-1:0] en, done, old; logic [15:0] ids; logic [T-1:0][DATA_MEM_ADDR_BITS-1:0] a; logic [T-1:0][D-1:0] wd, wh, r, rh; } op_t;
        op_t sl [NS-1:0]; op_t pf [3:0]; reg [2:0] pn; reg [1:0] pw, pr;       // the places, the queue in front (P)
        reg sfree, srdy; reg [SB_-1:0] sfi, sri; reg [SB_-1:0] srr; reg pblk; op_t ph;
        reg pc; always @(*) begin
            ph = pf[pr]; pc = 1'b0; for (int l = 0; l < T; l = l + 1) if (ph.en[l]) pc = pc || (ph.a[l][DATA_MEM_ADDR_BITS-1] || ph.a[l][(DATA_MEM_ADDR_BITS > 22) ? 22 : 0]) || !(ph.a[l][17:16] == 2'd2 || ph.a[l][17:15] == 3'd1 || (!ph.ld && ph.a[l][17:15] == 3'd7));
            sfree = 1'b0; sfi = '0; srdy = 1'b0; sri = '0; pblk = 1'b0;
            for (int s = NS - 1; s >= 0; s = s - 1) begin
                if (!sl[s].v) begin sfree = 1'b1; sfi = SB_'(s); end
                if (sl[SB_'(srr + s)].v && !(|(sl[SB_'(srr + s)].ids & c_busy))) begin srdy = 1'b1; sri = SB_'(srr + s); end
                if (sl[s].v && sl[s].w == ph.w && pc && !(ph.ld && sl[s].ld)) pblk = 1'b1;
            end
            // the one in Q that would go aside now counts too
            if (q_v && q_w == ph.w && pc && !(ph.ld && q_ld)) pblk = pblk || !q_end;
        end
        wire pgo = pn != 3'd0 && !pblk;
        wire q_wt = q_v && (|q_mis) && (&(q_done | q_mis)) && !q_rst;      // nobody of it asks
        wire q_rdy = q_wt && !(|(q_ids & c_busy)) && !(q_sp && srdy);                 // its lines are there: it asks again
        wire q_park = q_wt && !q_rdy && (srdy || (sfree && pgo));      // (all places taken: it changes places with the one that goes on)
        wire [SB_-1:0] sfx = sfree ? sfi : sri;
        wire q_end = q_v && r_ok && (&(q_done | q_last)) && !q_rst;
        wire q_free = !q_v || q_end || q_park;
        op_t qn; reg qnv; always @(*) begin qnv = srdy || pgo; qn = srdy ? sl[sri] : ph; end
`ifdef SB_SIM
        integer np = 0, nw = 0, nb = 0, nh = 0; always @(posedge clk) if (!rst_q) begin np = np + 32'(q_park); nw = nw + 32'(q_wt && !q_park); nb = nb + 32'(q_free && !srdy && pn != 0 && pblk); nh = nh + 32'(q_wt && !q_park && !q_rdy && pn != 0); end
        final $display("NB core: put aside %0d, waited in Q %0d (another behind it %0d), order kept %0d cycles", np, nw, nh, nb);
`endif
''')
r("wire q_ec = QED ? qe : q_end;","wire q_ec = QED ? qe : q_endf;")
r("always @(posedge clk) qe <= !rst_q && q_end;","reg q_rep; wire q_endf = (q_end || q_park) && !q_rep; always @(posedge clk) qe <= !rst_q && q_endf;")
a=t.index("            if (PQ && EVF) for (int l = 0; l < T; l = l + 1) if (qt2[l / 2])"); b=t.index("`endif",a); t=t[:a]+t[b:]
# reset, R stay; Q and P
r("                r_v <= 1'b0; rvq <= '0; mu_cnt <= '0; q_en <= '0; q_again <= '0;\n","                r_v <= 1'b0; rvq <= '0; mu_cnt <= '0; q_en <= '0; q_again <= '0; pn <= '0; pw <= '0; pr <= '0; q_mis <= '0; q_ids <= '0; q_sp <= 1'b0; q_rst <= 1'b0; q_rep <= 1'b0; srr <= '0; for (int s = 0; s < NS; s = s + 1) sl[s].v <= 1'b0;\n")
a=t.index("                if (q_free) begin\n`ifdef TG_BIG\n"); b=t.index("`else\n                    q_v <= p_v || (!STQ && s2_m);",a)
t=t[:a]+'''                // answers from before it went aside
                if (q_rst && (!r_v || r_ok)) begin q_rst <= 1'b0; for (int l = 0; l < T; l = l + 1) if (q_old[l]) begin mu_out[l] <= q_r[l]; mu_out_hi[l] <= q_rh[l]; end end
                for (int l = 0; l < T; l = l + 1) if (q_v && q_en[l] && c_rm[l]) begin q_en[l] <= 1'b0; q_mis[l] <= 1'b1; end
                if (q_v && |(q_en & c_rm)) begin q_ids <= q_ids | (16'd1 << c_id); q_sp <= q_sp || '''+C+'''.rm_sp; end
                if (q_rdy) begin q_en <= q_mis; q_mis <= '0; q_ids <= '0; q_sp <= 1'b0; end
                if (q_park) begin
                    sl[sfx].v <= 1'b1; sl[sfx].w <= q_w; sl[sfx].rd <= q_rd; sl[sfx].two <= q_two; sl[sfx].f <= q_f; sl[sfx].ld <= q_ld; sl[sfx].en <= q_mis; sl[sfx].done <= q_done; sl[sfx].old <= q_done & q_ten; sl[sfx].ids <= q_ids;
                    for (int l = 0; l < T; l = l + 1) begin sl[sfx].a[l] <= q_addr[l]; sl[sfx].wd[l] <= q_wd[l]; sl[sfx].wh[l] <= q_wd_hi[l]; sl[sfx].r[l] <= mu_out[l]; sl[sfx].rh[l] <= mu_out_hi[l]; end
                end
                if (q_free) begin
                    q_v <= qnv; q_w <= qn.w; q_rd <= qn.rd; q_two <= qn.two; q_f <= qn.f; q_ld <= qn.ld; q_en <= qn.en; q_done <= qn.done; q_mis <= '0; q_ids <= '0; q_sp <= 1'b0; q_ph <= '0; q_again <= '0; q_rep <= srdy; q_rst <= srdy && qn.ld && (|qn.old); q_old <= qn.old;
                    q_ten <= srdy ? (qn.en | qn.old) : qn.en;
                    for (int l = 0; l < T; l = l + 1) begin q_addr[l] <= qn.a[l]; q_wd[l] <= qn.wd[l]; q_wd_hi[l] <= qn.wh[l]; q_r[l] <= qn.r[l]; q_rh[l] <= qn.rh[l]; end
                    if (srdy) begin if (!(q_park && !sfree)) sl[sri].v <= 1'b0; srr <= SB_'(sri + 1); end else if (pgo) pr <= pr + 1'b1;
                end
                pn <= pn + 3'(s2_m) - 3'(q_free && !srdy && pgo);
                if (s2_m) begin
                    pw <= pw + 1'b1; pf[pw].w <= s2_w; pf[pw].rd <= fd(s2_ins); pf[pw].two <= s2_two; pf[pw].f <= FR && s2_ins[4]; pf[pw].ld <= s2_ld; pf[pw].en <= s2_en; pf[pw].done <= ~s2_en; pf[pw].old <= '0; pf[pw].ids <= '0; pf[pw].v <= 1'b1;
                    for (int l = 0; l < T; l = l + 1) begin pf[pw].a[l] <= s2_a[l]; pf[pw].wd[l] <= s2_rt[l]; pf[pw].wh[l] <= s2_rt_hi[l]; end
                end
`ifdef NEVER
'''+t[b:]
# (the old P's lines after the old else go with it)
a=t.index("`ifdef NEVER\n`else\n"); b=t.index("                if (s2_m) begin\n                    p_w <= s2_w;",a); c=t.index("            end\n        end\n",b)
t=t[:a]+t[c:]
r("if (!rst_q && s2_m && p_v && !q_free) $display","if (!rst_q && s2_m && pn == 3'd4) $display")
r("reg [T-1:0] q_old;","reg [T-1:0] q_old, q_ten;")
# the lanes' requests and what the data memory wants to know first
r("                if (q_free) q_rq[l] <= p_v && p_en[l];\n","                if (q_v && c_rm[l]) q_rq[l] <= 1'b0; if (q_rdy && q_mis[l]) q_rq[l] <= 1'b1;\n                if (q_free) q_rq[l] <= qnv && qn.en[l];\n")
a=t.index("                if (q_free || !q_v || (&(q_done | q_last))) begin\n"); b=t.index("            end\n        end else begin : npre",a)
u=t[a:b].replace("if (q_free || !q_v || (&(q_done | q_last))) begin","if (q_free) begin").replace("p_addr[l]","qn.a[l]").replace("!p_ld","!qn.ld")
t=t[:a]+u+t[b:]
r("(q_ld ? (data_mem_read_ready[gl] && r_okq[gl / 4])","(q_ld ? (data_mem_read_ready[gl] && r_okq[gl / 4] && !q_rst)")
open(f,'w',newline='').write(t)
t=open(f,newline='').read()
r("    reg [1:0] sb_mc [WARPS-1:0];","    reg [3:0] sb_mc [WARPS-1:0];")      # more than three of a warp's may be under way now
r("    reg [1:0] sb_lc [WARPS-1:0];","    reg [3:0] sb_lc [WARPS-1:0];")
t=t.replace("sb_lc[gw] != {1'b0, LKW","sb_lc[gw] != {3'b0, LKW").replace("sb_mc[gw] != {1'b0, LKW","sb_mc[gw] != {3'b0, LKW")
assert t.count("3'b0, LKW")==2
import re
t=re.sub(r"(sb_[ml]c\[gw\] <= sb_[ml]c\[gw\] .*)",lambda m:m.group(1).replace("2'(","4'("),t)
open(f,'w',newline='').write(t)
