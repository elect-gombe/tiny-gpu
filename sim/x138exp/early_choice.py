# early_choice.py dcache_dp.sv EC : simulation only (looks into the core by name). dcache_bk chooses the first lanes of the NEXT memory op (the one that Q gets when it is free)
# while the op in Q only waits for its answers. They wait in the choosers' two registers (k, p) until Q has that op; if the op in Q has to ask again, or another op
# comes first, they are thrown away. EC = 1: two cycles less before an op's first answer; EC = 2: they go on to the RAMs in the very cycle in which Q changes: three
import sys
f=sys.argv[1]; EC=int(sys.argv[2]); raw=open(f,newline='').read().replace('\r',''); i=raw.index('module dcache_bk #('); j=raw.index('endmodule',i); t=raw[i:j]
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:110]); t=t.replace(a,b)
r("    // ---- each lane's bank (the low bits",'''    // ---- EC: the op behind the one in Q
`define LS tb.sys.core[0].sys.gpu_instance.cores[0].wide.core_instance.shlsu
    localparam EC = '''+str(EC)+''';
    wire [CH-1:0] n_en = `LS.nx_en, n_c; wire [AW-1:0] n_a [CH-1:0]; wire [1:0] n_b [CH-1:0]; wire [CH-1:0] n_fe; wire [7:0] n_row = 8'(`LS.qn.re); wire n_ld = `LS.nx_ld;
    generate for (c = 0; c < CH; c = c + 1) begin : nop
        assign n_a[c] = `LS.nx_a[c]; wire [AW-1:0] x = n_a[c]; wire f = (AW > 18) && (x[AW-1] || x[OB]); wire [MA-1:0] bs = rb(x[17:0], base, base1, base2, base3); wire [6:0] lo = (f ? 7'd0 : bs[6:0]) + x[7:1];
        assign n_b[c] = lo[1:0] ^ lo[6:5]; assign n_c[c] = f || !(x[17:16] == 2'd2 || x[17:15] == 3'd1 || (!n_ld && x[17:15] == 3'd7));      // (not the shared or the vertex memory's)
        if (c == 0) assign n_fe[c] = 1'b0; else assign n_fe[c] = n_ld && n_en[c] && n_en[c-1] && n_a[c][AW-1:1] == n_a[c-1][AW-1:1];
    end endgenerate
    wire n_v = `LS.nx_v && (&(n_c | ~n_en)) && (|n_en); reg n_r; reg [7:0] n_rq, erow; reg [CH-1:0] n_fol; reg [1:0] n_pq [CH-1:0]; wire n_ok = n_v && n_r && n_rq == n_row;
    always @(posedge clk) begin n_r <= n_v && !rst_q; n_rq <= n_row; n_fol <= n_fe; for (int l = 0; l < CH; l = l + 1) n_pq[l] <= n_b[l]; end
    wire swq = `LS.q_free && n_v;       // Q has it in the next cycle
    reg ke, pe; wire e_ok = n_ok && erow == n_row; wire kill, ung, own;
    integer ne1 = 0, ne2 = 0, ne3 = 0; final $display("EC ops whose first lanes were chosen ahead %0d, thrown away %0d, ops %0d", ne1, ne2, ne3);
    always @(posedge clk) if (!rst_q) begin ne1 = ne1 + 32'(swq && ((pv && pe) || (kv && ke)) && !kill); ne2 = ne2 + 32'(kill && ((pv && pe) || (kv && ke))); ne3 = ne3 + 32'(swq); end
    // ---- each lane's bank (the low bits''')
