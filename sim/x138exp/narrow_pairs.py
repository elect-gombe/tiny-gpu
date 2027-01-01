t=open('tb.v',newline='').read(); C='sys.core[0].sys.gpu_instance.cores[0].wide.core_instance'; R='sys.core[0].sys.gpu_instance.cores[0].rast.raster_instance'
# kinds: 0 branch, join (and the end) without a register, 1 branch that reads one, 2 a constant into a register, 3 another without a register, 4 the rest
p='''
    integer dk [0:1][0:15]; integer da, db, dq; reg [4:0] dhas; initial for (da = 0; da < 2; da = da + 1) for (db = 0; db < 16; db = db + 1) dk[da][db] = 0;
    function automatic integer kd(input integer w); reg [63:0] i; integer n; begin i = 64'(@C.ibuf[w]); n = (@C.ib_rs[w] ? 1 : 0) + (@C.ib_rt[w] ? 1 : 0);
        kd = i[31:28] == 1 || i[31:28] == 15 || (i[31:28] == 6 && i[11:7] >= 20 && i[11:7] <= 22) ? (n == 0 ? 0 : 1) : n != 0 ? 4 : i[31:28] == 9 || (i[31:28] == 6 && (i[11:7] == 13 || i[11:7] == 19)) ? 2 : 3; end endfunction
    always @(posedge clk) if (!rst && @C.issue_fire && (@R.render_busy || (!@R.raster_mode && |@C.running))) begin
        da = @R.render_busy ? 1 : 0; dhas = 0; dq = 4;
        for (db = 0; db < 8; db = db + 1) if (@C.iss_oh[db]) dq = kd(db); else if (@C.iss_rdy[db]) dhas[kd(db)] = 1'b1;
        dk[da][dq] = dk[da][dq] + 1;
        if (dhas != 0) begin for (db = 0; db < 4; db = db + 1) if (dhas[db] || dq == db) dk[da][5 + db] = dk[da][5 + db] + 1; if (|dhas[1:0] || dq <= 1) dk[da][9] = dk[da][9] + 1; if (|dhas[3:0] || dq <= 3) dk[da][10] = dk[da][10] + 1; end
    end
    final for (da = 0; da < 2; da = da + 1) begin $write("KIND %0d", da); for (db = 0; db < 11; db = db + 1) $write(" %0d", dk[da][db]); $write("\\n"); end
'''.replace('@C',C).replace('@R',R)
i=t.rindex('    // ---- recorder'); open('tb.v','w',newline='').write(t[:i]+p+t[i:])
