# op_start.py (where tb.v is) : per stage, load / store: operations and cycles from Q taken until the first answer, by: no line missing, just behind another op / not behind one / a line missing; and the cycles with no op in Q
t=open('tb.v',newline='').read(); S='sys.core[0].sys'; K=S+'.gpu_instance.cores[0].wide.core_instance'; L=K+'.shlsu'; Q=L+'.qn'
p='''
    integer zqn [0:63]; integer zqc [0:63]; integer zqi, zqk, zqw = 0; reg zqa = 1'b0, zqm = 1'b0, zqb = 1'b0; initial for (zqi = 0; zqi < 64; zqi = zqi + 1) begin zqn[zqi] = 0; zqc[zqi] = 0; end
    always @(posedge clk) if (!rst && @S.l_busy) begin
        zqk = ((int'(@S.pbase) >> 2) & 7) * 8 + (@L.q_ld ? 0 : 4);
        if (@L.q_v && !zqa) begin if (|@Q.q_ms || @L.q_rdy || @Q.q_rp) zqm = 1'b1;
            if (|@L.q_ans) begin zqa = 1'b1; zqi = zqk + (zqm ? 2 : zqb ? 0 : 1); zqn[zqi] = zqn[zqi] + 1; zqc[zqi] = zqc[zqi] + zqw; end else zqw = zqw + 1; end
        if (@L.q_free) begin zqa = 1'b0; zqw = 0; zqm = 1'b0; zqb = @L.q_v; end
    end
    final for (zqi = 0; zqi < 64; zqi = zqi + 1) if (zqn[zqi] > 0) $display("BFS %0d %s %0d ops %0d cycles %0d", zqi / 8, zqi / 4 % 2 ? "ST" : "LD", zqi % 4, zqn[zqi], zqc[zqi]);
'''.replace('@S',S).replace('@L',L).replace('@Q',Q)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
