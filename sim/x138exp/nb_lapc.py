# nb_lapc.py core_pipe_wide.sv dcache_dp.sv : after nb_lap.py. An op that begins before the one ahead of it is done only takes what the cache has: where a line is not there nothing is fetched, the lane asks again when it is its op's turn
import sys
def ed(f,l):
    t=open(f,newline='').read().replace('\r','')
    for a,b in l:
        assert t.count(a)==1,(t.count(a),a[:120]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed(sys.argv[2],[
("    wire [CH-1:0] ask = (rv | wv) & ~(rr | wr | rm)","    reg [CH-1:0] r2, rme; wire [CH-1:0] re;\n    wire [CH-1:0] ask = (rv | wv) & ~(rr | wr | rm | rme)"),
("if (m2[c] && !hl[c] && !(w2 && hs[","if (m2[c] && !r2[c] && !hl[c] && !(w2 && hs["),
("fm[c] = fv && m2[c] && !hl[c]","fm[c] = fv && m2[c] && !r2[c] && !hl[c]"),
("    wire [CH-1:0] m2n = m2 & ~(run2 ? hl : '0)","    assign re = run2 ? m2 & r2 & ~hl : '0;\n    wire [CH-1:0] m2n = m2 & ~re & ~(run2 ? hl : '0)"),
("rr <= '0; wr <= '0; rm <= '0;","rr <= '0; wr <= '0; rm <= '0; rme <= re;"),
("m2 <= mt; e2 <= ww;","m2 <= mt; r2 <= tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu.ue; e2 <= ww;")])
ed(sys.argv[1],[
("e_mn = e_mis | (ue & c_rm); wire [15:0] e_in = e_ids | (|(ue & c_rm) ? 16'd1 << c_id : 16'd0);","e_mn = e_mis | (ue & tb.sys.core[0].sys.dmem.cache.rme); wire [15:0] e_in = 16'd0;"),
("qn.en = ph.en & ~e_dn & ~e_mn;","qn.en = ph.en & ~e_dn;"),
("q_mis <= (!srd && eo) ? e_mn : '0; q_ids <= (!srd && eo) ? e_in : '0; q_sp <= (!srd && eo) && (e_sp || (|(ue & c_rm) && tb.sys.core[0].sys.dmem.cache.rm_sp));","q_mis <= '0; q_ids <= '0; q_sp <= 1'b0;")])
# the answers carry whose they are (rre: the op behind): an op that was put aside may come back into Q at any time
ed(sys.argv[2],[
("    reg [CH-1:0] r2, rme; wire [CH-1:0] re;\n","    reg [CH-1:0] r2, rme, rre; wire [CH-1:0] re; wire xf = tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu.xfer;\n"),
("rme <= re;","rme <= xf ? '0 : re; rre <= xf ? '0 : r2; if (xf) r2 <= '0;"),
("r2 <= tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu.ue;","r2 <= xf ? '0 : tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu.ue;")])
ed(sys.argv[1],[
("(e_act || !srdy) && ",""),
("wire srd = srdy && !e_act;","wire srd = srdy; wire xfer = q_free && !srd && pgo;"),
("srd_ = srdy && !e_act_;","srd_ = srdy;"),
("e_ans = ue & (ph.ld ?","e_ans = tb.sys.core[0].sys.dmem.cache.rre & (ph.ld ?"),
("e_mn = e_mis | (ue & tb.sys","e_mn = e_mis | (tb.sys"),
("if (!srd && eo) begin qn.en","if (!srd) begin qn.en"),
("assign q_ans[gl] = q_v && q_en[gl] &&","assign q_ans[gl] = q_v && q_en[gl] && !tb.sys.core[0].sys.dmem.cache.rre[gl] &&")])
