# qmerge.py raster_x.sv WIN : quads of one triangle put on top of each other (each pixel stays in its place of the quad), after the early depth test; WIN: how many waiting quads back. Simulation model
import sys
f=sys.argv[1]; W=int(sys.argv[2]); t=open(f,newline='').read().replace('\r','')
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a); t=t.replace(a,b)
# the queue: every pixel's quad corner and distance from the first vertex beside the entry
i=t.index("    always @(posedge clk) begin\n        if (reset) begin qn <= '0; q_age <= '0; end"); j=t.index("    // The slot of each quad of each warp, and whether there is one.")
t=t[:i]+'''    localparam QL = 2 * CB + 32;      // a pixel: {fy, fx, qy, qx} of the quad it comes from
    reg [4*QL-1:0] ql [G+QX-1:0]; reg [4*QL-1:0] qlw [G+QX-1:0]; reg [QE-1:0] qm [G+QX-1:0]; integer qmn, qmk; reg qmd; integer n_merged = 0;
    always @(posedge clk) begin
        if (reset) begin qn <= '0; q_age <= '0; end
        else begin
            for (int q = 0; q < G + QX; q = q + 1) begin qm[q] = qh_r[q*QE +: QE]; qlw[q] = ql[q]; end
            qmn = int'(qn);
            if (accept) begin for (int q = 0; q < QX; q = q + 1) begin qm[q] = qm[q + int'(q_tk) < G + QX ? q + int'(q_tk) : q]; qlw[q] = qlw[q + int'(q_tk) < G + QX ? q + int'(q_tk) : q]; end qmn = qmn - int'(q_tk); end
            for (int p = 0; p < 2; p = p + 1) if (qt[p]) begin
                qmd = 1'b0; qmk = 0;
                for (int k = 1; k <= '''+str(W)+'''; k = k + 1) if (!qmd && qmn - k >= 0 && qm[qmn-k][QE-33 -: SLB] == qi_d[p][QE-33 -: SLB] && (qm[qmn-k][2*CB +: 4] & qi_d[p][2*CB +: 4]) == 4'd0) begin qmd = 1'b1; qmk = qmn - k; end
                if (qmd) n_merged = n_merged + 1;
                else begin qmk = qmn; qm[qmk] = qi_d[p]; qm[qmk][2*CB +: 4] = 4'd0; qmn = qmn + 1; end
                for (int b = 0; b < 4; b = b + 1) if (qi_d[p][2*CB + b] || !qmd) qlw[qmk][b*QL +: QL] = {qi_d[p][QE-1 -: 32], qi_d[p][0 +: 2*CB]};
                qm[qmk][2*CB +: 4] = qm[qmk][2*CB +: 4] | qi_d[p][2*CB +: 4];
            end
            for (int q = 0; q < G + QX; q = q + 1) begin qh_r[q*QE +: QE] <= qm[q]; ql[q] <= qlw[q]; end
            qn <= 4'(qmn);
            q_age <= (!qf_any || accept || quad_take) ? 5'd0 : (&q_age) ? q_age : q_age + 5'd1;
        end
    end
    final $display("QM merged %0d", n_merged);
'''+t[j:]
# the launcher: a corner and a distance a pixel
r("    reg [T-1:0] b_mask; reg","    reg [4*(2*CB+32)-1:0] b_l [G-1:0]; reg [T-1:0] b_mask; reg")
r("            b_x[q] <= qh[q][CB-1:0];","            b_l[q] <= ql[q]; b_x[q] <= qh[q][CB-1:0];")
i=t.index("    wire [XL+YB-1:0] wt_xy [G-1:0]; wire wt_we;"); j=t.index("    reg [WARPS-1:0] wt_set;")
t=t[:i]+'''    wire [XL+YB-1:0] wt_xy [T-1:0]; wire wt_we;
    for (genvar q = 0; q < T; q = q + 1) begin : wtr
        (* ram_style = "distributed" *) reg [XL+YB-1:0] m [0:WARPS-1];
        assign wt_xy[q] = m[emit_pre_w];
        always @(posedge clk) if (wt_we) m[pl_w] <= {b_l[q/4][(q%4)*(2*CB+32) +: XL], YB'(b_l[q/4][(q%4)*(2*CB+32)+CB +: YB] - band_y0[YB-1:0])};
    end
'''+t[j:]
i=t.index("            wire [15:0] pf_b = pl_k[0]"); j=t.index("    // what the step that comes now writes into R1")
t=t[:i]+'''        end
        for (genvar gp = 0; gp < 4; gp = gp + 1) begin : l
            wire [15:0] pb = b_l[q][gp*(2*CB+32) + 2*CB + (pl_k[0] ? 16 : 0) +: 16]; reg [31:0] pf;
            always @(posedge clk) if (pl_k == 3'd0 || (pl_k[0] && preload_ok)) pf <= s2f(pb + ((pl_k[0] ? gp >> 1 : gp & 1) != 0 ? 16'd16 : 16'd0));
            assign preload_fd[4*q+gp] = pf;
        end
    end
'''+t[j:]
r('''xy = pl_k == 3'd0 ? D'(b_x[q]) : D'(b_y[q]), v = pd_f ? r1 : xy;''','''xy = '0, v = r1; reg pd_y, pd_r; always @(posedge clk) if (pd_e) begin pd_r <= pd_f; pd_y <= pl_k != 3'd0; end
        for (genvar l = 0; l < 4; l = l + 1) begin : pdl assign pd_x[4*q+l] = pd_r ? {pd_h[q], pd_l[q][l]} : D'(b_l[q][l*(2*CB+32) + (pd_y ? CB : 0) +: CB]) + D'(pd_y ? l >> 1 : l & 1); end''')
