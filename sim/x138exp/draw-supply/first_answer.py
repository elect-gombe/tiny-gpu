# bf.py : (after lsu_wait_one_bank.py's place) histogram of the cycles before an op's first answer, and whether a miss was seen in them
t=open('tb.v',newline='').read(); S='sys.core[0].sys'; K=S+'.gpu_instance.cores[0].wide.core_instance'; L=K+'.shlsu'; Q=L+'.qn'
p='''
    integer bh [0:511]; integer bi, bn = 0, bs, bw = 0; reg ba = 1'b0, bm = 1'b0, bb = 1'b0; initial for (bi = 0; bi < 512; bi = bi + 1) bh[bi] = 0;
    always @(posedge clk) if (!rst && @S.l_busy) begin
        bs = (int'(@S.pbase) >> 2) & 7;
        if (@L.q_v && !ba) begin if (|@Q.q_ms) bm = 1'b1;
            if (|@L.q_ans) begin ba = 1'b1; bi = (bs == 4 ? 0 : 1) * 256 + (@L.q_ld ? 0 : 128) + (bm ? 64 : 0) + (bn > 31 ? 31 : bn) + (bb ? 32 : 0); if (bs == 4 || bs == 5) bh[bi] = bh[bi] + 1; end else bn = bn + 1; end
        if (@L.q_free) begin ba = 1'b0; bn = 0; bm = 1'b0; bb = @L.q_v; end
    end
    final for (bi = 0; bi < 512; bi = bi + 1) if (bh[bi] > 20) $display("BF stage %0d %s miss %0d backtoback %0d wait %0d: %0d", 4 + bi / 256, bi / 128 % 2 ? "ST" : "LD", bi / 64 % 2, bi / 32 % 2, bi % 32, bh[bi]);
'''.replace('@S',S).replace('@L',L).replace('@Q',Q)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
