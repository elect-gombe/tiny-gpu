# reciprocal_goes_on.py N [DIR]: the reciprocal units without the stop behind FRCP, a unit every N lanes (4, 8, 16: a parameter, RCN; 0 = as before), in core_pipe_wide.sv, fp_exec.sv and gpu.sv of DIR
# FRCP issues at t and enters the lanes' pipe at t + N, as if it issued at v = t + N - 4 with the latency it always had.
# held: every FP instruction at t + 1 and v + 2, what is no multiply at v + 4; FP of the same warp till t + N (results in the order of issue) and another FRCP, both through the ready bit (rdy_q). Everything else goes on.
import sys,os
N=sys.argv[1]; d=sys.argv[2] if len(sys.argv)>2 else '.'
def ed(f,R):
    p=os.path.join(d,f); t=open(p,newline='').read(); crlf='\r\n' in t; t=t.replace('\r\n','\n')
    for a,b,*n in R:
        k=n[0] if n else 1; assert t.count(a)==k,(f,t.count(a),a[:90]); t=t.replace(a,b)
    open(p,'w',newline='').write(t.replace('\n','\r\n') if crlf else t); print(f,'ok')
ed('core_pipe_wide.sv',[
("    parameter RCP1 = 0,             // 1 (FPRF, FMA, FP_FPIPE = 3): a reciprocal unit every four lanes;","    parameter RCN = 0,              // (RCP1, DUAL = 0) 4, 8, 16: a reciprocal unit every so many lanes, and only what would meet FRCP's result is held while it works. FRCP takes RCN cycles more\n    parameter RCP1 = 0,             // 1 (FPRF, FMA, FP_FPIPE = 3): a reciprocal unit every four lanes;"),
("    reg [3:0] rcp_hist; reg rcp_rec;   // rcp_rec: one of them (its own register: timing)\n","""    reg [3:0] rcp_hist; reg rcp_rec;   // rcp_rec: one of them (its own register: timing)
`ifdef TG_BIG
    localparam RN = RCS && RCN != 0, RK = RN ? RCN : 4;
    reg [RK-1:0] rc_d;                 // RCN: rc_d[k]: FRCP issued k + 1 cycles ago
    reg [WARPS-1:0] rc_w;              // .. whose it was
    reg rc_busy;                       // the unit is taken in the next cycle as well (a register: timing)
`endif
"""),
("    always @(posedge clk) rcp_hist <= (rst_q || !RCS) ? 4'd0 : {rcp_hist[2:0], (issue_fire || issue_f) && iss_rcp};\n","""    wire rc_i = (issue_fire || issue_f) && iss_rcp, rc_v = (RK > 4) ? rc_d[RK > 4 ? RK - 5 : 0] : rc_i;      // rc_v: RK - 4 cycles later; from here on it is the FRCP of four cycles
    always @(posedge clk) rcp_hist <= (rst_q || !RCS) ? 4'd0 : {rcp_hist[2:0], rc_v};
    always @(posedge clk) begin rc_d <= (rst_q || !RN) ? '0 : RK'({rc_d, rc_i}); if (rc_i) rc_w <= iss_oh; rc_busy <= RN && !rst_q && (rc_i || (rc_busy && !rc_d[RK-2])); end
"""),
("    wire rcp_n = (RCS && ((|rcp_hist[2:0]) || ((issue_fire || issue_f) && iss_rcp))) || sh_n;","    wire rcp_n = (RCS && (rc_i || rcp_hist[0] || (!RN && (|rcp_hist[2:1])))) || sh_n;"),
("muw <= {WARPS{!rst_q && (FMA != 0) && ((|mul_hist[1:0]) || iss_fmul)}};","muw <= {WARPS{!rst_q && (FMA != 0) && ((|mul_hist[1:0]) || iss_fmul || (RN && rcp_hist[2]))}};"),
("                    wire c_ok = c_go && ","                    wire c_ok = !(rc_busy && (ib_rcp[gw] || (rc_w[gw] && ib_fp[gw]))) && c_go && "),
(" && !n_z[0] && !n_op && !n_wt;"," && !n_z[0] && !n_op && !n_wt && !(rc_busy && (n_rf[RSVN-1-CVD] || (rc_w[gw] && n_fp)));"),
("iss_rf = iss_rf | (ib_rf[w] & RFM); end\n","iss_rf = iss_rf | (ib_rf[w] & RFM); end\n`ifdef TG_BIG\n        if (RK > 4) iss_rf[RSVN-1-CVD] = rc_v;      // (RCN: reserved when the latency is down to what fits)\n`endif\n"),
(".RCP1(RCS), .FAST(DSP1),",".RCP1(RCS), .RCN(RCN), .FAST(DSP1),"),
])
ed('fp_exec.sv',[
("    parameter FAST = 0,        // alu32f's\n    parameter DSP1","    parameter RCN = 0,         // (RCP1) 4, 8, 16: a unit every so many lanes, FRCP comes RCN cycles later; multiplies and others may start in between, but for what would enter the lanes with its result\n    parameter FAST = 0,        // alu32f's\n    parameter DSP1"),
("    reg [3:0] rcq;                   // 1 << k: thread k of each four is in the unit's first stage\n    wire rcl = (RCP1 != 0) && rcq[3];\n    always @(posedge clk) rcq <= reset ? 4'd0 : {rcq[2:0], rcps};\n","""`ifdef TG_BIG
    localparam RL = (RCN != 0) ? RCN : 4;
`else
    localparam RL = 4, RCN = 0;
`endif
    reg [RL-1:0] rcq;                // 1 << k: thread k of each four (RL) is in the unit's first stage
    wire rcl = (RCP1 != 0) && rcq[RL-1];
    always @(posedge clk) rcq <= reset ? '0 : RL'({rcq, rcps});
    reg [WB-1:0] rc_w; reg [RW-1:0] rc_rd; reg rc_fmt;      // RCN: FRCP's own, others start behind it
    always @(posedge clk) if (rcps) begin rc_w <= w; rc_rd <= rd; rc_fmt <= f_fmt0; end
`ifdef SB_SIM
    always @(posedge clk) if (!reset && RCN != 0 && rcl && (mmain || start && !mul)) $display("SB_ERROR t=%0t RCN: two instructions enter the lanes", $time);
    always @(posedge clk) if (!reset && RCN != 0 && rcps && (|rcq)) $display("SB_ERROR t=%0t RCN: FRCP while the unit works", $time);
`endif
"""),
("wire [6:0] ta [NFP/4-1:0]; wire [9:0] r0 [NFP/4-1:0];","wire [6:0] ta [NFP/RL-1:0]; wire [9:0] r0 [NFP/RL-1:0];"),
("for (genvar u = 0; u < NFP / 4; u = u + 2)","for (genvar u = 0; u < NFP / RL; u = u + 2)"),
("if (u + 1 < NFP / 4)","if (u + 1 < NFP / RL)"),
("for (genvar u = 0; u < NFP / 4; u = u + 1)","for (genvar u = 0; u < NFP / RL; u = u + 1)"),
("            reg [25:0] sx [3:0]; reg [25:0] sh [2:0]; wire [31:0] y;\n            always @(posedge clk) begin\n                for (int l = 0; l < 4; l = l + 1) if (rcps) sx[l] <= rs[4*u + l][31:6]; else if (l < 3) sx[l] <= sx[l + 1];\n                sh[2] <= y[31:6]; sh[1] <= sh[2]; sh[0] <= sh[1];\n",
 "            reg [25:0] sx [RL-1:0]; reg [25:0] sh [RL-2:0]; wire [31:0] y;\n            always @(posedge clk) begin\n                for (int l = 0; l < RL; l = l + 1) if (rcps) sx[l] <= rs[RL*u + l][31:6]; else if (l < RL - 1) sx[l] <= sx[l + 1];\n                sh[RL-2] <= y[31:6]; for (int l = 0; l < RL - 2; l = l + 1) sh[l] <= sh[l + 1];\n"),
("            for (genvar l = 0; l < 4; l = l + 1) begin : o assign sy[4*u + l] = l == 3 ? {y[31:6], 6'd0} : {sh[l % 3], 6'd0}; end\n","            for (genvar l = 0; l < RL; l = l + 1) begin : o assign sy[RL*u + l] = l == RL - 1 ? {y[31:6], 6'd0} : {sh[l % (RL - 1)], 6'd0}; end\n"),
("fk_sh[0] <= mstart && m0_d[FMD-1] ? mk_d[FMD-1] : fk_s;","fk_sh[0] <= mstart && m0_d[FMD-1] ? mk_d[FMD-1] : (RCN != 0 && rcl) ? 3'd0 : fk_s;"),
("        if (mmain || rcl) begin\n","        if (RCN != 0 && rcl) begin w_sh[0] <= rc_w; op_sh[0] <= 4'hC; rd_sh[0] <= rc_rd; wide_sh[0] <= rc_fmt; end else if (mmain || rcl) begin\n"),
])
ed('gpu.sv',[(".RCP1(LEAN), .DSP1(LEAN)",".RCP1(LEAN), .RCN("+N+"), .DSP1(LEAN)")])
