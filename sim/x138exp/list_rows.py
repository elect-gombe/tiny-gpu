# list_rows.py band_ctl.sv : a row of notes a cycle in the list's walk (TG_BIG), on a source that has the notes' pass (nt_u) or not.
# No comparison is left between the notes' answer and wtri: which chunks of a row count (behind wtri's, before the list's end) and whether it is the
# last row is worked out from the row's number a cycle before, beside the notes' own comparison with the tile.
import sys
f=sys.argv[1]; raw=open(f,newline='').read(); crlf='\r\n' in raw; t=raw.replace('\r\n','\n')
def sub(a,b,n=1):
    global t
    assert t.count(a)==n,(t.count(a),a[:90]); t=t.replace(a,b)
sub("    reg sk_v;                                    // cs_q belongs to wtri\n",'''    reg sk_v;                                    // the notes' answers (sk_in) belong to row sk_t2
    // rows of notes, one a cycle: sk_go: the row to look up is sk_r, not wtri's; sk_ok: wtri's chunk reaches the tile. sk_f: the answer is for wtri's own row
    reg sk_go, sk_ok, sk_1, sk_f, sk_no; reg [3:0] sk_m; reg [7:0] sk_r, sk_t1; reg [6:0] sk_t2; reg [9:0] sk_wc; wire [7:0] sk_a = sk_go ? sk_r : {1'b0, wtri[13:7]};
''')
sub("q <= cs[wtri[13:7] + w_cb[6:0]]; end","q <= cs[sk_a[6:0] + w_cb[6:0]]; end")
sub("        assign sk_h[i] = sk_in[i] && 2'(i) >= wtri[6:5];\n","        assign sk_h[i] = sk_in[i] && sk_m[i];\n        always @(posedge clk) sk_m[i] <= (!sk_f || 2'(i) >= wtri[6:5]) && (sk_t1 < sk_wc[9:2] || (sk_t1 == sk_wc[9:2] && 2'(i) < sk_wc[1:0]));      // (the list has that chunk; not before wtri's)\n")
sub("    wire [15:0] sk_t = (|sk_h) ? {wtri[15:7], sk_h[0] ? 2'd0 : sk_h[1] ? 2'd1 : sk_h[2] ? 2'd2 : 2'd3, 5'd0} : {wtri[15:7] + 9'd1, 7'd0};\n",
    '''    wire [15:0] sk_t = {2'd0, sk_t2, sk_h[0] ? 2'd0 : sk_h[1] ? 2'd1 : sk_h[2] ? 2'd2 : 2'd3, 5'd0};
    always @(posedge clk) begin sk_wc <= 10'((15'(wn[13:0]) + 15'd31) >> 5); sk_t1 <= sk_a; sk_f <= !sk_go; sk_t2 <= sk_t1[6:0]; sk_no <= sk_t1 >= sk_wc[9:2]; sk_r <= sk_a + 8'd1; end      // (sk_no: no row behind this one)
''')
sub("            sk_p <= w_go && sk_chk && wtri != wn && !sk_p && !sk_v; sk_v <= w_go && sk_chk && wtri != wn && (sk_p || (sk_v && sk_out && (|sk_h)));     // (within a row the notes are still there)\n",
    "            sk_go <= w_go && sk_chk && wtri != wn && !sk_ok; sk_1 <= w_go && sk_chk && wtri != wn && !sk_ok; sk_v <= sk_1;\n            if (!w_go) sk_ok <= 1'b0;\n")
sub("                if (wtri != wn && sk_chk && !(sk_v && !sk_out)) begin\n","                if (wtri != wn && sk_chk && !sk_ok) begin\n")
sub("                    if (sk_v) wtri <= (sk_t >= wn) ? wn : sk_t;\n","                    if (sk_v && ((|sk_h) || sk_no)) begin wtri <= (|sk_h) ? sk_t : wn; sk_ok <= |sk_h; sk_1 <= 1'b0; sk_v <= 1'b0; sk_go <= 1'b0; end\n")
sub("w_st <= 1'b1; pt_nd <= 16'd0;","w_st <= 1'b1; sk_go <= 1'b0; sk_1 <= 1'b0; sk_v <= 1'b0; sk_ok <= 1'b0; pt_nd <= 16'd0;")
open(f,'w',newline='').write(t.replace('\n','\r\n') if crlf else t)
