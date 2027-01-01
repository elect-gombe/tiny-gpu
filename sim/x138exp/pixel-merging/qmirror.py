# qmirror.py raster_x.sv : after qmerge.py: a quad's pixels may change their lanes (lane = bank ^ v, v for each pixel); the ROP takes the pixels of one v a cycle and puts them back
import sys
f=sys.argv[1]; t=open(f,newline='').read()
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a); t=t.replace(a,b)
r("    localparam QL = 2 * CB + 32;","    localparam QL = 2 * CB + 34;      // (bits 1:0 on top: v)")
r("integer qmn, qmk; reg qmd;","integer qmn, qmk; reg qmd; reg [1:0] qv; reg [3:0] qmm; function automatic [3:0] mir(input [3:0] m, input [1:0] v); for (int b = 0; b < 4; b = b + 1) mir[b ^ int'(v)] = m[b]; endfunction")
i=t.index("                for (int k = 1; k <= "); j=t.index("                if (qmd) n_merged")
W=t[i:j].split('k <= ')[1].split(';')[0]
t=t[:i]+"qv = 2'd0;\n                for (int k = 1; k <= "+W+"; k = k + 1) for (int v = 0; v < 4; v = v + 1) if (!qmd && qmn - k >= 0 && qm[qmn-k][QE-33 -: SLB] == qi_d[p][QE-33 -: SLB] && (qm[qmn-k][2*CB +: 4] & mir(qi_d[p][2*CB +: 4], 2'(v))) == 4'd0) begin qmd = 1'b1; qmk = qmn - k; qv = 2'(v); end\n                qmm = mir(qi_d[p][2*CB +: 4], qv);\n"+t[j:]
r("if (qi_d[p][2*CB + b] || !qmd) qlw[qmk][b*QL +: QL] = {qi_d[p][QE-1 -: 32], qi_d[p][0 +: 2*CB]};","if (qmm[b] || !qmd) qlw[qmk][b*QL +: QL] = {qv, qi_d[p][QE-1 -: 32], qi_d[p][0 +: 2*CB]};")
r("qm[qmk][2*CB +: 4] = qm[qmk][2*CB +: 4] | qi_d[p][2*CB +: 4];","qm[qmk][2*CB +: 4] = qm[qmk][2*CB +: 4] | qmm;")
t=t.replace("(2*CB+32)","(2*CB+34)")
# lanes' offsets
r("wire [XL+YB-1:0] wt_xy [T-1:0];","wire [XL+YB+1:0] wt_xy [T-1:0];"); r("reg [XL+YB-1:0] m [0:WARPS-1];","reg [XL+YB+1:0] m [0:WARPS-1];")
r("m[pl_w] <= {b_l[q/4][(q%4)*(2*CB+34) +: XL]","m[pl_w] <= {b_l[q/4][(q%4)*(2*CB+34)+2*CB+32 +: 2], b_l[q/4][(q%4)*(2*CB+34) +: XL]")
r("reg [31:0] pf;","reg [31:0] pf; wire [1:0] gv = 2'(gp) ^ b_l[q][gp*(2*CB+34) + 2*CB + 32 +: 2];"); r("(pl_k[0] ? gp >> 1 : gp & 1) != 0","(pl_k[0] ? gv[1] : gv[0])")
r("begin : pdl assign","begin : pdl wire [1:0] lv = 2'(l) ^ b_l[q][l*(2*CB+34) + 2*CB + 32 +: 2]; assign"); r("D'(pd_y ? l >> 1 : l & 1)","D'(pd_y ? lv[1] : lv[0])")
# EMIT's queue: which v are in each place of a warp; a cycle for each
r("localparam LB = 4 * (XL + YB)","localparam LB = 4 * (XL + YB + 2)")
r("reg [G-1:0] eqv [0:(1<<EA)-1];","reg [4*G-1:0] eqv [0:(1<<EA)-1];"); r("reg [G-1:0] eg_done;","reg [4*G-1:0] eg_done;"); r("wire [G-1:0] eleft","wire [4*G-1:0] eleft"); r("reg [$clog2(G+1)-1:0] egi;","reg [4:0] egi;")
r("for (int q = G - 1; q >= 0; q = q - 1) if (eleft[q]) egi = ($clog2(G+1))'(q);","for (int q = 4 * G - 1; q >= 0; q = q - 1) if (eleft[q]) egi = 5'(q);")
r("assign eo = eqo[egi];","assign eo = eqo[egi[3:2]];")
r("eqv[ew[EA-1:0]][q] <= |em[4*q +: 4];","for (int v = 0; v < 4; v = v + 1) eqv[ew[EA-1:0]][4*q+v] <= (em[4*q] && exy[q][XL+YB +: 2] == 2'(v)) || (em[4*q+1] && exy[q][XL+YB+2+XL+YB +: 2] == 2'(v)) || (em[4*q+2] && exy[q][2*(XL+YB+2)+XL+YB +: 2] == 2'(v)) || (em[4*q+3] && exy[q][3*(XL+YB+2)+XL+YB +: 2] == 2'(v));")
i=t.index("    wire [XL-1:0] oxb [3:0];"); j=t.index("    always @(posedge clk) begin\n        if (emit_pre) begin ebl")
t=t[:i]+'''    wire [XL-1:0] oxb [3:0]; wire [YB-1:0] oyb [3:0]; wire [3:0] omask; wire [63:0] o_z, o_c; wire [24:0] ob;
    for (genvar b = 0; b < 4; b = b + 1) begin : oxy wire [1:0] l = 2'(b) ^ egi[1:0]; wire [1:0] v; assign {v, oxb[b], oyb[b]} = eo[132 + l*(XL+YB+2) +: XL+YB+2]; assign omask[b] = eo[128 + l] && v == egi[1:0]; assign o_z[16*b +: 16] = eo[64 + 16*l +: 16]; assign o_c[16*b +: 16] = eo[16*l +: 16]; assign ob[6*b +: 6] = oa[6*l +: 6]; end
    assign ob[24] = oa[24];
'''+t[j:]
r("a_z[l] <= eo[64 + 16*l +: 16];","a_z[l] <= o_z[16*l +: 16];"); r("a_color[l] <= eo[16*l +: 16];","a_color[l] <= o_c[16*l +: 16];"); r("a_a[l] <= oa[6*l +: 6];","a_a[l] <= ob[6*l +: 6];")
open(f,'w',newline='').write(t)
