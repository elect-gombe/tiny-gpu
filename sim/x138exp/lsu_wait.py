# lsu_wait.py (run where tb.v is): what the one load / store unit does in each cycle, by stage of the picture; for the cache of four banks (BK = 4, NB, NS)
t=open('tb.v',newline='').read(); S='sys.core[0].sys'; K=S+'.gpu_instance.cores[0].wide.core_instance'; L=K+'.shlsu'; Q=L+'.qn'; C=S+'.dmem.cache.b4.c'
p='''
    integer lqc [0:7][0:1][0:15]; integer lqo [0:7][0:1][0:3]; integer lqs, lqk, lqd, lqf = 0, lqi, lqj, lqn; reg lqa = 1'b0;
    initial for (lqi = 0; lqi < 8; lqi = lqi + 1) for (lqj = 0; lqj < 2; lqj = lqj + 1) begin for (lqn = 0; lqn < 16; lqn = lqn + 1) lqc[lqi][lqj][lqn] = 0; for (lqn = 0; lqn < 4; lqn = lqn + 1) lqo[lqi][lqj][lqn] = 0; end
    always @(posedge clk) if (!rst && (@S.l_busy || rbusy)) begin
        lqs = rbusy && !@S.l_busy ? 7 : (int'(@S.pbase) >> 2) & 7; lqd = @L.q_ld ? 0 : 1;
        if (@L.q_v) begin
            if (|@L.q_ans) lqk = 0;                                              // words answered or taken
            else if (&(@L.q_done | @L.q_last)) lqk = 1;                          // all there, the result waits for the register file
            else if (|@Q.q_ms && &(@L.q_done | @Q.q_ms)) lqk = @L.q_rdy ? 2 : (@Q.pn == 0 && !@Q.srdy) ? 3 : (@Q.pkn) ? 4 : (!@Q.sfree) ? 5 : 6;   // only lines are missing: 2 they are there; 3 nobody behind; 4 goes aside; 5 no place; 6 order
            else if (@C.tn && @C.ful && @C.run3) lqk = 7;                         // a miss finds the queue of misses full
            else if (|(@L.q_en & @L.data_mem_read_ready) && @L.q_ld) lqk = 8;     // an answer that R cannot take
            else lqk = lqa ? 10 : 9;                                             // 9: before the first answer; 10: between answers
            lqc[lqs][lqd][lqk] = lqc[lqs][lqd][lqk] + 1;
            if (|@L.q_ans) begin lqa = 1'b1; lqo[lqs][lqd][1] = lqo[lqs][lqd][1] + 1; lqo[lqs][lqd][2] = lqo[lqs][lqd][2] + $countones(@L.q_ans); end
            if (@L.q_end) lqo[lqs][lqd][0] = lqo[lqs][lqd][0] + 1; if (@L.q_park) lqo[lqs][lqd][3] = lqo[lqs][lqd][3] + 1;
        end else begin lqk = @Q.pn != 0 ? 11 : 12; lqc[lqs][0][lqk] = lqc[lqs][0][lqk] + 1; end
        if (@L.q_free) lqa = 1'b0;
    end
    final for (lqi = 0; lqi < 8; lqi = lqi + 1) for (lqj = 0; lqj < 2; lqj = lqj + 1) begin $write("LSU %0d %0d |", lqi, lqj); for (lqn = 0; lqn < 13; lqn = lqn + 1) $write(" %0d", lqc[lqi][lqj][lqn]); $write(" | %0d %0d %0d %0d\\n", lqo[lqi][lqj][0], lqo[lqi][lqj][1], lqo[lqi][lqj][2], lqo[lqi][lqj][3]); end
'''.replace('@S',S).replace('@L.data',K+'.data').replace('@L',L).replace('@Q',Q).replace('@C',C)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