r("    wire pd_f = !pl_busy","    wire [D-1:0] pd_x [T-1:0];\n    wire pd_f = !pl_busy")
r("preload_d[l] = {pd_h[l / 4], pd_l[l / 4][l % 4]};","preload_d[l] = pd_x[l];")
# EMIT's queue and the ROP: a place for each of the four banks
r("    localparam EB = EX + XL + YB + 4 + 128;","    localparam LB = 4 * (XL + YB), EB = EX + LB + 4 + 128;")
r("reg [XL-1:0] ex [G-1:0]; reg [YB-1:0] ey [G-1:0];","reg [LB-1:0] exy [G-1:0];")
r("ex[q], ey[q], em[4*q +: 4]","exy[q], em[4*q +: 4]",2)
r("for (int q = 0; q < G; q = q + 1) {ex[q], ey[q]} <= wt_xy[q]; end","for (int q = 0; q < G; q = q + 1) exy[q] <= {wt_xy[4*q+3], wt_xy[4*q+2], wt_xy[4*q+1], wt_xy[4*q]}; end")
r("    wire [XL-1:0] ox = eo[EB-EX-1 -: XL]; wire [YB-1:0] oy = eo[131+YB:132];","    wire [XL-1:0] oxb [3:0]; wire [YB-1:0] oyb [3:0]; for (genvar b = 0; b < 4; b = b + 1) begin : oxy assign {oxb[b], oyb[b]} = eo[132 + b*(XL+YB) +: XL+YB]; end")
i=t.index("    wire [BA-1:0] r_addr;\n"); j=t.index("    reg [3:0] w_mask;\n")
t=t[:i]+"    wire [BA-1:0] r_ad [3:0]; for (genvar b = 0; b < 4; b = b + 1) begin : rab assign r_ad[b] = {r_set, cell_a(oyb[b][YB-1:1], 8'(oxb[b][XL-1:1]))}; end\n"+t[j:]
r("reg [EZA:0] w_ea; reg w_ep; ","reg [EZA:0] w_ea_ [3:0]; reg [3:0] w_ep_; ")
r("    assign zr_addr = r_addr[ZBA-1:0];\n","")
r("        assign z_hazard[p] = (|w_mask) && w_ep == 1'(p) && w_ea == ez_addr[p];","        wire [3:0] zhb; for (genvar b = 0; b < 4; b = b + 1) begin : zh assign zhb[b] = w_mask[b] && w_ep_[b] == 1'(p) && w_ea_[b] == ez_addr[p]; end assign z_hazard[p] = |zhb;")
r("    reg [BA-1:0] w_addr;\n","    reg [BA-1:0] w_ad [3:0], a_ad [3:0], b_ad [3:0];\n")
r("reg [BA-1:0] a_addr, b_addr; reg a_bl","reg a_bl"); r("    reg [EZA:0] a_ea, b_ea; reg a_ep, b_ep;","    reg [EZA:0] a_ea [3:0], b_ea [3:0]; reg [3:0] a_ep, b_ep; reg a_st, b_st, w_st;")
r("            reg [15:0] fr;\n            wire [15:0] zrs","            wire [BA-1:0] r_addr = r_ad[gb], a_addr = a_ad[gb], b_addr = b_ad[gb], w_addr = w_ad[gb]; wire [ZBA-1:0] zr_addr = r_addr[ZBA-1:0]; wire w_ep = w_ep_[gb]; wire [EZA:0] w_ea = w_ea_[gb];\n            reg [15:0] fr;\n            wire [15:0] zrs")
r("a_addr <= r_addr; a_ea <= {r_set, cell_e(oy[YB-1:1], 7'(ox[XL-1:2]))}; a_ep <= ox[1];","a_st <= r_set; b_st <= a_st; w_st <= b_st; for (int b = 0; b < 4; b = b + 1) begin a_ad[b] <= r_ad[b]; b_ad[b] <= a_ad[b]; w_ad[b] <= b_ad[b]; a_ea[b] <= {r_set, cell_e(oyb[b][YB-1:1], 7'(oxb[b][XL-1:2]))}; b_ea[b] <= a_ea[b]; w_ea_[b] <= b_ea[b]; a_ep[b] <= oxb[b][1]; end b_ep <= a_ep; w_ep_ <= b_ep;")
r("b_addr <= a_addr; b_ea <= a_ea; b_ep <= a_ep; ",""); r("w_addr <= b_addr; w_ea <= b_ea; w_ep <= b_ep; ","")
r("w_addr[BA-1] == s[0]) || ((|b_msk) && b_addr[BA-1] == s[0]) || ((|a_msk) && a_addr[BA-1] == s[0]);","w_st == s[0]) || ((|b_msk) && b_st == s[0]) || ((|a_msk) && a_st == s[0]);")
open(f,'w',newline='').write(t)
