# ideal_lines.py (where the sources lie, simulation only): the lines the data cache reads come straight out of the memory's array, a beat a cycle, +LXD=n cycles after they are asked for; they take nothing of the DDR3's time.
# Changed lines go out as before, and into the array at once too, so a line read again is right
f='dcache_dp.sv'; t=open(f,newline='').read().replace('\r','')
i=t.index('module dcache_dp #('); j=t.index('endmodule',i); m=t[i:j]; k=m.index(');\n',m.index('input wire m_rd_valid'))+3; h,b=m[:k],m[k:]
def r(a,c,n=1):
    global b
    assert b.count(a)==n,(a,b.count(a)); b=b.replace(a,c)
b=b.replace('m_rd_valid','i_rv').replace('m_rdata','i_rd')
r("rok = qc[hr] && ql[hr] && hrs && !rhz && !m_req,","rok = qc[hr] && ql[hr] && hrs && !rhz,")
r("assign mq = rok || wok, mqw = !rok;","assign mq = wok && !rok, mqw = 1'b1;")
r("            if (cpq) vd[cpa] <= {~mbq, q1};","            if (cpq) vd[cpa] <= {~mbq, q1};\n            cpl <= {qo[hc], qi[hc]}; if (cpq) for (int w = 0; w < B; w = w + 1) for (int y = 0; y < 2; y = y + 1) if (mbq[2*w + y]) tb.mem.mem[{cpl, cpa[B4-1:0], RW'(w)}][16*y +: 16] <= q1[32*w + 16*y +: 16];")
r("        reg [B4-1:0] wk; reg wbz;","        reg [MA-LW-1:0] cpl; reg [MA-LW-1:0] iq [0:15]; integer it [0:15]; reg [3:0] ih, ie; reg [B4-1:0] ik; integer now, lxd = 0; initial if ($value$plusargs(\"LXD=%d\", lxd)) ;\n"
"        always @(posedge clk) begin now <= rst_q ? 0 : now + 1; i_rv <= 1'b0; if (rst_q) begin ih <= '0; ie <= '0; ik <= '0; end else begin\n"
"            if (rok) begin iq[ie] <= rad; it[ie] <= now + lxd; ie <= ie + 1'b1; end\n"
"            if (ih != ie && now >= it[ih]) begin i_rv <= 1'b1; for (int w = 0; w < B; w = w + 1) i_rd[32*w +: 32] <= tb.mem.mem[{iq[ih], ik, RW'(w)}]; ik <= ik + 1'b1; if (&ik) ih <= ih + 1'b1; end end end\n"
"        reg [B4-1:0] wk; reg wbz;")
h+="    reg i_rv = 1'b0; reg [(32<<RW)-1:0] i_rd;\n"
open(f,'w',newline='').write(t[:i]+h+b+t[j:])
