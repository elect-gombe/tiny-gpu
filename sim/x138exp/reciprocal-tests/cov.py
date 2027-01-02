# cov.py, in the folder with the sources (RCN = 16): what issues k cycles after an FRCP, and what is written in the cycle in which a reciprocal is
t=open('core_pipe_wide.sv',newline='').read(); nl='\r\n' if '\r\n' in t else '\n'; k=t.index('    integer nw_c;'); assert t.count('    integer nw_c;')==1
add='''    integer cv [6:0][31:0], cw [7:0], ck; reg [31:0] c_hh; reg [WARPS-1:0] c_wp; reg [31:0] c_gg; initial begin for (int i = 0; i < 7; i = i + 1) for (int j = 0; j < 32; j = j + 1) cv[i][j] = 0; for (int i = 0; i < 8; i = i + 1) cw[i] = 0; end
    wire c_ii = issue_fire && iss_rcp; wire c_sm = |(iss_oh & c_wp);
    always @(posedge clk) if (rst_q) begin c_hh <= 0; c_wp <= 0; c_gg <= 0; end else begin c_hh <= {c_hh[30:0], c_ii}; if (c_ii) c_wp <= iss_oh; c_gg <= {c_gg[30:0], c_ii};
        ck = -1; for (int j = 31; j >= 0; j = j - 1) if (c_hh[j]) ck = j + 1;
        if (issue_fire && ck > 0 && ck < 32) cv[iss_rcp ? (c_sm ? 5 : 6) : iss_fmul ? (c_sm ? 1 : 0) : iss_fp ? (c_sm ? 3 : 2) : 4][ck] <= cv[iss_rcp ? (c_sm ? 5 : 6) : iss_fmul ? (c_sm ? 1 : 0) : iss_fp ? (c_sm ? 3 : 2) : 4][ck] + 1;
        if (c_gg[RK + L_FP - 1]) begin cw[0] <= cw[0] + 1; if (fp_done) cw[1] <= cw[1] + 1; if (mem_take != 0) cw[2] <= cw[2] + 1; if (tex_wr != 0) cw[3] <= cw[3] + 1; if (xi_v) cw[4] <= cw[4] + 1; if (s3_valid) cw[5] <= cw[5] + 1; end end
    final begin for (int i = 0; i < 7; i = i + 1) begin $write("COV %0d", i); for (int j = 1; j < 26; j = j + 1) $write(" %0d", cv[i][j]); $write("\\n"); end $display("COVW %0d %0d %0d %0d %0d %0d", cw[0], cw[1], cw[2], cw[3], cw[4], cw[5]); end
'''.replace('\n',nl)
open('core_pipe_wide.sv','w',newline='').write(t[:k]+add+t[k:])