r("always @(posedge clk) fol <= rst_q ? '0 : fe;","always @(posedge clk) fol <= rst_q ? '0 : swq ? n_fe : fe;")
r("always @(posedge clk) pq[c] <= pn[c];","always @(posedge clk) pq[c] <= swq ? n_b[c] : pn[c];")
r("wire [CH-1:0] cnd = ask & ~(fol | kx | px);",'''wire [CH-1:0] cndo = ask & ~(fol | (kx & {CH{!ke}}) | (px & {CH{!pe}})); assign own = |cndo;
    assign kill = (ke || pe) && (own || !e_ok); assign ung = !own && n_ok;
    wire [CH-1:0] cnd = own ? cndo : ung ? n_en & ~(n_fol | (kx & {CH{ke && !kill}}) | (px & {CH{pe && !kill}})) : '0;
    wire pego = EC == 2 && pe && !kill && swq, pvx = pv && !(pe && kill), kvx = kv && !(ke && kill);''')
r("wire ldp = !pv || ld2, ldk = !kv || ldp;","wire ldp = !pvx || (ld2 && (!pe || pego)), ldk = !kvx || ldp;")
r("assign p4[g] = pt[4*g+c]; assign a4[g] = ra[4*g+c];","assign p4[g] = own ? pt[4*g+c] : n_pq[4*g+c]; assign a4[g] = ke ? n_a[4*g+c] : ra[4*g+c];")
r("assign d4[g] = {ww[4*g+c], ra[4*g+c][0], wd_hi[4*g+c], wd[4*g+c]};","assign d4[g] = pego ? {`LS.qn.nx2, n_a[4*g+c][0], `LS.qn.nwh[4*g+c], `LS.qn.nwl[4*g+c]} : {ww[4*g+c], ra[4*g+c][0], wd_hi[4*g+c], wd[4*g+c]};")
r("assign l = fol[c] && rv[c] && mt[c-1]; end assign mt[c] = ask[c] && (px[c] || l);","assign l = (pego ? n_fol[c] : fol[c] && rv[c]) && mt[c-1]; end assign mt[c] = (pego ? n_en[c] : ask[c]) && (px[c] || l);")
r("if (!rst_q && pv && ld2 && mt[c] &&","if (!rst_q && pv && !pe && ld2 && mt[c] &&"); r("if (!rst_q && pv && ld2 && px[c] &&","if (!rst_q && pv && !pe && ld2 && px[c] &&")
r("            if (ldk) kv <= |cnd;\n            if (ldp) begin pv <= kv;","            if (ldk) begin kv <= |cnd; ke <= !own && !swq; if (!own) erow <= n_row; end else if (swq) ke <= 1'b0;\n            if (ldp) pe <= kvx && ke && !swq; else if (swq) pe <= 1'b0;\n            if (ldp) begin pv <= kvx;")
r("if (ld2) begin v2 <= pv; m2 <= pv ? mt : '0; u2 <= pv ? mb : '0; w2 <= !(|rv); end","if (ld2) begin v2 <= pvx && (!pe || pego); m2 <= (pvx && (!pe || pego)) ? mt : '0; u2 <= (pvx && (!pe || pego)) ? mb : '0; w2 <= pego ? !n_ld : !(|rv); end")
r("kv <= 1'b0; pv <= 1'b0; v2 <= 1'b0;","kv <= 1'b0; pv <= 1'b0; ke <= 1'b0; pe <= 1'b0; v2 <= 1'b0;")
raw=raw[:i]+t+raw[j:]; open(f,'w',newline='').write(raw)
g='core_pipe_wide.sv'; u=open(g,newline='').read().replace('\r','')
a="            always @(posedge clk) if (rst_q) begin\n                p_v <= 1'b0; q_v <= 1'b0; qv2 <= '0; r_v <= 1'b0;"; assert u.count(a)==1
u=u.replace(a,"            wire nx2 = WRD && (srdy ? sl_two[sri] : pf_two[ph]); wire [D-1:0] nwl [T-1:0], nwh [T-1:0]; for (gl = 0; gl < T; gl = gl + 1) begin : nwg assign nwl[gl] = tb[gl].o[DATA_MEM_ADDR_BITS +: D]; assign nwh[gl] = tb[gl].o[DATA_MEM_ADDR_BITS + D +: D]; end\n"+a)
open(g,'w',newline='').write(u)
