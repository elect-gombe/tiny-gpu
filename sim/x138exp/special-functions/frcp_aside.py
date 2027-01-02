# frcp_aside.py [DIR]: behind reciprocal_goes_on.py N and special_functions.py: FRCP with ins[35] set goes on beside its own warp's other floating-point instructions. Its result is not one of those that the wait
# field's bits 1:0 count; who needs it (reads or writes the register) says so with bit 3 = 0, as for a TEX. Without the bit: as before. At most three of a warp are under way (two can be).
import sys,os
d=sys.argv[1] if len(sys.argv)>1 else '.'
def ed(f,R):
    p=os.path.join(d,f); t=open(p,newline='').read(); crlf='\r\n' in t; t=t.replace('\r\n','\n')
    for a,b in R: assert t.count(a)==1,(f,t.count(a),a[:110]); t=t.replace(a,b)
    open(p,'w',newline='').write(t.replace('\n','\r\n') if crlf else t); print(f,'ok')
ed('fp_exec.sv',[
("    input  wire [2:0] fk_p, ","    input  wire bg_p, output wire pre_bg, output wire pre_n, output wire [WB-1:0] pre_w,      // FRCP beside its warp's others; its result comes in the next cycle; any other (no integer) does; whose\n    input  wire [2:0] fk_p, "),
("reg rc_fmt; reg [2:0] rc_fn; ","reg rc_fmt; reg [2:0] rc_fn; reg bg_r, rc_bg; reg [LAT-1:0] bg_sh; assign pre_bg = bg_sh[LAT-2]; assign pre_n = !reset && v_sh[LAT-2] && !bg_sh[LAT-2] && op_sh[LAT-2] != 4'h9; assign pre_w = w_sh[LAT-2];\n    always @(posedge clk) begin bg_r <= bg_p; if (rcps) rc_bg <= IREG ? bg_r : bg_p; bg_sh <= reset ? '0 : LAT'({bg_sh, rcl && rc_bg}); end\n    "),
])
ed('core_pipe_wide.sv',[
("                        automatic reg [3:0] fpn;","                        automatic reg [3:0] fpn; automatic reg [1:0] rcn;"),
("    reg rc_busy;  ","    reg [1:0] sb_rc [WARPS-1:0]; reg [WARPS-1:0] rcx;      // FRCPs of a warp beside its others, under way (without the one that ends in this cycle); are there any (a register: timing)\n    wire [WARPS-1:0] ib_rcb;           // ibuf holds such a one\n    wire pre_bg, pre_n; wire [WB-1:0] pre_w; reg [WARPS-1:0] end_n;      // end_n: an FP instruction of the warp that is counted ends in this cycle (end_fp without those, a register)\n    always @(posedge clk) for (int w = 0; w < WARPS; w = w + 1) end_n[w] <= pre_n && pre_w == w;\n    reg rc_busy;  "),
("    localparam DW = 29 + 2 * RSVN;","    localparam DW = 30 + 2 * RSVN;"),
("                s_f(ins) || !spr(fs(ins)), !(is_i32","                RCS && RCN != 0 && ins[31:28] == OP_FCVT && ins[11:10] == 2'd3 && ins[35], s_f(ins) || !spr(fs(ins)), !(is_i32"),
("ib_cvs[gw], ib_im[gw], ib_xr[gw], ","ib_cvs[gw], ib_im[gw], ib_rcb[gw], ib_xr[gw], "),
("wire n_xr, n_xt, n_mem,","wire n_rcb, n_xr, n_xt, n_mem,"),
("assign {n_xr, n_xt,","assign {n_rcb, n_xr, n_xt,"),
("if (rc_i) rc_w <= iss_oh; rc_busy","if (rc_i) rc_w <= iss_oh & ~ib_rcb; rc_busy"),
("|| (!wf[2] && sb_ld[gw]) || (!wf[3] && sb_tex[gw]);","|| (!wf[2] && sb_ld[gw]) || (!wf[3] && (sb_tex[gw] || rcx[gw]));"),
("&& !sb_mem[gw] && !sb_tex[gw] && !sb_br[gw];","&& !sb_mem[gw] && !sb_tex[gw] && !rcx[gw] && !sb_br[gw];"),
("wire d1 = end_fp[gw], ","wire d1 = RN ? end_n[gw] : end_fp[gw], "),
("|| (!cw[2] && ldw) || (!cw[3] && txw) ||","|| (!cw[2] && ldw) || (!cw[3] && (txw || rcx[gw])) ||"),
("&& !v1 && !v2 && !v3 && !sb_mem[gw] && !sb_tex[gw];","&& !v1 && !v2 && !v3 && !sb_mem[gw] && !sb_tex[gw] && !rcx[gw];"),
("(ib_fp[gw] ? fge[nw[1:0]] : fgt[nw[1:0]])) ||","(ib_fp[gw] && !ib_rcb[gw] ? fge[nw[1:0]] : fgt[nw[1:0]])) ||"),
("|| (!nw[3] && (txw || ib_tex[gw])) ||","|| (!nw[3] && (txw || ib_tex[gw] || rcx[gw] || ib_rcb[gw])) ||"),
(".fk_p(e_ins[34:32]), ",".fk_p(e_ins[34:32]), .bg_p(e_ins[35]), .pre_bg(pre_bg), .pre_n(pre_n), .pre_w(pre_w), "),
("            assign fp_done_r = 1'b0;\n`ifndef","            assign fp_done_r = 1'b0; assign pre_bg = 1'b0; assign pre_n = 1'b0; assign pre_w = '0;\n`ifndef"),
("sb_rsv[gw] <= '0; sb_fpc[gw] <= 4'd0; sb_fpq[gw] <= 3'd0;","sb_rsv[gw] <= '0; sb_fpc[gw] <= 4'd0; sb_fpq[gw] <= 3'd0; sb_rc[gw] <= 2'd0; rcx[gw] <= 1'b0;"),
("fpn = sb_fpc[gw] + ((iss && is_fp(in)) ? 4'd1 : 4'd0) - ((HAS_FP && fp_done && fp_done_w == gw) ?","rcn = sb_rc[gw] + 2'(iss && ib_rcb[gw]) - 2'(pre_bg && pre_w == gw); sb_rc[gw] <= rcn; rcx[gw] <= |rcn;\n                        fpn = sb_fpc[gw] + ((iss && is_fp(in) && !ib_rcb[gw]) ? 4'd1 : 4'd0) - ((RN ? end_n[gw] : HAS_FP && fp_done && fp_done_w == gw) ?"),
])
