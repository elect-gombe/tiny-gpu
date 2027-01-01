# list_notes.py band_ctl.sv [NT] [SP] : the list's walk. NT = 1: the chunks' notes are made before the first tile, four pairs a cycle over the
# records' port (nothing else uses it then); SP = 1: a row of notes a cycle instead of one in three. Both only where TG_BIG is set.
import sys
f=sys.argv[1]; NT=int((sys.argv+['1','1'])[2]); SP=int((sys.argv+['1','1'])[3]); raw=open(f,newline='').read(); crlf='\r\n' in raw; t=raw.replace('\r\n','\n')
def sub(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:90]); t=t.replace(a,b)
if NT:
    sub("assign x_req = {a_req[3], a_req[1], ld_on ? ld_rq : a_req[0]}; assign x_we = 3'b010; assign x_addr[0] = ld_on ? ld_a : a_addr[0];",
        "wire nt_on; wire nt_rq; wire [MA-1:0] nt_ad; wire r_own = !ld_on && !nt_on;      // (nt_*: the notes' pass, below)\n"
        "    assign x_req = {a_req[3], a_req[1], nt_on ? nt_rq : ld_on ? ld_rq : a_req[0]}; assign x_we = 3'b010; assign x_addr[0] = nt_on ? nt_ad : ld_on ? ld_a : a_addr[0];")
    sub("assign x_nb[0] = ld_on ? 6'd4 : a_nb[0];","assign x_nb[0] = (ld_on || nt_on) ? 6'd4 : a_nb[0];")
    sub("x_ack[0] && !ld_on}","x_ack[0] && r_own}"); sub("x_rd_valid[0] && !ld_on}","x_rd_valid[0] && r_own}"); sub("x_done[0] && !ld_on}","x_done[0] && r_own}")
    sub("    wire w_first = GRP != 0 && gon ? !pt_nd[w_p] : TILE ?","    reg nt_u; wire nt_go, nt_end, nt_we; wire [8:0] nt_wa; wire [15:0] nt_wd;\n    wire w_first = GRP != 0 && gon ? !pt_nd[w_p] : nt_u ? 1'b0 : TILE ?")
    sub("        cs_wa <= {wtri[13:7] + w_cb[6:0], wtri[6:5]}; cs_wd <= TILE ?","        cs_wa <= nt_on ? nt_wa : {wtri[13:7] + w_cb[6:0], wtri[6:5]}; cs_wd <= nt_on ? CSW'(nt_wd) : TILE ?")
    sub("            if (go_render) wrun <= 1'b1;\n","            if (go_render ? !nt_go : nt_end) wrun <= 1'b1;\n            if (go_render) nt_u <= nt_go;\n")
    sub("            cs_we <= 1'b0;\n            yend","            cs_we <= nt_we;\n            yend")
    sub("    wire sc_mvw = sc_mv && !hq_push;\n",'''    // The notes' pass: before the first tile's walk (128 pairs or more, no group) the whole table is read through the records' port, which nobody
    // uses then, four words a beat, and each 32 pairs' tiles are noted. {last row, first row, last column, first column}; 0F0F: none
    generate if (XM && TILE != 0) begin : ntg
        function automatic [15:0] both(input [15:0] a, input [15:0] b); both = {a[15:12] > b[15:12] ? a[15:12] : b[15:12], a[11:8] < b[11:8] ? a[11:8] : b[11:8], a[7:4] > b[7:4] ? a[7:4] : b[7:4], a[3:0] < b[3:0] ? a[3:0] : b[3:0]}; endfunction
        reg on, rq; reg [9:0] a, n; reg [11:0] b; reg [2:0] v, l; reg [15:0] r [3:0], p [1:0], s, m; reg [8:0] k [2:0]; reg we; reg [2:0] e;
        wire [3:0] in4v; for (genvar i = 0; i < 4; i = i + 1) begin : q assign in4v[i] = b < next_id[13:2] || (b == next_id[13:2] && 2'(i) < next_id[1:0]); end
        assign nt_go = go_render && !gon && next_id[15:14] == 2'd0 && (|next_id[13:7]);
        assign nt_on = on; assign nt_rq = rq; assign nt_ad = a_base + MA'({a[8:0], 5'd0}); assign nt_we = v[2] && l[2]; assign nt_wa = k[2]; assign nt_end = e[2]; wire [15:0] mn = both(m, s); assign nt_wd = mn;
        always @(posedge clk) begin
            for (int i = 0; i < 4; i = i + 1) begin
                r[i] <= in4v[i] && !x_rec[32*i+31] && !x_rec[32*i+25] ? {in4(x_rec[32*i+26 +: 6]), in4(x_rec[32*i+10 +: 6]), in4(x_rec[32*i+20 +: 6]), in4(x_rec[32*i+4 +: 6])} : 16'h0F0F;
            end
            p[0] <= both(r[0], r[1]); p[1] <= both(r[2], r[3]); s <= both(p[0], p[1]);
            v <= {v[1:0], on && x_rd_valid[0]}; l <= {l[1:0], &b[2:0]}; k[0] <= b[11:3]; for (int i = 1; i < 3; i = i + 1) k[i] <= k[i-1];
            if (v[2]) m <= l[2] ? 16'h0F0F : mn;
            e <= {e[1:0], nt_we && 10'(k[2]) + 10'd1 == n};
            if (reset) begin on <= 1'b0; rq <= 1'b0; v <= '0; e <= '0; end
            else if (nt_go) begin on <= 1'b1; rq <= 1'b1; a <= '0; b <= '0; m <= 16'h0F0F; n <= 10'((next_id[14:0] + 15'd31) >> 5); end
            else if (on) begin
                if (rq && x_ack[0]) begin a <= a + 10'd1; rq <= a + 10'd1 != n; end
                if (x_rd_valid[0]) b <= b + 12'd1;
                if (e[2]) on <= 1'b0;
            end
        end
    end else begin : nnt assign nt_on = 1'b0; assign nt_rq = 1'b0; assign nt_ad = '0; assign nt_go = 1'b0; assign nt_end = 1'b0; assign nt_we = 1'b0; assign nt_wa = '0; assign nt_wd = '0; end endgenerate
    wire sc_mvw = sc_mv && !hq_push;
''')
if SP:
    # a row a cycle: sk_r goes ahead, the answers come two cycles later with their row; sk_ok: wtri's chunk reaches the tile
    sub("    reg sk_v;                                    // cs_q belongs to wtri\n","    reg sk_v;                                    // cs_q belongs to wtri\n    reg sk_go, sk_ok, sk_1; reg [6:0] sk_r, sk_t1, sk_t2; wire [6:0] sk_a = sk_go ? sk_r : wtri[13:7];      // rows of notes, one a cycle; sk_ok: wtri's chunk reaches the tile\n")
    sub("q <= cs[wtri[13:7] + w_cb[6:0]]; end","q <= cs[sk_a + w_cb[6:0]]; end")
    sub("        assign sk_h[i] = sk_in[i] && 2'(i) >= wtri[6:5];\n","        assign sk_h[i] = sk_in[i] && (2'(i) >= wtri[6:5] || sk_t2 != wtri[13:7]);\n")
    sub("    wire [15:0] sk_t = (|sk_h) ? {wtri[15:7], sk_h[0] ? 2'd0 : sk_h[1] ? 2'd1 : sk_h[2] ? 2'd2 : 2'd3, 5'd0} : {wtri[15:7] + 9'd1, 7'd0};\n",
        "    wire [15:0] sk_t = {wtri[15:14], sk_t2, sk_h[0] ? 2'd0 : sk_h[1] ? 2'd1 : sk_h[2] ? 2'd2 : 2'd3, 5'd0}; wire sk_no = {wtri[15:14], sk_t2} + 9'd1 >= 9'((17'(wn) + 17'd127) >> 7);      // (sk_no: that was the last row)\n")
    sub("            sk_p <= w_go && sk_chk && wtri != wn && !sk_p && !sk_v; sk_v <= w_go && sk_chk && wtri != wn && (sk_p || (sk_v && sk_out && (|sk_h)));     // (within a row the notes are still there)\n",
        "            sk_1 <= w_go && sk_chk && wtri != wn && !sk_ok; sk_v <= sk_1; sk_t1 <= sk_a; sk_t2 <= sk_t1; sk_r <= sk_a + 7'd1; sk_go <= w_go && sk_chk && wtri != wn && !sk_ok;\n            if (!w_go) sk_ok <= 1'b0;\n")
    sub("                if (wtri != wn && sk_chk && !(sk_v && !sk_out)) begin\n","                if (wtri != wn && sk_chk && !sk_ok) begin\n")
    sub("                    if (sk_v) wtri <= (sk_t >= wn) ? wn : sk_t;\n","                    if (sk_v && ((|sk_h) || sk_no)) begin wtri <= (!(|sk_h) || sk_t >= wn) ? wn : sk_t; sk_ok <= |sk_h && sk_t < wn; sk_1 <= 1'b0; sk_v <= 1'b0; sk_go <= 1'b0; end\n")
    sub("w_st <= 1'b1; pt_nd <= 16'd0;","w_st <= 1'b1; sk_go <= 1'b0; sk_1 <= 1'b0; sk_v <= 1'b0; sk_ok <= 1'b0; pt_nd <= 16'd0;")
open(f,'w',newline='').write(t.replace('\n','\r\n') if crlf else t)
