# ahead_one_bank.py : run in a folder with the sources (core_pipe_wide, gpu, band_host_system, dmem_mb, dcache_dp; with dm_hv, dm_h). One bank: the first lane of the op at P's head is put into the cache's stage 1
# while the op in Q still waits for its answers; it goes on with hv, the register that says "Q has it now". q_free is on no address' and no RAM's way. Through ports, for the synthesis too
import re
def ed(f,l):
    t=open(f,newline='').read().replace('\r','')
    for a,b,*n in l:
        n=n[0] if n else 1
        assert t.count(a)==n,(f,t.count(a),a[:130]); t=t.replace(a,b)
    open(f,'w',newline='').write(t)
ed('core_pipe_wide.sv',[
("output wire dm_hv, output wire [5:0] dm_h,","output wire dm_hv, output wire [5:0] dm_h, output wire [DATA_MEM_ADDR_BITS+21:0] dm_nx,"),
("assign dm_hv = 1'b0, dm_h = '0;","assign dm_hv = 1'b0, dm_h = '0, dm_nx = '0;"),
("            wire srdy = |sl_r, sfree = !(&sl_v);",'''            // dm_nx: the op at P's head, a cycle old: {it is there, a store, more than one lane, its last lane, its first, the first's address}; before it the same op's second lane, if it loads another word: {it is known, there is one, the lane}
            reg nav, naw, nad; reg [5:0] nah, nal, s2_l, pf_l [1:0]; reg [DATA_MEM_ADDR_BITS-1:0] na; reg nmv, n2v, n2d; reg [T-1:0] nm; reg [5:0] n2l, n2c; assign dm_nx = {n2v, n2d, n2l[4:0], nav, naw, nad, nal, nah, na};
            always @(*) begin s2_l = '0; for (int i = 0; i < T; i = i + 1) if (s2_en[i]) s2_l = 6'(i); end
            wire [DATA_MEM_ADDR_BITS-1:0] na4 [(T+3)/4-1:0]; for (genvar q = 0; q < (T+3)/4; q = q + 1) begin : nag assign na4[q] = nx_a[4*q + 32'(pf_h[ph][1:0])]; end
            wire [T-1:0] nmc; for (gl = 0; gl < T; gl = gl + 1) begin : nme wire e; eq_l #(.N(DATA_MEM_ADDR_BITS)) q (.a(nx_a[gl]), .b(na), .y(e)); assign nmc[gl] = pf_en[ph][gl] && !e; end
            always @(*) begin n2c = '0; for (int i = T - 1; i >= 0; i = i - 1) if (nm[i]) n2c = 6'(i); end
            wire srdy = |sl_r, sfree = !(&sl_v);
            always @(posedge clk) begin
                if (s2_m) pf_l[pt] <= s2_l;
                nav <= !rst_q && !srdy && p_go && !q_free; nmv <= nav && !srdy && p_go && !q_free; nm <= nmc; n2v <= nmv && !srdy && p_go && !q_free && pf_ld[ph]; n2d <= |nm; n2l <= n2c; naw <= !pf_ld[ph]; nad <= pf_l[ph] != pf_h[ph]; nal <= pf_l[ph]; nah <= pf_h[ph]; na <= na4[pf_h[ph][5:2]];
            end'''),
])
ed('gpu.sv',[("output wire dm_hv, output wire [5:0] dm_h,","output wire dm_hv, output wire [5:0] dm_h, output wire [DATA_MEM_ADDR_BITS+21:0] dm_nx,"),(".dm_h(dm_h),",".dm_h(dm_h), .dm_nx(dm_nx),")])
ed('band_host_system.sv',[("dm_hv; wire [5:0] dm_h;","dm_hv; wire [5:0] dm_h; wire [AW+21:0] dm_nx;"),(".dm_h(dm_h),",".dm_h(dm_h), .dm_nx(dm_nx),",2)])
ed('dmem_mb.sv',[("input wire [5:0] dm_h,","input wire [5:0] dm_h, input wire [AW+21:0] dm_nx,"),(".h(dm_h),",".h(dm_h), .nx(dm_nx),")])
ed('dcache_dp.sv',[
("    input wire hv, input wire [5:0] h ","    input wire [AW+21:0] nx, input wire hv, input wire [5:0] h ",2),(".hv(hv), .h(h),",".hv(hv), .h(h), .nx(nx),"),
("wire v1 = sv[sr], w1 = sw[sr], e1 = se[sr];",'''wire w1 = sw[sr]; reg e1; always @(*) begin e1 = 1'b0; for (int c = 0; c < CH; c = c + 1) e1 = e1 | (ww[c] & so[sr][c]); end
    // esp: the older place holds the first lane of the op behind the one in Q (nx); it goes on with hv. If one of Q's own comes first (kv), it is dropped. Of a store the last lane (el) follows in the next cycle
    wire nav, naw, nad; wire [5:0] nal, nah; wire [AW-1:0] nxa; wire n2v, n2d; wire [4:0] n2l; assign {n2v, n2d, n2l, nav, naw, nad, nal, nah, nxa} = nx;
    reg esp, edn; reg [5:0] el; reg [CH-1:0] elx; wire esh = esp && !hv, dir2 = hv && esp && edn && !kv, kill = esh && kv; wire v1 = sv[sr] && !esh;
    wire nfl = (AW > 18) && (nxa[AW-1] || nxa[(AW > 22) ? 22 : 0]), nsv = !nfl && (nxa[17:16] == 2'd2 || nxa[17:15] == 3'd1 || (naw && nxa[17:15] == 3'd7));      // (the shared, the vertex memory)
    wire sfl = NB != 0 && nav && !nsv && !esp && !hv && !kv && sv == 2'b00;'''),
("~({CH{sv[0]}} & (mm[0][0] | mm[0][1])) & ~({CH{sv[1]}} & (mm[1][0] | mm[1][1]));","~({CH{sv[0] && !(esh && !sr)}} & (mm[0][0] | mm[0][1])) & ~({CH{sv[1] && !(esh && sr)}} & (mm[1][0] | mm[1][1])) & ~({CH{dir2}} & elx);"),
("wire [2*FG-1:0] id0 = {FG{h[1:0]}};","wire [5:0] hx = !hv ? nah : esp ? el : h; wire [2*FG-1:0] id0 = {FG{hx[1:0]}};"),("wire [FB-1:0] fd0 = FB'(h[5:2]);","wire [FB-1:0] fd0 = FB'(hx[5:2]);"),
("sv[s] <= kv || dirk; if (kv || dirk) sn <= !sn; sw[s] <= xw;","sv[s] <= kv || dirk || dir2 || sfl; if (kv || dirk || dir2 || sfl) sn <= !sn; sw[s] <= sfl ? naw : dir2 ? w1 : xw;"),
("sa[s][0] <= xw ? wa0[xf0] : ra0[xf0];","sa[s][0] <= sfl ? nxa : (dir2 ? w1 : xw) ? wa0[xf0] : ra0[xf0];"),
("if (ld2 && v1) begin sv[sr] <= 1'b0; sr <= !sr; end","if ((ld2 && v1) || kill) begin sv[sr] <= 1'b0; sr <= !sr; end\n            if (sfl) begin esp <= 1'b1; edn <= naw && nad; el <= nal; elx <= CH'(1) << nal; end else if (hv || kv) esp <= 1'b0; else if (esp && n2v) begin edn <= n2d; el <= 6'(n2l); elx <= CH'(1) << n2l; end"),
("st <= S_CLR; cf <= 1'b1; li <= '0; k <= '0; sv <= 2'b00; kv <= 1'b0; sr <= 1'b0; sn <= 1'b0; v2 <= 1'b0; m2[0]","st <= S_CLR; cf <= 1'b1; li <= '0; k <= '0; sv <= 2'b00; kv <= 1'b0; esp <= 1'b0; sr <= 1'b0; sn <= 1'b0; v2 <= 1'b0; m2[0]"),
("    reg [15:0] sdx [1:0], shx [1:0]; always @(posedge clk) for",'''    reg [1:0] spx; always @(posedge clk) for (int s = 0; s < 2; s = s + 1) if (sn == s[0] && !sv[s]) spx[s] <= sfl;
    integer ne1 = 0, ne2 = 0, ne3 = 0; final $display("AHEAD ops whose first lane was ready %0d, dropped %0d, ops from P %0d", ne1, ne2, ne3); always @(posedge clk) if (!rst_q) begin ne1 = ne1 + 32'(esp && hv); ne2 = ne2 + 32'(kill); ne3 = ne3 + 32'(hv); end
    always @(posedge clk) if (!rst_q && esp && hv) for (int c = 0; c < CH; c = c + 1) if (so[sr][c] && ((w1 ? wa[c] : ra[c]) != sa[sr][0] || !(w1 ? wv[c] && !rv[c] : rv[c]))) $display("SB_ERROR t=%0t dcache: not the op that was looked at", $time);
    reg [15:0] sdx [1:0], shx [1:0]; always @(posedge clk) for'''),
("if (ld2 && v1 && w1 && (d1","if (ld2 && v1 && w1 && !spx[sr] && (d1"),
])
